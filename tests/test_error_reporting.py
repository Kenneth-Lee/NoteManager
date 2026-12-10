"""页面级错误上报：脚本异常弹底部横幅（可复制），编辑器挂载失败写进源码面板而不是一片空白。"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from test_browser_editor_smoke import _make_project, _run_browser

# 模拟工程首页：有 window/document 的最小桩，但没有 CodeMirror（模板对无源码页不加载它）。
_LOAD_WITHOUT_CODEMIRROR_JS = """\
global.window = global;
global.document = {
  readyState: 'loading',
  addEventListener: function () {},
  getElementById: function () { return null; }
};
global.navigator = {};
require(process.argv[2]);
"""


def test_script_error_shows_toast(tmp_path: Path):
    ui = _make_project(tmp_path, "# T\n\n正文\n")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    setTimeout(function () { throw new Error('boom-in-timer'); }, 10);
    Promise.reject(new Error('boom-promise'));
    setTimeout(function () {
      var t = document.getElementById('nm-error-toast');
      out.shown = !!t && t.classList.contains('show');
      out.count = t ? t.querySelector('.nm-error-count').textContent : '';
      t.querySelector('.nm-error-toggle').click();
      var body = t.querySelector('.nm-error-body').textContent;
      out.hasTimer = body.indexOf('boom-in-timer') >= 0;
      out.hasPromise = body.indexOf('boom-promise') >= 0;
      out.hasPage = body.indexOf('page: ') >= 0 && body.indexOf('a.html') >= 0;
      out.errors = window.__nmErrors.length;
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["shown"] and r["hasTimer"] and r["hasPromise"] and r["hasPage"], r
    assert r["errors"] == 2 and "2 处" in r["count"], r


def test_editor_mount_failure_is_visible(tmp_path: Path):
    ui = _make_project(tmp_path, "# T\n\n正文\n")
    # 让 CodeMirror 在 nm-source-view 挂载前消失，模拟 codemirror.js 没加载到
    script = """<script>
Object.defineProperty(window, 'CodeMirror', { get: function () { return undefined; }, configurable: true });
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      var el = document.querySelector('#nm-editor-mount .nm-mount-error');
      out.msg = el ? el.textContent : '';
      out.toast = !!document.getElementById('nm-error-toast');
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert "编辑器初始化失败" in r["msg"] and "CodeMirror" in r["msg"], r
    assert r["toast"], r


def test_source_view_script_loads_without_codemirror(tmp_path: Path):
    """无源码页（工程首页）不加载 codemirror.js：nm-source-view.js 顶层不得直接引用 CodeMirror。

    回归：``"+`` / ``"*`` 剪贴板寄存器的定义挪进 nm-source-view.js 后，没有 CodeMirror 的
    首页在 ``CodeMirror.Vim`` 处抛 ReferenceError（浏览器里表现为底部“页面脚本错误”横幅）。
    这里用 Node 的最小页面桩直接加载脚本，比浏览器测试更早、更稳定地兜住这类顶层未定义引用。
    """
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    driver = tmp_path / "load-without-codemirror.js"
    driver.write_text(_LOAD_WITHOUT_CODEMIRROR_JS, encoding="utf-8")
    asset = Path(__file__).resolve().parents[1] / "notemanager" / "renderer" / "assets" / "nm-source-view.js"
    r = subprocess.run([node, str(driver), str(asset)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def test_landing_page_has_no_script_errors(tmp_path: Path):
    """工程首页加载后不应产生任何页面脚本错误（无源码页没有 CodeMirror，必须静默跳过）。"""
    ui = _make_project(tmp_path, "# T\n\n正文\n")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  document.title = JSON.stringify({
    hasCodeMirror: typeof window.CodeMirror !== 'undefined',
    errors: (window.__nmErrors || []).map(function (e) { return String(e && e.text || e); })
  });
}, 300); });
</script>"""
    r = _run_browser(ui / "index.html", script)
    assert "error" not in r, r
    assert r["hasCodeMirror"] is False, r
    assert r["errors"] == [], r
