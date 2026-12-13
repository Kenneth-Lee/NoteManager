"""Phase 1 tests for the per-project SQLite index.

The save path is not switched to the database yet; these tests lock down the
schema, the capability probe and the import-from-static-artifacts parity.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from notemanager import index_db
from notemanager.builder import full_build


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text(
        "# A\n\n见 [B](b.md)。\n\n## 章节甲\n\n正文 #测试标签\n",
        encoding="utf-8",
    )
    (root / "b.rst").write_text(
        "B\n=\n\n.. _label-b:\n\n章节乙\n------\n\n:dtag:`数学`\n\n:ref:`label-b`\n",
        encoding="utf-8",
    )
    full_build(root)
    return root


def _search_index_entries(root: Path) -> list[dict]:
    data = json.loads(
        (root / ".NoteManager" / "html" / "_index" / "search_index.json").read_text(
            encoding="utf-8"
        )
    )
    return data.get("documents") or []


def test_capability_probe_reports_sqlite_and_fts5():
    caps = index_db.probe_capabilities()
    assert caps.available is True
    assert caps.sqlite_version
    # CPython on the supported platforms normally has FTS5; the fallback path is
    # covered separately by forcing fts5=False.
    assert isinstance(caps.fts5, bool)


def test_rebuild_index_matches_static_search_entries(tmp_path: Path):
    root = _project(tmp_path)
    status = index_db.rebuild_index(root)

    expected = _search_index_entries(root)
    assert status.note_count == 2
    assert status.entry_count == len(expected)
    assert status.heading_count >= 2
    assert status.label_count >= 1
    assert status.dtag_count >= 1
    assert status.target_count >= 1

    with index_db.open_index(root) as idx:
        rows = [
            dict(row)
            for row in idx.conn.execute(
                "SELECT type, title, path, text, snippet FROM search_entries"
            )
        ]
        got = sorted(
            (r["type"], r["title"], r["path"], r["text"], r["snippet"])
            for r in rows
        )
        want = sorted(
            (
                str(e.get("type") or ""),
                str(e.get("title") or ""),
                str(e.get("path") or ""),
                str(e.get("text") or ""),
                str(e.get("snippet") or ""),
            )
            for e in expected
        )
        assert got == want

        hits = idx.search("chapter:章节甲")
        assert hits
        assert hits[0]["type"] == "chapter"
        assert hits[0]["path"].startswith("a.html#")
        assert idx.conn.execute("SELECT COUNT(*) FROM links").fetchone()[0] >= 1
        assert idx.conn.execute("SELECT COUNT(*) FROM ref_targets").fetchone()[0] >= 1
        assert idx.conn.execute("SELECT COUNT(*) FROM labels").fetchone()[0] >= 1


def test_rebuild_is_idempotent(tmp_path: Path):
    root = _project(tmp_path)
    first = index_db.rebuild_index(root)
    second = index_db.rebuild_index(root)
    assert second.entry_count == first.entry_count
    assert second.target_count == first.target_count
    assert second.link_count == first.link_count


def test_fts5_fallback_keeps_search_working(tmp_path: Path, monkeypatch):
    caps = index_db.IndexCapabilities(
        available=True,
        fts5=False,
        sqlite_version=sqlite3.sqlite_version,
    )
    monkeypatch.setattr(index_db, "probe_capabilities", lambda: caps)
    root = _project(tmp_path)
    status = index_db.rebuild_index(root)
    assert status.fts5 is False
    with index_db.open_index(root) as idx:
        assert idx.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='search_fts'"
        ).fetchone() is None
        assert idx.search("chapter:章节甲")


def test_open_missing_index_without_create_is_rejected(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    with pytest.raises(index_db.IndexUnavailable):
        index_db.open_index(root, create=False)

def test_fts_runtime_switch_rebuilds_virtual_table(tmp_path: Path, monkeypatch):
    """同一工程在有/无 FTS5 的 Python 之间切换时，search_entries 仍是真相。"""
    root = _project(tmp_path)
    no_fts = index_db.IndexCapabilities(True, False, sqlite3.sqlite_version)
    monkeypatch.setattr(index_db, "probe_capabilities", lambda: no_fts)
    assert index_db.rebuild_index(root).fts5 is False

    fts = index_db.IndexCapabilities(True, True, sqlite3.sqlite_version)
    monkeypatch.setattr(index_db, "probe_capabilities", lambda: fts)
    with index_db.open_index(root) as idx:
        assert idx.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='search_fts'"
        ).fetchone()
        assert idx.search("chapter:章节甲")
        idx.conn.execute("DELETE FROM search_entries")
        idx.conn.commit()
        idx.conn.execute(
            "INSERT INTO search_entries(rel_path, type, title, path, text, snippet) "
            "VALUES('a.md', 'chapter', '新章节', 'a.html#x', '新章节', 'H1: 新章节')"
        )
        idx.conn.commit()
        assert idx.search("chapter:新章节")
