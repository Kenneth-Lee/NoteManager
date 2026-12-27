"""仿 Git 风格的 CLI 命令别名（config.json aliases + /config 页面）。"""

from __future__ import annotations

import json
import sys

import pytest

import notemanager.cli as cli
import notemanager.daemon as daemon_mod
from notemanager import config_store
from notemanager.daemon import NoteManagerDaemon


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", home)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", home / "config.json.bak")
    monkeypatch.setattr(daemon_mod, "DAEMON_FILE", home / "daemon.json")
    return home


def _write_config(data: dict) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    daemon_mod.CONFIG_FILE.write_text(text, encoding="utf-8")
    return text


def test_builtin_commands_constant_matches_cli_parser():
    """防止 cli.build_parser() 新增子命令后忘记同步 config_store.BUILTIN_COMMANDS。"""
    parser = cli.build_parser()
    sub = next(
        a for a in parser._actions
        if hasattr(a, "choices") and isinstance(a.choices, dict)
    )
    assert set(sub.choices) == set(config_store.BUILTIN_COMMANDS)
    assert set(cli.COMMAND_ALIASES) == set(config_store.LEGACY_COMMAND_ALIASES)
    assert config_store.RESERVED_COMMANDS == (
        set(sub.choices) | set(cli.COMMAND_ALIASES)
    )


def test_cli_expands_alias_prefix_for_view_new_window(config_home, monkeypatch):
    """核心场景：alias.tv = 'view --new tmp'（以及兼容 aliases.tmpv）立即生效。"""
    _write_config({"alias": {"tv": "view --new tmp"}, "aliases": {"tmpv": "view --new tmp"}})
    captured = {}
    monkeypatch.setattr(cli, "cmd_view", lambda args: captured.update(args=args))
    cli.main(["tv", "README.md"])
    args = captured["args"]
    assert args.command == "view"
    assert args.new == "tmp"
    assert args.file == "README.md"
    assert args.temp is False

    cli.main(["tmpv", "mynote.md"])
    assert captured["args"].file == "mynote.md"
    assert captured["args"].new == "tmp"


def test_cli_expands_quoted_args_array_format_and_chained_aliases(config_home, monkeypatch):
    """支持引号分词、数组形式以及别名链展开（tmpvt -> tmpv --temp -> view --new tmp --temp）。"""
    _write_config({
        "aliases": {
            "tmpv": ["view", "--new", "tmp"],
            "tmpvt": "tmpv --temp",
            "ns": 'search --project "My Notes" --new tmp',
            "win": "main work-01",
        }
    })
    seen_view = {}
    seen_search = {}
    seen_main = {}
    monkeypatch.setattr(cli, "cmd_view", lambda args: seen_view.update(args=args))
    monkeypatch.setattr(cli, "cmd_search", lambda args: seen_search.update(args=args))
    monkeypatch.setattr(cli, "cmd_main", lambda args: seen_main.update(args=args))

    cli.main(["tmpvt", "doc.rst"])
    assert seen_view["args"].new == "tmp"
    assert seen_view["args"].temp is True
    assert seen_view["args"].file == "doc.rst"

    cli.main(["ns", "keyword"])
    assert seen_search["args"].project == "My Notes"
    assert seen_search["args"].new == "tmp"
    assert seen_search["args"].query == "keyword"

    # 展开到旧命令名 main 后继续映射为 set-default-window
    cli.main(["win"])
    assert seen_main["args"].command == "set-default-window"
    assert seen_main["args"].client == "work-01"


def test_builtin_command_cannot_be_overridden_even_if_hand_edited_in_config(config_home, monkeypatch):
    """即使手工把内置命令写进 config.json 的 aliases，运行时也始终优先执行内置命令。"""
    _write_config({"aliases": {"view": "view --new hijacked", "main": "status"}})
    captured = {}
    monkeypatch.setattr(cli, "cmd_view", lambda args: captured.update(view=args))
    monkeypatch.setattr(cli, "cmd_main", lambda args: captured.update(main=args))

    cli.main(["view", "a.md"])
    assert captured["view"].new is None
    assert captured["view"].file == "a.md"

    cli.main(["main", "w1"])
    assert captured["main"].client == "w1"


def test_cli_reports_cycle_or_shell_alias_cleanly_when_hand_edited(config_home, capsys):
    """手改 config.json 造出循环或 !shell 别名时：无关命令不受影响，触发坏别名时明确报错退出。"""
    _write_config({
        "aliases": {
            "a": "b --temp",
            "b": "a",
            "sh": "!ls -la",
            "ok": "view --new tmp",
        }
    })
    with pytest.raises(SystemExit) as exc1:
        cli.main(["a", "note.md"])
    assert exc1.value.code == 2
    assert "循环引用" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc2:
        cli.main(["sh"])
    assert exc2.value.code == 2
    assert "外部 shell" in capsys.readouterr().err


def test_cli_help_lists_configured_aliases(config_home, capsys):
    _write_config({
        "aliases": {
            "tmpv": "view --new tmp",
            "tmps": "search --new tmp",
        }
    })
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "自定义命令别名" in out
    assert "tmpv" in out and "view --new tmp" in out
    assert "tmps" in out and "search --new tmp" in out


def test_validate_aliases_rejects_builtins_shell_cycles_and_unknown_targets():
    errors, _ = config_store.validate_config_data({
        "aliases": {
            "view": "view --new tmp",
            "main": "set-default-window tmp",
            "-bad": "status",
            "bad space": "status",
            "sh": "!echo hi",
            "prefixed": "nmr view --new tmp",
            "piped": "status | cat",
            "typo": "veiw --new tmp",
            "c1": "c2",
            "c2": "c1",
            "good": "view --new tmp",
            "chained": "good --temp",
        }
    })
    joined = "\n".join(errors)
    assert "'view' 不能覆盖内置命令" in joined
    assert "'main' 不能覆盖内置命令" in joined
    assert "'-bad' 名称无效" in joined
    assert "'bad space' 名称无效" in joined
    assert "'sh' 不支持 ! 外部 shell" in joined
    assert "'prefixed' 定义无需写开头的 nmr" in joined
    assert "'piped' 不支持管道或重定向" in joined
    assert "'typo' 指向未知的 nmr 子命令 'veiw'" in joined
    assert "'c1' 存在循环引用" in joined
    assert "'good'" not in joined
    assert "'chained'" not in joined


def test_save_and_reload_aliases_are_live_without_restart(config_home):
    """alias（及兼容 aliases）属于 LIVE_KEYS：配置页保存或 reload 立即套用到内存，不提示重启；清空时同步移除。"""
    _write_config({"directories": [], "port": 19832, "web_port": 19833})
    daemon = NoteManagerDaemon(port=19832, web_port=19833)

    res = daemon.save_config_text(json.dumps({
        "directories": [],
        "port": 19832,
        "web_port": 19833,
        "alias": {"tv": "view --new tmp"},
    }))
    assert res["ok"] is True, res
    assert res["restart_required"] is False
    assert "alias" in res["applied"]
    assert daemon.current_config("alias") == {"tv": "view --new tmp"}

    # 保存非法别名被拦截，不污染磁盘与内存
    bad = daemon.save_config_text(json.dumps({
        "directories": [],
        "port": 19832,
        "web_port": 19833,
        "alias": {"view": "status"},
    }))
    assert bad["ok"] is False
    assert "不能覆盖内置命令" in bad["error"]
    assert daemon.current_config("alias") == {"tv": "view --new tmp"}

    # 清空 alias 字段后，内存里的旧别名也随之清除
    cleared = daemon.save_config_text(json.dumps({
        "directories": [],
        "port": 19832,
        "web_port": 19833,
    }))
    assert cleared["ok"] is True
    assert "alias" in cleared["applied"]
    assert not daemon.current_config("alias")


def test_real_cli_subprocess_expands_alias_and_config_editor_js_parses(tmp_path):
    """与页面 :nmr 相同的真实子进程入口（python -m notemanager.cli <别名> …）端到端展开验证，
    并校验 /config 页面内联脚本无 JS 语法错误。"""
    import os
    import re
    import shutil
    import subprocess
    from notemanager.config_editor_page import render

    nm_dir = tmp_path / ".NoteManager"
    nm_dir.mkdir()
    (nm_dir / "config.json").write_text(
        json.dumps({"alias": {"tv": "view --new tmp"}}),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["HOME"] = str(tmp_path)
    env["USERPROFILE"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, "-m", "notemanager.cli", "tv", "--help"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode == 0, proc.stderr
    assert "usage: notemanager view" in proc.stdout

    html = render()
    assert 'id="save-bar"' in html and "kv-empty" in html
    if shutil.which("node"):
        scripts = re.findall(r"<script>(.*?)</script>", html, flags=re.S)
        assert scripts
        chk = subprocess.run(
            ["node", "--check"], input=scripts[0], text=True, capture_output=True
        )
        assert chk.returncode == 0, chk.stderr

