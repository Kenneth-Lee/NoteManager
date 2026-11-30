"""Cross-reference resolver for NoteManager.

Extracts label definitions from RST files and resolves :ref: and :doc:
links in rendered HTML.
"""

import json
from html import escape as html_escape
import re
from pathlib import Path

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
            content = fi.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue

        html_rel = str(fi.rel_path.with_suffix(".html"))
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
            content = fi.path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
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
) -> str:
    """Resolve :ref: and :doc: cross-references in rendered HTML.

    Args:
        html: The rendered HTML body.
        current_html_path: Relative path of the current HTML file.
        ref_labels: Label-to-path mapping from extract_labels().

    Returns:
        HTML with resolved cross-references.
    """
    html = _resolve_ref_links(
        html, current_html_path, ref_labels, ref_candidates, label_titles
    )
    html = _resolve_doc_links(html, current_html_path)
    return html


def _resolve_ref_links(
    html: str,
    current_html_path: str,
    ref_labels: dict[str, str],
    ref_candidates: dict[str, list[str]] | None = None,
    label_titles: dict[str, str] | None = None,
) -> str:
    """Resolve #ref-label placeholders to actual href links."""
    def replace_ref(match):
        full_tag = match.group(0)
        label = match.group(1)

        if label.startswith(("dtag:", "index:")):
            # Keyword indexes are resolved in the browser against
            # _index/search_index.json.  Keep the link text and mark it so
            # nm-refs.js can present the matching documents.
            # A second class attribute would invalidate the rendered HTML;
            # data attributes are enough for the click handler.
            attr = html_escape(label)
            return full_tag.replace(
                f'href="#ref-{label}"',
                f'href="#" data-nm-keyword-ref="{attr}"',
            )

        choices = list((ref_candidates or {}).get(label) or [])
        target = (choices[-1] if choices else ref_labels.get(label))
        if not target:
            # Label not found, remove the placeholder link, keep text
            return match.group(2)  # just the link text

        def rel_target(value: str) -> str:
            target_path, _, anchor = value.partition("#")
            rel = _relative_path(current_html_path, target_path)
            return rel + (("#" + anchor) if anchor else "")

        rel_path = rel_target(target)
        default_title = "nm-ref-auto-title" in full_tag
        replacement = full_tag
        if len(choices) > 1:
            payload = []
            for choice in choices:
                path, _, anchor = choice.partition("#")
                payload.append({
                    "path": rel_target(choice),
                    "label": Path(path).with_suffix("").name,
                })
            attr = html_escape(json.dumps(payload, ensure_ascii=False), quote=True)
            replacement = full_tag.replace(
                f'href="#ref-{label}"',
                f'href="{rel_path}" data-nm-ref-candidates="{attr}"',
            )
        else:
            replacement = full_tag.replace(f'href="#ref-{label}"', f'href="{rel_path}"')
        if default_title and label_titles and label_titles.get(label):
            replacement = re.sub(
                r">[^<]*</a>$",
                ">" + html_escape(label_titles[label]) + "</a>",
                replacement,
                count=1,
            )
        return replacement

    # Match <a ... href="#ref-LABEL">TEXT</a>
    return re.sub(
        r'<a[^>]*href="#ref-([^"]*)"[^>]*>([^<]*)</a>',
        replace_ref,
        html,
    )


def _resolve_doc_links(html: str, current_html_path: str) -> str:
    """Resolve #doc-path placeholders to actual href links."""
    def replace_doc(match):
        full_tag = match.group(0)
        doc_path = match.group(1)

        # Convert doc path to html path (add .html if needed)
        if not doc_path.endswith(".html"):
            html_target = doc_path + ".html"
        else:
            html_target = doc_path

        # If target has no directory component, resolve relative to current
        # file's directory (e.g. toctree entry "工具链" in "ocaml/index.html"
        # should become "ocaml/工具链.html")
        if not Path(html_target).parent.parts:
            current_dir = str(Path(current_html_path).parent)
            if current_dir and current_dir != ".":
                html_target = current_dir + "/" + html_target

        rel_path = _relative_path(current_html_path, html_target)
        return full_tag.replace(f'href="#doc-{doc_path}"', f'href="{rel_path}"')

    return re.sub(
        r'<a[^>]*href="#doc-([^"]*)"[^>]*>[^<]*</a>',
        replace_doc,
        html,
    )


def _relative_path(from_path: str, to_path: str) -> str:
    """Compute relative path from one HTML file to another.

    Args:
        from_path: e.g. "学习笔记/vim/index.html"
        to_path: e.g. "学习笔记/futex.html"

    Returns:
        Relative path, e.g. "../futex.html"
    """
    from_dir = Path(from_path).parent
    to = Path(to_path)

    try:
        rel = to.relative_to(from_dir)
        return str(rel)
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
    return result
