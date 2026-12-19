"""全文搜索（docs/搜索策略说明.md）：grep: 前缀走 daemon 扫笔记源文件、逐行命中，结果链到渲染页
高亮那一行；默认搜索在搜索框下说明自己是映射搜索，结果少时给“在全文中搜索”按钮。"""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402


def _api(handler):
    body = json.loads(handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or "{}")
    if handler.path == "/api/grep_start":
        out = {"ok": True, "job_id": 7}
    elif handler.path == "/api/grep_status":
        out = {"ok": True, "done": True, "scanned": 2, "total": 2, "total_results": 3, "truncated": False,
               "results": [
                   {"type": "grep", "title": "a:1", "path": "a.html", "source_path": "a.md", "line_start": 1,
                    "snippet": "斑马兽 在 a", "text": "a.md"},
                   {"type": "grep", "title": "b:3", "path": "b.html", "source_path": "b.md", "line_start": 3,
                    "snippet": "斑马兽 第一处", "text": "b.md"},
                   {"type": "grep", "title": "b:7", "path": "b.html", "source_path": "b.md", "line_start": 7,
                    "snippet": "斑马兽 第二处", "text": "b.md"}]}
    else:
        out = {"ok": True}
    data = json.dumps(out, ensure_ascii=False).encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


SCRIPT = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  var inp = document.getElementById('nm-search');
  var res = document.getElementById('nm-sidebar-search-results');
  function type(q) { inp.value = q; inp.dispatchEvent(new Event('input', {bubbles: true})); }
  function mode() { var m = document.getElementById('nm-search-mode'); return m ? m.textContent : null; }
  try {
    type('不存在的词xyz');
    setTimeout(function () {
      try {
        out.modeMapped = mode();
        out.suggest = !!res.querySelector('.nm-fulltext-suggest');
        res.querySelector('.nm-fulltext-suggest').click();
        setTimeout(function () {
          try {
            out.value = inp.value; out.modeGrep = mode();
            out.items = Array.from(res.querySelectorAll('.nm-result-item')).map(function(a) { return [a.querySelector('.nm-result-title').textContent.trim(), a.getAttribute('href')]; });
            out.marks = res.querySelectorAll('mark').length;
            type('');
            setTimeout(function () {
              out.modeEmpty = mode();
              document.title = JSON.stringify(out);
            }, 400);
          } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
        }, 1500);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 900);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 800); });
</script>"""


def test_fulltext_search_flow(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text("# 甲\n\n斑马兽 在 a\n", encoding="utf-8")
    (root / "b.md").write_text("# 乙\n\n文字\n\n斑马兽 第一处\n\n更多\n\n斑马兽 第二处\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    r = _run_browser(page, SCRIPT, budget_ms=12000, api_handler=_api)
    assert "error" not in r, r
    assert "映射搜索" in r["modeMapped"] and "不是全文" in r["modeMapped"], r
    assert r["suggest"] and r["value"] == "grep:不存在的词xyz", r
    assert "全文搜索" in r["modeGrep"], r
    assert [i[0] for i in r["items"]] == ["全文a:1", "全文b:3", "全文b:7"], r
    assert all("highlight=" in i[1] for i in r["items"]), r
    assert r["modeEmpty"] == "", r


def test_daemon_grep_reports_every_line(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    proj = tmp_path / "proj"; proj.mkdir()
    (proj / "a.md").write_text("# 甲\n\nRkValue 一\n\n别的\n\nRkValue 二\n", encoding="utf-8")
    (proj / "code.py").write_text("RkValue = 1\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(proj)
    d = DM.NoteManagerDaemon()
    d._observers[str(proj)] = None
    import time
    r = d.start_grep_search(0, "rkvalue")
    assert r["ok"], r
    for _ in range(50):
        s = d.get_grep_status(r["job_id"])
        if s["done"]:
            break
        time.sleep(0.05)
    assert s["done"] and s["truncated"] is False, s
    assert [(x["source_path"], x["line_start"]) for x in s["results"]] == [("a.md", 3), ("a.md", 7)], s
    assert all(x["snippet"].startswith("RkValue") for x in s["results"]), s


def test_daemon_dgrep_scans_only_scope_and_reports_dgrep_type(tmp_path, monkeypatch):
    import notemanager.daemon as DM
    import time
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    proj = tmp_path / "proj"; proj.mkdir()
    (proj / "a.md").write_text("# 甲\n\nRkValue root\n", encoding="utf-8")
    (proj / "sub").mkdir()
    (proj / "sub" / "b.md").write_text("# 乙\n\nRkValue 一\n\nRkValue 二\n", encoding="utf-8")
    (proj / "sub" / "c.py").write_text("RkValue = 1\n", encoding="utf-8")
    (proj / "sub" / "deep").mkdir()
    (proj / "sub" / "deep" / "d.rst").write_text("标题\n====\n\nRkValue 三\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(proj)
    d = DM.NoteManagerDaemon()
    d._observers[str(proj)] = None
    r = d.start_grep_search(0, "rkvalue", scope="sub", search_type="dgrep")
    assert r["ok"], r
    for _ in range(80):
        s = d.get_grep_status(r["job_id"])
        if s["done"]:
            break
        time.sleep(0.05)
    assert s["done"] and s["truncated"] is False, s
    assert [(x["type"], x["source_path"], x["line_start"]) for x in s["results"]] == [
        ("dgrep", "sub/b.md", 3),
        ("dgrep", "sub/b.md", 5),
        ("dgrep", "sub/deep/d.rst", 4),
    ], s


def test_dgrep_ui_sends_scope_and_uses_dgrep_badge(tmp_path):
    ui = _make_project(tmp_path, "# 甲\n\n斑马兽\n")
    page = ui / "a.html"
    started = {}

    def api(handler):
        raw = handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}"
        body = json.loads(raw)
        if handler.path == "/api/grep_start":
            started.update(body)
            out = {"ok": True, "job_id": 9}
        elif handler.path == "/api/grep_status":
            out = {"ok": True, "done": True, "scanned": 1, "total": 1, "total_results": 1,
                   "truncated": False, "results": [{
                       "type": "dgrep", "title": "a:3", "path": "a.html",
                       "source_path": "a.md", "line_start": 3,
                       "snippet": "斑马兽", "text": "a.md"}]}
        else:
            out = {"ok": True}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    result = _run_browser(page, """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.NM_PROFILE = window.NM_PROFILE || {};
    window.NM_PROFILE.source_rel = 'sub/a.md';
    window.nmRunSearch('dgrep:斑马兽');
    setTimeout(function () {
      var res = document.getElementById('nm-sidebar-search-results');
      var item = res.querySelector('.nm-result-item');
      var mode = document.getElementById('nm-search-mode');
      out.mode = mode ? mode.textContent : '';
      out.title = item ? item.querySelector('.nm-result-title').textContent : '';
      out.href = item ? item.getAttribute('href') : '';
      document.title = JSON.stringify(out);
    }, 1200);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>""", budget_ms=9000, api_handler=api)
    assert result.get("error") is None, result
    assert started.get("type") == "dgrep", started
    assert started.get("scope") == "sub", started
    assert "当前目录全文搜索" in result["mode"], result
    assert "目录全文" in result["title"], result
    assert "highlight=3" in result["href"], result


def test_command_palette_search_uses_fulltext_for_grep(tmp_path):
    ui = _make_project(tmp_path, "# 甲\n\n斑马兽\n")
    page = ui / "a.html"
    started = {}

    def api(handler):
        body = json.loads(handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}")
        if handler.path == "/api/grep_start":
            started.update(body)
            out = {"ok": True, "job_id": 11}
        elif handler.path == "/api/grep_status":
            out = {"ok": True, "done": True, "scanned": 1, "total": 1, "total_results": 1,
                   "truncated": False, "results": [{
                       "type": "grep", "title": "a:3", "path": "a.html",
                       "source_path": "a.md", "line_start": 3,
                       "snippet": "斑马兽", "text": "a.md"}]}
        else:
            out = {"ok": True}
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    result = _run_browser(page, """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  window.nmSearchDocs('grep:斑马兽', 8).then(function (docs) {
    out.count = docs.length;
    out.type = docs[0] ? docs[0].type : '';
    out.title = docs[0] ? docs[0].title : '';
    document.title = JSON.stringify(out);
  }).catch(function (e) { document.title = JSON.stringify({error: String(e)}); });
}, 800); });
</script>""", budget_ms=9000, api_handler=api)
    assert result.get("error") is None, result
    assert started.get("type") == "grep", started
    assert result["count"] == 1, result
    assert result["type"] == "grep", result
    assert result["title"] == "a:3", result
