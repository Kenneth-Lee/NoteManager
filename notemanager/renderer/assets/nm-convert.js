/* NoteManager: 把当前笔记转成 md/rst（发给别的系统用），图片随 zip 打包。
   入口：源码工具栏的“转成其它格式”按钮、命令栏 `:convert` / `:convert rst`、窗口函数
   window.__nmConvertDialog(to)。后端 /api/convert_note → daemon.convert_note_zip，
   和命令行 `nmr convert` 是同一条实现（docs/单篇笔记格式转换设计.md）。 */
(function () {
  "use strict";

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
    btn.title = '把当前笔记转成 md 或 rst（图片随 zip 打包），拿到别人的系统里直接用';
    btn.setAttribute('aria-label', '转成其它格式');
    if (window.NmIcons) window.NmIcons.set(btn, 'convert', '转成其它格式', btn.title);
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
      '<div class="nm-convert-box" role="dialog" aria-label="转成其它格式">' +
      '  <div class="nm-convert-head">把当前笔记转成别的格式</div>' +
      '  <div class="nm-convert-note">转换会删掉标签/索引等 NoteManager 内部设施，把指向其它笔记的链接改成文字并在文末说明，图片一起打包进 zip；mermaid 图和标注图会画成普通图片（需要本机有 Chromium 或 mermaid-cli，没有则保留原样并提示）。</div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">目标格式</span>' +
      '    <label><input type="radio" name="nm-convert-to" value="md"> md</label>' +
      '    <label><input type="radio" name="nm-convert-to" value="rst"> rst</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">链接说明</span>' +
      '    <label><input type="radio" name="nm-convert-links" value="foot" checked> 文末一段</label>' +
      '    <label><input type="radio" name="nm-convert-links" value="inline"> 逐处行内</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">动态图与标注图</span>' +
      '    <label><input type="radio" name="nm-convert-static" value="auto" checked> 自动转成图片</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="png"> PNG</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="svg"> SVG</label>' +
      '    <label><input type="radio" name="nm-convert-static" value="off"> 不转</label></div>' +
      '  <div class="nm-convert-row"><span class="nm-convert-label">文档信息头</span>' +
      '    <label><input type="checkbox" name="nm-convert-docinfo"> 保留（默认删除）</label></div>' +
      '  <div class="nm-convert-actions">' +
      '    <button type="button" class="nm-convert-run">转换并下载</button>' +
      '    <button type="button" class="nm-convert-close">关闭</button>' +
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
      if (window.setStatus) window.setStatus('这篇笔记不支持转换（只支持工程里的 rst/md 笔记）', true);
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
    setStatus('正在转换…');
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
        return r.json().then(function (d) { throw new Error((d && d.error) ? d.error : '转换失败'); });
      }
      if (!r.ok) throw new Error('HTTP ' + r.status + (report ? '：' + report : ''));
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
      setStatus('已下载 ' + o.name);
      var pre = dialog.querySelector('.nm-convert-report');
      pre.textContent = o.report || '（没有需要报告的问题）';
      pre.hidden = false;
      lastReport = o.report || '';
    }).catch(function (e) {
      setStatus('错误: ' + (e && e.message ? e.message : e), true);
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
      if (text && !to) return {message: '用法：:convert [md|rst]', error: true};
      openDialog(to);
      return null;
    }, {usage: '把当前笔记转成 md 或 rst（图片随 zip 打包），`:' + 'convert` 打开对话框；也可以 :convert md 直接选格式', args: true});
  }
})();
