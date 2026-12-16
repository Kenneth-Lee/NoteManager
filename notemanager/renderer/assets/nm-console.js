/* NoteManager 控制台（/）的命令行：按 `:` 打开，和笔记页的 : 命令行同一个入口感觉。

   控制台没有工程页那套 NmEx/CodeMirror，这里保持自足：
     - `help [主题]` 打开帮助（和页头“帮助”同一个窗口）
     - `nmr <子命令…>` 起一个真正的 nmr 子进程，输出经 SSE（cli_output/cli_done）流回来
     - 常用命令的短写：add / rm / rebuild / export / default / status / open / view / search / config
   控制台没有“当前工程”，命令行的 cwd 是用户主目录（daemon 侧在页面没有工程时按 home 兜底），
   所以 `:nmr add 笔记` 这类相对路径按 home 解释，绝对路径当然也可以。 */
(function () {
  'use strict';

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
      '    <input type="text" autocomplete="off" spellcheck="false" aria-label="命令行">' +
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

  var USAGE = [
    '控制台可用的命令（和笔记页的 `:` 命令行同一种输入方式）：',
    '  help [主题]            打开帮助（主题省略就是帮助首页）',
    '  nmr <子命令> [参数…]   运行 nmr 子命令，例如：nmr status / nmr add ~/notes / nmr rebuild -p 0',
    '  add <目录>             添加到监控（= nmr add）',
    '  rm <目录>              取消监控（= nmr remove，不会删除文件）',
    '  rebuild [-p 工程]      重建（= nmr rebuild；默认只补变化）',
    '  export [-p 工程]       导出手机阅读用 .html.zip（= nmr export）',
    '  default [工程]         设为默认工程（= nmr default）',
    '  status                 看 daemon 状态（= nmr status）',
    '  open [编号]            打开工程页（/p/编号/）',
    '  view <文件>            在 Web UI 打开笔记（= nmr view）',
    '  search <关键词>        搜索（= nmr search）',
    '  nmr temp list|clean|delete P|clear  查看/清理临时页面记录',
    '  q                      关闭当前浏览器窗口（浏览器允许时）',
    '  to [目标]              切换操作对象，例如 to $notes/dir 或 to dir/note',
    '  config                 打开配置文件页',
    '命令行的当前目录是用户主目录（控制台没有工程目录）。Esc 关闭，↑/↓ 翻历史。',
  ];

  function run(text) {
    var trimmed = String(text || '').trim();
    if (!trimmed) return;
    var toks = splitArgs(trimmed);
    var cmd = String(toks[0] || '').toLowerCase();
    var rest = toks.slice(1);
    clearOutput();

    if (cmd === 'help' || cmd === 'h') {
      if (!rest.length) {
        appendLine(USAGE.join('\n'));
        appendLine('提示：`:help 语法` 打开帮助窗口并搜索。', false);
        helpWindow('');
        setStatus('已打开帮助');
        return;
      }
      if (window.NmCommands) {
        window.NmCommands.execute('help ' + rest.join(' '));
      } else {
        helpWindow(rest.join(' '));
      }
      setStatus('已打开帮助：' + rest.join(' '));
      return;
    }
    if (cmd === 'nmr' && !rest.length) {
      appendLine(USAGE.join('\n'));
      return;
    }
    if (window.NmCommands) {
      var result = window.NmCommands.execute(trimmed);
      if (result && result.error) {
        if (result.code === 'unknown') {
          appendLine('不认识的命令：' + cmd + '（按 :help 看可用命令）', true);
          setStatus('未知命令', true);
        } else {
          appendLine(result.message, true);
          setStatus('命令不可用', true);
        }
      } else if (result && result.message) {
        appendLine(result.message, false);
        setStatus('完成');
      }
      return;
    }
    if (cmd === 'config') {
      window.location.href = '/config';
      return;
    }
    if (cmd === 'open') {
      var idx = rest[0];
      window.location.href = (idx === undefined || idx === '') ? '/p/0/' : '/p/' + encodeURIComponent(idx) + '/';
      return;
    }
    if (cmd === 'nmr') {
      if (!rest.length) { appendLine(USAGE.join('\n')); return; }
      if (window.NmCommands) {
        window.NmCommands.execute(trimmed);
      } else {
        runNmr(rest);
      }
      return;
    }
    var aliases = {
      add: 'add', rm: 'remove', remove: 'remove', rebuild: 'rebuild', export: 'export',
      default: 'default', status: 'status', view: 'view', search: 'search',
    };
    if (aliases[cmd]) {
      runNmr([aliases[cmd]].concat(rest));
      return;
    }
    appendLine('不认识的命令：' + cmd + '（按 :help 看可用命令）', true);
    setStatus('未知命令', true);
  }

  function nmrUnavailable(msg) {
    appendLine(msg, true);
    setStatus('无法运行', true);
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
        setStatus('命令不可用', true);
        return {message: ex.error, error: true};
      }
      argv = ['nmr'].concat(ex.argv);
    }
    setStatus('运行中… ' + argv.slice(1).join(' '));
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
      setStatus('运行中…（job ' + d.job + '）');
    }).catch(function (e) {
      nmrUnavailable('无法运行 nmr：' + (e && e.message ? e.message : e));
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
      if (data.killed) setStatus('已终止', true);
      else if (code === 0) setStatus('完成');
      else setStatus('退出码 ' + code, true);
      if (code !== 0 && !data.killed) appendLine('（退出码 ' + code + '）', true);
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
