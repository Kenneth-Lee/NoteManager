from __future__ import annotations

import http.client
import json
import shutil
import sys
from pathlib import Path

import pytest

from notemanager.daemon import NoteManagerDaemon
from notemanager.web import start_web_server

CHROMIUM = (
    shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)


def _daemon(tmp_path: Path) -> NoteManagerDaemon:
    root = tmp_path / "project"
    (root / "dir" / "sub").mkdir(parents=True)
    (root / "dir" / "note.rst").write_text("Note\n====\n", encoding="utf-8")
    d = NoteManagerDaemon()
    d._observers = {str(root): None}
    d.config["directories"] = [str(root)]
    d.config["default_project"] = str(root)
    return d


def test_to_resolves_default_project_name_id_directory_and_note(tmp_path):
    d = _daemon(tmp_path)
    root = Path(next(iter(d._observers)))
    assert d.resolve_to("")["url"] == "/p/0/"
    assert d.resolve_to("$$")["url"] == "/"
    assert d.resolve_to("dir")["url"] == "/p/0/#nm-dir=dir"
    assert d.resolve_to("dir/sub")["url"] == "/p/0/#nm-dir=dir%2Fsub"
    assert d.resolve_to("dir/note")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$" + root.name + "/dir/note.rst")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$#0/dir/note")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("$#99")["ok"] is False
    assert d.resolve_to("missing")["ok"] is False
    assert d.resolve_to("$" + root.name + "/../outside")["ok"] is False


def test_to_api_returns_url(tmp_path):
    d = _daemon(tmp_path)
    server = start_web_server(d, 0)
    port = server.server_address[1]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        body = json.dumps({"target": "dir/note"}).encode("utf-8")
        conn.request("POST", "/api/to", body, {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        })
        r = conn.getresponse()
        data = json.loads(r.read())
        assert r.status == 200 and data["ok"] is True, data
        assert data["url"] == "/p/0/dir/note.html"
    finally:
        conn.close()
        server.shutdown()
        server.server_close()


def test_to_fuzzy_fallback_matches_contiguous_path_substring(tmp_path):
    d = _daemon(tmp_path)
    assert d.resolve_to("dir")["url"] == "/p/0/#nm-dir=dir"
    assert d.resolve_to("ote")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("ub")["url"] == "/p/0/#nm-dir=dir%2Fsub"
    assert d.resolve_to("r/not")["url"] == "/p/0/dir/note.html"
    assert d.resolve_to("dr/nt")["ok"] is False
    assert d.resolve_to("missing")["ok"] is False

    root = Path(next(iter(d._observers)))
    (root / "dir" / "note.rst").write_text("SecretProseOnly\n====\n", encoding="utf-8")
    assert d.resolve_to("SecretProse")["ok"] is False, "to 不应搜正文"
    (root / "dir" / "vfio-mdev.rst").write_text("Other\n=====\n", encoding="utf-8")
    assert d.resolve_to("vim")["ok"] is False, "子序列不算匹配"
    (root / "dir" / "vim").mkdir()
    (root / "dir" / "vim" / "lsp.rst").write_text("LSP\n===\n", encoding="utf-8")
    data = d.resolve_to("vim")
    assert data["ok"] is True and [c["path"] for c in data["candidates"]] == [
        "dir/vim", "dir/vim/lsp.rst",
    ], data


def test_to_fuzzy_ambiguity_returns_candidates(tmp_path):
    d = _daemon(tmp_path)
    root = Path(next(iter(d._observers)))
    (root / "dir" / "alpha.md").write_text("# Alpha\n", encoding="utf-8")
    (root / "dir" / "alpine.md").write_text("# Alpine\n", encoding="utf-8")
    data = d.resolve_to("alp")
    assert data["ok"] is True and "url" not in data, data
    assert [c["path"] for c in data["candidates"]] == [
        "dir/alpha.md", "dir/alpine.md",
    ], data
    assert data["candidate_count"] == 2, data


def test_to_exact_extension_ambiguity_returns_candidates(tmp_path):
    d = _daemon(tmp_path)
    root = Path(next(iter(d._observers)))
    (root / "dir" / "note.md").write_text("# Note\n", encoding="utf-8")
    data = d.resolve_to("dir/note")
    assert data["ok"] is True and "url" not in data, data
    assert [c["title"] for c in data["candidates"]] == [
        "dir/note.md", "dir/note.rst",
    ], data


def test_to_fuzzy_project_names_and_paths(tmp_path):
    base = tmp_path / "multi"
    for name in ("notes", "notebook"):
        root = base / name
        root.mkdir(parents=True)
        (root / "a.md").write_text("# A\n", encoding="utf-8")
    d = NoteManagerDaemon()
    d._observers = {str(base / name): None for name in ("notes", "notebook")}
    d.config["directories"] = list(d._observers)
    d.config["default_project"] = str(base / "notes")

    projects = d.resolve_to("$note")
    assert projects["ok"] is True and [c["kind"] for c in projects["candidates"]] == [
        "project", "project",
    ], projects
    assert [c["project_name"] for c in projects["candidates"]] == [
        "notes", "notebook",
    ], projects
    assert d.resolve_to("$notes")["url"] == "/p/0/"

    paths = d.resolve_to("$note/a")
    assert paths["ok"] is True and "url" not in paths, paths
    assert [(c["project_name"], c["path"]) for c in paths["candidates"]] == [
        ("notes", "a.md"), ("notebook", "a.md"),
    ], paths


@pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")
def test_to_candidate_picker_uses_arrow_keys_and_enter(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser

    ui = _make_project(tmp_path, "# To\n\nbody\n")
    page = ui / "a.html"
    requested = []

    def api(handler):
        raw = handler.rfile.read(int(handler.headers.get("Content-Length", "0")) or 0) or b"{}"
        body = json.loads(raw)
        if handler.path != "/api/to":
            handler.send_response(404)
            handler.end_headers()
            return
        requested.append(body)
        out = {
            "ok": True,
            "target": body.get("target", ""),
            "candidate_count": 2,
            "truncated": False,
            "candidates": [
                {"kind": "note", "project": 0, "project_name": "project",
                 "path": "dir/alpha.md", "title": "dir/alpha.md",
                 "detail": "project · 笔记", "url": "#pick-alpha"},
                {"kind": "note", "project": 0, "project_name": "project",
                 "path": "dir/alpine.md", "title": "dir/alpine.md",
                 "detail": "project · 笔记", "url": "#pick-alpine"},
            ],
        }
        data = json.dumps(out, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: ':', code: 'Semicolon', bubbles: true, cancelable: true
    }));
    var input = document.querySelector('.nm-cmd-line .nm-cmd-input');
    input.value = 'to alp';
    input.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
      bubbles: true, cancelable: true
    }));
    setTimeout(function () {
      var picker = document.querySelector('.nm-to-picker');
      var items = picker ? picker.querySelectorAll('.nm-to-picker-item') : [];
      out.picker = !!picker;
      out.titles = Array.prototype.map.call(items, function (item) {
        return item.querySelector('.nm-to-picker-title').textContent;
      });
      out.focused = document.activeElement === items[0];
      if (items[0]) {
        items[0].dispatchEvent(new KeyboardEvent('keydown', {
          key: 'ArrowDown', code: 'ArrowDown', keyCode: 40, which: 40,
          bubbles: true, cancelable: true
        }));
        out.secondFocused = document.activeElement === items[1];
        document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
      }
      setTimeout(function () {
        out.hash = location.hash;
        out.closed = !document.querySelector('.nm-to-picker');
        document.title = JSON.stringify(out);
      }, 300);
    }, 500);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    result = _run_browser(page, script, budget_ms=8000, api_handler=api)
    assert result.get("error") is None, result
    assert requested and requested[0]["target"] == "alp", requested
    assert result["picker"] is True, result
    assert result["titles"] == ["dir/alpha.md", "dir/alpine.md"], result
    assert result["focused"] is True, result
    assert result["secondFocused"] is True, result
    assert result["hash"] == "#pick-alpine", result
    assert result["closed"] is True, result


def test_to_single_fuzzy_project_resolves_to_project_root(tmp_path):
    root = tmp_path / "notebook"
    root.mkdir()
    (root / "a.md").write_text("# A\n", encoding="utf-8")
    d = NoteManagerDaemon()
    d._observers = {str(root): None}
    d.config["directories"] = [str(root)]
    d.config["default_project"] = str(root)
    assert d.resolve_to("$note")["url"] == "/p/0/"
