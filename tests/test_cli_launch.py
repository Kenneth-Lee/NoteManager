from types import SimpleNamespace

from notemanager import cli


def _no_op(*args, **kwargs):
    return None


def test_launch_does_not_repeat_web_ui_when_starting_daemon(monkeypatch, capsys):
    monkeypatch.setattr(cli, "is_daemon_running", lambda: False)
    monkeypatch.setattr(cli, "get_daemon_web_port", lambda: 19833)
    monkeypatch.setattr(cli.webbrowser, "open", _no_op)

    def fake_ensure():
        print("Daemon 已启动 (PID: 123)")
        print("Web UI: http://localhost:19833")
        return True

    monkeypatch.setattr(cli, "_ensure_daemon", fake_ensure)
    cli.cmd_launch(SimpleNamespace())

    out = capsys.readouterr().out
    assert out.count("Web UI:") == 1


def test_launch_prints_web_ui_when_attaching_to_running_daemon(monkeypatch, capsys):
    monkeypatch.setattr(cli, "is_daemon_running", lambda: 123)
    monkeypatch.setattr(cli, "get_daemon_web_port", lambda: 19833)
    monkeypatch.setattr(cli, "_ensure_daemon", lambda: True)
    monkeypatch.setattr(cli.webbrowser, "open", _no_op)

    cli.cmd_launch(SimpleNamespace())

    out = capsys.readouterr().out
    assert out.count("Web UI:") == 1
