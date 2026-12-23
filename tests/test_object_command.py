from __future__ import annotations

from pathlib import Path
import json


def test_object_png_creates_image_object(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# Obj\n\nbody\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM;
    window.__objectCalls = [];
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      if (String(url) === '/api/template_image') {
        var body = JSON.parse(opts.body || '{}');
        window.__objectCalls.push(body);
        return Promise.resolve({ok: true, status: 200,
          json: function () { return Promise.resolve({ok: true,
            insert_markdown: '![](_static/object.png)',
            insert_rst: '.. image:: _static/object.png'}); }});
      }
      return realFetch.apply(this, arguments);
    };
    cm.setOption('keyMap', 'vim');
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      CodeMirror.Vim.handleEx(cm, 'object png');
      setTimeout(function () {
        out.calls = window.__objectCalls;
        out.value = cm.getValue();
        out.error = null;
        document.title = JSON.stringify(out);
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000)
    assert r.get("error") is None, r
    assert r["calls"] and r["calls"][0]["kind"] == "png", r
    assert "![](_static/object.png)" in r["value"], r


def test_object_without_args_shows_image_choice(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# Obj\n\nbody\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      if (String(url) === '/api/table_parse') {
        return Promise.resolve({ok: true, status: 200,
          json: function () { return Promise.resolve({ok: false}); }});
      }
      return realFetch.apply(this, arguments);
    };
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        out.imageChoice = !!document.querySelector('.nm-object-create[data-object="image"]');
        out.tableChoice = !!document.querySelector('.nm-object-create[data-object="table"]');
        document.title = JSON.stringify(out);
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000)
    assert r.get("error") is None, r
    assert r["imageChoice"] is True and r["tableChoice"] is True, r


def test_object_invalid_kind_reports_error(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# Obj\n\nbody\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM;
    cm.setOption('keyMap', 'vim');
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var result = window.nmObjectCommand('not-a-kind');
      out.invalid = !!(result && result.error);
      out.message = result && result.message || '';
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=6000)
    assert r.get("error") is None, r
    assert r["invalid"] is True and "不认识" in r["message"], r


def _image_project(tmp_path, source, ext=".md", image_name="pic.svg", image_bytes=None):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from notemanager.builder import full_build
    root = tmp_path / "project"
    root.mkdir()
    (root / ("a" + ext)).write_text(source, encoding="utf-8")
    if image_bytes is None:
        image_bytes = (b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                       b'<rect width="10" height="10"/></svg>')
    (root / image_name).write_bytes(image_bytes)
    full_build(root)
    return root / ".NoteManager" / "html"


def test_object_command_detects_markdown_image(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.svg)\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        out.annotate = !!document.querySelector('.nm-edit-annotate');
        out.internal = !!document.querySelector('.nm-edit-internal');
        out.external = !!document.querySelector('.nm-edit-external');
        out.createChooser = !!document.querySelector('.nm-object-create');
        document.title = JSON.stringify(out);
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000)
    assert r.get("error") is None, r
    assert r["choice"] is True and r["createChooser"] is False, r
    assert r["annotate"] is True and r["internal"] is True and r["external"] is True, r


def test_object_command_detects_rst_image_option_line(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    source = "Obj\n===\n\n.. image:: pic.svg\n   :width: 100px\n"
    ui = _image_project(tmp_path, source, ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 4, ch: 5});
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        out.createChooser = !!document.querySelector('.nm-object-create');
        document.title = JSON.stringify(out);
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000)
    assert r.get("error") is None, r
    assert r["choice"] is True and r["createChooser"] is False, r


def test_object_command_detects_png_image_and_opens_editor(tmp_path):
    import base64
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII=")
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.png)\n", image_name="pic.png", image_bytes=png)
    page = ui / "a.html"
    opened = {}
    def api(handler):
        if handler.path == "/api/open_asset":
            raw = handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}"
            opened.update(json.loads(raw))
            data = json.dumps({"ok": True, "editor": "test-editor"}).encode("utf-8")
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json; charset=utf-8")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
        else:
            handler.send_response(404)
            handler.end_headers()
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        out.annotate = !!document.querySelector('.nm-edit-annotate');
        out.internal = !!document.querySelector('.nm-edit-internal');
        var ext = document.querySelector('.nm-edit-external');
        if (ext) ext.click();
        setTimeout(function () {
          out.createChooser = !!document.querySelector('.nm-object-create');
          document.title = JSON.stringify(out);
        }, 500);
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000, api_handler=api)
    assert r.get("error") is None, r
    assert opened.get("path") == "pic.png", opened
    assert r["choice"] is True, r
    assert r["annotate"] is True and r["internal"] is False, r
    assert r["createChooser"] is False, r


def test_png_edit_choice_can_open_annotation_editor(tmp_path):
    import base64
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII=")
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.png)\n", image_name="pic.png", image_bytes=png)
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        var annotate = document.querySelector('.nm-edit-annotate');
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        if (annotate) annotate.click();
        setTimeout(function () {
          var overlay = document.querySelector('.nm-annotate-overlay');
          out.title = overlay && overlay.querySelector('h2') ? overlay.querySelector('h2').textContent : '';
          out.choiceClosed = !document.querySelector('.nm-edit-choice-dialog');
          document.title = JSON.stringify(out);
        }, 900);
      }, 400);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=8000)
    assert r.get("error") is None, r
    assert r["choice"] is True, r
    assert r["choiceClosed"] is True, r
    assert r["title"] == "图片标注", r


def test_object_annotate_mode_skips_choice(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.svg)\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      out.result = window.nmObjectCommand('svg annotate');
      setTimeout(function () {
        var overlay = document.querySelector('.nm-annotate-overlay');
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        out.title = overlay && overlay.querySelector('h2') ? overlay.querySelector('h2').textContent : '';
        document.title = JSON.stringify(out);
      }, 900);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=8000)
    assert r.get("error") is None, r
    assert r["choice"] is False, r
    assert r["title"] == "图片标注", r


def test_object_external_mode_skips_choice(tmp_path):
    import base64
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZQmcAAAAASUVORK5CYII=")
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.png)\n", image_name="pic.png", image_bytes=png)
    page = ui / "a.html"
    opened = {}

    def api(handler):
        if handler.path == "/api/open_asset":
            raw = handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}"
            opened.update(json.loads(raw))
            data = json.dumps({"ok": True, "editor": "test-editor"}).encode("utf-8")
            handler.send_response(200)
            handler.send_header("Content-Type", "application/json; charset=utf-8")
            handler.send_header("Content-Length", str(len(data)))
            handler.end_headers()
            handler.wfile.write(data)
        else:
            handler.send_response(404)
            handler.end_headers()

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      window.nmObjectCommand('external');
      setTimeout(function () {
        document.title = JSON.stringify({
          choice: !!document.querySelector('.nm-edit-choice-dialog'),
          editor: !!document.querySelector('.nm-annotate-overlay')
        });
      }, 500);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000, api_handler=api)
    assert r.get("error") is None, r
    assert opened.get("path") == "pic.png", opened
    assert r["choice"] is False and r["editor"] is False, r


def test_object_internal_mode_skips_choice(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _run_browser
    ui = _image_project(tmp_path, "# Obj\n\n![图](pic.svg)\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      cm.setCursor({line: 2, ch: 5});
      out.result = window.nmObjectCommand('internal');
      setTimeout(function () {
        var overlay = document.querySelector('.nm-annotate-overlay');
        out.choice = !!document.querySelector('.nm-edit-choice-dialog');
        out.title = overlay && overlay.querySelector('h2') ? overlay.querySelector('h2').textContent : '';
        document.title = JSON.stringify(out);
      }, 900);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=8000)
    assert r.get("error") is None, r
    assert r["choice"] is False, r
    assert r["title"] == "示意图编辑", r



def test_object_command_reports_unsupported_table_status(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser, _table_api_handler

    source = (
        "Title\n=====\n\n.. list-table:: 示例\n"
        "   :header-rows: 1\n\n   * - A\n     - B\n   * - 1\n     - 2\n"
    )
    ui = _make_project(tmp_path, source, ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  document.querySelector('.nm-tab[data-tab="source"]').click();
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      cm.setCursor({line: 5, ch: 3});
      document.getElementById('nm-source-object').click();
      setTimeout(function () {
        out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
        out.chooser = !!document.querySelector('.nm-object-create');
        out.tableOverlay = !!document.querySelector('.nm-table-overlay');
        document.title = JSON.stringify(out);
      }, 500);
    } catch (e) { document.title = JSON.stringify({error: String(e)}); }
  }, 400);
}, 900); });
</script>"""
    r = _run_browser(page, script, api_handler=_table_api_handler(), budget_ms=8000)
    assert r.get("error") is None, r
    assert r["chooser"] is False, r
    assert r["tableOverlay"] is False, r
    assert "list-table" in r["status"] and "暂不支持" in r["status"], r
