/* Built-in help project chrome: read-only tabs and return-to-note link. */
(function () {
  'use strict';
  if (location.pathname.indexOf('/help/') !== 0 && location.pathname !== '/help') return;

  var from = '';
  try {
    from = new URLSearchParams(location.search).get('from') || '';
    if (!from) from = sessionStorage.getItem('nm-help-from') || '';
    if (from) sessionStorage.setItem('nm-help-from', from);
  } catch (e) {}

  // Help is generated from packaged sources and is intentionally read-only.
  document.querySelectorAll('.nm-tab[data-tab="source"], .nm-tab[data-tab="warnings"]')
    .forEach(function (tab) { tab.style.display = 'none'; });
  var source = document.getElementById('nm-panel-source');
  var warnings = document.getElementById('nm-panel-warnings');
  if (source) source.style.display = 'none';
  if (warnings) warnings.style.display = 'none';

  var bar = document.createElement('div');
  bar.className = 'nm-help-back-bar';
  var link = document.createElement('a');
  link.href = from || '/';
  link.textContent = from ? '← 返回笔记' : '← 返回控制台';
  link.className = 'nm-help-back-link';
  bar.appendChild(link);
  var hint = document.createElement('span');
  hint.textContent = '内置帮助 · 只读 · 随版本更新';
  hint.className = 'nm-help-back-hint';
  bar.appendChild(hint);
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
})();
