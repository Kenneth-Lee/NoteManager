"""Web UI server for NoteManager daemon.

Serves a control panel, project HTML files, and per-window persistent WebSocket streams.
"""

import base64
import email.utils
import hashlib
import errno
import json
import notemanager
import logging
import os
import re
import socket
import struct
import sys
import urllib.parse
from html import escape as html_escape
import weakref
from http.server import HTTPServer, BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time

from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS
from notemanager.table_editor import (
    TableError,
    TableNotFound,
    TableUnsupported,
    TableWriteError,
    parse_table_document,
    serialize_table,
    serialize_table_document,
)
from notemanager import config_editor_page
from notemanager import __version__ as NOTEMANAGER_VERSION
from notemanager import config_store
from notemanager import i18n
from notemanager.links import TEMP_CODE_EXTS as _TEMP_CODE_EXTS, signature_ok
from notemanager.encoding import SourceDecodeError, read_source_text

logger = logging.getLogger(__name__)


# Errors that merely mean the browser dropped the connection (common when a
# client navigates away). They are expected on every disconnect and must
# not pollute daemon.log with scary tracebacks.
_EXPECTED_CONN_ERRORS = (ConnectionError, TimeoutError)

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WS_OP_CONT = 0x0
WS_OP_TEXT = 0x1
WS_OP_BIN = 0x2
WS_OP_CLOSE = 0x8
WS_OP_PING = 0x9
WS_OP_PONG = 0xA

WEB_WS_PING_SECONDS = 25.0
WEB_WS_TIMEOUT_SECONDS = 60.0


def _shutdown_stream(wfile, *, close_socket: bool = False) -> None:
    """Best-effort shutdown of one browser connection socket.

    During normal live replacement only ``shutdown(SHUT_RDWR)`` is called so the
    owning handler thread can still finish closing ``wfile`` cleanly.  During
    daemon process exit on Windows (``close_socket=True``), ``sock.close()`` is
    also called because Winsock may otherwise keep ``recv()`` blocked until
    ``closesocket()`` runs.
    """
    sock = getattr(wfile, "_sock", None) or getattr(getattr(wfile, "raw", None), "_sock", None)
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    if close_socket:
        try:
            sock.close()
        except OSError:
            pass


def ws_compute_accept(sec_key: str) -> str:
    """Compute RFC 6455 Sec-WebSocket-Accept header value."""
    digest = hashlib.sha1((sec_key.strip() + _WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def ws_accept_handshake(handler) -> bool:
    """Validate and complete an HTTP/1.1 -> WebSocket upgrade handshake."""
    upgrade = (handler.headers.get("Upgrade") or "").strip().lower()
    sec_key = (handler.headers.get("Sec-WebSocket-Key") or "").strip()
    if upgrade != "websocket" or not sec_key:
        handler.send_response(426, "Upgrade Required")
        handler.send_header("Upgrade", "websocket")
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return False
    accept = ws_compute_accept(sec_key)
    raw = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n"
        "\r\n"
    ).encode("ascii")
    handler.wfile.write(raw)
    handler.wfile.flush()
    return True


def ws_encode_frame(
    payload: bytes, opcode: int = WS_OP_TEXT, *, mask_key: bytes | None = None
) -> bytes:
    """Encode a single FIN=1 RFC 6455 WebSocket frame."""
    first = 0x80 | (opcode & 0x0F)
    mask_bit = 0x80 if mask_key else 0x00
    length = len(payload)
    if length < 126:
        head = bytes([first, mask_bit | length])
    elif length < 65536:
        head = struct.pack("!BBH", first, mask_bit | 126, length)
    else:
        head = struct.pack("!BBQ", first, mask_bit | 127, length)
    if mask_key:
        masked = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return head + mask_key[:4] + masked
    return head + payload


def ws_encode_event(event_type: str, data: dict | None = None) -> bytes:
    """Encode a server-pushed JSON event into a WebSocket text frame."""
    body = json.dumps(
        {"event": event_type, "data": data if data is not None else {}},
        ensure_ascii=False,
    ).encode("utf-8")
    return ws_encode_frame(body, WS_OP_TEXT)


def _ws_read_exact(rfile, n: int) -> bytes | None:
    if n == 0:
        return b""
    chunks = []
    rem = n
    while rem > 0:
        try:
            chunk = rfile.read(rem)
        except Exception:
            return None
        if not chunk:
            return None
        chunks.append(chunk)
        rem -= len(chunk)
    return b"".join(chunks) if len(chunks) > 1 else chunks[0]


def ws_read_frame(
    rfile,
    max_bytes: int = 4 * 1024 * 1024,
    *,
    on_control=None,
) -> tuple[int, bytes] | None:
    """Read one complete RFC 6455 message (assembling fragments if needed).

    Control frames (close/ping/pong) may arrive mid-fragment per RFC 6455 §5.4:
    when mid-fragment, ping/pong are delivered to *on_control* (if provided)
    without discarding accumulated fragment state, while close returns at once.
    """
    frag_opcode: int | None = None
    frag_parts: list[bytes] = []
    frag_total = 0

    while True:
        hdr = _ws_read_exact(rfile, 2)
        if hdr is None:
            return None
        b0, b1 = hdr[0], hdr[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        if length == 126:
            ext = _ws_read_exact(rfile, 2)
            if ext is None:
                return None
            length = struct.unpack("!H", ext)[0]
        elif length == 127:
            ext = _ws_read_exact(rfile, 8)
            if ext is None:
                return None
            length = struct.unpack("!Q", ext)[0]
        if length > max_bytes or (frag_total + length) > max_bytes:
            return None
        mask_key = _ws_read_exact(rfile, 4) if masked else None
        if masked and mask_key is None:
            return None
        raw = _ws_read_exact(rfile, length)
        if raw is None:
            return None
        if mask_key:
            raw = bytes(b ^ mask_key[i & 3] for i, b in enumerate(raw))

        if opcode >= 0x8:
            if frag_opcode is not None and opcode != WS_OP_CLOSE:
                if on_control is not None:
                    on_control(opcode, raw)
                continue
            return opcode, raw
        if opcode == WS_OP_CONT:
            if frag_opcode is None:
                return None
            frag_parts.append(raw)
            frag_total += len(raw)
            if fin:
                return frag_opcode, b"".join(frag_parts)
        else:
            if fin:
                return opcode, raw
            frag_opcode = opcode
            frag_parts = [raw]
            frag_total = len(raw)


class WebClient:
    """One connected browser window (WebSocket connection) plus routing metadata."""

    __slots__ = (
        "id",
        "wfile",
        "tab_token",
        "path",
        "project",
        "connected_at",
        "last_active",
        "last_seen",
        "last_ping_sent",
        "dirty",
        "supports_ack",
        "write_lock",
    )

    def __init__(
        self,
        client_id: str,
        wfile,
        path: str,
        project: int | None,
        now: float,
        dirty: bool = False,
        *,
        tab_token: str = "",
        supports_ack: bool = False,
    ):
        self.id = client_id
        self.wfile = wfile
        self.tab_token = str(tab_token or "")
        self.path = path or "/"
        self.project = project
        self.connected_at = now
        self.last_active = now
        self.last_seen = now
        self.last_ping_sent = now
        self.dirty = bool(dirty)   # 源码有未保存修改：复用窗口时跳过（docs/窗口管理设计.md）
        self.supports_ack = bool(supports_ack)
        self.write_lock = threading.Lock()


class EventBroadcaster:
    """Manages persistent WebSocket window connections and event delivery."""

    def __init__(
        self,
        *,
        ping_interval: float = WEB_WS_PING_SECONDS,
        ping_timeout: float = WEB_WS_TIMEOUT_SECONDS,
    ):
        self._clients: dict[str, WebClient] = {}
        self._lock = threading.Lock()
        self.ping_interval = ping_interval
        self.ping_timeout = ping_timeout
        self._pinger_started = False

    def _ensure_pinger_locked(self) -> None:
        if self._pinger_started:
            return
        self._pinger_started = True
        threading.Thread(
            target=self._ping_loop, name="nm-ws-pinger", daemon=True
        ).start()

    def _ping_loop(self) -> None:
        ping_frame = ws_encode_frame(b"", WS_OP_PING)
        while True:
            step = min(5.0, max(0.05, self.ping_interval / 2.0))
            time.sleep(step)
            now = time.time()
            with self._lock:
                live = [c for c in self._clients.values() if c.supports_ack]
            for client in live:
                if now - client.last_seen >= self.ping_timeout:
                    self.drop_client(client.id, client)
                elif now - client.last_ping_sent >= self.ping_interval:
                    client.last_ping_sent = now
                    self.send_raw(client, ping_frame)

    def add_client(
        self,
        client_id: str,
        wfile,
        path: str = "/",
        project: int | None = None,
        dirty: bool = False,
        *,
        tab_token: str = "",
        supports_ack: bool = False,
    ) -> WebClient:
        """Register a window, replacing any previous connection with the same id."""
        now = time.time()
        client = WebClient(
            client_id,
            wfile,
            path,
            project,
            now,
            dirty,
            tab_token=tab_token,
            supports_ack=supports_ack,
        )
        replaced = None
        with self._lock:
            existing = self._clients.get(client_id)
            if existing is not None and existing.wfile is not wfile:
                replaced = existing
            self._clients[client_id] = client
            if supports_ack:
                self._ensure_pinger_locked()
        if replaced is not None:
            _shutdown_stream(replaced.wfile)
        return client

    def rename_client(self, old_id: str, new_id: str) -> WebClient | None:
        """Move an online connection from *old_id* to *new_id* in place."""
        with self._lock:
            client = self._clients.get(old_id)
            if client is None:
                return None
            self._clients.pop(old_id, None)
            client.id = new_id
            self._clients[new_id] = client
            return client

    def drop_client(
        self, client_id: str, expected: WebClient | None = None
    ) -> bool:
        """Remove and shut down *client_id* (only when matching *expected* if given)."""
        target = None
        with self._lock:
            cur = self._clients.get(client_id)
            if cur is not None and (expected is None or cur is expected):
                target = self._clients.pop(client_id, None)
        if target is not None:
            _shutdown_stream(target.wfile)
            return True
        return False

    def close_all(self) -> None:
        """Disconnect all active WebSocket tabs promptly on daemon shutdown."""
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        if not clients:
            return
        close_frame = ws_encode_frame(b"", WS_OP_CLOSE)
        force_close_sock = os.name == "nt"
        for client in clients:
            try:
                self.send_raw(client, close_frame)
            except Exception:
                pass
            _shutdown_stream(client.wfile, close_socket=force_close_sock)

    def remove_client(self, wfile) -> WebClient | None:
        """Remove the client owning *wfile*. Old takeover connections are ignored."""
        with self._lock:
            for client_id, client in list(self._clients.items()):
                if client.wfile is wfile:
                    del self._clients[client_id]
                    return client
        return None

    def get_client(self, client_id: str) -> WebClient | None:
        with self._lock:
            return self._clients.get(client_id)

    def get_client_by_wfile(self, wfile) -> WebClient | None:
        with self._lock:
            for client in self._clients.values():
                if client.wfile is wfile:
                    return client
        return None

    def list_clients(self) -> list[WebClient]:
        with self._lock:
            return list(self._clients.values())

    def has_clients(self) -> bool:
        """Whether any WebSocket window is currently connected."""
        with self._lock:
            return bool(self._clients)

    def mark_seen(self, client_id: str, when: float | None = None) -> None:
        with self._lock:
            client = self._clients.get(client_id)
            if client is not None:
                client.last_seen = time.time() if when is None else when

    def touch(
        self, client_id: str, when: float | None = None, dirty: bool | None = None
    ) -> bool:
        with self._lock:
            client = self._clients.get(client_id)
            if not client:
                return False
            ts = time.time() if when is None else when
            client.last_active = ts
            client.last_seen = ts
            if dirty is not None:
                client.dirty = bool(dirty)
            return True

    def set_dirty(self, client_id: str, dirty: bool) -> bool:
        with self._lock:
            client = self._clients.get(client_id)
            if not client:
                return False
            client.dirty = bool(dirty)
            client.last_seen = time.time()
            return True

    def send_raw(self, client: WebClient, frame: bytes) -> bool:
        """Write a pre-encoded WebSocket frame to *client* outside the registry lock."""
        try:
            with client.write_lock:
                client.wfile.write(frame)
                client.wfile.flush()
            return True
        except Exception:
            self.drop_client(client.id, client)
            return False

    def send_to(
        self,
        client_id: str,
        event_type: str,
        data: dict | None = None,
        *,
        touch_active: bool = True,
    ) -> bool:
        """Send one JSON event frame to a single window. Returns True when written."""
        frame = ws_encode_event(event_type, data)
        with self._lock:
            client = self._clients.get(client_id)
        if client is None:
            return False
        if not self.send_raw(client, frame):
            return False
        if touch_active:
            now = time.time()
            client.last_active = now
            client.last_seen = now
        return True

    def broadcast(self, event_type: str, data: dict | None = None) -> None:
        """Send a JSON event frame to all connected windows."""
        frame = ws_encode_event(event_type, data)
        with self._lock:
            clients = list(self._clients.values())
        for client in clients:
            self.send_raw(client, frame)


# Global broadcaster instance
broadcaster = EventBroadcaster()


def _parse_multipart_form(content_type: str, body: bytes, *, lang: str | None = None) -> dict:
    """解析 multipart/form-data，字段名为 str，文件字段为 (bytes, filename, content_type)。"""
    m = re.search(r"boundary=([^;\s]+)", content_type, re.I)
    if not m:
        raise ValueError(i18n.t("web.err.multipart_boundary", lang=lang))
    boundary = m.group(1).strip().strip('"').encode("ascii")
    delim = b"--" + boundary
    parts = body.split(delim)
    out: dict = {}
    for raw in parts:
        chunk = raw.strip()
        if not chunk or chunk == b"--":
            continue
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        sep = chunk.find(b"\r\n\r\n")
        if sep < 0:
            continue
        headers_blob = chunk[:sep].decode("latin-1", errors="replace")
        content = chunk[sep + 4 :]
        if content.endswith(b"\r\n"):
            content = content[:-2]
        cd_line = ""
        ct_part = "application/octet-stream"
        for line in headers_blob.split("\r\n"):
            ll = line.lower()
            if ll.startswith("content-disposition:"):
                cd_line = line
            elif ll.startswith("content-type:"):
                ct_part = line.split(":", 1)[1].strip()
        if not cd_line:
            continue
        nm = re.search(r'name="([^"]+)"', cd_line)
        if not nm:
            continue
        name = nm.group(1)
        fn_m = re.search(r'filename="([^"]*)"', cd_line)
        if fn_m:
            out[name] = (content, fn_m.group(1), ct_part)
        else:
            try:
                out[name] = content.decode("utf-8")
            except UnicodeDecodeError:
                out[name] = content.decode("latin-1", errors="replace")
    return out


class WebHandler(BaseHTTPRequestHandler):
    """HTTP handler for control panel, project files, and SSE."""

    daemon_ref = None  # Set by daemon at startup

    def log_message(self, format, *args):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "":
            self._serve_panel()
        elif path == "/config":
            self._serve_config_editor()
        elif path == "/favicon.ico":
            self._serve_favicon()
        elif path == "/api/ws":
            self._handle_ws()
        elif path.startswith("/api/"):
            self._handle_api_get(path)
        elif path.startswith("/console/"):
            self._serve_console_asset(path[len("/console/"):])
            return
        elif path == "/help" or path.startswith("/help/"):
            self._serve_help_file(path)
        elif path == "/temp" or path == "/temp/":
            self._serve_temp_index()
        elif path.startswith("/temp/"):
            if path == "/temp/open":
                self._serve_temp_open(parsed.query)
            elif path == "/temp/asset":
                self._serve_temp_asset(parsed.query)
            elif path == "/temp/check":
                self._serve_temp_check(parsed.query)
            else:
                self._serve_temp_file(path)
        elif path.startswith("/p/"):
            self._serve_project_file(path)
        else:
            self._send_error(404, "Not Found")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not path.startswith("/api/"):
            self._send_error(404, "Not Found")
            return
        if not self._origin_allowed():
            self._send_error(403, "Forbidden")
            return
        ctype = self.headers.get("Content-Type", "")
        if path == "/api/appearance_bg":
            # 原始字节（不是 JSON）：读完请求体就必须在这里回应并返回，不能落到下面按 JSON 再读一次
            # ——那会在空流上按 Content-Length 阻塞等数据，客户端等响应，双方死等
            length = int(self.headers.get("Content-Length", 0) or 0)
            resp = self.daemon_ref.save_appearance_bg(self.rfile.read(length) if length else b"", ctype)
            self._send_json(resp)
            return
        elif path == "/api/appearance_bg_delete":
            self._send_json(self.daemon_ref.delete_appearance_bg())
            return
        elif path == "/api/paste_image" and "multipart/form-data" in ctype.lower():
            self._handle_paste_image_post(ctype)
            return
        if path == "/api/import_asset" and "multipart/form-data" in ctype.lower():
            self._handle_import_asset_post(ctype)
            return
        self._handle_api_post(path)

    def _origin_allowed(self) -> bool:
        """Reject cross-origin SSE clients (they could hijack the main page)."""
        origin = self.headers.get("Origin")
        if not origin:
            return True
        if origin == "null":
            return False
        host = self.headers.get("Host")
        if not host:
            return False
        try:
            return urllib.parse.urlparse(origin).netloc.lower() == host.lower()
        except ValueError:
            return False

    def _ws_request_path(self, params: dict) -> str:
        """Page path sent by the client, falling back to the Referer header."""
        path = (params.get("path") or [""])[0]
        if path:
            return path
        referer = self.headers.get("Referer") or ""
        if referer:
            try:
                return urllib.parse.urlparse(referer).path or "/"
            except ValueError:
                pass
        return "/"

    def _handle_ws(self):
        """Handle persistent per-window WebSocket connection."""
        if not self._origin_allowed():
            self._send_error(403, "Forbidden")
            return
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
        client_id = (params.get("client_id") or [""])[0]
        id_source = (params.get("src") or ["random"])[0]
        tab_token = (params.get("tab") or [""])[0]
        path = self._ws_request_path(params)
        dirty = (params.get("dirty") or ["0"])[0] in ("1", "true")

        if not ws_accept_handshake(self):
            return

        info = self.daemon_ref.register_web_client(
            self.wfile,
            client_id,
            path,
            dirty=dirty,
            id_source=id_source,
            tab_token=tab_token,
            supports_ack=True,
        )
        assigned_id = str(info.get("client_id") or client_id)
        pending = info.pop("pending", None) or []
        post_sends = info.pop("post_sends", None) or []
        for fn in post_sends:
            try:
                fn()
            except Exception:
                pass

        try:
            status = self.daemon_ref.get_status()
            data = dict(status.get("data", {}))
            data.update(info)
            client = broadcaster.get_client_by_wfile(self.wfile)
            if client is not None:
                if not broadcaster.send_raw(client, ws_encode_event("init", data)):
                    return
                for event_type, payload in pending:
                    if not broadcaster.send_raw(
                        client, ws_encode_event(event_type, payload)
                    ):
                        return

            def _on_ctrl(ctrl_op: int, ctrl_raw: bytes) -> None:
                c = broadcaster.get_client_by_wfile(self.wfile)
                cid = c.id if c is not None else assigned_id
                broadcaster.mark_seen(cid)
                if ctrl_op == WS_OP_PING and c is not None:
                    broadcaster.send_raw(
                        c, ws_encode_frame(ctrl_raw[:125], WS_OP_PONG)
                    )

            while True:
                frame = ws_read_frame(self.rfile, on_control=_on_ctrl)
                if frame is None:
                    break
                opcode, raw = frame
                client = broadcaster.get_client_by_wfile(self.wfile)
                cur_id = client.id if client is not None else assigned_id
                broadcaster.mark_seen(cur_id)
                if opcode == WS_OP_CLOSE:
                    if client is not None:
                        broadcaster.send_raw(
                            client, ws_encode_frame(b"", WS_OP_CLOSE)
                        )
                    break
                if opcode == WS_OP_PING:
                    if client is not None:
                        broadcaster.send_raw(
                            client, ws_encode_frame(raw[:125], WS_OP_PONG)
                        )
                    continue
                if opcode == WS_OP_PONG:
                    continue
                if opcode == WS_OP_TEXT:
                    try:
                        msg = json.loads(raw.decode("utf-8"))
                    except Exception:
                        continue
                    if not isinstance(msg, dict):
                        continue
                    mtype = msg.get("type")
                    if mtype == "ack":
                        self.daemon_ref.ack_web_client(
                            cur_id, str(msg.get("request_id") or "")
                        )
                    elif mtype == "active":
                        self.daemon_ref.touch_web_client(
                            cur_id,
                            dirty=(
                                bool(msg.get("dirty")) if "dirty" in msg else None
                            ),
                        )
                    elif mtype == "dirty":
                        self.daemon_ref.set_web_client_dirty(
                            cur_id, bool(msg.get("dirty"))
                        )
        finally:
            self.daemon_ref.unregister_web_client(self.wfile)
            _shutdown_stream(self.wfile)
            self.close_connection = True

    def _serve_favicon(self):
        """Serve the packaged NoteManager icon for browser bookmarks/tabs."""
        asset = Path(__file__).resolve().parent / "assets" / "notemanager.ico"
        if not asset.is_file():
            self._send_error(404, "Not Found")
            return
        self._send_file(asset)

    def _serve_panel(self):
        """Serve the control panel HTML."""
        html = _render_panel(self.daemon_ref, lang=self._current_language())
        self._send_html(html)

    def _serve_config_editor(self):
        """Serve the raw config.json editor page."""
        self._send_html(_render_config_editor())


    def _handle_api_get(self, path):
        if path == "/api/status":
            resp = self.daemon_ref.get_status()
        elif path == "/api/index/search":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            project = (params.get("project") or [""])[0]
            query = (params.get("q") or [""])[0]
            scope = (params.get("scope") or [""])[0]
            try:
                limit = int((params.get("limit") or ["200"])[0])
            except ValueError:
                limit = 200
            resp = self.daemon_ref.index_search(project, query, limit=limit, scope=scope)
        elif path == "/api/search_cache":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            sid = (params.get("sid") or [""])[0]
            if hasattr(self.daemon_ref, "get_search_cache"):
                resp = self.daemon_ref.get_search_cache(sid)
            else:
                resp = {"ok": False}
        elif path == "/api/index/relations":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            project = (params.get("project") or [""])[0]
            page_path = (params.get("path") or [""])[0]
            resp = self.daemon_ref.index_relations(project, page_path)
        elif path == "/api/list":
            resp = self.daemon_ref.list_directories()
        elif path.startswith("/api/quickfix/"):
            qid = urllib.parse.unquote(path[len("/api/quickfix/"):])
            lst = self.daemon_ref.get_quickfix_list(qid)
            if lst is None:
                self._send_json(
                    {"ok": False, "error": i18n.t("web.err.quickfix_missing", lang=self._current_language(), qid=qid)},
                    status=404,
                )
                return
            resp = {"ok": True, **lst}
        elif path == "/api/appearance_sample":
            resp = self.daemon_ref.appearance_sample_url()
        elif path == "/api/appearance_bg_info":
            bg = self.daemon_ref.appearance_bg_path()
            resp = {"ok": True, "exists": bg is not None,
                    "url": (f"/api/appearance_bg?v={int(bg.stat().st_mtime)}" if bg is not None else "")}
        elif path == "/api/appearance_bg":
            bg = self.daemon_ref.appearance_bg_path()
            if bg is None:
                self._send_error(404, i18n.t("web.err.no_bg_image", lang=self._current_language()))
                return
            self._send_file(bg)
            return
        elif path == "/api/ping":
            # 页面里的 :nmr start -r 之后轮询 daemon 是否回来（HEAD 不被支持，GET 要一个最小的）
            resp = {"ok": True, "version": NOTEMANAGER_VERSION}
        elif path == "/api/config_file":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            source = (params.get("source") or [""])[0]
            resp = self.daemon_ref.get_config_file(source)
        elif path == "/api/logs":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            try:
                lines = int((params.get("lines") or ["300"])[0])
            except ValueError:
                lines = 300
            resp = self.daemon_ref.get_log_tail(lines)
        elif path == "/api/export_progress":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            resp = self.daemon_ref.export_progress((params.get("project") or [""])[0])
        elif path == "/api/add_progress":
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=True)
            try:
                job_id = int((params.get("job_id") or [""])[0])
                since = int((params.get("since") or ["0"])[0])
            except ValueError:
                resp = {"ok": False, "error": i18n.t("web.err.bad_job_id", lang=self._current_language())}
            else:
                resp = self.daemon_ref.handle_add_progress(
                    {"job_id": job_id, "since": since}
                )
        else:
            self._send_error(404, "Unknown API endpoint")
            return
        self._send_json(resp)

    def _handle_api_post(self, path):
        lang = self._current_language()
        bad_proj_err = lambda: i18n.t("web.err.bad_project_id", lang=lang)
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length > 0 else b"{}"
            data = json.loads(body) if body else {}
        except (json.JSONDecodeError, ValueError):
            data = {}

        if path == "/api/quickfix/targets":
            resp = self.daemon_ref.handle_quickfix({
                "op": "resolve", "paths": data.get("paths") or [], "project": data.get("project", -1),
                "id": data.get("id", ""), "base": data.get("base", ""),
                "records": data.get("records") or []})
        elif path == "/api/quickfix/register":
            resp = self.daemon_ref.handle_quickfix({"op": "register", "text": data.get("text", "")})
        elif path == "/api/quickfix/temp_url":
            resp = self.daemon_ref.handle_quickfix({"op": "temp_url", "file": data.get("file", "")})
        elif path == "/api/cli":
            resp = self.daemon_ref.handle_cli({"argv": data.get("argv") or [], "client_id": data.get("client_id", ""),
                                               "cwd": data.get("cwd", "")})
        elif path == "/api/cli_kill":
            resp = self.daemon_ref.handle_cli_kill({"job": data.get("job", 0)})
        elif path == "/api/add":
            directory = data.get("directory", "")
            resp = self.daemon_ref.add_directory(directory)
        elif path == "/api/add_async":
            directory = data.get("directory", "")
            resp = self.daemon_ref.handle_add_with_progress({"directory": directory})
        elif path == "/api/remove":
            directory = data.get("directory", "")
            resp = self.daemon_ref.remove_directory(directory)
        elif path == "/api/stop":
            resp = self.daemon_ref.stop()
        elif path == "/api/rebuild":
            directory = data.get("directory", "")
            resp = self.daemon_ref.rebuild_directory(directory, full=bool(data.get("full")))
        elif path == "/api/convert_note":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            to = str(data.get("to") or "md")
            if to not in ("md", "rst"):
                self._send_json({"ok": False, "error": i18n.t("web.err.convert_to", lang=lang)})
                return
            try:
                blob, fname, report = self.daemon_ref.convert_note_zip(
                    pj, str(data.get("source_rel") or ""), to,
                    links="inline" if data.get("links") == "inline" else "foot",
                    keep_docinfo=bool(data.get("keep_docinfo")),
                    static_images=str(data.get("static_images") or "auto"),
                )
            except (ValueError, FileNotFoundError) as e:
                self._send_json({"ok": False, "error": str(e)})
                return
            except Exception as e:
                logger.warning("转换笔记失败: %s", e, exc_info=True)
                self._send_json({"ok": False, "error": str(e)})
                return
            # 报告是中文，放响应头要百分号编码（HTTP 头只能是 latin-1）
            self._send_zip(blob, fname, extra_headers={"X-NM-Convert-Report": urllib.parse.quote(report or "", safe="")})
            return
        elif path == "/api/export_zip":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            try:
                blob, fname = self.daemon_ref.export_project_mobile_zip(pj)
            except FileNotFoundError as e:
                self._send_json({"ok": False, "error": str(e)})
                return
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)})
                return
            self._send_zip(blob, fname)
            return
        elif path == "/api/default":
            resp = self.daemon_ref.handle_default(data)
        elif path == "/api/temp_template_image":
            resp = self.daemon_ref.create_temp_template_image(
                str(data.get("temp_key", "")),
                str(data.get("kind", "png")),
            )
        elif path == "/api/template_image":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.create_template_image(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("kind", "png")),
            )
        elif path == "/api/open_editor":
            resp = self.daemon_ref.open_editor(data)
        elif path == "/api/open_temp_asset":
            resp = self.daemon_ref.open_temp_asset(data)
        elif path == "/api/open_asset":
            resp = self.daemon_ref.open_asset(data)
        elif path == "/api/config_reload":
            resp = self.daemon_ref.reload_config()
        elif path == "/api/config_file":
            resp = self.daemon_ref.save_config_text(
                data.get("text", ""),
                data.get("base_sha256") or None,
                bool(data.get("force")),
            )
            if resp.get("conflict"):
                status = 409
            elif not resp.get("ok"):
                status = 400
            else:
                status = 200
            self._send_json(resp, status=status)
            return
        elif path == "/api/table_parse":
            try:
                result = parse_table_document(
                    str(data.get("content", "")),
                    int(data.get("line", 0)),
                    str(data.get("ext", "")),
                )
            except TableUnsupported as e:
                resp = {
                    "ok": False,
                    "status": "unsupported",
                    "error": str(e),
                    "location": getattr(e, "location", None),
                }
            except TableNotFound as e:
                resp = {"ok": False, "status": "not_found", "error": str(e)}
            except (TableError, TypeError, ValueError) as e:
                resp = {"ok": False, "status": "error", "error": str(e)}
            else:
                resp = {"ok": True, **result}
        elif path == "/api/table_serialize":
            payload = data.get("document") if isinstance(data, dict) and isinstance(data.get("document"), dict) else data
            try:
                result = serialize_table_document(payload)
            except TableWriteError as e:
                resp = {"ok": False, "error": str(e), "issues": e.issues}
            except (TableError, TypeError, ValueError) as e:
                resp = {"ok": False, "error": str(e)}
            else:
                resp = {"ok": True, **result}
        elif path == "/api/write_file":
            # Vim 的 :w {file}：写编辑器缓冲区到任意文件（路径由 daemon 解析，~ 展开、相对工程根）
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.write_text_file(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("path", "")),
                str(data.get("content", "")),
                bool(data.get("overwrite")),
            )
            if resp.get("same_file"):
                self._send_json(resp)
                return
        elif path == "/api/to":
            resp = self.daemon_ref.resolve_to(str(data.get("target", "")))
        elif path == "/api/temp_cleanup":
            mode = str(data.get("mode", ""))
            if mode == "key":
                resp = self.daemon_ref.clean_temp_views("key", key=str(data.get("key", "")))
            else:
                resp = self.daemon_ref.clean_temp_views(
                    mode, pattern=str(data.get("pattern", ""))
                )
        elif path == "/api/temp_close":
            self.daemon_ref.mark_temp_closed(
                str(data.get("key", "")), str(data.get("open_id", ""))
            )
            resp = {"ok": True}
        elif path == "/api/save_temp_source":
            resp = self.daemon_ref.save_temp_source(
                str(data.get("temp_key", "")),
                str(data.get("content", "")),
            )
        elif path == "/api/save_source":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.save_managed_source(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("content", "")),
            )
        elif path == "/api/create_note":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.create_note_same_dir(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("filename", "")),
                str(data.get("source_ext", ".md")),
            )
        elif path == "/api/create_note_in_dir":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.create_note_in_dir(
                pj,
                str(data.get("dir_rel_path", "")),
                str(data.get("filename", "")),
                str(data.get("source_ext", ".md")),
            )
        elif path == "/api/note_delete_info":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.note_delete_info(
                pj,
                str(data.get("source_rel_path", "")),
            )
        elif path == "/api/rename_note":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.rename_managed_source(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("new_name", "")),
            )
        elif path == "/api/delete_note":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.delete_managed_source(
                pj,
                str(data.get("source_rel_path", "")),
                bool(data.get("delete_assets")),
            )
        elif path == "/api/save_svg_asset":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.save_svg_asset(
                pj,
                str(data.get("svg_rel_path", "")),
                str(data.get("svg", "")),
            )
        elif path == "/api/save_annotation":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.save_annotation(
                pj,
                str(data.get("image_rel_path", "")),
                str(data.get("svg", "")),
            )
        elif path == "/api/set_image_width":
            try:
                pj = int(data.get("project", -1))
                width = int(data.get("width", 0))
                occurrence = int(data.get("occurrence", 0))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": i18n.t("web.err.invalid_params", lang=lang)})
                return
            resp = self.daemon_ref.set_image_width(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("image_rel_path", "")),
                width,
                occurrence,
            )
        elif path == "/api/delete_image_reference":
            try:
                pj = int(data.get("project", -1))
                occurrence = int(data.get("occurrence", 0))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": i18n.t("web.err.invalid_params", lang=lang)})
                return
            resp = self.daemon_ref.remove_image_reference(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("image_rel_path", "")),
                occurrence,
                bool(data.get("delete_asset")),
            )
        elif path == "/api/export_annotated_svg":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.export_annotated_svg(
                pj,
                str(data.get("image_rel_path", "")),
                str(data.get("svg", "")),
                bool(data.get("delete_originals")),
            )
        elif path == "/api/import_url":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.import_asset_from_url(
                pj,
                str(data.get("source_rel_path", "")),
                str(data.get("url", "")),
            )
        elif path == "/api/list_assets":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.list_assets(pj)
        elif path == "/api/trash_assets":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            paths = data.get("paths")
            if not isinstance(paths, list):
                paths = []
            resp = self.daemon_ref.trash_orphan_assets(
                pj, paths, allow_referenced=True
            )
        elif path == "/api/orphan_assets":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.list_orphan_assets(pj)
        elif path == "/api/trash_orphans":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            paths = data.get("paths")
            if not isinstance(paths, list):
                paths = []
            resp = self.daemon_ref.trash_orphan_assets(pj, paths)
        elif path == "/api/trash_list":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.list_trash(pj)
        elif path == "/api/trash_restore":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            resp = self.daemon_ref.restore_trash(
                pj,
                str(data.get("trash_id", "")),
            )
        elif path == "/api/grep_start":
            try:
                pj = int(data.get("project", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": bad_proj_err()})
                return
            query = str(data.get("query", ""))
            filters = data.get("filters")
            if not isinstance(filters, list):
                filters = []
            scope = str(data.get("scope", "") or "")
            search_type = str(data.get("type", "grep") or "grep")
            resp = self.daemon_ref.start_grep_search(
                pj, query, filters, scope=scope, search_type=search_type
            )
        elif path == "/api/grep_status":
            try:
                jid = int(data.get("job_id", -1))
                since = int(data.get("since", 0))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": i18n.t("web.err.bad_args", lang=lang)})
                return
            resp = self.daemon_ref.get_grep_status(jid, since)
        elif path == "/api/grep_cancel":
            try:
                jid = int(data.get("job_id", -1))
            except (TypeError, ValueError):
                self._send_json({"ok": False, "error": i18n.t("web.err.bad_args", lang=lang)})
                return
            resp = self.daemon_ref.cancel_grep_search(jid)
        else:
            self._send_error(404, "Unknown API endpoint")
            return
        self._send_json(resp)

    def _handle_paste_image_post(self, content_type: str):
        lang = self._current_language()
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length > 0 else b""
            fields = _parse_multipart_form(content_type, body, lang=lang)
        except (ValueError, OSError) as e:
            self._send_json({"ok": False, "error": str(e)})
            return
        try:
            project = int(fields.get("project", -1))
        except (TypeError, ValueError):
            self._send_json({"ok": False, "error": i18n.t("web.err.bad_project_id", lang=lang)})
            return
        rel = str(fields.get("source_rel_path", ""))
        file_entry = fields.get("file")
        if not isinstance(file_entry, tuple) or len(file_entry) != 3:
            self._send_json({"ok": False, "error": i18n.t("web.err.missing_file_field", lang=lang)})
            return
        raw, _filename, ct = file_entry
        if not isinstance(raw, bytes):
            self._send_json({"ok": False, "error": i18n.t("web.err.invalid_file_data", lang=lang)})
            return
        resp = self.daemon_ref.save_paste_image(project, rel, raw, ct)
        self._send_json(resp)

    def _handle_import_asset_post(self, content_type: str):
        lang = self._current_language()
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length > 0 else b""
            fields = _parse_multipart_form(content_type, body, lang=lang)
        except (ValueError, OSError) as e:
            self._send_json({"ok": False, "error": str(e)})
            return
        try:
            project = int(fields.get("project", -1))
        except (TypeError, ValueError):
            self._send_json({"ok": False, "error": i18n.t("web.err.bad_project_id", lang=lang)})
            return
        rel = str(fields.get("source_rel_path", ""))
        file_entry = fields.get("file")
        if not isinstance(file_entry, tuple) or len(file_entry) != 3:
            self._send_json({"ok": False, "error": i18n.t("web.err.missing_file_field", lang=lang)})
            return
        raw, filename, ct = file_entry
        if not isinstance(raw, bytes):
            self._send_json({"ok": False, "error": i18n.t("web.err.invalid_file_data", lang=lang)})
            return
        resp = self.daemon_ref.save_imported_asset(project, rel, filename, raw, ct)
        self._send_json(resp)

    def _serve_project_file(self, path):
        parts = path[3:].split("/", 1)
        if len(parts) < 2 or (parts[0] == "" and len(parts) == 1):
            idx_str = parts[0]
            file_path = "index.html"
        elif len(parts) < 2:
            idx_str = parts[0].rstrip("/")
            file_path = "index.html"
        else:
            idx_str, file_path = parts

        if not file_path:
            file_path = "index.html"

        try:
            idx = int(idx_str)
        except ValueError:
            self._send_error(400, "Invalid project index")
            return

        with self.daemon_ref._lock:
            dirs = list(self.daemon_ref._observers.keys())

        if idx < 0 or idx >= len(dirs):
            self._send_error(404, "Project not found")
            return

        project_dir = Path(dirs[idx])
        html_dir = project_dir / ".NoteManager" / "html"
        file_path = urllib.parse.unquote(file_path)
        target = (html_dir / file_path).resolve()

        if not str(target).startswith(str(html_dir.resolve())):
            self._send_error(403, "Forbidden")
            return

        if not target.is_file():
            self._send_error(404, "File not found")
            return

        # 启动时检测到工程过期（未自动重建）：HTML 页面注入提醒横幅，
        # 提示 nmr rebuild；重建后 stale 标记被清掉，横幅随之消失。
        if file_path.lower().endswith(".html"):
            reason = _stale_reason_for(self.daemon_ref, str(project_dir))
            if reason:
                try:
                    text = target.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    self._send_file(target)
                    return
                cur_lang = self._current_language()
                injected = _inject_after_body_open(
                    text, _stale_banner_html(str(project_dir), reason, lang=cur_lang)
                )
                data = _inject_html_lang_and_boot(
                    _appearance_inject(injected),
                    lang=cur_lang,
                ).encode("utf-8")   # 过期提醒横幅、用户外观与语言引导一并注入
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, must-revalidate")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

        self._send_file(target)

    def _current_language(self) -> str:
        accept = self.headers.get("Accept-Language") if getattr(self, "headers", None) else None
        if self.daemon_ref is not None and hasattr(self.daemon_ref, "current_language"):
            return self.daemon_ref.current_language(accept_language=accept)
        return i18n.resolve_language(accept_language=accept)

    def _send_html(self, html):
        html = _inject_html_lang_and_boot(html, lang=self._current_language())
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode("utf-8"))

    def _send_json(self, data, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def _send_file(self, path):
        ext = path.suffix.lower()
        mime_types = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".json": "application/json; charset=utf-8",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }
        mime = mime_types.get(ext, "application/octet-stream")
        stat = path.stat()
        # 静态资源统一 no-cache + Last-Modified 重验证：浏览器每次条件请求,
        # 未变更拿 304,变更后拿新内容。避免 JS/CSS 被启发式缓存后更新不生效。
        try:
            last_modified = email.utils.formatdate(stat.st_mtime, usegmt=True)
        except Exception:
            last_modified = None
        # 重验证以 ETag（纳秒 mtime + 大小）为准：Last-Modified 只有秒级精度，
        # 同一秒内重建两次（保存后紧接着 :wq 再保存）时浏览器拿着旧的 If-Modified-Since
        # 来问，按秒比较会误答 304，页面就停在旧内容上。
        html_lang = self._current_language() if ext == ".html" else ""
        etag = (
            '"%d-%d-%s"' % (stat.st_mtime_ns, stat.st_size, html_lang)
            if ext == ".html"
            else '"%d-%d"' % (stat.st_mtime_ns, stat.st_size)
        )
        inm = self.headers.get("If-None-Match")
        if inm and etag in [tag.strip() for tag in inm.split(",")]:
            self.send_response(304)
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.send_header("ETag", etag)
            if last_modified:
                self.send_header("Last-Modified", last_modified)
            self.end_headers()
            return
        ims = self.headers.get("If-Modified-Since")
        if ims and last_modified and not inm and ext != ".html":
            try:
                since = email.utils.parsedate_to_datetime(ims).timestamp()
                if int(since) >= int(stat.st_mtime):
                    self.send_response(304)
                    self.send_header("Cache-Control", "no-cache, must-revalidate")
                    self.end_headers()
                    return
            except Exception:
                pass
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-cache, must-revalidate")
        self.send_header("ETag", etag)
        if last_modified:
            self.send_header("Last-Modified", last_modified)
        data = None
        if ext == ".html":
            # 所有送出的 HTML（工程页/临时页/帮助页）都在服务时注入 window.NM_LANG 与用户外观（若有）：
            # 切换中英文与改外观一样即时生效，落盘 HTML 不必重建。
            try:
                data = _inject_page_head(
                    path.read_text(encoding="utf-8", errors="replace"),
                    lang=html_lang,
                ).encode("utf-8")
            except OSError:
                data = None
        if data is not None:
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        size = stat.st_size
        self.send_header("Content-Length", str(size))
        self.end_headers()
        with open(path, "rb") as f:
            self.wfile.write(f.read())

    def _send_error(self, code, message):
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(message.encode("utf-8"))

    def _send_zip(self, data: bytes, filename: str, extra_headers: dict | None = None):
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        # 中文笔记名：ASCII 兜底名走 filename，原名的 UTF-8 走 filename*（RFC 5987）
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename) or "export.html.zip"
        self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
        if filename != safe:
            self.send_header("X-NM-Filename", urllib.parse.quote(filename, safe=""))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    _CONSOLE_ASSETS = {"nm-i18n.js", "nm-console.js", "nm-command-core.js", "nm-source-view.js"}

    def _serve_console_asset(self, name: str) -> None:
        """控制台页面的脚本（`/console/nm-console.js`）。

        控制台既不属于任何工程，也不在帮助工程里，没地方放 `_static`；这里只放行白名单里的
        文件，不把它做成通用文件服务器。"""
        name = urllib.parse.unquote(name.split("?", 1)[0])
        if name not in self._CONSOLE_ASSETS:
            self._send_error(404, "not found")
            return
        asset = Path(__file__).resolve().parent / "renderer" / "assets" / name
        if not asset.is_file():
            self._send_error(404, "not found")
            return
        try:
            data = asset.read_bytes()
        except OSError as e:
            self._send_error(500, i18n.t("web.err.read_script_failed", lang=self._current_language(), error=e))
            return
        self.send_response(200)
        ctype = "application/javascript; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _serve_help_file(self, path):
        """Serve the lazily-built, read-only packaged help project."""
        lang = self._current_language()
        try:
            try:
                root = self.daemon_ref.get_help_html_dir(lang=lang).resolve()
            except TypeError:
                root = self.daemon_ref.get_help_html_dir().resolve()
        except Exception as exc:
            self._send_error(500, f"Help build failed: {exc}")
            return
        rel = urllib.parse.unquote(path[len("/help/"):]) if path.startswith("/help/") else ""
        if not rel:
            rel = "index.html"
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            self._send_error(403, "Forbidden")
            return
        if not target.is_file() and rel in ("history.html", "版本历史.html"):
            alt_name = "版本历史.html" if rel == "history.html" else "history.html"
            alt = (root / alt_name).resolve()
            if alt.is_file():
                target = alt
        if not target.is_file():
            self._send_error(404, "File not found")
            return
        self._send_file(target)

    def _serve_temp_index(self):
        """List temporary pages that still exist, newest first."""
        lang = self._current_language()
        _t = lambda key, **kw: i18n.t(key, lang=lang, **kw)
        items = self.daemon_ref.list_temp_views(limit=None)
        rows = []
        missing_count = 0
        open_count = 0
        src_missing_lbl = html_escape(_t("web.temp.source_missing"))
        is_open_lbl = html_escape(_t("web.temp.is_open"))
        del_lbl = html_escape(_t("web.temp.delete_record"))
        del_title = html_escape(_t("web.temp.delete_title"), quote=True)
        for item in items:
            source = item.get("source_path") or ""
            source_missing = not item.get("source_exists")
            is_open = bool(item.get("open"))
            if source_missing:
                missing_count += 1
            if is_open:
                open_count += 1
            source_note = ("" if not source_missing else
                           f' <span class="missing">{src_missing_lbl}</span>')
            state = (f'<span class="open">{is_open_lbl}</span>' if is_open else
                     f'<button type="button" class="del" data-key="{html_escape(item["key"], quote=True)}" '
                     f'onclick="nmTempClean(\'key\', this.getAttribute(\'data-key\'))" '
                     f'title="{del_title}">{del_lbl}</button>')
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(item.get("rendered_at") or 0))
            rows.append(
                "<tr" + (' class="is-open"' if is_open else '') + ">"
                f'<td><a href="{html_escape(item["url"], quote=True)}">{html_escape(item["title"])}</a></td>'
                f'<td class="path">{html_escape(source)}{source_note}</td>'
                f'<td class="time">{html_escape(when)}</td>'
                f'<td class="state">{state}</td>'
                "</tr>"
            )
        body = (
            "".join(rows) if rows
            else f'<tr><td colspan="4" class="empty">{html_escape(_t("web.temp.empty"))}</td></tr>'
        )
        html_lang = i18n.html_lang_attr(lang)
        stats_text = html_escape(
            _t("web.temp.stats", total=len(items), missing=missing_count, open=open_count)
        )
        html = f"""<!DOCTYPE html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">
<title>{html_escape(_t("web.temp.page_title"))}</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ background: #f5f5f5; color: #212121; font-family: -apple-system, "Segoe UI", "Noto Sans CJK SC", sans-serif; }}
.container {{ width: min(1100px, calc(100% - 40px)); margin: 0 auto; padding: 28px 0 40px; }}
h1 {{ font-size: 24px; margin-bottom: 6px; }}
.sub {{ color: #666; font-size: 13px; margin-bottom: 14px; }}
.tools {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 14px 0; }}
.tools button {{ padding: 6px 11px; border: 1px solid #d0d7de; border-radius: 5px; background: #fff; color: #37474f;
  cursor: pointer; font-size: 12px; }}
.tools button:hover {{ background: #f0f4f6; }}
.tools .danger {{ color: #b71c1c; border-color: #ef9a9a; }}
.tools input {{ min-width: 260px; flex: 1 1 260px; padding: 6px 9px; border: 1px solid #cfd8dc; border-radius: 5px; font-size: 12px; }}
.stats {{ color: #607d8b; font-size: 12px; }}
.card {{ background: #fff; border: 1px solid #e0e0e0; border-radius: 8px; overflow: hidden; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ padding: 10px 14px; border-bottom: 1px solid #eee; text-align: left; font-size: 13px; }}
th {{ background: #fafafa; color: #555; font-weight: 600; }}
td a {{ color: #1565c0; text-decoration: none; font-weight: 600; }}
td a:hover {{ text-decoration: underline; }}
.path {{ color: #555; font-family: "SFMono-Regular", Consolas, monospace; font-size: 12px; overflow-wrap: anywhere; }}
.time {{ color: #777; white-space: nowrap; font-size: 12px; }}
.missing {{ color: #b71c1c; font-family: sans-serif; }}
.open {{ color: #8a5a00; font-size: 12px; }}
.del {{ padding: 3px 8px; border: 1px solid #ef9a9a; border-radius: 4px; background: #fff; color: #b71c1c;
  cursor: pointer; font-size: 12px; }}
.del:hover {{ background: #ffebee; }}
.state {{ white-space: nowrap; }}
.empty {{ color: #888; text-align: center; padding: 28px; }}
.back {{ display: inline-block; margin-top: 18px; color: #1565c0; text-decoration: none; font-size: 13px; }}
.back:hover {{ text-decoration: underline; }}
</style>
</head>
<body><div class="container">
<h1>{html_escape(_t("web.temp.heading"))}</h1>
<div class="sub">{html_escape(_t("web.temp.subtitle"))}</div>
<div class="stats">{stats_text}</div>
<div class="tools">
  <button type="button" class="danger" onclick="nmTempClean('missing')">{html_escape(_t("web.temp.clean_missing"))}</button>
  <button type="button" class="danger" onclick="nmTempClean('all')">{html_escape(_t("web.temp.clean_all"))}</button>
</div>
<div class="card"><table>
<thead><tr><th>{html_escape(_t("web.temp.col_title"))}</th><th>{html_escape(_t("web.temp.col_source"))}</th><th>{html_escape(_t("web.temp.col_time"))}</th><th>{html_escape(_t("web.temp.col_action"))}</th></tr></thead>
<tbody>{body}</tbody>
</table></div>
<a class="back" href="/">{html_escape(_t("web.temp.back_console"))}</a>
</div>
<script>__NM_CLIENT_BOOTSTRAP__</script>
<script src="/console/nm-i18n.js"></script>
<script>
function nmTempClean(mode, key) {{
  var _t = function (k, p) {{ return window.NmI18n ? window.NmI18n.t(k, p) : k; }};
  var action = mode === 'missing' ? _t('web.temp.act_missing') :
               mode === 'all' ? _t('web.temp.act_all') : _t('web.temp.act_one');
  if (!window.confirm(_t('web.temp.confirm_body', {{action: action}}))) return;
  var body = JSON.stringify({{mode: mode, key: key || ''}});
  fetch('/api/temp_cleanup', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: body}})
    .then(function (r) {{ return r.json(); }})
    .then(function (d) {{
      if (!d.ok) {{
        alert(_t('web.temp.clean_failed', {{err: d.error || _t('web.temp.unknown_err')}}));
        return;
      }}
      var msg = _t('web.temp.deleted_summary', {{count: d.deleted ? d.deleted.length : 0}});
      if (d.skipped_open && d.skipped_open.length) {{
        msg += _t('web.temp.skipped_open', {{count: d.skipped_open.length}});
      }}
      alert(msg + (window.NmI18n && window.NmI18n.lang === 'zh' ? '。' : '.'));
      window.location.reload();
    }})
    .catch(function (e) {{ alert(_t('web.temp.clean_failed', {{err: e && e.message ? e.message : e}})); }});
}}
(function () {{
  var onEv = window.NM_ON_EVENT || window.NM_ON_SSE;
  if (typeof onEv === 'function') {{
    onEv('language_changed', function () {{ window.location.reload(); }});
  }}
}})();
</script>
<script src="/console/nm-command-core.js"></script>
<script src="/console/nm-source-view.js"></script>
<script src="/console/nm-console.js"></script>
<script>
(function () {{
  var orig = window.__nmNmrCommand;
  if (typeof orig !== 'function') return;
  var reload = false;
  window.__nmNmrCommand = function (args) {{
    reload = /^\\s*temp\\b/i.test(String(args || ''));
    return orig.apply(this, arguments);
  }};
  if (window.NM_ON_SSE) {{
    window.NM_ON_SSE('cli_done', function () {{
      if (reload) setTimeout(function () {{ window.location.reload(); }}, 200);
    }});
  }}
}})();
</script>
</body></html>"""
        html = html.replace("__NM_CLIENT_BOOTSTRAP__", CLIENT_BOOTSTRAP_JS)
        self._send_html(html)

    def _serve_temp_file(self, path):
        """Serve temporary rendered single-file pages."""
        temp_root = self.daemon_ref.get_temp_view_dir().resolve()
        rel = urllib.parse.unquote(path[len("/temp/"):])
        if not rel:
            rel = "index.html"
        target = (temp_root / rel).resolve()
        if not str(target).startswith(str(temp_root)):
            self._send_error(403, "Forbidden")
            return
        if not target.is_file():
            self._send_error(404, "File not found")
            return
        if target.suffix.lower() == ".html":
            key = target.name[:-len(".html")]
            if key:
                self.daemon_ref.mark_temp_open(key, load=True)
            self.daemon_ref._refresh_temp_view_if_stale(target)
        self._send_file(target)

    def _serve_temp_open(self, query: str):
        """Render a local note source and redirect to /temp/<key>.html."""
        params = urllib.parse.parse_qs(query or "", keep_blank_values=False)
        raw = (params.get("file") or [""])[0]
        base_raw = (params.get("base") or [""])[0]
        if not raw:
            self._send_error(400, "Missing file")
            return
        source = Path(raw).expanduser().resolve()
        sig = (params.get("sig") or [""])[0]
        if not self._within_base(source, base_raw):
            # base 之外只认改写链接时签过名的（报告引用任意位置的分析对象源码），防随手编 URL 读文件
            if not (sig and signature_ok(getattr(self.daemon_ref, "_link_secret", ""), str(source), sig)):
                self._send_error(403, i18n.t("web.err.temp_outside_base", lang=self._current_language()))
                return
        if not source.is_file():
            self._send_error(404, "File not found")
            return
        ext = source.suffix.lower()
        if ext not in (".md", ".rst", ".txt") and ext not in _TEMP_CODE_EXTS:
            self._send_error(400, "Only notes (.md/.rst/.txt) and source files are supported")
            return
        try:
            target_url = self.daemon_ref._render_temp_view(source)
        except (OSError, UnicodeDecodeError, SourceDecodeError) as e:
            self._send_error(500, i18n.t("web.err.temp_render_failed", lang=self._current_language(), error=e))
            return
        # 引用定位（docs/temp-links.md）：#L11-28 → 笔记页 ?highlight=（渲染里高亮），代码页 ?line=；
        # from= 是来源文件名，目标页页签栏上显示芯片
        line = (params.get("line") or [""])[0]
        anchor = (params.get("anchor") or [""])[0]
        from_name = (params.get("from") or [""])[0]
        from_url = (params.get("from_url") or [""])[0]
        extra: dict[str, str] = {}
        if from_url.startswith("/temp/") or from_url.startswith("/p/"):
            extra["from_url"] = from_url
        if ext in (".md", ".rst", ".txt"):
            if line:
                extra["highlight"] = line
            if anchor and not line:
                target_url += "#" + urllib.parse.quote(anchor, safe="")
        elif line:
            ln = line.split("-", 1)[0]
            if ln.isdigit():
                extra["line"] = ln
        if from_name:
            extra["from"] = from_name
        if extra:
            target_url += ("&" if "?" in target_url else "?") + urllib.parse.urlencode(extra)
        self.send_response(302)
        self.send_header("Location", target_url)
        self.end_headers()

    def _serve_temp_asset(self, query: str):
        """Serve local file assets referenced by /temp pages."""
        params = urllib.parse.parse_qs(query or "", keep_blank_values=False)
        raw = (params.get("file") or [""])[0]
        base_raw = (params.get("base") or [""])[0]
        if not raw:
            self._send_error(400, "Missing file")
            return
        target = Path(raw).expanduser().resolve()
        if not self._within_base(target, base_raw):
            self._send_error(403, "Forbidden")
            return
        if not target.is_file():
            self._send_error(404, "File not found")
            return
        self._send_file(target)

    def _serve_temp_check(self, query: str):
        """Return whether a temp-rendered file is stale and should be reloaded."""
        params = urllib.parse.parse_qs(query or "", keep_blank_values=False)
        raw = (params.get("file") or [""])[0]
        if not raw:
            self._send_json({"ok": False, "reload": False, "error": "Missing file"})
            return
        source = Path(raw).expanduser().resolve()
        check_key = (params.get("key") or [""])[0]
        open_id = (params.get("open_id") or [""])[0]
        if not check_key:
            check_key = self.daemon_ref._temp_key_for_source(source)
        if check_key:
            self.daemon_ref.mark_temp_open(check_key, open_id)
        if not source.is_file():
            self._send_json({"ok": True, "reload": False})
            return
        try:
            current_mtime = source.stat().st_mtime_ns
        except OSError:
            self._send_json({"ok": False, "reload": False, "error": "Stat failed"})
            return

        key = self.daemon_ref._temp_key_for_source(source)
        meta_path = self.daemon_ref.get_temp_view_dir() / f"{key}.meta.json"
        if not meta_path.is_file():
            self.daemon_ref._render_temp_view(source, force=True)
            self._send_json({"ok": True, "reload": True, "source_path": str(source)})
            return
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            self.daemon_ref._render_temp_view(source, force=True)
            self._send_json({"ok": True, "reload": True, "source_path": str(source)})
            return

        current_sig = self.daemon_ref._current_temp_renderer_signature()
        source_changed = int(meta.get("mtime_ns", -1)) != current_mtime
        if source_changed:
            # A touch/rewrite with identical contents should not reload the page:
            # editors and sync tools often bump mtime without changing the notes.
            recorded_hash = str(meta.get("content_sha1", ""))
            if recorded_hash:
                try:
                    current_content = read_source_text(source)[0]
                    if hashlib.sha1(current_content.encode("utf-8")).hexdigest() == recorded_hash:
                        meta["mtime_ns"] = current_mtime
                        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                        source_changed = False
                except (OSError, UnicodeDecodeError, SourceDecodeError):
                    pass
        if source_changed:
            self.daemon_ref._render_temp_view(source, force=True)
            self._send_json({"ok": True, "reload": True, "source_path": str(source)})
            return
        # Renderer code changes are intentionally *not* a live-reload trigger:
        # open pages should stay still. The next manual load still refreshes via
        # _refresh_temp_view_if_stale(), but an idle page must not blink when the
        # application is updated.
        self._send_json({"ok": True, "reload": False, "mtime_ns": current_mtime,
                         "renderer_stale": str(meta.get("renderer_sig", "")) != current_sig})

    @staticmethod
    def _within_base(target: Path, base_raw: str) -> bool:
        """Allow only target under base dir (inclusive)."""
        if not base_raw:
            return False
        try:
            base = Path(base_raw).expanduser().resolve()
            t = target.resolve()
        except OSError:
            return False
        try:
            t.relative_to(base)
            return True
        except ValueError:
            return False


def _same_project_root(a: str, b: str) -> bool:
    """Compare project root paths (Windows: case-insensitive)."""
    try:
        pa = Path(a).resolve()
        pb = Path(b).resolve()
    except OSError:
        pa, pb = Path(a), Path(b)
    if os.name == "nt":
        return os.path.normcase(str(pa)) == os.path.normcase(str(pb))
    return pa == pb


def _enrich_build_complete_event(data: dict) -> dict:
    """Add numeric project index so /p/N/ pages can reload only when relevant."""
    if "project" in data:
        return data
    directory = data.get("directory")
    if not directory:
        return data
    daemon = WebHandler.daemon_ref
    if not daemon:
        return data
    with daemon._lock:
        roots = list(daemon._observers.keys())
    for i, root in enumerate(roots):
        if _same_project_root(directory, root):
            data = dict(data)
            data["project"] = i
            break
    return data


_APPEARANCE_STYLE_CACHE = {"style": None, "key": None}


def _appearance_style_cached() -> str:
    """daemon 当前外观的 <style>；按 (daemon 实例, config.json 指纹) 缓存，没改过外观就是空串。"""
    d = WebHandler.daemon_ref
    key = (id(d), getattr(d, "_config_file_sha", None))
    if _APPEARANCE_STYLE_CACHE["key"] != key or _APPEARANCE_STYLE_CACHE["style"] is None:
        try:
            _APPEARANCE_STYLE_CACHE["style"] = d.appearance_style_html()
        except Exception:
            _APPEARANCE_STYLE_CACHE["style"] = ""
        _APPEARANCE_STYLE_CACHE["key"] = key
    return _APPEARANCE_STYLE_CACHE["style"]


def invalidate_appearance_cache() -> None:
    _APPEARANCE_STYLE_CACHE["key"] = None
    _APPEARANCE_STYLE_CACHE["style"] = None


_PREFIX_RE = None
_HTML_LANG_RE = re.compile(r'(<html\b[^>]*?\blang=")[^"]*(")', re.IGNORECASE)


def _inject_html_lang_and_boot(text: str, *, lang: str) -> str:
    """设置 <html lang="..."> 并在 </head> 前注入 window.NM_LANG 引导脚本（幂等）。"""
    effective = "zh" if str(lang or "").startswith("zh") else "en"
    bcp47 = i18n.html_lang_attr(effective)
    text = _HTML_LANG_RE.sub(rf"\g<1>{bcp47}\2", text, count=1)
    if 'id="nm-i18n-boot"' in text:
        return text
    i = text.find("</head>")
    if i < 0:
        return text
    boot = f'<script id="nm-i18n-boot">window.NM_LANG="{effective}";</script>'
    return text[:i] + boot + text[i:]


def _appearance_inject(text: str) -> str:
    """把用户外观注入到 </head> 前：主题 <link>（在工程自己链接的主题之后，全局覆盖工程）+ :root 变量，
    都放在所有样式表之后；产物不动，不用重建。资源前缀从页面里现成的 notemanager.css 链接推出来。"""
    global _PREFIX_RE
    style = _appearance_style_cached()
    if not style:
        return text
    i = text.find("</head>")
    if i < 0:
        return text
    link = ""
    try:
        if _PREFIX_RE is None:
            _PREFIX_RE = re.compile(r'href="([^"]*)_static/notemanager\.css')
        m = _PREFIX_RE.search(text)
        if m:
            link = config_store.appearance_theme_html(WebHandler.daemon_ref.config.get("appearance"), m.group(1))
    except Exception:
        link = ""
    return text[:i] + link + style + text[i:]


def _inject_page_head(text: str, *, lang: str) -> str:
    """服务期统一注入页面语言引导脚本与用户外观样式。"""
    return _appearance_inject(_inject_html_lang_and_boot(text, lang=lang))


def notify_event(event_type: str, data: dict = None):
    """Public function for daemon to broadcast events to all web clients."""
    payload = dict(data or {})
    if event_type in ("build_complete", "build_failed"):
        payload = _enrich_build_complete_event(payload)
    broadcaster.broadcast(event_type, payload)


def start_web_server(daemon_ref, port: int) -> HTTPServer:
    """Start the HTTP server in a thread."""
    class ReuseThreadingHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

        def handle_error(self, request, client_address):
            """Log disconnects quietly, real failures with full traceback."""
            exc = sys.exc_info()[1]
            if isinstance(exc, _EXPECTED_CONN_ERRORS):
                logger.debug("Web client %s 断开: %r", client_address, exc)
                return
            logger.exception("处理来自 %s 的 Web 请求时出错", client_address)

    def _serve_with_guard(server) -> None:
        try:
            server.serve_forever()
        except Exception:
            # serve_forever should never raise; if it does, the whole Web UI
            # dies silently without this trace in the log.
            logger.exception("Web server 线程异常退出")
            raise

    WebHandler.daemon_ref = daemon_ref
    # The old daemon may still be releasing the port during a restart.  Retry
    # briefly instead of making the new daemon crash with EADDRINUSE.
    deadline = time.time() + 5.0
    while True:
        try:
            server = ReuseThreadingHTTPServer(("127.0.0.1", port), WebHandler)
            break
        except OSError as exc:
            in_use = exc.errno in (
                errno.EADDRINUSE,
                getattr(errno, "WSAEADDRINUSE", 10048),
            )
            if in_use and time.time() < deadline:
                time.sleep(0.2)
                continue
            raise
    thread = threading.Thread(target=_serve_with_guard, args=(server,), daemon=True)
    thread.start()
    return server


def _render_config_editor() -> str:
    """Render the structured config editor page."""
    return config_editor_page.render()


def _stale_reason_for(daemon_ref, directory: str):
    """Return the startup stale reason for a project directory, if any."""
    try:
        with daemon_ref._stale_dirs_lock:
            stale = daemon_ref._stale_dirs
    except AttributeError:
        return None
    try:
        resolved = str(Path(directory).resolve())
    except OSError:
        resolved = None
    return stale.get(directory) or (stale.get(resolved) if resolved else None)


def _resolve_daemon_lang(daemon_ref=None, lang: str | None = None) -> str:
    """Resolve effective UI language (`zh` or `en`) from explicit override or daemon."""
    if lang:
        return "zh" if str(lang).startswith("zh") else "en"
    if daemon_ref is not None and hasattr(daemon_ref, "current_language"):
        try:
            return daemon_ref.current_language()
        except Exception:
            pass
    return i18n.get_language()


def _stale_banner_html(directory: str, reason: str, *, lang: str | None = None) -> str:
    """Toast banner injected into stale project pages (bottom-right corner)."""
    effective = _resolve_daemon_lang(WebHandler.daemon_ref, lang)
    _t = lambda key, **kw: i18n.t(key, lang=effective, **kw)
    d_js = json.dumps(directory)
    reason_esc = html_escape(reason)
    title_html = html_escape(_t("web.stale.title"))
    sep = "：" if effective == "zh" else ": "
    body_html = _t("web.stale.body", reason=reason_esc)
    rebuild_lbl = html_escape(_t("web.stale.rebuild_now"))
    refresh_lbl = html_escape(_t("web.stale.refresh"))
    rebuilding_js = json.dumps(_t("web.stale.rebuilding"), ensure_ascii=False)
    rebuild_now_js = json.dumps(_t("web.stale.rebuild_now"), ensure_ascii=False)
    failed_js = json.dumps(_t("web.stale.failed"), ensure_ascii=False)
    req_failed_js = json.dumps(_t("web.stale.request_failed"), ensure_ascii=False)
    return f"""\
<div id="nm-stale-banner" style="position:fixed;right:16px;bottom:44px;z-index:9999;max-width:380px;
box-sizing:border-box;padding:10px 14px;background:#fff8e1;border:1px solid #e0c36a;border-radius:6px;
box-shadow:0 4px 14px rgba(0,0,0,0.18);color:#6b5316;font-size:13px;line-height:1.6;">
<strong data-i18n="web.stale.title">{title_html}</strong>{sep}{body_html}
<div style="margin-top:6px;">
<button type="button" id="nm-stale-rebuild" data-i18n="web.stale.rebuild_now" style="margin:0 2px;padding:2px 10px;background:#f59e0b;
color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:12px;">{rebuild_lbl}</button>
<button type="button" id="nm-stale-refresh" data-i18n="web.stale.refresh" style="margin:0 2px;padding:2px 10px;background:transparent;
color:#6b5316;border:1px solid #d4a017;border-radius:4px;cursor:pointer;font-size:12px;">{refresh_lbl}</button>
</div>
<span id="nm-stale-note" style="display:block;color:#a33;margin-top:4px;"></span>
</div>
<script>(function () {{
  var banner = document.getElementById('nm-stale-banner');
  if (!banner) return;
  var _jt = function (k, fb) {{ return window.NmI18n ? window.NmI18n.t(k) : fb; }};
  var refresh = document.getElementById('nm-stale-refresh');
  var rebuild = document.getElementById('nm-stale-rebuild');
  var note = document.getElementById('nm-stale-note');
  if (refresh) refresh.onclick = function () {{
    window.location.reload();
  }};
  if (rebuild) rebuild.onclick = function () {{
    rebuild.disabled = true;
    rebuild.textContent = _jt('web.stale.rebuilding', {rebuilding_js});
    fetch('/api/rebuild', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ directory: {d_js} }})
    }}).then(function (r) {{ return r.json(); }}).then(function (data) {{
      if (data && data.ok) {{ window.location.reload(); return; }}
      rebuild.disabled = false;
      rebuild.textContent = _jt('web.stale.rebuild_now', {rebuild_now_js});
      if (note) note.textContent = (data && data.error) || _jt('web.stale.failed', {failed_js});
    }}).catch(function () {{
      rebuild.disabled = false;
      rebuild.textContent = _jt('web.stale.rebuild_now', {rebuild_now_js});
      if (note) note.textContent = _jt('web.stale.request_failed', {req_failed_js});
    }});
  }};
}})();</script>
"""


def _inject_after_body_open(html: str, snippet: str) -> str:
    """Insert a snippet right after the <body> opening tag (no-op if absent)."""
    if "<body" not in html:
        return html
    idx = html.index("<body")
    gt = html.find(">", idx)
    if gt < 0:
        return html
    return html[: gt + 1] + snippet + html[gt + 1 :]


def _pending_config_banner(daemon_ref, *, lang: str | None = None) -> str:
    """控制台顶部的配置提示（docs/config-model.md）。只陈述事实，不唠叨：
    - 启动参数：当前运行值由启动命令决定，配置文件里是另一个值 → 想让它生效就重启；
    - 配置文件被手工改过：即时项点“应用”即生效；目录与启动参数需重启。"""
    effective = _resolve_daemon_lang(daemon_ref, lang)
    _t = lambda key, **kw: i18n.t(key, lang=effective, **kw)
    labels_map = {
        "port": _t("web.pending.field.port"),
        "web_port": _t("web.pending.field.web_port"),
        "transport": _t("web.pending.field.transport"),
        "socket_path": _t("web.pending.field.socket_path"),
    }
    try:
        pending = daemon_ref.get_pending_config_changes()
    except Exception:
        return ""
    if pending.get("error"):
        err_html = _t("web.pending.parse_error", error=html_escape(str(pending["error"])))
        return f'<div class="pending-config error">{err_html}</div>'
    fields = pending.get("fields") or []
    parts = []
    sep = _t("web.pending.sep")
    default_val = _t("web.pending.default_val")
    if fields:
        running = pending.get("running") or {}
        file_vals = pending.get("file") or {}
        details = sep.join(
            _t(
                "web.pending.field_diff",
                label=labels_map.get(f, f),
                running=html_escape(str(running.get(f))),
                file=html_escape(str(file_vals.get(f, default_val))),
            )
            for f in fields
        )
        parts.append(_t("web.pending.startup_diff", details=details))
    if pending.get("file_edited"):
        parts.append(_t("web.pending.file_edited"))
    if not parts:
        return ""
    applied_js = json.dumps(_t("web.pending.applied"), ensure_ascii=False)
    no_change_js = json.dumps(_t("web.pending.no_change"), ensure_ascii=False)
    restart_js = json.dumps(_t("web.pending.restart_needed"), ensure_ascii=False)
    failed_js = json.dumps(_t("web.pending.failed"), ensure_ascii=False)
    sep_js = json.dumps(sep, ensure_ascii=False)
    edit_link = html_escape(_t("web.pending.edit_link"))
    return (
        '<div class="pending-config">' + " ".join(parts) +
        f' <a href="/config">{edit_link}</a><span id="nm-reload-status"></span></div>'
        '<script>function nmConfigReload(btn){fetch("/api/config_reload",{method:"POST"}).then(function(r){return r.json()}).then(function(d){'
        f'var s=document.getElementById("nm-reload-status");s.textContent=d.ok?({applied_js}+((d.applied||[]).join({sep_js})||{no_change_js})+(d.pending&&d.pending.length?{restart_js}+d.pending.join({sep_js}):"")):({failed_js}+d.error);'
        f'setTimeout(function(){{location.reload();}},1200);}}).catch(function(e){{document.getElementById("nm-reload-status").textContent={failed_js}+e;}});return false;}}</script>'
    )


def _render_panel(daemon_ref, *, lang: str | None = None) -> str:
    """Render the control panel HTML."""
    effective = _resolve_daemon_lang(daemon_ref, lang)
    _t = lambda key, **kw: i18n.t(key, lang=effective, **kw)
    with daemon_ref._lock:
        dirs = list(daemon_ref._observers.keys())
    default_project = daemon_ref.config.get("default_project")

    projects_html = ""
    for i, d in enumerate(dirs):
        nm_dir = Path(d) / ".NoteManager" / "status.json"
        detail = {}
        if nm_dir.exists():
            try:
                detail = json.loads(nm_dir.read_text(encoding="utf-8"))
            except Exception:
                detail = {"error": _t("web.console.projects.status_read_err")}

        name = Path(d).name
        files = detail.get("file_count", "?")
        ref_lbl = detail.get("label_count", "?")
        dtags = detail.get("dtag_count")
        if dtags is None:
            dtags = "?"
        index_count = detail.get("index_count", "?")
        last = detail.get("last_build", "?")
        err = detail.get("error")
        stale_reason = _stale_reason_for(daemon_ref, d)
        if err:
            status_text = f'<span class="error">{html_escape(str(err))}</span>'
        else:
            status_text = html_escape(
                _t(
                    "web.console.projects.status_summary",
                    files=files,
                    refs=ref_lbl,
                    dtags=dtags,
                    indices=index_count,
                    last=str(last)[:19],
                )
            )
        if stale_reason:
            reason_esc = html_escape(stale_reason)
            status_text = (
                f'<span class="stale" title="{reason_esc}">{html_escape(_t("web.console.projects.stale_badge"))}</span>'
                f"{status_text}"
            )
        is_default = d == default_project
        default_badge = f' <span class="default-badge">{html_escape(_t("web.console.projects.default_badge"))}</span>' if is_default else ''

        d_attr = html_escape(d, quote=True)
        d_js = json.dumps(d)
        projects_html += f"""\
<tr data-dir="{d_attr}">
  <td><a href="/p/{i}/">{html_escape(name)}</a>{default_badge}</td>
  <td class="id">[{i}]</td>
  <td class="path">{html_escape(d)}</td>
  <td>{status_text}</td>
  <td>
    <button onclick='rebuildProject({i}, {d_js})'>{html_escape(_t("web.console.projects.btn_rebuild"))}</button>
    <button onclick='exportZip({i}, this)'>{html_escape(_t("web.console.projects.btn_export"))}</button>
    <button onclick='setDefaultProject({i}, {d_js})'>{html_escape(_t("web.console.projects.btn_default"))}</button>
    <button class="danger" onclick='removeProject({i}, {d_js})'>{html_escape(_t("web.console.projects.btn_remove"))}</button>
  </td>
</tr>
"""

    pending_html = _pending_config_banner(daemon_ref, lang=effective)
    # 版本号；改了什么看帮助里的“版本历史”（HISTORY.md 随帮助一起建）
    from html import escape as _esc
    from notemanager import __version__ as _ver
    version_html = f'<span class="nm-version" title="{_esc(_t("web.console.version_title"), quote=True)}">{_esc(_ver)}</span> '
    release_html = ""
    version_json = json.dumps(_ver)
    html_lang = i18n.html_lang_attr(effective)
    history_href = _esc(_t("web.console.nav.history_href"), quote=True)
    empty_projects_html = f'<tr><td colspan="5" class="empty">{_esc(_t("web.console.projects.empty"))}</td></tr>'
    return f"""\
<!DOCTYPE html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">
<title>NoteManager</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f5f5f5;
    color: #333;
    line-height: 1.6;
}}
.container {{ max-width: 960px; margin: 0 auto; padding: 20px; }}
h1 {{ margin-bottom: 20px; font-size: 24px; }}
.config-link {{ margin-left: 12px; font-size: 13px; font-weight: 500; color: #0066cc;
                text-decoration: none; vertical-align: middle; }}
.config-link:hover {{ text-decoration: underline; }}
.nm-version {{ font-size: 13px; font-weight: 600; color: #2e7d32; margin: 0 6px 0 10px; vertical-align: middle; }}
.first-steps-close {{ float: right; border: 0; background: transparent; color: #999; font-size: 20px;
                      line-height: 1; cursor: pointer; }}
.first-steps-close:hover {{ color: #333; }}
.first-steps {{ margin: 6px 0 0 18px; padding: 0; font-size: 13px; line-height: 1.8; }}
.first-steps code {{ background: #e3f2fd; padding: 0 4px; border-radius: 3px; }}
.first-steps a {{ color: #0066cc; }}
.pending-config {{ background: #fff4e5; border: 1px solid #ffcc80; color: #6d4c00;
                  border-radius: 6px; padding: 10px 12px; font-size: 13px; margin-bottom: 16px; }}
.pending-config.error {{ background: #fbe9e9; border-color: #e0a0a0; color: #8f1d1d; }}
.pending-config code {{ background: #fff3cd; padding: 1px 4px; border-radius: 3px; }}
.pending-config a {{ color: #0066cc; }}
.card {{
    background: white;
    border-radius: 8px;
    padding: 20px;
    margin-bottom: 20px;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
}}
.card h2 {{ font-size: 16px; color: #666; margin-bottom: 12px; }}
.table-wrap {{ overflow-x: auto; -webkit-overflow-scrolling: touch; max-width: 100%; }}
.add-form {{ display: flex; gap: 8px; flex-wrap: wrap; }}
.add-form input {{
    flex: 1;
    min-width: 180px;
    padding: 8px 12px;
    border: 1px solid #ddd;
    border-radius: 4px;
    font-size: 14px;
}}
.add-form button:disabled {{ background: #8ab4d8; cursor: wait; }}
.add-status {{ margin-top: 8px; min-height: 18px; color: #607d8b; font-size: 12px;
               white-space: pre-wrap; overflow-wrap: anywhere; }}
.add-status.error {{ color: #cc3300; }}
.log-modal {{ position: fixed; inset: 0; background: rgba(20,20,30,.5); z-index: 1200;
              display: flex; align-items: center; justify-content: center; padding: 16px;
              box-sizing: border-box; }}
.log-modal[hidden] {{ display: none; }}
.log-dialog {{ background: #fff; border-radius: 8px; box-shadow: 0 18px 60px rgba(0,0,0,.35);
               width: min(1000px, 96vw); max-height: 90vh; padding: 12px 14px;
               box-sizing: border-box; display: flex; flex-direction: column; gap: 8px; }}
.log-head {{ display: flex; align-items: center; gap: 10px; }}
.log-head h2 {{ font-size: 16px; color: #455a64; margin: 0; }}
.log-path {{ color: #90a4ae; font-size: 11px; flex: 1; overflow-wrap: anywhere; }}
.log-close {{ border: 0; background: transparent; color: #999; font-size: 20px; cursor: pointer;
              padding: 0 4px; }}
.log-actions {{ display: flex; gap: 8px; align-items: center; }}
.log-view {{ margin: 0; max-height: 65vh; overflow: auto; background: #1e1e1e;
             color: #e6e6e6; border-radius: 4px; padding: 10px 12px; font-size: 12px;
             line-height: 1.45; white-space: pre-wrap; overflow-wrap: anywhere; }}
.header-log-btn {{ margin-left: 10px; padding: 3px 9px; font-size: 12px; vertical-align: middle;
                   background: #546e7a; }}
.header-log-btn:hover {{ background: #37474f; }}
button {{
    padding: 8px 16px;
    border: none;
    border-radius: 4px;
    cursor: pointer;
    font-size: 14px;
    background: #0066cc;
    color: white;
}}
button:hover {{ background: #0052a3; }}
button.danger {{ background: #cc3300; }}
button.danger:hover {{ background: #a32800; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid #eee; vertical-align: top; }}
th {{ color: #666; font-weight: 600; font-size: 13px; }}
td.id {{ white-space: nowrap; font-family: monospace; font-size: 12px; color: #888; width: 3em; }}
td.path {{ font-family: monospace; font-size: 12px; color: #888; overflow-wrap: anywhere; word-break: break-word; max-width: 28em; }}
td.actions {{ white-space: nowrap; }}
td.actions button {{ margin: 2px 4px 2px 0; }}
td a {{ color: #0066cc; text-decoration: none; font-weight: 500; }}
td a:hover {{ text-decoration: underline; }}
.empty {{ text-align: center; color: #999; padding: 40px 0; }}
.error {{ color: #cc3300; }}
.stale {{
    display: inline-block; font-size: 11px; padding: 1px 6px; margin-right: 6px;
    background: #fff3cd; color: #8a6d00; border: 1px solid #e0c36a; border-radius: 8px;
    font-weight: 700;
}}
.default-badge {{
    display: inline-block; font-size: 11px; padding: 1px 6px; margin-left: 4px;
    background: #e3f2fd; color: #1565c0; border-radius: 8px;
    font-weight: 500;
}}
.default-badge {{ display: inline-block; font-size: 11px; padding: 1px 6px; background: #e3f2fd; color: #1565c0;
    border-radius: 3px; margin-left: 4px; font-weight: 600; }}
.nm-vim-completion {{ position: fixed; z-index: 300; min-width: 180px; max-height: 240px;
    overflow: auto; padding: 4px; border: 1px solid #c9c9c9; border-radius: 5px;
    background: #fff; color: #333; box-shadow: 0 4px 16px rgba(0,0,0,.2); font: 12px monospace; }}
.nm-vim-completion-item {{ display: block; width: 100%; border: 0; background: transparent;
    text-align: left; padding: 4px 7px; cursor: pointer; color: inherit; font: inherit;
    border-radius: 3px; }}
.nm-vim-completion-item:hover, .nm-vim-completion-item:focus,
.nm-vim-completion-item.selected {{ background: #e8f0fe; }}
#toast {{
    position: fixed; bottom: 20px; right: 20px;
    padding: 12px 20px; border-radius: 4px;
    background: #333; color: white; font-size: 14px;
    display: none; z-index: 1000;
}}
</style>
</head>
<body>
<div class="container">
<h1>NoteManager{version_html}<a class="config-link" href="/help/index.html" target="nm-help" onclick="return nmOpenHelp('')">{_esc(_t("web.console.nav.help"))}</a><a class="config-link" href="{history_href}" target="nm-help">{_esc(_t("web.console.nav.history"))}</a><a class="config-link" href="/temp/">{_esc(_t("web.console.nav.temp"))}</a><a class="config-link" href="/config">{_esc(_t("web.console.nav.config"))}</a>
<button type="button" class="header-log-btn" onclick="openLogs()">{_esc(_t("web.console.nav.logs"))}</button></h1>
{release_html}
<script>
function nmOpenHelp(topic) {{
  var target = '/help/index.html?' + (topic ? 'q=' + encodeURIComponent(topic) + '&' : '') + 'from=' + encodeURIComponent(location.href);
  var hit = topic && window.nmCommandHelp && window.nmCommandHelp.path ? window.nmCommandHelp.path(topic) : null;
  if (hit && hit.path) {{
    var path = hit.path, hash = '', pos = path.indexOf('#');
    if (pos >= 0) {{ hash = path.slice(pos); path = path.slice(0, pos); }}
    target = '/help/' + path + '?q=' + encodeURIComponent(topic) + '&from=' + encodeURIComponent(location.href) + hash;
  }}
  var w = window.open(target, 'nm-help');
  if (w && w.focus) w.focus();
  return false;
}}
/* Startup tip card: remembered by version in localStorage */
(function () {{
  var version = {version_json};
  function init() {{
  var card = document.getElementById('first-steps');
  var close = document.getElementById('first-steps-close');
  if (!card || !close) return;
  var key = 'nm-first-steps-seen';
  function seen() {{ try {{ return localStorage.getItem(key) === version; }} catch (e) {{ return false; }} }}
  if (seen()) card.style.display = 'none';
  close.addEventListener('click', function () {{
    try {{ localStorage.setItem(key, version); }} catch (e) {{}}
    card.style.display = 'none';
  }});
  }}
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
}})();
</script>
{pending_html}
<div class="card" id="first-steps">
<h2>{_esc(_t("web.console.first_steps.title"))}<button type="button" class="first-steps-close" id="first-steps-close" title="{_esc(_t("web.console.first_steps.close_title"), quote=True)}" aria-label="{_esc(_t("web.console.first_steps.close_aria"), quote=True)}">×</button></h2>
<ol class="first-steps">
  <li>{_t("web.console.first_steps.step1")}</li>
  <li>{_t("web.console.first_steps.step2")}</li>
  <li>{_t("web.console.first_steps.step3")}</li>
  <li>{_t("web.console.first_steps.step4")}</li>
</ol>
</div>

<div class="card">
<h2>{_esc(_t("web.console.add.heading"))}</h2>
<div class="add-form">
  <input type="text" id="dir-input" placeholder="{_esc(_t("web.console.add.placeholder"), quote=True)}">
  <button type="button" id="add-dir-btn" onclick="addProject()">{_esc(_t("web.console.add.btn"))}</button>
</div>
<div id="add-status" class="add-status"></div>
</div>

<div class="card">
<h2>{_esc(_t("web.console.projects.heading"))}</h2>
<div class="table-wrap">
<table>
<thead><tr><th>{_esc(_t("web.console.projects.col_name"))}</th><th>#</th><th>{_esc(_t("web.console.projects.col_path"))}</th><th>{_esc(_t("web.console.projects.col_status"))}</th><th>{_esc(_t("web.console.projects.col_actions"))}</th></tr></thead>
<tbody id="projects">
{projects_html if projects_html else empty_projects_html}
</tbody>
</table>
</div>
</div>
</div>
<div id="toast"></div>

<div id="log-modal" class="log-modal" hidden>
  <div class="log-dialog" role="dialog" aria-modal="true" aria-label="{_esc(_t("web.console.logs.title"), quote=True)}">
    <div class="log-head">
      <h2>{_esc(_t("web.console.logs.title"))}</h2>
      <span id="log-path" class="log-path"></span>
      <button type="button" class="log-close" aria-label="{_esc(_t("web.console.logs.close"), quote=True)}" onclick="closeLogs()">×</button>
    </div>
    <div class="log-actions">
      <button type="button" id="log-refresh-btn" onclick="loadLogs()">{_esc(_t("web.console.logs.refresh"))}</button>
    </div>
    <pre id="log-view" class="log-view"></pre>
  </div>
</div>

<script src="/console/nm-i18n.js"></script>
<script>
function _ct(key, params) {{
    return window.NmI18n ? window.NmI18n.t(key, params) : key;
}}

var toastTimer = null;
function showToast(msg, duration) {{
    duration = duration || 2000;
    var t = document.getElementById('toast');
    t.textContent = msg;
    t.style.display = 'block';
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function() {{ t.style.display = 'none'; toastTimer = null; }}, duration);
}}

function escHtml(s) {{
    if (!s) return '';
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}}

function escAttr(s) {{
    return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;');
}}

function setAddStatus(msg, isError) {{
    var el = document.getElementById('add-status');
    el.textContent = msg || '';
    el.className = 'add-status' + (isError ? ' error' : '');
}}

function addProject() {{
    var input = document.getElementById('dir-input');
    var dir = input.value.trim();
    if (!dir) {{
        setAddStatus(_ct('web.console.add.empty_status'), true);
        showToast(_ct('web.console.add.empty_toast'), 3000);
        return;
    }}
    var btn = document.getElementById('add-dir-btn');
    btn.disabled = true;
    setAddStatus(_ct('web.console.add.working'));
    fetch('/api/add_async', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{directory: dir}})
    }}).then(function(r) {{ return r.json(); }}).then(function(d) {{
        if (!d.ok) throw new Error(d.error || _ct('web.console.add.failed'));
        var jobId = d.job_id;
        var since = 0;
        function poll() {{
            fetch('/api/add_progress?job_id=' + encodeURIComponent(jobId) + '&since=' + since)
                .then(function(r) {{ return r.json(); }}).then(function(p) {{
                    if (!p.ok) throw new Error(p.error || _ct('web.console.add.progress_err'));
                    var lines = p.new_lines || [];
                    if (lines.length) setAddStatus(lines[lines.length - 1]);
                    since = p.total_lines || since;
                    if (!p.done) {{
                        setTimeout(poll, 600);
                        return;
                    }}
                    btn.disabled = false;
                    if (p.success) {{
                        setAddStatus(p.message || _ct('web.console.add.done'));
                        showToast(p.message || _ct('web.console.add.done'), 4000);
                        input.value = '';
                        fetch('/api/status').then(function(r) {{ return r.json(); }})
                            .then(function(st) {{ if (st && st.data) refreshProjects(st.data); }})
                            .catch(function() {{}});
                    }} else {{
                        var msg = p.error || _ct('web.console.add.failed');
                        setAddStatus(_ct('web.console.err_prefix') + msg, true);
                        showToast(_ct('web.console.err_prefix') + msg, 6000);
                    }}
                }}).catch(function(e) {{
                    btn.disabled = false;
                    setAddStatus(_ct('web.console.err_prefix') + (e.message || e), true);
                    showToast(_ct('web.console.err_prefix') + (e.message || e), 6000);
                }});
        }}
        poll();
    }}).catch(function(e) {{
        btn.disabled = false;
        setAddStatus(_ct('web.console.err_prefix') + (e.message || e), true);
        showToast(_ct('web.console.err_prefix') + (e.message || e), 6000);
    }});
}}

function openLogs() {{
    document.getElementById('log-modal').hidden = false;
    loadLogs();
}}

function closeLogs() {{
    document.getElementById('log-modal').hidden = true;
}}

function loadLogs() {{
    var refresh = document.getElementById('log-refresh-btn');
    var view = document.getElementById('log-view');
    var pathEl = document.getElementById('log-path');
    refresh.disabled = true;
    fetch('/api/logs?lines=300').then(function(r) {{ return r.json(); }}).then(function(d) {{
        if (!d.ok) throw new Error(d.error || _ct('web.console.logs.read_failed'));
        view.textContent = d.text || _ct('web.console.logs.empty');
        pathEl.textContent = d.path || '';
        view.scrollTop = view.scrollHeight;
    }}).catch(function(e) {{
        view.textContent = _ct('web.console.logs.failed_prefix') + (e.message || e);
    }}).finally(function() {{
        refresh.disabled = false;
    }});
}}

document.getElementById('log-modal').addEventListener('mousedown', function(e) {{
    if (e.target === this) closeLogs();
}});
document.addEventListener('keydown', function(e) {{
    if (e.key === 'Escape' && !document.getElementById('log-modal').hidden) closeLogs();
}});

function removeProject(idx, dir) {{
    if (!confirm(_ct('web.console.remove.confirm', {{dir: dir}}))) return;
    fetch('/api/remove', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{directory: dir}})
    }}).then(function(r) {{ return r.json(); }}).then(function(d) {{
        if (d.ok) showToast(d.message);
        else showToast(_ct('web.console.err_prefix') + d.error, 3000);
    }});
}}

function setDefaultProject(idx, dir) {{
    fetch('/api/default', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{project: idx}})
    }}).then(function(r) {{ return r.json(); }}).then(function(d) {{
        if (d.ok) showToast(d.message);
        else showToast(_ct('web.console.err_prefix') + d.error, 3000);
    }});
}}

function rebuildProject(idx, dir) {{
    showToast(_ct('web.console.rebuilding_toast'));
    fetch('/api/rebuild', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{directory: dir}})
    }}).then(function(r) {{ return r.json(); }}).then(function(d) {{
        if (d.ok) showToast(d.message);
        else showToast(_ct('web.console.err_prefix') + d.error, 3000);
    }});
}}

window.__nmExportBusy = window.__nmExportBusy || {{}};
function exportZip(idx, btn) {{
    if (window.__nmExportBusy[idx]) return;
    window.__nmExportBusy[idx] = true;
    var label = btn ? btn.textContent : '';
    if (btn) {{ btn.disabled = true; btn.textContent = _ct('web.console.export.busy_btn'); }}
    showToast(_ct('web.console.export.preparing'), 600000);
    var poll = setInterval(function() {{
        fetch('/api/export_progress?project=' + encodeURIComponent(idx), {{cache: 'no-store'}})
            .then(function(r) {{ return r.json(); }})
            .then(function(d) {{
                if (d && d.ok && d.active) {{
                    showToast(_ct('web.console.export.progress', {{msg: d.message || _ct('web.console.export.preparing_short')}}), 600000);
                }}
            }}).catch(function() {{}});
    }}, 700);
    function finish() {{
        clearInterval(poll);
        window.__nmExportBusy[idx] = false;
        if (btn) {{ btn.disabled = false; btn.textContent = label || _ct('web.console.export.btn'); }}
    }}
    fetch('/api/export_zip', {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{project: idx}})
    }}).then(function(r) {{
        var ct = (r.headers.get('Content-Type') || '').toLowerCase();
        if (ct.indexOf('application/json') >= 0) {{
            return r.json().then(function(d) {{
                throw new Error((d && d.error) ? d.error : _ct('web.console.export.failed'));
            }});
        }}
        if (!r.ok) throw new Error('HTTP ' + r.status);
        var cd = r.headers.get('Content-Disposition') || '';
        var m = cd.match(/filename="([^"]+)"/i);
        var name = (m && m[1]) ? m[1] : 'export.html.zip';
        return r.blob().then(function(blob) {{ return {{blob: blob, name: name}}; }});
    }}).then(function(o) {{
        var url = URL.createObjectURL(o.blob);
        var a = document.createElement('a');
        a.href = url;
        a.download = o.name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        finish();
        showToast(_ct('web.console.export.started'));
    }}).catch(function(e) {{
        finish();
        showToast(_ct('web.console.err_prefix') + (e.message || e), 4000);
    }});
}}

function refreshProjects(data) {{
    if (!data || !data.directories) return;
    var tbody = document.getElementById('projects');
    var html = '';
    var dirs = data.directories;
    var details = data.details || {{}};
    var defaultProject = data.default_project || null;
    if (dirs.length === 0) {{
        tbody.innerHTML = '<tr><td colspan="5" class="empty">' + escHtml(_ct('web.console.projects.empty')) + '</td></tr>';
        return;
    }}
    function escAttr(s) {{
        return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;').replace(/</g,'&lt;');
    }}
    function escOnclick(s) {{
        return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;');
    }}
    for (var i = 0; i < dirs.length; i++) {{
        var d = dirs[i];
        var name = d.split(/[/\\\\]/).pop();
        var detail = details[d] || {{}};
        var err = detail.error;
        var isDefault = (d === defaultProject);
        var statusText;
        if (err) {{
            statusText = '<span class="error">' + escHtml(err) + '</span>';
        }} else {{
            var files = detail.file_count || '?';
            var refLbl = detail.label_count || '?';
            var dtags = (detail.dtag_count !== undefined && detail.dtag_count !== null)
                ? detail.dtag_count : '?';
            var indexCount = detail.index_count || '?';
            var last = (detail.last_build || '?').substring(0, 19);
            statusText = escHtml(_ct('web.console.projects.status_summary', {{
                files: files, refs: refLbl, dtags: dtags, indices: indexCount, last: last
            }}));
        }}
        var defaultBadge = isDefault ? ' <span class="default-badge">' + escHtml(_ct('web.console.projects.default_badge')) + '</span>' : '';
        html += '<tr data-dir="' + escAttr(d) + '">';
        html += '<td><a href="/p/' + i + '/">' + escAttr(name) + '</a>' + defaultBadge + '</td>';
        html += '<td class="id">[' + i + ']</td>';
        html += '<td class="path">' + escAttr(d) + '</td>';
        html += '<td>' + statusText + '</td>';
        html += '<td class="actions">';
        var ocRebuild = 'rebuildProject(' + i + ', ' + JSON.stringify(d) + ')';
        var ocExport = 'exportZip(' + i + ', this)';
        var ocDefault = 'setDefaultProject(' + i + ', ' + JSON.stringify(d) + ')';
        var ocRemove = 'removeProject(' + i + ', ' + JSON.stringify(d) + ')';
        html += '<button onclick="' + escOnclick(ocRebuild) + '">' + escHtml(_ct('web.console.projects.btn_rebuild')) + '</button> ';
        html += '<button onclick="' + escOnclick(ocExport) + '">' + escHtml(_ct('web.console.projects.btn_export')) + '</button> ';
        html += '<button onclick="' + escOnclick(ocDefault) + '">' + escHtml(_ct('web.console.projects.btn_default')) + '</button> ';
        html += '<button class="danger" onclick="' + escOnclick(ocRemove) + '">' + escHtml(_ct('web.console.projects.btn_remove')) + '</button>';
        html += '</td></tr>';
    }}
    tbody.innerHTML = html;
}}

// WebSocket: listen for server-pushed events via shared bootstrap
{CLIENT_BOOTSTRAP_JS}
var onSse = window.NM_ON_EVENT || window.NM_ON_SSE;
onSse('directories_changed', function(e) {{
    var data = JSON.parse(e.data);
    refreshProjects(data);
}});
onSse('build_complete', function(e) {{
    var data = JSON.parse(e.data);
    refreshProjects(data);
}});
onSse('init', function(e) {{
    var data = JSON.parse(e.data);
    refreshProjects(data);
}});
onSse('default_changed', function(e) {{
    var data = JSON.parse(e.data);
    refreshProjects(data);
}});
onSse('language_changed', function() {{
    window.location.reload();
}});
onSse('cli_search', function(e) {{
    var data = JSON.parse(e.data);
    if (!data) return;
    try {{ sessionStorage.setItem('nm-sidebar-view', 'results'); }} catch (err) {{}}
    if (data.open_url) {{
        window.location.href = data.open_url;
        return;
    }}
    if (!data.query) return;
    var project = (data.project !== undefined && data.project !== null) ? data.project : 0;
    var sidParam = data.sid ? '&nm_sid=' + encodeURIComponent(data.sid) : '';
    window.location.href = '/p/' + project + '/?q=' + encodeURIComponent(data.query) + '&nm_search=1&nm_auto=1' + sidParam;
}});
onSse('cli_view', function(e) {{
    var data = JSON.parse(e.data);
    if (!data || !data.url) return;
    window.location.href = data.url;
}});

document.getElementById('dir-input').addEventListener('keydown', function(e) {{
    if (e.key === 'Enter') addProject();
}});
window.addEventListener('pageshow', function(e) {{
    if (e.persisted) window.location.reload();
}});
</script>
<script src="/console/nm-command-core.js"></script>
<script src="/console/nm-source-view.js"></script>
<script src="/console/nm-console.js"></script>
</body>
</html>
"""
