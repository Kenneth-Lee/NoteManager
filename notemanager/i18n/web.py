"""Web server dynamic pages domain message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    # ---- Stale project banner ----
    "web.stale.title": {
        "zh": "页面可能已过期",
        "en": "Page may be out of date",
    },
    "web.stale.body": {
        "zh": "启动时检测到变化（{reason}），尚未自动重建。执行 <code>nmr rebuild</code>，或点击下方按钮立即重建；如果已经重建过，直接刷新本页即可。",
        "en": "Changes were detected at startup ({reason}) without automatic rebuild. Run <code>nmr rebuild</code> or click Rebuild now below; if already rebuilt, refresh this page.",
    },
    "web.stale.rebuild_now": {
        "zh": "立即重建",
        "en": "Rebuild now",
    },
    "web.stale.refresh": {
        "zh": "刷新页面",
        "en": "Refresh page",
    },
    "web.stale.rebuilding": {
        "zh": "重建中…",
        "en": "Rebuilding…",
    },
    "web.stale.failed": {
        "zh": "重建失败，请查看 daemon 日志",
        "en": "Rebuild failed; check daemon logs",
    },
    "web.stale.request_failed": {
        "zh": "重建请求失败",
        "en": "Rebuild request failed",
    },
    # ---- Pending config banner (Console /) ----
    "web.pending.field.port": {
        "zh": "TCP 端口",
        "en": "TCP port",
    },
    "web.pending.field.web_port": {
        "zh": "Web 端口",
        "en": "Web port",
    },
    "web.pending.field.transport": {
        "zh": "传输方式",
        "en": "Transport",
    },
    "web.pending.field.socket_path": {
        "zh": "Socket 路径",
        "en": "Socket path",
    },
    "web.pending.default_val": {
        "zh": "（缺省）",
        "en": "(default)",
    },
    "web.pending.sep": {
        "zh": "、",
        "en": ", ",
    },
    "web.pending.parse_error": {
        "zh": '配置文件无法解析：{error}；请到 <a href="/config">配置文件编辑器</a> 修复。',
        "en": 'Failed to parse config file: {error}; fix it in the <a href="/config">Config Editor</a>.',
    },
    "web.pending.field_diff": {
        "zh": "{label}：当前运行 {running}，配置文件 {file}",
        "en": "{label}: running {running}, config {file}",
    },
    "web.pending.startup_diff": {
        "zh": "启动参数由启动命令决定，与配置文件不同（{details}）。要让配置文件的值生效，执行 <code>nmr start --restart</code>。",
        "en": "Startup parameters come from the launch command and differ from config.json ({details}). Run <code>nmr start --restart</code> to apply them.",
    },
    "web.pending.file_edited": {
        "zh": '配置文件被手工修改：<a href="#" onclick="return nmConfigReload(this)">应用即时项（nmr reload）</a>；监控目录与启动参数需重启（目录也可用控制台在线增减）。',
        "en": 'config.json was edited manually: <a href="#" onclick="return nmConfigReload(this)">Apply live settings (nmr reload)</a>; directories and startup parameters require restart (or manage directories online here).',
    },
    "web.pending.edit_link": {
        "zh": "查看/修改配置",
        "en": "View / Edit Config",
    },
    "web.pending.applied": {
        "zh": "已应用：",
        "en": "Applied: ",
    },
    "web.pending.no_change": {
        "zh": "无变化",
        "en": "no changes",
    },
    "web.pending.restart_needed": {
        "zh": "；重启后生效：",
        "en": "; restart required: ",
    },
    "web.pending.failed": {
        "zh": "失败：",
        "en": "Failed: ",
    },
    # ---- Console / ----
    "web.console.version_title": {
        "zh": "版本",
        "en": "Version",
    },
    "web.console.nav.help": {
        "zh": "帮助",
        "en": "Help",
    },
    "web.console.nav.history": {
        "zh": "版本历史",
        "en": "Release History",
    },
    "web.console.nav.history_href": {
        "zh": "/help/版本历史.html",
        "en": "/help/history.html",
    },
    "web.console.nav.temp": {
        "zh": "临时页面",
        "en": "Temp Pages",
    },
    "web.console.nav.config": {
        "zh": "配置文件",
        "en": "Config",
    },
    "web.console.nav.logs": {
        "zh": "日志",
        "en": "Logs",
    },
    "web.console.first_steps.title": {
        "zh": "第一次使用？三步开始",
        "en": "Getting Started in 3 Steps",
    },
    "web.console.first_steps.close_title": {
        "zh": "知道了，收起来（下次更新版本会再显示）",
        "en": "Dismiss (will show again after version upgrade)",
    },
    "web.console.first_steps.close_aria": {
        "zh": "关闭提示",
        "en": "Dismiss tip",
    },
    "web.console.first_steps.step1": {
        "zh": "在下面<b>添加目录</b>：放着你 rst / md / txt 笔记的文件夹，NoteManager 只监控它，不改你的文件。",
        "en": "<b>Add a directory</b> below: point to a folder containing your rst / md / txt notes; NoteManager watches it without altering your files.",
    },
    "web.console.first_steps.step2": {
        "zh": "在“监控目录”里点工程名进入：<b>Ctrl/⌘ K</b> 搜索、在侧边栏的目录树里点笔记即打开渲染页。",
        "en": "Click a project under Watched Directories: press <b>Ctrl/⌘ K</b> to search, or click any note in the sidebar tree to view it.",
    },
    "web.console.first_steps.step3": {
        "zh": '笔记页按 <code>:</code> 输入 <code>help</code>（或点右上角 <b>?</b>）随时查快捷键与命令；<a href="/help/index.html" target="nm-help" onclick="return nmOpenHelp(\'\')">先看帮助首页</a>。',
        "en": 'Press <code>:</code> and type <code>help</code> on any note page (or click <b>?</b> at top right) for shortcuts and commands; <a href="/help/index.html" target="nm-help" onclick="return nmOpenHelp(\'\')">open the Help home page</a>.',
    },
    "web.console.first_steps.step4": {
        "zh": "控制台也能按 <code>:</code> 打开命令行：<code>:nmr add ~/notes</code>、<code>:nmr remove ~/notes</code>、<code>:nmr rebuild</code>、<code>:help</code>（当前目录是用户主目录）。",
        "en": "Press <code>:</code> here in the console too: <code>:nmr add ~/notes</code>, <code>:nmr remove ~/notes</code>, <code>:nmr rebuild</code>, <code>:help</code> (working directory is your home folder).",
    },
    "web.console.add.heading": {
        "zh": "添加目录",
        "en": "Add Directory",
    },
    "web.console.add.placeholder": {
        "zh": "输入目录绝对路径，例如 D:\\Notes",
        "en": "Enter absolute directory path, e.g. /home/me/notes or D:\\Notes",
    },
    "web.console.add.btn": {
        "zh": "添加",
        "en": "Add",
    },
    "web.console.projects.heading": {
        "zh": "监控目录",
        "en": "Watched Directories",
    },
    "web.console.projects.col_name": {
        "zh": "名称",
        "en": "Name",
    },
    "web.console.projects.col_path": {
        "zh": "路径",
        "en": "Path",
    },
    "web.console.projects.col_status": {
        "zh": "状态",
        "en": "Status",
    },
    "web.console.projects.col_actions": {
        "zh": "操作",
        "en": "Actions",
    },
    "web.console.projects.empty": {
        "zh": "暂无监控目录",
        "en": "No watched directories yet",
    },
    "web.console.projects.status_read_err": {
        "zh": "无法读取状态",
        "en": "Unable to read status",
    },
    "web.console.projects.status_summary": {
        "zh": "{files} 文件, {refs} 交叉引用, {dtags} 文档标记, {indices} 索引, {last}",
        "en": "{files} files, {refs} refs, {dtags} doc tags, {indices} index terms, {last}",
    },
    "web.console.projects.stale_badge": {
        "zh": "需要重建",
        "en": "Needs rebuild",
    },
    "web.console.projects.default_badge": {
        "zh": "默认",
        "en": "Default",
    },
    "web.console.projects.btn_rebuild": {
        "zh": "重建",
        "en": "Rebuild",
    },
    "web.console.projects.btn_export": {
        "zh": "导出ZIP",
        "en": "Export ZIP",
    },
    "web.console.projects.btn_default": {
        "zh": "默认",
        "en": "Set Default",
    },
    "web.console.projects.btn_remove": {
        "zh": "移除",
        "en": "Remove",
    },
    "web.console.logs.title": {
        "zh": "诊断日志",
        "en": "Diagnostic Logs",
    },
    "web.console.logs.close": {
        "zh": "关闭",
        "en": "Close",
    },
    "web.console.logs.refresh": {
        "zh": "刷新",
        "en": "Refresh",
    },
    # ---- Temp pages index /temp/ ----
    "web.temp.page_title": {
        "zh": "临时页面 - NoteManager",
        "en": "Temporary Pages - NoteManager",
    },
    "web.temp.heading": {
        "zh": "临时页面",
        "en": "Temporary Pages",
    },
    "web.temp.subtitle": {
        "zh": "这些页面来自临时渲染，不属于任何笔记工程。清理只删除临时页面记录，绝不删除源文件；正在打开的页面会跳过。",
        "en": "Single-file temporary renders outside watched projects. Cleaning only removes temporary HTML records and never deletes your source files; currently open pages are skipped.",
    },
    "web.temp.stats": {
        "zh": "共 {total} 条 · 源文件不存在 {missing} 条 · 正在打开 {open} 条",
        "en": "{total} total · {missing} missing source · {open} currently open",
    },
    "web.temp.clean_missing": {
        "zh": "清理源文件不存在的记录",
        "en": "Clean Missing-Source Records",
    },
    "web.temp.clean_all": {
        "zh": "清空全部临时记录",
        "en": "Clear All Temp Records",
    },
    "web.temp.col_title": {
        "zh": "标题",
        "en": "Title",
    },
    "web.temp.col_source": {
        "zh": "源文件",
        "en": "Source File",
    },
    "web.temp.col_time": {
        "zh": "最近渲染",
        "en": "Last Rendered",
    },
    "web.temp.col_action": {
        "zh": "操作",
        "en": "Action",
    },
    "web.temp.empty": {
        "zh": "还没有临时渲染的页面。",
        "en": "No temporary rendered pages yet.",
    },
    "web.temp.source_missing": {
        "zh": "源文件不存在",
        "en": "Source missing",
    },
    "web.temp.is_open": {
        "zh": "正在打开",
        "en": "Currently open",
    },
    "web.temp.delete_record": {
        "zh": "删除记录",
        "en": "Delete record",
    },
    "web.temp.delete_title": {
        "zh": "只删除临时页面记录，不删除源文件",
        "en": "Deletes only the temporary page record, never the source file",
    },
    "web.temp.back_console": {
        "zh": "← 返回控制台",
        "en": "← Back to Console",
    },
    # ---- Config Editor /config ----
    "web.config.page_title": {
        "zh": "配置文件编辑器 - NoteManager",
        "en": "Config Editor - NoteManager",
    },
    "web.config.heading": {
        "zh": "配置文件编辑器",
        "en": "Config Editor",
    },
    "web.config.back_console": {
        "zh": "返回控制台",
        "en": "Back to Console",
    },
    "web.config.loading": {
        "zh": "加载中…",
        "en": "Loading…",
    },
    "web.config.card.project_window": {
        "zh": "工程与窗口",
        "en": "General & Windows",
    },
    "web.config.language.label": {
        "zh": "界面语言",
        "en": "UI Language",
    },
    "web.config.language.auto": {
        "zh": "自动（跟随系统 Locale）",
        "en": "Auto (follow system locale)",
    },
    "web.config.language.zh": {
        "zh": "简体中文",
        "en": "简体中文 (Chinese)",
    },
    "web.config.language.en": {
        "zh": "English",
        "en": "English",
    },
    "web.config.language.hint": {
        "zh": "仅控制 CLI、WebUI 界面元素与内置帮助的显示语言，保存后立即对所有打开的页面生效；不影响笔记正文内容的中英文渲染、排版与搜索。",
        "en": "Controls CLI, WebUI chrome, and built-in help language (takes effect immediately across open tabs without rebuilding); note content rendering, typography, and search remain unaffected.",
    },
    "web.config.default_project.label": {
        "zh": "默认工程",
        "en": "Default Project",
    },
    "web.config.max_windows.label": {
        "zh": "窗口数上限",
        "en": "Max Windows",
    },
    "web.config.max_windows.placeholder": {
        "zh": "默认 6",
        "en": "Default 6",
    },
    "web.config.max_windows.hint": {
        "zh": "nmr view / search 的 --new 与兜底开新窗口时，可计数的窗口（自动命名的笔记页、临时页）达到上限就复用最旧的窗口；帮助、控制台、首页和自己起名的窗口不计入。0 表示不限。",
        "en": "When nmr view / search --new opens an auto-named note or temp window and countable windows reach this limit, the oldest clean window is reused; help, console, project home, and named windows are excluded. 0 means unlimited.",
    },
    "web.config.card.aliases": {
        "zh": "命令别名",
        "en": "Command Aliases",
    },
    "web.config.aliases.label": {
        "zh": "简称与展开子命令",
        "en": "Short Name & Subcommand Expansion",
    },
    "web.config.aliases.label_note": {
        "zh": "（对应 config.json 中的 \"alias\" 字段，保存后立即生效）",
        "en": "(maps to \"alias\" in config.json; takes effect immediately after saving)",
    },
    "web.config.aliases.add_btn": {
        "zh": "添加别名",
        "en": "Add Alias",
    },
    "web.config.aliases.hint": {
        "zh": "仿 Git [alias]：把常用子命令与选项组合定义为简写（终端 nmr <别名> … 与页面 :nmr <别名> … 通用）。例如简称填 tv、展开命令填 view --new tmp 并点页面底部保存，或直接在 config.json 写 \"alias\": {\"tv\": \"view --new tmp\"}，之后执行 nmr tv README.md 即展开为 nmr view --new tmp README.md。不能覆盖内置命令，不支持外部 shell。",
        "en": "Git-style [alias]: define short subcommand prefixes (usable in both terminal `nmr <alias> …` and WebUI `:nmr <alias> …`). For example, map `tv` to `view --new tmp` and click Save below so `nmr tv README.md` expands to `nmr view --new tmp README.md`. Built-in commands cannot be overridden and external `!` shell commands are disallowed.",
    },
    "web.config.card.network": {
        "zh": "网络",
        "en": "Network",
    },
    "web.config.network.hint": {
        "zh": "仅作为重启后的默认配置；当前运行值见上方“运行”，由启动命令决定。重启用 nmr start --restart（显式传入的 --port / --web-port 优先于这里）。",
        "en": "Used as default startup settings on next launch; current active values are shown in the runtime bar above. Run `nmr start --restart` to apply (explicit CLI `--port` / `--web-port` flags take precedence).",
    },
    "web.config.port.label": {
        "zh": "TCP 端口",
        "en": "TCP Port",
    },
    "web.config.port.placeholder": {
        "zh": "默认 19832",
        "en": "Default 19832",
    },
    "web.config.web_port.label": {
        "zh": "Web 端口",
        "en": "Web Port",
    },
    "web.config.web_port.placeholder": {
        "zh": "默认 19833",
        "en": "Default 19833",
    },
    "web.config.transport.label": {
        "zh": "传输方式",
        "en": "Transport",
    },
    "web.config.transport.default_opt": {
        "zh": "默认（POSIX unix / Windows tcp）",
        "en": "Default (POSIX unix / Windows tcp)",
    },
    "web.config.socket.label": {
        "zh": "Socket 路径",
        "en": "Socket Path",
    },
    "web.config.socket.hint": {
        "zh": "transport=unix 时使用；transport=tcp 时忽略。",
        "en": "Used when transport=unix; ignored when transport=tcp.",
    },
    "web.config.card.editor": {
        "zh": "外部编辑器",
        "en": "External Editors",
    },
    "web.config.editor.mode_label": {
        "zh": "模式",
        "en": "Mode",
    },
    "web.config.editor.mode_default": {
        "zh": "默认（gvim / MacVim）",
        "en": "Default (gvim / MacVim)",
    },
    "web.config.editor.mode_custom": {
        "zh": "自定义命令",
        "en": "Custom command",
    },
    "web.config.editor.cmd_label": {
        "zh": "命令",
        "en": "Command",
    },
    "web.config.editor.cmd_hint": {
        "zh": "支持 {file} / {dir}；直接以 argv 执行，不经过 shell。",
        "en": "Supports {file} / {dir} placeholders; executed directly as argv without a shell.",
    },
    "web.config.image_editors.heading": {
        "zh": "图片 / 资源文件",
        "en": "Images & Assets",
    },
    "web.config.image_editors.label": {
        "zh": "按扩展名选择编辑器",
        "en": "Editor by File Extension",
    },
    "web.config.image_editors.add_btn": {
        "zh": "添加一行",
        "en": "Add Row",
    },
    "web.config.image_editors.hint": {
        "zh": "渲染页图片悬浮按钮「编辑」按文件扩展名查这里；先试完整后缀（.drawio.svg）再试普通后缀（.svg）。没写的格式用系统默认程序打开。命令写法同上（{file} / {dir}）。",
        "en": "Used by the 'Edit' hover action on rendered images; checks compound suffix (.drawio.svg) before simple suffix (.svg), falling back to the OS default app. Supports {file} / {dir}.",
    },
    "web.config.card.appearance": {
        "zh": "外观",
        "en": "Appearance",
    },
    "web.config.appearance.hint": {
        "zh": "全局一份，保存后立即生效（所有打开的页面同步变化，不用重建）。右侧示例随改动实时变化；恢复默认 把所有项清回内置值。标题按正文字号比例缩放，界面外壳（侧栏、按钮）不随之变化。",
        "en": "Global typography & theme settings; saving applies immediately to all open pages without rebuilding. Drag controls to live-preview on the right; Reset restores built-in defaults.",
    },
    "web.config.ap.theme": {
        "zh": "页面主题",
        "en": "Page Theme",
    },
    "web.config.ap.theme_default": {
        "zh": "跟工程设置（默认）",
        "en": "Follow project setting (default)",
    },
    "web.config.ap.theme_modern": {
        "zh": "现代",
        "en": "Modern",
    },
    "web.config.ap.theme_paper": {
        "zh": "纸面",
        "en": "Paper",
    },
    "web.config.ap.theme_hint": {
        "zh": "工程的 .nmrui.json 里的 render_theme 仍可按工程指定；这里设了就全局覆盖。",
        "en": "Projects can still set `render_theme` in `.nmrui.json`; setting a theme here overrides it globally.",
    },
    "web.config.ap.font_size": {
        "zh": "正文字号",
        "en": "Body Font Size",
    },
    "web.config.ap.line_height": {
        "zh": "行高",
        "en": "Line Height",
    },
    "web.config.ap.font_family": {
        "zh": "正文字体",
        "en": "Body Font",
    },
    "web.config.ap.font_installed_note": {
        "zh": "（只列出本机已安装的）",
        "en": "(installed local fonts only)",
    },
    "web.config.ap.font_custom_ph": {
        "zh": "字体串，如 \"Source Han Sans\", sans-serif",
        "en": "Font stack, e.g. \"Inter\", sans-serif",
    },
    "web.config.ap.content_width": {
        "zh": "正文宽度",
        "en": "Content Width",
    },
    "web.config.ap.content_width_limit": {
        "zh": "限制宽度并居中（不勾选 = 铺满）",
        "en": "Constrain width and center (unchecked = full width)",
    },
    "web.config.ap.code_family": {
        "zh": "代码字体",
        "en": "Code Font",
    },
    "web.config.ap.code_custom_ph": {
        "zh": "自定义字体串",
        "en": "Custom font stack",
    },
    "web.config.ap.code_size": {
        "zh": "代码字号",
        "en": "Code Font Size",
    },
    "web.config.ap.editor_size": {
        "zh": "源码编辑器字号",
        "en": "Source Editor Font Size",
    },
    "web.config.ap.bg_color": {
        "zh": "页面背景色",
        "en": "Page Background Color",
    },
    "web.config.ap.follow_theme": {
        "zh": "跟主题",
        "en": "Follow theme",
    },
    "web.config.ap.bg_pattern": {
        "zh": "背景纹理",
        "en": "Background Pattern",
    },
    "web.config.ap.pattern_none": {
        "zh": "无",
        "en": "None",
    },
    "web.config.ap.pattern_dots": {
        "zh": "点阵",
        "en": "Dots",
    },
    "web.config.ap.pattern_grid": {
        "zh": "网格",
        "en": "Grid",
    },
    "web.config.ap.pattern_lines": {
        "zh": "横线",
        "en": "Lines",
    },
    "web.config.ap.pattern_paper": {
        "zh": "纸面",
        "en": "Paper grain",
    },
    "web.config.ap.bg_image": {
        "zh": "背景图片（可选，叠在纹理之上）",
        "en": "Background Image (optional, layered above pattern)",
    },
    "web.config.ap.clear_btn": {
        "zh": "清除",
        "en": "Clear",
    },
    "web.config.ap.bg_opacity": {
        "zh": "背景透明度",
        "en": "Background Opacity",
    },
    "web.config.ap.text_color": {
        "zh": "正文文字色",
        "en": "Body Text Color",
    },
    "web.config.ap.reset_btn": {
        "zh": "恢复默认",
        "en": "Reset to Defaults",
    },
    "web.config.ap.preview_title": {
        "zh": "外观示例",
        "en": "Appearance Preview",
    },
    "web.config.ap.preview_tip": {
        "zh": "示例由真实渲染管线生成（标题、段落、列表、代码、表格、公式）。拖动左侧控件即时预览，保存才写入配置。",
        "en": "Generated via the real rendering pipeline (headings, text, lists, code, tables, math). Adjust controls for instant preview; click Save to persist.",
    },
    "web.config.toolbar.save": {
        "zh": "保存",
        "en": "Save",
    },
    "web.config.toolbar.reload": {
        "zh": "从文件重新加载",
        "en": "Reload from File",
    },
    "web.config.toolbar.apply": {
        "zh": "应用配置文件（reload）",
        "en": "Apply Config File (reload)",
    },
    "web.config.toolbar.apply_title": {
        "zh": "重读配置文件并套用到运行中的 daemon（等同 nmr reload）",
        "en": "Re-read config.json and apply live settings to running daemon (same as nmr reload)",
    },
    "web.config.toolbar.loaded": {
        "zh": "已加载",
        "en": "Loaded",
    },
    "web.config.raw.summary": {
        "zh": "高级：原始 JSON",
        "en": "Advanced: Raw JSON",
    },
    "web.config.raw.hint": {
        "zh": "表单保存时会保留未知字段。原始 JSON 与表单不会实时双向同步；如需直接编辑完整文件，可在这里修改并保存。",
        "en": "Saving the form preserves unknown keys. Raw JSON and form controls do not two-way sync while typing; edit and save here when modifying the raw file directly.",
    },
    "web.config.raw.save": {
        "zh": "保存原始 JSON",
        "en": "Save Raw JSON",
    },
    "web.config.raw.reload": {
        "zh": "重新加载",
        "en": "Reload",
    },
    "web.config.raw.format": {
        "zh": "格式化",
        "en": "Format JSON",
    },
    "web.config.raw.backup": {
        "zh": "加载上一版",
        "en": "Load Previous Backup",
    },
    # ---- Web HTTP / API errors ----
    "web.err.multipart_boundary": {
        "zh": "multipart 缺少 boundary",
        "en": "multipart missing boundary",
    },
    "web.err.quickfix_missing": {
        "zh": "临时列表 {qid} 不存在（已被丢弃，或不是这台 daemon 注册的）",
        "en": "Quickfix list {qid} does not exist (discarded or registered on another daemon)",
    },
    "web.err.no_bg_image": {
        "zh": "没有背景图",
        "en": "No background image",
    },
    "web.err.bad_job_id": {
        "zh": "无效的任务编号",
        "en": "Invalid job ID",
    },
    "web.err.bad_project_id": {
        "zh": "无效工程编号",
        "en": "Invalid project index",
    },
    "web.err.convert_to": {
        "zh": "--to 只支持 md 或 rst",
        "en": "--to only supports md or rst",
    },
    "web.err.invalid_params": {
        "zh": "参数无效",
        "en": "Invalid parameters",
    },
    "web.err.bad_args": {
        "zh": "参数错误",
        "en": "Invalid arguments",
    },
    "web.err.missing_file_field": {
        "zh": "缺少文件字段",
        "en": "Missing file field",
    },
    "web.err.invalid_file_data": {
        "zh": "无效文件数据",
        "en": "Invalid file data",
    },
    "web.err.read_script_failed": {
        "zh": "读取脚本失败: {error}",
        "en": "Failed to read script: {error}",
    },
    "web.err.temp_outside_base": {
        "zh": "Forbidden：目标不在 base 目录下，且没有有效签名",
        "en": "Forbidden: target is outside base directory without a valid signature",
    },
    "web.err.temp_render_failed": {
        "zh": "无法读取/渲染：{error}",
        "en": "Failed to read/render: {error}",
    },
}
