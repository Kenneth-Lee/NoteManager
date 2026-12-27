"""源码评审（docs/source-review.md）：quickfix 记录、源码扫描配对、构建集成与浏览器呈现。"""

from __future__ import annotations

import json
from pathlib import Path

from notemanager.builder import full_build
from notemanager.review import (
    ReviewRecord, ReviewSet, pair_ref_lines, scan_ref_sites,
)

from test_browser_editor_smoke import _make_project, _run_browser


def test_quickfix_roundtrip_keeps_zero_line():
    rec = ReviewRecord(path="a.md", line=0, col=1, level="warn", message="无行号")
    line = rec.to_quickfix()
    assert line.startswith("a.md:0:1: warn: "), line
    back = ReviewRecord.from_quickfix(line)
    assert back is not None and back.line == 0 and back.level == "warn"
    assert ReviewRecord.from_quickfix("# 注释行") is None
    short = ReviewRecord.from_quickfix("12:3: error: 省略路径")
    assert short is not None and short.line == 12 and short.col == 3 and short.level == "error"


def test_scan_ref_sites_rst_roles_and_toctree_in_document_order():
    src = "标题\n=====\n\n.. toctree::\n   :maxdepth: 1\n\n   a/index\n   c/x\n\n见 :ref:`label-1` 与 :ref:`标题 <label-2>`\n"
    sites = scan_ref_sites(src, "rst")
    keys = [s[0] for s in sites]
    # toctree 条目是相对本文档的路径（#docrel-），:ref: 仍是 #ref-
    assert keys == ["#docrel-a/index", "#docrel-c/x", "#ref-label-1", "#ref-label-2"], keys
    assert [s[1] for s in sites] == [7, 8, 10, 10]
    assert sites[2][2] < sites[3][2]  # 同行按列


def test_scan_ref_sites_markdown_links():
    src = "见 [a](x.md#sec) 和 <y.rst> 以及 [b](https://e.com/z)\n"
    sites = scan_ref_sites(src, "md")
    assert [s[0] for s in sites] == ["x.md#sec", "y.rst"], sites
    assert sites[0][1] == 1 and sites[0][2] > 1


def test_pair_ref_lines_uses_first_unused_site_regardless_of_record_order():
    rs = ReviewSet(source_rel="x.rst")
    # 解析器先产出 #ref- 再产出 #doc-，与文档顺序相反
    r_ref = rs.add("error", "引用未解析"); rs.ref_pairs.append((r_ref, "#ref-z"))
    r_doc = rs.add("info", "文档引用"); rs.ref_pairs.append((r_doc, "#docrel-a"))
    pair_ref_lines(rs, ".. toctree::\n\n   a\n\n:ref:`z`\n", "rst")
    assert (r_doc.line, r_ref.line) == (3, 5)
    # 同 key 两次出现按先后对应，配不到的保持 0
    rs2 = ReviewSet(source_rel="x.rst")
    a = rs2.add("info", "1"); rs2.ref_pairs.append((a, "#ref-q"))
    b = rs2.add("info", "2"); rs2.ref_pairs.append((b, "#ref-q"))
    c = rs2.add("info", "3"); rs2.ref_pairs.append((c, "#ref-none"))
    pair_ref_lines(rs2, ":ref:`q`\n:ref:`q`\n", "rst")
    assert (a.line, b.line, c.line) == (1, 2, 0)


def test_builder_writes_quickfix_diag_with_lines(tmp_path: Path):
    src = ("标题\n=====\n\n正文 :ref:`nope` 未解析。\n\n"
           ".. toctree::\n\n   other\n\n正文二\n")
    ui = _make_project(tmp_path, src, ext=".rst")
    (ui.parent.parent / "other.rst").write_text("Other\n=====\n", encoding="utf-8")
    full_build(ui.parent.parent)
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    lines = [ln for ln in diag.splitlines() if ln.strip()]
    assert any(ln.startswith("a.rst:4:4: error: ") and "nope" in ln for ln in lines), diag
    assert any(ln.startswith("a.rst:8:") and ": info: 文档引用" in ln for ln in lines), diag
    assert any(ln.startswith("a.rst:2:1: info: 块 2 标题") for ln in lines), diag
    # 产物内嵌同一份记录
    html = (ui / "a.html").read_text(encoding="utf-8")
    m = html.index('id="nm-review">')
    payload = json.loads(html[html.index(">", m) + 1: html.index("</script>", m)])
    assert any(": error: " in ln for ln in payload["lines"])
    assert 'data-nm-errors="1"' in html


def test_builder_markdown_keyword_link_is_warn_with_line(tmp_path: Path):
    src = "# T\n\n第一段\n\n见 [标签](dtag:foo,bar) 链接与 [文档](other.md)。\n"
    ui = _make_project(tmp_path, src)
    (ui.parent.parent / "other.md").write_text("# Other\n", encoding="utf-8")
    full_build(ui.parent.parent)
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.md:5:8: warn: 关键词引用「标签」未在构建期解析，由浏览器端搜索解析" in diag, diag   # 多标签查询不在构建期解析
    html = ui.joinpath("a.html").read_text(encoding="utf-8")
    assert 'href="#" data-nm-keyword-ref="dtag:foo,bar">标签</a>' in html, html
    assert "a.md:5:" in diag and ": info: 链接重写 other.md → other.html" in diag, diag
    assert "标题" not in diag.split(": info: 链接重写")[0], diag   # 不再有纯计数


def test_browser_renders_review_list_badge_and_gutter_mark(tmp_path: Path):
    src = "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n\n:dtag:`x`\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var tab = document.querySelector('.nm-tab[data-tab="warnings"]');
      tab.click();
      out.items = document.querySelectorAll('.nm-review-item').length;
      out.errors = document.querySelectorAll('.nm-review-item.error').length;
      out.badge = (tab.querySelector('.nm-tab-badge') || {}).textContent || '';
      out.firstErrLine = (document.querySelector('.nm-review-item.error .nm-review-loc') || {}).textContent;
      // 点一条记录：进入诊断分屏（源码 + 列表并排），光标落到该行，列表仍可见
      document.querySelector('.nm-review-item.error').click();
      var cm = window.__nmCM;
      out.cursorAfterClick = cm ? cm.getCursor().line + 1 : -1;
      out.diagSplit = document.body.classList.contains('nm-split');
      out.diagSplitClass = document.body.classList.contains('nm-split-diag');
      out.viewFlag = document.body.getAttribute('data-nm-view');
      out.sourceDisp = getComputedStyle(document.getElementById('nm-panel-source')).display;
      out.listVisible = getComputedStyle(document.getElementById('nm-panel-warnings')).display !== 'none';
      // 诊断分屏里点“渲染”页签退出
      document.querySelector('.nm-tab[data-tab="render"]').click();
      out.afterTab = {diag: document.body.classList.contains('nm-split-diag'), view: document.body.getAttribute('data-nm-view')};
      // 显示 info：info 行按行序混入本笔记组
      var infoBtn = Array.prototype.filter.call(document.querySelectorAll('.nm-review-filter'), function (b) { return b.textContent.indexOf('info') === 0; })[0];
      out.hadInfoBtn = !!infoBtn;
      out.infoHiddenBefore = Array.prototype.filter.call(document.querySelectorAll('.nm-review-item'), function (el) { return el.className.indexOf('info') >= 0; }).length;
      // 分屏后编辑器 gutter 有 warn/error 标记
      window.nmSetSplit(true);
      setTimeout(function () {
        var cm2 = window.__nmCM;
        var marks = cm2.getLineHandle(5).gutterMarkers || {};
        out.markOnLine5 = !!marks['nm-review-gutter'];
        out.markText = marks['nm-review-gutter'] ? marks['nm-review-gutter'].textContent : '';
        document.title = JSON.stringify(out);
      }, 800);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>"""
    result = _run_browser(page, script)
    assert "error" not in result, result
    assert result["errors"] == 1, result
    assert result["badge"] == "1", result
    assert result["firstErrLine"].startswith("a.rst:6"), result
    assert result["cursorAfterClick"] == 6, result
    assert result["diagSplitClass"] is True and result["diagSplit"] is False, result
    assert result["viewFlag"] == "split-diag", result
    assert result["sourceDisp"] != "none" and result["listVisible"], result
    assert result["afterTab"] == {"diag": False, "view": "render"}, result
    assert result["hadInfoBtn"] is True and result["infoHiddenBefore"] == 0, result
    assert result["markOnLine5"] is True and result["markText"] == "×", result


def test_toolbar_buttons_only_in_render_view(tmp_path: Path):
    """「外部编辑」「分屏」只在渲染视图出现：编辑源码时不开外部编辑器，看诊断时无需分屏；
    渲染分屏中保留退出/同步、隐藏外部编辑。"""
    ui = _make_project(tmp_path, "# T\n\n正文\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      function disp(id) { var el = document.getElementById(id); return el ? getComputedStyle(el).display : 'missing'; }
      function clickTab(n) { document.querySelector('.nm-tab[data-tab="' + n + '"]').click(); }
      var ext = document.getElementById('nm-open-external'); if (ext) ext.style.display = '';
      out.render = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), sync: disp('nm-sync-btn')};
      clickTab('source');
      out.source = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), view: document.body.getAttribute('data-nm-view')};
      clickTab('warnings');
      out.warnings = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), view: document.body.getAttribute('data-nm-view')};
      window.nmSetDiagSplit(true);
      out.diagSplit = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), view: document.body.getAttribute('data-nm-view')};
      window.nmSetSplit(true);
      out.split = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), sync: disp('nm-sync-btn'), view: document.body.getAttribute('data-nm-view')};
      window.nmSetSplit(false);
      out.back = {ext: disp('nm-open-external'), split: disp('nm-split-btn'), view: document.body.getAttribute('data-nm-view')};
    } catch (e) { out.error = String(e); }
    document.title = JSON.stringify(out);
  }, 900);
});
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert r["render"]["split"] != "none" and r["render"]["sync"] == "none", r
    assert r["source"]["split"] == "none" and r["source"]["ext"] == "none" and r["source"]["view"] == "source", r
    assert r["warnings"]["split"] == "none" and r["warnings"]["ext"] == "none" and r["warnings"]["view"] == "warnings", r
    assert r["diagSplit"]["split"] == "none" and r["diagSplit"]["view"] == "split-diag", r
    assert r["split"]["split"] != "none" and r["split"]["sync"] != "none" and r["split"]["ext"] == "none", r
    assert r["back"]["split"] != "none" and r["back"]["view"] == "render", r


def test_diag_split_sse_build_complete_refreshes_review_artifacts(tmp_path):
    """真链路：诊断分屏（非渲染分屏）中保存抑制窗口内 build_complete 到达，
    页面的派生产物（渲染面板、评审记录、列表、gutter 标记）必须原地换新。
    以前只有渲染分屏会刷新，其他布局整个被吞掉，用户 :w 后看诊断/渲染都是旧的。"""
    import html as html_mod
    import http.server
    import random
    import threading
    import time

    from test_browser_editor_smoke import _cdp_page_ws, _launch_cdp_chromium

    ui = _make_project(tmp_path, "标题\n=====\n\n:ref:`old-one` 在第四行\n", ext=".rst")
    page = ui / "a.html"
    original = page.read_text(encoding="utf-8")
    trigger = threading.Event()
    a_counts: dict[str, int] = {}

    def mutated_html() -> str:
        doc = original.replace("old-one", "new-two")
        el = doc[doc.index('id="nm-review">'):]
        old_payload = el[el.index(">") + 1: el.index("</script>")]
        payload = json.loads(html_mod.unescape(old_payload))
        payload["lines"] = [ln.replace("old-one", "new-two").replace("a.rst:4:", "a.rst:3:") + " (v2)"
                            if ": error: " in ln else ln for ln in payload["lines"]]
        new_payload = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        doc = doc.replace(old_payload, new_payload)
        return doc.replace('data-nm-errors="1"', 'data-nm-errors="1" data-nm-v2="1"')

    class SseHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(page.parent), **k)

        def translate_path(self, path):
            if path.startswith("/p/0/"):
                path = path[len("/p/0"):]
            return super().translate_path(path)

        def do_GET(self):
            if self.path.startswith("/api/ws"):
                from notemanager.web import ws_accept_handshake, ws_encode_event, ws_read_frame
                if not ws_accept_handshake(self):
                    return
                trigger.wait(timeout=20)
                try:
                    self.wfile.write(ws_encode_event("build_complete", {"directory": "x", "project": 0}))
                    self.wfile.flush()
                    ws_read_frame(self.rfile)
                except Exception:
                    pass
                self.close_connection = True
                return
            if self.path == "/nm-trigger":
                trigger.set()
                self.send_response(204)
                self.end_headers()
                return
            if self.path.endswith("/a.html"):
                a_counts[self.path] = a_counts.get(self.path, 0) + 1
                if a_counts[self.path] >= 2:
                    data = mutated_html().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            super().do_GET()

        def log_message(self, *a):  # noqa: A002
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SseHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{server.server_port}/p/0/a.html"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time.sleep(1.2)
        probe = """(function () {
          return new Promise(function (resolve) {
            var out = {};
            window.nmSetDiagSplit(true);
            window.__nmSuppressBuildReload = true;
            fetch('/nm-trigger').catch(function () {});
            var t0 = Date.now();
            (function poll() {
              var rp = document.getElementById('nm-panel-render');
              var list = document.getElementById('nm-review-list');
              var marks = document.querySelectorAll('.nm-review-mark');
              var fresh = rp.textContent.indexOf('new-two') >= 0;
              if (fresh) {
                out.renderFresh = true;
                out.listHasV2 = list.textContent.indexOf('(v2)') >= 0;
                out.errLoc = (list.querySelector('.nm-review-item.error .nm-review-loc') || {}).textContent;
                out.marks = Array.prototype.map.call(marks, function (m) { return m.title; });
                out.markedLine = (function () { var cm = window.__nmCM; for (var i = 0; i < cm.lineCount(); i++) { var h = cm.getLineHandle(i); if (h.gutterMarkers && h.gutterMarkers['nm-review-gutter']) return i + 1; } return -1; })();
                out.split = document.body.classList.contains('nm-split');
                out.diagSplit = document.body.classList.contains('nm-split-diag');
                out.status = (document.getElementById('nm-source-status') || {}).textContent;
                resolve(JSON.stringify(out));
                return;
              }
              if (Date.now() - t0 > 8000) { resolve(JSON.stringify({timeout: true, head: rp.textContent.slice(0, 80)})); return; }
              setTimeout(poll, 200);
            })();
          });
        })()"""
        r = ws.call(3, "Runtime.evaluate", {"expression": probe, "awaitPromise": True, "returnByValue": True})
        value = r.get("result", {}).get("value")
        assert value, r
        out = json.loads(value)
        assert out.get("renderFresh") is True, out
        assert out["diagSplit"] is True and out["split"] is False, out
        assert out["listHasV2"] is True, out
        assert out["errLoc"].startswith("a.rst:3"), out
        assert len(out["marks"]) == 1 and "new-two" in out["marks"][0] and out["markedLine"] == 3, out
    finally:
        if ws:
            ws.close()
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        server.shutdown()
        server.server_close()


def test_quickfix_file_recognition_and_index(tmp_path: Path):
    """quickfix 文件（内容全是 quickfix 行的 .txt）：仍然照常渲染成正文页（原文可读可复制），
    正文顶部加一行说明；额外写 _index/quickfix 索引、页面 meta 标记 quickfix_file 以便自动进入
    列表模式。不产生构建期评审记录。普通 .txt 笔记不受影响。"""
    from notemanager.review import looks_like_quickfix_list

    assert looks_like_quickfix_list("# 注释\n\nsub/a.md:3:1: error: 有问题\nsub/a.md:9: warn: 另一条\n")
    assert not looks_like_quickfix_list("# 只有注释\n")
    assert not looks_like_quickfix_list("sub/a.md:3:1: error: 记录\n\n这是正文一段，不是记录\n")
    root = tmp_path / "project"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "a.md").write_text("# T\n\n第一段\n", encoding="utf-8")
    (root / "LOC-x.txt").write_text("# 清单\nsub/a.md:3:1: error: 第一段有问题\nsub/a.md:1:1: info: 标题\n", encoding="utf-8")
    (root / "plain.txt").write_text("普通笔记\n", encoding="utf-8")
    full_build(root)
    html_dir = root / ".NoteManager" / "html"
    idx = json.loads((html_dir / "_index" / "quickfix" / "LOC-x.json").read_text(encoding="utf-8"))
    assert idx["lines"] == ["sub/a.md:3:1: error: 第一段有问题", "sub/a.md:1:1: info: 标题"], idx
    assert idx["paths"] == ["sub/a.md"]
    page = (html_dir / "LOC-x.html").read_text(encoding="utf-8")
    assert '"quickfix_file": "LOC-x.txt"' in page and "nm-quickfix-note" in page
    assert 'data-nm-qf-open="LOC-x.txt"' in page and "作为 quickfix 清单处理" in page
    # 正文就是原文（以前整个被一行提示取代）
    assert "sub/a.md:3:1: error: 第一段有问题" in page and "<pre" in page, page[-2000:]
    assert (html_dir / "plain.html").read_text(encoding="utf-8").count("普通笔记") >= 1
    # 构建期评审记录只给普通笔记
    assert (html_dir / "_diag" / "sub" / "a.txt").exists()
    assert not (html_dir / "_diag" / "LOC-x.txt").exists()
    assert "<pre" in (html_dir / "plain.html").read_text(encoding="utf-8")


def test_resolve_targets_three_kinds(tmp_path: Path):
    """当前工程优先 → 其他工程 → 外部（url=None）。路径重复时只解析一次。"""
    from notemanager.review import resolve_targets

    a = tmp_path / "A"; b = tmp_path / "B"
    (a / "n").mkdir(parents=True); (b / "n").mkdir(parents=True)
    (a / "n" / "x.md").write_text("x", encoding="utf-8")
    (b / "n" / "x.md").write_text("x", encoding="utf-8")
    (b / "only.md").write_text("o", encoding="utf-8")
    out = resolve_targets(["n/x.md", "only.md", "nope.md"], [a, b], current_project=0)
    assert out["n/x.md"]["kind"] == "current" and out["n/x.md"]["project"] == 0
    assert out["n/x.md"]["url"] == "/p/0/n/x.html" and out["n/x.md"]["abs"].endswith("A/n/x.md")
    assert out["only.md"]["kind"] == "project" and out["only.md"]["url"] == "/p/1/only.html"
    assert out["nope.md"] == {"path": "nope.md", "kind": "external", "project": -1, "rel": "nope.md", "url": None}
    out2 = resolve_targets(["n/x.md"], [a, b], current_project=1)
    assert out2["n/x.md"]["kind"] == "current" and out2["n/x.md"]["project"] == 1


def test_browser_list_mode_indexes_other_notes(tmp_path: Path):
    """列表模式：?qf=file:<清单>&nm_path=<本笔记> 时，本笔记记录可定位（带 gutter 标记），
    其他笔记的记录作为索引可点击，跳转 URL 携带 qf 与 nm_path；徽标按本笔记 error 计数。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    page = ui / "a.html"
    lines = ["a.rst:6:6: error: 本笔记这一行有问题", "a.rst:3:1: warn: 本笔记警告",
             "sub/b.md:4:1: error: 别的笔记", "outside/zz.md:1:1: warn: 外部"]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-t.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        import json as _j
        length = int(handler.headers.get("Content-Length", 0))
        handler.rfile.read(length)
        body = _j.dumps({"ok": True, "targets": {
            "a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"},
            "sub/b.md": {"kind": "project", "project": 0, "url": "/p/0/sub/b.html"},
            "outside/zz.md": {"kind": "external", "project": -1, "url": None},
        }}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body))); handler.end_headers(); handler.wfile.write(body)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.view = document.body.getAttribute('data-nm-view');
    out.diagSplit = document.body.classList.contains('nm-split-diag');
    out.groups = Array.prototype.map.call(document.querySelectorAll('.nm-review-group'), function (g) { return g.textContent; });
    out.order = Array.prototype.map.call(document.querySelectorAll('#nm-review-list > .nm-review-item'), function (e) { var l = e.querySelector('.nm-review-loc'); return l ? l.textContent.trim() : ''; });
    out.cur = document.querySelectorAll('.nm-review-item:not(.other)').length;
    out.other = document.querySelectorAll('.nm-review-item.other').length;
    out.badge = (document.querySelector('.nm-tab-badge') || {}).textContent;
    out.summary = (document.querySelector('.nm-warnings-panel > .nm-review-summary') || {}).textContent;
    out.info = (document.querySelector('#nm-review-list > .nm-review-summary') || {}).textContent;
    out.otherText = (document.querySelector('.nm-review-item.other') || {}).textContent;
    out.marked = (function () { var cm = window.__nmCM, out2 = []; for (var i = 0; i < cm.lineCount(); i++) { var h = cm.getLineHandle(i); if (h.gutterMarkers && h.gutterMarkers['nm-review-gutter']) out2.push(i + 1); } return out2; })();
    out.cursor = window.__nmCM.getCursor().line + 1;
    // 点“别的笔记”的跳转 URL：目标页 + qf（列表保持）+ nm_path（它指涉的路径）+ nm_line
    var rec = window.nmDiag.state.records.filter(function (r) { return r.path === 'sub/b.md'; })[0];
    out.href = window.nmDiag.navigateUrl(rec);
    out.extHref = window.nmDiag.navigateUrl(window.nmDiag.state.records.filter(function (r) { return r.path === 'outside/zz.md'; })[0]);
    var backBtn = Array.prototype.filter.call(document.querySelectorAll('#nm-review-list .nm-diag-split-btn'), function (b) { return b.textContent.indexOf('放弃') >= 0; })[0];
    out.back = !!backBtn;
    out.backText = (backBtn || {}).textContent;
    // 会话保持：模拟一次不带 qf 的导航（侧栏点文件/重建重载），模式不应中断
    out.stored = sessionStorage.getItem('nm-qf');
    history.replaceState({}, '', location.pathname);
    window.nmDiag.reload();
    setTimeout(function () {
      out.afterNav = {qf: window.nmDiag.state.qf, other: document.querySelectorAll('.nm-review-item.other').length,
                      info: (document.querySelector('#nm-review-list > .nm-review-summary') || {}).textContent.slice(0, 20)};
      document.title = JSON.stringify(out);
    }, 600);
    return;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 2200); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-t.txt&nm_path=a.rst&nm_line=6", api_handler=api_handler)
    assert "error" not in r, r
    assert r["diagSplit"] is True and r["view"] == "split-diag", r
    # 平铺一份列表（清单顺序），不再分“本笔记/其他笔记”两组；每行带目标文件名
    assert r["groups"] == [], r
    assert r["cur"] == 2 and r["other"] == 2, r
    assert r["badge"] == "1" and r["summary"].startswith("error 1 · warn 1 · info 0（本笔记）"), r
    assert "共 4 条" in r["info"] and "2 条在其他笔记" in r["info"], r
    assert r["order"] == ["a.rst:6:6", "a.rst:3", "b.md:4", "zz.md:1"], r
    assert r["marked"] == [3, 6], r
    assert r["cursor"] == 6, r
    assert "[外部]" in r["otherText"] or "[工程" in r["otherText"] or "sub/b.md — " in (r["otherText"] or ""), r
    assert r["back"] is True and r["backText"] == "放弃 quickfix 模式", r
    assert r["href"] == "/p/0/sub/b.html?qf=file%3ALOC-t.txt&nm_path=sub%2Fb.md&nm_line=4", r
    assert r["extHref"] is None, r
    assert r["stored"] == "file:LOC-t.txt" and r["afterNav"]["qf"] == "file:LOC-t.txt", r
    assert r["afterNav"]["other"] == 2 and r["afterNav"]["info"].startswith("quickfix 列表"), r


def test_hash_nm_review_opens_diag_split_and_jumps(tmp_path: Path):
    """nmr diag 导入后 daemon 推送 …#nm-review[=行]：页面加载即进入诊断分屏并定位到该行。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.view = document.body.getAttribute('data-nm-view');
    out.diagSplit = document.body.classList.contains('nm-split-diag');
    out.cursor = window.__nmCM ? window.__nmCM.getCursor().line + 1 : -1;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="#nm-review=6")
    assert "error" not in r, r
    assert r["diagSplit"] is True and r["view"] == "split-diag", r
    assert r["cursor"] == 6, r


def test_rst_block_facts_and_hints(tmp_path: Path):
    """块级渲染事实：每个块记“渲染器认成了什么”（行范围、类型、块属性），可疑形态附提示
    但不改级别；section 不与标题重复；列表项内部 paragraph 不记；Markdown 无行号不记。"""
    src = ("标题\n=====\n\n第一段。\n1.第一项没空格\n\n列表：::\n\n   字面块\n\n"
           "- 正常项\n- 第二项\n\n.. cnote:: 注释块\n\n   内容\n")
    ui = _make_project(tmp_path, src, ext=".rst")
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.rst:2:1: info: 块 2 标题，深度 0" in diag, diag
    assert "a.rst:4:1: info: 块 4-5 paragraph（13 字），深度 0。提示：若本意是枚举列表" in diag, diag
    assert "a.rst:7:1: info: 块 7 paragraph（4 字），深度 0" in diag, diag
    assert "a.rst:9:1: info: 块 9 literal_block，深度 0" in diag, diag
    assert "a.rst:11:1: info: 块 11 bullet_list（2 项），深度 0" in diag, diag
    assert "深度 2" not in diag, diag
    assert " 节，" not in diag, diag
    assert "提示：若本意是字面块" not in diag, diag   # `::` 后空行正确，不提示
    # 嵌套 section 下的段落仍是顶层块事实
    src2 = "根\n==\n\n小节\n----\n\n更深\n~~~~\n\n深层段落。\n\n- 项\n"
    (tmp_path / "nested").mkdir()
    ui2 = _make_project(tmp_path / "nested", src2, ext=".rst")
    d2 = (ui2 / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.rst:10:1: info: 块 10 paragraph（5 字），深度 0" in d2, d2
    assert "a.rst:12:1: info: 块 12 bullet_list（1 项），深度 0" in d2, d2
    assert "深度 2" not in d2, d2


def test_browser_hides_info_by_default_but_keeps_line_order(tmp_path: Path):
    """级别只是显示开关：info 默认隐藏；打开后与 error/warn 混在同一条按行排列的序列里。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n.. note:: 提示块\n\n   内容\n\n:ref:`nope` 未解析\n", ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    var lines = function () { return Array.prototype.map.call(document.querySelectorAll('#nm-review-list > .nm-review-item'), function (e) { return (e.querySelector('.nm-review-loc') || {}).textContent; }); };
    out.hiddenInfo = lines();
    var btn = Array.prototype.filter.call(document.querySelectorAll('.nm-review-filter'), function (b) { return b.textContent.indexOf('info') === 0; })[0];
    out.infoBtn = btn.textContent;
    btn.click();
    out.shownInfo = lines();
    out.allDirectChildren = document.querySelectorAll('#nm-review-list > .nm-review-item').length === document.querySelectorAll('#nm-review-list .nm-review-item').length;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["hiddenInfo"] == ["a.rst:10"], r                     # 只有 error 可见
    assert r["infoBtn"].startswith("info "), r
    nums = [int(x.split(":")[1]) for x in r["shownInfo"]]
    assert nums[:5] == [2, 4, 6, 6, 8] and 10 in nums, r            # 按行顺序混排，不分级别
    assert nums == sorted(nums), r
    assert r["allDirectChildren"] is True, r


def test_hash_nm_review_opens_diag_split_and_jumps(tmp_path: Path):
    """nmr diag 导入后 daemon 推送 …#nm-review[=行]：页面加载即进入诊断分屏并定位到该行。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.view = document.body.getAttribute('data-nm-view');
    out.diagSplit = document.body.classList.contains('nm-split-diag');
    out.cursor = window.__nmCM ? window.__nmCM.getCursor().line + 1 : -1;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="#nm-review=6")
    assert "error" not in r, r
    assert r["diagSplit"] is True and r["view"] == "split-diag", r
    assert r["cursor"] == 6, r


def test_rst_block_facts_and_hints(tmp_path: Path):
    """块级渲染事实：每个块记“渲染器认成了什么”（行范围、类型、块属性），可疑形态附提示
    但不改级别；section 不与标题重复；列表项内部 paragraph 不记；Markdown 无行号不记。"""
    src = ("标题\n=====\n\n第一段。\n1.第一项没空格\n\n列表：::\n\n   字面块\n\n"
           "- 正常项\n- 第二项\n\n.. cnote:: 注释块\n\n   内容\n")
    ui = _make_project(tmp_path, src, ext=".rst")
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.rst:2:1: info: 块 2 标题，深度 0" in diag, diag
    assert "a.rst:4:1: info: 块 4-5 paragraph（13 字），深度 0。提示：若本意是枚举列表" in diag, diag
    assert "a.rst:7:1: info: 块 7 paragraph（4 字），深度 0" in diag, diag
    assert "a.rst:9:1: info: 块 9 literal_block，深度 0" in diag, diag
    assert "a.rst:11:1: info: 块 11 bullet_list（2 项），深度 0" in diag, diag
    assert "深度 2" not in diag, diag
    assert " 节，" not in diag, diag
    assert "提示：若本意是字面块" not in diag, diag   # `::` 后空行正确，不提示
    # 嵌套 section 下的段落仍是顶层块事实
    src2 = "根\n==\n\n小节\n----\n\n更深\n~~~~\n\n深层段落。\n\n- 项\n"
    (tmp_path / "nested").mkdir()
    ui2 = _make_project(tmp_path / "nested", src2, ext=".rst")
    d2 = (ui2 / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.rst:10:1: info: 块 10 paragraph（5 字），深度 0" in d2, d2
    assert "a.rst:12:1: info: 块 12 bullet_list（1 项），深度 0" in d2, d2
    assert "深度 2" not in d2, d2


def test_mermaid_blocks_carry_source_line_and_runtime_errors_feed_back(tmp_path: Path):
    """mermaid 块带源码起始行；浏览器端真实渲染错误回灌为 error 记录（定位到块起始行），
    列表按行排序、级别只是过滤；有“当前错误”与上一个/下一个，刷新后自动推进。"""
    src = "# T\n\n第一段\n\n```mermaid\ngraph TD\n  A --> B\n```\n\n:ref:`nope` 未解析\n\n```mermaid\nflowchart TD\n  X --> Y\n```\n"
    ui = _make_project(tmp_path, src)
    html = (ui / "a.html").read_text(encoding="utf-8")
    assert '<pre class="mermaid" data-nm-line="5">' in html and '<pre class="mermaid" data-nm-line="12">' in html, html
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.md:5:1: info: 块 5-8 mermaid 块（2 行），交由浏览器端渲染" in diag, diag
    # 模板接线：mermaid 错误出口回灌 nmDiag.addRuntime（真实 mermaid 在无头下时序不稳，不直接触发）
    assert "window.nmDiag.addRuntime" in html and "data-nm-line" in html
    script = """<script>
window.addEventListener('load', function () {
  var waits = 0;
  (function waitReady() {
    if (!(window.nmDiag && window.nmDiag.state.loaded) && waits++ < 30) { setTimeout(waitReady, 100); return; }
    setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    window.nmSetDiagSplit(true);
    // 两个 mermaid 块在浏览器端渲染失败回灌（与 nmRenderMermaidError 的调用一致）；重复按 key 去重
    window.nmDiag.addRuntime({key: 'mermaid:11:运行错误', level: 'error', line: 11, message: 'Mermaid 运行错误：第二个块'});
    window.nmDiag.addRuntime({key: 'mermaid:11:运行错误', level: 'error', line: 11, message: 'Mermaid 运行错误：第二个块'});
    window.nmDiag.addRuntime({key: 'mermaid:5:解析错误', level: 'warn', line: 5, message: 'Mermaid 解析错误：第一个块'});
    out.runtimeErrs = Array.prototype.filter.call(window.nmDiag.state.records, function (r) { return r.origin === 'runtime'; }).length;
    out.badge = (document.querySelector('.nm-tab-badge') || {}).textContent;
    var rows = function () { return Array.prototype.slice.call(document.querySelectorAll('#nm-review-list > .nm-review-item')); };
    out.order = rows().map(function (e) { return (e.querySelector('.nm-review-loc') || {}).textContent; });
    var loc = function () { return (document.querySelector('.nm-review-item.current .nm-review-loc') || {}).textContent; };
    var nav = function () { return (document.querySelector('.nm-review-nav-pos') || {}).textContent; };
    // 进分屏后 ~80ms 内有“编辑器跟随渲染位置”的对齐，等它过去再切换（真实用户也快不过它）
    setTimeout(function () {
      // 回灌后当前项已是最后一条（第 11 行）；prev 到第 5 行，next 回第 11 行（不循环）
      window.nmDiag.prev();
      out.cur1 = loc(); out.cursor1 = window.__nmCM.getCursor().line + 1; out.nav1 = nav();
      window.nmDiag.next();
      out.cur2 = loc(); out.cursor2 = window.__nmCM.getCursor().line + 1; out.nav2 = nav();
      // 修完第 5 行的保存刷新：该记录消失 → 当前自动推进到行号不小于它的下一条（第 11 行）
      window.nmDiag.state.runtime = window.nmDiag.state.runtime.filter(function (r) { return r.line !== 5; });
      window.nmDiag.reload();
      setTimeout(function () {
        try { out.cur3 = loc(); out.nav3 = nav(); } catch (e) { out.error = String(e); }
        document.title = JSON.stringify(out);
      }, 400);
    }, 300);
    return;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
    }, 300);
  })();
});
</script>"""
    r = _run_browser(ui / "a.html", script, budget_ms=20000)
    assert "error" not in r, r
    # 之前的记录里 error 在第 10 行；info 块事实折叠不直接可见
    assert r["runtimeErrs"] == 2, r
    assert r["badge"] == "1", r
    assert r["order"] == ["a.md:5", "a.md:11"], r             # 按行排序，级别只是过滤
    assert r["cur1"] == "a.md:5" and r["cursor1"] == 5 and "1 / 2" in r["nav1"], r
    assert r["cur2"] == "a.md:11" and r["cursor2"] == 11 and "2 / 2" in r["nav2"], r
    assert r["cur3"] == "a.md:11" and "1 / 1" in r["nav3"], r


def test_rst_double_colon_without_blank_line_gets_hint(tmp_path: Path):
    """`::` 后面没有空行：docutils 会把紧跟的一行卷成字面块、甚至把 `::` 行认成定义列表词条
    （下一行有缩进时）；块级事实要附提示说明原因（用户截图里的情况）。"""
    src = "标题\n=====\n\n:: \n\n  | 第一行\n\n::\n  这是什么?\n\n正确::\n\n   字面块\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    d = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    line9 = [ln for ln in d.splitlines() if ln.startswith("a.rst:8:")]
    assert line9 and "definition_list" in line9[0], d
    assert any("`::` 后面没有空行" in ln for ln in line9), d
    # 正确写法（`::` 后空行）不提示
    assert not any(ln.startswith("a.rst:10:") and "没有空行" in ln for ln in d.splitlines()), d


def test_rst_code_block_without_blank_line_gets_warn(tmp_path: Path):
    """`.. code-block::` 前缺空行：docutils 把指令卷进段落，代码块静默变成普通文字
    （cpp.rst 里的实例）。这种写法不一定触发 docutils 警告，渲染器要单独给一条带行号的
    warn（默认可见），且不能误报字面块里演示指令的正文。"""
    src = (
        "标题\n=====\n\n"
        "例子：\n"
        ".. code-block:: c++\n\n"
        "  unique_ptr<T> p(new T);\n\n"
        "正常：\n\n"
        ".. code-block:: c++\n\n"
        "  auto p2 = std::move(p);\n\n"
        "字面块::\n\n"
        "   .. code-block:: c++\n"
    )
    ui = _make_project(tmp_path, src, ext=".rst")
    d = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    warn_lines = [ln for ln in d.splitlines() if "前缺少空行" in ln]
    assert len(warn_lines) == 1, d
    assert warn_lines[0].startswith("a.rst:5:1: warn: "), d
    assert "`.. code-block::` 前缺少空行" in warn_lines[0], d
    assert "在本行前补一个空行" in warn_lines[0], d
    # 规范写法（第 11 行）与字面块里演示的正文（第 17 行）都不误报
    assert "a.rst:11:" not in warn_lines[0] and "a.rst:17:" not in warn_lines[0], d
    # 段落块事实另有通用提示（_hint 要能匹配带空格的 `.. name::`）
    assert any("若本意是指令" in ln for ln in d.splitlines()), d


def test_anchor_corrects_line_number():
    """清单里的行号可以错/未知：锚点（| 之后）才是定位依据。"""
    from notemanager.review import parse_quickfix, snapshot_line_text
    src = ["", "def foo():", "    pass", "", "def foo():", "    return 1", "x = foo()"]
    recs = parse_quickfix(
        "m.py:2:1: error: 重复定义 | def foo():\n"
        "m.py:?:1: warn: 调用处 | x = foo()\n"
        "m.py:99:1: info: 相似 |     return 2\n"
        "m.py:5:1: info: 无锚点 | 不存在的行\n"
    )
    contents = {"m.py": src}
    snapshot_line_text(recs, contents)
    # 多处相同：原行号 2 → 取离 2 最近的（2）
    assert recs[0].line == 2 and recs[0].anchor_match == "exact"
    # 行号未知：取第一个精确匹配
    assert recs[1].line == 7 and recs[1].anchor_match == "exact"
    # 行号错 + 文本相似：bigram Dice 兜底到第 6 行
    assert recs[2].line == 6 and recs[2].anchor_match == "similar"
    # 锚点找不到：行号原样、标记 none，不越界取指纹
    assert recs[3].line == 5 and recs[3].anchor_match == "none"
    assert recs[3].message == "无锚点" and recs[3].anchor == "不存在的行"
    # 说明里的 “ | ” 就是锚点分隔符
    r = parse_quickfix("a.md:1:1: info: 说明一 | 锚点一 | 再一个")[0]
    assert r.message == "说明一 | 锚点一" and r.anchor == "再一个"


def test_quickfix_file_with_anchor_still_detected():
    from notemanager.review import looks_like_quickfix_list
    assert looks_like_quickfix_list("# 注释\na.md:3:1: error: x | text\n")


def test_adhoc_quickfix_list_survives_daemon_restart(tmp_path, monkeypatch):
    """临时 quickfix 列表落盘：daemon 重启不丢（用户正按清单逐条修改）；drop 删文件；id 不撞号。"""
    import json as _j
    import time as _time
    monkeypatch.setattr(Path, "home", lambda: tmp_path)  # type: ignore[attr-defined]
    from notemanager.daemon import NoteManagerDaemon
    src = tmp_path / "n.rst"
    src.write_text("a\n要改的一行\nb\n", encoding="utf-8")
    d1 = NoteManagerDaemon()
    r = d1.handle_quickfix({"op": "register", "text": "n.rst:?:1: error: 问题 | 要改的一行\n", "base": str(tmp_path)})
    assert r["ok"] and r["relocated"] == 1, r
    qid = r["id"]
    store = tmp_path / ".NoteManager" / "quickfix"
    assert (store / f"{qid}.json").is_file()
    # 同一秒再注册：id 不撞
    r2 = d1.handle_quickfix({"op": "register", "text": "n.rst:3:1: warn: 另一条\n", "base": str(tmp_path)})
    assert r2["id"] != qid
    # “重启”
    d2 = NoteManagerDaemon()
    got = d2.get_quickfix_list(qid)
    assert got and got["lines"] == ["n.rst:2:1: error: 问题"] and got["ctx"]["0"] == ["a", "要改的一行", "b"]
    assert {x["id"] for x in d2.handle_quickfix({"op": "list"})["lists"]} == {qid, r2["id"]}
    assert d2.handle_quickfix({"op": "drop", "id": qid})["ok"]
    assert not (store / f"{qid}.json").exists() and d2.get_quickfix_list(qid) is None
    assert NoteManagerDaemon().get_quickfix_list(r2["id"]) is not None


def test_failed_render_placeholder_keeps_editable_source(tmp_path):
    """渲染失败/解码失败的占位页也要能看、能改源码：源码按替换字符给出来，保存即以 UTF-8 写回。"""
    root = tmp_path / "project"
    root.mkdir()
    (root / "bad.rst").write_bytes(b"\xff\xfe\x00T\x00\n=\n\n\xfa\xfb body\n")   # 不是 UTF-8
    full_build(root)
    html = (root / ".NoteManager" / "html" / "bad.html").read_text(encoding="utf-8")
    assert "没能渲染" in html and 'id="nm-source-json"' in html, html[:200]
    assert '"source_editable": true' in html or "data-nm-source-editable=\"true\"" in html, html
    assert "body" in html.split('id="nm-source-json"')[1].split("</script>")[0]
