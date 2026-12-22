"""Windows 路径分隔符相关回归：搜索索引/离线搜索/终端搜索，以及升级后静态资源不刷新。

背景：Windows 上 ``str(Path)`` 是反斜杠，而索引导入、浏览器离线搜索和 SQLite
里用的都是 POSIX 路径，导致目录搜不到、索引导入整批跳过；另外旧版
``scan_manifest.json`` 会让启动时漏掉运行时指纹比较，页面继续加载旧版
``_static/notemanager.js``（没有 ``fn:``/``dgrep:`` 支持）。
"""

from __future__ import annotations

import json
from pathlib import Path

from notemanager import index_db, index_query
from notemanager.builder import (
    full_build,
    read_project_state,
    rebuild_globals_only,
)
from notemanager.cli import _resolve_dir_from_result, _resolve_source_from_result
from notemanager.daemon import _need_rebuild_on_startup
from notemanager.indexer import filter_search_documents, parse_search_query
from notemanager.scan_manifest import runtime_fingerprint


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "root.md").write_text("# Root\n\nroot body\n", encoding="utf-8")
    sub = root / "sub"
    sub.mkdir()
    (sub / "note.md").write_text("# Sub Note\n\nalpha vim body\n", encoding="utf-8")
    (sub / "easytxt.vim.rst").write_text("Easy\n====\n\nbody\n", encoding="utf-8")
    full_build(root)
    return root


def _search_index(root: Path) -> Path:
    return root / ".NoteManager" / "html" / "_index" / "search_index.json"


def test_search_index_paths_use_posix_on_windows(tmp_path: Path):
    root = _project(tmp_path)
    docs = json.loads(_search_index(root).read_text(encoding="utf-8"))["documents"]
    paths = [str(d.get("path") or "") for d in docs]
    assert any(p.startswith("sub/") for p in paths), paths
    assert not any("\\" in p for p in paths), paths


def test_index_import_accepts_legacy_backslash_search_index(tmp_path: Path):
    root = _project(tmp_path)
    index_file = _search_index(root)
    data = json.loads(index_file.read_text(encoding="utf-8"))
    for doc in data["documents"]:
        doc["path"] = str(doc.get("path") or "").replace("/", "\\")
    index_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    status = index_db.rebuild_index(root)

    assert status.entry_count == len(data["documents"]), "旧版 Windows 产物不应再被整批跳过"
    hits = index_query.search(root, "chapter:Sub Note")
    assert any(h.get("type") == "chapter" and str(h.get("path", "")).startswith("sub/") for h in hits), hits


def test_filter_search_derives_directories_and_supports_dgrep(tmp_path: Path):
    entries = [
        {"type": "fname", "title": "note", "path": "sub\\note.html", "text": "note.md", "snippet": ""},
        {"type": "grep", "title": "note:3", "path": "sub\\note.html", "text": "sub\\note.md", "snippet": "vim"},
    ]

    fn_hits = filter_search_documents(entries, "fn:sub")
    assert any(
        h.get("type") == "dir" and h.get("path") == "index.html#nm-dir=sub"
        for h in fn_hits
    ), fn_hits

    assert parse_search_query("dgrep:vim") == ("grep", "vim")
    grep_hits = filter_search_documents(entries, "dgrep:vim")
    assert [h.get("snippet") for h in grep_hits] == ["vim"]


def test_cli_resolves_dotted_filename_and_directory_result(tmp_path: Path):
    root = _project(tmp_path)

    assert _resolve_source_from_result(root, "sub/easytxt.vim.html") == (
        root / "sub" / "easytxt.vim.rst"
    )
    assert _resolve_source_from_result(root, "sub\\easytxt.vim.html") == (
        root / "sub" / "easytxt.vim.rst"
    )
    assert _resolve_dir_from_result(
        root, {"type": "dir", "text": "sub/", "path": "index.html#nm-dir=sub"}
    ) == root / "sub"


def test_partial_global_refresh_keeps_previous_runtime_fingerprint(tmp_path: Path):
    root = _project(tmp_path)
    state = read_project_state(root)
    assert state["runtime_fingerprint"] == runtime_fingerprint()

    state["runtime_fingerprint"] = "old-build-fingerprint"
    (root / ".NoteManager" / "build_state.json").write_text(
        json.dumps(state, ensure_ascii=False), encoding="utf-8"
    )

    rebuild_globals_only(
        root, refresh_static_assets=False, refresh_project_assets=False,
        write_search_relations=True,
    )

    assert read_project_state(root)["runtime_fingerprint"] == "old-build-fingerprint"
    # 没有上次状态时不冒充“已经按当前代码整工程构建过”。
    (root / ".NoteManager" / "build_state.json").unlink()
    rebuild_globals_only(
        root, refresh_static_assets=False, refresh_project_assets=False,
        write_search_relations=True,
    )
    assert read_project_state(root)["runtime_fingerprint"] == ""


def test_startup_detects_runtime_change_even_with_old_manifest_version(tmp_path: Path):
    root = _project(tmp_path)
    manifest_file = root / ".NoteManager" / "scan_manifest.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest["version"] = 2
    manifest["runtime_fingerprint"] = "stale-before-code-upgrade"
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    assert _need_rebuild_on_startup(root) is True


def test_full_build_records_current_runtime_fingerprint(tmp_path: Path):
    root = _project(tmp_path)
    assert read_project_state(root)["runtime_fingerprint"] == runtime_fingerprint()
    assert _need_rebuild_on_startup(root) is False


def test_runtime_fingerprint_is_captured_at_import(monkeypatch):
    from notemanager import scan_manifest

    before = runtime_fingerprint()
    monkeypatch.setattr(scan_manifest, "_compute_runtime_fingerprint", lambda: "changed-runtime")
    assert runtime_fingerprint() == before
    assert scan_manifest._RUNTIME_FINGERPRINT == before
