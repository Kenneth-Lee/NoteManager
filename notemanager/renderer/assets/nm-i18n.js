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
    'renderer.tab.quickfix': { zh: 'quickfix', en: 'quickfix' },
    'renderer.code.text': { zh: '文本', en: 'Text' },
    'renderer.code.code': { zh: '代码', en: 'Code' },
    'renderer.code.copy': { zh: '复制', en: 'Copy' },
    'renderer.code.copied': { zh: '已复制', en: 'Copied' },
    'renderer.code.copy_failed': { zh: '复制失败', en: 'Copy failed' },
    'renderer.code.copy_title': { zh: '复制原始文本', en: 'Copy raw text' },
    'renderer.quote.title': { zh: '引用', en: 'Quote' },
    'renderer.quote.copy_title': { zh: '复制引用文字', en: 'Copy quoted text' },
    /* Static page shell & sidebar */
    'renderer.sidebar.aria': { zh: '工程侧边栏', en: 'Project sidebar' },
    'renderer.sidebar.resizer_aria': { zh: '调整侧边栏宽度', en: 'Resize sidebar' },
    'renderer.sidebar.collapse_title': { zh: '收起侧边栏（给内容让出宽度）', en: 'Collapse sidebar' },
    'renderer.sidebar.expand_title': { zh: '展开侧边栏', en: 'Expand sidebar' },
    'renderer.crumb.console': { zh: '控制台', en: 'Console' },
    'renderer.crumb.console_title': { zh: '返回控制台', en: 'Back to Console' },
    'renderer.crumb.project_title': { zh: '项目首页', en: 'Project home' },
    'renderer.crumb.dir_title': { zh: '打开目录 {dir}', en: 'Open directory {dir}' },
    'renderer.crumb.home': { zh: '首页', en: 'Home' },
    'renderer.tools.new_title': { zh: '在当前目录新建笔记', en: 'New note in current directory' },
    'renderer.tools.new_aria': { zh: '新建笔记', en: 'New note' },
    'renderer.tools.trash_title': { zh: '回收站', en: 'Trash' },
    'renderer.tools.trash_aria': { zh: '回收站', en: 'Trash' },
    'renderer.tools.assets_title': { zh: '清理未引用图片', en: 'Clean unused images' },
    'renderer.tools.assets_aria': { zh: '资源清理', en: 'Clean assets' },
    'renderer.search.placeholder': { zh: '搜索...', en: 'Search...' },
    'renderer.search.cat_btn': { zh: '类别', en: 'Filter' },
    'renderer.search.cat_title': { zh: '选择搜索类别', en: 'Choose search category' },
    'renderer.search.help_title': { zh: '搜索帮助', en: 'Search help' },
    'renderer.search.cat_menu_aria': { zh: '搜索类别', en: 'Search categories' },
    'renderer.search.cat.all': { zh: '全部', en: 'All' },
    'renderer.search.cat.chapter': { zh: '章节', en: 'Headings' },
    'renderer.search.cat.label': { zh: '标签', en: 'Labels' },
    'renderer.search.cat.index': { zh: '索引', en: 'Index' },
    'renderer.search.cat.dtag': { zh: '标记', en: 'Tags' },
    'renderer.search.cat.fn': { zh: '文件/目录', en: 'File / Dir' },
    'renderer.search.cat.grep': { zh: '全文', en: 'Full-text' },
    'renderer.search.cat.dgrep': { zh: '当前目录全文', en: 'Dir full-text' },
    'renderer.search.cat.fname': { zh: '文件名', en: 'Filename' },
    'renderer.search.cat.dir': { zh: '目录', en: 'Directory' },
    'renderer.search.cmd_palette': { zh: '命令面板', en: 'Command Palette' },
    'renderer.sidebar.toc': { zh: '目录', en: 'Contents' },
    'renderer.sidebar.toc_title': { zh: '显示目录（Ctrl/⌘+Alt+D）', en: 'Show contents (Ctrl/⌘+Alt+D)' },
    'renderer.sidebar.results': { zh: '搜索结果', en: 'Results' },
    'renderer.sidebar.results_title': { zh: '显示搜索结果（Ctrl/⌘+Alt+F）', en: 'Show search results (Ctrl/⌘+Alt+F)' },
    'renderer.sidebar.dtags_title': { zh: '标签', en: 'Tags' },
    'renderer.tree.open_dir_title': { zh: '打开此目录主页（o）', en: 'Open directory home (o)' },
    'renderer.tree.open_dir_aria': { zh: '打开 {name} 目录主页', en: 'Open {name} directory home' },
    'renderer.tree.add_dir_title': { zh: '在此目录新建笔记', en: 'New note in this directory' },
    'renderer.tree.add_dir_aria': { zh: '在 {name} 新建笔记', en: 'New note in {name}' },
    'renderer.tree.del_file_title': { zh: '删除这篇笔记（移到回收站）', en: 'Delete note (move to trash)' },
    'renderer.tree.del_file_aria': { zh: '删除 {title}', en: 'Delete {title}' },
    'renderer.help.btn_title': { zh: '帮助：从哪开始、快捷键、命令（或按 :help）', en: 'Help: getting started, shortcuts, commands (or :help)' },
    'renderer.help.topic_search': { zh: '搜索', en: 'search' },
    'renderer.page_id.loading': { zh: '页面: …', en: 'Window: …' },
    'renderer.page_id.label': { zh: '页面: {id}', en: 'Window: {id}' },
    'renderer.page_id.copied': { zh: '已复制: {id}', en: 'Copied: {id}' },
    'renderer.page_id.title': {
      zh: '页面 ID: {id}（点击复制，可用于 nmr view/search --id）',
      en: 'Window ID: {id} (click to copy for nmr view/search --id)'
    },
    'renderer.page_id.title_static': {
      zh: '当前浏览器标签页 ID；点击复制，可用于 nmr view/search --id',
      en: 'Current browser window ID; click to copy for nmr view/search --id'
    },
    'renderer.source_badge.label': { zh: '源: {path}', en: 'Src: {path}' },
    'renderer.source_badge.title': { zh: '源文件: {path}（点击复制）', en: 'Source file: {path} (click to copy)' },
    'renderer.delete_cur.title': { zh: '删除当前笔记（移到回收站）', en: 'Delete current note (move to trash)' },
    'renderer.delete_cur.aria': { zh: '删除当前笔记', en: 'Delete current note' },
    'renderer.btn.external_title': { zh: '外部编辑器打开当前源文件（Ctrl/⌘+Alt+E）', en: 'Open source in external editor (Ctrl/⌘+Alt+E)' },
    'renderer.btn.external_aria': { zh: '外部编辑', en: 'External editor' },
    'renderer.btn.split_title': { zh: '左右分屏，同时查看渲染与源文件', en: 'Split view: render & source side by side' },
    'renderer.btn.split_aria': { zh: '分屏', en: 'Split' },
    'renderer.btn.split_on': { zh: '退出分屏', en: 'Exit Split' },
    'renderer.btn.split_off': { zh: '分屏', en: 'Split' },
    'renderer.btn.sync_title': { zh: '分屏时双向同步滚动', en: 'Two-way scroll sync in split view' },
    'renderer.btn.sync_aria': { zh: '同步滚动', en: 'Sync scroll' },
    'renderer.btn.sync_on': { zh: '同步开', en: 'Sync On' },
    'renderer.btn.sync_off': { zh: '同步关', en: 'Sync Off' },
    'renderer.temp.label': { zh: '临时渲染', en: 'Temp View' },
    'renderer.temp.text': {
      zh: '此页不属于任何笔记工程，保存会直接写回源文件。',
      en: 'Standalone temporary view outside watched projects; saving writes directly back to the source file.'
    },
    'renderer.temp.all_link': { zh: '所有临时页面', en: 'All Temp Pages' },
    'renderer.src.save_title': { zh: '保存并退出源码视图', en: 'Save and exit source view' },
    'renderer.src.save_aria': { zh: '保存并退出', en: 'Save and exit' },
    'renderer.src.new_title': { zh: '在与当前笔记相同的目录下新建文件', en: 'Create a new note in the same directory' },
    'renderer.src.paste_title': { zh: '把剪贴板中的图片粘贴到当前笔记目录的 _static', en: 'Paste clipboard image into _static' },
    'renderer.src.paste_aria': { zh: '粘贴图片', en: 'Paste image' },
    'renderer.src.import_title': { zh: '把本地文件或 URL 导入到当前笔记目录的 _static', en: 'Import local file or URL into _static' },
    'renderer.src.import_aria': { zh: '导入资源', en: 'Import asset' },
    'renderer.src.tpl_img_title': { zh: '在当前笔记目录创建空白模板图片并插入引用', en: 'Create blank template image and insert reference' },
    'renderer.src.tpl_img_aria': { zh: '插入模板图片', en: 'Insert template image' },
    'renderer.src.cmdline_title': { zh: '打开命令行（:）；Vim 模式下也可在编辑器内按 :', en: 'Open command line (:)' },
    'renderer.src.cmdline_aria': { zh: '打开命令行', en: 'Open command line' },
    'renderer.src.del_title': { zh: '删除磁盘上的当前源文件', en: 'Delete current source file' },
    'renderer.src.vim_title': {
      zh: '启用 CodeMirror 内置 Vim 子集（默认关闭；:help 查看命令；偏好会保存在本机）',
      en: 'Enable built-in Vim keymap (:help for commands; preference saved locally)'
    },
    'renderer.src.vim_label': { zh: 'Vim 模式', en: 'Vim Mode' },
    'renderer.src.ro_title': { zh: '只读（read-only）', en: 'Read-only' },
    'renderer.err.details': { zh: '详情', en: 'Details' },
    'renderer.err.copy': { zh: '复制', en: 'Copy' },
    'renderer.err.copied': { zh: '已复制', en: 'Copied' },
    'renderer.err.close': { zh: '关闭', en: 'Close' },
    'renderer.err.count': {
      zh: '页面脚本错误 {n} 处（显示可能不完整）',
      en: '{n} page script error(s) (display may be incomplete)'
    },
    'renderer.err.unhandled_promise': { zh: '未处理的 Promise 拒绝：', en: 'Unhandled Promise rejection: ' },
    'renderer.mermaid.src_summary': { zh: '送给渲染器的源码（{n} 行）', en: 'Source passed to renderer ({n} lines)' },
    'renderer.mermaid.parse_err': { zh: 'Mermaid 解析错误', en: 'Mermaid parse error' },
    'renderer.mermaid.run_err': { zh: 'Mermaid 运行错误', en: 'Mermaid runtime error' },
    'renderer.mermaid.syntax_err': { zh: 'Mermaid 语法错误', en: 'Mermaid syntax error' },
    'renderer.failed_file.title': { zh: '这个文件没能渲染，已跳过。', en: 'Failed to render this file (skipped).' },
    'renderer.failed_file.hint': {
      zh: '其他文件不受影响。切到“源文件”页签可以直接看和改源码：保存会以 UTF-8 写回，保存后自动重建本页。',
      en: 'Other files are unaffected. Switch to the Source tab to inspect and repair the source; saving writes UTF-8 and rebuilds this page.'
    },
    'renderer.quickfix.banner_text': { zh: '这是一份 quickfix 清单（{n} 条记录）。', en: 'This is a quickfix list ({n} record(s)).' },
    'renderer.quickfix.banner_btn': { zh: '作为 quickfix 清单处理', en: 'Open in Quickfix Mode' },
    'renderer.quickfix.banner_btn_title': {
      zh: '进入 quickfix 模式：列表逐条定位到源码，改完一条自动标记已处理（放弃可回到普通笔记）',
      en: 'Enter quickfix mode: step through items in source and mark resolved automatically'
    },
    'renderer.quickfix.banner_hint': { zh: '下面是原文', en: 'Raw text below' },
    'renderer.drawio.placeholder': { zh: 'drawio 图：{src}', en: 'draw.io diagram: {src}' },
    /* Sidebar search & live reload JS */
    'renderer.search.index_err': {
      zh: '无法加载搜索索引（请确认已构建并执行 nmr rebuild）',
      en: 'Failed to load search index (ensure project is built or run nmr rebuild)'
    },
    'renderer.search.dir_snippet': { zh: '目录: {dir}/', en: 'Dir: {dir}/' },
    'renderer.search.save_view': { zh: '保存视图', en: 'Save View' },
    'renderer.search.save_view_title': {
      zh: '把这个查询保存到首页“快捷视图”，以后一键重跑',
      en: 'Save this query to Quick Views on project home'
    },
    'renderer.search.save_view_hint': {
      zh: '或按 Ctrl/⌘ K 面板里选“保存查询为视图”',
      en: 'or press Ctrl/⌘ K -> Save Query as View'
    },
    'renderer.search.no_results': { zh: '无搜索结果', en: 'No matching results' },
    'renderer.search.result_count': { zh: '找到 {n} 个结果', en: 'Found {n} result(s)' },
    'renderer.search.mode.chapter': { zh: '章节标题', en: 'headings' },
    'renderer.search.mode.label': { zh: '文档标签', en: 'labels' },
    'renderer.search.mode.index': { zh: '索引词', en: 'index terms' },
    'renderer.search.mode.dtag': { zh: '文档标签', en: 'tags' },
    'renderer.search.mode.fname': { zh: '文件名', en: 'filenames' },
    'renderer.search.mode.fn': { zh: '文件/目录', en: 'files/directories' },
    'renderer.search.mode.dgrep': { zh: '当前目录全文', en: 'current directory full-text' },
    'renderer.search.mode_grep': {
      zh: '全文搜索（正则）：扫描工程里所有笔记的源文件',
      en: 'Full-text search (regex): scanning all note sources'
    },
    'renderer.search.mode_dgrep': {
      zh: '当前目录全文搜索（正则）：扫描当前目录下的笔记源文件',
      en: 'Directory full-text search (regex): scanning notes in current directory'
    },
    'renderer.search.mode_scoped': {
      zh: '映射搜索：只在{target}里找；要搜正文用 grep:{q}',
      en: 'Index search: matching {target} only; use grep:{q} for full text'
    },
    'renderer.search.mode_default': {
      zh: '映射搜索：只在标题、章节、索引词、标签、文件名里找——不是全文',
      en: 'Index search: matching titles, headings, index terms, tags & filenames'
    },
    'renderer.search.searching_grep': { zh: '全文搜索中…', en: 'Searching full text…' },
    'renderer.search.grep_truncated': { zh: '命中太多，只显示前 {n} 条', en: 'Too many matches; showing first {n}' },
    'renderer.search.grep_progress': { zh: '已扫描 {scanned}/{total} 个文件', en: 'Scanned {scanned}/{total} files' },
    'renderer.search.try_fulltext': { zh: '在全文中搜索 “{q}”', en: 'Search full text for “{q}”' },
    'renderer.search.fallback_offline': { zh: '索引回退（daemon 不可用）', en: 'static index fallback (daemon offline)' },
    'renderer.search.nmr_link_title': { zh: '在工程内搜索：{q}', en: 'Search in project: {q}' },
    'renderer.build.failed_status': { zh: '已保存，但后台索引/关系重建失败', en: 'Saved, but background index/relations rebuild failed' },
    'renderer.build.failed_toast': {
      zh: '保存已写入，但后台索引/关系重建失败：{err}（可运行 nmr rebuild 重试；页面正文已保存）',
      en: 'Saved, but background index/relations rebuild failed: {err} (run nmr rebuild to retry)'
    },
    'renderer.build.unknown_err': { zh: '未知错误', en: 'unknown error' },
    'renderer.ref_chip.back': { zh: '← 返回 {from}', en: '← Back to {from}' },
    'renderer.ref_chip.source': { zh: '来源', en: 'source' },
    'renderer.ref_chip.back_title': { zh: '回到引用它的页面', en: 'Return to referring page' },
    'renderer.ref_chip.from': { zh: ' · 来自 {from}', en: ' · from {from}' },
    'renderer.ref_chip.clear_title': { zh: '清除高亮', en: 'Clear highlight' },
    'renderer.ref_chip.quote': { zh: '引用 {label}', en: 'Ref {label}' },
    'renderer.refresh.missing_panel': { zh: '产物缺少渲染面板', en: 'Rendered page missing #nm-panel-render' },
    /* Diagnostics & Quickfix panel */
    'renderer.diag.no_issues': { zh: '未发现问题', en: 'No issues found' },
    'renderer.diag.list_empty': { zh: '列表为空', en: 'List is empty' },
    'renderer.diag.splitter_title': { zh: '拖动调整源码与诊断的宽度；双击恢复默认', en: 'Drag to resize source & diagnostics; double-click to reset' },
    'renderer.diag.collapse_title': { zh: '收起诊断列表（给源码让出宽度；点右侧竖条展开）', en: 'Collapse diagnostics list (click vertical strip to expand)' },
    'renderer.diag.expand_title': { zh: '展开诊断列表', en: 'Expand diagnostics list' },
    'renderer.diag.strip_label': { zh: '诊断列表 »', en: 'Diagnostics »' },
    'renderer.diag.all_done': { zh: '全部处理完：{n} 条已处理（x 可恢复当前条）', en: 'All resolved: {n} marked done (press x to undo)' },
    'renderer.diag.hidden_by_filter': {
      zh: '{n} 条记录被级别开关隐藏（点 {levels} 按钮或 :filter {cmds} 显示）',
      en: '{n} record(s) hidden by level filter (click {levels} or run :filter {cmds})'
    },
    'renderer.diag.at_last': { zh: '已经是最后一条（按顺序修完即结束，不循环）', en: 'Already at the last item (no wrap-around)' },
    'renderer.diag.at_first': { zh: '已经是第一条', en: 'Already at the first item' },
    'renderer.diag.set_only_qfl': { zh: '只能设置 quickfix_level（qfl），如 :set qfl=ewi', en: 'Only quickfix_level (qfl) can be set, e.g. :set qfl=ewi' },
    'renderer.diag.set_letters': { zh: '级别用字母：e/w/i（显示），如 ewi、ei；空值恢复默认 ew', en: 'Use level letters e/w/i (e.g. ewi, ei); empty resets to ew' },
    'renderer.diag.relocated_prefix': { zh: '（行号已重定位）', en: '(relocated) ' },
    'renderer.diag.unreachable': { zh: '该记录的源文件不在任何监控目录，也找不到文件：{path}', en: 'Target file is outside watched directories and not found: {path}' },
    'renderer.diag.tag_project': { zh: '[工程 {p}] ', en: '[Project {p}] ' },
    'renderer.diag.tag_external': { zh: '[外部] ', en: '[External] ' },
    'renderer.diag.tag_adhoc': { zh: '[临时] ', en: '[Ad-hoc] ' },
    'renderer.diag.tag_file': { zh: '[清单] ', en: '[List] ' },
    'renderer.diag.tag_done': { zh: '[已处理] ', en: '[Done] ' },
    'renderer.diag.tag_stale': { zh: '[已过期] ', en: '[Stale] ' },
    'renderer.diag.click_to_jump': { zh: '点击定位', en: 'Click to jump' },
    'renderer.diag.filter_show': { zh: '点击显示 {lv}', en: 'Click to show {lv}' },
    'renderer.diag.filter_hide': { zh: '点击隐藏 {lv}', en: 'Click to hide {lv}' },
    'renderer.diag.side_by_side': { zh: '与源码并排', en: 'Side-by-Side with Source' },
    'renderer.diag.side_by_side_title': { zh: '源码与诊断列表左右并排，点记录直接定位到源码行', en: 'Show source and diagnostics side by side' },
    'renderer.diag.abandon_qf': { zh: '放弃 quickfix 模式', en: 'Exit Quickfix Mode' },
    'renderer.diag.abandon_qf_title': {
      zh: '退出列表模式：本标签页不再跟随这份列表，诊断页回到当前笔记的构建期记录',
      en: 'Exit quickfix list mode and return to this note’s build diagnostics'
    },
    'renderer.diag.prev_btn': { zh: '‹ 上一个', en: '‹ Prev' },
    'renderer.diag.prev_title': { zh: '上一条（不循环）', en: 'Previous item (no wrap)' },
    'renderer.diag.next_btn': { zh: '下一个 ›', en: 'Next ›' },
    'renderer.diag.next_title': { zh: '下一条（不循环）；修完一个保存后自动推进', en: 'Next item (no wrap); auto-advances after fix & save' },
    'renderer.diag.pos_line': { zh: '  行 {line}', en: '  Ln {line}' },
    'renderer.diag.pos_count': { zh: '{n} 个问题', en: '{n} issue(s)' },
    'renderer.diag.pos_all_hidden': {
      zh: '可切换的记录都被级别开关隐藏了（j/k 无目标；点 error/warn/info 按钮或 :filter 显示）',
      en: 'All navigable items are hidden by level filters (click error/warn/info or :filter)'
    },
    'renderer.diag.load_failed': { zh: '列表加载失败：{err}', en: 'Failed to load list: {err}' },
    'renderer.diag.qf_adhoc_name': { zh: '（临时 {id}）', en: '(ad-hoc {id})' },
    'renderer.diag.qf_summary': {
      zh: 'quickfix 列表 {name}：共 {total} 条，{other} 条在其他笔记',
      en: 'quickfix list {name}: {total} total, {other} in other notes'
    },
    'renderer.diag.this_note_suffix': { zh: '（本笔记）', en: ' (this note)' },
    'renderer.diag.no_records': { zh: '没有问题记录', en: 'No diagnostic records' },
    'renderer.diag.no_nth': { zh: '没有第 {n} 条问题', en: 'No diagnostic item #{n}' },
    'renderer.diag.cur_word': { zh: '当前', en: 'current' },
    'renderer.diag.filter_status': { zh: '显示中: {shown}；隐藏: {hidden}', en: 'Shown: {shown}; Hidden: {hidden}' },
    'renderer.diag.filter_bad_lv': { zh: '级别只能是 error/warn/info', en: 'Level must be error, warn, or info' },
    'renderer.diag.filter_hidden': { zh: '隐藏 {lv}', en: 'Hidden {lv}' },
    'renderer.diag.filter_shown': { zh: '显示 {lv}', en: 'Shown {lv}' },
    'renderer.diag.no_split': { zh: '本页没有诊断分屏', en: 'Diagnostics split view unavailable on this page' },
    'renderer.diag.not_in_qf': { zh: '当前不在 quickfix 模式', en: 'Not currently in quickfix mode' },
    'renderer.diag.usage_next': { zh: '下一条问题（不循环，走到头即修完）', en: 'Next issue (no wrap)' },
    'renderer.diag.usage_prev': { zh: '上一条问题（不循环）', en: 'Previous issue (no wrap)' },
    'renderer.diag.usage_set': { zh: 'set quickfix_level=ewi（缩写 qfl）：选择显示的级别，set qfl? 查询', en: 'set quickfix_level=ewi (or qfl): filter levels; set qfl? to query' },
    'renderer.diag.usage_first': { zh: '第一条', en: 'First issue' },
    'renderer.diag.usage_last': { zh: '最后一条', en: 'Last issue' },
    'renderer.diag.usage_goto': { zh: '跳到第 n 条（省略 n 为当前）', en: 'Jump to issue #n (default: current)' },
    'renderer.diag.usage_filter': { zh: '不带参数列出级别开关；filter info 切换 info 显示', en: 'List level filters, or toggle one (e.g. filter info)' },
    'renderer.diag.usage_split': { zh: '切换与源码并排', en: 'Toggle side-by-side with source' },
    'renderer.diag.usage_abandon': { zh: '放弃 quickfix 模式，回到本笔记的诊断', en: 'Exit quickfix mode back to note diagnostics' },
    'renderer.diag.usage_quit': { zh: '退出诊断视图，回到渲染', en: 'Leave diagnostics view back to Render' },
    /* Project & directory overview (`overview.py` + `nm-overview.js` + `topics.html`) */
    'overview.root_dir': { zh: '根目录', en: 'Root' },
    'overview.home_crumb': { zh: '首页', en: 'Home' },
    'overview.current_dir_title': { zh: '当前目录 {path}', en: 'Current directory {path}' },
    'overview.project_home_title': { zh: '项目首页', en: 'Project home' },
    'overview.default_title': { zh: '项目概览', en: 'Project Overview' },
    'overview.kind.directory': { zh: '目录', en: 'Directory' },
    'overview.kind.tag': { zh: '标签', en: 'Tag' },
    'overview.kind.index': { zh: '索引', en: 'Index' },
    'overview.kind.chapter': { zh: '章节', en: 'Section' },
    'overview.kind.document': { zh: '文档', en: 'Document' },
    'overview.kind.other': { zh: '其他', en: 'Other' },
    'overview.project_stats': {
      zh: '{docs} 篇文档 · {chapters} 个章节 · {tags} 个标签 · {indices} 个索引词 · {links} 条内部链接',
      en: '{docs} docs · {chapters} sections · {tags} tags · {indices} index terms · {links} internal links'
    },
    'overview.gs.title': { zh: '第一次来？', en: 'New here?' },
    'overview.gs.help_home': { zh: '帮助首页', en: 'Help Home' },
    'overview.gs.shortcuts': { zh: '快捷键', en: 'Shortcuts' },
    'overview.gs.search': { zh: '搜索语法', en: 'Search Syntax' },
    'overview.gs.diag': { zh: '诊断与 Quickfix', en: 'Diagnostics & Quickfix' },
    'overview.gs.tip': {
      zh: '任何页面按 <code>:</code> 再输入 <code>help</code> 也能随时打开帮助。',
      en: 'Press <code>:</code> and type <code>help</code> on any page to open Help.'
    },
    'overview.gs.close_title': { zh: '本次重建不再显示', en: 'Dismiss until next rebuild' },
    'overview.dir.heading': { zh: '目录概览', en: 'Directory Overview' },
    'overview.dir.hint': {
      zh: '从中心向外展示目录层级；圆直径表示文档数，蓝色表示重要目录，绿色圆点表示近期修改。点击有子目录的节点可将它设为新的根；叶子节点打开侧边栏，返回按钮回到上一视图。',
      en: 'Radial directory hierarchy from center outward: circle size reflects document count, blue highlights major directories, and green dots mark recent updates. Click a directory node to focus it; use Back to return.'
    },
    'overview.dir.back': { zh: '← 返回', en: '← Back' },
    'overview.dir.root': { zh: '⌂ 根', en: '⌂ Root' },
    'overview.dir.locate_sidebar': { zh: '侧栏定位', en: 'Locate in Sidebar' },
    'overview.dir.scale': { zh: '比例', en: 'Zoom' },
    'overview.dir.fit': { zh: '适应', en: 'Fit' },
    'overview.dir.graph_aria': { zh: '目录关系图', en: 'Directory hierarchy graph' },
    'overview.dir.node_title_base': { zh: '{name}：{docs} 篇，{sections} 节', en: '{name}: {docs} docs, {sections} sections' },
    'overview.dir.node_title_recent': { zh: '近 {days} 天 {n} 篇', en: '{n} in last {days}d' },
    'overview.dir.node_title_date': { zh: '最近 {date}', en: 'updated {date}' },
    'overview.dir.node_title_inlinks': { zh: '被引 {n}', en: '{n} backlinks' },
    'overview.dir.node_title_sep': { zh: '；', en: '; ' },
    'overview.dir.children_label': { zh: '相关目录', en: 'Subdirectories' },
    'overview.dir.summary_stats': {
      zh: '{docs} 篇文档 · {sections} 节 · {dirs} 个子目录',
      en: '{docs} docs · {sections} sections · {dirs} subdirs'
    },
    'overview.dir.no_index': {
      zh: '这个目录没有入口文档（按 index.rst、index.md、README.rst、README.md 的顺序找）。',
      en: 'No directory index document found (searched index.rst, index.md, README.rst, README.md).'
    },
    'overview.dir.index_prefix': { zh: '目录入口：', en: 'Directory Entry: ' },
    'overview.dir.read_as_note': { zh: '作为笔记阅读 →', en: 'Open as Note →' },
    'overview.themes.heading': { zh: '主题', en: 'Topics' },
    'overview.themes.view_topic': { zh: '查看该主题全部内容 →', en: 'View all in topic →' },
    'overview.themes.view_all': { zh: '查看全部主题 →', en: 'View all topics →' },
    'overview.core.heading': { zh: '核心文档', en: 'Core Documents' },
    'overview.core.meta': { zh: ' {chapters} 节 · 被引 {inlinks} 次', en: ' {chapters} sections · {inlinks} backlinks' },
    'overview.recent.heading': { zh: '最近更新', en: 'Recently Updated' },
    'overview.topics.page_title': { zh: '主题概览 - {project}', en: 'Topics Overview - {project}' },
    'overview.topics.back_home': { zh: '← 返回项目首页', en: '← Back to Project Home' },
    'overview.topics.stats': {
      zh: '{docs} 篇文档 · {chapters} 个章节 · {topics} 个主题',
      en: '{docs} docs · {chapters} sections · {topics} topics'
    },
    'overview.topics.empty': {
      zh: '当前工程没有独立的标签/章节主题；请使用首页的目录概览定位内容。',
      en: 'No standalone tag or section topics found; use the Directory Overview on the home page.'
    },
    'overview.topics.count': { zh: '{docs} 篇 · {sections} 节', en: '{docs} docs · {sections} sections' },
    'overview.topics.docs_only': { zh: '{docs} 篇', en: '{docs} docs' },
    'overview.topics.has_more': {
      zh: '该主题还有更多文档；请使用首页目录树或搜索继续查看。',
      en: 'More documents exist in this topic; use the sidebar tree or search to explore all.'
    },
    'overview.topics.more_heading': { zh: '更多主题', en: 'More Topics' },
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

  function readParams(el) {
    var raw = el.getAttribute('data-i18n-params');
    if (!raw) return null;
    try { return JSON.parse(raw); } catch (e) { return null; }
  }

  function applyNode(el) {
    if (!el || !el.getAttribute) return;
    var params = readParams(el);
    var textKey = el.getAttribute('data-i18n');
    if (textKey) {
      var val = t(textKey, params);
      el.textContent = val;
      if (el.getAttribute('data-nm-copy-label') !== null) {
        el.setAttribute('data-nm-copy-label', val);
      }
    }
    var htmlKey = el.getAttribute('data-i18n-html');
    if (htmlKey) el.innerHTML = t(htmlKey, params);
    var titleKey = el.getAttribute('data-i18n-title');
    if (titleKey) el.setAttribute('title', t(titleKey, params));
    var phKey = el.getAttribute('data-i18n-placeholder');
    if (phKey) el.setAttribute('placeholder', t(phKey, params));
    var ariaKey = el.getAttribute('data-i18n-aria-label');
    if (ariaKey) el.setAttribute('aria-label', t(ariaKey, params));
  }

  var SELECTOR = '[data-i18n],[data-i18n-html],[data-i18n-title],[data-i18n-placeholder],[data-i18n-aria-label]';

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
    getLang: function () { return currentLang; },
    isEn: function () { return currentLang === 'en'; },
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
