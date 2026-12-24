"""控制台的命令行（按 `:`）：help、nmr 子命令和公共命令（docs/web-cli.md §控制台）。

控制台没有当前工程，命令行的 cwd 是用户主目录。这里既验证服务端（脚本路由、cwd 兜底），
也用真浏览器跑一遍“按 : → 输入命令 → 看输出”。
"""

from __future__ import annotations

import http.client
import json
import time
from pathlib import Path

import pytest

from notemanager.daemon import NoteManagerDaemon
from notemanager.web import start_web_server

from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium


def _daemon(tmp_path: Path, monkeypatch) -> NoteManagerDaemon:
    import notemanager.daemon as DM

    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    d = NoteManagerDaemon()
    d._observers = {}
    return d


def test_console_asset_route_serves_only_whitelist(tmp_path, monkeypatch):
    d = _daemon(tmp_path, monkeypatch)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/console/nm-console.js")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        assert resp.status == 200
        assert "javascript" in (resp.getheader("Content-Type") or "")
        assert "nm-console-cmd" in body and "__nmConsoleCmd" in body

        # 白名单外一律 404（不是一个通用文件服务器）
        conn.request("GET", "/console/nm-cli.js")
        assert conn.getresponse().status == 404
        conn.request("GET", "/console/../../builder.py")
        assert conn.getresponse().status == 404

        # 控制台页面自己带上脚本与提示
        conn.request("GET", "/")
        html = conn.getresponse().read().decode("utf-8")
        assert '<script src="/console/nm-console.js"></script>' in html
        assert "控制台也能按" in html
    finally:
        server.shutdown()
        server.server_close()


def test_console_page_ships_help_topic_resolver(tmp_path, monkeypatch):
    """控制台页只加载共享核心（不加载平台脚本 notemanager.js）：:help <主题> 的主题解析
    必须随 nm-command-core.js 分发，否则控制台里 `:help 索引` 只会打开帮助首页。"""
    from notemanager.builder import _DEFAULT_JS

    core = (
        Path(__file__).resolve().parents[1]
        / "notemanager" / "renderer" / "assets" / "nm-command-core.js"
    ).read_text(encoding="utf-8")
    assert "window.nmHelp = {" in core
    assert "/help/_index/search_index.json" in core
    assert "'nm-help'" in core                # 命名窗口复用与笔记页一致
    assert "window.nmHelp = {" not in _DEFAULT_JS   # 单一来源：不再在平台脚本里重复一份

    d = _daemon(tmp_path, monkeypatch)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request("GET", "/")
        html = conn.getresponse().read().decode("utf-8")
        assert '<script src="/console/nm-command-core.js"></script>' in html
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def test_cli_cwd_defaults_to_home_without_project(tmp_path, monkeypatch):
    """页面不属于任何工程（控制台）时，nmr 子进程的 cwd 是用户主目录。"""
    d = _daemon(tmp_path, monkeypatch)
    seen: list[str] = []
    real_popen = __import__("subprocess").Popen

    class FakeProc:
        def __init__(self, *a, **kw):
            seen.append(str(kw.get("cwd")))
            self.stdout = __import__("io").BytesIO(b"")
            self.pid = 0

        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr("subprocess.Popen", lambda *a, **kw: FakeProc(*a, **kw))
    r = d.handle_cli({"argv": ["nmr", "status"], "client_id": ""})
    assert r.get("ok"), r
    assert seen and seen[0] == str(Path.home()), seen
    time.sleep(0.2)


BROWSER_SCRIPT = """
(async function () {
  var out = {};
  var sent = [];
  var realFetch = window.fetch;
  function tick(ms) { return new Promise(function (r) { setTimeout(r, ms || 60); }); }
  window.fetch = function (url, opts) {
    url = String(url);
    if (url.indexOf('/api/cli') !== 0) return realFetch.apply(this, arguments);
    var body = {};
    try { body = JSON.parse(opts && opts.body || '{}'); } catch (e) {}
    sent.push(body);
    return Promise.resolve({ok: true, status: 200,
      json: function () { return Promise.resolve({ok: true, job: 7}); }});
  };
  try {
    window.__nmConsoleCmd.open();                       // 等价于按 ':'（下面还有直接测按键的）
    out.open = document.getElementById('nm-console-cmd').classList.contains('open');
    out.focused = document.activeElement && document.activeElement.tagName === 'INPUT';

    window.__nmConsoleCmd.run('help');
    out.helpText = document.querySelector('#nm-console-cmd .nm-cc-out').textContent.slice(0, 80);

    window.__nmConsoleCmd.run('nmr add ~/notes');
    await tick();
    out.nmrSent = sent[0];
    out.nmrStatus = document.querySelector('#nm-console-cmd .nm-cc-status').textContent;

    window.__nmConsoleCmd.run('nmr remove "~/some dir"');
    await tick();
    out.rmSent = sent[1];
    out.addResolvable = !!window.NmCommands.resolve('add');
    out.openResolvable = !!window.NmCommands.resolve('open');
    out.configResolvable = !!window.NmCommands.resolve('config');

    window.__nmConsoleCmd.run('bogus');
    out.unknown = document.querySelector('#nm-console-cmd .nm-cc-out').textContent;
    window.__nmConsoleCmd.close();
    out.closed = !document.getElementById('nm-console-cmd').classList.contains('open');

    // 在输入框里按 ':' 不该弹出（打字时别打扰）
    var input = document.createElement('input');
    document.body.appendChild(input);
    input.dispatchEvent(new KeyboardEvent('keydown', {key: ':', bubbles: true, cancelable: true}));
    out.typingColonOpened = document.getElementById('nm-console-cmd').classList.contains('open');
    input.remove();
    // 在页面上按 ':' 弹出
    document.body.dispatchEvent(new KeyboardEvent('keydown', {key: ':', bubbles: true, cancelable: true}));
    out.colonOpened = document.getElementById('nm-console-cmd').classList.contains('open');

    // Tab 补全走与笔记页相同的共享补全实现；空输入列出当前上下文全部命令。
    window.__nmConsoleCmd.open();
    var ci = document.querySelector('#nm-console-cmd input');
    ci.value = 'he';
    ci.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
      bubbles: true, cancelable: true}));
    await tick(80);
    out.tabCompleted = ci.value;
    ci.value = '';
    ci.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
      bubbles: true, cancelable: true}));
    await tick(50);
    out.tabPopup = !!document.querySelector('.nm-vim-completion');
    out.tabItems = Array.prototype.map.call(
      document.querySelectorAll('.nm-vim-completion-item'),
      function (n) { return n.textContent; }
    );
    var firstSelected = document.querySelector('.nm-vim-completion-item.selected');
    var firstText = firstSelected ? firstSelected.textContent : null;
    ci.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', code: 'ArrowDown', keyCode: 40, which: 40,
      bubbles: true, cancelable: true}));
    var secondSelected = document.querySelector('.nm-vim-completion-item.selected');
    out.arrowSelected = secondSelected ? secondSelected.textContent : null;
    out.arrowMoved = out.arrowSelected && out.arrowSelected !== firstText;
    ci.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
      bubbles: true, cancelable: true}));
    out.arrowCompleted = ci.value;
    out.arrowPopupClosed = !document.querySelector('.nm-vim-completion');
    // :help :命令 在控制台直接定位命令说明（不用帮助索引全文搜索）。
    var openedHelp = [];
    var realOpen = window.open;
    window.open = function (url, target) { openedHelp.push({url: url, target: target}); return null; };
    window.__nmConsoleCmd.run('help :add');
    await tick();
    out.helpCommand = openedHelp[0] || null;
    window.open = realOpen;
    // :help <主题> 在控制台也直达最匹配的帮助页：主题解析随共享核心分发，不再退化成打开帮助首页。
    var helpIndex = {documents: [
      {type: 'chapter', title: '索引', path: 'ref.html#section-1'},
      {type: 'grep', title: 'ref', path: 'ref.html', text: '索引', snippet: '索引'}
    ]};
    var openedTopic = [];
    var fetchBefore = window.fetch;
    window.open = function (url, target) { openedTopic.push({url: url, target: target}); return null; };
    window.fetch = function (url) {
      if (url === '/help/_index/search_index.json') {
        return Promise.resolve({ok: true, json: function () { return Promise.resolve(helpIndex); }});
      }
      return fetchBefore.apply(this, arguments);
    };
    window.__nmConsoleCmd.run('help 索引');
    await tick(150);
    out.helpTopic = openedTopic[0] || null;
    window.open = realOpen;
    window.fetch = fetchBefore;
    // 控制台 q：尝试关闭窗口；这里只验证命令存在且调用 window.close。
    var closeCalls = 0;
    window.close = function () { closeCalls += 1; };
    out.qResolvable = !!window.NmCommands.resolve('q');
    window.__nmConsoleCmd.run('q');
    out.qCloseCalls = closeCalls;
    window.__nmConsoleCmd.close();
  } catch (e) { out.error = String(e); }
  return JSON.stringify(out);
})()
"""


@pytest.mark.skipif(
    __import__("shutil").which("chromium") is None
    and __import__("shutil").which("google-chrome") is None,
    reason="Chromium is not installed",
)
def test_console_command_line_in_browser(tmp_path, monkeypatch):
    d = _daemon(tmp_path, monkeypatch)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    cdp_port = 9411
    proc = _launch_cdp_chromium(cdp_port)
    ws = None
    try:
        ws = _cdp_page_ws(cdp_port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{port}/"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(0.8)
        r = ws.call(3, "Runtime.evaluate",
                    {"expression": BROWSER_SCRIPT, "returnByValue": True, "awaitPromise": True})
        assert "value" in r.get("result", {}), r
        out = json.loads(r["result"]["value"])
        assert not out.get("error"), out
        assert out["open"] is True and out["focused"] is True
        assert "help" in out["helpText"] and "nmr" in out["helpText"]
        assert out["nmrSent"]["argv"] == ["nmr", "add", "~/notes"]
        assert out["nmrSent"]["client_id"] is not None
        assert out["rmSent"]["argv"] == ["nmr", "remove", "~/some dir"]
        assert out["addResolvable"] is False and out["openResolvable"] is False, out
        assert out["configResolvable"] is True, out
        assert "不认识的命令" in out["unknown"]
        assert out["closed"] is True
        assert out["typingColonOpened"] is False        # 输入框里按冒号不弹
        assert out["colonOpened"] is True                # 页面上按冒号弹出
        assert out["tabCompleted"] == "help ", out
        assert out["tabPopup"] and "q" in out["tabItems"] and "nmr" in out["tabItems"], out
        assert out["arrowMoved"] is True, out
        assert out["arrowCompleted"] == out["arrowSelected"] + " ", out
        assert out["arrowPopupClosed"] is True, out
        assert out["helpCommand"] and out["helpCommand"]["url"].startswith(
            "/help/hotkey_cmd.html?q=%3Aadd&from="
        ), out
        assert out["helpCommand"]["url"].endswith("#nmr-命令"), out
        assert out["helpCommand"]["target"] == "nm-help", out
        # 普通主题（非 :命令）：解析帮助索引，直达最匹配的章节而不是帮助首页
        assert out["helpTopic"] and out["helpTopic"]["url"].startswith(
            "/help/ref.html?q=%E7%B4%A2%E5%BC%95&from="
        ), out
        assert out["helpTopic"]["url"].endswith("#section-1"), out
        assert out["helpTopic"]["target"] == "nm-help", out
        assert out["qResolvable"] is True and out["qCloseCalls"] == 1, out
    finally:
        if ws is not None:
            ws.close()
        proc.kill()
        server.shutdown()
        server.server_close()
