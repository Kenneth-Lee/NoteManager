from __future__ import annotations

import json
import re
from pathlib import Path

from notemanager import index_db, index_query
from notemanager.builder import full_build


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text(
        "# Alpha\n\n## 章节甲\n\n正文 alpha\n\n```text\n一段足够长的渲染块内容，用来测试 grep 搜索\n```\n",
        encoding="utf-8",
    )
    (root / "b.md").write_text(
        "# Beta\n\n## 章节乙\n\n[链接](a.md)\n\n与 Alpha 共享主题\n",
        encoding="utf-8",
    )
    (root / "sub").mkdir()
    (root / "sub" / "c.rst").write_text(
        "Gamma\n=====\n\n.. dtag:: 测试标签\n\n章节甲\n------\n\n正文 gamma\n",
        encoding="utf-8",
    )
    full_build(root)
    index_db.rebuild_index(root)
    return root


def _js_like_search(entries, query, limit=200):
    raw = str(query or "").strip()
    match = re.match(r"^(chapter|label|index|dtag|fname|grep):\s*(.*)$", raw, re.I)
    entry_type = match.group(1).lower() if match else None
    pattern_text = (match.group(2) if match else raw).strip()
    if not pattern_text:
        return []
    try:
        rx = re.compile(pattern_text, re.I)
    except re.error:
        rx = re.compile(re.escape(pattern_text), re.I)
    out = []
    for entry in entries:
        if entry_type is None and entry.get("type") == "grep":
            continue
        if entry_type is not None and entry.get("type") != entry_type:
            continue
        if (rx.search(entry.get("title") or "")
                or rx.search(entry.get("text") or "")
                or rx.search(entry.get("snippet") or "")):
            out.append(entry)
            if len(out) >= limit:
                break
    return out


def test_search_matches_static_json_semantics(tmp_path: Path):
    root = _project(tmp_path)
    static = json.loads(
        (root / ".NoteManager" / "html" / "_index" / "search_index.json").read_text(encoding="utf-8")
    )["documents"]
    for query in (
        "章节", "chapter:章节", "label:章节", "dtag:测试标签",
        "grep:渲染块", "fname:a", "Alpha", "[", "不存在的词",
    ):
        got = index_query.search(root, query)
        expected = _js_like_search(static, query)
        assert got == expected, (query, len(got), len(expected))


def test_relations_match_static_json_for_every_doc(tmp_path: Path):
    root = _project(tmp_path)
    static = json.loads(
        (root / ".NoteManager" / "html" / "_index" / "relations.json").read_text(encoding="utf-8")
    )
    for path, expected in static["docs"].items():
        got = index_query.relations_for(root, path)
        assert got == expected, path


def test_query_returns_none_when_index_dirty(tmp_path: Path):
    root = _project(tmp_path)
    with index_db.open_index(root) as idx:
        with idx.transaction():
            idx.set_meta("dirty", "1")
    assert index_query.search(root, "Alpha") is None
    assert index_query.relations_for(root, "a.html") is None


def test_dgrep_limits_grep_results_to_scope(tmp_path: Path):
    root = _project(tmp_path)
    everything = index_query.search(root, "grep:正文")
    assert {r["path"] for r in everything} == {"a.html", "sub/c.html"}
    scoped = index_query.search(root, "dgrep:正文", scope="sub")
    assert {r["path"] for r in scoped} == {"sub/c.html"}


def test_daemon_index_search_passes_dgrep_scope(tmp_path: Path):
    root = _project(tmp_path)
    from notemanager.daemon import NoteManagerDaemon

    d = NoteManagerDaemon()
    d._observers = {str(root): None}
    d.config["directories"] = [str(root)]
    d.config["default_project"] = str(root)
    r = d.index_search(0, "dgrep:正文", scope="sub")
    assert r["ok"] is True, r
    assert {x["path"] for x in r["results"]} == {"sub/c.html"}


def test_fn_search_finds_files_and_directories(tmp_path: Path):
    root = _project(tmp_path)
    files = index_query.search(root, "fn:Alpha")
    assert {r["type"] for r in files} == {"fname"}
    dirs = index_query.search(root, "fn:sub")
    assert any(r["type"] == "dir" and r["path"] == "index.html#nm-dir=sub" for r in dirs), dirs
    # fname is a backwards-compatible alias of fn.
    alias = index_query.search(root, "fname:sub")
    assert any(r["type"] == "dir" and r["path"] == "index.html#nm-dir=sub" for r in alias), alias
