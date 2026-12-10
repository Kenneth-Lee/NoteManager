"""reST 的 ``.. mermaid::`` 指令（sphinxcontrib.mermaid 的写法）和 ``.. code-block:: mermaid`` 同样渲染；
对象编辑器认它、应用时沿用原指令和 :alt:/:caption: 选项行。"""
import html
import re
from pathlib import Path

from notemanager.renderer.rst_renderer import render_rst


def _pre(body: str) -> str:
    m = re.search(r'<pre class="mermaid"[^>]*>(.*?)</pre>', body, re.S)
    return html.unescape(m.group(1)).strip() if m else ""


def test_mermaid_directive_renders_with_options():
    src = "T\n=\n\n.. mermaid::\n\n   :alt: 架构图\n   :caption: 图 1\n\n   flowchart TD\n     A --> B\n   B --> C\n\n后面。\n"
    r = render_rst(src, "x.rst")
    assert not r["warnings"], r["warnings"]
    assert _pre(r["body"]) == "flowchart TD\n  A --> B\nB --> C", _pre(r["body"])
    assert "<p>后面。" in r["body"] and ":alt:" not in r["body"].split('<pre class="mermaid">')[1].split("</pre>")[0]


def test_mermaid_directive_without_blank_after_directive():
    r = render_rst("T\n=\n\n.. mermaid::\n   flowchart TD\n   A --> B\n", "x.rst")
    assert _pre(r["body"]).splitlines() == ["flowchart TD", "A --> B"] and not r["warnings"]


def test_object_editor_keeps_mermaid_directive_and_options(tmp_path):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    src = ("T\n=\n\n.. mermaid::\n\n   :alt: 架构图\n\n   flowchart TD\n     A --> B\n\n后面。\n")
    ui = _make_project(tmp_path, src, ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM; cm.setOption('keyMap', 'vim');
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      try {
        cm.setCursor({line: 6, ch: 4});
        document.getElementById('nm-source-object').click();
        setTimeout(function () {
          try {
            var dlg = document.querySelector('.nm-mermaid-dialog');
            out.open = !!dlg;
            var mcm = dlg && dlg.querySelector('.CodeMirror').CodeMirror;
            out.text = mcm ? mcm.getValue() : null;
            mcm.setValue('flowchart TD\\n  A --> B\\n  B --> C');
            dlg.querySelector('#nm-mermaid-apply').click();
            setTimeout(function () {
              out.src = cm.getValue();
              document.title = JSON.stringify(out);
            }, 300);
          } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
        }, 600);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 800);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 900); });
</script>"""
    r = _run_browser(ui / "a.html", script, budget_ms=12000)
    assert "error" not in r, r
    assert r["open"] and r["text"].splitlines() == ["flowchart TD", "  A --> B"], r
    assert r["src"] == "T\n=\n\n.. mermaid::\n   :alt: 架构图\n\n   flowchart TD\n     A --> B\n     B --> C\n\n后面。", repr(r["src"])   # 指令、选项行、尾随空行都保留
