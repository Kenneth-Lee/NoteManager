from __future__ import annotations

from pathlib import Path

from notemanager import index_db
from notemanager.builder import full_build, rebuild_globals_only
from notemanager.rebuild import CATCHUP, plan_rebuild, tiered_build


def test_live_background_does_not_rewrite_large_json(tmp_path: Path):
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n## 章节\n\n正文\n", encoding="utf-8")
    (root / "b.md").write_text("# B\n\n[链接](a.md)\n", encoding="utf-8")
    full_build(root)
    index_db.rebuild_index(root)
    index_dir = root / ".NoteManager" / "html" / "_index"
    files = [index_dir / "search_index.json", index_dir / "relations.json"]
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}

    rebuild_globals_only(
        root,
        refresh_static_assets=False,
        refresh_project_assets=False,
        write_search_relations=False,
    )

    for p in files:
        data, mtime = before[p]
        assert p.read_bytes() == data, p.name
        assert p.stat().st_mtime_ns == mtime, p.name
    marker = root / ".NoteManager" / "search_relations_stale"
    assert marker.is_file()
    plan = plan_rebuild(root)
    assert plan.tier == CATCHUP and "静态回退" in plan.reason
    tiered_build(root)
    assert not marker.exists()
    assert (index_dir / "search_index.json").stat().st_mtime_ns > before[files[0]][1]
