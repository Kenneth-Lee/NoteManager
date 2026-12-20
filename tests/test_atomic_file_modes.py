"""POSIX permissions must survive the temp-file + replace atomic write path."""

from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

import notemanager.builder as B
from notemanager.daemon import NoteManagerDaemon, _write_source_atomic


pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits")


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    pic = root / "pic.svg"
    pic.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
        encoding="utf-8",
    )
    pic.chmod(0o640)
    B.full_build(root)
    return root


def _mode(path: Path) -> int:
    return path.stat().st_mode & 0o777


def test_new_generated_files_use_normal_umask_mode(tmp_path):
    root = _project(tmp_path)
    html = root / ".NoteManager" / "html"
    assert _mode(html / "a.html") == B._DEFAULT_OUTPUT_MODE
    assert _mode(html / "_static" / "notemanager.js") == B._DEFAULT_OUTPUT_MODE
    assert _mode(html / "_static" / "notemanager.css") == B._DEFAULT_OUTPUT_MODE
    assert _mode(html / "pic.svg") == 0o640


def test_existing_output_modes_survive_rewrites(tmp_path):
    root = _project(tmp_path)
    html = root / ".NoteManager" / "html"
    page = html / "a.html"
    page.chmod(0o640)
    src = root / "a.md"
    src.write_text("# A\n\nchanged\n\n![](pic.svg)\n", encoding="utf-8")
    B.update_file(root, src, refresh_static_assets=False)
    assert _mode(page) == 0o640

    static = html / "_static" / "notemanager.js"
    static.chmod(0o600)
    B._write_static_text(static, "/* changed */\n")
    assert _mode(static) == 0o600


def test_asset_mode_change_is_copied_even_when_content_and_mtime_match(tmp_path):
    root = _project(tmp_path)
    pic = root / "pic.svg"
    out = root / ".NoteManager" / "html" / "pic.svg"
    pic.chmod(0o600)
    B.update_file(root, root / "a.md", refresh_project_assets=True)
    assert _mode(out) == 0o600


def test_source_save_preserves_existing_mode(tmp_path):
    path = tmp_path / "note.md"
    path.write_text("# A\n", encoding="utf-8")
    path.chmod(0o640)
    _write_source_atomic(path, "# A\n\nchanged\n")
    assert _mode(path) == 0o640
    assert path.read_text(encoding="utf-8") == "# A\n\nchanged\n"


def test_svg_save_preserves_existing_mode(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    pic = root / "pic.svg"
    pic.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
        encoding="utf-8",
    )
    pic.chmod(0o640)
    daemon = object.__new__(NoteManagerDaemon)
    daemon._observers = {str(root): None}
    daemon._lock = threading.Lock()
    result = daemon.save_svg_asset(
        0, "pic.svg",
        '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"></svg>',
    )
    assert result["ok"] is True, result
    assert _mode(pic) == 0o640
