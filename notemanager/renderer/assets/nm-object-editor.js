/* One toolbar entry for the object under the cursor: table, formula, image, or new object. */
(function () {
  'use strict';

  var _CATALOG = {
    'obj_ed.missing_btn': { zh: '当前编辑器缺少对应按钮: {id}', en: 'Editor is missing button: {id}' },
    'obj_ed.new_title': { zh: '新建对象', en: 'New Object' },
    'obj_ed.close': { zh: '关闭', en: 'Close' },
    'obj_ed.cancel': { zh: '取消', en: 'Cancel' },
    'obj_ed.cancel_esc': { zh: '取消（Esc）', en: 'Cancel (Esc)' },
    'obj_ed.new_hint': {
      zh: '光标处没有识别到可编辑的表格、公式、Mermaid 图或图片，请选择新建类型。',
      en: 'No editable table, formula, Mermaid diagram, or image detected at cursor. Choose an object type to create.'
    },
    'obj_ed.choice.table': { zh: '新建表格', en: 'New Table' },
    'obj_ed.choice.table_desc': { zh: '两行两列，可增删行列', en: '2×2 table, add/remove rows and columns' },
    'obj_ed.choice.math': { zh: '新建公式', en: 'New Formula' },
    'obj_ed.choice.math_desc': { zh: '行内或行间，KaTeX 实时预览', en: 'Inline or display, live KaTeX preview' },
    'obj_ed.choice.mermaid': { zh: '新建 Mermaid 图', en: 'New Mermaid Diagram' },
    'obj_ed.choice.mermaid_desc': { zh: '流程图、时序图、类图等模板', en: 'Flowchart, sequence, class, and more templates' },
    'obj_ed.choice.image': { zh: '新建图片对象', en: 'New Image Object' },
    'obj_ed.choice.image_desc': { zh: 'PNG / JPG / SVG / draw.io 空白模板', en: 'Blank PNG / JPG / SVG / draw.io template' },
    'obj_ed.writable_only': {
      zh: '对象编辑器仅在可写的源文件页签可用',
      en: 'Object editor is only available in writable Source view'
    },
    'obj_ed.detecting': { zh: '识别光标处的图片、表格或公式…', en: 'Detecting image, table, or formula at cursor…' },
    'obj_ed.table_unsupported': {
      zh: '当前表格暂不支持图形编辑，请继续在源码中编辑',
      en: 'This table is not supported by the visual editor; edit it directly in source'
    },
    'obj_ed.no_image_at_cursor': {
      zh: '当前光标处没有图片引用，不能使用 :object {mode}',
      en: 'No image reference at cursor; cannot use :object {mode}'
    },
    'obj_ed.kind_mismatch': {
      zh: '当前图片不是 {kind}：{image}',
      en: 'Image at cursor is not {kind}: {image}'
    },
    'obj_ed.internal_svg_only': { zh: 'internal 只适用于 SVG 图片', en: 'internal mode only applies to SVG images' },
    'obj_ed.drawio_no_annotate': {
      zh: 'drawio 图不支持图片标注，请使用外部编辑',
      en: 'draw.io diagrams do not support image annotation; use external editor'
    },
    'obj_ed.open_mode_failed': {
      zh: '无法按 {mode} 打开当前图片：{image}',
      en: 'Cannot open image in {mode} mode: {image}'
    },
    'obj_ed.too_many_args': {
      zh: 'object 最多指定类型和编辑方式，例如 :object svg annotate',
      en: 'object accepts at most type and edit mode, e.g. :object svg annotate'
    },
    'obj_ed.extra_args': {
      zh: 'object {mode} 后面不能再跟参数',
      en: 'object {mode} takes no additional arguments'
    },
    'obj_ed.unknown_kind': {
      zh: '不认识的 object 类型或编辑方式: {arg}（类型 tab / math / mermaid / image / png / jpg / svg / drawio；图片编辑方式 annotate / external / internal）',
      en: 'Unknown object type or edit mode: {arg} (types: tab / math / mermaid / image / png / jpg / svg / drawio; modes: annotate / external / internal)'
    },
    'obj_ed.unknown_mode': {
      zh: '不认识的 object 子命令: {arg}（可选 annotate / external / internal）',
      en: 'Unknown object subcommand: {arg} (choose annotate / external / internal)'
    },
    'obj_ed.mode_image_only': {
      zh: '编辑方式只适用于图片对象: {kind}',
      en: 'Edit modes only apply to image objects: {kind}'
    },
    'obj_ed.no_template_entry': {
      zh: '当前编辑器没有可用的图片对象创建入口',
      en: 'Template image creation is unavailable in current editor'
    },
    'obj_ed.btn.title': {
      zh: '编辑/插入对象：自动识别光标处的 Mermaid/表格/公式/图片；图片可选标注，SVG 还可内置示意图编辑',
      en: 'Edit/Insert Object: auto-detect Mermaid, table, formula, or image at cursor'
    },
    'obj_ed.btn.aria': { zh: '编辑或插入对象', en: 'Edit or Insert Object' }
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

  function clickButton(id) {
    var button = document.getElementById(id);
    if (!button) {
      setStatus(_t('obj_ed.missing_btn', {id: id}), true);
      return;
    }
    button.click();
  }

  function tableStatus(cfg, cm) {
    return fetch('/api/table_parse', {
      method: 'POST',
      headers: {'Content-Type': 'application/json; charset=utf-8'},
      body: JSON.stringify({
        content: cm.getValue(),
        line: cm.getCursor().line,
        ext: cfg.source_ext || ''
      })
    }).then(function (response) {
      return response.json();
    }).then(function (data) {
      if (data && data.ok) return {status: 'ok', message: ''};
      return {
        status: (data && data.status) || 'not_found',
        message: (data && data.error) || ''
      };
    }).catch(function () {
      return {status: 'not_found', message: ''};
    });
  }

  function openImageObjectDialog() {
    if (document.getElementById('nm-source-template-image')) {
      clickButton('nm-source-template-image');
      return;
    }
    if (typeof window.nmOpenTemplateDialog === 'function') {
      window.nmOpenTemplateDialog();
      return;
    }
    clickButton('nm-source-template-image');
  }

  var IMAGE_REF_EXT = /\.(?:png|jpe?g|gif|webp|svg|bmp|ico|drawio)$/i;

  function imagePathFromRef(raw) {
    var path = String(raw || '').trim().replace(/^<|>$/g, '');
    if (!path || /^(?:data|blob):/i.test(path)) return '';
    if (!IMAGE_REF_EXT.test(path.replace(/[?#].*$/, ''))) return '';
    return path;
  }

  function imageRefsInLine(line, ch) {
    var refs = [];
    var md = /!\[[^\]]*\]\(\s*(?:<([^>]+)>|([^)\s]+))(?:\s+(?:"[^"]*"|'[^']*'|\([^)]*\)))?\s*\)(?:\{[^}]*\})?/g;
    var html = /<img\b[^>]*?\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))[^>]*>/gi;
    var m;
    while ((m = md.exec(line))) {
      var p = imagePathFromRef(m[1] || m[2]);
      if (p) refs.push({path: p, start: m.index, end: m.index + m[0].length});
    }
    while ((m = html.exec(line))) {
      var p2 = imagePathFromRef(m[1] || m[2] || m[3]);
      if (p2) refs.push({path: p2, start: m.index, end: m.index + m[0].length});
    }
    for (var i = 0; i < refs.length; i++) {
      if (ch >= refs[i].start && ch <= refs[i].end) return refs[i].path;
    }
    return refs.length === 1 ? refs[0].path : '';
  }

  function rstImageRef(cm, lineNo) {
    var directive = /^\s*\.\.\s+(?:image|figure)::\s*(.+?)\s*$/;
    var line = cm.getLine(lineNo) || '';
    var m = line.match(directive);
    if (m) return imagePathFromRef(m[1]);
    if (line.trim() && /^\S/.test(line)) return '';
    for (var i = lineNo - 1; i >= 0 && i >= lineNo - 12; i--) {
      var text = cm.getLine(i) || '';
      var dm = text.match(directive);
      if (dm) return imagePathFromRef(dm[1]);
      if (text.trim() && /^\S/.test(text)) return '';
    }
    return '';
  }

  function findImageAtCursor(cfg, cm) {
    var ext = String(cfg.source_ext || '').toLowerCase();
    var cur = cm.getCursor();
    if (ext === '.rst') return rstImageRef(cm, cur.line);
    return imageRefsInLine(cm.getLine(cur.line) || '', cur.ch);
  }

  function showCreateChooser() {
    var overlay = document.createElement('div');
    overlay.className = 'nm-note-overlay';
    var titleText = _t('obj_ed.new_title');
    var closeText = _t('obj_ed.close');
    overlay.innerHTML =
      '<div class="nm-note-dialog" role="dialog" aria-label="' + titleText + '">' +
        '<div class="nm-note-head"><h2>' + titleText + '</h2>' +
          '<button type="button" class="nm-note-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
        '<p class="nm-import-hint">' + _t('obj_ed.new_hint') + '</p>' +
        '<div class="nm-object-create-choices">' +
          '<button type="button" class="nm-object-create" data-object="table">' +
            '<strong>' + _t('obj_ed.choice.table') + '</strong><span>' + _t('obj_ed.choice.table_desc') + '</span></button>' +
          '<button type="button" class="nm-object-create" data-object="math">' +
            '<strong>' + _t('obj_ed.choice.math') + '</strong><span>' + _t('obj_ed.choice.math_desc') + '</span></button>' +
          '<button type="button" class="nm-object-create" data-object="mermaid">' +
            '<strong>' + _t('obj_ed.choice.mermaid') + '</strong><span>' + _t('obj_ed.choice.mermaid_desc') + '</span></button>' +
          '<button type="button" class="nm-object-create" data-object="image">' +
            '<strong>' + _t('obj_ed.choice.image') + '</strong><span>' + _t('obj_ed.choice.image_desc') + '</span></button>' +
        '</div>' +
        '<div class="nm-note-actions"><button type="button" class="nm-note-cancel" title="' + _t('obj_ed.cancel_esc') + '" aria-label="' + _t('obj_ed.cancel') + '">' + iconHtml('close') + '</button></div>' +
      '</div>';
    document.body.appendChild(overlay);
    document.body.classList.add('nm-note-open');
    function close() {
      if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
      document.body.classList.remove('nm-note-open');
    }
    overlay.querySelector('.nm-note-close').addEventListener('click', close);
    overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
    overlay.addEventListener('mousedown', function (event) {
      if (event.target === overlay) close();
    });
    overlay.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') close();
    });
    overlay.querySelectorAll('[data-object]').forEach(function (button) {
      button.addEventListener('click', function () {
        var kind = button.getAttribute('data-object');
        close();
        if (kind === 'image') {
          openImageObjectDialog();
          return;
        }
        var target = kind === 'table' ? 'nm-source-table'
          : (kind === 'mermaid' ? 'nm-source-mermaid' : 'nm-source-math');
        clickButton(target);
      });
    });
    var first = overlay.querySelector('[data-object]');
    if (first) first.focus();
  }

  function openObjectEditor() {
    var cfg = readConfig();
    var cm = window.__nmCM;
    if (!cfg || !cm) {
      setStatus(_t('obj_ed.writable_only'), true);
      return;
    }
    var mermaid = window.nmMermaidEditor &&
      window.nmMermaidEditor.findBlock(cm, cfg.source_ext || '');
    if (mermaid) {
      setStatus('');
      clickButton('nm-source-mermaid');
      return;
    }
    var image = findImageAtCursor(cfg, cm);
    if (image && typeof window.nmOpenImageEditorByRef === 'function' &&
        window.nmOpenImageEditorByRef(image)) {
      setStatus('');
      return;
    }
    setStatus(_t('obj_ed.detecting'));
    tableStatus(cfg, cm).then(function (table) {
      if (table.status === 'ok') {
        setStatus('');
        clickButton('nm-source-table');
        return;
      }
      if (table.status === 'unsupported') {
        setStatus(table.message || _t('obj_ed.table_unsupported'), true);
        return;
      }
      var formula = window.nmMathEditor &&
        window.nmMathEditor.findFormula(cm, cfg.source_ext || '');
      setStatus('');
      if (formula) {
        clickButton('nm-source-math');
      } else {
        showCreateChooser();
      }
    });
  }

  var OBJECT_KIND_ALIASES = {
    tab: 'table',
    table: 'table',
    math: 'math',
    formula: 'math',
    mermaid: 'mermaid',
    image: 'image',
    png: 'png',
    jpg: 'jpg',
    jpeg: 'jpg',
    svg: 'svg',
    drawio: 'drawio',
  };

  var IMAGE_EDIT_MODE_ALIASES = {
    annotate: 'annotate', annotation: 'annotate', mark: 'annotate', markup: 'annotate',
    external: 'external', ext: 'external',
    internal: 'internal', diagram: 'internal', builtin: 'internal',
  };

  function imageEditMode(value) {
    return IMAGE_EDIT_MODE_ALIASES[String(value || '').toLowerCase()] || '';
  }

  function isImageKind(kind) {
    return kind === 'image' || kind === 'png' || kind === 'jpg' ||
      kind === 'svg' || kind === 'drawio';
  }

  function imageKindMatches(kind, ref) {
    if (kind === 'image') return true;
    var path = String(ref || '').replace(/[?#].*$/, '').toLowerCase();
    if (kind === 'jpg') return /\.(?:jpe?g)$/.test(path);
    if (kind === 'png') return /\.png$/.test(path);
    if (kind === 'svg') return /\.svg$/.test(path);
    if (kind === 'drawio') return /\.drawio$/.test(path);
    return false;
  }

  function runImageEditMode(mode, kind) {
    var cfg = readConfig();
    var cm = window.__nmCM;
    if (!cfg || !cm) {
      var unavailable = _t('obj_ed.writable_only');
      setStatus(unavailable, true);
      return {message: unavailable, error: true};
    }
    var image = findImageAtCursor(cfg, cm);
    if (!image) {
      var missingImage = _t('obj_ed.no_image_at_cursor', {mode: mode});
      setStatus(missingImage, true);
      return {message: missingImage, error: true};
    }
    if (kind && !imageKindMatches(kind, image)) {
      var mismatch = _t('obj_ed.kind_mismatch', {kind: kind, image: image});
      setStatus(mismatch, true);
      return {message: mismatch, error: true};
    }
    var path = String(image).replace(/[?#].*$/, '').toLowerCase();
    if (mode === 'internal' && !/\.svg$/.test(path)) {
      var notSvg = _t('obj_ed.internal_svg_only');
      setStatus(notSvg, true);
      return {message: notSvg, error: true};
    }
    if (mode === 'annotate' && /\.drawio$/.test(path)) {
      var noAnnotate = _t('obj_ed.drawio_no_annotate');
      setStatus(noAnnotate, true);
      return {message: noAnnotate, error: true};
    }
    if (typeof window.nmOpenImageEditorByRef !== 'function' ||
        !window.nmOpenImageEditorByRef(image, mode)) {
      var failed = _t('obj_ed.open_mode_failed', {mode: mode, image: image});
      setStatus(failed, true);
      return {message: failed, error: true};
    }
    setStatus('');
    return null;
  }

  function runObjectCommand(arg) {
    var raw = String(arg == null ? '' : arg).trim().toLowerCase();
    if (!raw) {
      openObjectEditor();
      return null;
    }
    var parts = raw.split(/\s+/);
    if (parts.length > 2) {
      var tooMany = _t('obj_ed.too_many_args');
      setStatus(tooMany, true);
      return {message: tooMany, error: true};
    }
    var requested = parts[0].replace(/^\./, '');
    var mode = imageEditMode(requested);
    var kind = null;
    if (mode) {
      if (parts.length > 1) {
        var extra = _t('obj_ed.extra_args', {mode: requested});
        setStatus(extra, true);
        return {message: extra, error: true};
      }
    } else {
      kind = OBJECT_KIND_ALIASES[requested];
      if (!kind) {
        var err = _t('obj_ed.unknown_kind', {arg: requested});
        setStatus(err, true);
        return {message: err, error: true};
      }
      if (parts.length === 2) {
        mode = imageEditMode(parts[1]);
        if (!mode) {
          var badMode = _t('obj_ed.unknown_mode', {arg: parts[1]});
          setStatus(badMode, true);
          return {message: badMode, error: true};
        }
        if (!isImageKind(kind)) {
          var nonImage = _t('obj_ed.mode_image_only', {kind: requested});
          setStatus(nonImage, true);
          return {message: nonImage, error: true};
        }
      }
    }
    if (mode) return runImageEditMode(mode, kind);
    if (kind === 'image') {
      openImageObjectDialog();
      return null;
    }
    if (kind === 'png' || kind === 'jpg' || kind === 'svg' || kind === 'drawio') {
      if (typeof window.nmCreateTemplateImage !== 'function') {
        var missing = _t('obj_ed.no_template_entry');
        setStatus(missing, true);
        return {message: missing, error: true};
      }
      window.nmCreateTemplateImage(kind);
      return null;
    }
    var target = kind === 'table' ? 'nm-source-table'
      : (kind === 'mermaid' ? 'nm-source-mermaid' : 'nm-source-math');
    clickButton(target);
    return null;
  }
  window.nmObjectCommand = runObjectCommand;

  function ensureButton() {
    var tableBtn = document.getElementById('nm-source-table');
    var mathBtn = document.getElementById('nm-source-math');
    var mermaidBtn = document.getElementById('nm-source-mermaid');
    if (tableBtn) tableBtn.style.display = 'none';
    if (mathBtn) mathBtn.style.display = 'none';
    if (mermaidBtn) mermaidBtn.style.display = 'none';
    if (document.getElementById('nm-source-object')) return;
    var toolbar = document.querySelector('.nm-source-toolbar');
    var anchor = document.getElementById('nm-source-reference') ||
      document.getElementById('nm-source-save');
    if (!toolbar || !anchor) return;
    var button = document.createElement('button');
    button.type = 'button';
    button.id = 'nm-source-object';
    button.className = 'nm-source-secondary nm-icon-btn';
    button.title = _t('obj_ed.btn.title');
    button.setAttribute('aria-label', _t('obj_ed.btn.aria'));
    button.setAttribute('data-i18n-title', 'obj_ed.btn.title');
    button.setAttribute('data-i18n-aria-label', 'obj_ed.btn.aria');
    if (window.NmIcons) window.NmIcons.set(button, 'object', _t('obj_ed.btn.aria'), button.title);
    anchor.insertAdjacentElement('afterend', button);
    button.addEventListener('click', openObjectEditor);
  }

  document.addEventListener('DOMContentLoaded', ensureButton);
})();
