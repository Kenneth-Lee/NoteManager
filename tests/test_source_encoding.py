"""源文件编码：统一读取入口 + 逐文件隔离（Windows 记事本存的 UTF-16 .md 曾让 `nmr add` 整体失败）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from test_browser_editor_smoke import _make_project

from notemanager.encoding import SourceDecodeError, read_source_text


def test_read_source_text_bom_and_fallback(tmp_path: Path):
    utf16 = tmp_path / "u16.md"
    utf16.write_bytes("# 标题\n\n正文\n".encode("utf-16-le") + b"")  # 无 BOM 的 UTF-16
    try:
        read_source_text(utf16)
        assert False, "无 BOM 的 UTF-16 应判定为无法识别（含 NUL）"
    except SourceDecodeError as e:
        assert "另存为 UTF-8" in str(e)

    utf16.write_bytes(b"\xff\xfe" + "# 标题\n\n正文\n".encode("utf-16-le"))  # 记事本 "Unicode"
    text, warn = read_source_text(utf16)
    assert text.startswith("# 标题") and warn and "UTF-16" in warn

    gb = tmp_path / "gb.md"
    gb.write_bytes("# 中文标题\n\n正文。\n".encode("gb18030"))
    text, warn = read_source_text(gb)
    assert text.startswith("# 中文标题") and warn and "GB18030" in warn

    good = tmp_path / "ok.md"
    good.write_bytes(b"\xef\xbb\xbf# ok\n")
    assert read_source_text(good) == ("# ok\n", None)

    junk = tmp_path / "bin.md"
    junk.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 16)
    try:
        read_source_text(junk)
        assert False
    except SourceDecodeError:
        pass


def test_full_build_isolates_undecodable_and_fallback_files(tmp_path: Path):
    ui = _make_project(tmp_path, "# 好\n\n正文\n", ext=".md")
    root = ui.parent.parent  # _make_project 的工程根
    # 三个问题文件：UTF-16（能读，带警告）、GB18030（能读，带警告）、JPEG 头的二进制（读不出）
    (root / "u16.md").write_bytes(b"\xff\xfe" + "# 十六\n\n字\n".encode("utf-16-le"))
    (root / "gb.md").write_bytes("# 国标\n\n内容\n".encode("gb18030"))
    (root / "bin.md").write_bytes(b"\xff\xd8\xff\xe0" + bytes(32))
    lines: list[str] = []
    from notemanager.builder import full_build
    nm_dir = full_build(root, progress=lines.append)
    assert (nm_dir / "html" / "a.html").exists()
    assert (nm_dir / "html" / "u16.html").exists() and (nm_dir / "html" / "gb.html").exists()
    # 二进制文件：占位页 + 诊断 error，其他文件照常
    bin_html = (nm_dir / "html" / "bin.html").read_text(encoding="utf-8")
    assert "这个文件没能渲染" in bin_html and "另存为 UTF-8" in bin_html
    assert any("跳过" in ln and "bin.md" in ln for ln in lines), lines
    d = (nm_dir / "html" / "_diag" / "bin.txt").read_text(encoding="utf-8")
    assert "bin.md:1:1: error:" in d and "无法识别文件编码" in d
    # 回退读取的文件带 warn 记录；UTF-16 的标题正确解析
    assert "gb.md:1:1: warn: 文件不是 UTF-8" in (nm_dir / "html" / "_diag" / "gb.txt").read_text(encoding="utf-8")
    assert "u16.md:1:1: warn: 文件是 UTF-16" in (nm_dir / "html" / "_diag" / "u16.txt").read_text(encoding="utf-8")
    assert "<h1" in (nm_dir / "html" / "u16.html").read_text(encoding="utf-8") or "十六" in (nm_dir / "html" / "u16.html").read_text(encoding="utf-8")


def test_nmr_check_reports_docutils_markup_warnings(tmp_path: Path):
    """`nmr check` 的 RST 检查走真实渲染管线：行内代码/粗体结束串后跟中文标点这类
    会让页面出现一堆 System Message 的问题，以前 report_level=5 把 WARNING 全吞了。"""
    from notemanager.checker import check_file
    bad = tmp_path / "bad.rst"
    bad.write_text("- **全局**（任何界面）：x\n\n- 公式 ``$$...$$``（相同）。\n\n.. index:: 词\n\n:dtag:`标签`\n", encoding="utf-8")
    diags = check_file(bad)
    msgs = [(d.line, d.kind, d.message) for d in diags]
    assert (1, "RST Warning", "Inline strong start-string without end-string.") in msgs, msgs
    assert any(l == 3 and "Inline literal" in m for l, k, m in msgs), msgs
    assert not any("index" in m for _, _, m in msgs), msgs   # .. index:: 由索引器处理，不算问题
    good = tmp_path / "good.rst"
    good.write_text("标题\n=====\n\n:ref:`x` 与 ``代码`` ，以及 ``:dtag:`标签`` 角色。\n", encoding="utf-8")
    assert check_file(good) == []


def test_oversized_source_is_skipped_not_read(tmp_path: Path, monkeypatch):
    """超大源文件不当笔记读取：抛 SourceTooLargeError（SourceDecodeError 子类），构建走逐文件隔离出占位页。"""
    import notemanager.encoding as E
    big = tmp_path / "big.log.md"
    big.write_text("x" * 5000, encoding="utf-8")
    monkeypatch.setattr(E, "MAX_SOURCE_BYTES", 1024)
    with pytest.raises(E.SourceTooLargeError) as ei:
        read_source_text(big)
    assert isinstance(ei.value, SourceDecodeError) and "4.9 KB" in str(ei.value) or "MB" in str(ei.value)
    (tmp_path / "ok.md").write_text("# ok\n\n正文\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(tmp_path)
    html = (tmp_path / ".NoteManager" / "html" / "big.log.html").read_text(encoding="utf-8")
    assert "超过上限" in html
    assert (tmp_path / ".NoteManager" / "html" / "ok.html").is_file()
