"""代码块语法高亮：reST 的 code-block/code 与 Markdown 围栏代码都用 Pygments 着色。

页面 CSS 由 template.py 用 Pygments HtmlFormatter 生成，选择器是短类名
（``.highlight .k`` / ``pre.code .k``）；docutils 必须设 ``syntax_highlight="short"``
才与 CSS 对齐，否则 code-block 只有长类名（keyword/name/…），页面上是个黑字块。
"""

from __future__ import annotations

from pathlib import Path

from notemanager.builder import full_build
from notemanager.renderer.md_renderer import render_md
from notemanager.renderer.rst_renderer import render_rst

SAMPLES = {
    "c": "int x = 1;",
    "c++": "int main() { return 0; }",
    "python": "def f(x):\n    return x",
    "rust": "fn main() { let x = 1; }",
    "bash": "echo hi",
}

# 每种语言第一个关键字的 Pygments 短类名：int→kt、def/fn→k、echo→nb
TOKEN = {"c": "kt", "c++": "kt", "python": "k", "rust": "k", "bash": "nb"}


def test_rst_code_block_uses_short_pygments_classes():
    """reST code-block 必须输出短类名；长类名没有对应 CSS，会退化成无色。"""
    for lang, code in SAMPLES.items():
        body = render_rst(f".. code-block:: {lang}\n\n   {code}\n")["body"]
        assert f'<pre class="code {lang} literal-block">' in body, (lang, body)
        assert f'class="{TOKEN[lang]}"' in body, (lang, body)
        assert 'class="keyword"' not in body and 'class="name"' not in body, (lang, body)


def test_rst_code_directive_alias_is_highlighted():
    body = render_rst(".. code:: cpp\n\n   int main() { return 0; }\n")["body"]
    assert '<pre class="code cpp literal-block">' in body
    assert 'class="kt"' in body and 'class="nf"' in body


def test_markdown_fenced_code_is_highlighted():
    for lang, code in SAMPLES.items():
        body = render_md(f"```{lang}\n{code}\n```\n")["body"]
        assert f'data-nm-lang="{lang}"' in body, (lang, body)
        assert f'class="{TOKEN[lang]}"' in body, (lang, body)


def test_built_pages_ship_matching_pygments_css(tmp_path: Path):
    """页面注入的 CSS 必须命中渲染出的类名，否则代码块只是黑字。"""
    root = tmp_path / "project"
    root.mkdir()
    (root / "a.md").write_text(
        "# MD\n\n```c++\nint main() { return 0; }\n```\n", encoding="utf-8")
    (root / "b.rst").write_text(
        "RST\n===\n\n.. code-block:: rust\n\n   fn main() { let x = 1; }\n", encoding="utf-8")
    full_build(root)
    html = root / ".NoteManager" / "html"
    md_page = (html / "a.html").read_text(encoding="utf-8")
    rst_page = (html / "b.html").read_text(encoding="utf-8")

    assert '<div class="highlight" data-nm-lang="c++">' in md_page
    assert ".highlight .kt {" in md_page
    assert '<pre class="code rust literal-block">' in rst_page
    assert 'class="k"' in rst_page
    assert "pre.code .k {" in rst_page
    assert "pre.code .keyword" not in rst_page
