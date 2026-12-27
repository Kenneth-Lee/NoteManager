"""单篇笔记格式转换：rst 与 md 互转，图片随 zip 打包。

设计见 docs/单篇笔记格式转换设计.md。流程：解析成 docutils 节点树（rst 用 docutils，
md 用工程渲染时同一套 Python-Markdown 配置再转换），树上删内部设施、改写跨笔记链接、
收集图片，然后从树写出目标格式，自检后打包。
"""
from __future__ import annotations

import base64
import hashlib
import html as _htmlmod
import io
import json
import mimetypes
import os
import re
import shutil
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import unquote
from dataclasses import dataclass, field
from pathlib import Path

import markdown
from docutils import nodes
from docutils.core import publish_doctree
from docutils.parsers.rst import roles as _rst_roles

from notemanager import i18n
from notemanager.builder import _make_grep_search, _render_file
from notemanager.ref_resolver import (
    _REF_DOC_TITLE_RE,
    _REF_TARGET_KINDS,
    _free_ref_candidates,
    _normalize_heading_title,
    _normalize_ref_key,
    collect_ref_targets,
    extract_label_titles,
    extract_labels,
)
from notemanager.renderer.frontmatter import extract_frontmatter
from notemanager.renderer.md_renderer import (
    _MATH_TOKEN_PREFIX,
    _MATH_TOKEN_RE,
    _protect_math,
    render_md,
)
from notemanager.renderer.roles import register_roles
from notemanager.renderer.directives import register_directives
from notemanager.renderer.rst_renderer import render_rst
from notemanager.scanner import FileInfo, scan_directory

NOTE_EXTS = (".rst", ".md")
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".drawio"}
_INTERNAL_INLINE_CLASSES = {"dtag", "index-term"}
_INTERNAL_CLASS_CONTAINERS = {"dtaglist"}
_LINK_KINDS = ("chapter", "index", "dtag", "fname", "grep", "label")
_NM_LINK_PREFIXES = ("#ref-", "#doc-")
_ADMONITION_LABELS = {
    "note": "Note", "warning": "Warning", "tip": "Tip", "important": "Important",
    "caution": "Caution", "attention": "Attention", "danger": "Danger", "error": "Error",
    "hint": "Hint",
}
_RST_ADORN = ["=", "-", "~", "^", '"', "'"]
_CJK_RE = re.compile(r"[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef\u2014\u2026]")


# ---------------------------------------------------------------------------
# 对外数据
# ---------------------------------------------------------------------------

@dataclass
class ConvertOptions:
    to: str = "md"              # 目标格式："md" 或 "rst"
    links: str = "foot"         # 跨笔记链接的说明放哪："foot"（文末一段）或 "inline"
    keep_docinfo: bool = False  # 保留文档信息头（默认删除）
    output: Path | None = None  # 产物路径（zip 文件；as_dir 时是目录）
    as_dir: bool = False        # 直接写目录而不是 zip
    project_root: Path | None = None  # 笔记所在工程；不给就按配置的工程目录找
    # 动态图/标注图怎么处理：
    #   "auto"（默认）mermaid 画成 SVG、标注图光栅化成 PNG；
    #   "svg"/"png" 显式指定图片格式；"off" 保持原样（mermaid 代码块、合并 SVG）
    static_images: str = "auto"


@dataclass
class ReportEntry:
    kind: str                   # dropped / link / image / fallback / warning
    text: str


@dataclass
class ConvertResult:
    output: Path                # zip 或目录
    text: str                   # 转换后的正文（不含文末说明块），给测试和预览用
    report: list[ReportEntry] = field(default_factory=list)

    def report_text(self) -> str:
        return format_report(self.report)


def format_report(entries: list[ReportEntry]) -> str:
    """四段报告：删除的内部设施、降级的链接、图片、兜底与警告。"""
    from notemanager import i18n

    by: dict[str, list[str]] = {}
    for e in entries:
        by.setdefault(e.kind, []).append(e.text)
    out = []
    dropped = by.get("dropped", [])
    if dropped:
        sep = ", " if i18n.get_language() == "en" else "，"
        out.append(i18n.t("convert.rpt.dropped_head", items=sep.join(dropped)))
    links = by.get("link", [])
    if links:
        out.append(i18n.t("convert.rpt.links_head"))
        out.extend("  " + l for l in links)
    imgs = by.get("image", [])
    if imgs:
        out.append(i18n.t("convert.rpt.images_head"))
        out.extend("  " + l for l in imgs)
    fbs = by.get("fallback", [])
    if fbs:
        out.append(i18n.t("convert.rpt.fallback_head"))
        out.extend("  " + l for l in fbs)
    warns = by.get("warning", [])
    if warns:
        out.append(i18n.t("convert.rpt.warnings_head"))
        out.extend("  " + l for l in warns)
    return "\n".join(out)


class ConvertError(Exception):
    pass


# ---------------------------------------------------------------------------
# 解析：两种源格式 -> docutils 节点树
# ---------------------------------------------------------------------------

def _ensure_roles():
    register_roles()
    register_directives()


_MERMAID_DIRECTIVE_RE = re.compile(r"^(\s*)\.\.\s+mermaid::[ \t]*$", re.M | re.I)
_ROLE_RE = re.compile(r"(?<![:\w]):([a-zA-Z][\w-]*):`([^`\n]*)`")
_LITERAL_START_RE = re.compile(r"^(\s*)(?:::\s*$|\.\.\s+(?:code-block|code|literal-block|parsed-literal|mermaid|doctest|raw)::)")


def _known_roles() -> set[str]:
    known = {name.lower() for name in getattr(_rst_roles, "_roles", {}).keys()}
    for name, handler in getattr(_rst_roles, "_role_registry", {}).items():
        if getattr(handler, "__name__", "") == "unimplemented_role":
            continue
        known.add(name.lower())
    return known


_INDEX_DIRECTIVE_RE = re.compile(r"^[ \t]*\.\.\s+index::.*(?:\n[ \t]+.*)*", re.M)


def preprocess_rst(text: str) -> tuple[str, list[tuple[str, str]]]:
    """让 docutils 看到的和 NoteManager 渲染时一致：``.. mermaid::`` 是 NoteManager 支持的写法，
    docutils 不认识；``.. index::`` 是内部索引设施，删掉；不支持的 role（Sphinx 的 :term: 之类）
    去掉外壳保留文字，而不是整个变成错误节点。返回 (文本, 报告条目列表)。"""
    from notemanager import i18n

    notes: list[tuple[str, str]] = []
    text = _MERMAID_DIRECTIVE_RE.sub(lambda m: f"{m.group(1)}.. code-block:: mermaid", text)
    n_index = len(_INDEX_DIRECTIVE_RE.findall(text))
    if n_index:
        notes.append(("dropped", i18n.t("convert.rpt.index_count", count=n_index)))
    text = _INDEX_DIRECTIVE_RE.sub("", text)
    known = _known_roles()

    def repl(m: re.Match) -> str:
        role = m.group(1)
        if role.lower() in known:
            return m.group(0)
        notes.append(("fallback", i18n.t("convert.rpt.unsupported_role", role=role, text=m.group(2))))
        return m.group(2)

    out: list[str] = []
    in_literal = False
    base_indent = 0
    for line in text.split("\n"):
        if in_literal:
            if line.strip() and (len(line) - len(line.lstrip())) <= base_indent:
                in_literal = False
            else:
                out.append(line)
                continue
        m = _LITERAL_START_RE.match(line)
        if m:
            in_literal = True
            base_indent = len(m.group(1))
            out.append(line)
            continue
        out.append(_ROLE_RE.sub(repl, line) if ":" in line else line)
    return "\n".join(out), notes


def _parse_rst(text: str, source_path: str, note_path: Path | None = None) -> nodes.document:
    """rst 源码 -> docutils 节点树（note_path 给出时 toctree 才能解析条目、展开 :glob:）。"""
    _ensure_roles()
    from notemanager.renderer.directives import ToctreeResolver

    text, notes = preprocess_rst(text)
    tree = publish_doctree(
        text, source_path=source_path,
        settings_overrides={
            "report_level": 5, "halt_level": 5,
            "warning_stream": io.StringIO(), "syntax_highlight": "none",
            "nm_toctree": ToctreeResolver(note_path, None),
        },
    )
    tree._convert_notes = notes  # type: ignore[attr-defined]
    return tree


class _Capture:
    """拿 Python-Markdown 的 ElementTree：注册一个输出格式，序列化时把根节点截下来。"""

    def __init__(self, md: markdown.Markdown):
        self.root = None

        def ser(el):
            self.root = el
            return "<%s></%s>" % (md.doc_tag, md.doc_tag)

        md.output_formats["capture"] = ser
        md.set_output_format("capture")


def _md_engine() -> tuple[markdown.Markdown, _Capture]:
    # 不启用 codehilite（把代码拆成样式 span）和 toc（只给页面加锚点）；attr_list 保留图片宽度
    md = markdown.Markdown(extensions=["fenced_code", "tables", "md_in_html", "attr_list"])
    cap = _Capture(md)
    return md, cap


_STASH_RE = re.compile("\x02wzxhzdk:(\\d+)\x03")


def read_md_tree(text: str, *, keep_docinfo: bool = False) -> nodes.document:
    """md 源文本 -> docutils 节点树（标题按层级嵌成 section，和 rst 解析结果同构）。"""
    body, tags, metadata, _warnings = extract_frontmatter(text)
    body, math_store = _protect_math_gfm(body)
    md, cap = _md_engine()
    md.convert(body)
    root = cap.root
    doc = nodes.document("", "")
    document_holder[:] = [doc]
    document_has_title[0] = False
    doc._math_store = math_store  # type: ignore[attr-defined]
    doc._raw_html = list(getattr(md.htmlStash, "rawHtmlBlocks", None) or getattr(md.htmlStash, "html", None) or [])  # type: ignore[attr-defined]
    _convert_block_children(root, doc, md)
    resolve_math_placeholders(doc)
    if keep_docinfo and (metadata or tags):
        info = nodes.docinfo()
        if tags:
            info += nodes.field("", nodes.field_name("", "tags"), nodes.field_body("", ", ".join(tags)))
        for line in metadata:
            k, _, v = line.partition(":")
            name = k.strip()
            value = v.strip()
            if not name:
                continue
            if name.lower() in ("author", "authors"):
                info += nodes.author("", value)
            elif name.lower() in ("version", "date", "status", "copyright"):
                cls = {"version": nodes.version, "date": nodes.date,
                       "status": nodes.status, "copyright": nodes.copyright}[name.lower()]
                info += cls("", value)
            else:
                info += nodes.field("", nodes.field_name("", name), nodes.field_body("", value))
        doc.insert(0, info)
    return doc


_MATH_INLINE_DOLLAR_GFM = re.compile(r"(?<![\\$])\$(?!\s)([^$\n]+?)(?<!\s)\$")


def _protect_math_gfm(content: str) -> tuple[str, dict]:
    """同 md_renderer._protect_math，但行内 $...$ 按 GFM 的规则：定界符内侧紧邻空白不算公式
    （``$i -acodec … 128 $i.mp3`` 这种命令行里的美元符不是公式）。"""
    if _MATH_TOKEN_PREFIX in content:
        return content, {}
    store: dict[str, str] = {}

    def _stash(match: re.Match) -> str:
        token = f"{_MATH_TOKEN_PREFIX}{len(store)}Zqx"
        store[token] = match.group(0)
        return token

    def _substitute(text: str) -> str:
        text = re.sub(r"\$\$[\s\S]+?\$\$", _stash, text)
        text = re.sub(r"\\\[[\s\S]+?\\\]", _stash, text)
        text = re.sub(r"\\\([\s\S]+?\\\)", _stash, text)
        text = _MATH_INLINE_DOLLAR_GFM.sub(_stash, text)
        return text

    out: list[str] = []
    segment: list[str] = []
    in_fence = False
    for line in content.splitlines(keepends=True):
        if re.match(r"^\s*(```|~~~)", line):
            out.append(_substitute("".join(segment)))
            segment = []
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(_substitute("".join(segment)))
            segment = []
            out.append(line)
        else:
            segment.append(line)
    out.append(_substitute("".join(segment)))
    return "".join(out), store


def _text_nodes(text: str, md: markdown.Markdown) -> list[nodes.Node]:
    """文本里的 stash 占位符（md_in_html 把原生 HTML 存成占位符）还原成行内 raw 节点。"""
    out: list[nodes.Node] = []
    pos = 0
    for m in _STASH_RE.finditer(text):
        if m.start() > pos:
            out.append(nodes.Text(text[pos:m.start()]))
        raw = _unstash(m.group(0), md)
        if raw.strip():
            # 行内原生 HTML：认识的行内标签保留为 raw 节点（写出器转成对应形式），其它的
            # （作者在正文里写的 XML 片段、<type_name> 这种）按字面文字保留，不能像浏览器那样吞掉
            tag = re.match(r"<\s*/?\s*([a-zA-Z][\w-]*)", raw)
            if tag and tag.group(1).lower() in _KNOWN_INLINE_HTML:
                out.append(nodes.raw("", raw, format="html"))
            else:
                out.append(nodes.Text(raw))
        pos = m.end()
    if pos < len(text):
        out.append(nodes.Text(text[pos:]))
    return out or [nodes.Text(text)]


_KNOWN_INLINE_HTML = {"b", "i", "em", "strong", "code", "sub", "sup", "span", "a", "img", "br", "kbd", "mark",
                      "small", "u", "s", "abbr", "cite", "var", "q", "time"}

_PRE_STASH_RE = re.compile(r'^<pre><code(?:\s+class="language-([\w+-]+)")?>(.*?)</code></pre>$', re.S)


def _block_from_stash(raw: str) -> nodes.Element:
    """整块 stash 的原生 HTML：<pre><code class="language-x"> 是围栏代码块；其它按 raw html 块。"""
    m = _PRE_STASH_RE.match(raw.strip())
    if m:
        body = _htmlmod.unescape(m.group(2)).strip("\n")
        lb = nodes.literal_block(body, body)
        if m.group(1):
            lb["language"] = m.group(1)
            lb["classes"] = ["code"]
        return lb
    return nodes.raw("", raw.strip(), format="html")


def _unstash(text: str, md: markdown.Markdown) -> str:
    """把 Python-Markdown 的 stash 占位符还原成原始 HTML 文本。"""
    def repl(m):
        try:
            stash = getattr(md.htmlStash, "rawHtmlBlocks", None) or getattr(md.htmlStash, "html", None) or []
            raw = stash[int(m.group(1))]
        except Exception:
            return ""
        return re.sub(r"[\x00\x02\x03]", "", str(raw))
    text = _STASH_RE.sub(repl, text)
    return text


def _add_text(parent: nodes.Element, text: str, md: markdown.Markdown) -> None:
    """把文本（可能含行内 raw 占位符）挂到 parent 下。"""
    for n in _text_nodes(text, md):
        parent += n


document_holder: list[nodes.document] = []
document_has_title = [False]


def _convert_block_children(el, parent: nodes.Element, md: markdown.Markdown) -> None:
    """把 ElementTree 的子元素转成 docutils 节点挂在 parent 下。"""
    section_stack: list[nodes.section] = []

    def cur():
        return section_stack[-1] if section_stack else parent

    for child in el:
        tag = child.tag
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(int(tag[1]), 6)
            while len(section_stack) >= level:
                section_stack.pop()
            title = nodes.title("", "")
            _convert_inline_children(child, title, md)
            if tag == "h1" and parent is document_holder[0] and not section_stack and not document_has_title[0]:
                # 第一个一级标题就是文档标题（rst 里它不在 section 里，用 = 装饰）
                parent.append(title)
                document_has_title[0] = True
                continue
            sec = nodes.section()
            sec += title
            cur().append(sec)
            section_stack.append(sec)
            continue
        node = _convert_block(child, md)
        if node is not None:
            cur().append(node)
    # 根元素直接带的文本（整块 stash 的占位符就在这里）
    if (el.text or "").strip():
        _convert_text_block(el.text, parent, md)


def _convert_block(el, md: markdown.Markdown) -> nodes.Element | None:
    tag = el.tag
    if tag == "p":
        raw_children = [k for k in el if k.tag not in _INLINE_TAGS]
        if not list(el) and (el.text or "").strip() and _STASH_RE.fullmatch(el.text.strip()):
            return _block_from_stash(_unstash(el.text.strip(), md))
        p = nodes.paragraph("", "")
        _convert_inline_children(el, p, md)
        return p
    if tag in ("ul", "ol"):
        lst = nodes.bullet_list() if tag == "ul" else nodes.enumerated_list(enumtype="arabic", prefix="", suffix=".")
        if tag == "ol" and el.get("start"):
            try:
                lst["start"] = int(el.get("start"))
            except ValueError:
                pass
        for li in el:
            if li.tag != "li":
                continue
            item = nodes.list_item()
            _convert_list_item(li, item, md)
            lst += item
        return lst
    if tag == "li":                      # 没有列表父节点的条目（不该出现）
        item = nodes.list_item()
        _convert_list_item(el, item, md)
        return item
    if tag == "blockquote":
        bq = nodes.block_quote()
        _convert_block_children(el, bq, md)
        return bq
    if tag == "pre":
        code = el.find("code")
        lang = ""
        classes = ((code.get("class") if code is not None else None) or el.get("class") or "").split()
        for cl in classes:
            if cl.startswith("language-"):
                lang = cl[len("language-"):]
        text = (code.text if code is not None else el.text) or ""
        if code is not None and len(code):
            # codehilite 关闭时不会有子元素；有就取全文
            text = "".join(code.itertext())
        text = text.strip("\n")
        lb = nodes.literal_block(text, text)
        if lang:
            lb["language"] = lang
            lb["classes"] = ["code"]
        return lb
    if tag == "hr":
        return nodes.transition()
    if tag == "table":
        return _convert_table(el, md)
    if tag in ("div", "section", "article", "figure", "header", "footer", "nav", "aside", "details", "summary"):
        if len(el) == 0 and not (el.text or "").strip():
            return None
        if tag in ("div",) and not len(el) and (el.text or "").strip():
            raw = _unstash(el.text, md)
            return nodes.raw("", raw, format="html")
        container = nodes.container(classes=[tag])
        _convert_block_children(el, container, md)
        return container
    if tag in ("script", "style"):
        return None
    # 其它块级原生 HTML（dl、table 之外的）
    raw = _element_html(el, md)
    return nodes.raw("", raw, format="html")


def _convert_list_item(li, item: nodes.list_item, md: markdown.Markdown) -> None:
    """li 的行内内容归成首段，块级子元素各自成块。"""
    head = nodes.paragraph("", "")
    has_head = False
    if (li.text or "").strip() or li.text:
        _add_text(head, li.text, md)
        has_head = True
    blocks: list[nodes.Element] = []
    for k in li:
        if k.tag in ("p", "ul", "ol", "pre", "blockquote", "table", "div", "hr", "dl", "details"):
            node = _convert_block(k, md)
            if node is not None:
                blocks.append(node)
            if k.tail and k.tail.strip():
                tail = nodes.paragraph("", "")
                _add_text(tail, k.tail, md)
                blocks.append(tail)
        else:
            _convert_inline(k, head, md)
            if k.tail:
                _add_text(head, k.tail, md)
            has_head = True
    if has_head and head.astext().strip():
        # md 的 <li><p>…</p></li>：第一个段落块并进首段
        if blocks and isinstance(blocks[0], nodes.paragraph):
            head += nodes.Text(" ")
            for c in blocks[0].children:
                head += c
            blocks = blocks[1:]
        item += head
    elif blocks and isinstance(blocks[0], nodes.paragraph):
        # li 没有直接文本，首块就是段落：直接挂子节点（rst 的列表项第一段不嵌 paragraph）
        for c in blocks[0].children:
            item += c
        blocks = blocks[1:]
    for b in blocks:
        item += b


def _convert_table(el, md: markdown.Markdown) -> nodes.table:
    table = nodes.table()
    tgroup = nodes.tgroup()
    rows_by_section = {"head": [], "body": []}
    section = "body"
    ncols = 0
    for tr in el.iter("tr"):
        cells = []
        for td in tr:
            if td.tag not in ("td", "th"):
                continue
            entry = nodes.entry()
            para = nodes.paragraph("", "")
            entry += para
            if td.tag == "th":
                section = "head"
            _convert_inline_children(td, para, md)
            cells.append(entry)
        rows_by_section[section].append(cells)
        ncols = max(ncols, len(cells))
    tgroup["cols"] = ncols
    for _ in range(ncols):
        tgroup += nodes.colspec()
    if rows_by_section["head"]:
        thead = nodes.thead()
        for cells in rows_by_section["head"]:
            row = nodes.row()
            for c in cells:
                row += c
            thead += row
        tgroup += thead
    if rows_by_section["body"]:
        tbody = nodes.tbody()
        for cells in rows_by_section["body"]:
            row = nodes.row()
            for c in cells:
                row += c
            tbody += row
        tgroup += tbody
    table += tgroup
    return table


_BLOCK_TAGS = {"p", "ul", "ol", "pre", "blockquote", "table", "div", "hr", "dl", "h1", "h2", "h3", "h4", "h5", "h6", "details"}


_INLINE_TAGS = {"em", "i", "strong", "b", "code", "a", "img", "br", "sup", "sub", "span", "abbr", "cite",
                "small", "u", "s", "mark", "kbd", "var", "time", "q"}


def _convert_text_block(text: str, parent: nodes.Element, md: markdown.Markdown) -> None:
    """块级位置的文本：整块 stash（围栏代码块、原生 HTML）转成块，普通文字忽略（不该有）。"""
    stripped = text.strip()
    if not stripped:
        return
    if _STASH_RE.fullmatch(stripped):
        node = _block_from_stash(_unstash(stripped, md))
        if node is not None:
            parent.append(node)
    elif isinstance(parent, nodes.TextElement):
        _add_text(parent, text, md)


def _convert_inline_children(el, parent: nodes.TextElement, md: markdown.Markdown) -> None:
    if el.text:
        _add_text(parent, el.text, md)
    for c in el:
        _convert_inline(c, parent, md)
        if c.tail:
            _add_text(parent, c.tail, md)


def _convert_inline(c, parent: nodes.TextElement, md: markdown.Markdown) -> None:
    tag = c.tag
    if tag in ("em", "i"):
        parent += nodes.emphasis("", _inline_text(c, md))
    elif tag in ("strong", "b"):
        parent += nodes.strong("", _inline_text(c, md))
    elif tag == "code":
        parent += nodes.literal(c.text or "", "".join(c.itertext()))
    elif tag == "a":
        ref = nodes.reference("", "")
        _convert_inline_children(c, ref, md)
        ref["refuri"] = c.get("href", "")
        parent += ref
    elif tag == "img":
        parent += _convert_image(c)
    elif tag == "br":
        parent += nodes.raw("", "<br>", format="html")
    elif tag in ("sup",):
        parent += nodes.superscript("", _inline_text(c, md))
    elif tag in ("sub",):
        parent += nodes.subscript("", _inline_text(c, md))
    elif tag in ("span", "abbr", "cite", "small", "u", "s", "mark", "kbd", "var", "time", "q"):
        inline = nodes.inline("", "")
        if c.tag not in ("span",):
            inline["classes"] = [c.tag]
        _convert_inline_children(c, inline, md)
        parent += inline
    else:
        # 不认识的标签（作者在正文里写的 XML 片段、<type_name> 这种）或行内位置的块级标签：
        # 按字面文字保留，不能像浏览器那样把它当标签吞掉
        parent += nodes.Text(_unstash(_element_html(c, md), md))


def _inline_text(c, md: markdown.Markdown) -> str:
    return _unstash("".join(c.itertext()), md)


def _convert_image(c) -> nodes.image:
    img = nodes.image(uri=c.get("src", ""))
    if c.get("alt"):
        img["alt"] = c.get("alt")
    for k in ("width", "height", "title", "align"):
        if c.get(k):
            img[k] = c.get(k)
    return img


def _element_html(el, md: markdown.Markdown) -> str:
    def build(e):
        attrs = "".join(f' {k}="{_htmlmod.escape(v, quote=True)}"' for k, v in e.attrib.items())
        inner = _unstash(e.text or "", md)
        for ch in e:
            inner += build(ch) + _unstash(ch.tail or "", md)
        return f"<{e.tag}{attrs}>{inner}</{e.tag}>"
    return build(el)


def _math_to_nodes(text: str) -> list[nodes.Node]:
    raw = text.strip()
    if raw.startswith("$$") and raw.endswith("$$"):
        return [nodes.math_block("", raw[2:-2].strip())]
    if raw.startswith("\\[") and raw.endswith("\\]"):
        return [nodes.math_block("", raw[2:-2].strip())]
    if raw.startswith("\\(") and raw.endswith("\\)"):
        return [nodes.math("", raw[2:-2].strip())]
    if raw.startswith("$") and raw.endswith("$"):
        return [nodes.math("", raw[1:-1].strip())]
    m = re.match(r"\\begin\{(\w+\*?)\}([\s\S]*?)\\end\{\1\}", raw)
    if m:
        return [nodes.math_block("", raw)]
    return [nodes.Text(raw)]


def resolve_math_placeholders(tree: nodes.document) -> None:
    """把行内文本里的数学占位符换成 math 节点（read_md_tree 之后调用）。"""
    store: dict[str, str] = getattr(tree, "_math_store", {}) or {}
    if not store:
        return
    for parent in list(tree.findall(nodes.TextElement)):
        for i, child in enumerate(list(parent.children)):
            if not isinstance(child, nodes.Text):
                continue
            s = str(child)
            if _MATH_TOKEN_PREFIX not in s:
                continue
            parts = re.split(f"({_MATH_TOKEN_RE.pattern})", s)
            new: list[nodes.Node] = []
            for part in parts:
                if part in store:
                    new.extend(_math_to_nodes(store[part]))
                elif part:
                    new.append(nodes.Text(part))
            idx = parent.index(child)
            parent.remove(child)
            for k, n in enumerate(new):
                parent.insert(idx + k, n)


# ---------------------------------------------------------------------------
# 工程索引：解析跨笔记链接要的数据
# ---------------------------------------------------------------------------

@dataclass
class ProjectIndex:
    root: Path
    files: list[FileInfo]
    notes: dict[str, FileInfo]           # 相对路径（posix）-> FileInfo
    labels: dict[str, str]               # label -> path.html#anchor
    label_titles: dict[str, str]
    ref_targets: dict[str, dict[str, list[dict]]]
    doc_titles: dict[str, str]           # path.html -> 文档标题
    grep_search: object | None = None


def prepare_index(project_root: Path) -> ProjectIndex:
    root = Path(project_root).resolve()
    files = scan_directory(root)
    labels, candidates = extract_labels(root, files, with_candidates=True)
    label_titles = extract_label_titles(root, files)
    from notemanager.indexer import (
        extract_dtags_from_sources,
        extract_rst_index_directives,
        extract_rst_title_index_roles,
    )
    rst_index_dirs = extract_rst_index_directives(files)
    rst_title_index_roles = extract_rst_title_index_roles(files)
    dtags = extract_dtags_from_sources(files)
    bodies = _load_bodies(root, files)
    documents = [
        {"path": str(fi.rel_path.with_suffix(".html")), "source_path": str(fi.rel_path), "body": bodies[str(fi.rel_path)]}
        for fi in files
    ]
    ref_targets = collect_ref_targets(
        documents, rst_index_dirs=rst_index_dirs, rst_title_index_roles=rst_title_index_roles, dtags_per_doc=dtags,
    )
    doc_titles: dict[str, str] = {}
    for doc in documents:
        m = _REF_DOC_TITLE_RE.search(doc["body"])
        t = _normalize_heading_title(m.group(2)) if m else ""
        if not t:
            # 没有文档标题的页面（或 md 页）：第一个 h1 当标题
            m = re.search(r"<h1[^>]*>(.*?)</h1>", doc["body"], re.S)
            t = _normalize_heading_title(m.group(1)) if m else ""
        if t:
            doc_titles[doc["path"]] = t
    idx = ProjectIndex(
        root=root, files=files,
        notes={fi.rel_path.as_posix(): fi for fi in files},
        labels=labels, label_titles=label_titles, ref_targets=ref_targets, doc_titles=doc_titles,
    )
    idx.grep_search = _make_grep_search(files, root)
    idx._label_candidates = candidates  # type: ignore[attr-defined]
    return idx


def _load_bodies(root: Path, files: list[FileInfo]) -> dict[str, str]:
    """各文档已渲染的正文：优先读 daemon 渲染好的页面，没有就现渲染这一篇。"""
    from notemanager.index_body import extract_render_panel_inner_html

    html_dir = root / ".NoteManager" / "html"
    bodies: dict[str, str] = {}
    for fi in files:
        key = str(fi.rel_path)
        page = html_dir / fi.rel_path.with_suffix(".html")
        body = None
        try:
            if page.is_file():
                page_text = page.read_text(encoding="utf-8", errors="replace")
                body = extract_render_panel_inner_html(page_text) if 'id="nm-panel-render"' in page_text else page_text
        except OSError:
            body = None
        if body is None:
            try:
                body = _render_file(fi, with_review=False).get("body", "")
            except Exception:
                body = ""
        bodies[key] = body or ""
    return bodies


def find_project_root(note: Path) -> Path:
    """按配置里的工程目录找笔记所属的工程；找不到就把笔记所在目录当工程（索引只覆盖这个目录）。"""
    p = note.resolve()
    dirs: list[str] = []
    try:
        cfg = json.loads((Path.home() / ".NoteManager" / "config.json").read_text(encoding="utf-8"))
        dirs = [str(d) for d in (cfg.get("directories") or [])]
    except Exception:
        dirs = []
    best: Path | None = None
    for d in dirs:
        try:
            root = Path(d).expanduser().resolve()
            p.relative_to(root)
        except Exception:
            continue
        if best is None or len(root.parts) > len(best.parts):
            best = root
    return best if best is not None else p.parent


# ---------------------------------------------------------------------------
# 树上处理：删内部设施、改写链接、收集图片
# ---------------------------------------------------------------------------

class _Context:
    def __init__(self, project_root: Path, note_path: Path, index: ProjectIndex, options: ConvertOptions, staging: Path):
        self.project_root = project_root
        self.note_path = note_path
        self.index = index
        self.options = options
        self.staging = staging
        self.files_dir = f"{note_path.stem}_files"
        self.report: list[ReportEntry] = []
        self.link_notes: list[str] = []      # 文末说明：引用到的笔记标题
        self.link_files: list[str] = []      # 文末说明：引用到的工程内文件
        self.link_unresolved: list[str] = []
        self._dropped_widths: list[str] = []    # md 目标丢掉的图片宽度（GFM 没有宽度语法）
        self._image_map: dict[str, str] = {}   # 原绝对路径 -> 输出相对地址
        self._image_names: dict[str, str] = {}  # 输出文件名 -> 内容散列


def drop_internal(tree: nodes.document, ctx: _Context) -> None:
    """删掉内部设施：标签、索引词、标签列表、注释、系统消息、锚点、文档信息头、空段落。"""
    counts: dict[str, int] = {}

    def bump(name):
        counts[name] = counts.get(name, 0) + 1

    for sm in list(tree.findall(nodes.system_message)):
        if sm.parent is None:
            continue
        first_line = sm.astext().strip().split("\n")[0][:120] if sm.astext().strip() else ""
        raw_blocks = list(sm.findall(nodes.literal_block))
        if raw_blocks:
            # docutils 解析不了的构造（不认识的指令等）把原文放在错误节点里：按代码块保留，不丢
            idx = sm.parent.index(sm)
            sm.parent.remove(sm)
            for k, lb in enumerate(raw_blocks):
                sm.parent.insert(idx + k, nodes.literal_block(lb.astext(), lb.astext()))
            ctx.report.append(ReportEntry("warning", i18n.t("convert.rpt.unknown_construct", line=first_line)))
        else:
            try:
                level = int(sm.get("level", 0))
            except (TypeError, ValueError):
                level = 0
            if level >= 3:
                ctx.report.append(ReportEntry("warning", i18n.t("convert.rpt.parse_error", line=first_line)))
            if sm.parent is not None:
                sm.parent.remove(sm)
        bump(i18n.t("convert.item.sys_msg"))
    for cls, label in (
        (nodes.comment, i18n.t("convert.item.comment")), (nodes.pending, "pending"),
        (nodes.target, i18n.t("convert.item.target")), (nodes.meta, "meta"),
        (nodes.substitution_definition, i18n.t("convert.item.subst_def")),
    ):
        for n in list(tree.findall(cls)):
            if n.parent is not None:
                n.parent.remove(n)
                bump(label)
    for n in list(tree.findall(nodes.docinfo)):
        if ctx.options.keep_docinfo:
            continue
        if n.parent is not None:
            n.parent.remove(n)
            bump(i18n.t("convert.item.docinfo"))
    for n in list(tree.findall(nodes.inline)):
        if set(n.get("classes") or []) & _INTERNAL_INLINE_CLASSES:
            if n.parent is not None:
                n.parent.replace(n, nodes.Text(""))
                bump(i18n.t("convert.item.dtag" if "dtag" in n["classes"] else "convert.item.index_term"))
    for n in list(tree.findall(nodes.container)):
        if set(n.get("classes") or []) & _INTERNAL_CLASS_CONTAINERS:
            if n.parent is not None:
                n.parent.remove(n)
                bump(i18n.t("convert.item.tag_list"))
    # 删掉节点后留下的空段落
    for p in list(tree.findall(nodes.paragraph)):
        if p.parent is not None and not p.astext().strip() and not any(
            isinstance(c, (nodes.image, nodes.reference)) for c in p.children
        ):
            p.parent.remove(p)
    for name, count in counts.items():
        ctx.report.append(ReportEntry("dropped", i18n.t("convert.rpt.item_count", name=name, count=count)))


def _resolve_label(label: str, index: ProjectIndex) -> tuple[str | None, str | None, int]:
    """按 HTML 构建解析 :ref: 的顺序：显式 label > label: 前缀 > 四类目标 > grep。返回 (标题, 路径, 候选数)。"""
    label = label.strip()
    raw_label = label
    if label.lower().startswith("label:"):
        label = label.split(":", 1)[1].strip()
    if not label.lower().startswith(tuple(k + ":" for k in _LINK_KINDS)):
        choices = list(getattr(index, "_label_candidates", {}).get(label) or [])
        target = choices[-1] if choices else index.labels.get(label)
        if target:
            title = index.label_titles.get(label) or Path(target.partition("#")[0]).with_suffix("").name
            return title, target, max(1, len(choices))
    if label.lower().startswith("grep:"):
        pattern = label.split(":", 1)[1].strip()
        if not pattern or index.grep_search is None:
            return None, None, 0
        hits, err = index.grep_search(pattern)
        if err or not hits:
            return None, None, 0
        return _note_title_for_path(hits[0]["path"], index) or hits[0].get("title"), hits[0]["path"], len(hits)
    kind, cands = _free_ref_candidates(label, index.ref_targets)
    if kind and cands:
        first = cands[0]
        # 标签、索引词、文件名、正文命中：说明里写目标笔记的标题；章节引用写章节标题
        title = first.get("title") or label
        if kind != "chapter":
            title = _note_title_for_path(first.get("path", ""), index) or title
        return title, first.get("path"), len(cands)
    return None, None, 0


def _note_title_for_path(target: str, index: ProjectIndex) -> str | None:
    html_path = target.partition("#")[0]
    title = index.doc_titles.get(html_path)
    if title:
        return title
    src = Path(html_path).with_suffix("")
    for fi in index.files:
        if fi.rel_path.with_suffix("").as_posix() == src.as_posix():
            return src.name
    return None


def _source_name(target: str, index: ProjectIndex) -> str:
    """报告里写源文件名（b.rst#lbl），而不是页面的 html 名。"""
    html_path = target.partition("#")[0]
    anchor = target.partition("#")[2]
    for fi in index.files:
        if fi.rel_path.with_suffix(".html").as_posix() == html_path:
            return fi.rel_path.as_posix() + (f"#{anchor}" if anchor else "")
    return Path(target).name


def _find_note_by_link(uri: str, ctx: _Context) -> tuple[Path | None, str | None]:
    """相对链接的目标是不是工程里的笔记；返回 (笔记路径, html 路径)。uri 已解码、去掉锚点。"""
    path_part = uri
    if not path_part:
        return None, None
    target = (ctx.note_path.parent / path_part).resolve()
    suffix = target.suffix.lower()
    candidates: list[Path] = []
    if suffix == ".html":
        stem = target.with_suffix("")
        candidates = [stem.with_suffix(e) for e in NOTE_EXTS + (".txt",)]
    elif suffix in NOTE_EXTS + (".txt",):
        candidates = [target]
    for c in candidates:
        try:
            rel = c.relative_to(ctx.project_root)
        except ValueError:
            return None, None
        fi = ctx.index.notes.get(rel.as_posix())
        if fi is not None:
            return c, rel.with_suffix(".html").as_posix()
    return None, None


_L_ANCHOR_RE = re.compile(r"#L(\d+)(?:-L?(\d+))?$")


def rewrite_links(tree: nodes.document, ctx: _Context) -> None:
    """跨笔记链接改成「笔记标题」文字，并记进文末说明；工程内其它文件的链接改成文字加行号说明。

    作者自己写的链接文字保留，只有自动标题（NoteManager 渲染时才填标题的那些）换成「笔记标题」。
    """
    from notemanager import i18n

    options = ctx.options
    inline_suffix = i18n.t("convert.link.inline_suffix") if options.links == "inline" else ""
    name_variants_cache: dict[str, set[str]] = {}

    def replace_text(ref: nodes.reference, text: str) -> None:
        if ref.parent is not None:
            ref.parent.replace(ref, nodes.Text(text))

    for ref in list(tree.findall(nodes.reference)):
        if ref.parent is None:
            continue
        shown = ref.astext().strip()
        auto = any(c.startswith("nm-") for c in (ref.get("classes") or []))
        refuri = str(ref.get("refuri") or "")
        title = target = None
        candidates = 0
        if not refuri:
            continue
        if refuri.startswith("#docrel-"):
            # toctree 条目：相对当前笔记目录的 docname（可能不带扩展名、可能是一个目录）
            rel = refuri[len("#docrel-"):]
            note_path, html = _resolve_docname(rel, ctx)
            if note_path is not None:
                target = html
                title = _note_title_for_path(html, ctx.index) or note_path.stem
                variants = {rel, Path(rel).name, Path(rel).with_suffix("").name}
                auto = shown in variants or not shown
            else:
                title = None
        elif refuri.startswith("#ref-"):
            title, target, candidates = _resolve_label(refuri[len("#ref-"):], ctx.index)
        elif refuri.startswith("#doc-"):
            doc = refuri[len("#doc-"):]
            target = Path(doc).with_suffix(".html").as_posix()
            title = _note_title_for_path(target, ctx.index) or Path(doc).name
            auto = True
        elif refuri.lower().startswith(tuple(k + ":" for k in _LINK_KINDS)):
            title, target, candidates = _resolve_label(refuri, ctx.index)
        elif "://" in refuri or refuri.startswith(("mailto:", "data:", "#")):
            continue
        else:
            path_part = unquote(refuri.partition("#")[0].split("?", 1)[0])
            note_path, html = _find_note_by_link(path_part, ctx)
            if note_path is not None:
                target = html
                title = _note_title_for_path(html, ctx.index) or note_path.stem
                variants = {path_part, Path(path_part).name, Path(path_part).with_suffix("").name,
                            Path(path_part).with_suffix(".html").name}
                auto = shown in variants or not shown
            else:
                local = (ctx.note_path.parent / path_part).resolve()
                m = _L_ANCHOR_RE.search(refuri)
                if local.is_file() and m:
                    a, b = m.group(1), m.group(2)
                    rng = i18n.t("convert.link.line_single", a=a) if not b else i18n.t("convert.link.line_range", a=a, b=b)
                    try:
                        rel = local.relative_to(ctx.project_root).as_posix()
                    except ValueError:
                        rel = local.name
                    replace_text(ref, i18n.t("convert.link.file_text", label=shown or local.name, rel=rel, rng=rng))
                    ctx.link_files.append(i18n.t("convert.link.file_ref", rel=rel, rng=rng))
                    ctx.report.append(ReportEntry("link", i18n.t("convert.rpt.link_file", shown=shown, rel=rel, rng=rng)))
                continue
        if title is None:
            replace_text(ref, shown)
            ctx.link_unresolved.append(shown)
            ctx.report.append(ReportEntry("link", i18n.t("convert.rpt.link_unresolved", shown=shown)))
            continue
        text = i18n.t("convert.link.quoted_title", title=title) if auto else shown
        replace_text(ref, f"{text}{inline_suffix}")
        ctx.link_notes.append(str(title))
        desc = i18n.t(
            "convert.rpt.link_note",
            shown=shown or title,
            title=title,
            src=_source_name(str(target), ctx.index),
        )
        if candidates > 1:
            desc += i18n.t("convert.rpt.link_candidates", count=candidates)
        ctx.report.append(ReportEntry("link", desc))
    # toctree 容器 → 普通无序列表（条目和标题行都是普通内容，链接上面已经处理）
    for c in list(tree.findall(nodes.container)):
        if not (set(c.get("classes") or []) & {"toctree"}) or c.parent is None:
            continue
        existing = next(
            (x for x in c.children if isinstance(x, (nodes.bullet_list, nodes.enumerated_list))), None
        )
        lst = existing if existing is not None else nodes.bullet_list()
        if existing is None:
            for item in c.children:
                if isinstance(item, nodes.list_item):
                    lst += item
        # 容器里除列表外还有 caption（rubric）时，把它留在列表前面
        extra = [x for x in c.children if x is not existing and not isinstance(x, nodes.list_item)]
        parent = c.parent
        idx = parent.index(c)
        parent.remove(c)
        pos = idx
        for x in extra:
            parent.insert(pos, x)
            pos += 1
        parent.insert(pos, lst)


def _compose_annotated_svg(image_path: Path, overlay_text: str) -> tuple[str | None, str | None]:
    """把标注层和底图合成一个独立 SVG（和 daemon 的 export_annotated_svg 同一格式）。"""
    from notemanager import i18n

    try:
        ann_root = ET.fromstring(overlay_text)
    except ET.ParseError as e:
        return None, i18n.t("convert.err.ann_svg_parse", err=e)
    view_box = (ann_root.get("viewBox") or "").strip()
    parts = view_box.replace(",", " ").split()
    if len(parts) != 4:
        return None, i18n.t("convert.err.ann_no_viewbox")
    try:
        width, height = float(parts[2]), float(parts[3])
    except ValueError:
        return None, i18n.t("convert.err.ann_bad_viewbox")
    if width <= 0 or height <= 0:
        return None, i18n.t("convert.err.ann_bad_size")
    mime = mimetypes.guess_type(image_path.name)[0] or "application/octet-stream"
    if not mime.startswith("image/"):
        return None, i18n.t("convert.err.bad_img_type")
    try:
        data = base64.b64encode(image_path.read_bytes()).decode("ascii")
    except OSError as e:
        return None, i18n.t("convert.err.read_img", err=e)
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    inner = "".join(ET.tostring(child, encoding="unicode") for child in ann_root)
    from xml.sax.saxutils import escape as xml_escape
    out = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="{xml_escape(view_box)}" width="{width:g}" height="{height:g}">\n'
        f'<image x="0" y="0" width="{width:g}" height="{height:g}" '
        'preserveAspectRatio="none" '
        f'href="data:{mime};base64,{data}"/>\n'
        f'<g>{inner}</g>\n</svg>\n'
    )
    return out, None


MERMAID_RENDER_TIMEOUT = 120.0     # 一次转换里所有 mermaid 图共用一次浏览器启动


def render_mermaid_diagrams(tree: nodes.document, ctx: _Context) -> None:
    """把 mermaid 块画成静态图片（接收方不一定能渲染 mermaid）。

    图片写进 ``<笔记名>_files/``，块替换成引用它的 image 节点；渲染失败（没有渲染器、
    图表语法错）时保留代码块，并在报告里说明原因——不静默丢图，也不假装画过。
    """
    if ctx.options.static_images == "off":
        return
    def is_mermaid(lb: nodes.literal_block) -> bool:
        # docutils 的 code-block 把语言名放在 classes 里，md 一侧放在 language 属性里
        names = {str(lb.get("language") or "").lower()}
        names.update(str(c).lower() for c in (lb.get("classes") or []))
        return "mermaid" in names and bool(lb.astext().strip())

    blocks = [lb for lb in tree.findall(nodes.literal_block) if is_mermaid(lb)]
    if not blocks:
        return
    from notemanager.static_render import render_mermaid_svg, render_svg_to_png

    from notemanager import i18n

    rendered = render_mermaid_svg([lb.astext() for lb in blocks], timeout=MERMAID_RENDER_TIMEOUT)
    files_dir = ctx.staging / ctx.files_dir
    want_png = ctx.options.static_images == "png"
    for idx, (block, (svg, err)) in enumerate(zip(blocks, rendered), 1):
        if not svg:
            ctx.report.append(ReportEntry(
                "warning",
                i18n.t("convert.rpt.mermaid_kept_code", idx=idx, err=err),
            ))
            continue
        files_dir.mkdir(parents=True, exist_ok=True)
        name = f"mermaid-{idx}.svg"
        (files_dir / name).write_text(svg, encoding="utf-8")
        rel = f"{ctx.files_dir}/{name}"
        if want_png:
            png_name = f"mermaid-{idx}.png"
            png_err = render_svg_to_png(svg, files_dir / png_name)
            if png_err:
                ctx.report.append(ReportEntry(
                    "warning", i18n.t("convert.rpt.mermaid_fallback_svg", idx=idx, err=png_err),
                ))
            else:
                try:
                    (files_dir / name).unlink()      # 已经有 PNG，中间的 SVG 不用留在包里
                except OSError:
                    pass
                rel = f"{ctx.files_dir}/{png_name}"
                name = png_name
        image = nodes.image(uri=rel, alt=i18n.t("convert.img.mermaid_alt", idx=idx))
        block.parent.replace(block, image) if block.parent is not None else None
        ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.mermaid_ok", idx=idx, name=name)))


def render_drawio_diagrams(tree: nodes.document, ctx: _Context) -> None:
    """把 .drawio 图渲染成静态图片（接收方不一定认 drawio 源文件）。

    优先级：旁边用户导出的 ``.drawio.png`` / ``.drawio.svg`` > 用页面同一个渲染器
    （drawio-viewer-static.min.js，走无头 Chromium）画出来 > 原样拷贝 + 报告提示。
    """
    pending: list[nodes.image] = []
    for img in tree.findall(nodes.image):
        uri = str(img.get("uri") or "")
        if not uri.lower().endswith(".drawio") or "://" in uri or uri.startswith("data:"):
            continue
        src = (ctx.note_path.parent / unquote(uri.split("?", 1)[0])).resolve()
        if not src.is_file():
            continue
        if any(src.with_name(src.name + ext).is_file() for ext in (".png", ".svg")):
            continue        # 用户导出过，交给 collect_images 用那张图
        pending.append(img)
    if not pending or ctx.options.static_images == "off":
        return

    from notemanager.static_render import render_drawio_svg, render_svg_to_png

    xmls: list[str] = []
    for img in pending:
        src = (ctx.note_path.parent / unquote(str(img["uri"]).split("?", 1)[0])).resolve()
        try:
            xmls.append(src.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            xmls.append("")
    from notemanager import i18n

    rendered = render_drawio_svg(xmls)
    files_dir = ctx.staging / ctx.files_dir
    want_png = ctx.options.static_images in ("auto", "png")
    for idx, (img, (svg, err)) in enumerate(zip(pending, rendered), 1):
        source = (ctx.note_path.parent / unquote(str(img["uri"]).split("?", 1)[0])).resolve()
        if not svg:
            ctx.report.append(ReportEntry(
                "warning", i18n.t("convert.rpt.drawio_kept", src=source.name, err=err),
            ))
            continue
        files_dir.mkdir(parents=True, exist_ok=True)
        name = f"{source.stem}.svg"
        (files_dir / name).write_text(svg, encoding="utf-8")
        rel = f"{ctx.files_dir}/{name}"
        if want_png:
            png_name = f"{source.stem}.png"
            png_err = render_svg_to_png(svg, files_dir / png_name)
            if png_err:
                ctx.report.append(ReportEntry(
                    "warning", i18n.t("convert.rpt.drawio_fallback_svg", src=source.name, err=png_err),
                ))
            else:
                try:
                    (files_dir / name).unlink()
                except OSError:
                    pass
                rel = f"{ctx.files_dir}/{png_name}"
                name = png_name
        # drawio 图也可能带标注层（.drawio.ann.svg）：合并成一张图，否则标注在接收方那边丢了
        sidecar = source.with_name(source.name + ".ann.svg")
        annotated = False
        if sidecar.is_file():
            if not rel.endswith(".png"):
                png_name = f"{source.stem}.png"
                if render_svg_to_png(svg, files_dir / png_name) is None:
                    rel, name = f"{ctx.files_dir}/{png_name}", png_name
            merged, merge_err = _compose_annotated_svg(
                files_dir / Path(rel).name, sidecar.read_text(encoding="utf-8", errors="replace"),
            )
            composed_name = f"{source.stem}.annotated.png"
            if merge_err:
                ctx.report.append(ReportEntry("warning", i18n.t("convert.rpt.ann_merge_failed", src=source.name, err=merge_err)))
            elif render_svg_to_png(merged, files_dir / composed_name) is None:
                try:
                    (files_dir / Path(rel).name).unlink()
                except OSError:
                    pass
                rel, name = f"{ctx.files_dir}/{composed_name}", composed_name
                annotated = True
                ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.ann_arrow", src=source.name, out=composed_name)))
        img["uri"] = rel
        img["alt"] = img.get("alt") or source.stem
        if not annotated:
            ctx.report.append(ReportEntry("image", f"{source.name} → {name}"))


def collect_images(tree: nodes.document, ctx: _Context) -> None:
    """把引用到的图片拷进输出目录并改写地址；标注层合成独立 SVG；drawio 找用户导出的图。"""
    from notemanager import i18n

    files_dir = ctx.staging / ctx.files_dir
    for img in list(tree.findall(nodes.image)):
        uri = str(img.get("uri") or "")
        if not uri or "://" in uri or uri.startswith("data:"):
            continue
        if uri.startswith(ctx.files_dir + "/"):
            continue        # 转换过程中自己生成的图片（mermaid 图、标注图），已经在输出目录里了
        src = (ctx.note_path.parent / unquote(uri.split("?", 1)[0])).resolve()
        try:
            src.relative_to(ctx.project_root)
        except ValueError:
            pass
        if not src.is_file():
            ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.img_missing", uri=uri)))
            continue
        if src.suffix.lower() == ".drawio":
            # drawio 文档的约定：旁边有用户导出的 .drawio.png / .drawio.svg 就用它；
            # 没有导出、也没能渲染成图片时，才原样拷源文件并提示
            exported = next((c for c in (src.with_name(src.name + ".png"), src.with_name(src.name + ".svg")) if c.is_file()), None)
            if exported is not None:
                ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.drawio_used_exported", src=src.name, exported=exported.name)))
                src = exported
            else:
                ctx.report.append(ReportEntry("warning", i18n.t("convert.rpt.drawio_raw_warn", src=src.name)))
        rel = _stage_image(src, ctx, files_dir, report=ctx.report)
        if rel is None:
            continue
        if img.get("width") and ctx.options.to == "md":
            ctx._dropped_widths.append(str(img["width"]))
        sidecar = src.with_name(src.name + ".ann.svg")
        if sidecar.is_file() and src.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"):
            svg, err = _compose_annotated_svg(src, sidecar.read_text(encoding="utf-8", errors="replace"))
            if err:
                ctx.report.append(ReportEntry("warning", i18n.t("convert.rpt.ann_merge_failed", src=src.name, err=err)))
            else:
                name = f"{Path(rel).stem}.annotated.svg"
                (files_dir / name).write_text(svg, encoding="utf-8")
                rel = f"{ctx.files_dir}/{name}"
                ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.ann_merged", src=src.name, out=name)))
                # 标注图默认再光栅化成一张普通 PNG：接收方不认 SVG 叠加层时也能直接看
                if ctx.options.static_images in ("auto", "png"):
                    from notemanager.static_render import render_svg_to_png

                    png_name = f"{Path(rel).stem}.png"
                    png_err = render_svg_to_png(svg, files_dir / png_name)
                    if png_err:
                        if ctx.options.static_images == "png":
                            ctx.report.append(ReportEntry(
                                "warning", i18n.t("convert.rpt.ann_png_fallback", src=src.name, err=png_err),
                            ))
                    else:
                        # 已经有 PNG 了，中间产物 SVG 不用再留在包里
                        try:
                            (files_dir / name).unlink()
                        except OSError:
                            pass
                        rel = f"{ctx.files_dir}/{png_name}"
                        ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.ann_to_png", src=src.name, out=png_name)))
        img["uri"] = rel


def _stage_image(src: Path, ctx: _Context, files_dir: Path, *, report: list[ReportEntry]) -> str | None:
    key = str(src)
    if key in ctx._image_map:
        return ctx._image_map[key]
    files_dir.mkdir(parents=True, exist_ok=True)
    data = src.read_bytes()
    digest = hashlib.sha1(data).hexdigest()
    name = src.name
    if name in ctx._image_names and ctx._image_names[name] != digest:
        name = f"{src.stem}-{digest[:8]}{src.suffix}"
    ctx._image_names[name] = digest
    (files_dir / name).write_bytes(data)
    rel = f"{ctx.files_dir}/{name}"
    ctx._image_map[key] = rel
    report.append(ReportEntry("image", f"{src.relative_to(ctx.project_root) if _under(src, ctx.project_root) else src.name} → {rel}"))
    return rel


def _under(p: Path, root: Path) -> bool:
    try:
        p.relative_to(root)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# 写出器
# ---------------------------------------------------------------------------

class _Writer:
    """公共部分：块列表拼装、兜底登记、文末说明块。"""

    def __init__(self, ctx: _Context | None = None):
        self.ctx = ctx
        self.fb: list[str] = []

    def fallback(self, node: nodes.Node) -> str:
        from notemanager import i18n

        name = type(node).__name__
        self.fb.append(name)
        if self.ctx is not None:
            self.ctx.report.append(ReportEntry("fallback", i18n.t("convert.rpt.node_raw_fallback", name=name)))
        return self._raw_fallback(node)

    def _raw_fallback(self, node: nodes.Node) -> str:  # 由子类实现
        raise NotImplementedError

    def write(self, tree: nodes.document, *, with_foot: bool = True) -> str:
        self.prepare(tree)
        blocks = [b for b in self.blocks(tree) if b.strip()]
        # rst 不允许文档或章节以分隔线开头（md 的 --- 紧跟标题时就是这样）
        cleaned = []
        for b in blocks:
            if b.strip() == "----" and cleaned and _is_title_block(cleaned[-1]):
                continue
            cleaned.append(b)
        blocks = cleaned
        text = "\n\n".join(blocks) + "\n"
        if with_foot and self.ctx is not None:
            foot = self.foot_block(self.ctx)
            if foot:
                text += "\n" + foot
        return text

    def prepare(self, tree: nodes.document) -> None:
        pass

    def foot_block(self, ctx: _Context) -> str:
        from notemanager import i18n

        is_en = i18n.get_language() == "en"
        notes: list[str] = []
        for t in ctx.link_notes:
            if t and t not in notes:
                notes.append(t)
        parts = []
        if notes:
            formatted_notes = ", ".join(f'"{t}"' for t in notes) if is_en else "".join(f"《{t}》" for t in notes)
            parts.append(i18n.t("convert.foot.notes", notes=formatted_notes))
        if ctx.link_files:
            sep = ", " if is_en else "、"
            parts.append(i18n.t("convert.foot.files", files=sep.join(dict.fromkeys(ctx.link_files))))
        if ctx.link_unresolved:
            sep = ", " if is_en else "、"
            formatted_unres = sep.join(f'"{t}"' if is_en else f"「{t}」" for t in dict.fromkeys(ctx.link_unresolved))
            parts.append(i18n.t("convert.foot.unresolved", items=formatted_unres))
        if not parts:
            return ""
        joiner = " " if is_en else ""
        return self._foot(joiner.join(p.strip() for p in parts) if is_en else "".join(parts))

    def _foot(self, text: str) -> str:  # 由子类实现
        raise NotImplementedError


def _cjk(ch: str) -> bool:
    return bool(ch) and bool(_CJK_RE.match(ch))


def _merge_soft_newlines(text: str) -> str:
    """段落里的软换行：接缝任一侧是中文就不留空格，西文接西文留一个空格（同 postproc 的规则）。"""
    if "\n" not in text:
        return text
    out = []
    for i, ch in enumerate(text):
        if ch != "\n":
            out.append(ch)
            continue
        j = i - 1
        while j >= 0 and text[j] in " \t\n":
            j -= 1
        k = i + 1
        while k < len(text) and text[k] in " \t\n":
            k += 1
        prev = text[j] if j >= 0 else ""
        nxt = text[k] if k < len(text) else ""
        if prev and nxt and (_cjk(prev) or _cjk(nxt)):
            continue
        out.append(" ")
    return "".join(out)


_LINK_LIKE_RE = re.compile(r"\[([^\]\n]*)\](?=[\(\[:])")
_NUM_LIST_START_RE = re.compile(r"^\d{1,9}[.)](?=\s)")


def _intraword(text: str, i: int) -> bool:
    """位置 i 的字符两侧都是字母数字（或 CJK）：词中。"""
    def alnum(c):
        return bool(c) and (c.isalnum() or "\u4e00" <= c <= "\u9fff")
    return alnum(text[i - 1] if i > 0 else "") and alnum(text[i + 1] if i + 1 < len(text) else "")


def _escape_line_start(text: str) -> str:
    """段首是 md 的块级记号（# 标题、> 引用、- + 列表、1. 列表）时转义。
    # 不论后面有没有空格都转义：Python-Markdown 把 #foo 也当标题。"""
    if not text:
        return text
    if text[0] in "#>":
        return "\\" + text
    if text[0] in "+-" and len(text) > 1 and text[1].isspace():
        return "\\" + text
    m = _NUM_LIST_START_RE.match(text)
    if m:
        return text[: len(m.group(0)) - 1] + "\\" + text[len(m.group(0)) - 1:]
    return text


_INTENDED_STRONG_RE = re.compile(r"(?<!\\)\\\*\\\*(?=\S)([^*\n]+?)(?<=\S)\\\*\\\*")
_INTENDED_EM_RE = re.compile(r"(?<!\\)\\\*(?=\S)([^*\n]+?)(?<=\S)\\\*")


def _preserve_intended_emphasis(escaped: str) -> str:
    """作者按 markdown 习惯写的 **强调**：docutils 紧贴中文时不认（NM 页面上也显示成字面），
    但 GFM 认。转出的 md 里把这类成对的星号还原，让对方看到粗体/斜体；其余星号照旧转义。"""
    escaped = _INTENDED_STRONG_RE.sub(lambda m: "**" + m.group(1) + "**", escaped)
    escaped = _INTENDED_EM_RE.sub(lambda m: "*" + m.group(1) + "*", escaped)
    return escaped


def _neutralize_links(text: str) -> str:
    """正文里碰巧像链接写法的方括号（[x](…、[x]: …、[x][y]）会变成链接：这类方括号写成实体。
    不用 \\[ 转义，因为 \\[x\\] 在 NoteManager 的 md 渲染里是 LaTeX 公式定界符；实体在两边都是字面方括号。"""
    return _LINK_LIKE_RE.sub(lambda m: "&#91;" + m.group(1) + "&#93;", text)


def _clean_uri(uri: str) -> str:
    """源文件里写坏的地址（`url <`http://…>`_ 把反引号带进了地址）：去掉反引号和首尾空白。"""
    return uri.strip().strip("`").strip() if uri else uri


def _slug(text: str) -> str:
    """GFM 的标题锚点：小写、去掉标点、空格改 -。"""
    s = re.sub(r"[^\w\- ]", "", text.strip().lower(), flags=re.UNICODE)
    return s.replace(" ", "-")


class MdWriter(_Writer):
    def _raw_fallback(self, node: nodes.Node) -> str:
        if isinstance(node, nodes.table):
            return self._html_table(node)
        text = node.astext() if isinstance(node, nodes.Element) else str(node)
        if isinstance(node, nodes.raw):
            return str(node.astext())
        return "```\n" + text.strip("\n") + "\n```"

    def _foot(self, text: str) -> str:
        return "---\n\n" + text + "\n"

    # ---- 块级 ----
    def blocks(self, node: nodes.Element) -> list[str]:
        out: list[str] = []
        for child in node.children:
            out.extend(self.block(child))
        return out

    def block(self, n: nodes.Node) -> list[str]:
        if isinstance(n, nodes.Text):
            return [self.esc(str(n))] if str(n).strip() else []
        m = getattr(self, "b_" + type(n).__name__, None)
        if m is None:
            return [self.fallback(n)]
        return m(n)

    def b_section(self, n): return self.blocks(n)
    def b_container(self, n): return self.blocks(n)
    def b_compound(self, n): return self.blocks(n)

    def b_title(self, n):
        depth = 1
        p = n.parent
        while isinstance(p, nodes.section):
            depth += 1
            p = p.parent
        text = self.para(n).strip()
        if not text:
            return []
        return ["#" * min(depth, 6) + " " + text]

    def b_subtitle(self, n):
        return ["*" + self.inline(n).strip() + "*"] if self.inline(n).strip() else []

    def b_paragraph(self, n):
        if len(n.children) == 1 and isinstance(n.children[0], nodes.image):
            return self.image_block(n.children[0])
        text = self.para(n).strip()
        return [text] if text else []

    def b_literal_block(self, n):
        text = n.astext()
        lang = n.get("language") or ""
        if not lang:
            cls = [c for c in (n.get("classes") or []) if c not in ("code", "highlight")]
            lang = cls[0] if cls else ""
        ticks = "```"
        while ticks in text:
            ticks += "`"
        return [f"{ticks}{lang}\n{text.strip(chr(10))}\n{ticks}"]

    b_doctest_block = b_literal_block

    def b_transition(self, n): return ["---"]

    def b_block_quote(self, n):
        return [self._quote(self.blocks(n))]

    b_epigraph = b_block_quote
    b_highlights = b_block_quote
    b_pull_quote = b_block_quote

    def b_attribution(self, n):
        return ["—" + self.inline(n).strip()]

    def _quote(self, body: list[str]) -> str:
        lines: list[str] = []
        for i, b in enumerate(body):
            if i:
                lines.append(">")
            lines.extend(("> " + l) if l else ">" for l in b.split("\n"))
        return "\n".join(lines)

    def b_bullet_list(self, n): return [self.list_block(n, ordered=False)]
    def b_enumerated_list(self, n): return [self.list_block(n, ordered=True)]

    def b_list_item(self, n):  # toctree 里的条目：没有列表父节点
        return [self.list_block(_pseudo_list(n), ordered=False)]

    def list_block(self, lst: nodes.Element, *, ordered: bool) -> str:
        out: list[str] = []
        idx = 0
        start = (lst.get("start") or 1) if ordered else 1
        for item in lst.children:
            if not isinstance(item, nodes.list_item):
                out.extend(self.block(item))
                continue
            marker = f"{start + idx}. " if ordered else "- "
            idx += 1
            ind = " " * len(marker)
            sub = [b for b in self.blocks(item) if b.strip()]
            if not sub:
                continue                      # 空条目（源文件里只有 "* "）：不写
            for i, b in enumerate(sub):
                ls = b.split("\n")
                if i == 0:
                    out.append(marker + ls[0])
                    out.extend(ind + l for l in ls[1:])
                else:
                    out.append("")
                    out.extend(ind + l if l else "" for l in ls)
            out.append("")
        while out and out[-1] == "":
            out.pop()
        return "\n".join(out)

    def b_definition_list(self, n):
        out = ["<dl>"]
        for item in n.children:
            if not isinstance(item, nodes.definition_list_item):
                out.extend(self.block(item))
                continue
            for c in item.children:
                if isinstance(c, nodes.term):
                    out.append("  <dt>" + self.html_children(c).strip() + "</dt>")
                elif isinstance(c, nodes.definition):
                    out.append("  <dd>" + self.html_children(c).strip() + "</dd>")
        out.append("</dl>")
        return ["\n".join(out)]

    def html_projection(self, n: nodes.Node) -> str:
        """块级内容压成 HTML 行内：定义列表的 <dt>/<dd> 是原生 HTML，GFM 不处理里面的 markdown，
        所以强调、代码、链接都写成 HTML 标签，嵌套的列表和引用块写成对应的 HTML 块。"""
        h = _htmlmod.escape
        if isinstance(n, nodes.Text):
            return h(str(n).replace("\x00 ", " ").replace("\x00", ""), quote=False)
        if isinstance(n, nodes.emphasis):
            return "<em>" + self.html_children(n) + "</em>"
        if isinstance(n, nodes.strong):
            return "<strong>" + self.html_children(n) + "</strong>"
        if isinstance(n, nodes.literal):
            return "<code>" + h(n.astext(), quote=False) + "</code>"
        if isinstance(n, nodes.reference):
            inner = self.html_children(n)
            uri = _clean_uri(str(n.get("refuri") or ""))
            if uri:
                return f'<a href="{h(uri, quote=True)}">{inner}</a>'
            return inner
        if isinstance(n, nodes.image):
            alt = h(n.get("alt", ""), quote=True)
            extra = f' width="{h(str(n["width"]), quote=True)}"' if n.get("width") else ""
            return f'<img src="{h(str(n.get("uri") or ""), quote=True)}" alt="{alt}"{extra}>'
        if isinstance(n, nodes.math):
            return h("$" + n.astext().strip() + "$", quote=False)
        if isinstance(n, (nodes.footnote_reference, nodes.citation_reference)):
            return h("[" + self.foot_ref_label(n) + "]", quote=False)
        if isinstance(n, nodes.TextElement):
            return self.html_children(n)
        if isinstance(n, (nodes.bullet_list, nodes.enumerated_list)):
            tag = "ul" if isinstance(n, nodes.bullet_list) else "ol"
            items = "".join(f"<li>{self.html_children(item)}</li>" for item in n.children if isinstance(item, nodes.list_item))
            return f"<{tag}>{items}</{tag}>"
        if isinstance(n, nodes.block_quote):
            return "<blockquote>" + self.html_children(n) + "</blockquote>"
        if isinstance(n, nodes.literal_block):
            return "<pre><code>" + h(n.astext().strip("\n"), quote=False) + "</code></pre>"
        if isinstance(n, nodes.table):
            return self._html_table(n)
        if isinstance(n, nodes.title):
            return "<strong>" + self.html_children(n) + "</strong>"
        return h(n.astext(), quote=False)

    def html_children(self, n: nodes.Node) -> str:
        out = []
        for c in n.children:
            if isinstance(c, (nodes.title, nodes.label, nodes.comment, nodes.system_message)):
                continue
            piece = self.html_projection(c)
            if piece:
                out.append(piece)
        return "<br><br>".join(out)

    def b_line_block(self, n):
        lines = []
        for ln in n.findall(nodes.line):
            lines.append(self.para(ln).rstrip() + "  ")
        return ["\n".join(lines)] if lines else []

    def b_rubric(self, n):
        t = self.para(n).strip()
        return ["**" + t + "**"] if t else []

    def b_topic(self, n): return self.admon(n, self._own_title(n))
    b_sidebar = b_topic
    b_admonition = b_topic

    def _own_title(self, n):
        if n.children and isinstance(n.children[0], nodes.title):
            return n.children[0].astext().strip()
        return ""

    def admon(self, n, label: str):
        kids = [c for c in n.children if not (isinstance(c, nodes.title) and c.astext().strip() == label)]
        body = [b for b in self.blocks_from(kids) if b.strip()]
        if not body:
            return []
        lines = []
        if label:
            lines.append("> **" + label + "**")
            lines.append(">")
        for i, b in enumerate(body):
            if i:
                lines.append(">")
            lines.extend(("> " + l) if l else ">" for l in b.split("\n"))
        return ["\n".join(lines)]

    def blocks_from(self, kids):
        out = []
        for c in kids:
            out.extend(self.block(c))
        return out

    def b_caption(self, n):
        t = self.para(n).strip()
        return ["*" + t + "*"] if t else []

    def b_docinfo(self, n):
        lines = []
        for c in n.children:
            if isinstance(c, nodes.authors):
                lines.append("**Authors:** " + "、".join(self.para(a).strip() for a in c.children))
            elif isinstance(c, nodes.field):
                lines.append(f"**{self.para(c[0]).strip()}:** " + " ".join(self.para(x).strip() for x in c[1].children))
            elif isinstance(c, nodes.TextElement):
                lines.append(f"**{type(c).__name__.capitalize()}:** " + self.para(c).strip())
        return ["  \n".join(lines)] if lines else []

    def b_image(self, n): return self.image_block(n)

    def image_block(self, n):
        uri = str(n.get("uri") or "")
        alt = n.get("alt", "")
        return [f"![{self.esc(alt)}]({uri})"]

    def b_figure(self, n):
        out = []
        for c in n.children:
            if isinstance(c, nodes.image):
                out.extend(self.image_block(c))
            else:
                out.extend(self.block(c))
        return ["\n\n".join(out)] if out else []

    def b_math_block(self, n):
        return ["$$\n" + n.astext().strip() + "\n$$"]

    def b_footnote(self, n):
        return [f"[^{self.foot_label(n)}]: " + " ".join(b for c in n.children if not isinstance(c, nodes.label) for b in self.block(c) if b.strip())]

    b_citation = b_footnote

    def b_table(self, n):
        return self.table(n)

    def b_raw(self, n):
        text = str(node_text(n))
        return [text] if text.strip() else []

    def b_label(self, n): return []

    def table(self, n) -> list[str]:
        title = next((c for c in n.children if isinstance(c, nodes.title)), None)
        head_block = ["**" + self.para(title).strip() + "**"] if title is not None and title.astext().strip() else []
        rows: list[list[str]] = []
        n_head = 0
        for part in _table_parts(n):
            if isinstance(part, nodes.thead):
                for row in part.children:
                    rows.append(self.row_cells(row))
                    n_head += 1
            elif isinstance(part, nodes.tbody):
                for row in part.children:
                    rows.append(self.row_cells(row))
        if not rows or not rows[0]:
            return head_block + [self.fallback(n)]
        if any(c is None for r in rows for c in r) or any(len(r) != len(rows[0]) for r in rows):
            self.fb.append("table:span")
            if self.ctx is not None:
                self.ctx.report.append(ReportEntry("fallback", i18n.t("convert.rpt.table_span_html")))
            return head_block + [self._html_table(n)]
        ncols = len(rows[0])
        out = []
        if n_head:
            out.append("| " + " | ".join(rows[0]) + " |")
            out.append("| " + " | ".join(["---"] * ncols) + " |")
            body = rows[n_head:]
        else:
            out.append("| " + " | ".join([""] * ncols) + " |")
            out.append("| " + " | ".join(["---"] * ncols) + " |")
            body = rows
        for r in body:
            out.append("| " + " | ".join(r) + " |")
        return head_block + ["\n".join(out)]

    def row_cells(self, row) -> list[str | None]:
        cells: list[str | None] = []
        for e in row.children:
            if not isinstance(e, nodes.entry):
                continue
            if e.get("morerows") or e.get("morecols"):
                cells.append(None)
                continue
            paras = [c for c in e.children if isinstance(c, nodes.TextElement)]
            if len(paras) != len([c for c in e.children if not isinstance(c, nodes.label)]):
                cells.append(None)
                continue
            cell = "<br>".join(_inline_html(self.para(p).strip()) for p in paras)
            cells.append(cell.replace("|", "\\|").replace("\n", " "))
        return cells

    def _html_table(self, n) -> str:
        def cell(e):
            tag = "th" if isinstance(e.parent.parent, nodes.thead) else "td"
            attrs = ""
            if e.get("morerows"):
                attrs += f' rowspan="{int(e["morerows"]) + 1}"'
            if e.get("morecols"):
                attrs += f' colspan="{int(e["morecols"]) + 1}"'
            paras = [c for c in e.children if isinstance(c, nodes.TextElement) and not isinstance(c, nodes.label)]
            inner = "<br>".join(self.html_projection(p) for p in paras) if paras else self.html_projection(e)
            return f"<{tag}{attrs}>{inner}</{tag}>"
        title = next((c for c in n.children if isinstance(c, nodes.title)), None)
        out = ["<table>"]
        if title is not None and title.astext().strip():
            out.append("<caption>" + _htmlmod.escape(title.astext().strip(), quote=False) + "</caption>")
        for part in _table_parts(n):
            if isinstance(part, nodes.thead):
                out.append("<thead>")
                for row in part.children:
                    out.append("<tr>" + "".join(cell(e) for e in row.children if isinstance(e, nodes.entry)) + "</tr>")
                out.append("</thead>")
            elif isinstance(part, nodes.tbody):
                out.append("<tbody>")
                for row in part.children:
                    out.append("<tr>" + "".join(cell(e) for e in row.children if isinstance(e, nodes.entry)) + "</tr>")
                out.append("</tbody>")
        out.append("</table>")
        return "\n".join(out)

    # ---- 行内 ----
    def inline(self, n: nodes.Node) -> str:
        if isinstance(n, nodes.Text):
            return self.esc(str(n))
        t = type(n).__name__
        m = getattr(self, "i_" + t, None)
        if m is not None:
            return m(n)
        if isinstance(n, nodes.TextElement):
            return "".join(self.inline(c) for c in n.children)
        return self.fallback(n)

    def para(self, n: nodes.Node) -> str:
        """段落级文本：拼软换行、中性化碰巧像链接的方括号和段首的块级记号。"""
        text = _neutralize_links(_merge_soft_newlines(self.inline(n)))
        return _escape_line_start(_preserve_intended_emphasis(text)).replace("\x01", "[").replace("\x02", "]")

    def esc(self, text: str) -> str:
        # docutils 用 NUL 存源文件里的反斜杠转义（\  -> "\x00 "）：这里还原成普通字符再按 md 规则转义
        text = text.replace("\x00 ", " ").replace("\x00", "")
        # 转义 md 行内特殊字符；< 只在像标签或自动链接开头时转成实体（Python-Markdown 不认 \<）
        out = []
        for i, ch in enumerate(text):
            if ch in "*`\\":
                out.append("\\" + ch)
            elif ch == "_" and not _intraword(text, i):
                out.append("\\_")        # 词中的 _ 在 GFM 里不会触发强调，不必转义
            elif ch == "$":
                out.append("\\$")       # GFM 把 $...$ 当公式：正文里的美元符要转义
            elif ch == "<" and re.match(r"<[a-zA-Z/!]", text[i:]):
                out.append("&lt;")
            else:
                out.append(ch)
        return "".join(out)

    def _wrap(self, n, mark: str) -> str:
        inner = "".join(self.inline(c) for c in n.children)
        if not inner.strip():
            return inner
        lead = inner[: len(inner) - len(inner.lstrip())]
        trail = inner[len(inner.rstrip()):]
        return f"{lead}{mark}{inner.strip()}{mark}{trail}"

    def i_emphasis(self, n): return self._wrap(n, "*")
    def i_strong(self, n): return self._wrap(n, "**")
    def i_title_reference(self, n): return self._wrap(n, "*")

    def i_literal(self, n):
        text = n.astext()
        ticks = "`"
        while ticks in text:
            ticks += "`"
        pad = " " if (text.startswith("`") or text.endswith("`") or text != text.strip()) else ""
        return f"{ticks}{pad}{text}{pad}{ticks}"

    i_literal_strong = i_literal
    i_literal_emphasis = i_literal

    def i_math(self, n): return "$" + n.astext().strip() + "$"

    def i_inline(self, n):
        cls = set(n.get("classes") or [])
        if cls & _INTERNAL_INLINE_CLASSES:
            return ""
        inner = "".join(self.inline(c) for c in n.children)
        if cls & {"sup"} or cls == {"superscript"}:
            return f"<sup>{_inline_html(inner)}</sup>"
        if cls & {"sub"}:
            return f"<sub>{_inline_html(inner)}</sub>"
        return inner

    def i_superscript(self, n): return "<sup>" + _inline_html("".join(self.inline(c) for c in n.children)) + "</sup>"
    def i_subscript(self, n): return "<sub>" + _inline_html("".join(self.inline(c) for c in n.children)) + "</sub>"

    def i_reference(self, n):
        text = "".join(self.inline(c) for c in n.children) or n.get("name") or n.get("refname") or ""
        uri = _clean_uri(str(n.get("refuri") or ""))
        if uri:
            if text == uri:
                return "<" + uri + ">"
            return f"\x01{text}\x02({uri})"
        anchor = n.get("refid") or n.get("refname") or ""
        if not anchor:
            return text
        return f"\x01{text}\x02(#{anchor})"

    def i_footnote_reference(self, n): return "\x01^" + self.foot_ref_label(n) + "\x02"
    def i_citation_reference(self, n): return "\x01^" + self.foot_ref_label(n) + "\x02"

    def prepare(self, tree: nodes.document) -> None:
        self._foot_numbers = {}
        for fn in tree.findall(nodes.footnote):
            self.foot_label(fn)

    @staticmethod
    def _def_label(fn: nodes.Node) -> str:
        """脚注/引用定义的标签：原始写法在 label 子节点里（names 是规范化后的小写）。"""
        if fn.children and isinstance(fn.children[0], nodes.label):
            return str(fn.children[0].astext()).strip()
        names = fn.get("names") or []
        return str(names[0]) if names else ""

    def foot_label(self, fn: nodes.Node) -> str:
        label = self._def_label(fn)
        if label and label not in ("#", "*"):
            for rid in fn.get("ids") or []:
                self._foot_numbers[rid] = label
            return label
        rid = (fn.get("ids") or [fn.astext()[:8]])[0]
        return self._foot_numbers.setdefault(rid, str(len(self._foot_numbers) + 1))

    def foot_ref_label(self, ref: nodes.Node) -> str:
        """引用处的标签：节点文字就是原始写法（[chisel_DAG]_ → chisel_DAG）；自动编号的按 refid 查。"""
        text = ref.astext().strip()
        if text and text not in ("#", "*", "**"):
            return text
        rid = ref.get("refid") or ""
        return self._foot_numbers.get(rid, "?")

    _foot_numbers: dict[str, str] = {}

    def i_image(self, n):
        block = self.image_block(n)[0]
        return block.replace("[", "\x01", 1).replace("]", "\x02", 1) if block.startswith("![") else block

    def i_substitution_reference(self, n): return self.esc(n.astext())
    def i_problematic(self, n): return self.esc(n.astext())
    def i_generated(self, n): return "".join(self.inline(c) for c in n.children)
    def i_raw(self, n): return str(node_text(n))

    def i_reference_auto(self, n):  # pragma: no cover
        return self.i_reference(n)


def _pseudo_list(item: nodes.Node) -> nodes.Element:
    lst = nodes.bullet_list("")
    lst += item
    return lst


def node_text(n: nodes.Node) -> str:
    if isinstance(n, nodes.raw):
        return str(n.astext())
    return n.astext()


def _inline_html(md_text: str) -> str:
    """表格单元格、dl 里的 md 行内内容允许原生 HTML，这里不转义，原样返回。"""
    return md_text


class RstWriter(_Writer):
    def __init__(self, ctx: _Context | None = None):
        super().__init__(ctx)
        self._footnote_ids: dict[str, str] = {}

    def _raw_fallback(self, node: nodes.Node) -> str:
        return ".. note::\n\n" + _indent(i18n.t("convert.rpt.raw_fallback_note", name=type(node).__name__) + self.rs(node.astext()), 4) + "\n"

    def _foot(self, text: str) -> str:
        return "----\n\n" + text + "\n"

    # ---- 块级 ----
    def blocks(self, node: nodes.Element) -> list[str]:
        out = []
        for child in node.children:
            out.extend(self.block(child))
        return out

    def block(self, n: nodes.Node) -> list[str]:
        if isinstance(n, nodes.Text):
            return [self.rs(str(n))] if str(n).strip() else []
        m = getattr(self, "b_" + type(n).__name__, None)
        if m is None:
            return [self.fallback(n)]
        return m(n)

    def b_section(self, n): return self.blocks(n)
    def b_container(self, n): return self.blocks(n)
    def b_compound(self, n): return self.blocks(n)

    def b_title(self, n):
        depth = 1
        p = n.parent
        while isinstance(p, nodes.section):
            depth += 1
            p = p.parent
        text = _merge_soft_newlines(self.inline(n)).strip()
        if not text:
            return []
        adorn = _RST_ADORN[min(depth - 1, len(_RST_ADORN) - 1)]
        width = max(4, _display_width(text))
        return [f"{text}\n{adorn * width}"]

    def b_subtitle(self, n):
        t = self.inline(n).strip()
        return [t + "\n" + "~" * max(4, _display_width(t))] if t else []

    def b_docinfo(self, n):
        out = []
        for c in n.children:
            if isinstance(c, nodes.authors):
                for a in c.children:
                    out.append(":Author: " + self.inline(a).strip())
            elif isinstance(c, nodes.field):
                out.append(self.rs(c[0].astext().strip()) + ": " + " ".join(self.inline(x).strip() for x in c[1].children))
            elif isinstance(c, nodes.TextElement):
                name = type(c).__name__
                out.append(f":{name.capitalize()}: " + self.inline(c).strip())
        return ["\n".join(out)] if out else []

    def b_paragraph(self, n):
        # rst 的图片是块级指令：段落里的图片拆出来各自成块
        if any(isinstance(c, nodes.image) for c in n.children):
            out: list[str] = []
            buf = nodes.paragraph("", "")
            for c in n.children:
                if isinstance(c, nodes.image):
                    text = self.inline(buf).strip()
                    if text:
                        out.append(text)
                    buf = nodes.paragraph("", "")
                    out.extend(self.image_block(c))
                else:
                    # 不能用 detach()：docutils 的 Text 节点没有这个方法
                    buf += nodes.Text(str(c)) if isinstance(c, nodes.Text) else c.deepcopy()
            text = _fix_inline_markup_boundaries(_merge_soft_newlines(self.inline(buf))).strip()
            if text:
                out.append(text)
            return out
        text = _fix_inline_markup_boundaries(_merge_soft_newlines(self.inline(n))).strip()
        return [text] if text else []

    def b_literal_block(self, n):
        text = n.astext().strip("\n")
        lang = n.get("language") or ""
        if not lang:
            cls = [c for c in (n.get("classes") or []) if c not in ("code", "highlight")]
            lang = cls[0] if cls else ""
        head = f".. code-block:: {lang}\n\n" if lang else "::\n\n"
        return [head + _indent(text, 4)]

    b_doctest_block = b_literal_block

    def b_transition(self, n): return ["----"]

    def b_block_quote(self, n):
        body = [b for b in self.blocks(n) if b.strip()]
        return [_indent("\n\n".join(body), 4)] if body else []

    b_epigraph = b_block_quote
    b_highlights = b_block_quote
    b_pull_quote = b_block_quote

    def b_attribution(self, n):
        return ["— " + self.inline(n).strip()]

    def b_bullet_list(self, n): return [self.list_block(n, ordered=False)]
    def b_enumerated_list(self, n): return [self.list_block(n, ordered=True)]

    def list_block(self, lst: nodes.Element, *, ordered: bool) -> str:
        out: list[str] = []
        idx = 0
        start = (lst.get("start") or 1) if ordered else 1
        for item in lst.children:
            if not isinstance(item, nodes.list_item):
                out.extend(self.block(item))
                continue
            marker = f"{start + idx}. " if ordered else "- "
            idx += 1
            pad = " " * len(marker)
            sub = [b for b in self.blocks(item) if b.strip()]
            if not sub:
                continue
            for i, b in enumerate(sub):
                if i == 0:
                    out.append(marker + b.split("\n")[0])
                    out.extend(pad + l for l in b.split("\n")[1:])
                else:
                    out.append("")
                    out.extend(_indent(b, len(pad)).split("\n"))
            out.append("")
        while out and out[-1] == "":
            out.pop()
        return "\n".join(out)

    def b_definition_list(self, n):
        out: list[str] = []
        for item in n.children:
            if not isinstance(item, nodes.definition_list_item):
                out.extend(self.block(item))
                continue
            for c in item.children:
                if isinstance(c, nodes.term):
                    out.append(self.inline(c).strip())
                elif isinstance(c, nodes.definition):
                    for b in self.blocks(c):
                        out.append("")
                        out.extend(_indent(b, 4).split("\n"))
            out.append("")
        while out and out[-1] == "":
            out.pop()
        return ["\n".join(out)] if out else []

    def b_line_block(self, n):
        lines = [self.inline(ln).rstrip() for ln in n.findall(nodes.line)]
        if not lines:
            return []
        return [".. line-block::\n\n" + "\n".join(_indent("| " + l, 4) for l in lines)]

    def b_rubric(self, n):
        t = self.inline(n).strip()
        return [f".. rubric:: {t}"] if t else []

    def _own_title(self, n):
        if n.children and isinstance(n.children[0], nodes.title):
            return n.children[0].astext().strip()
        return ""

    def b_topic(self, n):
        title = self._own_title(n)
        kids = [c for c in n.children if not (isinstance(c, nodes.title) and c.astext().strip() == title)]
        body = [b for b in self.blocks_from(kids) if b.strip()]
        if not body:
            return []
        return [f".. topic:: {title}\n\n" + _indent("\n\n".join(body), 4)] if title else [self.admon(n, "admonition")]

    b_sidebar = b_topic

    def b_admonition(self, n):
        return self.admon(n, "admonition", own_title=True)

    def admon(self, n, kind: str, *, own_title: bool = False):
        title = self._own_title(n) if own_title else ""
        kids = [c for c in n.children if not (isinstance(c, nodes.title) and c.astext().strip() == title)]
        body = [b for b in self.blocks_from(kids) if b.strip()]
        if not body:
            return []
        head = f".. {kind}::" + (f" {title}" if title else "")
        return [head + "\n\n" + _indent("\n\n".join(body), 4)]

    def blocks_from(self, kids):
        out = []
        for c in kids:
            out.extend(self.block(c))
        return out

    def b_caption(self, n):
        t = self.inline(n).strip()
        return [t] if t else []

    def b_image(self, n): return self.image_block(n)

    def image_block(self, n):
        uri = str(n.get("uri") or "")
        lines = [f".. image:: {uri}"]
        for k in ("alt", "width", "height", "align"):
            if n.get(k):
                lines.append(f"   :{k}: {n[k]}")
        return ["\n".join(lines)]

    def b_figure(self, n):
        img = next((c for c in n.children if isinstance(c, nodes.image)), None)
        if img is None:
            return self.blocks(n)
        lines = [f".. figure:: {img.get('uri', '')}"]
        for k in ("alt", "width", "height", "align"):
            if img.get(k):
                lines.append(f"   :{k}: {img[k]}")
        rest = [b for c in n.children if not isinstance(c, (nodes.image,)) for b in self.block(c) if b.strip()]
        if rest:
            lines.append("")
            lines.extend(_indent("\n\n".join(rest), 3).split("\n"))
        return ["\n".join(lines)]

    def b_math_block(self, n):
        return [".. math::\n\n" + _indent(n.astext().strip(), 4)]

    def b_footnote(self, n):
        label = self._footnote_label(n)
        body = " ".join(b for c in n.children if not isinstance(c, nodes.label) for b in self.block(c) if b.strip())
        return [f".. [{label}] {body}"]

    def b_citation(self, n):
        label = self._def_label(n) or "cite"
        body = " ".join(b for c in n.children if not isinstance(c, nodes.label) for b in self.block(c) if b.strip())
        return [f".. [{label}] {body}"]

    def prepare(self, tree: nodes.document) -> None:
        self._footnote_ids = {}
        for fn in tree.findall(nodes.footnote):
            self._footnote_label(fn)

    @staticmethod
    def _def_label(fn: nodes.Node) -> str:
        if fn.children and isinstance(fn.children[0], nodes.label):
            return str(fn.children[0].astext()).strip()
        names = fn.get("names") or []
        return str(names[0]) if names else ""

    def _footnote_label(self, fn: nodes.Node) -> str:
        label = self._def_label(fn)
        if label and label not in ("#", "*"):
            for rid in fn.get("ids") or []:
                self._footnote_ids[rid] = label
            return label
        rid = (fn.get("ids") or [""])[0]
        if rid not in self._footnote_ids:
            self._footnote_ids[rid] = str(len(self._footnote_ids) + 1)
        return self._footnote_ids[rid]

    def b_table(self, n):
        return self.table(n)

    def b_raw(self, n):
        text = str(node_text(n))
        fmt = n.get("format", "html")
        return [f".. raw:: {fmt}\n\n" + _indent(text.strip("\n"), 4)] if text.strip() else []

    def b_label(self, n): return []

    def table(self, n) -> list[str]:
        rows: list[list[nodes.Element]] = []
        n_head = 0
        spans = False
        for part in _table_parts(n):
            if isinstance(part, (nodes.thead, nodes.tbody)):
                for row in part.children:
                    cells = [e for e in row.children if isinstance(e, nodes.entry)]
                    if any(e.get("morerows") or e.get("morecols") for e in cells):
                        spans = True
                    rows.append(cells)
                    if isinstance(part, nodes.thead):
                        n_head += 1
        if not rows or any(len(r) != len(rows[0]) for r in rows):
            return [self.fallback(n)]
        if spans:
            self.fb.append("table:span")
            if self.ctx is not None:
                self.ctx.report.append(ReportEntry("fallback", i18n.t("convert.rpt.table_span_list")))
        title = next((c for c in n.children if isinstance(c, nodes.title)), None)
        title_text = self.inline(title).strip() if title is not None else ""
        out = [".. list-table::" + (f" {title_text}" if title_text else "")]
        if n_head:
            out.append("   :header-rows: 1")
        out.append("")
        for ri, cells in enumerate(rows):
            for ci, e in enumerate(cells):
                prefix = "   * - " if ci == 0 else "     - "
                paras = [b for b in self.blocks(e) if b.strip()]
                if not paras:
                    out.append(prefix.rstrip())
                    continue
                first = paras[0].split("\n")
                out.append(prefix + first[0])
                out.extend("       " + l for l in first[1:])
                for b in paras[1:]:
                    out.append("")
                    out.extend("       " + l for l in b.split("\n"))
        return ["\n".join(out)]

    # ---- 行内 ----
    def inline(self, n: nodes.Node) -> str:
        if isinstance(n, nodes.Text):
            return self.rs(str(n))
        t = type(n).__name__
        m = getattr(self, "i_" + t, None)
        if m is not None:
            return m(n)
        if isinstance(n, nodes.TextElement):
            return "".join(self.inline(c) for c in n.children)
        return self.fallback(n)

    def rs(self, text: str) -> str:
        text = text.replace("\x00", "\\\\")      # NUL 是 docutils 存的反斜杠转义，写回 rst 原样还原
        text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
        out = []
        for i, ch in enumerate(text):
            if ch in "\\`*_|":
                out.append("\\" + ch)
            elif ch == ":" and re.match(r":[\w-]+:`", text[i:]):
                out.append("\\:")
            else:
                out.append(ch)
        return "".join(out)

    def _wrap(self, n, mark: str) -> str:
        inner = "".join(self.inline(c) for c in n.children)
        if not inner.strip():
            return inner
        return f"{mark}{inner.strip()}{mark}"

    def i_emphasis(self, n): return self._wrap(n, "*")
    def i_strong(self, n): return self._wrap(n, "**")
    def i_title_reference(self, n): return self._wrap(n, "*")

    def i_literal(self, n):
        text = n.astext()
        ticks = "``"
        while ticks in text:
            ticks += "`"
        pad = " " if (text.startswith("`") or text.endswith("`") or text != text.strip()) else ""
        return f"{ticks}{pad}{text}{pad}{ticks}"

    i_literal_strong = i_literal
    i_literal_emphasis = i_literal

    def i_math(self, n): return ":math:`" + n.astext().strip().replace("`", "") + "`"

    def i_inline(self, n):
        cls = set(n.get("classes") or [])
        if cls & _INTERNAL_INLINE_CLASSES:
            return ""
        inner = "".join(self.inline(c) for c in n.children)
        if cls & {"sup"}:
            return ":sup:`" + inner + "`"
        if cls & {"sub"}:
            return ":sub:`" + inner + "`"
        return inner

    def i_superscript(self, n): return ":sup:`" + "".join(self.inline(c) for c in n.children) + "`"
    def i_subscript(self, n): return ":sub:`" + "".join(self.inline(c) for c in n.children) + "`"

    def i_reference(self, n):
        text = "".join(self.inline(c) for c in n.children).strip()
        uri = n.get("refuri")
        if uri:
            if text == uri:
                return uri
            return f"`{text} <{uri}>`_"
        anchor = n.get("refid") or n.get("refname") or ""
        if not anchor:
            return text
        return f"`{text} <#{anchor}>`_"

    def i_footnote_reference(self, n):
        text = n.astext().strip()
        if text and text not in ("#", "*", "**"):
            return f"[{text}]_"
        rid = n.get("refid") or ""
        return f"[{self._footnote_ids.get(rid, '?')}]_"

    def i_citation_reference(self, n):
        return f"[{n.astext().strip() or '?'}]_"

    def i_image(self, n):
        # rst 没有行内图片；b_paragraph 会把图片拆成独立块，走到这里的是嵌在其它行内节点里的
        return ""

    def i_substitution_reference(self, n): return self.rs(n.astext())
    def i_problematic(self, n): return self.rs(n.astext())
    def i_generated(self, n): return "".join(self.inline(c) for c in n.children)
    def i_raw(self, n): return self.rs(re.sub(r"<[^>]+>", "", str(node_text(n))))


_RST_EMPH_TOKEN_RE = re.compile(r"(?<![*])[*]{1,2}[^*\n]+?[*]{1,2}(?![*])")
_WORD_RE = re.compile(r"[\w\u4e00-\u9fff]")


def _fix_inline_markup_boundaries(text: str) -> str:
    """rst 的行内标记两端必须是空白或标点；md 里 x*foo*bar 是合法强调，写回 rst 时在标记
    紧贴文字的一侧补一个转义空格（\\ 渲染成一个空格）。"""
    out = []
    pos = 0
    for m in _RST_EMPH_TOKEN_RE.finditer(text):
        before = text[m.start() - 1] if m.start() > 0 else ""
        after = text[m.end()] if m.end() < len(text) else ""
        piece = m.group(0)
        lead = "\\ " if before and _WORD_RE.match(before) else ""
        trail = "\\ " if after and _WORD_RE.match(after) else ""
        out.append(text[pos:m.start()])
        out.append(lead + piece + trail)
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def _is_title_block(block: str) -> bool:
    lines = block.rstrip("\n").split("\n")
    return len(lines) >= 2 and bool(re.fullmatch(r"([=~^\"\-])\1{3,}", lines[-1])) and bool(lines[0].strip())


def _table_parts(n: nodes.table) -> list[nodes.Element]:
    """thead/tbody 挂在 tgroup 下。"""
    return [c for tg in n.findall(nodes.tgroup) for c in tg.children]


def _display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _indent(text: str, n: int) -> str:
    """每一行都缩进 n 个空格（含第一行）；空行保持为空。"""
    pad = " " * n
    return "\n".join((pad + l) if l else "" for l in text.split("\n"))


# 提示块方法按节点类型登记：md 写成带粗体标签的引用块，rst 写回同名指令
def _md_admon(label):
    return lambda self, n: self.admon(n, label)


def _rst_admon(kind):
    return lambda self, n: self.admon(n, kind)


for _name, _label in _ADMONITION_LABELS.items():
    setattr(MdWriter, "b_" + _name, _md_admon(_label))
    setattr(RstWriter, "b_" + _name, _rst_admon(_name))


# ---------------------------------------------------------------------------
# 自检：转出的文件重新解析后，纯文本应与处理后的树一致
# ---------------------------------------------------------------------------

def _tree_text(tree: nodes.document, *, strip: bool = True) -> str:
    """树的纯文本：Text 节点按存储形式取（docutils 用 NUL 存源文件里的反斜杠转义，这里当作
    普通字符），和转出文件重新解析后的文本同一口径。strip 为假时保留空白（还要再做正则处理）。"""
    parts = []
    for t in tree.findall(nodes.Text):
        parts.append(str(t).replace("\x00 ", " ").replace("\x00", ""))
    text = "".join(parts).replace("\\$", "$")
    return "".join(text.split()) if strip else text


_DEDENT_FENCE_RE = re.compile(r"^(?P<ind>(?:[ ]*>[ ]?)*[ ]*)```(?P<lang>[^\n]*)\n(?P<body>.*?)^(?P=ind)```[ \t]*$", re.M | re.S)


def _flatten_layout(text: str) -> str:
    """去掉行首缩进和 > 引用前缀，围栏代码块里面不动。"""
    out = []
    in_fence = False
    for line in text.split("\n"):
        if re.match(r"^\s*(```|~~~)", line):
            in_fence = not in_fence
            out.append(line.lstrip())
            continue
        out.append(re.sub(r"^[ \t]*(?:>[ \t]?)*", "", line) if not in_fence else line)
    return "\n".join(out)


def _dedent_fence(m: re.Match) -> str:
    """Python-Markdown 的 fenced_code 不认列表项里缩进的围栏（GFM 认）；自检时把它们顶格。"""
    ind = m.group("ind")
    body = "\n".join(l[len(ind):] if l.startswith(ind) else l for l in m.group("body").split("\n"))
    return f"\n```{m.group('lang')}\n{body}```\n"


def _output_text(text: str, to: str) -> str:
    if to == "rst":
        tree = publish_doctree(text, source_path="x.rst", settings_overrides={
            "report_level": 5, "halt_level": 5, "warning_stream": io.StringIO(), "syntax_highlight": "none"})
        return _tree_text(tree)
    # Python-Markdown 不认列表项、引用块里缩进的围栏（GFM 认）：自检只要文本，先去掉行首缩进和 > 前缀
    text = _flatten_layout(text)
    text = re.sub(r"<([a-zA-Z][a-zA-Z0-9+.-]*://[^>\s]+)>", lambda m: m.group(1), text)   # Python-Markdown 只认 http 自动链接
    text = re.sub(r"^\[\^([^\]\n]+)\]:[ \t]*(.*)$", lambda m: f"{m.group(1)} {m.group(2)}", text, flags=re.M)
    text = re.sub(r"\[\^([^\]\n]+)\]", lambda m: m.group(1), text)
    body, store = _protect_math(text)       # \$ 不会被当成公式起点
    body = body.replace("\\$", "$")
    md = markdown.Markdown(extensions=["fenced_code", "tables", "md_in_html", "attr_list"])
    h = md.convert(body)
    h = re.sub(r"<pre.*?</pre>", lambda m: re.sub(r"<[^>]+>", "", m.group(0)), h, flags=re.S)
    plain = _htmlmod.unescape(re.sub(r"<[^>]+>", "", h))
    for token, raw in store.items():
        plain = plain.replace(token, raw.strip("$").strip())
    plain = re.sub(r"\[\^", "[", plain)       # GFM 脚注 [^1] 对应 docutils 的 [1]
    return "".join(plain.split())


def self_check(tree: nodes.document, output_text: str, to: str, ctx: _Context) -> None:
    expected = _tree_text(tree)
    got = _output_text(output_text, to)
    if to == "md":
        # 星号在两边口径不同：原文里作者写的 **强调** docutils 没认出来（树里是字面），转出的 md
        # GFM 会当强调渲染掉；Python-Markdown 和 GFM 的强调规则又有差别。自检只看文字，不看星号。
        expected = expected.replace("*", "").replace("\\", "")
        got = got.replace("*", "").replace("\\", "")
    for label in _ADMONITION_LABELS.values():
        if label not in expected:
            got = got.replace(label, "")
    if got == expected:
        return
    import difflib
    sm = difflib.SequenceMatcher(None, expected, got, autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
    if not ops:
        return
    o = ops[0]
    frag_e = expected[max(0, o[1] - 10):o[2] + 10]
    frag_g = got[max(0, o[3] - 10):o[4] + 10]
    ctx.report.append(ReportEntry(
        "warning",
        i18n.t("convert.rpt.self_check_mismatch", count=len(ops), exp=frag_e, got=frag_g),
    ))


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------

def convert_note(project_root: Path | None, source_path: Path, to: str = "md", *,
                 options: ConvertOptions | None = None) -> ConvertResult:
    """把一篇笔记转成 ``to``（"md" 或 "rst"）指定的格式。

    解析源文件得到节点树，删内部设施、改写链接、收集图片，写出，自检，打包。
    """
    from notemanager import i18n

    opts = options or ConvertOptions()
    if to:
        opts.to = to
    if opts.to not in ("md", "rst"):
        raise ConvertError(i18n.t("convert.err.bad_to"))
    note = Path(source_path).expanduser().resolve()
    if not note.is_file():
        raise ConvertError(i18n.t("convert.err.note_missing", note=note))
    if note.suffix.lower() not in NOTE_EXTS:
        raise ConvertError(i18n.t("convert.err.bad_ext", ext=note.suffix))
    if opts.to == note.suffix.lower()[1:]:
        raise ConvertError(i18n.t("convert.err.same_fmt", fmt=opts.to))
    root = Path(opts.project_root).resolve() if opts.project_root else find_project_root(note)

    text, enc_warning = _read_text(note)
    if opts.to == "md":
        tree = _parse_rst(text, str(note), note)
    else:
        tree = read_md_tree(text, keep_docinfo=opts.keep_docinfo)
    resolve_math_placeholders(tree)

    staging = Path(tempfile.mkdtemp(prefix="nm-convert-"))
    try:
        # 工程索引（扫描 + 读所有页面）要半秒；没有跨笔记链接的笔记不用它
        index = prepare_index(root) if _needs_index(tree) else ProjectIndex(
            root=root, files=[], notes={}, labels={}, label_titles={}, ref_targets={}, doc_titles={},
        )
        ctx = _Context(root, note, index, opts, staging)
        drop_internal(tree, ctx)
        rewrite_links(tree, ctx)
        render_mermaid_diagrams(tree, ctx)     # 动态图 → 静态图片（可选）
        render_drawio_diagrams(tree, ctx)      # drawio 源 → 静态图片（可选）
        collect_images(tree, ctx)
        writer_cls = MdWriter if opts.to == "md" else RstWriter
        for kind, note_text in getattr(tree, "_convert_notes", []) or []:
            ctx.report.append(ReportEntry(kind, note_text))
        if ctx._dropped_widths:
            ctx.report.append(ReportEntry("image", i18n.t("convert.rpt.dropped_widths", count=len(ctx._dropped_widths))))
        writer = writer_cls(ctx)
        out_name = f"{note.stem}.{opts.to}"
        body_text = writer.write(tree, with_foot=False)
        self_check(tree, body_text, opts.to, ctx)
        full_text = writer.write(tree, with_foot=True)
        (staging / out_name).write_text(full_text, encoding="utf-8")
        files_dir = staging / ctx.files_dir
        if files_dir.is_dir() and not any(files_dir.iterdir()):
            shutil.rmtree(files_dir, ignore_errors=True)
        output = _finalize(staging, opts, out_name, note)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if enc_warning:
        ctx.report.append(ReportEntry("warning", enc_warning))
    return ConvertResult(output=output, text=full_text, report=ctx.report)


_DOC_SUFFIXES = (".rst", ".md", ".txt")
_INDEX_NAMES = ("index", "README")


def _resolve_docname(rel: str, ctx: _Context) -> tuple[Path | None, str | None]:
    """把相对当前笔记目录的 docname 解析成工程里的笔记（补扩展名、目录找入口文档）。"""
    base = ctx.note_path.parent
    rel = rel.strip("/")
    candidates: list[Path] = []
    direct = (base / rel).resolve()
    if direct.is_file():
        candidates.append(direct)
    for suffix in _DOC_SUFFIXES:
        cand = direct.with_name(direct.name + suffix)
        if cand.is_file():
            candidates.append(cand)
    if not candidates and direct.is_dir():
        for name in _INDEX_NAMES:
            for suffix in _DOC_SUFFIXES:
                cand = direct / (name + suffix)
                if cand.is_file():
                    candidates.append(cand)
                    break
            if candidates:
                break
    for cand in candidates:
        try:
            rel_path = cand.relative_to(ctx.project_root)
        except ValueError:
            return cand, None
        html = rel_path.with_suffix(".html").as_posix()
        if rel_path.as_posix() in ctx.index.notes or True:
            return cand, html
    return None, None


def _needs_index(tree: nodes.document) -> bool:
    """树里有跨笔记链接（:ref:、:doc:、带前缀的链接、指向其它笔记的相对链接）才需要工程索引。"""
    for ref in tree.findall(nodes.reference):
        uri = str(ref.get("refuri") or "")
        if not uri:
            continue
        if uri.startswith(("#ref-", "#doc-", "#docrel-")):
            return True
        if "://" in uri or uri.startswith(("mailto:", "data:", "#")):
            continue
        return True
    return False


def _read_text(path: Path) -> tuple[str, str | None]:
    from notemanager.encoding import read_source_text
    text, warning = read_source_text(path)
    # 源文件里混进的 NUL（编辑器残留）：docutils 会原样保留，写出时去掉
    return text.replace("\x00", ""), warning


def _finalize(staging: Path, opts: ConvertOptions, out_name: str, note: Path) -> Path:
    if opts.as_dir:
        dest = Path(opts.output).expanduser().resolve() if opts.output else (Path.cwd() / f"{note.stem}.{opts.to}")
        if dest.exists():
            shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
        shutil.copytree(staging, dest)
        return dest
    dest = Path(opts.output).expanduser().resolve() if opts.output else (Path.cwd() / f"{note.stem}.{opts.to}.zip")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(staging.rglob("*")):
            if p.is_file():
                zf.write(p, p.relative_to(staging).as_posix())
    return dest


def report_to_text(result: ConvertResult) -> str:
    return format_report(result.report)
