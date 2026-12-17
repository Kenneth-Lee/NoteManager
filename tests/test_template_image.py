from __future__ import annotations

import http.client
import json
from pathlib import Path

from notemanager.daemon import NoteManagerDaemon
from notemanager.web import start_web_server


def _daemon(tmp_path: Path) -> tuple[NoteManagerDaemon, Path]:
    root = tmp_path / "project"
    root.mkdir()
    (root / "note.md").write_text("# Note\n", encoding="utf-8")
    d = NoteManagerDaemon()
    d._observers = {str(root): None}
    d.config["directories"] = [str(root)]
    d.config["default_project"] = str(root)
    return d, root


def test_create_template_image_supports_all_types(tmp_path):
    d, root = _daemon(tmp_path)
    for kind in ("png", "jpg", "svg", "drawio"):
        r = d.create_template_image(0, "note.md", kind)
        assert r["ok"] is True, r
        assert r["insert_markdown"] == f"![]({r['saved_rel_path']})"
        saved = (root / "note.md").parent / r["saved_rel_path"]
        assert saved.is_file() and saved.stat().st_size > 0
        assert saved.suffix == "." + kind
        if kind == "drawio":
            assert "<mxfile" in saved.read_text(encoding="utf-8")
        if kind == "svg":
            svg_text = saved.read_text(encoding="utf-8")
            assert "<svg" in svg_text
            assert 'data-nm-locked="1"' in svg_text


def test_create_template_image_rejects_bad_kind(tmp_path):
    d, _ = _daemon(tmp_path)
    r = d.create_template_image(0, "note.md", "exe")
    assert r["ok"] is False and "只支持" in r["error"]


def test_template_image_api(tmp_path):
    d, root = _daemon(tmp_path)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        body = json.dumps({"project": 0, "source_rel_path": "note.md", "kind": "png"}).encode()
        conn.request("POST", "/api/template_image", body, {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        })
        r = conn.getresponse()
        data = json.loads(r.read())
        assert r.status == 200 and data["ok"] is True, data
        assert data["saved_rel_path"].startswith("_static/")
        assert (root / data["saved_rel_path"]).is_file()
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def test_template_image_dialog_and_insert_in_browser(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# Template\n\nbody\n")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var calls = [];
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      if (String(url) === '/api/template_image') {
        calls.push(JSON.parse(opts.body || '{}'));
        return Promise.resolve({ok: true, status: 200,
          json: function () { return Promise.resolve({ok: true,
            insert_markdown: '![](_static/diagram.png)',
            insert_rst: '.. image:: _static/diagram.png'}); }});
      }
      return realFetch.apply(this, arguments);
    };
    document.getElementById('nm-source-template-image').click();
    out.dialog = !!document.querySelector('.nm-note-dialog[aria-label="插入模板图片"]');
    var kind = document.querySelector('#nm-template-kind');
    if (kind) kind.value = 'svg';
    document.querySelector('#nm-template-create').click();
    setTimeout(function () {
      out.calls = calls;
      var dlg = document.querySelector('.nm-note-dialog[aria-label="插入模板图片"]');
      out.dialogClosed = !dlg || dlg.closest('.nm-note-overlay').hidden;
      out.value = window.__nmCM ? window.__nmCM.getValue() : null;
      document.title = JSON.stringify(out);
    }, 500);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, budget_ms=7000)
    assert r.get("error") is None, r
    assert r["dialog"] is True, r
    assert r["calls"] and r["calls"][0]["kind"] == "svg", r
    assert r["dialogClosed"] is True, r
    assert "![](_static/diagram.png)" in (r["value"] or ""), r


def test_create_template_image_syncs_only_new_asset(tmp_path, monkeypatch):
    import notemanager.builder as builder

    d, root = _daemon(tmp_path)
    builder.full_build(root)
    monkeypatch.setattr(
        builder,
        "_copy_project_assets",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("full asset copy")),
    )
    result = d.create_template_image(0, "note.md", "svg")
    assert result["ok"] is True, result
    assert (root / ".NoteManager" / "html" / result["saved_rel_path"]).is_file()
