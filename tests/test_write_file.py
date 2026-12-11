"""Vim 的 :w {file}（`:w ~/tmp/1.rst` 把当前缓冲区备份到别处）：daemon.write_text_file 的路径解析与
错误约定。以前 :w 的文件名参数被 vim.js 内置实现丢掉、当成普通 :w 保存了当前笔记，目标文件根本没写。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_filetree import _bare_daemon  # noqa: E402

from notemanager import builder  # noqa: E402


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "a.rst").write_text("a\n=====\n\n正文\n", encoding="utf-8")
    builder.full_build(root)
    return root


def test_write_file_resolves_tilde_relative_and_absolute(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / "tmp").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    root = _project(tmp_path)
    d = _bare_daemon(root)

    r = d.write_text_file(0, "notes/a.rst", "~/tmp/1.rst", "备份\n")
    assert r["ok"] is True and Path(r["path"]) == (home / "tmp" / "1.rst"), r
    assert (home / "tmp" / "1.rst").read_text(encoding="utf-8") == "备份\n"

    # 相对路径相对工程根目录（这个编辑器的 cwd）
    r = d.write_text_file(0, "notes/a.rst", "backup.rst", "b\n")
    assert r["ok"] is True and Path(r["path"]) == (root / "backup.rst").resolve(), r

    # 绝对路径照写
    tgt = tmp_path / "elsewhere.txt"
    r = d.write_text_file(0, "notes/a.rst", str(tgt), "x\n")
    assert r["ok"] is True and tgt.read_text(encoding="utf-8") == "x\n"

    # 内容逐字节写出，不做换行转换（\r\n 原样保留）
    (home / "tmp" / "crlf.txt").write_text("old", encoding="utf-8")
    d.write_text_file(0, "notes/a.rst", "~/tmp/crlf.txt", "a\r\nb\n", overwrite=True)
    assert (home / "tmp" / "crlf.txt").read_bytes() == b"a\r\nb\n"   # 内容原样，不做转换


def test_write_file_errors_follow_vim(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = _project(tmp_path)
    d = _bare_daemon(root)
    existing = tmp_path / "exists.rst"
    existing.write_text("x\n", encoding="utf-8")

    # E13：已存在，要 !
    r = d.write_text_file(0, "notes/a.rst", str(existing), "new\n")
    assert r["ok"] is False and r["error"].startswith("E13"), r
    assert existing.read_text(encoding="utf-8") == "x\n"
    r = d.write_text_file(0, "notes/a.rst", str(existing), "new\n", overwrite=True)
    assert r["ok"] is True and existing.read_text(encoding="utf-8") == "new\n"

    # E212：父目录不存在，不隐式建目录
    r = d.write_text_file(0, "notes/a.rst", str(tmp_path / "nope" / "f.rst"), "x")
    assert r["ok"] is False and r["error"].startswith("E212"), r
    assert not (tmp_path / "nope").exists()

    # 目标是目录
    r = d.write_text_file(0, "notes/a.rst", str(tmp_path), "x")
    assert r["ok"] is False and "目录" in r["error"], r

    # 没有文件名
    assert d.write_text_file(0, "notes/a.rst", "   ", "x")["error"].startswith("E32")


def test_write_file_to_the_note_itself_is_reported(tmp_path):
    root = _project(tmp_path)
    d = _bare_daemon(root)
    src = root / "notes" / "a.rst"
    r = d.write_text_file(0, "notes/a.rst", "notes/a.rst", "改了\n")
    assert r == {"ok": False, "same_file": True, "path": str(src.resolve())}, r
    assert src.read_text(encoding="utf-8") == "a\n=====\n\n正文\n"   # 前端改走普通保存，这里不动文件


def test_write_file_invalid_project(tmp_path):
    root = _project(tmp_path)
    d = _bare_daemon(root)
    assert d.write_text_file(5, "notes/a.rst", "x.rst", "x")["ok"] is False
