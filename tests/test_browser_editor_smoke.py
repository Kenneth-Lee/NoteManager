"""Headless-browser smoke tests for the source object editors.

These tests intentionally use the Chromium binary directly instead of adding a
Node/Playwright dependency to the project.  They are skipped when Chromium is
not installed.
"""

from __future__ import annotations

import html
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from notemanager.builder import full_build
from notemanager.daemon import NoteManagerDaemon
import notemanager.help as help_mod


CHROMIUM = (
    shutil.which("chromium")
    or shutil.which("chromium-browser")
    or shutil.which("google-chrome")
)
pytestmark = pytest.mark.skipif(CHROMIUM is None, reason="Chromium is not installed")


def _make_project(tmp_path: Path, source: str, ext: str = ".md") -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / ("a" + ext)).write_text(source, encoding="utf-8")
    full_build(root)
    return root / ".NoteManager" / "html"


def _run_browser(
    page: Path,
    script: str,
    suffix: str = "",
    url_path: str = "/p/0/",
    api_handler=None,
    serve_mutator=None,
    budget_ms: int = 8000,
) -> dict:
    """serve_mutator(path, n)：第 n 次请求 path 时返回替换后的 HTML 字符串，
    返回 None 则回落到静态文件。用于模拟保存后 rebuild 完成的新产物。
    budget_ms：virtual-time 预算；页面含 mermaid 等重前端库时需要放宽。"""
    serve_counts: dict[str, int] = {}
    page.write_text(
        page.read_text(encoding="utf-8").replace("</body>", script + "</body>"),
        encoding="utf-8",
    )

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(page.parent), **kwargs)

        def do_POST(self):
            if api_handler and self.path.startswith("/api/"):
                api_handler(self)
                return
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()

        def do_GET(self):
            if serve_mutator is not None:
                n = serve_counts.get(self.path, 0) + 1
                serve_counts[self.path] = n
                try:
                    body = serve_mutator(self.path, n)
                except Exception:
                    body = None
                if body is not None:
                    data = body.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            super().do_GET()

        def translate_path(self, path):
            # The editor only initializes on /p/<project>/... URLs; help pages
            # need their real /help/ path so their help-specific script runs.
            if path.startswith(url_path):
                path = path[len(url_path.rstrip("/")):]
            return super().translate_path(path)

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}{url_path}{page.name}{suffix}"
        result = subprocess.run(
            [
                CHROMIUM,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--window-size=1400,1000",
                f"--user-data-dir={page.parent / '.browser-profile'}",
                f"--virtual-time-budget={budget_ms}",
                "--dump-dom",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    match = re.search(r"<title>(.*?)</title>", result.stdout, re.S)
    assert match, result.stderr[-2000:]
    return json.loads(html.unescape(match.group(1)))


def test_source_focus_and_math_palette(tmp_path):
    ui = _make_project(
        tmp_path,
        "# Math\n\ntext\n\nInline $x^2$.\n",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      document.dispatchEvent(new KeyboardEvent('keydown', {
        code: 'KeyC', key: 'c', ctrlKey: true, altKey: true, bubbles: true
      }));
      setTimeout(function () {
        try {
          out.source = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
          out.focus = !!(document.activeElement && document.activeElement.closest('.CodeMirror'));
          cm.setCursor({line: 4, ch: 9});
          document.getElementById('nm-source-object').click();
          setTimeout(function () {
            out.math = !!document.querySelector('.nm-math-dialog');
            out.palette = document.querySelectorAll('.nm-math-symbol-btn').length;
            document.title = JSON.stringify(out);
          }, 500);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 150);
    } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
  }, 800);
});
</script>""",
    )
    assert "error" not in result, result
    assert result["source"] == "source"
    assert result["focus"] is True
    assert result["math"] is True
    assert result["palette"] >= 10


def test_mermaid_parameter_preview_and_scoped_q(tmp_path):
    ui = _make_project(
        tmp_path,
        "# Git\n\n```mermaid\ngitGraph\n    commit\n```\n",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      cm.setOption('keyMap', 'vim');
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        try {
          cm.setCursor({line: 4, ch: 4});
          document.getElementById('nm-source-object').click();
          setTimeout(function () {
            try {
              out.mermaid = !!document.querySelector('.nm-mermaid-dialog');
              var commit = Array.from(document.querySelectorAll('[data-mermaid-palette]'))
                .filter(function (b) { return b.getAttribute('data-mermaid-palette-label') === '提交'; })[0];
              commit.click();
              setTimeout(function () {
                try {
                  var id = document.querySelector('[data-param="id"]');
                  id.value = 'abc123';
                  id.dispatchEvent(new Event('input', {bubbles: true}));
                  setTimeout(function () {
                    try {
                      out.param = !!document.querySelector('.nm-mermaid-param-dialog');
                      out.svg = !!document.querySelector('#nm-mermaid-param-diagram svg');
                      document.getElementById('nm-mermaid-param-insert').click();
                      setTimeout(function () {
                        try {
                          var mcm = document.querySelector('.nm-mermaid-dialog .CodeMirror').CodeMirror;
                          out.inserted = mcm.getValue().indexOf('commit id: "abc123"') >= 0;
                          CodeMirror.Vim.handleEx(mcm, 'q');
                          setTimeout(function () {
                            out.closed = !document.querySelector('.nm-mermaid-dialog');
                            out.tab = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
                            document.title = JSON.stringify(out);
                          }, 250);
                        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
                      }, 250);
                    } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
                  }, 700);
                } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
              }, 350);
            } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
          }, 1000);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 150);
    } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
  }, 800);
});
</script>""",
    )
    assert "error" not in result, result
    assert result["mermaid"] is True
    assert result["param"] is True
    assert result["svg"] is True
    assert result["inserted"] is True
    assert result["closed"] is True
    assert result["tab"] == "source"


def test_unsaved_dialog_can_discard(tmp_path):
    ui = _make_project(tmp_path, "# Unsaved\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        try {
          var original = cm.getValue();
          cm.setValue(original + '\\nchanged');
          document.querySelector('.nm-tab[data-tab="render"]').click();
          setTimeout(function () {
            try {
              out.choices = document.querySelectorAll('[data-unsaved]').length;
              var discard = document.querySelector('[data-unsaved="discard"]');
              if (discard) discard.click();
              setTimeout(function () {
                out.tab = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
                out.restored = cm.getValue() === original;
                document.title = JSON.stringify(out);
              }, 300);
            } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
          }, 250);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 150);
    } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
  }, 800);
});
</script>""",
    )
    assert "error" not in result, result
    assert result["choices"] == 2
    assert result["tab"] == "render"
    assert result["restored"] is True


def test_home_hash_directory_is_used_for_new_note(tmp_path):
    root = tmp_path / "project"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "one.md").write_text("# One\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-new-root').click();
    setTimeout(function () {
      var dir = document.getElementById('nm-note-dir');
      var crumb = document.getElementById('nm-sidebar-current');
      document.title = JSON.stringify({
        dir: dir ? dir.textContent : null,
        crumb: crumb ? crumb.textContent : null
      });
    }, 300);
  }, 800);
});
</script>""",
        suffix="#nm-dir=sub",
    )
    assert result["dir"] == "sub"
    assert result["crumb"] == "sub"


def test_clicking_leaf_directory_updates_current_path(tmp_path):
    root = tmp_path / "project"
    (root / "sub" / "leaf").mkdir(parents=True)
    (root / "sub" / "leaf" / "one.md").write_text("# One\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var link = document.querySelector('a.nm-g-node[data-dir-path="sub/leaf"]');
    if (!link) { document.title = JSON.stringify({error: 'no leaf node'}); return; }
    var graph = document.querySelector('.nm-dir-graph');
    var widthBefore = graph ? graph.style.width : null;
    var slider = document.getElementById('nm-dir-graph-scale');
    slider.value = '200';
    slider.dispatchEvent(new Event('input', {bubbles: true}));
    link.dispatchEvent(new MouseEvent('click', {bubbles: true, cancelable: true}));
    setTimeout(function () {
      var graphAfter = document.querySelector('.nm-dir-graph');
      var widthAfter = graphAfter ? graphAfter.style.width : null;
      var wrapAfter = graphAfter ? graphAfter.parentElement : null;
      var scaleLabel = document.getElementById('nm-dir-graph-scale-label');
      document.getElementById('nm-new-root').click();
      setTimeout(function () {
        var dir = document.getElementById('nm-note-dir');
        var crumb = document.getElementById('nm-sidebar-current');
        document.title = JSON.stringify({
          hash: decodeURIComponent(location.hash),
          dir: dir ? dir.textContent : null,
          crumb: crumb ? crumb.textContent : null,
          widthBefore: widthBefore,
          widthAfter: widthAfter,
          wrapWidth: wrapAfter ? wrapAfter.clientWidth : null,
          scale: scaleLabel ? scaleLabel.textContent : null
        });
      }, 250);
    }, 350);
  }, 900);
});
</script>""",
    )
    assert result["hash"] == "#nm-dir=sub/leaf"
    assert result["dir"] == "sub/leaf"
    assert result["crumb"] == "sub/leaf"
    assert result["scale"] == "100%"
    assert result["widthAfter"]
    assert int(result["widthAfter"].replace("px", "")) <= result["wrapWidth"]


def test_large_radial_graph_starts_fitted_without_scrollbars(tmp_path):
    root = tmp_path / "project"
    for i in range(18):
        d = root / ("dir-%02d" % i)
        d.mkdir(parents=True)
        for j in range(3):
            (d / ("doc-%02d.md" % j)).write_text("# Doc\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "index.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var graph = document.querySelector('.nm-dir-graph');
    var wrap = graph ? graph.parentElement : null;
    var label = document.getElementById('nm-dir-graph-scale-label');
    var r = graph ? graph.getBoundingClientRect() : null;
    document.title = JSON.stringify({
      scale: label ? label.textContent : null,
      w: r ? Math.round(r.width) : null,
      h: r ? Math.round(r.height) : null,
      cw: wrap ? wrap.clientWidth : null,
      ch: wrap ? wrap.clientHeight : null,
      sw: wrap ? wrap.scrollWidth : null,
      sh: wrap ? wrap.scrollHeight : null
    });
  }, 1200);
});
</script>""",
    )
    assert result["scale"] == "100%"
    assert result["w"] <= result["cw"] + 1, result
    assert result["h"] <= result["ch"] + 1, result
    assert result["sw"] <= result["cw"] + 1, result
    assert result["sh"] <= result["ch"] + 1, result


def test_external_build_does_not_reload_page_with_unsaved_edits(tmp_path):
    ui = _make_project(tmp_path, "# Dirty\n\nbody\n")
    page = ui / "a.html"
    page.write_text(
        page.read_text(encoding="utf-8").replace(
            "</body>",
            """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    if (sessionStorage.getItem('nmReloadProbe') === '1') {
      document.title = 'RELOADED';
      return;
    }
    sessionStorage.setItem('nmReloadProbe', '1');
    var es = window.NM_EVENT_SOURCE;
    if (!es) { document.title = 'NO_EVENT_SOURCE'; return; }
    window.__nmDirty = true;
    es.dispatchEvent(new MessageEvent('build_complete', {
      data: JSON.stringify({project: 0})
    }));
    setTimeout(function () {
      document.title = 'STILL_OPEN';
    }, 500);
  }, 800);
});
</script></body>""",
        ),
        encoding="utf-8",
    )

    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(page.parent), **kwargs)

        def translate_path(self, path):
            if path.startswith("/p/0/"):
                path = path[len("/p/0"):]
            return super().translate_path(path)

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/p/0/{page.name}"
        completed = subprocess.run(
            [
                CHROMIUM,
                "--headless=new",
                "--no-sandbox",
                "--disable-gpu",
                "--window-size=1400,1000",
                f"--user-data-dir={page.parent / '.browser-profile'}",
                "--virtual-time-budget=5000",
                "--dump-dom",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    match = re.search(r"<title>(.*?)</title>", completed.stdout, re.S)
    assert match, completed.stderr[-2000:]
    assert html.unescape(match.group(1)) == "STILL_OPEN"


def test_source_toolbar_stays_outside_editor_scroll(tmp_path):
    lines = ["# Toolbar", ""] + ["line %d" % i for i in range(300)]
    ui = _make_project(tmp_path, "\n".join(lines) + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var toolbar = document.querySelector('.nm-source-toolbar');
      var scroller = cm.getScrollerElement();
      var before = Math.round(toolbar.getBoundingClientRect().top);
      cm.refresh();
      scroller.scrollTop = scroller.scrollHeight;
      setTimeout(function () {
        document.title = JSON.stringify({
          before: before,
          after: Math.round(toolbar.getBoundingClientRect().top),
          scroll: scroller.scrollTop
        });
      }, 250);
    }, 1000);
  }, 800);
});
</script>""",
    )
    assert result["scroll"] > 0, result
    assert result["before"] == result["after"]

def test_render_tab_is_visible_after_source_layout_change(tmp_path):
    ui = _make_project(tmp_path, "# Render\n\nvisible body\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var source = document.getElementById('nm-panel-source');
    var render = document.getElementById('nm-panel-render');
    var out = {
      initialRender: getComputedStyle(render).display,
      initialSource: getComputedStyle(source).display
    };
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      out.sourceActive = getComputedStyle(source).display;
      out.renderHidden = getComputedStyle(render).display;
      document.querySelector('.nm-tab[data-tab="render"]').click();
      setTimeout(function () {
        out.renderActive = getComputedStyle(render).display;
        out.sourceHidden = getComputedStyle(source).display;
        document.title = JSON.stringify(out);
      }, 250);
    }, 250);
  }, 800);
});
</script>""",
    )
    assert result["initialRender"] != "none"
    assert result["initialSource"] == "none"
    assert result["sourceActive"] != "none"
    assert result["renderHidden"] == "none"
    assert result["renderActive"] != "none"
    assert result["sourceHidden"] == "none"


def test_render_vim_scroll_keys_when_source_vim_enabled(tmp_path):
    body = "\n\n".join("paragraph %d" % i for i in range(250))
    ui = _make_project(tmp_path, "# Render Vim\n\n" + body + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var checkbox = document.getElementById('nm-source-vim');
    checkbox.click();
    document.querySelector('.nm-tab[data-tab="render"]').click();
    setTimeout(function () {
      var panel = document.getElementById('nm-panel-render');
      function press(key, opts) {
        var ev = new KeyboardEvent('keydown', Object.assign({key: key, bubbles: true, cancelable: true}, opts || {}));
        document.dispatchEvent(ev);
      }
      panel.scrollTop = 0;
      press('j');
      var afterJ = panel.scrollTop;
      press('G');
      var afterG = panel.scrollTop;
      press('g');
      press('g');
      var afterGG = panel.scrollTop;
      press('/');
      var search = document.querySelector('.nm-vim-search');
      document.title = JSON.stringify({
        afterJ: afterJ,
        afterG: afterG,
        afterGG: afterGG,
        searchVisible: !!(search && !search.hidden)
      });
    }, 400);
  }, 900);
});
</script>""",
    )
    assert result["afterJ"] > 0, result
    assert result["afterG"] > result["afterJ"], result
    assert result["afterGG"] == 0, result
    assert result["searchVisible"] is True


def test_render_vim_search_n_and_shift_n(tmp_path):
    body = (
        "alpha first paragraph\n\n"
        + "\n\n".join("filler %d" % i for i in range(80))
        + "\n\nalpha second paragraph\n\n"
        + "\n\n".join("later %d" % i for i in range(80))
        + "\n\nalpha third paragraph\n"
    )
    ui = _make_project(tmp_path, "# Search\n\n" + body)
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="render"]').click();
    setTimeout(function () {
      var panel = document.getElementById('nm-panel-render');
      panel.scrollTop = 0;
      function topOfSelection() {
        var sel = window.getSelection();
        if (!sel || !sel.rangeCount) return null;
        var node = sel.anchorNode;
        if (!node) return null;
        var el = node.nodeType === 1 ? node : node.parentElement;
        return el ? Math.round(el.getBoundingClientRect().top) : null;
      }
      function press(key, mods) {
        mods = mods || {};
        var code = (/^[1-9]$/.test(key) ? 'Digit' + key : 'Key' + key.toUpperCase());
        document.dispatchEvent(new KeyboardEvent('keydown', {
          key: key, code: code, bubbles: true, cancelable: true,
          ctrlKey: !!mods.ctrlKey, altKey: !!mods.altKey
        }));
      }
      var first = window.nmRenderVim.runSearch('alpha', 1, false);
      var top1 = topOfSelection();
      press('n');
      var top2 = topOfSelection();
      press('N');
      var top3 = topOfSelection();
      press('?');
      var box = document.querySelector('.nm-vim-search');
      document.title = JSON.stringify({
        first: first,
        top1: top1,
        top2: top2,
        top3: top3,
        reverseBox: !!(box && !box.hidden)
      });
    }, 400);
  }, 900);
});
</script>""",
    )
    assert result["first"] is True, result
    assert result["top1"] is not None
    assert result["top2"] > result["top1"], result
    assert result["top3"] <= result["top2"], result
    assert result["reverseBox"] is True


def test_sidebar_view_hotkeys_and_labels(tmp_path):
    ui = _make_project(tmp_path, "# Sidebar\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var toc = document.getElementById('nm-sidebar-view-toc');
    var results = document.getElementById('nm-sidebar-view-results');
    document.dispatchEvent(new KeyboardEvent('keydown', {
      code: 'KeyF', key: 'f', ctrlKey: true, altKey: true, bubbles: true
    }));
    var resultsActive = results.classList.contains('active');
    var resultsStored = sessionStorage.getItem('nm-sidebar-view');
    document.dispatchEvent(new KeyboardEvent('keydown', {
      code: 'KeyD', key: 'd', ctrlKey: true, altKey: true, bubbles: true
    }));
    setTimeout(function () {
      document.title = JSON.stringify({
        resultsActive: resultsActive,
        tocActive: toc.classList.contains('active'),
        tocLabel: toc.textContent,
        resultsLabel: results.textContent,
        searchHelp: (document.getElementById('nm-search-help') || {}).textContent || '',
        categoryButton: (document.getElementById('nm-search-cat-btn') || {}).textContent || '',
        shortcutLinkMissing: !document.getElementById('nm-shortcuts-help-link'),
        resultsStored: resultsStored,
        tocStored: sessionStorage.getItem('nm-sidebar-view')
      });
    }, 150);
  }, 800);
});
</script>""",
    )
    assert result["resultsActive"] is True
    assert result["tocActive"] is True
    assert result["resultsStored"] == "results"
    assert result["tocStored"] == "toc"
    assert result["tocLabel"].strip() == "目录"
    assert result["resultsLabel"].strip() == "搜索结果"
    assert "Ctrl/⌘+Alt+D" not in result["searchHelp"]
    assert result["categoryButton"].strip() == "类别"
    assert result["shortcutLinkMissing"] is True


def test_render_vim_search_enter_closes_box_and_n_works(tmp_path):
    ui = _make_project(
        tmp_path,
        "# Search\n\nalpha first\n\n" + "\n\n".join("filler %d" % i for i in range(30))
        + "\n\nalpha second\n",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="render"]').click();
    setTimeout(function () {
      document.dispatchEvent(new KeyboardEvent('keydown', {
        key: '/', bubbles: true, cancelable: true
      }));
      var box = document.querySelector('.nm-vim-search');
      var input = box.querySelector('.nm-vim-search-input');
      input.value = 'alpha';
      input.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', bubbles: true, cancelable: true
      }));
      var closed = box.hidden;
      var sel = window.getSelection();
      var firstTop = sel && sel.rangeCount
        ? Math.round(sel.anchorNode.parentElement.getBoundingClientRect().top) : null;
      document.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'n', bubbles: true, cancelable: true
      }));
      sel = window.getSelection();
      var secondTop = sel && sel.rangeCount
        ? Math.round(sel.anchorNode.parentElement.getBoundingClientRect().top) : null;
      document.title = JSON.stringify({
        closed: closed,
        firstTop: firstTop,
        secondTop: secondTop
      });
    }, 400);
  }, 900);
});
</script>""",
    )
    assert result["closed"] is True, result
    assert result["secondTop"] > result["firstTop"], result


def test_render_vim_single_key_navigation(tmp_path):
    ui = _make_project(tmp_path, "# Single Keys\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="render"]').click();
    setTimeout(function () {
      function press(key, mods) {
        mods = mods || {};
        var code = (/^[1-9]$/.test(key) ? 'Digit' + key : 'Key' + key.toUpperCase());
        document.dispatchEvent(new KeyboardEvent('keydown', {
          key: key, code: code, bubbles: true, cancelable: true,
          ctrlKey: !!mods.ctrlKey, altKey: !!mods.altKey
        }));
      }
      function activeTab() {
        var t = document.querySelector('.nm-tab.active');
        return t ? t.getAttribute('data-tab') : null;
      }
      var out = {};
      press('2'); out.bareTwo = activeTab();
      press('3'); out.bareThree = activeTab();
      press('2', {ctrlKey: true, altKey: true}); out.two = activeTab();
      press('1', {ctrlKey: true, altKey: true}); out.one = activeTab();
      press('3', {ctrlKey: true, altKey: true}); out.three = activeTab();
      document.querySelector('.nm-tab[data-tab="render"]').click();
      press('c'); out.c = activeTab();
      document.querySelector('.nm-tab[data-tab="render"]').click();
      press('d'); out.d = document.getElementById('nm-sidebar-view-toc').classList.contains('active');
      press('f'); out.f = document.getElementById('nm-sidebar-view-results').classList.contains('active');
      press('s'); out.s = document.body.classList.contains('nm-split');
      document.title = JSON.stringify(out);
    }, 350);
  }, 900);
});
</script>""",
    )
    assert result["bareTwo"] == "render", result
    assert result["bareThree"] == "render", result
    assert result["two"] == "source", result
    assert result["one"] == "render", result
    assert result["three"] == "warnings", result
    assert result["c"] == "source", result
    assert result["d"] is True
    assert result["f"] is True
    assert result["s"] is True


def test_render_reading_keys_work_without_source_vim(tmp_path):
    body = "\n\n".join("paragraph %d" % i for i in range(150))
    ui = _make_project(tmp_path, "# Always\n\n" + body + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var panel = document.getElementById('nm-panel-render');
    panel.scrollTop = 0;
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'j', bubbles: true, cancelable: true
    }));
    var afterJ = panel.scrollTop;
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: '/', bubbles: true, cancelable: true
    }));
    var box = document.querySelector('.nm-vim-search');
    document.title = JSON.stringify({
      afterJ: afterJ,
      search: !!(box && !box.hidden)
    });
  }, 800);
});
</script>""",
    )
    assert result["afterJ"] > 0, result
    assert result["search"] is True


def test_split_scroll_sync_uses_codemirror_scroller(tmp_path):
    body = "\n\n".join("## Section %d\n\nbody %d" % (i, i) for i in range(80))
    ui = _make_project(tmp_path, "# Split\n\n" + body + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-split-btn').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var scroller = cm.getScrollerElement();
      var render = document.getElementById('nm-panel-render');
      cm.refresh();
      scroller.scrollTop = scroller.scrollHeight;
      scroller.dispatchEvent(new Event('scroll'));
      setTimeout(function () {
        document.title = JSON.stringify({
          sourceScroll: scroller.scrollTop,
          renderScroll: render.scrollTop,
          sh: scroller.scrollHeight,
          ch: scroller.clientHeight,
          cmLines: window.__nmCM.lineCount(),
          split: document.body.classList.contains('nm-split')
        });
      }, 350);
    }, 700);
  }, 800);
});
</script>""",
    )
    assert result["sourceScroll"] > 0, result
    assert result["renderScroll"] > 0, result


def test_split_scroll_sync_stops_before_related_panel(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    body = "\n\n".join("## Section %d\n\nbody %d" % (i, i) for i in range(80))
    (root / "a.md").write_text(
        "# Split\n\n" + body + "\n\n[Other](b.md)\n", encoding="utf-8")
    (root / "b.md").write_text("# B\n\n[Back](a.md)\n", encoding="utf-8")
    full_build(root)
    page = root / ".NoteManager" / "html" / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-split-btn').click();
    setTimeout(function () {
      function finish() {
        var cm = window.__nmCM;
        var scroller = cm.getScrollerElement();
        var render = document.getElementById('nm-panel-render');
        cm.refresh();
        scroller.scrollTop = scroller.scrollHeight;
        scroller.dispatchEvent(new Event('scroll'));
        setTimeout(function () {
          var rel = document.getElementById('nm-related');
          var rp = render.getBoundingClientRect();
          var relTop = rel.getBoundingClientRect().top - rp.top + render.scrollTop;
          var gap = parseFloat(getComputedStyle(rel).marginTop) || 0;
          var contentMax = Math.max(0, Math.round(relTop - gap - render.clientHeight));
          document.title = JSON.stringify({
            panel: !!rel.querySelector('.nm-related-panel'),
            sourceScroll: scroller.scrollTop,
            renderScroll: render.scrollTop,
            contentMax: contentMax,
            fullMax: render.scrollHeight - render.clientHeight,
            relatedTop: rel.getBoundingClientRect().top,
            renderBottom: rp.bottom
          });
        }, 600);
      }
      var waited = 0;
      (function waitPanel() {
        var rel = document.getElementById('nm-related');
        if (rel && rel.querySelector('.nm-related-panel')) { finish(); return; }
        if (waited++ > 40) { finish(); return; }
        setTimeout(waitPanel, 100);
      })();
    }, 1300);
  }, 800);
});
</script>""",
        budget_ms=12000,
    )
    assert result["panel"] is True, result
    assert result["sourceScroll"] > 0, result
    assert result["fullMax"] > result["contentMax"] + 40, result
    assert abs(result["renderScroll"] - result["contentMax"]) <= 2, result
    assert result["relatedTop"] >= result["renderBottom"] - 1, result


def test_vim_tw_and_gq_wrap_chinese_by_character(tmp_path):
    source = "# GQ\n\n" + "中" * 45 + "。\n"
    ui = _make_project(tmp_path, source)
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    CodeMirror.Vim.handleEx(cm, 'set tw=20');
    CodeMirror.Vim.handleEx(cm, 'set tw?');
    var twStatus = document.getElementById('nm-source-status').textContent;
    cm.setCursor({line: 2, ch: 0});
    CodeMirror.Vim.handleKey(cm, 'v', 'user');
    CodeMirror.Vim.handleKey(cm, '$', 'user');
    CodeMirror.Vim.handleKey(cm, 'g', 'user');
    CodeMirror.Vim.handleKey(cm, 'q', 'user');
    var lines = cm.getValue().split('\\n');
    var paragraph = lines.slice(2).filter(function (line) { return line.trim(); });
    document.title = JSON.stringify({
      tw: JSON.parse(localStorage.getItem('nm-vim-settings') || '{}').tw,
      twStatus: twStatus,
      lines: paragraph,
      maxLen: Math.max.apply(null, paragraph.map(function (line) { return line.length; }))
    });
  }, 900);
});
</script>""",
    )
    assert result["tw"] == 20, result
    assert "tw=20" in result["twStatus"], result
    assert result["maxLen"] <= 10, result
    assert len(result["lines"]) >= 2, result


def test_switching_tabs_preserves_render_source_position(tmp_path):
    body = "\n\n".join(
        "## Section %d\n\n%s" % (i, "正文" * 80) for i in range(40)
    )
    ui = _make_project(tmp_path, "# Tabs\n\n" + body + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var render = document.getElementById('nm-panel-render');
    var headings = render.querySelectorAll('h2');
    var target = headings[Math.floor(headings.length / 2)];
    render.scrollTop = target.getBoundingClientRect().top -
      render.getBoundingClientRect().top + render.scrollTop - 10;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var sourceScroll = window.__nmCM.getScrollerElement().scrollTop;
      document.querySelector('.nm-tab[data-tab="render"]').click();
      setTimeout(function () {
        document.title = JSON.stringify({
          sourceScroll: sourceScroll,
          renderScroll: render.scrollTop
        });
      }, 200);
    }, 500);
  }, 800);
});
</script>""",
    )
    assert result["sourceScroll"] > 0, result
    assert result["renderScroll"] > 0, result


def test_rst_ctrl_j_ruler_and_vim_abbreviation(tmp_path):
    ui = _make_project(
        tmp_path,
        "Title\n=\n\n\nbody\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        cm.setCursor({line: 1, ch: 1});
        CodeMirror.Vim.handleKey(cm, 'i', 'user');
        var input = cm.getInputField();
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'j', code: 'KeyJ', ctrlKey: true, bubbles: true, cancelable: true
        }));
        out.underline = cm.getLine(1);
        var rulerEl = document.getElementById('nm-source-position');
        out.ruler = rulerEl ? rulerEl.textContent : '';
        out.rulerVisible = !!(rulerEl && rulerEl.textContent);
        out.vimEnabled = window.__nmVimEnabled;
        out.sourceDisplay = getComputedStyle(document.getElementById('nm-panel-source')).display;
        out.sourceActive = document.getElementById('nm-panel-source').classList.contains('active');
        CodeMirror.Vim.handleEx(cm, 'ab teh the');
        cm.setCursor({line: 3, ch: 0});
        cm.replaceRange('teh ', {line: 3, ch: 0}, {line: 3, ch: 0}, '+input');
        out.abbrev = cm.getLine(3);
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["underline"] == "=====", result
    assert "行" in result["ruler"] and "列" in result["ruler"], result
    assert result["rulerVisible"] is True, result
    assert result["abbrev"].startswith("the "), result


def test_vim_abbreviation_multiline_and_clear_all(tmp_path):
    ui = _make_project(tmp_path, "# Ab\n\n\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        CodeMirror.Vim.handleEx(cm, 'ab ml FIRST<CR>SECOND');
        cm.setCursor({line: 2, ch: 0});
        CodeMirror.Vim.handleKey(cm, 'i', 'user');
        cm.replaceRange('ml ', {line: 2, ch: 0}, {line: 2, ch: 0}, '+input');
        out.afterDefine = cm.getValue().split(String.fromCharCode(10)).slice(2, 5);
        out.lines = cm.lineCount();
        CodeMirror.Vim.handleEx(cm, 'una');
        cm.setCursor({line: 1, ch: 0});
        cm.replaceRange('ml ', {line: 1, ch: 0}, {line: 1, ch: 0}, '+input');
        out.afterClear = cm.getLine(1);
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["afterDefine"][0] == "FIRST", result
    assert result["afterDefine"][1] == "SECOND ", result
    assert result.get("afterClear") == "ml ", result


def test_vim_join_lines_does_not_add_space_between_cjk(tmp_path):
    ui = _make_project(tmp_path, "中文\n中文\nabc\ndef\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 0, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'J', 'user');
      var chinese = cm.getLine(0);
      cm.setCursor({line: 1, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'J', 'user');
      var ascii = cm.getLine(1);
      document.title = JSON.stringify({chinese: chinese, ascii: ascii});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["chinese"] == "中文中文", result
    assert result["ascii"] == "abc def", result


def test_vim_statusbar_hides_on_render_tab(tmp_path):
    ui = _make_project(tmp_path, "# Ruler\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var ruler = document.getElementById('nm-source-position');
      var visibleOnSource = !!(ruler && ruler.textContent);
      document.querySelector('.nm-tab[data-tab="render"]').click();
      setTimeout(function () {
        var sourcePanel = document.getElementById('nm-panel-source');
        document.title = JSON.stringify({
          visibleOnSource: visibleOnSource,
          hiddenOnRender: getComputedStyle(sourcePanel).display === 'none'
        });
      }, 250);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["visibleOnSource"] is True, result
    assert result["hiddenOnRender"] is True, result


def test_normal_mode_reuses_ruler_rst_ctrl_j_and_format(tmp_path):
    ui = _make_project(
        tmp_path,
        "Title\n=\n\n" + "中" * 100 + "\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      out.rulerVisible = !!document.getElementById('nm-source-position').textContent;
      out.position = document.getElementById('nm-source-position').textContent;
      cm.setCursor({line: 1, ch: 1});
      cm.getInputField().dispatchEvent(new KeyboardEvent('keydown', {
        key: 'j', code: 'KeyJ', ctrlKey: true, bubbles: true, cancelable: true
      }));
      out.underline = cm.getLine(1);
      cm.setSelection({line: 3, ch: 0}, {line: 3, ch: cm.getLine(3).length});
      document.getElementById('nm-source-format').click();
      out.formattedLines = cm.lineCount();
      out.hasSettings = !!document.getElementById('nm-source-settings');
      out.count = (document.getElementById('nm-source-count') || {}).textContent || '';
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["rulerVisible"] is True, result
    assert result["underline"] == "=====", result
    assert result["formattedLines"] > 4, result
    assert result["hasSettings"] is True, result
    assert re.fullmatch(r"\d+ 字", result["count"]), result
    assert "行" in result["position"] and "列" in result["position"], result


def test_normal_mode_settings_and_abbreviation(tmp_path):
    ui = _make_project(tmp_path, "# Settings\n\n\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      document.dispatchEvent(new KeyboardEvent('keydown', {
        code: 'Comma', key: ',', ctrlKey: true, altKey: true, bubbles: true
      }));
      var hotkeyOpened = !!document.querySelector('.nm-vim-settings-dialog');
      var hotkeyOverlay = document.querySelector('.nm-vim-settings-dialog');
      if (hotkeyOverlay) hotkeyOverlay.querySelector('.nm-note-cancel').click();
      document.getElementById('nm-source-settings').click();
      var overlay = document.querySelector('.nm-vim-settings-dialog');
      var out = {hotkeyOpened: hotkeyOpened};
      try {
        overlay.querySelector('#nm-vim-tw').value = '12';
        overlay.querySelector('#nm-vim-abbr-input').value = 'zz 第一行<CR>第二行';
        overlay.querySelector('#nm-vim-settings-save').click();
        out.saved = JSON.parse(localStorage.getItem('nm-vim-settings') || '{}').tw;
        cm.setCursor({line: 2, ch: 0});
        cm.replaceRange('zz ', {line: 2, ch: 0}, {line: 2, ch: 0}, '+input');
        out.lines = cm.getValue().split(String.fromCharCode(10)).slice(2, 5);
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["hotkeyOpened"] is True, result
    assert result["saved"] == 12, result
    assert result["lines"][0] == "第一行", result
    assert result["lines"][1] == "第二行 ", result


def test_render_page_up_down_scrolls_panel(tmp_path):
    ui = _make_project(tmp_path, "# Page\n\n" + "\n\n".join("段落" * 80 for _ in range(30)))
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var panel = document.getElementById('nm-panel-render');
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'PageDown', code: 'PageDown', bubbles: true, cancelable: true
    }));
    var down = panel.scrollTop;
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'PageUp', code: 'PageUp', bubbles: true, cancelable: true
    }));
    document.title = JSON.stringify({down: down, up: panel.scrollTop});
  }, 900);
});
</script>""",
    )
    assert result["down"] > 0, result
    assert result["up"] < result["down"], result


def test_diagnostics_panel_supports_reading_tab_keys(tmp_path):
    ui = _make_project(tmp_path, "# Tabs\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: '1', code: 'Digit1', ctrlKey: true, altKey: true, bubbles: true, cancelable: true
    }));
    out.one = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: '2', code: 'Digit2', ctrlKey: true, altKey: true, bubbles: true, cancelable: true
    }));
    out.two = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
    document.title = JSON.stringify(out);
  }, 900);
});
</script>""",
    )
    assert result["one"] == "render", result
    assert result["two"] == "source", result


def test_vim_fold_markers_and_zf(tmp_path):
    ui = _make_project(
        tmp_path,
        "# Fold\n\nline\n{{{1\nhidden\n}}}\nafter\n",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      function foldCount() {
        return cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      }
      var out = {};
      cm.setCursor({line: 3, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'c', 'user');
      out.markerFold = foldCount();
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'R', 'user');
      out.afterOpenAll = foldCount();
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'M', 'user');
      out.afterCloseAll = foldCount();
      cm.setCursor({line: 2, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'f', 'user');
      CodeMirror.Vim.handleKey(cm, 'G', 'user');
      out.manualFold = foldCount();
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["markerFold"] == 1, result
    assert result["afterOpenAll"] == 0, result
    assert result["afterCloseAll"] >= 1, result
    assert result["manualFold"] >= 1, result




def test_vim_fold_persists_after_short_delay(tmp_path):
    ui = _make_project(tmp_path, "# Fold\n\nline\nmiddle\nend\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 2, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'f', 'user');
      CodeMirror.Vim.handleKey(cm, 'G', 'user');
      setTimeout(function () {
        var marks = cm.getAllMarks().filter(function (m) { return m.__nmFold; });
        document.title = JSON.stringify({
          marks: marks.length,
          widget: !!document.querySelector('.nm-fold-marker')
        });
      }, 400);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["marks"] >= 1, result
    assert result["widget"] is True, result


def test_vim_visual_zf_folds_selection(tmp_path):
    ui = _make_project(tmp_path, "# Fold\n\nline\nmiddle\nend\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 2, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'V', 'user');
      CodeMirror.Vim.handleKey(cm, 'j', 'user');
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'f', 'user');
      document.title = JSON.stringify({
        marks: cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["marks"] >= 1, result


def test_editor_colorscheme_setting_and_command(tmp_path):
    ui = _make_project(tmp_path, "# Theme\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        out.initial = cm.getWrapperElement().className.indexOf('cm-s-afternoon') >= 0;
        document.getElementById('nm-source-settings').click();
        var overlay = document.querySelector('.nm-vim-settings-dialog');
        overlay.querySelector('#nm-vim-colorscheme').value = 'morning';
        overlay.querySelector('#nm-vim-settings-save').click();
        out.morning = cm.getWrapperElement().className.indexOf('cm-s-morning') >= 0;
        out.saved = JSON.parse(localStorage.getItem('nm-vim-settings') || '{}').colorscheme;
        CodeMirror.Vim.handleEx(cm, 'colorscheme evening');
        out.evening = cm.getWrapperElement().className.indexOf('cm-s-evening') >= 0;
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["initial"] is True, result
    assert result["morning"] is True, result
    assert result["saved"] == "morning", result
    assert result.get("evening") is True, result


def test_vim_ex_command_completion(tmp_path):
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.focus();
      CodeMirror.Vim.handleKey(cm, ':', 'user');
      var input = document.querySelector('.CodeMirror-dialog input');
      input.value = 'col';
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
        bubbles: true, cancelable: true
      }));
      var out = {
        completed: input.value,
        popup: !!document.querySelector('.nm-vim-completion')
      };
      input.value = 'se';
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
        bubbles: true, cancelable: true
      }));
      out.common = input.value;
      out.choices = document.querySelectorAll('.nm-vim-completion-item').length;
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["completed"] == "colorscheme ", result
    assert result["common"] == "set", result
    assert result["choices"] >= 3, result


def test_source_editor_highlights_rst_and_markdown_roles(tmp_path):
    ui = _make_project(
        tmp_path,
        ":dtag:`Linux`\n\nTitle\n=====\n\n.. _label:\n\n:index:`term` and :ref:`label`\n\n* item\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var classes = {};
      ['cm-nm-title', 'cm-nm-role', 'cm-nm-index', 'cm-nm-dtag', 'cm-nm-label', 'cm-nm-list'].forEach(function (name) {
        classes[name] = cm.getWrapperElement().querySelectorAll('.' + name).length;
      });
      document.title = JSON.stringify(classes);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["cm-nm-title"] >= 1, result
    assert result["cm-nm-role"] >= 1, result
    assert result["cm-nm-index"] >= 1, result
    assert result["cm-nm-dtag"] >= 1, result
    assert result["cm-nm-label"] >= 1, result
    assert result["cm-nm-list"] >= 1, result


def test_markdown_editor_highlights_roles_and_lists(tmp_path):
    ui = _make_project(
        tmp_path,
        "# Title\n\n:dtag:`Linux` and :ref:`x`\n\n#tag\n\n- item\n",
        ext=".md",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var classes = {};
      ['cm-header', 'cm-nm-dtag', 'cm-nm-list', 'cm-nm-role'].forEach(function (name) {
        classes[name] = cm.getWrapperElement().querySelectorAll('.' + name).length;
      });
      document.title = JSON.stringify(classes);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["cm-header"] >= 1, result
    assert result["cm-nm-dtag"] >= 1, result
    assert result["cm-nm-list"] >= 1, result
    assert result["cm-nm-role"] >= 1, result


def test_rst_editor_highlights_literal_block(tmp_path):
    ui = _make_project(
        tmp_path,
        "说明：::\n\n  <AI的答复>\n  第二行\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var nodes = cm.getWrapperElement().querySelectorAll('.cm-nm-literal');
      document.title = JSON.stringify({literals: nodes.length});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["literals"] >= 1, result


def test_vim_section_fold_uses_rst_and_markdown_headings(tmp_path):
    ui = _make_project(
        tmp_path,
        "Top\n===\n\nSection\n-------\n\nbody\n\nOther\n=====\n\nbody2\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 3, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'c', 'user');
      var sectionFold = cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'R', 'user');
      cm.setCursor({line: 6, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'c', 'user');
      var bodyFold = cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'M', 'user');
      var allFolds = cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      document.title = JSON.stringify({section: sectionFold, body: bodyFold, all: allFolds});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["section"] >= 1, result
    assert result["body"] == 0, result
    assert result["all"] >= result["section"], result


def test_editor_hides_trailing_phantom_line(tmp_path):
    ui = _make_project(tmp_path, "# Tail\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      document.title = JSON.stringify({
        lines: cm.lineCount(),
        last: cm.getLine(cm.lastLine())
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["lines"] == 3, result
    assert result["last"] == "body", result


def test_source_line_blocks_use_full_line_background(tmp_path):
    ui = _make_project(
        tmp_path,
        "说明：::\n\n  <AI的答复>\n\n| 引用行\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      var wrap = cm.getWrapperElement();
      document.title = JSON.stringify({
        literal: wrap.querySelectorAll('.nm-source-literal-line').length,
        quote: wrap.querySelectorAll('.nm-source-quote-line').length
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["literal"] >= 1, result
    assert result["quote"] >= 1, result


def test_source_editor_scroll_end_has_content(tmp_path):
    parts = ["Top\n===\n"]
    for i in range(90):
        parts.append(
            "Section %d\n---------\n\n  | quote line %d\n\n"
            "    literal code %d\n\n    second literal %d\n" % (i, i, i, i)
        )
    ui = _make_project(tmp_path, "\n".join(parts).rstrip("\n") + "\n", ext=".rst")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var cm = window.__nmCM;
      document.getElementById('nm-source-vim').click();
      cm.focus();
      try {
        CodeMirror.Vim.handleKey(cm, 'g', 'user');
        CodeMirror.Vim.handleKey(cm, 'g', 'user');
        for (var i = 0; i < 1200; i++) CodeMirror.Vim.handleKey(cm, 'j', 'user');
        document.title = JSON.stringify({
          cursor: cm.getCursor().line,
          last: cm.lastLine(),
          lastText: cm.getLine(cm.lastLine())
        });
      } catch (e) { document.title = JSON.stringify({error: String(e)}); }
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["cursor"] == result["last"], result
    assert result["lastText"].strip(), result


def test_vim_section_fold_does_not_auto_unfold_on_cursor_entry(tmp_path):
    ui = _make_project(
        tmp_path,
        "Top\n===\n\nSection\n-------\n\nbody\n\nOther\n=====\n\nbody2\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 3, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'z', 'user');
      CodeMirror.Vim.handleKey(cm, 'c', 'user');
      var before = cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      cm.setCursor({line: 6, ch: 0});
      var after = cm.getAllMarks().filter(function (m) { return m.__nmFold; }).length;
      document.title = JSON.stringify({before: before, after: after});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["before"] == 1, result
    assert result["after"] == 1, result


def test_gq_formats_list_quote_and_markdown_table(tmp_path):
    source = (
        "# GQ\n\n"
        "- " + "中文" * 60 + "\n\n"
        "> " + "引用文字" * 50 + "\n\n"
        "| A | 内容 |\n"
        "|---|---|\n"
        "| 1 | " + "中文" * 20 + " |\n"
    )
    ui = _make_project(tmp_path, source, ext=".md")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      var nl = String.fromCharCode(10);
      try {
        function gqLines(start, end) {
          cm.setCursor({line: start, ch: 0});
          CodeMirror.Vim.handleKey(cm, 'V', 'user');
          for (var i = start; i < end; i++) CodeMirror.Vim.handleKey(cm, 'j', 'user');
          CodeMirror.Vim.handleKey(cm, 'g', 'user');
          CodeMirror.Vim.handleKey(cm, 'q', 'user');
        }
        gqLines(6, 8);
        out.table = [cm.getLine(6), cm.getLine(7), cm.getLine(8)];
        gqLines(6, 8);
        out.table2 = [cm.getLine(6), cm.getLine(7), cm.getLine(8)];
        gqLines(4, 4);
        out.quote = cm.getLine(4) + nl + cm.getLine(5);
        gqLines(2, 2);
        out.list = cm.getLine(2) + nl + cm.getLine(3);
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["list"].startswith("- "), result
    assert result["quote"].startswith("> "), result
    assert result["table"][0].startswith("|") and result["table"][1].startswith("|"), result
    assert result["table"] == result["table2"], result


def test_gq_ambiguous_selection_dialog_and_preview(tmp_path):
    ui = _make_project(tmp_path, "正文\n\n普通段落\n", ext=".rst")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setSelection({line: 2, ch: 0}, {line: 2, ch: cm.getLine(2).length});
      cm.getInputField().dispatchEvent(new KeyboardEvent('keydown', {
        key: 'G', code: 'KeyG', ctrlKey: true, altKey: true, shiftKey: true,
        bubbles: true, cancelable: true
      }));
      var dialog = document.querySelector('.nm-gq-dialog');
      if (!dialog) {
        document.title = JSON.stringify({dialog: false});
        return;
      }
      document.dispatchEvent(new KeyboardEvent('keydown', {
        key: '1', code: 'Digit1', keyCode: 49, which: 49,
        bubbles: true, cancelable: true
      }));
      var preview = dialog.querySelector('.nm-gq-result').textContent;
      document.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
        bubbles: true, cancelable: true
      }));
      document.title = JSON.stringify({
        dialog: true,
        preview: preview,
        closed: !document.querySelector('.nm-gq-dialog')
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["dialog"] is True, result
    assert result["preview"].strip(), result
    assert result["closed"] is True, result


def test_gq_force_choice_hotkey_opens_dialog(tmp_path):
    ui = _make_project(tmp_path, "正文\n\n普通段落\n", ext=".rst")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setSelection({line: 2, ch: 0}, {line: 2, ch: cm.getLine(2).length});
      cm.getInputField().dispatchEvent(new KeyboardEvent('keydown', {
        key: 'G', code: 'KeyG', ctrlKey: true, altKey: true, shiftKey: true,
        bubbles: true, cancelable: true
      }));
      document.title = JSON.stringify({dialog: !!document.querySelector('.nm-gq-dialog')});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["dialog"] is True, result


def test_gq_formats_rst_line_block(tmp_path):
    ui = _make_project(
        tmp_path,
        "Title\n=====\n\n" + "| " + "中文" * 80 + "\n\n" + "第二行" * 40 + "\n",
        ext=".rst",
    )
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 3, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'V', 'user');
      CodeMirror.Vim.handleKey(cm, 'j', 'user');
      CodeMirror.Vim.handleKey(cm, 'g', 'user');
      CodeMirror.Vim.handleKey(cm, 'q', 'user');
      var dialog = !!document.querySelector('.nm-gq-dialog');
      document.title = JSON.stringify({dialog: dialog, lines: cm.lineCount(), text: cm.getLine(3)});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["dialog"] is False, result
    assert result["lines"] > 4, result


def test_auto_wrap_textwidth_while_typing(tmp_path):
    ui = _make_project(tmp_path, "\n\n", ext=".md")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      document.getElementById('nm-source-settings').click();
      var dialog = document.querySelector('.nm-vim-settings-dialog');
      dialog.querySelector('#nm-vim-tw').value = '20';
      dialog.querySelector('#nm-vim-settings-save').click();
      cm.setValue('');
      cm.setCursor({line: 0, ch: 0});
      cm.replaceRange('中'.repeat(50), {line: 0, ch: 0}, {line: 0, ch: 0}, '+input');
      var lines = cm.getValue().split(String.fromCharCode(10));
      document.title = JSON.stringify({count: lines.length, lines: lines.slice(0, 3)});
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["count"] > 1, result
    assert max(len(line) for line in result["lines"]) <= 10, result


def test_gq_formats_rst_grid_table(tmp_path):
    source = (
        "Table\n=====\n\n\n"
        "+----+----+\n"
        "| 列 1 | 列 2 |\n"
        "+====+====+\n"
        "| test | test1 |\n"
        "+----+----+\n\n"
    )
    ui = _make_project(tmp_path, source, ext=".rst")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 5, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'V', 'user');
      for (var i = 0; i < 5; i++) CodeMirror.Vim.handleKey(cm, 'j', 'user');
      CodeMirror.Vim.handleKey(cm, 'g', 'user');
      CodeMirror.Vim.handleKey(cm, 'q', 'user');
      document.title = JSON.stringify({
        dialog: !!document.querySelector('.nm-gq-dialog'),
        lines: [cm.getLine(4), cm.getLine(5), cm.getLine(6), cm.getLine(7), cm.getLine(8)]
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["dialog"] is False, result
    assert result["lines"][0].startswith("+"), result
    assert result["lines"][1].startswith("|"), result


def test_gq_formats_nested_list_and_item_paragraphs(tmp_path):
    source = (
        "# Lists\n\n"
        "- outer " + "中文" * 50 + "\n\n"
        "  second paragraph " + "内容" * 30 + "\n\n"
        "  - inner " + "内层" * 40 + "\n"
    )
    ui = _make_project(tmp_path, source, ext=".md")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setCursor({line: 2, ch: 0});
      CodeMirror.Vim.handleKey(cm, 'V', 'user');
      for (var i = 0; i < 6; i++) CodeMirror.Vim.handleKey(cm, 'j', 'user');
      CodeMirror.Vim.handleKey(cm, 'g', 'user');
      CodeMirror.Vim.handleKey(cm, 'q', 'user');
      var all = cm.getValue().split(String.fromCharCode(10));
      document.title = JSON.stringify({
        outer: all.filter(function (line) { return line.indexOf('- outer') === 0; }).length,
        nested: all.filter(function (line) { return line.indexOf('  - inner') === 0; }).length,
        hasSecond: all.some(function (line) { return line.indexOf('  second paragraph') === 0; })
      });
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["outer"] == 1, result
    assert result["nested"] == 1, result
    assert result["hasSecond"] is True, result


def test_sidebar_width_can_be_dragged_and_persisted(tmp_path):
    ui = _make_project(tmp_path, "# Sidebar\n\nbody\n", ext=".md")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var resizer = document.getElementById('nm-sidebar-resizer');
    var before = document.documentElement.style.getPropertyValue('--nm-sidebar-width');
    resizer.dispatchEvent(new PointerEvent('pointerdown', {
      button: 0, pointerId: 1, clientX: 280, bubbles: true, cancelable: true
    }));
    document.dispatchEvent(new PointerEvent('pointermove', {
      pointerId: 1, clientX: 370, bubbles: true, cancelable: true
    }));
    document.dispatchEvent(new PointerEvent('pointerup', {
      pointerId: 1, clientX: 370, bubbles: true, cancelable: true
    }));
    var after = document.documentElement.style.getPropertyValue('--nm-sidebar-width');
    var margin = getComputedStyle(document.querySelector('.nm-main')).marginLeft;
    document.title = JSON.stringify({
      resizer: !!resizer,
      before: before,
      after: after,
      margin: margin,
      stored: localStorage.getItem('nm-sidebar-width')
    });
  }, 900);
});
</script>""",
    )
    assert result["resizer"] is True, result
    assert result["after"] == "370px", result
    assert result["margin"] == "370px", result
    assert result["stored"] == "370", result


def test_temp_view_source_has_readonly_vim_viewer(tmp_path):
    source = tmp_path / "outside.rst"
    source.write_text("Title\n=====\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + ".html")
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      localStorage.setItem('nm-editor-vim', '1');
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        var cm = window.__nmCM;
        out.cm = !!cm;
        out.readOnly = cm ? cm.getOption('readOnly') : null;
        out.keyMap = cm ? cm.getOption('keyMap') : '';
        out.source = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
        var roEl = document.getElementById('nm-source-ro');
        out.ro = roEl ? roEl.textContent : '';
        out.roHidden = roEl ? roEl.hidden : null;
        out.count = (document.getElementById('nm-source-count') || {}).textContent || '';
        out.position = (document.getElementById('nm-source-position') || {}).textContent || '';
        var panel = document.getElementById('nm-panel-source');
        var bar = document.getElementById('nm-source-statusbar');
        out.panelDisplay = getComputedStyle(panel).display;
        out.statusInPanel = !!(bar && panel.contains(bar));
        out.statusHeight = bar ? Math.round(bar.getBoundingClientRect().height) : 0;
        var panelRect = panel.getBoundingClientRect();
        var barRect = bar ? bar.getBoundingClientRect() : null;
        out.statusNearBottom = !!(barRect && Math.abs(panelRect.bottom - barRect.bottom) < 60);
        out.statusAfterEditor = !!(barRect && cm &&
          barRect.top >= cm.getWrapperElement().getBoundingClientRect().bottom - 2);
        document.title = JSON.stringify(out);
      }, 250);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 700);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["cm"] is True, result
    assert result["keyMap"] == "vim", result
    assert result["readOnly"] is False, result
    assert result["source"] == "source", result
    assert result["ro"] == "ro", result
    assert result["roHidden"] is True, result
    assert re.fullmatch(r"\d+ 字", result["count"]), result
    assert "行" in result["position"] and "列" in result["position"], result
    assert result["panelDisplay"] == "flex", result
    assert result["statusInPanel"] is True, result
    assert result["statusHeight"] <= 40, result
    assert result["statusNearBottom"] is True, result
    assert result["statusAfterEditor"] is True, result


def test_temp_view_line_jump_targets_readonly_editor(tmp_path):
    """?src&line 跳转是源码视图核心能力，临时页（只读）同样生效。

    历史问题：临时页用独立的只读查看器实现，从未接入跳转参数，
    链接只能落在渲染页而不是源码行。统一挂载后临时页与工程页同路径。
    """
    source = tmp_path / "jump.rst"
    source.write_text("Title\n=====\n\npara one\n\npara two\n\npara three\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + ".html")
    import urllib.parse
    suffix = "?src=" + urllib.parse.quote(str(source)) + "&line=6"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      out.cm = !!cm;
      out.readOnly = cm ? cm.getOption('readOnly') : null;
      out.cursor = cm ? cm.getCursor().line : -1;
      out.source = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
      out.url = window.location.search;
      document.title = JSON.stringify(out);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
        suffix=suffix,
    )
    assert result.get("error") is None, result
    assert result["cm"] is True, result
    assert result["readOnly"] is False, result
    assert result["source"] == "source", result
    assert result["cursor"] == 5, result  # line=6 -> 0-based 5（para two）
    assert "src=" not in result["url"], result  # 跳转后清理 URL 参数


def test_project_page_line_jump_wins_over_tab_sync(tmp_path):
    """工程页 ?src&line 跳转不应被页签切换的位置同步覆盖回顶部。

    历史问题：applyJump 先 setCursor 再 click(source)，而页签点击处理器
    用渲染页顶部行号重设光标，跳转被覆盖回第 1 行；统一源码视图后修复。
    """
    body = "\n".join("## Section %d\n\nbody" % i for i in range(40))
    ui = _make_project(tmp_path, "# Title\n\n" + body + "\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      out.cm = !!cm;
      out.readOnly = cm ? cm.getOption('readOnly') : null;
      out.cursor = cm ? cm.getCursor().line : -1;
      out.source = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
      out.url = window.location.search;
      document.title = JSON.stringify(out);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
        suffix="?src=a.md&line=12",
    )
    assert result.get("error") is None, result
    assert result["cm"] is True, result
    assert result["readOnly"] is False, result
    assert result["source"] == "source", result
    assert result["cursor"] == 11, result  # line=12 -> 0-based 11
    assert result["url"] == "", result


def test_temp_view_readonly_vim_ex_commands(tmp_path):
    """只读页的 Vim ex 命令不再“命令不存在”：页面级命令由共享核心注册。

    :help/:vimhelp 打开帮助工程；:q 回渲染页签；:split 分屏；
    :sync 未分屏时给出提示。写入类命令仍属于可编辑超集。
    只读页的 Tab 补全用共享命令词表 + 帮助主题（异步取自搜索索引）。
    """
    source = tmp_path / "excmds.rst"
    source.write_text("Title\n=====\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + ".html")
    result = _run_browser(
        page,
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      localStorage.setItem('nm-editor-vim', '1');
      var cm = window.__nmCM;
      document.querySelector('.nm-tab[data-tab="source"]').click();
      var opened = null;
      window.open = function (url, target) { opened = {url: url, target: target}; return null; };
      function openDialog(text) {
        CodeMirror.Vim.handleKey(cm, ':', 'user');
        var input = document.querySelector('.CodeMirror-dialog input');
        input.value = text;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        return input;
      }
      function runEx(text) {
        var input = openDialog(text);
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
      }
      function tabComplete(text) {
        var input = openDialog(text);
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
          bubbles: true, cancelable: true
        }));
        return input;
      }
      setTimeout(function () {
        runEx('help');
        out.helpUrl = opened ? opened.url : null;
        out.helpTarget = opened ? opened.target : null;
        out.unknown = (document.querySelector('.CodeMirror-dialog') || {}).textContent || '';
        runEx('q');
        out.afterQ = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
        var syncResult = window.NmEx.run('render', 'sync');
        out.syncMsg = (syncResult && syncResult.message) || '';
        // 只读页 Tab 补全：命令词表 + 帮助主题（异步）
        var cmdInput = tabComplete('sp');
        out.cmdCompleted = cmdInput.value;
        var topicInput = tabComplete('help g');
        setTimeout(function () {
          out.topicItems = Array.prototype.map.call(
            document.querySelectorAll('.nm-vim-completion-item'),
            function (n) { return n.textContent; }
          );
          out.topicCompleted = topicInput.value;
          runEx('split');
          setTimeout(function () {
            out.afterSplit = document.body.classList.contains('nm-split');
            document.title = JSON.stringify(out);
          }, 120);
        }, 300);
      }, 250);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 700);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["helpUrl"], result
    assert result["helpUrl"].startswith("/help/index.html?"), result
    assert "from=" in result["helpUrl"], result
    assert result["helpTarget"] == "nm-help", result  # 命名窗口：重复打开复用
    assert "Not an editor command" not in result["unknown"], result
    assert result["afterQ"] == "render", result
    assert result["afterSplit"] is True, result
    # 名称空间（docs/command-namespaces.md）：:q 已回到渲染视图，:sync 不再是它的命令
    assert "渲染视图没有命令 sync" in result["syncMsg"], result
    # 只读页共享词表补全：'sp' 唯一命中 split，主题补全 'g' 弹出候选列表
    assert result["cmdCompleted"] == "split ", result
    assert sorted(result["topicItems"]) == ["global 全局", "gq"], result
    assert result["topicCompleted"] == "help g", result


def test_temp_view_split_focuses_readonly_editor(tmp_path):
    """只读页分屏后，焦点进入统一的源码视图（__nmCM），不再退化为面板焦点。"""
    source = tmp_path / "split.rst"
    source.write_text("Title\n=====\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / (daemon._temp_key_for_source(source) + ".html")
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      document.getElementById('nm-split-btn').click();
      setTimeout(function () {
        var cm = window.__nmCM;
        var wrapper = cm ? cm.getWrapperElement() : null;
        out.split = document.body.classList.contains('nm-split');
        out.cm = !!cm;
        out.readOnly = cm ? cm.getOption('readOnly') : null;
        out.focusInEditor = !!(wrapper && wrapper.contains(document.activeElement));
        document.title = JSON.stringify(out);
      }, 500);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 700);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["split"] is True, result
    assert result["cm"] is True, result
    assert result["readOnly"] is False, result
    assert result["focusInEditor"] is True, result


def test_help_project_source_is_readonly_with_status(tmp_path, monkeypatch):
    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    # 帮助首页现在是工程主页（index.rst，没有源码页签）；只读源码测试要用一篇
    # 真正的帮助笔记页。
    result = _run_browser(
        html_dir / "editor.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      localStorage.setItem('nm-editor-vim', '1');
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        var cm = window.__nmCM;
        out.cm = !!cm;
        out.readOnly = cm ? cm.getOption('readOnly') : null;
        out.keyMap = cm ? cm.getOption('keyMap') : '';
        var ro = document.getElementById('nm-source-ro');
        out.ro = ro ? !ro.hidden : false;
        out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
        out.count = (document.getElementById('nm-source-count') || {}).textContent || '';
        document.title = JSON.stringify(out);
      }, 250);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 700);
});
</script>""",
        url_path="/help/",
    )
    assert result.get("error") is None, result
    assert result["cm"] is True, result
    assert result["readOnly"] is True, result
    assert result["keyMap"] == "vim", result
    assert result["ro"] is True, result
    assert result["status"] == "只读", result
    assert re.fullmatch(r"\d+ 字", result["count"]), result


def test_help_topic_type_prefix_from_readonly_source(tmp_path, monkeypatch):
    """帮助页/临时页的只读源码里，:help 也必须把主题参数带过去。

    这里回归的不是搜索前缀本身（help 索引里标题就是 ``chapter``），而是
    CodeMirror Vim 的 :help 注册：曾经只读页把参数丢掉，``:help chapter:诊断``
    总是打开帮助首页，看起来像 chapter 类别不生效。
    """
    monkeypatch.setattr(help_mod, "HOME_NM_DIR", tmp_path)
    monkeypatch.setattr(help_mod, "_BUILT", None)
    html_dir = help_mod.ensure_help_html()
    result = _run_browser(
        html_dir / "editor.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    try {
      localStorage.setItem('nm-editor-vim', '1');
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        var out = {}, opened = [];
        window.open = function (url, target) { opened.push(url); return null; };
        var cm = window.__nmCM;
        CodeMirror.Vim.handleKey(cm, ':', 'user');
        var input = document.querySelector('.CodeMirror-dialog input');
        input.value = 'help label:诊断-热键';
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
        setTimeout(function () {
          out.opened = opened;
          document.title = JSON.stringify(out);
        }, 900);
      }, 500);
    } catch (e) {
      document.title = JSON.stringify({error: String(e)});
    }
  }, 900);
});
</script>""",
        url_path="/help/",
        budget_ms=8000,
    )
    assert result.get("error") is None, result
    assert result["opened"], result
    assert result["opened"][0].startswith("/help/hotkey_cmd.html?"), result
    assert "q=label%3A" in result["opened"][0], result


_HELP_INDEX_STUB = """{
  "documents": [
    {type: 'fname', title: 'editor', path: 'editor.html', text: 'editor.rst',
     snippet: '文件: editor.rst | 标题: 编辑器'},
    {type: 'chapter', title: '编辑器', path: 'editor.html#editor', text: '编辑器',
     snippet: 'H1: 编辑器'},
    {type: 'chapter', title: 'Vim 命令', path: 'editor.html#vim-1', text: 'Vim 命令',
     snippet: 'H2: Vim 命令'},
    {type: 'chapter', title: 'gq', path: 'editor.html#gq', text: 'gq', snippet: 'H3: gq'},
    {type: 'chapter', title: 'global 全局', path: 'editor.html#global', text: 'global',
     snippet: 'H3: global 全局'},
    {type: 'grep', title: '全文命中', path: 'home.html', text: 'gq 出现在正文', snippet: ''},
    {type: 'fname', title: 'hotkey_cmd', path: 'hotkey_cmd.html', text: 'hotkey_cmd.rst',
     snippet: '文件: hotkey_cmd.rst | 标题: 热键和命令'},
    {type: 'chapter', title: '全局快捷键', path: 'hotkey_cmd.html#global', text: '全局快捷键',
     snippet: 'H2: 全局快捷键'},
    {type: 'label', title: '诊断-热键', path: 'hotkey_cmd.html#诊断-热键', text: '诊断-热键',
     snippet: '标签锚点: 诊断-热键'}
  ]
}"""


def _install_help_fetch_stub():
    """Return JS that stubs fetch for the help search index (must run before
    the first window.nmHelp call: the index fetch is cached)."""
    return (
        "<script>\n"
        "var __nmRealFetch = window.fetch ? window.fetch.bind(window) : null;\n"
        "window.fetch = function (url) {\n"
        "  if (url === '/help/_index/search_index.json') {\n"
        "    return Promise.resolve({\n"
        "      ok: true,\n"
        "      json: function () { return Promise.resolve("
        + _HELP_INDEX_STUB.replace("{", "{").replace("}", "}")
        + "); }\n"
        "    });\n"
        "  }\n"
        "  return __nmRealFetch ? __nmRealFetch(url) : Promise.reject(url);\n"
        "};\n"
        "</script>\n"
    )


def test_help_topic_type_prefix_and_label_alias(tmp_path):
    ui = _make_project(tmp_path, "# Help\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    Promise.all([
      window.nmHelp.resolve('chapter:全局快捷键'),
      window.nmHelp.resolve('label:诊断-热键'),
      window.nmHelp.resolve(':add'),
      window.nmHelp.resolve(':nmr add'),
      window.nmHelp.resolve(':to'),
      window.nmHelp.resolve(':object')
    ]).then(function (items) {
      document.title = JSON.stringify({chapter: items[0], label: items[1],
        add: items[2], nmrAdd: items[3], to: items[4], object: items[5]});
    }).catch(function (e) { document.title = JSON.stringify({error: String(e)}); });
  }, 900);
});
</script>""",
        budget_ms=6000,
    )
    assert result.get("error") is None, result
    assert result["chapter"]["path"] == "hotkey_cmd.html#global", result
    assert result["label"]["path"] == "hotkey_cmd.html#诊断-热键", result
    assert result["add"]["path"] == "hotkey_cmd.html#nmr-命令", result
    assert result["nmrAdd"]["path"] == "hotkey_cmd.html#nmr-命令", result
    assert result["to"]["path"] == "navigation.html", result
    assert result["object"]["path"] == "objects.html#对象-命令", result


def test_help_topic_resolves_and_jumps_directly(tmp_path):
    """:help <主题> 是一次查询：解析帮助索引并直达最匹配页面，
    而不是把用户扔进帮助首页。结构化命中优先于全文命中；
    查询参数排在 # 锚点之前。"""
    ui = _make_project(tmp_path, "# Help\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      document.getElementById('nm-source-vim').click();
      document.querySelector('.nm-tab[data-tab="source"]').click();
      var opened = [];
      window.open = function (url, target) { opened.push({url: url, target: target}); return null; };
      function runEx(text) {
        CodeMirror.Vim.handleKey(cm, ':', 'user');
        var input = document.querySelector('.CodeMirror-dialog input');
        input.value = text;
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
      }
      runEx('help');
      setTimeout(function () {
        var FROM = encodeURIComponent(location.href);
        out.noTopic = opened[0] ? opened[0].url : null;
        out.noTopicOK = opened[0] && opened[0].url === '/help/index.html?from=' + FROM;
        runEx('help gq');
        setTimeout(function () {
          out.gq = opened[1] ? opened[1].url : null;
          out.gqOK = opened[1] && opened[1].url === '/help/editor.html?q=gq&from=' + FROM + '#gq';
          out.gqTarget = opened[1] ? opened[1].target : null;
          runEx('help 快捷键');
          setTimeout(function () {
            out.shortcuts = opened[2] ? opened[2].url : null;
            out.shortcutsOK = opened[2] && opened[2].url ===
                '/help/hotkey_cmd.html?q=' + encodeURIComponent('快捷键') + '&from=' + FROM + '#global';
            runEx('help 不存在的主题xyz');
            setTimeout(function () {
              out.miss = opened[3] ? opened[3].url : null;
              out.missOK = opened[3] && opened[3].url ===
                  '/help/index.html?q=' + encodeURIComponent('不存在的主题xyz') + '&from=' + FROM;
              document.title = JSON.stringify(out);
            }, 300);
          }, 300);
        }, 300);
      }, 300);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    # 无主题 → 帮助首页
    assert result["noTopicOK"] is True, result
    # 精确章节标题命中，直接落到 editor.html#gq；查询串排在 # 锚点之前
    assert result["gqOK"] is True, result
    assert result["gqTarget"] == "nm-help", result  # 命名窗口：重复打开复用
    # 中文主题同理命中快捷键页
    assert result["shortcutsOK"] is True, result
    # 未命中主题回到首页并保留 q=（首页侧栏显示其余搜索结果）
    assert result["missOK"] is True, result


def test_shortcuts_help_topic(tmp_path):
    """命令面板仍可直达快捷键帮助主题（侧边栏的快捷键说明链接已移除）。"""
    ui = _make_project(tmp_path, "# Link\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var called = null;
      window.nmHelp = {
        resolve: function () { return Promise.resolve(null); },
        topics: function () { return Promise.resolve([]); },
        open: function (topic) { called = topic; }
      };
      var opened = null;
      var realOpen = window.open;
      window.open = function (url) { opened = url; return null; };
      window.nmOpenShortcutsHelp();
      out.topic = called;
      window.nmHelp = undefined;
      window.nmOpenShortcutsHelp();
      out.fallback = opened;
      window.open = realOpen;
      document.title = JSON.stringify(out);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["topic"] == "热键和命令", result
    assert result["fallback"].startswith("/help/index.html?from="), result


def test_help_topic_tab_completion(tmp_path):
    """命令模式 :help <主题> 支持 Tab 主题补全（主题异步取自帮助索引）。"""
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var cm = window.__nmCM;
      document.getElementById('nm-source-vim').click();
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        cm.focus();
        CodeMirror.Vim.handleKey(cm, ':', 'user');
        var input = document.querySelector('.CodeMirror-dialog input');
        input.value = 'help g';
        input.dispatchEvent(new Event('input', {bubbles: true}));
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
          bubbles: true, cancelable: true
        }));
        setTimeout(function () {
          var popup = document.querySelectorAll('.nm-vim-completion-item');
          out.multiple = input.value;
          out.items = Array.prototype.map.call(popup, function (n) { return n.textContent; });
          out.common = '共 ' + popup.length + ' 项';
          // 单一匹配 + Enter 直达
          input.value = 'help gq';
          input.dispatchEvent(new Event('input', {bubbles: true}));
          input.dispatchEvent(new KeyboardEvent('keydown', {
            key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
            bubbles: true, cancelable: true
          }));
          setTimeout(function () {
            out.single = input.value;
            var closed = !document.querySelector('.nm-vim-completion');
            out.closed = closed;
            var opened = null;
            window.open = function (url) { opened = url; return null; };
            input.dispatchEvent(new KeyboardEvent('keydown', {
              key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
              bubbles: true, cancelable: true
            }));
            setTimeout(function () {
              out.jump = opened;
              out.jumpOK = opened === '/help/editor.html?q=gq&from=' + encodeURIComponent(location.href) + '#gq';
              document.title = JSON.stringify(out);
            }, 300);
          }, 300);
        }, 300);
      }, 300);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    # 'g' 命中两个主题：不唯一则弹出列表，公共前缀不前进
    assert result["multiple"] == "help g", result
    assert sorted(result["items"]) == ["global 全局", "gq"], result
    # 单一匹配补全为主题本身（主题后不加空格），回车直达解析结果
    assert result["single"] == "help gq", result
    assert result["closed"] is True, result
    assert result["jumpOK"] is True, result


def test_help_window_named_reuse(tmp_path):
    """帮助窗口是命名窗口：重复 :help / nmHelp.open 复用同一个目标窗口，
    不会堆积一堆帮助页签；帮助页内部再 :help 也是原地导航。"""
    ui = _make_project(tmp_path, "# Win\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var calls = [];
      var realOpen = window.open;
      window.open = function (url, target) {
        calls.push({url: url, target: target});
        return null;
      };
      window.nmHelp.open('gq');
      setTimeout(function () {
        window.nmHelp.open('快捷键');
        setTimeout(function () {
          window.open = realOpen;
          out.targets = calls.map(function (c) { return c.target; });
          out.count = calls.length;
          out.focusOK = typeof window.nmHelp.open === 'function';
          document.title = JSON.stringify(out);
        }, 300);
      }, 300);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["count"] == 2, result
    # 每次都打到同一个命名窗口：浏览器据此复用而不是新开
    assert result["targets"] == ["nm-help", "nm-help"], result


def test_project_index_hides_source_tabs(tmp_path):
    """工程首页没有源代码：不渲染源文件/诊断页签、面板与分屏按钮，
    键盘切换也不会落进不存在的面板；笔记页三者俱全。"""
    ui = _make_project(tmp_path, "# Tabs\n\nbody\n")
    index_result = _run_browser(
        ui / "index.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      out.tabs = Array.prototype.map.call(
        document.querySelectorAll('.nm-tab'), function (t) { return t.dataset.tab; });
      out.hasSourcePanel = !!document.getElementById('nm-panel-source');
      out.hasWarningsPanel = !!document.getElementById('nm-panel-warnings');
      out.hasSplitBtn = !!document.getElementById('nm-split-btn');
      out.hasSyncBtn = !!document.getElementById('nm-sync-btn');
      out.hasExternalBtn = !!document.getElementById('nm-open-external');
      out.emptyHint = !!document.querySelector('.nm-source-empty');
      document.dispatchEvent(new KeyboardEvent('keydown', {
        key: '2', code: 'Digit2', ctrlKey: true, altKey: true,
        bubbles: true, cancelable: true
      }));
      out.activeAfterAlt2 = document.querySelector('.nm-tab-panel.active').id;
      document.title = JSON.stringify(out);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert index_result.get("error") is None, index_result
    assert index_result["tabs"] == ["render"], index_result
    assert index_result["hasSourcePanel"] is False, index_result
    assert index_result["hasWarningsPanel"] is False, index_result
    assert index_result["hasSplitBtn"] is False, index_result
    assert index_result["hasSyncBtn"] is False, index_result
    assert index_result["hasExternalBtn"] is False, index_result
    assert index_result["emptyHint"] is False, index_result
    assert index_result["activeAfterAlt2"] == "nm-panel-render", index_result

    note_result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      out.tabs = Array.prototype.map.call(
        document.querySelectorAll('.nm-tab'), function (t) { return t.dataset.tab; });
      out.hasSplitBtn = !!document.getElementById('nm-split-btn');
      out.hasSyncBtn = !!document.getElementById('nm-sync-btn');
      document.title = JSON.stringify(out);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert note_result.get("error") is None, note_result
    assert note_result["tabs"] == ["render", "source", "warnings"], note_result
    assert note_result["hasSplitBtn"] is True, note_result
    assert note_result["hasSyncBtn"] is True, note_result


def _dispatch_key(key, code=None):
    return (
        "document.dispatchEvent(new KeyboardEvent('keydown', {"
        f"key: '{key}', code: '{code or 'Key' + key}', "
        "bubbles: true, cancelable: true}));"
    )


def test_render_view_command_line(tmp_path):
    """渲染视图也有命令行：':' 打开底部命令栏，Enter 执行、Esc 关闭，
    Tab 沿用共享补全；没有 CodeMirror 的首页走页面级 runEx 分发。"""
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "index.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      var opened = [];
      window.open = function (url, target) { opened.push({url: url, target: target}); return null; };
      function openBar() {
        """ + _dispatch_key(":") + """
        var box = document.querySelector('.nm-cmd-line');
        var input = box && box.querySelector('.nm-cmd-input');
        return input;
      }
      var input = openBar();
      out.barShown = !!(input && !document.querySelector('.nm-cmd-line').hidden);
      out.focused = document.activeElement === input;
      input.value = 'help gq';
      input.dispatchEvent(new KeyboardEvent('keydown', {
        key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
        bubbles: true, cancelable: true
      }));
      setTimeout(function () {
        out.jump = opened[0] ? opened[0].url : null;
        out.target = opened[0] ? opened[0].target : null;
        out.jumpOK = out.jump === '/help/editor.html?q=gq&from=' +
          encodeURIComponent(location.href) + '#gq';
        out.barClosedAfterRun = !!document.querySelector('.nm-cmd-line').hidden;

        var input2 = openBar();
        input2.value = 'foo';
        input2.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
        var msg = document.querySelector('.nm-cmd-line .nm-cmd-msg');
        out.unknownMsg = msg ? msg.textContent : null;
        out.barOpenOnError = !document.querySelector('.nm-cmd-line').hidden;

        var input3 = openBar();
        input3.value = 'help g';
        input3.dispatchEvent(new Event('input', {bubbles: true}));
        input3.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
          bubbles: true, cancelable: true
        }));
        setTimeout(function () {
          var popup = document.querySelectorAll('.nm-vim-completion-item');
          out.topics = Array.prototype.map.call(popup, function (n) { return n.textContent; });
          var box = document.querySelector('.nm-vim-completion');
          var boxRect = box && box.getBoundingClientRect();
          out.popupTop = boxRect ? boxRect.top : null;
          out.popupBottom = boxRect ? boxRect.bottom : null;
          out.viewport = window.innerHeight;
          input3.dispatchEvent(new KeyboardEvent('keydown', {
            key: 'Escape', code: 'Escape', keyCode: 27, which: 27,
            bubbles: true, cancelable: true
          }));
          out.escaped = !!document.querySelector('.nm-cmd-line').hidden;
          setTimeout(function () {
            document.title = JSON.stringify(out);
          }, 1800);
        }, 300);
      }, 300);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["barShown"] is True, result
    assert result["focused"] is True, result
    # ':help gq' 与源码编辑器对话行同一条路由：解析主题并打开命名帮助窗口
    assert result["jumpOK"] is True, result
    assert result["target"] == "nm-help", result
    assert result["barClosedAfterRun"] is True, result
    # 未知命令：命令栏给出反馈并短暂保留
    assert "没有命令 foo" in result["unknownMsg"], result
    assert result["barOpenOnError"] is True, result
    # Tab 补全走共享补全块（与 CodeMirror 对话行同一实现）
    assert sorted(result["topics"]) == ["global 全局", "gq"], result
    assert result["popupTop"] >= 0, result
    assert result["popupBottom"] <= result["viewport"], result
    assert result["escaped"] is True, result


def test_note_page_render_cmdline_uses_vim_registry(tmp_path):
    """可编辑页打开 Vim 键位后，命令栏直接交给 CodeMirror ex 注册表，
    拿到 nm-editor 覆盖的命令（含保存守卫），行为与编辑器对话行一致。"""
    ui = _make_project(tmp_path, "# Note\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        _install_help_fetch_stub()
        + """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      document.getElementById('nm-source-vim').click();
      setTimeout(function () {
        var opened = [];
        window.open = function (url, target) { opened.push({url: url, target: target}); return null; };
        """ + _dispatch_key(":") + """
        var box = document.querySelector('.nm-cmd-line');
        var input = box && box.querySelector('.nm-cmd-input');
        out.barShown = !!input;
        input.value = 'help gq';
        input.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
        setTimeout(function () {
          out.jump = opened[0] ? opened[0].url : null;
          out.target = opened[0] ? opened[0].target : null;
          document.title = JSON.stringify(out);
        }, 300);
      }, 300);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["barShown"] is True, result
    assert result["jump"] is not None and "q=gq" in result["jump"], result
    assert result["target"] == "nm-help", result


def _make_tree_project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text("# Alpha\n\nalpha body\n", encoding="utf-8")
    (root / "dir1").mkdir()
    (root / "dir1" / "b.md").write_text("# Beta\n\nbeta body\n", encoding="utf-8")
    (root / "dir1" / "sub").mkdir()
    (root / "dir1" / "sub" / "c.md").write_text("# Gamma\n\ngamma body\n", encoding="utf-8")
    full_build(root)
    return root / ".NoteManager" / "html"


def test_index_tree_keyboard_navigation(tmp_path):
    """首页纯键盘浏览：j/k（及方向键）在侧栏树移动，h/l 收起/展开目录，
    l/Enter 打开笔记；'/' 聚焦侧栏搜索，结果列表同样用 j/k 导航。"""
    ui = _make_tree_project(tmp_path)
    script = """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      out.hasSource = window.NM_PROFILE ? window.NM_PROFILE.has_source : 'none';
      function cursorText() {
        var el = document.querySelector('.nm-tree-cursor');
        return el ? (el.textContent || '').replace(/[+×]/g, '').trim() : null;
      }
      function press(key) {
        document.dispatchEvent(new KeyboardEvent('keydown', {
          key: key, code: key === 'ArrowDown' ? 'ArrowDown' : ('Key' + key),
          bubbles: true, cancelable: true
        }));
      }
      press('j');
      out.firstRow = cursorText();
      press('j');
      out.secondRow = cursorText();
      press('ArrowDown');
      out.arrowRow = cursorText();
      // l 展开当前目录（默认折叠），光标留在目录行
      var dirDetails = document.querySelector('li.nm-dir > details');
      press('l');
      out.dirOpened = !!dirDetails.open;
      out.dirRowAfterExpand = cursorText();
      // j 进入展开后的子目录
      press('j');
      out.childRow = cursorText();
      // h 从文件行回到父目录行
      press('h');
      out.parentRow = cursorText();
      // h 收起已展开的目录
      press('h');
      out.dirClosed = !dirDetails.open;
      // l/Enter 打开笔记：拦截第一个文件链接的 click
      var fileLink = document.querySelector('li.nm-file > a');
      var clicked = [];
      fileLink.click = function () { clicked.push(this.getAttribute('href')); };
      press('k');
      var rowBeforeOpen = cursorText();
      press('l');
      out.openedHref = clicked[0] || null;
      out.rowBeforeOpen = rowBeforeOpen;
      // '/' 聚焦侧栏搜索，而不是打开页面内查找框
      press('/');
      out.searchFocused = document.activeElement && document.activeElement.id === 'nm-search';
      out.inlineSearchBox = !!document.querySelector('.nm-vim-search');
      // 搜索并导航结果
      var search = document.getElementById('nm-search');
      search.value = 'Beta';
      search.dispatchEvent(new Event('input', {bubbles: true}));
      setTimeout(function () {
        search.dispatchEvent(new KeyboardEvent('keydown', {
          key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
          bubbles: true, cancelable: true
        }));
        setTimeout(function () {
          out.blurredAfterEnter = document.activeElement !== search;
          var items = document.querySelectorAll('.nm-result-item');
          out.resultCount = items.length;
          press('j');
          out.resultCursor = document.querySelector('.nm-result-item.nm-tree-cursor')
            ? document.querySelector('.nm-result-item.nm-tree-cursor').getAttribute('href') : null;
          var item = document.querySelector('.nm-result-item');
          var resultClicks = [];
          if (item) {
            item.click = function () { resultClicks.push(1); };
          }
          press('l');
          out.resultOpened = resultClicks.length === 1;
          // d 回到目录树视图
          press('d');
          out.backToToc = document.getElementById('nm-sidebar-toc').style.display !== 'none'
            && document.getElementById('nm-sidebar-search-results').style.display === 'none';
          document.title = JSON.stringify(out);
        }, 600);
      }, 500);
    } catch (e) {
      out.error = String(e);
      document.title = JSON.stringify(out);
    }
  }, 900);
});
</script>"""
    result = _run_browser(ui / "index.html", script)
    assert result.get("error") is None, result
    assert result["hasSource"] is False, result
    assert result["firstRow"] == "Alpha", result
    assert result["secondRow"] == "dir1", result
    # dir1 折叠时后面没有可见行：ArrowDown 停在当前行
    assert result["arrowRow"] == "dir1", result
    assert result["dirOpened"] is True, result
    assert result["dirRowAfterExpand"] == "dir1", result
    assert result["childRow"] == "Beta", result
    assert result["parentRow"] == "dir1", result
    assert result["dirClosed"] is True, result
    assert result["rowBeforeOpen"] == "Alpha", result
    assert result["openedHref"] == "a.html", result
    assert result["searchFocused"] is True, result
    assert result["inlineSearchBox"] is False, result
    assert result["blurredAfterEnter"] is True, result
    # “Beta”命中同一文档的标题与章节，两条结果，第一条是标题命中
    assert result["resultCount"] == 2, result
    assert result["resultCursor"].startswith("dir1/b.html"), result
    assert result["resultOpened"] is True, result
    assert result["backToToc"] is True, result


def test_source_line_numbers_visible_after_tab_switch(tmp_path):
    """回归：编辑器在源码面板隐藏时创建，CodeMirror 构造期的行号宽度
    测量塌成 1px 且 lineNumChars 缓存阻止重测，行号不可见。修复后
    scheduleRefresh 在页签可见时同步 refresh，行号栏宽度恢复正常。
    另外历史遗留规则 .nm-source-panel .CodeMirror-gutters { z-index: 5 }
    曾把 gutters 提到行号 wrapper（z=4）之上，不透明背景盖住行号：
    层叠断言保证 gutters 始终在行号之下。"""
    ui = _make_project(tmp_path, "# Title\n\nbody text\nmore\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      var gutter = document.querySelector('.CodeMirror-gutter.CodeMirror-linenumbers');
      out.gutterWidth = gutter ? Math.round(gutter.getBoundingClientRect().width) : 0;
      var nums = document.querySelectorAll('.CodeMirror-code .CodeMirror-linenumber');
      out.numWidth = nums.length ? Math.round(nums[0].getBoundingClientRect().width) : 0;
      out.numText = nums.length ? nums[0].textContent : null;
      var gutters = document.querySelector('.CodeMirror-gutters');
      var wrapper = document.querySelector('.CodeMirror-gutter-wrapper');
      out.guttersZ = gutters ? getComputedStyle(gutters).zIndex : null;
      out.wrapperZ = wrapper ? getComputedStyle(wrapper).zIndex : null;
      document.title = JSON.stringify(out);
    }, 800);
  }, 1200);
});
</script>""",
    )
    assert result["gutterWidth"] > 10, result
    assert result["numWidth"] > 10, result
    assert result["numText"] == "1", result
    # 行号（wrapper z=4）必须叠在 gutters（z=3）之上，否则被背景盖住不可见
    assert int(result["guttersZ"]) < int(result["wrapperZ"]), result


def test_editor_fills_source_panel_without_dead_space(tmp_path):
    """可编辑源码面板是 flex 列布局：通用页签面板的 48px 底 padding
    在这里变成状态栏下方的死空间。修复后编辑器应撑满到状态栏，
    状态栏贴住面板底部。"""
    ui = _make_project(tmp_path, "# Title\n\nbody text\nmore\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      var panel = document.getElementById('nm-panel-source').getBoundingClientRect();
      var status = document.getElementById('nm-source-statusbar').getBoundingClientRect();
      var wrap = window.__nmCM.getWrapperElement().getBoundingClientRect();
      var mount = document.getElementById('nm-editor-mount').getBoundingClientRect();
      out.gapBelowStatus = Math.round(panel.bottom - status.bottom);
      out.gapAboveStatus = Math.round(status.top - Math.max(mount.bottom, wrap.bottom));
      out.wrapHeight = Math.round(wrap.height);
      document.title = JSON.stringify(out);
    }, 800);
  }, 1200);
});
</script>""",
    )
    assert result["gapBelowStatus"] <= 2, result
    assert result["gapAboveStatus"] <= 8, result
    assert result["wrapHeight"] > 600, result


def test_backtop_button_removed(tmp_path):
    """“跳回文首”浮动按钮已删除：不起作用、价值低且遮挡内容。"""
    ui = _make_project(tmp_path, "# Top\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.title = JSON.stringify({
      notePage: !document.getElementById('nm-backtop')
    });
  }, 1500);
});
</script>""",
    )
    assert result["notePage"] is True, result
    result = _run_browser(
        ui / "index.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.title = JSON.stringify({
      indexPage: !document.getElementById('nm-backtop')
    });
  }, 1500);
});
</script>""",
    )
    assert result["indexPage"] is True, result


def test_source_status_word_count(tmp_path):
    """状态栏统计全文“字数”：汉字逐字计数，英文按词计数（数字串算一词），
    取代原来的原始字符数。"""
    ui = _make_project(tmp_path, "中文标题\n\nHello world 你好 note-123\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      out.count = (document.getElementById('nm-source-count') || {}).textContent || '';
      out.chars = window.__nmCM.getValue().length;
      document.title = JSON.stringify(out);
    }, 800);
  }, 1200);
});
</script>""",
    )
    # 中文标题(4) + Hello(1) + world(1) + 你好(2) + note-123(1) = 9 字
    assert result["count"] == "9 字", result
    # 与原始字符数明显不同（原文含空白与 ASCII 共 29 个字符）
    assert result["chars"] == 29, result


def test_vim_write_saves_content_via_api(tmp_path):
    """:w 走完整保存链路：CodeMirror Vim 命令行 -> nm-editor.js saveSource ->
    POST /api/save_source。统一重构后 project 标识符曾丢失，导致 :w / :wq
    抛 ReferenceError: project is not defined，状态栏停在"保存中…"。
    """
    ui = _make_project(tmp_path, "# Save\n\n保存前正文\n")

    captured: dict = {}

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0"))
        body = handler.rfile.read(length).decode("utf-8") if length else ""
        try:
            captured["payload"] = json.loads(body)
        except Exception:
            captured["raw"] = body
        data = json.dumps({"ok": True, "globals_pending": False}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      var cm = window.__nmCM;
      out.cm = !!cm;
      if (cm) {
        cm.setOption('keyMap', 'vim');
        cm.replaceSelection('新增保存内容\\n');
        var ta = cm.getInputField();
        function fireKey(el, type, key, code, keyCode) {
          var ev = new KeyboardEvent(type,
            {key: key, code: code, bubbles: true, cancelable: true});
          // KeyboardEvent init 字典不支持 keyCode/charCode，而 CodeMirror 的
          // keyName 查表与字符绑定都依赖它们；用实例属性遮蔽原型 getter。
          Object.defineProperty(ev, 'keyCode', {value: keyCode});
          Object.defineProperty(ev, 'charCode', {value: keyCode});
          el.dispatchEvent(ev);
        }
        fireKey(ta, 'keydown', 'Escape', 'Escape', 27);
        fireKey(ta, 'keypress', ':', 'Semicolon', 58);
        var inp = document.querySelector('.CodeMirror-dialog input');
        out.dialog = !!inp;
        if (inp) {
          inp.value = 'w';
          fireKey(inp, 'keydown', 'Enter', 'Enter', 13);
          out.enterSent = true;
        }
      }
      setTimeout(function () {
        out.statusbar = (document.getElementById('nm-source-status') || {})
          .textContent || '';
        out.title = document.title;
        document.title = JSON.stringify(out);
      }, 2500);
    }, 1200);
  }, 1200);
});
</script>""",
        api_handler=api_handler,
    )
    assert result["cm"] is True, result
    assert result["dialog"] is True, result
    assert result["enterSent"] is True, result
    # 状态栏必须离开"保存中…"（ReferenceError 时永远停在那里）
    assert result["statusbar"] in ("已保存", "已保存，渲染已同步"), result
    # 保存请求确实发出，且携带正确工程号、路径与修改后的内容
    payload = captured.get("payload")
    assert payload, captured
    assert payload["project"] == 0, payload
    assert payload["source_rel_path"] == "a.md", payload
    assert "新增保存内容" in payload["content"], payload
    assert "保存前正文" in payload["content"], payload


def test_save_switches_to_render_before_globals_finish(tmp_path):
    """保存只等页面阶段：响应带着 globals_pending=True 回来时，浏览器必须已经
    切到渲染页并显示新正文；后台索引/关系完成前状态栏说明“后台更新索引…”。"""
    ui = _make_project(tmp_path, "# Save\n\n保存前正文\n")
    page = ui / "a.html"

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0"))
        if length:
            handler.rfile.read(length)
        data = json.dumps({"ok": True, "globals_pending": True}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def serve_mutator(path, n):
        # 第一次是页面加载；保存后的局部刷新取到“新产物”。
        if n >= 2 and path.endswith("/a.html"):
            return page.read_text(encoding="utf-8").replace("保存前正文", "保存后正文")
        return None

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        cm.setValue('# Save\\n\\n保存后正文\\n');
        document.getElementById('nm-source-save').click();
      } catch (e) { out.error = String(e); }
      setTimeout(function () {
        var notice = document.querySelector('.nm-render-notice.show');
        out.notice = notice ? (notice.textContent || '') : '';
      }, 400);
      setTimeout(function () {
        out.render = (document.querySelector('.nm-tab.active') || {}).getAttribute('data-tab');
        out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
        var panel = document.getElementById('nm-panel-render');
        out.body = !!(panel && panel.textContent.indexOf('保存后正文') >= 0);
        document.title = JSON.stringify(out);
      }, 1500);
    }, 1500);
  }, 1500);
});
</script>""",
        api_handler=api_handler,
        serve_mutator=serve_mutator,
        budget_ms=9000,
    )
    assert "error" not in result, result
    assert result["render"] == "render", result
    assert result["body"] is True, result
    assert result["status"] == "已保存", result
    # 后台索引更新不弹给用户；当前渲染同步完只留短暂的“已保存”。
    assert "索引" not in result["notice"], result
    assert "已保存" in result["notice"], result


def test_split_vim_write_refreshes_render_panel_immediately(tmp_path):
    """:w 留在分屏时，页面阶段写完就应立即刷新渲染面板，不能等后台 build_complete。"""
    ui = _make_project(tmp_path, "# Save\n\n分屏旧正文\n")
    page = ui / "a.html"

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", "0"))
        if length:
            handler.rfile.read(length)
        data = json.dumps({"ok": True, "globals_pending": False}).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)

    def serve_mutator(path, n):
        if n >= 2 and path.endswith("/a.html"):
            return page.read_text(encoding="utf-8").replace("分屏旧正文", "分屏新正文")
        return None

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var split = document.getElementById('nm-split-btn');
      if (split) split.click();
      setTimeout(function () {
        var out = {};
        try {
          var cm = window.__nmCM;
          cm.setOption('keyMap', 'vim');
          cm.setValue('# Save\\n\\n分屏新正文\\n');
          var ta = cm.getInputField();
          function fireKey(el, type, key, code, keyCode) {
            var ev = new KeyboardEvent(type,
              {key: key, code: code, bubbles: true, cancelable: true});
            Object.defineProperty(ev, 'keyCode', {value: keyCode});
            Object.defineProperty(ev, 'charCode', {value: keyCode});
            el.dispatchEvent(ev);
          }
          fireKey(ta, 'keydown', 'Escape', 'Escape', 27);
          fireKey(ta, 'keypress', ':', 'Semicolon', 58);
          var inp = document.querySelector('.CodeMirror-dialog input');
          if (inp) {
            inp.value = 'w';
            fireKey(inp, 'keydown', 'Enter', 'Enter', 13);
          }
        } catch (e) { out.error = String(e); }
        setTimeout(function () {
          var notice = document.querySelector('.nm-render-notice.show');
          out.notice = notice ? (notice.textContent || '') : '';
        }, 400);
        setTimeout(function () {
          out.split = document.body.classList.contains('nm-split');
          var panel = document.getElementById('nm-panel-render');
          out.body = !!(panel && panel.textContent.indexOf('分屏新正文') >= 0);
          out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
          document.title = JSON.stringify(out);
        }, 1400);
      }, 500);
    }, 1200);
  }, 1000);
});
</script>""",
        api_handler=api_handler,
        serve_mutator=serve_mutator,
        budget_ms=10000,
    )
    assert "error" not in result, result
    assert result["split"] is True, result
    assert result["body"] is True, result
    assert "已保存" in result["notice"], result
    assert "索引" not in result["notice"], result
    assert "已保存" in result["status"], result


def test_view_switch_keeps_position(tmp_path):
    """渲染↔源码切换（页签切换、进入/退出分屏）位置同步：
    以“源码行号”为桥梁，切换前后停留在同一章节附近。
    覆盖：渲染→源码页签、源码→渲染页签、渲染页签下进入分屏、退出分屏回渲染。"""
    # 三个章节，每章 12 段，确保各章节在两侧面板里都能滚开。
    src = "# 顶部\n\n" + "\n\n".join(f"开头段 {i}" for i in range(12))
    for ch in ("第二章", "第三章", "第四章"):
        src += f"\n\n## {ch}\n\n" + "\n\n".join(f"{ch} 内容 {i}" for i in range(12))
    # 尾部填充：保证“第四章”之后还有足够内容把它推到顶部（否则滚到底也只能停在视口中部）
    src += "\n\n## 尾章\n\n" + "\n\n".join(f"尾章 内容 {i}" for i in range(40))
    src += "\n"
    ui = _make_project(tmp_path, src)
    page = ui / "a.html"

    script = r"""<script>
      (function () {
        var out = {};
        var rp = document.getElementById('nm-panel-render');
        var sp = document.getElementById('nm-panel-source');
        function cm() { return window.__nmCM; }
        function srcTopLine() {
          var c = cm(); if (!c) return -1;
          return c.lineAtHeight(c.getScrollerElement().scrollTop, 'local') + 1;
        }
        function setSrcTopLine(ln) { cm().scrollTo(0, cm().heightAtLine(ln, 'local') + 2); }
        function clickTab(name) {
          document.querySelector('.nm-tab[data-tab="' + name + '"]').click();
        }
        function headingMap() {
          try { return JSON.parse(document.getElementById('nm-heading-map').textContent) || {}; }
          catch (e) { return {}; }
        }
        function renderHeadingAtTop() {
          // 渲染面板顶部最近的标题文本（容差 40px：scroll-margin 16 + 对齐余量）
          var best = null, bestY = -Infinity;
          var rt = rp.getBoundingClientRect().top;
          rp.querySelectorAll('h1,h2,h3').forEach(function (h) {
            var y = h.getBoundingClientRect().top - rt + rp.scrollTop;
            if (y <= rp.scrollTop + 40 && y >= bestY) { bestY = y; best = h.textContent.trim(); }
          });
          return best;
        }
        function step() {
          var stepIdx = 0;
          var steps = [];
          function next() {
            var s = steps[stepIdx++];
            if (!s) { document.title = JSON.stringify(out); return; }
            try { s(); } catch (e) { out['err' + stepIdx] = String(e); document.title = JSON.stringify(out); return; }
          }
          // 1) 渲染→源码：渲染滚到“第三章”标题，点源码页签
          steps.push(function () {
            var map = headingMap();
            var id = Object.keys(map).find(function (k) { return document.getElementById(k).textContent.indexOf('第三章') >= 0; });
            var el = document.getElementById(id);
            rp.scrollTop = el.getBoundingClientRect().top - rp.getBoundingClientRect().top + rp.scrollTop;
            out.t1_renderTop = renderHeadingAtTop();
            clickTab('source');
            setTimeout(next, 150);
          });
          steps.push(function () {
            out.t1_srcTopLine = srcTopLine();
            out.t1_cursorLine = cm().getCursor().line + 1;
            out.t1_cursorText = cm().getLine(cm().getCursor().line);
            // 2) 源码→渲染：源码滚到“第四章”标题行，点渲染页签
            var ln = cm().getValue().split('\n').findIndex(function (l) { return l.indexOf('第四章') >= 0; });
            cm().refresh();
            cm().setCursor({line: ln, ch: 0});
            setSrcTopLine(ln);
            out.t2_afterSet = srcTopLine();
            out.t2_srcTopLine = srcTopLine();
            clickTab('render');
            setTimeout(next, 150);
          });
          steps.push(function () {
            out.t2_renderTop = renderHeadingAtTop();
            // 3) 渲染页签下进入分屏：渲染滚到“第二章”，再开分屏
            var map = headingMap();
            var id = Object.keys(map).find(function (k) { return document.getElementById(k).textContent.indexOf('第二章') >= 0; });
            var el = document.getElementById(id);
            rp.scrollTop = el.getBoundingClientRect().top - rp.getBoundingClientRect().top + rp.scrollTop;
            out.t3_renderTop = renderHeadingAtTop();
            window.nmSetSplit(true);
            setTimeout(next, 500);
          });
          steps.push(function () {
            out.t3_split = document.body.classList.contains('nm-split');
            out.t3_srcTopLine = srcTopLine();
            out.t3_renderAfter = renderHeadingAtTop();
            out.t3_srcLineText = cm().getLine(Math.max(0, srcTopLine() - 1));
            // 4) 退出分屏：源码滚到“第三章”，退出后渲染应停在第三章附近
            var ln = cm().getValue().split('\n').findIndex(function (l) { return l.indexOf('第三章') >= 0; });
            setSrcTopLine(ln);
            out.t4_srcTopLine = srcTopLine();
            window.nmSetSplit(false);
            setTimeout(next, 250);
          });
          steps.push(function () {
            out.t4_split = document.body.classList.contains('nm-split');
            out.t4_renderTop = renderHeadingAtTop();
            // 5) Vim :q 退回渲染（quitToRender 不经页签点击，曾绕过位置同步）
            localStorage.setItem('nm-editor-vim', '1');
            clickTab('source');
            setTimeout(next, 150);
          });
          steps.push(function () {
            var ln = cm().getValue().split('\n').findIndex(function (l) { return l.indexOf('第二章') >= 0; });
            cm().setCursor({line: ln, ch: 0});
            setSrcTopLine(ln);
            out.t5_srcTopLine = srcTopLine();
            CodeMirror.Vim.handleEx(cm(), 'q');
            setTimeout(next, 200);
          });
          steps.push(function () {
            out.t5_tab = document.querySelector('.nm-tab.active').getAttribute('data-tab');
            out.t5_renderTop = renderHeadingAtTop();
            // 6) 分屏中 Vim :q：nmExitSplit + 页签点击两个对齐者并存，源码在面板隐藏后不可再读
            window.nmSetSplit(true);
            setTimeout(next, 400);
          });
          steps.push(function () {
            var ln = cm().getValue().split('\n').findIndex(function (l) { return l.indexOf('第三章') >= 0; });
            cm().setCursor({line: ln, ch: 0});
            setSrcTopLine(ln);
            out.t6_srcTopLine = srcTopLine();
            CodeMirror.Vim.handleEx(cm(), 'q');
            setTimeout(next, 400);
          });
          steps.push(function () {
            out.t6_split = document.body.classList.contains('nm-split');
            out.t6_renderTop = renderHeadingAtTop();
            next();
          });
          next();
        }
        function waitCm() {
          if (window.__nmCM) { setTimeout(step, 300); return; }
          setTimeout(waitCm, 100);
        }
        window.addEventListener('load', waitCm);
      })();
    </script>"""
    result = _run_browser(page, script)
    assert not [k for k in result if k.startswith("err")], result

    # 1) 渲染在“第三章” → 源码页签顶部/光标落在第三章标题行
    assert result["t1_renderTop"] == "第三章", result
    assert "第三章" in result["t1_cursorText"], result
    assert abs(result["t1_srcTopLine"] - result["t1_cursorLine"]) <= 1, result

    # 2) 源码在“第四章” → 渲染页签顶部是第四章
    assert "第四章" in cm_line_text(src, result["t2_srcTopLine"]), result
    assert result["t2_renderTop"] == "第四章", result

    # 3) 渲染在“第二章”时进入分屏 → 源码侧顶部为第二章标题行附近
    assert result["t3_renderTop"] == "第二章", result
    assert result["t3_split"] is True, result
    assert "第二章" in result["t3_srcLineText"], result
    # 进入分屏后渲染不得被实时同步拉回开头，仍停在基准章节（编辑器主导、渲染跟随）
    assert result["t3_renderAfter"] == "第二章", result

    # 4) 退出分屏 → 回到渲染，顶部为第三章
    assert result["t4_split"] is False, result
    assert result["t4_renderTop"] == "第三章", result

    # 5) Vim :q 从源码（第二章）退回渲染 → 渲染停在第二章
    assert "第二章" in cm_line_text(src, result["t5_srcTopLine"]), result
    assert result["t5_tab"] == "render", result
    assert result["t5_renderTop"] == "第二章", result

    # 6) 分屏中 :q（源码在第三章）→ 退出分屏回渲染，停在第三章
    assert "第三章" in cm_line_text(src, result["t6_srcTopLine"]), result
    assert result["t6_split"] is False, result
    assert result["t6_renderTop"] == "第三章", result


def cm_line_text(src: str, line1: int) -> str:
    lines = src.split("\n")
    return lines[line1 - 1] if 0 < line1 <= len(lines) else ""


def test_search_uses_index_api_when_available(tmp_path):
    ui = _make_project(tmp_path, "# Search\n\n正文\n")
    page = ui / "a.html"
    calls = []

    def serve(path, n):
        if path.startswith("/api/index/search"):
            calls.append(path)
            return json.dumps({
                "ok": True,
                "results": [{
                    "type": "fname", "title": "API-ONLY", "path": "a.html",
                    "text": "api", "snippet": "api sentinel",
                }],
            }, ensure_ascii=False)
        return None

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    window.nmRunSearch('APIQUERY');
    setTimeout(function () {
      var out = {};
      out.text = (document.getElementById('nm-sidebar-search-results') || {}).textContent || '';
      document.title = JSON.stringify(out);
    }, 1200);
  }, 1000);
});
</script>""",
        serve_mutator=serve,
        budget_ms=9000,
    )
    assert calls, "搜索应走 /api/index/search"
    assert "API-ONLY" in result["text"], result


def test_command_line_lifts_when_pointer_is_over_a_link(tmp_path):
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    var link = document.createElement('a');
    link.href = '#hover-target';
    link.textContent = 'hover target';
    link.style.position = 'fixed';
    link.style.left = '20px';
    link.style.top = '20px';
    document.body.appendChild(link);
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: ':', code: 'Semicolon', bubbles: true, cancelable: true
    }));
    var box = document.querySelector('.nm-cmd-line');
    out.open = !!(box && !box.hidden);
    out.normalGap = box ? Math.round(window.innerHeight - box.getBoundingClientRect().bottom) : null;
    link.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
    setTimeout(function () {
      out.liftedClass = box.classList.contains('nm-cmd-line-lift');
      out.liftedGap = Math.round(window.innerHeight - box.getBoundingClientRect().bottom);
      document.body.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
      setTimeout(function () {
        out.afterClass = box.classList.contains('nm-cmd-line-lift');
        out.afterGap = Math.round(window.innerHeight - box.getBoundingClientRect().bottom);
        document.title = JSON.stringify(out);
      }, 250);
    }, 250);
  }, 800);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["open"] is True, result
    assert result["liftedClass"] is True, result
    assert result["normalGap"] <= 20, result
    assert result["liftedGap"] >= 50, result
    assert result["afterClass"] is False, result


def test_relations_use_index_api_when_available(tmp_path):
    ui = _make_project(tmp_path, "# A\n\n正文\n")
    page = ui / "a.html"
    calls = []

    def serve(path, n):
        if path.startswith("/api/index/relations"):
            calls.append(path)
            return json.dumps({
                "ok": True,
                "doc": {
                    "title": "A",
                    "backlinks": [{"path": "b.html", "title": "API-BACKLINK", "snippet": ""}],
                    "outgoing": [], "related": [], "same_dir": [],
                    "backlink_count": 1, "outgoing_count": 0,
                    "related_count": 0, "same_dir_count": 0,
                    "orphan": False,
                },
            }, ensure_ascii=False)
        return None

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    var el = document.getElementById('nm-related');
    out.text = el ? (el.textContent || '') : '';
    document.title = JSON.stringify(out);
  }, 1800);
});
</script>""",
        serve_mutator=serve,
        budget_ms=9000,
    )
    assert calls, "关系面板应走 /api/index/relations"
    assert "API-BACKLINK" in result["text"], result


def test_render_panel_refresh_reloads_relations_panel(tmp_path):
    """#nm-related 在渲染面板里，局部刷新换掉节点后必须重新取回来并加载关系。"""
    ui = _make_project(tmp_path, "# A\n\n正文\n")
    root = ui.parents[1]
    (root / "c.md").write_text("# C\n\n[链接](a.md)\n", encoding="utf-8")
    full_build(root)
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    out.before = (document.getElementById('nm-related').textContent || '').indexOf('被引用') >= 0;
    window.__nmRefreshRenderPanel();
    setTimeout(function () {
      var el = document.getElementById('nm-related');
      out.after = (el && el.textContent || '').indexOf('被引用') >= 0;
      document.title = JSON.stringify(out);
    }, 1600);
  }, 1200);
});
</script>""",
        budget_ms=9000,
    )
    assert result.get("before") is True, result
    assert result.get("after") is True, result


def test_render_panel_refresh_keeps_table_border_styles(tmp_path):
    """分屏保存局部刷新渲染面板后，表格仍要包在 .nm-table-shell 里。

    表格样式全部挂在 .nm-table-shell 下；以前只在首次加载时包一次，局部刷新
    替换 innerHTML 后外壳丢失，表格就变成没有分隔线的裸表。"""
    ui = _make_project(
        tmp_path,
        "# 表格\n\n| 模型 | 倍率 |\n| --- | --- |\n| 模型甲 | 1x |\n",
        ext=".md",
    )
    page = ui / "a.html"
    original = page.read_text(encoding="utf-8")

    def serve(path, n):
        if not path.endswith("/a.html") or n < 2:
            return None
        return original.replace("模型甲", "模型乙")

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    var rp = document.getElementById('nm-panel-render');
    function probe() {
      var table = rp.querySelector('table');
      var th = rp.querySelector('table th');
      return {
        wrapped: !!(table && table.closest('.nm-table-shell')),
        shells: rp.querySelectorAll('.nm-table-shell').length,
        border: th ? getComputedStyle(th).borderBottomStyle : ''
      };
    }
    var before = probe();
    out.beforeWrapped = before.wrapped;
    out.beforeBorder = before.border;
    window.__nmRefreshRenderPanel().then(function () {
      setTimeout(function () {
        var after = probe();
        out.afterWrapped = after.wrapped;
        out.afterBorder = after.border;
        out.afterShells = after.shells;
        out.refreshed = rp.textContent.indexOf('模型乙') >= 0;
        document.title = JSON.stringify(out);
      }, 100);
    });
  }, 1200);
});
</script>""",
        serve_mutator=serve,
        budget_ms=9000,
    )
    assert result["beforeWrapped"] is True, result
    assert result["beforeBorder"] == "solid", result
    assert result["refreshed"] is True, result
    assert result["afterWrapped"] is True, result
    assert result["afterBorder"] == "solid", result
    assert result["afterShells"] == 1, result


def _table_api_handler():
    """Serve the real table_parse/table_serialize implementation in browser tests."""
    def api_handler(handler):
        from notemanager.table_editor import (
            TableError,
            TableNotFound,
            TableUnsupported,
            TableWriteError,
            parse_table_document,
            serialize_table_document,
        )
        length = int(handler.headers.get("Content-Length", "0"))
        raw = handler.rfile.read(length).decode("utf-8") if length else "{}"
        data = json.loads(raw or "{}")
        try:
            if handler.path == "/api/table_parse":
                try:
                    result = parse_table_document(
                        str(data.get("content", "")),
                        int(data.get("line", 0)),
                        str(data.get("ext", "")),
                    )
                    resp = {"ok": True, **result}
                except TableUnsupported as exc:
                    resp = {"ok": False, "status": "unsupported", "error": str(exc)}
                except TableNotFound as exc:
                    resp = {"ok": False, "status": "not_found", "error": str(exc)}
                except (TableError, TypeError, ValueError) as exc:
                    resp = {"ok": False, "status": "error", "error": str(exc)}
            elif handler.path == "/api/table_serialize":
                payload = data.get("document") if isinstance(data, dict) and isinstance(data.get("document"), dict) else data
                try:
                    resp = {"ok": True, **serialize_table_document(payload)}
                except TableWriteError as exc:
                    resp = {"ok": False, "error": str(exc), "issues": exc.issues}
                except (TableError, TypeError, ValueError) as exc:
                    resp = {"ok": False, "error": str(exc)}
            else:
                resp = {"ok": False, "error": "unexpected path"}
        except Exception as exc:
            resp = {"ok": False, "error": str(exc)}
        payload = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        handler.wfile.write(payload)
    return api_handler


def test_table_editor_rich_markdown_preserves_cell_newlines(tmp_path):
    """Tiptap/ProseMirror 表格编辑器加载 Markdown 多行格子并写回 <br>。"""
    ui = _make_project(
        tmp_path,
        "# T\n\n| A | B |\n| --- | --- |\n| 第一行<br>第二行 | x |\n",
        ext=".md",
    )
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        cm.setCursor({line: 4, ch: 2});
        document.getElementById('nm-source-table').click();
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); return; }
      setTimeout(function () {
        try {
          var root = document.querySelector('.nm-table-rich-content');
          out.hasEditor = !!root && !!root.querySelector('table');
          var cells = root ? Array.from(root.querySelectorAll('th, td')) : [];
          out.cells = cells.length;
          var multi = cells.find(function (c) { return c.textContent.indexOf('第一行') >= 0; });
          out.multiParagraphs = multi ? multi.querySelectorAll('p').length : 0;
          var controller = window.__nmTableController;
          var textPos = null;
          if (controller) {
            controller._editor.state.doc.descendants(function (node, pos) {
              if (textPos === null && node.isText && node.text.indexOf('第一行') >= 0) textPos = pos;
            });
            if (textPos !== null) {
              controller._editor.chain().focus()
                .setTextSelection(textPos + 3)
                .insertContent('X')
                .run();
            }
          }
          out.foundText = textPos !== null;
          document.getElementById('nm-table-apply').click();
          setTimeout(function () {
            out.source = window.__nmCM ? window.__nmCM.getValue() : '';
            out.keptBreak = out.source.indexOf('第一行X<br>第二行') >= 0;
            document.title = JSON.stringify(out);
          }, 700);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 500);
    }, 400);
  }, 900);
});
</script>""",
        api_handler=_table_api_handler(),
        budget_ms=9000,
    )
    assert result.get("error") is None, result
    assert result["hasEditor"] is True, result
    assert result["cells"] == 4, result
    assert result["multiParagraphs"] == 2, result
    assert result["foundText"] is True, result
    assert result["keptBreak"] is True, result


def test_table_editor_merges_cells_in_rst_grid(tmp_path):
    """reST grid 表格在图形编辑器里合并单元格后，写回带跨列的 grid table。"""
    ui = _make_project(
        tmp_path,
        "Title\n=====\n\n+---+---+\n| A | B |\n+===+===+\n| 1 | 2 |\n+---+---+\n",
        ext=".rst",
    )
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        cm.setCursor({line: 6, ch: 2});
        document.getElementById('nm-source-table').click();
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); return; }
      setTimeout(function () {
        try {
          var controller = window.__nmTableController;
          var bodyPos = null;
          if (controller) {
            controller._editor.state.doc.descendants(function (node, pos) {
              if (bodyPos === null && node.isText && node.text === '1') bodyPos = pos;
            });
            if (bodyPos !== null) {
              controller._editor.chain().focus().setTextSelection(bodyPos).run();
            }
          }
          out.foundBody = bodyPos !== null;
          var btn = document.querySelector('[data-table-act="merge"]');
          out.hasMerge = !!btn && btn.style.display !== 'none';
          if (btn) btn.click();
          setTimeout(function () {
            try {
              var afterDoc = controller.getDocument();
              var mergedCell = afterDoc.cells.find(function (c) { return c.row === 1 && c.col === 0; });
              out.mergedSpan = mergedCell ? mergedCell.col_span : 0;
            } catch (e) { out.docError = String(e); }
            document.getElementById('nm-table-apply').click();
            setTimeout(function () {
              var src = window.__nmCM ? window.__nmCM.getValue() : '';
              out.source = src;
              out.formatChanged = src.indexOf('+=====') >= 0;
              document.title = JSON.stringify(out);
            }, 700);
          }, 200);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 500);
    }, 400);
  }, 900);
});
</script>""",
        api_handler=_table_api_handler(),
        budget_ms=9000,
    )
    assert result.get("error") is None, result
    assert result["foundBody"] is True, result
    assert result["hasMerge"] is True, result
    assert result["mergedSpan"] == 2, result
    assert result["formatChanged"] is True, result


def test_table_editor_unsupported_table_falls_back_to_source(tmp_path):
    """list-table 等暂不支持的表格不插入新表，留在源码编辑并提示。"""
    source = (
        "Title\n=====\n\n.. list-table:: 示例\n"
        "   :header-rows: 1\n\n   * - A\n     - B\n   * - 1\n     - 2\n"
    )
    ui = _make_project(tmp_path, source, ext=".rst")
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        out.before = cm.getValue();
        cm.setCursor({line: 5, ch: 3});
        document.getElementById('nm-source-table').click();
        setTimeout(function () {
          out.overlay = !!document.querySelector('.nm-table-overlay');
          out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
          out.after = window.__nmCM.getValue();
          out.same = out.before === out.after;
          document.title = JSON.stringify(out);
        }, 500);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 400);
  }, 900);
});
</script>""",
        api_handler=_table_api_handler(),
        budget_ms=9000,
    )
    assert result.get("error") is None, result
    assert result["overlay"] is False, result
    assert result["same"] is True, result
    assert "list-table" in result["status"], result
    assert "暂不支持" in result["status"], result


def test_table_editor_delete_limits_and_markdown_header_guard(tmp_path):
    """Markdown 表头不可删除；最后一行/最后一列继续删除时被拦住并提示。"""
    ui = _make_project(
        tmp_path,
        "# T\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
        ext=".md",
    )
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        cm.setCursor({line: 4, ch: 2});
        document.getElementById('nm-source-table').click();
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); return; }
      setTimeout(function () {
        try {
          var controller = window.__nmTableController;
          var headerCb = document.getElementById('nm-table-header');
          var status = document.getElementById('nm-table-status');
          out.headerDisabled = headerCb.disabled && headerCb.checked;
          function selectText(txt) {
            var pos = null;
            controller._editor.state.doc.descendants(function (node, p) {
              if (pos === null && node.isText && node.text === txt) pos = p;
            });
            if (pos !== null) controller._editor.chain().focus().setTextSelection(pos).run();
          }
          function snap() {
            var doc = controller.getDocument();
            return {rows: doc.n_rows, cols: doc.n_cols, header: doc.header_rows};
          }
          var delRow = document.querySelector('[data-table-act="del-row"]');
          var delCol = document.querySelector('[data-table-act="del-col"]');
          var addRow = document.querySelector('[data-table-act="add-row"]');
          var addCol = document.querySelector('[data-table-act="add-col"]');
          selectText('A');
          delRow.click();
          out.afterHeaderDelete = snap();
          out.headerDeleteStatus = status.textContent;
          selectText('1');
          delRow.click();
          out.afterBodyDelete = snap();
          delRow.click();
          out.afterLastRowDelete = snap();
          out.lastRowStatus = status.textContent;
          addRow.click();
          out.afterAddRow = snap();
          selectText('A');
          delCol.click();
          out.afterFirstColDelete = snap();
          delCol.click();
          out.afterLastColDelete = snap();
          out.lastColStatus = status.textContent;
          addCol.click();
          out.afterAddCol = snap();
          document.title = JSON.stringify(out);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 500);
    }, 400);
  }, 900);
});
</script>""",
        api_handler=_table_api_handler(),
        budget_ms=9000,
    )
    assert result.get("error") is None, result
    assert result["headerDisabled"] is True, result
    assert result["afterHeaderDelete"] == {"rows": 2, "cols": 2, "header": 1}, result
    assert "不能删除表头行" in result["headerDeleteStatus"], result
    assert result["afterBodyDelete"] == {"rows": 1, "cols": 2, "header": 1}, result
    assert result["afterLastRowDelete"] == {"rows": 1, "cols": 2, "header": 1}, result
    assert "至少保留一行" in result["lastRowStatus"], result
    assert result["afterAddRow"]["rows"] == 2, result
    assert result["afterFirstColDelete"] == {"rows": 2, "cols": 1, "header": 1}, result
    assert result["afterLastColDelete"] == {"rows": 2, "cols": 1, "header": 1}, result
    assert "至少保留一列" in result["lastColStatus"], result
    assert result["afterAddCol"]["cols"] == 2, result


def test_table_editor_toggle_rst_header_and_readonly_blocks(tmp_path):
    """reST 表头可切换；块级单元格只读、拒绝输入事件，写回仍保留原文。"""
    source = (
        "Title\n=====\n\n"
        "+---------------+-----------+\n"
        "| first para    | **bold**  |\n"
        "|               | second    |\n"
        "| second para   |           |\n"
        "+===============+===========+\n"
        "| x             | y         |\n"
        "+---------------+-----------+\n"
    )
    ui = _make_project(tmp_path, source, ext=".rst")
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var out = {};
      try {
        var cm = window.__nmCM;
        cm.setCursor({line: 4, ch: 2});
        document.getElementById('nm-source-table').click();
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); return; }
      setTimeout(function () {
        try {
          var controller = window.__nmTableController;
          var ro = document.querySelectorAll('.nm-table-rich-content [data-nm-readonly="true"]');
          out.readonlyCount = ro.length;
          out.blockText = ro.length ? ro[0].textContent : '';
          if (ro.length) {
            var p = ro[0].querySelector('p') || ro[0];
            var before = new Event('beforeinput', {bubbles: true, cancelable: true});
            Object.defineProperty(before, 'inputType', {value: 'insertText'});
            p.dispatchEvent(before);
            out.blockedBeforeInput = before.defaultPrevented;
            var key = new KeyboardEvent('keydown', {key: 'a', bubbles: true, cancelable: true});
            p.dispatchEvent(key);
            out.blockedKey = key.defaultPrevented;
            var paste = new Event('paste', {bubbles: true, cancelable: true});
            p.dispatchEvent(paste);
            out.blockedPaste = paste.defaultPrevented;
          }
          var headerCb = document.getElementById('nm-table-header');
          out.headerBefore = controller.getDocument().header_rows;
          headerCb.checked = false;
          headerCb.dispatchEvent(new Event('change', {bubbles: true}));
          out.headerOff = controller.getDocument().header_rows;
          headerCb.checked = true;
          headerCb.dispatchEvent(new Event('change', {bubbles: true}));
          out.headerOn = controller.getDocument().header_rows;
          headerCb.checked = false;
          headerCb.dispatchEvent(new Event('change', {bubbles: true}));
          out.headerFinal = controller.getDocument().header_rows;
          out.checkedAfter = headerCb.checked;
          document.getElementById('nm-table-apply').click();
          setTimeout(function () {
            var src = window.__nmCM ? window.__nmCM.getValue() : '';
            out.source = src;
            out.noHeaderBorder = src.indexOf('+===+') < 0;
            out.keptBlocks = src.indexOf('first para') >= 0 && src.indexOf('second para') >= 0;
            document.title = JSON.stringify(out);
          }, 700);
        } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
      }, 500);
    }, 400);
  }, 900);
});
</script>""",
        api_handler=_table_api_handler(),
        budget_ms=9000,
    )
    assert result.get("error") is None, result
    assert result["readonlyCount"] == 1, result
    assert "first para" in result["blockText"] and "second para" in result["blockText"], result
    assert result["blockedBeforeInput"] is True, result
    assert result["blockedKey"] is True, result
    assert result["blockedPaste"] is True, result
    assert result["headerBefore"] == 1, result
    assert result["headerOff"] == 0, result
    assert result["headerOn"] == 1, result
    assert result["headerFinal"] == 0, result
    assert result["checkedAfter"] is False, result
    assert result["noHeaderBorder"] is True, result
    assert result["keptBlocks"] is True, result


def test_window_title_starts_with_client_id(tmp_path):
    ui = _make_project(tmp_path, "# 标题甲\n\n正文\n")
    page = ui / "a.html"
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    out.title = document.title;
    out.id = window.NM_CLIENT_ID || '';
    window.nmSetPageTitle('标题乙');
    out.changed = document.title;
    document.title = JSON.stringify(out);
  }, 900);
});
</script>""",
        budget_ms=6000,
    )
    assert result["id"].startswith("nm-"), result
    assert result["title"].startswith("nmr: " + result["id"]), result
    assert "标题甲" in result["title"], result
    assert result["changed"].startswith("nmr: " + result["id"]), result
    assert result["changed"].endswith("标题乙"), result


def test_split_save_refreshes_render_panel_locally(tmp_path):
    """分屏编辑中保存（:w，stay 模式）触发 rebuild 后，build_complete 不再
    被静默吞掉：__nmRefreshRenderPanel 局部刷新渲染面板——替换内容、
    保持滚动、重跑 mermaid/KaTeX 前端增强、更新标题，并通过
    nm-render-refreshed 事件让编辑器状态栏反馈结果；不整页 reload。"""
    filler = "\n".join(f"段落 {i} 填充内容，用于撑出可滚动的渲染面板。" for i in range(90))
    ui = _make_project(
        tmp_path,
        "# Title\n\n保存前正文\n\n```mermaid\ngraph TD\n  A-->B\n```\n\n"
        f"$x^2$ 公式\n\n{filler}\n",
    )
    page = ui / "a.html"
    original = page.read_text(encoding="utf-8")

    def serve(path, n):
        if not path.endswith("/a.html") or n < 2:
            return None
        # 模拟保存+rebuild 完成后的新产物：新标题、新正文、新 mermaid、新公式
        mutated = original
        mutated = mutated.replace("<title>", "<title>v2 ", 1)
        mutated = mutated.replace(
            '<div id="nm-sidebar-toc" class="nm-sidebar-toc">',
            '<div id="nm-sidebar-toc" class="nm-sidebar-toc"><div>NEW-TOC</div>',
            1,
        )
        mutated = mutated.replace("保存前正文", "REFRESHED-CONTENT")
        mutated = mutated.replace("A-->B", "C-->D")
        mutated = mutated.replace("$x^2$", "$y^2$")
        return mutated

    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    var rp = document.getElementById('nm-panel-render');
    window.nmSetSplit(true);
    setTimeout(function () {
      rp.scrollTop = 120;
      // 短文档滚动可能被 clamp，记录实际值再对比刷新前后
      out.scrollSet = Math.round(rp.scrollTop);
      out.before = rp.textContent.indexOf('REFRESHED') >= 0;
      var p = window.__nmRefreshRenderPanel();
      setTimeout(function () {
        out.after = rp.textContent.indexOf('REFRESHED') >= 0;
        out.scroll = Math.round(rp.scrollTop);
        out.mermaidSvg = !!rp.querySelector('pre.mermaid svg');
        out.katexHtml = !!rp.querySelector('.katex');
        out.katexY = rp.textContent.indexOf('y') >= 0;
        out.titleAfter = document.title;
        out.toc = ((document.getElementById('nm-sidebar-toc') || {}).textContent || '')
            .indexOf('NEW-TOC') >= 0;
        out.status = (document.getElementById('nm-source-status') || {}).textContent;
        // 内嵌源码也要换新：quickfix 记录按行内容重定位读它，不换会让保存后的记录错位
        out.srcJsonAfter = ((document.getElementById('nm-source-json') || {}).textContent || '').indexOf('REFRESHED-CONTENT') >= 0;
        out.promiseResolved = p && typeof p.then === 'function';
        // 竞态防护回归：对已渲染好的面板再次调用增强入口（重复触发场景），
        // 不得把已生成的 svg 当源码重新解析出错误框。
        try { window.__nmEnhanceRenderPanel(rp); } catch (e) {}
        setTimeout(function () {
          out.mermaidErrs = rp.querySelectorAll('.nmMermaidError').length;
          out.mermaidSvgStill = !!rp.querySelector('pre.mermaid svg');
          document.title = JSON.stringify(out);
        }, 700);
      }, 1800);
    }, 500);
  }, 1400);
});
</script>""",
        serve_mutator=serve,
    )
    assert result["before"] is False, result
    assert result["after"] is True, result
    assert result["srcJsonAfter"], result   # 内嵌源码随派生产物换新，quickfix 重定位才准
    assert result["scroll"] == result["scrollSet"], result
    assert result["scrollSet"] > 0, result
    assert result["mermaidSvg"] is True, result
    assert result["mermaidErrs"] == 0, result
    assert result["mermaidSvgStill"] is True, result
    assert result["katexHtml"] is True, result
    assert result["katexY"] is True, result
    assert "v2" in result["titleAfter"], result
    assert result["toc"] is True, result
    # 非保存触发的局部刷新不写“已保存/已同步”，避免后台更新被误报成当前页状态。
    assert result["status"] == "", result


# ---------------------------------------------------------------------------
# CDP (Chrome DevTools Protocol) 精简客户端：virtual-time 会挂死 SSE 长连接，
# SSE build_complete 钩子的真链路测试需要真实时钟 + 完全可控时序。
class _CdpWs:
    def __init__(self, host: str, port: int, path: str):
        import base64
        import os
        import socket as sock_mod

        self._sock = sock_mod.create_connection((host, port), timeout=15)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self._sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RuntimeError("websocket upgrade failed")
            buf += chunk
        self._buf = b""

    def _fill(self, timeout: float) -> None:
        self._sock.settimeout(timeout)
        chunk = self._sock.recv(4096)
        if not chunk:
            raise RuntimeError("cdp socket closed")
        self._buf += chunk

    def _recv_frame(self, timeout: float = 15):
        import struct as st_mod

        while len(self._buf) < 2:
            self._fill(timeout)
        b1, b2 = self._buf[0], self._buf[1]
        opcode = b1 & 0x0F
        ln = b2 & 0x7F
        idx = 2
        if ln == 126:
            while len(self._buf) < 4:
                self._fill(timeout)
            ln = st_mod.unpack(">H", self._buf[2:4])[0]
            idx = 4
        elif ln == 127:
            while len(self._buf) < 10:
                self._fill(timeout)
            ln = st_mod.unpack(">Q", self._buf[2:10])[0]
            idx = 10
        while len(self._buf) < idx + ln:
            self._fill(timeout)
        payload = self._buf[idx: idx + ln]
        self._buf = self._buf[idx + ln:]
        return opcode, payload

    def send_text(self, text: str) -> None:
        import os
        import struct as st_mod

        payload = text.encode()
        mask = os.urandom(4)
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += st_mod.pack(">H", n)
        else:
            header.append(0x80 | 127)
            header += st_mod.pack(">Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(header) + mask + masked)

    def next_message(self, timeout: float = 15) -> dict:
        import json as js_mod

        opcode, payload = self._recv_frame(timeout)
        while opcode != 1:
            opcode, payload = self._recv_frame(timeout)
        return js_mod.loads(payload.decode())

    def call(self, msg_id: int, method: str, params: dict | None = None) -> dict:
        import json as js_mod

        self.send_text(js_mod.dumps({"id": msg_id, "method": method, "params": params or {}}))
        while True:
            m = self.next_message()
            if m.get("id") == msg_id:
                if "error" in m:
                    raise RuntimeError(m["error"].get("message", str(m["error"])))
                return m.get("result", {})

    def wait_event(self, name: str, timeout: float = 30) -> dict:
        while True:
            m = self.next_message(timeout)
            if m.get("method") == name:
                return m.get("params", {})

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass


def _launch_cdp_chromium(extra_port: int) -> tuple:
    import random

    proc = subprocess.Popen(
        [
            CHROMIUM,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--window-size=1400,1000",
            f"--remote-debugging-port={extra_port}",
            f"--user-data-dir=/tmp/nm-cdp-test-{random.randint(1000, 9999)}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc


def _cdp_page_ws(proc_port: int) -> _CdpWs:
    import json as js_mod
    import time as time_mod
    import urllib.request as ur_mod

    for _ in range(40):
        time_mod.sleep(0.25)
        try:
            pages = js_mod.load(ur_mod.urlopen(f"http://127.0.0.1:{proc_port}/json", timeout=2))
            pages = [t for t in pages if t.get("type") == "page"]
            if pages:
                ws_url = pages[0]["webSocketDebuggerUrl"]
                rest = ws_url.split("ws://", 1)[1]
                hostport, _, wspath = rest.partition("/")
                host, _, port = hostport.partition(":")
                return _CdpWs(host, int(port), "/" + wspath)
        except Exception:
            continue
    raise RuntimeError("cdp page target not found")


def test_split_sse_build_complete_refreshes_render_panel(tmp_path):
    """真链路：分屏 + 保存抑制窗口内 SSE build_complete 到达 → 局部刷新
    渲染面板而不是吞掉事件。SSE 长连接会挂死 virtual-time 时钟，
    此测试用 CDP 真实时钟驱动：服务器挂住事件流直到页面就绪再推送。"""
    import random
    import threading as th_mod
    import time as time_mod

    filler = "\n".join(f"段落 {i} 填充内容。" for i in range(30))
    ui = _make_project(tmp_path, "# Title\n\n保存前正文\n\n" + filler + "\n")
    page = ui / "a.html"
    original = page.read_text(encoding="utf-8")
    trigger = th_mod.Event()
    a_counts: dict[str, int] = {}

    class SseHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(page.parent), **kwargs)

        def translate_path(self, path):
            # 产物页只服务于 /p/0/ 前缀（同 _run_browser）
            if path.startswith("/p/0/"):
                path = path[len("/p/0" ):]
            return super().translate_path(path)

        def do_GET(self):
            if self.path.startswith("/api/ws"):
                from notemanager.web import ws_accept_handshake, ws_encode_event, ws_read_frame
                if not ws_accept_handshake(self):
                    return
                # 挂住直到页面 probe 就绪，再推送一次 build_complete，保持连接。
                trigger.wait(timeout=20)
                try:
                    self.wfile.write(ws_encode_event("build_complete", {"project": 0}))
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
                    mutated = original.replace("保存前正文", "REFRESHED-CONTENT")
                    data = mutated.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
            super().do_GET()

        def log_message(self, format, *args):  # noqa: A002
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SseHandler)
    st = threading.Thread(target=server.serve_forever, daemon=True)
    st.start()
    port = random.randint(21000, 39000)
    proc = _launch_cdp_chromium(port)
    ws = None
    try:
        ws = _cdp_page_ws(port)
        ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{server.server_port}/p/0/a.html"})
        ws.wait_event("Page.loadEventFired", timeout=30)
        time_mod.sleep(1.0)
        probe = """(function () {
          return new Promise(function (resolve) {
            var rp = document.getElementById('nm-panel-render');
            window.nmSetSplit(true);
            window.__nmSuppressBuildReload = true;
            fetch('/nm-trigger').catch(function () {});
            var t0 = Date.now();
            (function poll() {
              if (rp.textContent.indexOf('REFRESHED') >= 0) {
                resolve(JSON.stringify({refreshed: true, splitOn: true}));
                return;
              }
              if (Date.now() - t0 > 8000) {
                resolve(JSON.stringify({refreshed: false, head: rp.textContent.slice(0, 60)}));
                return;
              }
              setTimeout(poll, 200);
            })();
          });
        })()"""
        r = ws.call(3, "Runtime.evaluate", {
            "expression": probe, "awaitPromise": True, "returnByValue": True})
        value = r.get("result", {}).get("value")
        assert value, r
        out = json.loads(value)
        assert out["refreshed"] is True, out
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
        st.join(timeout=2)


def test_mermaid_editor_w_stays_open_and_hints_case(tmp_path):
    """:w 只应用到源文件、留在编辑框（以前等于 :wq 退出）；打开时不全选（vim 下 c/d 会动整段）；
    “Flowchart”这种大小写错误给出人话提示而不是 mermaid 的 “No diagram type detected”。"""
    ui = _make_project(tmp_path, "# t\n\n```mermaid\nflowchart TD\n  A --> B\n```\n")
    script = """<script>
var steps = [];
function T(s) { steps.push(s); document.title = JSON.stringify({steps: steps}); }
window.onerror = function (m) { T('ERR ' + m); };
window.addEventListener('load', function () { setTimeout(function () {
  var cm = window.__nmCM; cm.setOption('keyMap', 'vim');
  document.querySelector('.nm-tab[data-tab="source"]').click();
  setTimeout(function () {
    cm.setCursor({line: 3, ch: 2});
    document.getElementById('nm-source-object').click();
    setTimeout(function () {
      var mcm = document.querySelector('.nm-mermaid-dialog .CodeMirror').CodeMirror;
      T('select ' + mcm.somethingSelected() + ' line ' + mcm.getCursor().line);
      mcm.setValue('Flowchart TD\\n  A --> B');
      setTimeout(function () {
        T('hint ' + document.getElementById('nm-mermaid-error').textContent);
        CodeMirror.Vim.handleEx(mcm, 'w');
        setTimeout(function () {
          T('open ' + !!document.querySelector('.nm-mermaid-dialog'));
          T('src ' + (cm.getValue().indexOf('```mermaid\\nFlowchart TD') >= 0));
          CodeMirror.Vim.handleEx(mcm, 'wq');
          setTimeout(function () { T('closed ' + !document.querySelector('.nm-mermaid-dialog')); }, 250);
        }, 250);
      }, 900);
    }, 800);
  }, 1000);
}, 800);
});
</script>"""
    steps = _run_browser(ui / "a.html", script, budget_ms=20000)["steps"]
    assert "select false line 0" in steps, steps                       # 不全选，光标在开头
    assert any("区分大小写" in s and "flowchart" in s for s in steps), steps
    assert "open true" in steps and "src true" in steps, steps         # :w 留在编辑框，源文件已更新
    assert "closed true" in steps and not any(s.startswith("ERR") for s in steps), steps


def test_vim_clipboard_register(tmp_path):
    """vim 模式下 "+y 要进系统剪贴板（CodeMirror vim 没有 "+ 寄存器，以前只是写进一个没人看的寄存器）。"""
    ui = _make_project(tmp_path, "# T\n\n第一行 alpha\n第二行 beta\n", ext=".md")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM; cm.setOption('keyMap', 'vim');
    window.__copied = [];
    Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
      writeText: function (t) { window.__copied.push(t); return Promise.resolve(); },
      readText: function () { return Promise.resolve(''); }
    }});
    cm.setCursor({line: 2, ch: 0});
    CodeMirror.Vim.handleKey(cm, 'V'); CodeMirror.Vim.handleKey(cm, 'j');
    CodeMirror.Vim.handleKey(cm, '"'); CodeMirror.Vim.handleKey(cm, '+'); CodeMirror.Vim.handleKey(cm, 'y');
    out.reg = CodeMirror.Vim.getRegisterController().getRegister('+').toString();
    setTimeout(function () {
      out.copied = window.__copied;
      /* "+p 从镜像里粘回来 */
      cm.setCursor({line: 4, ch: 0});
      CodeMirror.Vim.handleKey(cm, '"'); CodeMirror.Vim.handleKey(cm, '+'); CodeMirror.Vim.handleKey(cm, 'p');
      out.pasted = cm.getLine(5);
      document.title = JSON.stringify(out);
    }, 100);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["reg"] == "第一行 alpha\n第二行 beta\n" and r["copied"] == [r["reg"].rstrip("\n")], r
    assert r["pasted"] in ("第一行 alpha", "第二行 beta"), r


def test_gq_ambiguous_dialog_has_no_keep_choice(tmp_path):
    """歧义选择框里不再有“保持原样”按钮：与原文相同的那个候选标“（与原文相同）”，它就是保持不变。"""
    ui = _make_project(tmp_path, "正文\n\n这是一段带竖线 | 的普通文字，它不是表格。\n", ext=".md")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      cm.setSelection({line: 2, ch: 0}, {line: 2, ch: cm.getLine(2).length});
      cm.getInputField().dispatchEvent(new KeyboardEvent('keydown', {
        key: 'g', code: 'KeyG', ctrlKey: true, altKey: true, bubbles: true, cancelable: true
      }));
      var dialog = document.querySelector('.nm-gq-dialog');
      var out = {dialog: !!dialog, choices: [], sameIdx: -1};
      if (dialog) {
        out.choices = Array.from(dialog.querySelectorAll('.nm-gq-choice')).map(function (b) { return b.textContent; });
        out.sameIdx = out.choices.findIndex(function (t) { return t.indexOf('与原文相同') >= 0; });
        out.hasKeep = out.choices.some(function (t) { return /保持/.test(t); });
      }
      document.title = JSON.stringify(out);
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result["dialog"] is True and result["hasKeep"] is False, result
    assert len(result["choices"]) == 2 and result["sameIdx"] >= 0, result


def test_vim_clipboard_register_on_temp_page(tmp_path, monkeypatch):
    """临时页（只读源码视图）里 `"+y 也要进系统剪贴板：寄存器定义原来只在可编辑页加载的 nm-editor.js 里。"""
    import notemanager.daemon as DM
    monkeypatch.setattr(DM, "HOME_NM_DIR", tmp_path / ".NoteManager")
    monkeypatch.setattr(DM, "CONFIG_FILE", tmp_path / ".NoteManager" / "config.json")
    monkeypatch.setattr(DM, "CONFIG_BACKUP_FILE", tmp_path / ".NoteManager" / "config.json.bak")
    (tmp_path / ".NoteManager").mkdir()
    (tmp_path / "r.md").write_text("# 报告\n\n第一行 alpha\n第二行 beta\n", encoding="utf-8")
    d = DM.NoteManagerDaemon()
    url = d._render_temp_view(tmp_path / "r.md")
    page = DM.HOME_NM_DIR / "temp_views" / url.split("/")[-1]
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM;
    cm.setOption('keyMap', 'vim');
    window.__copied = [];
    Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
      writeText: function (t) { window.__copied.push(t); return Promise.resolve(); },
      readText: function () { return Promise.resolve(''); }
    }});
    cm.setCursor({line: 2, ch: 0});
    CodeMirror.Vim.handleKey(cm, 'V'); CodeMirror.Vim.handleKey(cm, 'j');
    CodeMirror.Vim.handleKey(cm, '"'); CodeMirror.Vim.handleKey(cm, '+'); CodeMirror.Vim.handleKey(cm, 'y');
    out.reg = CodeMirror.Vim.getRegisterController().getRegister('+').toString();
    setTimeout(function () { out.copied = window.__copied; document.title = JSON.stringify(out); }, 100);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>"""
    r = _run_browser(page, script, url_path="/temp/")
    assert "error" not in r, r
    assert r["reg"].startswith("第一行 alpha") and r["copied"] and r["copied"][0].startswith("第一行 alpha"), r


def test_gq_preserves_rst_escaped_spaces(tmp_path):
    """RST 的反斜杠空格用于把行内 markup 与普通文字分开，gq 不能吞掉。"""
    source = (
        "标题\n=====\n\n"
        "WebUI也尽量在大部分上下文中支持\\ :ref:`index:冒号命令行`\\ ，"
        "这些命令的设计逻辑和热键类似。\n"
    )
    ui = _make_project(tmp_path, source, ext=".rst")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var cm = window.__nmCM;
    document.getElementById('nm-source-vim').click();
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      try {
        cm.setCursor({line: 4, ch: 0});
        CodeMirror.Vim.handleKey(cm, 'V', 'user');
        CodeMirror.Vim.handleKey(cm, 'g', 'user');
        CodeMirror.Vim.handleKey(cm, 'q', 'user');
        var text = cm.getValue();
        document.title = JSON.stringify({
          hasBeforeRole: text.indexOf('\\\\ :ref:') >= 0,
          hasAfterRole: text.indexOf('\\\\ ，') >= 0
        });
      } catch (e) { document.title = JSON.stringify({error: String(e)}); }
    }, 300);
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["hasBeforeRole"] is True, result
    assert result["hasAfterRole"] is True, result


def test_source_toolbar_command_line_button(tmp_path):
    """源码工具栏提供命令行图标按钮；非 Vim 模式的源码编辑器也能进入统一命令行。"""
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    try {
      document.querySelector('.nm-tab[data-tab="source"]').click();
      setTimeout(function () {
        var btn = document.getElementById('nm-source-cmdline');
        out.present = !!btn;
        out.title = btn ? btn.title : null;
        out.commandIcon = !!(btn && btn.querySelector('svg'));
        out.commandIconWidth = btn && btn.querySelector('svg')
          ? btn.querySelector('svg').getBoundingClientRect().width : 0;
        var save = document.getElementById('nm-source-save');
        out.saveIcon = !!(save && save.querySelector('svg'));
        out.saveBackground = save ? getComputedStyle(save).backgroundColor : '';
        var convert = document.getElementById('nm-source-convert');
        out.convertIcon = !!(convert && convert.querySelector('svg'));
        var format = document.getElementById('nm-source-format');
        out.formatIcon = !!(format && format.querySelector('svg'));
        var settings = document.getElementById('nm-source-settings');
        out.settingsIcon = !!(settings && settings.querySelector('svg'));
        var vimWrap = document.querySelector('.nm-source-vim-wrap');
        out.vimText = vimWrap ? vimWrap.textContent : '';
        if (btn) btn.click();
        setTimeout(function () {
          var box = document.querySelector('.nm-cmd-line');
          out.open = !!box && !box.hidden;
          out.focused = !!(box && document.activeElement === box.querySelector('.nm-cmd-input'));
          document.title = JSON.stringify(out);
        }, 250);
      }, 250);
    } catch (e) { document.title = JSON.stringify({error: String(e)}); }
  }, 900);
});
</script>""",
    )
    assert result.get("error") is None, result
    assert result["present"] is True, result
    assert "命令行" in result["title"], result
    assert result["commandIcon"] is True, result
    assert result["commandIconWidth"] > 0, result
    assert result["saveIcon"] is True, result
    assert result["saveBackground"] == "rgb(61, 68, 81)", result
    assert result["convertIcon"] is True, result
    assert result["formatIcon"] is True, result
    assert result["settingsIcon"] is True, result
    assert "Vim 模式" in result["vimText"], result
    assert result["open"] is True, result
    assert result["focused"] is True, result


def test_temp_page_editor_saves_through_temp_api(tmp_path):
    source = tmp_path / "outside.md"
    source.write_text("# Outside\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    url = daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / url.rsplit("/", 1)[-1]
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      try {
        var cm = window.__nmCM;
        out.readOnly = cm ? cm.getOption('readOnly') : null;
        out.saveButton = !!document.getElementById('nm-source-save');
        out.projectOnly = ['nm-source-new', 'nm-source-import', 'nm-source-delete'].filter(function (id) {
          return !!document.getElementById(id);
        });
        var realFetch = window.fetch;
        window.fetch = function (url, opts) {
          if (url === '/api/save_temp_source') {
            out.url = url;
            out.body = JSON.parse(opts.body);
            return Promise.resolve({ ok: true, json: function () {
              return Promise.resolve({ ok: true, globals_pending: false, temp: true });
            }});
          }
          return realFetch.apply(this, arguments);
        };
        cm.setValue('# Outside\\n\\nchanged');
        document.getElementById('nm-source-save').click();
        setTimeout(function () {
          out.dirty = window.__nmDirty;
          out.status = (document.getElementById('nm-source-status') || {}).textContent || '';
          document.title = JSON.stringify(out);
        }, 300);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 350);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 700); });
</script>""",
        url_path="/temp/",
    )
    assert result.get("error") is None, result
    assert result["readOnly"] is False, result
    assert result["saveButton"] is True, result
    assert result["projectOnly"] == [], result
    assert result["url"] == "/api/save_temp_source", result
    assert result["body"]["temp_key"] and result["body"]["content"].endswith("changed\n"), result
    assert result["dirty"] is False, result


def test_temp_page_ctrl_k_opens_command_palette(tmp_path):
    source = tmp_path / "outside.md"
    source.write_text("# Outside\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    url = daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / url.rsplit("/", 1)[-1]
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var ev = new KeyboardEvent('keydown', {
      key: 'k', code: 'KeyK', ctrlKey: true, bubbles: true, cancelable: true
    });
    document.dispatchEvent(ev);
    var overlay = document.querySelector('.nm-cmd-overlay');
    out.prevented = ev.defaultPrevented;
    out.overlay = !!overlay && !overlay.hidden;
    out.bodyOpen = document.body.classList.contains('nm-cmd-open');
    out.text = overlay ? overlay.textContent : '';
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>""",
        url_path="/temp/",
    )
    assert result.get("error") is None, result
    assert result["prevented"] is True, result
    assert result["overlay"] is True and result["bodyOpen"] is True, result
    assert "所有临时页面" in result["text"], result


def test_temp_page_q_closes_window(tmp_path):
    source = tmp_path / "outside.md"
    source.write_text("# Outside\n\nbody\n", encoding="utf-8")
    daemon = NoteManagerDaemon()
    daemon.get_temp_view_dir = lambda: tmp_path / "temp_views"
    url = daemon._render_temp_view(source)
    page = daemon.get_temp_view_dir() / url.rsplit("/", 1)[-1]
    result = _run_browser(
        page,
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var called = false;
    window.close = function () { called = true; };
    Object.defineProperty(window, 'closed', { configurable: true, get: function () { return true; } });
    window.NmEx.run('render', 'q');
    out.called = called;
    out.closed = window.closed;
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>""",
        url_path="/temp/",
    )
    assert result.get("error") is None, result
    assert result["called"] is True and result["closed"] is True, result
