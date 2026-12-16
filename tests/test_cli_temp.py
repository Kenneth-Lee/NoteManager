"""CLI `nmr temp` 与临时页面记录清理。"""
from types import SimpleNamespace

from notemanager import cli


def _stub_daemon(monkeypatch, response):
    calls = []

    def send(payload, **kwargs):
        calls.append(payload)
        return response

    monkeypatch.setattr(cli, "_ensure_daemon", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: "test-socket")
    monkeypatch.setattr(cli, "send_command", send)
    return calls


def test_cmd_temp_list_prints_records(monkeypatch, capsys):
    calls = _stub_daemon(monkeypatch, {"ok": True, "items": [
        {"key": "deadbeefdeadbeef", "title": "报告", "source_path": "/tmp/report.md",
         "source_exists": False, "open": True},
    ]})
    cli.cmd_temp(SimpleNamespace(temp_op="list"))
    out = capsys.readouterr().out
    assert calls == [{"cmd": "temp", "op": "list"}]
    assert "deadbeefdeadbeef" in out and "报告" in out
    assert "源文件不存在" in out and "正在打开" in out


def test_cmd_temp_delete_sends_pattern_and_reports_skipped(monkeypatch, capsys):
    calls = _stub_daemon(monkeypatch, {
        "ok": True, "deleted": ["deadbeefdeadbeef"], "skipped_open": ["cafebabecafebabe"],
    })
    cli.cmd_temp(SimpleNamespace(temp_op="delete", pattern="notes*"))
    out = capsys.readouterr().out
    assert calls == [{"cmd": "temp", "op": "delete", "pattern": "notes*"}]
    assert "已删除 1 条" in out and "跳过 1 条" in out


def test_cmd_temp_clean_and_clear_ops(monkeypatch, capsys):
    calls = _stub_daemon(monkeypatch, {"ok": True, "deleted": [], "skipped_open": []})
    cli.cmd_temp(SimpleNamespace(temp_op="clean"))
    cli.cmd_temp(SimpleNamespace(temp_op="clear"))
    assert calls == [
        {"cmd": "temp", "op": "clean"},
        {"cmd": "temp", "op": "clear"},
    ]
    assert capsys.readouterr().out.count("已删除 0 条") == 2


def test_temp_cli_parser_has_subcommands():
    parser = cli.build_parser()
    args = parser.parse_args(["temp", "delete", "notes*"])
    assert args.command == "temp" and args.temp_op == "delete"
    assert args.pattern == "notes*"
