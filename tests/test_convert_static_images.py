"""转换时的静态化（docs/单篇笔记格式转换设计.md）：mermaid 图、标注图 → 普通图片。

需要本机有渲染器：优先 mermaid-cli（mmdc），否则用无头 Chromium 跑工程自带的
mermaid.min.js（和页面渲染同一份运行时）。没有渲染器时不假装画过图：保留原样并写进报告。
"""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from notemanager import static_render
from notemanager.convert_note import ConvertOptions, convert_note

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
ANN = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 120">'
    '<circle cx="120" cy="60" r="30" fill="none" stroke="red" stroke-width="3"/></svg>'
)

pytestmark = pytest.mark.skipif(
    not static_render.renderer_status()["mermaid"], reason="没有可用的 mermaid 渲染器"
)


def _project(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content) if isinstance(content, bytes) else p.write_text(content, encoding="utf-8")
    return root


def _convert(root: Path, rel: str, to: str, **opt):
    out = root.parent / "out"
    opts = ConvertOptions(as_dir=True, output=out, **opt)
    r = convert_note(root, root / rel, to, options=opts)
    return out, r.text, [e.text for e in r.report]


def test_mermaid_becomes_svg_image_by_default(tmp_path):
    root = _project(tmp_path, {"a.rst": """\
图
==

.. mermaid::

   flowchart LR
     A[开始] --> B{判断}
     B -->|是| C[结束]
"""})
    out, text, report = _convert(root, "a.rst", "md")
    assert "![mermaid 图 1](a_files/mermaid-1.svg)" in text
    assert "```mermaid" not in text
    svg = (out / "a_files" / "mermaid-1.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "</svg>" in svg
    assert "开始" in svg or "A" in svg
    assert any("mermaid 图 1 → mermaid-1.svg" in t for t in report)


def test_mermaid_png_mode_and_rst_target(tmp_path):
    if not static_render.renderer_status()["raster"]:
        pytest.skip("没有可用的光栅化工具")
    root = _project(tmp_path, {"a.md": "# 图\n\n```mermaid\nflowchart LR\n  A-->B\n```\n"})
    out, text, report = _convert(root, "a.md", "rst", static_images="png")
    assert ".. image:: a_files/mermaid-1.png" in text
    assert (out / "a_files" / "mermaid-1.png").stat().st_size > 0
    assert not (out / "a_files" / "mermaid-1.svg").exists()      # 中间的 SVG 不留在包里


def test_mermaid_off_keeps_code_block(tmp_path):
    root = _project(tmp_path, {"a.rst": "图\n==\n\n.. mermaid::\n\n   flowchart LR\n     A-->B\n"})
    out, text, report = _convert(root, "a.rst", "md", static_images="off")
    assert "```mermaid" in text and "flowchart LR" in text
    assert not (out / "a_files").exists()


def test_invalid_mermaid_keeps_block_and_reports(tmp_path):
    root = _project(tmp_path, {"a.rst": "图\n==\n\n.. mermaid::\n\n   sflowchart LR\n     A-->B\n"})
    _out, text, report = _convert(root, "a.rst", "md")
    assert "```mermaid" in text and "sflowchart" in text
    assert any("没有转成图片" in t for t in report)


def test_no_renderer_falls_back_with_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(static_render, "_which_mmdc", lambda: None)
    monkeypatch.setattr(static_render, "_which_chromium", lambda: None)
    root = _project(tmp_path, {"a.rst": "图\n==\n\n.. mermaid::\n\n   flowchart LR\n     A-->B\n"})
    _out, text, report = _convert(root, "a.rst", "md")
    assert "```mermaid" in text
    assert any("没有转成图片" in t and ("渲染器" in t or "Chromium" in t) for t in report)


def test_annotated_image_flattened_to_png(tmp_path):
    if not static_render.renderer_status()["raster"]:
        pytest.skip("没有可用的光栅化工具")
    root = _project(tmp_path, {
        "_static/a.png": PNG,
        "_static/a.png.ann.svg": ANN,
        "a.rst": "图\n==\n\n.. image:: _static/a.png\n",
    })
    out, text, report = _convert(root, "a.rst", "md")
    assert "![](a_files/a.annotated.png)" in text
    png = out / "a_files" / "a.annotated.png"
    assert png.is_file() and png.stat().st_size > 0
    assert not (out / "a_files" / "a.annotated.svg").exists()
    assert any("标注图 → a.annotated.png" in t for t in report)


def test_annotated_image_svg_mode_keeps_vector_overlay(tmp_path):
    root = _project(tmp_path, {
        "_static/a.png": PNG,
        "_static/a.png.ann.svg": ANN,
        "a.rst": "图\n==\n\n.. image:: _static/a.png\n",
    })
    out, text, _report = _convert(root, "a.rst", "md", static_images="svg")
    assert "![](a_files/a.annotated.svg)" in text
    assert (out / "a_files" / "a.annotated.svg").is_file()


def test_renderer_status_shape():
    status = static_render.renderer_status()
    assert set(status) == {"mermaid", "drawio", "raster", "chromium", "mmdc"}


# ---------------------------------------------------------------- drawio

DRAWIO_XML = (
    '<mxGraphModel dx="800" dy="600" page="1" pageWidth="827" pageHeight="1169">'
    '<root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    '<mxCell id="2" value="甲" style="rounded=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;" vertex="1" parent="1">'
    '<mxGeometry x="40" y="40" width="120" height="60" as="geometry"/></mxCell>'
    '<mxCell id="3" value="乙" style="rounded=0;whiteSpace=wrap;html=1;" vertex="1" parent="1">'
    '<mxGeometry x="220" y="40" width="120" height="60" as="geometry"/></mxCell>'
    '</root></mxGraphModel>'
)


@pytest.mark.skipif(not static_render.renderer_status()["drawio"], reason="没有 drawio 渲染器")
def test_drawio_rendered_to_image(tmp_path):
    root = _project(tmp_path, {"_static/d.drawio": DRAWIO_XML, "a.rst": "图\n==\n\n.. image:: _static/d.drawio\n"})
    out, text, report = _convert(root, "a.rst", "md")
    assert "![d](a_files/d.png)" in text or "![](a_files/d.png)" in text   # auto：PNG
    png = out / "a_files" / "d.png"
    assert png.is_file() and png.stat().st_size > 0
    assert not (out / "a_files" / "d.svg").exists()
    assert not (out / "a_files" / "d.drawio").exists()
    assert any("d.drawio → d.png" in t for t in report)


@pytest.mark.skipif(not static_render.renderer_status()["drawio"], reason="没有 drawio 渲染器")
def test_drawio_svg_mode_and_off_mode(tmp_path):
    root = _project(tmp_path, {"_static/d.drawio": DRAWIO_XML, "a.rst": "图\n==\n\n.. image:: _static/d.drawio\n"})
    out, text, _report = _convert(root, "a.rst", "md", static_images="svg")
    assert "(a_files/d.svg)" in text
    svg = (out / "a_files" / "d.svg").read_text(encoding="utf-8")
    assert svg.startswith("<svg") and "viewBox" in svg

    out2, text2, report2 = _convert(root, "a.rst", "md", static_images="off")
    assert "(a_files/d.drawio)" in text2
    assert (out2 / "a_files" / "d.drawio").is_file()
    assert any("是 drawio 源文件" in t for t in report2)


@pytest.mark.skipif(not static_render.renderer_status()["drawio"], reason="没有 drawio 渲染器")
def test_drawio_exported_sibling_still_wins(tmp_path):
    root = _project(tmp_path, {
        "_static/d.drawio": DRAWIO_XML,
        "_static/d.drawio.png": PNG,
        "a.rst": "图\n==\n\n.. image:: _static/d.drawio\n",
    })
    out, text, report = _convert(root, "a.rst", "md")
    assert "![](a_files/d.drawio.png)" in text
    assert any("改用导出的图 d.drawio.png" in t for t in report)
    assert (out / "a_files" / "d.drawio.png").read_bytes() == PNG


@pytest.mark.skipif(not static_render.renderer_status()["drawio"], reason="没有 drawio 渲染器")
def test_broken_drawio_falls_back_to_source_file(tmp_path):
    root = _project(tmp_path, {"_static/bad.drawio": "<not-drawio/>", "a.rst": "图\n==\n\n.. image:: _static/bad.drawio\n"})
    out, text, report = _convert(root, "a.rst", "md")
    assert "(a_files/bad.drawio)" in text
    assert (out / "a_files" / "bad.drawio").is_file()
    warnings = [t for t in report if "bad.drawio" in t]
    assert warnings, report


@pytest.mark.skipif(not static_render.renderer_status()["drawio"], reason="没有 drawio 渲染器")
def test_drawio_with_annotation_layer_is_flattened(tmp_path):
    """drawio 图带 .drawio.ann.svg 时，标注要合进最终图片（否则接收方那边标注就丢了）。"""
    if not static_render.renderer_status()["raster"]:
        pytest.skip("没有可用的光栅化工具")
    root = _project(tmp_path, {
        "_static/d.drawio": DRAWIO_XML,
        "_static/d.drawio.ann.svg": ANN,
        "a.rst": "图\n==\n\n.. image:: _static/d.drawio\n",
    })
    out, text, report = _convert(root, "a.rst", "md")
    assert "(a_files/d.annotated.png)" in text
    assert (out / "a_files" / "d.annotated.png").stat().st_size > 0
    assert any("带标注层 → d.annotated.png" in t for t in report)
