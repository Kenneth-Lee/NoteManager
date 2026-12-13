from __future__ import annotations

import threading
from pathlib import Path

from notemanager import idle_refresh, index_db
from notemanager.builder import full_build
import notemanager.builder as builder_mod


def test_idle_refresh_coalesces_and_runs(tmp_path: Path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    events = []
    done = threading.Event()

    def fake_rebuild(project_root, **kwargs):
        events.append((str(project_root), kwargs))
        done.set()

    monkeypatch.setattr(builder_mod, "rebuild_globals_only", fake_rebuild)

    completed = []
    idle_refresh.schedule(root, delay=0.05, on_complete=lambda p: completed.append(p))
    idle_refresh.schedule(root, delay=0.05, on_complete=lambda p: completed.append(p))
    assert done.wait(3)
    assert len(events) == 1, events
    assert events[0][1]["write_search_relations"] is False
    assert completed == [root.resolve()]

def test_idle_index_repair_clears_dirty(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# A\n\nbody\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    index_db.mark_dirty(root)
    done = threading.Event()
    idle_refresh.schedule(
        root, delay=0.05, repair_index=True, on_complete=lambda p: done.set()
    )
    assert done.wait(5)
    with index_db.open_index(root) as idx:
        assert idx.get_meta("dirty") == "0"
