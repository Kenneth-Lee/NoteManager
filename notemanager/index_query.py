"""Read-only queries over the per-project SQLite index.

This is the Phase 3 replacement for loading ``_index/search_index.json`` and
``_index/relations.json`` into the browser.  The database is authoritative for
live pages; the JSON files remain the export/offline fallback.

Search intentionally keeps the existing regex semantics: SQLite only selects a
type-filtered candidate set and Python applies the same case-insensitive regular
expression the page used to apply in JavaScript.  That keeps ``chapter:``,
``label:``, invalid-regex fallback and the 200-result cap behaviour identical.
"""

from __future__ import annotations

import math
import posixpath
import re
from pathlib import Path
from urllib.parse import quote

from notemanager import index_db
from notemanager.index_update import open_usable_index
from notemanager.relations import (
    _MAX_ITEMS,
    _MAX_RELATED,
    _clean,
    _heading_set,
    _snippet,
    _terms,
)

_TYPE_RE = re.compile(r"^(chapter|label|index|dtag|fname|grep|dgrep|fn):\s*(.*)$", re.IGNORECASE)
_MAX_RESULTS = 200


def _open(project_root: str | Path):
    index = open_usable_index(project_root)
    if index is None:
        return None
    return index


def _directory_search_entries(index) -> list[dict]:
    """Derive directory results from indexed source file paths for ``fn:``."""
    dirs: set[str] = set()
    for (rel_path,) in index.conn.execute("SELECT rel_path FROM files"):
        parent = posixpath.dirname(str(rel_path or "").replace("\\", "/"))
        while parent:
            dirs.add(parent)
            parent = posixpath.dirname(parent)
    out = []
    for parent in sorted(dirs):
        out.append({
            "type": "dir",
            "title": posixpath.basename(parent),
            "path": "index.html#nm-dir=" + quote(parent, safe=""),
            "text": parent + "/",
            "snippet": "目录: " + parent + "/",
        })
    return out


def search(project_root: str | Path, query: str, limit: int = _MAX_RESULTS, scope: str = ""):
    """Return search entries matching the page's existing query syntax.

    ``None`` means the index is unavailable/dirty and the caller should fall back
    to the static JSON representation.
    """
    raw = str(query or "").strip()
    if not raw:
        return []
    match = _TYPE_RE.match(raw)
    if match:
        entry_type = match.group(1).lower()
        pattern_text = (match.group(2) or "").strip()
    else:
        entry_type = None
        pattern_text = raw
    # fn is the canonical file/directory search; fname is kept as its alias
    # for old saved views and links.
    if entry_type == "fname":
        entry_type = "fn"
    fn_mode = entry_type == "fn"
    # dgrep is grep's search over rendered blocks, restricted to the current
    # directory.  The stored entry type remains "grep" so rendering and badges
    # stay the same.
    if entry_type == "dgrep":
        entry_type = "grep"
    scope_prefix = str(scope or "").replace("\\", "/").strip("/")
    if ".." in Path(scope_prefix).parts:
        scope_prefix = ""
    if scope_prefix:
        scope_prefix += "/"
    if not pattern_text:
        return []
    try:
        pattern = re.compile(pattern_text, re.IGNORECASE)
    except re.error:
        pattern = re.compile(re.escape(pattern_text), re.IGNORECASE)
    try:
        cap = max(1, min(int(limit), _MAX_RESULTS))
    except (TypeError, ValueError):
        cap = _MAX_RESULTS

    index = _open(project_root)
    if index is None:
        return None
    try:
        query_type = "fname" if fn_mode else entry_type
        sql = (
            "SELECT type, title, path, text, snippet FROM search_entries "
            "WHERE type != 'grep' ORDER BY id"
            if query_type is None
            else "SELECT type, title, path, text, snippet FROM search_entries "
                 "WHERE type = ? ORDER BY id"
        )
        rows = index.conn.execute(sql, () if query_type is None else (query_type,))
        results = []
        for entry_type_value, title, path, text, snippet in rows:
            path_value = str(path or "").replace("\\", "/")
            if scope_prefix and not path_value.startswith(scope_prefix):
                continue
            if (
                pattern.search(title or "")
                or pattern.search(text or "")
                or pattern.search(snippet or "")
            ):
                results.append({
                    "type": entry_type_value,
                    "title": title or "",
                    "path": path or "",
                    "text": text or "",
                    "snippet": snippet or "",
                })
                if len(results) >= cap:
                    break
        if fn_mode:
            for item in _directory_search_entries(index):
                if len(results) >= cap:
                    break
                if (
                    pattern.search(item["title"])
                    or pattern.search(item["text"])
                    or pattern.search(item["snippet"])
                ):
                    results.append(item)
        return results
    finally:
        index.close()


def _ref_entry(meta: dict, path: str) -> dict:
    item = meta[path]
    return {"path": path, "title": item["title"], "snippet": item["snippet"]}


def relations_for(project_root: str | Path, html_path: str):
    """Return the same document-relations object as relations.json for one page.

    ``None`` means the index is unavailable and the browser should load the
    static relations JSON instead.
    """
    path = str(html_path or "").replace("\\", "/").split("#", 1)[0].strip()
    if not path:
        return {}
    index = _open(project_root)
    if index is None:
        return None
    try:
        files = index.conn.execute(
            "SELECT rel_path, html_rel, title FROM files"
        ).fetchall()
        meta: dict[str, dict] = {}
        src_to_html: dict[str, str] = {}
        for rel_path, html_rel, title in files:
            html_rel = str(html_rel or "").replace("\\", "/")
            if not html_rel:
                continue
            src_to_html[str(rel_path)] = html_rel
            meta[html_rel] = {
                "title": _clean(title or Path(html_rel).stem),
                "tags": set(),
                "headings": set(),
                "index_terms": set(),
                "grep": [],
                "snippet": "",
                "outgoing": set(),
                "incoming": set(),
                "terms": set(),
            }
        if path not in meta:
            return {}

        # relations.json uses the document-list title (source/HTML H1), not the
        # filename stem stored in files.title.  The fname entry carries that
        # title in its snippet ("文件: x | 标题: T"); recover it for parity.
        for rel_path, snippet in index.conn.execute(
            "SELECT rel_path, snippet FROM search_entries WHERE type = 'fname' ORDER BY id"
        ):
            html_rel = src_to_html.get(str(rel_path))
            if not html_rel:
                continue
            match = re.search(r"标题:\s*(.*)$", str(snippet or ""))
            if match:
                title = _clean(match.group(1))
                if title:
                    meta[html_rel]["title"] = title

        for rel_path, title in index.conn.execute(
            "SELECT rel_path, title FROM headings"
        ):
            html_rel = src_to_html.get(str(rel_path))
            if html_rel:
                meta[html_rel]["headings"].add(_clean(title))

        for rel_path, tag in index.conn.execute(
            "SELECT rel_path, tag FROM dtags"
        ):
            html_rel = src_to_html.get(str(rel_path))
            if html_rel:
                meta[html_rel]["tags"].add(_clean(tag).lower())

        for rel_path, title in index.conn.execute(
            "SELECT rel_path, title FROM search_entries WHERE type = 'index' ORDER BY id"
        ):
            html_rel = src_to_html.get(str(rel_path))
            if html_rel:
                term = _clean(title)
                if term:
                    meta[html_rel]["index_terms"].add(term.lower())

        for rel_path, text in index.conn.execute(
            "SELECT rel_path, text FROM search_entries WHERE type = 'grep' ORDER BY id"
        ):
            html_rel = src_to_html.get(str(rel_path))
            if html_rel:
                meta[html_rel]["grep"].append(str(text or ""))

        for rel_path, dst_html in index.conn.execute(
            "SELECT src_rel, dst_html FROM links"
        ):
            src_html = src_to_html.get(str(rel_path))
            dst_html = str(dst_html or "").replace("\\", "/")
            if not src_html or dst_html not in meta or dst_html == src_html:
                continue
            meta[src_html]["outgoing"].add(dst_html)
            meta[dst_html]["incoming"].add(src_html)

        for item in meta.values():
            item["headings"] = _heading_set(item["headings"])
            item["terms"] = _terms(
                " ".join([item["title"], *list(item["headings"]), *item["grep"][:3]])
            )
            for text in item["grep"]:
                if len(re.sub(r"\s+", " ", text).strip()) >= 20:
                    item["snippet"] = _snippet(text)
                    break

        target = meta[path]
        related: list[tuple[float, str]] = []
        paths = sorted(meta)
        for other in paths:
            if other == path:
                continue
            om = meta[other]
            shared_links = int(other in target["outgoing"] or path in om["outgoing"])
            shared_tags = len(target["tags"] & om["tags"])
            shared_headings = len(target["headings"] & om["headings"])
            shared_index = len(target["index_terms"] & om["index_terms"])
            denom = math.sqrt(len(target["terms"]) * len(om["terms"])) or 1.0
            overlap = len(target["terms"] & om["terms"]) / denom
            score = (
                shared_tags * 5.0
                + shared_headings * 2.0
                + shared_index * 3.0
                + shared_links * 3.0
                + overlap * 8.0
            )
            if score >= 1.0:
                related.append((score, other))
        related.sort(key=lambda item: (-item[0], meta[item[1]]["title"]))
        related_items = [
            _ref_entry(meta, other) for _, other in related[:_MAX_RELATED]
        ]

        backlinks = [_ref_entry(meta, p) for p in sorted(target["incoming"])[:_MAX_ITEMS]]
        outgoing = [_ref_entry(meta, p) for p in sorted(target["outgoing"])[:_MAX_ITEMS]]
        same_dir_paths = sorted(
            (
                p for p in meta
                if p != path and posixpath.dirname(p) == posixpath.dirname(path)
            ),
            key=lambda p: (meta[p]["title"].lower(), p),
        )
        same_dir = [
            _ref_entry(meta, p) for p in same_dir_paths[:_MAX_ITEMS]
        ]
        return {
            "title": target["title"],
            "backlinks": backlinks,
            "outgoing": outgoing,
            "related": related_items,
            "same_dir": same_dir,
            "backlink_count": len(target["incoming"]),
            "outgoing_count": len(target["outgoing"]),
            "related_count": len(related),
            "same_dir_count": len(same_dir_paths),
            "orphan": not target["incoming"] and not target["outgoing"],
        }
    finally:
        index.close()
