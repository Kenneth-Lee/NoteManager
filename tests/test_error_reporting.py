"""页面级错误上报：脚本异常弹底部横幅（可复制），编辑器挂载失败写进源码面板而不是一片空白。"""
from __future__ import annotations

from pathlib import Path

from test_browser_editor_smoke import _make_project, _run_browser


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
