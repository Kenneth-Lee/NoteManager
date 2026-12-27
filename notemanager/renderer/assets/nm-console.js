/* NoteManager 控制台（/）的命令行：按 `:` 打开，和笔记页的 : 命令行同一个入口感觉。

   控制台没有工程页的 CodeMirror；命令和 Tab 补全使用公共实现，这里只保留
   控制台自己的底部输出面板：
     - `help [主题]` 打开帮助（和页头“帮助”同一个窗口）
     - `nmr <子命令…>` 起一个真正的 nmr 子进程，输出经 SSE（cli_output/cli_done）流回来
     - 与其它页面共用 NmCommands、补全和 :to；控制台没有独立的 add/rm 等 CLI 短写
   控制台没有“当前工程”，命令行的 cwd 是用户主目录（daemon 侧在页面没有工程时按 home 兜底），
   所以 `:nmr add 笔记` 这类相对路径按 home 解释，绝对路径当然也可以。 */
(function () {
  'use strict';

  var _CATALOG = {
    'console_cmd.aria': { zh: '命令行', en: 'Command line' },
    'console_cmd.usage': {
      zh: [
        '控制台可用的命令（和笔记页的 `:` 命令行同一种输入方式）：',
        '  help [主题]            打开帮助（主题省略时列出控制台命令）',
        '  nmr <子命令> [参数…]   运行 nmr 子命令，例如：nmr status / nmr add ~/notes / nmr rebuild -p 0',
        '  nmr temp list|clean|delete P|clear  查看/清理临时页面记录',
        '  q                      关闭当前浏览器窗口（浏览器允许时）',
        '  to [目标]              切换操作对象，例如 to $notes/dir 或 to dir/note',
        '  config                 打开配置文件页',
        '命令行的当前目录是用户主目录（控制台没有工程目录）。Esc 关闭，↑/↓ 翻历史。'
      ].join('\n'),
      en: [
        'Available console commands (same `:` command-line style as note pages):',
        '  help [topic]           Open built-in help (lists console commands when omitted)',
        '  nmr <subcmd> [args…]   Run an nmr subcommand, e.g. nmr status / nmr add ~/notes / nmr rebuild -p 0',
        '  nmr temp list|clean|delete P|clear  Inspect or clean temporary page entries',
        '  q                      Close current browser window (when allowed by browser)',
        '  to [target]            Switch target note/project, e.g. to $notes/dir or to dir/note',
        '  config                 Open configuration page',
        'Working directory is your home folder. Press Esc to close, ↑/↓ for history.'
      ].join('\n')
    },
    'console_cmd.help_tip': {
      zh: '提示：`:help 语法` 打开帮助窗口并搜索。',
      en: 'Tip: `:help syntax` opens the help window and searches for a topic.'
    },
    'console_cmd.help_opened': { zh: '已打开帮助', en: 'Opened help' },
    'console_cmd.help_opened_topic': { zh: '已打开帮助：{topic}', en: 'Opened help: {topic}' },
    'console_cmd.unknown_line': {
      zh: '不认识的命令：{cmd}（按 :help 看可用命令）',
      en: 'Unknown command: {cmd} (type :help for available commands)'
    },
    'console_cmd.unknown_status': { zh: '未知命令', en: 'Unknown command' },
    'console_cmd.unavailable_status': { zh: '命令不可用', en: 'Command unavailable' },
    'console_cmd.done': { zh: '完成', en: 'Done' },
    'console_cmd.cannot_run': { zh: '无法运行', en: 'Failed to run' },
    'console_cmd.running': { zh: '运行中… {args}', en: 'Running… {args}' },
    'console_cmd.running_job': { zh: '运行中…（job {job}）', en: 'Running… (job {job})' },
    'console_cmd.run_failed': { zh: '无法运行 nmr：{err}', en: 'Failed to run nmr: {err}' },
    'console_cmd.killed': { zh: '已终止', en: 'Terminated' },
    'console_cmd.exit_code': { zh: '退出码 {code}', en: 'Exit code {code}' },
    'console_cmd.exit_code_line': { zh: '（退出码 {code}）', en: '(Exit code {code})' }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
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

  var HIST_KEY = 'nm-console-cmd-history';
  var MAX_HIST = 50;
  var state = { open: false, job: null, hist: [], hpos: -1 };

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function injectStyle() {
    if (document.getElementById('nm-console-cmd-style')) return;
    var css = '                                                               \
#nm-console-cmd { position: fixed; left: 0; right: 0; bottom: 0; z-index: 900; display: none; }     \
#nm-console-cmd.open { display: block; }                                                            \
#nm-console-cmd .nm-cc-panel { background: #1e1f22; color: #e6e6e6; border-top: 1px solid #3c3f41;  \
  font: 13px/1.5 ui-monospace, Menlo, Consolas, monospace; max-height: 45vh; display: flex;          \
  flex-direction: column; box-shadow: 0 -6px 20px rgba(0,0,0,.35); }                                \
#nm-console-cmd .nm-cc-row { display: flex; align-items: center; gap: 8px; padding: 8px 12px; }     \
#nm-console-cmd .nm-cc-prompt { color: #6ab0f3; font-weight: 700; }                                \
#nm-console-cmd input { flex: 1 1 auto; background: #2b2d30; color: #e6e6e6; border: 1px solid #4a4d51; \
  border-radius: 4px; padding: 4px 8px; font: inherit; outline: none; }                             \
#nm-console-cmd input:focus { border-color: #6ab0f3; }                                             \
#nm-console-cmd .nm-cc-status { color: #9aa0a6; font-size: 12px; white-space: nowrap; }             \
#nm-console-cmd .nm-cc-out { margin: 0; padding: 0 12px 10px; overflow: auto; white-space: pre-wrap; \
  max-height: 32vh; color: #cfd8dc; font: inherit; }                                                \
#nm-console-cmd .nm-cc-out:empty { display: none; }                                                 \
#nm-console-cmd .nm-cc-out .nm-cc-err { color: #ef9a9a; }                                           \
#nm-console-cmd .nm-cc-hint { color: #78909c; }';
    var style = el('style');
    style.id = 'nm-console-cmd-style';
    style.textContent = css;
    document.head.appendChild(style);
  }

  function build() {
    if (document.getElementById('nm-console-cmd')) return;
    injectStyle();
    var wrap = el('div');
    wrap.id = 'nm-console-cmd';
    wrap.innerHTML =
      '<div class="nm-cc-panel">' +
      '  <div class="nm-cc-row"><span class="nm-cc-prompt">:</span>' +
      '    <input type="text" autocomplete="off" spellcheck="false" aria-label="' + _t('console_cmd.aria') + '" data-i18n-aria-label="console_cmd.aria">' +
      '    <span class="nm-cc-status"></span></div>' +
      '  <pre class="nm-cc-out"></pre>' +
      '</div>';
    document.body.appendChild(wrap);
    wrap.querySelector('input').addEventListener('keydown', onInputKey);
    document.addEventListener('keydown', onGlobalKey, true);
  }

  function input() {
    var wrap = document.getElementById('nm-console-cmd');
    return wrap ? wrap.querySelector('input') : null;
  }

  function output() {
    var wrap = document.getElementById('nm-console-cmd');
    return wrap ? wrap.querySelector('.nm-cc-out') : null;
  }

  function setStatus(text, isError) {
    var wrap = document.getElementById('nm-console-cmd');
    if (!wrap) return;
    var s = wrap.querySelector('.nm-cc-status');
    s.textContent = text || '';
    s.style.color = isError ? '#ef9a9a' : '#9aa0a6';
  }

  function appendLine(text, isError) {
    var out = output();
    if (!out) return;
    var line = el('span', isError ? 'nm-cc-err' : '', text + '\n');
    out.appendChild(line);
    out.scrollTop = out.scrollHeight;
  }

  function clearOutput() {
    var out = output();
    if (out) out.textContent = '';
  }

  function isTypingTarget(node) {
    if (!node) return false;
    var tag = String(node.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return true;
    return !!node.isContentEditable;
  }

  function onGlobalKey(event) {
    if (state.open) return;
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key !== ':' && event.key !== '：') return;
    if (isTypingTarget(event.target)) return;
    event.preventDefault();
    open();
  }

  function onInputKey(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      return;
    }
    if (event.key === 'Enter') {
      event.preventDefault();
      var value = input().value;
      input().value = '';
      remember(value);
      run(value);
      return;
    }
    if (event.key === 'ArrowUp' || event.key === 'ArrowDown') {
      event.preventDefault();
      recall(event.key === 'ArrowUp' ? 1 : -1);
    }
  }

  function loadHistory() {
    try {
      var raw = localStorage.getItem(HIST_KEY);
      state.hist = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(state.hist)) state.hist = [];
    } catch (e) {
      state.hist = [];
    }
  }

  function remember(value) {
    value = String(value || '').trim();
    if (!value) return;
    state.hist = state.hist.filter(function (h) { return h !== value; });
    state.hist.unshift(value);
    state.hist = state.hist.slice(0, MAX_HIST);
    state.hpos = -1;
    try { localStorage.setItem(HIST_KEY, JSON.stringify(state.hist)); } catch (e) {}
  }

  function recall(delta) {
    if (!state.hist.length) return;
    state.hpos = Math.max(0, Math.min(state.hist.length - 1, (state.hpos < 0 ? -1 : state.hpos) + delta));
    if (state.hpos < 0) {
      input().value = '';
      return;
    }
    input().value = state.hist[state.hpos];
    var box = input();
    try { box.setSelectionRange(box.value.length, box.value.length); } catch (e) {}
  }

  function open(prefill) {
    build();
    var wrap = document.getElementById('nm-console-cmd');
    wrap.classList.add('open');
    state.open = true;
    loadHistory();
    var box = input();
    box.value = prefill || '';
    box.focus();
  }

  function close() {
    var wrap = document.getElementById('nm-console-cmd');
    if (!wrap) return;
    wrap.classList.remove('open');
    state.open = false;
    try { input().blur(); } catch (e) {}
  }

  // ---------------------------------------------------------------- 命令执行

  function splitArgs(text) {
    var out = [];
    var buf = '';
    var quote = '';
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (quote) {
        if (ch === quote) { quote = ''; continue; }
        buf += ch;
        continue;
      }
      if (ch === '"' || ch === "'") { quote = ch; continue; }
      if (/\s/.test(ch)) {
        if (buf) { out.push(buf); buf = ''; }
        continue;
      }
      buf += ch;
    }
    if (buf) out.push(buf);
    return out;
  }

  function helpWindow(topic) {
    if (typeof window.nmOpenHelp === 'function') {
      window.nmOpenHelp(topic || '');
      return;
    }
    var url = '/help/index.html' + (topic ? '?q=' + encodeURIComponent(topic) : '');
    var w = window.open(url, 'nm-help');
    if (w && w.focus) w.focus();
  }

  function run(text) {
    var trimmed = String(text || '').trim();
    if (!trimmed) return;
    var toks = splitArgs(trimmed);
    var cmd = String(toks[0] || '').toLowerCase();
    var rest = toks.slice(1);
    clearOutput();

    if (cmd === 'help' || cmd === 'h') {
      if (!rest.length) {
        appendLine(_t('console_cmd.usage'));
        appendLine(_t('console_cmd.help_tip'), false);
        helpWindow('');
        setStatus(_t('console_cmd.help_opened'));
        return;
      }
      if (window.NmCommands) {
        window.NmCommands.execute('help ' + rest.join(' '));
      } else {
        helpWindow(rest.join(' '));
      }
      setStatus(_t('console_cmd.help_opened_topic', {topic: rest.join(' ')}));
      return;
    }
    if (cmd === 'nmr' && !rest.length) {
      appendLine(_t('console_cmd.usage'));
      return;
    }
    if (window.NmCommands) {
      var result = window.NmCommands.execute(trimmed);
      if (result && result.error) {
        if (result.code === 'unknown') {
          appendLine(_t('console_cmd.unknown_line', {cmd: cmd}), true);
          setStatus(_t('console_cmd.unknown_status'), true);
        } else {
          appendLine(result.message, true);
          setStatus(_t('console_cmd.unavailable_status'), true);
        }
      } else if (result && result.message) {
        appendLine(result.message, false);
        setStatus(_t('console_cmd.done'));
      }
      return;
    }
    if (cmd === 'nmr') {
      if (!rest.length) { appendLine(_t('console_cmd.usage')); return; }
      if (window.NmCommands) {
        window.NmCommands.execute(trimmed);
      } else {
        runNmr(rest);
      }
      return;
    }
    appendLine(_t('console_cmd.unknown_line', {cmd: cmd}), true);
    setStatus(_t('console_cmd.unknown_status'), true);
  }

  function nmrUnavailable(msg) {
    appendLine(msg, true);
    setStatus(_t('console_cmd.cannot_run'), true);
  }

  function runNmr(args) {
    var argv = ['nmr'].concat(args);
    // 冒号命令行里 `nmr convert` 的 % 指当前笔记；控制台没有当前笔记，原样传
    if (window.__nmCliExpandConvert) {
      try { argv = window.__nmCliExpandConvert(argv); } catch (e) {}
    }
    if (window.NmCommands && window.NmCommands.expandNmrPlaceholders) {
      var ex = window.NmCommands.expandNmrPlaceholders(argv.slice(1));
      if (!ex.ok) {
        setStatus(_t('console_cmd.unavailable_status'), true);
        return {message: ex.error, error: true};
      }
      argv = ['nmr'].concat(ex.argv);
    }
    setStatus(_t('console_cmd.running', {args: argv.slice(1).join(' ')}));
    state.job = null;
    fetch('/api/cli', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({argv: argv, client_id: window.NM_CLIENT_ID || ''}),
    }).then(function (r) {
      return r.json().then(function (d) {
        if (!r.ok || !d.ok) throw new Error((d && d.error) || ('HTTP ' + r.status));
        return d;
      });
    }).then(function (d) {
      state.job = d.job;
      setStatus(_t('console_cmd.running_job', {job: d.job}));
    }).catch(function (e) {
      nmrUnavailable(_t('console_cmd.run_failed', {err: e && e.message ? e.message : e}));
    });
  }

  window.__nmNmrCommand = function (args) {
    return runNmr(splitArgs(String(args || '')));
  };

  function bindEvents() {
    var onSse = window.NM_ON_SSE;
    if (typeof onSse !== 'function') return;
    onSse('cli_output', function (e) {
      var data = {};
      try { data = JSON.parse(e.data || '{}'); } catch (err) { return; }
      if (state.job == null || data.job !== state.job) return;
      appendLine(String(data.line == null ? '' : data.line));
    });
    onSse('cli_done', function (e) {
      var data = {};
      try { data = JSON.parse(e.data || '{}'); } catch (err) { return; }
      if (state.job == null || data.job !== state.job) return;
      var code = data.code;
      if (data.killed) setStatus(_t('console_cmd.killed'), true);
      else if (code === 0) setStatus(_t('console_cmd.done'));
      else setStatus(_t('console_cmd.exit_code', {code: code}), true);
      if (code !== 0 && !data.killed) appendLine(_t('console_cmd.exit_code_line', {code: code}), true);
      state.job = null;
    });
  }

  function init() {
    build();
    bindEvents();
    loadHistory();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  window.__nmConsoleCmd = {open: open, close: close, run: run};
})();
