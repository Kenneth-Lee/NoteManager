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

  var _CATALOG = {
    'cmd_core.err.need_note': {
      zh: '参数 % 需要当前笔记；控制台或只读页面没有当前笔记',
      en: 'Placeholder % requires an active note; console or read-only pages have no active note'
    },
    'cmd_core.err.need_window': {
      zh: '参数 # 需要当前窗口 id',
      en: 'Placeholder # requires a current window ID'
    },
    'cmd_core.view.render': { zh: '渲染', en: 'Render' },
    'cmd_core.view.source': { zh: '源码', en: 'Source' },
    'cmd_core.view.warnings': { zh: '诊断', en: 'Diagnostics' },
    'cmd_core.view.split': { zh: '分屏', en: 'Split' },
    'cmd_core.err.missing_name': { zh: '命令缺少 name', en: 'Command is missing name' },
    'cmd_core.reason.source': { zh: '需要可写/可读的源码编辑器', en: 'requires a source editor' },
    'cmd_core.reason.warnings': { zh: '需要在诊断/quickfix 上下文中使用', en: 'requires diagnostics/quickfix context' },
    'cmd_core.reason.render': { zh: '需要在渲染视图中使用', en: 'requires render view' },
    'cmd_core.reason.unsupported': { zh: '当前上下文不支持', en: 'not supported in current context' },
    'cmd_core.reason.no_source_panel': { zh: '当前页面没有源码面板', en: 'current page has no source panel' },
    'cmd_core.reason.readonly': {
      zh: '当前页面是只读的，编辑器命令不可用',
      en: 'current page is read-only; editor commands are unavailable'
    },
    'cmd_core.reason.in_source': { zh: '需要在源码视图中使用', en: 'requires source view' },
    'cmd_core.reason.no_closeable': { zh: '当前页面没有可关闭的信息窗口', en: 'current page has no closeable info view' },
    'cmd_core.reason.no_split': { zh: '当前页面没有可分屏的源码视图', en: 'current page has no splittable source view' },
    'cmd_core.reason.no_diag': { zh: '当前页面没有诊断视图', en: 'current page has no diagnostics view' },
    'cmd_core.reason.not_split': { zh: '当前页面没有分屏', en: 'current page is not in split view' },
    'cmd_core.reason.no_external': { zh: '当前页面没有可外部编辑的源文件', en: 'current page has no externally editable source file' },
    'cmd_core.reason.no_sidebar': { zh: '当前页面没有侧边栏', en: 'current page has no sidebar' },
    'cmd_core.reason.no_qf': { zh: '当前上下文没有诊断/quickfix 记录', en: 'no diagnostics/quickfix items in current context' },
    'cmd_core.err.no_cmd_reason': {
      zh: '{view}视图没有命令 {name}（{reason}）',
      en: 'No command "{name}" in {view} view ({reason})'
    },
    'cmd_core.err.no_cmd_help': {
      zh: '{view}视图没有命令 {name}（:help 查看各视图命令）',
      en: 'No command "{name}" in {view} view (:help to list commands)'
    },
    'cmd_core.err.e488': { zh: 'E488: 多余的尾部字符：{extra}', en: 'E488: Trailing characters: {extra}' },
    'cmd_core.help.usage': { zh: '打开内置帮助，可带主题', en: 'Open built-in help, optionally for a topic' },
    'cmd_core.nmr.usage': { zh: '运行 nmr 子命令', en: 'Run an nmr subcommand' },
    'cmd_core.nmr.not_ready': { zh: 'nmr 子命令通道未就绪', en: 'nmr subcommand channel is not ready' },
    'cmd_core.to.dialog_aria': { zh: '选择切换目标', en: 'Select Target' },
    'cmd_core.to.dialog_head': { zh: '选择操作对象', en: 'Select Target' },
    'cmd_core.to.match_count': { zh: ' · 共 {count} 个匹配', en: ' · {count} matches' },
    'cmd_core.to.hint_truncated': {
      zh: '只显示前 {shown} 项，请继续输入更精确的路径',
      en: 'Showing first {shown} items; enter a more specific path'
    },
    'cmd_core.to.hint_keys': {
      zh: '↑↓ / j k 选择 · Enter 打开 · Esc 取消',
      en: '↑↓ / j k select · Enter open · Esc cancel'
    },
    'cmd_core.to.usage': {
      zh: '切换操作对象：:to、:to $$、:to $工程名/路径、:to $#编号/路径、:to 路径；精确优先，未命中则按路径包含查找',
      en: 'Switch target: :to, :to $$, :to $project/path, :to $#num/path, :to path'
    },
    'cmd_core.to.failed': { zh: '无法切换: {err}', en: 'Cannot switch target: {err}' },
    'cmd_core.to.unknown_err': { zh: '未知错误', en: 'Unknown error' },
    'cmd_core.to.switching': { zh: '正在切换操作对象…', en: 'Switching target…' },
    'cmd_core.q.usage': {
      zh: '关闭当前浏览器窗口（浏览器不允许时保持原样）',
      en: 'Close current browser window (no-op if disallowed by browser)'
    },
    'cmd_core.config.usage': { zh: '打开配置文件页', en: 'Open configuration page' },
    'cmd_core.help_title': { zh: '命令 {cmd}', en: 'Command {cmd}' }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
  }
  function _isEn() {
    if (!window.NmI18n) return window.NM_LANG === 'en';
    var l = typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang;
    return l === 'en';
  }
  function _t(key, params) {
    if (window.NmI18n && typeof window.NmI18n.t === 'function') return window.NmI18n.t(key, params);
    var e = _CATALOG[key];
    var s = (e && (e.zh || e.en)) || key;
    if (params) {
      Object.keys(params).forEach(function (k) {
        s = s.split('{' + k + '}').join(params[k] == null ? '' : String(params[k]));
      });
    }
    return s;
  }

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
    if (needNote) return {ok: false, error: _t('cmd_core.err.need_note')};
    if (needWindow) return {ok: false, error: _t('cmd_core.err.need_window')};
    return {ok: true, argv: out};
  }

  function label(view) {
    var v = normalizeView(view);
    var key = {
      render: 'cmd_core.view.render',
      source: 'cmd_core.view.source',
      warnings: 'cmd_core.view.warnings',
      split: 'cmd_core.view.split'
    }[v];
    return key ? _t(key) : view;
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
      if (!allNames.length) throw new Error(_t('cmd_core.err.missing_name'));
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
    if (!Array.isArray(names) || !names.length) throw new Error(_t('cmd_core.err.missing_name'));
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
    if (cmd.view === 'source') return _t('cmd_core.reason.source');
    if (cmd.view === 'warnings') return _t('cmd_core.reason.warnings');
    if (cmd.view === 'render') return _t('cmd_core.reason.render');
    return _t('cmd_core.reason.unsupported');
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
    if (!ctx.hasSource) return _t('cmd_core.reason.no_source_panel');
    if (!ctx.editable) return _t('cmd_core.reason.readonly');
    return _t('cmd_core.reason.in_source');
  }

  var PAGE_COMMAND_REASON_KEYS = {
    q: 'cmd_core.reason.no_closeable',
    quit: 'cmd_core.reason.no_closeable',
    split: 'cmd_core.reason.no_split',
    diag: 'cmd_core.reason.no_diag',
    sync: 'cmd_core.reason.not_split',
    external: 'cmd_core.reason.no_external',
    ext: 'cmd_core.reason.no_external',
    sidebar: 'cmd_core.reason.no_sidebar',
    sb: 'cmd_core.reason.no_sidebar',
    next: 'cmd_core.reason.no_qf',
    cn: 'cmd_core.reason.no_qf',
    prev: 'cmd_core.reason.no_qf',
    cp: 'cmd_core.reason.no_qf',
    first: 'cmd_core.reason.no_qf',
    cfirst: 'cmd_core.reason.no_qf',
    last: 'cmd_core.reason.no_qf',
    clast: 'cmd_core.reason.no_qf',
    goto: 'cmd_core.reason.no_qf',
    cc: 'cmd_core.reason.no_qf',
    filter: 'cmd_core.reason.no_qf',
    abandon: 'cmd_core.reason.no_qf',
    qa: 'cmd_core.reason.no_qf',
  };

  function unavailableReason(name, ctx) {
    var found = candidates(name);
    if (!found.length) {
      var rk = PAGE_COMMAND_REASON_KEYS[name];
      return editorCommandUnavailable(name, ctx) || (rk ? _t(rk) : '');
    }
    var reasons = [];
    found.forEach(function (cmd) {
      var r = reasonFor(cmd, ctx);
      if (r && reasons.indexOf(r) < 0) reasons.push(r);
    });
    return reasons.join(_isEn() ? '; ' : '；');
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
      var msg = reason
        ? _t('cmd_core.err.no_cmd_reason', {view: targetLabel(ctx.view), name: name, reason: reason})
        : _t('cmd_core.err.no_cmd_help', {view: targetLabel(ctx.view), name: name});
      return {message: msg, error: true, code: reason ? 'unavailable' : 'unknown'};
    }
    if (!cmd.args && args.trim()) {
      return {message: _t('cmd_core.err.e488', {extra: args.trim()}), error: true, code: 'E488'};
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
    usage: _t('cmd_core.help.usage'),
    run: function (args) {
      var topic = String(args || '').trim();
      /* 解析与跳转统一走本文件下方的 window.nmHelp（含命名窗口 nm-help 复用与未命中时的
         帮助首页回退）；页面、控制台、帮助页共用这一份，不再各自拼 URL。 */
      window.nmHelp.open(topic);
      return null;
    },
  });
  define({
    name: 'nmr',
    args: true,
    usage: _t('cmd_core.nmr.usage'),
    run: function (args) {
      if (typeof window.__nmNmrCommand === 'function') {
        return window.__nmNmrCommand(String(args || '').trim());
      }
      return {message: _t('cmd_core.nmr.not_ready'), error: true};
    },
  });

  var toPickerOverlay = null;
  var toPickerPreviousFocus = null;

  function closeToPicker(restoreFocus) {
    if (!toPickerOverlay) return;
    if (toPickerOverlay.parentNode) toPickerOverlay.parentNode.removeChild(toPickerOverlay);
    toPickerOverlay = null;
    if (restoreFocus && toPickerPreviousFocus && toPickerPreviousFocus.focus) {
      try { toPickerPreviousFocus.focus(); } catch (e) {}
    }
    toPickerPreviousFocus = null;
  }

  function openToPicker(candidates, info) {
    if (!document.body || !candidates || !candidates.length) return;
    closeToPicker(false);
    toPickerPreviousFocus = document.activeElement;
    var overlay = document.createElement('div');
    overlay.className = 'nm-to-picker';
    overlay.setAttribute('role', 'dialog');
    overlay.setAttribute('aria-label', _t('cmd_core.to.dialog_aria'));
    overlay.style.cssText = 'position:fixed;inset:0;z-index:3000;background:rgba(20,20,30,.42);' +
      'display:flex;align-items:flex-start;justify-content:center;padding-top:10vh;' +
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;';
    var dialog = document.createElement('div');
    dialog.className = 'nm-to-picker-dialog';
    dialog.style.cssText = 'width:min(720px,calc(100vw - 32px));max-height:72vh;background:#fff;color:#263238;' +
      'border-radius:10px;box-shadow:0 10px 38px rgba(0,0,0,.28);display:flex;flex-direction:column;overflow:hidden;';
    var head = document.createElement('div');
    head.style.cssText = 'padding:12px 16px;border-bottom:1px solid #e5e9ed;font-size:14px;font-weight:600;';
    head.textContent = _t('cmd_core.to.dialog_head');
    var sub = document.createElement('div');
    sub.style.cssText = 'padding:7px 16px;background:#f7f9fa;border-bottom:1px solid #e5e9ed;color:#607d8b;font-size:11px;';
    sub.textContent = ':to ' + String(info && info.target || '') +
      (info && info.count ? _t('cmd_core.to.match_count', {count: info.count}) : '');
    var list = document.createElement('div');
    list.className = 'nm-to-picker-list';
    list.style.cssText = 'overflow-y:auto;padding:4px 0;';
    var hint = document.createElement('div');
    hint.style.cssText = 'border-top:1px solid #eee;padding:7px 16px;color:#90a4ae;font-size:11px;';
    hint.textContent = info && info.truncated
      ? _t('cmd_core.to.hint_truncated', {shown: candidates.length})
      : _t('cmd_core.to.hint_keys');
    dialog.appendChild(head);
    dialog.appendChild(sub);
    dialog.appendChild(list);
    dialog.appendChild(hint);
    overlay.appendChild(dialog);
    document.body.appendChild(overlay);
    toPickerOverlay = overlay;

    var selected = 0;
    var buttons = [];
    function select(index) {
      if (!buttons.length) return;
      selected = Math.max(0, Math.min(buttons.length - 1, index));
      for (var i = 0; i < buttons.length; i++) {
        var active = i === selected;
        buttons[i].className = 'nm-to-picker-item' + (active ? ' selected' : '');
        buttons[i].style.background = active ? '#e8f0fe' : 'transparent';
        buttons[i].style.outline = 'none';
      }
      try { buttons[selected].focus(); } catch (e) {}
      try { buttons[selected].scrollIntoView({block: 'nearest'}); } catch (e) {}
    }
    function choose(candidate) {
      closeToPicker(true);
      if (candidate && candidate.url) window.location.href = candidate.url;
    }
    candidates.forEach(function (candidate, index) {
      var item = document.createElement('button');
      item.type = 'button';
      item.className = 'nm-to-picker-item';
      item.style.cssText = 'display:block;width:100%;border:0;background:transparent;text-align:left;' +
        'padding:8px 16px;cursor:pointer;color:#263238;font:inherit;';
      var title = document.createElement('div');
      title.className = 'nm-to-picker-title';
      title.style.cssText = 'font-size:13px;overflow-wrap:anywhere;';
      title.textContent = candidate.title || candidate.path || candidate.project_name || candidate.url || '';
      var detail = document.createElement('div');
      detail.className = 'nm-to-picker-detail';
      detail.style.cssText = 'font-size:11px;color:#78909c;margin-top:2px;overflow-wrap:anywhere;';
      detail.textContent = candidate.detail || '';
      item.appendChild(title);
      item.appendChild(detail);
      item.addEventListener('mouseenter', function () { select(index); });
      item.addEventListener('click', function () { choose(candidate); });
      list.appendChild(item);
      buttons.push(item);
    });
    overlay.addEventListener('mousedown', function (event) {
      if (event.target === overlay) closeToPicker(true);
    });
    overlay.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        event.preventDefault(); event.stopPropagation(); closeToPicker(true); return;
      }
      if (event.key === 'ArrowDown' || event.key === 'j') {
        event.preventDefault(); event.stopPropagation(); select(selected + 1); return;
      }
      if (event.key === 'ArrowUp' || event.key === 'k') {
        event.preventDefault(); event.stopPropagation(); select(selected - 1); return;
      }
      if (event.key === 'Home') {
        event.preventDefault(); event.stopPropagation(); select(0); return;
      }
      if (event.key === 'End') {
        event.preventDefault(); event.stopPropagation(); select(buttons.length - 1); return;
      }
      if (event.key === 'Enter') {
        event.preventDefault(); event.stopPropagation();
        if (buttons[selected]) choose(candidates[selected]);
      }
    });
    select(0);
  }

  define({
    name: 'to',
    aliases: [],
    args: true,
    usage: _t('cmd_core.to.usage'),
    run: function (args) {
      var target = String(args || '').trim();
      if (target === '$$') {
        window.location.href = '/';
        return null;
      }
      fetch('/api/to', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({target: target}),
      }).then(function (r) { return r.json(); }).then(function (d) {
        if (!d || !d.ok) {
          window.alert(_t('cmd_core.to.failed', {err: (d && d.error) || _t('cmd_core.to.unknown_err')}));
          return;
        }
        if (d.candidates && d.candidates.length) {
          openToPicker(d.candidates, {
            target: target,
            count: d.candidate_count || d.candidates.length,
            truncated: !!d.truncated,
          });
          return;
        }
        if (d.url) {
          window.location.href = d.url;
          return;
        }
        window.alert(_t('cmd_core.to.failed', {err: _t('cmd_core.to.unknown_err')}));
      }).catch(function (e) {
        window.alert(_t('cmd_core.to.failed', {err: e && e.message ? e.message : e}));
      });
      return {message: _t('cmd_core.to.switching')};
    },
  });

  define({
    name: 'q',
    aliases: ['quit'],
    args: false,
    when: consoleOnly(),
    usage: _t('cmd_core.q.usage'),
    run: function () {
      try { window.close(); } catch (e) {}
      return null;
    },
  });

  /* 控制台没有独立的 CLI 短写：项目维护统一走 :nmr add/remove/rebuild/...。
     只有一个例外是 q 在该上下文表示关闭窗口（其它页面有各自的 q 语义）。 */
  function consoleOnly() { return function (ctx) { return ctx.page === 'console'; }; }
  define({
    name: 'config', args: false,
    usage: _t('cmd_core.config.usage'),
    run: function () { window.location.href = '/config'; return null; }
  });

  var COMMAND_HELP_PATHS = {
    'help': 'hotkey_cmd.html#命令名称空间',
    'h': 'hotkey_cmd.html#命令名称空间',
    'vimhelp': 'hotkey_cmd.html#命令名称空间',
    'q': 'hotkey_cmd.html#命令名称空间',
    'quit': 'hotkey_cmd.html#命令名称空间',
    'to': 'navigation.html',
    'nmr': 'hotkey_cmd.html#nmr-命令',
    'config': 'setting.html',
    'object': 'objects.html#对象-命令',
    'editobject': 'objects.html#对象-命令',
    'tab': 'objects.html#对象-表格',
    'table': 'objects.html#对象-表格',
    'math': 'objects.html#对象-公式',
    'formula': 'objects.html#对象-公式',
    'mermaid': 'objects.html#对象-Mermaid',
    'png': 'objects.html#对象-图片',
    'jpg': 'objects.html#对象-图片',
    'svg': 'objects.html#对象-图片',
    'drawio': 'objects.html#对象-图片',
    'dgrep': 'workspace.html#搜索-语法',
    'fn': 'workspace.html#搜索-语法',
    'fname': 'workspace.html#搜索-语法',
    'split': 'hotkey_cmd.html#命令名称空间',
    'diag': 'hotkey_cmd.html#命令名称空间',
    'sync': 'hotkey_cmd.html#命令名称空间',
    'external': 'hotkey_cmd.html#命令名称空间',
    'ext': 'hotkey_cmd.html#命令名称空间',
    'sidebar': 'hotkey_cmd.html#命令名称空间',
    'sb': 'hotkey_cmd.html#命令名称空间',
    'w': 'hotkey_cmd.html#命令名称空间',
    'write': 'hotkey_cmd.html#命令名称空间',
    'wq': 'hotkey_cmd.html#命令名称空间',
    'x': 'hotkey_cmd.html#命令名称空间',
    'next': 'hotkey_cmd.html#命令名称空间',
    'cn': 'hotkey_cmd.html#命令名称空间',
    'n': 'hotkey_cmd.html#命令名称空间',
    'prev': 'hotkey_cmd.html#命令名称空间',
    'cp': 'hotkey_cmd.html#命令名称空间',
    'p': 'hotkey_cmd.html#命令名称空间',
    'first': 'hotkey_cmd.html#命令名称空间',
    'cfirst': 'hotkey_cmd.html#命令名称空间',
    'last': 'hotkey_cmd.html#命令名称空间',
    'clast': 'hotkey_cmd.html#命令名称空间',
    'goto': 'hotkey_cmd.html#命令名称空间',
    'cc': 'hotkey_cmd.html#命令名称空间',
    'filter': 'hotkey_cmd.html#命令名称空间',
    'set': 'hotkey_cmd.html#命令名称空间',
    'abandon': 'hotkey_cmd.html#命令名称空间',
    'qa': 'hotkey_cmd.html#命令名称空间',
    'convert': 'hotkey_cmd.html#命令名称空间',
    'exportmd': 'hotkey_cmd.html#命令名称空间',
    'exportrst': 'hotkey_cmd.html#命令名称空间',
    'add': 'hotkey_cmd.html#nmr-命令',
    'remove': 'hotkey_cmd.html#nmr-命令',
    'rm': 'hotkey_cmd.html#nmr-命令',
    'rebuild': 'hotkey_cmd.html#nmr-命令',
    'export': 'hotkey_cmd.html#nmr-命令',
    'default': 'hotkey_cmd.html#nmr-命令',
    'status': 'hotkey_cmd.html#nmr-命令',
    'view': 'hotkey_cmd.html#nmr-命令',
    'search': 'hotkey_cmd.html#nmr-命令',
    'temp': 'hotkey_cmd.html#nmr-命令',
    'check': 'hotkey_cmd.html#nmr-命令',
    'nmr-add': 'hotkey_cmd.html#nmr-命令',
    'nmr-remove': 'hotkey_cmd.html#nmr-命令',
    'nmr-rm': 'hotkey_cmd.html#nmr-命令',
    'nmr-rebuild': 'hotkey_cmd.html#nmr-命令',
    'nmr-export': 'hotkey_cmd.html#nmr-命令',
    'nmr-default': 'hotkey_cmd.html#nmr-命令',
    'nmr-status': 'hotkey_cmd.html#nmr-命令',
    'nmr-view': 'hotkey_cmd.html#nmr-命令',
    'nmr-search': 'hotkey_cmd.html#nmr-命令',
    'nmr-temp': 'hotkey_cmd.html#nmr-命令',
    'nmr-check': 'hotkey_cmd.html#nmr-命令',
    'nmr-diag': 'hotkey_cmd.html#nmr-命令',
    'nmr-convert': 'hotkey_cmd.html#nmr-命令',
    'nmr-reload': 'hotkey_cmd.html#nmr-命令',
    'nmr-main': 'hotkey_cmd.html#nmr-命令',
    'nmr-set-default-window': 'hotkey_cmd.html#nmr-命令',
    'nmr-set-default-project': 'hotkey_cmd.html#nmr-命令',
    'alias': 'hotkey_cmd.html#命令别名',
    'nmr-alias': 'hotkey_cmd.html#命令别名',
  };

  var COMMAND_HELP_PATHS_EN = {
    'help': 'hotkey_cmd.html#cmd-namespace',
    'h': 'hotkey_cmd.html#cmd-namespace',
    'vimhelp': 'hotkey_cmd.html#cmd-namespace',
    'q': 'hotkey_cmd.html#cmd-namespace',
    'quit': 'hotkey_cmd.html#cmd-namespace',
    'to': 'navigation.html',
    'nmr': 'hotkey_cmd.html#nmr-cmd',
    'config': 'setting.html',
    'object': 'objects.html#obj-cmd',
    'editobject': 'objects.html#obj-cmd',
    'tab': 'objects.html#obj-table',
    'table': 'objects.html#obj-table',
    'math': 'objects.html#obj-math',
    'formula': 'objects.html#obj-math',
    'mermaid': 'objects.html#obj-mermaid',
    'png': 'objects.html#obj-image',
    'jpg': 'objects.html#obj-image',
    'svg': 'objects.html#obj-image',
    'drawio': 'objects.html#obj-image',
    'dgrep': 'workspace.html#search-syntax',
    'fn': 'workspace.html#search-syntax',
    'fname': 'workspace.html#search-syntax',
    'split': 'hotkey_cmd.html#cmd-namespace',
    'diag': 'hotkey_cmd.html#cmd-namespace',
    'sync': 'hotkey_cmd.html#cmd-namespace',
    'external': 'hotkey_cmd.html#cmd-namespace',
    'ext': 'hotkey_cmd.html#cmd-namespace',
    'sidebar': 'hotkey_cmd.html#cmd-namespace',
    'sb': 'hotkey_cmd.html#cmd-namespace',
    'w': 'hotkey_cmd.html#cmd-namespace',
    'write': 'hotkey_cmd.html#cmd-namespace',
    'wq': 'hotkey_cmd.html#cmd-namespace',
    'x': 'hotkey_cmd.html#cmd-namespace',
    'next': 'hotkey_cmd.html#cmd-namespace',
    'cn': 'hotkey_cmd.html#cmd-namespace',
    'n': 'hotkey_cmd.html#cmd-namespace',
    'prev': 'hotkey_cmd.html#cmd-namespace',
    'cp': 'hotkey_cmd.html#cmd-namespace',
    'p': 'hotkey_cmd.html#cmd-namespace',
    'first': 'hotkey_cmd.html#cmd-namespace',
    'cfirst': 'hotkey_cmd.html#cmd-namespace',
    'last': 'hotkey_cmd.html#cmd-namespace',
    'clast': 'hotkey_cmd.html#cmd-namespace',
    'goto': 'hotkey_cmd.html#cmd-namespace',
    'cc': 'hotkey_cmd.html#cmd-namespace',
    'filter': 'hotkey_cmd.html#cmd-namespace',
    'set': 'hotkey_cmd.html#cmd-namespace',
    'abandon': 'hotkey_cmd.html#cmd-namespace',
    'qa': 'hotkey_cmd.html#cmd-namespace',
    'convert': 'hotkey_cmd.html#cmd-namespace',
    'exportmd': 'hotkey_cmd.html#cmd-namespace',
    'exportrst': 'hotkey_cmd.html#cmd-namespace',
    'add': 'hotkey_cmd.html#nmr-cmd',
    'remove': 'hotkey_cmd.html#nmr-cmd',
    'rm': 'hotkey_cmd.html#nmr-cmd',
    'rebuild': 'hotkey_cmd.html#nmr-cmd',
    'export': 'hotkey_cmd.html#nmr-cmd',
    'default': 'hotkey_cmd.html#nmr-cmd',
    'status': 'hotkey_cmd.html#nmr-cmd',
    'view': 'hotkey_cmd.html#nmr-cmd',
    'search': 'hotkey_cmd.html#nmr-cmd',
    'temp': 'hotkey_cmd.html#nmr-cmd',
    'check': 'hotkey_cmd.html#nmr-cmd',
    'nmr-add': 'hotkey_cmd.html#nmr-cmd',
    'nmr-remove': 'hotkey_cmd.html#nmr-cmd',
    'nmr-rm': 'hotkey_cmd.html#nmr-cmd',
    'nmr-rebuild': 'hotkey_cmd.html#nmr-cmd',
    'nmr-export': 'hotkey_cmd.html#nmr-cmd',
    'nmr-default': 'hotkey_cmd.html#nmr-cmd',
    'nmr-status': 'hotkey_cmd.html#nmr-cmd',
    'nmr-view': 'hotkey_cmd.html#nmr-cmd',
    'nmr-search': 'hotkey_cmd.html#nmr-cmd',
    'nmr-temp': 'hotkey_cmd.html#nmr-cmd',
    'nmr-check': 'hotkey_cmd.html#nmr-cmd',
    'nmr-diag': 'hotkey_cmd.html#nmr-cmd',
    'nmr-convert': 'hotkey_cmd.html#nmr-cmd',
    'nmr-reload': 'hotkey_cmd.html#nmr-cmd',
    'nmr-main': 'hotkey_cmd.html#nmr-cmd',
    'nmr-set-default-window': 'hotkey_cmd.html#nmr-cmd',
    'nmr-set-default-project': 'hotkey_cmd.html#nmr-cmd',
    'alias': 'hotkey_cmd.html#cmd-alias',
    'nmr-alias': 'hotkey_cmd.html#cmd-alias',
  };

  function commandHelpTopic(query) {
    var s = String(query || '').trim().toLowerCase();
    if (!s) return null;
    if (s.charAt(0) === ':') s = s.slice(1).trim();
    else if (!/^nmr(?:\s|$)/.test(s)) return null;
    if (!s) return null;
    var parts = s.split(/\s+/);
    var key = parts[0];
    if (key === 'nmr' && parts.length > 1) key = 'nmr-' + parts[1];
    var map = _isEn() ? COMMAND_HELP_PATHS_EN : COMMAND_HELP_PATHS;
    var path = map[key];
    if (!path) return null;
    return {path: path, title: _t('cmd_core.help_title', {cmd: s})};
  }

  window.nmCommandHelp = {path: commandHelpTopic};

  /* 帮助主题解析：把 :help <主题> 解析成最匹配的帮助页。页面、控制台、帮助页都加载这份
     共享核心，所以控制台里 `:help 索引` 也能直达索引页（以前它只在平台脚本 notemanager.js
     里，控制台没有那份脚本，退化成打开帮助首页再搜索）。
     Shared by :help / :vimhelp (source editor Vim), the sidebar shortcuts
     link and the command palette. The point of :help is to read a specific
     topic, so a hit navigates directly to that page (q= stays in the URL so
     the sidebar keeps listing the remaining hits). */
  (function () {
    var helpIndexPromise = null;
    var helpIndexLang = null;
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
      window.NmI18n.onChange(function () { helpIndexPromise = null; helpIndexLang = null; });
    }

    var BUILTIN_TOPIC_EN = {
      '快捷键': 'hotkeys',
      '热键': 'hotkeys',
      '搜索': 'search',
      '诊断': 'diagnostics',
      '索引': 'indexes',
      '编辑器': 'editor'
    };

    function fetchHelpIndex() {
      var curLang = _isEn() ? 'en' : 'zh';
      if (helpIndexPromise && helpIndexLang === curLang) return helpIndexPromise;
      helpIndexLang = curLang;
      helpIndexPromise = fetch('/help/_index/search_index.json')
        .then(function (r) { return r.ok ? r.json() : null; })
        .catch(function () { return null; });
      return helpIndexPromise;
    }

    /* Structured hits (chapter/label/fname) rank above full-text grep hits;
       exact title beats prefix beats containment. Index order breaks ties. */
    function helpTopicScore(doc, q) {
      var type = String(doc.type || '').toLowerCase();
      var title = String(doc.title || '').toLowerCase();
      var text = String(doc.text || '').toLowerCase();
      var snippet = String(doc.snippet || '').toLowerCase();
      var path = String(doc.path || '').toLowerCase();
      var score = -1;
      if (title === q) score = 60;
      else if (q && path === q + '.html') score = 55;
      else if (q && title.indexOf(q) === 0) score = 50;
      else if (q && path.indexOf(q) === 0) score = 40;
      else if (q && title.indexOf(q) >= 0) score = 30;
      else if (text.indexOf(q) >= 0 || snippet.indexOf(q) >= 0) score = 20;
      else if (q && path.indexOf(q) >= 0) score = 10;
      if (score < 0) return -1;
      return (type === 'grep' ? 0 : 100) + score;
    }

    function commandHelpTopic(query) {
      if (window.nmCommandHelp && typeof window.nmCommandHelp.path === 'function') {
        return window.nmCommandHelp.path(query);
      }
      return null;
    }

    function resolveHelpTopic(query) {
      var raw = String(query || '').trim().toLowerCase();
      if (_isEn() && BUILTIN_TOPIC_EN[raw]) raw = BUILTIN_TOPIC_EN[raw];
      var typeFilter = null;
      var m = raw.match(/^(chapter|label|index|fname|grep):\s*(.*)$/);
      if (m) { typeFilter = m[1]; raw = (m[2] || '').trim(); }
      var q = raw;
      if (!typeFilter) {
        var fromCommand = commandHelpTopic(q);
        if (fromCommand) return Promise.resolve(fromCommand);
      }
      return fetchHelpIndex().then(function (data) {
        if (!data || !data.documents || !q) return null;
        var best = null;
        var bestScore = -1;
        data.documents.forEach(function (doc) {
          if (typeFilter && String(doc.type || '').toLowerCase() !== typeFilter) return;
          var s = helpTopicScore(doc, q);
          if (s > bestScore) { bestScore = s; best = doc; }
        });
        if (!best || bestScore < 0) return null;
        return { path: String(best.path || ''), title: String(best.title || best.path || '') };
      });
    }

    function helpTopics() {
      return fetchHelpIndex().then(function (data) {
        var out = [];
        var seen = {};
        if (data && data.documents) {
          data.documents.forEach(function (doc) {
            if (String(doc.type || '').toLowerCase() === 'grep') return;
            var t = String(doc.title || '').trim();
            if (!t || seen[t.toLowerCase()]) return;
            seen[t.toLowerCase()] = true;
            out.push(t);
          });
        }
        out.sort();
        return out;
      });
    }

    function currentHelpFrom() {
      /* 在帮助窗口内部再 :help 时，from 沿用最初进入帮助时的笔记页，
         而不是把上一个帮助页当返回目标。 */
      if ((window.location.pathname || '').indexOf('/help/') === 0) {
        try {
          var f = sessionStorage.getItem('nm-help-from');
          if (f) return encodeURIComponent(f);
        } catch (e) {}
      }
      return encodeURIComponent(window.location.href);
    }

    function openHelpTopic(topic) {
      topic = String(topic || '').trim();
      var from = currentHelpFrom();
      /* 命名窗口：重复 :help 复用同一个帮助窗口，不会堆积一堆页签；
         在帮助页里再 :help 时目标名即当前窗口，原地导航不新开。 */
      function open(url) {
        var w = window.open(url, 'nm-help');
        if (w && w.focus) { try { w.focus(); } catch (e) {} }
      }
      function fallback() {
        var params = ['from=' + from];
        if (topic) params.unshift('q=' + encodeURIComponent(topic));
        open('/help/index.html?' + params.join('&'));
      }
      if (!topic || !window.fetch) { fallback(); return; }
      resolveHelpTopic(topic).then(function (hit) {
        if (hit && hit.path) {
          var path = hit.path;
          var hash = '';
          var h = path.indexOf('#');
          if (h >= 0) { hash = path.slice(h); path = path.slice(0, h); }
          open('/help/' + path + '?q=' + encodeURIComponent(topic) + '&from=' + from + hash);
        } else {
          fallback();
        }
      }).catch(fallback);
    }

    window.nmHelp = {
      resolve: resolveHelpTopic,
      topics: helpTopics,
      open: openHelpTopic
    };
  })();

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
