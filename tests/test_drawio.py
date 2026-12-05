"""drawio：`.drawio` 引用直接在浏览器端渲染（GraphViewer，离线自托管），图片/drawio 加“编辑”按钮
调用按扩展名分派的外部编辑器（image_editors）。"""
from __future__ import annotations

import http.server
import json
import random
import shutil
import socketserver
import threading
import time as _time
from pathlib import Path

import test_browser_editor_smoke as S
from test_browser_editor_smoke import _launch_cdp_chromium, _cdp_page_ws, _make_project

from notemanager.builder import _convert_drawio_images
from notemanager import editor_launcher

PLAIN = ('<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
         '<mxCell id="2" value="Client" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1">'
         '<mxGeometry x="20" y="20" width="120" height="60" as="geometry"/></mxCell></root></mxGraphModel>')


def test_convert_drawio_images_unit():
    body = '<p><img alt="架构" src="_static/a.drawio" title="t"></p><p><img src="_static/b.drawio.svg"></p>'
    out = _convert_drawio_images(body, "前文\n![](_static/a.drawio)\n")
    assert '<div class="nm-drawio" data-nm-src="_static/a.drawio" data-nm-alt="架构" title="t" data-nm-line=2>' in out
    assert not out.startswith("<p><div"), out          # 独占一段时去掉外层 <p>
    assert '<img src="_static/b.drawio.svg">' in out   # 自带图的 .drawio.svg 仍是 <img>
    assert "a.drawio.svg" not in out.split("nm-drawio")[0]


def test_build_asset_command_dispatch():
    import zlib, base64  # noqa: F401
    real = shutil.which("true") or shutil.which("sh")   # 一个肯定存在的可执行文件
    cfg = {".drawio": [real, "{file}"], ".svg": real}
    cmd, via = editor_launcher.build_asset_command(cfg, "/tmp/x.drawio")
    assert cmd == [real, "/tmp/x.drawio"] and via == "image_editors['.drawio']"
    cmd, via = editor_launcher.build_asset_command(cfg, "/tmp/x.drawio.svg")
    assert cmd[0] == real and via == "image_editors['.svg']"
    cmd, via = editor_launcher.build_asset_command({}, "/tmp/x.png")
    assert via == "系统默认程序" and "{file}" not in " ".join(cmd)
    cmd, err = editor_launcher.build_asset_command({".png": ["definitely-not-a-real-binary-xyz", "{file}"]}, "/tmp/x.png")
    assert cmd is None and "找不到编辑器命令" in err


def test_browser_renders_drawio_offline_and_has_edit_button(tmp_path: Path):
    src = "# T\n\n架构：\n\n![架构](_static/arch.drawio){width=200px}\n\n![矢量](_static/v.drawio.svg)\n"
    ui = _make_project(tmp_path, src)
    root = ui.parent.parent
    (root / "_static").mkdir(exist_ok=True)
    (root / "_static" / "arch.drawio").write_text(PLAIN, encoding="utf-8")
    # 一个真的 svg（.drawio.svg 自带图，走 <img>）
    (root / "_static" / "v.drawio.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><content></content></svg>', encoding="utf-8")
    from notemanager.builder import full_build
    full_build(root)
    page = ui / "a.html"
    html = page.read_text(encoding="utf-8")
    assert 'class="nm-drawio" data-nm-src="_static/arch.drawio" style="width:200px"' in html
    assert (ui / "_static" / "drawio-viewer-static.min.js").is_file() and (ui / "_static" / "nm-drawio.js").is_file()

    opened = {}
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); body = json.loads(self.rfile.read(n) or b"{}")
            opened.update(body)
            resp = json.dumps({"ok": True, "editor": "drawio", "via": "image_editors['.drawio']"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp))); self.end_headers(); self.wfile.write(resp)
        def translate_path(self, pth):
            pth = pth.split("?")[0]
            return super().translate_path(pth[5:] if pth.startswith("/p/0/") else pth)
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), lambda *a, **k: H(*a, directory=str(page.parent), **k))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port); ws = None
    try:
        ws = _cdp_page_ws(port); ws.call(1, "Page.enable")
        ws.call(2, "Page.navigate", {"url": f"http://127.0.0.1:{srv.server_address[1]}/p/0/a.html"}); ws.wait_event("Page.loadEventFired", timeout=30)
        probe = """(function () { return new Promise(function (resolve) {
          var t0 = Date.now();
          (function poll() {
            var d = document.querySelector('.nm-drawio');
            var ok = d && d.querySelector('svg') && /Client/.test(d.textContent || '') && d.querySelector('.nm-image-edit-btn');
            if (ok || Date.now() - t0 > 12000) {
              var out = {svg: !!ok, viewer: typeof window.GraphViewer, cls: d && d.className,
                         drawioEdit: !!d.querySelector('.nm-image-edit-btn'),
                         drawioBtns: Array.prototype.map.call(d.querySelectorAll('.nm-image-actions button'), function (b) { return b.textContent; }).join(','),
                         drawioOverlay: !!d.querySelector('.nm-annotation-layer'),
                         imgEdit: !!document.querySelector('.nm-annotated-media .nm-image-edit-btn'),
                         text: (d.textContent || '').slice(0, 40),
                         svgW: Math.round(d.querySelector('svg').getBoundingClientRect().width)};   // {width=200px} 要真的把图缩小
              try { d.querySelector('.nm-image-edit-btn').click(); } catch (e) {}
              setTimeout(function () { out.status = (d.querySelector('.nm-image-edit-status') || {}).textContent; resolve(JSON.stringify(out)); }, 300);
              return;
            }
            setTimeout(poll, 200);
          })();
        }); })()"""
        r = ws.call(3, "Runtime.evaluate", {"expression": probe, "awaitPromise": True, "returnByValue": True})
        out = json.loads(r["result"]["value"])
        assert out["svg"], out
        assert out["drawioEdit"] and out["imgEdit"], out
        # drawio 特殊处理：只有“编辑”（缩放用 viewer 工具栏，标注在 draw.io 里画），没有叠层
        assert out["drawioBtns"] == "编辑" and out["drawioOverlay"] is False, out
        assert 190 <= out["svgW"] <= 215, out
        assert opened.get("project") == 0 and opened.get("path") == "_static/arch.drawio", opened
        assert "drawio" in out["status"], out
    finally:
        if ws: ws.close()
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
        srv.shutdown(); srv.server_close()


def test_editor_command_resolves_which_and_translates_launch_errors(monkeypatch):
    """Windows 上 `code` 是 code.cmd：以前只用 which 做“检查”、Popen 仍传裸 `code`，CreateProcess 只补 .exe，
    于是检查通过、启动报 [WinError 2]。现在把 which 解析到的路径真正用上；.cmd/.bat 经 cmd.exe；
    启动异常翻译成能行动的说明。"""
    from notemanager import editor_launcher as L
    import subprocess as _sp

    real = shutil.which("true") or shutil.which("sh")
    monkeypatch.setattr(L.shutil, "which", lambda name: real if name == "code" else None)
    cmd, err = L.build_editor_command("code {file}", "/tmp/x.md")
    assert err is None and cmd[0] == real and cmd[1] == "/tmp/x.md", (cmd, err)

    monkeypatch.setattr(L.shutil, "which", lambda name: None)
    cmd, err = L.build_editor_command("code {file}", "/tmp/x.md")
    assert cmd is None and "找不到编辑器命令: code" in err and "PATH" in err, err

    # .cmd/.bat 的引号包裹：cmd /c 会剥首尾引号，所以整段再包一层
    monkeypatch.setattr(L.os, "name", "nt")
    assert L._is_cmd_script(r"C:\Tools\code.cmd") and not L._is_cmd_script(r"C:\Tools\Code.exe")
    plain = L._wrap_cmd_script([r"C:\Tools\code.cmd", r"D:\a b.md"])
    assert plain[:3] == ["cmd.exe", "/d", "/c"] and plain[3] == _sp.list2cmdline([r"C:\Tools\code.cmd", r"D:\a b.md"]), plain
    spaced = L._wrap_cmd_script([r"C:\Program Files\code.cmd", r"D:\a b.md"])
    assert spaced[3] == '"' + _sp.list2cmdline([r"C:\Program Files\code.cmd", r"D:\a b.md"]) + '"', spaced

    class WinErr(OSError):
        winerror = 2
    msg = L._friendly_launch_error(WinErr(2, "系统找不到指定的文件。"), "code.cmd")
    assert "启动编辑器失败（code.cmd）" in msg and "PATH" in msg
    msg = L._friendly_launch_error(RuntimeError("weird"), "x")
    assert "weird" in msg
    monkeypatch.undo()
