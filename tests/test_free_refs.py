from pathlib import Path

from notemanager.builder import full_build, update_file


def _write_project(root: Path) -> None:
    root.mkdir()
    (root / "lxc.rst").write_text(
        ":dtag:`Linux`\n\n:index:`LXC`\n************\n\nLXC body.\n",
        encoding="utf-8",
    )
    (root / "other.rst").write_text(
        "Other\n=====\n\n"
        "Plain :ref:`LXC`.\n\n"
        "Chapter :ref:`chapter:LXC`.\n\n"
        "Index :ref:`index:LXC`.\n\n"
        "Name :ref:`fname:lxc`.\n\n"
        "Tag :ref:`dtag:Linux`.\n\n"
        "Custom :ref:`show <LXC>`.\n",
        encoding="utf-8",
    )


def test_free_refs_resolve_by_section_index_dtag_and_filename(tmp_path):
    root = tmp_path / "proj"
    _write_project(root)
    full_build(root)
    html = (root / ".NoteManager" / "html" / "other.html").read_text(encoding="utf-8")
    assert 'href="lxc.html#lxc">LXC</a>' in html
    assert '<p>Chapter <a class="reference external nm-ref-auto-title" href="lxc.html#lxc">LXC</a>.</p>' in html
    assert 'href="lxc.html">LXC</a>' in html
    assert 'href="lxc.html">lxc</a>' in html
    assert 'href="lxc.html">Linux</a>' in html
    assert 'href="lxc.html#lxc">show</a>' in html


def test_free_refs_survive_incremental_update(tmp_path):
    root = tmp_path / "proj"
    _write_project(root)
    full_build(root)
    ref = root / "other.rst"
    ref.write_text(
        "Other\n=====\n\nUpdated :ref:`LXC`.\n", encoding="utf-8"
    )
    update_file(root, ref)
    html = (root / ".NoteManager" / "html" / "other.html").read_text(encoding="utf-8")
    assert 'Updated <a class="reference external nm-ref-auto-title" href="lxc.html#lxc">LXC</a>.' in html


def test_ambiguous_free_ref_keeps_chooser_candidates(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.rst").write_text("Same\n====\n\nA\n", encoding="utf-8")
    (root / "b.rst").write_text("Same\n====\n\nB\n", encoding="utf-8")
    (root / "ref.rst").write_text("Refs\n====\n\n:ref:`Same`.\n", encoding="utf-8")
    full_build(root)
    html = (root / ".NoteManager" / "html" / "ref.html").read_text(encoding="utf-8")
    assert "data-nm-ref-candidates=" in html


def test_incremental_target_addition_relinks_existing_references(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "ref.rst").write_text(
        "Refs\n====\n\nSee :ref:`LXC`.\n", encoding="utf-8"
    )
    target = root / "target.rst"
    target.write_text("Other\n=====\n\nbody\n", encoding="utf-8")
    full_build(root)
    before = (root / ".NoteManager" / "html" / "ref.html").read_text(encoding="utf-8")
    assert 'href="target.html#lxc"' not in before

    target.write_text(
        ":index:`LXC`\n************\n\nbody\n", encoding="utf-8"
    )
    update_file(root, target)
    after = (root / ".NoteManager" / "html" / "ref.html").read_text(encoding="utf-8")
    assert 'href="target.html#lxc">LXC</a>' in after


def test_incremental_index_addition_relinks_index_reference(tmp_path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "ref.rst").write_text(
        "Refs\n====\n\nSee :ref:`index:LXC`.\n", encoding="utf-8"
    )
    target = root / "target.rst"
    target.write_text("LXC\n===\n\nbody\n", encoding="utf-8")
    full_build(root)
    before = (root / ".NoteManager" / "html" / "ref.html").read_text(encoding="utf-8")
    assert 'href="target.html">LXC</a>' not in before

    target.write_text(
        ":index:`LXC`\n************\n\nbody\n", encoding="utf-8"
    )
    update_file(root, target)
    after = (root / ".NoteManager" / "html" / "ref.html").read_text(encoding="utf-8")
    assert 'href="target.html">LXC</a>' in after
