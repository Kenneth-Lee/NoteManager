/* Document-table editor glue: source range + format conversion API.
   The actual table interaction is provided by the bundled Tiptap/ProseMirror
   component in nm-table-rich.js (window.NmTableRich). */
(function () {
  'use strict';

  var _CATALOG = {
    'table_ed.btn.title': {
      zh: '编辑/插入表格：编辑光标所在的 Markdown/reST 表格',
      en: 'Edit/Insert Table: edit Markdown/reST table at cursor'
    },
    'table_ed.btn.aria': { zh: '编辑或插入表格', en: 'Edit or Insert Table' },
    'table_ed.col1': { zh: '列 1', en: 'Column 1' },
    'table_ed.col2': { zh: '列 2', en: 'Column 2' },
    'table_ed.writable_only': {
      zh: '表格编辑器仅在可写的源文件页签可用',
      en: 'Table editor is only available in writable Source view'
    },
    'table_ed.reading': { zh: '读取表格…', en: 'Reading table…' },
    'table_ed.level.error': { zh: '错误: ', en: 'Error: ' },
    'table_ed.level.warn': { zh: '警告: ', en: 'Warning: ' },
    'table_ed.level.info': { zh: '提示: ', en: 'Info: ' },
    'table_ed.missing_rich': {
      zh: '表格编辑器组件未加载（缺少 nm-table-rich.js）',
      en: 'Table editor component not loaded (missing nm-table-rich.js)'
    },
    'table_ed.align_left_title': { zh: '当前列左对齐', en: 'Align column left' },
    'table_ed.align_left': { zh: '左', en: 'L' },
    'table_ed.align_center_title': { zh: '当前列居中', en: 'Align column center' },
    'table_ed.align_center': { zh: '中', en: 'C' },
    'table_ed.align_right_title': { zh: '当前列右对齐', en: 'Align column right' },
    'table_ed.align_right': { zh: '右', en: 'R' },
    'table_ed.dialog_title': { zh: '编辑表格', en: 'Edit Table' },
    'table_ed.close': { zh: '关闭', en: 'Close' },
    'table_ed.header_row': { zh: ' 第一行作为表头', en: ' Header row' },
    'table_ed.add_row_title': { zh: '在下方添加行', en: 'Add row below' },
    'table_ed.add_row_aria': { zh: '添加行', en: 'Add row' },
    'table_ed.add_col_title': { zh: '在右侧添加列', en: 'Add column right' },
    'table_ed.add_col_aria': { zh: '添加列', en: 'Add column' },
    'table_ed.del_row': { zh: '删除当前行', en: 'Delete current row' },
    'table_ed.del_col': { zh: '删除当前列', en: 'Delete current column' },
    'table_ed.merge_title': {
      zh: '合并当前单元格与右侧或下方单元格（可拖选多个单元格）',
      en: 'Merge selected cells (or current cell with neighbor)'
    },
    'table_ed.merge': { zh: '合并', en: 'Merge' },
    'table_ed.split_title': { zh: '拆分当前合并单元格', en: 'Split merged cell' },
    'table_ed.split': { zh: '拆分', en: 'Split' },
    'table_ed.undo': { zh: '撤销', en: 'Undo' },
    'table_ed.redo': { zh: '重做', en: 'Redo' },
    'table_ed.cancel_esc': { zh: '取消（Esc）', en: 'Cancel (Esc)' },
    'table_ed.cancel': { zh: '取消', en: 'Cancel' },
    'table_ed.apply': { zh: '应用到源文件', en: 'Apply to Source' },
    'table_ed.init_failed': { zh: '初始化表格编辑器失败: {err}', en: 'Failed to initialize table editor: {err}' },
    'table_ed.md_header_required': { zh: 'Markdown 管道表格必须有表头', en: 'Markdown pipe tables require a header row' },
    'table_ed.rst_header_toggle': { zh: '控制第一行是否为表头', en: 'Toggle whether the first row is a header row' },
    'table_ed.reason.last_row': { zh: '表格至少保留一行', en: 'Table must keep at least one row' },
    'table_ed.reason.header_row': { zh: 'Markdown 表格不能删除表头行', en: 'Cannot delete header row in Markdown table' },
    'table_ed.reason.last_col': { zh: '表格至少保留一列', en: 'Table must keep at least one column' },
    'table_ed.source_changed': {
      zh: '源文件中的表格已变化，请关闭后重新打开表格编辑器',
      en: 'Table in source has changed; close and reopen the table editor'
    },
    'table_ed.serializing': { zh: '生成源码…', en: 'Generating source…' },
    'table_ed.normalized_note': { zh: '（已规范化为 reST grid table）', en: ' (normalized to reST grid table)' },
    'table_ed.applied': {
      zh: '表格已应用到源文件{note}；请继续编辑文本，完成后保存退出',
      en: 'Table applied to source{note}; continue editing and save when done'
    }
  };
  if (window.NmI18n && typeof window.NmI18n.register === 'function') {
    window.NmI18n.register(_CATALOG);
  }
  function _isEn() {
    if (!window.NmI18n) return window.NM_LANG === 'en';
    var l = typeof window.NmI18n.getLang === 'function' ? window.NmI18n.getLang() : window.NmI18n.lang;
    return l === 'en';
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

  function iconHtml(name) {
    return window.NmIcons ? window.NmIcons.html(name) : '';
  }

  function readConfig() {
    var el = document.getElementById('nm-page-meta');
    if (!el) return null;
    try {
      var cfg = JSON.parse(el.textContent || '{}');
      return cfg && cfg.editable ? cfg : null;
    } catch (e) {
      return null;
    }
  }

  function setStatus(text, isError) {
    var el = document.getElementById('nm-source-status');
    if (!el) return;
    el.textContent = text || '';
    el.style.color = isError ? '#f88' : '#98c379';
  }

  function api(path, payload) {
    return fetch(path, {
      method: 'POST',
      headers: {'Content-Type': 'application/json; charset=utf-8'},
      body: JSON.stringify(payload || {})
    }).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok || !data.ok) {
          var error = new Error((data && data.error) || ('HTTP ' + response.status));
          error.status = data && data.status ? data.status : (response.ok ? 'error' : 'http');
          error.data = data;
          throw error;
        }
        return data;
      });
    });
  }

  function ensureButton() {
    if (document.getElementById('nm-source-table')) return;
    var tb = document.querySelector('.nm-source-toolbar');
    var save = document.getElementById('nm-source-save');
    if (!tb || !save) return;
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'nm-source-table';
    btn.className = 'nm-source-secondary nm-icon-btn';
    btn.title = _t('table_ed.btn.title');
    btn.setAttribute('aria-label', _t('table_ed.btn.aria'));
    btn.setAttribute('data-i18n-title', 'table_ed.btn.title');
    btn.setAttribute('data-i18n-aria-label', 'table_ed.btn.aria');
    if (window.NmIcons) window.NmIcons.set(btn, 'table', _t('table_ed.btn.aria'), btn.title);
    var anchor = document.getElementById('nm-source-reference') || save;
    anchor.insertAdjacentElement('afterend', btn);
    btn.addEventListener('click', openEditor);
  }

  function isMarkdown(cfg) {
    var ext = String(cfg && cfg.source_ext || '').toLowerCase();
    return ext === '.md' || ext === '.markdown' || ext === '.mdown';
  }

  function blankDocument(markdown, insertLine) {
    var format = markdown ? 'markdown' : 'rst-grid';
    var columns = [
      {align: 'default', width: null},
      {align: 'default', width: null}
    ];
    var rows = [[_t('table_ed.col1'), _t('table_ed.col2')], ['', '']];
    var cells = [];
    rows.forEach(function (row, r) {
      row.forEach(function (text, c) {
        cells.push({
          row: r, col: c, row_span: 1, col_span: 1,
          kind: 'inline', text: text
        });
      });
    });
    return {
      format: format,
      source: {start_line: insertLine, end_line: insertLine, indent: 0, original: ''},
      n_rows: 2, n_cols: 2, header_rows: 1,
      columns: columns, cells: cells, caption: null, issues: []
    };
  }

  function blankCapabilities(markdown) {
    return markdown ? {
      spans: false, multiline: true, blocks: false, caption: false,
      column_width: false, alignment: true, fallback_required: false,
      normalize_on_write: false
    } : {
      spans: true, multiline: true, blocks: true, caption: false,
      column_width: false, alignment: false, fallback_required: false,
      normalize_on_write: false
    };
  }

  function openEditor() {
    var cfg = readConfig();
    var cm = window.__nmCM;
    if (!cfg || !cm) {
      setStatus(_t('table_ed.writable_only'), true);
      return;
    }
    var insertLine = Math.max(0, Math.min(cm.getCursor().line, cm.lineCount() - 1));
    var md = isMarkdown(cfg);
    setStatus(_t('table_ed.reading'));
    api('/api/table_parse', {
      content: cm.getValue(),
      line: cm.getCursor().line,
      ext: cfg.source_ext || ''
    }).then(function (data) {
      setStatus('');
      showDialog(cm, data.document, data.capabilities || blankCapabilities(md), false, data.issues || []);
    }).catch(function (err) {
      var message = err.message || String(err);
      if (err.status === 'unsupported') {
        setStatus(message, true);
        return;
      }
      var lowerMsg = message.toLowerCase();
      if (err.status === 'not_found' ||
          message.indexOf('光标不在') >= 0 || message.indexOf('行号超出') >= 0 ||
          message.indexOf('超出文件范围') >= 0 || message.indexOf('源文件为空') >= 0 ||
          lowerMsg.indexOf('cursor is not') >= 0 || lowerMsg.indexOf('out of range') >= 0 ||
          lowerMsg.indexOf('source file is empty') >= 0) {
        setStatus('');
        showDialog(cm, blankDocument(md, insertLine), blankCapabilities(md), true, []);
        return;
      }
      setStatus(message, true);
    });
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function showIssues(el, issues) {
    if (!el) return;
    var list = Array.isArray(issues) ? issues : [];
    if (!list.length) {
      el.textContent = '';
      el.style.color = '';
      return;
    }
    el.textContent = list.map(function (item) {
      var prefix = item.level === 'error' ? _t('table_ed.level.error')
        : (item.level === 'warn' ? _t('table_ed.level.warn') : _t('table_ed.level.info'));
      return prefix + (item.message || '');
    }).join(_isEn() ? '; ' : '；');
    el.style.color = list.some(function (i) { return i.level === 'error'; }) ? '#f88' : '';
  }

  function showDialog(cm, documentModel, capabilities, insertOnly, issues) {
    if (!window.NmTableRich || typeof window.NmTableRich.mount !== 'function') {
      setStatus(_t('table_ed.missing_rich'), true);
      return;
    }
    var baseModel = clone(documentModel || {});
    var caps = Object.assign({}, capabilities || {});
    var insertLine = Math.max(0, Math.min(cm.getCursor().line, cm.lineCount() - 1));
    var overlay = document.createElement('div');
    overlay.className = 'nm-note-overlay nm-table-overlay';
    var alignButtons = caps.alignment ? (
      '<span class="nm-table-align-group">' +
        '<button type="button" data-table-align="left" title="' + _t('table_ed.align_left_title') + '">' + _t('table_ed.align_left') + '</button>' +
        '<button type="button" data-table-align="center" title="' + _t('table_ed.align_center_title') + '">' + _t('table_ed.align_center') + '</button>' +
        '<button type="button" data-table-align="right" title="' + _t('table_ed.align_right_title') + '">' + _t('table_ed.align_right') + '</button>' +
      '</span>'
    ) : '';
    var dlgTitle = _t('table_ed.dialog_title');
    var closeText = _t('table_ed.close');
    var applyText = _t('table_ed.apply');
    overlay.innerHTML =
      '<div class="nm-note-dialog nm-table-dialog" role="dialog" aria-label="' + dlgTitle + '">' +
        '<div class="nm-note-head"><h2>' + dlgTitle + '</h2>' +
          '<button type="button" class="nm-note-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
        '<div class="nm-table-toolbar">' +
          '<label><input type="checkbox" id="nm-table-header">' + _t('table_ed.header_row') + '</label>' +
          '<button type="button" data-table-act="add-row" title="' + _t('table_ed.add_row_title') + '" aria-label="' + _t('table_ed.add_row_aria') + '">' + iconHtml('row-add') + '</button>' +
          '<button type="button" data-table-act="add-col" title="' + _t('table_ed.add_col_title') + '" aria-label="' + _t('table_ed.add_col_aria') + '">' + iconHtml('col-add') + '</button>' +
          '<button type="button" data-table-act="del-row" title="' + _t('table_ed.del_row') + '" aria-label="' + _t('table_ed.del_row') + '">' + iconHtml('row-del') + '</button>' +
          '<button type="button" data-table-act="del-col" title="' + _t('table_ed.del_col') + '" aria-label="' + _t('table_ed.del_col') + '">' + iconHtml('col-del') + '</button>' +
          '<button type="button" data-table-act="merge" title="' + _t('table_ed.merge_title') + '">' + _t('table_ed.merge') + '</button>' +
          '<button type="button" data-table-act="split" title="' + _t('table_ed.split_title') + '">' + _t('table_ed.split') + '</button>' +
          alignButtons +
          '<button type="button" data-table-act="undo" title="' + _t('table_ed.undo') + '">' + _t('table_ed.undo') + '</button>' +
          '<button type="button" data-table-act="redo" title="' + _t('table_ed.redo') + '">' + _t('table_ed.redo') + '</button>' +
          '<span id="nm-table-status"></span>' +
        '</div>' +
        '<div class="nm-table-rich-wrap"></div>' +
        '<div class="nm-note-actions">' +
          '<button type="button" class="nm-note-cancel" title="' + _t('table_ed.cancel_esc') + '" aria-label="' + _t('table_ed.cancel') + '">' + iconHtml('close') + '</button>' +
          '<button type="button" class="nm-note-primary" id="nm-table-apply" title="' + applyText + '" aria-label="' + applyText + '">' + iconHtml('check') + '</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(overlay);
    document.body.classList.add('nm-note-open');

    var editorHost = overlay.querySelector('.nm-table-rich-wrap');
    var headerCb = overlay.querySelector('#nm-table-header');
    var status = overlay.querySelector('#nm-table-status');
    var controller = null;
    try {
      controller = window.NmTableRich.mount(editorHost, {model: baseModel, capabilities: caps});
    } catch (err) {
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      document.body.classList.remove('nm-note-open');
      setStatus(_t('table_ed.init_failed', {err: err && err.message ? err.message : String(err)}), true);
      return;
    }
    window.__nmTableController = controller;

    var markdown = baseModel.format === 'markdown';
    headerCb.checked = controller.firstRowIsHeader();
    if (markdown) {
      headerCb.checked = true;
      headerCb.disabled = true;
      headerCb.title = _t('table_ed.md_header_required');
    } else {
      headerCb.title = _t('table_ed.rst_header_toggle');
    }
    showIssues(status, issues);
    if (!caps.spans) {
      var mergeBtn = overlay.querySelector('[data-table-act="merge"]');
      var splitBtn = overlay.querySelector('[data-table-act="split"]');
      if (mergeBtn) mergeBtn.style.display = 'none';
      if (splitBtn) splitBtn.style.display = 'none';
    }

    function close() {
      if (window.__nmTableController === controller) window.__nmTableController = null;
      if (controller) {
        try { controller.destroy(); } catch (e) {}
        controller = null;
      }
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      document.body.classList.remove('nm-note-open');
    }

    headerCb.addEventListener('change', function () {
      if (markdown) { headerCb.checked = true; return; }
      controller.setHeaderRow(!!headerCb.checked);
      headerCb.checked = controller.firstRowIsHeader();
    });

    overlay.querySelectorAll('[data-table-act]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var act = btn.getAttribute('data-table-act');
        var result = null;
        if (act === 'add-row') controller.addRowBelow();
        else if (act === 'add-col') controller.addColumnRight();
        else if (act === 'del-row') result = controller.deleteRow();
        else if (act === 'del-col') result = controller.deleteColumn();
        else if (act === 'merge') result = controller.mergeCells();
        else if (act === 'split') result = controller.splitCell();
        else if (act === 'undo') controller.undo();
        else if (act === 'redo') controller.redo();
        if (result && result.ok === false && (result.reason || result.message)) {
          var rKey = result.reason ? ('table_ed.reason.' + result.reason) : '';
          var rMsg = (rKey && _CATALOG[rKey]) ? _t(rKey) : result.message;
          showIssues(status, [{level: 'info', message: rMsg}]);
        } else if (result && result.ok === true) {
          showIssues(status, []);
        }
        controller.focus();
      });
    });
    overlay.querySelectorAll('[data-table-align]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        if (controller.setAlign(btn.getAttribute('data-table-align'))) {
          showIssues(status, []);
        }
        controller.focus();
      });
    });

    overlay.querySelector('.nm-note-close').addEventListener('click', close);
    overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
    overlay.addEventListener('mousedown', function (event) {
      if (event.target === overlay) close();
    });
    overlay.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') close();
    });

    function applyTable() {
      var model = controller.getDocument();
      var source = model.source || baseModel.source || {};
      var sourceStart = insertOnly ? insertLine : Number(source.start_line || 0);
      var sourceEnd = insertOnly ? insertLine : Number(source.end_line || sourceStart);
      if (!insertOnly && source.original) {
        var current = cm.getRange(
          {line: sourceStart, ch: 0},
          {line: sourceEnd, ch: cm.getLine(sourceEnd).length}
        ).replace(/\r\n/g, '\n');
        if (current !== String(source.original).replace(/\r\n/g, '\n')) {
          showIssues(status, [{level: 'error', message: _t('table_ed.source_changed')}]);
          return;
        }
      }
      showIssues(status, [{level: 'info', message: _t('table_ed.serializing')}]);
      return api('/api/table_serialize', model).then(function (data) {
        var start = {line: sourceStart, ch: 0};
        var end;
        if (insertOnly) {
          end = {line: sourceStart, ch: 0};
        } else {
          var endLine = sourceEnd + 1;
          end = endLine < cm.lineCount()
            ? {line: endLine, ch: 0}
            : {line: sourceEnd, ch: cm.getLine(sourceEnd).length};
        }
        cm.replaceRange(data.text, start, end);
        var lines = data.text.replace(/\n$/, '').split('\n');
        baseModel.source = Object.assign({}, source, {
          start_line: sourceStart,
          end_line: sourceStart + Math.max(0, lines.length - 1),
          original: lines.join('\n')
        });
        insertOnly = false;
        cm.setCursor({line: sourceStart, ch: 0});
        close();
        cm.focus();
        var sep = _isEn() ? '; ' : '；';
        var note = data.format_changed ? _t('table_ed.normalized_note') : '';
        var extraIssues = Array.isArray(data.issues) ? data.issues : [];
        if (extraIssues.length) {
          note += sep + extraIssues.map(function (i) { return i.message || ''; }).join(sep);
        }
        setStatus(_t('table_ed.applied', {note: note}), false);
      }).catch(function (err) {
        var issues = err && err.data && Array.isArray(err.data.issues) ? err.data.issues : [];
        if (issues.length) showIssues(status, issues);
        else showIssues(status, [{level: 'error', message: err.message || String(err)}]);
      });
    }

    overlay.querySelector('#nm-table-apply').addEventListener('click', function () {
      applyTable();
    });

    controller.focus();
  }

  document.addEventListener('DOMContentLoaded', ensureButton);
})();
