/* Document-table editor glue: source range + format conversion API.
   The actual table interaction is provided by the bundled Tiptap/ProseMirror
   component in nm-table-rich.js (window.NmTableRich). */
(function () {
  'use strict';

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
    btn.title = '编辑/插入表格：编辑光标所在的 Markdown/reST 表格';
    btn.setAttribute('aria-label', '编辑或插入表格');
    if (window.NmIcons) window.NmIcons.set(btn, 'table', '编辑或插入表格', btn.title);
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
    var rows = [['列 1', '列 2'], ['', '']];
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
      setStatus('表格编辑器仅在可写的源文件页签可用', true);
      return;
    }
    var insertLine = Math.max(0, Math.min(cm.getCursor().line, cm.lineCount() - 1));
    var md = isMarkdown(cfg);
    setStatus('读取表格…');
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
      if (err.status === 'not_found' ||
          message.indexOf('光标不在') >= 0 || message.indexOf('行号超出') >= 0 ||
          message.indexOf('超出文件范围') >= 0 || message.indexOf('源文件为空') >= 0) {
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
      return (item.level === 'error' ? '错误: ' : (item.level === 'warn' ? '警告: ' : '提示: ')) +
        (item.message || '');
    }).join('；');
    el.style.color = list.some(function (i) { return i.level === 'error'; }) ? '#f88' : '';
  }

  function showDialog(cm, documentModel, capabilities, insertOnly, issues) {
    if (!window.NmTableRich || typeof window.NmTableRich.mount !== 'function') {
      setStatus('表格编辑器组件未加载（缺少 nm-table-rich.js）', true);
      return;
    }
    var baseModel = clone(documentModel || {});
    var caps = Object.assign({}, capabilities || {});
    var insertLine = Math.max(0, Math.min(cm.getCursor().line, cm.lineCount() - 1));
    var overlay = document.createElement('div');
    overlay.className = 'nm-note-overlay nm-table-overlay';
    var alignButtons = caps.alignment ? (
      '<span class="nm-table-align-group">' +
        '<button type="button" data-table-align="left" title="当前列左对齐">左</button>' +
        '<button type="button" data-table-align="center" title="当前列居中">中</button>' +
        '<button type="button" data-table-align="right" title="当前列右对齐">右</button>' +
      '</span>'
    ) : '';
    overlay.innerHTML =
      '<div class="nm-note-dialog nm-table-dialog" role="dialog" aria-label="编辑表格">' +
        '<div class="nm-note-head"><h2>编辑表格</h2>' +
          '<button type="button" class="nm-note-close" aria-label="关闭" title="关闭">' + iconHtml('close') + '</button></div>' +
        '<div class="nm-table-toolbar">' +
          '<label><input type="checkbox" id="nm-table-header"> 第一行作为表头</label>' +
          '<button type="button" data-table-act="add-row" title="在下方添加行" aria-label="添加行">' + iconHtml('row-add') + '</button>' +
          '<button type="button" data-table-act="add-col" title="在右侧添加列" aria-label="添加列">' + iconHtml('col-add') + '</button>' +
          '<button type="button" data-table-act="del-row" title="删除当前行" aria-label="删除当前行">' + iconHtml('row-del') + '</button>' +
          '<button type="button" data-table-act="del-col" title="删除当前列" aria-label="删除当前列">' + iconHtml('col-del') + '</button>' +
          '<button type="button" data-table-act="merge" title="合并当前单元格与右侧或下方单元格（可拖选多个单元格）">合并</button>' +
          '<button type="button" data-table-act="split" title="拆分当前合并单元格">拆分</button>' +
          alignButtons +
          '<button type="button" data-table-act="undo" title="撤销">撤销</button>' +
          '<button type="button" data-table-act="redo" title="重做">重做</button>' +
          '<span id="nm-table-status"></span>' +
        '</div>' +
        '<div class="nm-table-rich-wrap"></div>' +
        '<div class="nm-note-actions">' +
          '<button type="button" class="nm-note-cancel" title="取消（Esc）" aria-label="取消">' + iconHtml('close') + '</button>' +
          '<button type="button" class="nm-note-primary" id="nm-table-apply" title="应用到源文件" aria-label="应用到源文件">' + iconHtml('check') + '</button>' +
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
      setStatus('初始化表格编辑器失败: ' + (err && err.message ? err.message : String(err)), true);
      return;
    }
    window.__nmTableController = controller;

    var markdown = baseModel.format === 'markdown';
    headerCb.checked = controller.firstRowIsHeader();
    if (markdown) {
      headerCb.checked = true;
      headerCb.disabled = true;
      headerCb.title = 'Markdown 管道表格必须有表头';
    } else {
      headerCb.title = '控制第一行是否为表头';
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
        if (result && result.ok === false && result.message) {
          showIssues(status, [{level: 'info', message: result.message}]);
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
          showIssues(status, [{level: 'error', message: '源文件中的表格已变化，请关闭后重新打开表格编辑器'}]);
          return;
        }
      }
      showIssues(status, [{level: 'info', message: '生成源码…'}]);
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
        var note = data.format_changed ? '（已规范化为 reST grid table）' : '';
        var extraIssues = Array.isArray(data.issues) ? data.issues : [];
        if (extraIssues.length) {
          note += '；' + extraIssues.map(function (i) { return i.message || ''; }).join('；');
        }
        setStatus('表格已应用到源文件' + note + '；请继续编辑文本，完成后保存退出', false);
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
