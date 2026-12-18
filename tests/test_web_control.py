import json
import os
import re
import socketserver
import struct
import threading
from notemanager import __version__
from pathlib import Path

from notemanager import daemon, web
from notemanager.daemon import NoteManagerDaemon


def test_log_tail_reads_last_lines(monkeypatch, tmp_path):
    monkeypatch.setattr(daemon, "HOME_NM_DIR", tmp_path)
    (tmp_path / "daemon.log").write_text("one\ntwo\nthree\n", encoding="utf-8")
    result = NoteManagerDaemon.get_log_tail(object.__new__(NoteManagerDaemon), 2)
    assert result["ok"] is True
    assert result["text"] == "two\nthree"
    assert result["path"].endswith("daemon.log")


def _fake_daemon():
    fake = object.__new__(NoteManagerDaemon)
    fake._lock = threading.Lock()
    fake._observers = {}
    fake.config = {}
    fake.get_pending_config_changes = lambda: {
        "changed": False, "fields": [], "error": None,
    }
    return fake


def test_control_panel_has_popup_logs_and_manual_path_add(monkeypatch):
    page = web._render_panel(_fake_daemon())
    assert "id=\"log-modal\"" in page
    assert "id=\"log-view\"" in page
    assert '<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">' in page
    assert "id=\"dir-input\"" in page
    assert "id=\"add-status\"" in page
    assert "id=\"pick-dir-btn\"" not in page
    assert ">浏览<" not in page   # 不提供“浏览目录”按钮（bootstrap 注释里有“浏览器”一词）
    assert "/api/logs" in page
    assert "/api/add_async" in page
    assert "/api/export_progress" in page
    assert "__nmExportBusy" in page


def test_control_panel_marks_stale_projects():
    fake = _fake_daemon()
    fake._stale_dirs_lock = threading.Lock()
    fake._stale_dirs = {"/data/notes": "启动时检测到源文件或渲染资源变化"}
    fake._observers = {"/data/notes": "/data/notes"}
    page = web._render_panel(fake)
    assert "需要重建" in page
    assert "stale" in page
    assert "启动时检测到源文件或渲染资源变化" in page


def test_control_panel_without_stale_projects_has_no_banner():
    fake = _fake_daemon()
    fake._stale_dirs_lock = threading.Lock()
    fake._stale_dirs = {}
    fake._observers = {"/data/notes": "/data/notes"}
    page = web._render_panel(fake)
    assert "需要重建" not in page


def test_stale_reason_for_matches_raw_and_resolved_keys(tmp_path):
    fake = _fake_daemon()
    fake._stale_dirs_lock = threading.Lock()
    fake._stale_dirs = {str(tmp_path): "reason-a"}
    assert web._stale_reason_for(fake, str(tmp_path)) == "reason-a"
    fake._stale_dirs = {str(tmp_path.resolve()): "reason-b"}
    assert web._stale_reason_for(fake, str(tmp_path)) == "reason-b"
    assert web._stale_reason_for(fake, str(tmp_path) + "/") == "reason-b"


def test_stale_banner_injection_and_helpers():
    banner = web._stale_banner_html("/data/notes", "启动时检测到源文件或渲染资源变化")
    assert "nm-stale-banner" in banner
    assert "/api/rebuild" in banner
    assert "nmr rebuild" in banner
    assert "启动时检测到源文件或渲染资源变化" in banner
    assert "刷新页面" in banner
    assert "尚未自动重建" in banner
    html = '<html><head></head><body class="page"><main>hi</main></body></html>'
    injected = web._inject_after_body_open(html, banner)
    assert injected.startswith('<html><head></head><body class="page">' + banner)
    assert injected.endswith("<main>hi</main></body></html>")
    # 没有 body 的片段保持原样
    assert web._inject_after_body_open("<div>x</div>", banner) == "<div>x</div>"


def test_cli_in_webui_runs_nmr_subprocess_and_streams_output(tmp_path, monkeypatch):
    """:nmr 子命令：daemon 起真正的 nmr 子进程（不调 cli.main），输出逐行经 SSE 推给发起页面；
    只允许 nmr/notemanager 自己的命令，不解释管道/重定向；kill 能终止。

    这个用例需要一个真实可达的 daemon：`nmr status --json` 子进程会回连 socket。
    用临时 HOME + 一个只回答 status 的 TCP server，避免依赖测试机上是否运行 daemon。
    """
    import time as _t
    from notemanager.daemon import NoteManagerDaemon

    nm_dir = tmp_path / ".NoteManager"
    nm_dir.mkdir()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(daemon, "HOME_NM_DIR", nm_dir)
    monkeypatch.setattr(daemon, "DAEMON_FILE", nm_dir / "daemon.json")
    monkeypatch.setattr(daemon, "CONFIG_FILE", nm_dir / "config.json")
    monkeypatch.setattr(daemon, "CONFIG_BACKUP_FILE", nm_dir / "config.json.bak")

    class StatusHandler(socketserver.BaseRequestHandler):
        def handle(self):
            header = self.request.recv(4)
            length = struct.unpack(">I", header)[0]
            raw = b""
            while len(raw) < length:
                raw += self.request.recv(length - len(raw))
            req = json.loads(raw.decode("utf-8"))
            assert req.get("cmd") == "status", req
            data = {
                "version": __version__,
                "pid": os.getpid(),
                "port": self.server.server_address[1],
                "web_port": 0,
                "transport": "tcp",
                "directory_count": 0,
                "directories": [],
                "details": {},
                "startup_complete": True,
            }
            payload = json.dumps({"ok": True, "data": data}, ensure_ascii=False).encode("utf-8")
            self.request.sendall(struct.pack(">I", len(payload)) + payload)

    server = socketserver.TCPServer(("127.0.0.1", 0), StatusHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        (nm_dir / "daemon.json").write_text(json.dumps({
            "pid": os.getpid(),
            "port": server.server_address[1],
            "web_port": 0,
            "transport": "tcp",
            "socket_path": "",
        }), encoding="utf-8")
        d = NoteManagerDaemon()
        for bad in (["ls"], ["nmr", "status", "|", "grep"], ["nmr", "status", ">", "out.txt"], ["nmr", "x\ny"], []):
            r = d.handle_cli({"argv": bad, "client_id": ""})
            assert r["ok"] is False and "error" in r, (bad, r)
        sent = []
        import notemanager.web as W
        orig = W.broadcaster.send_to
        W.broadcaster.send_to = lambda cid, ev, data=None: (sent.append((ev, dict(data or {}))), True)[1]
        try:
            r = d.handle_cli({"argv": ["nmr", "status", "--json"], "client_id": "page-1"})
            assert r["ok"] and r["job"] >= 1, r
            job = d._cli_jobs[r["job"]]
            for _ in range(100):
                if job.get("code") is not None:
                    break
                _t.sleep(0.1)
            assert job["code"] == 0, job["lines"][-5:]
            text = "\n".join(job["lines"])
            assert '"pid"' in text and '"directories"' in text, text[-300:]
            kinds = [ev for ev, _ in sent]
            assert kinds[0] == "cli_output" and kinds[-1] == "cli_done" and sent[-1][1]["code"] == 0, kinds
            assert all(sent[i][1]["job"] == r["job"] for i in range(len(sent)))
            # 结束后再 kill：已结束
            assert d.handle_cli_kill({"job": r["job"]})["already"] is True
            assert d.handle_cli_kill({"job": 9999})["ok"] is False
            # 长命令被 kill：sleep 不在 nmr 里，用 rebuild 之类不好造；这里验证 kill 路径不抛错即可
        finally:
            W.broadcaster.send_to = orig
    finally:
        server.shutdown()
        server.server_close()


def test_control_panel_shows_version_notes_and_dismissable_first_steps(tmp_path):
    page = web._render_panel(_fake_daemon())
    assert f'<span class="nm-version" title="版本">{__version__}</span>' in page
    assert 'href="/help/版本历史.html"' in page and "nm-version-date" not in page, page
    assert 'href="/temp/"' in page and "临时页面" in page, page
    assert 'id="first-steps-close"' in page and "nm-first-steps-seen" in page
    # 真浏览器：点 × 卡片收起、localStorage 记版本号
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    tmp_path.mkdir(exist_ok=True)
    (tmp_path / "index.html").write_text("<html><body>x</body></html>", encoding="utf-8")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var card = document.getElementById('first-steps');
    out.shownBefore = card.style.display !== 'none';
    document.getElementById('first-steps-close').click();
    out.hiddenAfter = card.style.display === 'none';
    out.stored = localStorage.getItem('nm-first-steps-seen');
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 300); });
</script>"""
    injected = page.replace("</body>", script + "</body>")
    r = _run_browser(tmp_path / "index.html", "", serve_mutator=lambda path, n: injected)
    assert "error" not in r, r
    assert r["shownBefore"] and r["hiddenAfter"] and r["stored"] == __version__, r


def test_watcher_syncs_new_asset_from_external_editor(tmp_path):
    """外部编辑器往 _static 拷一张新图：watcher 要把它同步到 html 目录（以前 _is_target 直接排除
    非文档文件，资源同步那条分支永远走不到，页面里是裂图）。"""
    import time
    from notemanager import watcher as W
    from notemanager.builder import full_build
    root = tmp_path / "proj"; (root / "_static").mkdir(parents=True)
    (root / "a.rst").write_text("T\n=\n\n图\n", encoding="utf-8")
    full_build(root)
    handler = W.NoteEventHandler(root)
    src = tmp_path / "new.png"
    src.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    dest = root / "_static" / "新图.png"
    dest.write_bytes(src.read_bytes())

    class Ev:  # watchdog 事件的最小替身
        is_directory = False; src_path = str(dest); dest_path = str(dest)
    handler.on_created(Ev())
    deadline = time.time() + 5
    out = root / ".NoteManager" / "html" / "_static" / "新图.png"
    while time.time() < deadline and not out.is_file():
        time.sleep(0.1)
    assert out.is_file() and out.read_bytes() == dest.read_bytes()
    dest.unlink()
    class EvDel:
        is_directory = False; src_path = str(dest)
    handler.on_deleted(EvDel())
    deadline = time.time() + 5
    while time.time() < deadline and out.is_file():
        time.sleep(0.1)
    assert not out.is_file()
