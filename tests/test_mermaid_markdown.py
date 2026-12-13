from notemanager.renderer.md_renderer import render_md


def test_markdown_gantt_fence_becomes_mermaid_pre():
    source = """\
# Gantt

```mermaid
gantt
    title 项目计划
    dateFormat YYYY-MM-DD
    section 设计
    需求 :a1, 2026-01-01, 7d
    实现 :after a1, 14d
```
"""
    body = render_md(source, "test.md")["body"]
    assert '<pre class="mermaid"' in body
    assert "gantt\n" in body
    assert "<div class=\"highlight\">" not in body


def test_markdown_other_mermaid_types_without_space_are_recognized():
    for kind in ("stateDiagram-v2", "pie", "journey", "mindmap"):
        source = f"# T\n\n```mermaid\n{kind}\n```\n"
        body = render_md(source, "test.md")["body"]
        assert '<pre class="mermaid"' in body, kind

def test_indented_code_before_fenced_blocks_is_not_mislabeled():
    """缩进代码块和围栏代码块都生成 .highlight；不能按顺序把围栏语言错标给缩进块。"""
    source = """\
# T

    plain indented text
    second line

```python
print("hi")
```

```mermaid
graph TD
A-->B
```
"""
    body = render_md(source, "test.md")["body"]
    assert body.count('<pre class="mermaid"') == 1, body
    assert 'plain indented text' in body
    # 缩进块保持无语言；python 围栏被正确标成 python。
    assert '<div class="highlight"><pre><span></span><code>plain indented text' in body, body
    assert 'data-nm-lang="python"' in body, body
    assert '<pre class="mermaid"' in body and 'graph TD' in body
