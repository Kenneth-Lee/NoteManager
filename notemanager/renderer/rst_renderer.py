"""RST to HTML renderer using docutils."""

import contextlib
import html
import io
import os
import re
from html.parser import HTMLParser

from docutils.core import publish_programmatically
from docutils import io as docutils_io

from notemanager.renderer.roles import register_roles
from notemanager.renderer.directives import register_directives
from notemanager.renderer.postproc import (
    add_section_numbers,
    add_toc_numbers,
    clean_paragraph_newlines,
    fix_docutils_html5_heading_levels,
    generate_toc_from_headings,
)
from notemanager.renderer.preformatted import mark_diagram_code_blocks

_roles_registered = False


def _rst_diagnostics_enabled() -> bool:
    """环境变量 ``NOTEMANAGER_RST_DIAG=1`` 时，在 ``warnings`` 中附加 RST 标题诊断块。"""
    return os.environ.get("NOTEMANAGER_RST_DIAG", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _is_rst_separator_line(stripped: str) -> bool:
    """整行（已 strip）为同一非标点字符的重复，且长度 ≥2，视作候选装饰线。"""
    if len(stripped) < 2:
        return False
    c = stripped[0]
    if c.isalnum():
        return False
    return all(ch == c for ch in stripped)


def _collect_rst_separator_title_candidates(source: str) -> list[dict]:
    """按「装饰线行 + 上一行不长于装饰行的一行文字」启发式收集候选节标题（与 docutils 无关）。

    规则：若某行 strip 后为同一非标点字符填满，且上一行非空、本身不是装饰线、且
    ``len(上一行) <= len(装饰行)``（常见 RST：下划线至少与标题等长），则把上一行记为候选标题。
    """
    lines = source.splitlines()
    out: list[dict] = []
    for i, line in enumerate(lines):
        # "from line start": section adornments must not be indented.
        if line != line.lstrip():
            continue
        stripped = line.strip()
        if not _is_rst_separator_line(stripped):
            continue
        if i == 0:
            continue
        prev_raw = lines[i - 1]
        prev_stripped = prev_raw.strip()
        if not prev_stripped:
            continue
        if _is_rst_separator_line(prev_stripped):
            continue
        if len(prev_stripped) > len(stripped):
            continue
        out.append(
            {
                "line": i + 1,
                "title": prev_stripped,
                "underline_char": stripped[0],
                "underline_len": len(stripped),
            }
        )
    return out


def _rst_clean_title_text(text: str) -> str:
    """Clean RST title text (remove :index:`...` etc)."""
    t = (text or "").strip()
    # Prefer role-like titles: :index:`bash`
    m = re.search(r":[A-Za-z][\w-]*:`([^`]+)`", t)
    if not m:
        # Fallback: any inline code: `bash`
        m = re.search(r"`([^`]+)`", t)
    if m:
        t = m.group(1)

    # RST escaping: "\ " -> space
    t = re.sub(r"\\\s*", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _normalize_heading_text_for_match(text: str) -> str:
    """规范化标题文本用于源码行匹配：role 就地替换为内容、去行内标记与空白、小写。

    与 ``_rst_clean_title_text``（选文档标题用，会把整段替换为 role 内容）不同，
    这里保留标题全文，只把行内 role/标记替换成纯文本，以便源码行与渲染文本对齐。
    """
    t = (text or "").strip()
    t = re.sub(r":[A-Za-z][\w-]*:`([^`]+)`", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    t = re.sub(r"[*_~]+", "", t)
    t = re.sub(r"\\\s*", " ", t)
    t = re.sub(r"\s+", "", t)
    return t.lower()


def _build_heading_line_map(source: str, headings: list[dict]) -> dict[str, int]:
    """按文档顺序把节标题 id 映射到源码行号（1-based，尽力而为）。

    依据 ``_collect_rst_separator_title_candidates`` 的启发式扫描（其 ``line`` 指向
    下划线行，标题在上一行），与 ``_extract_headings`` 输出的 (id, text) 按顺序做
    规范化文本匹配；匹配不到的标题不出现在结果里。
    """
    cands = _collect_rst_separator_title_candidates(source)
    out: dict[str, int] = {}
    idx = 0
    for h in headings:
        target = _normalize_heading_text_for_match(h.get("text", ""))
        if not target:
            continue
        for j in range(idx, len(cands)):
            cand = _normalize_heading_text_for_match(cands[j]["title"])
            hit = (
                cand == target
                or (len(target) >= 4 and cand.startswith(target))
                or (len(cand) >= 4 and target.startswith(cand))
            )
            if hit:
                out[h["id"]] = max(1, cands[j]["line"] - 1)
                idx = j + 1
                break
    return out


class _DocutilsRawH1OutlineParser(HTMLParser):
    """docutils html5 中节标题多为 ``<h1>``，用 ``<section>`` 嵌套深度表示层级。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[tuple[int, str]] = []
        self._section_depth = 0
        self._in_h1 = False
        self._h1_buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "section":
            self._section_depth += 1
        elif tag == "h1":
            self._in_h1 = True
            self._h1_buf = []

    def handle_endtag(self, tag):
        if tag == "h1" and self._in_h1:
            text = "".join(self._h1_buf)
            text = re.sub(r"<[^>]+>", "", text).strip()
            if text:
                self.out.append((self._section_depth, text))
            self._in_h1 = False
        elif tag == "section":
            self._section_depth = max(0, self._section_depth - 1)

    def handle_data(self, data):
        if self._in_h1:
            self._h1_buf.append(data)


def _extract_docutils_raw_h1_outline(html: str) -> list[tuple[int, str]]:
    p = _DocutilsRawH1OutlineParser()
    try:
        p.feed(html)
        p.close()
    except Exception:
        return []
    return p.out


def _extract_html_heading_levels_in_order(html: str) -> list[tuple[int, str]]:
    """按 DOM 顺序列出 ``<h1>``…``<h6>`` 的级别与纯文本（用于对比 fix 后层级）。"""
    pat = re.compile(r"<(h[1-6])\b[^>]*>(.*?)</\1>", re.DOTALL | re.IGNORECASE)
    out: list[tuple[int, str]] = []
    for m in pat.finditer(html):
        level = int(m.group(1)[1])
        text = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if text:
            out.append((level, text))
    return out


def _rst_diagnostic_source_block(source_path: str, processed: str) -> str:
    """调用 docutils 之前即可写入的源码侧候选节列表。"""
    cands = _collect_rst_separator_title_candidates(processed)
    src_lines = [
        f"[RST诊断] 源文件: {source_path}",
        "  (与送入 docutils 的文本一致：已做不支持的 role 剥离)",
        "  启发式候选节（装饰线行 + 上一行不长于装饰行且非装饰线）:",
    ]
    if not cands:
        src_lines.append("  (无)")
    else:
        for c in cands:
            src_lines.append(
                f"  L{c['line']}: 标题={c['title']!r}  下划线={c['underline_char']!r}×{c['underline_len']}"
            )
    return "\n".join(src_lines)


def _rst_diagnostic_html_blocks(
    html_before_heading_fix: str,
    html_after_heading_fix: str,
) -> list[str]:
    """docutils 输出并经层级修正后的 HTML 标题诊断（在 ``publish_parts`` 之后追加）。"""
    blocks: list[str] = []
    raw_outline = _extract_docutils_raw_h1_outline(html_before_heading_fix)
    raw_lines = [
        "[RST诊断] docutils 原始 HTML（节内标题均为 <h1>；depth = 进入该 <h1> 前未闭合的 <section> 层数）:",
    ]
    if not raw_outline:
        raw_lines.append("  (未解析到 <h1>，或 HTML 结构非预期)")
    else:
        for depth, text in raw_outline:
            raw_lines.append(f"  depth={depth}  {text!r}")
    blocks.append("\n".join(raw_lines))

    fixed = _extract_html_heading_levels_in_order(html_after_heading_fix)
    fix_lines = [
        "[RST诊断] 经 fix_docutils_html5_heading_levels 后的 <h1>…<h6>（DOM 顺序）:",
    ]
    if not fixed:
        fix_lines.append("  (无)")
    else:
        for lv, text in fixed:
            fix_lines.append(f"  h{lv}  {text!r}")
    blocks.append("\n".join(fix_lines))
    return blocks


def _rst_diagnostic_after_heading_repair(body: str) -> str:
    fixed = _extract_html_heading_levels_in_order(body)
    lines = [
        "[RST诊断] 经 _rst_repair_heading_levels_by_source_hierarchy 后的 <h1>…<h6>（DOM 顺序）:"
    ]
    if not fixed:
        lines.append("  (无)")
    else:
        for lv, text in fixed:
            lines.append(f"  h{lv}  {text!r}")
    return "\n".join(lines)


def _normalize_heading_text(text: str) -> str:
    """Normalize heading plain text for robust matching."""
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _rst_repair_heading_levels_by_source_hierarchy(
    source: str, html: str
) -> str:
    """Repair <h1>..<h6> levels based on RST adornment hierarchy.

    We first deduce the ordered set of adornment characters from the source
    (candidates where a separator line matches and its adjacent line is a title).
    Each distinct adornment char is mapped to an expected level: 1,2,3...

    Then we match each HTML heading (DOM order) to the next source candidate
    with the same text, and rewrite that heading's <hN> tag accordingly.

    This is done before TOC/section-numbering extraction so that TOC can be
    refreshed together with repaired levels.
    """
    candidates = _collect_rst_separator_title_candidates(source)
    if not candidates:
        return html

    distinct: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        ch = c.get("underline_char") or ""
        if ch and ch not in seen:
            distinct.append(ch)
            seen.add(ch)

    expected_level_by_char: dict[str, int] = {ch: i + 1 for i, ch in enumerate(distinct)}
    if not expected_level_by_char:
        return html

    heading_re = re.compile(
        r"<h([1-6])([^>]*)>(.*?)</h\1>",
        re.DOTALL | re.IGNORECASE,
    )

    def _extract_class(attrs: str) -> str:
        m = re.search(r"\bclass\s*=\s*([\"'])(.*?)\1", attrs, re.DOTALL | re.IGNORECASE)
        return (m.group(2) if m else "").strip()

    def _strip_tags(s: str) -> str:
        return re.sub(r"<[^>]+>", "", s)

    out: list[str] = []
    last = 0
    cand_i = 0
    for m in heading_re.finditer(html):
        out.append(html[last : m.start()])
        cur_lv = int(m.group(1))
        attrs = m.group(2)
        inner = m.group(3)

        cls = _extract_class(attrs)
        is_title = cls == "title" or "title" in cls.split()
        desired_lv: int | None = None

        if is_title:
            desired_lv = 1
        else:
            hv = _normalize_heading_text(_strip_tags(inner))
            # Find the next matching candidate in order.
            found = False
            for k in range(cand_i, len(candidates)):
                cand_text = _normalize_heading_text(candidates[k]["title"])
                if cand_text == hv:
                    underline_char = candidates[k]["underline_char"]
                    desired_lv = expected_level_by_char.get(underline_char)
                    cand_i = k + 1
                    found = True
                    break
            if not found:
                desired_lv = None

        if desired_lv is None:
            out.append(m.group(0))
        else:
            desired_lv = max(1, min(6, int(desired_lv)))
            if desired_lv == cur_lv:
                out.append(m.group(0))
            else:
                out.append(f"<h{desired_lv}{attrs}>{inner}</h{desired_lv}>")
        last = m.end()

    out.append(html[last:])
    return "".join(out)


def _ensure_roles_registered():
    """Register custom roles and directives once."""
    global _roles_registered
    if not _roles_registered:
        register_roles()
        register_directives()
        _roles_registered = True


def _convert_mermaid_code_blocks(source: str, line_map: list | None = None) -> str:
    """Turn reST ``code-block:: mermaid`` into a raw mermaid <pre> block.

    ``line_map``：给一个 list 时，每个输出行对应的原源码行号（1-based）追加进去——
    docutils 的节点行号是按转换后文本算的，块事实/诊断要用它映射回原源码，否则 mermaid
    块之后的行号全部偏移，甚至越界（曾把含 mermaid 的文档渲染成 IndexError）。

    Docutils' Pygments-backed code-block rejects unknown lexer names, loses the
    block inside a system message, and never emits ``pre.mermaid`` for the
    browser renderer.  Mermaid source is already text, so emit a raw HTML block
    with the same class the Markdown path uses.
    """
    lines = source.splitlines(keepends=True)
    out: list[str] = []

    def emit(text: str, origin: int) -> None:
        out.append(text)
        if line_map is not None:
            line_map.append(origin)

    i = 0
    literal_indent: int | None = None
    # ``.. code-block:: mermaid``（NoteManager 自己的写法）和 ``.. mermaid::``（sphinxcontrib.mermaid
    # 的指令，Sphinx 工程里常见）都认；后者指令行后面可以跟 ``:alt:``/``:caption:`` 这类选项行
    directive_re = re.compile(r"^(\s*)\.\.\s+(?:(?:code-block|code)::\s*mermaid|mermaid::?)\s*$", re.IGNORECASE)
    option_re = re.compile(r"^\s*:[a-zA-Z][\w-]*:")
    while i < len(lines):
        raw_line = lines[i]
        stripped = raw_line.rstrip("\r\n")
        line_indent = len(raw_line) - len(raw_line.lstrip(" "))
        # A ``::`` block is literal text.  Its contents must not be parsed as
        # reST directives, even if the user demonstrates a mermaid code-block
        # inside it.
        if literal_indent is not None:
            if not raw_line.strip() or line_indent > literal_indent:
                emit(raw_line, i + 1)
                i += 1
                continue
            literal_indent = None
        if stripped.rstrip().endswith("::") and not re.match(
            r"^\s*\.\.\s+\S+::", stripped
        ):
            literal_indent = line_indent
            emit(raw_line, i + 1)
            i += 1
            continue
        match = directive_re.match(stripped)
        if not match:
            emit(raw_line, i + 1)
            i += 1
            continue
        indent = match.group(1)
        base_indent = len(indent)
        j = i + 1
        # Skip blank lines and directive options before the code body.
        while j < len(lines) and not lines[j].strip():
            j += 1
        while j < len(lines) and option_re.match(lines[j]):
            j += 1   # ``:alt:`` 等选项行不是图源码
        while j < len(lines) and not lines[j].strip():
            j += 1
        body: list[str] = []
        while j < len(lines):
            raw = lines[j]
            if not raw.strip():
                body.append("")
                j += 1
                continue
            # 缩进按空格和制表符一起算：代码体里混一个 Tab 以前被当成“缩进为 0、块结束”，
            # 图从那一行起被截掉（object 编辑器按自己的规则找块，所以它看着是对的）
            current_indent = len(raw) - len(raw.lstrip(" \t"))
            if current_indent <= base_indent:
                break
            body.append(raw.rstrip("\r\n"))
            j += 1
        # Dedent by the smallest nonblank body indentation.
        nonblank = [line for line in body if line.strip()]
        dedent = min((len(line) - len(line.lstrip(" \t")) for line in nonblank), default=0)
        code_lines = [
            (line[dedent:] if line.strip() else "")
            for line in body
        ]
        while code_lines and code_lines[0] == "":
            code_lines.pop(0)
        while code_lines and code_lines[-1] == "":
            code_lines.pop()
        # 每一行都要单独缩进成 raw 块的内容行：以前把整段塞在一行里，第二行起顶格，
        # docutils 当成“显式标记没有空行就结束”，正文里混进 system-message（或者被截成
        # 两段），只有源码缩进碰巧 ≥3 格时才看着正常。
        emit(f"{indent}.. raw:: html\n", i + 1)
        emit(f"{indent}\n", i + 1)
        emit(f'{indent}   <pre class="mermaid">\n', i + 1)
        # 代码行各自映射回自己的源码行
        for k, line in enumerate(code_lines):
            emit(f"{indent}   {html.escape(line, quote=False)}\n", min(i + 2 + k, len(lines)))
        emit(f"{indent}   </pre>\n", i + 1)
        # A raw directive is explicit markup; it needs a blank line before the
        # next paragraph.  The body scan consumed the source's trailing blank.
        emit("\n", i + 1)
        i = j
    return "".join(out)


_BLOCK_TAGS = {
    "section": "节", "title": "标题", "subtitle": "副标题", "paragraph": "paragraph",
    "literal_block": "literal_block", "doctest_block": "doctest_block",
    "enumerated_list": "enumerated_list", "bullet_list": "bullet_list", "list_item": "list_item",
    "definition_list": "definition_list", "definition_list_item": "definition_list_item",
    "field_list": "field_list", "field": "field", "field_name": "field_name", "field_body": "field_body",
    "option_list": "option_list", "option_list_item": "option_list_item",
    "block_quote": "block_quote", "line_block": "line_block", "table": "table", "tgroup": "tgroup",
    "transition": "transition", "system_message": "system_message", "comment": "comment",
    "admonition": "admonition", "note": "note", "warning": "warning", "tip": "tip",
    "image": "image", "figure": "figure", "topic": "topic", "sidebar": "sidebar",
    "rubric": "rubric", "target": "target", "pending": "pending", "raw": "raw",
    "cnote": "cnote", "toctree": "toctree", "math_block": "math_block", "container": "container",
}
_INLINE_TAGS = {"Text", "emphasis", "strong", "literal", "reference", "title_reference",
                "footnote_reference", "citation_reference", "substitution_reference",
                "inline", "problematic", "generated"}


def _depth(node) -> int:
    """内容嵌套深度：列表项/字段里的 paragraph 之类为 1 以上。section 是文档结构，
    不计入——否则二级节以下的全部段落都会被当成内部节点。"""
    d = 0
    p = node.parent
    while p is not None and p.tagname != "document":
        if p.tagname in _BLOCK_TAGS and p.tagname != "section":
            d += 1
        p = p.parent
    return d


_CODE_DIRECTIVE_LINE_RE = re.compile(r"^\s*\.\.\s+(code-block|code|sourcecode)::")


def _hint(node) -> str:
    """附在事实上的提示：渲染器认定的类型与源码形态相悖时，说明“若本意是 X 应如何写”。
    只是提示，不是事实，也不改变级别——用户据此判断是自己写错还是渲染器认错。"""
    if node.tagname != "paragraph":
        return ""
    text = node.astext().strip()
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if not lines:
        return ""
    for ln in lines:   # 同一段落里任一行像“没写对的块”，都值得提示
        if re.match(r"^\d+\.\S", ln):
            return "若本意是枚举列表，序号后需空格（如“1. 项”），并与上文空一行"
        if re.match(r"^[-*+]\S", ln):
            return "若本意是项目列表，标记后需空格（如“- 项”），并与上文空一行"
        if re.match(r"^\.\.\s+[\w-]+::", ln):
            return "若本意是指令，`.. name::` 应自成一段（与上文空一行）"
        if ln.endswith("::"):
            return "若本意是字面块，`::` 所在段后需空行，再缩进写内容"
    if len(lines) == 1 and re.match(r"^[=\-~^\"'`]{3,}$", lines[0]) and \
            node.parent is not None and node.parent.tagname == "document":
        return "若本意是标题下划线，应紧贴标题行、长度不短于标题"
    return ""


def _block_facts(doctree, content: str, line_map: list | None = None):
    """遍历 doctree，产出 (line, col, message)：渲染器对每个块的实际认定。
    行号来自 docutils 节点；块结束行取下一个块的起始行减一。
    ``line_map``：转换后文本的行号 → 原源码行号（见 _convert_mermaid_code_blocks）。"""
    src_lines = content.split("\n")
    n_src = len(src_lines)

    def to_src(line: int) -> int:
        if line_map and 1 <= line <= len(line_map):
            line = line_map[line - 1] or line
        return max(1, min(line, n_src))   # 永远不让行号越界
    facts = []
    for node in doctree.findall():
        tag = node.tagname
        if tag in _INLINE_TAGS or tag not in _BLOCK_TAGS:
            continue
        depth = _depth(node)
        if depth >= 2 or tag == "section":
            continue   # 内部节点由父块代表；section 与它的标题重复
        line = getattr(node, "line", None)
        if not line:
            # 容器类节点（admonition、toctree…）没有行号，取其子树里最早的行
            for sub in node.findall():
                if getattr(sub, "line", None):
                    line = sub.line
                    break
        if not line:
            continue
        facts.append((to_src(int(line)), node, depth))
    facts.sort(key=lambda f: f[0])
    out = []
    for i, (line, node, depth) in enumerate(facts):
        end = facts[i + 1][0] - 1 if i + 1 < len(facts) else None
        if end is not None:
            end = max(line, min(end, n_src))
        while end and end > line and not src_lines[end - 1].strip():
            end -= 1   # 结束行不算尾部空行
        tag = node.tagname
        label = _BLOCK_TAGS.get(tag, tag)
        text = node.astext()
        detail = ""
        if tag in ("enumerated_list", "bullet_list"):
            detail = f"（{len(node.children)} 项）"
        elif tag == "paragraph":
            detail = f"（{len(text.strip())} 字）"
        elif tag == "system_message":
            detail = "（" + text.strip().splitlines()[0][:80] + "）"
        rng = f"{line}-{end}" if end and end > line else f"{line}"
        msg = f"块 {rng} {label}{detail}，深度 {depth}"
        h = _hint(node)
        if not h and tag in ("paragraph", "definition_list", "definition_list_item") and end is not None \
                and line - 1 < len(src_lines) and src_lines[line - 1].rstrip().endswith("::") and end < len(src_lines) \
                and src_lines[end].strip():
            # `::` 后紧跟非空行：docutils 会把下一行卷进字面块，甚至把 `::` 行认成定义列表词条，用户看不出为什么
            h = "`::` 后面没有空行，紧跟的一行会被卷进（或打断）字面块；若下一行是正文，`::` 后要空一行"
        if h:
            msg += f"。提示：{h}"
        out.append((line, 1, msg))
    return out


def _swallowed_code_directives(processed: str, doctree, line_map, n_src: int) -> list[tuple[int, str]]:
    """找出 `.. code-block::` 前缺空行、被 docutils 卷进段落的行。

    指令前没有空行时，docutils 把它当普通段落文字（代码块静默不渲染）；这种写法不一定触发
    docutils 警告（比如代码里的 `*` 恰好配对），所以在块事实之外单独给一条 warn。
    判断依据：段落节点覆盖的非空源码行（段落止于空行），且该行文本确实出现在段落 astext 里；
    这样不会把规范写法或字面块里演示指令的正文误报。返回 [(原源码行号, 指令名)]。"""
    proc_lines = processed.split("\n")
    paragraphs: list[tuple[int, int, str]] = []
    for node in doctree.findall():
        if node.tagname != "paragraph":
            continue
        start = getattr(node, "line", None)
        if not start:
            continue
        start = int(start)
        end = len(proc_lines)
        for i in range(start - 1, len(proc_lines)):
            if not proc_lines[i].strip():
                end = i   # 空行前一行的行号（1-based）
                break
        paragraphs.append((start, end, node.astext()))

    def to_src(line: int) -> int:
        if line_map and 1 <= line <= len(line_map):
            line = line_map[line - 1] or line
        return max(1, min(line, n_src))

    out: list[tuple[int, str]] = []
    for idx, line in enumerate(proc_lines, 1):
        m = _CODE_DIRECTIVE_LINE_RE.match(line)
        if not m:
            continue
        text = line.strip()
        if any(start <= idx <= end and text in astext for start, end, astext in paragraphs):
            out.append((to_src(idx), m.group(1).lower()))
    return out


def render_rst(content: str, source_path: str = "<string>", diag=None, *, note_path=None) -> dict:
    """Render RST content to HTML.

    ``diag`` 给出时，docutils 警告（带行号）与过程计数写入其中（见 docs/source-review.md）。

    设置环境变量 ``NOTEMANAGER_RST_DIAG=1``（或 ``true``/``yes``/``on``）时，会在
    ``warnings`` 末尾附加多段 ``[RST诊断]`` 文本：源码启发式候选节、docutils 原始
    ``<h1>``+``<section>`` 深度、以及 ``fix_docutils_html5_heading_levels`` 之后的
    ``<h1>``…``<h6>`` 列表，便于与 docutils 行为对照。

    Args:
        content: The RST source text.
        source_path: Source file path for error reporting.
        note_path: 笔记在磁盘上的绝对路径（可选）。给出时 toctree 才能解析条目、展开
            ``:glob:``（条目按“相对本文档的 docname”解析）。

    Returns:
        Dict with keys: body (str), toc (str), warnings (list[str]).
    """
    _ensure_roles_registered()

    # Pre-process: strip unsupported roles to prevent error nodes
    processed, ignored_roles = _strip_unsupported_roles(content)
    mermaid_line_map: list = []
    processed = _convert_mermaid_code_blocks(processed, mermaid_line_map)

    warnings = []
    if ignored_roles:
        from notemanager import i18n
        unique = sorted(set(r[0] for r in ignored_roles))
        if unique:
            details = "; ".join(f":{r[0]}:`{r[1]}`" for r in ignored_roles if r[1])
            msg = i18n.t("check.rst.ignored_roles", roles=", ".join(unique))
            if details:
                msg += i18n.t("check.rst.ignored_roles_eg", details=details)
            warnings.append(msg)

    warning_stream = io.StringIO()

    if _rst_diagnostics_enabled():
        warnings.append(_rst_diagnostic_source_block(source_path, processed))

    settings = {
        "input_encoding": "utf-8",
        "output_encoding": "utf-8",
        # Collect docutils warnings/errors (unknown directives, malformed
        # markup, missing targets) into the diagnostics panel.  System-message
        # HTML is still stripped from the rendered body below.
        "report_level": 2,
        "halt_level": 6,
        # docutils 默认给 code-block 输出长类名（keyword/name/…），页面注入的却是
        # Pygments 短类名 CSS（.k/.kt/.c1…），高亮不生效；用 short 让类名与 CSS 对齐。
        "syntax_highlight": "short",
        "file_insertion_enabled": False,
        "raw_enabled": True,
        "stylesheet_path": None,
        "embed_stylesheet": False,
        "initial_header_level": 1,
        # Emit TeX wrappers (\(...\), \begin{equation*}...\end{equation*})
        # instead of HTML fallback glyph layout, so frontend KaTeX can typeset
        # consistent fractions/square roots across browsers.
        "math_output": "MathJax",
        "warning_stream": warning_stream,
    }

    # toctree 要按笔记在磁盘上的位置解析条目（相对本文档的路径、:glob: 展开）
    from notemanager.renderer.directives import ToctreeResolver

    settings["nm_toctree"] = ToctreeResolver(note_path, diag)
    settings["nm_diag"] = diag

    # Some docutils math backends print parser diagnostics directly to stderr
    # (e.g. "* Unknown command \\iff"), bypassing warning_stream.
    # Capture them to keep CLI/export progress output clean.
    stderr_stream = io.StringIO()
    with contextlib.redirect_stderr(stderr_stream):
        # 与 publish_parts 等价，但保留 publisher：块级渲染事实需要带行号的 doctree
        _out, publisher = publish_programmatically(
            source=processed, source_path=source_path, source_class=docutils_io.StringInput,
            destination_class=docutils_io.StringOutput, destination=None, destination_path=None,
            reader=None, reader_name="standalone", parser=None, parser_name="restructuredtext",
            writer=None, writer_name="html5_polyglot",
            settings=None, settings_spec=None, settings_overrides=settings,
            config_section=None, enable_exit_status=False)
        parts = publisher.writer.parts
        doctree = publisher.document

    body = parts.get("html_body", "")

    # Collect docutils warnings
    warning_text = warning_stream.getvalue().strip()
    if warning_text:
        for line in warning_text.splitlines():
            line = line.strip()
            if line:
                m_ln = re.match(r"^<string>:(\d+):\s*(?:\((\w+)/\d+\)\s*)?", line)
                if diag is not None and m_ln:
                    lvl = "error" if (m_ln.group(2) or "").lower() == "error" else "warn"
                    diag.add(lvl, re.sub(r"^<string>:\d+:\s*", "", line), line=int(m_ln.group(1)))
                line = re.sub(r"^<string>:\d+:\s*", "", line)
                warnings.append(line)
    stderr_text = stderr_stream.getvalue().strip()
    if stderr_text:
        for line in stderr_text.splitlines():
            line = line.strip()
            if not line:
                continue
            # These lines are high-frequency parser noise in export logs; keep
            # other stderr diagnostics visible to users.
            if line.startswith("* Unknown command "):
                continue
            warnings.append(line)

    # `.. code-block::` 之前没空行：docutils 会把指令行卷进段落，代码块静默变成普通文字。
    # 这种写法 docutils 不一定报警（比如代码里的 `*` 恰好配对），单独给一条带行号的 warn。
    for line_no, directive in _swallowed_code_directives(
            processed, doctree, mermaid_line_map, len(content.split("\n"))):
        msg = (f"`.. {directive}::` 前缺少空行，docutils 会把它当普通文字（代码块不会渲染）；"
               f"在本行前补一个空行")
        if diag is not None:
            diag.add("warn", msg, line=line_no)
        warnings.append(f"第 {line_no} 行：{msg}")

    # Post-processing pipeline
    body = _strip_system_messages(body)
    body = _escape_literal_blocks(body)
    body = _strip_problematic_spans(body)
    html_before_heading_fix = body
    # docutils html5_polyglot uses <h1> for every section; fix before TOC/numbering
    body = fix_docutils_html5_heading_levels(body)
    html_after_heading_fix = body
    body, docinfo = _extract_and_strip_docinfo(body)
    if docinfo:
        warnings.append(f"文档信息: {docinfo}")
    if diag is not None:
        if ignored_roles:
            # 忽略的 role 没有解析器行号，取源码里该 role 的首次出现位置
            seen: set[str] = set()
            for role, _text in ignored_roles:
                if role in seen:
                    continue
                seen.add(role)
                # 源码里可能带 domain 前缀（:py:func:），剥离时只留了 role 名
                m = re.search(rf"(?<![\w:]):(?:[\w-]+:)?{re.escape(role)}:`", content)
                diag.add("warn", f"已忽略不支持的 role :{role}:，内容原样移除",
                         line=(content.count("\n", 0, m.start()) + 1 if m else 0),
                         col=(m.start() - content.rfind("\n", 0, m.start()) if m else 1))
        if docinfo:
            diag.add("info", f"文档信息: {docinfo}")
        # 块级渲染事实（docs/quickfix-diagnostics.md）：渲染器对每个块的实际认定，
        # 是发现“用户写错”与“渲染器认错”的共同证据；可疑形态附提示，不改级别
        for line_no, col_no, msg in _block_facts(doctree, content, mermaid_line_map):
            diag.add("info", msg, line=line_no, col=col_no)
    dtags = _extract_dtags(body)
    body = _strip_dtags(body)
    body = _normalize_literal_block_markers(body)
    body = mark_diagram_code_blocks(body)
    body = clean_paragraph_newlines(body)
    body = _inject_term_anchors(body)

    # Repair heading levels (and therefore TOC levels) based on source hierarchy
    # before we extract headings and generate TOC/section numbers.
    body = _rst_repair_heading_levels_by_source_hierarchy(processed, body)

    # (Optional) keep a debug snapshot of final heading levels.
    # Extract heading info for TOC (before numbering)
    headings = _extract_headings(body)

    # Add section numbers
    body, id_to_number = add_section_numbers(body)

    # Generate TOC
    toc_html = generate_toc_from_headings(headings)
    if toc_html and id_to_number:
        toc_html = add_toc_numbers(toc_html, id_to_number)

    if _rst_diagnostics_enabled():
        warnings.extend(
            _rst_diagnostic_html_blocks(html_before_heading_fix, html_after_heading_fix)
        )
        warnings.append(_rst_diagnostic_after_heading_repair(body))

    heading_lines = _build_heading_line_map(content, headings)

    # The HTMLParser-based post-processors decode character references while
    # walking the document, so escape literal blocks one final time.
    body = _escape_literal_blocks(body)
    body = _escape_line_block_tags(body)

    return {"body": body, "toc": toc_html, "warnings": warnings, "dtags": dtags,
            "heading_lines": heading_lines}


# ---------------------------------------------------------------------------
# Heading extraction
# ---------------------------------------------------------------------------

def _extract_headings(html):
    """Extract heading info (level, id, text) from HTML.

    docutils puts the id on the wrapping <section> tag, not on the <hN> tag.
    We match <section id="X"> followed by <hN>text</hN> to extract headings.
    """
    headings = []
    # Match <section id="X">...<hN>text</hN> (non-greedy between section and heading)
    for m in re.finditer(
        r'<section[^>]*\bid="([^"]*)"[^>]*>.*?<(h[1-6])\b[^>]*>(.*?)</\2>',
        html,
        re.DOTALL,
    ):
        hid, tag, text = m.group(1), m.group(2), m.group(3)
        text = re.sub(r"<[^>]+>", "", text).strip()
        if text:
            headings.append({"level": int(tag[1]), "id": hid, "text": text})
    return headings


# ---------------------------------------------------------------------------
# Pre-processing
# ---------------------------------------------------------------------------

def _strip_unsupported_roles(text):
    """Remove unsupported RST roles to prevent error nodes in output."""
    from docutils.parsers.rst import roles as _roles_mod

    known_roles = set()
    known_roles.update(name.lower() for name in getattr(_roles_mod, "_roles", {}).keys())
    for name, handler in getattr(_roles_mod, "_role_registry", {}).items():
        if getattr(handler, "__name__", "") == "unimplemented_role":
            continue
        known_roles.add(name.lower())

    if not known_roles:
        return text, []

    passthrough_roles = set()
    ignored = []

    def _repl(match):
        role_name = match.group(1)
        role_content = match.group(2)
        if role_name.lower() in passthrough_roles:
            return role_content
        if role_name.lower() in known_roles:
            return match.group(0)
        ignored.append((role_name, role_content))
        return ""

    sanitized = re.sub(r":([a-zA-Z][\w-]*):`([^`\n]*)`", _repl, text)
    return sanitized, ignored


# ---------------------------------------------------------------------------
# Post-processing
# ---------------------------------------------------------------------------

def _strip_system_messages(html):
    """Remove docutils system-message divs from HTML output."""
    html = re.sub(
        r'<div class="system-message[^"]*">.*?</div>',
        "",
        html,
        flags=re.DOTALL,
    )
    return html.strip()


def _strip_problematic_spans(html):
    """Remove docutils problematic spans (error markers)."""
    return re.sub(
        r'<span class="problematic"[^>]*>.*?</span>',
        "",
        html,
        flags=re.DOTALL,
    )


def _extract_and_strip_docinfo(html):
    """Extract metadata from docinfo and strip it from body.

    Returns (html, docinfo_text) where docinfo_text is a human-readable
    summary like "Author: X, Version: Y".
    """
    docinfo_text = ""
    m = re.search(r'<dl class="docinfo[^"]*"[^>]*>(.*?)</dl>', html, re.DOTALL)
    if m:
        # Extract field name-value pairs
        fields = re.findall(
            r'<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>',
            m.group(1),
            re.DOTALL,
        )
        parts = []
        for name, value in fields:
            name = re.sub(r"<[^>]+>", "", name).strip().rstrip(":")
            value = re.sub(r"<[^>]+>", "", value).strip()
            parts.append(f"{name}: {value}")
        docinfo_text = ", ".join(parts)
        html = html[:m.start()] + html[m.end():]
    return html, docinfo_text


def _extract_dtags(html):
    """Extract dtag text from HTML before stripping."""
    tags = []
    for m in re.finditer(r'<span class="dtag"[^>]*>([^<]+)</span>', html):
        for tag in m.group(1).split(","):
            tag = tag.strip()
            if tag and tag not in tags:
                tags.append(tag)
    return tags


def _strip_dtags(html):
    """Remove dtag spans from body — they are for index only."""
    # Remove <span class="dtag">...</span> and clean up empty <p> wrappers
    html = re.sub(r'<span class="dtag"[^>]*>.*?</span>', "", html, flags=re.DOTALL)
    # Clean up empty paragraphs left behind
    html = re.sub(r'<p>\s*</p>', "", html)
    return html


_LITERAL_BLOCK_RE = re.compile(
    r'(<pre class="literal-block"[^>]*>)(.*?)(</pre>)',
    re.DOTALL,
)
_ENTITY_RE = re.compile(r"&(?!(?:#\d+|#x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]+);)")


_ESCAPED_ENTITY_RE = re.compile(r"&amp;(#\d+|#x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]+);")


def _escape_literal_blocks(html: str) -> str:
    """Escape literal-block text before the browser parses it as HTML.

    docutils' html5 writer leaves a literal block unchanged when it starts
    with something that resembles a tag, so source such as ``<AI的答复>``
    would otherwise disappear as an unknown HTML element. After docutils:
    a raw ``<`` is already ``&lt;``，while a *written* entity ``&lt;`` became
    ``&amp;lt;``——把后者还原一层，字面块里的实体和正文一样按实体解释
    （``&lt;`` 显示成 ``<``），裸的尖括号仍然是原样的文字。
    """
    def repl(match):
        content = _ENTITY_RE.sub("&amp;", match.group(2))
        content = content.replace("<", "&lt;").replace(">", "&gt;")
        content = _ESCAPED_ENTITY_RE.sub(r"&\1;", content)
        return match.group(1) + content + match.group(3)

    return _LITERAL_BLOCK_RE.sub(repl, html)


_LINE_BLOCK_RE = re.compile(
    r'(<div class="line">)(.*?)(</div>)',
    re.DOTALL,
)
_LINE_TAG_RE = re.compile(r'</?([^\s>/]+)(?:\s[^>]*)?>')
_LINE_ALLOWED_TAGS = {
    "a", "span", "code", "em", "strong", "b", "i", "u", "br",
    "sup", "sub", "del", "ins", "mark",
}


def _escape_line_block_tags(html_text: str) -> str:
    """Escape unknown raw tags inside RST line blocks.

    Inline roles produce known tags (``a``/``span``/...), but source text such
    as ``<我的意见>`` or ``<AI的答复>`` must remain visible text, not become
    empty unknown elements in the browser.
    """
    def escape_content(match):
        def replace_tag(tag_match):
            name = tag_match.group(1).lower()
            if name in _LINE_ALLOWED_TAGS:
                return tag_match.group(0)
            return html.escape(tag_match.group(0), quote=False)

        content = _LINE_TAG_RE.sub(replace_tag, match.group(2))
        return match.group(1) + content + match.group(3)

    return _LINE_BLOCK_RE.sub(escape_content, html_text)


def _normalize_literal_block_markers(html):
    """Remove visible colons before literal blocks."""
    pattern = re.compile(
        r'(<p\b[^>]*>.*?)(\s*:+)(</p>\s*<pre class="literal-block")',
        re.DOTALL,
    )
    return pattern.sub(r"\1\3", html)


def _inject_term_anchors(html: str) -> str:
    """Inject stable ids for index-term / dtag spans to improve result jump precision."""
    idx = 0
    dtag = 0

    def repl_index(m):
        nonlocal idx
        attrs = m.group(1) or ""
        if re.search(r'\bid="[^"]+"', attrs):
            return m.group(0)
        idx += 1
        return f'<span class="index-term" id="nm-index-{idx}"{attrs}>{m.group(2)}</span>'

    def repl_dtag(m):
        nonlocal dtag
        attrs = m.group(1) or ""
        if re.search(r'\bid="[^"]+"', attrs):
            return m.group(0)
        dtag += 1
        return f'<span class="dtag" id="nm-dtag-{dtag}"{attrs}>{m.group(2)}</span>'

    html = re.sub(r'<span class="index-term"([^>]*)>(.*?)</span>', repl_index, html, flags=re.DOTALL)
    html = re.sub(r'<span class="dtag"([^>]*)>(.*?)</span>', repl_dtag, html, flags=re.DOTALL)
    return html
