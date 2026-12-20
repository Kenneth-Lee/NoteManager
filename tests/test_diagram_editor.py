from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon, _svg_asset_error

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import CHROMIUM, _run_browser  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAGQAAABkAQAAAABYmaj5AAAAIGNIUk0AAHomAACAhAAA+gAAAIDo"
    "AAB1MAAA6mAAADqYAAAXcJy6UTwAAAACYktHRAAB3YoTpAAAAAd0SU1FB+oMEQcqIAcUtdoAAAAZ"
    "SURBVDjLY/iPBD4wjPJGeaO8Ud4oj8Y8AL7rCVzcsTKLAAAAJXRFWHRkYXRlOmNyZWF0ZQAyMDI2"
    "LTEyLTE3VDA3OjQyOjMyKzAwOjAwxa6B3gAAACV0RVh0ZGF0ZTptb2RpZnkAMjAyNi0xMi0xN1Qw"
    "Nzo0MjozMiswMDowMLTzOWIAAAAodEVYdGRhdGU6dGltZXN0YW1wADIwMjYtMTItMTdUMDc6NDI6"
    "MzIrMDA6MDDj5hi9AAAAAElFTkSuQmCC"
)


def _annotation_project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "_static").mkdir(parents=True)
    (root / "_static" / "a.png").write_bytes(PNG)
    (root / "a.md").write_text("# A\n\n![](_static/a.png)\n", encoding="utf-8")
    full_build(root)
    return root


def _svg_project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
        '<rect x="10" y="10" width="50" height="30"/>'
        '<text x="70" y="30">hello</text></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    return root


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_diagram_workspace_history_and_clipboard(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var open = document.querySelector('.nm-annotate-btn');
    if (open) open.click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      out.toolbox = !!document.querySelector('.nm-diagram-workspace');
      out.objectTools = document.querySelectorAll('.nm-diagram-object-toolbar .nm-annotate-tool').length;
      out.editButtons = Array.prototype.map.call(
        document.querySelectorAll('.nm-diagram-edit-toolbar .nm-annotate-action'),
        function (node) { return node.textContent; }
      );
      out.propertyControls = document.querySelectorAll(
        '.nm-diagram-property-toolbar input, .nm-diagram-property-toolbar select'
      ).length;
      state.setTool('rect');
      var rect = svg.getBoundingClientRect();
      function pointer(x, y) {
        return {clientX: rect.left + x, clientY: rect.top + y, pointerId: 1,
                bubbles: true, button: 0, buttons: 1};
      }
      svg.dispatchEvent(new PointerEvent('pointerdown', pointer(20, 20)));
      svg.dispatchEvent(new PointerEvent('pointermove', pointer(60, 60)));
      svg.dispatchEvent(new PointerEvent('pointerup', pointer(60, 60)));
      setTimeout(function () {
        out.shapes = state.shapes.length;
        var byText = function (text) {
          return Array.prototype.find.call(
            document.querySelectorAll('.nm-diagram-edit-toolbar button'),
            function (node) { return node.textContent === text; }
          );
        };
        byText('撤销').click();
        out.afterUndo = state.shapes.length;
        byText('重做').click();
        byText('复制').click();
        byText('粘贴').click();
        setTimeout(function () {
          out.afterPaste = state.shapes.length;
          out.history = state.history ? {
            entries: state.history.entries.length,
            index: state.history.index
          } : null;
          document.title = JSON.stringify(out);
        }, 200);
      }, 250);
    }, 700);
  } catch (e) {
    document.title = JSON.stringify({error: String(e), stack: e.stack});
  }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["toolbox"] is True, result
    assert result["objectTools"] == 9, result
    assert result["editButtons"][:5] == ["撤销", "重做", "复制", "剪切", "粘贴"], result
    assert result["propertyControls"] >= 7, result
    assert result["shapes"] == 1, result
    assert result["afterUndo"] == 0, result
    assert result["afterPaste"] == 2, result
    assert result["history"]["entries"] >= 2, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_standalone_svg_mode_loads_and_saves(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    captured = {}

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0") or 0)
        captured.update(json.loads(handler.rfile.read(length).decode("utf-8")))
        body = json.dumps({"ok": True, "svg_rel_path": "pic.svg"}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var button = document.querySelector('.nm-svg-file-edit-btn');
    out.button = !!button;
    if (button) button.click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      out.title = overlay.querySelector('h2').textContent;
      out.shapes = state.shapes.length;
      out.saveTitle = overlay.querySelector('.nm-annotate-save').title;
      out.exportHidden = overlay.querySelector('.nm-annotate-export-btn').style.display === 'none';
      out.actionTips = Array.prototype.map.call(
        overlay.querySelectorAll('.nm-annotate-action-group button'),
        function (node) { return node.getAttribute('data-tip') || ''; }
      );
      overlay.querySelector('.nm-annotate-save').click();
      setTimeout(function () {
        document.title = JSON.stringify(out);
      }, 500);
    }, 900);
  } catch (e) {
    document.title = JSON.stringify({error: String(e)});
  }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000, api_handler=api_handler)
    assert result.get("error") is None, result
    assert result["button"] is True, result
    assert result["title"] == "示意图编辑", result
    assert result["shapes"] == 2, result
    assert result["saveTitle"] == "保存 SVG（S）", result
    assert len(result["actionTips"]) == 1, result
    assert "删除选中图元" in result["actionTips"][0], result
    assert result["exportHidden"] is True, result
    assert captured.get("svg_rel_path") == "pic.svg", captured
    assert "<rect" in captured.get("svg", ""), captured
    assert 'width="200"' in captured.get("svg", ""), captured
    assert 'height="100"' in captured.get("svg", ""), captured
    assert _svg_asset_error(captured.get("svg", "")) is None


def _daemon(root: Path) -> NoteManagerDaemon:
    daemon = object.__new__(NoteManagerDaemon)
    daemon._observers = {str(root): None}
    daemon._lock = __import__("threading").Lock()
    return daemon


def test_save_svg_asset_and_copy(tmp_path):
    root = _svg_project(tmp_path)
    daemon = _daemon(root)
    new_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        '<rect x="1" y="2" width="3" height="4"/></svg>'
    )
    result = daemon.save_svg_asset(0, "pic.svg", new_svg)
    assert result["ok"] is True
    assert (root / "pic.svg").read_text() == new_svg
    assert (root / ".NoteManager" / "html" / "pic.svg").read_text() == new_svg
    assert daemon.save_svg_asset(0, "pic.svg", "<svg><script>alert(1)</script></svg>")["ok"] is False
    assert daemon.save_svg_asset(0, "pic.png", new_svg)["ok"] is False


def test_temp_object_svg_uses_temp_endpoint(tmp_path):
    source = tmp_path / "report" / "demo.md"
    source.parent.mkdir()
    source.write_text("# Demo\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    key = daemon._temp_key_for_source(source)
    page = tmp_path / "temp_views" / f"{key}.html"
    captured = {}

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0") or 0)
        captured.update(json.loads(handler.rfile.read(length).decode("utf-8")))
        body = json.dumps({
            "ok": True,
            "saved_rel_path": "_static/x.svg",
            "filename": "x.svg",
            "insert_markdown": "![]( _static/x.svg)",
            "insert_rst": ".. image:: _static/x.svg",
        }).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  try {
    if (window.nmObjectCommand) window.nmObjectCommand('svg');
    setTimeout(function () {
      document.title = JSON.stringify({ok: true});
    }, 600);
  } catch (e) {
    document.title = JSON.stringify({error: String(e)});
  }
}, 700); });
</script>"""
    result = _run_browser(
        page, script, url_path="/temp/", budget_ms=6000, api_handler=api_handler
    )
    assert result.get("error") is None, result
    assert captured.get("temp_key") == key, captured
    assert "project" not in captured, captured
    assert captured.get("kind") == "svg", captured


def test_temp_image_exposes_external_edit_button(tmp_path):
    source = tmp_path / "report" / "image.md"
    source.parent.mkdir()
    (source.parent / "_static").mkdir()
    (source.parent / "_static" / "a.png").write_bytes(PNG)
    source.write_text("# Image\n\n![]( _static/a.png)\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    key = daemon._temp_key_for_source(source)
    page = tmp_path / "temp_views" / f"{key}.html"
    captured = {}

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0") or 0)
        captured.update(json.loads(handler.rfile.read(length).decode("utf-8")))
        body = json.dumps({"ok": True, "editor": "test-editor"}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var edit = document.querySelector('.nm-image-edit-btn');
  var status = document.querySelector('.nm-image-edit-status');
  var out = {edit: !!edit, display: edit ? edit.style.display : '',
    statusDisplay: status ? status.style.display : ''};
  if (edit) edit.click();
  setTimeout(function () {
    out.status = (status || {}).textContent || '';
    out.statusDisplayAfter = status ? status.style.display : '';
    document.title = JSON.stringify(out);
  }, 500);
}, 1200); });
</script>"""
    result = _run_browser(
        page, script, url_path="/temp/", budget_ms=7000, api_handler=api_handler
    )
    assert result.get("error") is None, result
    assert result["edit"] is True and result["display"] != "none", result
    assert result["statusDisplay"] == "none", result
    assert result["statusDisplayAfter"] != "none", result
    assert captured.get("file", "").endswith("a.png"), captured
    assert "test-editor" in result.get("status", ""), result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_rotation_property_and_undo(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      state.setTool('rect');
      var rect = svg.getBoundingClientRect();
      function pointer(x, y) {
        return {clientX: rect.left + x, clientY: rect.top + y, pointerId: 1,
                bubbles: true, button: 0, buttons: 1};
      }
      svg.dispatchEvent(new PointerEvent('pointerdown', pointer(10, 10)));
      svg.dispatchEvent(new PointerEvent('pointermove', pointer(40, 40)));
      svg.dispatchEvent(new PointerEvent('pointerup', pointer(40, 40)));
      setTimeout(function () {
        var rotation = overlay.querySelector(
          '.nm-diagram-property-toolbar input[type="number"]'
        );
        rotation.value = '45';
        rotation.dispatchEvent(new Event('change', {bubbles: true}));
        setTimeout(function () {
          out.transform = state.selected.getAttribute('transform');
          var undo = Array.prototype.find.call(
            document.querySelectorAll('.nm-diagram-edit-toolbar button'),
            function (node) { return node.textContent === '撤销'; }
          );
          undo.click();
          setTimeout(function () {
            out.afterUndo = state.selected
              ? state.selected.getAttribute('transform') : null;
            document.title = JSON.stringify(out);
          }, 200);
        }, 250);
      }, 250);
    }, 700);
  } catch (e) {
    document.title = JSON.stringify({error: String(e), stack: e.stack});
  }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert "rotate(45" in result["transform"], result
    assert result["afterUndo"] in (None, ""), result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_close_without_changes_does_not_prompt_for_annotation(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      document.querySelector('.nm-annotate-close').click();
      setTimeout(function () {
        out.dialog = !!document.querySelector('.nm-close-choice-dialog');
        out.closed = !document.querySelector('.nm-annotate-overlay');
        document.title = JSON.stringify(out);
      }, 200);
    }, 1000);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["dialog"] is False, result
    assert result["closed"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_close_without_changes_does_not_prompt_for_svg(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      document.querySelector('.nm-annotate-close').click();
      setTimeout(function () {
        out.dialog = !!document.querySelector('.nm-close-choice-dialog');
        out.closed = !document.querySelector('.nm-annotate-overlay');
        document.title = JSON.stringify(out);
      }, 200);
    }, 1000);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["dialog"] is False, result
    assert result["closed"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_escape_prompts_before_closing_dirty_editor(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      state.setTool('rect');
      var rect = svg.getBoundingClientRect();
      function pointer(x, y) {
        return {clientX: rect.left + x, clientY: rect.top + y, pointerId: 1,
                bubbles: true, button: 0, buttons: 1};
      }
      svg.dispatchEvent(new PointerEvent('pointerdown', pointer(10, 10)));
      svg.dispatchEvent(new PointerEvent('pointermove', pointer(40, 40)));
      svg.dispatchEvent(new PointerEvent('pointerup', pointer(40, 40)));
      setTimeout(function () {
        document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
        out.choice = !!document.querySelector('.nm-close-choice-dialog');
        var first = document.querySelector('.nm-close-choice-cancel');
        if (first) first.click();
        out.kept = !!document.querySelector('.nm-annotate-overlay');
        document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
        var second = document.querySelector('.nm-close-choice-discard');
        if (second) second.click();
        setTimeout(function () {
          out.closed = !document.querySelector('.nm-annotate-overlay');
          document.title = JSON.stringify(out);
        }, 150);
      }, 250);
    }, 700);
  } catch (e) {
    document.title = JSON.stringify({error: String(e), stack: e.stack});
  }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["choice"] is True, result
    assert result["kept"] is True, result
    assert result["closed"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_old_svg_import_skips_metadata_and_flattens_layers(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'viewBox="0 0 200 100">'
        '<sodipodi:namedview id="namedview1"/>'
        '<defs><pattern id="grid" width="20" height="20" '
        'patternUnits="userSpaceOnUse"><path d="M 20 0 L 0 0 0 20"/></pattern></defs>'
        '<g transform="translate(10 20)">'
        '<rect x="0" y="0" width="30" height="20"/>'
        '<circle cx="60" cy="20" r="10"/>'
        '</g></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay && overlay._nmState;
      out.title = overlay ? overlay.querySelector('h2').textContent : '';
      out.shapes = state ? state.shapes.length : -1;
      out.kinds = state ? state.shapes.map(function (n) {
        return n.getAttribute('data-nm-kind') || n.nodeName.toLowerCase();
      }) : [];
      out.rectX = state && state.shapes[0] ? state.shapes[0].getAttribute('x') : null;
      document.title = JSON.stringify(out);
    }, 1000);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["title"] == "示意图编辑", result
    assert result["shapes"] == 2, result
    assert result["kinds"] == ["rect", "circle"], result
    assert result["rectX"] == "10", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_group_selection_box_follows_movement(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var byText = function (text) {
        return Array.prototype.find.call(
          document.querySelectorAll('.nm-diagram-edit-toolbar button'),
          function (node) { return node.textContent === text; }
        );
      };
      state.setTool('rect');
      var rect = svg.getBoundingClientRect();
      function pointer(x, y) {
        return {clientX: rect.left + x, clientY: rect.top + y, pointerId: 1,
                bubbles: true, button: 0, buttons: 1};
      }
      svg.dispatchEvent(new PointerEvent('pointerdown', pointer(10, 10)));
      svg.dispatchEvent(new PointerEvent('pointermove', pointer(30, 30)));
      svg.dispatchEvent(new PointerEvent('pointerup', pointer(30, 30)));
      setTimeout(function () {
        byText('复制').click();
        byText('粘贴').click();
        setTimeout(function () {
          state.selectAll();
          byText('组合').click();
          setTimeout(function () {
            var before = svg.querySelector('g[data-nm-editor-only] rect');
            var group = state.selected;
            out.childFilters = Array.prototype.map.call(group.children || [], function (node) {
              return node.style.filter || '';
            });
            var box = group.getBoundingClientRect();
            var cx = (box.left + box.right) / 2;
            var cy = (box.top + box.bottom) / 2;
            out.before = before ? before.getAttribute('x') : null;
            group.dispatchEvent(new PointerEvent('pointerdown', {
              clientX: cx, clientY: cy, pointerId: 2, bubbles: true, buttons: 1
            }));
            svg.dispatchEvent(new PointerEvent('pointermove', {
              clientX: cx + 40, clientY: cy + 20, pointerId: 2, bubbles: true
            }));
            svg.dispatchEvent(new PointerEvent('pointerup', {
              clientX: cx + 40, clientY: cy + 20, pointerId: 2, bubbles: true
            }));
            setTimeout(function () {
              var after = svg.querySelector('g[data-nm-editor-only] rect');
              out.after = after ? after.getAttribute('x') : null;
              out.transform = group.getAttribute('transform');
              document.title = JSON.stringify(out);
            }, 250);
          }, 200);
        }, 200);
      }, 250);
    }, 700);
  } catch (e) {
    document.title = JSON.stringify({error: String(e), stack: e.stack});
  }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["before"] == "5.5", result
    assert result["after"] == "45.5", result
    assert result["transform"] == "translate(40 20)", result
    assert result["childFilters"] == ["", ""], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_lock_selection_and_unlock_all(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var byText = function (text) {
        return Array.prototype.find.call(
          document.querySelectorAll('.nm-diagram-edit-toolbar button'),
          function (node) { return node.textContent === text; }
        );
      };
      state.setTool('rect');
      var rect = svg.getBoundingClientRect();
      function pointer(x, y) {
        return {clientX: rect.left + x, clientY: rect.top + y, pointerId: 1,
                bubbles: true, button: 0, buttons: 1};
      }
      svg.dispatchEvent(new PointerEvent('pointerdown', pointer(10, 10)));
      svg.dispatchEvent(new PointerEvent('pointermove', pointer(40, 40)));
      svg.dispatchEvent(new PointerEvent('pointerup', pointer(40, 40)));
      setTimeout(function () {
        byText('锁定').click();
        out.lockedShapes = state.shapes.length;
        out.lockedCount = svg.querySelectorAll('[data-nm-locked="1"]').length;
        out.lockedAttr = svg.querySelector('[data-nm-locked="1"]')
          ? svg.querySelector('[data-nm-locked="1"]').getAttribute('pointer-events') : null;
        byText('解除全部锁定').click();
        out.unlockedShapes = state.shapes.length;
        out.unlockedCount = svg.querySelectorAll('[data-nm-locked="1"]').length;
        document.title = JSON.stringify(out);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["lockedShapes"] == 0, result
    assert result["lockedCount"] == 1, result
    assert result["lockedAttr"] == "none", result
    assert result["unlockedShapes"] == 1, result
    assert result["unlockedCount"] == 0, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_canvas_size_can_be_changed_in_svg_mode(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" '
        'viewBox="0 0 200 100"><rect x="10" y="10" width="40" height="20"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var sizeButton = Array.prototype.find.call(
        document.querySelectorAll('.nm-diagram-edit-toolbar button'),
        function (node) { return (node.textContent || '').indexOf('画板缩放') === 0; }
      );
      sizeButton.click();
      var dialog = overlay.querySelector('.nm-canvas-size-dialog');
      var width = dialog.querySelector('.nm-canvas-dialog-width');
      var height = dialog.querySelector('.nm-canvas-dialog-height');
      var lock = dialog.querySelector('.nm-canvas-size-lock input');
      width.value = '400';
      width.dispatchEvent(new Event('input', {bubbles: true}));
      out.lockedHeight = height.value;
      lock.checked = false;
      lock.dispatchEvent(new Event('change', {bubbles: true}));
      height.value = '300';
      height.dispatchEvent(new Event('input', {bubbles: true}));
      dialog.querySelector('.nm-canvas-size-apply').click();
      setTimeout(function () {
        var svg = overlay.querySelector('.nm-annotate-svg');
        var shape = overlay._nmState.shapes[0];
        out.viewBox = svg.getAttribute('viewBox');
        out.width = svg.getAttribute('width');
        out.height = svg.getAttribute('height');
        out.shape = shape ? {
          x: shape.getAttribute('x'), y: shape.getAttribute('y'),
          w: shape.getAttribute('width'), h: shape.getAttribute('height')
        } : null;
        document.title = JSON.stringify(out);
      }, 600);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["viewBox"] == "0 0 400 300", result
    assert result["width"] == "400" and result["height"] == "300", result
    assert result["lockedHeight"] == "200", result
    assert result["shape"] == {"x": "20", "y": "30", "w": "80", "h": "60"}, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_text_tool_creates_text_in_place(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var textTool = document.querySelector(
        '.nm-diagram-object-toolbar .nm-annotate-tool[data-tool="text"]'
      );
      textTool.click();
      var rect = svg.getBoundingClientRect();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: rect.left + 60, clientY: rect.top + 60,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var input = document.querySelector('.nm-inline-text-editor');
        out.input = !!input;
        if (input) {
          input.value = 'hello';
          input.dispatchEvent(new KeyboardEvent('keydown', {
            key: 'Enter', bubbles: true
          }));
        }
        setTimeout(function () {
          var state = overlay._nmState;
          var node = state.shapes[state.shapes.length - 1];
          out.shapes = state.shapes.length;
          out.selected = state.selected === node;
          out.kind = node ? node.nodeName.toLowerCase() : '';
          out.text = node ? node.textContent : '';
          out.inline = state.inlineText !== null;
          document.title = JSON.stringify(out);
        }, 300);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["input"] is True, result
    assert result["shapes"] == 1, result
    assert result["selected"] is True, result
    assert result["kind"] == "text", result
    assert result["text"] == "hello", result
    assert result["inline"] is False, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_canvas_resize_scales_content_outside_viewbox(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" '
        'viewBox="0 0 200 200"><rect x="0" y="0" width="800" height="600"/>'
        '</svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var sizeButton = Array.prototype.find.call(
        document.querySelectorAll('.nm-diagram-edit-toolbar button'),
        function (node) { return (node.textContent || '').indexOf('画板缩放') === 0; }
      );
      sizeButton.click();
      overlay.querySelector('.nm-canvas-size-dialog .nm-canvas-size-apply').click();
      setTimeout(function () {
        var shape = overlay._nmState.shapes[0];
        out.viewBox = overlay.querySelector('.nm-annotate-svg').getAttribute('viewBox');
        out.shape = shape ? {
          x: shape.getAttribute('x'), y: shape.getAttribute('y'),
          w: shape.getAttribute('width'), h: shape.getAttribute('height')
        } : null;
        document.title = JSON.stringify(out);
      }, 600);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["viewBox"] == "0 0 200 200", result
    assert result["shape"] == {"x": "0", "y": "0", "w": "200", "h": "200"}, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_canvas_resize_round_trip_restores_content(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      function shapeInfo() {
        var shape = state.shapes[0];
        return shape ? {
          x: shape.getAttribute('x'), y: shape.getAttribute('y'),
          w: shape.getAttribute('width'), h: shape.getAttribute('height')
        } : null;
      }
      out.before = shapeInfo();
      state.setCanvasSize(400, 300);
      out.big = {viewBox: svg.getAttribute('viewBox'), shape: shapeInfo()};
      state.setCanvasSize(200, 100);
      out.back = {viewBox: svg.getAttribute('viewBox'), shape: shapeInfo()};
      document.title = JSON.stringify(out);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["before"] == {"x": "10", "y": "10", "w": "50", "h": "30"}, result
    assert result["big"]["viewBox"] == "0 0 400 300", result
    assert result["big"]["shape"] == {"x": "20", "y": "30", "w": "100", "h": "90"}, result
    assert result["back"]["viewBox"] == "0 0 200 100", result
    assert result["back"]["shape"] == result["before"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_image_delete_button_opens_dialog(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var button = document.querySelector('.nm-annotated-media .nm-image-delete-btn');
    out.button = !!button;
    if (button) button.click();
    var dialog = document.querySelector('.nm-image-delete-dialog');
    out.dialog = !!dialog;
    out.checkbox = !!(dialog && dialog.querySelector('.nm-image-delete-asset'));
    out.confirm = !!(dialog && dialog.querySelector('.nm-image-delete-confirm'));
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=5000)
    assert result.get("error") is None, result
    assert result["button"] is True, result
    assert result["dialog"] and result["checkbox"] and result["confirm"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_canvas_resize_scales_locked_background(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" viewBox="0 0 800 600">'
        '<defs><pattern id="grid" width="40" height="40" patternUnits="userSpaceOnUse">'
        '<path d="M 40 0 L 0 0 0 40"/></pattern></defs>'
        '<rect width="800" height="600" fill="#fff" data-nm-locked="1"/>'
        '<rect width="800" height="600" fill="url(#grid)" data-nm-locked="1"/>'
        '</svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      overlay._nmState.setCanvasSize(1600, 1200);
      var bg = overlay.querySelectorAll('[data-nm-locked="1"]');
      out.widths = Array.prototype.map.call(bg, function (node) {
        return node.getAttribute('width');
      });
      out.heights = Array.prototype.map.call(bg, function (node) {
        return node.getAttribute('height');
      });
      var pattern = overlay.querySelector('pattern');
      out.pattern = pattern ? pattern.getAttribute('patternTransform') : '';
      out.overflow = document.querySelector('.nm-annotate-svg').style.overflow;
      out.status = overlay.querySelector('.nm-annotate-status').textContent;
      document.title = JSON.stringify(out);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["widths"] == ["1600", "1600"], result
    assert result["heights"] == ["1200", "1200"], result
    assert "scale(2 2)" in result["pattern"], result
    assert result["overflow"] == "hidden", result
    assert "自动适配窗口" in result["status"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_class_and_interface_objects(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      var classTool = document.querySelector('.nm-annotate-tool[data-tool="class"]');
      out.selectIcon = document.querySelector('.nm-annotate-tool[data-tool="select"]').innerHTML;
      out.classIcon = classTool.innerHTML;
      out.interfaceIcon = document.querySelector('.nm-annotate-tool[data-tool="interface"]').innerHTML;
      classTool.click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: rect.left + 120, clientY: rect.top + 120,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var dialog = overlay.querySelector('.nm-class-dialog');
        out.dialog = !!dialog;
        if (dialog) {
          dialog.querySelector('.nm-class-name').value = 'User';
          dialog.querySelector('.nm-class-stereotype').value = 'entity';
          dialog.querySelector('.nm-class-attributes').value = 'id: int\\nname: str';
          dialog.querySelector('.nm-class-methods').value = 'save()';
          dialog.querySelector('.nm-class-save').click();
        }
        setTimeout(function () {
          var state = overlay._nmState;
          var node = state.shapes[state.shapes.length - 1];
          out.kind = node ? node.getAttribute('data-nm-kind') : '';
          out.name = node ? node.getAttribute('data-nm-name') : '';
          out.stereotype = node ? node.getAttribute('data-nm-stereotype') : '';
          out.attributes = node ? node.getAttribute('data-nm-attributes') : '';
          out.methods = node ? node.getAttribute('data-nm-methods') : '';
          out.renderedName = node && node.querySelector('[data-nm-part="name"]')
            ? node.querySelector('[data-nm-part="name"]').textContent : '';
          out.renderedStereo = node && node.querySelector('[data-nm-part="stereotype"]')
            ? node.querySelector('[data-nm-part="stereotype"]').textContent : '';
          var interfaceTool = document.querySelector('.nm-annotate-tool[data-tool="interface"]');
          interfaceTool.click();
          svg.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: rect.left + 320, clientY: rect.top + 120,
            pointerId: 2, bubbles: true, button: 0
          }));
          setTimeout(function () {
            out.interfaceDialog = !!overlay.querySelector('.nm-class-dialog');
            var last = state.shapes[state.shapes.length - 1];
            out.interfaceKind = last ? last.getAttribute('data-nm-kind') : '';
            out.interfaceMode = last ? last.getAttribute('data-nm-interface-mode') : '';
            out.interfaceCircle = !!(last && last.querySelector('[data-nm-part="circle"]'));
            out.interfaceStem = !!(last && last.querySelector('[data-nm-part^="stem"]'));
            document.title = JSON.stringify(out);
          }, 300);
        }, 300);
      }, 200);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["dialog"] is True, result
    assert result["classIcon"] != result["selectIcon"], result
    assert result["interfaceIcon"] != result["selectIcon"], result
    assert result["classIcon"] != result["interfaceIcon"], result
    assert "<circle" in result["interfaceIcon"], result
    assert result["kind"] == "class", result
    assert result["name"] == "User", result
    assert result["stereotype"] == "entity", result
    assert "id: int" in result["attributes"], result
    assert result["methods"] == "save()", result
    assert result["renderedName"] == "User", result
    assert result["renderedStereo"] == "<<entity>>", result
    assert result["interfaceDialog"] is False, result
    assert result["interfaceKind"] == "uml-interface", result
    assert result["interfaceMode"] == "provider", result
    assert result["interfaceCircle"] is True, result
    assert result["interfaceStem"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_line_marker_types(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var lineTool = document.querySelector('.nm-annotate-tool[data-tool="line"]');
      lineTool.click();
      var r = svg.getBoundingClientRect();
      function ev(type, x, y) {
        svg.dispatchEvent(new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        }));
      }
      ev('pointerdown', 40, 40);
      ev('pointerdown', 180, 120);
      state.finishPen();
      setTimeout(function () {
        var line = state.selected;
        out.kind = line ? line.nodeName.toLowerCase() : '';
        out.initialEnd = line ? line.getAttribute('marker-end') : '';
        var start = overlay.querySelector('select[title="起点箭头/marker"]');
        var end = overlay.querySelector('select[title="终点箭头/marker"]');
        out.markerOptions = Array.prototype.map.call(end.options, function (o) { return o.value; });
        start.value = 'diamond';
        start.dispatchEvent(new Event('change', {bubbles: true}));
        end.value = 'triangle';
        end.dispatchEvent(new Event('change', {bubbles: true}));
        setTimeout(function () {
          out.startMarker = line.getAttribute('marker-start');
          out.endMarker = line.getAttribute('marker-end');
          out.markers = Array.prototype.map.call(
            overlay.querySelectorAll('marker'), function (m) {
              return m.getAttribute('data-nm-marker-kind');
            }
          );
          var dm = overlay.querySelector('marker[data-nm-marker-kind="diamond"]');
          out.diamondViewBox = dm ? dm.getAttribute('viewBox') : '';
          out.startIdBefore = line.getAttribute('data-nm-start-marker-id');
          start.value = 'odiamond';
          start.dispatchEvent(new Event('change', {bubbles: true}));
          setTimeout(function () {
            out.startIdAfter = line.getAttribute('data-nm-start-marker-id');
            out.markerAfterChange = line.getAttribute('marker-start');
            out.kindsAfterChange = Array.prototype.map.call(
              overlay.querySelectorAll('marker'), function (m) {
                return m.getAttribute('data-nm-marker-kind');
              }
            );
            start.value = '';
            start.dispatchEvent(new Event('change', {bubbles: true}));
            end.value = '';
            end.dispatchEvent(new Event('change', {bubbles: true}));
            setTimeout(function () {
              out.clearStart = line.getAttribute('marker-start');
              out.clearEnd = line.getAttribute('marker-end');
              out.clearStartData = line.getAttribute('data-nm-start-marker');
              out.clearEndData = line.getAttribute('data-nm-end-marker');
              document.title = JSON.stringify(out);
            }, 300);
          }, 300);
        }, 300);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["kind"] in ("polyline", "bezier"), result
    assert result["initialEnd"] in (None, ""), result
    assert "triangle" in result["markerOptions"], result
    assert "diamond" in result["markerOptions"], result
    assert result["startMarker"].startswith("url(#nm-marker-start-"), result
    assert result["endMarker"].startswith("url(#nm-marker-end-"), result
    assert "diamond" in result["markers"], result
    assert "triangle" in result["markers"], result
    assert result["diamondViewBox"] == "0 0 12 8", result
    assert result["startIdBefore"] != result["startIdAfter"], result
    assert "odiamond" in result["kindsAfterChange"], result
    assert result["markerAfterChange"].startswith("url(#nm-marker-start-"), result
    assert result["clearStart"] is None, result
    assert result["clearEnd"] is None, result
    assert result["clearStartData"] == "", result
    assert result["clearEndData"] == "", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_line_tool_curve_option(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var curve = overlay.querySelector('input[title="新绘制的线条使用曲线"]');
      out.curve = !!curve;
      if (curve) curve.click();
      var lineTool = document.querySelector('.nm-annotate-tool[data-tool="line"]');
      lineTool.click();
      var r = svg.getBoundingClientRect();
      function ev(x, y) {
        svg.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        }));
      }
      ev(40, 60);
      ev(160, 30);
      ev(280, 100);
      state.finishPen();
      setTimeout(function () {
        var node = state.selected;
        out.kind = node ? node.nodeName.toLowerCase() : '';
        out.curveState = state.lineCurve;
        document.title = JSON.stringify(out);
      }, 200);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["curve"] is True, result
    assert result["curveState"] is True, result
    assert result["kind"] == "path", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_line_endpoint_binding_follows_target(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" '
        'viewBox="0 0 400 200">'
        '<rect x="40" y="40" width="100" height="80"/>'
        '<rect x="300" y="40" width="100" height="80"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      function pointer(type, x, y, pointerId) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: pointerId || 1, bubbles: true, button: 0, buttons: 1
        });
      }
      document.querySelector('.nm-annotate-tool[data-tool="line"]').click();
      svg.dispatchEvent(pointer('pointerdown', 90, 80, 2));
      svg.dispatchEvent(pointer('pointerdown', 350, 80, 2));
      state.finishPen();
      setTimeout(function () {
        var line = state.shapes.filter(function (n) {
          return n.nodeName.toLowerCase() === 'polyline';
        })[0];
        out.hasLine = !!line;
        var rects = state.shapes.filter(function (n) {
          return n.nodeName.toLowerCase() === 'rect';
        });
        var startSelect = overlay.querySelector('select[title="起点关联对象"]');
        var endSelect = overlay.querySelector('select[title="终点关联对象"]');
        out.startSelect = !!startSelect;
        if (startSelect) {
          startSelect.value = rects[0].getAttribute('data-nm-id');
          startSelect.dispatchEvent(new Event('change', {bubbles: true}));
        }
        if (endSelect) {
          endSelect.value = rects[1].getAttribute('data-nm-id');
          endSelect.dispatchEvent(new Event('change', {bubbles: true}));
        }
        out.startRef = line ? line.getAttribute('data-nm-start-ref') : '';
        out.endRef = line ? line.getAttribute('data-nm-end-ref') : '';
        var segments = line ? line.getAttribute('points').trim().split(/\\s+/) : [];
        var first = segments[0] || '';
        var last = segments[segments.length - 1] || '';
        out.startBefore = first.split(',');
        out.endBefore = last.split(',');
        var target = rects[0];
        var box = target.getBoundingClientRect();
        var cx = (box.left + box.right) / 2;
        var cy = (box.top + box.bottom) / 2;
        target.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: cx, clientY: cy, pointerId: 3, bubbles: true, button: 0, buttons: 1
        }));
        svg.dispatchEvent(new PointerEvent('pointermove', {
          clientX: cx, clientY: cy - 40, pointerId: 3, bubbles: true, buttons: 1
        }));
        svg.dispatchEvent(new PointerEvent('pointerup', {
          clientX: cx, clientY: cy - 40, pointerId: 3, bubbles: true
        }));
        setTimeout(function () {
          var afterSegments = line ? line.getAttribute('points').trim().split(/\\s+/) : [];
          out.startAfter = (afterSegments[0] || '').split(',');
          out.endAfter = (afterSegments[afterSegments.length - 1] || '').split(',');
          out.startRefAfter = line ? line.getAttribute('data-nm-start-ref') : '';
          document.title = JSON.stringify(out);
        }, 300);
      }, 300);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["hasLine"] is True, result
    assert result["startSelect"] is True, result
    assert result["startRef"], result
    assert result["endRef"], result
    assert result["startBefore"] != result["startAfter"], result
    assert result["endBefore"] == result["endAfter"], result
    assert result["startRefAfter"] == result["startRef"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_line_curve_conversion_of_selected_line(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var curve = overlay.querySelector('input[title="新绘制的线条使用曲线"]');
      var lineTool = document.querySelector('.nm-annotate-tool[data-tool="line"]');
      lineTool.click();
      var r = svg.getBoundingClientRect();
      function ev(x, y) {
        svg.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        }));
      }
      ev(60, 80);
      ev(200, 30);
      ev(320, 120);
      state.finishPen();
      setTimeout(function () {
        var first = state.selected;
        out.before = first ? first.nodeName.toLowerCase() : '';
        curve.click();
        setTimeout(function () {
          var second = state.selected;
          out.curved = second ? second.nodeName.toLowerCase() : '';
          curve.click();
          setTimeout(function () {
            var third = state.selected;
            out.back = third ? third.nodeName.toLowerCase() : '';
            document.title = JSON.stringify(out);
          }, 200);
        }, 200);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=7000)
    assert result.get("error") is None, result
    assert result["before"] == "polyline", result
    assert result["curved"] == "path", result
    assert result["back"] == "polyline", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_class_font_controls_and_multiline_layout(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="class"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: rect.left + 120, clientY: rect.top + 120,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var dialog = overlay.querySelector('.nm-class-dialog');
        if (dialog) {
          dialog.querySelector('.nm-class-name').value = 'User';
          dialog.querySelector('.nm-class-attributes').value = 'id: int\\nname: str';
          dialog.querySelector('.nm-class-methods').value = 'save()\\nload()';
          dialog.querySelector('.nm-class-save').click();
        }
        setTimeout(function () {
          var state = overlay._nmState;
          var node = state.shapes[state.shapes.length - 1];
          function count(part) {
            return Array.prototype.filter.call(
              node.querySelectorAll('[data-nm-part="' + part + '"]'),
              function (el) { return el.textContent.trim(); }
            ).length;
          }
          out.attrs = count('attribute');
          out.methods = count('method');
          out.nameFont = node.querySelector('[data-nm-part="name"]').getAttribute('font-size');
          out.nameStroke = node.querySelector('[data-nm-part="name"]').getAttribute('stroke');
          out.heightBefore = Number(node.getAttribute('data-nm-h'));
          var attrNode = node.querySelector('[data-nm-part="attribute"]');
          out.attrFont = attrNode ? attrNode.getAttribute('font-size') : '';
          var nameControl = overlay.querySelector('select[title="类名字号"]');
          var bodyControl = overlay.querySelector('select[title="类正文（类型、属性、方法）字号"]');
          out.controls = !!nameControl && !!bodyControl;
          if (nameControl) {
            nameControl.value = '28';
            nameControl.dispatchEvent(new Event('change', {bubbles: true}));
          }
          if (bodyControl) {
            bodyControl.value = '16';
            bodyControl.dispatchEvent(new Event('change', {bubbles: true}));
          }
          setTimeout(function () {
            out.nameFontAfter = node.querySelector('[data-nm-part="name"]').getAttribute('font-size');
            out.attrFontAfter = node.querySelector('[data-nm-part="attribute"]').getAttribute('font-size');
            out.heightAfter = Number(node.getAttribute('data-nm-h'));
            out.encoded = node.getAttribute('data-nm-attributes-json') || '';
            document.title = JSON.stringify(out);
          }, 250);
        }, 350);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["attrs"] == 2, result
    assert result["methods"] == 2, result
    assert result["nameFont"] == "20", result
    assert result["nameStroke"] == "none", result
    assert result["attrFont"] == "12", result
    assert result["controls"] is True, result
    assert result["nameFontAfter"] == "28", result
    assert result["attrFontAfter"] == "16", result
    assert "\\n" in result["encoded"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_png_edit_button_offers_annotation_and_external(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-image-edit-btn').click();
    setTimeout(function () {
      var choice = document.querySelector('.nm-edit-choice-dialog');
      out.choice = !!choice;
      out.title = choice ? choice.querySelector('h2').textContent : '';
      out.annotate = !!document.querySelector('.nm-edit-annotate');
      out.external = !!document.querySelector('.nm-edit-external');
      out.internal = !!document.querySelector('.nm-edit-internal');
      var annotate = document.querySelector('.nm-edit-annotate');
      if (annotate) annotate.click();
      setTimeout(function () {
        var overlay = document.querySelector('.nm-annotate-overlay');
        out.editor = overlay ? overlay.querySelector('h2').textContent : '';
        document.title = JSON.stringify(out);
      }, 900);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["choice"] is True, result
    assert result["title"] == "编辑图片", result
    assert result["annotate"] is True and result["external"] is True, result
    assert result["internal"] is False, result
    assert result["editor"] == "图片标注", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_svg_edit_button_offers_internal_editor(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var edit = document.querySelector('.nm-image-edit-btn');
    out.edit = !!edit;
    var hidden = document.querySelector('.nm-svg-file-edit-btn');
    out.hidden = hidden ? hidden.style.display : '';
    if (edit) edit.click();
    setTimeout(function () {
      var choice = document.querySelector('.nm-edit-choice-dialog');
      out.choice = !!choice;
      if (choice) choice.querySelector('.nm-edit-internal').click();
      setTimeout(function () {
        var overlay = document.querySelector('.nm-annotate-overlay');
        out.overlay = !!overlay;
        out.title = overlay ? overlay.querySelector('h2').textContent : '';
        document.title = JSON.stringify(out);
      }, 900);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["edit"] is True, result
    assert result["hidden"] == "none", result
    assert result["choice"] is True, result
    assert result["overlay"] is True, result
    assert result["title"] == "示意图编辑", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_callout_arrow_binding_follows_target(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220" '
        'viewBox="0 0 400 220">'
        '<rect x="40" y="30" width="100" height="70"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      function pointer(type, x, y, id) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: id || 1, bubbles: true, button: 0, buttons: 1
        });
      }
      document.querySelector('.nm-annotate-tool[data-tool="callout"]').click();
      svg.dispatchEvent(pointer('pointerdown', 90, 65, 2));
      svg.dispatchEvent(pointer('pointermove', 260, 160, 2));
      svg.dispatchEvent(pointer('pointerup', 260, 160, 2));
      setTimeout(function () {
        var input = overlay.querySelector('.nm-inline-text-editor');
        out.input = !!input;
        if (input) {
          input.value = '说明';
          input.dispatchEvent(new KeyboardEvent('keydown', {
            key: 'Enter', bubbles: true, cancelable: true
          }));
        }
        setTimeout(function () {
          var callout = state.selected;
          out.callout = !!callout && callout.getAttribute('data-nm-kind') === 'callout';
          var select = overlay.querySelector('select[title="标注关联对象"]');
          out.select = !!select;
          var rect = state.shapes.filter(function (n) {
            return n.nodeName.toLowerCase() === 'rect';
          })[0];
          if (select) {
            select.value = rect.getAttribute('data-nm-id');
            select.dispatchEvent(new Event('change', {bubbles: true}));
          }
          out.targetRef = callout ? callout.getAttribute('data-nm-target-ref') : '';
          out.targetBefore = callout ? [
            callout.getAttribute('data-nm-target-x'),
            callout.getAttribute('data-nm-target-y')
          ] : [];
          var box = rect.getBoundingClientRect();
          var cx = (box.left + box.right) / 2;
          var cy = (box.top + box.bottom) / 2;
          rect.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: cx, clientY: cy, pointerId: 3, bubbles: true, button: 0, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointermove', {
            clientX: cx + 50, clientY: cy + 30, pointerId: 3, bubbles: true, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointerup', {
            clientX: cx + 50, clientY: cy + 30, pointerId: 3, bubbles: true
          }));
          setTimeout(function () {
            out.targetAfter = callout ? [
              callout.getAttribute('data-nm-target-x'),
              callout.getAttribute('data-nm-target-y')
            ] : [];
            document.title = JSON.stringify(out);
          }, 300);
        }, 300);
      }, 250);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["input"] is True, result
    assert result["callout"] is True, result
    assert result["select"] is True, result
    assert result["targetRef"], result
    assert result["targetBefore"] != result["targetAfter"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_property_panel_labels_visibility_and_direct_text_edit(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.querySelector('rect');
      var text = svg.querySelector('text');
      function select(el) {
        var b = el.getBoundingClientRect();
        el.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: Math.max(1, (b.left + b.right) / 2),
          clientY: Math.max(1, (b.top + b.bottom) / 2),
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        }));
        svg.dispatchEvent(new PointerEvent('pointerup', {
          clientX: Math.max(1, (b.left + b.right) / 2),
          clientY: Math.max(1, (b.top + b.bottom) / 2),
          pointerId: 1, bubbles: true
        }));
      }
      function labels() {
        return Array.prototype.filter.call(
          overlay.querySelectorAll('.nm-prop-row'),
          function (row) { return getComputedStyle(row).display !== 'none'; }
        ).map(function (row) { return row.querySelector('.nm-prop-label').textContent; });
      }
      select(text);
      out.textSelected = state.selected === text;
      out.textLabels = labels();
      var badge = overlay.querySelector('.nm-selection-name');
      out.badgeText = badge ? badge.textContent : '';
      var textEdit = overlay.querySelector('textarea[title="文本内容"]');
      out.textEdit = !!textEdit;
      if (textEdit) {
        out.textValue = textEdit.value;
        out.textEditVisible = getComputedStyle(textEdit.parentElement).display !== 'none';
        textEdit.value = 'Hi';
        textEdit.dispatchEvent(new Event('input', {bubbles: true}));
      }
      out.textAfter = text.textContent;
      select(rect);
      out.rectSelected = state.selected === rect;
      out.rectLabels = labels();
      out.badgeAfter = badge ? badge.textContent : '';
      out.hasEditTextButton = Array.prototype.some.call(
        overlay.querySelectorAll('.nm-annotate-action-group button'),
        function (b) { return (b.getAttribute('data-tip') || b.title || '').indexOf('修改文字') >= 0; }
      );
      document.title = JSON.stringify(out);
    }, 900);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["textSelected"] is True, result
    assert "hello" in result["badgeText"], result
    assert result["textEdit"] is True, result
    assert result["textEditVisible"] is True, result
    assert result["textValue"] == "hello", result
    assert result["textAfter"] == "Hi", result
    assert "文本内容" in result["textLabels"], result
    assert "文字大小" in result["textLabels"], result
    assert "线宽" not in result["textLabels"], result
    assert "起点箭头" not in result["textLabels"], result
    assert result["rectSelected"] is True, result
    assert "框" in result["badgeAfter"], result
    assert "线宽" in result["rectLabels"], result
    assert "文本内容" not in result["rectLabels"], result
    assert "类名字号" not in result["rectLabels"], result
    assert result["hasEditTextButton"] is False, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_interface_symbol_roles_and_object_association(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="220" '
        'viewBox="0 0 420 220">'
        '<rect x="40" y="40" width="100" height="70"/>'
        '<rect x="290" y="40" width="100" height="70"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="interface"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: rect.left + 220, clientY: rect.top + 100,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var symbol = state.selected;
        var mode = overlay.querySelector('select[title="接口角色"]');
        mode.value = 'both';
        mode.dispatchEvent(new Event('change', {bubbles: true}));
        var targets = state.shapes.filter(function (n) {
          return n.nodeName.toLowerCase() === 'rect';
        });
        var provider = overlay.querySelector('select[title="提供方对象"]');
        var consumer = overlay.querySelector('select[title="使用方对象"]');
        provider.value = targets[0].getAttribute('data-nm-id');
        provider.dispatchEvent(new Event('change', {bubbles: true}));
        consumer.value = targets[1].getAttribute('data-nm-id');
        consumer.dispatchEvent(new Event('change', {bubbles: true}));
        out.kind = symbol ? symbol.getAttribute('data-nm-kind') : '';
        out.mode = symbol ? symbol.getAttribute('data-nm-interface-mode') : '';
        out.providerRef = symbol ? symbol.getAttribute('data-nm-provider-ref') : '';
        out.consumerRef = symbol ? symbol.getAttribute('data-nm-consumer-ref') : '';
        out.stems = symbol ? symbol.querySelectorAll('[data-nm-part^="stem"]').length : 0;
        out.circle = !!(symbol && symbol.querySelector('[data-nm-part="circle"]'));
        out.socket = !!(symbol && symbol.querySelector('[data-nm-part="socket"]'));
        var cnode = symbol ? symbol.querySelector('[data-nm-part="circle"]') : null;
        var snode = symbol ? symbol.querySelector('[data-nm-part="socket"]') : null;
        if (cnode && snode) {
            var cbox = cnode.getBBox();
            var sbox = snode.getBBox();
            out.circleR = cbox.width / 2;
            out.socketR = Math.max(sbox.width, sbox.height) / 2;
        }
        var symInfo = symbol ? state.interfaceInfo(symbol) : null;
        var s0 = symbol ? symbol.querySelector('[data-nm-part="stem-0"]') : null;
        var s1 = symbol ? symbol.querySelector('[data-nm-part="stem-1"]') : null;
        if (symInfo && s0) out.providerStartDist = Math.hypot(+s0.getAttribute('x1') - symInfo.x, +s0.getAttribute('y1') - symInfo.y);
        if (symInfo && s1) out.consumerStartDist = Math.hypot(+s1.getAttribute('x1') - symInfo.x, +s1.getAttribute('y1') - symInfo.y);
        var stem = s0;
        out.stemBefore = stem ? [stem.getAttribute('x2'), stem.getAttribute('y2')] : [];
        var target = targets[0];
        var box = target.getBoundingClientRect();
        var cx = (box.left + box.right) / 2;
        var cy = (box.top + box.bottom) / 2;
        target.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: cx, clientY: cy, pointerId: 3, bubbles: true, button: 0, buttons: 1
        }));
        svg.dispatchEvent(new PointerEvent('pointermove', {
          clientX: cx + 40, clientY: cy + 50, pointerId: 3, bubbles: true, buttons: 1
        }));
        svg.dispatchEvent(new PointerEvent('pointerup', {
          clientX: cx + 40, clientY: cy + 50, pointerId: 3, bubbles: true
        }));
        setTimeout(function () {
          var stem2 = symbol ? symbol.querySelector('[data-nm-part="stem-0"]') : null;
          out.stemAfter = stem2 ? [stem2.getAttribute('x2'), stem2.getAttribute('y2')] : [];
          document.title = JSON.stringify(out);
        }, 300);
      }, 300);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["kind"] == "uml-interface", result
    assert result["mode"] == "both", result
    assert result["providerRef"], result
    assert result["consumerRef"], result
    assert result["stems"] == 2, result
    assert result["circle"] is True, result
    assert result["socket"] is True, result
    assert result["socketR"] - result["circleR"] >= 8, result
    assert abs(result["providerStartDist"] - result["circleR"]) < 2, result
    assert abs(result["consumerStartDist"] - result["socketR"]) < 2, result
    assert result["stemBefore"] != result["stemAfter"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_class_fields_editable_in_property_panel(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="class"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: rect.left + 150, clientY: rect.top + 150,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var dialog = overlay.querySelector('.nm-class-dialog');
        if (dialog) dialog.querySelector('.nm-class-save').click();
        setTimeout(function () {
          var state = overlay._nmState;
          var node = state.shapes[state.shapes.length - 1];
          var field = overlay.querySelector('textarea[title="文本内容"]');
          out.nameField = !!field;
          if (field) {
            field.value = 'Account';
            field.dispatchEvent(new Event('input', {bubbles: true}));
          }
          var stereotype = overlay.querySelector('input[title="类型（显示为 <<type>>）"]');
          if (stereotype) {
            stereotype.value = 'entity';
            stereotype.dispatchEvent(new Event('input', {bubbles: true}));
          }
          var attributes = overlay.querySelector('textarea[title="类属性"]');
          var methods = overlay.querySelector('textarea[title="类方法"]');
          out.attributesField = !!attributes;
          out.methodsField = !!methods;
          if (attributes) {
            attributes.value = 'id: int\\nname: str';
            attributes.dispatchEvent(new Event('input', {bubbles: true}));
          }
          if (methods) {
            methods.value = 'save()';
            methods.dispatchEvent(new Event('input', {bubbles: true}));
          }
          setTimeout(function () {
            out.name = node.getAttribute('data-nm-name');
            out.stereotype = node.getAttribute('data-nm-stereotype');
            out.attributes = node.getAttribute('data-nm-attributes');
            out.methods = node.getAttribute('data-nm-methods');
            out.nameText = node.querySelector('[data-nm-part="name"]')
              ? node.querySelector('[data-nm-part="name"]').textContent : '';
            out.attributeCount = Array.prototype.filter.call(
              node.querySelectorAll('[data-nm-part="attribute"]'),
              function (el) { return el.textContent.trim(); }
            ).length;
            document.title = JSON.stringify(out);
          }, 300);
        }, 250);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["nameField"] is True, result
    assert result["attributesField"] is True, result
    assert result["methodsField"] is True, result
    assert result["name"] == "Account", result
    assert result["stereotype"] == "entity", result
    assert "id: int" in result["attributes"], result
    assert "name: str" in result["attributes"], result
    assert result["methods"] == "save()", result
    assert result["nameText"] == "Account", result
    assert result["attributeCount"] == 2, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_change_arrow_tool_and_curvature(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      var tool = document.querySelector('.nm-annotate-tool[data-tool="change-arrow"]');
      out.tool = !!tool;
      tool.click();
      function pointer(type, x, y) {
        return new PointerEvent(type, {
          clientX: rect.left + x, clientY: rect.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(pointer('pointerdown', 60, 110));
      svg.dispatchEvent(pointer('pointermove', 300, 170));
      svg.dispatchEvent(pointer('pointerup', 300, 170));
      setTimeout(function () {
        var node = state.selected;
        out.kind = node ? node.getAttribute('data-nm-kind') : '';
        out.bend = node ? node.getAttribute('data-nm-bend') : '';
        out.thickness = node ? node.getAttribute('data-nm-thickness') : '';
        out.rotateHandle = !!svg.querySelector('[data-nm-rotate="1"]');
        var d0 = node ? node.getAttribute('d') : '';
        var bend = overlay.querySelector('input[title="弯曲度"]');
        var thickness = overlay.querySelector('select[title="箭身宽度"]');
        out.controls = !!bend && !!thickness;
        if (bend) {
          bend.value = '60';
          bend.dispatchEvent(new Event('input', {bubbles: true}));
        }
        if (thickness) {
          thickness.value = '40';
          thickness.dispatchEvent(new Event('change', {bubbles: true}));
        }
        setTimeout(function () {
          out.bendAfter = node.getAttribute('data-nm-bend');
          out.thicknessAfter = node.getAttribute('data-nm-thickness');
          out.pathChanged = (node.getAttribute('d') || '') !== d0;
          out.fill = node.getAttribute('fill');
          document.title = JSON.stringify(out);
        }, 250);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["tool"] is True, result
    assert result["kind"] == "change-arrow", result
    assert result["bend"] == "20", result
    assert result["thickness"] == "28", result
    assert result["rotateHandle"] is True, result
    assert result["controls"] is True, result
    assert result["bendAfter"] == "60", result
    assert result["thicknessAfter"] == "40", result
    assert result["pathChanged"] is True, result
    assert result["fill"] == "#ffffff", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_rotation_handle_on_selected_object(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="rect"]').click();
      function pointer(type, x, y) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(pointer('pointerdown', 80, 80));
      svg.dispatchEvent(pointer('pointermove', 220, 170));
      svg.dispatchEvent(pointer('pointerup', 220, 170));
      setTimeout(function () {
        var rect = state.selected;
        var handle = svg.querySelector('[data-nm-rotate="1"]');
        out.handle = !!handle;
        var box = rect.getBoundingClientRect();
        var cx = (box.left + box.right) / 2;
        var cy = (box.top + box.bottom) / 2;
        if (handle) {
          var hb = handle.getBoundingClientRect();
          handle.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: (hb.left + hb.right) / 2, clientY: (hb.top + hb.bottom) / 2,
            pointerId: 2, bubbles: true, button: 0, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointermove', {
            clientX: cx + 120, clientY: cy, pointerId: 2, bubbles: true, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointerup', {
            clientX: cx + 120, clientY: cy, pointerId: 2, bubbles: true
          }));
        }
        setTimeout(function () {
          out.rotation = rect.getAttribute('data-nm-rotation');
          out.transform = rect.getAttribute('transform') || '';
          document.title = JSON.stringify(out);
        }, 250);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["handle"] is True, result
    assert result["rotation"] and abs(float(result["rotation"])) > 1, result
    assert "rotate(" in result["transform"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_change_arrow_middle_node_width_and_fill(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rect = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="change-arrow"]').click();
      function pointer(type, x, y, id) {
        return new PointerEvent(type, {
          clientX: rect.left + x, clientY: rect.top + y,
          pointerId: id || 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(pointer('pointerdown', 60, 120, 1));
      svg.dispatchEvent(pointer('pointermove', 300, 160, 1));
      svg.dispatchEvent(pointer('pointerup', 300, 160, 1));
      setTimeout(function () {
        var node = state.selected;
        var labels = Array.prototype.filter.call(
          overlay.querySelectorAll('.nm-prop-row'),
          function (row) { return getComputedStyle(row).display !== 'none'; }
        ).map(function (row) { return row.querySelector('.nm-prop-label').textContent; });
        out.labels = labels;
        out.fillControl = !!overlay.querySelector('input[title="填充颜色"]');
        out.widthControl = !!overlay.querySelector('select[title="箭身宽度"]');
        var mid = svg.querySelector('[data-nm-resize="mid"]');
        out.midHandle = !!mid;
        var d0 = node.getAttribute('d');
        if (mid) {
          var mb = mid.getBoundingClientRect();
          mid.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: (mb.left + mb.right) / 2, clientY: (mb.top + mb.bottom) / 2,
            pointerId: 2, bubbles: true, button: 0, buttons: 1
          }));
          svg.dispatchEvent(pointer('pointermove', (mb.left + mb.right) / 2 - rect.left + 50,
            (mb.top + mb.bottom) / 2 - rect.top + 30, 2));
          svg.dispatchEvent(pointer('pointerup', (mb.left + mb.right) / 2 - rect.left + 50,
            (mb.top + mb.bottom) / 2 - rect.top + 30, 2));
        }
        var fill = overlay.querySelector('input[title="填充颜色"]');
        if (fill) {
          fill.value = '#00ff00';
          fill.dispatchEvent(new Event('input', {bubbles: true}));
        }
        setTimeout(function () {
          out.midX = node.getAttribute('data-nm-mid-x');
          out.midY = node.getAttribute('data-nm-mid-y');
          out.pathChanged = (node.getAttribute('d') || '') !== d0;
          out.fill = node.getAttribute('fill');
          document.title = JSON.stringify(out);
        }, 250);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["midHandle"] is True, result
    assert "弯曲度" in result["labels"], result
    assert "箭身宽度" in result["labels"], result
    assert "填充颜色" in result["labels"], result
    assert result["fillControl"] is True, result
    assert result["widthControl"] is True, result
    assert result["midX"] is not None and result["midY"] is not None, result
    assert result["pathChanged"] is True, result
    assert result["fill"] == "#00ff00", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_canvas_downscale_keeps_class_text_and_arrow_proportions(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="750" '
        'viewBox="0 0 1000 750">'
        '<g data-nm-kind="class" data-nm-x="100" data-nm-y="100" data-nm-w="200" '
        'data-nm-h="140" data-nm-name="User" data-nm-name-size="20" '
        'data-nm-body-size="12"></g>'
        '<g data-nm-kind="uml-interface" data-nm-x="600" data-nm-y="200" '
        'data-nm-size="20" data-nm-interface-mode="provider" stroke-width="5" '
        'stroke="#e53935"></g>'
        '<path data-nm-kind="change-arrow" data-nm-x1="100" data-nm-y1="400" '
        'data-nm-x2="500" data-nm-y2="450" data-nm-bend="20" '
        'data-nm-thickness="28" stroke-width="5" stroke="#e53935" '
        'fill="#ffffff"></path>'
        '<text x="600" y="600" font-size="64">Text</text>'
        '</svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      state.setCanvasSize(300, 225);
      setTimeout(function () {
        var byKind = {};
        state.shapes.forEach(function (node) {
          byKind[node.getAttribute('data-nm-kind') || node.nodeName.toLowerCase()] = node;
        });
        var cls = byKind.class;
        var arrow = byKind['change-arrow'];
        var iface = byKind['uml-interface'];
        var text = byKind.text;
        out.classBox = cls ? [cls.getAttribute('data-nm-x'), cls.getAttribute('data-nm-y'),
          cls.getAttribute('data-nm-w'), cls.getAttribute('data-nm-h')] : [];
        out.classNameSize = cls ? cls.getAttribute('data-nm-name-size') : '';
        out.classBodySize = cls ? cls.getAttribute('data-nm-body-size') : '';
        out.classNameFont = cls && cls.querySelector('[data-nm-part="name"]')
          ? cls.querySelector('[data-nm-part="name"]').getAttribute('font-size') : '';
        out.arrowThickness = arrow ? arrow.getAttribute('data-nm-thickness') : '';
        out.arrowStroke = arrow ? arrow.getAttribute('stroke-width') : '';
        out.interfaceSize = iface ? iface.getAttribute('data-nm-size') : '';
        out.interfaceStroke = iface ? iface.getAttribute('stroke-width') : '';
        out.textFont = text ? text.getAttribute('font-size') : '';
        document.title = JSON.stringify(out);
      }, 700);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["classBox"] == ["30", "30", "60", "42"], result
    assert abs(float(result["classNameSize"]) - 6) < 0.2, result
    assert abs(float(result["classBodySize"]) - 3.6) < 0.2, result
    assert abs(float(result["classNameFont"]) - 6) < 0.2, result
    assert abs(float(result["arrowThickness"]) - 8.4) < 0.2, result
    assert abs(float(result["arrowStroke"]) - 1.5) < 0.2, result
    assert abs(float(result["interfaceSize"]) - 6) < 0.2, result
    assert abs(float(result["interfaceStroke"]) - 1.5) < 0.2, result
    assert abs(float(result["textFont"]) - 19.2) < 0.2, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_close_unsaved_dialog_cancel_and_discard(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="rect"]').click();
      function ev(type, x, y) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(ev('pointerdown', 40, 40));
      svg.dispatchEvent(ev('pointermove', 100, 100));
      svg.dispatchEvent(ev('pointerup', 100, 100));
      setTimeout(function () {
        document.querySelector('.nm-annotate-close').click();
        var dialog = document.querySelector('.nm-close-choice-dialog');
        out.dialog = !!dialog;
        out.buttons = dialog ? Array.prototype.map.call(
          dialog.querySelectorAll('button'),
          function (b) { return b.textContent; }
        ) : [];
        if (dialog) dialog.querySelector('.nm-close-choice-cancel').click();
        out.stillOpen = !!document.querySelector('.nm-annotate-overlay');
        setTimeout(function () {
          document.querySelector('.nm-annotate-close').click();
          var dialog2 = document.querySelector('.nm-close-choice-dialog');
          if (dialog2) dialog2.querySelector('.nm-close-choice-discard').click();
          out.closed = !document.querySelector('.nm-annotate-overlay');
          document.title = JSON.stringify(out);
        }, 150);
      }, 200);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["dialog"] is True, result
    assert "取消" in result["buttons"] and "放弃修改" in result["buttons"] and "保存并关闭" in result["buttons"], result
    assert result["stillOpen"] is True, result
    assert result["closed"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_close_unsaved_dialog_save(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    captured = {}
    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0") or 0)
        captured.update(json.loads(handler.rfile.read(length).decode("utf-8")))
        body = json.dumps({"ok": True, "svg_rel_path": "pic.svg"}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="rect"]').click();
      function ev(type, x, y) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(ev('pointerdown', 40, 40));
      svg.dispatchEvent(ev('pointermove', 100, 100));
      svg.dispatchEvent(ev('pointerup', 100, 100));
      setTimeout(function () {
        document.querySelector('.nm-annotate-close').click();
        var dialog = document.querySelector('.nm-close-choice-dialog');
        out.dialog = !!dialog;
        if (dialog) dialog.querySelector('.nm-close-choice-save').click();
        setTimeout(function () {
          out.closed = !document.querySelector('.nm-annotate-overlay');
          document.title = JSON.stringify(out);
        }, 500);
      }, 200);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000, api_handler=api_handler)
    assert result.get("error") is None, result
    assert result["dialog"] is True, result
    assert result["closed"] is True, result
    assert captured.get("svg_rel_path") == "pic.svg", captured


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_view_zoom_and_reset_without_changing_canvas(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var img = overlay.querySelector('.nm-annotate-image');
      var canvas = overlay.querySelector('.nm-annotate-canvas');
      var buttons = Array.prototype.slice.call(
        document.querySelectorAll('.nm-diagram-edit-toolbar button')
      );
      function button(text) {
        return buttons.filter(function (b) { return b.textContent === text; })[0];
      }
      out.initialWidth = img.getBoundingClientRect().width;
      out.viewBox = overlay.querySelector('.nm-annotate-svg').getAttribute('viewBox');
      button('放大').click();
      button('放大').click();
      setTimeout(function () {
        out.scale = state.viewScale;
        out.zoomStyle = canvas.style.zoom;
        out.zoomedWidth = img.getBoundingClientRect().width;
        out.viewBoxAfter = overlay.querySelector('.nm-annotate-svg').getAttribute('viewBox');
        button('适应').click();
        setTimeout(function () {
          out.resetScale = state.viewScale;
          out.resetZoomStyle = canvas.style.zoom;
          out.resetWidth = img.getBoundingClientRect().width;
          document.title = JSON.stringify(out);
        }, 150);
      }, 150);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["scale"] > 1, result
    assert result["zoomStyle"], result
    assert result["zoomedWidth"] > result["initialWidth"], result
    assert result["viewBox"] == result["viewBoxAfter"], result
    assert abs(result["resetScale"] - 1) < 0.01, result
    assert result["resetZoomStyle"] == "", result
    assert abs(result["resetWidth"] - result["initialWidth"]) < 1, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_grid_snapping_for_draw(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.__errors = [];
    window.addEventListener('error', function (e) { window.__errors.push(String(e.message || e)); });
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      function ev(type, x, y, id) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: id || 1, bubbles: true, button: 0, buttons: 1
        });
      }
      var snap = overlay.querySelector('input[title="移动和绘制时吸附到 40px 网格"]');
      out.snap = !!snap;
      if (snap) snap.click();
      document.querySelector('.nm-annotate-tool[data-tool="rect"]').click();
      svg.dispatchEvent(ev('pointerdown', 50, 50));
      svg.dispatchEvent(ev('pointermove', 70, 70));
      svg.dispatchEvent(ev('pointerup', 70, 70));
      setTimeout(function () {
        var rect = state.selected;
        out.drawBox = rect ? [rect.getAttribute('x'), rect.getAttribute('y'),
          rect.getAttribute('width'), rect.getAttribute('height')] : [];
        out.errors = window.__errors || [];
        document.title = JSON.stringify(out);
      }, 250);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["snap"] is True, result
    assert result["drawBox"] == ["40", "40", "40", "40"], result
    assert result["errors"] == [], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_multi_selection_rotation_and_scaling(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="240" '
        'viewBox="0 0 420 240">'
        '<rect x="40" y="40" width="80" height="60"/>'
        '<rect x="260" y="120" width="80" height="60"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      state.selectAll();
      setTimeout(function () {
        out.count = state.selection.length;
        out.multiResize = svg.querySelectorAll('[data-nm-multi-resize]').length;
        out.rotateHandle = !!svg.querySelector('[data-nm-rotate="1"]');
        var rects = state.selection.filter(function (n) { return n.nodeName.toLowerCase() === 'rect'; });
        var r0 = rects[0], r1 = rects[1];
        var b0 = r0.getBoundingClientRect(), b1 = r1.getBoundingClientRect();
        var cx = (Math.min(b0.left, b1.left) + Math.max(b0.right, b1.right)) / 2;
        var cy = (Math.min(b0.top, b1.top) + Math.max(b0.bottom, b1.bottom)) / 2;
        var rot = svg.querySelector('[data-nm-rotate="1"]');
        if (rot) {
          var rb = rot.getBoundingClientRect();
          rot.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: (rb.left + rb.right) / 2, clientY: (rb.top + rb.bottom) / 2,
            pointerId: 1, bubbles: true, button: 0, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointermove', {
            clientX: cx + 100, clientY: cy, pointerId: 1, bubbles: true, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointerup', {
            clientX: cx + 100, clientY: cy, pointerId: 1, bubbles: true
          }));
        }
        setTimeout(function () {
          out.rot0 = r0.getAttribute('data-nm-rotation');
          out.rot1 = r1.getAttribute('data-nm-rotation');
          var w0 = r0.getAttribute('width');
          var scaleHandle = svg.querySelector('[data-nm-multi-resize="se"]');
          if (scaleHandle) {
            var sb = scaleHandle.getBoundingClientRect();
            var hx = (sb.left + sb.right) / 2, hy = (sb.top + sb.bottom) / 2;
            var vx = hx - cx, vy = hy - cy;
            scaleHandle.dispatchEvent(new PointerEvent('pointerdown', {
              clientX: hx, clientY: hy, pointerId: 2, bubbles: true, button: 0, buttons: 1
            }));
            svg.dispatchEvent(new PointerEvent('pointermove', {
              clientX: cx + vx * 1.5, clientY: cy + vy * 1.5, pointerId: 2, bubbles: true, buttons: 1
            }));
            svg.dispatchEvent(new PointerEvent('pointerup', {
              clientX: cx + vx * 1.5, clientY: cy + vy * 1.5, pointerId: 2, bubbles: true
            }));
          }
          setTimeout(function () {
            out.widthBefore = w0;
            out.widthAfter = r0.getAttribute('width');
            out.scaleHandle = !!scaleHandle;
            document.title = JSON.stringify(out);
          }, 250);
        }, 250);
      }, 250);
    }, 800);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["count"] == 2, result
    assert result["multiResize"] == 4, result
    assert result["rotateHandle"] is True, result
    assert abs(float(result["rot0"])) > 1 and abs(float(result["rot1"])) > 1, result
    assert result["scaleHandle"] is True, result
    assert float(result["widthAfter"]) > float(result["widthBefore"]), result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_text_wraps_by_width_and_newlines(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="text"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: r.left + 30, clientY: r.top + 40,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var input = overlay.querySelector('.nm-inline-text-editor');
        if (input) {
          input.value = 'hello world';
          input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
        }
        setTimeout(function () {
          var node = state.selected;
          var originalWidth = node.getAttribute('data-nm-w');
          var fontSize = overlay.querySelector('select[title="文字大小"]');
          if (fontSize) {
            fontSize.value = '64';
            fontSize.dispatchEvent(new Event('change', {bubbles: true}));
          }
          setTimeout(function () {
            out.wrapped = node.querySelectorAll('tspan').length;
            out.width = node.getAttribute('data-nm-w');
            out.originalWidth = originalWidth;
            var text = overlay.querySelector('textarea[title="文本内容"]');
            if (text) {
              text.value = '第一行\\n第二行';
              text.dispatchEvent(new Event('input', {bubbles: true}));
            }
            setTimeout(function () {
              out.lines = node.querySelectorAll('tspan').length;
              out.source = node.getAttribute('data-nm-text');
              out.encoded = node.getAttribute('data-nm-text-json');
              out.corners = svg.querySelectorAll(
                '[data-nm-resize="nw"],[data-nm-resize="ne"],' +
                '[data-nm-resize="sw"],[data-nm-resize="se"]'
              ).length;
              out.fontHandle = !!svg.querySelector('[data-nm-resize="font"]');
              out.rendered = Array.prototype.map.call(node.querySelectorAll('tspan'), function (t) {
                return t.textContent;
              });
              document.title = JSON.stringify(out);
            }, 200);
          }, 200);
        }, 250);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["wrapped"] > 1, result
    assert result["width"] == result["originalWidth"], result
    assert result["lines"] >= 2, result
    assert "\n" in result["source"], result
    assert "\\n" in result["encoded"], result
    assert result["corners"] == 4, result
    assert result["fontHandle"] is False, result
    assert len(result["rendered"]) >= 2, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_text_corner_handle_wraps_text(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="text"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: r.left + 30, clientY: r.top + 40,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var input = overlay.querySelector('.nm-inline-text-editor');
        if (input) {
          input.value = 'hello world';
          input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
        }
        setTimeout(function () {
          var node = state.selected;
          out.widthBefore = node.getAttribute('data-nm-w');
          out.fontBefore = node.getAttribute('font-size');
          out.linesBefore = node.querySelectorAll('tspan').length;
          var handle = svg.querySelector('[data-nm-resize="se"]');
          if (handle) {
            var b = handle.getBoundingClientRect();
            var hx = (b.left + b.right) / 2, hy = (b.top + b.bottom) / 2;
            handle.dispatchEvent(new PointerEvent('pointerdown', {
              clientX: hx, clientY: hy, pointerId: 2, bubbles: true, button: 0, buttons: 1
            }));
            svg.dispatchEvent(new PointerEvent('pointermove', {
              clientX: hx - 70, clientY: hy, pointerId: 2, bubbles: true, buttons: 1
            }));
            svg.dispatchEvent(new PointerEvent('pointerup', {
              clientX: hx - 70, clientY: hy, pointerId: 2, bubbles: true
            }));
          }
          setTimeout(function () {
            out.widthAfter = node.getAttribute('data-nm-w');
            out.fontAfter = node.getAttribute('font-size');
            out.linesAfter = node.querySelectorAll('tspan').length;
            out.handle = !!handle;
            document.title = JSON.stringify(out);
          }, 200);
        }, 250);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["handle"] is True, result
    assert float(result["widthAfter"]) < float(result["widthBefore"]), result
    assert result["fontAfter"] == result["fontBefore"], result
    assert result["linesAfter"] > result["linesBefore"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_text_creation_drag_and_edit_keep_position(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      var vb = svg.getAttribute('viewBox').split(/\\s+/).map(Number);
      function viewPoint(x, y) {
        return {
          x: (r.left + x - r.left) * vb[2] / r.width,
          y: (r.top + y - r.top) * vb[3] / r.height
        };
      }
      document.querySelector('.nm-annotate-tool[data-tool="text"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: r.left + 30, clientY: r.top + 40,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var input = overlay.querySelector('.nm-inline-text-editor');
        if (input) {
          input.value = 'hello';
          input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
        }
        setTimeout(function () {
          var node = state.selected;
          out.created = [node.getAttribute('x'), node.getAttribute('y')];
          out.expected = [30 * vb[2] / r.width, 40 * vb[3] / r.height];
          out.tspanAbsolute = !!node.querySelector('tspan[x], tspan[y]');
          out.createdXs = Array.prototype.map.call(node.querySelectorAll('tspan'), function (t) {
            return t.getAttribute('x');
          });
          var target = node.querySelector('tspan') || node;
          var b = target.getBoundingClientRect();
          target.dispatchEvent(new PointerEvent('pointerdown', {
            clientX: (b.left + b.right) / 2, clientY: (b.top + b.bottom) / 2,
            pointerId: 2, bubbles: true, button: 0, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointermove', {
            clientX: (b.left + b.right) / 2 + 20, clientY: (b.top + b.bottom) / 2 + 20,
            pointerId: 2, bubbles: true, buttons: 1
          }));
          svg.dispatchEvent(new PointerEvent('pointerup', {
            clientX: (b.left + b.right) / 2 + 20, clientY: (b.top + b.bottom) / 2 + 20,
            pointerId: 2, bubbles: true
          }));
          setTimeout(function () {
            out.dragged = [node.getAttribute('x'), node.getAttribute('y')];
            var text = overlay.querySelector('textarea[title="文本内容"]');
            if (text) {
              text.value = 'line1\\nline2';
              text.dispatchEvent(new Event('input', {bubbles: true}));
            }
            setTimeout(function () {
              out.afterEdit = [node.getAttribute('x'), node.getAttribute('y')];
              out.lines = node.querySelectorAll('tspan').length;
              out.tspanAbsoluteAfter = !!node.querySelector('tspan[x], tspan[y]');
              out.editXs = Array.prototype.map.call(node.querySelectorAll('tspan'), function (t) {
                return t.getAttribute('x');
              });
              node.dispatchEvent(new MouseEvent('dblclick', {bubbles: true}));
              setTimeout(function () {
                var inline = overlay.querySelector('.nm-inline-text-editor');
                if (inline) {
                  inline.value = 'inline';
                  inline.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
                }
                setTimeout(function () {
                  out.afterInline = [node.getAttribute('x'), node.getAttribute('y')];
                  out.inlineDone = !overlay.querySelector('.nm-inline-text-editor');
                  document.title = JSON.stringify(out);
                }, 250);
              }, 250);
            }, 200);
          }, 250);
        }, 250);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert float(result["created"][0]) == pytest.approx(float(result["expected"][0]), abs=2), result
    assert float(result["created"][1]) == pytest.approx(float(result["expected"][1]), abs=2), result
    assert result["tspanAbsolute"] is True, result
    assert len(set(result["createdXs"])) == 1, result
    assert float(result["dragged"][0]) > float(result["created"][0]) + 10, result
    assert float(result["dragged"][1]) > float(result["created"][1]) + 10, result
    assert result["afterEdit"] == result["dragged"], result
    assert result["lines"] >= 2, result
    assert result["tspanAbsoluteAfter"] is True, result
    assert len(set(result["editXs"])) == 1, result
    assert result["afterInline"] == result["dragged"], result
    assert result["inlineDone"] is True, result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_view_zoom_keeps_inline_text_editor_aligned(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      state.zoomView(2);
      setTimeout(function () {
        var r = svg.getBoundingClientRect();
        var clickX = r.left + 30;
        var clickY = r.top + 40;
        document.querySelector('.nm-annotate-tool[data-tool="text"]').click();
        svg.dispatchEvent(new PointerEvent('pointerdown', {
          clientX: clickX, clientY: clickY,
          pointerId: 1, bubbles: true, button: 0
        }));
        setTimeout(function () {
          var input = overlay.querySelector('.nm-inline-text-editor');
          out.input = !!input;
          out.zoom = state.viewScale;
          if (input) {
            var b = input.getBoundingClientRect();
            out.clickX = clickX;
            out.inputLeft = b.left;
            input.value = 'zoomed';
            input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
          }
          setTimeout(function () {
            var node = state.selected;
            var vb = svg.getAttribute('viewBox').split(/\\s+/).map(Number);
            var rr = svg.getBoundingClientRect();
            out.textX = node ? Number(node.getAttribute('x')) : NaN;
            out.expectedX = (clickX - rr.left) * vb[2] / rr.width;
            out.text = node ? node.textContent : '';
            document.title = JSON.stringify(out);
          }, 250);
        }, 250);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["input"] is True, result
    assert abs(result["zoom"] - 2) < 0.01, result
    assert abs(result["inputLeft"] - result["clickX"]) < 4, result
    assert abs(float(result["textX"]) - float(result["expectedX"])) < 2, result
    assert result["text"] == "zoomed", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_wrapped_text_lines_share_left_edge(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      document.querySelector('.nm-annotate-tool[data-tool="text"]').click();
      svg.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: r.left + 30, clientY: r.top + 40,
        pointerId: 1, bubbles: true, button: 0
      }));
      setTimeout(function () {
        var input = overlay.querySelector('.nm-inline-text-editor');
        if (input) {
          input.value = '文本\\n这里包括很多内容';
          input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
        }
        setTimeout(function () {
          var node = state.selected;
          var width = overlay.querySelector('input[title="文本宽度（自动换行）"]');
          if (width) {
            width.value = '50';
            width.dispatchEvent(new Event('input', {bubbles: true}));
          }
          setTimeout(function () {
            var spans = Array.prototype.slice.call(node.querySelectorAll('tspan'));
            out.width = node.getAttribute('data-nm-w');
            out.xs = spans.map(function (t) { return t.getAttribute('x'); });
            out.ys = spans.map(function (t) { return Number(t.getAttribute('y')); });
            out.parentX = node.getAttribute('x');
            out.lines = spans.length;
            document.title = JSON.stringify(out);
          }, 250);
        }, 300);
      }, 250);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["width"] == "50", result
    assert result["lines"] >= 2, result
    assert len(set(result["xs"])) == 1, result
    assert result["xs"][0] == result["parentX"], result
    assert all(b > a for a, b in zip(result["ys"], result["ys"][1:])), result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_closed_line_toggle_and_fill(tmp_path):
    root = _annotation_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-annotate-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var r = svg.getBoundingClientRect();
      function ev(x, y) {
        return new PointerEvent('pointerdown', {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0
        });
      }
      document.querySelector('.nm-annotate-tool[data-tool="line"]').click();
      svg.dispatchEvent(ev(20, 20));
      svg.dispatchEvent(ev(60, 20));
      svg.dispatchEvent(ev(40, 60));
      state.finishPen();
      setTimeout(function () {
        var close = overlay.querySelector('input[title="首尾相连（闭合后可填充）"]');
        out.hasClose = !!close;
        out.beforeTag = state.selected ? state.selected.nodeName.toLowerCase() : '';
        if (close) close.click();
        setTimeout(function () {
          out.closed = state.selected ? state.selected.getAttribute('data-nm-closed') : null;
          out.closedTag = state.selected ? state.selected.nodeName.toLowerCase() : '';
          var rows = Array.prototype.slice.call(overlay.querySelectorAll('.nm-prop-row'));
          var fillRow = rows.filter(function (row) {
            var label = row.querySelector('.nm-prop-label');
            return label && label.textContent === '填充';
          })[0];
          out.fillVisible = !!fillRow && fillRow.style.display !== 'none';
          var fill = fillRow ? fillRow.querySelector('input[type="checkbox"]') : null;
          if (fill) fill.click();
          setTimeout(function () {
            out.fill = state.selected ? state.selected.getAttribute('fill') : null;
            var close2 = overlay.querySelector('input[title="首尾相连（闭合后可填充）"]');
            if (close2) close2.click();
            setTimeout(function () {
              out.unclosed = state.selected ? state.selected.getAttribute('data-nm-closed') : null;
              out.unclosedTag = state.selected ? state.selected.nodeName.toLowerCase() : '';
              out.unclosedFill = state.selected ? state.selected.getAttribute('fill') : null;
              document.title = JSON.stringify(out);
            }, 200);
          }, 200);
        }, 200);
      }, 300);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000)
    assert result.get("error") is None, result
    assert result["hasClose"] is True, result
    assert result["beforeTag"] == "polyline", result
    assert result["closed"] == "1", result
    assert result["closedTag"] == "polygon", result
    assert result["fillVisible"] is True, result
    assert result["fill"] not in (None, "none"), result
    assert result["unclosed"] is None, result
    assert result["unclosedTag"] == "polyline", result
    assert result["unclosedFill"] == "none", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_svg_editor_object_id_edit_updates_refs_and_hides_badge(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="200" viewBox="0 0 400 200">'
        '<rect data-nm-id="box-a" x="30" y="30" width="80" height="50"/>'
        '<rect data-nm-id="box-b" x="250" y="30" width="80" height="50"/>'
        '<line data-nm-id="ln-1" data-nm-start-ref="box-a" data-nm-end-ref="box-b" '
        'x1="110" y1="55" x2="250" y2="55" stroke="#000"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text("# A\n\n![](pic.svg)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      var rectA = svg.querySelector('rect[data-nm-id="box-a"]');
      var line = svg.querySelector('line[data-nm-id="ln-1"]');
      var b = rectA.getBoundingClientRect();
      rectA.dispatchEvent(new PointerEvent('pointerdown', {
        clientX: (b.left + b.right) / 2, clientY: (b.top + b.bottom) / 2,
        pointerId: 1, bubbles: true, button: 0, buttons: 1
      }));
      svg.dispatchEvent(new PointerEvent('pointerup', {
        clientX: (b.left + b.right) / 2, clientY: (b.top + b.bottom) / 2,
        pointerId: 1, bubbles: true
      }));
      var input = overlay.querySelector('[data-nm-prop="id"] input');
      out.idVisible = !!input && input.parentElement.style.display !== 'none';
      out.before = rectA.getAttribute('data-nm-id');
      input.value = 'renamed-a';
      input.dispatchEvent(new Event('change', {bubbles: true}));
      out.after = rectA.getAttribute('data-nm-id');
      out.startRef = line.getAttribute('data-nm-start-ref');
      out.endRef = line.getAttribute('data-nm-end-ref');
      out.undoEnabled = !!state.undoButton && !state.undoButton.disabled;
      input.value = 'box-b';
      input.dispatchEvent(new Event('change', {bubbles: true}));
      out.dupId = rectA.getAttribute('data-nm-id');
      out.dupInput = input.value;
      var badge = overlay.querySelector('.nm-selection-name');
      out.badgeWithId = badge ? badge.textContent : '';
      var toggle = overlay.querySelector('[data-nm-prop="showId"] input');
      if (toggle) toggle.click();
      out.badgeWithoutId = badge ? badge.textContent : '';
      document.title = JSON.stringify(out);
    }, 900);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=9000)
    assert result.get("error") is None, result
    assert result["idVisible"] is True, result
    assert result["before"] == "box-a", result
    assert result["after"] == "renamed-a", result
    assert result["startRef"] == "renamed-a", result
    assert result["endRef"] == "box-b", result
    assert result["undoEnabled"] is True, result
    assert result["dupId"] == "renamed-a", result
    assert result["dupInput"] == "renamed-a", result
    assert "renamed-a" in result["badgeWithId"], result
    assert "renamed-a" not in result["badgeWithoutId"], result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_svg_edit_choice_defaults_to_internal_and_enter_opens_it(tmp_path):
    root = _svg_project(tmp_path)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-image-edit-btn').click();
    setTimeout(function () {
      var active = document.activeElement;
      out.focused = !!(active && active.classList && active.classList.contains('nm-edit-internal'));
      if (active) active.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', bubbles: true, cancelable: true
      }));
      setTimeout(function () {
        var overlay = document.querySelector('.nm-annotate-overlay');
        out.choiceClosed = !document.querySelector('.nm-edit-choice-dialog');
        out.editorOpen = !!overlay;
        out.title = overlay && overlay.querySelector('h2') ? overlay.querySelector('h2').textContent : '';
        document.title = JSON.stringify(out);
      }, 900);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=9000)
    assert result.get("error") is None, result
    assert result["focused"] is True, result
    assert result["choiceClosed"] is True, result
    assert result["editorOpen"] is True, result
    assert result["title"] == "示意图编辑", result


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_unsaved_editor_guards_link_beforeunload_and_second_open(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "pic.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">'
        '<rect x="10" y="10" width="50" height="30"/></svg>',
        encoding="utf-8",
    )
    (root / "a.md").write_text(
        "# A\n\n[另一篇](b.md)\n\n![](pic.svg)\n", encoding="utf-8"
    )
    (root / "b.md").write_text("# B\n\n正文\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-svg-file-edit-btn').click();
    setTimeout(function () {
      var overlay = document.querySelector('.nm-annotate-overlay');
      var state = overlay._nmState;
      var svg = overlay.querySelector('.nm-annotate-svg');
      state.setTool('rect');
      var r = svg.getBoundingClientRect();
      function ev(type, x, y) {
        return new PointerEvent(type, {
          clientX: r.left + x, clientY: r.top + y,
          pointerId: 1, bubbles: true, button: 0, buttons: 1
        });
      }
      svg.dispatchEvent(ev('pointerdown', 20, 20));
      svg.dispatchEvent(ev('pointermove', 60, 60));
      svg.dispatchEvent(ev('pointerup', 60, 60));
      setTimeout(function () {
        var before = new Event('beforeunload', {cancelable: true});
        window.dispatchEvent(before);
        out.beforeunloadPrevented = before.defaultPrevented;
        var link = document.querySelector('#nm-panel-render a[href]');
        out.linkFound = !!link;
        if (link) link.dispatchEvent(new MouseEvent('click', {
          bubbles: true, cancelable: true, button: 0
        }));
        out.linkPrompt = !!document.querySelector('.nm-close-choice-dialog');
        var cancel = document.querySelector('.nm-close-choice-cancel');
        if (cancel) cancel.click();
        window.nmOpenImageEditorByRef('pic.svg');
        out.secondOpenPrompt = !!document.querySelector('.nm-close-choice-dialog');
        var cancel2 = document.querySelector('.nm-close-choice-cancel');
        if (cancel2) cancel2.click();
        out.editorKept = !!document.querySelector('.nm-annotate-overlay');
        out.noChoice = !document.querySelector('.nm-edit-choice-dialog');
        document.title = JSON.stringify(out);
      }, 300);
    }, 900);
  } catch (e) { document.title = JSON.stringify({error: String(e), stack: e.stack}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=9000)
    assert result.get("error") is None, result
    assert result["beforeunloadPrevented"] is True, result
    assert result["linkFound"] is True, result
    assert result["linkPrompt"] is True, result
    assert result["secondOpenPrompt"] is True, result
    assert result["editorKept"] is True, result
    assert result["noChoice"] is True, result
