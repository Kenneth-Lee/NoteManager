"""Markdown to HTML renderer."""

import html as _htmlmod
import re

import markdown

from notemanager.indexer import extract_md_hashtags
from notemanager.renderer.postproc import clean_paragraph_newlines
from notemanager.renderer.preformatted import mark_diagram_code_blocks
from notemanager.renderer.frontmatter import extract_frontmatter

# Math spans ($$..$$, $..$, \(..\), \[..\], \begin{align}..) are rendered client-side
# by KaTeX auto-render. Python-Markdown applies backslash escapes (\\ -> \, \{ -> {,
# \! -> ! ...) which silently corrupts LaTeX row separators and commands, so math
# spans are stashed as placeholders before conversion and restored afterwards.
_MATH_TOKEN_PREFIX = "nmrMathSpan"
_MATH_TOKEN_RE = re.compile(r"nmrMathSpan\d+Zqx")
_MATH_INLINE_DOLLAR = re.compile(r"(?<![\\$])\$[^$\n]+?\$")
_MATH_DISPLAY_DOLLAR = re.compile(r"\$\$[\s\S]+?\$\$")
_MATH_BRACE_PAREN = re.compile(r"\\\([\s\S]+?\\\)")
_MATH_BRACE_SQUARE = re.compile(r"\\\[[\s\S]+?\\\]")
_MATH_ENV = re.compile(r"\\begin\{(align\*?|equation\*?|gather\*?)\}[\s\S]*?\\end\{\1\}")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def _protect_math(content: str) -> tuple[str, dict]:
    """Replace math spans with markdown-safe placeholder tokens.

    Fenced code blocks (``` / ~~~) are left untouched so shell snippets with $$
    cannot swallow surrounding text into one placeholder.
    """
    if _MATH_TOKEN_PREFIX in content:
        # Placeholder collision with user text: keep source untouched.
        return content, {}

    store: dict[str, str] = {}

    def _stash(match: re.Match) -> str:
        token = f"{_MATH_TOKEN_PREFIX}{len(store)}Zqx"
        store[token] = match.group(0)
        return token

    def _substitute(text: str) -> str:
        # Order matters: display delimiters before inline ones.
        text = _MATH_DISPLAY_DOLLAR.sub(_stash, text)
        text = _MATH_ENV.sub(_stash, text)
        text = _MATH_BRACE_SQUARE.sub(_stash, text)
        text = _MATH_BRACE_PAREN.sub(_stash, text)
        text = _MATH_INLINE_DOLLAR.sub(_stash, text)
        return text

    out_parts: list[str] = []
    segment: list[str] = []
    in_fence = False
    for line in content.splitlines(keepends=True):
        if _FENCE_RE.match(line):
            out_parts.append(_substitute("".join(segment)))
            segment = []
            in_fence = not in_fence
            out_parts.append(line)
            continue
        if in_fence:
            out_parts.append(_substitute("".join(segment)))
            segment = []
            out_parts.append(line)
        else:
            segment.append(line)
    out_parts.append(_substitute("".join(segment)))
    return "".join(out_parts), store


def _restore_math(html_text: str, store: dict) -> str:
    """Put stashed math back, HTML-escaped so textContent matches the source."""
    if not store:
        return html_text

    def _unstash(match: re.Match) -> str:
        tex = store.get(match.group(0))
        if tex is None:
            return match.group(0)
        return _htmlmod.escape(tex, quote=False)

    return _MATH_TOKEN_RE.sub(_unstash, html_text)


def _slugify(text, separator):
    """Generate heading ID, preserving Chinese characters."""
    slug = ""
    for char in text:
        if char.isalnum() or "\u4e00" <= char <= "\u9fff":
            slug += char
        elif char in "-_ ":
            slug += separator
        else:
            slug += separator
    slug = re.sub(rf"{separator}+", separator, slug).strip(separator)
    return slug.lower()


def _md_collect_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    """收集 Markdown 标题：(级别 1–6, 0-based 行号, 文本)。忽略 fenced code block 内行。"""
    result: list[tuple[int, int, str]] = []
    fence = False
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("```"):
            fence = not fence
            i += 1
            continue
        if fence:
            i += 1
            continue
        stripped = lines[i].lstrip()
        if not stripped:
            i += 1
            continue
        m = re.match(r"^(#{1,6})(?:\s+|$)(.*)$", stripped)
        if m:
            level = len(m.group(1))
            rest = (m.group(2) or "").strip()
            rest = re.sub(r"\s+#+\s*$", "", rest).strip()
            if rest:
                result.append((level, i, rest))
            i += 1
            continue
        if i + 1 < n:
            nxt = lines[i + 1].strip()
            cur = stripped
            if cur and not cur.startswith("#"):
                if len(nxt) >= 3 and all(c == "=" for c in nxt):
                    result.append((1, i, cur))
                    i += 2
                    continue
                if len(nxt) >= 3 and all(c == "-" for c in nxt):
                    result.append((2, i, cur))
                    i += 2
                    continue
        i += 1
    return result


def _flatten_toc_tokens(tokens) -> list[dict]:
    """把 toc 扩展的嵌套 token 树展平为文档顺序列表。"""
    out: list[dict] = []
    for t in tokens or []:
        out.append(t)
        out.extend(_flatten_toc_tokens(t.get("children")))
    return out


def _norm_md_heading(text: str) -> str:
    """规范化 MD 标题文本：去链接/强调等标记与空白，小写。"""
    t = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    t = re.sub(r"[`*_~\[\]!]", "", t)
    t = re.sub(r"\s+", "", t)
    return t.lower()


def _build_heading_line_map(content: str, toc_tokens) -> dict[str, int]:
    """按文档顺序把 toc token 的 id 映射到源码行号（1-based，尽力而为）。"""
    src_heads = _md_collect_headings(content.splitlines())
    flat = _flatten_toc_tokens(toc_tokens)
    out: dict[str, int] = {}
    idx = 0
    for tok in flat:
        target = _norm_md_heading(str(tok.get("name", "")))
        if not target:
            continue
        for j in range(idx, len(src_heads)):
            level, line0, text = src_heads[j]
            cand = _norm_md_heading(text)
            hit = (
                cand == target
                or (len(target) >= 4 and cand.startswith(target))
                or (len(cand) >= 4 and target.startswith(cand))
            )
            if hit:
                tid = str(tok.get("id", ""))
                if tid:
                    out[tid] = line0 + 1
                idx = j + 1
                break
    return out


def render_md(content: str, source_path: str = "<string>", diag=None) -> dict:
    """Render Markdown content to HTML.

    Args:
        content: The Markdown source text.
        source_path: Source file path for reference.
        diag: 可选 ``ReviewSet``，过程事实与链接重写写入其中（见 docs/source-review.md）。

    Returns:
        Dict with keys: body (str), toc (str), warnings (list[str]).
    """
    md = markdown.Markdown(
        extensions=[
            "fenced_code",
            "codehilite",
            "tables",
            "toc",
            "md_in_html",
            "attr_list",
        ],
        extension_configs={
            "codehilite": {
                "css_class": "highlight",
                "guess_lang": False,
            },
            "toc": {
                "slugify": _slugify,
                "separator": "-",
            },
        },
    )
    source, fm_tags, _metadata, fm_warnings = extract_frontmatter(content)
    body, math_store = _protect_math(source)
    body = md.convert(body)
    body = _restore_math(body, math_store)
    body = _convert_links(body, diag)
    body = _tag_code_languages(body, content)          # 代码框的语言名（围栏语言是权威）
    body = _convert_mermaid_by_language(body)          # 语言是 mermaid 的块转成要渲染的图
    body = _convert_mermaid_blocks(body)               # 兜底：语言没标上但内容像 mermaid 的块
    body = _tag_mermaid_lines(body, content, diag)     # 行号必须按原始 content：source 已去 frontmatter、数学已替换成占位符
    body = mark_diagram_code_blocks(body)
    if diag is not None:
        from notemanager.review import LEVELS
        for w in fm_warnings:
            # frontmatter 把解析成功的元数据也放在 warnings 里，那是过程事实不是问题
            diag.add("info" if w.startswith("YAML 元数据") else "warn", w, line=_line_of(w))
        # 只记真实发生的事：frontmatter 元数据是解析事实，块级计数没有检查价值，不记
        # （Markdown 的块级事实需要预处理标记提供行号，见 quickfix-diagnostics.md）
    # Merge soft-wrapped newlines inside <p> (browsers render "\n" as a space;
    # between CJK chars that space is unwanted). <pre>/<code> untouched.
    body = clean_paragraph_newlines(body)

    # TOC from markdown toc extension
    toc_html = _restore_math(getattr(md, "toc", "") or "", math_store)
    # 行号扫描用原始 content（数学 stash 会把多行公式替换成单行 token，改变行数）
    heading_lines = _build_heading_line_map(content, getattr(md, "toc_tokens", None))

    dtags = list(fm_tags)
    for tag in extract_md_hashtags(source):
        if tag not in dtags:
            dtags.append(tag)
    return {"body": body, "toc": toc_html, "warnings": fm_warnings, "dtags": dtags,
            "heading_lines": heading_lines}


def _convert_links(html: str, diag=None) -> str:
    """Convert .md/.rst/.txt links in HTML to .html links, fix bare URLs.

    ``diag`` 给出时记录每次重写与关键词兜底（见 docs/source-review.md），
    ``ref_pairs`` 的 key 是源码里的原始链接目标，供 builder 配对行号。
    """
    def note(level: str, message: str, key):
        if diag is None:
            return
        rec = diag.add(level, message)
        diag.ref_pairs.append((rec, key))

    def replace_link(match):
        prefix = match.group(1)
        path = match.group(2)
        suffix = match.group(3)
        keyword = path.lower()
        # 带搜索前缀的链接（grep:/dtag:/label:…）由 ref_resolver 在构建期解析，
        # 不在这里处理
        if path.startswith(("http://", "https://", "#", "mailto:")):
            return match.group(0)
        # Fix bare www. URLs
        if path.startswith("www."):
            return f'{prefix}http://{path}{suffix}'
        # Keep URL fragments intact: a.md#section -> a.html#section.
        base, sep, fragment = path.partition("#")
        for ext in (".md", ".rst", ".txt"):
            if base.endswith(ext):
                new_path = base[: -len(ext)] + ".html" + (sep + fragment if sep else "")
                note("info", f"链接重写 {path} → {new_path}", path)
                path = new_path
                break
        return f'{prefix}{path}{suffix}'

    return re.sub(r'(href=")([^"]*)(")', replace_link, html)


_WARN_LINE_RE = re.compile(r"(?:第|line\s*)(\d+)\s*行?", re.I)


def _line_of(message: str) -> int:
    """从 warning 文本里取行号（“第 N 行” / “line N”），没有则 0。"""
    m = _WARN_LINE_RE.search(message)
    return int(m.group(1)) if m else 0


_MERMAID_FENCE_RE = re.compile(r"```\s*mermaid[^\n]*\n([\s\S]*?)```", re.IGNORECASE)


def _tag_mermaid_lines(html: str, source: str, diag=None) -> str:
    """给每个 ``<pre class="mermaid">`` 标上源码起始行（按出现顺序与源码里的
    ```mermaid 围栏配对），浏览器端渲染失败时才能把错误定位回源码行；同时记一条
    块事实（块存在、交由浏览器端渲染）。"""
    starts = [source.count("\n", 0, m.start()) + 1 for m in _MERMAID_FENCE_RE.finditer(source)]
    idx = [0]

    def repl(m):
        i = idx[0]; idx[0] += 1
        line = starts[i] if i < len(starts) else 0
        return f'<pre class="mermaid" data-nm-line="{line}">{m.group(1)}</pre>'

    html = re.sub(r'<pre class="mermaid">([\s\S]*?)</pre>', repl, html)
    if diag is not None:
        for m in _MERMAID_FENCE_RE.finditer(source):
            start = source.count("\n", 0, m.start()) + 1
            end = start + m.group(0).count("\n")
            n_lines = m.group(1).strip().count("\n") + 1
            diag.add("info", f"块 {start}-{end} mermaid 块（{n_lines} 行），交由浏览器端渲染", line=start)
    return html


_FENCE_BLOCK_RE = re.compile(
    r"^[ \t]{0,3}(?P<fence>`{3,}|~{3,})[ \t]*(?P<lang>[^\n`]*)\n"
    r"(?P<body>.*?)"
    r"^[ \t]{0,3}(?P=fence)[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
_HIGHLIGHT_BLOCK_RE = re.compile(
    r'<div class="highlight">(.*?)</div>', re.DOTALL,
)


def _plain_code(inner: str) -> str:
    text = re.sub(r"<[^>]+>", "", inner)
    text = _htmlmod.unescape(text)
    return text.replace("\r\n", "\n").strip("\n").rstrip()


def _tag_code_languages(html: str, source: str) -> str:
    """Tag only fenced code blocks with their language.

    codehilite emits the same ``<div class="highlight">`` wrapper for fenced and
    indented code blocks.  The old code tagged wrappers purely by order, so an
    indented paragraph before a ``mermaid`` fence got ``data-nm-lang="mermaid"``
    and was rendered as a diagram.  Match each wrapper to the next fenced block
    by its code text instead; wrappers that don't match a fence stay untagged.
    """
    fences = [
        (m.group("lang").strip(), _plain_code(m.group("body")))
        for m in _FENCE_BLOCK_RE.finditer(source)
    ]
    if not fences:
        return html
    idx = 0

    def repl(m):
        nonlocal idx
        content = _plain_code(m.group(1))
        j = idx
        while j < len(fences) and fences[j][1] != content:
            j += 1
        if j >= len(fences):
            # 缩进代码块：不匹配任何围栏，保持无语言标记。
            return m.group(0)
        lang = fences[j][0]
        idx = j + 1
        if not lang:
            return m.group(0)
        return (
            '<div class="highlight" data-nm-lang="'
            + _htmlmod.escape(lang, quote=True) + '">'
            + m.group(1) + "</div>"
        )

    return _HIGHLIGHT_BLOCK_RE.sub(repl, html)


_MERMAID_LANG_BLOCK_RE = re.compile(
    r'<div class="highlight" data-nm-lang="mermaid">\s*<pre[^>]*>(?:<span></span>)?<code>(.*?)</code></pre>\s*</div>',
    re.DOTALL | re.IGNORECASE,
)


def _convert_mermaid_by_language(html: str) -> str:
    """围栏语言写的是 mermaid，就当 mermaid 块走出去：不看内容像不像某个图类型。

    以前靠内容里第一个词是否在关键字白名单里判断——写成 ``sflowchart`` 这类笔误时块会静默降级
    成普通代码块，页面上看不到图，``nmr check`` 也报不出错误。现在语言决定一切，笔误就是
    mermaid 的解析错误，浏览器显示错误框、检查器报告出来。"""
    def repl(m):
        # 代码框内容已是 HTML 转义过的：原样保留，浏览器 textContent 拿到的就是源码
        return f'<pre class="mermaid">{m.group(1)}</pre>'
    return _MERMAID_LANG_BLOCK_RE.sub(repl, html)


def _convert_mermaid_blocks(html: str) -> str:
    """兜底：语言名没能标上的块（缩进围栏等），内容以已知图类型开头才当 mermaid。"""
    # codehilite wraps them in <div class="highlight"><pre>...<code>CONTENT</code></pre></div>
    # where CONTENT starts with a mermaid keyword
    mermaid_start = (
        r'(?:graph\b|pie\b|flowchart\b|sequenceDiagram\b|classDiagram\b|'
        r'stateDiagram(?:-v2)?\b|erDiagram\b|gantt\b|journey\b|gitGraph\b|'
        r'mindmap\b|timeline\b|quadrantChart\b|block-beta\b)'
    )
    pattern = (
        r'<div class="highlight"><pre[^>]*><span></span>'
        r'<code>(' + mermaid_start + r'.*?)</code></pre></div>'
    )
    def _replace(m):
        code = m.group(1)
        # Keep HTML entities encoded so browser textContent preserves Mermaid
        # source literally (e.g. <<interface>>) instead of parsing as tags.
        return f'<pre class="mermaid">{code}</pre>'
    html = re.sub(pattern, _replace, html, flags=re.DOTALL)
    # Also handle plain <pre><code> without highlight wrapper
    pattern2 = (
        r'<pre><code>(' + mermaid_start + r'.*?)</code></pre>'
    )
    html = re.sub(pattern2, _replace, html, flags=re.DOTALL)
    return html
