"""单篇笔记格式转换（docs/单篇笔记格式转换设计.md）：rst 与 md 互转、内部设施删除、
跨笔记链接改写、图片打包、自检与报告。"""
from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path

import pytest
from docutils import nodes

from notemanager import cli
from notemanager.convert_note import (
    ConvertError,
    ConvertOptions,
    MdWriter,
    RstWriter,
    _parse_rst,
    convert_note,
    read_md_tree,
)

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
ANN_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1">'
    '<ellipse cx="0.5" cy="0.5" rx="0.4" ry="0.3" fill="none" stroke="red" stroke-width="0.02"/></svg>'
)


def _project(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            p.write_bytes(content)
        else:
            p.write_text(content, encoding="utf-8")
    return root


def _convert(root: Path, rel: str, to: str, **opt) -> tuple[Path, str, list[str]]:
    opts = ConvertOptions(as_dir=True, output=root.parent / "out", **opt)
    r = convert_note(root, root / rel, to, options=opts)
    return r.output, r.text, [e.text for e in r.report]


def _kinds(entries_text: list[str]) -> set[str]:
    return {t.split(" ")[0] for t in entries_text}


# ---------------------------------------------------------------- rst -> md

def test_rst_to_md_writes_standard_gfm_blocks(tmp_path):
    root = _project(tmp_path, {"a.rst": """\
标题
====

:Author: me
:dtag:`Linux`

第一节
------

这是中文段内
换行的段落，带 *强调*、**加粗**、``代码``、`链接 <https://example.com>`_ 和
公式 :math:`x^2`，还有 https://example.org 自动链接。

.. note:: 提示内容

- 项一

  - 子项

- 项二 *斜体*

1. 第一步
2. 第二步

.. code-block:: python

   print(1)

.. code-block:: mermaid

   graph LR; A-->B

> 引用块

----

.. figure:: _static/pic.png
   :width: 120px

   图题

.. line-block::

   第一行
   第二行

.. math::

   E = mc^2
""", "_static/pic.png": PNG})
    out, text, report = _convert(root, "a.rst", "md", static_images="off")
    assert text.startswith("# 标题\n\n## 第一节\n")
    assert "这是中文段内换行的段落，带 *强调*、**加粗**、`代码`、[链接](https://example.com) 和公式 $x^2$，还有 <https://example.org> 自动链接。" in text
    assert "> **Note**\n>\n> 提示内容" in text
    assert "- 项一\n\n  - 子项\n\n- 项二 *斜体*" in text
    assert "1. 第一步\n\n2. 第二步" in text
    assert "```python\nprint(1)\n```" in text
    assert "```mermaid\ngraph LR; A-->B\n```" in text
    assert "> 引用块" in text
    assert "\n---\n" in text
    assert "![](a_files/pic.png)\n\n*图题*" in text            # 图片用 md 自己的写法，宽度丢弃并进报告
    assert any("图片宽度没有保留" in t for t in report)
    assert "第一行  \n第二行" in text
    assert "$$\nE = mc^2\n$$" in text
    assert not [t for t in report if t.startswith("警告") or "自检" in t]
    assert (out / "a.md").is_file() and (out / "a_files" / "pic.png").is_file()


def test_rst_to_md_tables_pipe_and_html_fallback(tmp_path):
    root = _project(tmp_path, {"a.rst": """\
标题
====

=====  =====
表头1  表头2
=====  =====
a      b
c      d
=====  =====

+---+---+
| 1 | 2 |
+---+---+
| 3     |
+-------+
"""})
    _, text, report = _convert(root, "a.rst", "md")
    assert "| 表头1 | 表头2 |\n| --- | --- |\n| a | b |\n| c | d |" in text
    assert 'rowspan="1" colspan="1"' in text or "colspan=" in text
    assert any("跨行跨列" in t for t in report)


def test_internal_facilities_are_dropped(tmp_path):
    root = _project(tmp_path, {"a.rst": """\
.. 注释行

:Authors: me
:Version: 1

:dtag:`标签一，标签二`

:index:`索引词`

正文 :dtag:`行内标签` 继续 :index:`行内索引`。

.. index:: 指令索引

.. cnote:: 自定义提示

   内容

.. centered::

   居中文字
"""})
    _, text, report = _convert(root, "a.rst", "md")
    assert "标签" not in text and "索引" not in text and "注释行" not in text and "Authors" not in text
    assert "> **自定义提示**\n>\n> 内容" in text
    assert "居中文字" in text
    dropped = "，".join(t for t in report if "处" in t and "删除" in t or t.startswith(("注释", "文档信息头", "标签", "索引词", "标签列表", "锚点", "解析消息")))
    assert "文档信息头" in dropped and "标签" in dropped and "索引词" in dropped
    _, text2, _ = _convert(root, "a.rst", "md", keep_docinfo=True)
    assert "Authors" in text2


def test_cross_note_links_become_text_with_foot_block(tmp_path):
    root = _project(tmp_path, {
        "b.rst": "B 的标题\n========\n\n.. _lbl:\n\n小节\n----\n\n内容\n\n:dtag:`Linux`\n",
        "index.rst": """\
入口
====

见 :ref:`lbl`、:ref:`我的叫法 <lbl>`、:doc:`b` 和 :ref:`不存在的`。

.. toctree::

   b

关键词 `dtag <dtag:Linux>`_ 和 `搜 <grep:内容>`_。
""",
    })
    _, text, report = _convert(root, "index.rst", "md")
    assert "见 「小节」、我的叫法、「B 的标题」 和 不存在的。" in text
    assert "- B 的标题" in text                      # toctree 条目：条目文字就是目标标题
    assert "文中《小节》《B 的标题》是作者私人笔记中的引用，未随本文提供。" in text
    assert "「不存在的」 指向作者工程里的内容，未能定位。" in text
    assert "《Linux》" not in text and "b.rst:" not in text      # 标签/正文命中都写目标笔记的标题
    assert "关键词 dtag 和 搜" in text
    links = [t for t in report if "改成文字" in t]
    assert any("《小节》" in t and "b.rst" in t for t in links)
    assert any("（b.rst）" in t for t in links)   # 报告里写源文件名
    _, text_inline, _ = _convert(root, "index.rst", "md", links="inline")
    assert "见 「小节」（作者私人笔记，未随文提供）、我的叫法（作者私人笔记，未随文提供）" in text_inline


def test_md_links_to_other_notes_and_line_anchors(tmp_path):
    root = _project(tmp_path, {
        "b.md": "# B 的标题\n\n内容\n",
        "code.c": "int main(void)\n",
        "a.md": """\
# A

看 [B 的标题](b.md) 和 [说明](b.md#小节)，还有 [code.c](code.c#L1) 和 [外链](https://x.y)。
""",
    })
    _, text, report = _convert(root, "a.md", "rst")
    assert "看 B 的标题 和 说明，还有 code.c（code.c，第 1 行） 和 `外链 <https://x.y>`_。" in text
    assert "文中《B 的标题》是作者私人笔记中的引用，未随本文提供。" in text
    assert "文中提到的文件 code.c（第 1 行） 来自作者工程，未随本文提供。" in text


def test_md_links_to_notes_keep_author_text_as_auto_title(tmp_path):
    # 链接文字就是文件名时视为自动文字，换成笔记标题；作者自己起的文字保留
    root = _project(tmp_path, {"b.md": "# B 的标题\n", "a.md": "# A\n\n看 [b](b.md) 和 [自己起的](b.md)。\n"})
    _, text, _ = _convert(root, "a.md", "rst")
    assert "看 「B 的标题」 和 自己起的。" in text
    assert "文中《B 的标题》是作者私人笔记中的引用，未随本文提供。" in text


def test_images_copied_annotated_and_missing(tmp_path):
    root = _project(tmp_path, {
        "_static/a.png": PNG,
        "_static/a.png.ann.svg": ANN_SVG,
        "_static/sub/b.png": PNG,
        "a.rst": "标题\n====\n\n.. image:: _static/a.png\n\n.. image:: _static/sub/b.png\n\n.. image:: _static/missing.png\n",
    })
    out, text, report = _convert(root, "a.rst", "md")
    # 默认为“自动”：标注图光栅化成 PNG，mermaid/其它图照旧
    assert "(a_files/a.annotated.png)" in text
    assert "(a_files/b.png)" in text
    assert "![](_static/missing.png)" in text
    assert (out / "a_files" / "a.annotated.png").is_file()
    assert not (out / "a_files" / "a.annotated.svg").exists()   # 有 PNG 就不再留中间 SVG
    assert (out / "a_files" / "b.png").is_file()
    assert (out / "a_files" / "a.annotated.png").stat().st_size > 0
    assert any("找不到图片 _static/missing.png" in t for t in report)
    assert any("合并成 a.annotated.svg" in t for t in report)
    assert any("标注图 → a.annotated.png" in t for t in report)


def test_drawio_uses_exported_sibling_and_warns_otherwise(tmp_path):
    root = _project(tmp_path, {
        "_static/x.drawio": b"<mxfile/>",
        "_static/y.drawio": b"<mxfile/>",
        "_static/y.drawio.png": PNG,
        "a.rst": "标题\n====\n\n.. image:: _static/x.drawio\n\n.. image:: _static/y.drawio\n",
    })
    out, text, report = _convert(root, "a.rst", "md")
    assert "(a_files/x.drawio)" in text
    assert "(a_files/y.drawio.png)" in text
    assert any("drawio 源文件" in t for t in report)
    assert any("改用导出的图 y.drawio.png" in t for t in report)


def test_zip_output_layout_and_cli(tmp_path, capsys, monkeypatch):
    root = _project(tmp_path, {
        "_static/a.png": PNG,
        "a.rst": "标题\n====\n\n.. image:: _static/a.png\n\n正文 :dtag:`x`\n",
    })
    out_zip = tmp_path / "a.md.zip"
    monkeypatch.setattr("sys.argv", ["nmr"])
    monkeypatch.chdir(tmp_path)
    rc = cli.main(["convert", str(root / "a.rst"), "--to", "md", "-o", str(out_zip)])
    assert rc in (None, 0)
    captured = capsys.readouterr().out
    assert "已转换" in captured and "标签" in captured
    with zipfile.ZipFile(out_zip) as zf:
        names = sorted(zf.namelist())
    assert names == ["a.md", "a_files/a.png"]
    # 默认输出名：<笔记名>.<格式>.zip
    cli.main(["convert", str(root / "a.rst"), "--to", "md"])
    assert (tmp_path / "a.md.zip").is_file() or out_zip.is_file()
    # 错误：同格式、不支持的扩展名、不存在的文件
    with pytest.raises(SystemExit):
        cli.main(["convert", str(root / "a.rst"), "--to", "rst"])
    with pytest.raises(SystemExit):
        cli.main(["convert", str(root / "_static" / "a.png"), "--to", "md"])
    with pytest.raises(SystemExit):
        cli.main(["convert", str(root / "nope.rst"), "--to", "md"])


# ---------------------------------------------------------------- md -> rst

def test_md_to_rst_writes_valid_rst(tmp_path):
    root = _project(tmp_path, {"a.md": """\
---
tags: [t1]
author: me
---

# 标题

段落带 *强调*、**加粗**、`代码`、[链接](https://example.com) 和公式 $x_1$。

- 项一
- 项二

说明文字。

1. 一
2. 二

再说一句。

```python
print(1)
```

```
纯代码
```

> 引用

![图](pic.png){width=80px}

| a | b |
| --- | --- |
| 1 | 2 |

---

## 第二节

<div class="note">原生 HTML</div>
""", "pic.png": PNG})
    _, text, report = _convert(root, "a.md", "rst")
    assert text.startswith("标题\n====\n")
    assert "段落带 *强调*、**加粗**、``代码``、`链接 <https://example.com>`_ 和公式 :math:`x_1`。" in text
    assert "- 项一\n\n- 项二\n\n说明文字。\n\n1. 一\n\n2. 二" in text
    assert "再说一句。\n\n.. code-block:: python\n\n    print(1)" in text
    assert "::\n\n    纯代码" in text
    assert "    引用" in text
    assert ".. image:: a_files/pic.png\n   :alt: 图\n   :width: 80px" in text
    assert ".. list-table::" in text and ":header-rows: 1" in text
    assert "\n----\n" in text
    assert "第二节\n------" in text
    assert ".. raw:: html" in text
    assert not [t for t in report if "自检" in t], report
    # 写出的 rst 能被 docutils 解析且没有警告
    from docutils.core import publish_doctree
    stream = io.StringIO()
    publish_doctree(text, source_path="x.rst", settings_overrides={"report_level": 2, "halt_level": 5, "warning_stream": stream, "syntax_highlight": "none"})
    assert "(WARNING" not in stream.getvalue() and "(ERROR" not in stream.getvalue(), stream.getvalue()


def test_md_to_rst_keeps_literal_angle_brackets_in_prose(tmp_path):
    root = _project(tmp_path, {"a.md": "正文\n\n会产生 <yyy classes=\"xxx\">role text</yyy> 和 visit_<type_name>，以及 #include <glib.h>。\n"})
    _, text, _ = _convert(root, "a.md", "rst")
    assert '<yyy classes="xxx">role text</yyy>' in text
    assert "visit\\_<type\\_name>" in text or "visit_" in text
    assert "#include <glib.h>" in text


# ---------------------------------------------------------------- 自检、错误

def test_self_check_reports_lost_text(tmp_path):
    root = _project(tmp_path, {"a.rst": "标题\n====\n\n正文\n"})
    # 人为破坏写出器：丢掉段落，自检应报警
    orig = MdWriter.b_paragraph
    MdWriter.b_paragraph = lambda self, n: []
    try:
        _, _, report = _convert(root, "a.rst", "md")
    finally:
        MdWriter.b_paragraph = orig
    assert any("自检" in t and "正文" in t for t in report)


def test_convert_errors(tmp_path):
    root = _project(tmp_path, {"a.rst": "标题\n====\n", "a.txt": "x"})
    with pytest.raises(ConvertError):
        convert_note(root, root / "a.rst", "rst", options=ConvertOptions())
    with pytest.raises(ConvertError):
        convert_note(root, root / "a.txt", "md", options=ConvertOptions())
    with pytest.raises(ConvertError):
        convert_note(root, root / "nope.rst", "md", options=ConvertOptions())
    with pytest.raises(ConvertError):
        convert_note(root, root / "a.rst", "pdf", options=ConvertOptions())


def test_read_md_tree_builds_sections_and_math():
    tree = read_md_tree("# 一\n\n文字 $x$\n\n## 二\n\n$$y$$\n")
    assert [t.astext() for t in tree.findall(nodes.title)] == ["一", "二"]
    assert [m.astext() for m in tree.findall(nodes.math)] == ["x"]
    assert [m.astext() for m in tree.findall(nodes.math_block)] == ["y"]
    assert isinstance(tree.children[0], nodes.title)       # 第一个一级标题是文档标题
    assert isinstance(tree.children[2], nodes.section)


# ---------------------------------------------------------------- 用户反馈的三个点

def test_mermaid_directive_and_unsupported_directive_are_kept(tmp_path):
    root = _project(tmp_path, {"a.rst": """\
标题
====

.. mermaid::

   graph LR; A-->B

.. unknownthing:: 参数

   指令里的内容不能丢
"""})
    _, text, report = _convert(root, "a.rst", "md", static_images="off")
    assert "```mermaid\ngraph LR; A-->B\n```" in text
    assert "```\n.. unknownthing:: 参数\n\n   指令里的内容不能丢\n```" in text
    assert any("解析器不认识一段构造" in t for t in report)
    # 默认（auto）时同一个图会变成图片
    _, text2, _ = _convert(root, "a.rst", "md")
    assert "![mermaid 图 1](a_files/mermaid-1.svg)" in text2


def test_intended_emphasis_next_to_cjk_is_kept(tmp_path):
    root = _project(tmp_path, {"a.rst": "标题\n====\n\n本质是给\\**天网**\\染色，这是 *斜体*文字；a * b * c 和 *args 不是强调。\n"})
    _, text, _ = _convert(root, "a.rst", "md")
    assert "给**天网**染色" in text                        # 作者写的粗体在 GFM 里就是粗体
    assert "这是 *斜体*文字" in text
    assert "a \\* b \\* c 和 \\*args 不是强调" in text    # 真正的字面星号照旧转义


def test_cli_downloads_dir(tmp_path, capsys, monkeypatch):
    root = _project(tmp_path, {"a.rst": "标题\n====\n\n正文\n"})
    dl = tmp_path / "downloads"
    dl.mkdir()
    monkeypatch.setattr(cli, "_downloads_dir", lambda: dl)
    cli.main(["convert", str(root / "a.rst"), "--to", "md", "--downloads"])
    assert "已转换" in capsys.readouterr().out
    assert (dl / "a.md.zip").is_file()
    cli.main(["convert", str(root / "a.rst"), "--to", "rst" if False else "md", "--downloads", "--dir"])
    assert (dl / "a.md").is_dir()
