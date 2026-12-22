"""Sphinx 风格 toctree：条目按“相对本文档的 docname”解析，:glob: 展开，目录入口显示目录名。

以前 toctree 只是把条目的字面文字做成链接（`#doc-*`），既不解析相对路径、也不展开 glob，
目录入口看不出是个目录；`.. toctree::` 的 caption 也不显示。"""

from pathlib import Path

from notemanager.ref_resolver import resolve_references
from notemanager.renderer.rst_renderer import render_rst


def _render(path: Path, rel: str) -> str:
    r = render_rst(path.read_text(encoding="utf-8"), source_path=rel, note_path=path)
    return resolve_references(r["body"], rel.replace(".rst", ".html"), {}, None, {}, None, False)


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "sub").mkdir(parents=True)
    (root / "README.rst").write_text(
        "入口\n====\n\n.. toctree::\n   :caption: 目录:\n   :glob:\n\n   *\n   sub\n   missing\n",
        encoding="utf-8",
    )
    (root / "a.rst").write_text("A 文档\n======\n\n内容\n", encoding="utf-8")
    (root / "b.rst").write_text("B 文档\n======\n\n内容\n", encoding="utf-8")
    (root / "sub" / "README.rst").write_text("子目录标题\n==========\n\n子目录内容\n", encoding="utf-8")
    return root


def test_toctree_expands_glob_resolves_relative_and_marks_directory(tmp_path):
    root = _project(tmp_path)
    body = _render(root / "README.rst", "README.rst")
    assert 'class="nm-toctree-caption' in body and "目录:" in body
    # glob 展开成本目录的笔记（不含自己），标题来自目标笔记
    assert '<a class="reference external nm-toctree-link" href="a.html">A 文档</a>' in body
    assert '<a class="reference external nm-toctree-link" href="b.html">B 文档</a>' in body
    # 目录条目：显示目录名，带目录样式，链接指向入口文档
    assert 'nm-toctree-link nm-toctree-dir" href="sub/README.html">sub</a>' in body
    # 找不到的条目留在原地并提示
    assert "missing" in body and "没找到对应的笔记" in body


def test_toctree_nested_docname_and_caption(tmp_path):
    root = _project(tmp_path)
    (root / "sub" / "README.rst").write_text(
        "子目录标题\n==========\n\n.. toctree::\n   :caption: 子主题\n\n   子页\n", encoding="utf-8"
    )
    (root / "sub" / "子页.rst").write_text("子页标题\n========\n", encoding="utf-8")
    body = _render(root / "sub" / "README.rst", "sub/README.rst")
    # 子目录里的条目仍相对自己解析，链接相对本页
    assert 'href="子页.html">子页标题</a>' in body
    assert "子主题" in body


def test_toctree_without_note_path_keeps_entries_visible(tmp_path):
    # 临时页/无磁盘上下文：解析不了也不能把条目吞掉
    body = render_rst("T\n=\n\n.. toctree::\n\n   foo\n", source_path="x.rst")["body"]
    assert "foo" in body
    assert "没找到对应的笔记" in body


def test_toctree_ignores_entries_inside_literal_block(tmp_path):
    root = _project(tmp_path)
    (root / "c.rst").write_text(
        "C\n=\n\n::\n\n   .. toctree::\n\n      foo\n", encoding="utf-8"
    )
    body = _render(root / "c.rst", "c.rst")
    assert "nm-toctree" not in body


def test_toctree_entries_survive_note_conversion(tmp_path):
    """把带 toctree 的笔记转成 md：条目要留下来（以前容器里的列表被清空，条目整段消失）。"""
    from notemanager.convert_note import ConvertOptions, convert_note

    root = _project(tmp_path)
    (root / "README.rst").write_text(
        "入口\n====\n\n.. toctree::\n   :caption: 目录:\n   :glob:\n\n   *\n   sub\n",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    r = convert_note(root, root / "README.rst", "md", options=ConvertOptions(as_dir=True, output=out))
    assert "**目录:**" in r.text                      # caption 还在
    assert "- a" in r.text or "- A 文档" in r.text     # glob 条目还在（标题或文件名）
    assert "- sub" in r.text                          # 目录条目还在（显示目录名）
    assert "未能在工程索引里定位" not in r.text


def test_toctree_uses_role_wrapped_first_heading_as_title(tmp_path):
    root = _project(tmp_path)
    (root / "pi.rst").write_text(
        ":Authors: Kenneth\n"
        ":Status: Draft\n\n"
        ":index:`pi`\n"
        "***********\n\n"
        "正文\n\n"
        "交互模式命令\n"
        "============\n",
        encoding="utf-8",
    )
    (root / "README.rst").write_text(
        "入口\n====\n\n.. toctree::\n\n   pi\n", encoding="utf-8"
    )
    body = _render(root / "README.rst", "README.rst")
    assert 'href="pi.html">pi</a>' in body, body
    assert "交互模式命令" not in body, body
