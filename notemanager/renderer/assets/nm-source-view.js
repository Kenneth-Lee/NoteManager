/* NoteManager source view core: profile-driven mount of the CodeMirror
   instance shared by editable project pages and read-only temp/help pages.
   It absorbs nm-source-status.js (status line), nm-readonly-source.js
   (read-only mount) and the editor-creation part of nm-editor.js, and it
   owns the window.__nmCM platform contract for every page that has a
   source tab. */
(function () {
  /* 代码文件的只读源码视图（引用定位打开 .py/.c 等）：按后缀选 CodeMirror mode（docs/temp-links.md） */
  var CODE_MODES = {'.py': 'python', '.c': 'text/x-csrc', '.h': 'text/x-csrc', '.cpp': 'text/x-c++src', '.cc': 'text/x-c++src', '.hpp': 'text/x-c++src',
                    '.java': 'text/x-java', '.cs': 'text/x-csharp', '.js': 'javascript', '.mjs': 'javascript', '.ts': 'javascript', '.jsx': 'javascript',
                    '.css': 'css', '.html': 'htmlmixed', '.htm': 'htmlmixed', '.xml': 'xml', '.sh': 'shell', '.bash': 'shell', '.zsh': 'shell',
                    '.yaml': 'yaml', '.yml': 'yaml', '.go': 'go', '.rs': null,   /* rust mode 依赖 simplemode addon，npm 包里不带，先用纯文本 */ '.json': {name: 'javascript', json: true}};
  'use strict';

  var _CATALOG = {
    'source_view.readonly': { zh: '只读', en: 'Read-only' },
    'source_view.position': {
      zh: '行 {line}，列 {col} / {total} 行',
      en: 'Ln {line}, Col {col} / {total} lines'
    },
    'source_view.word_count': { zh: '{count} 字', en: '{count} words' },
    'source_view.init_failed': { zh: '编辑器初始化失败：{msg}', en: 'Editor initialization failed: {msg}' },
    'source_view.missing_json': {
      zh: '页面缺少 nm-source-json（源码没有内嵌）',
      en: 'Missing nm-source-json (source not embedded in page)'
    },
    'source_view.missing_cm': {
      zh: 'CodeMirror 脚本未加载（_static/codemirror/lib/codemirror.js 请求失败或未拷贝）',
      en: 'CodeMirror script failed to load (_static/codemirror/lib/codemirror.js)'
    },
    'source_view.vim_status': { zh: 'Vim 模式：:help 查看命令', en: 'Vim mode: :help for commands' },
    'source_view.readonly_hint': {
      zh: '当前页面不是通过 NoteManager 控制台打开（或无法访问 /p/… 路径），源文件以只读方式显示；编辑与保存需在本机使用 Web 控制台浏览工程。',
      en: 'This page is not served via the NoteManager console (or /p/… is unavailable), so source is shown read-only; open the project through the local Web console to edit and save.'
    },
    'source_view.no_button': { zh: '当前没有可用的按钮: {id}', en: 'Button not available on this page: {id}' },
    'source_view.no_cmd_core': { zh: '命令核心未加载', en: 'Command core not loaded' },
    'source_view.no_split': { zh: '本页没有可分屏的源文件视图', en: 'No splittable source view on this page' },
    'source_view.sync_needs_split': {
      zh: '先分屏（:split）再开启同步滚动',
      en: 'Enter split view (:split) before enabling synchronized scrolling'
    },
    'source_view.no_external': { zh: '本页不支持外部编辑', en: 'External editor is not supported on this page' },
    'source_view.no_sidebar': { zh: '本页没有侧边栏', en: 'No sidebar on this page' },
    'source_view.sidebar_usage': { zh: '切换侧边栏（:sidebar on|off）', en: 'Toggle sidebar (:sidebar on|off)' }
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

  /* 全文字数：汉字逐字计数，英文按词计数（数字串算一词，含内部连字符/撇号）。
    用户关心的是“全文有多少字”，而不是原始字符数。 */
  var CJK_CHAR_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff]/g;
  var LATIN_WORD_RE = /[A-Za-z0-9]+(?:['\u2019-][A-Za-z0-9]+)*/g;

  function wordCount(text) {
    var cjk = text.match(CJK_CHAR_RE);
    var words = text.match(LATIN_WORD_RE);
    return (cjk ? cjk.length : 0) + (words ? words.length : 0);
  }

  function installStatus(cm, options) {
    options = options || {};
    var status = document.getElementById('nm-source-status');
    var position = document.getElementById('nm-source-position');
    var count = document.getElementById('nm-source-count');
    var ro = document.getElementById('nm-source-ro');
    if (ro) ro.hidden = !options.readOnly;
    if (options.readOnly && status) status.textContent = _t('source_view.readonly');
    function updatePosition() {
      if (!position) return;
      var cursor = cm.getCursor();
      position.textContent = _t('source_view.position', {
        line: cursor.line + 1,
        col: cursor.ch + 1,
        total: cm.lineCount()
      });
    }
    function updateCount() {
      if (!count) return;
      count.textContent = _t('source_view.word_count', {count: wordCount(cm.getValue())});
    }
    function refresh() {
      if (options.readOnly && status) status.textContent = _t('source_view.readonly');
      updatePosition();
      updateCount();
    }
    cm.on('cursorActivity', updatePosition);
    cm.on('change', updateCount);
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
      window.NmI18n.onChange(refresh);
    }
    refresh();
    return {refresh: refresh};
  }

  window.NmSourceStatus = {install: installStatus};

  /* reST 标题装饰行判定：模式、gq、标题折叠共用同一实现。 */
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

  /* ---------- nm-rst / nm-md syntax modes (moved from nm-editor.js) ---------- */

  function registerModes() {
    if (typeof CodeMirror === 'undefined' || !CodeMirror.defineMode) return;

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
    /* 编辑器常在源码面板隐藏（渲染页签默认激活）时创建：CodeMirror
       构造期的行号 gutter 宽度测量会塌成 1px，且 lineNumChars 缓存
       会阻止后续重测，行号因此不可见。这里先同步 refresh 一次——
       refresh 内部 clearCaches 会清掉该缓存，在面板刚变为可见时
       重新测量行号宽度；双 rAF 之后再补布局稳定后的刷新。 */
    cm.refresh();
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
      (document.body.classList && (document.body.classList.contains('nm-split') ||
        document.body.classList.contains('nm-split-diag')))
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

  /* 挂载失败的可见兜底：以前任何异常/依赖缺失都只是源码面板一片空白，用户无从反馈。 */
  function mountError(msg) {
    var errText = _t('source_view.init_failed', {msg: msg});
    var mountEl = document.getElementById('nm-editor-mount');
    if (mountEl && !mountEl.querySelector('.nm-mount-error')) {
      var d = document.createElement('div');
      d.className = 'nm-mount-error';
      d.textContent = errText;
      mountEl.appendChild(d);
    }
    if (window.__nmReportError) window.__nmReportError(new Error(errText), 'editor-mount');
    return null;
  }
  function capabilities() {
    var p = profile();
    var editable = !!p.editable_runtime;
    return {
      editable: editable,
      readOnly: !editable,
      hasSource: !!p.has_source,
      page: p.flavor || 'project',
    };
  }

  function mount(opts) {
    try {
      return mountImpl(opts);
    } catch (e) {
      return mountError(String(e && e.message || e) + (e && e.stack ? '（' + String(e.stack).split('\n')[1] + '）' : ''));
    }
  }
  function mountImpl(opts) {
    opts = opts || {};
    if (opts.readOnly === undefined) opts.readOnly = capabilities().readOnly;
    var mountEl = document.getElementById('nm-editor-mount');
    var jsonEl = document.getElementById('nm-source-json');
    if (mountEl && !jsonEl) return mountError(_t('source_view.missing_json'));
    if (mountEl && typeof CodeMirror === 'undefined') {
      return mountError(_t('source_view.missing_cm'));
    }
    if (!mountEl || !jsonEl) return null;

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
    var modeName = ext === '.md' ? 'nm-md' : (ext === '.rst' ? 'nm-rst' : CODE_MODES[ext] || null);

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
    if (window.__nmRegisterDiagEx) window.__nmRegisterDiagEx(cm);   // 只读/临时页的 Vim `:` 也要能 :cn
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
        if (status) status.textContent = _t('source_view.vim_status');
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
      hint.setAttribute('data-i18n', 'source_view.readonly_hint');
      hint.textContent = _t('source_view.readonly_hint');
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

  function openHelpProject(topic) {
    topic = String(topic || '').trim();
    /* 解析与跳转由平台层的 window.nmHelp 统一实现（含 fallback）。 */
    if (window.nmHelp && typeof window.nmHelp.open === 'function') {
      window.nmHelp.open(topic);
      return;
    }
    var params = [];
    if (topic) params.push('q=' + encodeURIComponent(topic));
    params.push('from=' + encodeURIComponent(window.location.href));
    /* 命名窗口：与 nmHelp.open 一致，重复打开复用同一个帮助窗口。 */
    window.open('/help/index.html?' + params.join('&'), 'nm-help');
  }

  function registerSharedExCommands() {
    if (typeof CodeMirror === 'undefined' || !CodeMirror.Vim ||
        typeof CodeMirror.Vim.defineEx !== 'function') return;
    /* help 不在只读源码表里（它是跨视图共享），但只读编辑器的 ex 对话框仍要认识它 */
    CodeMirror.Vim.defineEx('help', 'h', function (cm, params) {
      openHelpProject(((params && params.args) || []).join(' '));
    });
    // CodeMirror.Vim 的前缀必须是名字的前缀：Vim 对话框里敲 :side… 即可，:sb 只在页面命令栏
    CodeMirror.Vim.defineEx('sidebar', 'side', function (cm, params) { runSidebar(params.argString); });
    CodeMirror.Vim.defineEx('vimhelp', 'vimhelp', function (cm, params) {
      openHelpProject(((params && params.args) || []).join(' '));
    });

    SHARED_EX_HANDLERS.forEach(function (h) {
      var full = h.names[0];
      h.names.forEach(function (name) {
        /* defineEx 的第二参必须是 name 的前缀（quit→q、external→ext）；
           别名（help/vimhelp）各自注册全名。 */
        var alias = h.names[1];
        var prefix = (name === full && alias && full.indexOf(alias) === 0) ? alias : name;
        CodeMirror.Vim.defineEx(name, prefix, function (cm, params) {
          runEx(full + ' ' + ((params && params.args) || []).join(' '));
        });
      });
    });
  }

  /* ---------- 页面级 ex 命令表（CM 对话框与渲染页命令行共用） ----------
     CodeMirror.Vim 的 ex 注册表是全局的；nm-editor.js 在可编辑页随后注册
     覆盖版本（保存/未保存守卫等），只读页保留这里的页面级实现。
     页面级命令只依赖共享 chrome（页签/底部按钮/帮助路由），不碰缓冲区，
     因此命令行（nm-render-vim.js）在没有 CodeMirror 的首页也能直接分发。 */
  function clickSharedButton(id, unavailable) {
    var btn = document.getElementById(id);
    if (!btn || btn.disabled || btn.style.display === 'none' || btn.hidden) {
      var msg = unavailable || _t('source_view.no_button', {id: id});
      sharedStatus(msg, true);
      return {message: msg, error: true};
    }
    btn.click();
    return null;
  }

  function switchToRender() {
    var tab = document.querySelector('.nm-tab[data-tab="render"]');
    if (tab && typeof tab.click === 'function') tab.click();
  }


  /* ---------- 冒号命令的视图名称空间（docs/command-namespaces.md） ----------
     命令按视图登记：render / source / warnings，'*' 为跨视图共享。分屏布局是组合：
     源码表 ∪ 诊断表，源码优先。同一视图里后登记的命令覆盖先登记的同名命令（与
     CodeMirror defineEx 的“同名后注册覆盖”同一约定）：只读页先登记源码表的子集，
     可编辑页随后登记编辑器全量命令并委托 CodeMirror ex。 */
  var NmEx = {
    define: function (view, names, run, opts) {
      // 老的 Python/静态测试只加载本文件；没有命令核心时不能让顶层登记直接抛错。
      if (!window.NmCommands) return null;
      return window.NmCommands.define(view, names, run, opts);
    },
    run: function (view, text) {
      if (!window.NmCommands) return {message: _t('source_view.no_cmd_core'), error: true};
      var result = window.NmCommands.execute(text, view);
      if (result && result.message) sharedStatus(result.message, !!result.error);
      return result;
    },
    resolve: function (view, name) {
      return window.NmCommands ? window.NmCommands.resolve(name, view) : null;
    },
    names: function (view, prefix) {
      return window.NmCommands ? window.NmCommands.names(prefix, view) : [];
    },
    currentView: function () {
      return window.NmCommands ? window.NmCommands.currentView() : 'render';
    },
    currentContext: function () {
      return window.NmCommands ? window.NmCommands.currentContext() : null;
    },
    namespace: function (view) {
      return window.NmCommands ? window.NmCommands.namespace(view) : [view, '*'];
    },
    label: function (view) {
      return window.NmCommands ? window.NmCommands.label(view) : view;
    },
  };
  window.NmEx = NmEx;

  var SHARED_EX_HANDLERS = [   // 只读页源码表的命令（也注册进 CodeMirror ex）
    {names: ['split'], run: function () {
      return clickSharedButton('nm-split-btn', _t('source_view.no_split'));
    }},
    {names: ['sync'], run: function () {
      if (!document.body.classList.contains('nm-split')) {
        var msg = _t('source_view.sync_needs_split');
        sharedStatus(msg, true);
        return {message: msg, error: true};
      }
      return clickSharedButton('nm-sync-btn');
    }},
    {names: ['quit', 'q'], run: function () {
      switchToRender();
      return null;
    }},
    {names: ['external', 'ext'], run: function () {
      return clickSharedButton('nm-open-external', _t('source_view.no_external'));
    }}
  ];
  /* :sidebar / :sb：切换左侧文件树侧边栏（可带 on|off|toggle），所有视图可用 */
  function runSidebar(args) {
    if (!window.nmToggleSidebar) return {message: _t('source_view.no_sidebar'), error: true};
    var a = String(args || '').trim().toLowerCase();
    window.nmToggleSidebar(a === 'on' ? false : a === 'off' ? true : undefined);
    return null;
  }
  NmEx.define('*', ['sidebar', 'sb'], runSidebar, {usage: _t('source_view.sidebar_usage'), args: true});
  SHARED_EX_HANDLERS.forEach(function (h) { NmEx.define('source', h.names, h.run); });
  /* 编辑器全量命令登记后覆盖这些名字；Vim 键位未开时编辑器委托回退到这里（导航类命令
     不该依赖 Vim）：按名字找只读实现。 */
  NmEx.fallbackEx = function (name, args) {
    if (name === 'q' || name === 'quit') {
      /* 从诊断分屏退出源码回到诊断页（用户从那里来），其余情况回渲染 */
      if (document.body.classList.contains('nm-split-diag')) {
        var wt = document.querySelector('.nm-tab[data-tab="warnings"]');
        if (wt) { wt.click(); return null; }
      }
    }
    for (var i = 0; i < SHARED_EX_HANDLERS.length; i++) {
      if (SHARED_EX_HANDLERS[i].names.indexOf(name) >= 0) return SHARED_EX_HANDLERS[i].run(args || '') || null;
    }
    if (name === 'help' || name === 'vimhelp' || name === 'h') { openHelpProject(String(args || '').trim()); return null; }
    if (name === 'sidebar' || name === 'sb') return runSidebar(args);
    return null;
  };
  function runEx(text) { return NmEx.run(NmEx.currentView(), text); }
  /* 反向通道（docs/command-namespaces.md）：Vim 键位下用户敲的 `:` 进的是 CodeMirror 自己的
     ex 对话框，它只认 CodeMirror.Vim 注册表。诊断命令必须在这里也能用——登记进 CM ex，执行时
     委托给名称空间（按当前视图解析：分屏 = 源码 ∪ 诊断；quickfix 模式下任何视图都并入诊断表）。
     所有页面的 CodeMirror（可编辑编辑器、只读源码、临时视图）都走这里。 */
  window.__nmRegisterDiagEx = function (cm) {
    if (!cm || !window.CodeMirror || !CodeMirror.Vim || !CodeMirror.Vim.defineEx) return;
    if (cm.__nmDiagExRegistered) return;
    cm.__nmDiagExRegistered = true;
    var editorOwn = window.__nmVimExCommands || [];
    /* Vim 选项风格：:set quickfix_level=ewi / :set qfl?（CodeMirror.Vim.defineOption）。
       选项回调签名是 (value, cm)：value 为 undefined 时是查询（:set qfl?） */
    if (!CodeMirror.Vim.__nmQflOption) {
      CodeMirror.Vim.__nmQflOption = true;
      CodeMirror.Vim.defineOption('quickfix_level', 'ew', 'string', ['qfl'], function (value, c) {
        if (!window.NmEx || !c) return;
        var d = window.nmDiag;
        if (!d || !d.setLevels) return;
        if (value === undefined) return d.levelSpec ? d.levelSpec() : 'ew';
        d.setLevels('quickfix_level=' + value);
      });
    }
    ['next', 'cn', 'prev', 'cp', 'first', 'cfirst', 'last', 'clast', 'goto', 'cc',
     'filter', 'abandon', 'qa', 'diag', 'split', 'sync', 'help', 'vimhelp'].forEach(function (n) {
      if (editorOwn.indexOf(n) >= 0) return;   // 编辑器自带的优先
      CodeMirror.Vim.defineEx(n, false, function (c, params) {
        if (c !== cm) return;   // 嵌套编辑器（mermaid 等）不走页面命令
        var text = n + (params && params.args && params.args.length ? ' ' + params.args.join(' ') : '');
        if (window.NmEx) NmEx.run(NmEx.currentView(), text);
      });
    });
  };

  registerSharedExCommands();

  /* ---------- ex command dialog completion (shared mechanism) ----------
     机制在共享核心：只读页补全页面级命令 + 帮助主题；可编辑超集在
     DOMContentLoaded 后发布完整词表（window.__nmVimExCommands / __nmVimCompletionData），
     覆盖为全量命令/选项/配色，与 ex 命令的同名后注册覆盖是同一模式。 */
  var SHARED_EX_COMMANDS = [
    'colorscheme', 'colo', 'delmarks', 'delm', 'external', 'ext', 'global', 'g',
    'help', 'imap', 'im', 'map', 'nmap', 'nm', 'nohlsearch', 'noh', 'q', 'quit',
    'redo', 'red', 'registers', 'reg', 'set', 'se', 'setglobal', 'setg',
    'setlocal', 'setl', 'sort', 'sor', 'split', 'substitute', 's', 'sync',
    'unmap', 'vglobal', 'v', 'vimhelp', 'vmap', 'vm', 'w', 'write', 'yank', 'y'
  ];
  var vimCompletionPopup = null;
  var vimCompletionState = null;

  function closeVimCompletion() {
    if (vimCompletionPopup && vimCompletionPopup.parentNode) {
      vimCompletionPopup.parentNode.removeChild(vimCompletionPopup);
    }
    vimCompletionPopup = null;
    vimCompletionState = null;
  }

  function commonCompletionPrefix(values) {
    if (!values.length) return '';
    var prefix = values[0];
    for (var i = 1; i < values.length; i++) {
      while (prefix && values[i].indexOf(prefix) !== 0) {
        prefix = prefix.slice(0, -1);
      }
    }
    return prefix;
  }

  function selectVimCompletion(index) {
    if (!vimCompletionPopup || !vimCompletionState) return;
    var items = vimCompletionPopup.querySelectorAll('.nm-vim-completion-item');
    if (!items.length) return;
    var n = items.length;
    vimCompletionState.index = (index + n) % n;
    for (var i = 0; i < items.length; i++) {
      items[i].classList.toggle('selected', i === vimCompletionState.index);
    }
    var active = items[vimCompletionState.index];
    if (active && active.scrollIntoView) active.scrollIntoView({block: 'nearest'});
  }

  function applyVimCompletionChoice() {
    if (!vimCompletionState) return;
    var state = vimCompletionState;
    var value = state.matches[state.index];
    if (value == null) return;
    applyVimCompletion(state.input, state.base + value + (state.appendSpace ? ' ' : ''));
    closeVimCompletion();
  }

  function showVimCompletion(input, matches, base, appendSpace) {
    closeVimCompletion();
    if (!matches.length) return;
    vimCompletionState = {
      input: input,
      value: input.value,
      matches: matches.slice(),
      base: base,
      appendSpace: appendSpace,
      index: 0
    };
    vimCompletionPopup = document.createElement('div');
    vimCompletionPopup.className = 'nm-vim-completion';
    matches.forEach(function (value) {
      var item = document.createElement('button');
      item.type = 'button';
      item.className = 'nm-vim-completion-item';
      item.textContent = value;
      item.addEventListener('mousedown', function (event) {
        event.preventDefault();
      });
      item.addEventListener('click', function () {
        applyVimCompletion(input, base + value + (appendSpace ? ' ' : ''));
        closeVimCompletion();
      });
      vimCompletionPopup.appendChild(item);
    });
    document.body.appendChild(vimCompletionPopup);
    selectVimCompletion(0);
    var rect = input.getBoundingClientRect();
    var gap = 8;
    var needed = Math.min(vimCompletionPopup.scrollHeight || 240, 240);
    var below = window.innerHeight - rect.bottom - gap;
    var above = rect.top - gap;
    var placeAbove = below < needed && above > below;
    var available = placeAbove ? above : below;
    var maxHeight = Math.max(40, Math.min(240, available));
    vimCompletionPopup.style.maxHeight = maxHeight + 'px';
    vimCompletionPopup.style.left = Math.max(8, rect.left) + 'px';
    vimCompletionPopup.style.top = placeAbove
      ? Math.max(8, rect.top - Math.min(needed, maxHeight) - 3) + 'px'
      : (rect.bottom + 3) + 'px';
  }

  function applyVimCompletion(input, value) {
    input.value = value;
    input.dispatchEvent(new Event('input', {bubbles: true}));
    input.focus();
    input.setSelectionRange(value.length, value.length);
  }

  function finishVimCompletion(input, matches, base, appendSpace) {
    matches.sort();
    var prefix = String(input.value || '').slice(base.length);
    var common = commonCompletionPrefix(matches);
    if (common.length > prefix.length) {
      applyVimCompletion(input, base + common);
    }
    if (matches.length === 1) {
      applyVimCompletion(input, base + matches[0] + (appendSpace ? ' ' : ''));
      closeVimCompletion();
      return;
    }
    showVimCompletion(input, matches, base, appendSpace);
  }

  var helpTopicsPromise = null;
  function getHelpTopics() {
    if (!window.nmHelp || typeof window.nmHelp.topics !== 'function') {
      return Promise.resolve([]);
    }
    if (!helpTopicsPromise) {
      helpTopicsPromise = window.nmHelp.topics().catch(function () { return []; });
    }
    return helpTopicsPromise;
  }

  function completeVimExInput(input) {
    var value = input.value || '';
    var data = window.__nmVimCompletionData || {};
    /* 页面级命令行按当前视图的名称空间补全（docs/command-namespaces.md）；
       CodeMirror 自己的 ex 对话框仍用编辑器全量词表。 */
    var inNmCmdline = !!(input && input.closest && (input.closest('.nm-cmd-line') ||
                                                    input.closest('#nm-console-cmd')));
    var commands = (inNmCmdline && window.NmEx) ? window.NmEx.names(window.NmEx.currentView())
                                                 : (window.__nmVimExCommands || SHARED_EX_COMMANDS);
    var appendSpace = true;
    if (!value) {
      if (inNmCmdline) {
        if (commands.length) finishVimCompletion(input, commands, '', true);
        return;
      }
      closeVimCompletion();
      return;
    }
    var setMatch = value.match(/^(\s*set(?:local|global)?\s+)(\S*)$/);
    var colorMatch = value.match(/^(\s*(?:colo(?:rscheme)?)\s+)(\S*)$/);
    var helpMatch = value.match(/^(\s*(?:vimhelp|help)\s+)(.*)$/);
    if (setMatch && data.options) {
      var optPrefix = setMatch[2];
      var optMatches = data.options.filter(function (name) {
        return name.indexOf(optPrefix) === 0;
      });
      if (!optMatches.length) { closeVimCompletion(); return; }
      finishVimCompletion(input, optMatches, setMatch[1], true);
    } else if (colorMatch && data.colorschemes) {
      var schemePrefix = colorMatch[2];
      var schemeMatches = data.colorschemes.filter(function (name) {
        return name.indexOf(schemePrefix) === 0;
      });
      if (!schemeMatches.length) { closeVimCompletion(); return; }
      finishVimCompletion(input, schemeMatches, colorMatch[1], true);
    } else if (helpMatch) {
      /* :help 主题补全：帮助主题异步取自搜索索引（缓存）。 */
      var topicPrefix = helpMatch[2].toLowerCase();
      var snapshot = value;
      getHelpTopics().then(function (topics) {
        if (input.value !== snapshot) return;  /* 输入已变化，丢弃过期结果 */
        if (!topics.length) { closeVimCompletion(); return; }
        var matches = topics.filter(function (t) {
          return String(t).toLowerCase().indexOf(topicPrefix) === 0;
        });
        if (!matches.length) { closeVimCompletion(); return; }
        finishVimCompletion(input, matches, helpMatch[1], false);
      });
    } else {
      if (!value || /\s/.test(value) || value.charAt(0) === "'") {
        closeVimCompletion();
        return;
      }
      var matches = commands.filter(function (name) {
        return name.indexOf(value) === 0;
      });
      if (!matches.length) { closeVimCompletion(); return; }
      finishVimCompletion(input, matches, '', true);
    }
  }

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Tab' || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    var input = event.target;
    if (!input || input.tagName !== 'INPUT' || !input.closest) return;
    var inDialog = input.closest('.CodeMirror-dialog');
    var inCmdline = !!(input.closest('.nm-cmd-line') || input.closest('#nm-console-cmd'));
    if (!inDialog && !inCmdline) return;
    if (inDialog) {
      var dialogText = input.parentNode ? String(input.parentNode.textContent || '').trim() : '';
      if (dialogText.charAt(0) !== ':') return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    completeVimExInput(input);
  }, true);
  document.addEventListener('mousedown', function (event) {
    if (vimCompletionPopup && !vimCompletionPopup.contains(event.target)) closeVimCompletion();
  }, true);
  document.addEventListener('focusin', function (event) {
    if (!vimCompletionPopup) return;
    var target = event.target;
    if (vimCompletionPopup.contains(target)) return;
    if (target && target.closest && target.closest('.CodeMirror-dialog')) return;
    closeVimCompletion();
  }, true);
  document.addEventListener('keydown', function (event) {
    if (!vimCompletionPopup || !vimCompletionState) return;
    if (event.target !== vimCompletionState.input) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    var key = event.key;
    if (key !== 'ArrowDown' && key !== 'ArrowUp' && key !== 'Enter' && key !== 'Escape') return;
    if (key === 'Escape') {
      /* 先关闭补全；Esc 继续传给命令行/对话框，维持原来“一次 Esc 关闭对话框”的行为。 */
      closeVimCompletion();
      return;
    }
    if (event.target.value !== vimCompletionState.value) {
      closeVimCompletion();
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    if (key === 'Enter') { applyVimCompletionChoice(); return; }
    selectVimCompletion(vimCompletionState.index + (key === 'ArrowDown' ? 1 : -1));
  }, true);

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') closeVimCompletion();
  }, true);

  /* Auto mount: 只有一个创建/挂载入口。只读页挂 readOnly 实例；运行时可编辑页
     先挂同一个实例，nm-editor.js 随后只安装可写能力包，不再自己创建编辑器。 */
  var start = function () {
    mount({readOnly: !profile().editable_runtime});
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }

  window.NmSourceView = {
    mount: mount,
    capabilities: capabilities,
    profile: profile,
    scheduleRefresh: scheduleRefresh,
    rstAdornment: nmRstAdornment,
    readVimPref: readVimPref,
    writeVimPref: writeVimPref,
    openHelp: openHelpProject,
    runEx: runEx,
  };
})();

/* 系统剪贴板寄存器：原来放在 nm-editor.js 里，只有可编辑页加载它；临时页/帮助页的只读
   CodeMirror 走 nm-source-view.js，"+y 在那里根本没注册寄存器。放这里所有带 CodeMirror 的页面都有。 */
(function () {
  'use strict';
  /* 系统剪贴板寄存器 "+ / "*：CodeMirror 的 vim 模式里它们不存在，"+y 只是往一个没人看的
     寄存器里放。这里定义成外部寄存器：yank/delete 时写系统剪贴板；paste 用本地镜像——
     本页面 copy/cut 过的、以及窗口获得焦点时（浏览器允许读的话）从剪贴板同步进来的文字。 */
  /* 无源码页（工程首页等）不加载 codemirror.js，这里必须按缺失跳过，
     否则顶层就抛 ReferenceError（整页弹“页面脚本错误”）。 */
  if (typeof CodeMirror !== 'undefined' && CodeMirror.Vim &&
      typeof CodeMirror.Vim.defineRegister === 'function' &&
      !CodeMirror.Vim.__nmClipboardRegister) {
    CodeMirror.Vim.__nmClipboardRegister = true;
    function ClipboardRegister() { this.setText('', false); }
    ClipboardRegister.prototype = {
      setText: function (text, linewise, blockwise) {
        this.keyBuffer = [text || ''];
        this.linewise = !!linewise;
        this.blockwise = !!blockwise;
        this.pushInsertModeChanges = function () {};
        this.pushSearchQuery = function () {};
        if (text && navigator.clipboard && navigator.clipboard.writeText) {
          try { navigator.clipboard.writeText(String(text).replace(/\n$/, '')).catch(function () {}); } catch (e) {}
        }
      },
      pushText: function (text, linewise) {
        if (linewise && !this.linewise) this.keyBuffer.push('\n');
        this.keyBuffer.push(text);
        this.setText(this.keyBuffer.join(''), this.linewise);
      },
      clear: function () { this.setText('', false); },
      toString: function () { return this.keyBuffer.join(''); }
    };
    var clip = new ClipboardRegister();
    try { CodeMirror.Vim.defineRegister('+', clip); CodeMirror.Vim.defineRegister('*', clip); } catch (e) {}
    function mirror(ev) {
      try {
        var data = ev && ev.clipboardData && ev.clipboardData.getData('text/plain');
        if (data) clip.setText(data, /\n$/.test(data));
      } catch (e) {}
    }
    document.addEventListener('copy', mirror);
    document.addEventListener('cut', mirror);
    window.addEventListener('focus', function () {
      if (navigator.clipboard && navigator.clipboard.readText) {
        navigator.clipboard.readText().then(function (data) { if (data) clip.setText(data, /\n$/.test(data)); }).catch(function () {});
      }
    });
  }
})();
