"""冒号命令的视图名称空间（docs/command-namespaces.md）。"""

from __future__ import annotations

import json
from pathlib import Path

from test_browser_editor_smoke import _make_project, _run_browser


def test_render_view_rejects_source_commands_and_has_its_own(tmp_path: Path):
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var run = function (t) { return window.NmEx.run(window.NmEx.currentView(), t); };
    out.view0 = window.NmEx.currentView();
    out.w = run('w');                                   // 渲染视图没有源码命令
    localStorage.setItem('nm-editor-vim', '1');        // 之后进入源码/分屏时编辑器 ex 可用
    document.querySelector('.nm-tab[data-tab="source"]').click();
    document.querySelector('.nm-tab[data-tab="render"]').click();
    out.names0 = window.NmEx.names('render').indexOf('w') < 0;
    out.diag = run('diag 6');
    out.afterDiag = document.body.getAttribute('data-nm-view');
    out.qDiag = run('q');                            // 诊断分屏里 :q 回诊断页（不是渲染）
    out.viewAfterQ = document.body.getAttribute('data-nm-view');
    document.querySelector('.nm-tab[data-tab="render"]').click();
    out.split = run('split');                         // 渲染视图 :split
    out.afterSplit = document.body.getAttribute('data-nm-view');
    // 分屏 = 源码表 ∪ 诊断表：:w 是编辑器的（此处不真正保存，只验证能解析），:next 可用
    out.wResolvable = !!window.NmEx.resolve('split', 'w');
    out.nextInSplit = !!window.NmEx.resolve('split', 'next');
    out.filterInSplit = !!window.NmEx.resolve('split', 'filter');
    out.qResolvesToSource = window.NmEx.resolve('split', 'q').view === 'source';
    // 渲染视图有自己的命令
    out.renderNames = window.NmEx.names('render').filter(function (n) { return ['q', 'split', 'diag', 'external', 'help'].indexOf(n) >= 0; });
    setTimeout(function () { try { out.cursorAfterDiag = window.__nmCM.getCursor().line + 1; } catch (e) {} document.title = JSON.stringify(out); }, 500);
    return;
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["view0"] == "render", r
    assert r["w"]["error"] is True and "渲染视图没有命令 w" in r["w"]["message"], r
    assert r["names0"] is True, r
    assert r["afterDiag"] == "split-diag" and r["cursorAfterDiag"] == 6, r
    assert r["afterSplit"] == "split", r
    assert r["wResolvable"] and r["nextInSplit"] and r["filterInSplit"], r
    assert r["qResolvesToSource"] is True, r
    assert r["renderNames"] == ["diag", "external", "help", "q", "split"], r


def test_diag_view_commands_and_keys(tmp_path: Path):
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope-a` 未解析\n\n:ref:`nope-b` 未解析\n", ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    out.view = window.NmEx.currentView();
    var run = function (t) { return window.NmEx.run(window.NmEx.currentView(), t); };
    // 诊断视图自己的单键只在 warnings 视图；分屏里属于编辑器
    out.singleKeys = ['n', 'j'].every(function (k) { return !!window.NmEx.resolve('warnings', k) === false; });
    out.warnNames = window.NmEx.names('warnings').filter(function (n) { return ['next', 'cn', 'prev', 'cp', 'first', 'cfirst', 'last', 'clast', 'goto', 'cc', 'filter', 'split', 'abandon', 'qa', 'q', 'help'].indexOf(n) >= 0; });
    // 诊断页（源码不可见）：next/prev 只在列表里移动当前项，不开分屏；当前项默认第一条（第 6 行）
    out.current0 = (window.nmDiag.current() || {}).line;
    out.next1 = run('cn'); out.current1 = (window.nmDiag.current() || {}).line;
    out.viewAfterNext = window.NmEx.currentView();   // 仍是 warnings（归一后同名）
    out.viewFlag = document.body.getAttribute('data-nm-view');
    out.next2 = run('next'); out.current2 = (window.nmDiag.current() || {}).line;
    out.prev = run('prev'); out.currentPrev = (window.nmDiag.current() || {}).line;
    out.goto = run('cc 2'); out.currentGoto = (window.nmDiag.current() || {}).line;
    out.viewAfterGotoStays = document.body.getAttribute('data-nm-view');
    out.currentRowMarked = !!document.querySelector('.nm-review-item.current');
    // 页面级单键（事件从 document 发出，列表不必有焦点）：j/k 在列表里移动，不开分屏
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'j', bubbles: true})); out.keyJ = (window.nmDiag.current() || {}).line;
    out.viewAfterJ = document.body.getAttribute('data-nm-view');
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'k', bubbles: true})); out.keyK = (window.nmDiag.current() || {}).line;
    out.focusTarget = document.activeElement && document.activeElement.id;
    out.cursorBeforeEnter = window.__nmCM.getCursor().line + 1;
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
    out.viewAfterEnter = document.body.getAttribute('data-nm-view');
    out.cursorAfterEnter = window.__nmCM.getCursor().line + 1;
    out.splitFlag = document.body.classList.contains('nm-split-diag');
    out.filter = run('filter info'); out.infoVisible = Array.prototype.filter.call(document.querySelectorAll('#nm-review-list > .nm-review-item'), function (e) { return e.className.indexOf('info') >= 0; }).length;
    out.filterList = run('filter');
    out.filterBad = run('filter debug');
    out.abandon = run('abandon');                    // 不在 quickfix 模式
    out.nInSplit = run('n');                         // 分屏里单键属于编辑器，不是命令
    out.wInSplitNeedsVim = run('w');
    out.qInSplitNoVim = run('q');                    // 诊断分屏里 :q 回诊断页（不是渲染）
    out.viewAfterQ = document.body.getAttribute('data-nm-view');
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["view"] == "warnings", r
    assert r["warnNames"] == ["abandon", "cc", "cfirst", "clast", "cn", "cp", "filter", "first", "goto", "help", "last", "next", "prev", "q", "qa", "split"], r
    assert r["current0"] == 6 and r["current1"] == 8 and r["viewAfterNext"] == "warnings" and r["viewFlag"] == "warnings", r
    assert r["current2"] == 6 and r["currentPrev"] == 8 and r["currentGoto"] == 8 and r["currentRowMarked"], r
    assert r["viewAfterEnter"] == "split-diag" and r["cursorAfterEnter"] == 8, r   # Enter 才进源码并定位
    assert r["keyJ"] == 6 and r["keyK"] == 8 and r["viewAfterJ"] == "warnings", r
    # 分屏里：列表没有焦点时 j 属于编辑器（不改当前项）
    var_before = r["keyK"]

    assert r["viewAfterGotoStays"] == "warnings", r   # goto 在诊断页只移动当前项
    assert r["infoVisible"] >= 2 and "显示 info" in r["filter"]["message"], r
    assert "error" in r["filterList"]["message"] and r["filterBad"]["error"] is True, r
    assert r["abandon"]["error"] is True, r
    assert "分屏视图没有命令 n" in r["nInSplit"]["message"], r
    assert r["wInSplitNeedsVim"]["error"] is True, r   # 本页未开 Vim：编辑器命令给出提示而不是落到别处
    assert r["qInSplitNoVim"] is None and r["viewAfterQ"] == "warnings", r


def test_render_colon_key_opens_cmdline_and_rejects_w(tmp_path: Path):
    ui = _make_project(tmp_path, "# T\n\n正文\n")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.dispatchEvent(new KeyboardEvent('keydown', {key: ':', bubbles: true}));
    var bar = document.querySelector('.nm-cmd-line');
    out.open = !!bar && !bar.hidden;
    var input = bar.querySelector('.nm-cmd-input');
    input.value = 'w';
    input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
    out.msg = bar.querySelector('.nm-cmd-msg') ? bar.querySelector('.nm-cmd-msg').textContent : bar.textContent;
    out.dirty = window.__nmDirty;
    // Tab 补全：渲染表里以 d 开头的只有 diag
    input.value = 'd'; input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', bubbles: true}));
    out.completed = input.value; out.viewAtEnd = window.NmEx.currentView(); out.renderD = window.NmEx.names('render', 'd'); out.splitBtn = !!document.getElementById('nm-split-btn');
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["open"] is True, r
    assert "渲染视图没有命令 w" in r["msg"], r
    assert r["dirty"] in (False, None, "false"), r
    assert r["completed"] == "diag ", r


def test_diag_info_hidden_hint_and_shown_navigable(tmp_path: Path):
    """只有 info 记录的页面：默认隐藏 → next 给出提示；显示后 cn 走到 info 记录。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n.. _ref: x.rst\n\n.. note::\n\n   提示一\n\n第二段\n", ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="warnings"]').click();
    out.levels = window.nmDiag.state.records.map(function (r) { return r.level + ':' + r.line; });
    out.n0 = window.nmDiag.next();
    out.hint = document.querySelector('.nm-review-nav-pos').textContent;
    window.NmEx.run(window.NmEx.currentView(), 'filter info');
    out.n1 = window.nmDiag.next();
    out.cur1 = (window.nmDiag.current() || {}).line;
    out.view = document.body.getAttribute('data-nm-view');
    window.NmEx.run(window.NmEx.currentView(), 'filter info');
    out.n2 = window.nmDiag.next();
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    infos = [x for x in r["levels"] if x.startswith("info:")]
    assert infos, r
    assert r["n0"] is None and "info" in r["hint"], r
    assert r["n1"] and r["cur1"] == int(infos[0].split(":")[1]) and r["view"] == "warnings", r
    assert r["n2"] is None, r


def test_diag_commands_reachable_from_codemirror_ex_dialog(tmp_path: Path):
    """Vim 键位下 `:` 进的是 CodeMirror 自己的 ex 对话框：诊断命令必须也登记在 CodeMirror.Vim 里。
    （走 CodeMirror.Vim.handleEx，与对话框回车执行是同一条路）"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n.. _r: x.rst\n\n.. note::\n\n   提示\n\n第二段\n\n:ref:`nope` 未解析\n", ext=".rst")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    localStorage.setItem('nm-editor-vim', '1');
    document.querySelector('.nm-tab[data-tab="source"]').click();
    setTimeout(function () {
      try {
        var cm = window.__nmCM;
        out.vim = !!(cm.state && cm.state.vim);
        window.NmEx.run(window.NmEx.currentView(), 'diag');
        window.NmEx.run(window.NmEx.currentView(), 'filter info');
        out.view = document.body.getAttribute('data-nm-view');
        var st = function () { return (cm.getCursor().line + 1) + ':' + ((window.nmDiag.current() || {}).line); };
        out.s0 = st();
        CodeMirror.Vim.handleEx(cm, 'cn'); out.s1 = st();
        CodeMirror.Vim.handleEx(cm, 'cn'); out.s2 = st();
        CodeMirror.Vim.handleEx(cm, 'cp'); out.s3 = st();
        CodeMirror.Vim.handleEx(cm, 'cc 1'); out.s4 = st();
        out.dialog = ((document.querySelector('.CodeMirror-dialog') || {}).textContent || '');
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 400);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["vim"] and r["view"] == "split-diag", r
    assert r["s1"] != r["s0"] and r["s2"] != r["s1"] and r["s3"] == r["s1"], r
    assert r["s4"].split(":")[1] == r["s1"].split(":")[1], r   # cc 1 回到第一条
    assert "Not an editor command" not in r["dialog"], r


def test_quickfix_mode_single_sequence_across_files(tmp_path: Path):
    """quickfix 模式：整份列表是一条序列。源码页签（非分屏）里 :cn 在本文件内定位光标；
    走到其他文件的记录时跳页（目标不可达时留下提示），当前项随行（sessionStorage）。"""
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    page = ui / "a.html"
    # 清单顺序（用户排的）就是导航顺序：a.rst:6 → sub/b.md:4 → a.rst:3，不按行号重排
    lines = ["a.rst:6:6: error: :ref:`nope` 在这里未解析", "sub/b.md:4:1: error: 别的笔记", "a.rst:3:1: warn: 第一段"]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-t.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); handler.rfile.read(length)
        body = json.dumps({"ok": True, "targets": {
            "a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"},
            "sub/b.md": {"kind": "external", "project": -1, "url": None},
        }}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(body))); handler.end_headers(); handler.wfile.write(body)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    document.querySelector('.nm-tab[data-tab="source"]').click();
    out.view = document.body.getAttribute('data-nm-view');
    out.qfClass = document.body.classList.contains('nm-qf');
    out.view2 = window.NmEx.currentView();
    out.resolveCn = JSON.stringify(window.NmEx.resolve(out.view, 'cn'));
    var run = function (t) { return window.NmEx.run(window.NmEx.currentView(), t); };
    var st = function () { return (window.__nmCM.getCursor().line + 1) + ':' + ((window.nmDiag.current() || {}).path || '') + ':' + ((window.nmDiag.current() || {}).line); };
    out.s0 = st();
    run('cn'); out.s1 = st(); out.viewAfter1 = document.body.getAttribute('data-nm-view');   // 跳到别的文件（目标不可达：提示 + 当前项随行）
    run('cp'); out.s0b = st();
    run('cn'); out.s2 = st();
    out.stored = sessionStorage.getItem('nm-qf-current');
    out.status = (document.getElementById('nm-source-status') || {}).textContent;
    run('cn'); out.s3 = st();   // 从不可达记录再往前，继续沿清单走
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-t.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["view"] == "source" and r["qfClass"] and r["resolveCn"].find("warnings") >= 0, r
    assert r["s0"].endswith(":a.rst:6"), r   # 默认当前 = 清单第一条（进入页面时光标不强制移动）
    assert r["s0b"].endswith(":a.rst:6") and r["s0b"].startswith("6:"), r   # cp 从别的文件回来：同文件直接定位光标
    assert r["s1"].endswith(":sub/b.md:4"), r
    assert r["stored"] and r["stored"].endswith("sub/b.md|4|1|别的笔记"), r
    assert r["s2"].endswith(":sub/b.md:4"), r
    assert r["s3"].endswith(":a.rst:3") and r["s3"].startswith("3:"), r
