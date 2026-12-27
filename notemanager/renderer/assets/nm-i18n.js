/* NoteManager shared frontend i18n runtime (`zh` / `en`).
 *
 * Reads initial `window.NM_LANG` injected by WebHandler in `<head>`,
 * translates static chrome `[data-i18n*]` elements in place without requiring
 * project rebuilds, and listens for WebSocket `language_changed` broadcasts
 * to live-switch all open tabs.
 */
(function () {
  'use strict';
  if (window.NmI18n) return;

  var catalog = {
    'renderer.tab.render': { zh: '渲染', en: 'Render' },
    'renderer.tab.source': { zh: '源文件', en: 'Source' },
    'renderer.tab.diagnostics': { zh: '诊断', en: 'Diagnostics' },
    'renderer.code.copy': { zh: '复制', en: 'Copy' },
    'renderer.code.copied': { zh: '已复制', en: 'Copied' },
    'renderer.quote.title': { zh: '引用', en: 'Quote' },
    'web.config.language.label': { zh: '界面语言', en: 'UI Language' },
    'web.config.language.auto': { zh: '自动（跟随系统 Locale）', en: 'Auto (follow system locale)' },
    'web.config.language.zh': { zh: '简体中文', en: '简体中文 (Chinese)' },
    'web.config.language.en': { zh: 'English', en: 'English' },
    'web.config.language.hint': {
      zh: '仅控制 CLI、WebUI 界面元素与内置帮助的显示语言，保存后立即对所有打开的页面生效；不影响笔记正文内容的中英文渲染、排版与搜索。',
      en: 'Controls CLI, WebUI chrome, and built-in help language (takes effect immediately across open tabs without rebuilding); note content rendering, typography, and search remain unaffected.'
    }
  };

  function normalizeLang(raw) {
    var s = String(raw || '').trim().toLowerCase().replace(/_/g, '-');
    if (!s) return '';
    var primary = s.split('-')[0];
    if (primary === 'zh') return 'zh';
    if (primary === 'en') return 'en';
    return '';
  }

  function detectInitialLang() {
    var injected = normalizeLang(window.NM_LANG);
    if (injected) return injected;
    var docLang = document.documentElement ? normalizeLang(document.documentElement.getAttribute('lang')) : '';
    if (docLang) return docLang;
    var navLang = (typeof navigator !== 'undefined' && navigator.language) ? normalizeLang(navigator.language) : '';
    return navLang || 'en';
  }

  var currentLang = detectInitialLang();
  var listeners = [];

  function register(entries) {
    if (!entries || typeof entries !== 'object') return;
    Object.keys(entries).forEach(function (k) {
      catalog[k] = entries[k];
    });
  }

  function t(key, params, langOverride) {
    var target = normalizeLang(langOverride) || currentLang;
    var entry = catalog[key];
    var text = entry ? (entry[target] || entry.zh || entry.en || key) : String(key);
    if (params && typeof params === 'object') {
      text = text.replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)\}/g, function (full, name) {
        return Object.prototype.hasOwnProperty.call(params, name) && params[name] != null
          ? String(params[name])
          : full;
      });
    }
    return text;
  }

  function applyNode(el) {
    if (!el || !el.getAttribute) return;
    var textKey = el.getAttribute('data-i18n');
    if (textKey) el.textContent = t(textKey);
    var titleKey = el.getAttribute('data-i18n-title');
    if (titleKey) el.setAttribute('title', t(titleKey));
    var phKey = el.getAttribute('data-i18n-placeholder');
    if (phKey) el.setAttribute('placeholder', t(phKey));
    var ariaKey = el.getAttribute('data-i18n-aria-label');
    if (ariaKey) el.setAttribute('aria-label', t(ariaKey));
  }

  var SELECTOR = '[data-i18n],[data-i18n-title],[data-i18n-placeholder],[data-i18n-aria-label]';

  function applyDom(root) {
    var scope = root || document;
    if (scope === document && document.documentElement) {
      document.documentElement.setAttribute('lang', currentLang === 'zh' ? 'zh-CN' : 'en');
    }
    if (scope !== document && scope.matches && scope.matches(SELECTOR)) {
      applyNode(scope);
    }
    if (scope.querySelectorAll) {
      var nodes = scope.querySelectorAll(SELECTOR);
      for (var i = 0; i < nodes.length; i++) {
        applyNode(nodes[i]);
      }
    }
  }

  function setLanguage(lang) {
    var next = normalizeLang(lang);
    if (!next) return currentLang;
    var changed = next !== currentLang;
    currentLang = next;
    window.NM_LANG = next;
    applyDom(document);
    if (changed) {
      for (var i = 0; i < listeners.length; i++) {
        try { listeners[i](next); } catch (e) {}
      }
    }
    return currentLang;
  }

  function onChange(fn) {
    if (typeof fn === 'function' && listeners.indexOf(fn) < 0) {
      listeners.push(fn);
    }
  }

  var api = {
    get lang() { return currentLang; },
    set lang(v) { setLanguage(v); },
    catalog: catalog,
    register: register,
    t: t,
    applyDom: applyDom,
    setLanguage: setLanguage,
    onChange: onChange
  };
  window.NmI18n = api;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { applyDom(document); });
  } else {
    applyDom(document);
  }

  /* Subscribe to WebSocket `language_changed` once CLIENT_BOOTSTRAP_JS initializes NM_ON_EVENT. */
  var eventHooked = false;
  function tryHookEvents(attemptsLeft) {
    if (eventHooked) return;
    var onEv = window.NM_ON_EVENT || window.NM_ON_SSE;
    if (typeof onEv === 'function') {
      eventHooked = true;
      onEv('language_changed', function (ev) {
        try {
          var data = JSON.parse(ev.data || '{}');
          if (data && data.language) setLanguage(data.language);
        } catch (e) {}
      });
      return;
    }
    if (attemptsLeft > 0) {
      setTimeout(function () { tryHookEvents(attemptsLeft - 1); }, 150);
    }
  }
  tryHookEvents(40);
})();
