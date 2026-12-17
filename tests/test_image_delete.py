from __future__ import annotations

from pathlib import Path

from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / "_static").mkdir()
    (root / "_static" / "x.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![]( _static/x.svg)\n", encoding="utf-8")
    (root / "b.md").write_text("# B\n\n![](_static/x.svg)\n", encoding="utf-8")
    full_build(root)
    return root


def _daemon(root: Path) -> NoteManagerDaemon:
    d = object.__new__(NoteManagerDaemon)
    d._observers = {str(root): None}
    d._lock = __import__("threading").Lock()
    return d


def test_remove_image_reference_keeps_shared_asset(tmp_path):
    root = _project(tmp_path)
    d = _daemon(root)
    result = d.remove_image_reference(0, "a.md", "_static/x.svg", 0, True)
    assert result["ok"] is True, result
    assert result["image_deleted"] is False, result
    assert "warning" in result, result
    assert "x.svg" not in (root / "a.md").read_text(encoding="utf-8")
    assert "x.svg" in (root / "b.md").read_text(encoding="utf-8")
    assert (root / "_static" / "x.svg").is_file()


def test_remove_image_reference_deletes_orphan_asset(tmp_path):
    root = _project(tmp_path)
    d = _daemon(root)
    first = d.remove_image_reference(0, "a.md", "_static/x.svg", 0, True)
    second = d.remove_image_reference(0, "b.md", "_static/x.svg", 0, True)
    assert first["ok"] is True and second["ok"] is True, (first, second)
    assert second["image_deleted"] is True, second
    assert "x.svg" not in (root / "b.md").read_text(encoding="utf-8")
    assert not (root / "_static" / "x.svg").exists()


def test_remove_rst_image_directive(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "_static").mkdir()
    (root / "_static" / "x.png").write_bytes(b"png")
    (root / "a.rst").write_text(
        "Title\n=====\n\n.. image:: _static/x.png\n   :width: 100px\n\nBody\n",
        encoding="utf-8",
    )
    full_build(root)
    d = _daemon(root)
    result = d.remove_image_reference(0, "a.rst", "_static/x.png", 0, False)
    assert result["ok"] is True, result
    text = (root / "a.rst").read_text(encoding="utf-8")
    assert ".. image::" not in text and "Body" in text
