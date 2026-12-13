"""Vim 键位下 :w <文件> / :wq <文件> / :q! 与“多余字符”防御（真浏览器，走 CodeMirror 的 ex 分发）。

以前 :w 的文件名参数被 vim.js 内置实现丢掉，`:w ~/tmp/1.rst` 实际保存了当前笔记而目标文件没写。
现在：:w <文件> 写缓冲区到该文件、当前笔记不动；:wq <文件> 写完离开；不接参数的命令带多余字符
一律 E488；:q! 丢弃修改直接离开。"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_browser_editor_smoke import _make_project, _run_browser  # noqa: E402

SCRIPT = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {posts: []};
  var steps = [];
  var realFetch = window.fetch;
  window.fetch = function (url, opts) {
    url = String(url);
    if (url !== '/api/write_file' && url !== '/api/save_source') return realFetch.apply(this, arguments);
    var body = {};
    try { body = JSON.parse(opts && opts.body || '{}'); } catch (e) {}
    out.posts.push([url, body]);
    return new Promise(function (resolve) {
      setTimeout(function () {
        var payload = {ok: true}, status = 200;
        if (url === '/api/save_source') payload = {ok: true, globals_pending: false};
        if (url === '/api/write_file') {
          if (body.path === '/tmp/e13.rst') { payload = {ok: false, error: 'E13: 文件已存在 (请加 ! 强制执行): /tmp/e13.rst'}; status = 400; }
          else if (body.path === 'notes/a.rst') { payload = {ok: false, same_file: true, path: '/proj/notes/a.rst'}; }
          else { payload = {ok: true, path: '/resolved/' + body.path.replace(/^.*\\//, '')}; }
        }
        resolve({ok: status === 200, status: status, json: function () { return Promise.resolve(payload); }});
      }, 30);
    });
  };
  function status() { return (document.getElementById('nm-source-status') || {}).textContent || ''; }
  function renderActive() { var t = document.querySelector('.nm-tab[data-tab="render"]'); return !!(t && t.classList.contains('active')); }
  function run(cmd) { return function (next) { CodeMirror.Vim.handleEx(window.__nmCM, cmd); setTimeout(next, 150); }; }
  function check(name, fn) { return function (next) { try { out[name] = fn(); } catch (e) { out[name] = 'ERR ' + e; } setTimeout(next, 0); }; }
  try {
    var cm = window.__nmCM; cm.setOption('keyMap', 'vim'); cm.focus();
    out.value = cm.getValue();
    /* 页面默认停在渲染页签；先进源码页签，“是否离开编辑器”才有意义 */
    steps.push(function (next) { document.querySelector('.nm-tab[data-tab="source"]').click(); setTimeout(next, 200); });
    steps.push(check('inSource', function () { return {render: renderActive()}; }));
    steps.push(run('w /tmp/out.rst'));
    steps.push(check('afterW', function () { return {status: status(), render: renderActive(), last: out.posts[out.posts.length - 1]}; }));
    steps.push(run('w! /tmp/out.rst'));
    steps.push(check('afterWForce', function () { return out.posts[out.posts.length - 1][1].overwrite; }));
    steps.push(run('w /tmp/my\\ file.rst'));          /* Vim 的空格转义：文件名是 "my file.rst" */
    steps.push(check('afterEscaped', function () { return out.posts[out.posts.length - 1][1].path; }));
    steps.push(run('w /tmp/e13.rst'));
    steps.push(check('afterE13', function () { return status(); }));
    steps.push(run('w ! cat'));
    steps.push(check('afterWPipe', function () {
      return {status: status(), wroteCat: out.posts.some(function (p) { return p[1].path === 'cat'; })};
    }));
    steps.push(run('cc 3'));
    steps.push(check('afterCc3', function () { return status(); }));
    steps.push(run('q foo'));
    steps.push(check('afterQFoo', function () { return {status: status(), render: renderActive()}; }));
    steps.push(run('split foo'));
    steps.push(check('afterSplitFoo', function () { return status(); }));
    steps.push(run('set tw=99'));
    steps.push(run('set tw?'));
    steps.push(check('afterSet', function () { return status(); }));
    steps.push(run('w notes/a.rst'));
    steps.push(check('afterSameFile', function () { return {status: status(), last: out.posts[out.posts.length - 1][0]}; }));
    steps.push(run('wq /tmp/out.rst'));
    steps.push(check('afterWqFile', function () { return {status: status(), render: renderActive(), dirty: window.__nmDirty, posts: out.posts.length}; }));
    /* 回到源码页签，改脏缓冲区后 :q! 不追问直接离开 */
    steps.push(function (next) { document.querySelector('.nm-tab[data-tab="source"]').click(); setTimeout(next, 150); });
    steps.push(function (next) { cm.setValue(cm.getValue() + 'dirty\\n'); setTimeout(function () { next(); }, 100); });
    steps.push(run('q!'));
    steps.push(check('afterQBang', function () { return {render: renderActive(), dirty: window.__nmDirty}; }));
    /* 页面命令行同一套防御 */
    steps.push(check('nmex', function () {
      var a = window.NmEx.run('render', 'split foo');
      var b = window.NmEx.run('render', 'help 搜索');
      return {splitFoo: a && a.message, helpErr: !!(b && b.error)};
    }));
    (function go(i) { if (i >= steps.length) { document.title = JSON.stringify(out); return; } steps[i](function () { go(i + 1); }); })(0);
  } catch (e) { out.error = String(e && e.stack || e); document.title = JSON.stringify(out); }
}, 800); });
</script>"""


def test_ex_write_file_and_trailing_characters(tmp_path):
    ui = _make_project(tmp_path, "标题\n=====\n\n第一行\n", ext=".rst")
    r = _run_browser(ui / "a.html", SCRIPT, api_handler=lambda h: None, budget_ms=7000)
    assert "error" not in r, r
    expect_content = r["value"] + "\n"           # 编辑器值去掉末尾换行，写盘时补回（和 :w 一致）

    assert r["inSource"] == {"render": False}, r
    w = r["afterW"]
    assert w["status"] == '"/resolved/out.rst" ' + str(len(expect_content.splitlines())) + ' 行已写入', w
    assert w["render"] is False, "写入别的文件后应留在编辑器"
    assert w["last"][0] == "/api/write_file" and w["last"][1]["path"] == "/tmp/out.rst", w
    assert w["last"][1]["content"] == expect_content and w["last"][1]["overwrite"] is False, w
    assert w["last"][1]["source_rel_path"] == "a.rst", w

    assert r["afterWForce"] is True, r                          # :w! <文件> → overwrite
    assert r["afterEscaped"] == "/tmp/my file.rst", r           # "\ " 转义的空格还原（Vim 写法）
    assert r["afterE13"].startswith("E13"), r                   # 服务端的 Vim 错误号原样显示
    assert r["afterQFoo"] == {"status": "E488: 多余的尾部字符：foo", "render": False}, r   # :q foo 不执行
    assert r["afterSplitFoo"].startswith("E488"), r
    # `:w ! cmd` 是“送给外部命令”，没实现——不能把它当成文件名写出去
    assert r["afterWPipe"]["status"].startswith("不支持 :w !") and r["afterWPipe"]["wroteCat"] is False, r
    assert not r["afterCc3"].startswith("E488"), r                 # 诊断命令 :cc <n> 接参数，不误报
    assert r["afterSet"] == "tw=99", r                           # 接参数的命令照常：设置生效、查询回显
    assert r["afterSameFile"]["last"] == "/api/save_source", r   # 写回自己 = 普通 :w
    assert r["afterSameFile"]["status"] in ("已保存", "已保存，渲染已同步"), r

    wq = r["afterWqFile"]
    assert wq["render"] is True and wq["dirty"] is False, "wq <文件> 写完应离开编辑器"
    assert wq["status"].startswith('"/resolved/out.rst"'), wq

    q = r["afterQBang"]
    assert q == {"render": True, "dirty": False}, "q! 丢弃修改直接离开，不追问"

    nm = r["nmex"]
    assert nm["splitFoo"] == "E488: 多余的尾部字符：foo", nm
    assert nm["helpErr"] is False, nm
