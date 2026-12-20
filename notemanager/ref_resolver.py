"""Cross-reference resolver for NoteManager.

Extracts label definitions from RST files and resolves :ref: and :doc:
links in rendered HTML.
"""

import json
import posixpath
from html import escape as html_escape
from urllib.parse import quote
from html import unescape as html_unescape
import re
from pathlib import Path
from notemanager.page_paths import page_rel_path

from notemanager.encoding import read_source_text, SourceDecodeError
from notemanager.scanner import FileInfo

# Pattern for RST label definitions: .. _label:
LABEL_PATTERN = re.compile(r"^\.\.\s+_`?([^`:\s]+)`?:\s*$", re.MULTILINE)


def extract_labels(
    project_root: str | Path, files: list[FileInfo], *, with_candidates: bool = False
):
    """Extract all label definitions from RST files.

    Args:
        project_root: Absolute path to the project root.
        files: List of FileInfo objects from the scanner.

    Returns:
        Dictionary mapping label names to their HTML file paths
        (relative to .NoteManager/html/), or
        ``(labels, candidates)`` when ``with_candidates`` is true.
    """
    labels = {}
    candidates: dict[str, list[str]] = {}
    for fi in files:
        if fi.ext != ".rst":
            continue
        try:
            content = read_source_text(fi.path)[0]
        except (OSError, SourceDecodeError):
            continue

        html_rel = page_rel_path(fi.rel_path).as_posix()
        for match in LABEL_PATTERN.finditer(content):
            label = match.group(1).strip()
            if label in labels:
                import warnings
                warnings.warn(
                    f"Duplicate label '{label}' in {fi.rel_path} "
                    f"(previously defined for {labels[label]})",
                    stacklevel=2,
                )
            target = f"{html_rel}#{label}"
            labels[label] = target
            candidates.setdefault(label, []).append(target)

    if with_candidates:
        return labels, candidates
    return labels


_RST_ROLE_RE = re.compile(r":([A-Za-z0-9_-]+):`([^`]*)`")


def _plain_rst_inline(text: str) -> str:
    """Return the visible text of a simple RST inline title.

    A section title may be written as ``:index:`ftrace```; Sphinx uses the
    visible argument (``ftrace``) as the title, not the role markup.
    """
    def role_text(match: re.Match[str]) -> str:
        body = match.group(2).strip()
        if "<" in body and body.endswith(">"):
            body = body[:body.rindex("<")].strip() or body[body.rindex("<") + 1:-1].strip()
        return body

    text = _RST_ROLE_RE.sub(role_text, text)
    text = re.sub(r"``([^`]+)``", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\*([^*]+)\*", r"\1", text)
    return text.strip()


_REF_SECTION_HEADING_RE = re.compile(
    r'<section[^>]*\bid="([^"]+)"[^>]*>.*?<h(\d+)>(.*?)</h\2>',
    re.DOTALL,
)
_REF_DIRECT_HEADING_RE = re.compile(
    r'<h(\d+)\s[^>]*\bid="([^"]+)"[^>]*>(.*?)</h\1>',
    re.DOTALL,
)
_REF_DOC_TITLE_RE = re.compile(
    r'<main[^>]*\bid="([^"]+)"[^>]*>.*?<h1[^>]*\bclass="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</h1>',
    re.DOTALL,
)
_REF_INDEX_TERM_RE = re.compile(r'<span class="index-term"([^>]*)>([^<]*)</span>')
_REF_DTAG_RE = re.compile(r'<span class="dtag"([^>]*)>([^<]+)</span>')
_REF_TAG_RE = re.compile(r"<[^>]+>")
_REF_TARGET_KINDS = ("chapter", "index", "dtag", "fname")


def _normalize_ref_key(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def _normalize_heading_title(text: str) -> str:
    text = html_unescape(_REF_TAG_RE.sub("", str(text or ""))).strip()
    return re.sub(r"^\d+(?:\.\d+)*\.\s*", "", text).strip()


def _add_ref_target(targets: dict, kind: str, title: str, path: str) -> None:
    title = str(title or "").strip()
    key = _normalize_ref_key(title)
    if not title or not key or not path:
        return
    bucket = targets.setdefault(kind, {}).setdefault(key, [])
    target = {"title": title, "path": path}
    if not any(item["path"] == path for item in bucket):
        bucket.append(target)


def collect_ref_targets(
    documents: list[dict],
    *,
    rst_index_dirs: dict[str, list[str]] | None = None,
    rst_title_index_roles: dict[str, list[str]] | None = None,
    dtags_per_doc: dict[str, list[str]] | None = None,
) -> dict[str, dict[str, list[dict]]]:
    """Collect free-reference targets from rendered documents.

    ``documents`` items need ``path`` and ``body`` (and optionally
    ``source_path``).  The result maps kind -> normalized key -> targets.
    ``path`` includes the HTML anchor, e.g. ``lxc.html#lxc``.
    """
    from notemanager.index_body import extract_render_panel_inner_html

    targets: dict[str, dict[str, list[dict]]] = {
        kind: {} for kind in _REF_TARGET_KINDS
    }
    for doc in documents:
        html_path = str(doc.get("path") or "").replace("\\", "/")
        if not html_path:
            continue
        body = str(doc.get("body") or "")
        if 'id="nm-panel-render"' in body:
            body = extract_render_panel_inner_html(body)
        seen_ids: set[str] = set()
        m = _REF_DOC_TITLE_RE.search(body)
        if m:
            title = _normalize_heading_title(m.group(2))
            if title:
                seen_ids.add(m.group(1))
                _add_ref_target(targets, "chapter", title, f"{html_path}#{m.group(1)}")
        for match in _REF_SECTION_HEADING_RE.finditer(body):
            section_id, _level, raw_title = match.group(1), match.group(2), match.group(3)
            title = _normalize_heading_title(raw_title)
            if not title or section_id in seen_ids:
                continue
            seen_ids.add(section_id)
            _add_ref_target(targets, "chapter", title, f"{html_path}#{section_id}")
        for match in _REF_DIRECT_HEADING_RE.finditer(body):
            _level, heading_id, raw_title = match.group(1), match.group(2), match.group(3)
            title = _normalize_heading_title(raw_title)
            if not title or heading_id in seen_ids:
                continue
            seen_ids.add(heading_id)
            _add_ref_target(targets, "chapter", title, f"{html_path}#{heading_id}")

        for match in _REF_INDEX_TERM_RE.finditer(body):
            attrs, raw_term = match.group(1) or "", match.group(2) or ""
            term = raw_term.strip()
            if not term:
                continue
            id_m = re.search(r'\bid="([^"]+)"', attrs)
            anchor = id_m.group(1) if id_m else ""
            target = f"{html_path}#{anchor}" if anchor else html_path
            _add_ref_target(targets, "index", term, target)
        for match in _REF_DTAG_RE.finditer(body):
            attrs, raw_tags = match.group(1) or "", match.group(2) or ""
            id_m = re.search(r'\bid="([^"]+)"', attrs)
            anchor = id_m.group(1) if id_m else ""
            target = f"{html_path}#{anchor}" if anchor else html_path
            for tag in raw_tags.split(","):
                _add_ref_target(targets, "dtag", tag.strip(), target)

    for source_path, terms in (rst_index_dirs or {}).items():
        html_path = page_rel_path(source_path).as_posix()
        for term in terms:
            _add_ref_target(targets, "index", str(term), html_path)
    for source_path, terms in (rst_title_index_roles or {}).items():
        html_path = page_rel_path(source_path).as_posix()
        for term in terms:
            _add_ref_target(targets, "index", str(term), html_path)
    for source_path, tags in (dtags_per_doc or {}).items():
        html_path = page_rel_path(source_path).as_posix()
        for tag in tags:
            _add_ref_target(targets, "dtag", str(tag), html_path)
    for doc in documents:
        html_path = str(doc.get("path") or "").replace("\\", "/")
        if not html_path:
            continue
        stem = Path(str(doc.get("source_path") or html_path)).stem
        _add_ref_target(targets, "fname", stem, html_path)
    return targets


def _free_ref_candidates(
    label: str,
    ref_targets: dict[str, dict[str, list[dict]]] | None,
) -> tuple[str | None, list[dict]]:
    if not ref_targets:
        return None, []
    raw = str(label or "").strip()
    kind = None
    query = raw
    if ":" in raw:
        prefix, rest = raw.split(":", 1)
        prefix = prefix.strip().lower()
        if prefix in _REF_TARGET_KINDS or prefix == "label":
            kind = prefix
            query = rest.strip()
    if not query:
        return None, []
    if kind == "label":
        # ``label:`` is an explicit-label form and was handled by the caller.
        # Do not silently reinterpret a missing label as a free title search.
        return None, []
    key = _normalize_ref_key(query)
    if kind and kind in ref_targets:
        candidates = ref_targets.get(kind, {}).get(key) or []
        return (kind, list(candidates)) if candidates else (None, [])
    for candidate_kind in _REF_TARGET_KINDS:
        candidates = ref_targets.get(candidate_kind, {}).get(key) or []
        if candidates:
            return candidate_kind, list(candidates)
    return None, []


def _is_adornment(line: str) -> bool:
    s = line.strip()
    if len(s) < 2:
        return False
    return not s[0].isalnum() and len(set(s)) == 1


def extract_label_titles(project_root: str | Path, files: list[FileInfo]) -> dict[str, str]:
    """Extract the section title immediately following each RST label.

    ``:ref:`label``` without an explicit title displays this title, matching
    Sphinx behaviour.  The title is the line immediately above the next
    reST section adornment.
    """
    titles: dict[str, str] = {}
    for fi in files:
        if fi.ext != ".rst":
            continue
        try:
            content = read_source_text(fi.path)[0]
        except (OSError, SourceDecodeError):
            continue
        lines = content.splitlines()
        for match in LABEL_PATTERN.finditer(content):
            label = match.group(1).strip()
            line_no = content.count("\n", 0, match.start())
            for j in range(line_no + 1, min(len(lines), line_no + 24)):
                if not lines[j].strip():
                    continue
                if _is_adornment(lines[j]):
                    continue
                if j + 1 < len(lines) and _is_adornment(lines[j + 1]):
                    titles[label] = _plain_rst_inline(lines[j].strip())
                    break
                # A label may be immediately before a paragraph rather than
                # a section; don't scan indefinitely through unrelated text.
                break
    return titles


def resolve_references(
    html: str,
    current_html_path: str,
    ref_labels: dict[str, str],
    ref_candidates: dict[str, list[str]] | None = None,
    label_titles: dict[str, str] | None = None,
    ref_targets: dict[str, dict[str, list[dict]]] | None = None,
    keyword_fallback: bool = True,
    diag=None,
    grep_search=None,
) -> str:
    """Resolve :ref: and :doc: cross-references in rendered HTML.

    Args:
        html: The rendered HTML body.
        current_html_path: Relative path of the current HTML file.
        ref_labels: Label-to-path mapping from extract_labels().
        diag: 可选 ``ReviewSet``，每条引用的解析结局写一条评注记录（设计见
            docs/source-review.md 2.1），行号由调用方按出现顺序配对。

    Returns:
        HTML with resolved cross-references.
    """
    html = _prefix_links_to_placeholders(html)
    html = _resolve_ref_links(
        html, current_html_path, ref_labels, ref_candidates, label_titles,
        ref_targets, keyword_fallback, diag, grep_search,
    )
    html = _resolve_doc_links(html, current_html_path, diag)
    return html


# 带搜索前缀的普通链接（reST `` `文字 <grep:正则>`_ ``、Markdown ``[文字](dtag:数学)``）：
# 和 :ref: 一样在构建期解析（docs/搜索策略说明.md）。渲染器把它们当普通外链原样输出，
# 这里先改成 #ref- 占位，交给 _resolve_ref_links 统一处理——命中就是静态链接，导出可用。
_PREFIX_LINK_RE = re.compile(
    r'(<a(?=[^>]*\bhref=")(?:[^>]*?\bhref="))(?P<label>(?:chapter|label|index|dtag|fname|grep):[^"]*)(")',
)


def _prefix_links_to_placeholders(html: str) -> str:
    def repl(m: re.Match) -> str:
        label = html_unescape(m.group("label"))
        return f'{m.group(1)}#ref-{html_escape(label, quote=True)}{m.group(3)}'
    return _PREFIX_LINK_RE.sub(repl, html)


_SEARCH_PREFIXES = ("grep", "dtag", "index", "chapter", "fname")


def _ref_misuse_hint(raw_label: str) -> str:
    """``:ref:`` 被用成搜索链接时给出正确写法（否则用户只会看到“没有命中/未解析”）。

    ``:ref:`文字 <grep:正则>``` 是拿 ``:ref:`` 包住了搜索链接；``:ref:`文字 <nmr:grep:…>```
    是更早的方案（已取消）。两种都提示成现在支持的写法：`` `文字 <grep:正则>`_ ``。
    """
    label = str(raw_label or "").strip()
    lowered = label.lower()
    if lowered.startswith("nmr:"):
        # nmr:grep: / nmr:search: 是“点开才在侧栏执行搜索”的运行时链接，同样不能被 :ref: 包住
        return (f"`:ref:` 不能用来写搜索链接；去掉 ``:ref:``，直接写 "
                f"`` `文字 <{label}>`_ ``")
    head, _, tail = label.partition(":")
    if head.lower() in _SEARCH_PREFIXES and tail.strip():
        return (f"`:ref:` 只解析标签/标题/索引词；这看起来是搜索链接，去掉 ``:ref:``，"
                f"直接写 `` `文字 <{label}>`_ ``（构建期会解析成链接，解析不出时点开执行搜索）")
    return ""


def _resolve_ref_links(
    html: str,
    current_html_path: str,
    ref_labels: dict[str, str],
    ref_candidates: dict[str, list[str]] | None = None,
    label_titles: dict[str, str] | None = None,
    ref_targets: dict[str, dict[str, list[dict]]] | None = None,
    keyword_fallback: bool = True,
    diag=None,
    grep_search=None,
) -> str:
    """Resolve #ref-label placeholders to actual href links."""
    def note(level: str, message: str, key: str | None = None):
        if diag is None:
            return
        rec = diag.add(level, message)
        if key is not None:
            diag.ref_pairs.append((rec, key))

    def replace_ref(match):
        full_tag = match.group(0)
        raw_label = match.group(1)
        label = raw_label.strip()
        auto_title = "nm-ref-auto-title" in full_tag
        ref_key = f"#ref-{raw_label}"
        shown = html_unescape(match.group(2))

        def rel_target(value: str) -> str:
            target_path, _, anchor = value.partition("#")
            rel = _relative_path(current_html_path, target_path)
            return rel + (("#" + anchor) if anchor else "")

        def replace_text(tag: str, text: str) -> str:
            return re.sub(r">[^<]*</a>$", ">" + html_escape(text) + "</a>", tag, count=1)

        def link_targets(candidates: list[dict], display_fallback: str) -> str:
            if not candidates:
                return match.group(2)
            first = candidates[0]
            rel_path = rel_target(first.get("path", ""))
            if len(candidates) == 1:
                replacement = full_tag.replace(
                    f'href="#ref-{raw_label}"', f'href="{rel_path}"'
                )
            else:
                payload = []
                for candidate in candidates:
                    stem = Path(candidate.get("path", "")).name.split("#")[0].replace(".html", "")
                    title = candidate.get("title") or ""
                    # 列表里直接写“文件 — 标题/标签”：dtag/chapter 的 title 是标签或标题，
                    # 只显示它的话满屏都是同一个词，要 hover 才知道是哪个文件
                    query = display_fallback.partition(":")[2].strip() if ":" in display_fallback else ""
                    label = candidate.get("label") or (
                        stem if not title or title == stem or title == query
                        else f"{stem} — {title}"
                    )
                    payload.append({
                        "path": rel_target(candidate.get("path", "")),
                        "label": label,
                    })
                attr = html_escape(
                    json.dumps(payload, ensure_ascii=False), quote=True
                )
                replacement = full_tag.replace(
                    f'href="#ref-{raw_label}"',
                    f'href="{rel_path}" data-nm-ref-candidates="{attr}" data-nm-ref-query="{html_escape(display_fallback, quote=True)}"',
                )
            if auto_title:
                title = first.get("title") or display_fallback
                replacement = replace_text(replacement, title)
            if len(candidates) == 1:
                note("info", f"引用「{shown}」→ {rel_path}", ref_key)
            else:
                names = ", ".join(c.get("label") or c.get("path", "") for c in candidates)
                note("warn", f"引用「{shown}」有 {len(candidates)} 个候选，默认取第一个：{names}", ref_key)
            return replacement

        # 1. Explicit label always wins, including labels that happen to
        # contain a colon (for example a hand-written ``label:foo``).
        explicit_choices = list((ref_candidates or {}).get(label) or [])
        explicit_target = (
            explicit_choices[-1] if explicit_choices else ref_labels.get(label)
        )
        if explicit_target:
            choices = explicit_choices or [explicit_target]
            candidates = []
            for choice in choices:
                title = label_titles.get(label) if label_titles else None
                if not title and len(choices) > 1:
                    title = Path(choice.partition("#")[0]).with_suffix("").name
                candidates.append({"path": choice, "title": title or label})
            return link_targets(candidates, label)

        # 2. Explicit ``label:`` prefix.
        if label.lower().startswith("label:"):
            real_label = label.split(":", 1)[1].strip()
            choices = list((ref_candidates or {}).get(real_label) or [])
            target = choices[-1] if choices else ref_labels.get(real_label)
            if target:
                candidates = []
                for choice in (choices or [target]):
                    title = label_titles.get(real_label) if label_titles else None
                    candidates.append({"path": choice, "title": title or real_label})
                return link_targets(candidates, real_label)

        # 3. Typed/free targets collected from rendered headings, index
        # entries, dtags and file names.
        kind, free_candidates = _free_ref_candidates(label, ref_targets)
        if kind and free_candidates:
            return link_targets(free_candidates, label)

        # 3b. ``grep:<正则>``：构建期在工程源码里全文搜索（docs/搜索策略说明.md）。
        #     命中一处直接链到那一行；几处给候选菜单；太多就链到搜索结果页；没有命中报 warn。
        #     结果是静态链接，导出照样可用。
        if label.lower().startswith("grep:"):
            pattern = label.split(":", 1)[1].strip()
            if not pattern or grep_search is None:
                return match.group(2)
            hits, error = grep_search(pattern)
            if error:
                note("error", f"grep 引用「{shown}」正则无效：{error}", ref_key)
                return match.group(2)
            if not hits:
                hint = _ref_misuse_hint(label)
                msg = f"grep 引用「{shown}」没有命中（{pattern}）"
                note("warn", f"{msg}；{hint}" if hint else msg, ref_key)
                return match.group(2)
            if len(hits) <= 20:
                return link_targets(hits, shown)
            # 太多：链到工程主页的搜索结果页（?q= 由页面脚本执行）
            rel = _relative_path(current_html_path, "index.html")
            note("info", f"grep 引用「{shown}」命中 {len(hits)} 处，链到搜索结果页", ref_key)
            return full_tag.replace(
                f'href="#ref-{raw_label}"',
                f'href="{rel}?q=grep:{html_escape(quote(pattern), quote=True)}"',
            )

        # 4. 构建期没解析出来：保留浏览器端搜索兜底（点开 = 在搜索框里输入这个关键字）。
        #    grep: 到这里说明没有命中，不留链接（见 3b）。
        if keyword_fallback and label.lower().startswith(
                ("dtag:", "index:", "chapter:", "fname:")):
            attr = html_escape(label)
            note("warn", f"关键词引用「{shown}」未在构建期解析，由浏览器端搜索解析", ref_key)
            return full_tag.replace(
                f'href="#ref-{raw_label}"',
                f'href="#" data-nm-keyword-ref="{attr}"',
            )

        # Label and free target not found: remove the placeholder link,
        # keeping the visible text.
        msg = f"引用「{shown}」未解析，已原样保留为文本（标签「{label}」不存在）"
        hint = _ref_misuse_hint(label)
        if hint:
            msg += "；" + hint
        note("error", msg, ref_key)
        return match.group(2)

    # Match <a ... href="#ref-LABEL">TEXT</a>
    return re.sub(
        r'<a[^>]*href="#ref-([^"]*)"[^>]*>([^<]*)</a>',
        replace_ref,
        html,
    )


def _resolve_doc_links(html: str, current_html_path: str, diag=None) -> str:
    """Resolve #doc-path placeholders to actual href links."""
    def note(level: str, message: str, key: str | None = None):
        if diag is None:
            return
        rec = diag.add(level, message)
        if key is not None:
            diag.ref_pairs.append((rec, key))

    def replace_doc(match):
        full_tag = match.group(0)
        doc_path = match.group(1)
        ref_key = f"#doc-{doc_path}"
        html_target = _doc_target(current_html_path, doc_path)
        rel_path = _relative_path(current_html_path, html_target)
        note("info", f"文档引用 → {rel_path}", ref_key)
        return full_tag.replace(f'href="#doc-{doc_path}"', f'href="{rel_path}"')

    html = re.sub(
        r'<a[^>]*href="#doc-([^"]*)"[^>]*>[^<]*</a>',
        replace_doc,
        html,
    )

    # toctree 条目：``#docrel-<相对本文档的路径>``。条目本来就是相对当前文档写的
    # （Sphinx 的 docname 语义），这里直接拼到当前文档所在目录上。
    def replace_docrel(match):
        full_tag, doc_path = match.group(0), match.group(1)
        html_target = _doc_target(current_html_path, doc_path)
        rel_path = _relative_path(current_html_path, html_target)
        note("info", f"文档引用 → {rel_path}", f"#docrel-{doc_path}")
        return full_tag.replace(f'href="#docrel-{doc_path}"', f'href="{rel_path}"')

    return re.sub(
        r'<a[^>]*href="#docrel-([^"]*)"[^>]*>[^<]*</a>',
        replace_docrel,
        html,
    )


def _doc_target(current_html_path: str, doc_path: str) -> str:
    """Resolve a Sphinx docname/path to a root-relative HTML target.

    ``:doc:`` paths and toctree entries are relative to the *current document*
    (``source/01.rst`` + ``ext/x`` -> ``source/ext/x.html``).  A leading ``/``
    is Sphinx's project-root absolute form.  Normalize ``..`` before computing
    the href, otherwise a nested page gets a link like ``../ext/x.html`` that
    points outside the exported tree.
    """
    path, sep, fragment = doc_path.partition("#")
    if not path.endswith(".html"):
        path += ".html"
    if path.startswith("/"):
        target = path.lstrip("/")
    else:
        current_dir = Path(current_html_path).parent
        target = (current_dir / path).as_posix() if current_dir.parts else path
    target = posixpath.normpath(target)
    if target.startswith("../") or target == "..":
        # A reference escaping the project root is invalid; leave it as a
        # relative href for the diagnostics/fallback to expose.
        return target + (("#" + fragment) if sep else "")
    return target + (("#" + fragment) if sep else "")


def _relative_path(from_path: str, to_path: str) -> str:
    """Compute relative path from one HTML file to another.

    Args:
        from_path: e.g. "学习笔记/vim/index.html"
        to_path: e.g. "学习笔记/futex.html"

    Returns:
        Relative path, e.g. "../futex.html"
    """
    to_path, sep, fragment = to_path.partition("#")
    from_dir = Path(from_path.replace("\\", "/")).parent
    to_path = to_path.replace("\\", "/")
    to = Path(to_path)

    try:
        rel = to.relative_to(from_dir)
        return rel.as_posix() + (("#" + fragment) if sep else "")
    except ValueError:
        pass

    # Walk up from from_dir and down to to_path
    from_parts = list(from_dir.parts)
    to_parts = list(to.parent.parts) if str(to.parent) != "." else []

    # Find common prefix length
    common = 0
    for a, b in zip(from_parts, to_parts):
        if a == b:
            common += 1
        else:
            break

    ups = len(from_parts) - common
    downs = to_parts[common:]

    result = "/".join([".."] * ups + downs + [to.name])
    return result + (("#" + fragment) if sep else "")
