"""重建的分档（docs/重新构建分级.md）：重建是兜底，日常改动由文件监控处理。

判据：样式/脚本/模板变过、产物不全、没有上次摘要、要补的改动太多 → 整工程重建；
监控已经把改动建好了 → 什么都不做；监控漏掉的改动（停机期间的编辑、忽略规则变化等）
→ 只重做那几篇，其余页面复用。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

import notemanager.rebuild as R
from notemanager.builder import BUILD_STATE_NAME, full_build, read_project_state


def _project(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    full_build(root)
    return root


def _bump(path: Path, text: str) -> None:
    """改文件并让 mtime 明确变化（有些文件系统 mtime 精度粗）。"""
    path.write_text(text, encoding="utf-8")
    st = path.stat()
    os.utime(path, (st.st_atime + 1, st.st_mtime + 1))


def _html(root: Path, rel: str) -> str:
    return (root / ".NoteManager" / "html" / rel).read_text(encoding="utf-8")


def test_noop_when_nothing_changed(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    before = (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns
    r = R.tiered_build(root)
    assert r["tier"] == R.UPTODATE
    assert "监控已经把改动都建好了" in r["summary"]
    assert (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns == before


def test_incremental_updates_only_changed_pages(tmp_path):
    root = _project(tmp_path, {
        "a.rst": "A\n=\n\n旧内容\n",
        "b.rst": "B\n=\n\n另一篇\n",
    })
    b_before = (root / ".NoteManager" / "html" / "b.html").stat().st_mtime_ns
    _bump(root / "a.rst", "A\n=\n\n新内容\n")

    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert [f.rel_path.as_posix() for f in r["plan"].changed] == ["a.rst"]
    assert "新内容" in _html(root, "a.html")
    # 未修改的页面不重写（浏览器不会因为 rebuild 而全站刷新）
    assert (root / ".NoteManager" / "html" / "b.html").stat().st_mtime_ns == b_before
    # 全局产物照常更新
    index = (root / ".NoteManager" / "html" / "_index" / "search_index.json").read_text(encoding="utf-8")
    assert "新内容" in index
    assert (root / ".NoteManager" / "html" / "index.html").is_file()
    # 状态更新到新摘要
    state = read_project_state(root)
    assert "a.rst" in state["files"]


def test_incremental_handles_added_and_removed(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n", "b.rst": "B\n=\n\n内容\n"})
    (root / "c.rst").write_text("C\n=\n\n新笔记\n", encoding="utf-8")
    (root / "b.rst").unlink()

    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert [f.rel_path.as_posix() for f in r["plan"].added] == ["c.rst"]
    assert [p.as_posix() for p in r["plan"].removed] == ["b.rst"]
    assert (root / ".NoteManager" / "html" / "c.html").is_file()
    assert not (root / ".NoteManager" / "html" / "b.html").exists()
    landing = _html(root, "index.html")
    assert "c.html" in landing and "b.html" not in landing


def test_ignore_rule_change_is_incremental(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n", "sub/b.rst": "B\n=\n\n内容\n"})
    assert (root / ".NoteManager" / "html" / "sub" / "b.html").is_file()
    (root / ".nmrignore").write_text("sub/\n", encoding="utf-8")

    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert [p.as_posix() for p in r["plan"].removed] == ["sub/b.rst"]
    assert not (root / ".NoteManager" / "html" / "sub" / "b.html").exists()
    # 取消忽略 → 增量把页面加回来，不需要全量
    (root / ".nmrignore").write_text("", encoding="utf-8")
    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert (root / ".NoteManager" / "html" / "sub" / "b.html").is_file()


def test_falls_back_to_full_when_state_missing_or_runtime_changed(tmp_path, monkeypatch):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    (root / ".NoteManager" / BUILD_STATE_NAME).unlink()
    assert R.plan_rebuild(root).tier == R.FULL

    full_build(root)
    monkeypatch.setattr(R, "runtime_fingerprint", lambda: "changed-runtime")
    plan = R.plan_rebuild(root)
    assert plan.tier == R.FULL and "监控看不到" in plan.reason


def test_falls_back_to_full_when_too_many_changes(tmp_path):
    files = {f"n{i}.rst": f"N{i}\n==\n\n内容\n" for i in range(R.FULL_MIN_COUNT + 5)}
    root = _project(tmp_path, files)
    for i in range(R.FULL_MIN_COUNT + 2):
        _bump(root / f"n{i}.rst", f"N{i}\n==\n\n改过\n")
    plan = R.plan_rebuild(root)
    assert plan.tier == R.FULL and "超过门槛" in plan.reason


def test_force_full_flag(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    assert R.plan_rebuild(root, force_full=True).tier == R.FULL
    r = R.tiered_build(root, force_full=True)
    assert r["tier"] == R.FULL


def test_missing_output_falls_back_to_full(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    (root / ".NoteManager" / "html" / "index.html").unlink()
    assert R.plan_rebuild(root).tier == R.FULL


def test_incremental_keeps_refs_and_backlinks_consistent(tmp_path):
    root = _project(tmp_path, {
        "b.rst": "B 的标题\n========\n\n被引用\n",
        "a.rst": "A\n=\n\n见 :ref:`B 的标题`。\n",
    })
    assert "B 的标题" in _html(root, "a.html")
    # 删掉被引用的笔记：引用它的页面要跟着重渲染（链接不能指向已删除的页面）
    (root / "b.rst").unlink()
    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert r.get("plan")
    a_html = _html(root, "a.html")
    assert "b.html" not in a_html


def test_progress_lines_mention_tier(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    _bump(root / "a.rst", "A\n=\n\n改过\n")
    lines: list[str] = []
    R.tiered_build(root, progress=lines.append)
    assert any("补齐监控遗漏的改动" in line for line in lines), lines


def test_watcher_ignore_change_uses_catchup_not_full(tmp_path, monkeypatch):
    """`.nmrignore` 变更由监控自动处理，而且只补受影响的文件（不是整工程重建）。"""
    from notemanager import watcher as W

    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n", "sub/b.rst": "B\n=\n\n内容\n"})
    a_before = (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns
    (root / ".nmrignore").write_text("sub/\n", encoding="utf-8")

    handler = W.NoteEventHandler.__new__(W.NoteEventHandler)
    handler.project_root = root
    handler.debounce_seconds = 0.3
    handler._ignore_rules = []
    calls: list[dict] = []
    real = R.tiered_build

    def spy(project_root, **kw):
        result = real(project_root, **kw)
        calls.append(result)
        return result

    monkeypatch.setattr(R, "tiered_build", spy)
    handler._on_ignore_file_changed()

    assert calls and calls[0]["tier"] == R.CATCHUP, calls
    assert not (root / ".NoteManager" / "html" / "sub" / "b.html").exists()
    # 没有变化的页面不重写
    assert (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns == a_before


def test_rebuild_reports_uptodate_after_offline_edits_are_applied(tmp_path):
    """停机期间改的笔记：rebuild 补齐一次；再跑一次就报“监控已经建好了”。"""
    root = _project(tmp_path, {"a.rst": "A\n=\n\n旧\n"})
    _bump(root / "a.rst", "A\n=\n\n停机期间改的\n")
    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert "停机期间改的" in (root / ".NoteManager" / "html" / "a.html").read_text(encoding="utf-8")
    r2 = R.tiered_build(root)
    assert r2["tier"] == R.UPTODATE


def test_ignore_change_without_note_changes_refreshes_globals(tmp_path):
    """忽略规则只影响非笔记文件（图片目录）时：页面不动，但 assets.json 等全局产物要刷新。

    回归：以前这种情况算出“0 个变化”，增量入口以“非笔记文件”为由直接返回，assets.json 停在
    上一次构建的样子——用户看到“未引用的资源”永远是空的（合并工程 + `.nmrignore` 里写了 `_*`）。
    """
    root = _project(tmp_path, {
        "_static/used.png": "PNG",
        "_static/orphan.png": "PNG",
        "a.rst": "A\n=\n\n.. image:: _static/used.png\n",
    })
    (root / ".nmrignore").write_text("_*\n", encoding="utf-8")
    full_build(root)
    assets = root / ".NoteManager" / "html" / "_index" / "assets.json"
    assert json.loads(assets.read_text(encoding="utf-8"))["assets"] == {}

    a_before = (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns
    (root / ".nmrignore").write_text("", encoding="utf-8")     # 去掉过滤
    r = R.tiered_build(root)
    assert r["tier"] == R.CATCHUP
    assert r["plan"].dirty_count == 0                      # 笔记一篇都没变
    assert "只重建索引" in r["summary"] or "页面不重写" in r["summary"], r["summary"]

    data = json.loads(assets.read_text(encoding="utf-8"))
    assert "a_files-missing-should-not-appear" not in data["assets"]
    assert data["orphans"] == ["_static/orphan.png"], data["orphans"]
    assert data["assets"]["_static/used.png"]["referenced_by"][0]["source_path"] == "a.rst"
    # 页面没重写
    assert (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns == a_before
