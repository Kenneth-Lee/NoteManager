"""Phase 2: the save path can use the SQLite index.

These tests exercise the actual daemon save entry point with a prepared index
database, including the reverse-index re-render of a page that references a
heading changed by the save.  The legacy JSON path remains covered by
test_daemon_source_operations.py.
"""

from __future__ import annotations

import threading
from pathlib import Path

from notemanager import index_db
from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon


def _bare_daemon(root: Path, *, notify=None) -> NoteManagerDaemon:
    daemon = object.__new__(NoteManagerDaemon)
    daemon._lock = threading.Lock()
    daemon._observers = {str(root.resolve()): None}
    daemon._init_save_build_state()
    daemon.config = {"index_db": True}
    daemon._notify_change = notify or (lambda *a, **k: None)
    return daemon


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n## 章节甲\n\n正文\n", encoding="utf-8")
    (root / "c.md").write_text("# C\n\n[链接](chapter:章节丙)\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    return root


def test_save_uses_index_and_updates_current_page(tmp_path: Path):
    root = _project(tmp_path)
    done = threading.Event()
    daemon = _bare_daemon(root, notify=lambda *a, **k: done.set())

    result = daemon.save_managed_source(0, "a.md", "# A\n\n## 章节甲\n\n新正文\n")

    assert result["ok"] is True, result
    assert result["indexed"] is True, result
    assert result["globals_pending"] is True, result
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert "新正文" in html
    assert done.wait(10)
    with index_db.open_index(root) as idx:
        texts = [r[0] for r in idx.conn.execute(
            "SELECT text FROM search_entries WHERE rel_path='a.md' AND type='grep'"
        )]
        assert any("新正文" in t for t in texts), texts


def test_save_rerenders_page_that_gains_a_target(tmp_path: Path):
    root = _project(tmp_path)
    before = (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")
    assert 'href="a.html#章节丙"' not in before

    done = threading.Event()
    daemon = _bare_daemon(root, notify=lambda *a, **k: done.set())
    result = daemon.save_managed_source(0, "a.md", "# A\n\n## 章节丙\n\n正文\n")

    assert result["ok"] is True, result
    assert result["indexed"] is True, result
    assert result["affected"] == 1, result
    after = (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")
    assert 'href="a.html#章节丙"' in after, after
    assert done.wait(10)


def test_dirty_index_falls_back_to_legacy_page_path(tmp_path: Path):
    root = _project(tmp_path)
    index_db.mark_dirty(root)
    daemon = _bare_daemon(root)
    result = daemon.save_managed_source(0, "a.md", "# A\n\n## 章节甲\n\n回退正文\n")
    assert result["ok"] is True, result
    assert result["indexed"] is False, result
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert "回退正文" in html


def test_rebuild_index_clears_dirty(tmp_path: Path):
    root = _project(tmp_path)
    index_db.mark_dirty(root)
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "1"
    index_db.rebuild_index(root)
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"

def test_tiered_build_creates_clean_index_db(tmp_path: Path):
    """`nmr rebuild` is the migration path: it builds the DB and clears dirty."""
    from notemanager.rebuild import tiered_build

    root = tmp_path / "fresh"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n正文\n", encoding="utf-8")
    result = tiered_build(root)
    assert result["tier"] in ("full", "catchup")
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"
        assert idx.get_meta("source")
        assert idx.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 1

def test_label_title_change_rerenders_referring_page(tmp_path: Path):
    """同一个 label 键、标题变了，也要把引用页算进 affected。"""
    root = tmp_path / "proj"
    root.mkdir()
    (root / "b.rst").write_text(
        "B\n=\n\n.. _label-b:\n\n旧标题\n------\n\n正文\n",
        encoding="utf-8",
    )
    (root / "c.rst").write_text("C\n=\n\n:ref:`label-b`\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    assert "旧标题" in (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")

    daemon = _bare_daemon(root)
    result = daemon.save_managed_source(
        0, "b.rst",
        "B\n=\n\n.. _label-b:\n\n新标题\n------\n\n正文\n",
    )
    assert result["ok"] is True, result
    assert result["indexed"] is True, result
    assert result["affected"] == 1, result
    chtml = (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")
    assert "新标题" in chtml, chtml
    with index_db.open_index(root) as idx:
        texts = [r[0] for r in idx.conn.execute(
            "SELECT text FROM search_entries WHERE rel_path='c.rst'"
        )]
    assert any("新标题" in t for t in texts), texts

def test_create_note_uses_index_and_keeps_it_clean(tmp_path: Path):
    root = _project(tmp_path)
    done = threading.Event()
    daemon = _bare_daemon(root, notify=lambda *a, **k: done.set())
    daemon._schedule_globals_build = lambda *a, **k: None
    result = daemon.create_note_same_dir(0, "a.md", "新笔记", ".md")
    assert result["ok"] is True, result
    new_rel = result["source_rel_path"]
    assert (root / new_rel).is_file()
    assert (root / ".NoteManager" / "html" / Path(new_rel).with_suffix(".html")).is_file()
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"
        row = idx.conn.execute(
            "SELECT 1 FROM files WHERE rel_path=?", (new_rel,)
        ).fetchone()
        assert row is not None, new_rel
    assert done.wait(10)

def test_rename_note_uses_index_and_rerenders_affected(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n## 章节甲\n\n正文\n", encoding="utf-8")
    (root / "c.md").write_text("# C\n\n[链接](chapter:章节甲)\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    daemon = _bare_daemon(root)
    daemon._schedule_globals_build = lambda *a, **k: None
    result = daemon.rename_managed_source(0, "a.md", "b.md")
    assert result["ok"] is True, result
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"
        assert idx.conn.execute("SELECT 1 FROM files WHERE rel_path='a.md'").fetchone() is None
        assert idx.conn.execute("SELECT 1 FROM files WHERE rel_path='b.md'").fetchone() is not None
    chtml = (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")
    assert "b.html#章节甲" in chtml, chtml


def test_delete_note_uses_index_and_rerenders_affected(tmp_path: Path):
    root = _project(tmp_path)
    daemon = _bare_daemon(root)
    daemon._schedule_globals_build = lambda *a, **k: None
    result = daemon.delete_managed_source(0, "a.md")
    assert result["ok"] is True, result
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"
        assert idx.conn.execute("SELECT 1 FROM files WHERE rel_path='a.md'").fetchone() is None
    chtml = (root / ".NoteManager" / "html" / "c.html").read_text(encoding="utf-8")
    assert "b.html#章节丙" not in chtml, chtml
    assert not (root / ".NoteManager" / "html" / "a.html").exists()

def test_watcher_external_edit_updates_index_without_dirty(tmp_path: Path):
    root = _project(tmp_path)
    from notemanager.watcher import NoteEventHandler

    handler = NoteEventHandler(root, debounce_seconds=0.05)
    (root / "a.md").write_text("# A\n\n## 章节甲\n\n外部编辑正文\n", encoding="utf-8")
    handler._schedule_update(str(root / "a.md"), "modified")
    import time

    deadline = time.time() + 8
    found = False
    while time.time() < deadline:
        with index_db.open_index(root) as idx:
            if idx.get_meta("dirty") == "0":
                texts = [r[0] for r in idx.conn.execute(
                    "SELECT text FROM search_entries WHERE rel_path='a.md'"
                )]
                if any("外部编辑正文" in t for t in texts):
                    found = True
                    break
        time.sleep(0.15)
    assert found

def test_watcher_new_file_event_carries_affected_html(tmp_path: Path, monkeypatch):
    root = _project(tmp_path)
    import notemanager.web as web_mod

    events: list[dict] = []
    monkeypatch.setattr(web_mod, "notify_event", lambda name, data=None: events.append(dict(data or {})))
    from notemanager.watcher import NoteEventHandler

    handler = NoteEventHandler(root, debounce_seconds=0.05)
    new = root / "新笔记.md"
    new.write_text("# 新笔记\n\n## 新章节\n\n正文\n", encoding="utf-8")
    handler._schedule_update(str(new), "created")
    import time

    deadline = time.time() + 8
    payload = None
    while time.time() < deadline:
        for data in events:
            if "affected_html" in data:
                payload = data
                break
        if payload is not None:
            break
        time.sleep(0.1)
    assert payload is not None, events
    affected = payload["affected_html"]
    assert "新笔记.html" in affected, affected
    # 当前测试里 a.md/c.md 和这个新文件没有引用关系，不应把它们的页面算进 affected。
    assert "a.html" not in affected and "c.html" not in affected, affected
