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
    assert keys == ["#doc-a/index", "#doc-c/x", "#ref-label-1", "#ref-label-2"], keys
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
    r_doc = rs.add("info", "文档引用"); rs.ref_pairs.append((r_doc, "#doc-a"))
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
    assert any(ln.startswith("a.rst:0:1: info: 标题 1 个") for ln in lines), diag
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
    assert "a.md:5:8: warn: 关键词链接「dtag:foo,bar」" in diag, diag
    assert "a.md:5:" in diag and ": info: 链接重写 other.md → other.html" in diag, diag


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
      // 过滤 info
      document.querySelectorAll('.nm-review-filter').forEach(function (b) { if (b.textContent.indexOf('info') === 0) b.click(); });
      out.infoOnly = document.querySelectorAll('.nm-review-item').length;
      out.infoOnlyLevels = Array.prototype.map.call(document.querySelectorAll('.nm-review-item'), function (el) { return el.className.indexOf('info') >= 0; });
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
    assert result["infoOnly"] >= 1 and all(result["infoOnlyLevels"]), result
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
            if self.path.startswith("/api/events"):
                trigger.wait(timeout=20)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                body = 'event: build_complete\ndata: {"directory": "x", "project": 0}\n\n'
                try:
                    self.wfile.write(body.encode("utf-8"))
                    self.wfile.flush()
                except Exception:
                    pass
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


def test_import_quickfix_groups_snapshot_and_relocates_or_marks_stale(tmp_path: Path):
    """AI 评注导入：按源文件分组写 sidecar、快照行文本；页面加载时行文本一致则锚定，
    不一致按文本重定位，找不到标“已过期”。只导入源文件存在的工程。"""
    from notemanager.review import import_quickfix, load_sidecar, looks_like_quickfix_list

    root = tmp_path / "project"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "a.md").write_text("# T\n\n第一段\n\n第二段\n\n第三段\n", encoding="utf-8")
    text = "# 注释\nsub/a.md:3:1: error: 第一段有问题\nsub/a.md:9:1: warn: 越界行\nother/x.md:1:1: error: 别处\n"
    assert looks_like_quickfix_list(text) is True
    assert looks_like_quickfix_list("# 只有注释\n") is False
    imported = import_quickfix(text, root)
    assert [rs.source_rel for rs in imported] == ["sub/a.md"]
    recs = load_sidecar(root, "sub/a.md")
    assert [r.level for r in recs] == ["error", "warn"] and all(r.origin == "ai" for r in recs)
    assert recs[0].line == 3 and recs[0].line_text == "第一段"

    # 页面：构建后内嵌 sidecar 里的 ai 记录；前端在源码行文本变化时按文本重定位，找不到则过期
    (tmp_path / "p2").mkdir()
    ui = _make_project(tmp_path / "p2", "# T\n\n第一段\n\n第三段\n")
    page = ui / "a.html"
    from notemanager.review import ReviewSet, save_sidecar
    rs = ReviewSet(source_rel="a.md")
    rs.records = [
        ReviewRecord(path="a.md", line=3, col=1, level="error", message="重定位到第二处", origin="ai", line_text="第三段"),
        ReviewRecord(path="a.md", line=3, col=1, level="warn", message="找不到就过期", origin="ai", line_text="不存在的行"),
    ]
    save_sidecar(rs, ui.parent.parent)
    full_build(ui.parent.parent)
    assert '"ai": [{' in page.read_text(encoding="utf-8")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    out.ai = document.querySelectorAll('.nm-review-item.ai').length;
    out.stale = document.querySelectorAll('.nm-review-item.stale').length;
    var rows = document.querySelectorAll('.nm-review-item.ai');
    out.locs = Array.prototype.map.call(rows, function (r) { return r.querySelector('.nm-review-loc').textContent; });
    out.msgs = Array.prototype.map.call(rows, function (r) { return r.textContent; });
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 900); });
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert r["ai"] == 2 and r["stale"] == 1, r
    assert r["locs"][0].endswith(":5"), r           # “第三段”在第 5 行，重定位
    assert "已过期" in r["msgs"][1], r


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
