"""Web page registry, main-page election, and targeted view/search routing."""

import base64
import http.client
import json
import os
import socket
import threading
import time

import pytest

from notemanager.builder import _DEFAULT_JS
import notemanager.daemon as daemon_mod
from notemanager.daemon import (
    WEB_OPENING_TTL_SECONDS,
    NoteManagerDaemon,
)
from notemanager.web import (
    WS_OP_CLOSE,
    WS_OP_TEXT,
    broadcaster,
    start_web_server,
    ws_encode_frame,
    ws_read_frame,
)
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
    d._web_grace = {}
    d._web_opening = {}
    d._web_reid = {}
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
    assert "/api/ws" in _DEFAULT_JS
    assert "window.NM_EVENT_SOURCE" in _DEFAULT_JS
    assert "window.NM_ON_EVENT" in _DEFAULT_JS
    assert "client_id=' + encodeURIComponent" in _DEFAULT_JS or "client_id=" in _DEFAULT_JS
    # 非本工程页面收到 cli_search 时要跳到目标工程，而不是在 /temp 下加载索引。
    assert "curProject !== data.project" in _DEFAULT_JS
    assert "new EventSource('/api/events')" not in _DEFAULT_JS


def test_shared_client_bootstrap_uses_window_name_and_ws():
    assert "window.name" in CLIENT_BOOTSTRAP_JS
    assert "nm_client_id" in CLIENT_BOOTSTRAP_JS
    assert "/api/ws" in CLIENT_BOOTSTRAP_JS
    assert "NMPingActive" in CLIENT_BOOTSTRAP_JS
    assert "/api/events" not in CLIENT_BOOTSTRAP_JS
    assert "/api/client_sleep" not in CLIENT_BOOTSTRAP_JS
    assert "/api/client_gone" not in CLIENT_BOOTSTRAP_JS


def _ws_connect_raw(port: int, path: str) -> tuple[socket.socket, object]:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Origin: http://127.0.0.1:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n\r\n"
    ).encode("ascii")
    sock.sendall(req)
    rfile = sock.makefile("rb")
    status_line = rfile.readline().decode("ascii", "replace")
    assert "101" in status_line, status_line
    while True:
        hdr = rfile.readline()
        if not hdr or hdr == b"\r\n":
            break
    return sock, rfile


def test_ws_registers_client_sends_init_and_removes_legacy_routes(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    sock = None
    try:
        # 旧 SSE 与后台信标接口已彻底移除（返回 404）
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/events?client_id=nm-old")
        assert conn.getresponse().status == 404
        conn.close()
        for dead_post in ("/api/client_sleep", "/api/client_gone", "/api/client_active"):
            c2 = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c2.request("POST", dead_post, body=b"{}", headers={"Content-Type": "application/json"})
            assert c2.getresponse().status == 404, dead_post
            c2.close()

        # 真 WebSocket 握手 -> 首帧收到 init -> 支持上行 dirty 与跳转 ack 闭环
        sock, rfile = _ws_connect_raw(
            port, "/api/ws?client_id=nm-ws000001&src=url&tab=tab1&path=/p/0/index.html"
        )
        op, raw = ws_read_frame(rfile)
        assert op == WS_OP_TEXT
        msg = json.loads(raw.decode("utf-8"))
        assert msg["event"] == "init"
        init = msg["data"]
        assert init["client_id"] == "nm-ws000001"
        assert init["is_main"] is True
        assert init["clients"][0]["path"] == "/p/0/index.html"
        assert init["clients"][0]["project"] == 0
        assert "sleeping" not in init

        # 上行 dirty 帧实时同步到 daemon
        dirty_msg = json.dumps({"type": "dirty", "dirty": True}).encode("utf-8")
        sock.sendall(ws_encode_frame(dirty_msg, WS_OP_TEXT, mask_key=b"\x01\x02\x03\x04"))
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if broadcaster.get_client("nm-ws000001").dirty is True:
                break
            time.sleep(0.02)
        assert broadcaster.get_client("nm-ws000001").dirty is True

        # 服务端投递 cli_view -> 客户端线程读取并回发 ack -> handle_view 同步确认成功
        def auto_ack():
            op2, raw2 = ws_read_frame(rfile)
            assert op2 == WS_OP_TEXT
            ev = json.loads(raw2.decode("utf-8"))
            assert ev["event"] == "cli_view"
            rid = ev["data"]["request_id"]
            ack = json.dumps({"type": "ack", "request_id": rid}).encode("utf-8")
            sock.sendall(ws_encode_frame(ack, WS_OP_TEXT, mask_key=b"\x05\x06\x07\x08"))

        t = threading.Thread(target=auto_ack, daemon=True)
        t.start()
        resp = daemon.handle_view({"cmd": "view", "file": str(note), "target": "nm-ws000001"})
        t.join(timeout=2)
        assert resp["ok"] is True and resp["delivered"] is True
    finally:
        if sock is not None:
            try:
                sock.sendall(ws_encode_frame(b"", WS_OP_CLOSE, mask_key=b"mask"))
            except Exception:
                pass
            sock.close()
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


# ---- 常驻连接、握手同名仲裁、换页宽限与 ACK 超时保护 ----------------------------

def test_id_collision_arbitration_by_source_and_tab_token(daemon):
    """握手期集中仲裁同名冲突：同 tab_token 原地替换；异 tab + src=url 令旧窗口 reid 让出；
    异 tab + src=name（复制标签页/恢复页）令新来者换用新随机 id。"""
    w1 = FakeWFile()
    info1 = daemon.register_web_client(
        w1, "tmp", "/p/0/a.html", id_source="url", tab_token="tab-A"
    )
    assert info1["client_id"] == "tmp"

    # 1. 同一标签页（tab-A）换页：原地替换
    w1_next = FakeWFile()
    info_same = daemon.register_web_client(
        w1_next, "tmp", "/p/0/b.html", id_source="name", tab_token="tab-A"
    )
    assert info_same["client_id"] == "tmp" and info_same["replaced_existing"] is True
    assert [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["tmp"]

    # 2. 另一标签页（tab-B）作为复制页/恢复页（src=name）带 window.name=tmp 连入：新来者改名
    w_dup = FakeWFile()
    info_dup = daemon.register_web_client(
        w_dup, "tmp", "/p/0/b.html", id_source="name", tab_token="tab-B"
    )
    assert info_dup["client_id"].startswith("nm-") and info_dup["client_id"] != "tmp"
    assert broadcaster.get_client("tmp").wfile is w1_next

    # 3. 第三个标签页（tab-C）由 daemon 新签发 ?nm_client_id=tmp（src=url）连入：旧 tmp 收到 reid 让出
    w_url = FakeWFile()
    info_url = daemon.register_web_client(
        w_url, "tmp", "/p/0/c.html", id_source="url", tab_token="tab-C"
    )
    for send in info_url["post_sends"]:
        send()
    assert info_url["client_id"] == "tmp"
    assert broadcaster.get_client("tmp").wfile is w_url
    assert '"event": "reid"' in w1_next.text()


def test_grace_period_absorbs_reload_and_errors_on_closed_id(daemon, tmp_path, monkeypatch):
    """同页换页宽限期内重连可无缝送达；若标签页真已关闭（超时未重连），--id 直接报错，默认投递自动回退。"""
    monkeypatch.setattr(daemon_mod, "WEB_ACK_TIMEOUT_SECONDS", 0.12)
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}

    w1 = FakeWFile()
    daemon.register_web_client(w1, "tmp", "/p/0/a.html", tab_token="tab-1")
    daemon.unregister_web_client(w1)
    assert "tmp" in daemon._web_grace

    # 情况 A：50ms 后新页面完成握手 -> 同步等待重连成功并送达
    w1_re = FakeWFile()
    def reconnect():
        time.sleep(0.04)
        daemon.register_web_client(w1_re, "tmp", "/p/0/a.html", tab_token="tab-1")

    t = threading.Thread(target=reconnect, daemon=True)
    t.start()
    resp = daemon.handle_view({"cmd": "view", "file": str(note), "target": "tm"})
    t.join(timeout=1)
    assert resp["ok"] is True and resp["delivered"] is True and resp["target_client"] == "tmp"
    assert "cli_view" in w1_re.text()

    # 情况 B：标签页已真正关闭（不再重连）-> --id tmp 等待超时后清理宽限并直接报错
    daemon.unregister_web_client(w1_re)
    resp_dead = daemon.handle_view({"cmd": "view", "file": str(note), "target": "tmp"})
    assert resp_dead["ok"] is False
    assert "无响应或已关闭" in resp_dead["error"]
    assert "tmp" not in daemon._web_grace

    # 情况 C：默认窗口刚关闭，且没有其他窗口 -> 默认 nmr view 自动落到开新窗口兜底
    w_main = FakeWFile()
    daemon.register_web_client(w_main, "nm-aaaa0001", "/p/0/a.html")
    daemon.unregister_web_client(w_main)
    resp_fallback = daemon.handle_view({"cmd": "view", "file": str(note)})
    assert resp_fallback["ok"] is True and resp_fallback.get("new_client_id")


def test_unresponsive_ack_errors_for_explicit_id_and_skips_during_reuse(
    daemon, tmp_path, monkeypatch
):
    """客户端连接未回传 ACK（如系统级深度冻结）时：--id 直接报错并剔除僵死连接；
    达到 max_windows 复用选窗时自动跳过僵死候选，顺延复用下一个健康窗口。"""
    monkeypatch.setattr(daemon_mod, "WEB_ACK_TIMEOUT_SECONDS", 0.08)
    root = _notes(tmp_path, "a", "b", "c")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1

    # 1. --id 指向不回 ACK 的僵死窗口 -> 直接报错并摘除连接
    w_frozen = FakeWFile()
    daemon.register_web_client(
        w_frozen, "frozen", "/p/0/a.html", supports_ack=True
    )
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "target": "frozen"})
    assert resp["ok"] is False and "无响应或已关闭" in resp["error"]
    assert broadcaster.get_client("frozen") is None

    # 2. 复用选窗：最旧的可计数窗口 nm-00000001 僵死不回 ACK，次旧的 nm-00000002 正常 -> 自动跳过前者复用后者
    w_dead = FakeWFile()
    w_healthy = FakeWFile()
    daemon.register_web_client(
        w_dead, "nm-00000001", "/p/0/a.html", supports_ack=True
    )
    daemon.register_web_client(
        w_healthy, "nm-00000002", "/p/0/b.html", supports_ack=False
    )
    broadcaster.touch("nm-00000001", when=time.time() - 200)
    broadcaster.touch("nm-00000002", when=time.time() - 50)

    resp_reuse = daemon.handle_view({"cmd": "view", "file": str(root / "c.md"), "new": True})
    assert resp_reuse["ok"] is True and resp_reuse["reused"] is True
    assert resp_reuse["old_client"] == "nm-00000002"
    assert broadcaster.get_client("nm-00000001") is None
    assert "cli_view" in w_healthy.text()


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_background_tab_stays_online_and_navigates_immediately_in_real_browser(
    daemon, tmp_path
):
    """真浏览器端到端：tmp 标签页切到非活动状态后不断开 WebSocket，始终在在线窗口列表中；
    执行 `--new tmp` 立即收到跳转 ACK 并在后台原地导航到 b.html，无需排队等待切回。"""
    import urllib.request

    from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium
    from notemanager.builder import full_build

    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n正文 A\n", encoding="utf-8")
    (root / "b.md").write_text("# B\n\n正文 B\n", encoding="utf-8")
    full_build(root)
    daemon._observers = {str(root): None}
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    cdp_port = 9412
    proc = _launch_cdp_chromium(cdp_port)
    ws = None
    try:
        ws = _cdp_page_ws(cdp_port)
        ws.call(1, "Page.enable")
        base = f"http://127.0.0.1:{port}"
        ws.call(2, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=tmp"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        assert _wait_until(
            lambda: [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["tmp"]
        )
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json"))
        tab_tmp = [t for t in pages if t.get("type") == "page"][0]

        # 新开一个非 nmr 空白标签页抢走前台：超过原 300ms 阈值后 tmp 依然保持在线连接！
        req = urllib.request.Request(
            f"http://127.0.0.1:{cdp_port}/json/new?about:blank", method="PUT"
        )
        urllib.request.urlopen(req).read()
        time.sleep(0.8)
        status = daemon.get_status()["data"]
        assert [c["id"] for c in status["clients"]] == ["tmp"], status

        # 此时没有任何前台 nmr 窗口，直接 --new tmp：经 tmp 自己的常驻 WebSocket 立即送达并回 ACK
        resp = daemon.handle_view(
            {"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "tmp"}
        )
        assert resp["ok"] is True and resp["delivered"] is True, resp
        assert "new_client_id" not in resp

        # 不切回 tmp 标签页，它在后台已经加载完 b.html 并以 tmp 重新握手在线
        def landed_in_bg():
            r = ws.call(
                3,
                "Runtime.evaluate",
                {"expression": "location.pathname", "returnByValue": True},
            )
            p = r.get("result", {}).get("value", "")
            clients = daemon.get_status()["data"]["clients"]
            return p == "/p/0/b.html" and [c["id"] for c in clients] == ["tmp"] and clients[0]["path"] == "/p/0/b.html"

        assert _wait_until(landed_in_bg, timeout=8), daemon.get_status()["data"]

        # 关闭 tmp 标签页：内核关闭 TCP，连接立即从在线表移除
        urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json/close/{tab_tmp['id']}"
        ).read()
        assert _wait_until(
            lambda: daemon.get_status()["data"]["clients"] == [], timeout=8
        )
    finally:
        if ws is not None:
            ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()


# ---- 窗口数上限与复用（docs/窗口管理设计.md）------------------------------------------

def _notes(tmp_path, *names):
    root = tmp_path / "project"
    root.mkdir(exist_ok=True)
    for name in names:
        (root / f"{name}.md").write_text(f"# {name}\n\n正文 {name}\n", encoding="utf-8")
    return root


def test_window_kind_fixed_named_countable(daemon):
    kind = daemon._window_kind
    assert kind("nm-1a2b3c4d", "/p/0/a.html") == "countable"
    assert kind("nm-1a2b3c4d5e6f", "/temp/ae8560430a01d5a3.html") == "countable"
    assert kind("tmp", "/p/0/a.html") == "named"               # 用户经 --new tmp 起的名字
    assert kind("nm-1a2b3c4d", "/p/0/index.html") == "fixed"   # 工程首页
    assert kind("nm-1a2b3c4d", "/p/0/") == "fixed"
    assert kind("nm-help", "/help/index.html") == "fixed"      # 帮助窗口
    assert kind("nm-1a2b3c4d", "/") == "fixed"                 # 控制台
    assert kind("nm-1a2b3c4d", "/config") == "fixed"


def test_new_reuses_oldest_countable_window_at_limit(daemon, tmp_path):
    root = _notes(tmp_path, "a", "b", "c")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 2
    w1 = FakeWFile()
    daemon.register_web_client(w1, "nm-00000001", "/p/0/a.html")        # 最先登记：默认窗口
    w_tmp = FakeWFile()
    daemon.register_web_client(w_tmp, "tmp", "/p/0/index.html")        # 命名 + 首页：不计数
    w2 = FakeWFile()
    daemon.register_web_client(w2, "nm-00000002", "/p/0/b.html")
    broadcaster.touch("nm-00000001", when=time.time() - 100)           # nm-00000001 最久没看
    status = daemon.get_status()["data"]
    assert status["window_count"] == 2 and status["max_windows"] == 2

    resp = daemon.handle_view({"cmd": "view", "file": str(root / "c.md"), "new": True})
    assert resp["ok"] and resp["reused"] is True and resp["via"] == "direct"
    assert resp["old_client"] == "nm-00000001"
    new_id = resp["target_client"]
    assert new_id.startswith("nm-") and new_id not in ("nm-00000001", "nm-00000002")
    assert "new_client_id" not in resp                 # 命令行不会去开新窗口
    assert "已达窗口上限 2" in resp["message"] and new_id in resp["message"]
    sent = w1.text()
    assert "cli_view" in sent and "nm_client_id=" + new_id in sent
    assert "cli_view" not in w2.text() and "cli_view" not in w_tmp.text()
    # 被复用的是默认窗口：角色转给新 id，不等几秒后的选举
    assert daemon._main_id == new_id
    # 窗口总数没涨
    assert daemon.get_status()["data"]["window_count"] == 2


def test_new_with_requested_id_renames_reused_window(daemon, tmp_path):
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    w1 = FakeWFile()
    daemon.register_web_client(w1, "nm-00000001", "/p/0/a.html")

    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "work"})
    assert resp["reused"] is True and resp["target_client"] == "work"
    assert "nm_client_id=work" in w1.text()
    assert daemon._main_id == "work"


def test_new_under_limit_opens_new_window_and_tracks_opening(daemon, tmp_path):
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 2
    daemon.register_web_client(FakeWFile(), "nm-00000001", "/p/0/a.html")

    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    assert resp["new_client_id"].startswith("nm-") and "nm_client_id=" in resp["new_url"]
    assert resp["new_client_id"] in daemon._web_opening
    # 开页中的也算一个：现在到上限了，再 --new 复用（候选只有在线的那个）
    resp2 = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    assert resp2["reused"] is True and resp2["old_client"] == "nm-00000001"
    # 页面登记后撤销开页中
    daemon.register_web_client(FakeWFile(), resp["new_client_id"], "/p/0/b.html")
    assert resp["new_client_id"] not in daemon._web_opening
    # 浏览器拦截了弹窗 / 用户没理它：60 秒后作废
    daemon._web_opening["nm-dead0000"] = {"at": time.time() - WEB_OPENING_TTL_SECONDS - 1, "path": "/p/0/a.html"}
    daemon._prune_opening_locked(time.time())
    assert "nm-dead0000" not in daemon._web_opening


def test_named_fixed_and_dirty_windows_are_never_reused(daemon, tmp_path):
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    # 只有命名窗口：不计数（0 < 1），照常新开，也没有需要说明的
    daemon.register_web_client(FakeWFile(), "tmp", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    assert resp["new_client_id"] and "limit_note" not in resp
    # 可计数窗口但有未保存修改：到上限也不复用它，仍然新开并说明
    w = FakeWFile()
    daemon.register_web_client(w, "nm-00000001", "/p/0/a.html")
    daemon.touch_web_client("nm-00000001", dirty=True)
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    assert resp["new_client_id"] and "未保存修改" in resp["limit_note"]
    assert "cli_view" not in w.text()


def test_view_fallback_uses_limit_when_no_window_available(daemon, tmp_path):
    """没有可投递窗口时的兜底开新窗口，决策在 daemon：未到上限发 new_url，到了上限（如开页中已占满）不再超额。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    # 没有任何窗口：开新窗口，命令行打开 new_url
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md")})
    assert resp["new_client_id"] and resp["message"].startswith("没有可用的窗口")
    # 有在线的默认窗口：照常投递，不走上限
    w = FakeWFile()
    daemon.register_web_client(w, resp["new_client_id"], "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md")})
    assert resp["delivered"] is True and resp["target_client"] == daemon._main_id
    assert "reused" not in resp and "cli_view" in w.text()


def test_dirty_state_updates_in_realtime(daemon):
    w = FakeWFile()
    daemon.register_web_client(w, "nm-00000001", "/p/0/a.html", dirty=True)
    assert daemon.get_status()["data"]["clients"][0]["dirty"] is True
    daemon.set_web_client_dirty("nm-00000001", False)
    assert broadcaster.get_client("nm-00000001").dirty is False
    daemon.touch_web_client("nm-00000001", dirty=True)
    assert broadcaster.get_client("nm-00000001").dirty is True


def test_max_windows_config_semantics(daemon):
    assert daemon._max_windows() == 6                  # 配置里没有：默认 6
    daemon.config["max_windows"] = 0
    assert daemon._max_windows() == 0                  # 0 = 不限
    daemon.config["max_windows"] = "3"
    assert daemon._max_windows() == 3
    daemon.config["max_windows"] = -2
    assert daemon._max_windows() == 0



def _cdp_launch_and_open(daemon, root, cdp_port, first_url):
    """起 Chromium 与 daemon 的 Web 服务，打开第一个页面；返回 (proc, ws, base, cdp_port)。"""
    import urllib.request

    from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium

    daemon._observers = {str(root): None}
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    proc = _launch_cdp_chromium(cdp_port)
    ws = _cdp_page_ws(cdp_port)
    ws.call(1, "Page.enable")
    base = f"http://127.0.0.1:{port}"
    ws.call(2, "Page.navigate", {"url": first_url})
    ws.wait_event("Page.loadEventFired", timeout=30)
    time.sleep(1.0)
    return proc, ws, base, server


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_reuse_navigates_online_window_and_reids_in_real_browser(daemon, tmp_path):
    """真浏览器：达到上限的 --new 把在线的最旧窗口导航到新内容，地址带 nm_client_id，
    落地后 window.name 与 daemon 登记都换成新 id，旧 id 消失。"""
    from notemanager.builder import full_build

    root = _notes(tmp_path, "a", "b")
    full_build(root)
    daemon.config["max_windows"] = 1
    proc, ws, base, server = _cdp_launch_and_open(
        daemon, root, 9413, "http://127.0.0.1:0/p/0/a.html")  # placeholder, replaced below
    try:
        ws.call(3, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=nm-aaaa0001"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(1.0)
        assert [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["nm-aaaa0001"]

        resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
        assert resp["reused"] is True and resp["via"] == "direct", resp
        new_id = resp["target_client"]
        deadline = time.time() + 8
        state = {}
        while time.time() < deadline:
            r = ws.call(4, "Runtime.evaluate", {
                "expression": "location.pathname + ' ' + window.name", "returnByValue": True})
            state = r.get("result", {}).get("value", "")
            ids = [c["id"] for c in daemon.get_status()["data"]["clients"]]
            if state == f"/p/0/b.html {new_id}" and ids == [new_id]:
                break
            time.sleep(0.2)
        assert state == f"/p/0/b.html {new_id}", state      # 地址栏参数已剥掉，window.name 换成新 id
        status = daemon.get_status()["data"]
        assert [c["id"] for c in status["clients"]] == [new_id], status
        assert status["clients"][0]["path"] == "/p/0/b.html"
        assert status["main_client"] == new_id               # 默认窗口角色跟着新 id
        assert status["window_count"] == 1
    finally:
        ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_reuse_reaches_hidden_window_and_syncs_dirty_in_real_browser(daemon, tmp_path):
    """真浏览器：即使所有 nmr 标签页都被切到非活动状态（前台是 about:blank），所有窗口依然持续在线；
    设置 window.__nmDirty = true 实时经 WebSocket 上报，复用选窗自动跳过 dirty 窗口、直接复用最旧的干净隐藏窗口。"""
    import urllib.request

    from notemanager.builder import full_build
    from test_browser_editor_smoke import _CdpWs

    root = _notes(tmp_path, "a", "b", "c")
    full_build(root)
    daemon.config["max_windows"] = 2
    proc, ws, base, server = _cdp_launch_and_open(daemon, root, 9414, "about:blank")
    ws2 = None
    try:
        ws.call(3, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=nm-aaaa0001"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        assert _wait_until(
            lambda: [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["nm-aaaa0001"]
        )
        time.sleep(0.1)
        other = json.load(
            urllib.request.urlopen(
                urllib.request.Request(
                    f"http://127.0.0.1:9414/json/new?{base}/p/0/b.html?nm_client_id=nm-bbbb0002",
                    method="PUT",
                )
            )
        )
        rest = other["webSocketDebuggerUrl"].split("ws://", 1)[1]
        hp, _, p = rest.partition("/")
        h, _, pt = hp.partition(":")
        ws2 = _CdpWs(h, int(pt), "/" + p)
        assert _wait_until(
            lambda: sorted(c["id"] for c in daemon.get_status()["data"]["clients"])
            == ["nm-aaaa0001", "nm-bbbb0002"]
        )

        # 再开一个 about:blank 抢走前台，让两个 nmr 窗口全都处于 hidden 状态！
        urllib.request.urlopen(
            urllib.request.Request("http://127.0.0.1:9414/json/new?about:blank", method="PUT")
        ).read()
        time.sleep(0.6)
        assert sorted(c["id"] for c in daemon.get_status()["data"]["clients"]) == [
            "nm-aaaa0001",
            "nm-bbbb0002",
        ]

        # 把较早的 nm-aaaa0001 标为 dirty -> WebSocket 拦截器实时上报 -> 复用会跳过它，改选 nm-bbbb0002！
        ws.call(4, "Runtime.evaluate", {"expression": "window.__nmDirty = true", "returnByValue": True})
        assert _wait_until(
            lambda: broadcaster.get_client("nm-aaaa0001").dirty is True
        )

        resp = daemon.handle_view({"cmd": "view", "file": str(root / "c.md"), "new": True})
        assert resp["reused"] is True and resp["old_client"] == "nm-bbbb0002", resp
        new_id = resp["target_client"]

        def settled():
            r = ws2.call(
                2,
                "Runtime.evaluate",
                {"expression": "location.pathname + ' ' + window.name", "returnByValue": True},
            )
            val = r.get("result", {}).get("value", "")
            online = {c["id"]: c["path"] for c in daemon.get_status()["data"]["clients"]}
            return (
                val == f"/p/0/c.html {new_id}"
                and online == {"nm-aaaa0001": "/p/0/a.html", new_id: "/p/0/c.html"}
            )

        assert _wait_until(settled, timeout=10), daemon.get_status()["data"]
    finally:
        if ws2 is not None:
            ws2.close()
        ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()


def test_new_id_registration_retires_replaced_window(daemon, tmp_path):
    """被复用的窗口以新 id 重新握手时，旧 id 的换代与宽限记录一并清理。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    w1 = FakeWFile()
    daemon.register_web_client(w1, "nm-00000001", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    new_id = resp["target_client"]
    assert "nm-00000001" in daemon._web_reid
    daemon.unregister_web_client(w1)
    assert "nm-00000001" not in daemon._web_grace

    daemon.register_web_client(FakeWFile(), new_id, "/p/0/b.html")
    assert daemon._web_reid == {}
    assert [c["id"] for c in daemon.get_status()["data"]["clients"]] == [new_id]


def test_new_with_same_id_twice_while_opening_delivers_after_handshake(daemon, tmp_path):
    """连敲两次 --new tmp，第一次的地址还没握手：第二次不另开第二个 tmp 标签页，
    待首次握手完成后紧随 init 下发第二次的目标地址。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    first = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "new": True, "new_id": "tmp"})
    assert first["new_client_id"] == "tmp"
    second = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "tmp"})
    assert second["delivered"] is True and "new_client_id" not in second
    assert "正在打开" in second["message"]
    info = daemon.register_web_client(FakeWFile(), "tmp", "/p/0/a.html")
    assert [t for t, _ in info["pending"]] == ["cli_view"]
    assert info["pending"][0][1]["url"] == "/p/0/b.html"



def _wait_until(pred, timeout=8.0, step=0.2):
    deadline = time.time() + timeout
    value = None
    while time.time() < deadline:
        value = pred()
        if value:
            return value
        time.sleep(step)
    return value


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_new_window_with_same_url_id_takes_over_from_hidden_one(daemon, tmp_path):
    """daemon 以为 tmp 没了又开了一个叫 tmp 的新窗口，而旧的 tmp 还在后台：新窗口声明 id，
    旧窗口（后台，不持有 SSE，靠 BroadcastChannel 收到声明）让出，把自己改成自动 id。
    回归：--new tmp 排队给一个 daemon 以为在后台、其实早没了的窗口，什么也不弹。"""
    import urllib.request

    from notemanager.builder import full_build
    from test_browser_editor_smoke import _CdpWs, _cdp_page_ws, _launch_cdp_chromium

    root = _notes(tmp_path, "a", "b")
    full_build(root)
    daemon._observers = {str(root): None}
    server = start_web_server(daemon, 0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    cdp_port = 9432
    proc = _launch_cdp_chromium(cdp_port)
    ws = wsb = None
    try:
        ws = _cdp_page_ws(cdp_port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=tmp"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        assert _wait_until(lambda: [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["tmp"])
        # 第二个标签页带着同一个 id 打开（daemon 刚发出的新窗口地址）
        other = json.load(urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{cdp_port}/json/new?{base}/p/0/b.html?nm_client_id=tmp", method="PUT")))
        rest = other["webSocketDebuggerUrl"].split("ws://", 1)[1]
        hp, _, p = rest.partition("/")
        h, _, pt = hp.partition(":")
        wsb = _CdpWs(h, int(pt), "/" + p)
        wsb.call(1, "Runtime.evaluate", {"expression": "1"})

        def settled():
            status = daemon.get_status()["data"]
            online = {c["id"]: c["path"] for c in status["clients"]}
            if online.get("tmp") == "/p/0/b.html" and len(online) == 2:
                other_items = [(k, v) for k, v in online.items() if k != "tmp"]
                return dict(other_items)
            return None
        displaced = _wait_until(settled, timeout=10)
        assert displaced, daemon.get_status()["data"]
        new_id, path = next(iter(displaced.items()))
        assert new_id.startswith("nm-") and path == "/p/0/a.html"      # 旧窗口收到 reid 让出后仍保持在线
        name_a = ws.call(3, "Runtime.evaluate", {"expression": "window.name", "returnByValue": True})["result"]["value"]
        name_b = wsb.call(2, "Runtime.evaluate", {"expression": "window.name", "returnByValue": True})["result"]["value"]
        assert name_a == new_id and name_b == "tmp"
    finally:
        if wsb is not None:
            wsb.close()
        if ws is not None:
            ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_tab_restored_with_taken_name_yields_its_id(daemon, tmp_path):
    """被浏览器丢弃后又恢复的旧标签页带着 window.name=tmp 回来，而 tmp 已被新窗口占用：
    恢复的页面自己让出，改成自动 id；占用者保留 tmp。"""
    import urllib.request

    from notemanager.builder import full_build
    from test_browser_editor_smoke import _CdpWs, _cdp_page_ws, _launch_cdp_chromium

    root = _notes(tmp_path, "a", "b")
    full_build(root)
    daemon._observers = {str(root): None}
    server = start_web_server(daemon, 0)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    cdp_port = 9433
    proc = _launch_cdp_chromium(cdp_port)
    ws = wsb = None
    try:
        ws = _cdp_page_ws(cdp_port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=tmp"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        assert _wait_until(lambda: [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["tmp"])
        # 另一个标签页带着 window.name=tmp 导航过来（模拟恢复的旧标签页）
        other = json.load(urllib.request.urlopen(urllib.request.Request(
            f"http://127.0.0.1:{cdp_port}/json/new?about:blank", method="PUT")))
        rest = other["webSocketDebuggerUrl"].split("ws://", 1)[1]
        hp, _, p = rest.partition("/")
        h, _, pt = hp.partition(":")
        wsb = _CdpWs(h, int(pt), "/" + p)
        wsb.call(1, "Runtime.evaluate", {"expression": f"window.name='tmp'; location.href='{base}/p/0/b.html'; 'ok'"})

        def settled():
            status = daemon.get_status()["data"]
            online = {c["id"]: c["path"] for c in status["clients"]}
            if online.get("tmp") == "/p/0/a.html" and len(online) == 2:
                restored_ids = [k for k, v in online.items() if k != "tmp" and v == "/p/0/b.html"]
                if len(restored_ids) == 1:
                    rid = restored_ids[0]
                    r = wsb.call(2, "Runtime.evaluate", {"expression": "window.name", "returnByValue": True})
                    if r.get("result", {}).get("value") == rid:
                        return rid
            return None
        restored = _wait_until(settled, timeout=10)
        assert restored, daemon.get_status()["data"]
        assert restored.startswith("nm-") and restored != "tmp"     # 恢复的页面让出，两扇窗口同时在线
    finally:
        if wsb is not None:
            wsb.close()
        if ws is not None:
            ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()
