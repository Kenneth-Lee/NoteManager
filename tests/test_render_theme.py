from pathlib import Path

from notemanager.builder import full_build


def test_builtin_paper_theme_and_custom_css_are_linked(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# Theme\n\nbody\n", encoding="utf-8")
    (root / ".nmrui.json").write_text(
        '{"render_theme": "paper", "custom_css": "my.css"}',
        encoding="utf-8",
    )
    (root / "my.css").write_text(
        "#nm-panel-render h1 { color: rgb(1, 2, 3); }\n",
        encoding="utf-8",
    )
    full_build(root)
    html_dir = root / ".NoteManager" / "html"
    html = (html_dir / "a.html").read_text(encoding="utf-8")
    assert "_static/notemanager-theme-paper.css" in html
    assert "_static/my.css" in html
    assert (html_dir / "_static" / "notemanager-theme-paper.css").is_file()
    custom = html_dir / "_static" / "my.css"
    assert custom.is_file()
    assert "rgb(1, 2, 3)" in custom.read_text(encoding="utf-8")


def test_render_theme_classic_disables_builtin_theme(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# Theme\n\nbody\n", encoding="utf-8")
    (root / ".nmrui.json").write_text('{"render_theme": "classic"}', encoding="utf-8")
    full_build(root)
    html = (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    assert "notemanager-theme-paper.css" not in html
    assert "notemanager-theme-modern.css" not in html
