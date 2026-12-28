"""Regression tests for `nmr search grep:...` CLI/WebUI parity, auto-execution, and unique-hit auto-jump."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pytest
from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium, _run_browser  # noqa: E402

from notemanager import cli, daemon as daemon_mod, web
from notemanager.builder import full_build
from notemanager.indexer import search_project_entries


def test_cli_and_daemon_grep_use_live_source_lines_and_unique_open_url(tmp_path: Path, monkeypatch, capsys):
    nm_home = tmp_path / ".NoteManager"
    nm_home.mkdir()
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", nm_home)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", nm_home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", nm_home / "config.json.bak")

    proj = tmp_path / "notes"
    proj.mkdir()
    (proj / "intro.md").write_text("# 简介\n\n普通内容。\n", encoding="utf-8")
    (proj / "os").mkdir()
    (proj / "os" / "kernel.md").write_text(
        "# 内核笔记\n\n第一段不相关。\n\n这里讨论 Linux 调度器。\n\n后面又提到 Linux 内存管理。\n",
        encoding="utf-8",
    )
    full_build(proj)

    # Delete static search_index.json to prove live grep & SQLite index work without stale JSON
    static_json = proj / ".NoteManager" / "html" / "_index" / "search_index.json"
    if static_json.exists():
        static_json.unlink()

    hits = search_project_entries(proj, "grep:Linux")
    assert [(h["source_path"], h["line_start"]) for h in hits] == [
        ("os/kernel.md", 5),
        ("os/kernel.md", 7),
    ]

    # Unique target document -> jumps directly to first matching result with ?q= and highlight=5
    open_url = daemon_mod._first_search_hit_open_url(0, proj, "grep:Linux")
    assert open_url == "/p/0/os/kernel.html?q=grep%3ALinux&nm_search=1&highlight=5"

    # Add a second note also mentioning Linux -> no longer unique, returns None so WebUI shows list
    (proj / "intro.md").write_text("# 简介\n\n入门 Linux 环境准备。\n", encoding="utf-8")
    assert daemon_mod._first_search_hit_open_url(0, proj, "grep:Linux") is None

    # CLI cmd_search consumes nmrd's single search response directly (0 extra RPCs, 0 duplicate scans!)
    daemon = daemon_mod.NoteManagerDaemon()
    daemon._observers[str(proj)] = None
    scan_calls = []
    real_search_fn = daemon_mod.search_project_entries

    def counting_search(*a, **kw):
        scan_calls.append((a, kw))
        return real_search_fn(*a, **kw)

    monkeypatch.setattr(daemon_mod, "search_project_entries", counting_search)
    monkeypatch.setattr(cli, "_ensure_daemon", lambda: True)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: None)

    rpc_cmds = []

    def fake_send_command(payload, **kwargs):
        rpc_cmds.append(payload.get("cmd"))
        if payload.get("cmd") == "search":
            return daemon.handle_search(payload)
        raise AssertionError(f"Unexpected extra RPC payload: {payload}")

    monkeypatch.setattr(cli, "send_command", fake_send_command)
    args = SimpleNamespace(query="grep:Linux", project=None, target=None, new=None, cli=False, web=False)
    cli.cmd_search(args)
    out = capsys.readouterr().out
    assert rpc_cmds == ["search"], f"Expected a single search RPC, got {rpc_cmds}"
    assert len(scan_calls) == 1, f"Expected nmrd to scan project once, got {len(scan_calls)}"
    assert f"{(proj / 'intro.md').resolve()}:3:" in out
    assert f"{(proj / 'os' / 'kernel.md').resolve()}:5:" in out
    assert f"{(proj / 'os' / 'kernel.md').resolve()}:7:" in out


def test_cli_only_and_web_only_search_flags(tmp_path: Path, monkeypatch, capsys):
    nm_home = tmp_path / ".NoteManager"
    nm_home.mkdir()
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", nm_home)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", nm_home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", nm_home / "config.json.bak")

    proj = tmp_path / "notes"
    proj.mkdir()
    (proj / "a.md").write_text("# 甲\n\nLinux CLI flag test\n", encoding="utf-8")
    full_build(proj)

    daemon = daemon_mod.NoteManagerDaemon()
    daemon._observers[str(proj)] = None
    daemon._main_id = "nm-main"

    ws_events = []
    fake_client = SimpleNamespace(
        id="nm-main",
        path="/p/0/index.html",
        project=0,
        connected_at=1.0,
        last_active=2.0,
        dirty=False,
        supports_ack=False,
    )
    monkeypatch.setattr(daemon_mod.broadcaster, "list_clients", lambda: [fake_client])
    monkeypatch.setattr(
        daemon_mod.broadcaster,
        "get_client",
        lambda cid: fake_client if cid == "nm-main" else None,
    )
    monkeypatch.setattr(
        daemon_mod.broadcaster,
        "send_to",
        lambda cid, ev, data: ws_events.append((cid, ev, data)) or True,
    )

    monkeypatch.setattr(cli, "_ensure_daemon", lambda: True)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: None)
    monkeypatch.setattr(cli, "send_command", lambda payload, **kw: daemon.handle_search(payload))

    # 1. `--cli` / `-c`: prints matches in terminal, sends ZERO WebSocket events to browser!
    cli.cmd_search(SimpleNamespace(query="grep:Linux", project=None, target=None, new=None, cli=True, web=False))
    out_cli = capsys.readouterr().out
    assert f"{(proj / 'a.md').resolve()}:3:" in out_cli
    assert "没有可用的默认窗口" not in out_cli
    assert ws_events == []

    # 2. `--web` / `-w`: delivers to WebUI (with cached sid + results), prints ONLY status line in terminal!
    cli.cmd_search(SimpleNamespace(query="grep:Linux", project=None, target=None, new=None, cli=False, web=True))
    out_web = capsys.readouterr().out
    assert "grep:Linux" in out_web
    assert f"{(proj / 'a.md').resolve()}:3:" not in out_web
    assert len(ws_events) == 1
    assert ws_events[0][1] == "cli_search"
    assert ws_events[0][2]["sid"]
    assert len(ws_events[0][2]["results"]) == 1

    # 3. `--cli` combined with `--new` or `--id` is rejected with exit code 2
    with pytest.raises(SystemExit) as exc_info:
        cli.cmd_search(SimpleNamespace(query="grep:Linux", project=None, target=None, new="tmp", cli=True, web=False))
    assert exc_info.value.code == 2
    capsys.readouterr()

    # 4. `--web` when NO browser window is open exits with code 1 and clear hint
    monkeypatch.setattr(daemon_mod.broadcaster, "list_clients", lambda: [])
    monkeypatch.setattr(daemon_mod.broadcaster, "get_client", lambda cid: None)
    with pytest.raises(SystemExit) as exc_info2:
        cli.cmd_search(SimpleNamespace(query="grep:Linux", project=None, target=None, new=None, cli=False, web=True))
    assert exc_info2.value.code == 1
    out_nowin = capsys.readouterr().out
    assert "--new" in out_nowin


def test_mapped_search_unique_doc_with_fname_and_chapter_still_auto_opens(tmp_path: Path):
    proj = tmp_path / "notes"
    proj.mkdir()
    (proj / "Linux.md").write_text("# Linux\n\n系统概述。\n", encoding="utf-8")
    (proj / "other.md").write_text("# 其他\n\n无关笔记。\n", encoding="utf-8")
    full_build(proj)

    # Unprefixed "Linux" hits both chapter ("Linux") and fname ("Linux.md") of the same single note
    hits = search_project_entries(proj, "Linux")
    assert len(hits) >= 2
    open_url = daemon_mod._first_search_hit_open_url(0, proj, "Linux")
    assert open_url is not None
    assert open_url.startswith("/p/0/Linux.html?q=Linux&nm_search=1")


def test_webui_q_param_runs_grep_even_when_sidebar_was_on_toc(tmp_path: Path):
    """Opening `/p/0/index.html?q=grep%3ALinux&nm_search=1` (e.g. redirected from Console `/` on `nmr search`)
    must execute `/api/grep_start` and switch sidebar to results even when `nm-sidebar-view` was `'toc'`."""
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "a.md").write_text("# 甲\n\nLinux in A\n", encoding="utf-8")
    (proj / "b.md").write_text("# 乙\n\nLinux in B\n", encoding="utf-8")
    full_build(proj)

    grep_calls = []

    def api(handler):
        raw = handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}"
        body = json.loads(raw)
        if handler.path == "/api/grep_start":
            grep_calls.append(body)
            out = {"ok": True, "job_id": 1}
        elif handler.path == "/api/grep_status":
            out = {
                "ok": True,
                "done": True,
                "scanned": 2,
                "total": 2,
                "total_results": 2,
                "truncated": False,
                "results": [
                    {
                        "type": "grep",
                        "title": "a:3",
                        "path": "a.html",
                        "source_path": "a.md",
                        "line_start": 3,
                        "snippet": "Linux in A",
                        "text": "a.md",
                    },
                    {
                        "type": "grep",
                        "title": "b:3",
                        "path": "b.html",
                        "source_path": "b.md",
                        "line_start": 3,
                        "snippet": "Linux in B",
                        "text": "b.md",
                    },
                ],
            }
        else:
            out = {"ok": True}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    page = proj / ".NoteManager" / "html" / "index.html"
    # Simulate sessionStorage already having 'nm-sidebar-view' = 'toc' before notemanager.js runs
    raw_html = page.read_text(encoding="utf-8").replace(
        "<head>",
        "<head><script>try{sessionStorage.setItem('nm-sidebar-view','toc');}catch(e){}</script>",
        1,
    )
    page.write_text(raw_html, encoding="utf-8")

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var sr = document.getElementById('nm-sidebar-search-results');
    var btn = document.getElementById('nm-sidebar-view-results');
    out.input = document.getElementById('nm-search').value;
    out.resultsActive = btn && btn.classList.contains('active');
    out.resultsVisible = sr && sr.style.display !== 'none';
    out.itemCount = sr ? sr.querySelectorAll('.nm-result-item').length : 0;
    out.cleanedSearch = window.location.search;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1200); });
</script>"""
    res = _run_browser(
        page,
        script,
        suffix="?q=grep%3ALinux&nm_search=1",
        url_path="/p/0/",
        api_handler=api,
        budget_ms=9000,
    )
    assert "error" not in res, res
    assert grep_calls and grep_calls[0]["query"] == "Linux"
    assert res["input"] == "grep:Linux"
    assert res["resultsActive"] is True
    assert res["resultsVisible"] is True
    assert res["itemCount"] == 2
    assert "nm_search" not in res["cleanedSearch"]


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_e2e_cli_search_grep_from_console_and_unique_auto_jump_in_real_browser(tmp_path: Path, monkeypatch):
    """End-to-end real browser + real daemon + WebSocket:
    1) From Console `/`, `nmr search grep:Linux` (2 matching notes) auto-navigates to `/p/0/`,
       switches sidebar to results, and runs live `/api/grep_start` showing both hits.
    2) Next, `nmr search grep:UniqueKernelToken` (unique note `b.md` line 5) auto-jumps directly
       to `/p/0/b.html`, highlights line 5, and displays the grep hit in `b.html`'s sidebar.
    3) Pressing Enter in `#nm-search` on `/p/0/a.html` with `grep:UniqueKernelToken` also auto-jumps
       to `/p/0/b.html` via frontend `openFirst` without any reload loop."""
    import socket
    import time

    nm_home = tmp_path / ".NoteManager"
    nm_home.mkdir()
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", nm_home)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", nm_home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", nm_home / "config.json.bak")

    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "a.md").write_text("# 甲\n\n第一处 Linux 记录。\n", encoding="utf-8")
    (proj / "b.md").write_text(
        "# 乙\n\n普通段落。\n\n第二处 Linux 与 UniqueKernelToken 记录。\n",
        encoding="utf-8",
    )
    full_build(proj)

    daemon = daemon_mod.NoteManagerDaemon()
    daemon._observers[str(proj)] = None
    grep_start_calls = []
    orig_start_grep = daemon.start_grep_search

    def tracked_start_grep(*a, **kw):
        grep_start_calls.append((a, kw))
        return orig_start_grep(*a, **kw)

    daemon.start_grep_search = tracked_start_grep
    prev_daemon_ref = web.WebHandler.daemon_ref
    server = web.start_web_server(daemon, 0)
    port = server.server_address[1]
    base = f"http://127.0.0.1:{port}"

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        cdp_port = s.getsockname()[1]

    proc = _launch_cdp_chromium(cdp_port)
    ws = None

    def wait_until(pred, timeout=10.0):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = pred()
                if last:
                    return last
            except Exception:
                pass
            time.sleep(0.15)
        return None

    try:
        ws = _cdp_page_ws(cdp_port)
        ws.call(1, "Page.enable")

        # 1. Start on Console `/`
        ws.call(2, "Page.navigate", {"url": f"{base}/"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        assert wait_until(lambda: len(daemon.get_status()["data"]["clients"]) == 1)

        # Trigger `nmr search grep:Linux` (hits both a.md and b.md -> stays on /p/0/ and runs grep!)
        resp_multi = daemon.handle_search({"cmd": "search", "query": "grep:Linux"})
        assert resp_multi["ok"] is True and resp_multi["delivered"] is True, resp_multi

        def check_multi_results():
            r = ws.call(
                10,
                "Runtime.evaluate",
                {
                    "expression": """JSON.stringify({
                        path: location.pathname,
                        q: (document.getElementById('nm-search') || {}).value || '',
                        visible: !!(document.getElementById('nm-sidebar-search-results') && document.getElementById('nm-sidebar-search-results').style.display !== 'none'),
                        count: document.querySelectorAll('#nm-sidebar-search-results .nm-result-item').length
                    })""",
                    "returnByValue": True,
                },
            )
            val = json.loads(r.get("result", {}).get("value") or "{}")
            return val if (val.get("path") == "/p/0/" and val.get("count") == 2 and val.get("visible")) else None

        multi_state = wait_until(check_multi_results, timeout=10.0)
        assert multi_state is not None, "Multi-hit grep did not auto-run on WebUI"
        assert multi_state["q"] == "grep:Linux"

        # 2. Trigger `nmr search grep:UniqueKernelToken` -> auto-jumps directly to /p/0/b.html, highlights line 5, and shows sidebar hit!
        assert wait_until(lambda: len(daemon.get_status()["data"]["clients"]) == 1)
        resp_unique = daemon.handle_search({"cmd": "search", "query": "grep:UniqueKernelToken"})
        assert resp_unique["ok"] is True and resp_unique["delivered"] is True, resp_unique

        def check_unique_landed():
            r = ws.call(
                20,
                "Runtime.evaluate",
                {
                    "expression": """JSON.stringify({
                        path: location.pathname,
                        q: (document.getElementById('nm-search') || {}).value || '',
                        visible: !!(document.getElementById('nm-sidebar-search-results') && document.getElementById('nm-sidebar-search-results').style.display !== 'none'),
                        count: document.querySelectorAll('#nm-sidebar-search-results .nm-result-item').length,
                        hl: document.querySelectorAll('.nm-ref-highlight').length
                    })""",
                    "returnByValue": True,
                },
            )
            val = json.loads(r.get("result", {}).get("value") or "{}")
            return val if (val.get("path") == "/p/0/b.html" and val.get("count") == 1 and val.get("hl", 0) >= 1) else None

        unique_state = wait_until(check_unique_landed, timeout=10.0)
        assert unique_state is not None, "Unique grep hit did not auto-jump and highlight"
        assert unique_state["q"] == "grep:UniqueKernelToken"
        assert unique_state["visible"] is True
        # Both CLI-driven WebUI searches reused nmrd's single search snapshot without calling /api/grep_start!
        assert grep_start_calls == [], f"WebUI re-triggered duplicate /api/grep_start: {grep_start_calls}"

        # 3. Navigate to /p/0/a.html, type `grep:UniqueKernelToken` in #nm-search and press Enter -> frontend openFirst jumps to /p/0/b.html!
        ws.call(30, "Page.navigate", {"url": f"{base}/p/0/a.html"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        ws.call(
            31,
            "Runtime.evaluate",
            {
                "expression": """(function(){
                    var inp = document.getElementById('nm-search');
                    inp.value = 'grep:UniqueKernelToken';
                    inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
                    return true;
                })()""",
                "returnByValue": True,
            },
        )
        enter_state = wait_until(check_unique_landed, timeout=10.0)
        assert enter_state is not None, "Pressing Enter on unique grep hit did not auto-jump to b.html"
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        proc.kill()
        server.shutdown()
        server.server_close()
        web.WebHandler.daemon_ref = prev_daemon_ref

