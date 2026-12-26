"""Web page registry, main-page election, and targeted view/search routing."""

import http.client
import json
import threading
import time

import pytest

from notemanager.builder import _DEFAULT_JS
from notemanager.daemon import (
    WEB_OPENING_TTL_SECONDS,
    WEB_SLEEP_MAX_SECONDS,
    NoteManagerDaemon,
)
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
    # 构造时读的是用户真实的 ~/.NoteManager/web_state.json：后台登记也清掉，别把用户机器上的窗口带进测试
    d._web_sleeping = {}
    d._web_pending = {}
    d._web_opening = {}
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


# ---- 后台页面：转入后台的信标、排队、回前台重连时下发 ------------------------------
# 后台标签页不持有 SSE（浏览器对同一主机只给有限条连接），daemon 仅凭连接表分不清
# “标签页在后台”和“标签页已关闭”，--new tmp 曾因此另开一个同样叫 tmp 的标签页。

def test_sleeping_page_is_queued_and_flushed_on_reconnect(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    w1 = FakeWFile()
    daemon.register_web_client(w1, "tmp", "/p/0/other.html")

    # 转入后台：先发信标，再断开 SSE
    assert daemon.sleep_web_client("tmp", "/p/0/other.html")["ok"]
    daemon.unregister_web_client(w1)
    status = daemon.get_status()["data"]
    assert status["clients"] == []
    assert [c["id"] for c in status["sleeping"]] == ["tmp"]
    assert status["sleeping"][0]["asleep"] is True and status["sleeping"][0]["project"] == 0
    assert status["main_connected"] is False

    # --new tmp：不另开同 id 的页面，排队（也没有往已断开的连接里写）
    resp = daemon.handle_view({"cmd": "view", "file": str(note), "new": True, "new_id": "tmp"})
    assert resp["ok"] and resp["queued"] is True and resp["delivered"] is False
    assert "new_client_id" not in resp and resp["target_client"] == "tmp"
    assert "cli_view" not in w1.text()

    # --id tm（唯一前缀）指向后台页面：同样排队，而不是“找不到已连接的页面”
    resp = daemon.handle_view({"cmd": "view", "file": str(note), "target": "tm"})
    assert resp["ok"] and resp["queued"] is True and resp["target_client"] == "tmp"

    # 回前台重连：init 之后下发排队的 cli_view（同类事件只留最新一个）
    w2 = FakeWFile()
    info = daemon.register_web_client(w2, "tmp", "/p/0/other.html")
    assert [t for t, _ in info["pending"]] == ["cli_view"]
    assert info["pending"][0][1]["url"] == "/p/0/note.html"
    assert info["sleeping"] == []
    assert daemon.get_status()["data"]["sleeping"] == []


def test_search_to_sleeping_page_is_queued(daemon, tmp_path):
    root, _note = _project(tmp_path)
    daemon._observers = {str(root): None}
    daemon.sleep_web_client("tmp", "/")
    resp = daemon.handle_search({"cmd": "search", "query": "Demo", "target": "tmp"})
    assert resp["ok"] and resp["queued"] is True and resp["target_client"] == "tmp"
    assert daemon._web_pending["tmp"][0][0] == "cli_search"
    # 未知前缀（既不在线也不在后台）仍然报找不到，并附上后台页面列表供提示
    resp = daemon.handle_search({"cmd": "search", "query": "Demo", "target": "zzz"})
    assert resp["ok"] is False and "找不到" in resp["error"]
    assert [c["id"] for c in resp["sleeping"]] == ["tmp"]


def test_closed_tab_clears_sleeping_registry_and_queue(daemon, tmp_path):
    root, note = _project(tmp_path)
    daemon._observers = {str(root): None}
    daemon.sleep_web_client("tmp", "/p/0/a.html")
    assert daemon.handle_view(
        {"cmd": "view", "file": str(note), "new": True, "new_id": "tmp"})["queued"] is True

    # 标签页关闭：pagehide 信标撤销登记与排队；之后 --new tmp 才允许重新开一个
    assert daemon.gone_web_client("tmp")["ok"]
    assert "tmp" not in daemon._web_pending
    resp = daemon.handle_view({"cmd": "view", "file": str(note), "new": True, "new_id": "tmp"})
    assert resp["new_client_id"] == "tmp" and "nm_client_id=tmp" in resp["new_url"]

    # 迟到的关闭信标（同标签页导航时新页面已先重连）：页面仍在线则忽略
    w = FakeWFile()
    daemon.register_web_client(w, "tmp", "/p/0/a.html")
    assert daemon.gone_web_client("tmp")["ignored"] is True
    assert daemon.get_status()["data"]["main_connected"] is True


def test_sleeping_registry_survives_restart_and_expires(daemon):
    daemon.sleep_web_client("tmp", "/temp/x.html")
    d2 = NoteManagerDaemon()
    d2._web_state_path = daemon._web_state_path
    d2._load_web_state()
    assert "tmp" in d2._web_sleeping and d2._web_sleeping["tmp"]["path"] == "/temp/x.html"

    # 浏览器崩溃/强杀拿不到 pagehide：超过保留时长的登记不再当成后台页面
    d2._web_sleeping["tmp"]["since"] = time.time() - WEB_SLEEP_MAX_SECONDS - 1
    d2._web_pending["tmp"] = [("cli_view", {"url": "/x"})]
    assert "tmp" not in d2._web_sleeping_locked()
    assert "tmp" not in d2._web_pending


def test_sleeping_page_state_file_is_written(daemon):
    daemon.sleep_web_client("tmp", "/temp/x.html")
    saved = json.loads(daemon._web_state_path.read_text(encoding="utf-8"))
    assert "tmp" in saved["sleeping"]
    daemon.gone_web_client("tmp")
    saved = json.loads(daemon._web_state_path.read_text(encoding="utf-8"))
    assert saved["sleeping"] == {}


def test_reconnecting_page_receives_queued_event_after_init(daemon):
    """真实 SSE 连接：回前台重连时，排队事件紧跟 init 下发。"""
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    daemon.sleep_web_client("nm-sse0002", "/p/0/a.html")
    daemon._web_pending["nm-sse0002"] = [("cli_view", {"url": "/p/0/b.html"})]
    conn = None
    resp = None
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/api/events?client_id=nm-sse0002&path=/p/0/a.html")
        resp = conn.getresponse()
        names = []
        cli_view_data = None
        for _ in range(40):
            line = resp.fp.readline()
            if not line:
                break
            if line.startswith(b"event: "):
                names.append(line[7:].decode().strip())
            elif line.startswith(b"data: ") and names and names[-1] == "cli_view":
                cli_view_data = json.loads(line[6:])
                break
        assert names[:2] == ["init", "cli_view"], names
        assert cli_view_data == {"url": "/p/0/b.html"}
    finally:
        if resp is not None:
            resp.close()
        if conn is not None:
            conn.close()
        server.shutdown()
        server.server_close()


def test_sleep_and_gone_beacon_routes(daemon):
    server = start_web_server(daemon, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("POST", "/api/client_sleep",
                     body=json.dumps({"client_id": "tmp", "path": "/temp/x.html"}),
                     headers={"Content-Type": "application/json"})
        assert json.loads(conn.getresponse().read())["ok"] is True
        assert "tmp" in daemon._web_sleeping
        conn.request("POST", "/api/client_gone", body=json.dumps({"client_id": "tmp"}),
                     headers={"Content-Type": "application/json"})
        assert json.loads(conn.getresponse().read())["ok"] is True
        assert "tmp" not in daemon._web_sleeping
        conn.request("POST", "/api/client_sleep", body=json.dumps({"client_id": "bad id"}),
                     headers={"Content-Type": "application/json"})
        assert json.loads(conn.getresponse().read())["ok"] is False
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def test_bootstrap_announces_background_and_closed_pages():
    """页面转入后台先登记再断开 SSE；关闭标签页（pagehide 不进 bfcache）撤销登记；
    在后台标签页里打开的页面一开始就登记，--new ID / --id ID 才找得到它。"""
    assert "/api/client_sleep" in CLIENT_BOOTSTRAP_JS
    assert "/api/client_gone" in CLIENT_BOOTSTRAP_JS
    hide_timer = CLIENT_BOOTSTRAP_JS.index("nmHideTimer = setTimeout(function () {")
    segment = CLIENT_BOOTSTRAP_JS[hide_timer:hide_timer + 200]
    assert segment.index("NMSleep()") < segment.index("closeEventStream()")
    pagehide = CLIENT_BOOTSTRAP_JS[CLIENT_BOOTSTRAP_JS.index("window.addEventListener('pagehide'"):]
    pagehide = pagehide[:pagehide.index("});")]
    assert "window.NMGone();" in pagehide and "persisted" not in pagehide   # 进 bfcache 也撤销
    assert "if (!document.hidden) openEventStream();\n        else { window.NMSleep(); startHeartbeat(); }" in CLIENT_BOOTSTRAP_JS
    # 后台窗口靠心跳保活：daemon 只保留 3 分钟内有过心跳的登记，整窗关闭/崩溃送不出 pagehide 也不会留下幽灵登记
    assert "setInterval(function () { window.NMSleep(); }, 30000)" in CLIENT_BOOTSTRAP_JS
    assert WEB_SLEEP_MAX_SECONDS <= 300
    # 同一 id 只能有一个窗口：加载时在频道里声明，撞名时该让的让
    assert "nm_claim" in CLIENT_BOOTSTRAP_JS and "nm_claimed" in CLIENT_BOOTSTRAP_JS
    assert "sessionStorage.getItem('nm-tab')" in CLIENT_BOOTSTRAP_JS
    # 在线页面关闭时不发 client_gone（daemon 看到连接断开就够了；每次导航都发信标既多余，
    # 也会干扰按“最后一个 POST”取值的页面测试）
    gone = CLIENT_BOOTSTRAP_JS[CLIENT_BOOTSTRAP_JS.index("window.NMGone = function () {"):]
    assert "if (!nmAsleep) return;" in gone[:200]
    opened = CLIENT_BOOTSTRAP_JS[CLIENT_BOOTSTRAP_JS.index("function openEventStream() {"):]
    assert "nmAsleep = false;" in opened[:300]


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_background_tab_keeps_its_id_in_real_browser(daemon, tmp_path):
    """真浏览器端到端：tmp 标签页切到后台后（不持有 SSE）再 `--new tmp`，不会多开一个 tmp
    标签页；事件排队，切回该标签页重连时立刻跳到新文件。"""
    import urllib.request

    from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium

    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text("# A\n\n正文 A\n", encoding="utf-8")
    (root / "b.md").write_text("# B\n\n正文 B\n", encoding="utf-8")
    from notemanager.builder import full_build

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
        time.sleep(1.0)
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json"))
        tab_tmp = [t for t in pages if t.get("type") == "page"][0]
        assert [c["id"] for c in daemon.get_status()["data"]["clients"]] == ["tmp"]

        # 再开一个标签页并把焦点放过去：tmp 转入后台，300ms 后发信标并断开 SSE
        req = urllib.request.Request(
            f"http://127.0.0.1:{cdp_port}/json/new?about:blank", method="PUT")
        other = json.load(urllib.request.urlopen(req))
        # 信标 300ms 后发出；daemon 侧靠读 EOF / 心跳写失败（最长 1s）才把连接摘掉
        deadline = time.time() + 8
        status = {}
        while time.time() < deadline:
            status = daemon.get_status()["data"]
            if not status["clients"] and [c["id"] for c in status["sleeping"]] == ["tmp"]:
                break
            time.sleep(0.2)
        assert [c["id"] for c in status["clients"]] == [], status
        assert [c["id"] for c in status["sleeping"]] == ["tmp"], status
        assert status["sleeping"][0]["path"] == "/p/0/a.html"

        # --new tmp：排队，不另开页面
        resp = daemon.handle_view(
            {"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "tmp"})
        assert resp["queued"] is True and "new_client_id" not in resp, resp

        # 切回 tmp 标签页：重连 → init 之后收到排队的 cli_view → 跳到 b.html
        urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json/activate/{tab_tmp['id']}").read()
        deadline = time.time() + 8
        path = ""
        while time.time() < deadline:
            r = ws.call(3, "Runtime.evaluate",
                        {"expression": "location.pathname", "returnByValue": True})
            path = r.get("result", {}).get("value", "")
            if path.endswith("/b.html"):
                break
            time.sleep(0.2)
        assert path == "/p/0/b.html", path
        status = daemon.get_status()["data"]
        assert [c["id"] for c in status["clients"]] == ["tmp"], status
        assert status["sleeping"] == [], status

        # 关闭 tmp 标签页：pagehide 信标撤销后台登记（此处页面在线，信标被忽略，无副作用）
        urllib.request.urlopen(
            f"http://127.0.0.1:{cdp_port}/json/close/{tab_tmp['id']}").read()
        deadline = time.time() + 8
        while time.time() < deadline:
            status = daemon.get_status()["data"]
            if not status["clients"] and not status["sleeping"]:
                break
            time.sleep(0.2)
        assert [c["id"] for c in status["clients"]] == [], status
        assert status["sleeping"] == [], status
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
    assert "event: cli_view" in sent and "nm_client_id=" + new_id in sent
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


def test_reuse_of_sleeping_window_relays_and_queues(daemon, tmp_path, monkeypatch):
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    daemon.sleep_web_client("nm-00000001", "/p/0/a.html")               # 后台的最旧窗口
    time.sleep(0.02)
    daemon.register_web_client(FakeWFile(), "nm-00000009", "/p/0/b.html")   # 在线窗口：中转站
    captured = []
    monkeypatch.setattr(broadcaster, "broadcast", lambda et, data=None: captured.append((et, data)))

    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "new": True})
    assert resp["reused"] is True and resp["via"] == "relay" and resp["old_client"] == "nm-00000001"
    assert "在后台" in resp["message"] and "已即时打开" in resp["message"]
    assert captured and captured[0][0] == "cli_relay"
    envelope = captured[0][1]
    assert envelope["target"] == "nm-00000001" and envelope["event"] == "cli_view"
    assert "nm_client_id=" + resp["target_client"] in envelope["data"]["url"]
    # 中转的同时排队兜底；中转成功后目标窗口导航离开，pagehide 信标把旧 id 的队列清掉
    pending = daemon._web_pending["nm-00000001"]
    assert pending[0][0] == "cli_view" and pending[0][1]["request_id"] == envelope["request_id"]


def test_reuse_of_sleeping_window_without_relay_queues(daemon, tmp_path):
    root = _notes(tmp_path, "a")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    daemon.sleep_web_client("nm-00000001", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "new": True})
    assert resp["reused"] is True and resp["via"] == "queued"
    assert resp["queued"] is True and resp["delivered"] is False
    assert "切回该窗口时打开" in resp["message"]
    assert "nm_client_id=" + resp["target_client"] in daemon._web_pending["nm-00000001"][0][1]["url"]


def test_view_fallback_uses_limit_when_no_window_available(daemon, tmp_path):
    """没有可投递窗口时的兜底开新窗口，决策在 daemon：未到上限发 new_url，到了上限复用。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    # 没有任何窗口：开新窗口，命令行打开 new_url
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md")})
    assert resp["new_client_id"] and resp["message"].startswith("没有可用的窗口")
    # 唯一的窗口在后台（没有在线目标）：到上限，复用它（没有在线窗口可中转 → 排队）
    daemon.sleep_web_client("nm-00000001", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md")})
    assert resp["reused"] is True and resp["via"] == "queued" and "new_client_id" not in resp
    # 有在线的默认窗口：照常投递，不走上限
    w = FakeWFile()
    daemon.register_web_client(w, "nm-00000001", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md")})
    assert resp["delivered"] is True and resp["target_client"] == "nm-00000001"
    assert "reused" not in resp and "cli_view" in w.text()


def test_dirty_state_travels_with_beacons(daemon):
    w = FakeWFile()
    daemon.register_web_client(w, "nm-00000001", "/p/0/a.html", dirty=True)
    assert daemon.get_status()["data"]["clients"][0]["dirty"] is True
    daemon.touch_web_client("nm-00000001", dirty=False)
    assert broadcaster.get_client("nm-00000001").dirty is False
    daemon.sleep_web_client("nm-00000002", "/p/0/b.html", dirty=True)
    sleeping = daemon.get_status()["data"]["sleeping"]
    assert sleeping[0]["id"] == "nm-00000002" and sleeping[0]["dirty"] is True
    assert sleeping[0]["kind"] == "countable"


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
def test_reuse_reaches_background_window_via_relay_in_real_browser(daemon, tmp_path):
    """真浏览器：最旧窗口在后台（不持有 SSE）时，daemon 经在线窗口中转 BroadcastChannel，
    后台窗口自己导航到带新 id 的地址并重新登记；旧 id 的后台登记与排队被 pagehide 信标清掉。"""
    import urllib.request

    from notemanager.builder import full_build

    root = _notes(tmp_path, "a", "b", "c")
    full_build(root)
    daemon.config["max_windows"] = 1
    proc, ws, base, server = _cdp_launch_and_open(daemon, root, 9414, "about:blank")
    try:
        ws.call(3, "Page.navigate", {"url": f"{base}/p/0/a.html?nm_client_id=nm-aaaa0001"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(0.8)
        # 再开一个标签页：nm-aaaa0001 转入后台（发 sleep 信标、断开 SSE），新标签页 nm-bbbb0002 在线
        req = urllib.request.Request(
            f"http://127.0.0.1:9414/json/new?{base}/p/0/b.html?nm_client_id=nm-bbbb0002", method="PUT")
        urllib.request.urlopen(req).read()
        deadline = time.time() + 8
        status = {}
        while time.time() < deadline:
            status = daemon.get_status()["data"]
            online = sorted(c["id"] for c in status["clients"])
            if online == ["nm-bbbb0002"] and [c["id"] for c in status["sleeping"]] == ["nm-aaaa0001"]:
                break
            time.sleep(0.2)
        assert sorted(c["id"] for c in status["clients"]) == ["nm-bbbb0002"], status
        assert [c["id"] for c in status["sleeping"]] == ["nm-aaaa0001"], status
        # 在线窗口刚刚活动过，后台的那个才是“最旧”
        req = urllib.request.Request(
            f"{base}/api/client_active", method="POST", data=json.dumps({"client_id": "nm-bbbb0002"}).encode(),
            headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req).read()

        resp = daemon.handle_view({"cmd": "view", "file": str(root / "c.md"), "new": True})
        assert resp["reused"] is True and resp["via"] == "relay", resp
        new_id = resp["target_client"]
        deadline = time.time() + 10
        state = ""
        while time.time() < deadline:
            r = ws.call(4, "Runtime.evaluate", {
                "expression": "location.pathname + ' ' + window.name", "returnByValue": True})
            state = r.get("result", {}).get("value", "")
            status = daemon.get_status()["data"]
            sleeping = {c["id"]: c["path"] for c in status["sleeping"]}
            if state == f"/p/0/c.html {new_id}" and sleeping.get(new_id) == "/p/0/c.html":
                break
            time.sleep(0.2)
        assert state == f"/p/0/c.html {new_id}", state
        # 导航离开触发 pagehide → gone 信标：旧 id 的后台登记与排队清掉
        deadline = time.time() + 5
        while time.time() < deadline and "nm-aaaa0001" in daemon._web_sleeping:
            time.sleep(0.1)
        assert "nm-aaaa0001" not in daemon._web_sleeping
        assert "nm-aaaa0001" not in daemon._web_pending
        status = daemon.get_status()["data"]
        # 它仍在后台标签页里：按省连接设计不连 SSE，而是以新 id 登记为后台窗口
        assert [c["id"] for c in status["clients"]] == ["nm-bbbb0002"], status
        assert {c["id"]: c["path"] for c in status["sleeping"]} == {new_id: "/p/0/c.html"}, status
    finally:
        ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()


def test_new_id_registration_retires_replaced_window(daemon, tmp_path):
    """被复用的后台窗口不经过回前台就被导航走：新页面以新 id 登记（在线或后台）时，旧 id 的
    后台登记与排队一并作废，不依赖 pagehide 信标（Chrome 会把这种页面放进 bfcache）。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.config["max_windows"] = 1
    daemon.sleep_web_client("nm-00000001", "/p/0/a.html")
    daemon.register_web_client(FakeWFile(), "nm-00000009", "/p/0/b.html")
    monkeypatch_broadcast = broadcaster.broadcast
    broadcaster.broadcast = lambda *a, **k: None
    try:
        resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True})
    finally:
        broadcaster.broadcast = monkeypatch_broadcast
    new_id = resp["target_client"]
    assert daemon._web_reid == {"nm-00000001": new_id}
    assert "nm-00000001" in daemon._web_sleeping and "nm-00000001" in daemon._web_pending

    # 新页面在后台标签页里落地：以新 id 登记为后台窗口 → 旧 id 作废
    daemon.sleep_web_client(new_id, "/p/0/b.html")
    assert "nm-00000001" not in daemon._web_sleeping
    assert "nm-00000001" not in daemon._web_pending
    assert daemon._web_reid == {}
    assert new_id in daemon._web_sleeping


def test_new_with_same_id_twice_while_opening_queues_instead_of_second_tab(daemon, tmp_path):
    """连敲两次 --new tmp，第一次的地址还没登记：第二次不再发一个同 id 的地址（会多开一个叫 tmp
    的窗口），事件排给它，页面加载登记后立刻下发。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    first = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "new": True, "new_id": "tmp"})
    assert first["new_client_id"] == "tmp"
    second = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "tmp"})
    assert second["queued"] is True and "new_client_id" not in second
    assert "正在打开" in second["message"]
    info = daemon.register_web_client(FakeWFile(), "tmp", "/p/0/a.html")
    assert [t for t, _ in info["pending"]] == ["cli_view"]
    assert info["pending"][0][1]["url"] == "/p/0/b.html"


def test_sleeping_target_relays_when_an_online_window_exists(daemon, tmp_path, monkeypatch):
    """--id tmp / --new tmp 命中后台窗口：有在线窗口就经它中转立即打开（不再只是干等排队）。"""
    root = _notes(tmp_path, "a", "b")
    daemon._observers = {str(root): None}
    daemon.sleep_web_client("tmp", "/p/0/a.html")
    daemon.register_web_client(FakeWFile(), "nm-00000009", "/p/0/b.html")
    captured = []
    monkeypatch.setattr(broadcaster, "broadcast", lambda et, data=None: captured.append((et, data)))

    resp = daemon.handle_view({"cmd": "view", "file": str(root / "b.md"), "new": True, "new_id": "tmp"})
    assert resp["queued"] is False and resp["via"] == "relay" and resp["delivered"] is True
    assert "切到该标签页查看" in resp["message"]
    assert captured and captured[0][0] == "cli_relay" and captured[0][1]["target"] == "tmp"
    assert daemon._web_pending["tmp"][0][1]["request_id"] == captured[0][1]["request_id"]


def test_sleeping_target_without_relay_queues_with_hint(daemon, tmp_path):
    root = _notes(tmp_path, "a")
    daemon._observers = {str(root): None}
    daemon.sleep_web_client("tmp", "/p/0/a.html")
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "target": "tmp"})
    assert resp["queued"] is True and resp["via"] == "queued" and resp["delivered"] is False
    assert "没有在线窗口可中转" in resp["message"]


def test_stale_sleeping_record_is_treated_as_closed(daemon, tmp_path):
    """超过有效期没有心跳的后台登记就是窗口已经没了：--new tmp 直接开新窗口，不再排队给幽灵。"""
    root = _notes(tmp_path, "a")
    daemon._observers = {str(root): None}
    daemon.sleep_web_client("tmp", "/p/0/a.html")
    daemon._web_sleeping["tmp"]["since"] = time.time() - WEB_SLEEP_MAX_SECONDS - 1
    resp = daemon.handle_view({"cmd": "view", "file": str(root / "a.md"), "new": True, "new_id": "tmp"})
    assert resp["new_client_id"] == "tmp" and "queued" not in resp
    assert "tmp" not in daemon._web_sleeping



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
            sleeping = {c["id"]: c["path"] for c in status["sleeping"]}
            if online.get("tmp") == "/p/0/b.html" and len(sleeping) == 1 and "tmp" not in sleeping:
                return sleeping
            return None
        sleeping = _wait_until(settled, timeout=10)
        assert sleeping, daemon.get_status()["data"]
        new_id, path = next(iter(sleeping.items()))
        assert new_id.startswith("nm-") and path == "/p/0/a.html"      # 旧窗口让出后换了自动 id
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
            sleeping = [c["id"] for c in status["sleeping"]]
            if len(online) == 1 and next(iter(online.values())) == "/p/0/b.html":
                ids = list(online) + sleeping
                if "tmp" in ids and len(ids) == 2:
                    return list(online), sleeping
            return None
        result = _wait_until(settled, timeout=10)
        assert result, daemon.get_status()["data"]
        online_ids, sleeping = result
        restored = online_ids[0]
        assert restored.startswith("nm-") and restored != "tmp"     # 恢复的页面让出
        assert sleeping == ["tmp"]                                   # 占用者（现在在后台）保留 tmp
        assert wsb.call(2, "Runtime.evaluate", {"expression": "window.name", "returnByValue": True})["result"]["value"] == restored
    finally:
        if wsb is not None:
            wsb.close()
        if ws is not None:
            ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()
