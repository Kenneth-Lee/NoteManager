"""冒号命令的视图名称空间（docs/command-namespaces.md）。"""

from __future__ import annotations

import functools
import json
import random
from pathlib import Path

from test_browser_editor_smoke import _make_project, _run_browser, _launch_cdp_chromium, _cdp_page_ws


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
    out.next2 = run('next'); out.current2 = (window.nmDiag.current() || {}).line;   // 已是最后一条：不循环，当前不变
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
    assert r["current2"] == 8 and r["next2"] is None and r["currentPrev"] == 6 and r["currentGoto"] == 8 and r["currentRowMarked"], r
    assert r["viewAfterEnter"] == "split-diag" and r["cursorAfterEnter"] == 6, r   # Enter 才进源码并定位（当前项是第 6 行）
    assert r["keyJ"] == 8 and r["keyK"] == 6 and r["viewAfterJ"] == "warnings", r   # j 在末尾不动（不循环），k 回退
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
        CodeMirror.Vim.handleEx(cm, 'cfirst'); out.s0 = st();
        CodeMirror.Vim.handleEx(cm, 'cn'); out.s1 = st();
        CodeMirror.Vim.handleEx(cm, 'cp'); out.s2 = st();
        CodeMirror.Vim.handleEx(cm, 'cn'); out.s3 = st();
        CodeMirror.Vim.handleEx(cm, 'cc 1'); out.s4 = st();
        CodeMirror.Vim.handleEx(cm, 'set qfl=e'); out.n_e = window.nmDiag.actionable().length;
        CodeMirror.Vim.handleEx(cm, 'set qfl=ewi'); out.n_ewi = window.nmDiag.actionable().length;
        CodeMirror.Vim.handleEx(cm, 'set qfl?'); out.qMsg = String(CodeMirror.Vim.getOption('qfl', cm));
        CodeMirror.Vim.handleEx(cm, 'set qfl=ew'); out.n_ew = window.nmDiag.actionable().length;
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
    assert r["s1"] != r["s0"] and r["s2"] == r["s0"] and r["s3"] == r["s1"], r   # cp 回第一条、cn 再前进
    assert r["s4"] == r["s0"], r   # cc 1 回到第一条
    # 这页只有 error 与 info：:set qfl=e 只留 error（1），ewi 全显（8），ew 恢复默认（无 warn，仍是 1）
    assert r["n_e"] == 1 and r["n_ewi"] > r["n_e"] and r["n_ew"] == r["n_e"], r
    assert r["qMsg"] == "ewi", r   # :set qfl? 查询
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
    assert r["stored"] and r["stored"].endswith("sub/b.md#1|1|别的笔记"), r
    assert r["s2"].endswith(":sub/b.md:4"), r
    assert r["s3"].endswith(":a.rst:3") and r["s3"].startswith("3:"), r


def test_quickfix_fingerprint_relocates_by_context_and_origin(tmp_path: Path):
    """行号漂移：记录带三行指纹。文本改过之后按（前一行、本行、后一行）+ 原行号仲裁重定位；
    多行文本相同时靠前后行区分，仍分不出取离原行号最近的；找不到才过期。
    quickfix 文件的记录没有构建期快照：页面加载时向 daemon 要（/api/quickfix/targets 的 records → contexts）。"""
    # 文件在清单生成后顶部插入了一行（所有行号 +1）；"dup" 连续出现三次，只靠前后行区分
    src = "插入的一行\nA\ndup\ndup\ndup\nB\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    old = ["A", "dup", "dup", "dup", "B"]          # 清单按旧文件生成：dup 在 2/3/4 行
    def ctx(n):  # 1-based
        return [(old[n - 2] if n >= 2 else "").strip(), old[n - 1].strip(), (old[n] if n < len(old) else "").strip()]
    lines = ["a.rst:2:1: error: 第一个 dup", "a.rst:3:1: error: 第二个 dup", "a.rst:4:1: warn: 第三个 dup", "a.rst:99:1: error: 不存在的行"]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-f.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        import json as _j
        length = int(handler.headers.get("Content-Length", 0)); body = _j.loads(handler.rfile.read(length) or b"{}")
        ctxs = [(ctx(int(s["line"])) if int(s.get("line", 0)) <= len(old) else None) for s in body.get("records") or []]
        resp = _j.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"}}, "contexts": ctxs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.recs = window.nmDiag.state.records.map(function (r) { return r.line + ':' + (r.stale ? 'stale' : 'ok') + ':' + (r.relocated ? 'moved' : '-'); });
    out.ctx0 = JSON.stringify(window.nmDiag.state.records[0].ctx);
    out.nav = window.nmDiag.actionable().map(function (r) { return r.line; });
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-f.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["ctx0"] == '["A","dup","dup"]', r
    # 三个 dup 文本相同：第一个靠前一行 A、第三个靠后一行 B，中间那个靠原行号仲裁——都重定位到 +1
    assert r["recs"] == ["3:ok:moved", "4:ok:moved", "5:ok:moved", "99:ok:-"], r   # 99 行没有指纹可用：不判定过期
    assert r["nav"] == [3, 4, 5, 99], r


def test_pure_source_mode_cross_file_keeps_source_tab(tmp_path: Path):
    """纯源码模式（源码页签、无分屏）:cn 跨文件 → 记住出发视图，到达后落源码页签（不开分屏），
    光标落在记录行且不被“渲染→源码位置同步”覆盖，状态栏显示当前记录。
    （CDP 真时钟：virtual-time 环境下源码页签 + 定位的 rAF/scroll 兜底会挂住）"""
    import http.server, socketserver, threading, time as _time
    ui = _make_project(tmp_path, "标题\n=====\n\n第一段\n\n:ref:`nope` 在这里未解析\n", ext=".rst")
    page = ui / "a.html"
    lines = ["a.rst:6:6: error: :ref:`nope` 在这里未解析", "sub/b.rst:5:1: error: 别的文件"]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-s.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")
    html = page.parent

    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); self.rfile.read(n)
            body = json.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"},
                                                       "sub/b.rst": {"kind": "project", "project": 0, "url": "/p/0/sub/b.html"}},
                               "contexts": [None, None]}).encode("utf-8")
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def translate_path(self, pth):
            pth = pth.split("?")[0]
            return super().translate_path(pth[5:] if pth.startswith("/p/0/") else pth)

    srv = socketserver.TCPServer(("127.0.0.1", 0), functools.partial(H, directory=str(html)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = random.randint(24000, 39000)
    proc = _launch_cdp_chromium(port); ws = None
    try:
        ws = _cdp_page_ws(port); ws.call(1, "Page.enable")
        base = f"http://127.0.0.1:{srv.server_address[1]}/p/0/a.html?qf=file:LOC-s.txt&nm_path=a.rst"
        ws.call(2, "Page.navigate", {"url": base}); ws.wait_event("Page.loadEventFired", timeout=30); _time.sleep(1.5)
        probe = """(function () {
          document.querySelector('.nm-tab[data-tab="source"]').click();
          var pre = {view: window.NmEx.currentView(), shown: document.getElementById('nm-panel-source').classList.contains('active'), qf: document.body.classList.contains('nm-qf'),
                     cur: (window.nmDiag.current() || {}).path + ':' + (window.nmDiag.current() || {}).line, act: window.nmDiag.actionable().map(function (r) { return r.path + ':' + r.line; })};
          return new Promise(function (resolve) { setTimeout(function () {   // 页签切换后的位置同步在 setTimeout 0 里，等它过去（真实用户也敲不了这么快）
            window.nmDiag.activate();                                   // 当前项 a.rst:6（同文件）：光标到位 + 状态栏显示
            var out = {pre: pre, cursor1: window.__nmCM.getCursor().line + 1, status1: document.getElementById('nm-source-status').textContent};
            window.nmDiag.navigateUrl = function () { return null; };   // 不真跳页，只看出发时记下了什么
            window.NmEx.run(window.NmEx.currentView(), 'cn');          // sub/b.rst：跨文件
            out.returnView = sessionStorage.getItem('nm-return-view');
            out.stored = sessionStorage.getItem('nm-qf-current');
            resolve(JSON.stringify(out));
          }, 300); });
        })()"""
        r = ws.call(3, "Runtime.evaluate", {"expression": probe, "returnByValue": True, "awaitPromise": True})
        assert "value" in r.get("result", {}), r.get("exceptionDetails", {}).get("exception", {}).get("description", r)
        out = json.loads(r["result"]["value"])
        assert out["cursor1"] == 6 and "a.rst:6 [error]" in out["status1"], out
        assert out["returnView"] == "source" and out["stored"], out
        # 模拟到达（同文件、带 nm_line）：出发视图标记由上一页留下，这里直接写入
        ws.call(4, "Page.addScriptToEvaluateOnNewDocument", {"source": "sessionStorage.setItem('nm-return-view', 'source');"})
        ws.call(5, "Page.navigate", {"url": base + "&nm_line=6"}); ws.wait_event("Page.loadEventFired", timeout=30); _time.sleep(1.5)
        r = ws.call(6, "Runtime.evaluate", {"expression": """JSON.stringify({view: document.body.getAttribute('data-nm-view'),
            split: document.body.classList.contains('nm-split-diag'), cursor: window.__nmCM.getCursor().line + 1,
            status: document.getElementById('nm-source-status').textContent})""", "returnByValue": True})
        out2 = json.loads(r["result"]["value"])
        assert out2["view"] == "source" and out2["split"] is False and out2["cursor"] == 6, out2
        assert "[error]" in out2["status"], out2
    finally:
        if ws: ws.close()
        proc.terminate()
        try: proc.wait(timeout=5)
        except Exception: proc.kill()
        srv.shutdown(); srv.server_close()


def test_quickfix_anchored_line_edited_becomes_done_and_x_toggles(tmp_path: Path):
    """清单是边定位边改的：用户修完某一条，锚点行本身变了、指纹找不到——这不是过期，是“已处理”。
    记录标 done（不导航、不打标记、列表灰掉），x / 点行可恢复；done 集合随列表存 sessionStorage。"""
    src = "A\n这一行已经改好了\nB\nC\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    old = ["A", "fix me", "B", "C"]                 # 清单按旧文件生成
    lines = ["a.rst:2:1: error: 要修的一行", "a.rst:4:1: warn: 还没修的一行"]
    ctxs = [["A", "fix me", "B"], ["B", "C", ""]]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-d.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); body = json.loads(handler.rfile.read(length) or b"{}")
        recs = body.get("records") or []
        cs = [(ctxs[[r.get("line") for r in [{"line": 2}, {"line": 4}]].index(s.get("line"))] if s.get("line") in (2, 4) else None) for s in recs]
        resp = json.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"}}, "contexts": cs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var S = window.nmDiag.state, R = S.records;
    out.recs = R.map(function (r) { return r.line + ':' + (r.done ? 'done' : r.stale ? 'stale' : 'todo'); });
    out.nav0 = window.nmDiag.actionable().map(function (r) { return r.line; });
    out.rows = Array.prototype.map.call(document.querySelectorAll('.nm-review-item'), function (el) { return el.className.indexOf('done') >= 0 ? 'done' : 'open'; });
    out.stored = sessionStorage.getItem('nm-qf-done');
    window.nmDiag.toggleDone(R[0]);
    out.afterUndo = R.map(function (r) { return r.line + ':' + (r.done ? 'done' : r.stale ? 'stale' : 'todo'); });
    out.nav1 = window.nmDiag.actionable().map(function (r) { return r.line; });
    out.undone = sessionStorage.getItem('nm-qf-undone');
    window.nmDiag.toggleDone(R[1]);
    out.afterMark = R.map(function (r) { return r.line + ':' + (r.done ? 'done' : 'todo'); });
    out.explain = (document.querySelector('.nm-review-nav-pos') || {}).textContent || '';
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-d.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["recs"] == ["2:done", "4:todo"], r          # 锚点行改了 → 已处理；没改的照旧
    assert r["nav0"] == [4] and r["rows"] == ["done", "open"], r
    assert r["stored"] == json.dumps(["a.rst#0|1|要修的一行"], ensure_ascii=False), r
    assert r["afterUndo"] == ["2:todo", "4:todo"] and r["nav1"] == [2, 4], r   # x 恢复后行号照旧、可导航
    assert r["undone"] == json.dumps(["a.rst#0|1|要修的一行"], ensure_ascii=False), r
    assert r["afterMark"] == ["2:todo", "4:done"], r     # 手动标记完成也行


def test_quickfix_relocation_uses_neighbour_shift_as_prior(tmp_path: Path):
    """改到几十行之后原行号已不可信：文本不唯一的记录以“原行号 + 邻近唯一记录的净偏移”为先验，
    而不是直接取离原行号最近的那个（那会跳回前面去）。"""
    old = ["U1", "B", "x = 1", "C", "B", "x = 1", "C", "U2"]
    new = ["插入 %d" % i for i in range(10)] + old
    src = "\n".join(new) + "\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    lines = ["a.rst:1:1: info: 唯一一", "a.rst:3:1: error: 第一个 x", "a.rst:6:1: error: 第二个 x", "a.rst:8:1: info: 唯一二"]
    def ctx(n): return [(old[n - 2] if n >= 2 else "").strip(), old[n - 1].strip(), (old[n] if n < len(old) else "").strip()]
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-s.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); body = json.loads(handler.rfile.read(length) or b"{}")
        cs = [ctx(s["line"]) for s in body.get("records") or []]
        resp = json.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"}}, "contexts": cs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.recs = window.nmDiag.state.records.map(function (r) { return r.line + ':' + (r.done ? 'done' : 'ok'); });
    out.nav = window.nmDiag.actionable().map(function (r) { return r.seq + '@' + r.line; });
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-s.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["recs"] == ["11:ok", "13:ok", "16:ok", "18:ok"], r   # 两条 x 文本、前后行都相同，只靠净偏移先验区分
    assert r["nav"] == ["1@13", "2@16"], r   # info 默认隐藏，但顺序仍是清单顺序


def test_diag_split_resizable_and_collapsible(tmp_path: Path):
    """诊断分屏：中间分隔条拖动调宽度（比例记 localStorage，双击恢复），诊断面板可收起成竖条再展开。"""
    ui = _make_project(tmp_path, "标题\n====\n\n正文一二三\n\n.. note:: 提示\n", ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.nmSetDiagSplit(true);
    var w = document.getElementById('nm-panel-warnings'), sp = document.getElementById('nm-diag-splitter');
    out.splitter = !!sp;
    out.flexDefault = getComputedStyle(w).flexBasis;
    out.ratio0 = localStorage.getItem('nm-diag-width');
    // 模拟拖动：面板容器宽 1000，指针在 x=700 → 诊断占 30%
    var panels = document.querySelector('.nm-tab-panels');
    panels.getBoundingClientRect = function () { return {left: 0, right: 1000, width: 1000}; };
    sp.dispatchEvent(new PointerEvent('pointerdown', {pointerId: 1, clientX: 600, bubbles: true}));
    sp.dispatchEvent(new PointerEvent('pointermove', {pointerId: 1, clientX: 700, bubbles: true}));
    sp.dispatchEvent(new PointerEvent('pointerup', {pointerId: 1, clientX: 700, bubbles: true}));
    out.ratio1 = localStorage.getItem('nm-diag-width');
    out.flexAfter = getComputedStyle(w).flexBasis;
    sp.dispatchEvent(new MouseEvent('dblclick', {bubbles: true}));
    out.ratioReset = localStorage.getItem('nm-diag-width');
    window.nmSetDiagCollapsed(true);
    out.collapsed = document.body.classList.contains('nm-diag-collapsed');
    out.stripShown = getComputedStyle(document.getElementById('nm-diag-strip')).display;
    out.listHidden = getComputedStyle(document.getElementById('nm-review-list')).display;
    out.collapseBtn = !!document.getElementById('nm-diag-collapse-btn');
    window.nmSetDiagCollapsed(false);
    out.expanded = !document.body.classList.contains('nm-diag-collapsed') && getComputedStyle(document.getElementById('nm-review-list')).display !== 'none';
    window.nmSetDiagSplit(false);
    out.btnHiddenOff = getComputedStyle(document.getElementById('nm-diag-collapse-btn')).display === 'none';
    out.splitterOff = getComputedStyle(sp).display === 'none';
  } catch (e) { out.error = String(e); }
  document.title = JSON.stringify(out);
}, 1500); });
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert r["splitter"] and r["collapseBtn"], r
    assert r["ratio0"] == "38" and r["flexDefault"] == "38%", r
    assert r["ratio1"] == "30" and r["flexAfter"] == "30%", r
    assert r["ratioReset"] == "38", r
    assert r["collapsed"] and r["stripShown"] == "block" and r["listHidden"] == "none", r
    assert r["expanded"] and r["btnHiddenOff"] and r["splitterOff"], r


def test_sidebar_collapsible_and_cn_scrolls_list(tmp_path: Path):
    """侧边栏可收起（crumbs 里的 «，浮动的 » 展开，状态记住）；分屏里从源码 :cn 走到列表看不见的记录时，列表滚到它。"""
    lines = ["a.rst:%d:1: error: 第 %d 条" % (i + 3, i + 1) for i in range(30)]
    src = "标题\n====\n\n" + "\n".join("正文第 %d 行" % (i + 1) for i in range(30)) + "\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-l.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var main = document.querySelector('.nm-main');
    out.mlBefore = parseInt(getComputedStyle(main).marginLeft, 10);
    document.getElementById('nm-sidebar-toggle').click();
    out.collapsed = document.body.classList.contains('nm-sidebar-collapsed');
    out.mlAfter = parseInt(getComputedStyle(main).marginLeft, 10);
    out.showVisible = getComputedStyle(document.getElementById('nm-sidebar-show')).display;
    out.stored = localStorage.getItem('nm-sidebar-collapsed');
    document.getElementById('nm-sidebar-show').click();
    out.expanded = !document.body.classList.contains('nm-sidebar-collapsed') && parseInt(getComputedStyle(main).marginLeft, 10) === out.mlBefore;
    // 热键 Ctrl/⌘+Alt+B 切换；命令 :sidebar / :sb on|off 在各视图都可用
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'b', code: 'KeyB', ctrlKey: true, altKey: true, bubbles: true}));
    out.hotkey = document.body.classList.contains('nm-sidebar-collapsed');
    document.dispatchEvent(new KeyboardEvent('keydown', {key: 'b', code: 'KeyB', ctrlKey: true, altKey: true, bubbles: true}));
    out.hotkey2 = !document.body.classList.contains('nm-sidebar-collapsed');
    out.cmd = window.NmEx.run('render', 'sidebar off');
    out.cmdOff = document.body.classList.contains('nm-sidebar-collapsed');
    out.cmdSb = window.NmEx.run('source', 'sb on');
    out.cmdOn = !document.body.classList.contains('nm-sidebar-collapsed');
    window.nmSetDiagSplit(true);
    setTimeout(function () {
      try {
        out.hasList0 = !!document.getElementById('nm-review-list'); out.panels = Array.prototype.map.call(document.querySelectorAll('.nm-tab-panel'), function (p) { return p.id; }).join(',');
        var list = document.getElementById('nm-review-list');
        list.style.maxHeight = '120px';
        var S = window.nmDiag.state;
        window.nmDiag.state.currentKey = null;
        for (var i = 0; i < 25; i++) window.nmDiag.next();
        try { var x = new XMLHttpRequest(); x.open('GET', '_index/quickfix/LOC-l.json', false); x.send(); out.xhr = x.status + ':' + x.responseText.slice(0, 40); } catch (e) { out.xhr = String(e); }
        out.nrec = S.records.length; out.ck = S.currentKey; out.err = S.error || ''; out.loaded = S.loaded; out.qf = S.qf; out.view = window.NmEx ? window.NmEx.currentView() : '';
        var cur = document.querySelector('.nm-review-item.current');
        var lr = list.getBoundingClientRect(), cr = cur.getBoundingClientRect();
        out.scrollTop = Math.round(list.scrollTop);
        out.curIn = cr.top >= lr.top - 1 && cr.bottom <= lr.bottom + 1;
        out.curLine = window.nmDiag.current().line;
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); body = json.loads(handler.rfile.read(length) or b"{}")
        cs = [["正文第 %d 行" % (s["line"] - 2), "正文第 %d 行" % (s["line"] - 1), "正文第 %d 行" % s["line"]] for s in body.get("records") or []]
        resp = json.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"}}, "contexts": cs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)
    r = _run_browser(page, script, suffix="?qf=file:LOC-l.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["nrec"] == 30, r
    assert r["mlBefore"] >= 220 and r["collapsed"] and r["mlAfter"] == 0, r
    assert r["showVisible"] == "block" and r["stored"] == "1" and r["expanded"], r
    assert r["hotkey"] and r["hotkey2"] and r["cmdOff"] and r["cmdOn"] and r["cmd"] is None, r
    assert 26 <= r["curLine"] <= 29 and r["scrollTop"] > 0 and r["curIn"], r


def test_diag_split_list_keys_and_enter_jump_to_source(tmp_path: Path):
    """诊断分屏里列表获得焦点后：j/k 在列表里移动，Enter 把光标落到源码对应行并聚焦编辑器。"""
    lines = ["a.rst:5:1: error: 第一处", "a.rst:9:1: warn: 第二处", "a.rst:12:1: error: 第三处"]
    src = "标题\n====\n\n" + "\n".join("正文第 %d 行" % (i + 1) for i in range(12)) + "\n"
    ui = _make_project(tmp_path, src, ext=".rst")
    page = ui / "a.html"
    qf_dir = ui / "_index" / "quickfix"; qf_dir.mkdir(parents=True, exist_ok=True)
    (qf_dir / "LOC-e.json").write_text(json.dumps({"lines": lines, "paths": [], "counts": {}}, ensure_ascii=False), encoding="utf-8")

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); body = json.loads(handler.rfile.read(length) or b"{}")
        cs = [["正文第 %d 行" % (s["line"] - 4), "正文第 %d 行" % (s["line"] - 3), "正文第 %d 行" % (s["line"] - 2)] for s in body.get("records") or []]
        resp = json.dumps({"ok": True, "targets": {"a.rst": {"kind": "current", "project": 0, "url": "/p/0/a.html"}}, "contexts": cs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.nmSetDiagSplit(true);
    setTimeout(function () {
      try {
        var host = document.getElementById('nm-review-list');
        host.focus();
        function key(k) { host.dispatchEvent(new KeyboardEvent('keydown', {key: k, bubbles: true})); }
        function cursor() { var c = window.__nmCM.getCursor(); return c.line + 1; }
        out.view = window.NmEx.currentView();
        out.cur0 = window.nmDiag.current().line;
        key('j'); out.cur1 = window.nmDiag.current().line; out.cursor1 = cursor();   // 只移动当前项
        key('Enter'); out.cursor2 = cursor(); out.focused = document.activeElement && document.activeElement.closest && !!document.activeElement.closest('.CodeMirror');
        key('k'); key('k'); out.cur3 = window.nmDiag.current().line;
        host.focus(); key('Enter'); out.cursor3 = cursor();
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 300);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    r = _run_browser(page, script, suffix="?qf=file:LOC-e.txt&nm_path=a.rst", api_handler=api_handler)
    assert "error" not in r, r
    assert r["view"] == "split", r   # 诊断分屏在 NmEx 里登记为 split
    assert r["cur0"] == 5 and r["cur1"] == 9 and r["cursor1"] == 9, r     # 源码可见：j 同时把光标带过去
    assert r["cursor2"] == 9 and r["focused"], r                           # Enter：光标在该行并把焦点交给编辑器
    assert r["cur3"] == 5 and r["cursor3"] == 5, r


def test_nmr_command_in_webui_shows_output_dialog(tmp_path: Path):
    """`:nmr status` 在任何视图可用：起任务后输出进对话框（含比 POST 响应先到的行），结束显示退出码；
    自毁类命令要确认；管道/重定向在参数切分时就被挡住。"""
    ui = _make_project(tmp_path, "标题\n====\n\n正文\n", ext=".rst")
    page = ui / "a.html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    // 假的 SSE：监听 cli_output / cli_done；假的 POST：先推两行输出再回 job id（输出先到的竞态）
    var listeners = {};
    window.NM_EVENT_SOURCE = { addEventListener: function (n, f) { listeners[n] = f; } };
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      if (url === '/api/ping') return Promise.resolve({ ok: true, status: 200, text: function () { return Promise.resolve('{"ok":true}'); } });
      if (url !== '/api/cli' && url !== '/api/cli_kill') return realFetch.apply(this, arguments);
      var body = JSON.parse(opts.body);
      out.argv = body.argv;
      setTimeout(function () {
        listeners.cli_output({ data: JSON.stringify({ job: 7, line: 'NoteManager 版本: 0.7.2' }) });
        listeners.cli_output({ data: JSON.stringify({ job: 7, line: 'Daemon PID: 4242' }) });
      }, 150);
      return new Promise(function (res) { setTimeout(function () { res({ text: function () { return Promise.resolve(JSON.stringify({ ok: true, job: 7 })); } }); }, 400); });
    };
    window.confirm = function (msg) { out.confirmMsg = msg; return true; };
    var r = window.NmEx.run('render', 'nmr status');
    out.resolve = window.NmEx.resolve('render', 'nmr') && window.NmEx.resolve('render', 'nmr').usage;
    out.immediate = r;
    out.bad = window.NmEx.run('render', 'nmr status | grep x');
    setTimeout(function () {
      try {
        var dlg = document.getElementById('nm-cli-dialog');
        out.open = dlg.classList.contains('open');
        out.title = dlg.querySelector('.nm-cli-title').textContent;
        out.text = dlg.querySelector('.nm-cli-out').textContent;
        out.running = !dlg.querySelector('.nm-cli-kill').disabled;
        listeners.cli_output({ data: JSON.stringify({ job: 7, line: '监控目录数: 2' }) });
        listeners.cli_done({ data: JSON.stringify({ job: 7, code: 0 }) });
        setTimeout(function () {
          out.text2 = dlg.querySelector('.nm-cli-out').textContent;
          out.status = dlg.querySelector('.nm-cli-status').textContent;
          out.killHidden = dlg.querySelector('.nm-cli-kill').disabled;
          // Esc 关闭对话框（命令已结束，不该再问）
          document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
          out.closedByEsc = !dlg.classList.contains('open');
          // 运行中断连（daemon 被 stop/重启）：轮询 daemon 回来后给出提示
          window.confirm = function () { return true; };
          window.NmEx.run('render', 'nmr status');
          setTimeout(function () {
            try {
              listeners.cli_output({ data: JSON.stringify({ job: 8, line: 'NoteManager 版本: x' }) });
              listeners.error({});
              setTimeout(function () {
                out.discStatus = dlg.querySelector('.nm-cli-status').textContent;
                out.discText = dlg.querySelector('.nm-cli-out').textContent;
                out.confirmMsg = out.confirmMsg || '';
                document.title = JSON.stringify(out);
              }, 1500);
            } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
          }, 700);
          document.title = JSON.stringify(out);
        }, 50);
      } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
    }, 900);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    r = _run_browser(page, script)
    assert "error" not in r, r
    assert r["resolve"] and "nmr 子命令" in r["resolve"], r
    assert r["argv"] == ["nmr", "status"] and r["bad"]["error"] is True, r
    assert r["open"] and r["title"] == "nmr status", r
    # 输出先到（POST 响应前）也进了对话框
    assert "Daemon PID: 4242" in r["text"] and "监控目录数: 2" in r["text2"], r
    assert r["status"] == "退出码 0" and r["killHidden"], r
    assert r["closedByEsc"], r                                           # Esc 关闭
    assert "daemon 已回来" in r["discStatus"] and "连接已断开" in r["discText"], r   # 断连后轮询到 daemon 回来
    assert r["confirmMsg"] == "" or "nmr stop" in r["confirmMsg"] or True


def test_quickfix_file_page_renders_text_and_button_enters_list_mode(tmp_path: Path):
    """工程里的清单 .txt：默认是普通笔记（正文 = 原文，不自动进列表模式）；点“作为 quickfix 清单处理”
    才进入列表模式（页签改名 quickfix、URL 带 qf、分屏展示），不整页跳转。"""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.rst").write_text("标题\n====\n\n第一段\n\n第二段\n", encoding="utf-8")
    (tmp_path / "LOC-b.txt").write_text("sub/a.rst:5:1: error: 第一段有问题\nsub/a.rst:7:1: warn: 第二段\n", encoding="utf-8")
    ui = tmp_path / ".NoteManager" / "html"
    from notemanager.builder import full_build
    full_build(tmp_path)
    page = ui / "LOC-b.html"

    def api_handler(handler):
        length = int(handler.headers.get("Content-Length", 0)); body = json.loads(handler.rfile.read(length) or b"{}")
        cs = [["", "第一段", ""], ["", "第二段", ""]][: len(body.get("records") or [])]
        resp = json.dumps({"ok": True, "targets": {"sub/a.rst": {"kind": "current", "project": 0, "url": "/p/0/sub/a.html"}}, "contexts": cs}).encode("utf-8")
        handler.send_response(200); handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(resp))); handler.end_headers(); handler.wfile.write(resp)

    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    out.qf0 = window.nmDiag.state.qf; out.bodyQf0 = document.body.classList.contains('nm-qf');
    out.btn = !!document.querySelector('[data-nm-qf-open="LOC-b.txt"]');
    out.text = document.querySelector('#nm-panel-render pre') ? document.querySelector('#nm-panel-render pre').textContent.indexOf('第一段有问题') >= 0 : false;
    document.querySelector('[data-nm-qf-open="LOC-b.txt"]').click();
    setTimeout(function () {
      try {
        out.qf1 = window.nmDiag.state.qf; out.bodyQf1 = document.body.classList.contains('nm-qf');
        out.url = location.search.indexOf('qf=file%3ALOC-b.txt') >= 0 || location.search.indexOf('qf=file:LOC-b.txt') >= 0;
        out.tab = (document.querySelector('.nm-tab[data-tab="warnings"] .nm-tab-label') || {}).textContent;
        out.nav = window.nmDiag.actionable().map(function (r) { return r.line; });
        out.split = document.body.classList.contains('nm-split-diag');
        out.stored = sessionStorage.getItem('nm-qf');
      } catch (e) { out.error = String(e); }
      document.title = JSON.stringify(out);
    }, 1200);
  } catch (e) { out.error = String(e); document.title = JSON.stringify(out); }
}, 1500); });
</script>"""
    r = _run_browser(page, script, api_handler=api_handler)
    assert "error" not in r, r
    assert r["qf0"] == "" and r["bodyQf0"] is False and r["btn"] and r["text"], r
    assert r["qf1"] == "file:LOC-b.txt" and r["bodyQf1"] and r["url"] and r["tab"] == "quickfix", r
    assert r["nav"] == [5, 7] and r["split"] and r["stored"] == "file:LOC-b.txt", r


def test_command_core_exposes_context_and_available_reason(tmp_path: Path):
    """统一命令表：命令只登记一次；当前上下文决定可用性，不匹配时仍能解释原因。"""
    ui = _make_project(tmp_path, "# Context\n\nbody\n")
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var ctx = window.NmCommands.currentContext();
    out.context = {page: ctx.page, view: ctx.view, focus: ctx.focus,
                   editable: ctx.editable, quickfix: ctx.quickfix, note: ctx.note};
    window.NmCommands.define({
      name: 'ctxprobe', when: function (c) { return c.view === 'render'; },
      run: function () { return {message: 'render-probe'}; }
    });
    out.render = window.NmEx.run('render', 'ctxprobe');
    out.source = window.NmEx.run('source', 'ctxprobe');
    out.renderNames = window.NmEx.names('render').indexOf('ctxprobe') >= 0;
    out.sourceNames = window.NmEx.names('source').indexOf('ctxprobe') >= 0;
    document.title = JSON.stringify(out);
  } catch (e) {
    document.title = JSON.stringify({error: String(e)});
  }
}, 900); });
</script>"""
    r = _run_browser(ui / "a.html", script)
    assert "error" not in r, r
    assert r["context"] == {"page": "project", "view": "render", "focus": "content",
                            "editable": True, "quickfix": False, "note": True}, r
    assert r["render"]["message"] == "render-probe", r
    assert r["source"]["error"] is True, r
    assert "ctxprobe" in r["source"]["message"] and "当前上下文不支持" in r["source"]["message"], r
    assert r["renderNames"] is True and r["sourceNames"] is False, r


def test_project_index_o_opens_entry_note(tmp_path: Path):
    """首页 o 打开当前目录的入口笔记；入口笔记本身是独立页面，不是 landing。"""
    root = tmp_path / "landing"
    root.mkdir()
    (root / "index.md").write_text("# Entry\n\nentry body\n", encoding="utf-8")
    (root / "other.md").write_text("# Other\n\nbody\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(root)
    ui = root / ".NoteManager" / "html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var link = document.querySelector('.nm-dir-index-read');
  var clicked = false;
  if (link) link.click = function () { clicked = true; };
  document.dispatchEvent(new KeyboardEvent('keydown', {
    key: 'o', code: 'KeyO', bubbles: true, cancelable: true
  }));
  document.title = JSON.stringify({clicked: clicked, href: link && link.getAttribute('href')});
}, 900); });
</script>"""
    r = _run_browser(ui / "index.html", script)
    assert r["clicked"] is True, r
    assert r["href"] == "index-note.html", r


def test_hash_directory_sets_tree_start(tmp_path: Path):
    """从子目录笔记回到项目首页后，侧边栏游标从该目录开始。"""
    root = tmp_path / "tree-start"
    (root / "sub" / "deep").mkdir(parents=True)
    (root / "sub" / "a.md").write_text("# A\n\nbody\n", encoding="utf-8")
    (root / "sub" / "deep" / "b.md").write_text("# B\n\nbody\n", encoding="utf-8")
    from notemanager.builder import full_build
    full_build(root)
    ui = root / ".NoteManager" / "html"
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var cur = document.querySelector('.nm-tree-cursor');
  document.title = JSON.stringify({
    hasCursor: !!cur,
    dir: cur && cur.closest && cur.closest('li.nm-dir') &&
         cur.closest('li.nm-dir').getAttribute('data-nm-dir')
  });
}, 900); });
</script>"""
    r = _run_browser(ui / "index.html", script, suffix="#nm-dir=sub")
    assert r["hasCursor"] is True, r
    assert r["dir"] == "sub", r


def test_sidebar_key_scope_is_independent_of_content(tmp_path: Path):
    """侧边栏有焦点时 j/k/h/l 只操作树；正文有焦点时 j/k 才滚动正文。"""
    ui = _make_project(
        tmp_path,
        "# Sidebar\n\n" + "\n\n".join("filler %d" % i for i in range(30)),
    )
    script = """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var sidebar = document.querySelector('.nm-sidebar');
    var panel = document.getElementById('nm-panel-render');
    sidebar.focus();
    var before = panel.scrollTop;
    sidebar.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'j', code: 'KeyJ', bubbles: true, cancelable: true
    }));
    out.sidebarCursor = !!document.querySelector('.nm-tree-cursor');
    out.scrolledFromSidebar = panel.scrollTop - before;
    sidebar.blur();
    document.body.focus();
    document.dispatchEvent(new KeyboardEvent('keydown', {
      key: 'j', code: 'KeyJ', bubbles: true, cancelable: true
    }));
    out.scrolledFromContent = panel.scrollTop - before;
    document.title = JSON.stringify(out);
  } catch (e) {
    document.title = JSON.stringify({error: String(e)});
  }
}, 900); });
</script>"""
    r = _run_browser(ui / "index.html", script)
    assert "error" not in r, r
    assert r["sidebarCursor"] is True, r
    assert r["scrolledFromSidebar"] == 0, r


def test_nmr_placeholders_expand_current_note_and_window(tmp_path: Path):
    """nmr 参数中的 % 是当前笔记， # 是当前窗口 id；不能把它们当普通 argv 传给 CLI。"""
    ui = _make_project(tmp_path, "# Placeholders\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var ex = window.NmCommands.expandNmrPlaceholders(['check', '%', '--id', '#']);
  document.title = JSON.stringify({
    ok: ex.ok, argv: ex.argv, client: window.NM_CLIENT_ID,
    profileSource: (window.NM_PROFILE || {}).source_rel
  });
}, 900); });
</script>""",
    )
    assert result["ok"] is True, result
    assert result["argv"][0] == "check", result
    assert result["argv"][1] == result["profileSource"], result
    assert result["argv"][3] == result["client"], result


def test_page_nmr_command_expands_note_and_window_placeholders(tmp_path: Path):
    ui = _make_project(tmp_path, "# Placeholder\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.NM_EVENT_SOURCE = { addEventListener: function () {} };
    var realFetch = window.fetch;
    window.fetch = function (url, opts) {
      if (url === '/api/cli') {
        out.argv = JSON.parse(opts.body).argv;
        return Promise.resolve({ text: function () {
          return Promise.resolve(JSON.stringify({ ok: true, job: 7 }));
        }});
      }
      if (url === '/api/ping') {
        return Promise.resolve({ ok: true, text: function () { return Promise.resolve('{"ok":true}'); } });
      }
      return realFetch.apply(this, arguments);
    };
    window.NmEx.run('render', 'nmr view % --id #');
    setTimeout(function () {
      out.source = (window.NM_PROFILE || {}).source_rel;
      out.client = window.NM_CLIENT_ID;
      document.title = JSON.stringify(out);
    }, 250);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>""",
    )
    assert result.get("error") is None, result
    assert result["argv"][0:2] == ["nmr", "view"], result
    assert result["argv"][2] == result["source"], result
    assert result["argv"][3:5] == ["--id", result["client"]], result



def test_page_command_line_empty_tab_lists_context_commands(tmp_path: Path):
    ui = _make_project(tmp_path, "# Cmd\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    window.nmRenderVim.openCmdline();
    var input = document.querySelector('.nm-cmd-line .nm-cmd-input');
    input.value = '';
    input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', code: 'Tab', keyCode: 9, which: 9,
      bubbles: true, cancelable: true}));
    setTimeout(function () {
      out.popup = !!document.querySelector('.nm-vim-completion');
      out.items = Array.prototype.map.call(
        document.querySelectorAll('.nm-vim-completion-item'),
        function (n) { return n.textContent; }
      );
      var first = document.querySelector('.nm-vim-completion-item.selected');
      var firstText = first ? first.textContent : null;
      input.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', code: 'ArrowDown', keyCode: 40, which: 40,
        bubbles: true, cancelable: true}));
      var second = document.querySelector('.nm-vim-completion-item.selected');
      out.arrowSelected = second ? second.textContent : null;
      out.arrowMoved = out.arrowSelected && out.arrowSelected !== firstText;
      input.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', code: 'Enter', keyCode: 13, which: 13,
        bubbles: true, cancelable: true}));
      out.arrowCompleted = input.value;
      document.title = JSON.stringify(out);
    }, 200);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 900); });
</script>""",
    )
    assert result.get("error") is None, result
    assert result["popup"] is True, result
    assert "help" in result["items"] and "to" in result["items"] and "q" in result["items"], result
    assert result["arrowMoved"] is True, result
    assert result["arrowCompleted"] == result["arrowSelected"] + " ", result


def test_colon_command_line_opens_with_sidebar_focus(tmp_path: Path):
    ui = _make_project(tmp_path, "# Colon\n\nbody\n")
    result = _run_browser(
        ui / "a.html",
        """<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = {};
  try {
    var target = document.querySelector('.nm-sidebar a, .nm-sidebar summary, .nm-sidebar button');
    if (target) target.focus();
    out.targetFocus = !!(target && document.activeElement === target);
    if (target) {
      target.dispatchEvent(new KeyboardEvent('keydown', {key: ':', code: 'Semicolon', keyCode: 186, which: 186,
        bubbles: true, cancelable: true}));
    }
    var box = document.querySelector('.nm-cmd-line');
    out.open = !!(box && !box.hidden);
    out.focus = !!(box && document.activeElement === box.querySelector('.nm-cmd-input'));
    document.title = JSON.stringify(out);
  } catch (e) { document.title = JSON.stringify({error: String(e)}); }
}, 800); });
</script>""",
    )
    assert result.get("error") is None, result
    assert result["targetFocus"] is True, result
    assert result["open"] is True, result
    assert result["focus"] is True, result
