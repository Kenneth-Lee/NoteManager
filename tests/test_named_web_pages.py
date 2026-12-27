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
    d._web_grace = {}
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
    from types import SimpleNamespace

    monkeypatch.setattr(
        daemon_mod.broadcaster,
        "get_client",
        lambda cid: SimpleNamespace(supports_ack=False) if cid == "notes" else None,
    )
    monkeypatch.setattr(daemon_mod.broadcaster, "send_to", lambda cid, event, payload: True)
    result = daemon._new_page_with_optional_id(
        {"new_id": "notes"}, "/p/0/a.html", "cli_view", {}
    )
    assert result["delivered"] is True
    assert "new_client_id" not in result


def test_grace_named_page_waits_for_reconnect_and_delivers(daemon):
    """同标签页换页的百毫秒宽限期内执行 --new tmp，等待新页面重连后直接投递，不另开第二个 tmp。"""
    import threading
    import time

    class _Buf:
        def __init__(self):
            self.data = b""
        def write(self, b):
            self.data += b
        def flush(self):
            pass

    w1 = _Buf()
    daemon.register_web_client(w1, "tmp", "/temp/a.html")
    daemon.unregister_web_client(w1)
    assert "tmp" in daemon._web_grace

    w2 = _Buf()
    def reconnect_soon():
        time.sleep(0.06)
        daemon.register_web_client(w2, "tmp", "/temp/a.html")

    t = threading.Thread(target=reconnect_soon, daemon=True)
    t.start()
    result = daemon._new_page_with_optional_id(
        {"new_id": "tmp"}, "/temp/b.html", "cli_view", {"url": "/temp/b.html"}
    )
    t.join(timeout=1)
    assert result["delivered"] is True
    assert "new_client_id" not in result
    assert result["target_client"] == "tmp"
    assert b"/temp/b.html" in w2.data
