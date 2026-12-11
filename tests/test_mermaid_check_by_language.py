"""回归：mermaid 块按**围栏语言**认定，不看内容像不像某个图类型。

以前 md 渲染器靠“内容第一个词在关键字白名单里”判断 mermaid，语言写了 mermaid 但图类型写错
（``sflowchart``）时整块静默降级成普通代码块；reST 侧则根本不检查 mermaid。两处修完：
``nmr check`` 能在两种格式里报出笔误，页面会把这种块交给 mermaid 渲染（显示解析错误框）。"""

from pathlib import Path

from notemanager.checker import check_file, check_text
from notemanager.indexer import extract_md_hashtags
from notemanager.renderer.md_renderer import render_md


# ---------------------------------------------------------------- 渲染：语言决定一切

def test_markdown_mermaid_fence_with_unknown_diagram_type_still_renderable():
    body = render_md("# T\n\n```mermaid\nsflowchart LR\n  A --> B\n```\n", "t.md")["body"]
    assert '<pre class="mermaid"' in body
    assert 'class="highlight"' not in body
    assert "sflowchart LR" in body


def test_markdown_plain_fence_keeps_keyword_fallback():
    # 语言名丢失的块（缩进围栏等）仍按内容兜底，普通代码块不受影响
    body = render_md("# T\n\n```\ngraph LR\n```\n\n```python\nprint(1)\n```\n", "t.md")["body"]
    assert body.count('<pre class="mermaid"') == 1
    assert body.count('class="highlight"') == 1


# ---------------------------------------------------------------- nmr check

def test_check_file_rst_reports_mermaid_typo(tmp_path):
    p = tmp_path / "a.rst"
    p.write_text("标题\n====\n\n.. mermaid::\n\n   sflowchart LR\n     A --> B\n", encoding="utf-8")
    diags = check_file(p)
    assert [d for d in diags if "Mermaid" in d.kind], diags
    assert any("No diagram type detected" in d.message for d in diags)
    assert any(d.line == 4 for d in diags)   # 报在指令那一行


def test_check_file_rst_valid_mermaid_and_code_block_form(tmp_path):
    p = tmp_path / "ok.rst"
    p.write_text(
        "标题\n====\n\n.. mermaid::\n\n   flowchart LR\n     A --> B\n\n"
        ".. code-block:: mermaid\n\n   sequenceDiagram\n     A->>B: hi\n",
        encoding="utf-8",
    )
    assert not [d for d in check_file(p) if "Mermaid" in d.kind]


def test_check_file_md_reports_mermaid_typo(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("# T\n\n```mermaid\nsflowchart LR\n  A --> B\n```\n", encoding="utf-8")
    diags = check_file(p)
    assert any("Mermaid" in d.kind and "No diagram type detected" in d.message for d in diags), diags
    assert any(d.line == 3 for d in diags)


def test_check_text_rst_reports_mermaid_typo():
    diags = check_text("标题\n====\n\n.. mermaid::\n\n   sflowchart LR\n", input_format="rst")
    assert any(d.kind == "RST Mermaid" for d in diags), diags


def test_check_mermaid_block_ignores_rst_literal_block():
    # 字面块里演示 mermaid 指令是文字，不是块
    diags = check_text("标题\n====\n\n::\n\n   .. mermaid::\n\n      sflowchart LR\n", input_format="rst")
    assert not [d for d in diags if "Mermaid" in d.kind], diags


# ---------------------------------------------------------------- 临时页标签：代码里的 # 不是标签

def test_hashtags_in_code_are_not_tags():
    src = (
        "# 标题\n\n"
        "```mermaid\nflowchart LR\n  style A fill:#e8f0fe,stroke:#1c2b45\n```\n\n"
        "行内代码 `color: #abcdef` 与正文 #Linux\n"
    )
    assert extract_md_hashtags(src) == ["Linux"]


def test_hashtags_in_tilde_fence_and_yaml_untouched():
    src = "~~~css\na{color:#3f5f8f}\n~~~\n\n正文 #内核\n"
    assert extract_md_hashtags(src) == ["内核"]


def test_render_md_dtags_do_not_include_hex_colors():
    body = render_md("```mermaid\nflowchart LR\n  style A fill:#e8f0fe\n```\n\n正文 #Linux\n", "t.md")
    assert body["dtags"] == ["Linux"]
