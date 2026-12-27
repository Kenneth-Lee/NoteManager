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
    },
    /* Stale banner */
    'web.stale.rebuild_now': { zh: '立即重建', en: 'Rebuild now' },
    'web.stale.refresh': { zh: '刷新页面', en: 'Refresh page' },
    'web.stale.rebuilding': { zh: '重建中…', en: 'Rebuilding…' },
    'web.stale.failed': { zh: '重建失败，请查看 daemon 日志', en: 'Rebuild failed; check daemon logs' },
    'web.stale.request_failed': { zh: '重建请求失败', en: 'Rebuild request failed' },
    /* Console / JS */
    'web.console.err_prefix': { zh: '错误: ', en: 'Error: ' },
    'web.console.add.empty_status': { zh: '请输入目录绝对路径。', en: 'Please enter an absolute directory path.' },
    'web.console.add.empty_toast': { zh: '请输入目录路径', en: 'Please enter a directory path' },
    'web.console.add.working': { zh: '正在添加并构建目录，首次构建可能需要一些时间…', en: 'Adding and building directory; initial build may take a moment…' },
    'web.console.add.failed': { zh: '添加失败', en: 'Failed to add directory' },
    'web.console.add.progress_err': { zh: '读取添加进度失败', en: 'Failed to read build progress' },
    'web.console.add.done': { zh: '添加完成', en: 'Directory added' },
    'web.console.logs.read_failed': { zh: '读取日志失败', en: 'Failed to load logs' },
    'web.console.logs.empty': { zh: '(暂无日志)', en: '(No logs yet)' },
    'web.console.logs.failed_prefix': { zh: '读取失败: ', en: 'Failed to load: ' },
    'web.console.remove.confirm': { zh: '确定移除 {dir}？', en: 'Stop watching {dir}?' },
    'web.console.rebuilding_toast': { zh: '正在重建...', en: 'Rebuilding…' },
    'web.console.export.busy_btn': { zh: '导出中…', en: 'Exporting…' },
    'web.console.export.btn': { zh: '导出ZIP', en: 'Export ZIP' },
    'web.console.export.preparing': { zh: '正在导出：准备文件…', en: 'Exporting: preparing files…' },
    'web.console.export.progress': { zh: '正在导出：{msg}…', en: 'Exporting: {msg}…' },
    'web.console.export.preparing_short': { zh: '准备中', en: 'preparing' },
    'web.console.export.failed': { zh: '导出失败', en: 'Export failed' },
    'web.console.export.started': { zh: '已开始下载', en: 'Download started' },
    'web.console.projects.empty': { zh: '暂无监控目录', en: 'No watched directories yet' },
    'web.console.projects.status_summary': {
      zh: '{files} 文件, {refs} 交叉引用, {dtags} 文档标记, {indices} 索引, {last}',
      en: '{files} files, {refs} refs, {dtags} doc tags, {indices} index terms, {last}'
    },
    'web.console.projects.default_badge': { zh: '默认', en: 'Default' },
    'web.console.projects.btn_rebuild': { zh: '重建', en: 'Rebuild' },
    'web.console.projects.btn_export': { zh: '导出ZIP', en: 'Export ZIP' },
    'web.console.projects.btn_default': { zh: '默认', en: 'Set Default' },
    'web.console.projects.btn_remove': { zh: '移除', en: 'Remove' },
    /* Temp index /temp/ JS */
    'web.temp.act_missing': { zh: '清理源文件不存在的临时记录', en: 'Clean temporary records whose source files no longer exist' },
    'web.temp.act_all': { zh: '清空全部临时记录', en: 'Clear all temporary page records' },
    'web.temp.act_one': { zh: '删除这条临时记录', en: 'Delete this temporary page record' },
    'web.temp.confirm_body': {
      zh: '{action}？\n\n只删除临时页面记录，不删除源文件；正在打开的临时页面会跳过。',
      en: '{action}?\n\nOnly temporary HTML records are removed (source files are never touched); currently open pages are skipped.'
    },
    'web.temp.clean_failed': { zh: '清理失败：{err}', en: 'Cleanup failed: {err}' },
    'web.temp.unknown_err': { zh: '未知错误', en: 'Unknown error' },
    'web.temp.deleted_summary': { zh: '已删除 {count} 条临时记录', en: 'Deleted {count} temporary record(s)' },
    'web.temp.skipped_open': { zh: '；跳过 {count} 条正在打开的记录', en: '; skipped {count} currently open record(s)' },
    /* Config Editor /config HTML & JS */
    'web.config.page_title': { zh: '配置文件编辑器 - NoteManager', en: 'Config Editor - NoteManager' },
    'web.config.sep': { zh: '、', en: ', ' },
    'web.config.semi': { zh: '；', en: '; ' },
    'web.config.heading': { zh: '配置文件编辑器', en: 'Config Editor' },
    'web.config.back_console': { zh: '返回控制台', en: 'Back to Console' },
    'web.config.loading': { zh: '加载中…', en: 'Loading…' },
    'web.config.card.project_window': { zh: '工程与窗口', en: 'General & Windows' },
    'web.config.default_project.label': { zh: '默认工程', en: 'Default Project' },
    'web.config.default_project.unset': { zh: '(未设置)', en: '(Not set)' },
    'web.config.default_project.unlisted': { zh: '{dir}（不在目录列表中）', en: '{dir} (not in watched list)' },
    'web.config.max_windows.label': { zh: '窗口数上限', en: 'Max Windows' },
    'web.config.max_windows.placeholder': { zh: '默认 6', en: 'Default 6' },
    'web.config.max_windows.hint': {
      zh: 'nmr view / search 的 --new 与兜底开新窗口时，可计数的窗口（自动命名的笔记页、临时页）达到上限就复用最旧的窗口；帮助、控制台、首页和自己起名的窗口不计入。0 表示不限。',
      en: 'When nmr view / search --new opens an auto-named note or temp window and countable windows reach this limit, the oldest clean window is reused; help, console, project home, and named windows are excluded. 0 means unlimited.'
    },
    'web.config.card.aliases': { zh: '命令别名', en: 'Command Aliases' },
    'web.config.aliases.label': { zh: '简称与展开子命令', en: 'Short Name & Subcommand Expansion' },
    'web.config.aliases.label_note': {
      zh: '（对应 config.json 中的 "alias" 字段，保存后立即生效）',
      en: '(maps to "alias" in config.json; takes effect immediately after saving)'
    },
    'web.config.aliases.add_btn': { zh: '添加别名', en: 'Add Alias' },
    'web.config.aliases.hint': {
      zh: '仿 Git [alias]：把常用子命令与选项组合定义为简写（终端 nmr <别名> … 与页面 :nmr <别名> … 通用）。例如简称填 tv、展开命令填 view --new tmp 并点页面底部保存，或直接在 config.json 写 "alias": {"tv": "view --new tmp"}，之后执行 nmr tv README.md 即展开为 nmr view --new tmp README.md。不能覆盖内置命令，不支持外部 shell。',
      en: 'Git-style [alias]: define short subcommand prefixes (usable in both terminal `nmr <alias> …` and WebUI `:nmr <alias> …`). For example, map `tv` to `view --new tmp` and click Save below so `nmr tv README.md` expands to `nmr view --new tmp README.md`. Built-in commands cannot be overridden and external `!` shell commands are disallowed.'
    },
    'web.config.aliases.empty': {
      zh: '当前未配置命令别名。点击下方“添加别名”新增，或在 config.json 中编写 "alias": {"tv": "view --new tmp"}。',
      en: 'No command aliases configured. Click "Add Alias" below, or add `"alias": {"tv": "view --new tmp"}` in config.json.'
    },
    'web.config.aliases.key_ph': { zh: '简称（如 tv）', en: 'Alias (e.g. tv)' },
    'web.config.aliases.val_ph': { zh: '展开子命令（如 view --new tmp）', en: 'Subcommand (e.g. view --new tmp)' },
    'web.config.row_del_title': { zh: '删除这一行', en: 'Delete this row' },
    'web.config.card.network': { zh: '网络', en: 'Network' },
    'web.config.network.hint': {
      zh: '仅作为重启后的默认配置；当前运行值见上方“运行”，由启动命令决定。重启用 nmr start --restart（显式传入的 --port / --web-port 优先于这里）。',
      en: 'Used as default startup settings on next launch; current active values are shown in the runtime bar above. Run `nmr start --restart` to apply (explicit CLI `--port` / `--web-port` flags take precedence).'
    },
    'web.config.port.label': { zh: 'TCP 端口', en: 'TCP Port' },
    'web.config.port.placeholder': { zh: '默认 19832', en: 'Default 19832' },
    'web.config.web_port.label': { zh: 'Web 端口', en: 'Web Port' },
    'web.config.web_port.placeholder': { zh: '默认 19833', en: 'Default 19833' },
    'web.config.transport.label': { zh: '传输方式', en: 'Transport' },
    'web.config.transport.default_opt': { zh: '默认（POSIX unix / Windows tcp）', en: 'Default (POSIX unix / Windows tcp)' },
    'web.config.socket.label': { zh: 'Socket 路径', en: 'Socket Path' },
    'web.config.socket.hint': { zh: 'transport=unix 时使用；transport=tcp 时忽略。', en: 'Used when transport=unix; ignored when transport=tcp.' },
    'web.config.card.editor': { zh: '外部编辑器', en: 'External Editors' },
    'web.config.editor.mode_label': { zh: '模式', en: 'Mode' },
    'web.config.editor.mode_default': { zh: '默认（gvim / MacVim）', en: 'Default (gvim / MacVim)' },
    'web.config.editor.mode_custom': { zh: '自定义命令', en: 'Custom command' },
    'web.config.editor.cmd_label': { zh: '命令', en: 'Command' },
    'web.config.editor.cmd_hint': { zh: '支持 {file} / {dir}；直接以 argv 执行，不经过 shell。', en: 'Supports {file} / {dir} placeholders; executed directly as argv without a shell.' },
    'web.config.image_editors.heading': { zh: '图片 / 资源文件', en: 'Images & Assets' },
    'web.config.image_editors.label': { zh: '按扩展名选择编辑器', en: 'Editor by File Extension' },
    'web.config.image_editors.add_btn': { zh: '添加一行', en: 'Add Row' },
    'web.config.image_editors.hint': {
      zh: '渲染页图片悬浮按钮「编辑」按文件扩展名查这里；先试完整后缀（.drawio.svg）再试普通后缀（.svg）。没写的格式用系统默认程序打开。命令写法同上（{file} / {dir}）。',
      en: "Used by the 'Edit' hover action on rendered images; checks compound suffix (.drawio.svg) before simple suffix (.svg), falling back to the OS default app. Supports {file} / {dir}."
    },
    'web.config.card.appearance': { zh: '外观', en: 'Appearance' },
    'web.config.appearance.hint': {
      zh: '全局一份，保存后立即生效（所有打开的页面同步变化，不用重建）。右侧示例随改动实时变化；恢复默认 把所有项清回内置值。标题按正文字号比例缩放，界面外壳（侧栏、按钮）不随之变化。',
      en: 'Global typography & theme settings; saving applies immediately to all open pages without rebuilding. Drag controls to live-preview on the right; Reset restores built-in defaults.'
    },
    'web.config.ap.theme': { zh: '页面主题', en: 'Page Theme' },
    'web.config.ap.theme_default': { zh: '跟工程设置（默认）', en: 'Follow project setting (default)' },
    'web.config.ap.theme_modern': { zh: '现代', en: 'Modern' },
    'web.config.ap.theme_paper': { zh: '纸面', en: 'Paper' },
    'web.config.ap.theme_hint': {
      zh: '工程的 .nmrui.json 里的 render_theme 仍可按工程指定；这里设了就全局覆盖。',
      en: 'Projects can still set `render_theme` in `.nmrui.json`; setting a theme here overrides it globally.'
    },
    'web.config.ap.font_size': { zh: '正文字号', en: 'Body Font Size' },
    'web.config.ap.line_height': { zh: '行高', en: 'Line Height' },
    'web.config.ap.font_family': { zh: '正文字体', en: 'Body Font' },
    'web.config.ap.font_installed_note': { zh: '（只列出本机已安装的）', en: '(installed local fonts only)' },
    'web.config.ap.font_custom_ph': { zh: '字体串，如 "Source Han Sans", sans-serif', en: 'Font stack, e.g. "Inter", sans-serif' },
    'web.config.ap.content_width': { zh: '正文宽度', en: 'Content Width' },
    'web.config.ap.content_width_limit': { zh: '限制宽度并居中（不勾选 = 铺满）', en: 'Constrain width and center (unchecked = full width)' },
    'web.config.ap.width_centered': { zh: '{w} px 居中', en: '{w} px centered' },
    'web.config.ap.width_full': { zh: '铺满', en: 'Full width' },
    'web.config.ap.code_family': { zh: '代码字体', en: 'Code Font' },
    'web.config.ap.code_custom_ph': { zh: '自定义字体串', en: 'Custom font stack' },
    'web.config.ap.code_size': { zh: '代码字号', en: 'Code Font Size' },
    'web.config.ap.editor_size': { zh: '源码编辑器字号', en: 'Source Editor Font Size' },
    'web.config.ap.bg_color': { zh: '页面背景色', en: 'Page Background Color' },
    'web.config.ap.follow_theme': { zh: '跟主题', en: 'Follow theme' },
    'web.config.ap.bg_pattern': { zh: '背景纹理', en: 'Background Pattern' },
    'web.config.ap.pattern_none': { zh: '无', en: 'None' },
    'web.config.ap.pattern_dots': { zh: '点阵', en: 'Dots' },
    'web.config.ap.pattern_grid': { zh: '网格', en: 'Grid' },
    'web.config.ap.pattern_lines': { zh: '横线', en: 'Lines' },
    'web.config.ap.pattern_paper': { zh: '纸面', en: 'Paper grain' },
    'web.config.ap.bg_image': { zh: '背景图片（可选，叠在纹理之上）', en: 'Background Image (optional, layered above pattern)' },
    'web.config.ap.clear_btn': { zh: '清除', en: 'Clear' },
    'web.config.ap.bg_opacity': { zh: '背景透明度', en: 'Background Opacity' },
    'web.config.ap.text_color': { zh: '正文文字色', en: 'Body Text Color' },
    'web.config.ap.reset_btn': { zh: '恢复默认', en: 'Reset to Defaults' },
    'web.config.ap.preview_title': { zh: '外观示例', en: 'Appearance Preview' },
    'web.config.ap.preview_tip': {
      zh: '示例由真实渲染管线生成（标题、段落、列表、代码、表格、公式）。拖动左侧控件即时预览，保存才写入配置。',
      en: 'Generated via the real rendering pipeline (headings, text, lists, code, tables, math). Adjust controls for instant preview; click Save to persist.'
    },
    'web.config.ap.font_sans_default': { zh: '系统无衬线（默认）', en: 'System Sans-Serif (default)' },
    'web.config.ap.font_serif': { zh: '系统衬线', en: 'System Serif' },
    'web.config.ap.font_mono': { zh: '等宽', en: 'Monospace' },
    'web.config.ap.font_mono_default': { zh: '系统等宽（默认）', en: 'System Monospace (default)' },
    'web.config.ap.font_sans': { zh: '无衬线', en: 'Sans-Serif' },
    'web.config.ap.font_installed_grp': { zh: '本机已安装', en: 'Installed on This Device' },
    'web.config.ap.font_custom_opt': { zh: '自定义…', en: 'Custom…' },
    'web.config.ap.bg_using_img': {
      zh: '已使用上传的图片（保存后生效；换一张直接再选文件）。',
      en: 'Using uploaded image (click Save to persist; choose another file to replace).'
    },
    'web.config.ap.bg_no_img': {
      zh: '未使用图片。选一张 png/jpg/webp/gif（≤8 MB）会立刻上传并预览。',
      en: 'No image selected. Choose a png/jpg/webp/gif (≤8 MB) to upload and preview.'
    },
    'web.config.ap.uploading': { zh: '正在上传…', en: 'Uploading…' },
    'web.config.ap.upload_failed': { zh: '上传失败：{err}', en: 'Upload failed: {err}' },
    'web.config.ap.reset_msg': { zh: '外观已恢复默认值（尚未保存）。', en: 'Appearance reset to defaults (not saved yet).' },
    'web.config.toolbar.save': { zh: '保存', en: 'Save' },
    'web.config.toolbar.reload': { zh: '从文件重新加载', en: 'Reload from File' },
    'web.config.toolbar.apply': { zh: '应用配置文件（reload）', en: 'Apply Config File (reload)' },
    'web.config.toolbar.apply_title': {
      zh: '重读配置文件并套用到运行中的 daemon（等同 nmr reload）',
      en: 'Re-read config.json and apply live settings to running daemon (same as nmr reload)'
    },
    'web.config.toolbar.loaded': { zh: '已加载', en: 'Loaded' },
    'web.config.toolbar.saved': { zh: '已保存', en: 'Saved' },
    'web.config.toolbar.dirty': { zh: '有未保存修改（点击左侧“保存”写入 config.json）', en: 'Unsaved changes (click "Save" to write config.json)' },
    'web.config.raw.summary': { zh: '高级：原始 JSON', en: 'Advanced: Raw JSON' },
    'web.config.raw.hint': {
      zh: '表单保存时会保留未知字段。原始 JSON 与表单不会实时双向同步；如需直接编辑完整文件，可在这里修改并保存。',
      en: 'Saving the form preserves unknown keys. Raw JSON and form controls do not two-way sync while typing; edit and save here when modifying the raw file directly.'
    },
    'web.config.raw.save': { zh: '保存原始 JSON', en: 'Save Raw JSON' },
    'web.config.raw.reload': { zh: '重新加载', en: 'Reload' },
    'web.config.raw.format': { zh: '格式化', en: 'Format JSON' },
    'web.config.raw.backup': { zh: '加载上一版', en: 'Load Previous Backup' },
    'web.config.msg.pending_err': {
      zh: '配置文件无法解析：{err}；请修复后再重启。',
      en: 'Failed to parse config file: {err}; fix it before restarting.'
    },
    'web.config.msg.pending_fields': {
      zh: '网络参数由启动命令决定，与配置文件不同：{fields}。要让配置文件的值生效，执行 nmr start --restart。',
      en: 'Network parameters come from the launch command and differ from config.json: {fields}. Run `nmr start --restart` to apply them.'
    },
    'web.config.msg.runtime_na': { zh: '运行时信息不可用', en: 'Runtime info unavailable' },
    'web.config.msg.restart_info': {
      zh: '重启 daemon 后生效：{fields}（nmr start --restart）',
      en: 'Takes effect after daemon restart: {fields} (`nmr start --restart`)'
    },
    'web.config.msg.web_port_changed': {
      zh: 'Web 端口已改为 {port}；重启后请访问：',
      en: 'Web port changed to {port}; after restart visit: '
    },
    'web.config.msg.applying': { zh: '正在应用配置文件…', en: 'Applying config file…' },
    'web.config.msg.apply_failed': { zh: '应用失败', en: 'Failed to apply config' },
    'web.config.msg.apply_no_change': { zh: '已应用，没有变化。', en: 'Applied (no changes).' },
    'web.config.msg.applied_ok': { zh: '已应用配置文件。', en: 'Config file applied.' },
    'web.config.msg.saving': { zh: '保存中…', en: 'Saving…' },
    'web.config.msg.conflict_confirm': { zh: '配置文件已被外部修改，是否用当前内容覆盖？', en: 'config.json was modified externally. Overwrite with current changes?' },
    'web.config.msg.save_failed': { zh: '保存失败', en: 'Save failed' },
    'web.config.msg.saved_ok': { zh: '已保存。{extra}', en: 'Saved. {extra}' },
    'web.config.msg.no_change': { zh: '内容没有变化。', en: 'No changes to save.' },
    'web.config.msg.raw_overwrite_confirm': { zh: '原始 JSON 有未保存修改，保存表单会覆盖它，继续？', en: 'Raw JSON has unsaved edits; saving the form will overwrite them. Continue?' },
    'web.config.msg.form_overwrite_confirm': { zh: '表单有未保存修改，保存原始 JSON 会覆盖表单内容，继续？', en: 'Form has unsaved edits; saving Raw JSON will overwrite them. Continue?' },
    'web.config.msg.reload_dirty_confirm': { zh: '有未保存修改，确定重新加载？', en: 'Discard unsaved changes and reload?' },
    'web.config.msg.no_backup': { zh: '没有可用的上一版备份', en: 'No previous backup file available' },
    'web.config.msg.backup_loaded': { zh: '已加载上一版内容（尚未保存）', en: 'Previous backup loaded into Raw JSON (not saved yet)' },
    'web.config.msg.bad_json_fix': { zh: '配置 JSON 无效，请使用高级原始 JSON 修复', en: 'Invalid JSON in config.json; please repair it under Advanced: Raw JSON' },
    'web.config.msg.top_obj_fix': { zh: '配置文件顶层必须是 JSON 对象，请使用高级原始 JSON 修复', en: 'Top-level value must be a JSON object; please repair under Advanced: Raw JSON' },
    'web.config.msg.json_err': { zh: 'JSON 错误：{err}', en: 'JSON error: {err}' },
    'web.config.msg.top_obj': { zh: '顶层必须是 JSON 对象', en: 'Top-level value must be a JSON object' },
    'web.config.msg.formatted': { zh: '已格式化（尚未保存）', en: 'Formatted (not saved yet)' },
    'web.config.msg.net_restart': { zh: '网络参数重启后生效：{fields}', en: 'Network parameters take effect after restart: {fields}' },
    'web.config.msg.form_invalid': { zh: '表单内容无效', en: 'Invalid form values' },
    'web.config.msg.parse_failed': { zh: '无法解析', en: 'parse error' },
    'web.config.msg.load_failed': { zh: '加载失败', en: 'Failed to load config' },
    'web.config.err.img_ext_empty': { zh: '图片编辑器：扩展名不能为空', en: 'Image editors: file extension cannot be empty' },
    'web.config.err.img_cmd_empty': { zh: '图片编辑器 {ext}：命令不能为空', en: 'Image editor {ext}: command cannot be empty' },
    'web.config.err.alias_name_empty': { zh: '命令别名：简称不能为空', en: 'Command aliases: alias name cannot be empty' },
    'web.config.err.alias_name_invalid': {
      zh: '命令别名 {name}：名称只能包含字母、数字、点、下划线或连字符，且以字母或数字开头',
      en: 'Command alias {name}: name may only contain letters, digits, dots, underscores, or hyphens, starting with a letter or digit'
    },
    'web.config.err.alias_cmd_empty': { zh: '命令别名 {name}：展开子命令不能为空', en: 'Command alias {name}: subcommand expansion cannot be empty' },
    'web.config.err.alias_dup': { zh: '命令别名 {name} 重复定义', en: 'Duplicate command alias: {name}' },
    'web.config.err.port_range': { zh: '{label} 必须是 1–65535 的整数', en: '{label} must be an integer between 1 and 65535' },
    'web.config.err.ports_same': { zh: 'TCP 端口与 Web 端口不能相同', en: 'TCP port and Web port cannot be identical' },
    'web.config.err.max_windows': { zh: '窗口数上限必须是非负整数（0 表示不限）', en: 'Max windows must be a non-negative integer (0 = unlimited)' },
    'web.config.err.editor_empty': { zh: '自定义编辑器命令不能为空', en: 'Custom editor command cannot be empty' },
    'web.config.field.port': { zh: 'TCP 端口', en: 'TCP Port' },
    'web.config.field.web_port': { zh: 'Web 端口', en: 'Web Port' },
    'web.config.field.transport': { zh: '传输方式', en: 'Transport' },
    'web.config.field.socket_path': { zh: 'Socket 路径', en: 'Socket Path' },
    'web.config.field.directories': { zh: '监控目录', en: 'Watched Directories' },
    'web.config.field.default_project': { zh: '默认工程', en: 'Default Project' },
    'web.config.field.editor': { zh: '外部编辑器', en: 'External Editor' },
    'web.config.field.image_editors': { zh: '图片/资源外部编辑器', en: 'Image / Asset Editors' },
    'web.config.field.language': { zh: '界面语言', en: 'UI Language' },
    'web.config.field.alias': { zh: '命令别名', en: 'Command Aliases' }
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
