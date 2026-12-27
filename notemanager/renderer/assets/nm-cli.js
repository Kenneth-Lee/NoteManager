/* WebUI 里跑 nmr 自己的子命令：`:nmr status`、`:nmr rebuild -p 0`、`:nmr diag 清单.txt` …
   daemon 起一个真正的 nmr 子进程，输出逐行经 SSE（cli_output / cli_done）推回本页，
   显示在一个对话框里；对话框上有“终止”按钮。设计见 docs/web-cli.md。 */
(function () {
  'use strict';
  var _CATALOG = {
    'webcli.dialog_aria': { zh: 'nmr 命令输出', en: 'nmr Command Output' },
    'webcli.kill': { zh: '终止', en: 'Terminate' },
    'webcli.kill_title': { zh: '终止这个命令（连同它的子进程）', en: 'Terminate this command (and its subprocesses)' },
    'webcli.close_title': { zh: '关闭（Esc）', en: 'Close (Esc)' },
    'webcli.foot': {
      zh: '输出随命令实时追加；关闭窗口不会终止命令，终止请用“终止”。',
      en: 'Output streams live; closing this dialog does not stop the command—use "Terminate" to stop it.'
    },
    'webcli.confirm_close_running': {
      zh: '命令仍在运行。关闭窗口不会终止它，确定关闭？（输出不再显示）',
      en: 'The command is still running. Closing this dialog will not stop it. Close anyway?'
    },
    'webcli.status.running': { zh: '运行中…', en: 'Running…' },
    'webcli.err.start_failed': { zh: '无法启动', en: 'Failed to start' },
    'webcli.err.prefix': { zh: '错误: {err}', en: 'Error: {err}' },
    'webcli.status.failed': { zh: '失败', en: 'Failed' },
    'webcli.status.disconnected': {
      zh: '连接断开：daemon 已停止或正在重启…',
      en: 'Disconnected: daemon stopped or restarting…'
    },
    'webcli.out.disconnected': {
      zh: '── 与 daemon 的连接已断开（命令输出到此为止）──',
      en: '── Disconnected from daemon (command output ended here) ──'
    },
    'webcli.status.waiting': {
      zh: '等待 daemon 回来…（已等 {sec} 秒）',
      en: 'Waiting for daemon… ({sec}s elapsed)'
    },
    'webcli.status.reloading': {
      zh: 'daemon 已回来，3 秒后刷新页面（Esc 取消）',
      en: 'Daemon is back; reloading in 3s (Esc to cancel)'
    },
    'webcli.out.reloading': { zh: 'daemon 已重启，页面即将刷新…', en: 'Daemon restarted; reloading page…' },
    'webcli.status.back': { zh: 'daemon 已回来，刷新页面可继续', en: 'Daemon is back; reload page to continue' },
    'webcli.out.back': { zh: 'daemon 已回来。', en: 'Daemon is back.' },
    'webcli.status.not_recovered': { zh: 'daemon 未恢复', en: 'Daemon did not recover' },
    'webcli.out.not_recovered': {
      zh: 'daemon 没有回来：请在终端运行 nmr start，然后刷新页面。',
      en: 'Daemon did not recover: run `nmr start` in a terminal, then reload the page.'
    },
    'webcli.status.killed': { zh: '已终止', en: 'Terminated' },
    'webcli.status.exit_code': { zh: '退出码 {code}', en: 'Exit code {code}' },
    'webcli.err.no_pipe': {
      zh: '页面里只能运行 nmr 的子命令，不支持管道和重定向',
      en: 'Only nmr subcommands can run in the page; pipes and redirections are not supported'
    },
    'webcli.confirm_self_change': {
      zh: '这条命令会改变正在运行的 NoteManager 本身：\n\nnmr {cmd}\n\n确定执行？',
      en: 'This command modifies the running NoteManager instance itself:\n\nnmr {cmd}\n\nRun anyway?'
    },
    'webcli.msg.cancelled': { zh: '已取消', en: 'Cancelled' }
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

  if (!window.NmEx || document.getElementById('nm-cli-dialog')) return;

  function splitArgs(text) {
    var out = [], cur = '', q = null;
    var s = String(text || '');
    for (var i = 0; i < s.length; i++) {
      var ch = s[i];
      if (q) { if (ch === q) { q = null; } else { cur += ch; } continue; }
      if (ch === '"' || ch === "'") { q = ch; continue; }
      if (/\s/.test(ch)) { if (cur) { out.push(cur); cur = ''; } continue; }
      cur += ch;
    }
    if (cur) out.push(cur);
    return out;
  }

  var state = { job: null, awaiting: false, buffer: [], dialog: null, out: null, killBtn: null, title: null, closeBtn: null,
                argv: [], disconnected: false, reloadTimer: null, pollTimer: null };

  function ensureDialog() {
    if (state.dialog) return state.dialog;
    var overlay = document.createElement('div');
    overlay.id = 'nm-cli-dialog'; overlay.className = 'nm-cli-overlay';
    overlay.innerHTML =
      '<div class="nm-cli-box" role="dialog" aria-label="' + _t('webcli.dialog_aria') + '" data-i18n-aria-label="webcli.dialog_aria">' +
      '<div class="nm-cli-head"><span class="nm-cli-title"></span>' +
      '<span class="nm-cli-status"></span>' +
      '<button type="button" class="nm-cli-kill" data-i18n="webcli.kill" data-i18n-title="webcli.kill_title" title="' + _t('webcli.kill_title') + '">' + _t('webcli.kill') + '</button>' +
      '<button type="button" class="nm-cli-close" data-i18n-title="webcli.close_title" title="' + _t('webcli.close_title') + '">×</button></div>' +
      '<pre class="nm-cli-out"></pre>' +
      '<div class="nm-cli-foot" data-i18n="webcli.foot">' + _t('webcli.foot') + '</div>' +
      '</div>';
    document.body.appendChild(overlay);
    state.dialog = overlay;
    state.out = overlay.querySelector('.nm-cli-out');
    state.title = overlay.querySelector('.nm-cli-title');
    state.status = overlay.querySelector('.nm-cli-status');
    state.killBtn = overlay.querySelector('.nm-cli-kill');
    state.closeBtn = overlay.querySelector('.nm-cli-close');
    state.killBtn.addEventListener('click', function () { if (state.job != null) post('/api/cli_kill', { job: state.job }); });
    state.closeBtn.addEventListener('click', function () { closeDialog(); });
    overlay.tabIndex = -1;
    // Esc 关闭：对话框打开期间监听全局 keydown（对话框本身不一定有焦点）
    document.addEventListener('keydown', function (ev) {
      if (ev.key !== 'Escape' || !state.dialog || !state.dialog.classList.contains('open')) return;
      var t = ev.target && ev.target.tagName;
      if (t === 'INPUT' || t === 'TEXTAREA' || (ev.target && ev.target.closest && ev.target.closest('.CodeMirror, .cm-editor'))) return;
      ev.preventDefault(); ev.stopPropagation();
      closeDialog();
    }, true);
    return overlay;
  }

  function closeDialog() {
    if (!state.dialog) return;
    if (state.reloadTimer) { clearTimeout(state.reloadTimer); state.reloadTimer = null; }   // Esc 取消自动刷新
    if (state.job != null && state.killBtn && !state.killBtn.disabled) {
      if (!window.confirm(_t('webcli.confirm_close_running'))) return;
    }
    state.dialog.classList.remove('open');
  }

  function post(url, body) {
    return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
      .then(function (r) { return r.text().then(function (t) { try { return t ? JSON.parse(t) : {}; } catch (e) { return {}; } }); });
  }

  function appendLine(line) {
    var atEnd = state.out.scrollHeight - state.out.scrollTop - state.out.clientHeight < 24;
    state.out.textContent += line + '\n';
    if (atEnd) state.out.scrollTop = state.out.scrollHeight;
  }

  function setStatus(text, running) {
    state.status.textContent = text;
    state.killBtn.disabled = !running;
    state.killBtn.style.display = running ? '' : 'none';
  }

  /* `nmr convert` 的路径缩写：% 或没写路径都指当前笔记。子进程的 cwd 是本页所在工程目录，
     所以用相对工程根的路径；没写 -o 时产物放到下载目录（--downloads），别落在工程里。 */
  function expandConvert(argv) {
    if (argv[1] !== 'convert') return argv;
    var p = window.NM_PROFILE || {};
    var rel = p.source_rel ? String(p.source_rel).replace(/\\/g, '/') : (p.flavor === 'temp' && p.source_path ? String(p.source_path).replace(/\\/g, '/') : '');
    if (!rel) return argv;
    var rest = argv.slice(2), used = false;
    rest = rest.map(function (t) { if (t === '%') { used = true; return rel; } return t; });
    if (!used && !rest.some(function (t) { return /\.(rst|md)$/i.test(t); })) { rest.unshift(rel); used = true; }
    if (used && !rest.some(function (t) { return t === '-o' || t === '--output'; })) rest.push('--downloads');
    return ['nmr', 'convert'].concat(rest);
  }
  window.__nmCliExpandConvert = expandConvert;

  function run(argsText) {
    hookEvents();   /* 命令可能在引导脚本刚建好 EventSource 的瞬间就发出，先把监听挂上 */
    var argv = expandConvert(splitArgs('nmr ' + String(argsText || '').trim()));
    if (window.NmCommands && window.NmCommands.expandNmrPlaceholders) {
      var ex = window.NmCommands.expandNmrPlaceholders(argv.slice(1));
      if (!ex.ok) return {message: ex.error, error: true};
      argv = ['nmr'].concat(ex.argv);
    }
    if (argv.length === 1) argv.push('--help');
    ensureDialog();
    state.dialog.classList.add('open');
    try { state.dialog.focus(); } catch (e) {}
    state.disconnected = false; state.argv = argv.slice(1);
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
    setStatus(_t('webcli.status.running'), true);
    return startJob(argv, window.NM_CLIENT_ID || '');
  }

  function startJob(argv, clientId) {
    state.title.textContent = argv.join(' ');
    state.out.textContent = '';
    state.job = null; state.awaiting = true; state.buffer = [];   /* 输出可能比 POST 的响应先到，先攒着 */
    return post('/api/cli', { argv: argv, client_id: clientId })
      .then(function (r) {
        if (!r || r.ok === false) {
          var errMsg = (r && r.error) || _t('webcli.err.start_failed');
          appendLine(_t('webcli.err.prefix', {err: errMsg}));
          setStatus(_t('webcli.status.failed'), false);
          return { message: errMsg, error: true };
        }
        state.awaiting = false; state.job = r.job;
        state.buffer.forEach(function (d) { if (d.job === r.job) appendLine(d.line || ''); });
        state.buffer = [];
        return null;
      })
      .catch(function (e) {
        appendLine(_t('webcli.err.prefix', {err: e})); setStatus(_t('webcli.status.failed'), false);
        return { message: String(e), error: true };
      });
  }

  function onOutput(data) {
    if (!state.dialog) return;
    if (state.awaiting) { state.buffer.push(data); return; }
    if (data.job !== state.job) return;
    appendLine(data.line || '');
  }
  /* SSE 断开（daemon 被 stop / 重启）：命令的 cli_done 永远到不了。轮询 daemon 是否回来：
     回来了且是 start 类命令 → 几秒后刷新页面（Esc 取消）；没回来 → 提示手动 nmr start 后刷新。 */
  function onDisconnected() {
    if (!state.dialog || !state.dialog.classList.contains('open') || state.disconnected) return;
    if (state.job == null && !state.awaiting) return;
    state.disconnected = true; state.job = null; state.awaiting = false;
    setStatus(_t('webcli.status.disconnected'), false);
    appendLine('');
    appendLine(_t('webcli.out.disconnected'));
    var isStart = state.argv[0] === 'start';
    var tries = 0, maxTries = 120;   /* 大工程的 daemon 启动要恢复全部 watcher，几十秒 */
    state.pollTimer = setInterval(function () {
      tries++;
      if (tries % 5 === 0) setStatus(_t('webcli.status.waiting', {sec: tries}), false);
      fetch('/api/ping', { cache: 'no-store' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        clearInterval(state.pollTimer); state.pollTimer = null;
        if (isStart) {
          setStatus(_t('webcli.status.reloading'), false);
          appendLine(_t('webcli.out.reloading'));
          state.reloadTimer = setTimeout(function () { window.location.reload(); }, 3000);
        } else {
          setStatus(_t('webcli.status.back'), false);
          appendLine(_t('webcli.out.back'));
        }
      }).catch(function () {
        if (tries >= maxTries) {
          clearInterval(state.pollTimer); state.pollTimer = null;
          setStatus(_t('webcli.status.not_recovered'), false);
          appendLine(_t('webcli.out.not_recovered'));
        }
      });
    }, 1000);
  }

  function onDone(data) {
    if (state.awaiting) { setTimeout(function () { onDone(data); }, 50); return; }
    if (data.job !== state.job || !state.dialog) return;
    state.job = null;
    setStatus(data.killed ? _t('webcli.status.killed') : _t('webcli.status.exit_code', {code: data.code}), false);
  }

  /* EventSource 由页面引导脚本稍后建立（重连时还会换对象），等它出现再挂监听 */
  var hooked = null;
  function hookEvents() {
    var es = window.NM_EVENT_SOURCE;
    if (es && es !== hooked) {
      hooked = es;
      es.addEventListener('cli_output', function (e) { if (es === hooked) { try { onOutput(JSON.parse(e.data)); } catch (err) {} } });
      es.addEventListener('cli_done', function (e) { if (es === hooked) { try { onDone(JSON.parse(e.data)); } catch (err) {} } });
      es.addEventListener('error', function () { if (es === hooked) setTimeout(onDisconnected, 300); });
    }
    setTimeout(hookEvents, 500);
  }
  hookEvents();
  window.__nmCliRun = run;
  window.__nmNmrCommand = function (args) {
    var text = String(args || '').trim();
    var toks = splitArgs('nmr ' + text).slice(1);
    if (toks.some(function (tk) { return tk === '|' || tk === ';' || tk === '>' || tk === '>>' || tk === '<' || tk === '&&'; })) {
      return { message: _t('webcli.err.no_pipe'), error: true };
    }
    if (/^\s*(stop|remove|reload|desktop)\b/.test(text) && !window.confirm(_t('webcli.confirm_self_change', {cmd: text}))) {
      return { message: _t('webcli.msg.cancelled') };
    }
    var result = run(text);
    return (result && result.error) ? result : null;
  };
})();
