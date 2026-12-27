/* Built-in help project chrome: read-only tabs and return-to-note link. */
(function () {
  'use strict';
  var _CATALOG = {
    'help_chrome.back_note': { zh: '← 返回笔记', en: '← Back to Note' },
    'help_chrome.back_console': { zh: '← 返回控制台', en: '← Back to Console' },
    'help_chrome.hint': { zh: '内置帮助 · 只读 · 按 q 关闭', en: 'Built-in Help · Read-only · Press q to close' }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
  }
  function _t(key) {
    if (window.NmI18n && typeof window.NmI18n.t === 'function') return window.NmI18n.t(key);
    var e = _CATALOG[key];
    return (e && (e.zh || e.en)) || key;
  }

  var isHelp = (window.NM_PROFILE && window.NM_PROFILE.flavor === 'help') ||
    location.pathname.indexOf('/help/') === 0 || location.pathname === '/help';
  if (!isHelp) return;

  var from = '';
  try {
    from = new URLSearchParams(location.search).get('from') || '';
    if (!from) from = sessionStorage.getItem('nm-help-from') || '';
    if (from) sessionStorage.setItem('nm-help-from', from);
  } catch (e) {}

  // Help source is read-only, but the source tab is still useful for Vim
  // navigation and keyword inspection.  The read-only CodeMirror instance
  // itself is mounted by nm-source-view.js like on every other page; this
  // script only keeps the help-specific chrome.
  document.querySelectorAll('.nm-tab[data-tab="warnings"]')
    .forEach(function (tab) { tab.style.display = 'none'; });
  var warnings = document.getElementById('nm-panel-warnings');
  if (warnings) warnings.style.display = 'none';

  var bar = document.createElement('div');
  bar.className = 'nm-help-back-bar';
  var link = document.createElement('a');
  link.href = from || '/';
  link.className = 'nm-help-back-link';
  bar.appendChild(link);
  var hint = document.createElement('span');
  hint.className = 'nm-help-back-hint';
  bar.appendChild(hint);
  function syncHelpBarText() {
    link.textContent = _t(from ? 'help_chrome.back_note' : 'help_chrome.back_console');
    hint.textContent = _t('help_chrome.hint');
  }
  syncHelpBarText();
  var initialHelpLang = window.NmI18n
    ? (typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang)
    : (window.NM_LANG || null);
  if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
    window.NmI18n.onChange(function (newLang) {
      syncHelpBarText();
      if (initialHelpLang && newLang && newLang !== initialHelpLang &&
          (location.pathname.indexOf('/help/') === 0 || location.pathname === '/help')) {
        window.location.reload();
      }
    });
  }
  document.body.appendChild(bar);

  var style = document.createElement('style');
  style.textContent =
    '.nm-help-back-bar{position:fixed;right:18px;top:12px;z-index:70;display:flex;' +
    'align-items:center;gap:10px;padding:5px 10px;border:1px solid #d8e3ef;' +
    'border-radius:6px;background:rgba(255,255,255,.94);box-shadow:0 2px 8px rgba(0,0,0,.08);' +
    'font-size:12px;color:#607d8b}.nm-help-back-link{color:#1565c0;text-decoration:none;' +
    'font-weight:600}.nm-help-back-link:hover{text-decoration:underline}' +
    '.nm-help-back-hint{color:#90a4ae}';
  document.head.appendChild(style);

  window.nmHelpClose = closeHelpTab;   /* 渲染视图 :q 关闭帮助页（命令名称空间见 docs/command-namespaces.md） */
  function closeHelpTab() {
    // The help page is normally opened with window.open(), so it is allowed
    // to close itself.  Directly-opened tabs cannot be closed by script; in
    // that case return to the originating note (or the console) instead.
    try { window.close(); } catch (e) {}
    setTimeout(function () {
      if (window.closed) return;
      window.location.href = from || '/';
    }, 80);
  }

  document.addEventListener('keydown', function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
    if (String(event.key).toLowerCase() !== 'q') return;
    var target = event.target;
    var tag = target && String(target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select' ||
        (target && target.isContentEditable) ||
        (target && target.closest && target.closest('.CodeMirror'))) return;
    if (document.querySelector('.nm-cmd-overlay:not([hidden]), .nm-note-overlay:not([hidden])')) return;
    event.preventDefault();
    closeHelpTab();
  });
})();
