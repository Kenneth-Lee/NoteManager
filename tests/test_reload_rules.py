"""页面“该不该整页刷新”的真链路回归测试（Chromium + 可控 SSE 服务器）。

平台脚本 ``web_client_js.py`` 的 ``handleInit`` 用**构建序号**判断页面是否过期：页面 Profile 的
``build_seq``（产出它的那次构建）对比 init 下发的 ``status.json`` ``build_seq``（工程最近一次
完成的构建），工程号更大才刷，且每个号只刷一次。这里锁住四件事：

1. 新产物与 status 同号时，哪怕 ``last_build`` 比页面产出时刻晚很多，也**不刷**——以前拿
   ``built_at`` 和 ``last_build`` 比时间，两者天然相差整个索引重建的耗时，每个页面打开都加载两遍，
   存盘后其它标签页一切回去就连刷两次。
2. 工程号更大（后台期间错过重建 / reload 拿到旧副本）时**刷一次**，刷新后同号不再刷。
3. 没有 ``build_seq`` 的旧产物保留原来的“后台期间有重建则回前台补刷”。
4. SSE 监听经登记表挂：后台标签页回前台换过 EventSource 之后，``build_complete`` 仍然生效
   （以前绑在加载时的对象上，切过一次标签页就再也收不到）。
"""

from __future__ import annotations

import http.server
import json
from notemanager.web import (
    WS_OP_CLOSE,
    ws_accept_handshake,
    ws_encode_event,
    ws_encode_frame,
    ws_read_frame,
)
import random
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from test_browser_editor_smoke import (
    CHROMIUM,
    _cdp_page_ws,
    _launch_cdp_chromium,
    _make_project,
)

pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")

PROJECT = "/tmp/nm-reload-rules-proj"


def _page_seq(html: str) -> int:
    m = re.search(r'id="nm-page-meta">(.*?)</script>', html, re.S)
    assert m, "page has no nm-page-meta"
    return int(json.loads(m.group(1)).get("build_seq") or 0)


class _ReloadServer:
    """产物页 + 可控 WebSocket：每次连接先推一条 init（内容可改），之后推测试点名的事件。"""

    def __init__(self, page: Path, init_payload: dict):
        import queue

        self.page_dir = page.parent
        self.page_name = page.name
        self.page_gets = 0
        self.init_payload = init_payload
        self.sse_conns: list[queue.Queue] = []
        self.lock = threading.Lock()
        srv = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=str(srv.page_dir), **k)

            def translate_path(self, path):
                if path.startswith("/p/0/"):
                    path = path[len("/p/0"):]
                return super().translate_path(path)

            def _csv(self, body: bytes = b"", status: int = 204):
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/api/ws"):
                    if not ws_accept_handshake(self):
                        return
                    q = queue.Queue()
                    with srv.lock:
                        srv.sse_conns.append(q)
                    write_lock = threading.Lock()

                    def send_frame(frame: bytes):
                        with write_lock:
                            self.wfile.write(frame)
                            self.wfile.flush()

                    stop = threading.Event()

                    def reader():
                        while not stop.is_set():
                            if ws_read_frame(self.rfile) is None:
                                stop.set()
                                q.put(None)
                                break

                    threading.Thread(target=reader, daemon=True).start()
                    try:
                        send_frame(ws_encode_event("init", srv.init_payload))
                        while not stop.is_set():
                            try:
                                item = q.get(timeout=0.5)
                            except queue.Empty:
                                continue
                            if item is None:
                                try:
                                    send_frame(ws_encode_frame(b"", WS_OP_CLOSE))
                                except Exception:
                                    pass
                                break
                            send_frame(item)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        stop.set()
                        with srv.lock:
                            if q in srv.sse_conns:
                                srv.sse_conns.remove(q)
                        self.close_connection = True
                    return
                if self.path.startswith("/nm-push"):
                    from urllib.parse import parse_qs, urlsplit
                    qs = parse_qs(urlsplit(self.path).query)
                    frame = ws_encode_event(qs["event"][0], json.loads(qs["data"][0]))
                    with srv.lock:
                        targets = list(srv.sse_conns)
                    for q in targets:
                        q.put(frame)
                    self._csv()
                    return
                if self.path.startswith("/nm-connections"):
                    with srv.lock:
                        n = len(srv.sse_conns)
                    self._csv(str(n).encode(), 200)
                    return
                if self.path.endswith("/" + srv.page_name):
                    srv.page_gets += 1
                super().do_GET()

            def log_message(self, *a):  # noqa: A002
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.port = self.httpd.server_port

    def disconnect_all(self):
        with self.lock:
            targets = list(self.sse_conns)
        for q in targets:
            q.put(None)

    def push(self, event: str, data: dict):
        from urllib.parse import quote
        import urllib.request
        url = f"http://127.0.0.1:{self.port}/nm-push?event={quote(event)}&data={quote(json.dumps(data))}"
        urllib.request.urlopen(url, timeout=5).read()

    def wait_page_gets(self, n: int, timeout: float = 8.0) -> bool:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.page_gets >= n:
                return True
            time.sleep(0.1)
        return False

    def close(self):
        with self.lock:
            for q in self.sse_conns:
                q.put(None)
        self.httpd.shutdown()
        self.httpd.server_close()


FAKE_VISIBILITY = """(function () {
  Object.defineProperty(document, 'hidden', {get: function () { return !!window.__nmHiddenFake; }, configurable: true});
  Object.defineProperty(document, 'visibilityState', {get: function () { return window.__nmHiddenFake ? 'hidden' : 'visible'; }, configurable: true});
  return true;
})()"""


def _eval(ws, expr: str):
    r = ws.call(99, "Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    return r.get("result", {}).get("result", {}).get("value")


def _simulate_reconnect(ws, server):
    """常驻 WebSocket 在切到后台时不断连；模拟 daemon 重启主动断开连接，客户端退避重连拿到新 init。"""
    _eval(ws, FAKE_VISIBILITY)
    _eval(ws, "window.__nmHiddenFake = true; document.dispatchEvent(new Event('visibilitychange')); 1")
    time.sleep(0.5)
    with server.lock:
        assert len(server.sse_conns) == 1, "隐藏标签页不应断开常驻 WebSocket 连接"
    _eval(ws, "window.__nmHiddenFake = false; document.dispatchEvent(new Event('visibilitychange')); 1")
    server.disconnect_all()


def _init_payload(seq, last_build_iso):
    return {
        "directories": [PROJECT],
        "details": {PROJECT: {"last_build": last_build_iso, "build_seq": seq, "file_count": 1}},
        "client_id": "nm-test",
    }


def _open(ws, server, first_load_expect: int):
    ws.call(1, "Page.enable")
    ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{server.port}/p/0/{server.page_name}"})
    ws.wait_event("Page.loadEventFired", timeout=30)
    assert server.wait_page_gets(first_load_expect), server.page_gets
    # 等 init 到达并处理完
    time.sleep(1.2)


def test_reload_by_build_seq_not_by_timestamp(tmp_path):
    ui = _make_project(tmp_path, "标题\n=====\n\n正文\n", ext=".rst")
    page = ui / "a.html"
    seq = _page_seq(page.read_text(encoding="utf-8"))
    assert seq > 0
    # last_build 比页面产出时刻晚一小时：旧规则（built_at 比 last_build）会把它当成旧产物连刷两遍
    future = (datetime.now() + timedelta(hours=1)).isoformat()
    server = _ReloadServer(page, _init_payload(seq, future))
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        _open(ws, server, 1)
        time.sleep(1.5)
        assert server.page_gets == 1, "同号的页面不该刷新，实际加载了 %d 次" % server.page_gets

        # 工程完成了更新一次构建（断连重连后追平）：重连 → 刷一次；刷新后同号 → 不再刷
        server.init_payload = _init_payload(seq + 1, future)
        _simulate_reconnect(ws, server)
        assert server.wait_page_gets(2), "工程号更大时应刷新一次，实际加载了 %d 次" % server.page_gets
        time.sleep(1.5)
        assert server.page_gets == 2, "刷新后同号不该再刷，实际加载了 %d 次" % server.page_gets

        # 换过 EventSource 之后 build_complete 仍然生效（监听经登记表重挂）
        time.sleep(0.5)
        server.push("build_complete", {"project": 0})
        assert server.wait_page_gets(3), "重连后 build_complete 应触发刷新，实际加载了 %d 次" % server.page_gets
    finally:
        if ws:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.close()


def test_build_complete_for_unaffected_page_does_not_reload(tmp_path):
    """后台新增/改动别的笔记时，当前页不在 affected_html 里就不整页刷新。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n正文\n", ext=".rst")
    page = ui / "a.html"
    seq = _page_seq(page.read_text(encoding="utf-8"))
    future = (datetime.now() + timedelta(hours=1)).isoformat()
    server = _ReloadServer(page, _init_payload(seq, future))
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        _open(ws, server, 1)
        server.push("build_complete", {
            "project": 0,
            "affected_html": ["other.html"],
        })
        time.sleep(1.5)
        assert server.page_gets == 1, "当前页不在 affected_html，不该刷新"

        server.push("build_complete", {
            "project": 0,
            "affected_html": [server.page_name],
        })
        assert server.wait_page_gets(2), "当前页在 affected_html，应刷新一次"
    finally:
        if ws:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.close()


def test_legacy_page_without_build_seq_keeps_background_refresh(tmp_path):
    ui = _make_project(tmp_path, "标题\n=====\n\n正文\n", ext=".rst")
    page = ui / "a.html"
    html = page.read_text(encoding="utf-8")
    html = re.sub(r',?\s*"build_seq": \d+', "", html, count=1)   # 它是 Profile 的最后一个键，连前面的逗号一起去掉
    page.write_text(html, encoding="utf-8")
    assert _page_seq(html) == 0
    future = (datetime.now() + timedelta(hours=1)).isoformat()
    payload = _init_payload(None, future)
    payload["details"][PROJECT].pop("build_seq")
    server = _ReloadServer(page, payload)
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        _open(ws, server, 1)
        time.sleep(1.0)
        assert server.page_gets == 1, "刚加载 5 秒内不该刷新，实际加载了 %d 次" % server.page_gets
        time.sleep(4.5)   # 超过“刚加载”窗口
        _simulate_reconnect(ws, server)
        assert server.wait_page_gets(2), "旧产物：后台期间有重建，回前台应刷新一次，实际加载了 %d 次" % server.page_gets
        time.sleep(1.5)
        assert server.page_gets == 2, "刷新后不该再刷第二遍，实际加载了 %d 次" % server.page_gets
    finally:
        if ws:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.close()

