"""Per-note facts used by the incremental index database.

Phase 2 of the index redesign extracts one note's headings, labels, dtags,
outgoing links, free-reference keys, search entries and reference targets from
the rendered body/source.  The result is written by ``index_db.sync_note``; this
module does not write HTML or touch the database.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from notemanager.index_body import extract_render_panel_inner_html
from notemanager.indexer import (
    build_entries,
    extract_dtags_from_sources,
    extract_rst_index_directives,
    extract_rst_title_index_roles,
)
from notemanager.ref_resolver import (
    collect_ref_targets,
    extract_label_titles,
    extract_labels,
)
from notemanager.relations import _LinkParser, _target
from notemanager.scanner import FileInfo

_SECTION_HEADING_RE = re.compile(
    r'<section[^>]*\bid="([^"]+)"[^>]*>.*?<h(\d+)>(.*?)</h\2>', re.DOTALL
)
_DIRECT_HEADING_RE = re.compile(
    r'<h(\d+)\s[^>]*\bid="([^"]+)"[^>]*>(.*?)</h\1>', re.DOTALL
)
_DOC_TITLE_RE = re.compile(
    r'<main[^>]*\bid="([^"]+)"[^>]*>\s*<h1[^>]*\bclass="[^"]*\btitle\b[^"]*"[^>]*>(.*?)</h1>',
    re.DOTALL,
)
_MAIN_ID_RE = re.compile(r'<main[^>]*\bid="([^"]+)"', re.DOTALL)
_REF_ROLE_RE = re.compile(r':ref:`([^`]+)`')
_PREFIX_REF_RE = re.compile(
    r'(?<![\w])(chapter|label|index|dtag|fname|grep):([^\s<>"\'\)\]`]+)'
)


@dataclass(frozen=True)
class HeadingFact:
    anchor: str
    level: int
    title: str
    line: int | None = None


@dataclass(frozen=True)
class LabelFact:
    label: str
    anchor: str
    title: str


@dataclass(frozen=True)
class LinkFact:
    dst_html: str
    anchor: str = ""
    kind: str = "link"


@dataclass(frozen=True)
class RefKey:
    kind: str
    key_norm: str


@dataclass
class NoteFacts:
    rel_path: str
    html_rel: str
    ext: str
    mtime_ns: int
    size: int
    title: str
    main_anchor: str
    headings: list[HeadingFact] = field(default_factory=list)
    labels: list[LabelFact] = field(default_factory=list)
    dtags: list[str] = field(default_factory=list)
    links: list[LinkFact] = field(default_factory=list)
    refs: list[RefKey] = field(default_factory=list)
    search_entries: list[dict] = field(default_factory=list)
    ref_targets: dict = field(default_factory=dict)


def _norm_key(value: str) -> str:
    return " ".join(str(value or "").split()).casefold()


def _strip_tags(value: str) -> str:
    return re.sub(r"<[^>]+>", "", str(value or ""))


def _heading_text(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_strip_tags(value))).strip()


def _inner_body(body: str) -> str:
    if 'id="nm-panel-render"' in body:
        return extract_render_panel_inner_html(body)
    return body


def extract_headings(
    body: str,
    *,
    title: str = "",
    heading_lines: dict | None = None,
) -> tuple[str, list[HeadingFact]]:
    """Return ``(main_anchor, headings)`` from rendered body HTML."""
    body = _inner_body(body)
    lines = heading_lines or {}
    main_anchor = ""
    m_main = _MAIN_ID_RE.search(body)
    if m_main:
        main_anchor = m_main.group(1)

    out: list[HeadingFact] = []
    seen: set[str] = set()

    def add(anchor: str, level: int, raw_title: str) -> None:
        nonlocal main_anchor
        anchor = str(anchor or "").strip()
        heading = _heading_text(raw_title)
        if not anchor or not heading or anchor in seen:
            return
        seen.add(anchor)
        if not main_anchor:
            main_anchor = anchor
        out.append(HeadingFact(
            anchor=anchor,
            level=int(level or 0),
            title=heading,
            line=lines.get(anchor),
        ))

    m = _DOC_TITLE_RE.search(body)
    if m:
        add(m.group(1), 1, m.group(2))
    for match in _SECTION_HEADING_RE.finditer(body):
        add(match.group(1), int(match.group(2)), match.group(3))
    for match in _DIRECT_HEADING_RE.finditer(body):
        add(match.group(2), int(match.group(1)), match.group(3))
    if not out and title:
        # A flat text page may have no heading anchor; the fname/title entry is
        # still useful for `chapter:` style fallback.
        pass
    return main_anchor, out


def extract_labels_for_note(
    project_root: Path,
    fi: FileInfo,
) -> tuple[dict[str, str], list[LabelFact]]:
    """Return the label map and all label targets (including duplicates)."""
    labels, candidates = extract_labels(project_root, [fi], with_candidates=True)
    titles = extract_label_titles(project_root, [fi])
    facts: list[LabelFact] = []
    for label, target in labels.items():
        title = titles.get(label, label)
        for candidate in candidates.get(label, [target]):
            html_rel, _, anchor = str(candidate).partition("#")
            if not html_rel or not anchor:
                continue
            facts.append(LabelFact(label=label, anchor=anchor, title=title))
    return labels, facts


def extract_ref_keys(source: str) -> list[RefKey]:
    """Extract explicit labels and prefixed free-reference keys from source.

    This is intentionally conservative: false positives only cause extra pages to
    be considered "affected" (safe), while missing a key would leave a stale
    static link.  ``:ref:`` roles always contribute a label key; prefixed tokens
    contribute chapter/index/dtag/fname/label/grep keys.
    """
    keys: set[tuple[str, str]] = set()
    for match in _REF_ROLE_RE.finditer(source or ""):
        raw = match.group(1).strip()
        if "<" in raw and raw.endswith(">"):
            raw = raw.rsplit("<", 1)[1][:-1].strip()
        if raw:
            keys.add(("label", _norm_key(raw)))
    for match in _PREFIX_REF_RE.finditer(source or ""):
        kind = match.group(1).lower()
        raw = match.group(2).strip().rstrip(".,;:")
        if raw:
            keys.add((kind, _norm_key(raw)))
    return [RefKey(kind=k, key_norm=v) for k, v in sorted(keys)]


def extract_links(body: str, html_rel: str, doc_paths: set[str]) -> list[LinkFact]:
    parser = _LinkParser()
    try:
        parser.feed(_inner_body(body))
        parser.close()
    except Exception:
        return []
    seen: set[tuple[str, str]] = set()
    out: list[LinkFact] = []
    for href in parser.hrefs:
        dst = _target(href, html_rel, doc_paths)
        if not dst:
            continue
        anchor = urlparse(href).fragment
        key = (dst, anchor)
        if key in seen:
            continue
        seen.add(key)
        out.append(LinkFact(dst_html=dst, anchor=anchor))
    return out


def extract_note_facts(
    project_root: str | Path,
    fi: FileInfo,
    rendered: dict,
    *,
    doc_paths: set[str],
    resolve_targets: dict | None = None,
    resolve_labels: dict | None = None,
    resolve_candidates: dict | None = None,
    resolve_titles: dict | None = None,
    grep_search=None,
) -> NoteFacts:
    """Build the per-note facts consumed by ``index_db.sync_note``.

    When ``resolve_targets`` is supplied, the body is passed through the normal
    ``resolve_references`` step before search/grep entries and links are
    extracted.  This is what the live save path does: it needs the same "final
    page text" as the full static build, not the unresolved ``:ref:`` markup.
    """
    root = Path(project_root).resolve()
    html_rel = fi.rel_path.with_suffix(".html").as_posix()
    body = rendered.get("body", "")

    labels_map, labels = extract_labels_for_note(root, fi)

    source = str(rendered.get("source") or "")
    if resolve_targets is not None:
        from notemanager.ref_resolver import resolve_references

        body = resolve_references(
            body,
            html_rel,
            resolve_labels if resolve_labels is not None else labels_map,
            resolve_candidates,
            resolve_titles,
            resolve_targets,
            diag=None,
            grep_search=grep_search,
        )

    main_anchor, headings = extract_headings(
        body,
        title=str(rendered.get("title") or ""),
        heading_lines=rendered.get("heading_lines") or {},
    )

    dtags = set(rendered.get("dtags") or [])
    dtags.update(extract_dtags_from_sources([fi]).get(fi.rel_path.as_posix(), []) or [])
    dtags = sorted({str(t).strip() for t in dtags if str(t).strip()})

    rst_index_dirs = extract_rst_index_directives([fi])
    rst_title_roles = extract_rst_title_index_roles([fi])
    doc = {
        "path": html_rel,
        "source_path": fi.rel_path.as_posix(),
        "title": str(rendered.get("title") or ""),
        "body": body,
    }
    targets = collect_ref_targets(
        [doc],
        rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_roles,
        dtags_per_doc={fi.rel_path.as_posix(): dtags},
    )
    for label_fact in labels:
        targets.setdefault("label", {}).setdefault(_norm_key(label_fact.label), []).append({
            "title": label_fact.title,
            "path": f"{html_rel}#{label_fact.anchor}",
        })

    entries = build_entries(
        [doc],
        ref_labels=labels_map,
        rst_index_directives=rst_index_dirs,
        dtags_per_doc={fi.rel_path.as_posix(): dtags},
        rst_title_index_roles=rst_title_roles,
    )

    return NoteFacts(
        rel_path=fi.rel_path.as_posix(),
        html_rel=html_rel,
        ext=fi.ext,
        mtime_ns=int(fi.mtime * 1_000_000_000),
        size=int(fi.size),
        title=str(rendered.get("title") or ""),
        main_anchor=main_anchor,
        headings=headings,
        labels=labels,
        dtags=dtags,
        links=extract_links(body, html_rel, doc_paths),
        refs=extract_ref_keys(source),
        search_entries=entries,
        ref_targets=targets,
    )
