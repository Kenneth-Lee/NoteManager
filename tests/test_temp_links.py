"""引用定位（docs/temp-links.md）：分析报告（任意位置的 md）用标准链接 + #L11-28 引用别的笔记/代码，
目标在新标签页打开：笔记在渲染视图里高亮范围，代码文件开只读源码视图并定位行。"""
from __future__ import annotations

import http.client
import os
import json
import urllib.parse
from pathlib import Path

import pytest

from notemanager.links import line_from_fragment, first_line


def test_line_fragment_parsing():
    assert line_from_fragment("L11") == "11" and line_from_fragment("L11-28") == "11-28" and line_from_fragment("L3–9") == "3-9"
    assert line_from_fragment("section-two") == "" and line_from_fragment("") == ""
    assert first_line("11-28") == 11 and first_line("7") == 7 and first_line("") == 0


@pytest.fixture
def env(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    import notemanager.web as W
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    # 一个监控工程 + 工程外的分析报告和它引用的笔记/代码
    proj = tmp_path / "proj"; (proj / "sub").mkdir(parents=True)
    (proj / "sub" / "a.md").write_text("# T\n\n第一段\n\n第二段\n", encoding="utf-8")
    report = tmp_path / "report"
    report.mkdir()
    (report / "notes.rst").write_text("标题\n====\n\n" + "\n".join(f"第 {i} 行的内容，用来测试高亮。" for i in range(1, 30)) + "\n", encoding="utf-8")
    (report / "code.py").write_text("\n".join(f"def f{i}(): pass" for i in range(1, 30)) + "\n", encoding="utf-8")
    (report / "analysis.md").write_text(
        "# 分析\n\n"
        "[设计说明](notes.rst#L11-13) 以及 [工程笔记](../proj/sub/a.md#L5) 和 [源码](code.py#L7)\n\n"
        "# 宽松写法\n\n[范围](notes.rst#L20-L22) 和 [代码](code.py#L10-L12)\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(proj)
    d = DM.NoteManagerDaemon()
    d._observers[str(proj)] = None  # 只需要目录表，不需要真的 watcher
    server = W.start_web_server(d, 0)
    yield d, server, tmp_path
    server.shutdown(); server.server_close()


def _get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", path)
    r = conn.getresponse(); body = r.read(); conn.close()
    return r, body


def _post_json(port, path, payload):
    data = json.dumps(payload).encode("utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", path, data, {"Content-Type": "application/json", "Content-Length": str(len(data))})
    r = conn.getresponse(); body = r.read(); conn.close()
    return r, body


def test_temp_links_rewritten_same_tab_with_back_url(env):
    d, server, tmp = env
    url = d._render_temp_view(tmp / "report" / "analysis.md")
    page = _get(server.server_address[1], url)[1].decode("utf-8")
    # 笔记（工程外）→ /temp/open 带 line 与 from，新标签页；工程内笔记 → 工程页带 highlight；代码 → 临时页带 line
    assert 'href="/temp/open?file=' in page and "base=" in page and "from=analysis.md" in page and "line=11-13" in page, page
    assert "/p/0/sub/a.html?from_url=%2Ftemp%2F" in page and "highlight=5&from=analysis.md" in page, page
    assert "line=7" in page and 'target="_blank"' not in page, page          # 同页切换，不开新标签页
    assert page.count("from_url=%2Ftemp%2F") == 5, page                       # 每个链接都带“返回”地址
    assert "line=20-22" in page and "line=10-12" in page, page                 # #L20-L22 这种写法也认
    # 链接文字里没写行号的，渲染时补上
    assert '<span class="nm-ref-lines">L11–13</span></a>' in page and '<span class="nm-ref-lines">L7</span></a>' in page, page
    assert '<span class="nm-ref-lines">L5</span></a>' in page, page
    # 点开目标：/temp/open 重定向到带 highlight 的临时页；代码页带 line
    r, _ = _get(server.server_address[1], f"/temp/open?file={tmp / 'report' / 'notes.rst'}&base={tmp / 'report'}&line=11-13&from=analysis.md&from_url=%2Ftemp%2Fdeadbeef.html")
    assert r.status == 302 and "highlight=11-13" in r.headers["Location"] and "from=analysis.md" in r.headers["Location"], r.headers
    assert "from_url=%2Ftemp%2F" in r.headers["Location"], r.headers
    r, _ = _get(server.server_address[1], f"/temp/open?file={tmp / 'report' / 'code.py'}&base={tmp / 'report'}&line=7&from=analysis.md")
    assert r.status == 302 and "line=7" in r.headers["Location"], r.headers
    code_page = _get(server.server_address[1], r.headers["Location"])[1].decode("utf-8")
    assert "在「源文件」页签" in code_page and "def f7(): pass" in code_page
    # 不支持的类型 / 越界路径拒绝
    r, _ = _get(server.server_address[1], f"/temp/open?file={tmp / 'report' / 'x.exe'}&base={tmp / 'report'}")
    assert r.status in (400, 404)
    r, _ = _get(server.server_address[1], f"/temp/open?file=/etc/hostname&base={tmp / 'report'}")
    assert r.status == 403
    # 报告用绝对路径引用别处的源码：链接带签名，/temp/open 只认带签名的
    (tmp / "report" / "abs.md").write_text(f"[源码]({tmp / 'code_elsewhere.py'}#L3)\n", encoding="utf-8")
    (tmp / "code_elsewhere.py").write_text("a = 1\nb = 2\nc = 3\n", encoding="utf-8")
    d._render_temp_view(tmp / "report" / "abs.md")
    import glob
    page2 = max(glob.glob(str(tmp / ".NoteManager" / "temp_views" / "*.html")), key=lambda x: __import__("os").path.getmtime(x))
    page2 = open(page2, encoding="utf-8").read()
    m = __import__("re").search(r'href="(/temp/open\?[^"]*code_elsewhere[^"]*)"', page2)
    assert m and "sig=" in m.group(1), page2[-800:]
    r, _ = _get(server.server_address[1], m.group(1).replace("&amp;", "&"))
    assert r.status == 302 and "line=3" in r.headers["Location"], (r.status, r.headers.get("Location"))
    nosig = m.group(1).replace("&amp;", "&").split("&sig=")[0]
    r, _ = _get(server.server_address[1], nosig)
    assert r.status == 403, r.status
    # CLI：nmr view 文件#L11-28
    resp = d.handle_view({"file": str(tmp / "report" / "notes.rst") + "#L11-28", "new": True})
    assert resp["ok"] and resp["url"].endswith("#L11-28"), resp
    resp = d.handle_view({"file": str(tmp / "report" / "code.py") + "#L4", "new": True})
    assert resp["ok"] and "line=4" in resp["url"], resp
    resp = d.handle_view({"file": str(tmp / "proj" / "sub" / "a.md") + "#L5", "new": True})
    assert resp["ok"] and "/p/0/sub/a.html" in resp["url"] and resp["url"].endswith("#L5"), resp


def test_highlight_range_in_render_view(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    src = "标题\n====\n\n第一段在这里。\n\n第二段也在。\n\n.. code-block:: python\n\n    print('x')\n\n第三段收尾。\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    // 用 ?highlight= 打开：渲染视图里高亮对应块，不切到源码页签
    history.replaceState(null, '', '?highlight=7-9&from=analysis.md');
    window.__nmHighlightSourceRange(6, 10);
    var hl = Array.prototype.map.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { return el.tagName + ':' + el.textContent.trim().slice(0, 12); });
    out.hl = hl;
    out.chip = (document.getElementById('nm-ref-chip') || {}).textContent || '';
    out.sourceTabActive = document.querySelector('.nm-tab[data-tab="source"]').classList.contains('active');
    window.__nmHighlightSourceRange(4, 4);
    out.hl3 = Array.prototype.map.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { return el.textContent.trim().slice(0, 8); });
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert any("第二段" in x for x in r["hl"]) and any("print" in x for x in r["hl"]), r   # 6-10 行：第二段 + 代码块
    assert "L6-10" in r["chip"] and "analysis.md" in r["chip"], r
    assert r["sourceTabActive"] is False, r
    assert r["hl3"] == ["第一段在这里。"], r


def test_code_temp_page_opens_readonly_source_at_line(env):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    d, server, tmp = env
    url = d._render_temp_view(tmp / "report" / "code.py")
    page = d.get_temp_view_dir() / url.split("/")[-1]
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.src = document.querySelector('.nm-tab[data-tab="source"]').classList.contains('active');
    out.render = document.querySelector('.nm-tab[data-tab="render"]').classList.contains('active');
    out.readonly = window.__nmCM ? window.__nmCM.getOption('readOnly') : null;
    out.mode = window.__nmCM ? window.__nmCM.getMode().name : null;
    out.cursor = window.__nmCM ? window.__nmCM.getCursor().line + 1 : null;
    out.note = (document.querySelector('.nm-quickfix-note') || {}).textContent || '';
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1800); });
</script>"""
    r = _run_browser(page, script, url_path="/temp/", suffix="?line=7&from=analysis.md")
    assert "error" not in r, r
    assert r["src"] and not r["render"] and r["readonly"] is False, r
    assert r["mode"] == "python" and r["cursor"] == 7, r
    assert "在「源文件」页签" in r["note"], r


def test_code_modes_load_without_errors(env):
    """每个声称支持的后缀都能开只读源码视图：mode 能解析、页面没有脚本错误（rust mode 依赖的
    simplemode addon 不在 npm 包里，曾经让整个页面弹错误横幅）。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    d, server, tmp = env
    from notemanager.links import TEMP_CODE_EXTS
    import re as _re
    js = (Path(__file__).resolve().parent.parent / "notemanager" / "renderer" / "assets" / "nm-source-view.js").read_text(encoding="utf-8")
    block = js[js.index("var CODE_MODES = {"):]
    CODE_MODES = {m.group(1): (None if m.group(2) == "null" else m.group(2)) for m in _re.finditer(r"'(\.[a-z]+)': (null|'[^']*'|\{)", block)}
    assert len(CODE_MODES) >= 24, CODE_MODES
    for ext, mode in CODE_MODES.items():
        assert ext in TEMP_CODE_EXTS, ext
        f = tmp / "report" / f"sample{ext}"
        f.write_text("x = 1\ny = 2\n", encoding="utf-8")
        url = d._render_temp_view(f)
        page = d.get_temp_view_dir() / url.split("/")[-1]
        script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try { out.errors = (window.__nmErrors || []).map(function (e) { return String(e && e.message || e); }); out.mode = window.__nmCM ? window.__nmCM.getMode().name : null; }
  catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
        r = _run_browser(page, script, url_path="/temp/", suffix="?line=2")
        assert "error" not in r and r["errors"] == [], (ext, r)
        if mode:
            assert r["mode"] not in (None, "null"), (ext, r)


def test_highlight_prefers_block_starting_with_line_text(tmp_path):
    """源码行是一个列表项“- Markdown。”而文档前面某段也提到 Markdown：起点要选以该文本开头的块（列表项），
    不是第一个包含它的段落。"""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    src = ("标题\n====\n\n这里先提一下 Markdown 是什么，还有别的词。\n\n"
           "- Markdown。\n  John Gruber 定义。\n- reST。\n\n结尾一段。\n")
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.__nmHighlightSourceRange(6, 8);
    out.hl = Array.prototype.map.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { return el.tagName + ':' + el.textContent.trim().slice(0, 10); });
    location.hash = "#L10-10";
    setTimeout(function () {
      out.hl9 = Array.prototype.map.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { return el.textContent.trim().slice(0, 6); });
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?highlight=5-6&from=x.md")
    assert "error" not in r, r
    assert r["hl"] and r["hl"][0].startswith("LI:Markdown") and len(r["hl"]) == 2, r   # 两个列表项
    assert r["hl9"] == ["结尾一段。"], r                                            # hashchange 重新高亮


def test_static_revalidation_uses_exact_etag(env, tmp_path):
    """Last-Modified 只有秒级精度：同一秒内重建两次后，浏览器拿旧时间戳来问不能答 304
    （否则 :wq 后页面停在旧内容）。以 ETag（纳秒 mtime + 大小）为准。"""
    import http.client
    d, server, tmp = env
    html = tmp / "proj" / ".NoteManager" / "html" / "sub" / "a.html"

    def get(headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        c.request("GET", "/p/0/sub/a.html", headers=headers)
        r = c.getresponse(); body = r.read(); c.close()
        return r.status, dict(r.getheaders()), body

    status, headers, first = get({})
    assert status == 200 and headers.get("ETag") and "Last-Modified" in headers, headers
    etag = headers["ETag"]
    status, _, _ = get({"If-None-Match": etag, "If-Modified-Since": headers["Last-Modified"]})
    assert status == 304
    # 同一秒内重建：浏览器还拿旧时间戳/旧 ETag 来问 → 必须 200 给新内容
    html.write_text((first if isinstance(first, str) else first.decode("utf-8")) + "<p>new-content</p>", encoding="utf-8")
    status, h2, body = get({"If-None-Match": etag, "If-Modified-Since": headers["Last-Modified"]})
    assert status == 200 and b"new-content" in body and h2["ETag"] != etag, (status, h2)
    status, _, _ = get({"If-None-Match": h2["ETag"]})
    assert status == 304


def test_temp_index_lists_existing_pages(env):
    d, server, tmp = env
    d._render_temp_view(tmp / "report" / "notes.rst")
    r, body = _get(server.server_address[1], "/temp/")
    text = body.decode("utf-8")
    assert r.status == 200
    assert "临时页面" in text and "notes.rst" in text
    assert "/temp/" in text and "返回控制台" in text
    assert "清理源文件不存在的记录" in text and "清空全部临时记录" in text
    assert "只删除临时页面记录" in text
    assert "/console/nm-console.js" in text and "/console/nm-command-core.js" in text
    assert '<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">' in text


def test_temp_source_save_endpoint_updates_source(env):
    d, server, tmp = env
    source = tmp / "report" / "notes.rst"
    url = d._render_temp_view(source)
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    r, body = _post_json(server.server_address[1], "/api/save_temp_source", {
        "temp_key": key,
        "content": "标题\n====\n\n接口保存\n",
    })
    assert r.status == 200, body
    result = json.loads(body)
    assert result["ok"] is True and result["temp"] is True, result
    assert "接口保存" in source.read_text(encoding="utf-8")
    page = _get(server.server_address[1], url)[1].decode("utf-8")
    assert "接口保存" in page


def test_temp_check_does_not_reload_for_renderer_change_or_same_content_touch(env):
    d, server, tmp = env
    source = tmp / "report" / "notes.rst"
    url = d._render_temp_view(source)
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    port = server.server_address[1]
    q = urllib.parse.urlencode({"file": str(source), "key": key, "open_id": "tab-1"})

    # Renderer code updated: an already open temp page must stay put (it picks
    # up the new renderer on the next manual load).
    d._current_temp_renderer_signature = lambda: "different-renderer"
    r, body = _get(port, "/temp/check?" + q)
    result = json.loads(body)
    assert r.status == 200 and result["reload"] is False, result
    assert result.get("renderer_stale") is True, result

    # A touch that leaves the content unchanged must not reload either.
    st = source.stat()
    os.utime(source, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    r, body = _get(port, "/temp/check?" + q)
    result = json.loads(body)
    assert r.status == 200 and result["reload"] is False, result
    meta = json.loads((d.get_temp_view_dir() / f"{key}.meta.json").read_text(encoding="utf-8"))
    assert meta["mtime_ns"] == source.stat().st_mtime_ns, meta

    # Real content changes still reload normally.
    source.write_text(source.read_text(encoding="utf-8") + "新增内容\n", encoding="utf-8")
    r, body = _get(port, "/temp/check?" + q)
    result = json.loads(body)
    assert result["reload"] is True, result
    page = _get(port, url)[1].decode("utf-8")
    assert "新增内容" in page


def test_temp_cleanup_api_skips_open_and_never_touches_source(env):
    d, server, tmp = env
    source = tmp / "report" / "notes.rst"
    url = d._render_temp_view(source)
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    d.mark_temp_open(key, "open-tab")

    r, body = _post_json(server.server_address[1], "/api/temp_cleanup", {"mode": "all"})
    assert r.status == 200, body
    result = json.loads(body)
    assert result["ok"] is True and key in result["skipped_open"], result
    assert (d.get_temp_view_dir() / f"{key}.html").is_file()

    d.mark_temp_closed(key, "open-tab")
    r, body = _post_json(server.server_address[1], "/api/temp_cleanup", {"mode": "all"})
    result = json.loads(body)
    assert result["ok"] is True and key in result["deleted"], result
    assert (d.get_temp_view_dir() / f"{key}.html").is_file() is False
    assert source.is_file() and "测试高亮" in source.read_text(encoding="utf-8")


def test_temp_check_keeps_record_open_until_page_releases(env):
    d, server, tmp = env
    source = tmp / "report" / "notes.rst"
    url = d._render_temp_view(source)
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    port = server.server_address[1]
    q = urllib.parse.urlencode({"file": str(source), "key": key, "open_id": "tab-1"})
    r, _ = _get(port, "/temp/check?" + q)
    assert r.status == 200

    r, body = _post_json(port, "/api/temp_cleanup", {"mode": "all"})
    result = json.loads(body)
    assert key in result["skipped_open"], result
    assert (d.get_temp_view_dir() / f"{key}.html").is_file()

    r, body = _post_json(port, "/api/temp_close", {"key": key, "open_id": "tab-1"})
    assert r.status == 200 and json.loads(body)["ok"] is True
    r, body = _post_json(port, "/api/temp_cleanup", {"mode": "all"})
    assert key in json.loads(body)["deleted"]


def test_temp_index_marks_open_records(env):
    d, server, tmp = env
    url = d._render_temp_view(tmp / "report" / "notes.rst")
    key = url.rsplit("/", 1)[-1][:-len(".html")]
    d.mark_temp_open(key, "tab-1")
    r, body = _get(server.server_address[1], "/temp/")
    text = body.decode("utf-8")
    assert r.status == 200
    assert "正在打开" in text
    assert f'data-key="{key}"' not in text  # 打开的记录不给删除按钮


def test_temp_index_has_common_colon_command_line(env):
    """临时页面列表也必须用公共命令面板/冒号命令行，:help、:nmr 等命令共用一套实现。"""
    import random
    import time
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _launch_cdp_chromium, _cdp_page_ws

    d, server, tmp = env
    port = random.randint(21000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{server.server_port}/temp/"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(1.0)
        probe = """(function () {
          var ev = new KeyboardEvent('keydown', {key: ':', code: 'Colon', bubbles: true, cancelable: true});
          document.dispatchEvent(ev);
          var cmd = document.getElementById('nm-console-cmd');
          var input = cmd && cmd.querySelector('input');
          return JSON.stringify({
            prevented: ev.defaultPrevented,
            open: !!cmd && cmd.classList.contains('open'),
            focus: !!input && document.activeElement === input,
            commands: !!window.NmCommands,
            nmrHook: typeof window.__nmNmrCommand === 'function',
            console: !!window.__nmConsoleCmd,
            help: !!window.NmCommands && !!window.NmCommands.resolve('help'),
            nmr: !!window.NmCommands && !!window.NmCommands.resolve('nmr')
          });
        })()"""
        r = ws.call(3, "Runtime.evaluate", {"expression": probe, "returnByValue": True})
        out = json.loads(r["result"]["value"])
        assert out["prevented"] and out["open"] and out["focus"], out
        assert out["commands"] and out["console"] and out["nmrHook"], out
        assert out["help"] and out["nmr"], out
    finally:
        if ws:
            ws.close()
        proc.terminate()
        proc.wait(timeout=5)
