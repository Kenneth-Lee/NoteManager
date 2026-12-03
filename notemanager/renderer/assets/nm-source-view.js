/* NoteManager source view core: profile-driven mount of the CodeMirror
   instance shared by editable project pages and read-only temp/help pages.
   It absorbs nm-source-status.js (status line), nm-readonly-source.js
   (read-only mount) and the editor-creation part of nm-editor.js, and it
   owns the window.__nmCM platform contract for every page that has a
   source tab. */
(function () {
  'use strict';

  var VIM_LS = 'nm-editor-vim';

  function readVimPref() {
    try {
      return window.localStorage.getItem(VIM_LS) === '1';
    } catch (e) {
      return false;
    }
  }

  function writeVimPref(on) {
    try {
      if (on) window.localStorage.setItem(VIM_LS, '1');
      else window.localStorage.removeItem(VIM_LS);
    } catch (e) {}
  }

  function profile() {
    return window.NM_PROFILE || {};
  }

  /* ---------- status line (absorbed from nm-source-status.js) ---------- */

  function charCount(text) {
    return typeof Array.from === 'function' ? Array.from(text).length : text.length;
  }

  function installStatus(cm, options) {
    options = options || {};
    var status = document.getElementById('nm-source-status');
    var position = document.getElementById('nm-source-position');
    var count = document.getElementById('nm-source-count');
    var ro = document.getElementById('nm-source-ro');
    if (ro) ro.hidden = !options.readOnly;
    if (options.readOnly && status) status.textContent = '只读';
    function updatePosition() {
      if (!position) return;
      var cursor = cm.getCursor();
      position.textContent = '行 ' + (cursor.line + 1) + '，列 ' + (cursor.ch + 1) +
        ' / ' + cm.lineCount() + ' 行';
    }
    function updateCount() {
      if (!count) return;
      count.textContent = charCount(cm.getValue()) + ' 字符';
    }
    function refresh() {
      updatePosition();
      updateCount();
    }
    cm.on('cursorActivity', updatePosition);
    cm.on('change', updateCount);
    refresh();
    return {refresh: refresh};
  }

  window.NmSourceStatus = {install: installStatus};

  /* ---------- nm-rst / nm-md syntax modes (moved from nm-editor.js) ---------- */

  function registerModes() {
    if (typeof CodeMirror === 'undefined' || !CodeMirror.defineMode) return;

    function nmRstAdornment(text) {
      var t = String(text || '').trim();
      if (t.length < 2) return false;
      var ch = t.charAt(0);
      if (!/[=\-~^*"'`#<>+:]/.test(ch)) return false;
      for (var i = 1; i < t.length; i++) {
        if (t.charAt(i) !== ch) return false;
      }
      return true;
    }

    function nmRstMode() {
      return {
        startState: function () {
          return {inLiteral: false, literalIndent: 0, pendingLiteral: false};
        },
        copyState: function (state) {
          return {
            inLiteral: state.inLiteral,
            literalIndent: state.literalIndent,
            pendingLiteral: state.pendingLiteral
          };
        },
        token: function (stream, state) {
          if (stream.sol()) {
            var line = stream.string || '';
            if (state.inLiteral) {
              if (!line.trim()) {
                stream.skipToEnd();
                return null;
              }
              var indent = (line.match(/^\s*/) || [''])[0].length;
              if (indent >= state.literalIndent) {
                stream.skipToEnd();
                return 'nm-literal';
              }
              state.inLiteral = false;
            }
            if (state.pendingLiteral) {
              if (!line.trim()) {
                stream.skipToEnd();
                return null;
              }
              if (/^\s+\S/.test(line)) {
                state.inLiteral = true;
                state.literalIndent = (line.match(/^\s*/) || [''])[0].length;
                stream.skipToEnd();
                return 'nm-literal';
              }
              state.pendingLiteral = false;
            }
            if (/::\s*$/.test(line)) {
              state.pendingLiteral = true;
            }
            var next = stream.lookAhead(1) || '';
            if (nmRstAdornment(line)) {
              stream.skipToEnd();
              return 'nm-adornment';
            }
            if (line.trim() && nmRstAdornment(next)) {
              stream.skipToEnd();
              return 'nm-title';
            }
            if (/^\s*\.\.\s+_[^:]+:/.test(line)) {
              stream.skipToEnd();
              return 'nm-label';
            }
            if (/^\s*\.\.\s+/.test(line)) {
              stream.skipToEnd();
              return 'nm-directive';
            }
            if (/^\s*:[A-Za-z0-9_-]+:/.test(line) && !/^:[A-Za-z0-9_-]+:`/.test(line)) {
              stream.skipToEnd();
              return 'nm-field';
            }
            if (/^\s*\|/.test(line)) {
              stream.skipToEnd();
              return 'nm-quote';
            }
            if (/^\s*(?:[-+*]|\d+\.)\s+/.test(line)) {
              stream.match(/^\s*(?:[-+*]|\d+\.)\s+/);
              return 'nm-list';
            }
          }
          if (stream.eatSpace()) return null;

          var role = stream.match(/^:[A-Za-z0-9_-]+:`[^`]*`/);
          if (role) {
            if (/^:index:/.test(role[0])) return 'nm-index';
            if (/^:dtag:/.test(role[0])) return 'nm-dtag';
            if (/^:math:/.test(role[0])) return 'nm-math';
            return 'nm-role';
          }
          if (stream.match(/^``[^`]+``/)) return 'string';
          if (stream.match(/^\*\*[^*]+\*\*/)) return 'strong';
          if (stream.match(/^\*[^*]+\*/)) return 'em';
          stream.next();
          return null;
        }
      };
    }

    function nmMdMode(config) {
      var md = CodeMirror.getMode(config, 'markdown');
      return {
        startState: function () { return {md: CodeMirror.startState(md)}; },
        copyState: function (state) { return {md: CodeMirror.copyState(md, state.md)}; },
        token: function (stream, state) {
          if (stream.sol() && /^\s*(?:[-+*]|\d+\.)\s+/.test(stream.string)) {
            stream.match(/^\s*(?:[-+*]|\d+\.)\s+/);
            return 'nm-list';
          }
          var role = stream.match(/^:[A-Za-z0-9_-]+:`[^`]*`/);
          if (role) {
            if (/^:index:/.test(role[0])) return 'nm-index';
            if (/^:dtag:/.test(role[0])) return 'nm-dtag';
            if (/^:math:/.test(role[0])) return 'nm-math';
            return 'nm-role';
          }
          var before = stream.string.charAt(stream.pos - 1);
          if ((stream.sol() || !before || /\s/.test(before)) &&
              stream.match(/^#[^\s#][\w\u4e00-\u9fff/+.-]*/)) {
            return 'nm-dtag';
          }
          return md.token(stream, state.md);
        }
      };
    }

    try {
      if (!CodeMirror.modes['nm-rst']) CodeMirror.defineMode('nm-rst', nmRstMode);
      if (!CodeMirror.modes['nm-md']) CodeMirror.defineMode('nm-md', nmMdMode);
    } catch (e) {}
  }

  registerModes();

  /* ---------- refresh lifecycle ---------- */

  function scheduleRefresh(cm) {
    if (!cm) return;
    var h = Math.max(360, window.innerHeight - 220) + 'px';
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        cm.setSize(null, h);
        cm.refresh();
        cm.setSize(null, h);
        cm.refresh();
      });
    });
  }

  function sourcePanelVisible() {
    var sourcePanel = document.getElementById('nm-panel-source');
    if (!sourcePanel) return false;
    return (
      sourcePanel.classList.contains('active') ||
      (document.body.classList && document.body.classList.contains('nm-split'))
    );
  }

  /* ---------- ?src&line jump parameters (moved from nm-editor.js) ---------- */

  function getJumpParams() {
    try {
      var u = new URL(window.location.href);
      var src = (u.searchParams.get('src') || '').trim();
      var ln = parseInt(u.searchParams.get('line') || '0', 10);
      if (!src) return null;
      return {src: src.replace(/\\/g, '/'), line: ln > 0 ? ln : 1, url: u};
    } catch (e) {
      return null;
    }
  }

  function applyJump(cm) {
    var jump = getJumpParams();
    if (!jump) return;
    var p = profile();
    var rel = String(p.source_rel || p.source_path || '').replace(/\\/g, '/');
    if (!rel || jump.src !== rel) return;
    setTimeout(function () {
      var line0 = Math.max(0, jump.line - 1);
      /* 页签点击处的“渲染→源码位置同步”会把光标拉回渲染页顶部，
         与跳转意图相反。标记一次让同步让路（notemanager.js 消费此标记）。 */
      window.__nmSourceJump = true;
      var srcTab = document.querySelector('.nm-tab[data-tab="source"]');
      if (srcTab && typeof srcTab.click === 'function') srcTab.click();
      cm.focus();
      cm.setCursor({line: line0, ch: 0});
      cm.scrollIntoView({line: line0, ch: 0}, 120);
      setTimeout(function () { window.__nmSourceJump = false; }, 300);
      try {
        jump.url.searchParams.delete('src');
        jump.url.searchParams.delete('line');
        window.history.replaceState({}, '', jump.url.pathname + (jump.url.search ? jump.url.search : '') + jump.url.hash);
      } catch (e) {}
    }, 20);
  }

  /* ---------- mount ---------- */

  function mount(opts) {
    opts = opts || {};
    var mountEl = document.getElementById('nm-editor-mount');
    var jsonEl = document.getElementById('nm-source-json');
    if (!mountEl || !jsonEl || typeof CodeMirror === 'undefined') return null;

    var text = '';
    try {
      text = JSON.parse(jsonEl.textContent);
    } catch (e) {
      text = '';
    }
    if (typeof text !== 'string') text = '';

    // CodeMirror materializes a trailing empty line for a final newline.
    // Editable mounts hide that phantom line (nm-editor.js adds the
    // trailing newline back on save); read-only mounts keep the text as-is.
    if (!opts.readOnly) text = text.replace(/\r?\n$/, '');

    var p = profile();
    var ext = String(p.source_ext || '').toLowerCase();
    var modeName = ext === '.md' ? 'nm-md' : (ext === '.rst' ? 'nm-rst' : null);

    var ta = document.createElement('textarea');
    ta.value = text;
    if (opts.readOnly) ta.setAttribute('readonly', 'readonly');
    mountEl.appendChild(ta);
    var cm = CodeMirror.fromTextArea(ta, {
      readOnly: !!opts.readOnly,
      lineNumbers: true,
      mode: modeName,
      theme: 'afternoon',
      indentUnit: 4,
      lineWrapping: true,
    });
    cm.setSize(null, Math.max(360, window.innerHeight - 220));

    window.__nmCM = cm;
    window.__nmSourceReadOnly = !!opts.readOnly;
    window.__nmSourceStatus = installStatus(cm, {readOnly: !!opts.readOnly});

    /* Vim preference: local storage + optional checkbox + broadcast event. */
    var vimCb = document.getElementById('nm-source-vim');
    var vimPrefApplied = null;  /* 上次由偏好驱动的 keyMap 状态 */
    function vimKeyMapAvailable() {
      return !!(CodeMirror.keyMap && CodeMirror.keyMap.vim);
    }
    function applyVimKeyMap(useVim) {
      var on = !!(useVim && vimKeyMapAvailable());
      cm.setOption('keyMap', on ? 'vim' : 'default');
      vimPrefApplied = on;
      if (vimCb) vimCb.checked = on;
      writeVimPref(on);
      window.__nmVimEnabled = on;
      try {
        document.dispatchEvent(new CustomEvent('nm-vim-pref', {detail: {on: on}}));
      } catch (e) {}
      /* 只读实例不写状态栏：那里由 installStatus 维护“只读”状态。 */
      if (on && !opts.readOnly) {
        var status = document.getElementById('nm-source-status');
        if (status) status.textContent = 'Vim 模式：:help 查看命令';
      }
    }
    applyVimKeyMap(readVimPref());
    if (vimCb) {
      vimCb.addEventListener('change', function () {
        applyVimKeyMap(vimCb.checked);
      });
    }

    /* Pages baked as editable but served without the /p/N/ console channel
       (exported copies, static serving) degrade to this read-only view. */
    if (opts.readOnly && p.editable && !p.editable_runtime) {
      var tb = document.querySelector('.nm-source-toolbar');
      if (tb) tb.style.display = 'none';
      var hint = document.createElement('div');
      hint.className = 'nm-source-readonly-hint';
      hint.textContent =
        '当前页面不是通过 NoteManager 控制台打开（或无法访问 /p/… 路径），源文件以只读方式显示；编辑与保存需在本机使用 Web 控制台浏览工程。';
      mountEl.insertBefore(hint, mountEl.firstChild);
    }

    /* Lifecycle: refresh + focus whenever the source panel becomes visible. */
    var srcTab = document.querySelector('.nm-tab[data-tab="source"]');
    if (srcTab) {
      srcTab.addEventListener('click', function () {
        /* 进入页签时同步偏好：只在存储值相对上次应用发生变化时重设，
           避免覆盖程序性 keyMap（如对象编辑器跟随主编辑器的设置）。 */
        var want = readVimPref();
        if (want !== vimPrefApplied) applyVimKeyMap(want);
        scheduleRefresh(cm);
        setTimeout(function () {
          cm.focus();
        }, 0);
      });
    }
    var sourcePanel = document.getElementById('nm-panel-source');
    if (sourcePanel && window.IntersectionObserver) {
      var io = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (en) {
            if (en.target !== sourcePanel) return;
            if (en.intersectionRatio <= 0) return;
            scheduleRefresh(cm);
          });
        },
        {threshold: [0, 0.01, 1]}
      );
      io.observe(sourcePanel);
    }
    window.addEventListener('resize', function () {
      if (!sourcePanelVisible()) return;
      scheduleRefresh(cm);
    });
    document.addEventListener('nm-layout-change', function () {
      if (!sourcePanelVisible()) return;
      scheduleRefresh(cm);
    });

    applyJump(cm);

    return cm;
  }

  /* ---------- shared ex commands (every source page, read-only included) ----------
     CodeMirror.Vim 的 ex 注册表是全局的；nm-editor.js 在可编辑页随后注册
     覆盖版本（保存/未保存守卫等），只读页保留这里的页面级实现。
     页面级命令只依赖共享 chrome（页签/底部按钮/帮助路由），不碰缓冲区。 */
  function sharedStatus(text, isError) {
    var el = document.getElementById('nm-source-status');
    if (!el) return;
    el.textContent = String(text || '');
    el.style.color = isError ? '#e5a3a3' : '';
  }

  function registerSharedExCommands() {
    if (typeof CodeMirror === 'undefined' || !CodeMirror.Vim ||
        typeof CodeMirror.Vim.defineEx !== 'function') return;

    function openHelpProject(topic) {
      var params = [];
      topic = String(topic || '').trim();
      if (topic) params.push('q=' + encodeURIComponent(topic));
      params.push('from=' + encodeURIComponent(window.location.href));
      // 帮助是独立阅读上下文：新标签页打开，不打断当前 Vim 状态。
      window.open('/help/index.html?' + params.join('&'), '_blank', 'noopener');
    }

    function clickButton(id, unavailable) {
      var btn = document.getElementById(id);
      if (!btn || btn.disabled || btn.style.display === 'none' || btn.hidden) {
        sharedStatus(unavailable || '当前没有可用的按钮: ' + id, true);
        return;
      }
      btn.click();
    }

    function switchToRender() {
      var tab = document.querySelector('.nm-tab[data-tab="render"]');
      if (tab && typeof tab.click === 'function') tab.click();
    }

    CodeMirror.Vim.defineEx('help', 'help', function (cm, params) {
      openHelpProject(((params && params.args) || []).join(' '));
    });
    CodeMirror.Vim.defineEx('vimhelp', 'vimhelp', function (cm, params) {
      openHelpProject(((params && params.args) || []).join(' '));
    });
    CodeMirror.Vim.defineEx('split', 'split', function () {
      clickButton('nm-split-btn');
    });
    CodeMirror.Vim.defineEx('sync', 'sync', function () {
      if (!document.body.classList.contains('nm-split')) {
        sharedStatus('先分屏（:split）再开启同步滚动', true);
        return;
      }
      clickButton('nm-sync-btn');
    });
    CodeMirror.Vim.defineEx('quit', 'q', function () {
      switchToRender();
    });
    CodeMirror.Vim.defineEx('external', 'ext', function () {
      clickButton('nm-open-external', '本页不支持外部编辑');
    });
  }
  registerSharedExCommands();

  /* Auto mount: every page that is not runtime-editable gets the shared
     read-only viewer. Runtime-editable pages leave the mount to
     nm-editor.js (the editable superset), which calls NmSourceView.mount()
     after registering its CodeMirror extensions. */
  if (!profile().editable_runtime) {
    var start = function () {
      mount({readOnly: true});
    };
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', start);
    } else {
      start();
    }
  }

  window.NmSourceView = {
    mount: mount,
    profile: profile,
    scheduleRefresh: scheduleRefresh,
    readVimPref: readVimPref,
    writeVimPref: writeVimPref,
  };
})();
