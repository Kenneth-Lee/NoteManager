/* Optional Vim-like navigation for the rendered document panel. */
(function () {
  'use strict';

  var _CATALOG = {
    'render_vim.q_usage': { zh: '关闭本页面，回到项目首页', en: 'Close this page and return to project home' },
    'render_vim.no_split': { zh: '本页没有可分屏的源文件视图', en: 'No splittable source view on this page' },
    'render_vim.split_usage': { zh: '进入渲染分屏（渲染 + 源码）', en: 'Enter split view (Render + Source)' },
    'render_vim.no_diag': { zh: '本页没有诊断视图', en: 'No diagnostics view on this page' },
    'render_vim.diag_usage': { zh: '打开诊断分屏（源码 + 诊断），可带行号', en: 'Open diagnostics split (Source + Diagnostics), optional line number' },
    'render_vim.no_external': { zh: '本页不支持外部编辑', en: 'External editor is not supported on this page' },
    'render_vim.external_usage': { zh: '用外部编辑器打开本页源文件', en: 'Open current source file in external editor' },
    'render_vim.search_placeholder': { zh: '查找…', en: 'Find…' },
    'render_vim.search_next': { zh: '下一个', en: 'Next' },
    'render_vim.search_close': { zh: '关闭', en: 'Close' }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
  }
  function _t(key) {
    if (window.NmI18n && typeof window.NmI18n.t === 'function') return window.NmI18n.t(key);
    var e = _CATALOG[key];
    return (e && (e.zh || e.en)) || key;
  }

  var VIM_LS = 'nm-editor-vim';
  var panel = document.getElementById('nm-panel-render');
  var warningsPanel = document.getElementById('nm-panel-warnings');
  if (!panel) return;
  var enabled = false;
  try { enabled = window.localStorage.getItem(VIM_LS) === '1'; } catch (e) {}
  var pendingG = 0;
  var searchBox = null;
  var searchInput = null;
  var searchQuery = '';
  var searchDirection = 1;
  var currentMatch = null;

  /* 首页/无源码页：j/k/h/l 导航侧栏树与搜索结果，/ 聚焦侧栏搜索。 */
  var indexNav = !!(window.NM_PROFILE && window.NM_PROFILE.has_source === false);
  var navCursorEl = null;

  /* ---------- 渲染视图命令行（: 打开） ---------- */
  var cmdlineBox = null;
  var cmdlineInput = null;
  var cmdlineMsg = null;
  var cmdlineMsgTimer = null;
  var cmdlineHoverLink = false;

  function hoveringLink() {
    try {
      var nodes = document.querySelectorAll(':hover');
      for (var i = 0; i < nodes.length; i++) {
        if (nodes[i].closest && nodes[i].closest('a[href]')) return true;
      }
    } catch (e) {}
    return false;
  }

  function refreshCmdlineLift() {
    if (!cmdlineBox) return;
    cmdlineBox.classList.toggle('nm-cmd-line-lift', !!cmdlineHoverLink);
  }

  document.addEventListener('mouseover', function (event) {
    var target = event.target;
    cmdlineHoverLink = !!(target && target.closest && target.closest('a[href]'));
    refreshCmdlineLift();
  });

  function closeCmdline() {
    if (!cmdlineBox) return;
    if (cmdlineMsgTimer) { clearTimeout(cmdlineMsgTimer); cmdlineMsgTimer = null; }
    cmdlineMsg.textContent = '';
    cmdlineBox.hidden = true;
    if (document.activeElement === cmdlineInput) currentPanel().focus();
  }

  function showCmdlineMessage(text, isError) {
    cmdlineMsg.textContent = String(text || '');
    if (cmdlineMsgTimer) clearTimeout(cmdlineMsgTimer);
    cmdlineMsgTimer = setTimeout(closeCmdline, 1600);
  }

  function clickButton(id, unavailable) {
    var btn = document.getElementById(id);
    if (!btn || btn.disabled || btn.style.display === 'none' || btn.hidden) {
      return {message: unavailable, error: true};
    }
    btn.click();
    return null;
  }

  function executeCommandLine(text) {
    text = String(text || '').replace(/^[\s:]+/, '').trim();
    if (!text) { closeCmdline(); return; }
    /* 命令按当前视图的名称空间分派（docs/command-namespaces.md）：渲染视图只认渲染表，
       不再落到源码编辑器的 ex 注册表；分屏 = 源码表 ∪ 诊断表。 */
    if (!window.NmEx) { closeCmdline(); return; }
    var result = window.NmEx.run(window.NmEx.currentView(), text);
    if (result && result.message) { showCmdlineMessage(result.message, !!result.error); return; }
    closeCmdline();
  }

  function registerRenderCommands() {
    if (!window.NmEx) return;
    var NmEx = window.NmEx;
    NmEx.define('render', ['q', 'quit'], function () {
      /* 帮助页关闭帮助窗口；临时页没有工程父目录，退出当前窗口；
         普通工程页回到项目首页。 */
      var flavor = (window.NM_PROFILE || {}).flavor;
      if (window.nmHelpClose && flavor === 'help') { window.nmHelpClose(); return null; }
      if (flavor === 'temp') {
        window.close();
        /* 浏览器可能拒绝关闭非脚本打开的标签页；退回临时页面列表，避免跳到不存在的页面。 */
        setTimeout(function () {
          if (!window.closed) window.location.href = '/temp/';
        }, 150);
        return null;
      }
      goParentDirectory();
      return null;
    }, {usage: _t('render_vim.q_usage')});
    NmEx.define('render', ['split'], function () {
      return clickButton('nm-split-btn', _t('render_vim.no_split'));
    }, {usage: _t('render_vim.split_usage')});
    var openDiag = function (args) {
      var line = parseInt(args, 10) || 0;
      if (!window.nmSetDiagSplit) return {message: _t('render_vim.no_diag'), error: true};
      var tab = document.querySelector('.nm-tab[data-tab="warnings"]');
      if (tab) tab.click();
      window.nmSetDiagSplit(true);
      if (line && window.__nmGotoSourceLine) setTimeout(function () { window.__nmGotoSourceLine(line); }, 200);
      return null;
    };
    /* 渲染表与源码表都有 :diag：从源码视图也能直接开诊断分屏 */
    NmEx.define('render', ['diag'], openDiag, {usage: _t('render_vim.diag_usage'), args: true});
    NmEx.define('source', ['diag'], openDiag, {usage: _t('render_vim.diag_usage'), args: true});
    NmEx.define('render', ['external', 'ext'], function () {
      return clickButton('nm-open-external', _t('render_vim.no_external'));
    }, {usage: _t('render_vim.external_usage')});
  }

  function openCmdline() {
    if (searchBox && !searchBox.hidden) closeSearch(false);
    if (!cmdlineBox) {
      cmdlineBox = document.createElement('div');
      cmdlineBox.className = 'nm-cmd-line';
      cmdlineBox.hidden = true;
      cmdlineBox.innerHTML =
        '<span class="nm-cmd-label">:</span>' +
        '<input type="text" class="nm-cmd-input" autocomplete="off" spellcheck="false">' +
        '<span class="nm-cmd-msg"></span>';
      document.body.appendChild(cmdlineBox);
      cmdlineInput = cmdlineBox.querySelector('.nm-cmd-input');
      cmdlineMsg = cmdlineBox.querySelector('.nm-cmd-msg');
      cmdlineInput.addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          executeCommandLine(cmdlineInput.value);
        } else if (event.key === 'Escape') {
          event.preventDefault();
          closeCmdline();
        }
      });
    }
    cmdlineMsg.textContent = '';
    cmdlineBox.hidden = false;
    cmdlineHoverLink = hoveringLink();
    refreshCmdlineLift();
    cmdlineInput.value = '';
    cmdlineInput.focus();
  }

  /* ---------- 首页导航：侧栏树（j/k 移动，h/l 收起/展开，l/Enter 打开） ---------- */
  /* 新版 Chromium 里折叠 <details> 的内容不再是 display:none
     （::details-content），offsetParent 不可靠；改用纯 DOM 语义：
     行可见 = 到侧栏容器之间的所有 <details> 都处于展开态。 */
  function navRowVisible(el, scope) {
    var node = el.parentElement;
    while (node && node !== scope && node !== document.body) {
      if (node.tagName === 'DETAILS' && !node.open) return false;
      node = node.parentElement;
    }
    return true;
  }

  function navRows() {
    var rows = [];
    var results = document.getElementById('nm-sidebar-search-results');
    if (results && results.style.display === 'block') {
      var items = results.querySelectorAll('.nm-result-item');
      for (var r = 0; r < items.length; r++) {
        rows.push({li: items[r], dir: false, anchor: items[r]});
      }
      if (rows.length) return rows;  /* 无结果时回退到树 */
    }
    var toc = document.getElementById('nm-sidebar-toc');
    if (toc && toc.style.display !== 'none') {
      var lis = toc.querySelectorAll('li.nm-dir, li.nm-file');
      for (var i = 0; i < lis.length; i++) {
        if (!navRowVisible(lis[i], toc)) continue;
        if (lis[i].classList.contains('nm-dir')) {
          rows.push({li: lis[i], dir: true, anchor: null});
        } else {
          rows.push({li: lis[i], dir: false, anchor: lis[i].querySelector('a')});
        }
      }
    }
    /* 笔记页的侧边栏是文档目录而不是文件树；侧边栏作用域仍按同一套
       j/k/l/Enter 操作这些可见标题。 */
    if (!rows.length && toc && toc.style.display !== 'none') {
      var links = toc.querySelectorAll('a[href]');
      for (var k = 0; k < links.length; k++) {
        if (!navRowVisible(links[k], toc)) continue;
        rows.push({li: links[k].closest ? (links[k].closest('li') || links[k]) : links[k],
                   dir: false, anchor: links[k]});
      }
    }
    return rows;
  }

  function navCursorIndex(rows) {
    if (!navCursorEl) return -1;
    for (var i = 0; i < rows.length; i++) {
      if (rows[i].li === navCursorEl) return i;
    }
    /* 光标落在被收起子树里时，回到最近的可见祖先行。 */
    for (var j = 0; j < rows.length; j++) {
      if (rows[j].li.contains && rows[j].li.contains(navCursorEl)) return j;
    }
    return -1;
  }

  function navSetCursor(row) {
    var previous = document.querySelector('.nm-tree-cursor');
    if (previous) previous.classList.remove('nm-tree-cursor');
    navCursorEl = row ? row.li : null;
    if (!row) return;
    var visual = row.dir
      ? (row.li.querySelector('details > summary') || row.li)
      : (row.anchor || row.li);
    visual.classList.add('nm-tree-cursor');
    if (visual.scrollIntoView) {
      try { visual.scrollIntoView({block: 'nearest'}); } catch (e) {}
    }
  }

  function navMove(delta) {
    var rows = navRows();
    if (!rows.length) return;
    var index = navCursorIndex(rows);
    if (index < 0) index = delta > 0 ? -1 : 1;
    index += delta;
    navSetCursor(rows[Math.max(0, Math.min(rows.length - 1, index))]);
  }

  function navToggleDir(row, open) {
    var details = row.li.querySelector('details');
    if (!details) return;
    if (open === undefined) details.open = !details.open;
    else details.open = !!open;
    /* 折叠后光标若位于子树里，navCursorIndex 会回到本行。 */
  }

  function openDirHomepage(li) {
    if (!li) return false;
    var dir = String(li.getAttribute('data-nm-dir') || '');
    if (!dir) return false;
    if (typeof window.nmOpenOverviewDir === 'function') {
      return window.nmOpenOverviewDir(dir, {fromSidebar: true});
    }
    var prefix = window.NM_PREFIX || '';
    window.location.href = prefix + 'index.html#nm-dir=' + encodeURIComponent(dir);
    return true;
  }

  function navActivate(row, action) {
    if (!row) return;
    if (row.dir) {
      var details = row.li.querySelector('details');
      var isOpen = !!(details && details.open);
      if (action === 'h') {
        if (isOpen) navToggleDir(row, false);
        else navParent(row);
      } else if (action === 'o') {
        openDirHomepage(row.li);
      } else if (action === 'l' || action === 'enter') {
        navToggleDir(row, true);
      }
      return;
    }
    if (action === 'h') {
      navParent(row);
      return;
    }
    if (row.anchor && typeof row.anchor.click === 'function') row.anchor.click();
  }

  function navParent(row) {
    var li = row.li.parentElement;
    while (li && li !== document.body) {
      if (li.tagName === 'LI' &&
          (li.classList.contains('nm-dir') || li.classList.contains('nm-file'))) {
        var rows = navRows();
        for (var i = 0; i < rows.length; i++) {
          if (rows[i].li === li) { navSetCursor(rows[i]); return; }
        }
      }
      li = li.parentElement;
    }
  }

  function navSelectCurrentDirectory() {
    var m = String(location.hash || '').match(/^#nm-dir=(.*)$/);
    if (!m) return;
    var wanted = '';
    try { wanted = decodeURIComponent(m[1] || '').replace(/\\/g, '/'); }
    catch (e) { return; }
    if (!wanted) return;
    var lis = document.querySelectorAll('#nm-sidebar-toc li.nm-dir');
    var target = null;
    for (var i = 0; i < lis.length; i++) {
      if (String(lis[i].getAttribute('data-nm-dir') || '') === wanted) {
        target = lis[i];
        break;
      }
    }
    if (!target) return;
    var node = target.parentElement;
    while (node && node !== document.body) {
      if (node.tagName === 'DETAILS') node.open = true;
      node = node.parentElement;
    }
    var rows = navRows();
    for (var j = 0; j < rows.length; j++) {
      if (rows[j].li === target) { navSetCursor(rows[j]); return; }
    }
  }

  function focusSidebarSearch() {
    var input = document.getElementById('nm-search');
    if (!input) return;
    if (searchBox && !searchBox.hidden) closeSearch(false);
    input.focus();
    try { input.select(); } catch (e) {}
  }

  function renderVisible() {
    if (!panel) return false;
    if (document.body.classList.contains('nm-split') ||
        document.body.classList.contains('nm-split-diag')) return true;
    return panel.classList.contains('active') ||
      !!(warningsPanel && warningsPanel.classList.contains('active'));
  }

  function currentPanel() {
    return warningsPanel && warningsPanel.classList.contains('active')
      ? warningsPanel : panel;
  }

  function isTypingTarget(target) {
    if (!target) return false;
    if (target.closest && target.closest('.CodeMirror')) return true;
    if (target.isContentEditable) return true;
    return /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || '');
  }

  function uiBlocked() {
    if (document.body.classList.contains('nm-note-open') ||
        document.body.classList.contains('nm-cmd-open')) return true;
    var overlays = document.querySelectorAll('.nm-note-overlay:not([hidden]), .nm-cmd-overlay:not([hidden])');
    return overlays.length > 0;
  }

  function clickTab(name) {
    var tab = document.querySelector('.nm-tab[data-tab="' + name + '"]');
    if (tab) tab.click();
  }

  function goParentDirectory() {
    var path = (document.body.getAttribute('data-nm-page-path') || '').replace(/\\/g, '/');
    if (!path) return;
    var slash = path.lastIndexOf('/');
    var dir = slash >= 0 ? path.slice(0, slash) : '';
    var prefix = window.NM_PREFIX || '';
    window.location.href = prefix + 'index.html' +
      (dir ? '#nm-dir=' + encodeURIComponent(dir) : '');
  }

  function scrollBy(delta) {
    var target = currentPanel();
    target.scrollTop = Math.max(0, Math.min(target.scrollHeight, target.scrollTop + delta));
  }

  function pageHeight() {
    return Math.max(80, currentPanel().clientHeight * 0.85);
  }

  function collectMatches(query) {
    var needle = String(query || '').toLowerCase();
    var matches = [];
    if (!needle) return matches;
    var walker = document.createTreeWalker(currentPanel(), NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        var parent = node.parentNode;
        if (!parent) return NodeFilter.FILTER_REJECT;
        if (parent.closest && parent.closest('script,style,noscript')) {
          return NodeFilter.FILTER_REJECT;
        }
        return node.nodeValue && node.nodeValue.trim()
          ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
      }
    });
    var node;
    while ((node = walker.nextNode())) {
      var value = node.nodeValue || '';
      var lower = value.toLowerCase();
      var pos = 0;
      while (pos < lower.length) {
        var index = lower.indexOf(needle, pos);
        if (index < 0) break;
        matches.push({node: node, index: index, length: needle.length});
        pos = index + Math.max(1, needle.length);
      }
    }
    return matches;
  }

  function highlightMatch(match) {
    if (!match) return false;
    var range = document.createRange();
    range.setStart(match.node, match.index);
    range.setEnd(match.node, match.index + match.length);
    var selection = window.getSelection();
    if (selection) {
      selection.removeAllRanges();
      selection.addRange(range);
    }
    var rect = range.getBoundingClientRect();
    var target = currentPanel();
    var panelRect = target.getBoundingClientRect();
    if (rect.top < panelRect.top + 8 || rect.bottom > panelRect.bottom - 8) {
      target.scrollTop += rect.top - panelRect.top - target.clientHeight / 2;
      target.scrollTop = Math.max(0, Math.min(target.scrollHeight, target.scrollTop));
    }
    currentMatch = {node: match.node, index: match.index};
    return true;
  }

  function chooseMatch(matches, direction, advance) {
    if (!matches.length) return null;
    if (!advance || !currentMatch) {
      return direction < 0 ? matches[matches.length - 1] : matches[0];
    }
    var current = -1;
    for (var i = 0; i < matches.length; i++) {
      if (matches[i].node === currentMatch.node && matches[i].index === currentMatch.index) {
        current = i;
        break;
      }
    }
    if (current < 0) {
      return direction < 0 ? matches[matches.length - 1] : matches[0];
    }
    var next = (current + direction + matches.length) % matches.length;
    return matches[next];
  }

  function runSearch(query, direction, advance) {
    query = String(query || '');
    if (!query) return false;
    if (query !== searchQuery) {
      searchQuery = query;
      currentMatch = null;
    }
    searchDirection = direction < 0 ? -1 : 1;
    var matches = collectMatches(searchQuery);
    var match = chooseMatch(matches, searchDirection, !!advance);
    if (!match) {
      currentMatch = null;
      return false;
    }
    return highlightMatch(match);
  }

  function clearSelection() {
    var selection = window.getSelection();
    if (selection) selection.removeAllRanges();
  }

  function openSearch(direction) {
    searchDirection = direction < 0 ? -1 : 1;
    if (!searchBox) {
      searchBox = document.createElement('div');
      searchBox.className = 'nm-vim-search';
      searchBox.innerHTML =
        '<input type="text" class="nm-vim-search-input" data-i18n-placeholder="render_vim.search_placeholder" placeholder="' + _t('render_vim.search_placeholder') + '" autocomplete="off">' +
        '<button type="button" class="nm-vim-search-next" data-i18n-title="render_vim.search_next" title="' + _t('render_vim.search_next') + '">↓</button>' +
        '<button type="button" class="nm-vim-search-close" data-i18n-title="render_vim.search_close" title="' + _t('render_vim.search_close') + '">×</button>';
      document.body.appendChild(searchBox);
      searchInput = searchBox.querySelector('.nm-vim-search-input');
      searchInput.addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          runSearch(searchInput.value, searchDirection, true);
          // Vim closes the command line as soon as the search starts.
          closeSearch(true);
        } else if (event.key === 'Escape') {
          event.preventDefault();
          closeSearch();
        }
      });
      searchBox.querySelector('.nm-vim-search-next').addEventListener('click', function () {
        runSearch(searchInput.value, searchDirection, true);
        closeSearch(true);
      });
      searchBox.querySelector('.nm-vim-search-close').addEventListener('click', function () {
        closeSearch(false);
      });
    }
    searchBox.hidden = false;
    searchInput.value = searchQuery;
    searchInput.focus();
    searchInput.select();
  }

  function closeSearch(keepSelection) {
    if (!searchBox) return;
    searchBox.hidden = true;
    if (!keepSelection) clearSelection();
    if (document.activeElement === searchInput) currentPanel().focus();
  }

  function setEnabled(value) {
    enabled = !!value;
    if (!enabled) closeSearch();
  }

  function onInfoKey(event) {
    // Reading navigation is always available on the render page.  The source
    // Vim preference only controls editor-specific Extras such as Ctrl-U/B.
    if (!renderVisible() || isTypingTarget(event.target)) return;
    var key = event.key;
    if (key === 'o' && !event.ctrlKey && !event.altKey && !event.metaKey) {
      if (indexNav && navCursorEl && navCursorEl.classList && navCursorEl.classList.contains('nm-dir')) {
        var cursorDir = String(navCursorEl.getAttribute('data-nm-dir') || '');
        var panelEl = document.getElementById('nm-dir-panel');
        var activeDir = panelEl ? String(panelEl.getAttribute('data-dir-path') || '') : '';
        var rowsO = navRows();
        if (cursorDir && cursorDir !== activeDir && navCursorIndex(rowsO) >= 0) {
          event.preventDefault();
          openDirHomepage(navCursorEl);
          return;
        }
      }
      var entry = document.querySelector('.nm-dir-index-read');
      if (entry) {
        event.preventDefault();
        entry.click();
        return;
      }
    }
    if (event.altKey || event.metaKey) return;

    if (key === '/' && indexNav) {
      event.preventDefault();
      focusSidebarSearch();
      return;
    }
    if (key === '/' || key === '?') {
      event.preventDefault();
      openSearch(key === '?' ? -1 : 1);
      return;
    }
    if (key === 'Escape' && searchBox && !searchBox.hidden) {
      event.preventDefault();
      closeSearch();
      return;
    }
    if (uiBlocked()) return;
    if (searchBox && !searchBox.hidden) return;

    /* 诊断视图（诊断页签激活）的页面级键位面向记录列表：j/k/n/p 切换当前问题，Enter 定位。
       分屏里这些键属于编辑器，不在此处理（列表聚焦时由 nmDiag 自己处理）。 */
    if (window.NmEx && window.NmEx.currentView() === 'warnings' && window.nmDiag &&
        !event.ctrlKey && !event.metaKey && !event.altKey) {
      if (key === 'j' || key === 'n' || key === 'ArrowDown') { event.preventDefault(); window.nmDiag.next(); return; }
      if (key === 'k' || key === 'p' || key === 'ArrowUp') { event.preventDefault(); window.nmDiag.prev(); return; }
      if (key === 'Enter') { event.preventDefault(); var cur = window.nmDiag.current(); if (cur) window.__nmGotoSourceLine(cur.line); return; }
    }

    if (indexNav && !event.ctrlKey && !event.metaKey && !event.altKey) {
      if (key === 'j' || key === 'ArrowDown') {
        event.preventDefault();
        navMove(1);
        return;
      }
      if (key === 'k' || key === 'ArrowUp') {
        event.preventDefault();
        navMove(-1);
        return;
      }
      if (key === 'h') {
        event.preventDefault();
        var rowsH = navRows();
        var idxH = navCursorIndex(rowsH);
        if (idxH < 0) navMove(1);
        else navActivate(rowsH[idxH], 'h');
        return;
      }
      if (key === 'l' || key === 'Enter') {
        event.preventDefault();
        var rows = navRows();
        var idx = navCursorIndex(rows);
        if (idx < 0) navMove(1);
        else navActivate(rows[idx], 'l');
        return;
      }
    }
    if (!event.ctrlKey && !event.metaKey && !event.altKey &&
        (key === 'PageDown' || key === 'PageUp')) {
      event.preventDefault();
      scrollBy(key === 'PageDown' ? pageHeight() : -pageHeight());
      pendingG = 0;
      return;
    }
    if (!event.ctrlKey && !event.metaKey && !event.altKey) {
      // 视图切换不使用裸 1/2/3：进入源码后编辑器会接管按键，裸 1/3 就回不来。
      // 页签切换由全局 Ctrl/⌘+Alt+1/2/3 负责（builder.py 的 document 快捷键）。
      if (key === 'c') {
        event.preventDefault();
        clickTab('source');
        pendingG = 0;
        return;
      }
      if (key === 'd') {
        event.preventDefault();
        var toc = document.getElementById('nm-sidebar-view-toc');
        if (toc) toc.click();
        pendingG = 0;
        return;
      }
      if (key === 'f') {
        event.preventDefault();
        var results = document.getElementById('nm-sidebar-view-results');
        if (results) results.click();
        pendingG = 0;
        return;
      }
      if (key === 's') {
        event.preventDefault();
        var split = document.getElementById('nm-split-btn');
        if (split) split.click();
        pendingG = 0;
        return;
      }
      if (key === 'e') {
        event.preventDefault();
        var external = document.getElementById('nm-open-external');
        if (external) external.click();
        pendingG = 0;
        return;
      }
      if (key === 'u') {
        event.preventDefault();
        goParentDirectory();
        pendingG = 0;
        return;
      }
    }
    if (event.ctrlKey) {
      if (!enabled) return;
      if (key === 'u' || key === 'b') {
        event.preventDefault();
        scrollBy(-pageHeight());
        return;
      }
      if (key === 'd' || key === 'f') {
        event.preventDefault();
        scrollBy(pageHeight());
      }
      return;
    }
    if (key === 'n' || key === 'N') {
      if (!searchQuery) return;
      event.preventDefault();
      runSearch(searchQuery, key === 'n' ? searchDirection : -searchDirection, true);
      return;
    }
    if (key === 'j') {
      event.preventDefault();
      scrollBy(32);
      pendingG = 0;
    } else if (key === 'k') {
      event.preventDefault();
      scrollBy(-32);
      pendingG = 0;
    } else if (key === 'G') {
      event.preventDefault();
      var endPanel = currentPanel();
      endPanel.scrollTop = endPanel.scrollHeight;
      pendingG = 0;
    } else if (key === 'g') {
      event.preventDefault();
      if (pendingG) {
        pendingG = 0;
        currentPanel().scrollTop = 0;
      } else {
        pendingG = Date.now();
        setTimeout(function () {
          if (Date.now() - pendingG > 450) pendingG = 0;
        }, 500);
      }
    }
  }
  /* 冒号命令行是页面级入口，任何非输入焦点（包括侧边栏）都能打开。 */
  function onPageGlobalKey(event) {
    if (event.defaultPrevented) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (isTypingTarget(event.target)) return;
    if (!renderVisible() || uiBlocked()) return;
    if (event.key !== ':' && event.key !== '：') return;
    event.preventDefault();
    openCmdline();
  }
  if (window.NmKeys) window.NmKeys.register('global', onPageGlobalKey);
  else document.addEventListener('keydown', onPageGlobalKey);

  if (window.NmKeys) window.NmKeys.register('info', onInfoKey);
  else document.addEventListener('keydown', onInfoKey);

  /* 侧边栏是独立焦点作用域：同一 j/k/h/l 只移动树，不滚动正文；
     正文有焦点时反过来。 */
  function onSidebarKey(event) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    var key = event.key;
    if (key === 'j' || key === 'k') {
      event.preventDefault();
      navMove(key === 'j' ? 1 : -1);
      return;
    }
    if (key === 'h' || key === 'l' || key === 'o' || key === 'Enter') {
      var rows = navRows();
      if (!rows.length) return;
      var idx = navCursorIndex(rows);
      if (idx < 0) { navSetCursor(rows[0]); idx = 0; }
      event.preventDefault();
      navActivate(rows[idx], key === 'Enter' ? 'enter' : key);
      return;
    }
    if (key === '/') {
      event.preventDefault();
      focusSidebarSearch();
      return;
    }
    if (key === 'd' || key === 'f') {
      var btn = document.getElementById(key === 'd' ? 'nm-sidebar-view-toc' : 'nm-sidebar-view-results');
      if (btn) { event.preventDefault(); btn.click(); }
    }
  }
  if (window.NmKeys) window.NmKeys.register('sidebar', onSidebarKey);

  /* 首页搜索：Enter 提交后自动失焦，让 j/k 立即导航结果列表。 */
  if (indexNav) {
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Enter') return;
      var target = event.target;
      if (!target || target.id !== 'nm-search') return;
      setTimeout(function () {
        if (document.activeElement === target) target.blur();
      }, 0);
    }, true);
  }

  document.addEventListener('nm-vim-pref', function (event) {
    setEnabled(event && event.detail && event.detail.on);
  });
  function bindCmdlineButton() {
    var btn = document.getElementById('nm-source-cmdline');
    if (!btn) return;
    btn.addEventListener('click', function () { openCmdline(); });
  }

  function initCurrentDirectoryCursor() {
    setTimeout(navSelectCurrentDirectory, 0);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () {
    initCurrentDirectoryCursor();
    bindCmdlineButton();
  });
  else { initCurrentDirectoryCursor(); bindCmdlineButton(); }
  window.addEventListener('hashchange', function () { setTimeout(navSelectCurrentDirectory, 0); });
  window.addEventListener('nm-dir-changed', function () {
    if (navCursorEl) setTimeout(navSelectCurrentDirectory, 0);
  });

  window.nmRenderVim = {
    setEnabled: setEnabled,
    enabled: function () { return enabled; },
    runSearch: runSearch,
    search: function (query, direction) { return runSearch(query, direction || 1, false); },
    openCmdline: openCmdline
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', registerRenderCommands);
  else registerRenderCommands();
})();
