"""代码框标题栏（docs/…）：围栏/代码块/字面块都包成带语言名和“复制”按钮的框，复制的是原始文本。"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

SCRIPT = """<script>window.addEventListener('load', function(){ setTimeout(function(){ var out={}; try {
  var blocks = Array.from(document.querySelectorAll('#nm-panel-render .nm-codeblock'));
  out.n = blocks.length; out.langs = blocks.map(function(b){ return b.querySelector('.nm-codeblock-lang').textContent; });
  window.__copied = []; Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: function(t){ window.__copied.push(t); return Promise.resolve(); }}});
  blocks[0].querySelector('.nm-codeblock-copy').click();
  setTimeout(function(){ out.copied = window.__copied; out.btn = blocks[0].querySelector('.nm-codeblock-copy').textContent;
    out.mermaidWrapped = !!document.querySelector('pre.mermaid .nm-codeblock, .nm-codeblock pre.mermaid'); document.title = JSON.stringify(out); }, 200);
} catch(e) { document.title = JSON.stringify({error: String(e)}); } }, 1500); });</script>"""


def test_markdown_codeblocks_get_bar_and_copy(tmp_path):
    ui = _make_project(tmp_path, "# T\n\n```python\ndef f(): pass\n```\n\n```\nplain\n```\n\n```mermaid\nflowchart TD\n  A --> B\n```\n", ext=".md")
    r = _run_browser(ui / "a.html", SCRIPT, budget_ms=12000)
    assert "error" not in r, r
    assert r["langs"] == ["python", "代码"], r
    assert r["copied"] == ["def f(): pass"] and r["btn"] == "已复制", r
    assert r["mermaidWrapped"] is False, r


def test_rst_code_and_literal_blocks_get_bar(tmp_path):
    ui = _make_project(tmp_path, "T\n=\n\n.. code-block:: python\n\n   def f(): pass\n\n::\n\n   literal 文本\n", ext=".rst")
    r = _run_browser(ui / "a.html", SCRIPT, budget_ms=12000)
    assert "error" not in r, r
    assert r["langs"] == ["python", "文本"] and r["copied"] == ["def f(): pass"], r
