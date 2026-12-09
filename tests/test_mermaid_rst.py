from notemanager.renderer.rst_renderer import render_rst


def test_rst_mermaid_code_block_renders_without_pygments_warning():
    source = (
        "Mermaid\n"
        "=======\n\n"
        ".. code-block:: mermaid\n\n"
        "   flowchart TD\n"
        "       A[开始] --> B{判断}\n"
        "       B -->|是| C[结束]\n"
    )
    result = render_rst(source, "test/rst_test.rst")
    assert not any("Pygments" in warning for warning in result["warnings"])
    assert '<pre class="mermaid">' in result["body"]
    assert "flowchart TD" in result["body"]


def test_rst_literal_block_is_not_parsed_as_mermaid_directive():
    source = """\
Lit
===

Example::

    .. code-block:: mermaid

       flowchart TD
           A --> B
"""
    result = render_rst(source, "literal.rst")
    assert not result["warnings"]
    assert '<pre class="mermaid">' not in result["body"]
    assert ".. code-block:: mermaid" in result["body"]
    assert '<pre class="literal-block">' in result["body"]


def test_rst_mermaid_block_followed_by_paragraph_keeps_blank_separator():
    source = """\
Title
=====

Before.

.. code-block:: mermaid

   flowchart TD
       A --> B

After paragraph.
"""
    result = render_rst(source, "separator.rst")
    assert not result["warnings"]
    assert '<pre class="mermaid">' in result["body"]
    assert "After paragraph." in result["body"]


def test_rst_mermaid_multiline_with_two_space_indent_stays_whole():
    """源码体只缩进 2 格（<3）时，整段图都要进 <pre>：以前塞在一行里，第二行起顶格被 docutils
    当成块结束，<pre> 里混进 system-message、后面几行掉成正文。"""
    import html as _html
    import re
    src = ("T\n=\n\n.. code-block:: mermaid\n\n  flowchart TD\n  A --> B\n  B --> C\n\n后面一段。\n")
    result = render_rst(src, "x.rst")
    assert not any("Explicit markup" in w for w in result["warnings"]), result["warnings"]
    m = re.search(r'<pre class="mermaid"[^>]*>(.*?)</pre>', result["body"], re.S)
    assert m and _html.unescape(m.group(1)).strip() == "flowchart TD\nA --> B\nB --> C", result["body"][:400]
    assert "system-message" not in result["body"] and "<p>后面一段。" in result["body"]
