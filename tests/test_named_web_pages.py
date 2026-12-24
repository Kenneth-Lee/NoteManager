import sys

import notemanager.cli as cli
from notemanager.daemon import NoteManagerDaemon


def test_custom_page_id_is_valid():
    assert NoteManagerDaemon._valid_web_client_id("notes")
    assert NoteManagerDaemon._valid_web_client_id("work-01")
    assert NoteManagerDaemon._valid_web_client_id("nm-abcd")
    assert not NoteManagerDaemon._valid_web_client_id("bad name")
    assert not NoteManagerDaemon._valid_web_client_id("")


def test_view_accepts_optional_new_id(monkeypatch):
    captured = {}
    monkeypatch.setattr(cli, "cmd_view", lambda args: captured.update(args=args))
    monkeypatch.setattr(sys, "argv", ["nmr", "view", "a.rst", "--new", "notes"])
    cli.main()
    assert captured["args"].new == "notes"


def test_view_accepts_bare_new(monkeypatch):
    captured = {}
    monkeypatch.setattr(cli, "cmd_view", lambda args: captured.update(args=args))
    monkeypatch.setattr(sys, "argv", ["nmr", "view", "a.rst", "--new"])
    cli.main()
    assert captured["args"].new == ""


def test_search_accepts_optional_new_id(monkeypatch):
    captured = {}
    monkeypatch.setattr(cli, "cmd_search", lambda args: captured.update(args=args))
    monkeypatch.setattr(sys, "argv", ["nmr", "search", "term", "--new", "notes"])
    cli.main()
    assert captured["args"].new == "notes"


def test_named_page_url_uses_requested_id():
    import threading

    class Dummy:
        _web_lock = threading.RLock()
        _web_sleeping = {}          # 后台页面登记（daemon 转入后台的信标）
        _web_sleeping_locked = NoteManagerDaemon._web_sleeping_locked
        web_port = 19833
        _valid_web_client_id = staticmethod(NoteManagerDaemon._valid_web_client_id)
        _append_query_param = staticmethod(NoteManagerDaemon._append_query_param)

    result = NoteManagerDaemon._new_page_with_optional_id(
        Dummy(), {"new_id": "notes"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["new_client_id"] == "notes"
    assert "nm_client_id=notes" in result["new_url"]


def test_invalid_named_page_is_rejected():
    import threading

    class Dummy:
        _web_lock = threading.RLock()
        _web_sleeping = {}          # 后台页面登记（daemon 转入后台的信标）
        _web_sleeping_locked = NoteManagerDaemon._web_sleeping_locked
        web_port = 19833
        _valid_web_client_id = staticmethod(NoteManagerDaemon._valid_web_client_id)
        _append_query_param = staticmethod(NoteManagerDaemon._append_query_param)

    result = NoteManagerDaemon._new_page_with_optional_id(
        Dummy(), {"new_id": "bad name"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["ok"] is False


def test_existing_named_page_is_reused(monkeypatch):
    import threading
    import notemanager.daemon as daemon

    class Dummy:
        _web_lock = threading.RLock()
        _web_sleeping = {}          # 后台页面登记（daemon 转入后台的信标）
        _web_sleeping_locked = NoteManagerDaemon._web_sleeping_locked
        web_port = 19833
        _valid_web_client_id = staticmethod(NoteManagerDaemon._valid_web_client_id)
        _append_query_param = staticmethod(NoteManagerDaemon._append_query_param)

    monkeypatch.setattr(daemon.broadcaster, "get_client", lambda cid: object())
    monkeypatch.setattr(daemon.broadcaster, "send_to", lambda cid, event, payload: True)
    result = NoteManagerDaemon._new_page_with_optional_id(
        Dummy(), {"new_id": "notes"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["delivered"] is True
    assert "new_client_id" not in result


def test_sleeping_named_page_is_queued_instead_of_duplicated(monkeypatch):
    """后台标签页不持有 SSE，连接表里看不到它；但页面转入后台前已登记，所以 --new ID 不能
    再开一个同 id 的页面，事件排队等它回前台（回归：两个标签页都叫 tmp）。"""
    import threading
    import notemanager.daemon as daemon

    class Dummy:
        _web_lock = threading.RLock()
        _web_sleeping = {"tmp": {"path": "/temp/a.html", "since": 1.0}}
        _main_id = None
        _web_sleeping_locked = NoteManagerDaemon._web_sleeping_locked
        _web_pending = {}
        web_port = 19833
        _valid_web_client_id = staticmethod(NoteManagerDaemon._valid_web_client_id)
        _append_query_param = staticmethod(NoteManagerDaemon._append_query_param)
        _project_from_path = staticmethod(NoteManagerDaemon._project_from_path)
        _web_sleeping_payloads_locked = NoteManagerDaemon._web_sleeping_payloads_locked
        _queue_for_sleeping_page_locked = NoteManagerDaemon._queue_for_sleeping_page_locked

    monkeypatch.setattr(daemon.time, "time", lambda: 2.0)   # 登记未过期
    monkeypatch.setattr(daemon.broadcaster, "get_client", lambda cid: None)
    opened = []
    monkeypatch.setattr(daemon.broadcaster, "send_to", lambda cid, event, payload: opened.append(cid))
    result = NoteManagerDaemon._new_page_with_optional_id(
        Dummy(), {"new_id": "tmp"}, "/temp/b.html", "cli_view", {"url": "/temp/b.html"}
    )
    assert result["queued"] is True and result["delivered"] is False
    assert "new_client_id" not in result          # 没有另开一个叫 tmp 的页面
    assert result["target_client"] == "tmp"
    assert opened == []                           # 也没有往已断开的连接里写
    assert Dummy._web_pending["tmp"] == [("cli_view", {"url": "/temp/b.html"})]
