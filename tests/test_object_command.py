from __future__ import annotations

from pathlib import Path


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
