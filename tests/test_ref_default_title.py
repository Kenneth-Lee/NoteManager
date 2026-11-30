from pathlib import Path

from notemanager.builder import full_build


def test_ref_without_title_uses_target_section_title(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.rst").write_text(
        "Target\n======\n\n.. _foo:\n\n补充：其他一些很难放到正文中的逻辑\n"
        "==================================\n\nbody\n",
        encoding="utf-8",
    )
    (root / "b.rst").write_text(
        "Source\n======\n\nSee :ref:`foo` and :ref:`named <foo>`.\n",
        encoding="utf-8",
    )
    full_build(root)
    html = (root / ".NoteManager" / "html" / "b.html").read_text(encoding="utf-8")
    assert "补充：其他一些很难放到正文中的逻辑</a>" in html
    assert ">named</a>" in html
