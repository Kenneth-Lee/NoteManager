from __future__ import annotations

from pathlib import Path

from notemanager import editor_launcher
from notemanager.daemon import NoteManagerDaemon


def _daemon(tmp_path: Path) -> NoteManagerDaemon:
    d = NoteManagerDaemon()
    d.get_temp_view_dir = lambda: tmp_path / "temp_views"
    return d


def test_temp_template_image_is_created_beside_source(tmp_path):
    source = tmp_path / "notes" / "demo.md"
    source.parent.mkdir()
    source.write_text("# Demo\n", encoding="utf-8")
    d = _daemon(tmp_path)
    url = d._render_temp_view(source)
    key = d._temp_key_for_source(source)
    result = d.create_temp_template_image(key, "svg")
    assert result["ok"] is True, result
    assert result["insert_markdown"] == f"![]({result['saved_rel_path']})"
    assert result["insert_rst"].startswith(".. image:: ")
    created = source.parent / result["saved_rel_path"]
    assert created.is_file()
    assert created.parent.name == "_static"
    assert not (tmp_path / "temp_views" / "_static" / "svgedit").exists()
    assert url.endswith(".html")


def test_temp_template_image_rejects_bad_key(tmp_path):
    d = _daemon(tmp_path)
    assert d.create_temp_template_image("not-a-key", "png")["ok"] is False
    assert d.create_temp_template_image("0" * 16, "png")["ok"] is False


def test_temp_asset_external_editor(tmp_path, monkeypatch):
    base = tmp_path / "report"
    base.mkdir()
    asset = base / "_static" / "diagram.png"
    asset.parent.mkdir()
    asset.write_bytes(b"png")
    d = _daemon(tmp_path)
    monkeypatch.setattr(
        editor_launcher,
        "open_asset",
        lambda config, candidate: {"ok": True, "editor": "test", "via": str(candidate)},
    )
    result = d.open_temp_asset({"file": str(asset), "base": str(base)})
    assert result["ok"] is True, result
    assert result["path"] == str(asset.resolve())
    outside = d.open_temp_asset({"file": str(asset), "base": str(tmp_path / "other")})
    assert outside["ok"] is False
