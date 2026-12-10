import tempfile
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


def test_block_facts_after_mermaid_keep_source_lines_and_do_not_overflow():
    """mermaid 转换把一个块变成多行 raw 文本，docutils 的行号是按转换后文本算的：
    块事实必须映射回原源码行，且不能越界（曾把含 mermaid 的文档渲染成 IndexError）。"""
    from pathlib import Path
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project
    src = ("T\n=\n\n段落一。\n\n.. code-block:: mermaid\n\n  flowchart TD\n  A --> B\n  B --> C\n\n"
           "段落二。\n\n段落三。\n\n.. code-block:: mermaid\n\n  pie\n  \"a\": 1\n")
    ui = _make_project(Path(tempfile.mkdtemp()), src, ext=".rst")
    diag = (ui / "_diag" / "a.txt").read_text(encoding="utf-8")
    assert "a.rst:12:1: info: 块 12 paragraph" in diag and "a.rst:14:1: info: 块 14 paragraph" in diag, diag
    assert "a.rst:16:1: info: 块 16 raw" in diag, diag   # 最后一个块没有结束行
    assert "没能渲染" not in (ui / "a.html").read_text(encoding="utf-8")


def test_rst_mermaid_body_with_a_tab_indented_line_stays_whole():
    """代码体里混一行 Tab 缩进：以前被当成缩进 0、块到那里结束，图被截掉半截（object 编辑器
    看着正常，页面报 Mermaid 运行错误）。"""
    import html as _html
    import re
    src = ("T\n=\n\n.. code-block:: mermaid\n\n   classDiagram\n        class 用户 { }\n"
           "\tclass ollama-cli { }\n        ollama-cli ..> 大模型服务器\n\n后面。\n")
    result = render_rst(src, "x.rst")
    m = re.search(r'<pre class="mermaid"[^>]*>(.*?)</pre>', result["body"], re.S)
    body = _html.unescape(m.group(1)).strip() if m else ""
    assert [l.strip() for l in body.splitlines()] == ["classDiagram", "class 用户 { }", "class ollama-cli { }", "ollama-cli ..> 大模型服务器"], body
    assert "ollama-cli" not in result["body"].replace(m.group(0), ""), "后半截掉成了正文"


def test_entities_in_body_survive_section_numbering():
    """章节编号/目录编号的 HTMLParser 以前用 convert_charrefs，把 &lt; 解码成 "<" 再原样写回：
    mermaid 里的 <<注解>> 被浏览器当成标签，textContent 里变成 <>，页面报 Mermaid 解析错误。"""
    import html as _html
    import re
    src = ("T\n=\n\n.. code-block:: mermaid\n\n   classDiagram\n   class ollama {\n     <<ollama这个程序>>\n   }\n\n"
           "小节\n-----\n\n正文 a<b 与 &amp; 。\n")
    result = render_rst(src, "x.rst")
    m = re.search(r'<pre class="mermaid"[^>]*>(.*?)</pre>', result["body"], re.S)
    assert _html.unescape(m.group(1)).count("<<ollama这个程序>>") == 1, m.group(1)
    assert "&lt;&lt;ollama这个程序&gt;&gt;" in result["body"] and "a&lt;b" in result["body"], result["body"][-300:]


def test_class_diagram_notes_get_their_own_color(tmp_path):
    """类图里的 note 被 mermaid 10 画成和类节点一样的框：页面 CSS 单独上色（便签黄 + 虚线边）。"""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_browser_editor_smoke import _make_project, _run_browser
    ui = _make_project(tmp_path, "# T\n\n```mermaid\nclassDiagram\n  note \"说明\"\n  class 用户 { }\n```\n", ext=".md")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var notes = Array.from(document.querySelectorAll('pre.mermaid svg g.node')).filter(function (g) { return /note/.test(g.id); });
    var cls = Array.from(document.querySelectorAll('pre.mermaid svg g.node')).filter(function (g) { return !/note/.test(g.id); });
    out.noteFill = notes.length ? getComputedStyle(notes[0].querySelector(':scope > rect')).fill : null;
    out.classFill = cls.length ? getComputedStyle(cls[0].querySelector(':scope > rect')).fill : null;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 2000); });
</script>"""
    r = _run_browser(ui / "a.html", script, budget_ms=12000)
    assert "error" not in r and r["noteFill"] == "rgb(255, 246, 201)" and r["classFill"] != r["noteFill"], r
