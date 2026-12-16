/* NoteManager command core.
 *
 * One command registry, one context object.  The page/console/Vim/command-palette
 * entry points are adapters: they parse input and call NmCommands.run(); they do
 * not own a second command table.
 *
 * Legacy NmEx.define(view, names, run, opts) is accepted as a compatibility
 * adapter.  New commands should use the context form:
 *   NmCommands.define({name, aliases, usage, args, when, run})
 * where when(ctx) decides whether the command is meaningful in the current
 * context.  A command that exists but is not meaningful still resolves; run()
 * returns the reason instead of "unknown command".
 */
(function () {
  'use strict';

  var commands = [];
  var seq = 0;

  function normalizeView(view) {
    view = String(view || '').replace(/^split(-diag)?$/, function () { return 'split'; });
    return view || 'render';
  }

  function currentView() {
    var body = document.body;
    return normalizeView(body && body.getAttribute ? body.getAttribute('data-nm-view') : 'render');
  }

  function currentFocus() {
    var el = document.activeElement;
    if (el && el.closest) {
      if (el.closest('.CodeMirror')) return 'editor';
      if (el.closest('.nm-sidebar')) return 'sidebar';
    }
    return 'content';
  }

  function profile() {
    return window.NM_PROFILE || {};
  }

  function currentContext(viewOverride) {
    var p = profile();
    var hasProfile = !!(window.NM_PROFILE);
    var page = hasProfile ? String(p.flavor || 'project') : 'console';
    var view = normalizeView(viewOverride || currentView());
    var editable = !!(p.editable_runtime || (p.editable && p.project_num != null));
    return {
      page: page,
      view: view,
      focus: currentFocus(),
      editable: editable,
      quickfix: !!(document.body && document.body.classList &&
                  document.body.classList.contains('nm-qf')),
      note: !!(p.source_rel || (p.flavor === 'temp' && p.source_path)),
      hasSource: !!document.getElementById('nm-editor-mount'),
    };
  }

  /* 命令行参数解析：与 nm-cli/nm-console 的引号规则一致。 */
  function splitArgs(text) {
    var out = [], cur = '', quote = null;
    var s = String(text || '');
    for (var i = 0; i < s.length; i++) {
      var ch = s[i];
      if (quote) {
        if (ch === quote) quote = null; else cur += ch;
        continue;
      }
      if (ch === '"' || ch === "'") { quote = ch; continue; }
      if (/\s/.test(ch)) { if (cur) { out.push(cur); cur = ''; } continue; }
      cur += ch;
    }
    if (cur) out.push(cur);
    return out;
  }

  /* nmr 参数占位符：% = 当前笔记路径， # = 当前窗口 id。
     控制台没有当前笔记；两者都按“参数值”语义处理，不解释成 shell。 */
  function expandNmrPlaceholders(argv, contextOverride) {
    var ctx = contextOverride || currentContext();
    var p = profile();
    var out = [];
    var needNote = false, needWindow = false;
    var notePath = p.source_rel || (p.flavor === 'temp' ? p.source_path : '');
    for (var i = 0; i < argv.length; i++) {
      var token = String(argv[i]);
      if (token === '%') {
        if (!notePath) { needNote = true; continue; }
        out.push(String(notePath).replace(/\\/g, '/'));
      } else if (token === '#') {
        if (!window.NM_CLIENT_ID) { needWindow = true; continue; }
        out.push(String(window.NM_CLIENT_ID));
      } else {
        out.push(token);
      }
    }
    if (needNote) return {ok: false, error: '参数 % 需要当前笔记；控制台或只读页面没有当前笔记'};
    if (needWindow) return {ok: false, error: '参数 # 需要当前窗口 id'};
    return {ok: true, argv: out};
  }

  function label(view) {
    return {render: '渲染', source: '源码', warnings: '诊断', split: '分屏'}[normalizeView(view)] || view;
  }

  function viewMatches(view, ctx) {
    if (view === '*') return true;
    if (view === ctx.view) return true;
    if (view === 'source' && ctx.view === 'split') return true;
    if (view === 'warnings' && ctx.view === 'split') return true;   // 分屏 = 源码 ∪ 诊断
    if (view === 'warnings' && ctx.quickfix &&
        (ctx.view === 'render' || ctx.view === 'source')) return true;
    return false;
  }

  function viewRank(view, ctx) {
    if (view === ctx.view) return 0;
    if (view === 'source' && ctx.view === 'split') return 0;
    if (view === 'warnings' && ctx.view === 'split') return 10;
    if (view === 'warnings' && ctx.quickfix &&
        (ctx.view === 'render' || ctx.view === 'source')) return 10;
    if (view === '*') return 100;
    return 1000;
  }

  function matches(cmd, ctx) {
    if (cmd.when) {
      try { return !!cmd.when(ctx); } catch (e) { return false; }
    }
    return viewMatches(cmd.view, ctx);
  }

  function rank(cmd, ctx) {
    if (cmd.priority != null) return cmd.priority;
    return viewRank(cmd.view, ctx);
  }

  function define(viewOrSpec, names, run, opts) {
    opts = opts || {};
    var spec = viewOrSpec;
    if (spec && typeof spec === 'object' && !Array.isArray(spec)) {
      var aliases = spec.aliases || (spec.names ? spec.names.slice(1) : []);
      var allNames = [spec.name].concat(aliases).filter(Boolean);
      if (!allNames.length) throw new Error('命令缺少 name');
      var cmd = {
        names: allNames,
        run: spec.run,
        usage: spec.usage || '',
        args: spec.args !== false,
        when: spec.when || null,
        view: spec.view || '*',
        priority: spec.priority,
        source: spec.source || 'page',
        seq: seq++,
      };
      commands.push(cmd);
      return cmd;
    }
    if (!Array.isArray(names) || !names.length) throw new Error('命令缺少名字');
    var legacy = {
      names: names.slice(),
      run: run,
      usage: opts.usage || '',
      args: !!(opts.args),
      view: String(viewOrSpec || '*'),
      when: opts.when || null,
      priority: opts.priority,
      source: opts.source || 'page',
      seq: seq++,
    };
    commands.push(legacy);
    return legacy;
  }

  function candidates(name) {
    return commands.filter(function (c) { return c.names.indexOf(name) >= 0; });
  }

  function pick(name, ctx) {
    var found = candidates(name);
    var best = null, bestRank = Infinity, bestSeq = -1;
    found.forEach(function (cmd) {
      if (!matches(cmd, ctx)) return;
      var r = rank(cmd, ctx);
      if (r < bestRank || (r === bestRank && cmd.seq > bestSeq)) {
        best = cmd; bestRank = r; bestSeq = cmd.seq;
      }
    });
    return best;
  }

  function reasonFor(cmd, ctx) {
    if (typeof cmd.unavailable === 'function') {
      try {
        var r = cmd.unavailable(ctx);
        if (r) return String(r);
      } catch (e) {}
    }
    if (cmd.view === 'source') return '需要可写/可读的源码编辑器';
    if (cmd.view === 'warnings') return '需要在诊断/quickfix 上下文中使用';
    if (cmd.view === 'render') return '需要在渲染视图中使用';
    return '当前上下文不支持';
  }

  var EDITOR_COMMAND_NAMES = {
    w: 1, write: 1, wq: 1, x: 1, q: 1, quit: 1, set: 1,
    ab: 1, abbreviate: 1, una: 1, unabbreviate: 1,
    new: 1, paste: 1, img: 1, import: 1, ref: 1,
    object: 1, editobject: 1, table: 1, mermaid: 1,
    math: 1, formula: 1, delete: 1, rename: 1, mv: 1,
    colorscheme: 1, colo: 1,
  };
  function editorCommandUnavailable(name, ctx) {
    if (!EDITOR_COMMAND_NAMES[name]) return '';
    if (!ctx.hasSource) return '当前页面没有源码面板';
    if (!ctx.editable) return '当前页面是只读的，编辑器命令不可用';
    return '需要在源码视图中使用';
  }

  var PAGE_COMMAND_REASONS = {
    q: '当前页面没有可关闭的信息窗口',
    quit: '当前页面没有可关闭的信息窗口',
    split: '当前页面没有可分屏的源码视图',
    diag: '当前页面没有诊断视图',
    sync: '当前页面没有分屏',
    external: '当前页面没有可外部编辑的源文件',
    ext: '当前页面没有可外部编辑的源文件',
    sidebar: '当前页面没有侧边栏',
    sb: '当前页面没有侧边栏',
    next: '当前上下文没有诊断/quickfix 记录',
    cn: '当前上下文没有诊断/quickfix 记录',
    prev: '当前上下文没有诊断/quickfix 记录',
    cp: '当前上下文没有诊断/quickfix 记录',
    first: '当前上下文没有诊断/quickfix 记录',
    cfirst: '当前上下文没有诊断/quickfix 记录',
    last: '当前上下文没有诊断/quickfix 记录',
    clast: '当前上下文没有诊断/quickfix 记录',
    goto: '当前上下文没有诊断/quickfix 记录',
    cc: '当前上下文没有诊断/quickfix 记录',
    filter: '当前上下文没有诊断/quickfix 记录',
    abandon: '当前上下文没有诊断/quickfix 记录',
    qa: '当前上下文没有诊断/quickfix 记录',
  };

  function unavailableReason(name, ctx) {
    var found = candidates(name);
    if (!found.length) {
      return editorCommandUnavailable(name, ctx) || PAGE_COMMAND_REASONS[name] || '';
    }
    var reasons = [];
    found.forEach(function (cmd) {
      var r = reasonFor(cmd, ctx);
      if (r && reasons.indexOf(r) < 0) reasons.push(r);
    });
    return reasons.join('；');
  }

  function targetLabel(view) { return label(view || currentView()); }

  function execute(text, viewOverride, contextOverride) {
    text = String(text || '').replace(/^[\s:]+/, '').trim();
    if (!text) return null;
    var m = text.match(/^(\S+)\s*([\s\S]*)$/);
    var name = m ? m[1] : text;
    var args = m ? m[2] : '';
    var ctx = contextOverride || currentContext(viewOverride);
    var cmd = pick(name, ctx);
    if (!cmd) {
      var reason = unavailableReason(name, ctx);
      var msg = targetLabel(ctx.view) + '视图没有命令 ' + name +
        (reason ? '（' + reason + '）' : '（:help 查看各视图命令）');
      return {message: msg, error: true, code: reason ? 'unavailable' : 'unknown'};
    }
    if (!cmd.args && args.trim()) {
      return {message: 'E488: 多余的尾部字符：' + args.trim(), error: true, code: 'E488'};
    }
    try {
      return cmd.run(args, name, ctx) || null;
    } catch (e) {
      return {message: String(e && e.message || e), error: true};
    }
  }

  function run(text, viewOverride) {
    return execute(text, viewOverride);
  }

  function resolve(name, viewOverride) {
    var ctx = currentContext(viewOverride);
    var cmd = pick(name, ctx);
    if (cmd) return cmd;
    return candidates(name)[0] || null;
  }

  function names(prefix, viewOverride) {
    var ctx = currentContext(viewOverride);
    var out = [];
    commands.forEach(function (cmd) {
      if (!matches(cmd, ctx)) return;
      cmd.names.forEach(function (n) { if (out.indexOf(n) < 0) out.push(n); });
    });
    prefix = String(prefix || '');
    if (prefix) out = out.filter(function (n) { return n.indexOf(prefix) === 0; });
    return out.sort();
  }

  function namespace(view) {
    view = normalizeView(view);
    if (view === 'split') return ['source', 'warnings', '*'];
    if (document.body && document.body.classList.contains('nm-qf') &&
        (view === 'source' || view === 'render')) return [view, 'warnings', '*'];
    return [view, '*'];
  }

  /* 区域键分派。当前先把信息页的页面键收进一个监听；全局组合键和侧边栏
     作用域继续由各自入口登记，不能再用多个 document keydown 抢同一个键。 */
  var keyHandlers = {global: [], sidebar: [], info: [], editor: []};
  function eventFocus(event) {
    var target = event && event.target;
    if (target && target.closest) {
      if (target.closest('.CodeMirror')) return 'editor';
      if (target.closest('.nm-sidebar')) return 'sidebar';
    }
    return 'content';
  }
  function registerKey(scope, handler, opts) {
    opts = opts || {};
    if (scope !== 'global' && scope !== 'sidebar' && scope !== 'info' && scope !== 'editor') scope = 'info';
    var item = {handler: handler, priority: opts.priority || 0};
    keyHandlers[scope].push(item);
    keyHandlers[scope].sort(function (a, b) { return b.priority - a.priority; });
    return item;
  }
  function dispatchKey(event) {
    if (!event || event.defaultPrevented) return;
    // 全局组合键先于当前区域；它们由各自的 handler 决定是否适用于输入框/编辑器。
    for (var g = 0; g < keyHandlers.global.length; g++) {
      keyHandlers.global[g].handler(event);
      if (event.defaultPrevented) return;
    }
    var focus = eventFocus(event);
    if (focus === 'editor') return;          // CodeMirror 原生键位拥有编辑器
    var target = event.target;
    if (target && target.closest && target.closest('input, textarea, [contenteditable="true"]')) return;
    var list = focus === 'sidebar' ? keyHandlers.sidebar : keyHandlers.info;
    for (var i = 0; i < list.length; i++) {
      list[i].handler(event);
      if (event.defaultPrevented) return;
    }
  }
  document.addEventListener('keydown', dispatchKey, false);

  /* 平台级命令：页面、控制台、帮助页共用同一个名字和同一个入口。
     真正的平台动作由适配器提供 hook；命令层只决定可用性和调用路径。 */
  define({
    name: 'help',
    aliases: ['h', 'vimhelp'],
    args: true,
    usage: '打开内置帮助，可带主题',
    run: function (args) {
      var topic = String(args || '').trim();
      if (window.nmHelp && typeof window.nmHelp.open === 'function') {
        window.nmHelp.open(topic);
        return null;
      }
      if (typeof window.nmOpenHelp === 'function') {
        window.nmOpenHelp(topic);
        return null;
      }
      var url = '/help/index.html' + (topic ? '?q=' + encodeURIComponent(topic) : '');
      var w = window.open(url, 'nm-help');
      if (w && w.focus) w.focus();
      return null;
    },
  });
  define({
    name: 'nmr',
    args: true,
    usage: '运行 nmr 子命令',
    run: function (args) {
      if (typeof window.__nmNmrCommand === 'function') {
        return window.__nmNmrCommand(String(args || '').trim());
      }
      return {message: 'nmr 子命令通道未就绪', error: true};
    },
  });

  function runTempCleanup(mode, pattern) {
    if (!window.confirm('只删除临时页面记录，不删除源文件；正在打开的临时页面会跳过。\n\n确定继续？')) {
      return {message: '已取消'};
    }
    fetch('/api/temp_cleanup', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mode: mode, pattern: String(pattern || '')}),
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.ok) {
        window.alert('清理失败：' + ((d && d.error) || '未知错误'));
        return;
      }
      var message = '已删除 ' + ((d.deleted || []).length) + ' 条临时记录';
      if (d.skipped_open && d.skipped_open.length) {
        message += '；跳过 ' + d.skipped_open.length + ' 条正在打开的记录';
      }
      var path = window.location.pathname || '';
      if (path === '/' || path === '/temp/' || path.indexOf('/temp/') === 0) {
        window.location.href = '/temp/';
      } else {
        window.alert(message);
      }
    }).catch(function (e) {
      window.alert('清理失败：' + (e && e.message ? e.message : e));
    });
    return {message: '正在清理临时记录…'};
  }
  define({
    name: 'temp-clean',
    aliases: ['tmp-clean'],
    args: false,
    usage: '清理源文件已经不存在的临时记录（不会删除源文件）',
    run: function () { return runTempCleanup('missing', ''); },
  });
  define({
    name: 'temp-delete',
    aliases: ['tmp-delete'],
    args: true,
    usage: '按 pattern 删除临时记录（* 为全部；匹配源路径、标题、唯一键）',
    run: function (args) {
      var pattern = String(args || '').trim();
      if (!pattern) return {message: '用法：:temp-delete <pattern>（* 表示全部）', error: true};
      return runTempCleanup('pattern', pattern);
    },
  });

  /* 控制台专属的 CLI/导航入口。它们只在 page=console 生效；工程页用 :nmr <子命令>
     访问同一个 CLI，不把控制台短写混进页面补全词表。 */
  function consoleOnly() { return function (ctx) { return ctx.page === 'console'; }; }
  function nmrAlias(subcommand) {
    return function (args) {
      if (typeof window.__nmNmrCommand !== 'function') {
        return {message: 'nmr 子命令通道未就绪', error: true};
      }
      var text = String(args || '').trim();
      return window.__nmNmrCommand(subcommand + (text ? ' ' + text : ''));
    };
  }
  ['add', 'rebuild', 'export', 'default', 'status', 'view', 'search'].forEach(function (name) {
    define({name: name, args: true, when: consoleOnly(), run: nmrAlias(name)});
  });
  define({name: 'rm', args: true, when: consoleOnly(), run: nmrAlias('remove')});
  define({name: 'remove', args: true, when: consoleOnly(), run: nmrAlias('remove')});
  define({
    name: 'open', args: true, when: consoleOnly(),
    run: function (args) {
      var idx = String(args || '').trim();
      window.location.href = (!idx) ? '/p/0/' : '/p/' + encodeURIComponent(idx) + '/';
      return null;
    }
  });
  define({
    name: 'config', args: false, when: consoleOnly(),
    run: function () { window.location.href = '/config'; return null; }
  });

  window.NmCommands = {
    currentContext: currentContext,
    currentView: currentView,
    define: define,
    run: run,
    execute: execute,
    resolve: resolve,
    names: names,
    namespace: namespace,
    label: label,
    splitArgs: splitArgs,
    expandNmrPlaceholders: expandNmrPlaceholders,
    commands: commands,
  };
  window.NmKeys = {
    register: registerKey,
    dispatch: dispatchKey,
    handlers: keyHandlers,
  };
})();
