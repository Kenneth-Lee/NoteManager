"""Regression tests for the SSE connection leak.

Every NoteManager page opens a never-ending ``/api/events`` stream.  When the
same tab navigates again it keeps its ``client_id`` (stored in ``window.name``),
so the daemon must close the previous stream when the new page registers.
Otherwise the stale stream keeps one of the browser's six per-host connections
busy forever; after a few navigations the pool is full and the next page (even
its ``document``) queues for tens of seconds.
"""

import re
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notemanager.daemon import NoteManagerDaemon
from notemanager.web import (
    EventBroadcaster,
    WS_OP_CLOSE,
    WS_OP_PING,
    WS_OP_PONG,
    WS_OP_TEXT,
    broadcaster,
    ws_compute_accept,
    ws_encode_frame,
    ws_read_frame,
)


def _pair():
    """A socketpair plus an unbuffered wfile-like writer for the server side."""
    srv, cli = socket.socketpair()
    return srv, cli, srv.makefile("wb", 0)


def _closed(sock, timeout=2.0):
    """True when the peer closed the stream (EOF or reset) within *timeout*."""
    sock.settimeout(timeout)
    try:
        return sock.recv(1) == b""
    except OSError:
        return True


def _close(*sockets):
    for sock in sockets:
        try:
            sock.close()
        except Exception:
            pass


def test_add_client_closes_previous_stream_for_same_id():
    bus = EventBroadcaster()
    s1, c1, w1 = _pair()
    s2, c2, w2 = _pair()
    try:
        bus.add_client("nm-dup", w1, "/p/0/a.html")
        bus.add_client("nm-dup", w2, "/p/0/b.html")
        assert _closed(c1), "old SSE stream was not closed after re-registering"
        assert bus.get_client("nm-dup") is not None
    finally:
        _close(s1, s2, c1, c2)


def test_add_client_keeps_other_pages_open():
    bus = EventBroadcaster()
    s1, c1, w1 = _pair()
    s2, c2, w2 = _pair()
    try:
        bus.add_client("nm-a", w1, "/p/0/a.html")
        bus.add_client("nm-b", w2, "/p/0/b.html")
        assert bus.send_to("nm-a", "ping", {"ok": True})
        c1.settimeout(2.0)
        assert b"ping" in c1.recv(256)
        assert bus.send_to("nm-b", "ping", {"ok": True})
    finally:
        _close(s1, s2, c1, c2)


def test_daemon_register_closes_replaced_page():
    daemon = NoteManagerDaemon()
    daemon._main_id = "nm-tab"          # keep web_state.json untouched
    daemon._main_disconnected_since = None
    s1, c1, w1 = _pair()
    s2, c2, w2 = _pair()
    try:
        daemon.register_web_client(w1, "nm-tab", "/p/0/a.html")
        daemon.register_web_client(w2, "nm-tab", "/p/0/b.html")
        assert _closed(c1), "daemon kept the previous page's SSE stream open"
        assert broadcaster.get_client("nm-tab") is not None
    finally:
        daemon.unregister_web_client(w2)
        _close(s1, s2, c1, c2)


def test_bootstrap_closes_stream_on_pagehide():
    from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS

    assert "pagehide" in CLIENT_BOOTSTRAP_JS
    assert "openSocket" in CLIENT_BOOTSTRAP_JS
    assert "closeSocket" in CLIENT_BOOTSTRAP_JS
    assert "/api/ws" in CLIENT_BOOTSTRAP_JS
    assert "cli_view" in CLIENT_BOOTSTRAP_JS
    assert "handleCliView" in CLIENT_BOOTSTRAP_JS


def test_ws_framing_roundtrip_and_fragmentation():
    import io

    # RFC 6455 §1.3 test vector for Sec-WebSocket-Accept
    assert (
        ws_compute_accept("dGhlIHNhbXBsZSBub25jZQ==")
        == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
    )

    # Masked client -> server extended payload (>125 bytes)
    payload = ("你好 WebSocket! " * 30).encode("utf-8")
    frame = ws_encode_frame(payload, WS_OP_TEXT, mask_key=b"\x12\x34\x56\x78")
    op, decoded = ws_read_frame(io.BytesIO(frame))
    assert op == WS_OP_TEXT and decoded == payload

    # Fragmented text frames with an interleaved control Ping frame
    part1 = bytes([0x00 | WS_OP_TEXT, 3]) + b"hel"
    ping = ws_encode_frame(b"p", WS_OP_PING)
    part2 = bytes([0x80 | 0x0, 2]) + b"lo"
    ctrls = []
    stream = io.BytesIO(part1 + ping + part2)
    op, d = ws_read_frame(stream, on_control=lambda c_op, c_raw: ctrls.append((c_op, c_raw)))
    assert ctrls == [(WS_OP_PING, b"p")]
    assert (op, d) == (WS_OP_TEXT, b"hello")


def test_broadcaster_pinger_sends_ping_and_drops_timed_out_socket():
    import time

    bus = EventBroadcaster(ping_interval=0.05, ping_timeout=0.18)
    s1, c1, w1 = _pair()
    try:
        client = bus.add_client("nm-ping", w1, "/p/0/a.html", supports_ack=True)
        c1.settimeout(1.0)
        op, payload = ws_read_frame(c1.makefile("rb"))
        assert op == WS_OP_PING and payload == b""
        # Keep silent past ping_timeout -> pinger drops and shuts down the stream
        client.last_seen = time.time() - 1.0
        assert _closed(c1, timeout=1.5)
        assert bus.get_client("nm-ping") is None
    finally:
        _close(s1, c1)


def test_asset_version_is_stable_across_renders():
    from notemanager.renderer import template

    kwargs = dict(body="x", title="t", html_rel_path="index.html", home_href="/")
    v1 = re.search(r"notemanager\.js\?v=(\d+)", template.wrap_html(**kwargs)).group(1)
    v2 = re.search(r"notemanager\.js\?v=(\d+)", template.wrap_html(**kwargs)).group(1)
    assert v1 == v2, "asset version changed between two renders in one process"


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print("FAIL", name, "->", repr(exc))
    raise SystemExit(1 if failed else 0)
