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
        "drawio": bool(chromium and DRAWIO_JS.is_file()),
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
    # Chromium 在受限环境/只读 HOME 下无法创建默认 profile，会直接退出。
    # 每次给一个可写的临时 user-data-dir，渲染器不再依赖用户目录。
    with tempfile.TemporaryDirectory(prefix="nm-chrome-profile-") as profile:
        proc = _run(
            [
                chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
                "--disable-dev-shm-usage", f"--user-data-dir={profile}",
                "--disable-crash-reporter", "--no-first-run",
                "--virtual-time-budget=15000", "--dump-dom", page.as_uri(),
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
# drawio
# ---------------------------------------------------------------------------

DRAWIO_JS = _ASSETS / "drawio-viewer-static.min.js"

_DRAWIO_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"></head><body style="margin:0">
<div id="host"></div>
<script src="{js_uri}"></script>
<script>
var XMLS = {xmls};
var host = document.getElementById("host");
var results = [];
function unionBBox(svg) {{
  var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity, found = false;
  Array.prototype.forEach.call(
    svg.querySelectorAll("rect,ellipse,circle,line,path,text,polygon,polyline,image"),
    function (el) {{
      var bb; try {{ bb = el.getBBox(); }} catch (e) {{ return; }}
      if (!bb || (!bb.width && !bb.height)) return;
      var m = el.getCTM(); if (!m) return;
      [[bb.x, bb.y], [bb.x + bb.width, bb.y],
       [bb.x, bb.y + bb.height], [bb.x + bb.width, bb.y + bb.height]].forEach(function (p) {{
        var x = m.a * p[0] + m.c * p[1] + m.e, y = m.b * p[0] + m.d * p[1] + m.f;
        if (x < minX) minX = x; if (y < minY) minY = y;
        if (x > maxX) maxX = x; if (y > maxY) maxY = y; found = true;
      }});
    }});
  return found ? {{x: minX, y: minY, width: maxX - minX, height: maxY - minY}} : null;
}}
function renderOne(idx) {{
  if (idx >= XMLS.length) {{
    host.setAttribute("data-nm-results", JSON.stringify(results));
    return;
  }}
  var div = document.createElement("div");
  div.className = "mxgraph";
  div.id = "nm-drawio-" + idx;
  div.setAttribute("data-mxgraph", JSON.stringify({{
    xml: XMLS[idx], toolbar: "", resize: false, "auto-fit": true, border: 0,
    lightbox: false, nav: false
  }}));
  host.appendChild(div);
  GraphViewer.createViewerForElement(div, function () {{
    /* viewer 是异步画的：留一点时间给 foreignObject 里的文字排版 */
    setTimeout(function () {{
      try {{
        var svg = div.querySelector("svg");
        var bb = svg ? unionBBox(svg) : null;
        if (!svg || !bb) {{
          results[idx] = {{ok: false, error: "渲染器没有产出图形（XML 可能不是 drawio 格式）"}};
        }} else {{
          var pad = 8;
          var w = Math.ceil(bb.width) + pad * 2, h = Math.ceil(bb.height) + pad * 2;
          svg.setAttribute("viewBox", (bb.x - pad) + " " + (bb.y - pad) + " " + w + " " + h);
          svg.setAttribute("width", w);
          svg.setAttribute("height", h);
          svg.style.cssText = "width:" + w + "px;height:" + h + "px;display:block;background:transparent";
          svg.setAttribute("id", "nm-drawio-svg-" + idx);
          results[idx] = {{ok: true, w: w, h: h}};
        }}
      }} catch (e) {{
        results[idx] = {{ok: false, error: String(e)}};
      }}
      renderOne(idx + 1);
    }}, 500);
  }});
}}
renderOne(0);
</script></body></html>
"""


def render_drawio_svg(xmls: list[str], *, timeout: float = 120.0) -> list[tuple[str | None, str | None]]:
    """把 drawio 源（mxfile / mxGraphModel 文本）渲染成 SVG。和页面用的是同一个渲染器
    （自托管的 drawio-viewer-static.min.js），所以图的样子和笔记页上一致；一次调用启动一次浏览器。
    """
    if not xmls:
        return []
    chromium = _which_chromium()
    if not chromium or not DRAWIO_JS.is_file():
        return [(None, "没有可用的 drawio 渲染器（需要无头 Chromium）") for _ in xmls]
    with tempfile.TemporaryDirectory(prefix="nm-drawio-") as td:
        page = Path(td) / "render.html"
        page.write_text(
            _DRAWIO_PAGE.format(js_uri=DRAWIO_JS.as_uri(), xmls=json.dumps(xmls, ensure_ascii=False)),
            encoding="utf-8",
        )
        dom = _chromium_dump_dom(page, timeout)
    if not dom:
        return [(None, "无头浏览器没有输出（Chromium 启动失败或超时）") for _ in xmls]
    payload: list[dict] = []
    m = re.search(r'data-nm-results="([^"]*)"', dom)
    if m:
        try:
            payload = json.loads(_htmlmod.unescape(m.group(1)))
        except json.JSONDecodeError:
            payload = []
    out: list[tuple[str | None, str | None]] = []
    for idx in range(len(xmls)):
        entry = payload[idx] if idx < len(payload) and isinstance(payload[idx], dict) else {}
        if entry and not entry.get("ok"):
            out.append((None, str(entry.get("error") or "drawio 渲染失败")))
            continue
        svg = _extract_svg(dom, f"nm-drawio-svg-{idx}")
        out.append((svg, None) if svg else (None, "渲染结果里没有找到 SVG"))
    return out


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


def _scale_svg(svg: str, width: int, height: int) -> str:
    """把 SVG 的宽度/高度改成目标像素（保留 viewBox，所以内容是等比放大）。"""
    head = _SVG_SIZE_RE.search(svg)
    if not head:
        return svg
    tag = head.group(0)
    inner = tag[4:-1]        # 去掉 <svg 和 >
    # 去掉会和目标尺寸打架的属性：width/height/style（style 里常有 width:100%、max-width）
    inner = re.sub(r'\s(?:width|height|style)\s*=\s*"[^"]*"', "", inner, flags=re.I)
    if not re.search(r"\bviewBox\s*=", inner, re.I):
        size = _svg_intrinsic_size(svg)
        if size:
            inner += f' viewBox="0 0 {size[0]} {size[1]}"'
    new_tag = f"<svg{inner} width=\"{width}\" height=\"{height}\">"
    return new_tag + svg[head.end():]


def render_svg_to_png(svg: str, out_png: Path, *, scale: float = 2.0, timeout: float = 90.0) -> str | None:
    """把 SVG 光栅化成 PNG；成功返回 None，失败返回原因。

    ``scale`` 是相对 SVG 自身尺寸的倍数（默认 2 倍，文字和线条不发虚）。"""
    chromium = _which_chromium()
    if not chromium:
        return "没有可用的光栅化工具（需要 Chromium 之类的无头浏览器）"
    size = _svg_intrinsic_size(svg)
    if size is None:
        return "SVG 缺少尺寸（width/height 或 viewBox）"
    width, height = int(size[0] * scale), int(size[1] * scale)
    scaled = _scale_svg(svg, width, height)
    with tempfile.TemporaryDirectory(prefix="nm-raster-") as td:
        page = Path(td) / "img.html"
        page.write_text(
            "<!doctype html><html><body style=\"margin:0;background:transparent\">"
            f"{scaled}"
            "</body></html>",
            encoding="utf-8",
        )
        out_png.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(prefix="nm-chrome-profile-") as profile:
                _run(
                    [
                        chromium, "--headless=new", "--no-sandbox", "--disable-gpu",
                        "--disable-dev-shm-usage", "--hide-scrollbars",
                        f"--user-data-dir={profile}", "--disable-crash-reporter",
                        "--no-first-run",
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
