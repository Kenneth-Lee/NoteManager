"""Structured Web page for editing ~/.NoteManager/config.json.

The form is the primary interface; the raw JSON editor is kept under
"高级" for repair/unknown fields.  Saving never applies the config to the
running daemon; it only writes the file (restart required).
"""

from __future__ import annotations


def render() -> str:
    return r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">
<title>配置文件编辑器 - NoteManager</title>
<style>
.ap-layout { display: grid; grid-template-columns: 300px 1fr; gap: 16px; align-items: start; }
.ap-field { margin-bottom: 10px; }
.ap-field label { display: flex; justify-content: space-between; font-size: 12px; color: #666; margin-bottom: 2px; }
.ap-field label output { color: #1565c0; font-family: 'SFMono-Regular', Consolas, monospace; }
.ap-field input[type=range] { width: 100%; }
.ap-field select, .ap-field input[type=text] { width: 100%; padding: 4px 6px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }
.ap-color { display: flex; gap: 6px; align-items: center; }
.ap-color input[type=color] { width: 36px; height: 26px; padding: 0; border: 1px solid #ccc; }
.ap-actions { display: flex; gap: 8px; margin-top: 8px; }
.ap-preview { border: 1px solid #ddd; border-radius: 6px; background: #fff; min-height: 420px; width: 100%; }
.ap-preview-wrap { position: relative; }
.ap-preview-tip { font-size: 11px; color: #999; margin-top: 4px; }
.kv-rows { display: flex; flex-direction: column; gap: 6px; margin-bottom: 6px; }
.kv-row { display: grid; grid-template-columns: 130px 1fr 28px; gap: 6px; align-items: center; }
.kv-row input { width: 100%; box-sizing: border-box; }
.kv-empty { font-size: 12px; color: #888; background: #fafafa; border: 1px dashed #ddd; border-radius: 4px; padding: 8px 10px; }
.kv-empty code { background: #f0f0f0; padding: 1px 4px; border-radius: 3px; color: #444; }
.hint-inline { font-size: 12px; color: #888; font-weight: normal; }
button.small { padding: 3px 8px; font-size: 12px; }
* { margin: 0; padding: 0; box-sizing: border-box; }
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f5f5f5; color: #333; line-height: 1.6;
}
.wrap { max-width: 980px; margin: 0 auto; padding: 20px 20px 60px; }
.header { display: flex; align-items: baseline; gap: 16px; margin-bottom: 8px; }
.header h1 { font-size: 24px; }
.header a { color: #0066cc; text-decoration: none; font-size: 13px; }
.header a:hover { text-decoration: underline; }
.path { font-family: 'SFMono-Regular', Consolas, monospace; font-size: 12px; color: #888;
        overflow-wrap: anywhere; margin-bottom: 6px; }
.runtime { font-family: 'SFMono-Regular', Consolas, monospace; font-size: 12px; color: #555;
           background: #fff; border: 1px solid #e3e3e3; border-radius: 4px; padding: 6px 10px;
           margin-bottom: 12px; overflow-wrap: anywhere; }
.notice { background: #fff8e1; border: 1px solid #ffe082; color: #6d4c00;
          border-radius: 6px; padding: 10px 12px; font-size: 13px; margin-bottom: 12px; }
.notice code { background: #fff3cd; padding: 1px 4px; border-radius: 3px; }
.pending-config { background: #fff4e5; border: 1px solid #ffcc80; color: #6d4c00;
                  border-radius: 6px; padding: 10px 12px; font-size: 13px; margin-bottom: 12px; }
.pending-config.error { background: #fbe9e9; border-color: #e0a0a0; color: #8f1d1d; }
.card { background: #fff; border-radius: 8px; padding: 16px; margin-bottom: 14px;
        box-shadow: 0 1px 3px rgba(0,0,0,.08); }
.card h2 { font-size: 16px; margin-bottom: 12px; }
.badge { display: inline-block; font-size: 11px; background: #fff3e0; color: #e65100;
         border: 1px solid #ffcc80; border-radius: 8px; padding: 1px 6px; margin-left: 6px;
         font-weight: 500; vertical-align: middle; }
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; }
.field { margin-bottom: 12px; }
.field label { display: block; font-size: 12px; color: #666; margin-bottom: 4px; }
.field input[type=text], .field input[type=number], .field select {
    width: 100%; padding: 7px 9px; border: 1px solid #ccc; border-radius: 4px;
    font-size: 13px; font-family: inherit; background: #fff; color: #222;
}
.field input:focus, .field select:focus { outline: none; border-color: #0066cc; }
.hint { font-size: 12px; color: #888; margin-top: 4px; }
.dir-row { display: flex; gap: 8px; margin-bottom: 6px; }
.dir-row input { flex: 1; }
button { padding: 7px 14px; border: 1px solid #0066cc; border-radius: 4px; cursor: pointer;
         font-size: 13px; background: #0066cc; color: #fff; font-family: inherit; }
button:hover { background: #0052a3; }
button.secondary { background: #e3f2fd; color: #1565c0; border-color: #bbdefb; }
button.secondary:hover { background: #bbdefb; }
button.danger { background: #fff; color: #b00020; border-color: #e0a0a0; }
button.danger:hover { background: #fbe9e9; }
button:disabled { opacity: .5; cursor: default; }
.toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-top: 12px; }
.save-bar { position: sticky; bottom: 8px; z-index: 20; background: rgba(255, 255, 255, 0.97);
            border: 1px solid #d0d7de; border-radius: 8px; padding: 10px 14px; margin: 14px 0;
            box-shadow: 0 4px 16px rgba(0, 0, 0, 0.08); }
.save-bar .toolbar { margin-top: 0; }
.save-bar .status { margin-top: 6px; min-height: 0; }
.save-bar .status:empty { display: none; }
#dirty { font-size: 12px; color: #888; margin-left: auto; }
#dirty.is-dirty { color: #d97706; font-weight: 600; }
.status { margin-top: 10px; font-size: 13px; min-height: 1.4em; }
.status.error { color: #b00020; }
.status.ok { color: #1b7f3a; }
.messages { margin-top: 8px; }
.messages .warn { background: #fff4e5; border: 1px solid #ffcc80; color: #7a4b00;
                  border-radius: 4px; padding: 7px 10px; font-size: 13px; margin-top: 6px; }
.messages .info { background: #e8f5e9; border: 1px solid #a5d6a7; color: #1b5e20;
                  border-radius: 4px; padding: 7px 10px; font-size: 13px; margin-top: 6px; }
.messages a { color: #0066cc; }
details.advanced { background: #fff; border-radius: 8px; padding: 12px 16px;
                   box-shadow: 0 1px 3px rgba(0,0,0,.08); }
details.advanced summary { cursor: pointer; font-weight: 600; font-size: 14px; }
details.advanced .body { margin-top: 12px; }
textarea {
    width: 100%; min-height: 42vh; resize: vertical; padding: 12px;
    font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', monospace;
    font-size: 13px; line-height: 1.55; border: 1px solid #ddd; border-radius: 4px;
    background: #fcfcfc; color: #222; tab-size: 2; white-space: pre; overflow: auto;
}
@media (max-width: 700px) {
    .grid { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <h1 data-i18n="web.config.heading">配置文件编辑器</h1>
    <a href="/" data-i18n="web.config.back_console">返回控制台</a>
  </div>
  <div class="path" id="config-path">~/.NoteManager/config.json</div>
  <div class="runtime" id="runtime" data-i18n="web.config.loading">加载中…</div>
  <div id="pending-config" class="pending-config" style="display:none"></div>

  <div class="card">
    <h2 data-i18n="web.config.card.project_window">工程与窗口</h2>
    <div class="field">
      <label data-i18n="web.config.language.label">界面语言</label>
      <select id="language">
        <option value="auto" data-i18n="web.config.language.auto">自动（跟随系统 Locale）</option>
        <option value="zh" data-i18n="web.config.language.zh">简体中文</option>
        <option value="en" data-i18n="web.config.language.en">English</option>
      </select>
      <div class="hint" data-i18n="web.config.language.hint">仅控制 CLI、WebUI 界面元素与内置帮助的显示语言，保存后立即对所有打开的页面生效；不影响笔记正文内容的中英文渲染、排版与搜索。</div>
    </div>
    <div class="grid">
      <div class="field">
        <label data-i18n="web.config.default_project.label">默认工程</label>
        <select id="default-project"></select>
      </div>
      <div class="field">
        <label data-i18n="web.config.max_windows.label">窗口数上限</label>
        <input id="max-windows" type="number" min="0" max="200" placeholder="默认 6" data-i18n-placeholder="web.config.max_windows.placeholder">
        <div class="hint" data-i18n="web.config.max_windows.hint">nmr view / search 的 --new 与兜底开新窗口时，可计数的窗口（自动命名的笔记页、临时页）达到上限就复用最旧的窗口；帮助、控制台、首页和自己起名的窗口不计入。0 表示不限。</div>
      </div>
    </div>
  </div>

  <div class="card">
    <h2 data-i18n="web.config.card.aliases">命令别名</h2>
    <div class="field">
      <label><span data-i18n="web.config.aliases.label">简称与展开子命令</span> <span class="hint-inline" data-i18n="web.config.aliases.label_note">（对应 config.json 中的 "alias" 字段，保存后立即生效）</span></label>
      <div id="aliases" class="kv-rows"></div>
      <button id="aliases-add" type="button" class="secondary small" data-i18n="web.config.aliases.add_btn">添加别名</button>
      <div class="hint" data-i18n="web.config.aliases.hint">仿 Git <code>[alias]</code>：把常用子命令与选项组合定义为简写（终端 <code>nmr &lt;别名&gt; …</code> 与页面 <code>:nmr &lt;别名&gt; …</code> 通用）。例如简称填 <code>tv</code>、展开命令填 <code>view --new tmp</code> 并点页面底部<strong>保存</strong>，或直接在 <code>config.json</code> 写 <code>"alias": {"tv": "view --new tmp"}</code>，之后执行 <code>nmr tv README.md</code> 即展开为 <code>nmr view --new tmp README.md</code>。不能覆盖内置命令，不支持外部 shell。</div>
    </div>
  </div>

  <div class="card">
    <h2 data-i18n="web.config.card.network">网络</h2>
    <div class="hint" data-i18n="web.config.network.hint">仅作为重启后的默认配置；当前运行值见上方“运行”，由启动命令决定。重启用 <code>nmr start --restart</code>（显式传入的 <code>--port</code> / <code>--web-port</code> 优先于这里）。</div>
    <div class="grid">
      <div class="field">
        <label data-i18n="web.config.port.label">TCP 端口</label>
        <input id="port" type="number" min="1" max="65535" placeholder="默认 19832" data-i18n-placeholder="web.config.port.placeholder">
      </div>
      <div class="field">
        <label data-i18n="web.config.web_port.label">Web 端口</label>
        <input id="web-port" type="number" min="1" max="65535" placeholder="默认 19833" data-i18n-placeholder="web.config.web_port.placeholder">
      </div>
      <div class="field">
        <label data-i18n="web.config.transport.label">传输方式</label>
        <select id="transport">
          <option value="" data-i18n="web.config.transport.default_opt">默认（POSIX unix / Windows tcp）</option>
          <option value="unix">unix</option>
          <option value="tcp">tcp</option>
        </select>
      </div>
      <div class="field">
        <label data-i18n="web.config.socket.label">Socket 路径</label>
        <input id="socket-path" type="text" placeholder="~/.NoteManager/daemon.sock">
        <div class="hint" data-i18n="web.config.socket.hint">transport=unix 时使用；transport=tcp 时忽略。</div>
      </div>
    </div>
  </div>

  <div class="card">
    <h2 data-i18n="web.config.card.editor">外部编辑器</h2>
    <div class="grid">
      <div class="field">
        <label data-i18n="web.config.editor.mode_label">模式</label>
        <select id="editor-mode">
          <option value="default" data-i18n="web.config.editor.mode_default">默认（gvim / MacVim）</option>
          <option value="custom" data-i18n="web.config.editor.mode_custom">自定义命令</option>
        </select>
      </div>
      <div class="field" id="editor-custom-wrap">
        <label data-i18n="web.config.editor.cmd_label">命令</label>
        <input id="editor-command" type="text" placeholder="gvim {file}">
        <div class="hint" data-i18n="web.config.editor.cmd_hint">支持 {file} / {dir}；直接以 argv 执行，不经过 shell。</div>
      </div>
    </div>
    <h3 data-i18n="web.config.image_editors.heading">图片 / 资源文件</h3>
    <div class="field">
      <label data-i18n="web.config.image_editors.label">按扩展名选择编辑器</label>
      <div id="image-editors" class="kv-rows"></div>
      <button id="image-editors-add" type="button" class="secondary small" data-i18n="web.config.image_editors.add_btn">添加一行</button>
      <div class="hint" data-i18n="web.config.image_editors.hint">渲染页图片悬浮按钮「编辑」按文件扩展名查这里；先试完整后缀（.drawio.svg）再试普通后缀（.svg）。
        没写的格式用系统默认程序打开。命令写法同上（{file} / {dir}）。</div>
    </div>
  </div>

  <div class="card" id="ap-card">
    <h2>外观</h2>
    <div class="hint" data-i18n="web.config.appearance.hint">全局一份，保存后立即生效（所有打开的页面同步变化，不用重建）。右侧示例随改动实时变化；
      <code>恢复默认</code> 把所有项清回内置值。标题按正文字号比例缩放，界面外壳（侧栏、按钮）不随之变化。</div>
    <div class="ap-layout">
      <div>
        <div class="ap-field"><label data-i18n="web.config.ap.theme">页面主题</label>
          <select id="ap-theme">
            <option value="" data-i18n="web.config.ap.theme_default">跟工程设置（默认）</option>
            <option value="modern" data-i18n="web.config.ap.theme_modern">现代</option>
            <option value="paper" data-i18n="web.config.ap.theme_paper">纸面</option>
          </select>
          <div class="hint" data-i18n="web.config.ap.theme_hint">工程的 <code>.nmrui.json</code> 里的 <code>render_theme</code> 仍可按工程指定；这里设了就全局覆盖。</div></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.font_size">正文字号</span> <output id="ap-font-size-out"></output></label>
          <input id="ap-font-size" type="range" min="14" max="22" step="1"></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.line_height">行高</span> <output id="ap-line-height-out"></output></label>
          <input id="ap-line-height" type="range" min="1.4" max="2.2" step="0.05"></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.font_family">正文字体</span> <span class="hint-inline" data-i18n="web.config.ap.font_installed_note">（只列出本机已安装的）</span></label>
          <select id="ap-font-family"></select>
          <input id="ap-font-family-custom" type="text" placeholder='字体串，如 "Source Han Sans", sans-serif' data-i18n-placeholder="web.config.ap.font_custom_ph" style="display:none;margin-top:4px">
        </div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.content_width">正文宽度</span> <output id="ap-content-width-out"></output></label>
          <label class="hint-inline"><input id="ap-content-width-on" type="checkbox"> <span data-i18n="web.config.ap.content_width_limit">限制宽度并居中（不勾选 = 铺满）</span></label>
          <input id="ap-content-width" type="range" min="720" max="1200" step="10"></div>
        <div class="ap-field"><label data-i18n="web.config.ap.code_family">代码字体</label>
          <select id="ap-code-family"></select>
          <input id="ap-code-family-custom" type="text" placeholder='自定义字体串' data-i18n-placeholder="web.config.ap.code_custom_ph" style="display:none;margin-top:4px"></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.code_size">代码字号</span> <output id="ap-code-size-out"></output></label>
          <input id="ap-code-size" type="range" min="12" max="20" step="1"></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.editor_size">源码编辑器字号</span> <output id="ap-editor-size-out"></output></label>
          <input id="ap-editor-size" type="range" min="12" max="20" step="1"></div>
        <div class="ap-field"><label data-i18n="web.config.ap.bg_color">页面背景色</label>
          <div class="ap-color"><input id="ap-bg-picker" type="color"><input id="ap-bg-color" type="text" placeholder="跟主题" data-i18n-placeholder="web.config.ap.follow_theme"></div></div>
        <div class="ap-field"><label data-i18n="web.config.ap.bg_pattern">背景纹理</label>
          <select id="ap-bg-pattern">
            <option value="" data-i18n="web.config.ap.pattern_none">无</option>
            <option value="dots" data-i18n="web.config.ap.pattern_dots">点阵</option>
            <option value="grid" data-i18n="web.config.ap.pattern_grid">网格</option>
            <option value="lines" data-i18n="web.config.ap.pattern_lines">横线</option>
            <option value="paper" data-i18n="web.config.ap.pattern_paper">纸面</option>
          </select></div>
        <div class="ap-field"><label data-i18n="web.config.ap.bg_image">背景图片（可选，叠在纹理之上）</label>
          <div class="ap-color"><input id="ap-bg-file" type="file" accept="image/png,image/jpeg,image/webp,image/gif" style="font-size:11px">
            <button id="ap-bg-clear" type="button" class="secondary small" data-i18n="web.config.ap.clear_btn">清除</button></div>
          <div class="hint" id="ap-bg-status"></div></div>
        <div class="ap-field"><label><span data-i18n="web.config.ap.bg_opacity">背景透明度</span> <output id="ap-bg-opacity-out"></output></label>
          <input id="ap-bg-opacity" type="range" min="0.1" max="1" step="0.05"></div>
        <div class="ap-field"><label data-i18n="web.config.ap.text_color">正文文字色</label>
          <div class="ap-color"><input id="ap-text-picker" type="color"><input id="ap-text-color" type="text" placeholder="跟主题" data-i18n-placeholder="web.config.ap.follow_theme"></div></div>
        <div class="ap-actions">
          <button id="ap-reset" type="button" class="secondary small" data-i18n="web.config.ap.reset_btn">恢复默认</button>
        </div>
      </div>
      <div class="ap-preview-wrap">
        <iframe id="ap-preview" class="ap-preview" title="外观示例" data-i18n-title="web.config.ap.preview_title"></iframe>
        <div class="ap-preview-tip" data-i18n="web.config.ap.preview_tip">示例由真实渲染管线生成（标题、段落、列表、代码、表格、公式）。拖动左侧控件即时预览，保存才写入配置。</div>
      </div>
    </div>
  </div>

  <div class="save-bar" id="save-bar">
    <div class="toolbar">
      <button id="form-save" type="button" data-i18n="web.config.toolbar.save">保存</button>
      <button id="form-reload" class="secondary" type="button" data-i18n="web.config.toolbar.reload">从文件重新加载</button>
      <button id="config-reload-apply" class="secondary" type="button" title="重读配置文件并套用到运行中的 daemon（等同 nmr reload）" data-i18n="web.config.toolbar.apply" data-i18n-title="web.config.toolbar.apply_title">应用配置文件（reload）</button>
      <span id="dirty" data-i18n="web.config.toolbar.loaded">已加载</span>
    </div>
    <div id="status" class="status"></div>
    <div id="messages" class="messages"></div>
  </div>

  <details class="advanced" id="advanced">
    <summary data-i18n="web.config.raw.summary">高级：原始 JSON</summary>
    <div class="body">
      <p class="hint" data-i18n="web.config.raw.hint">
        表单保存时会保留未知字段。原始 JSON 与表单不会实时双向同步；
        如需直接编辑完整文件，可在这里修改并保存。
      </p>
      <div class="toolbar">
        <button id="raw-save" type="button" data-i18n="web.config.raw.save">保存原始 JSON</button>
        <button id="raw-reload" class="secondary" type="button" data-i18n="web.config.raw.reload">重新加载</button>
        <button id="raw-format" class="secondary" type="button" data-i18n="web.config.raw.format">格式化</button>
        <button id="raw-backup" class="secondary" type="button" data-i18n="web.config.raw.backup">加载上一版</button>
      </div>
      <textarea id="raw-editor" spellcheck="false" autocomplete="off" autocapitalize="off"></textarea>
    </div>
  </details>
</div>
<script src="/console/nm-i18n.js"></script>
<script>
(function () {
  function _t(key, params) {
    return window.NmI18n ? window.NmI18n.t(key, params) : key;
  }
  function fieldLabel(f) {
    var key = 'web.config.field.' + (f === 'aliases' ? 'alias' : f);
    return (window.NmI18n && window.NmI18n.catalog[key]) ? window.NmI18n.t(key) : f;
  }
  document.title = _t('web.config.page_title');
  var apHeading = document.querySelector('#ap-card > h2');
  if (apHeading) {
    apHeading.setAttribute('data-i18n', 'web.config.card.appearance');
    apHeading.textContent = _t('web.config.card.appearance');
  }

  var pathEl = document.getElementById('config-path');
  var pendingEl = document.getElementById('pending-config');
  var runtimeEl = document.getElementById('runtime');
  var languageSel = document.getElementById('language');
  var defaultSel = document.getElementById('default-project');
  var maxWindowsEl = document.getElementById('max-windows');
  var portEl = document.getElementById('port');
  var webPortEl = document.getElementById('web-port');
  var transportSel = document.getElementById('transport');
  var socketEl = document.getElementById('socket-path');
  var editorMode = document.getElementById('editor-mode');
  var editorCommand = document.getElementById('editor-command');
  var editorCustomWrap = document.getElementById('editor-custom-wrap');
  var imageEditorsEl = document.getElementById('image-editors');
  var aliasesEl = document.getElementById('aliases');
  var formSaveBtn = document.getElementById('form-save');
  var formReloadBtn = document.getElementById('form-reload');
  var statusEl = document.getElementById('status');
  var messagesEl = document.getElementById('messages');
  var dirtyEl = document.getElementById('dirty');
  var advanced = document.getElementById('advanced');
  var rawEditor = document.getElementById('raw-editor');
  var rawSaveBtn = document.getElementById('raw-save');
  var rawReloadBtn = document.getElementById('raw-reload');
  var rawFormatBtn = document.getElementById('raw-format');
  var rawBackupBtn = document.getElementById('raw-backup');

  var state = {
    baseSha: null,
    baseData: {},
    formDirty: false,
    rawDirty: false,
    saving: false,
    editorOriginal: null,
    editorInitialText: '',
    imageEditorsOriginal: undefined,
    aliasesOriginal: undefined,
    lastPending: null,
    lastRuntime: null
  };

  function setStatus(msg, kind) {
    statusEl.textContent = msg || '';
    statusEl.className = 'status' + (kind ? ' ' + kind : '');
  }

  function isDirty() {
    return state.formDirty || state.rawDirty;
  }

  function refreshDirtyLabel() {
    var dirty = isDirty();
    dirtyEl.removeAttribute('data-i18n');
    dirtyEl.textContent = dirty ? _t('web.config.toolbar.dirty') : _t('web.config.toolbar.saved');
    dirtyEl.className = dirty ? 'is-dirty' : '';
  }

  function renderPending(d) {
    state.lastPending = d;
    if (!pendingEl) return;
    if (d && d.pending_error) {
      pendingEl.className = 'pending-config error';
      pendingEl.textContent = _t('web.config.msg.pending_err', {err: d.pending_error});
      pendingEl.style.display = '';
      return;
    }
    var fields = (d && d.pending_fields) || [];
    if (!fields.length) {
      pendingEl.style.display = 'none';
      pendingEl.textContent = '';
      return;
    }
    var labels = fields.map(fieldLabel);
    pendingEl.className = 'pending-config';
    pendingEl.textContent = _t('web.config.msg.pending_fields', {fields: labels.join(_t('web.config.sep'))});
    pendingEl.style.display = '';
  }

  function renderRuntime(rt) {
    state.lastRuntime = rt || {};
    rt = state.lastRuntime;
    var parts = [];
    if (rt.pid !== undefined) parts.push('PID ' + rt.pid);
    if (rt.port !== undefined) parts.push('TCP ' + rt.port);
    if (rt.web_port !== undefined) parts.push('Web ' + rt.web_port);
    if (rt.transport) parts.push(rt.transport);
    if (rt.socket_path) parts.push(rt.socket_path);
    runtimeEl.removeAttribute('data-i18n');
    runtimeEl.textContent = parts.length ? parts.join('  |  ') : _t('web.config.msg.runtime_na');
  }

  function clearMessages() {
    messagesEl.innerHTML = '';
  }

  function addMessage(text, cls) {
    var div = document.createElement('div');
    div.className = cls || 'warn';
    div.textContent = text;
    messagesEl.appendChild(div);
    return div;
  }

  function renderMessages(d) {
    clearMessages();
    var warnings = (d && d.warnings) || [];
    for (var i = 0; i < warnings.length; i++) addMessage(warnings[i], 'warn');
    (d && d.notes || []).forEach(function (n) { addMessage(n, 'info'); });
    if (d && d.pending_fields && d.pending_fields.length) {
      addMessage(_t('web.config.msg.restart_info', {
        fields: d.pending_fields.map(fieldLabel).join(_t('web.config.sep'))
      }), 'info');
    }
    if (d && d.saved && d.runtime) {
      var savedWeb = d.saved.web_port;
      var runtimeWeb = d.runtime.web_port;
      if (typeof savedWeb === 'number' && savedWeb !== runtimeWeb) {
        var msg = addMessage(_t('web.config.msg.web_port_changed', {port: savedWeb}), 'warn');
        var a = document.createElement('a');
        a.href = 'http://localhost:' + savedWeb + '/';
        a.target = '_blank';
        a.rel = 'noopener';
        a.textContent = 'http://localhost:' + savedWeb + '/';
        msg.appendChild(a);
      }
    }
  }

  function shellQuote(value) {
    var s = String(value);
    if (/^[A-Za-z0-9_@%+=:,./-]+$/.test(s)) return s;
    return "'" + s.replace(/'/g, "'\\''") + "'";
  }

  function editorTextFromValue(value) {
    if (Array.isArray(value)) return value.map(shellQuote).join(' ');
    if (typeof value === 'string') return value;
    return '';
  }

  function editorValueFromText(text) {
    if (Array.isArray(state.editorOriginal) && text === state.editorInitialText) {
      return state.editorOriginal;
    }
    return text;
  }

  /* image_editors：配置里是 {".drawio": "drawio" | ["app", "{file}"]}，表单是若干“扩展名 | 命令”行；
     没改过的值原样写回（保留数组形式）。 */
  function imageEditorsRow(ext, cmd) {
    var row = document.createElement('div');
    row.className = 'kv-row';
    row.innerHTML = '<input class="kv-key" type="text" placeholder=".png" value="' + htmlAttr(ext) + '">' +
      '<input class="kv-val" type="text" placeholder="gimp {file}" value="' + htmlAttr(cmd) + '">' +
      '<button type="button" class="secondary small kv-del" data-i18n-title="web.config.row_del_title" title="' + htmlAttr(_t('web.config.row_del_title')) + '">×</button>';
    row.querySelector('.kv-del').addEventListener('click', function () {
      row.parentNode.removeChild(row);
      imageEditorsEl.dispatchEvent(new Event('input', {bubbles: true}));
    });
    return row;
  }
  function htmlAttr(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;');
  }
  function renderImageEditors(value) {
    imageEditorsEl.innerHTML = '';
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      Object.keys(value).forEach(function (k) {
        imageEditorsEl.appendChild(imageEditorsRow(k, editorTextFromValue(value[k])));
      });
    }
    if (!imageEditorsEl.children.length) {
      imageEditorsEl.appendChild(imageEditorsRow('', ''));
    }
  }
  function imageEditorsValue() {
    var out = {};
    Array.prototype.forEach.call(imageEditorsEl.querySelectorAll('.kv-row'), function (row) {
      var ext = (row.querySelector('.kv-key').value || '').trim().toLowerCase();
      var cmd = (row.querySelector('.kv-val').value || '').trim();
      if (!ext && !cmd) return;
      if (!ext) throw new Error(_t('web.config.err.img_ext_empty'));
      if (!cmd) throw new Error(_t('web.config.err.img_cmd_empty', {ext: ext}));
      if (ext.charAt(0) !== '.') ext = '.' + ext;
      out[ext] = editorValueFromText(cmd);
    });
    if (!Object.keys(out).length) return undefined;
    if (JSON.stringify(out) === JSON.stringify(state.imageEditorsOriginal || {})) return state.imageEditorsOriginal;
    return out;
  }
  function imageEditorsUnchanged() {
    return JSON.stringify(imageEditorsValue()) === JSON.stringify(state.imageEditorsOriginal || undefined);
  }

  /* alias：配置里是 {"tv": "view --new tmp"}（兼容旧键名 aliases），无配置时不渲染空白占位行以免误导。 */
  var ALIAS_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]*$/;
  function extractAliasesFromData(data) {
    var out = {};
    if (!data || typeof data !== 'object') return out;
    if (data.aliases && typeof data.aliases === 'object' && !Array.isArray(data.aliases)) {
      Object.keys(data.aliases).forEach(function (k) { out[k] = data.aliases[k]; });
    }
    if (data.alias && typeof data.alias === 'object' && !Array.isArray(data.alias)) {
      Object.keys(data.alias).forEach(function (k) { out[k] = data.alias[k]; });
    }
    return out;
  }
  function renderAliasesEmptyIfNeeded() {
    if (!aliasesEl.querySelector('.kv-row')) {
      var empty = aliasesEl.querySelector('.kv-empty');
      if (!empty) {
        empty = document.createElement('div');
        empty.className = 'kv-empty';
        empty.setAttribute('data-i18n', 'web.config.aliases.empty');
        aliasesEl.appendChild(empty);
      }
      empty.textContent = _t('web.config.aliases.empty');
    }
  }
  function aliasesRow(name, cmd) {
    var row = document.createElement('div');
    row.className = 'kv-row';
    row.innerHTML = '<input class="kv-key" type="text" data-i18n-placeholder="web.config.aliases.key_ph" placeholder="' + htmlAttr(_t('web.config.aliases.key_ph')) + '" value="' + htmlAttr(name) + '">' +
      '<input class="kv-val" type="text" data-i18n-placeholder="web.config.aliases.val_ph" placeholder="' + htmlAttr(_t('web.config.aliases.val_ph')) + '" value="' + htmlAttr(cmd) + '">' +
      '<button type="button" class="secondary small kv-del" data-i18n-title="web.config.row_del_title" title="' + htmlAttr(_t('web.config.row_del_title')) + '">×</button>';
    row.querySelector('.kv-del').addEventListener('click', function () {
      row.parentNode.removeChild(row);
      renderAliasesEmptyIfNeeded();
      aliasesEl.dispatchEvent(new Event('input', {bubbles: true}));
    });
    return row;
  }
  function renderAliases(value) {
    aliasesEl.innerHTML = '';
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      Object.keys(value).forEach(function (k) {
        aliasesEl.appendChild(aliasesRow(k, editorTextFromValue(value[k])));
      });
    }
    renderAliasesEmptyIfNeeded();
  }
  function aliasesValue() {
    var out = {};
    var orig = (state.aliasesOriginal && typeof state.aliasesOriginal === 'object' && !Array.isArray(state.aliasesOriginal))
      ? state.aliasesOriginal : {};
    Array.prototype.forEach.call(aliasesEl.querySelectorAll('.kv-row'), function (row) {
      var name = (row.querySelector('.kv-key').value || '').trim();
      var cmd = (row.querySelector('.kv-val').value || '').trim();
      if (!name && !cmd) return;
      if (!name) throw new Error(_t('web.config.err.alias_name_empty'));
      if (!ALIAS_NAME_RE.test(name)) {
        throw new Error(_t('web.config.err.alias_name_invalid', {name: name}));
      }
      if (!cmd) throw new Error(_t('web.config.err.alias_cmd_empty', {name: name}));
      if (Object.prototype.hasOwnProperty.call(out, name)) {
        throw new Error(_t('web.config.err.alias_dup', {name: name}));
      }
      if (Array.isArray(orig[name]) && cmd === editorTextFromValue(orig[name])) {
        out[name] = orig[name];
      } else {
        out[name] = cmd;
      }
    });
    if (!Object.keys(out).length) return undefined;
    return out;
  }

  function runtimeDirs() {
    var d = state.baseData || {};
    return Array.isArray(d.directories) ? d.directories : [];
  }
  function updateDefaultOptions(preferred) {
    var current = preferred !== undefined ? preferred : defaultSel.value;
    var dirs = runtimeDirs();
    defaultSel.innerHTML = '';
    var empty = document.createElement('option');
    empty.value = '';
    empty.textContent = _t('web.config.default_project.unset');
    defaultSel.appendChild(empty);
    for (var i = 0; i < dirs.length; i++) {
      var opt = document.createElement('option');
      opt.value = dirs[i];
      opt.textContent = dirs[i];
      defaultSel.appendChild(opt);
    }
    if (current && dirs.indexOf(current) < 0) {
      var extra = document.createElement('option');
      extra.value = current;
      extra.textContent = _t('web.config.default_project.unlisted', {dir: current});
      defaultSel.appendChild(extra);
    }
    defaultSel.value = current || '';
    if (defaultSel.value !== (current || '')) defaultSel.value = '';
  }

  function readPort(el, label) {
    var raw = (el.value || '').trim();
    if (!raw) return undefined;
    var n = Number(raw);
    if (!Number.isInteger(n) || n < 1 || n > 65535) {
      throw new Error(_t('web.config.err.port_range', {label: label}));
    }
    return n;
  }

  /* ---- 外观（docs/appearance.md）：全局一份、即时生效；右侧示例由真实渲染管线生成，控件改动即时反映到示例 ---- */
  var AP_DEFAULTS = {font_size: 16, line_height: 1.6, font_family: 'sans', content_width: 0, code_size: 13, code_family: 'mono', editor_size: 13,
                     bg_color: '', text_color: '', bg_pattern: '', bg_image: '', bg_opacity: 0.4};
  var AP_FONTS = {
    sans: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    serif: 'Georgia, "Noto Serif CJK SC", "Source Han Serif SC", "Songti SC", SimSun, serif',
    mono: 'ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace'
  };
  /* 候选字体：值写进配置的是“字体名, 回退”（config_store 允许的字体串）。浏览器不能枚举系统字体，
     只能用测量法检测这些候选里哪些装了，只列出装了的；没装的用“自定义…”手填。 */
  var AP_BODY_FONT_CANDIDATES = [
    ['Microsoft YaHei', 'Microsoft YaHei, sans-serif'], ['PingFang SC', 'PingFang SC, sans-serif'],
    ['Hiragino Sans GB', 'Hiragino Sans GB, sans-serif'], ['Noto Sans CJK SC', 'Noto Sans CJK SC, sans-serif'],
    ['Source Han Sans SC', 'Source Han Sans SC, sans-serif'], ['Segoe UI', 'Segoe UI, sans-serif'],
    ['Helvetica Neue', 'Helvetica Neue, sans-serif'], ['Roboto', 'Roboto, sans-serif'], ['Ubuntu', 'Ubuntu, sans-serif'],
    ['Inter', 'Inter, sans-serif'], ['Arial', 'Arial, sans-serif'],
    ['SimSun 宋体', 'SimSun, serif'], ['Songti SC', 'Songti SC, serif'], ['STSong 华文宋体', 'STSong, serif'],
    ['Noto Serif CJK SC', 'Noto Serif CJK SC, serif'], ['Source Han Serif SC', 'Source Han Serif SC, serif'],
    ['KaiTi 楷体', 'KaiTi, serif'], ['Kaiti SC', 'Kaiti SC, serif'], ['FangSong 仿宋', 'FangSong, serif'],
    ['Georgia', 'Georgia, serif'], ['Times New Roman', 'Times New Roman, serif']
  ];
  var AP_CODE_FONT_CANDIDATES = [
    ['Cascadia Code', 'Cascadia Code, monospace'], ['Cascadia Mono', 'Cascadia Mono, monospace'],
    ['Consolas', 'Consolas, monospace'], ['SF Mono', 'SF Mono, monospace'], ['Menlo', 'Menlo, monospace'],
    ['JetBrains Mono', 'JetBrains Mono, monospace'], ['Fira Code', 'Fira Code, monospace'],
    ['Source Code Pro', 'Source Code Pro, monospace'], ['DejaVu Sans Mono', 'DejaVu Sans Mono, monospace'],
    ['Noto Sans Mono CJK SC', 'Noto Sans Mono CJK SC, monospace'], ['Sarasa Mono SC', 'Sarasa Mono SC, monospace'],
    ['Courier New', 'Courier New, monospace']
  ];
  var AP_PATTERNS = {
    dots: ['radial-gradient(circle, #8aa0b4 1px, transparent 1.2px)', '22px 22px'],
    grid: ['linear-gradient(#9fb3c8 1px, transparent 1px), linear-gradient(90deg, #9fb3c8 1px, transparent 1px)', '28px 28px'],
    lines: ['linear-gradient(180deg, transparent 97%, #9fb3c8 97%)', '100% 30px'],
    paper: ['radial-gradient(circle at 20% 30%, rgba(160,140,100,.18) 0, transparent 40%), radial-gradient(circle at 75% 70%, rgba(120,140,170,.16) 0, transparent 45%), linear-gradient(180deg, rgba(0,0,0,.025), rgba(0,0,0,0))', '100% 100%']
  };
  function apFontInstalled(family) {
    var probe = 'WebKit 数据测试wwii11.';
    var c = document.createElement('canvas').getContext('2d');
    c.font = '16px monospace'; var a = c.measureText(probe).width;
    c.font = '16px "' + family + '", monospace'; var b = c.measureText(probe).width;
    if (a === b) return false;
    c.font = '16px "' + family + '", serif'; var d = c.measureText(probe).width;
    return a !== d || b !== d;
  }
  function apBuildFontSelect(sel, candidates, presets, customInput) {
    var prev = sel.value;
    sel.innerHTML = '';
    Object.keys(presets).forEach(function (k) {
      var o = document.createElement('option'); o.value = k; o.textContent = presets[k]; sel.appendChild(o);
    });
    var grp = document.createElement('optgroup'); grp.label = _t('web.config.ap.font_installed_grp');
    var installed = 0;
    candidates.forEach(function (pair) {
      if (!apFontInstalled(pair[0])) return;
      installed++;
      var o = document.createElement('option'); o.value = pair[1]; o.textContent = pair[0]; grp.appendChild(o);
    });
    if (installed) sel.appendChild(grp);
    var oc = document.createElement('option'); oc.value = 'custom'; oc.textContent = _t('web.config.ap.font_custom_opt'); sel.appendChild(oc);
    if (prev) sel.value = prev;
  }
  var ap = {
    fontSize: document.getElementById('ap-font-size'), fontSizeOut: document.getElementById('ap-font-size-out'),
    lineHeight: document.getElementById('ap-line-height'), lineHeightOut: document.getElementById('ap-line-height-out'),
    fontFamily: document.getElementById('ap-font-family'), fontFamilyCustom: document.getElementById('ap-font-family-custom'),
    codeFamily: document.getElementById('ap-code-family'), codeFamilyCustom: document.getElementById('ap-code-family-custom'),
    contentWidth: document.getElementById('ap-content-width'), contentWidthOut: document.getElementById('ap-content-width-out'),
    contentWidthOn: document.getElementById('ap-content-width-on'),
    codeSize: document.getElementById('ap-code-size'), codeSizeOut: document.getElementById('ap-code-size-out'),
    editorSize: document.getElementById('ap-editor-size'), editorSizeOut: document.getElementById('ap-editor-size-out'),
    bgColor: document.getElementById('ap-bg-color'), bgPicker: document.getElementById('ap-bg-picker'),
    textColor: document.getElementById('ap-text-color'), textPicker: document.getElementById('ap-text-picker'),
    bgPattern: document.getElementById('ap-bg-pattern'), bgOpacity: document.getElementById('ap-bg-opacity'),
    bgOpacityOut: document.getElementById('ap-bg-opacity-out'), bgFile: document.getElementById('ap-bg-file'),
    bgClear: document.getElementById('ap-bg-clear'), bgStatus: document.getElementById('ap-bg-status'),
    theme: document.getElementById('ap-theme'),
    preview: document.getElementById('ap-preview')
  };
  var apState = { bgImage: false, bgV: 0 };
  var AP_COLOR_RE = /^(#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}|[a-zA-Z]{3,20})$/;
  var AP_FONT_RE = /^[A-Za-z0-9_,"' \\-]+$/;
  var apPreviewDoc = null;
  function apNum(el, lo, hi, dflt) {
    var v = parseFloat(el.value);
    if (isNaN(v)) return dflt;
    return Math.min(hi, Math.max(lo, Math.round(v * 100) / 100));
  }
  function apReadForm() {
    var out = {};
    var fs = apNum(ap.fontSize, 14, 22, AP_DEFAULTS.font_size); if (fs !== AP_DEFAULTS.font_size) out.font_size = fs;
    var lh = apNum(ap.lineHeight, 1.4, 2.2, AP_DEFAULTS.line_height); if (lh !== AP_DEFAULTS.line_height) out.line_height = lh;
    function fontVal(sel, custom, dflt) {
      var v = sel.value === 'custom' ? (custom.value || '').trim() : sel.value;
      return (v && v !== dflt && (AP_FONTS[v] || AP_FONT_RE.test(v))) ? v : '';
    }
    var ff = fontVal(ap.fontFamily, ap.fontFamilyCustom, AP_DEFAULTS.font_family); if (ff) out.font_family = ff;
    var cf = fontVal(ap.codeFamily, ap.codeFamilyCustom, AP_DEFAULTS.code_family); if (cf) out.code_family = cf;
    if (ap.contentWidthOn.checked) out.content_width = apNum(ap.contentWidth, 720, 1200, 900);
    var cs = apNum(ap.codeSize, 12, 20, AP_DEFAULTS.code_size); if (cs !== AP_DEFAULTS.code_size) out.code_size = cs;
    var es = apNum(ap.editorSize, 12, 20, AP_DEFAULTS.editor_size); if (es !== AP_DEFAULTS.editor_size) out.editor_size = es;
    var bg = (ap.bgColor.value || '').trim(); if (bg && AP_COLOR_RE.test(bg)) out.bg_color = bg;
    var tc = (ap.textColor.value || '').trim(); if (tc && AP_COLOR_RE.test(tc)) out.text_color = tc;
    if (ap.theme.value === 'modern' || ap.theme.value === 'paper') out.theme = ap.theme.value;
    if (AP_PATTERNS[ap.bgPattern.value]) out.bg_pattern = ap.bgPattern.value;
    if (apState.bgImage) out.bg_image = 'uploaded';
    if (out.bg_pattern || out.bg_image) {
      var op = apNum(ap.bgOpacity, 0.1, 1, AP_DEFAULTS.bg_opacity);
      if (op !== AP_DEFAULTS.bg_opacity) out.bg_opacity = op;
    }
    return out;
  }
  function apFontOf(v) { return AP_FONTS[v] || v; }
  function apCss(a) {
    /* 与页面侧 NM_APPEARANCE_CSS / config_store.appearance_style_html 同一套规则 */
    var decl = [];
    if (a.font_size) decl.push('--nm-font-size:' + a.font_size + 'px');
    if (a.line_height) decl.push('--nm-line-height:' + a.line_height);
    if (a.font_family) decl.push('--nm-font-family:' + apFontOf(a.font_family));
    if (a.content_width) decl.push('--nm-content-width:' + a.content_width + 'px');
    if (a.code_size) decl.push('--nm-code-size:' + a.code_size + 'px');
    if (a.code_family) decl.push('--nm-code-family:' + apFontOf(a.code_family));
    if (a.editor_size) decl.push('--nm-editor-size:' + a.editor_size + 'px');
    if (a.bg_color) decl.push('--nm-page-bg:' + a.bg_color);
    if (a.text_color) decl.push('--nm-text-color:' + a.text_color);
    var css = decl.length ? ':root{' + decl.join(';') + ';}' : '';
    if (a.bg_color) css += 'body{background:var(--nm-page-bg) !important;}';
    if (a.text_color) css += 'body{color:var(--nm-text-color);}.nm-content{color:var(--nm-text-color);}';
    var layers = [], size = '';
    if (a.bg_image === 'uploaded') layers.push('url(/api/appearance_bg?v=' + apState.bgV + ') center/cover no-repeat');
    if (AP_PATTERNS[a.bg_pattern]) { layers.push(AP_PATTERNS[a.bg_pattern][0]); size = 'background-size:' + AP_PATTERNS[a.bg_pattern][1] + ';'; }
    if (layers.length) css += "body::before{content:'';position:fixed;inset:0;z-index:-1;pointer-events:none;background:" + layers.join(',') + ';' + size + 'opacity:' + (a.bg_opacity || AP_DEFAULTS.bg_opacity) + ';}';
    return css;
  }
  function apApply(vars) {
    apRefreshOutputs();
    if (!apPreviewDoc) return;
    var oldLink = apPreviewDoc.getElementById('nm-appearance-theme');
    if (oldLink) oldLink.parentNode.removeChild(oldLink);
    if (vars.theme === 'modern' || vars.theme === 'paper') {
      var prefix = '/temp/'; var links = apPreviewDoc.querySelectorAll('link[rel="stylesheet"]');
      for (var li = 0; li < links.length; li++) { var mm = String(links[li].getAttribute('href') || '').match(/^(.*\/)_static\/notemanager\.css/); if (mm) { prefix = mm[1]; break; } }
      var lk = apPreviewDoc.createElement('link'); lk.id = 'nm-appearance-theme'; lk.rel = 'stylesheet';
      lk.href = prefix + '_static/notemanager-theme-' + vars.theme + '.css'; apPreviewDoc.head.appendChild(lk);
    }
    var old = apPreviewDoc.getElementById('nm-appearance');
    if (old) old.parentNode.removeChild(old);
    var css = apCss(vars);
    if (css) { var st = apPreviewDoc.createElement('style'); st.id = 'nm-appearance'; st.textContent = css; apPreviewDoc.head.appendChild(st); }
  }
  function apRefreshOutputs() {
    ap.fontSizeOut.textContent = ap.fontSize.value + ' px';
    ap.lineHeightOut.textContent = ap.lineHeight.value;
    ap.contentWidthOut.textContent = ap.contentWidthOn.checked ? _t('web.config.ap.width_centered', {w: ap.contentWidth.value}) : _t('web.config.ap.width_full');
    ap.contentWidth.disabled = !ap.contentWidthOn.checked;
    ap.codeSizeOut.textContent = ap.codeSize.value + ' px';
    ap.editorSizeOut.textContent = ap.editorSize.value + ' px';
    ap.fontFamilyCustom.style.display = ap.fontFamily.value === 'custom' ? '' : 'none';
    ap.codeFamilyCustom.style.display = ap.codeFamily.value === 'custom' ? '' : 'none';
    ap.bgOpacityOut.textContent = Math.round(parseFloat(ap.bgOpacity.value) * 100) + '%';
    ap.bgOpacity.disabled = !(AP_PATTERNS[ap.bgPattern.value] || apState.bgImage);
    var bg = (ap.bgColor.value || '').trim(), tc = (ap.textColor.value || '').trim();
    if (/^#[0-9a-fA-F]{6}$/.test(bg)) ap.bgPicker.value = bg;
    if (/^#[0-9a-fA-F]{6}$/.test(tc)) ap.textPicker.value = tc;
    ap.bgClear.disabled = !apState.bgImage;
    ap.bgStatus.textContent = apState.bgImage ? _t('web.config.ap.bg_using_img') : _t('web.config.ap.bg_no_img');
  }
  function apSetFontSelect(sel, custom, value, dflt) {
    if (!value || value === dflt) { sel.value = dflt; custom.value = ''; return; }
    if (AP_FONTS[value]) { sel.value = value; custom.value = ''; return; }
    var found = Array.prototype.some.call(sel.options, function (o) { return o.value === value; });
    if (found) { sel.value = value; custom.value = ''; }
    else { sel.value = 'custom'; custom.value = value; }
  }
  function apFillForm(a) {
    a = a || {};
    ap.fontSize.value = a.font_size || AP_DEFAULTS.font_size;
    ap.lineHeight.value = a.line_height || AP_DEFAULTS.line_height;
    apSetFontSelect(ap.fontFamily, ap.fontFamilyCustom, a.font_family || '', AP_DEFAULTS.font_family);
    apSetFontSelect(ap.codeFamily, ap.codeFamilyCustom, a.code_family || '', AP_DEFAULTS.code_family);
    ap.contentWidthOn.checked = !!a.content_width;
    ap.contentWidth.value = a.content_width || 900;
    ap.codeSize.value = a.code_size || AP_DEFAULTS.code_size;
    ap.editorSize.value = a.editor_size || AP_DEFAULTS.editor_size;
    ap.bgColor.value = a.bg_color || '';
    ap.textColor.value = a.text_color || '';
    ap.bgPattern.value = AP_PATTERNS[a.bg_pattern] ? a.bg_pattern : '';
    ap.theme.value = (a.theme === 'modern' || a.theme === 'paper') ? a.theme : '';
    ap.bgOpacity.value = a.bg_opacity || AP_DEFAULTS.bg_opacity;
    apState.bgImage = a.bg_image === 'uploaded';
    apApply(apReadForm());
  }
  function apOnInput() {
    apApply(apReadForm());
    state.formDirty = true;
    refreshDirtyLabel();
    syncRawFromFormQuiet();
  }
  function rebuildFontSelects() {
    apBuildFontSelect(ap.fontFamily, AP_BODY_FONT_CANDIDATES, {
      sans: _t('web.config.ap.font_sans_default'),
      serif: _t('web.config.ap.font_serif'),
      mono: _t('web.config.ap.font_mono')
    }, ap.fontFamilyCustom);
    apBuildFontSelect(ap.codeFamily, AP_CODE_FONT_CANDIDATES, {
      mono: _t('web.config.ap.font_mono_default'),
      sans: _t('web.config.ap.font_sans')
    }, ap.codeFamilyCustom);
  }
  rebuildFontSelects();
  [ap.fontSize, ap.lineHeight, ap.fontFamily, ap.fontFamilyCustom, ap.codeFamily, ap.codeFamilyCustom, ap.contentWidth, ap.contentWidthOn,
   ap.codeSize, ap.editorSize, ap.bgColor, ap.textColor, ap.bgPattern, ap.bgOpacity, ap.theme].forEach(function (el) {
    el.addEventListener('input', apOnInput); el.addEventListener('change', apOnInput);
  });
  ap.bgPicker.addEventListener('input', function () { ap.bgColor.value = ap.bgPicker.value; apOnInput(); });
  ap.textPicker.addEventListener('input', function () { ap.textColor.value = ap.textPicker.value; apOnInput(); });
  ap.bgFile.addEventListener('change', function () {
    var f = ap.bgFile.files && ap.bgFile.files[0];
    if (!f) return;
    ap.bgStatus.textContent = _t('web.config.ap.uploading');
    var fr = new FileReader();
    fr.onload = function () {
      fetch('/api/appearance_bg', {method: 'POST', headers: {'Content-Type': f.type || 'application/octet-stream'}, body: fr.result})
        .then(function (r) { return r.json(); })
        .then(function (d) {
          if (!d.ok) { ap.bgStatus.textContent = _t('web.config.ap.upload_failed', {err: d.error || ''}); return; }
          apState.bgImage = true; apState.bgV = Date.now();
          apOnInput();
        })
        .catch(function (e) { ap.bgStatus.textContent = _t('web.config.ap.upload_failed', {err: e}); });
    };
    fr.readAsArrayBuffer(f);
    ap.bgFile.value = '';
  });
  ap.bgClear.addEventListener('click', function () {
    apState.bgImage = false;
    apOnInput();
    fetch('/api/appearance_bg_delete', {method: 'POST'}).catch(function () {});
  });
  document.getElementById('ap-reset').addEventListener('click', function () {
    apState.bgImage = false;
    apFillForm({});
    state.formDirty = true; refreshDirtyLabel(); syncRawFromFormQuiet();
    addMessage(_t('web.config.ap.reset_msg'), 'info');
  });
  ap.preview.addEventListener('load', function () {
    try { apPreviewDoc = ap.preview.contentDocument; } catch (e) { apPreviewDoc = null; }
    apApply(apReadForm());
  });
  fetch('/api/appearance_bg_info').then(function (r) { return r.json(); }).then(function (d) {
    if (d && d.exists) { apState.bgImage = true; apState.bgV = parseInt(String(d.url).replace(/.*v=/, ''), 10) || 0; }
    apRefreshOutputs();
  }).catch(function () {});
  fetch('/api/appearance_sample').then(function (r) { return r.json(); }).then(function (d) {
    if (d && d.url) ap.preview.src = d.url;
  }).catch(function () {});

  function buildConfig() {
    var data = JSON.parse(JSON.stringify(state.baseData || {}));
    delete data.appearance;
    // directories 不在表单里：从加载时的数据原样带上，daemon 保存时会按运行实例写回（绝不能删掉这个键，
    // 否则文件里就没有监控目录了）
    delete data.default_project;
    delete data.language;
    delete data.port;
    delete data.web_port;
    delete data.transport;
    delete data.socket_path;
    delete data.editor;
    delete data.image_editors;
    delete data.alias;
    delete data.aliases;
    delete data.max_windows;

    // directories 不在表单里：原样保留（由控制台 / nmr add|remove 在线管理）
    if (languageSel.value && languageSel.value !== 'auto') data.language = languageSel.value;
    if (defaultSel.value) data.default_project = defaultSel.value;
    var mw = (maxWindowsEl.value || '').trim();
    if (mw !== '') {
      var n = Number(mw);
      if (!isFinite(n) || n < 0 || Math.floor(n) !== n) throw new Error(_t('web.config.err.max_windows'));
      data.max_windows = n;
    }

    var p = readPort(portEl, _t('web.config.field.port'));
    var w = readPort(webPortEl, _t('web.config.field.web_port'));
    if (p !== undefined && w !== undefined && p === w) {
      throw new Error(_t('web.config.err.ports_same'));
    }
    if (p !== undefined) data.port = p;
    if (w !== undefined) data.web_port = w;

    var transport = transportSel.value;
    if (transport) data.transport = transport;
    var socketPath = (socketEl.value || '').trim();
    if (socketPath && transport !== 'tcp') data.socket_path = socketPath;

    if (editorMode.value === 'custom') {
      var cmd = (editorCommand.value || '').trim();
      if (!cmd) throw new Error(_t('web.config.err.editor_empty'));
      data.editor = editorValueFromText(cmd);
    }
    var imageEditors = imageEditorsValue();
    if (imageEditors) data.image_editors = imageEditors;
    var aliases = aliasesValue();
    if (aliases) data.alias = aliases;
    var appearance = apReadForm();
    if (Object.keys(appearance).length) data.appearance = appearance;
    return data;
  }

  function configTextFromForm() {
    return JSON.stringify(buildConfig(), null, 2) + '\n';
  }

  function syncRawFromFormQuiet() {
    if (state.rawDirty) return;
    try {
      rawEditor.value = configTextFromForm();
    } catch (e) {}
  }

  function populateForm(data) {
    state.baseData = data || {};
    state.editorOriginal = data ? data.editor : null;
    state.editorInitialText = editorTextFromValue(state.editorOriginal);
    state.imageEditorsOriginal = data ? data.image_editors : undefined;
    renderImageEditors(state.imageEditorsOriginal);
    var mergedAliases = extractAliasesFromData(data);
    state.aliasesOriginal = Object.keys(mergedAliases).length ? mergedAliases : undefined;
    renderAliases(state.aliasesOriginal);
    apFillForm(data ? data.appearance : {});

    var rawLang = String((data && data.language) || '').trim().toLowerCase();
    if (rawLang.indexOf('zh') === 0) languageSel.value = 'zh';
    else if (rawLang.indexOf('en') === 0) languageSel.value = 'en';
    else languageSel.value = 'auto';
    updateDefaultOptions(data.default_project || '');
    maxWindowsEl.value = (data.max_windows !== undefined && data.max_windows !== null) ? data.max_windows : '';
    portEl.value = (data.port !== undefined && data.port !== null) ? data.port : '';
    webPortEl.value = (data.web_port !== undefined && data.web_port !== null) ? data.web_port : '';
    transportSel.value = data.transport || '';
    socketEl.value = data.socket_path || '';
    editorCommand.value = state.editorInitialText;
    editorMode.value = (data.editor === undefined || data.editor === null || data.editor === '')
      ? 'default' : 'custom';
    toggleEditorCustom();
    socketEl.disabled = transportSel.value === 'tcp';
  }

  document.getElementById('image-editors-add').addEventListener('click', function () {
    var empty = Array.prototype.filter.call(imageEditorsEl.querySelectorAll('.kv-row'), function (r) {
      return !r.querySelector('.kv-key').value && !r.querySelector('.kv-val').value;
    })[0];
    var row = empty;
    if (!row) row = imageEditorsEl.appendChild(imageEditorsRow('', ''));
    row.querySelector('.kv-key').focus();
    imageEditorsEl.dispatchEvent(new Event('input', {bubbles: true}));
  });

  document.getElementById('aliases-add').addEventListener('click', function () {
    var emptyHint = aliasesEl.querySelector('.kv-empty');
    if (emptyHint) emptyHint.parentNode.removeChild(emptyHint);
    var row = aliasesEl.appendChild(aliasesRow('', ''));
    row.querySelector('.kv-key').focus();
    aliasesEl.dispatchEvent(new Event('input', {bubbles: true}));
  });

  document.getElementById('config-reload-apply').addEventListener('click', function () {
    setStatus(_t('web.config.msg.applying'), 'info');
    fetch('/api/config_reload', {method: 'POST'})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.ok) throw new Error(d.error || _t('web.config.msg.apply_failed'));
        if (window.NmI18n && d.language) {
          window.NmI18n.setLanguage(d.language);
        }
        clearMessages();
        (d.notes || []).forEach(function (n) { addMessage(n, 'info'); });
        if (d.pending && d.pending.length) {
          addMessage(_t('web.config.msg.net_restart', {fields: d.pending.map(fieldLabel).join(_t('web.config.sep'))}), 'info');
        }
        if (!d.applied.length && !d.pending.length) addMessage(_t('web.config.msg.apply_no_change'), 'info');
        setStatus(_t('web.config.msg.applied_ok'), 'ok');
        return fetch('/api/config_file', {cache: 'no-store'}).then(function (r) { return r.json(); });
      })
      .then(function (d) {
        if (d && d.ok) {
          state.baseSha = d.sha256 || state.baseSha;
          rawEditor.value = d.text || '';
          populateForm(JSON.parse(d.text || '{}'));
          state.formDirty = false;
          state.rawDirty = false;
          refreshDirtyLabel();
        }
      })
      .catch(function (e) { setStatus(e && e.message ? e.message : _t('web.config.msg.apply_failed'), 'error'); });
  });

  function toggleEditorCustom() {
    editorCustomWrap.style.display = editorMode.value === 'custom' ? '' : 'none';
  }

  function setSavingState() {
    formSaveBtn.disabled = state.saving;
    rawSaveBtn.disabled = state.saving;
  }

  function sendSave(text, force) {
    return fetch('/api/config_file', {
      method: 'POST',
      headers: {'Content-Type': 'application/json; charset=utf-8'},
      body: JSON.stringify({text: text, base_sha256: state.baseSha, force: !!force})
    }).then(function (r) {
      return r.json().then(function (d) { return {status: r.status, data: d}; });
    });
  }

  function saveText(text, onSuccess) {
    if (state.saving) return;
    state.saving = true;
    setSavingState();
    setStatus(_t('web.config.msg.saving'), '');
    sendSave(text, false)
      .then(function (res) {
        var d = res.data || {};
        if (!d.ok && d.conflict) {
          if (window.confirm(_t('web.config.msg.conflict_confirm'))) {
            return sendSave(text, true);
          }
          return res;
        }
        return res;
      })
      .then(function (res) {
        var d = res.data || {};
        if (!d.ok) throw new Error(d.error || _t('web.config.msg.save_failed'));
        if (window.NmI18n && d.language) {
          window.NmI18n.setLanguage(d.language);
        }
        state.baseSha = d.sha256 || state.baseSha;
        renderRuntime(d.runtime || {});
        renderMessages(d);
        renderPending(d);
        onSuccess(d);
        var needRestart = !!(d.pending_fields && d.pending_fields.length);
        var bits = [];
        if (needRestart) bits.push(_t('web.config.msg.net_restart', {
          fields: d.pending_fields.map(fieldLabel).join(_t('web.config.sep'))
        }));
        setStatus(d.changed ? _t('web.config.msg.saved_ok', {extra: bits.join(_t('web.config.semi'))}).trim() : _t('web.config.msg.no_change'), 'ok');
      })
      .catch(function (e) {
        setStatus(e && e.message ? e.message : _t('web.config.msg.save_failed'), 'error');
      })
      .then(function () {
        state.saving = false;
        setSavingState();
      }, function () {
        state.saving = false;
        setSavingState();
      });
  }

  function saveForm() {
    if (state.rawDirty && !window.confirm(_t('web.config.msg.raw_overwrite_confirm'))) return;
    var data;
    try {
      data = buildConfig();
    } catch (e) {
      setStatus(e.message || _t('web.config.msg.form_invalid'), 'error');
      return;
    }
    var text = JSON.stringify(data, null, 2) + '\n';
    saveText(text, function (d) {
      state.baseData = data;
      state.editorOriginal = data.editor;
      state.editorInitialText = editorTextFromValue(data.editor);
      state.imageEditorsOriginal = data.image_editors;
      renderImageEditors(data.image_editors);
      state.aliasesOriginal = data.alias;
      renderAliases(data.alias);
      state.formDirty = false;
      state.rawDirty = false;
      rawEditor.value = text;
      refreshDirtyLabel();
    });
  }

  function saveRaw() {
    if (state.formDirty && !window.confirm(_t('web.config.msg.form_overwrite_confirm'))) return;
    var data;
    try {
      data = JSON.parse(rawEditor.value);
    } catch (e) {
      setStatus(_t('web.config.msg.json_err', {err: e && e.message ? e.message : _t('web.config.msg.parse_failed')}), 'error');
      return;
    }
    if (data === null || Array.isArray(data) || typeof data !== 'object') {
      setStatus(_t('web.config.msg.top_obj'), 'error');
      return;
    }
    var text = rawEditor.value;
    saveText(text, function (d) {
      formSaveBtn.disabled = false;
      populateForm(data);
      state.formDirty = false;
      state.rawDirty = false;
      refreshDirtyLabel();
    });
  }

  function load(source) {
    if (isDirty() && !window.confirm(_t('web.config.msg.reload_dirty_confirm'))) return;
    setStatus(_t('web.config.loading'), '');
    clearMessages();
    var url = '/api/config_file' + (source === 'backup' ? '?source=backup' : '');
    fetch(url, {cache: 'no-store'})
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.ok) throw new Error(d.error || _t('web.config.msg.load_failed'));
        renderPending(d);
        if (source === 'backup' && !d.exists) {
          setStatus(_t('web.config.msg.no_backup'), 'error');
          return;
        }
        pathEl.textContent = d.path || '';
        renderRuntime(d.runtime || {});
        rawEditor.value = d.text || '';
        if (source === 'backup') {
          advanced.open = true;
          state.formDirty = false;
          state.rawDirty = true;
          refreshDirtyLabel();
          setStatus(_t('web.config.msg.backup_loaded'), '');
          return;
        }
        state.baseSha = d.sha256 || null;
        var data;
        try {
          data = JSON.parse(d.text || '{}');
        } catch (e) {
          formSaveBtn.disabled = true;
          state.baseData = {};
          state.formDirty = false;
          state.rawDirty = true;
          advanced.open = true;
          refreshDirtyLabel();
          setStatus(_t('web.config.msg.bad_json_fix'), 'error');
          return;
        }
        if (data === null || Array.isArray(data) || typeof data !== 'object') {
          formSaveBtn.disabled = true;
          state.baseData = {};
          state.formDirty = false;
          state.rawDirty = true;
          advanced.open = true;
          refreshDirtyLabel();
          setStatus(_t('web.config.msg.top_obj_fix'), 'error');
          return;
        }
        formSaveBtn.disabled = false;
        populateForm(data);
        state.formDirty = false;
        state.rawDirty = false;
        refreshDirtyLabel();
        setStatus(_t('web.config.toolbar.loaded'), 'ok');
      })
      .catch(function (e) {
        setStatus(e && e.message ? e.message : _t('web.config.msg.load_failed'), 'error');
      });
  }

  [maxWindowsEl, portEl, webPortEl, transportSel, socketEl, editorMode, editorCommand, imageEditorsEl, aliasesEl].forEach(function (el) {
    el.addEventListener('input', function () {
      state.formDirty = true;
      refreshDirtyLabel();
      syncRawFromFormQuiet();
    });
    el.addEventListener('change', function () {
      state.formDirty = true;
      refreshDirtyLabel();
      if (el === transportSel) {
        socketEl.disabled = transportSel.value === 'tcp';
      }
    });
  });
  languageSel.addEventListener('change', function () {
    state.formDirty = true;
    refreshDirtyLabel();
    syncRawFromFormQuiet();
  });
  defaultSel.addEventListener('change', function () {
    state.formDirty = true;
    refreshDirtyLabel();
    syncRawFromFormQuiet();
  });
  editorMode.addEventListener('change', function () {
    toggleEditorCustom();
    state.formDirty = true;
    refreshDirtyLabel();
    syncRawFromFormQuiet();
  });
  formSaveBtn.addEventListener('click', saveForm);
  formReloadBtn.addEventListener('click', function () { load('config'); });
  rawSaveBtn.addEventListener('click', saveRaw);
  rawReloadBtn.addEventListener('click', function () { load('config'); });
  rawBackupBtn.addEventListener('click', function () { load('backup'); });
  rawFormatBtn.addEventListener('click', function () {
    var data;
    try {
      data = JSON.parse(rawEditor.value);
    } catch (e) {
      setStatus(_t('web.config.msg.json_err', {err: e && e.message ? e.message : _t('web.config.msg.parse_failed')}), 'error');
      return;
    }
    if (data === null || Array.isArray(data) || typeof data !== 'object') {
      setStatus(_t('web.config.msg.top_obj'), 'error');
      return;
    }
    rawEditor.value = JSON.stringify(data, null, 2) + '\n';
    state.rawDirty = true;
    refreshDirtyLabel();
    setStatus(_t('web.config.msg.formatted'), '');
  });
  rawEditor.addEventListener('input', function () {
    state.rawDirty = true;
    refreshDirtyLabel();
  });
  advanced.addEventListener('toggle', function () {
    if (advanced.open && state.formDirty && !state.rawDirty) {
      syncRawFromFormQuiet();
    }
  });
  window.addEventListener('beforeunload', function (e) {
    if (!isDirty()) return;
    e.preventDefault();
    e.returnValue = '';
  });
  // A saved config change may only exist on disk; refresh when the browser
  // restores this page from the back/forward cache.
  window.addEventListener('pageshow', function (e) {
    if (e.persisted) load('config');
  });

  if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
    window.NmI18n.onChange(function () {
      document.title = _t('web.config.page_title');
  var apHeading = document.querySelector('#ap-card > h2');
  if (apHeading) {
    apHeading.setAttribute('data-i18n', 'web.config.card.appearance');
    apHeading.textContent = _t('web.config.card.appearance');
  }
      refreshDirtyLabel();
      updateDefaultOptions();
      rebuildFontSelects();
      apRefreshOutputs();
      renderAliasesEmptyIfNeeded();
      if (state.lastRuntime !== null) renderRuntime(state.lastRuntime);
      if (state.lastPending !== null) renderPending(state.lastPending);
    });
  }

  load('config');
})();
</script>
</body>
</html>
"""
