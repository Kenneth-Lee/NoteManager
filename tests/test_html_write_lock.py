"""Windows 上写页面时目标文件被占用的回归测试。

症状：``nmr rebuild`` 在 ``os.replace(tmp, html)`` 处抛 ``[WinError 5] 拒绝访问``，
整个工程的整工程重建就此中断。原因是目标 HTML 当时被别的进程打开着（Web 服务发页、
浏览器/编辑器、杀毒扫描……）。这里用 monkeypatch 模拟失败，验证：
短暂占用会重试成功；“允许写、不允许删”的占用退回原地重写；真正写不进时给出可读提示，
且不留下临时文件。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import notemanager.builder as B


def _project(tmp_path: Path, text: str = "旧内容") -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    (root / "a.rst").write_text(f"A\n=\n\n{text}\n", encoding="utf-8")
    return root


def _page(root: Path) -> Path:
    return root / ".NoteManager" / "html" / "a.html"


def _no_temp_files(root: Path) -> bool:
    return not list((root / ".NoteManager" / "html").rglob("*.tmp"))


def test_full_build_retries_when_page_is_briefly_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_IS_WINDOWS", True)
    root = _project(tmp_path)
    real_replace = os.replace
    attempts = {"n": 0}

    def flaky_replace(src, dst):
        if Path(dst) == _page(root) and attempts["n"] < 3:
            attempts["n"] += 1
            raise PermissionError(13, "拒绝访问", str(dst))
        return real_replace(src, dst)

    monkeypatch.setattr(B.os, "replace", flaky_replace)
    monkeypatch.setattr(B.time, "sleep", lambda _s: None)

    B.full_build(root)

    assert attempts["n"] == 3, "短暂占用应重试，而不是中断整工程重建"
    assert "旧内容" in _page(root).read_text(encoding="utf-8")
    assert _no_temp_files(root)


def test_page_falls_back_to_in_place_when_replace_is_always_denied(tmp_path, monkeypatch):
    """Web 服务发页时文件打开着但允许写：os.replace 一直失败，原地重写仍能成功。"""
    monkeypatch.setattr(B, "_IS_WINDOWS", True)
    root = _project(tmp_path, "旧内容")
    B.full_build(root)
    page = _page(root)
    assert "旧内容" in page.read_text(encoding="utf-8")

    src = root / "a.rst"
    src.write_text("A\n=\n\n新内容\n", encoding="utf-8")
    real_replace = os.replace

    def deny_replace(src_path, dst):
        if Path(dst) == page:
            raise PermissionError(13, "拒绝访问", str(dst))
        return real_replace(src_path, dst)

    monkeypatch.setattr(B.os, "replace", deny_replace)
    monkeypatch.setattr(B.time, "sleep", lambda _s: None)

    B.update_file(root, src, refresh_static_assets=False)

    assert "新内容" in page.read_text(encoding="utf-8")
    assert _no_temp_files(root)


def test_other_platforms_replace_once_without_retry_or_fallback(tmp_path, monkeypatch):
    root = _project(tmp_path, "旧内容")
    B.full_build(root)
    page = _page(root)
    src = root / "a.rst"
    src.write_text("A\n=\n\n新内容\n", encoding="utf-8")
    real_replace = os.replace
    calls = {"replace": 0, "sleep": 0}

    def deny_replace(src_path, dst):
        if Path(dst) == page:
            calls["replace"] += 1
            raise PermissionError(13, "拒绝访问", str(dst))
        return real_replace(src_path, dst)

    def count_sleep(_seconds):
        calls["sleep"] += 1

    monkeypatch.setattr(B, "_IS_WINDOWS", False)
    monkeypatch.setattr(B.os, "replace", deny_replace)
    monkeypatch.setattr(B.time, "sleep", count_sleep)

    with pytest.raises(PermissionError):
        B.update_file(root, src, refresh_static_assets=False)

    assert calls == {"replace": 1, "sleep": 0}, "非 Windows 平台不应重试或原地回退"
    assert "旧内容" in page.read_text(encoding="utf-8")


def test_page_write_reports_locked_file_and_keeps_old_page(tmp_path, monkeypatch):
    monkeypatch.setattr(B, "_IS_WINDOWS", True)
    root = _project(tmp_path, "旧内容")
    B.full_build(root)
    page = _page(root)
    before = page.read_text(encoding="utf-8")

    src = root / "a.rst"
    src.write_text("A\n=\n\n新内容\n", encoding="utf-8")
    real_open = open
    real_replace = os.replace

    def deny_replace(src_path, dst):
        if Path(dst) == page:
            raise PermissionError(13, "拒绝访问", str(dst))
        return real_replace(src_path, dst)

    def deny_in_place(file, mode="r", *args, **kwargs):
        # _replace_html 退回原地重写时用的是 builtins.open(page, "w")
        if Path(file) == page and "w" in mode:
            raise PermissionError(13, "拒绝访问", str(file))
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(B.os, "replace", deny_replace)
    monkeypatch.setattr(B.time, "sleep", lambda _s: None)
    monkeypatch.setattr(B, "open", deny_in_place, raising=False)

    with pytest.raises(PermissionError) as excinfo:
        B.update_file(root, src, refresh_static_assets=False)

    message = str(excinfo.value)
    assert str(page) in message
    assert "占用" in message
    assert page.read_text(encoding="utf-8") == before
    assert _no_temp_files(root)
