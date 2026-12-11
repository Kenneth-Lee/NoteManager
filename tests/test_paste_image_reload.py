"""编辑区 Ctrl+V 粘贴图片：上传期间页面不能被 build_complete 整页 reload。

服务端把图片写进 _static 后，watcher/别的标签页的构建都会广播 build_complete；上传响应要等资源
同步完才回来，这时编辑器还没被标成“有未保存修改”，build_complete 处理器会整页 reload——
用户看到的就是“insert 模式 Ctrl+V 直接退出编辑，图片也没插进来”。现在上传/导入期间置
``__nmSuppressBuildReload``（和 :w 留在编辑框同一条路：期间只做渲染面板局部刷新），请求结束后再留 3 秒。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

SCRIPT = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var cm = window.__nmCM;
    var realFetch = window.fetch;
    out.sseReloadGuard = typeof window.__nmRefreshRenderPanel === 'function';
    window.fetch = function (url) {
      if (url !== '/api/paste_image') return realFetch.apply(this, arguments);
      out.inflight = window.__nmSuppressBuildReload;          /* 请求在途：必须处于抑制窗口 */
      return new Promise(function (resolve) {
        setTimeout(function () {
          resolve({ ok: true, json: function () { return Promise.resolve({
            ok: true, insert_markdown: '![](_static/x.png)', insert_rst: '.. image:: _static/x.png' }); } });
        }, 300);
      });
    };
    /* 真实粘贴事件的 clipboardData 来自系统剪贴板；脚本造的 DataTransfer 不接受文件项
       （items.add 后 kind 仍是 string），所以直接给事件对象挂一个 clipboardData */
    var file = new File([new Blob(['png'], {type: 'image/png'})], 'clip.png', {type: 'image/png'});
    var ev = new Event('paste', {bubbles: true, cancelable: true});
    Object.defineProperty(ev, 'clipboardData', { value: {
      items: [{ type: 'image/png', kind: 'file', getAsFile: function () { return file; } }],
      getData: function () { return ''; }
    } });
    cm.getInputField().dispatchEvent(ev);
    out.preventDefaulted = ev.defaultPrevented;               /* 图片被接管，不当文本粘贴 */
    setTimeout(function () {
      out.afterResponse = window.__nmSuppressBuildReload;     /* 响应已回：窗口还开着 */
      out.inserted = cm.getValue().indexOf('.. image:: _static/x.png') >= 0;
      out.status = (document.getElementById('nm-source-status') || {}).textContent;
      setTimeout(function () {
        out.released = window.__nmSuppressBuildReload === false;   /* 3 秒后放开 */
        out.stillInserted = cm.getValue().indexOf('.. image:: _static/x.png') >= 0;
        document.title = JSON.stringify(out);
      }, 3200);
    }, 700);
  } catch (e) { document.title = JSON.stringify({error: String(e && e.stack || e)}); }
}, 800); });
</script>"""


def test_paste_image_suppresses_page_reload(tmp_path):
    ui = _make_project(tmp_path, "# T\n\n第一行\n\n第二行\n", ext=".rst")
    r = _run_browser(ui / "a.html", SCRIPT, api_handler=lambda h: None, budget_ms=9000)
    assert "error" not in r, r
    assert r["preventDefaulted"] is True, r
    assert r["inflight"] is True, "上传在途时必须抑制整页刷新，实际 %r" % r
    assert r["afterResponse"] is True and r["released"] is True, r
    assert r["inserted"] is True and r["stillInserted"] is True, r
    assert r["status"] == "图片已插入，请保存退出", r
