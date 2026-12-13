from __future__ import annotations

import threading
from pathlib import Path

from notemanager import idle_refresh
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
