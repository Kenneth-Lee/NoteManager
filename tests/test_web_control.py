import threading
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
    assert "id=\"dir-input\"" in page
    assert "id=\"add-status\"" in page
    assert "id=\"pick-dir-btn\"" not in page
    assert "浏览" not in page
    assert "/api/logs" in page
    assert "/api/add_async" in page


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
    html = '<html><head></head><body class="page"><main>hi</main></body></html>'
    injected = web._inject_after_body_open(html, banner)
    assert injected.startswith('<html><head></head><body class="page">' + banner)
    assert injected.endswith("<main>hi</main></body></html>")
    # 没有 body 的片段保持原样
    assert web._inject_after_body_open("<div>x</div>", banner) == "<div>x</div>"
