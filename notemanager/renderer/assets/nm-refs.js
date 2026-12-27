/* Dynamic keyword references and duplicate-label choices. */
(function () {
  'use strict';

  var _CATALOG = {
    'refs.dialog_title': { zh: '选择引用目标', en: 'Select Reference Target' },
    'refs.close': { zh: '关闭', en: 'Close' },
    'refs.cancel': { zh: '取消', en: 'Cancel' },
    'refs.default_hint': {
      zh: '这个标签在多个文档中存在，请选择要打开的目标。',
      en: 'This label exists in multiple documents. Select a target to open.'
    },
    'refs.keyword_multi': {
      zh: '关键字 “{query}” 匹配多个文档，请选择要打开的目标。',
      en: 'Keyword "{query}" matches multiple documents. Select a target to open.'
    },
    'refs.keyword_none': {
      zh: '没有找到关键字 “{query}” 对应的文档。',
      en: 'No documents found for keyword "{query}".'
    },
    'refs.index_failed': {
      zh: '无法加载搜索索引：{err}',
      en: 'Failed to load search index: {err}'
    },
    'refs.multi_targets': {
      zh: '“{label}”{query}有 {count} 个目标，请选择要打开的。',
      en: '"{label}"{query} matches {count} targets. Select one to open.'
    },
    'refs.copied': { zh: '已复制: {value}', en: 'Copied: {value}' }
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

  /* 临时页没有 _index 目录，引用搜索只会得到 404。 */
  if ((window.NM_PROFILE || {}).flavor === 'temp') return;

  var prefix = window.NM_PREFIX || '';
  var indexPromise = null;

  function openChooser(link, candidates, message) {
    var overlay = document.createElement('div');
    overlay.className = 'nm-note-overlay';
    overlay.dataset.kind = 'ref-choice';
    var titleText = _t('refs.dialog_title');
    overlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + titleText + '">' +
      '<div class="nm-note-head"><h2>' + titleText + '</h2>' +
      '<button type="button" class="nm-note-close" aria-label="' + _t('refs.close') + '">×</button></div>' +
      '<p class="nm-import-hint"></p>' +
      '<div class="nm-ref-choice-list"></div>' +
      '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('refs.cancel') + '</button></div>' +
      '</div>';
    overlay.querySelector('.nm-import-hint').textContent = message || _t('refs.default_hint');
    document.body.appendChild(overlay);
    document.body.classList.add('nm-note-open');
    var list = overlay.querySelector('.nm-ref-choice-list');
    candidates.forEach(function (item) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'nm-ref-choice-btn';
      btn.textContent = item.label || item.path;
      btn.title = item.path;
      btn.addEventListener('click', function () {
        /* 先关再走：目标是本页锚点时浏览器不卸载页面，不关的话选择框会一直留着 */
        close();
        var target = String(item.path || '');
        var hashAt = target.indexOf('#');
        var pathPart = hashAt >= 0 ? target.slice(0, hashAt) : target;
        var hashPart = hashAt >= 0 ? target.slice(hashAt) : '';
        var here = document.createElement('a');
        here.href = location.href;
        var there = document.createElement('a');
        there.href = target;
        if (hashPart && there.pathname === here.pathname && there.search === here.search) {
          if (location.hash === hashPart) {
            /* 同一个锚点再点一次：hashchange 不会触发，手动高亮一次 */
            if (window.__nmHighlightSourceRange) {
              var mm = hashPart.match(/^#L(\d+)(?:-L?(\d+))?$/);
              if (mm) window.__nmHighlightSourceRange(parseInt(mm[1], 10), mm[2] ? parseInt(mm[2], 10) : parseInt(mm[1], 10));
            }
          } else {
            location.hash = hashPart;   /* 平台脚本的 hashchange 处理器负责高亮/滚动 */
          }
          return;
        }
        window.location.href = target;
      });
      list.appendChild(btn);
    });
    function close() {
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      document.body.classList.remove('nm-note-open');
    }
    overlay.querySelector('.nm-note-close').addEventListener('click', close);
    overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
    overlay.addEventListener('mousedown', function (event) {
      if (event.target === overlay) close();
    });
  }

  function loadSearchIndex() {
    if (!indexPromise) {
      indexPromise = fetch(prefix + '_index/search_index.json').then(function (response) {
        if (!response.ok) throw new Error('HTTP ' + response.status);
        return response.json();
      }).then(function (data) {
        return (data && data.documents) || [];
      });
    }
    return indexPromise;
  }

  function keywordCandidates(query) {
    var colon = query.indexOf(':');
    if (colon < 0) return Promise.resolve([]);
    var kind = query.slice(0, colon).toLowerCase();
    var term = query.slice(colon + 1).trim().toLowerCase();
    if (!term || (kind !== 'dtag' && kind !== 'index')) return Promise.resolve([]);
    return loadSearchIndex().then(function (docs) {
      var seen = Object.create(null);
      var out = [];
      docs.forEach(function (doc) {
        if (String(doc.type || '').toLowerCase() !== kind) return;
        var value = String(doc.title || doc.text || '').trim().toLowerCase();
        if (value !== term) return;
        var path = String(doc.path || '');
        if (!path || seen[path]) return;
        seen[path] = true;
        out.push({
          path: prefix + path,
          label: String(doc.title || doc.text || path) + ' — ' + path
        });
      });
      return out;
    });
  }

  document.addEventListener('click', function (event) {
    var link = event.target.closest &&
      event.target.closest('a[data-nm-ref-candidates], a[data-nm-keyword-ref]');
    if (!link) return;

    if (link.hasAttribute('data-nm-keyword-ref')) {
      event.preventDefault();
      var query = link.getAttribute('data-nm-keyword-ref') || '';
      keywordCandidates(query).then(function (candidates) {
        if (candidates.length === 1) {
          window.location.href = candidates[0].path;
        } else if (candidates.length > 1) {
          openChooser(link, candidates, _t('refs.keyword_multi', {query: query}));
        } else {
          openChooser(link, [], _t('refs.keyword_none', {query: query}));
        }
      }).catch(function (err) {
        openChooser(link, [], _t('refs.index_failed', {err: err && err.message ? err.message : err}));
      });
      return;
    }

    var raw = link.getAttribute('data-nm-ref-candidates');
    var candidates;
    try {
      candidates = JSON.parse(raw || '[]');
    } catch (e) {
      return;
    }
    if (!Array.isArray(candidates) || candidates.length < 2) return;
    event.preventDefault();
    /* 关键字在标题里说一次，列表只列目标（dtag/chapter 的候选标题都是同一个词） */
    var query = link.getAttribute('data-nm-ref-query') || '';
    var isEn = window.NmI18n
      ? ((typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang) === 'en')
      : (window.NM_LANG === 'en');
    var qSuffix = query ? (isEn ? ' (' + query + ')' : '（' + query + '）') : '';
    openChooser(link, candidates, _t('refs.multi_targets', {
      label: (link.textContent || '').trim(),
      query: qSuffix,
      count: candidates.length
    }));
  });
})();

/* Copyable source-path badge. */
(function () {
  'use strict';
  function copyText(value) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(value);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement('textarea');
      ta.value = value;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand('copy');
        resolve();
      } catch (e) {
        reject(e);
      }
      document.body.removeChild(ta);
    });
  }

  document.querySelectorAll('[data-nm-copy]').forEach(function (el) {
    function copy() {
      var value = el.getAttribute('data-nm-copy') || '';
      if (!value) return;
      copyText(value).then(function () {
        el.classList.add('copied');
        var copiedMsg = (window.NmI18n && typeof window.NmI18n.t === 'function')
          ? window.NmI18n.t('refs.copied', {value: value})
          : ('已复制: ' + value);
        el.textContent = copiedMsg;
        setTimeout(function () {
          el.textContent = el.getAttribute('data-nm-copy-label') || value;
          el.classList.remove('copied');
        }, 900);
      }).catch(function () {});
    }
    el.addEventListener('click', copy);
    el.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        copy();
      }
    });
  });
})();

/* Keep wide tables readable without stretching small tables across the page.
   分屏保存后渲染面板会被局部替换，必须能对替换后的内容重跑（见模板里的
   nmEnhanceRenderPanel），否则表格样式依赖的 .nm-table-shell 包装会丢失。 */
(function () {
  'use strict';
  function nmEnhanceTables(root) {
    var scope = root || document;
    if (!scope.querySelectorAll) return;
    scope.querySelectorAll('table').forEach(function (table) {
      if (!table.closest('.nm-tab-panel')) return;
      if (table.closest('.nm-table-shell')) return;
      if (table.classList.contains('nm-table-edit-grid')) return;
      var shell = document.createElement('div');
      shell.className = 'nm-table-shell';
      table.parentNode.insertBefore(shell, table);
      shell.appendChild(table);
    });
  }
  window.nmEnhanceTables = nmEnhanceTables;
  nmEnhanceTables(document);
})();
