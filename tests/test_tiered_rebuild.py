"""分级重建（docs/重新构建分级.md）：只重做变化的文件，其余页面复用。

判据：缺上次状态 / 产物不全 / 渲染器或样式变过 / 变化太多 → 整工程重建；
没有变化 → 跳过；其余 → 增量（新增、修改、删除 + 全局产物重建）。
"""

from __future__ import annotations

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
    assert r["tier"] == R.NOOP
    assert (root / ".NoteManager" / "html" / "a.html").stat().st_mtime_ns == before


def test_incremental_updates_only_changed_pages(tmp_path):
    root = _project(tmp_path, {
        "a.rst": "A\n=\n\n旧内容\n",
        "b.rst": "B\n=\n\n另一篇\n",
    })
    b_before = (root / ".NoteManager" / "html" / "b.html").stat().st_mtime_ns
    _bump(root / "a.rst", "A\n=\n\n新内容\n")

    r = R.tiered_build(root)
    assert r["tier"] == R.INCREMENTAL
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
    assert r["tier"] == R.INCREMENTAL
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
    assert r["tier"] == R.INCREMENTAL
    assert [p.as_posix() for p in r["plan"].removed] == ["sub/b.rst"]
    assert not (root / ".NoteManager" / "html" / "sub" / "b.html").exists()
    # 取消忽略 → 增量把页面加回来，不需要全量
    (root / ".nmrignore").write_text("", encoding="utf-8")
    r = R.tiered_build(root)
    assert r["tier"] == R.INCREMENTAL
    assert (root / ".NoteManager" / "html" / "sub" / "b.html").is_file()


def test_falls_back_to_full_when_state_missing_or_runtime_changed(tmp_path, monkeypatch):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    (root / ".NoteManager" / BUILD_STATE_NAME).unlink()
    assert R.plan_rebuild(root).tier == R.FULL

    full_build(root)
    monkeypatch.setattr(R, "runtime_fingerprint", lambda: "changed-runtime")
    plan = R.plan_rebuild(root)
    assert plan.tier == R.FULL and "渲染器" in plan.reason


def test_falls_back_to_full_when_too_many_changes(tmp_path):
    files = {f"n{i}.rst": f"N{i}\n==\n\n内容\n" for i in range(R.FULL_MIN_COUNT + 5)}
    root = _project(tmp_path, files)
    for i in range(R.FULL_MIN_COUNT + 2):
        _bump(root / f"n{i}.rst", f"N{i}\n==\n\n改过\n")
    plan = R.plan_rebuild(root)
    assert plan.tier == R.FULL and "变化太多" in plan.reason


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
    assert r["tier"] == R.INCREMENTAL
    assert r.get("plan")
    a_html = _html(root, "a.html")
    assert "b.html" not in a_html


def test_progress_lines_mention_tier(tmp_path):
    root = _project(tmp_path, {"a.rst": "A\n=\n\n内容\n"})
    _bump(root / "a.rst", "A\n=\n\n改过\n")
    lines: list[str] = []
    R.tiered_build(root, progress=lines.append)
    assert any("增量重建" in line for line in lines), lines
