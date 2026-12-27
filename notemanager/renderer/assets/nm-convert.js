/* NoteManager: 把当前笔记转成 md/rst（发给别的系统用），图片随 zip 打包。
   入口：源码工具栏的“转成其它格式”按钮、命令栏 `:convert` / `:convert rst`、窗口函数
   window.__nmConvertDialog(to)。后端 /api/convert_note → daemon.convert_note_zip，
   和命令行 `nmr convert` 是同一条实现（docs/单篇笔记格式转换设计.md）。 */
(function () {
  "use strict";

  var _CATALOG = {
    "convert.btn.title": {
      zh: "把当前笔记转成 md 或 rst（图片随 zip 打包），拿到别人的系统里直接用",
      en: "Convert current note to md or rst (packaged as zip with images) for external systems"
    },
    "convert.btn.aria": { zh: "转成其它格式", en: "Convert Format" },
    "convert.dialog.head": { zh: "把当前笔记转成别的格式", en: "Convert Current Note to Another Format" },
    "convert.dialog.note": {
      zh: "转换会删掉标签/索引等 NoteManager 内部设施，把指向其它笔记的链接改成文字并在文末说明，图片一起打包进 zip；mermaid 图和标注图会画成普通图片（需要本机有 Chromium 或 mermaid-cli，没有则保留原样并提示）。",
      en: "Conversion strips NoteManager-specific tags/index markers, converts links to other notes into plain text with footnotes, and packs images into a zip; Mermaid and annotated images are rasterized/rendered (requires local Chromium or mermaid-cli, otherwise kept as-is with a notice)."
    },
    "convert.row.target": { zh: "目标格式", en: "Target format" },
    "convert.row.links": { zh: "链接说明", en: "Link notes" },
    "convert.links.foot": { zh: "文末一段", en: "Footnote section" },
    "convert.links.inline": { zh: "逐处行内", en: "Inline at each link" },
    "convert.row.static": { zh: "动态图与标注图", en: "Diagrams & annotations" },
    "convert.static.auto": { zh: "自动转成图片", en: "Auto-render to image" },
    "convert.static.off": { zh: "不转", en: "Keep as-is" },
    "convert.row.docinfo": { zh: "文档信息头", en: "Docinfo header" },
    "convert.docinfo.keep": { zh: "保留（默认删除）", en: "Keep (stripped by default)" },
    "convert.btn.run": { zh: "转换并下载", en: "Convert & Download" },
    "convert.btn.close": { zh: "关闭", en: "Close" },
    "convert.err.unsupported": {
      zh: "这篇笔记不支持转换（只支持工程里的 rst/md 笔记）",
      en: "This note does not support conversion (only project rst/md notes are supported)"
    },
    "convert.status.running": { zh: "正在转换…", en: "Converting…" },
    "convert.err.failed": { zh: "转换失败", en: "Conversion failed" },
    "convert.status.downloaded": { zh: "已下载 {name}", en: "Downloaded {name}" },
    "convert.report.empty": { zh: "（没有需要报告的问题）", en: "(No issues to report)" },
    "convert.status.error": { zh: "错误: {err}", en: "Error: {err}" },
    "convert.cmd.usage_err": { zh: "用法：:convert [md|rst]", en: "Usage: :convert [md|rst]" },
    "convert.cmd.usage": {
      zh: "把当前笔记转成 md 或 rst（图片随 zip 打包），`:convert` 打开对话框；也可以 :convert md 直接选格式",
      en: "Convert current note to md or rst (zip with images); `:convert` opens dialog, or `:convert md` selects format"
    }
  };
  if (window.NmI18n && typeof window.NmI18n.register === "function") {
    window.NmI18n.register(_CATALOG);
  }
  function _t(key, params) {
    if (window.NmI18n && typeof window.NmI18n.t === "function") return window.NmI18n.t(key, params);
    var e = _CATALOG[key];
    var s = (e && (e.zh || e.en)) || key;
    if (params) {
      Object.keys(params).forEach(function (k) {
        s = s.split("{" + k + "}").join(params[k] == null ? "" : String(params[k]));
      });
    }
    return s;
  }

  var NM_BTN_STYLE =
    'padding:6px 8px;border-radius:4px;cursor:pointer;font-size:15px;font-family:inherit;' +
    'background:#3d4451;color:#e0e0e0;border:1px solid #5c6370;';

  function profile() {
    return window.NM_PROFILE || {};
  }

  function canConvert() {
    var p = profile();
    return !!(p.source_rel && p.project_num != null && /\.(rst|md)$/i.test(String(p.source_rel)));
  }

  function currentFormat() {
    var rel = String(profile().source_rel || "");
    var m = rel.match(/\.(rst|md)$/i);
    return m ? m[1].toLowerCase() : "";
  }

  function otherFormat() {
    return currentFormat() === "md" ? "rst" : "md";
  }

  /* 工具栏按钮：注入式（旧页面缓存的 HTML 里没有这个按钮也能用） */
  function ensureButton() {
    var tb = document.querySelector('.nm-source-toolbar');
    if (!tb || !canConvert() || document.getElementById('nm-source-convert')) return;
    var anchor = document.getElementById('nm-source-import') || document.getElementById('nm-source-save');
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'nm-source-convert';
    btn.className = 'nm-source-secondary nm-icon-btn';
    btn.title = _t('convert.btn.title');
    btn.setAttribute('aria-label', _t('convert.btn.aria'));
    btn.setAttribute('data-i18n-title', 'convert.btn.title');
    btn.setAttribute('data-i18n-aria-label', 'convert.btn.aria');
    if (window.NmIcons) window.NmIcons.set(btn, 'convert', _t('convert.btn.aria'), btn.title);
    btn.style.cssText = NM_BTN_STYLE;
    if (anchor && anchor.parentNode) anchor.insertAdjacentElement('afterend', btn);
    else tb.appendChild(btn);
    btn.addEventListener('click', function () { openDialog(); });
  }

  var dialog = null;

  function ensureDialog() {
    if (dialog) return dialog;
    var overlay = document.createElement('div');
    overlay.className = 'nm-convert-overlay';
    overlay.innerHTML =
      '<div class="nm-convert-box" role="dialog" aria-label="' + _t('convert.btn.aria') + '">' +
      '  <div class="nm-convert-head">' + _t('convert.dialog.head') + '</div>' +
      '  <div class="nm-convert-note">' + _t('convert.dialog.note') + '</div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">' + _t('convert.row.target') + '</span>' +
      '    <label><input type="radio" name="nm-convert-to" value="md"> md</label>' +
      '    <label><input type="radio" name="nm-convert-to" value="rst"> rst</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">' + _t('convert.row.links') + '</span>' +
      '    <label><input type="radio" name="nm-convert-links" value="foot" checked> ' + _t('convert.links.foot') + '</label>' +
      '    <label><input type="radio" name="nm-convert-links" value="inline"> ' + _t('convert.links.inline') + '</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">' + _t('convert.row.static') + '</span>' +
      '    <label><input type="radio" name="nm-convert-static" value="auto" checked> ' + _t('convert.static.auto') + '</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="png"> PNG</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="svg"> SVG</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="off"> ' + _t('convert.static.off') + '</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">' + _t('convert.row.docinfo') + '</span>' +
      '    <label><input type="checkbox" name="nm-convert-docinfo"> ' + _t('convert.docinfo.keep') + '</label></div>' +
      '  <div class="nm-convert-actions">' +
      '    <button type="button" class="nm-convert-run">' + _t('convert.btn.run') + '</button>' +
      '    <button type="button" class="nm-convert-close">' + _t('convert.btn.close') + '</button>' +
      '    <span class="nm-convert-status"></span></div>' +
      '  <pre class="nm-convert-report" hidden></pre>' +
      '</div>';
    overlay.addEventListener('click', function (e) { if (e.target === overlay) closeDialog(); });
    document.body.appendChild(overlay);
    dialog = overlay;
    overlay.querySelector('.nm-convert-close').addEventListener('click', closeDialog);
    overlay.querySelector('.nm-convert-run').addEventListener('click', function () { run(); });
    return overlay;
  }

  if (window.NmI18n && typeof window.NmI18n.onChange === "function") {
    window.NmI18n.onChange(function () {
      if (dialog && !dialog.classList.contains('open')) {
        if (dialog.parentNode) dialog.parentNode.removeChild(dialog);
        dialog = null;
      }
    });
  }

  function setStatus(text, error) {
    var s = dialog.querySelector('.nm-convert-status');
    s.textContent = text || '';
    s.classList.toggle('nm-convert-error', !!error);
  }

  function closeDialog() {
    if (dialog) dialog.classList.remove('open');
  }

  function openDialog(to) {
    if (!canConvert()) {
      if (window.setStatus) window.setStatus(_t('convert.err.unsupported'), true);
      return;
    }
    ensureDialog();
    var target = to || otherFormat();
    var radios = dialog.querySelectorAll('input[name="nm-convert-to"]');
    for (var i = 0; i < radios.length; i++) radios[i].checked = (radios[i].value === target);
    dialog.querySelector('.nm-convert-report').hidden = true;
    setStatus('');
    dialog.classList.add('open');
    var run = dialog.querySelector('.nm-convert-run');
    if (run) { try { run.focus(); } catch (e) {} }
  }

  function chosen(name, fallback) {
    var el = dialog.querySelector('input[name="' + name + '"]:checked');
    return el ? el.value : fallback;
  }

  function run() {
    if (!canConvert()) return;
    var p = profile();
    var to = chosen('nm-convert-to', otherFormat());
    var body = {
      project: p.project_num,
      source_rel: p.source_rel,
      to: to,
      links: chosen('nm-convert-links', 'foot'),
      keep_docinfo: !!dialog.querySelector('input[name="nm-convert-docinfo"]').checked,
      static_images: chosen('nm-convert-static', 'auto'),
    };
    var runBtn = dialog.querySelector('.nm-convert-run');
    runBtn.disabled = true;
    setStatus(_t('convert.status.running'));
    return fetch('/api/convert_note', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body),
    }).then(function (r) {
      var ct = (r.headers.get('Content-Type') || '').toLowerCase();
      var report = '';
      var enc = r.headers.get('X-NM-Convert-Report');
      if (enc) { try { report = decodeURIComponent(enc); } catch (e) { report = ''; } }
      if (ct.indexOf('application/json') >= 0) {
        return r.json().then(function (d) { throw new Error((d && d.error) ? d.error : _t('convert.err.failed')); });
      }
      if (!r.ok) throw new Error('HTTP ' + r.status + (report ? ': ' + report : ''));
      var cd = r.headers.get('Content-Disposition') || '';
      var m = cd.match(/filename="([^"]+)"/i);
      var name = (m && m[1]) ? m[1] : ('note.' + to + '.zip');
      var named = r.headers.get('X-NM-Filename');
      if (named) { try { name = decodeURIComponent(named); } catch (e) {} }
      return r.blob().then(function (blob) { return {blob: blob, name: name, report: report}; });
    }).then(function (o) {
      var url = URL.createObjectURL(o.blob);
      var a = document.createElement('a');
      a.href = url;
      a.download = o.name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setStatus(_t('convert.status.downloaded', {name: o.name}));
      var pre = dialog.querySelector('.nm-convert-report');
      pre.textContent = o.report || _t('convert.report.empty');
      pre.hidden = false;
      lastReport = o.report || '';
    }).catch(function (e) {
      setStatus(_t('convert.status.error', {err: e && e.message ? e.message : e}), true);
    }).then(function () {
      runBtn.disabled = false;
    });
  }

  var lastReport = '';

  window.__nmConvertDialog = openDialog;
  window.__nmConvertLastReport = function () { return lastReport; };

  document.addEventListener('DOMContentLoaded', function () {
    ensureButton();
  });
  /* 局部刷新/页签切换后工具栏可能重建 */
  window.addEventListener('load', function () {
    setTimeout(ensureButton, 300);
  });

  if (window.NmEx && typeof window.NmEx.define === 'function') {
    window.NmEx.define('*', ['convert', 'exportmd', 'exportrst'], function (args) {
      var text = String(args || '').trim().toLowerCase();
      var to = (text === 'md' || text === 'rst') ? text : '';
      if (text && !to) return {message: _t('convert.cmd.usage_err'), error: true};
      openDialog(to);
      return null;
    }, {usage: _t('convert.cmd.usage'), args: true});
  }
})();
