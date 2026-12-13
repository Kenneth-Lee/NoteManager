from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

import notemanager.export_bundle as export_mod
from notemanager.daemon import NoteManagerDaemon


def _daemon(tmp_path: Path):
    d = object.__new__(NoteManagerDaemon)
    d._lock = threading.Lock()
    d._observers = {str(tmp_path): str(tmp_path)}
    d._export_progress_lock = threading.Lock()
    d._export_progress = {}
    return d


def test_export_progress_and_duplicate_guard(tmp_path: Path, monkeypatch):
    d = _daemon(tmp_path)
    started = threading.Event()
    release = threading.Event()

    def fake_export(root, *, progress=None):
        if progress:
            progress("语法转换 1/2…")
        started.set()
        assert release.wait(5)
        return b"zip", "proj.html.zip"

    monkeypatch.setattr(export_mod, "export_mobile_html_zip_bytes", fake_export)
    result = {}

    def run():
        result["value"] = d.export_project_mobile_zip(0)

    thread = threading.Thread(target=run)
    thread.start()
    assert started.wait(5)
    status = d.export_progress(0)
    assert status["active"] is True
    assert "语法转换" in status["message"]
    with pytest.raises(ValueError, match="导出正在进行"):
        d.export_project_mobile_zip(0)
    release.set()
    thread.join(5)
    assert result["value"] == (b"zip", "proj.html.zip")
    assert d.export_progress(0)["active"] is False
