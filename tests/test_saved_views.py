"""保存的搜索视图（命令面板 →「保存查询为视图」→ 首页「快捷视图」）。

回归：视图原来按 `nm-views:<project_id>` 分开存，project_id 由工程根路径派生。合并工程、
改目录名之后 id 变了，旧视图虽然还在 localStorage 里，首页却一个都不显示——看起来像功能
没了。现在统一存在 `nm-views` 里，旧的按工程存的那些在首次加载时迁移过来。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from notemanager.builder import full_build

from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "p"
    root.mkdir()
    (root / "a.rst").write_text("A\n=\n\n内容 alpha\n", encoding='utf-8')
    full_build(root)
    return root / ".NoteManager" / "html"


def _launch(ui: Path):
    import functools
    import http.server
    import socketserver
    import threading

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def translate_path(self, pth):
            pth = pth.split("?")[0]
            return super().translate_path(pth[3:] if pth.startswith("/p/") else pth.lstrip("/"))

    srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(H, directory=str(ui)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    cdp_port = 9413
    proc = _launch_cdp_chromium(cdp_port)
    ws = _cdp_page_ws(cdp_port)
    ws.call(1, "Page.enable")
    return srv, proc, ws, f"http://127.0.0.1:{port}/p/index.html"


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_saved_views_are_global_and_migrate_legacy_keys(tmp_path):
    ui = _project(tmp_path)
    srv, proc, ws, url = _launch(ui)
    try:
        ws.call(2, "Page.navigate", {"url": url})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(0.8)

        # 造两条“旧版本按工程存”的视图 + 一条共享视图，然后重新加载页面
        setup = """(function(){
          localStorage.clear();
          localStorage.setItem('nm-views:51ccf3b9fe80', JSON.stringify([{name:'旧工程视图', query:'grep:alpha'}]));
          localStorage.setItem('nm-views:deadbeef', JSON.stringify([
            {name:'旧工程视图', query:'grep:alpha'},   /* 与上一条同名：去重 */
            {name:'另一个', query:'chapter:A'}]));
          localStorage.setItem('nm-views', JSON.stringify([{name:'共享视图', query:'dtag:x'}]));
          return 'ok';
        })()"""
        assert ws.call(3, "Runtime.evaluate", {"expression": setup, "returnByValue": True})
        ws.call(4, "Page.reload")
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(1.0)

        probe = """(function(){
          var host = document.getElementById('nm-saved-views');
          var names = Array.prototype.map.call(host.querySelectorAll('.nm-saved-view a'),
            function (a) { return a.textContent; });
          var saved = JSON.parse(localStorage.getItem('nm-views') || '[]');
          return JSON.stringify({
            names: names,
            saved: saved.map(function (v) { return v.name; }),
            legacyKept: !!localStorage.getItem('nm-views:51ccf3b9fe80')
          });
        })()"""
        r = ws.call(5, "Runtime.evaluate", {"expression": probe, "returnByValue": True})
        out = json.loads(r["result"]["value"])
        assert out["names"] == ["共享视图", "旧工程视图", "另一个"], out
        assert out["saved"] == ["共享视图", "旧工程视图", "另一个"], out
        assert out["legacyKept"] is True, out      # 旧 key 保留，便于降级

        # 删除一条：写回共享 key，首页立刻少一个
        delete = """(function(){
          var btn = document.querySelector('#nm-saved-views .nm-saved-view-del');
          btn.click();
          return JSON.stringify(JSON.parse(localStorage.getItem('nm-views')).map(function (v) { return v.name; }));
        })()"""
        r = ws.call(6, "Runtime.evaluate", {"expression": delete, "returnByValue": True})
        assert json.loads(r["result"]["value"]) == ["旧工程视图", "另一个"], r
    finally:
        ws.close()
        proc.kill()
        srv.shutdown()


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_save_query_from_palette_goes_to_global_key(tmp_path):
    ui = _project(tmp_path)
    srv, proc, ws, url = _launch(ui)
    try:
        ws.call(2, "Page.navigate", {"url": url})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(0.8)
        script = """(function(){
          localStorage.clear();
          window.prompt = function () { return '我的视图'; };
          window.nmOpenCommandPalette();
          var input = document.getElementById('nm-cmd-input');
          input.value = 'grep:alpha';
          input.dispatchEvent(new Event('input', {bubbles: true}));
          return new Promise(function (resolve) {
            setTimeout(function () {
              var rows = Array.prototype.map.call(document.querySelectorAll('.nm-cmd-item .nm-cmd-title'),
                function (el) { return el.textContent; });
              var save = Array.prototype.filter.call(document.querySelectorAll('.nm-cmd-item'), function (row) {
                return row.textContent.indexOf('保存查询为视图') >= 0;
              })[0];
              if (save) save.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true}));
              setTimeout(function () {
                resolve(JSON.stringify({
                  rows: rows.slice(0, 8),
                  global_: JSON.parse(localStorage.getItem('nm-views') || '[]'),
                  legacy: Object.keys(localStorage).filter(function (k) { return k.indexOf('nm-views:') === 0; })
                }));
              }, 200);
            }, 500);
          });
        })()"""
        r = ws.call(3, "Runtime.evaluate",
                    {"expression": script, "returnByValue": True, "awaitPromise": True})
        assert "value" in r.get("result", {}), r
        out = json.loads(r["result"]["value"])
        assert any("保存查询为视图" in row for row in out["rows"]), out
        assert out["global_"] == [{"name": "我的视图", "query": "grep:alpha"}], out
        assert out["legacy"] == [], out           # 新保存只写共享 key
    finally:
        ws.close()
        proc.kill()
        srv.shutdown()


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_sidebar_search_has_save_view_button(tmp_path):
    """侧边栏搜索结果里要有显眼的“保存视图”按钮（命令面板里那个藏在结果后面，不好找）。"""
    ui = _project(tmp_path)
    srv, proc, ws, url = _launch(ui)
    try:
        ws.call(2, "Page.navigate", {"url": url})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(0.8)
        script = """(function(){
          localStorage.clear();
          window.prompt = function () { return '侧栏视图'; };
          var box = document.getElementById('nm-search');
          box.value = 'chapter:A';
          box.dispatchEvent(new Event('input', {bubbles:true}));
          return new Promise(function (resolve) {
            setTimeout(function () {
              var btn = document.querySelector('#nm-sidebar-search-results [data-nm-save-query]');
              var out = {hasButton: !!btn, label: btn ? btn.textContent : ''};
              if (btn) btn.click();
              setTimeout(function () {
                out.saved = JSON.parse(localStorage.getItem('nm-views') || '[]');
                resolve(JSON.stringify(out));
              }, 200);
            }, 500);
          });
        })()"""
        r = ws.call(3, "Runtime.evaluate",
                    {"expression": script, "returnByValue": True, "awaitPromise": True})
        assert "value" in r.get("result", {}), r
        out = json.loads(r["result"]["value"])
        assert out["hasButton"] is True, out
        assert out["label"].strip() == "保存视图", out
        assert out["saved"] == [{"name": "侧栏视图", "query": "chapter:A"}], out
    finally:
        ws.close()
        proc.kill()
        srv.shutdown()
