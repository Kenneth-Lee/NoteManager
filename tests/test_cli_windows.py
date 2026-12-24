"""命令行的窗口相关行为：set-default-window / set-default-project 改名与隐藏别名、
`--new` 达到上限复用窗口时命令行不再开新窗口、status 的窗口段（docs/窗口管理设计.md §2.5）。"""
from types import SimpleNamespace

from notemanager import cli


def _stub_daemon(monkeypatch, responses):
    """responses：按调用顺序返回；不足时重复最后一个。"""
    calls = []
    seq = list(responses)

    def send(payload, **kwargs):
        calls.append(payload)
        return seq.pop(0) if len(seq) > 1 else seq[0]

    monkeypatch.setattr(cli, "_ensure_daemon", lambda *a, **k: True)
    monkeypatch.setattr(cli, "is_daemon_running", lambda: 4242)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: "test-socket")
    monkeypatch.setattr(cli, "send_command", send)
    return calls


def test_set_default_commands_and_hidden_aliases(monkeypatch, capsys):
    calls = _stub_daemon(monkeypatch, [{"ok": True, "message": "ok", "clients": [], "sleeping": []}])
    cli.main(["set-default-window", "nm-1"])
    cli.main(["main", "nm-2"])                      # 旧名
    cli.main(["set-default-window"])               # 省略参数：显示
    cli.main(["main"])
    cli.main(["set-default-project", "notes"])
    cli.main(["default", "notes"])                 # 旧名
    cli.main(["set-default-project"])
    assert calls == [
        {"cmd": "main", "client": "nm-1"},
        {"cmd": "main", "client": "nm-2"},
        {"cmd": "main", "client": ""},
        {"cmd": "main", "client": ""},
        {"cmd": "default", "project": "notes"},
        {"cmd": "default", "project": "notes"},
        {"cmd": "default", "project": ""},
    ]
    # 旧名不出现在 --help 里
    help_text = cli.build_parser().format_help()
    assert "set-default-window" in help_text and "set-default-project" in help_text
    assert "\n    main " not in help_text and "\n    default " not in help_text


def test_cmd_view_new_window_opens_new_url(monkeypatch, capsys):
    _stub_daemon(monkeypatch, [{
        "ok": True, "new_client_id": "nm-abcd1234", "new_url": "/p/0/a.html?nm_client_id=nm-abcd1234",
        "web_port": 19833, "message": "已在新窗口打开",
    }])
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open_new_tab", lambda url: opened.append(url))
    cli.cmd_view(SimpleNamespace(file="a.md", temp=False, target=None, new=""))
    out = capsys.readouterr().out
    assert opened == ["http://localhost:19833/p/0/a.html?nm_client_id=nm-abcd1234"]
    assert "已在新窗口打开" in out and "新窗口 id: nm-abcd1234" in out


def test_cmd_view_reused_window_does_not_open_new_tab(monkeypatch, capsys):
    """达到上限复用了最旧窗口：去向已定，命令行不能再退回“开新页面”。"""
    _stub_daemon(monkeypatch, [{
        "ok": True, "reused": True, "delivered": True, "via": "direct", "old_client": "nm-1",
        "target_client": "nm-2", "url": "/p/0/a.html", "web_port": 19833,
        "message": "已达窗口上限 6，复用最旧窗口 nm-1，新窗口 nm-2",
    }])
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open_new_tab", lambda url: opened.append(url))
    cli.cmd_view(SimpleNamespace(file="a.md", temp=False, target=None, new=""))
    out = capsys.readouterr().out
    assert opened == []
    assert "复用最旧窗口 nm-1" in out


def test_cmd_view_queued_response_does_not_open_new_tab(monkeypatch, capsys):
    """"--new tmp" 而 tmp 在后台：排队，也不是开新页面（回归：曾落到兜底分支另开一个）。"""
    _stub_daemon(monkeypatch, [{
        "ok": True, "queued": True, "delivered": False, "target_client": "tmp", "url": "/p/0/a.html",
        "web_port": 19833, "message": "页面 tmp 在后台，已排队：切回该页面时打开", "clients": [],
    }])
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open_new_tab", lambda url: opened.append(url))
    cli.cmd_view(SimpleNamespace(file="a.md", temp=False, target=None, new="tmp"))
    out = capsys.readouterr().out
    assert opened == []
    assert "已排队" in out


def test_cmd_view_id_to_sleeping_window_prints_queue_notice(monkeypatch, capsys):
    _stub_daemon(monkeypatch, [{
        "ok": True, "queued": True, "delivered": False, "target_client": "tmp", "url": "/p/0/a.html",
        "web_port": 19833, "message": "窗口 tmp 在后台，已排队：切回该窗口时打开", "clients": [],
        "sleeping": [{"id": "tmp", "path": "/p/0/a.html", "project": 0, "last_active": 0, "asleep": True}],
    }])
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open_new_tab", lambda url: opened.append(url))
    cli.cmd_view(SimpleNamespace(file="a.md", temp=False, target="tmp", new=None))
    out = capsys.readouterr().out
    assert opened == []
    assert "已排队" in out


def test_cmd_status_prints_window_limit(monkeypatch, capsys):
    _stub_daemon(monkeypatch, [{
        "ok": True,
        "data": {
            "version": "0.12.2", "pid": 1, "port": 19832, "web_port": 19833, "transport": "unix",
            "socket_path": "x", "directories": ["/tmp/notes"], "directory_count": 1, "details": {},
            "default_project": None, "startup_complete": True,
            "clients": [{"id": "nm-1", "path": "/p/0/a.html", "project": 0, "last_active": 0, "is_main": True}],
            "client_count": 1, "main_client": "nm-1", "main_connected": True,
            "sleeping": [{"id": "tmp", "path": "/temp/ae8560430a01d5a3.html", "project": None, "last_active": 0}],
            "max_windows": 6, "window_count": 6,
        },
    }])
    cli.cmd_status(SimpleNamespace(json=False))
    out = capsys.readouterr().out
    assert "窗口: 1，默认窗口 nm-1，1 个在后台，可计数窗口 6/6" in out
    assert "在线窗口：" in out and "[默认] nm-1" in out
    assert "在后台的窗口" in out and "[后台] tmp" in out
    assert "已达上限 6" in out
