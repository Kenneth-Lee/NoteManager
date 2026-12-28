"""Search index builder for NoteManager.

Extracts structured entries from rendered HTML:
- chapter: section headings with anchors
- dtag: document tags
- index: inline index terms (:index: role)
- label: cross-reference anchors (.. _label:)
- index-directive: .. index:: entries from RST source
- grep: text blocks from rendered main content (not raw source)
"""

from __future__ import annotations

import json
import posixpath
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
from notemanager.page_paths import page_rel_path

from notemanager.encoding import read_source_text, SourceDecodeError
from notemanager.index_body import extract_render_panel_inner_html
from notemanager.renderer.frontmatter import extract_frontmatter

# <section id="xxx">...<hN>title</hN>
_SECTION_HEADING_RE = re.compile(
    r'<section[^>]*\bid="([^"]+)"[^>]*>.*?<h(\d+)>(.*?)</h\2>',
    re.DOTALL,
)

# <hN id="xxx">title</hN>  (Markdown-style, no section wrapper)
_DIRECT_HEADING_RE = re.compile(
    r'<h(\d+)\s[^>]*\bid="([^"]+)"[^>]*>(.*?)</h\1>',
    re.DOTALL,
)

# Doc title in RST html5 output: <main id="doc-id"><h1 class="title">Title</h1>
_DOC_TITLE_RE = re.compile(
    r'<main[^>]*\bid="([^"]+)"[^>]*>\s*<h1[^>]*\bclass="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</h1>',
    re.DOTALL,
)
_MAIN_ID_RE = re.compile(r'<main[^>]*\bid="([^"]+)"', re.DOTALL)

# <span class="dtag" id="...">tag1, tag2</span>
_DTAG_RE = re.compile(r'<span class="dtag"([^>]*)>([^<]+)</span>')

# <span class="index-term" id="...">term</span>
_INDEX_TERM_RE = re.compile(r'<span class="index-term"([^>]*)>([^<]+)</span>')

# .. index:: term
_RST_INDEX_DIRECTIVE_RE = re.compile(r'^\.\.\s+index::\s+(.+)$', re.MULTILINE)

_GREP_BLOCK_TAGS = frozenset({
    "p", "li", "h1", "h2", "h3", "h4", "h5", "h6",
    "td", "th", "blockquote", "pre", "dt", "dd", "caption",
    # Sphinx / HTML5 常见容器，避免正文落在 section/main 的直接文本节点里被漏抽
    "section", "main", "article",
})
_GREP_SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})
_MAX_GREP_NODES_PER_DOC = 600
_MAX_GREP_TEXT_LEN = 4000


def parse_search_query(query: str) -> tuple[str | None, str]:
    """解析 ``chapter:`` / ``grep:`` 等前缀，返回 (类型或 None, 核心查询串)。"""
    raw = query.strip()
    m = re.match(
        r"^(chapter|label|index|dtag|grep|dgrep|fname|fn):\s*(.*)$",
        raw,
        re.IGNORECASE,
    )
    if m:
        core = (m.group(2) or "").strip()
        typ = m.group(1).lower()
        if typ == "fname":
            typ = "fn"
        elif typ == "dgrep":
            # 终端侧没有“当前目录”上下文：和 Web 的 dgrep 一样按 grep 语义
            # 搜全文，范围取整个工程。
            typ = "grep"
        return typ, core
    return None, raw


def _directory_search_entries(entries: list[dict]) -> list[dict]:
    """Build virtual directory entries from the paths of indexed documents.

    Directories are not separate files in the search index/FK model, so derive
    them from document paths for ``fn:`` searches in the Web fallback and CLI.
    Root itself is represented by the project landing page, not an entry.
    """
    seen: set[str] = set()
    out: list[dict] = []
    for entry in entries:
        path = str(entry.get("path") or "").split("#", 1)[0].replace("\\", "/")
        parent = posixpath.dirname(path)
        while parent:
            if parent not in seen:
                seen.add(parent)
                out.append({
                    "type": "dir",
                    "title": posixpath.basename(parent),
                    "path": "index.html#nm-dir=" + quote(parent, safe=""),
                    "text": parent + "/",
                    "snippet": "目录: " + parent + "/",
                })
            parent = posixpath.dirname(parent)
    return out


def filter_search_documents(
    entries: list,
    query: str,
    *,
    limit: int = 500,
) -> list:
    """按与 Web 侧一致的规则过滤索引条目（正则，默认忽略大小写）。"""
    typ, core = parse_search_query(query)
    if not core:
        return []
    try:
        rex = re.compile(core, re.IGNORECASE)
    except re.error:
        rex = re.compile(re.escape(core), re.IGNORECASE)
    fn_mode = typ == "fn"
    candidates = entries + _directory_search_entries(entries) if fn_mode else entries
    results = []
    for e in candidates:
        if fn_mode:
            if e.get("type") not in ("fname", "dir"):
                continue
        elif typ is None and e.get("type") == "grep":
            continue
        elif typ and e.get("type") != typ:
            continue
        title = e.get("title", "") or ""
        text = e.get("text", "") or ""
        snippet = e.get("snippet", "") or ""
        if rex.search(title) or rex.search(text) or rex.search(snippet):
            results.append(e)
            if len(results) >= limit:
                break
    return results


def grep_project_sources(
    project_root: str | Path,
    pattern: str,
    *,
    limit: int = 5000,
    scope: str = "",
    search_type: str = "grep",
    allowed_html: set[str] | None = None,
) -> list[dict]:
    """逐行扫描工程内笔记源文件（与 WebUI `/api/grep_start` 完全同源）。"""
    from notemanager.scanner import scan_directory

    pat = (pattern or "").strip()
    if not pat:
        return []
    try:
        rgx = re.compile(pat, re.IGNORECASE)
    except re.error:
        rgx = re.compile(re.escape(pat), re.IGNORECASE)

    scope_prefix = str(scope or "").replace("\\", "/").strip("/")
    if scope_prefix:
        scope_prefix += "/"

    root = Path(project_root).resolve()
    if not root.is_dir():
        return []

    results: list[dict] = []
    cap = max(1, int(limit))
    for fi in scan_directory(root):
        rel_posix = fi.rel_path.as_posix()
        if scope_prefix and not rel_posix.startswith(scope_prefix):
            continue
        html_path = page_rel_path(fi.rel_path).as_posix()
        if allowed_html is not None and html_path not in allowed_html:
            continue
        try:
            text = read_source_text(fi.path)[0]
        except (OSError, UnicodeDecodeError, SourceDecodeError):
            continue
        for lineno, ltext in enumerate(text.split("\n"), 1):
            if not rgx.search(ltext):
                continue
            sn = re.sub(r"\s+", " ", ltext).strip()
            if len(sn) > 200:
                mpos = rgx.search(sn)
                s = max(0, mpos.start() - 90) if mpos else 0
                sn = ("…" if s else "") + sn[s : s + 200]
            results.append({
                "type": search_type,
                "title": f"{fi.rel_path.stem}:{lineno}",
                "path": html_path,
                "text": rel_posix,
                "snippet": sn,
                "source_path": rel_posix,
                "line_start": lineno,
            })
            if len(results) >= cap:
                return results
    return results


def search_project_entries(
    project_root: str | Path,
    query: str,
    *,
    limit: int = 200,
    scope: str = "",
) -> list[dict]:
    """统一执行工程搜索（`grep:` 扫源文件，映射查询优先查 SQLite `index.db` 并回退静态 JSON）。"""
    raw = str(query or "").strip()
    if not raw:
        return []
    typ, core = parse_search_query(raw)
    if not core:
        return []
    if typ == "grep":
        stype = "dgrep" if raw.lower().startswith("dgrep:") else "grep"
        return grep_project_sources(
            project_root, core, limit=limit, scope=scope, search_type=stype
        )

    from notemanager import index_query

    root = Path(project_root).resolve()
    live = index_query.search(root, raw, limit=limit, scope=scope)
    if live is not None:
        return live

    index_file = root / ".NoteManager" / "html" / "_index" / "search_index.json"
    if not index_file.is_file():
        return []
    try:
        data = json.loads(index_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    docs = data.get("documents") or []
    return filter_search_documents(docs, raw, limit=limit)


class _GrepBlockExtractor(HTMLParser):
    """从渲染正文中按块级元素抽出纯文本节点（不含 script/style）。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.nodes: list[str] = []
        self._skip = 0
        self._buffers: list[list[str]] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in _GREP_SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        if t in _GREP_BLOCK_TAGS:
            self._buffers.append([])

    def handle_endtag(self, tag):
        t = tag.lower()
        if self._skip:
            if t in _GREP_SKIP_TAGS:
                self._skip -= 1
            return
        if t in _GREP_BLOCK_TAGS and self._buffers:
            buf = self._buffers.pop()
            raw = "".join(buf)
            text = _grep_normalize_text(raw)
            if len(text) >= 2:
                self.nodes.append(text[:_MAX_GREP_TEXT_LEN])

    def handle_data(self, data):
        if self._skip or not self._buffers:
            return
        self._buffers[-1].append(data)

    def close(self) -> None:
        super().close()
        while self._buffers:
            buf = self._buffers.pop()
            text = _grep_normalize_text("".join(buf))
            if len(text) >= 2:
                self.nodes.append(text[:_MAX_GREP_TEXT_LEN])


def _grep_normalize_text(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _extract_grep_nodes(entries: list, path: str, body_html: str, doc_title: str) -> None:
    """从单页渲染正文中追加 type=grep 的索引条目。"""
    try:
        parser = _GrepBlockExtractor()
        parser.feed(body_html)
        parser.close()
    except Exception:
        return
    nodes = parser.nodes[:_MAX_GREP_NODES_PER_DOC]
    base_title = (doc_title or Path(path).stem or "文档")[:120]
    for node_text in nodes:
        snip = node_text[:160] + ("…" if len(node_text) > 160 else "")
        entries.append({
            "type": "grep",
            "title": base_title,
            "path": path,
            "text": node_text,
            "snippet": snip,
        })


def build_entries(
    documents: list[dict],
    ref_labels: dict[str, str] | None = None,
    rst_index_directives: dict[str, list[str]] | None = None,
    dtags_per_doc: dict[str, list[str]] | None = None,
    rst_title_index_roles: dict[str, list[str]] | None = None,
) -> list[dict]:
    """Return categorized search entries for rendered documents.

    This is the in-memory half of :func:`build_index`; the editor save path uses
    it for one note at a time so it does not have to rebuild the whole index.
    """
    entries = []
    main_anchor_by_path: dict[str, str] = {}

    for doc in documents:
        # HTML 相对路径在索引/导出里一律用 POSIX 分隔符：Windows 上 str(Path)
        # 会带反斜杠，既进不了 SQLite 的 html_to_src（posix 键）查找，也会让
        # 离线/导出的浏览器搜索派生不出目录（它们按 '/' 切路径）。
        path = str(doc["path"]).replace("\\", "/")
        body = doc["body"]
        if 'id="nm-panel-render"' in body:
            body = extract_render_panel_inner_html(body)
        m_main = _MAIN_ID_RE.search(body)
        if m_main:
            main_anchor_by_path[path] = m_main.group(1)
        title = doc.get("title") or ""
        _extract_fname(entries, path, title, doc.get("source_path"))
        _extract_chapters(entries, path, body)
        _extract_dtags(entries, path, body)
        _extract_index_terms(entries, path, body)
        _extract_grep_nodes(entries, path, body, title)

    # Add label entries
    if ref_labels:
        for label, target_path in ref_labels.items():
            target_path = str(target_path).replace("\\", "/")
            entries.append({
                "type": "label",
                "title": label,
                "path": target_path if "#" in target_path else f"{target_path}#{label}",
                "text": label,
                "snippet": f"标签锚点: {label}",
            })

    # Add .. index:: directive entries
    if rst_index_directives:
        for path, terms in rst_index_directives.items():
            html_path = page_rel_path(path).as_posix()
            for term in terms:
                entries.append({
                    "type": "index",
                    "title": term.strip(),
                    "path": html_path,
                    "text": term.strip(),
                    "snippet": f"索引条目: {term.strip()}",
                })

    # Add index roles that docutils rendered as empty index-term spans
    # (typically ``:index:`term``` on a section-title line).
    if rst_title_index_roles:
        seen_terms = {
            (str(e.get("path", "")).split("#", 1)[0], str(e.get("text", "")).strip())
            for e in entries
            if e.get("type") == "index"
        }
        for path, terms in rst_title_index_roles.items():
            html_path = page_rel_path(path).as_posix()
            main_anchor = main_anchor_by_path.get(html_path, "")
            target = f"{html_path}#{main_anchor}" if main_anchor else html_path
            for term in terms:
                term = term.strip()
                if term and (html_path, term) not in seen_terms:
                    seen_terms.add((html_path, term))
                    entries.append({
                        "type": "index",
                        "title": term,
                        "path": target,
                        "text": term,
                        "snippet": f"索引条目: {term}",
                    })

    # Add pre-extracted dtag entries
    if dtags_per_doc:
        seen = set()
        for rel_path, tags in dtags_per_doc.items():
            html_path = page_rel_path(rel_path).as_posix()
            main_anchor = main_anchor_by_path.get(html_path, "")
            target = f"{html_path}#{main_anchor}" if main_anchor else html_path
            for tag in tags:
                tag = tag.strip()
                if tag and (html_path, tag) not in seen:
                    seen.add((html_path, tag))
                    entries.append({
                        "type": "dtag",
                        "title": tag,
                        "path": target,
                        "text": tag,
                        "snippet": f"文档标签: {tag}",
                    })
    for entry in entries:
        entry["path"] = str(entry.get("path") or "").replace("\\", "/")
    return entries


def build_index(
    documents: list[dict],
    output_dir: Path,
    ref_labels: dict[str, str] | None = None,
    rst_index_directives: dict[str, list[str]] | None = None,
    dtags_per_doc: dict[str, list[str]] | None = None,
    rst_title_index_roles: dict[str, list[str]] | None = None,
) -> int:
    """Build a categorized search index from rendered HTML documents.

    Args:
        documents: List of dicts with 'title', 'path', 'body' keys.
        output_dir: Directory to write search_index.json to.
        ref_labels: Mapping of label names to HTML file paths.
        rst_index_directives: Mapping of path -> list of index terms
            extracted from RST ``.. index::`` directives.
        dtags_per_doc: Mapping of rel_path -> list of dtag strings
            extracted from source before stripping.
        rst_title_index_roles: Mapping of RST path -> inline index terms
            appearing on section-title lines.
    """
    entries = build_entries(
        documents, ref_labels, rst_index_directives, dtags_per_doc,
        rst_title_index_roles,
    )
    data = {"documents": entries}
    output_path = output_dir / "search_index.json"
    output_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return len(entries)


def _extract_chapters(entries: list, path: str, html: str) -> None:
    """Extract section headings from rendered HTML."""
    seen_ids = set()
    # RST document title style: <main id="..."><h1 class="title">...</h1>
    m = _DOC_TITLE_RE.search(html)
    if m:
        heading_id = m.group(1)
        title = _normalize_heading_text(_strip_tags(m.group(2)))
        if title:
            seen_ids.add(heading_id)
            entries.append({
                "type": "chapter",
                "title": title,
                "path": f"{path}#{heading_id}",
                "text": title,
                "snippet": f"H1: {title}",
            })
    # RST style: <section id="xxx">...<hN>title</hN>
    for match in _SECTION_HEADING_RE.finditer(html):
        section_id = match.group(1)
        level = int(match.group(2))
        title = _normalize_heading_text(_strip_tags(match.group(3)))
        if not title:
            continue
        seen_ids.add(section_id)
        entries.append({
            "type": "chapter",
            "title": title,
            "path": f"{path}#{section_id}",
            "text": title,
            "snippet": f"H{level}: {title}",
        })
    # Markdown style: <hN id="xxx">title</hN>
    for match in _DIRECT_HEADING_RE.finditer(html):
        level = int(match.group(1))
        heading_id = match.group(2)
        title = _normalize_heading_text(_strip_tags(match.group(3)))
        if not title or heading_id in seen_ids:
            continue
        seen_ids.add(heading_id)
        entries.append({
            "type": "chapter",
            "title": title,
            "path": f"{path}#{heading_id}",
            "text": title,
            "snippet": f"H{level}: {title}",
        })


def _extract_dtags(entries: list, path: str, html: str) -> None:
    """Extract document tags from rendered HTML."""
    seen = set()
    for match in _DTAG_RE.finditer(html):
        attrs = match.group(1) or ""
        raw = match.group(2)
        id_m = re.search(r'\bid="([^"]+)"', attrs)
        anchor = id_m.group(1) if id_m else ""
        target = f"{path}#{anchor}" if anchor else path
        for tag in raw.split(","):
            tag = tag.strip()
            if tag and (path, tag) not in seen:
                seen.add((path, tag))
                entries.append({
                    "type": "dtag",
                    "title": tag,
                    "path": target,
                    "text": tag,
                    "snippet": f"文档标签: {tag}",
                })


def _extract_index_terms(entries: list, path: str, html: str) -> None:
    """Extract inline index terms from rendered HTML."""
    seen = set()
    for match in _INDEX_TERM_RE.finditer(html):
        attrs = match.group(1) or ""
        term = match.group(2).strip()
        id_m = re.search(r'\bid="([^"]+)"', attrs)
        anchor = id_m.group(1) if id_m else ""
        target = f"{path}#{anchor}" if anchor else path
        if term and (path, term) not in seen:
            seen.add((path, term))
            entries.append({
                "type": "index",
                "title": term,
                "path": target,
                "text": term,
                "snippet": f"索引条目: {term}",
            })


def _extract_fname(
    entries: list,
    path: str,
    doc_title: str,
    source_path: str | None = None,
) -> None:
    """Add filename-based entries for fast file-name lookup."""
    p = Path(path)
    src = Path(source_path) if source_path else p
    stem = src.stem.strip()
    name = src.name.strip()
    title = (doc_title or stem or name).strip()
    entries.append({
        "type": "fname",
        "title": stem or name,
        "path": path,
        "text": name,
        "snippet": f"文件: {name} | 标题: {title}",
    })


_FENCED_BLOCK_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[^\n]*\n[\s\S]*?^[ \t]*\1[ \t]*$", re.M)
_INLINE_CODE_RE = re.compile(r"(`+)(?:(?!\1).)+\1", re.S)


def _strip_code_for_tags(content: str) -> str:
    """去掉围栏代码块和行内代码，再找 ``#标签``。

    代码里的 ``#`` 不是标签：mermaid 的 ``style A fill:#e8f0fe``、CSS 的 ``color:#1c2b45``
    曾经被当成标签，临时渲染页的标签区冒出一堆十六进制颜色值。
    """
    content = _FENCED_BLOCK_RE.sub("", content)
    return _INLINE_CODE_RE.sub("", content)


def extract_md_hashtags(content: str) -> list[str]:
    """从 Markdown 源码中抽取行内 ``#标签``（社交/笔记式标签）。

    ``#`` 须出现在行首、空白或常见中英文标点后，避免把 ``[](#锚点)``、ATX 标题
    ``# 标题``（``#`` 后为空格）等误判为标签；围栏代码块和行内代码里的 ``#`` 也不算
    （见 _strip_code_for_tags）。
    """
    content = _strip_code_for_tags(content.lstrip("\ufeff"))
    _MD_HASHTAG_RE = re.compile(
        r"(?:^|[\s:：，。、；！？「」])#([\w\u4e00-\u9fff]+(?:[/+_.-][\w\u4e00-\u9fff]+)*)"
    )
    seen: set[str] = set()
    out: list[str] = []
    for m in _MD_HASHTAG_RE.finditer(content):
        tag = m.group(1).strip()
        if tag and tag not in seen:
            seen.add(tag)
            out.append(tag)
    return out


def extract_dtags_from_sources(files) -> dict[str, list[str]]:
    """Extract :dtag: entries from source files.

    Args:
        files: List of FileInfo objects from the scanner.

    Returns:
        Dict mapping relative source path -> list of dtag strings.
    """
    _DTAG_ROLE_RE = re.compile(r":dtag:`([^`]+)`")
    result: dict[str, list[str]] = {}
    for fi in files:
        try:
            content = read_source_text(fi.path)[0]
        except (OSError, SourceDecodeError):
            continue
        tags: list[str] = []
        if fi.ext == ".rst":
            for m in _DTAG_ROLE_RE.finditer(content):
                for tag in m.group(1).split(","):
                    tag = tag.strip()
                    if tag and tag not in tags:
                        tags.append(tag)
        elif fi.ext in (".md", ".txt"):
            body, fm_tags, _metadata, _warnings = extract_frontmatter(content)
            tags = list(fm_tags)
            if fi.ext == ".md":
                for tag in extract_md_hashtags(body):
                    if tag not in tags:
                        tags.append(tag)
            else:
                for line in body.replace("\r\n", "\n").replace("\r", "\n").splitlines():
                    if not line.startswith("nMr:"):
                        continue
                    comment = line[4:].strip()
                    for match in re.finditer(r"#([^#\n]+)#", comment):
                        for tag in match.group(1).split(","):
                            tag = tag.strip()
                            if tag and tag not in tags:
                                tags.append(tag)
        if tags:
            result[str(fi.rel_path)] = tags
    return result


def extract_rst_index_directives(files) -> dict[str, list[str]]:
    """Extract ``.. index::`` directives from RST source files.

    Args:
        files: List of FileInfo objects from the scanner.

    Returns:
        Dict mapping relative RST path -> list of index terms.
    """
    result = {}
    for fi in files:
        if fi.ext != ".rst":
            continue
        try:
            content = read_source_text(fi.path)[0]
        except (OSError, SourceDecodeError):
            continue
        terms = _RST_INDEX_DIRECTIVE_RE.findall(content)
        if terms:
            result[str(fi.rel_path)] = terms
    return result


def extract_rst_title_index_roles(files) -> dict[str, list[str]]:
    """Extract ``:index:`term``` roles used on RST section-title lines.

    docutils renders an index role in a title as an empty ``index-term`` span
    (the visible heading text is still the term), so the normal HTML-span
    extraction cannot see it.  Mirror the role at source level so
    ``index:term`` still finds the document.
    """
    result: dict[str, list[str]] = {}
    for fi in files:
        if fi.ext != ".rst":
            continue
        try:
            content = read_source_text(fi.path)[0]
        except (OSError, SourceDecodeError):
            continue
        lines = content.splitlines()
        terms: list[str] = []
        for i, line in enumerate(lines):
            if ":index:`" not in line or i + 1 >= len(lines):
                continue
            underline = lines[i + 1].strip()
            if len(underline) < 2 or len(set(underline)) != 1:
                continue
            char = underline[0]
            if char.isalnum() or char.isspace():
                continue
            for match in re.finditer(r":index:`([^`]+)`", line):
                term = match.group(1).strip()
                if term and term not in terms:
                    terms.append(term)
        if terms:
            result[str(fi.rel_path)] = terms
    return result


def _strip_tags(html: str) -> str:
    """Remove HTML tags from a string."""
    return re.sub(r"<[^>]+>", "", html).strip()


def _normalize_heading_text(text: str) -> str:
    """Drop auto section-number prefixes like '1. ' / '1.2. '."""
    t = (text or "").strip()
    return re.sub(r"^\d+(?:\.\d+)*\.\s*", "", t).strip()
