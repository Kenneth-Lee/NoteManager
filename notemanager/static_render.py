"""把动态内容渲染成静态图片（供 `nmr convert` 用）：mermaid 图、矢量标注图。

转换出去的笔记要能直接在别人的系统里打开，而 mermaid 代码块、标注叠加层都依赖接收方的
渲染能力。这里负责把它们变成一张普通图片：

* mermaid：优先用 `mmdc`（mermaid-cli），否则用无头 Chromium 跑工程里自带的
  `mermaid.min.js`（和页面渲染用的是同一份运行时，图的样子一致）；一次转换里的多个图
  合在一次浏览器启动里渲染。
* 标注图：把合并后的 SVG 光栅化成 PNG（同样是 Chromium），这样任何工具都能显示。

没有可用渲染器时不报错、不猜测：返回 `None` 和原因，由调用方把原样内容留下并写进报告。
"""
from __future__ import annotations

import html as _htmlmod
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_ASSETS = Path(__file__).resolve().parent / "renderer" / "assets"
MERMAID_JS = _ASSETS / "mermaid.min.js"

# Chromium 系浏览器的可执行文件名（不同发行版/平台叫法不同）
_CHROMIUM_NAMES = (
    "chromium", "chromium-browser", "google-chrome", "google-chrome-stable",
    "chrome", "microsoft-edge", "msedge",
)
_CHROMIUM_ENV = ("NM_CHROMIUM", "CHROME_PATH", "CHROMIUM_PATH")


def _which_chromium() -> str | None:
    for env in _CHROMIUM_ENV:
        value = os.environ.get(env)
        if value and Path(value).exists():
            return value
    for name in _CHROMIUM_NAMES:
        path = shutil.which(name)
        if path:
            return path
    return None


def _which_mmdc() -> str | None:
    value = os.environ.get("NM_MMDC")
    if value and Path(value).exists():
        return value
    return shutil.which("mmdc")


def renderer_status() -> dict:
    """当前机器上有哪些可用渲染器（报告里给人看，也方便排查）。"""
    chromium = _which_chromium()
    mmdc = _which_mmdc()
    return {
        "mermaid": bool(mmdc or (chromium and MERMAID_JS.is_file())),
        "raster": bool(chromium),
        "chromium": chromium or "",
        "mmdc": mmdc or "",
    }


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, capture_output=True, text=True, timeout=timeout,
        env={**os.environ, "HOME": os.environ.get("HOME", "/tmp")},
    )


# ---------------------------------------------------------------------------
# mermaid
# ---------------------------------------------------------------------------

_MERMAID_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"></head><body>
{out}
<script src="{js_uri}"></script>
<script>
var CODES = {codes};
mermaid.initialize({{startOnLoad: false, theme: "default", securityLevel: "loose"}});
(function () {{
  var out = document.getElementById("nm-out");
  var results = [];
  var i = 0;
  function next() {{
    if (i >= CODES.length) {{
      out.setAttribute("data-nm-results", JSON.stringify(results));
      return;
    }}
    var idx = i;
    var el = document.createElement("div");
    el.id = "nm-g-" + idx;
    out.appendChild(el);
    i++;
    mermaid.render("nm-svg-" + idx, CODES[idx]).then(function (r) {{
      el.innerHTML = r.svg;
      results[idx] = {{ok: true}};
      next();
    }}).catch(function (e) {{
      results[idx] = {{ok: false, error: (e && e.message) ? e.message : String(e)}};
      next();
    }});
  }}
  next();
}})();
</script></body></html>
"""


def _chromium_dump_dom(page: Path, timeout: float) -> str:
    chromium = _which_chromium()
    if not chromium:
        return ""
    proc = _run(
        [
            chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
            "--disable-dev-shm-usage", "--virtual-time-budget=15000",
            "--dump-dom", page.as_uri(),
        ],
        timeout,
    )
    return proc.stdout or ""


def render_mermaid_svg(codes: list[str], *, timeout: float = 90.0) -> list[tuple[str | None, str | None]]:
    """把 mermaid 源码渲染成 SVG。返回和 ``codes`` 等长的 ``[(svg|None, error|None)]``。

    一次调用只启动一次浏览器（多个图在一个页面里顺序渲染）；`mmdc` 可用时优先用它。
    """
    if not codes:
        return []
    mmdc = _which_mmdc()
    chromium = _which_chromium()
    results: list[tuple[str | None, str | None]] = []
    if mmdc:
        for code in codes:
            results.append(_render_mermaid_with_mmdc(mmdc, code, timeout))
        return results
    if not chromium or not MERMAID_JS.is_file():
        return [(None, "没有可用的 mermaid 渲染器（安装 mermaid-cli 的 mmdc，或 Chromium）") for _ in codes]

    with tempfile.TemporaryDirectory(prefix="nm-mermaid-") as td:
        page = Path(td) / "render.html"
        page.write_text(
            _MERMAID_PAGE.format(
                out='<div id="nm-out"></div>',
                js_uri=MERMAID_JS.as_uri(),
                codes=json.dumps(codes, ensure_ascii=False),
            ),
            encoding="utf-8",
        )
        dom = _chromium_dump_dom(page, timeout)
    if not dom:
        return [(None, "无头浏览器没有输出（Chromium 启动失败或超时）") for _ in codes]

    payload: list[dict] = []
    m = re.search(r'data-nm-results="([^"]*)"', dom)
    if m:
        try:
            payload = json.loads(_htmlmod.unescape(m.group(1)))
        except json.JSONDecodeError:
            payload = []
    for idx in range(len(codes)):
        entry = payload[idx] if idx < len(payload) and isinstance(payload[idx], dict) else {}
        if entry and not entry.get("ok"):
            # 解析失败时 mermaid 会在页面里留下错误图形：这不算渲染成功，原样保留代码块
            results.append((None, str(entry.get("error") or "mermaid 解析失败")))
            continue
        svg = _extract_svg(dom, f"nm-svg-{idx}")
        if svg:
            results.append((svg, None))
            continue
        results.append((None, "渲染结果里没有找到 SVG（见图表源码是否正确）"))
    return results


def _render_mermaid_with_mmdc(mmdc: str, code: str, timeout: float) -> tuple[str | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="nm-mmdc-") as td:
        src = Path(td) / "in.mmd"
        out = Path(td) / "out.svg"
        src.write_text(code, encoding="utf-8")
        try:
            _run([mmdc, "-i", str(src), "-o", str(out), "-b", "transparent"], timeout)
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"mmdc 执行失败：{e}"
        if not out.is_file():
            return None, "mmdc 没有产出 SVG"
        return out.read_text(encoding="utf-8"), None


def _extract_svg(dom: str, svg_id: str) -> str | None:
    """从 dump-dom 结果里取出指定 id 的 <svg>…</svg>（含嵌套 svg 的配对结束标签）。"""
    pattern = re.compile(r"<svg\b[^>]*\bid=\"" + re.escape(svg_id) + r"\"[^>]*>", re.I)
    m = pattern.search(dom)
    if not m:
        return None
    start = m.start()
    depth = 0
    for tag in re.finditer(r"<svg\b[^>]*>|</svg>", dom[start:], re.I):
        if tag.group(0).lower().startswith("</svg"):
            depth -= 1
            if depth == 0:
                return dom[start:start + tag.end()]
        else:
            depth += 1
    return None


# ---------------------------------------------------------------------------
# 光栅化（标注图 → PNG）
# ---------------------------------------------------------------------------

_SVG_SIZE_RE = re.compile(r"<svg\b[^>]*>", re.I)


def _svg_intrinsic_size(svg: str) -> tuple[int, int] | None:
    head = _SVG_SIZE_RE.search(svg)
    if not head:
        return None
    tag = head.group(0)

    def attr(name: str) -> str:
        m = re.search(name + r'\s*=\s*"([^"]+)"', tag, re.I)
        return m.group(1) if m else ""

    width, height = attr("width"), attr("height")
    view_box = attr("viewBox") or attr("viewbox")

    def num(value: str) -> float:
        m = re.match(r"\s*([0-9.]+)", value or "")
        return float(m.group(1)) if m else 0.0

    w, h = num(width), num(height)
    if (w <= 0 or h <= 0) and view_box:
        parts = view_box.replace(",", " ").split()
        if len(parts) == 4:
            w, h = num(parts[2]), num(parts[3])
    if w <= 0 or h <= 0:
        return None
    return max(1, int(round(w))), max(1, int(round(h)))


def render_svg_to_png(svg: str, out_png: Path, *, scale: float = 2.0, timeout: float = 90.0) -> str | None:
    """把 SVG 光栅化成 PNG；成功返回 None，失败返回原因。"""
    chromium = _which_chromium()
    if not chromium:
        return "没有可用的光栅化工具（需要 Chromium 之类的无头浏览器）"
    size = _svg_intrinsic_size(svg)
    if size is None:
        return "SVG 缺少尺寸（width/height 或 viewBox）"
    width, height = int(size[0] * scale), int(size[1] * scale)
    with tempfile.TemporaryDirectory(prefix="nm-raster-") as td:
        page = Path(td) / "img.html"
        page.write_text(
            "<!doctype html><html><body style=\"margin:0;background:transparent\">"
            f'<div style="width:{width}px;height:{height}px">{svg}</div>'
            "</body></html>",
            encoding="utf-8",
        )
        out_png.parent.mkdir(parents=True, exist_ok=True)
        try:
            _run(
                [
                    chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
                    "--disable-dev-shm-usage", "--hide-scrollbars",
                    "--default-background-color=00000000",
                    f"--window-size={width},{height}",
                    "--virtual-time-budget=5000",
                    f"--screenshot={out_png}", page.as_uri(),
                ],
                timeout,
            )
        except (OSError, subprocess.TimeoutExpired) as e:
            return f"光栅化失败：{e}"
    if not out_png.is_file() or out_png.stat().st_size == 0:
        return "光栅化没有产出 PNG"
    return None
