"""静态资源同步不能删除目录重拷，也不能在文件被占用时截断重写。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import notemanager.builder as B


def test_copy_file_atomic_keeps_old_file_when_target_is_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_IS_WINDOWS", True)
    src = tmp_path / "src.js"
    dst = tmp_path / "dst.js"
    src.write_text("new content", encoding="utf-8")
    dst.write_text("old", encoding="utf-8")
    real_replace = os.replace

    def deny_replace(src_path, dst_path):
        if Path(dst_path) == dst:
            raise PermissionError(13, "拒绝访问", str(dst_path))
        return real_replace(src_path, dst_path)

    monkeypatch.setattr(B.os, "replace", deny_replace)
    monkeypatch.setattr(B.time, "sleep", lambda _s: None)

    assert B._copy_file_atomic(src, dst) is False

    assert dst.read_text(encoding="utf-8") == "old", "目标被占用时不能截断成半截内容"
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_copy_static_assets_syncs_in_place_and_removes_stale_files(tmp_path, monkeypatch):
    static = tmp_path / "_static"
    stale_dir = static / "codemirror" / "obsolete"
    stale_dir.mkdir(parents=True)
    (stale_dir / "old.js").write_text("old", encoding="utf-8")

    def no_rmtree(*_args, **_kwargs):
        raise AssertionError("静态资源同步不能在 Windows 上 rmtree 整个目录")

    monkeypatch.setattr(B.shutil, "rmtree", no_rmtree)

    B._copy_static_assets(static)
    B._copy_static_assets(static)

    assert (static / "notemanager.js").read_text(encoding="utf-8") == B._DEFAULT_JS
    assert (static / "notemanager.css").read_text(encoding="utf-8") == B._DEFAULT_CSS
    assert (static / "mermaid.min.js").stat().st_size == (
        Path(B.__file__).parent / "renderer" / "assets" / "mermaid.min.js"
    ).stat().st_size
    assert (static / "codemirror").is_dir()
    assert not (stale_dir / "old.js").exists(), "源目录里已不存在的旧文件应被清理"


def test_static_copy_keeps_going_when_one_asset_is_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_IS_WINDOWS", True)
    static = tmp_path / "_static"
    B._copy_static_assets(static)
    target = static / "mermaid.min.js"
    target.write_text("old", encoding="utf-8")
    real_replace = os.replace

    def deny_replace(src_path, dst_path):
        if Path(dst_path) == target:
            raise PermissionError(13, "拒绝访问", str(dst_path))
        return real_replace(src_path, dst_path)

    monkeypatch.setattr(B.os, "replace", deny_replace)
    monkeypatch.setattr(B.time, "sleep", lambda _s: None)

    B._copy_static_assets(static)

    assert target.read_text(encoding="utf-8") == "old"
    assert (static / "nm-annotations.js").is_file(), "一个资源被占用不应中断其余资源同步"
    assert not [p for p in static.iterdir() if p.name.endswith(".tmp")]


def test_posix_asset_errors_are_not_swallowed(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_IS_WINDOWS", False)
    src = tmp_path / "src.js"
    dst = tmp_path / "dst.js"
    src.write_text("new content", encoding="utf-8")
    dst.write_text("old", encoding="utf-8")
    real_replace = os.replace

    def deny_replace(src_path, dst_path):
        if Path(dst_path) == dst:
            raise PermissionError(13, "拒绝访问", str(dst_path))
        return real_replace(src_path, dst_path)

    monkeypatch.setattr(B.os, "replace", deny_replace)
    with pytest.raises(PermissionError):
        B._copy_file_atomic(src, dst)
    assert dst.read_text(encoding="utf-8") == "old"
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
