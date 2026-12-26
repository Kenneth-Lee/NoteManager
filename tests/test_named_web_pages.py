import sys

import pytest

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


@pytest.fixture
def daemon(tmp_path, monkeypatch):
    """真 daemon（HOME 指到临时目录）：--new ID 的判定现在还要数窗口、看上限，Dummy 造不全。"""
    import notemanager.daemon as DM
    from notemanager.web import broadcaster

    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    for client in list(broadcaster.list_clients()):
        broadcaster.remove_client(client.wfile)
    d = NoteManagerDaemon()
    d._web_state_path = tmp_path / "web_state.json"
    d._main_id = None
    d._main_disconnected_since = None
    d._web_sleeping = {}
    d._web_pending = {}
    d._web_opening = {}
    yield d
    for client in list(broadcaster.list_clients()):
        broadcaster.remove_client(client.wfile)


def test_named_page_url_uses_requested_id(daemon):
    result = daemon._new_page_with_optional_id(
        {"new_id": "notes"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["new_client_id"] == "notes"
    assert "nm_client_id=notes" in result["new_url"]
    # 发出地址到页面登记之间先记进开页中表，连敲 --new 时不至于每次都数成“还没有新窗口”
    assert "notes" in daemon._web_opening


def test_invalid_named_page_is_rejected(daemon):
    result = daemon._new_page_with_optional_id(
        {"new_id": "bad name"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["ok"] is False


def test_existing_named_page_is_reused(daemon, monkeypatch):
    import notemanager.daemon as daemon_mod

    monkeypatch.setattr(daemon_mod.broadcaster, "get_client", lambda cid: object())
    monkeypatch.setattr(daemon_mod.broadcaster, "send_to", lambda cid, event, payload: True)
    result = daemon._new_page_with_optional_id(
        {"new_id": "notes"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["delivered"] is True
    assert "new_client_id" not in result


def test_sleeping_named_page_is_queued_instead_of_duplicated(daemon, monkeypatch):
    """后台标签页不持有 SSE，连接表里看不到它；但页面转入后台前已登记，所以 --new ID 不能
    再开一个同 id 的窗口，事件排队等它回前台（回归：两个标签页都叫 tmp）。"""
    import notemanager.daemon as daemon_mod

    daemon.sleep_web_client("tmp", "/temp/ae8560430a01d5a3.html")
    opened = []
    monkeypatch.setattr(daemon_mod.broadcaster, "send_to", lambda cid, event, payload: opened.append(cid))
    result = daemon._new_page_with_optional_id(
        {"new_id": "tmp"}, "/temp/b.html", "cli_view", {"url": "/temp/b.html"}
    )
    assert result["queued"] is True and result["delivered"] is False
    assert "new_client_id" not in result          # 没有另开一个叫 tmp 的窗口
    assert result["target_client"] == "tmp"
    assert opened == []                           # 也没有往已断开的连接里写
    (kind, data), = daemon._web_pending["tmp"]
    assert kind == "cli_view" and data["url"] == "/temp/b.html"
