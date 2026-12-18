"""Web page registry, main-page election, and targeted view/search routing."""

import http.client
import json
import threading
import time

import pytest

from notemanager.builder import _DEFAULT_JS
from notemanager.daemon import NoteManagerDaemon
from notemanager.web import broadcaster, start_web_server
from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS


class FakeWFile:
    def __init__(self) -> None:
        self.data = b""

    def write(self, data: bytes) -> None:
        self.data += data

    def flush(self) -> None:
        pass

    def text(self) -> str:
        return self.data.decode("utf-8", "replace")


@pytest.fixture
def daemon(tmp_path):
    # Start from a clean global registry; tests must not leak fake clients.
    for client in list(broadcaster.list_clients()):
        broadcaster.remove_client(client.wfile)

    d = NoteManagerDaemon()
    d._web_state_path = tmp_path / "web_state.json"
    d._main_id = None
    d._main_disconnected_since = None
    yield d

    for client in list(broadcaster.list_clients()):
        broadcaster.remove_client(client.wfile)


def _project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    note = root / "note.md"
    note.write_text("# Demo\n", encoding="utf-8")
    return root, note


def test_first_page_is_main_and_later_pages_are_secondary(daemon):
    w1, w2 = FakeWFile(), FakeWFile()
    info1 = daemon.register_web_client(w1, "nm-aaaa1111", "/")
    info2 = daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")

    assert info1["is_main"] is True
    assert info2["is_main"] is False
    assert daemon.get_status()["data"]["main_client"] == "nm-aaaa1111"


def test_view_defaults_to_main_only(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    w1, w2 = FakeWFile(), FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")
    daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")

    resp = daemon.handle_view({"cmd": "view", "file": str(note)})

    assert resp["delivered"] is True
    assert resp["target_client"] == "nm-aaaa1111"
    assert "cli_view" in w1.text()
    assert "cli_view" not in w2.text()


def test_view_can_target_a_specific_page_by_prefix(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    w1, w2 = FakeWFile(), FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")
    daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")

    resp = daemon.handle_view({"cmd": "view", "file": str(note), "target": "nm-bbbb"})

    assert resp["delivered"] is True
    assert resp["target_client"] == "nm-bbbb2222"
    assert "cli_view" not in w1.text()
    assert "cli_view" in w2.text()


def test_view_new_returns_bootstrap_url_without_touching_pages(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    w1 = FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")

    resp = daemon.handle_view({"cmd": "view", "file": str(note), "new": True})

    assert resp["ok"] is True
    assert resp["new_client_id"].startswith("nm-")
    assert "nm_client_id=" in resp["new_url"]
    assert "cli_view" not in w1.text()
    assert resp["new_url"].startswith("/p/0/note.html")


def test_main_role_survives_reload_but_hands_off_after_grace(daemon):
    w1, w2 = FakeWFile(), FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")
    daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")
    broadcaster.touch("nm-bbbb2222")

    daemon.unregister_web_client(w1)
    status = daemon.get_status()["data"]
    # Navigation/reload window: the old main is still favoured and not connected.
    assert status["main_client"] == "nm-aaaa1111"
    assert status["main_connected"] is False

    daemon._main_disconnected_since = time.time() - 10
    status = daemon.get_status()["data"]
    assert status["main_client"] == "nm-bbbb2222"
    assert status["main_connected"] is True


def test_main_role_is_kept_when_same_id_reconnects(daemon):
    w1, w2 = FakeWFile(), FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")
    daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")

    daemon.unregister_web_client(w1)
    info = daemon.register_web_client(FakeWFile(), "nm-aaaa1111", "/p/0/index.html")

    assert info["is_main"] is True
    assert daemon.get_status()["data"]["main_client"] == "nm-aaaa1111"


def test_handle_main_changes_default_target(daemon):
    w1, w2 = FakeWFile(), FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")
    daemon.register_web_client(w2, "nm-bbbb2222", "/p/0/index.html")

    resp = daemon.handle_main({"cmd": "main", "client": "nm-bbbb"})

    assert resp["ok"] is True
    assert resp["main_client"] == "nm-bbbb2222"
    assert daemon.get_status()["data"]["main_client"] == "nm-bbbb2222"


def test_unknown_target_returns_connected_clients(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    w1 = FakeWFile()
    daemon.register_web_client(w1, "nm-aaaa1111", "/")

    resp = daemon.handle_view({"cmd": "view", "file": str(note), "target": "nm-dead"})

    assert resp["ok"] is False
    assert "找不到" in resp["error"]
    assert resp["clients"][0]["id"] == "nm-aaaa1111"


def test_search_new_builds_project_search_url(daemon, tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    daemon._observers = {str(root): None}
    monkeypatch.setattr(
        "notemanager.daemon._first_search_hit_open_url",
        lambda idx, project_dir, query: None,
    )

    resp = daemon.handle_search({"cmd": "search", "query": "hello world", "project": 0, "new": True})

    assert resp["ok"] is True
    assert resp["new_url"].startswith("/p/0/?q=hello%20world")
    assert "nm_client_id=" in resp["new_url"]


def test_append_query_param_keeps_fragment():
    assert NoteManagerDaemon._append_query_param(
        "/p/0/doc.html#anchor", "nm_client_id", "nm-abc"
    ) == "/p/0/doc.html?nm_client_id=nm-abc#anchor"


def test_default_js_has_client_identity_and_target_hooks():
    assert "NM_CLIENT_ID" in _DEFAULT_JS
    assert "/api/client_active" in _DEFAULT_JS
    assert "window.NM_EVENT_SOURCE" in _DEFAULT_JS
    assert "client_id=' + encodeURIComponent" in _DEFAULT_JS or "client_id=" in _DEFAULT_JS
    # 非本工程页面收到 cli_search 时要跳到目标工程，而不是在 /temp 下加载索引。
    assert "curProject !== data.project" in _DEFAULT_JS
    assert "new EventSource('/api/events')" not in _DEFAULT_JS


def test_shared_client_bootstrap_uses_window_name_and_activity_ping():
    assert "window.name" in CLIENT_BOOTSTRAP_JS
    assert "nm_client_id" in CLIENT_BOOTSTRAP_JS
    assert "/api/events?client_id=" in CLIENT_BOOTSTRAP_JS
    assert "/api/client_active" in CLIENT_BOOTSTRAP_JS


def test_sse_registers_client_and_sends_init(daemon):
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    conn = None
    resp = None
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request(
            "GET",
            "/api/events?client_id=nm-sse0001&path=/p/0/index.html",
        )
        resp = conn.getresponse()
        init = None
        while True:
            line = resp.fp.readline()
            if not line:
                break
            if line.startswith(b"data: "):
                init = json.loads(line[6:])
                break
        assert init is not None
        assert init["client_id"] == "nm-sse0001"
        assert init["is_main"] is True
        assert init["clients"][0]["path"] == "/p/0/index.html"
        assert init["clients"][0]["project"] == 0
        assert init["client_count"] == 1
    finally:
        if resp is not None:
            resp.close()
        if conn is not None:
            conn.close()
        server.shutdown()
        server.server_close()


def test_stale_project_pages_carry_rebuild_banner(daemon, tmp_path):
    """启动时检测到过期的工程：/p/N/ HTML 页面注入 rebuild 提醒横幅；
    重建成功后 stale 标记清除，横幅不再注入。"""
    from notemanager.builder import full_build

    root, _ = _project(tmp_path)
    full_build(root)
    daemon._observers = {str(root): None}
    daemon._stale_dirs = {str(root): "启动时检测到源文件或渲染资源变化"}

    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/p/0/index.html")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", "replace")
        assert resp.status == 200
        assert "nm-stale-banner" in body
        assert "/api/rebuild" in body
        # 注入点在 <body> 打开标签之后
        assert body.index("<body") < body.index("nm-stale-banner")
        # 静态资源不受影响
        conn.request("GET", "/p/0/index.html")
        resp2 = conn.getresponse()
        resp2.read()
        assert resp2.status == 200

        # 重建后（模拟 daemon 清除 stale 标记）不再注入
        daemon._stale_dirs.clear()
        conn.request("GET", "/p/0/index.html")
        resp3 = conn.getresponse()
        body3 = resp3.read().decode("utf-8", "replace")
        assert resp3.status == 200
        assert "nm-stale-banner" not in body3
        conn.close()
    finally:
        server.shutdown()
        server.server_close()


def test_appearance_bg_upload_route_answers_without_hang(daemon, tmp_path, monkeypatch):
    """回归：上传背景图是原始字节 POST，处理完必须直接回应；曾经落回 JSON 分支再读一次请求体，
    在空流上按 Content-Length 阻塞——客户端等响应、服务端等数据，界面停在“正在上传…”。"""
    import notemanager.daemon as DM
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", "/api/appearance_bg", body=png, headers={"Content-Type": "image/png"})
        resp = conn.getresponse()          # 5 秒内拿不到就是又死等了
        data = json.loads(resp.read())
        assert resp.status == 200 and data["ok"], data
        assert (tmp_path / ".NoteManager" / "appearance-bg.png").read_bytes() == png
        conn.request("GET", "/api/appearance_bg_info")
        info = json.loads(conn.getresponse().read())
        assert info["exists"] and info["url"].startswith("/api/appearance_bg?v=")
        conn.request("POST", "/api/appearance_bg_delete", body=b"{}",
                     headers={"Content-Type": "application/json"})
        assert json.loads(conn.getresponse().read())["ok"]
        conn.request("GET", "/api/appearance_bg_info")
        assert json.loads(conn.getresponse().read())["exists"] is False
    finally:
        conn.close()


def test_favicon_route_serves_packaged_icon(daemon):
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/favicon.ico")
        r = conn.getresponse()
        body = r.read()
        assert r.status == 200
        assert r.getheader("Content-Type") == "image/x-icon"
        assert body[:4] == b"\x00\x00\x01\x00"
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def test_async_rebuild_clears_stale_before_build_complete(daemon, tmp_path, monkeypatch):
    """CLI rebuild 的 build_complete 触发页面重载时，stale 必须已经清掉，
    否则重载后的页面仍会注入一张“需要重建”的横幅。"""
    import notemanager.rebuild as rebuild

    root = tmp_path / "project"
    root.mkdir()
    daemon._observers = {str(root): None}
    daemon._stale_dirs = {str(root): "启动时检测到源文件或渲染资源变化"}
    seen = {}

    def fake_build(path, progress=None, force_full=False):
        return {"summary": "fake"}

    def fake_notify(event_type, extra=None):
        seen["event"] = event_type
        with daemon._stale_dirs_lock:
            seen["stale_at_notify"] = dict(daemon._stale_dirs)

    monkeypatch.setattr(rebuild, "tiered_build", fake_build)
    monkeypatch.setattr(daemon, "_notify_change", fake_notify)
    job = {
        "lines": [],
        "lock": threading.Lock(),
        "done": threading.Event(),
        "success": None,
        "error": None,
    }
    daemon._rebuild_jobs[1] = job
    daemon._rebuild_active_job_id = 1
    daemon._rebuild_worker(1, {})
    assert seen["event"] == "build_complete"
    assert seen["stale_at_notify"] == {}
    assert job["success"] is True
    assert job["done"].is_set()
