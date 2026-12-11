"""缩放细看：图片和 mermaid 图共用缩放对话框（宽度可拖到远超屏幕、舞台可滚动、滚轮缩放、拖拽平移）。
docs/image-annotations.md。"""
import base64
import json
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mNk+M9Qz0eYDMMoQPQMgIgAD0wAYA4I9QAAAABJRU5ErkJggg==")

SCRIPT = """<style>#nm-panel-render { font-family: 'DejaVu Sans Mono', monospace; font-size: 19px; }</style>
<script>
function stageH(dlg) { return dlg.querySelector('.nm-zoom-stage').getBoundingClientRect().height; }
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var pre = document.querySelector('pre.mermaid');
    out.svgReady = !!pre.querySelector('svg');
    var btns = pre.querySelectorAll('.nm-image-actions .nm-image-zoom-btn');
    out.mermaidBtn = btns.length;
    btns[0].click();
    var dlg = document.querySelector('.nm-zoom-figure');
    out.dialog = !!dlg;
    out.hasApply = !!(dlg && dlg.querySelector('.nm-zoom-apply'));
    out.cloneSvg = !!(dlg && dlg.querySelector('.nm-zoom-svg svg'));
    /* 标签文字不能被 foreignObject 裁掉（对话框字体要与渲染面板一致） */
    var clipped = 0, fos = dlg.querySelectorAll('.nm-zoom-svg foreignObject');
    fos.forEach(function (fo) {
      var d = fo.querySelector('div');
      if (!d) return;
      var fb = fo.getBoundingClientRect(), db = d.getBoundingClientRect();
      if (db.width > fb.width + 1 || db.height > fb.height + 1) clipped++;
    });
    out.labels = fos.length; out.clipped = clipped;
    out.foOverflow = Array.prototype.every.call(fos, function (fo) { return fo.style.overflow === 'visible'; });
    out.font = getComputedStyle(dlg.querySelector('.nm-zoom-svg svg')).fontSize;
    out.dialogW = dlg.getBoundingClientRect().width; out.stageH = stageH(dlg);
    out.winW = window.innerWidth; out.winH = window.innerHeight;
    var range = dlg.querySelector('input[type=range]');
    out.max = parseInt(range.max, 10);
    var stage = dlg.querySelector('.nm-zoom-stage');
    var inner = dlg.querySelector('.nm-zoom-stage-inner');
    out.innerW0 = inner.style.width;
    range.value = String(out.max); range.dispatchEvent(new Event('input'));
    out.innerW3000 = inner.style.width; out.expectW = out.max + 'px';
    out.scrollable = stage.scrollWidth > stage.clientWidth;
    var before = parseInt(range.value, 10);
    stage.dispatchEvent(new WheelEvent('wheel', {deltaY: 100, clientX: 300, clientY: 200, bubbles: true, cancelable: true}));
    out.wheelUp = parseInt(range.value, 10) < before;
    var l0 = stage.scrollLeft;
    stage.dispatchEvent(new MouseEvent('mousedown', {button: 0, clientX: 400, clientY: 200, bubbles: true}));
    window.dispatchEvent(new MouseEvent('mousemove', {clientX: 300, clientY: 200}));
    window.dispatchEvent(new MouseEvent('mouseup', {}));
    out.panned = stage.scrollLeft !== l0;
    out.dragging = stage.classList.contains('nm-zoom-dragging');
    dlg.querySelector('.nm-zoom-close').click();
    out.closed = !document.querySelector('.nm-zoom-figure');
    /* 图片：同一对话框，带写入按钮和代码 */
    var img = document.querySelector('#nm-panel-render img');
    out.imgBtn = !!img && !!img.parentNode.querySelector('.nm-image-zoom-btn');
    if (out.imgBtn) {
      img.parentNode.querySelector('.nm-image-zoom-btn').click();
      var d2 = document.querySelector('.nm-zoom-figure');
      out.imgApply = !!d2.querySelector('.nm-zoom-apply');
      out.imgCode = d2.querySelector('.nm-zoom-md').textContent;
      out.imgOrigBtn = !!d2.querySelector('.nm-zoom-orig');
      /* 滑块改的是预览图的显示宽度：以前只改容器，图片一直按原始尺寸显示（拖滑块“图没变化”） */
      var r2 = d2.querySelector('input[type=range]');
      var pv = d2.querySelector('.nm-zoom-image');
      r2.value = '300'; r2.dispatchEvent(new Event('input'));
      out.imgW300 = Math.round(pv.getBoundingClientRect().width);
      r2.value = '120'; r2.dispatchEvent(new Event('input'));
      out.imgW120 = Math.round(pv.getBoundingClientRect().width);
      out.imgH120 = Math.round(pv.getBoundingClientRect().height);
      d2.querySelector('.nm-zoom-close').click();
    }
  } catch (e) { out.error = String(e && e.stack || e); }
  document.title = JSON.stringify(out);
}, 2500); });
</script>"""


def test_mermaid_and_image_share_zoom_dialog(tmp_path):
    src = ("\n".join(f"- item {i}" for i in range(6)) + "\n\n![tiny](_static/tiny.png)\n\n```mermaid\nflowchart TD\n"
           "  开始 --> 判断\n  判断 -->|是| 结束\n  判断 -->|否| 处理 --> 判断\n```\n\n"
           "```mermaid\nsequenceDiagram\n" +
           "\n".join(f"participant A{i} as 参与者{i}" for i in range(12)) + "\n" +
           "\n".join(f"A{i}->>A{i+1}: 消息 {i}" for i in range(11)) + "\n```\n")
    ui = _make_project(tmp_path, src, ext=".md")
    (ui / "_static").mkdir(exist_ok=True)
    (ui / "_static" / "tiny.png").write_bytes(PNG)
    r = _run_browser(ui / "a.html", SCRIPT, budget_ms=15000)
    assert "error" not in r, r
    assert r["svgReady"] and r["mermaidBtn"] == 1, r          # mermaid 渲染后挂“缩放”按钮
    assert r["dialog"] and r["cloneSvg"], r
    assert r["hasApply"] is False, r                          # mermaid 只查看，不写入
    assert r["labels"] >= 2 and r["clipped"] == 0 and r["foOverflow"], r   # 边标签文字不被裁
    assert r["dialogW"] >= r["winW"] - 40 and r["stageH"] > r["winH"] - 200, r   # 对话框接近整屏，舞台占满
    assert r["font"] == "16px", r                             # mermaid 自带字号，不受面板影响
    assert r["max"] >= 2400, r
    assert r["innerW3000"] == r["expectW"] and r["scrollable"], r  # 远超屏幕，舞台可滚动
    assert r["wheelUp"] and r["panned"] and not r["dragging"], r
    assert r["closed"], r
    assert r["imgBtn"] and r["imgApply"] and r["imgOrigBtn"], r
    assert r["imgCode"].startswith("![tiny](_static/tiny.png){width="), r
    assert r["imgW300"] == 300 and r["imgW120"] == 120, r   # 预览图跟着滑块走，等比缩放
    assert r["imgH120"] == r["imgW120"], r                   # 10x10 的 png：高度随宽度等比
