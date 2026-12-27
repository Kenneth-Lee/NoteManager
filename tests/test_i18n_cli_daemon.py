"""Tests for Phase 3 i18n: CLI, daemon, checker, config, table, convert, rebuild, encoding, desktop, and skills."""

from __future__ import annotations

import argparse
import io
import json
import re
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pytest

from notemanager import (
    checker,
    cli,
    config_store,
    convert_note,
    desktop,
    encoding,
    i18n,
    rebuild,
    skill_install,
    table_editor,
)
from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text))


def _iter_parsers(parser: argparse.ArgumentParser, prefix: str = "nmr"):
    yield prefix, parser
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            seen = set()
            for name, sub in action.choices.items():
                if id(sub) in seen:
                    continue
                seen.add(id(sub))
                yield from _iter_parsers(sub, f"{prefix} {name}")


def test_cli_english_help_all_subcommands_zero_cjk(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "en")
    root_parser = cli.build_parser(lang="en")
    checked = []
    for name, parser in _iter_parsers(root_parser):
        help_text = parser.format_help()
        assert not _has_cjk(help_text), f"CJK found in '{name} --help':\n{help_text}"
        checked.append(name)
    assert "nmr view" in checked
    assert "nmr check" in checked
    assert "nmr convert" in checked
    assert "nmr desktop install" in checked
    assert "nmr skill install" in checked
    assert "nmr temp delete" in checked


def test_cli_lang_flag_overrides_zh_environment(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "zh")
    buf = io.StringIO()
    with pytest.raises(SystemExit) as exc_info, redirect_stdout(buf):
        cli.main(["--lang", "en", "--help"])
    assert exc_info.value.code == 0
    out = buf.getvalue()
    assert "Local note manager with CLI daemon and WebUI" in out
    assert not _has_cjk(out)


def test_cli_chinese_help_default(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "zh")
    help_text = cli.build_parser(lang="zh").format_help()
    assert "本地笔记管理工具" in help_text
    assert "可用命令" in help_text


def test_checker_english_diagnostics_zero_cjk(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "en")
    # Unclosed display math + mismatched LaTeX env
    issues = checker.check_text(
        "# Title\n\n$$\nx + 1\n\n\\begin{align}\ny\n\\end{equation}\n",
        input_format="md",
        scope="math",
    )
    assert issues
    for issue in issues:
        assert not _has_cjk(issue.message), issue.message
    assert any("Unclosed LaTeX" in it.message or "Mismatched LaTeX" in it.message for it in issues)

    # Bad scope / format errors
    bad_scope = checker.check_text("Title\n=====\n", input_format="rst", scope="math")
    assert bad_scope and not _has_cjk(bad_scope[0].message)
    assert "RST input only supports scope=all" in bad_scope[0].message


def test_config_store_english_validation_zero_cjk(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "en")
    with pytest.raises(config_store.ConfigValidationError) as syn_err:
        config_store.parse_config_text("{bad")
    assert "JSON syntax error" in str(syn_err.value)
    assert not _has_cjk(str(syn_err.value))

    errors, warnings = config_store.validate_config_data(
        {
            "directories": [123],
            "port": 19833,
            "web_port": 19833,
            "transport": "invalid",
            "language": "fr",
            "max_windows": -1,
            "alias": {
                "status": "view",
                "bad name": "status",
                "loop1": "loop2",
                "loop2": "loop1",
                "unk": "nonexistent_cmd",
            },
        }
    )
    assert len(errors) >= 6
    for msg in errors + warnings:
        assert not _has_cjk(msg), msg
    assert config_store.key_label("language", lang="en") == "UI language"


def test_table_editor_english_messages_zero_cjk(monkeypatch):
    monkeypatch.setenv("NMR_LANG", "en")
    with pytest.raises(table_editor.TableError) as exc_info:
        table_editor.parse_table_document("# Heading only\n\nPlain text.\n", 2, ".md")
    assert "Cursor is not inside a Markdown pipe table" in str(exc_info.value)
    assert not _has_cjk(str(exc_info.value))

    doc = table_editor.parse_table_document("| a | b |\n| 1 | 2 |\n", 1, ".md")
    assert doc["issues"]
    for issue in doc["issues"]:
        assert not _has_cjk(issue["message"]), issue["message"]


def test_convert_note_english_report_and_preserves_chinese_body(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NMR_LANG", "en")
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "target.rst").write_text("目标笔记\n========\n\n中文正文第一行\n中文正文第二行\n", encoding="utf-8")
    note = proj / "source.rst"
    note.write_text(
        ".. _top:\n\n"
        "测试标题\n"
        "========\n\n"
        ":作者: 张三\n\n"
        "这是一段中文正文，引用了 :doc:`target`。\n"
        "换行软合并测试。\n",
        encoding="utf-8",
    )
    full_build(proj)
    out_zip = tmp_path / "out.md.zip"
    opts = convert_note.ConvertOptions(to="md", links="foot", output=out_zip, project_root=proj)
    result = convert_note.convert_note(proj, note, "md", options=opts)
    report = result.report_text()
    assert "Removed internal constructs:" in report
    assert "Rewritten links:" in report
    # Only the user's own note title/filename in quotes may be CJK; strip quoted note names and verify zero CJK chrome
    chrome_only = re.sub(r'"[^"]*"', '""', report)
    assert not _has_cjk(chrome_only), chrome_only

    import zipfile
    with zipfile.ZipFile(out_zip) as zf:
        converted_body = zf.read("source.md").decode("utf-8")
    # User's Chinese note content and CJK soft-newline merging remain intact!
    assert "这是一段中文正文" in converted_body
    assert "。换行软合并测试。" in converted_body
    # Endnote disclaimer itself is in English
    assert "author's private notes and are not included" in converted_body


def test_rebuild_encoding_skill_desktop_english(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NMR_LANG", "en")
    proj = tmp_path / "notes"
    proj.mkdir()
    (proj / "a.md").write_text("# Hello\n\n中文内容不受影响。\n", encoding="utf-8")
    progress_lines: list[str] = []
    res = rebuild.tiered_build(proj, progress=progress_lines.append, force_full=True)
    assert "Full rebuild" in res["summary"]
    assert not _has_cjk(res["summary"])
    for ln in progress_lines:
        assert not _has_cjk(ln), ln

    # Subsequent tiered build should report up-to-date in English
    plan = rebuild.plan_rebuild(proj)
    assert "All changes are already built" in plan.summary()
    assert not _has_cjk(plan.summary())

    # Encoding decode error in English
    bad_file = tmp_path / "bad.md"
    bad_file.write_bytes(b"\xff\xfe\x00\x00invalid")
    dec_err = encoding.SourceDecodeError(bad_file, b"\xff\xfe")
    assert "Unrecognized file encoding" in str(dec_err)
    assert not _has_cjk(str(dec_err))

    # Skill hints & errors in English
    hints = skill_install.agent_hints("en")
    assert hints
    for line in hints:
        assert not _has_cjk(line), line

    # Desktop status on non-Windows message in English
    if desktop.os.name != "nt":
        out_buf = io.StringIO()
        with redirect_stdout(out_buf):
            rc = desktop.run(argparse.Namespace(desktop_action="status", json=False))
        assert rc == 0
        assert "Windows" in out_buf.getvalue()
        assert not _has_cjk(out_buf.getvalue())


def test_daemon_english_responses_zero_cjk(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("NMR_LANG", "en")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr("notemanager.daemon.HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr("notemanager.daemon.CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr("notemanager.daemon.CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")

    d = NoteManagerDaemon()
    d._startup_complete_event.set()

    for cmd in (
        {"cmd": "main"},
        {"cmd": "main", "client": "missing-win"},
        {"cmd": "default"},
        {"cmd": "default", "project": "missing"},
        {"cmd": "search"},
        {"cmd": "view"},
        {"cmd": "quickfix", "op": "register", "text": ""},
        {"cmd": "quickfix", "op": "drop", "id": "missing"},
        {"cmd": "temp", "op": "delete"},
        {"cmd": "unknown_xyz"},
    ):
        resp = d.handle_command(cmd)
        text = json.dumps(resp, ensure_ascii=False)
        assert not _has_cjk(text), f"CJK in daemon response for {cmd}: {text}"

    # Config save validation error in English
    bad_save = d.save_config_text('{"language": "de"}')
    assert not bad_save["ok"]
    assert 'language must be "auto", "zh", or "en"' in bad_save["error"]
    assert not _has_cjk(bad_save["error"])
