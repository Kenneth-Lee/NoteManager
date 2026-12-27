/* NoteManager: in-browser source editor (CodeMirror 5) + save + paste image.
   The editor instance itself is created by nm-source-view.js (NmSourceView.mount);
   this file is the editable superset: save, dirty tracking, formatting, Vim
   extensions, paste image, unsaved-leave guards. */
(function () {
  var _CATALOG = {
    'editor.btn.new_title': { zh: '在与当前笔记相同的目录下新建文件', en: 'Create a new note in the same directory' },
    'editor.btn.new': { zh: '新建笔记', en: 'New Note' },
    'editor.btn.paste_title': {
      zh: '把剪贴板中的图片粘贴到当前笔记目录的 _static',
      en: 'Paste image from clipboard into _static of current directory'
    },
    'editor.btn.paste': { zh: '粘贴图片', en: 'Paste Image' },
    'editor.btn.import_title': {
      zh: '把本地文件或 URL 导入当前笔记目录的 _static',
      en: 'Import local file or URL into _static of current directory'
    },
    'editor.btn.import': { zh: '导入资源', en: 'Import Asset' },
    'editor.btn.template_title': {
      zh: '在当前笔记目录创建空白模板图片并插入引用',
      en: 'Create a blank template image in current directory and insert reference'
    },
    'editor.btn.template': { zh: '插入模板图片', en: 'Insert Template Image' },
    'editor.btn.ref_title': {
      zh: '从工程已有资源中选择并插入当前笔记',
      en: 'Choose from existing project assets and insert reference'
    },
    'editor.btn.ref': { zh: '引用资源', en: 'Reference Asset' },
    'editor.btn.rename_title': { zh: '重命名当前笔记文件', en: 'Rename current note file' },
    'editor.btn.rename': { zh: '重命名', en: 'Rename' },
    'editor.btn.delete_title': { zh: '删除磁盘上的当前源文件', en: 'Move current source file to trash' },
    'editor.btn.delete': { zh: '删除当前笔记', en: 'Delete Current Note' },
    'editor.btn.format_title': {
      zh: '按 tw 格式化当前选区或当前行（Ctrl/⌘+Alt+G）',
      en: 'Format selection or current line using tw (Ctrl/⌘+Alt+G)'
    },
    'editor.btn.format': { zh: '格式化选区', en: 'Format Selection' },
    'editor.btn.settings_title': {
      zh: '设置 tw/sw/ai 和文本缩写（Ctrl/⌘+Alt+,）',
      en: 'Configure tw/sw/ai and text abbreviations (Ctrl/⌘+Alt+,)'
    },
    'editor.btn.settings': { zh: '编辑设置', en: 'Editor Settings' },
    'editor.tab.render': { zh: '渲染', en: 'Render' },
    'editor.tab.warnings': { zh: '诊断', en: 'Diagnostics' },
    'editor.unsaved.switch_to': { zh: '切换到「{tab}」', en: 'switching to "{tab}"' },
    'editor.unsaved.return_to': { zh: '返回「{tab}」', en: 'returning to "{tab}"' },
    'editor.unsaved.leave': { zh: '离开源文件', en: 'leaving the source view' },
    'editor.unsaved.aria': { zh: '未保存的修改', en: 'Unsaved Changes' },
    'editor.unsaved.heading': { zh: '有未保存的修改', en: 'Unsaved Changes' },
    'editor.unsaved.hint': {
      zh: '{action}前需要处理当前修改。',
      en: 'You have unsaved changes before {action}.'
    },
    'editor.unsaved.discard': { zh: '不保存退出', en: 'Discard & Leave' },
    'editor.unsaved.save': { zh: '保存并退出', en: 'Save & Leave' },
    'editor.common.close': { zh: '关闭', en: 'Close' },
    'editor.common.cancel': { zh: '取消', en: 'Cancel' },
    'editor.common.save': { zh: '保存', en: 'Save' },
    'editor.common.apply': { zh: '应用', en: 'Apply' },
    'editor.common.loading': { zh: '正在加载…', en: 'Loading…' },
    'editor.common.load_failed': { zh: '加载失败', en: 'Failed to load' },
    'editor.common.net_err': { zh: '网络错误', en: 'Network error' },
    'editor.common.unknown_err': { zh: '未知错误', en: 'Unknown error' },
    'editor.status.bg_build_failed': { zh: '后台更新失败', en: 'Background update failed' },
    'editor.status.saved': { zh: '已保存', en: 'Saved' },
    'editor.status.sync_failed': { zh: '渲染同步失败: {msg}', en: 'Render sync failed: {msg}' },
    'editor.status.saving': { zh: '保存中…', en: 'Saving…' },
    'editor.status.saved_updating': { zh: '已保存，正在更新渲染…', en: 'Saved, updating render…' },
    'editor.status.refresh_failed': {
      zh: '渲染面板刷新失败，可切到渲染页手动刷新',
      en: 'Failed to refresh render panel; switch to Render tab to reload manually'
    },
    'editor.status.save_failed': { zh: '保存失败', en: 'Save failed' },
    'editor.asset.no_snippet': { zh: '服务端没有返回插入片段', en: 'Server did not return an insertion snippet' },
    'editor.asset.inserted': { zh: '已插入资源引用，请保存退出', en: 'Asset reference inserted; save when done' },
    'editor.paste.temp_unsupported': {
      zh: '临时页面不支持粘贴图片；图片可直接用外部编辑器放进源文件旁边',
      en: 'Pasting images is not supported on temporary pages; place images next to the source file directly'
    },
    'editor.paste.uploading': { zh: '上传图片…', en: 'Uploading image…' },
    'editor.paste.inserted': { zh: '图片已插入，请保存退出', en: 'Image inserted; save when done' },
    'editor.paste.failed': { zh: '上传图片失败', en: 'Failed to upload image' },
    'editor.paste.no_clipboard_api': {
      zh: '浏览器不支持从剪贴板读取，请在编辑区按 Ctrl+V',
      en: 'Browser clipboard read is unavailable; press Ctrl+V inside the editor'
    },
    'editor.paste.reading': { zh: '读取剪贴板…', en: 'Reading clipboard…' },
    'editor.paste.no_image': { zh: '剪贴板里没有图片', en: 'No image found in clipboard' },
    'editor.paste.read_failed': {
      zh: '无法读取剪贴板，请在编辑区按 Ctrl+V 或使用「导入资源」',
      en: 'Cannot read clipboard; press Ctrl+V in the editor or use "Import Asset"'
    },
    'editor.import.hint_html': {
      zh: '资源会保存到当前笔记目录的 <code>_static/</code>，并插入引用。',
      en: 'The asset will be saved into <code>_static/</code> of the current note directory and referenced at cursor.'
    },
    'editor.import.local_file': { zh: '本地文件', en: 'Local file' },
    'editor.import.or_url': { zh: '或资源 URL', en: 'Or asset URL' },
    'editor.import.url_btn': { zh: '导入 URL', en: 'Import URL' },
    'editor.import.failed': { zh: '导入失败', en: 'Import failed' },
    'editor.import.importing': { zh: '导入资源…', en: 'Importing asset…' },
    'editor.import.enter_url': { zh: '请输入资源 URL', en: 'Please enter an asset URL' },
    'editor.import.downloading': { zh: '下载资源…', en: 'Downloading asset…' },
    'editor.import.url_failed': { zh: '导入 URL 失败', en: 'Failed to import URL' },
    'editor.template.hint_html': {
      zh: '在当前笔记目录的 <code>_static/</code> 创建一张空白模板图并插入引用。保存源码后，在渲染页点击图片上的“编辑”按钮，用外部编辑器继续绘制。',
      en: 'Create a blank template image in <code>_static/</code> and insert its reference. After saving, click "Edit" on the image in Render view to draw.'
    },
    'editor.template.kind_label': { zh: '图片类型', en: 'Image type' },
    'editor.template.kind_png': { zh: 'PNG 图片（.png）', en: 'PNG Image (.png)' },
    'editor.template.kind_jpg': { zh: 'JPG 图片（.jpg）', en: 'JPG Image (.jpg)' },
    'editor.template.kind_svg': { zh: 'SVG 矢量图（.svg）', en: 'SVG Vector (.svg)' },
    'editor.template.kind_drawio': { zh: 'draw.io 图纸（.drawio）', en: 'draw.io Diagram (.drawio)' },
    'editor.template.create_btn': { zh: '创建并插入', en: 'Create & Insert' },
    'editor.template.no_source': {
      zh: '当前页面缺少可用的源文件，无法创建模板图片',
      en: 'No writable source file on this page; cannot create template image'
    },
    'editor.template.creating': { zh: '创建模板图片…', en: 'Creating template image…' },
    'editor.template.inserted': {
      zh: '模板图片已插入，请保存源码；保存后可点击图片上的“编辑”绘制',
      en: 'Template image inserted; save source and click "Edit" on the rendered image to draw'
    },
    'editor.template.failed': { zh: '创建模板图片失败', en: 'Failed to create template image' },
    'editor.ref.empty': { zh: '没有匹配的资源。', en: 'No matching assets.' },
    'editor.ref.refs_count': { zh: '引用 {count} 篇', en: 'Referenced by {count}' },
    'editor.ref.unreferenced': { zh: '未引用', en: 'Unreferenced' },
    'editor.ref.summary': {
      zh: '可选 {count} 张 · 当前目录 _static 优先',
      en: '{count} available · current directory _static prioritized'
    },
    'editor.ref.only_md_rst': {
      zh: '只有 Markdown/reST 笔记可以插入图片引用',
      en: 'Image references can only be inserted into Markdown/reST notes'
    },
    'editor.ref.hint': {
      zh: '从工程已有资源中选择；插入后会变成当前笔记的图片引用。',
      en: 'Select from existing project assets to insert image references into the current note.'
    },
    'editor.ref.scope_static': { zh: '当前目录 _static', en: 'Current directory _static' },
    'editor.ref.scope_subtree': { zh: '当前目录及子目录', en: 'Current directory & subdirectories' },
    'editor.ref.scope_orphan': { zh: '未引用资源', en: 'Unreferenced assets' },
    'editor.ref.scope_all': { zh: '全部资源', en: 'All assets' },
    'editor.ref.search_placeholder': {
      zh: '过滤路径（支持 *.png / *.[jpg|png] / *.{jpg,png}）',
      en: 'Filter paths (supports *.png / *.[jpg|png] / *.{jpg,png})'
    },
    'editor.ref.insert_btn': { zh: '确定（插入引用）', en: 'Insert Selected' },
    'editor.ref.load_unavailable': { zh: '无法加载资源。', en: 'Could not load assets.' },
    'editor.ref.inserted_count': {
      zh: '已插入 {count} 条图片引用，请保存退出',
      en: 'Inserted {count} image references; save when done'
    },
    'editor.ex.no_pipe': {
      zh: '不支持 :{name} !{命令}（把缓冲区送给外部命令）；写文件请用 :{name} <文件名>',
      en: ':{name} !<cmd> (piping buffer to shell) is not supported; use :{name} <filename> to write a file'
    },
    'editor.ex.e488': { zh: 'E488: 多余的尾部字符：{extra}', en: 'E488: Trailing characters: {extra}' },
    'editor.mermaid_ex.no_file': {
      zh: 'Mermaid 编辑框中不可用：:{name} <文件名>',
      en: 'Not available in Mermaid editor: :{name} <filename>'
    },
    'editor.mermaid_ex.help': {
      zh: 'Mermaid 编辑框：:w 应用到源文件（不关闭），:wq 应用并关闭，:q 放弃并关闭',
      en: 'Mermaid editor: :w apply without closing, :wq apply & close, :q discard & close'
    },
    'editor.mermaid_ex.unavailable': {
      zh: 'Mermaid 编辑框中不可用：:{name}',
      en: 'Not available in Mermaid editor: :{name}'
    },
    'editor.gq.kind.paragraph': { zh: '普通段落', en: 'Paragraph' },
    'editor.gq.kind.list': { zh: '列表', en: 'List' },
    'editor.gq.kind.quote': { zh: '引用', en: 'Blockquote' },
    'editor.gq.kind.line-block': { zh: '行块', en: 'Line block' },
    'editor.gq.kind.literal': { zh: '裸文本', en: 'Literal block' },
    'editor.gq.kind.table': { zh: '表格', en: 'Table' },
    'editor.gq.kind.keep': { zh: '保持原样', en: 'Keep unchanged' },
    'editor.gq.same': { zh: '（与原文相同）', en: ' (unchanged)' },
    'editor.gq.dialog_title': { zh: '选择格式化方式', en: 'Choose Formatting Style' },
    'editor.gq.dialog_hint': {
      zh: '源文本有歧义，请选择目标格式（与原文相同的那个就是保持不变）。',
      en: 'The selected text is ambiguous; choose a target format (items marked unchanged keep the original text).'
    },
    'editor.gq.original': { zh: '原始', en: 'Original' },
    'editor.gq.formatted': { zh: '格式化', en: 'Formatted' },
    'editor.gq.formatted_as': { zh: 'gq: 已格式化 {kind}', en: 'gq: formatted as {kind}' },
    'editor.gq.no_change': { zh: 'gq: 无需修改', en: 'gq: no changes needed' },
    'editor.gq.empty': { zh: 'gq: 没有可格式化的内容', en: 'gq: nothing to format' },
    'editor.gq.unsuitable': { zh: 'gq: 当前内容不适合自动格式化', en: 'gq: selection is not suitable for automatic formatting' },
    'editor.gq.already_formatted': { zh: 'gq: 无需格式化', en: 'gq: already formatted' },
    'editor.abbrev.none': { zh: '没有缩写', en: 'No abbreviations' },
    'editor.abbrev.undefined': { zh: '未定义', en: 'undefined' },
    'editor.abbrev.cleared': { zh: '已清除所有 Vim 缩写', en: 'Cleared all Vim abbreviations' },
    'editor.abbrev.deleted': { zh: '已删除缩写 {name}', en: 'Removed abbreviation {name}' },
    'editor.fold.title': { zh: '折叠 {start}–{end} 行', en: 'Folded lines {start}–{end}' },
    'editor.settings.colorscheme': { zh: '配色 ', en: 'Colorscheme ' },
    'editor.settings.morning': { zh: 'morning（明亮）', en: 'morning (light)' },
    'editor.settings.afternoon': { zh: 'afternoon（一般）', en: 'afternoon (medium)' },
    'editor.settings.evening': { zh: 'evening（深色）', en: 'evening (dark)' },
    'editor.settings.tw': { zh: 'gq 宽度 tw ', en: 'gq width (tw) ' },
    'editor.settings.sw': { zh: '缩进宽度 sw ', en: 'Indent width (sw) ' },
    'editor.settings.ai': { zh: ' 智能缩进 ai', en: ' Auto-indent (ai)' },
    'editor.settings.abbr_label': {
      zh: '文本缩写（每行：缩写 全文；<CR> 表示换行）',
      en: 'Abbreviations (one per line: abbr expansion; <CR> for newline)'
    },
    'editor.settings.invalid': { zh: '设置值无效', en: 'Invalid setting values' },
    'editor.settings.saved': { zh: '编辑设置已保存', en: 'Editor settings saved' },
    'editor.ex.need_vim': {
      zh: '编辑器命令需要先开启 Vim 键位（源文件工具栏「Vim 键位」）',
      en: 'Editor commands require Vim mode (enable "Vim" in the source toolbar)'
    },
    'editor.colo.unknown': { zh: '未知配色: {name}', en: 'Unknown colorscheme: {name}' },
    'editor.colo.current': { zh: '配色: {name}', en: 'Colorscheme: {name}' },
    'editor.set.invalid': { zh: '无效设置: {arg}', en: 'Invalid option: {arg}' },
    'editor.write.writing': { zh: '写入 {path}…', en: 'Writing {path}…' },
    'editor.write.written': { zh: '"{path}" {lines} 行已写入', en: '"{path}" {lines}L written' },
    'editor.write.failed': { zh: '写入失败', en: 'Write failed' },
    'editor.no_button': { zh: '当前没有可用的按钮: {id}', en: 'Button not available: {id}' },
    'editor.confirm_lose_unsaved': {
      zh: '当前笔记有未保存的修改；继续「{action}」将放弃这些修改（不会写入当前文件）。\n\n确定继续吗？',
      en: 'Current note has unsaved changes; continuing with "{action}" will discard them.\n\nContinue?'
    },
    'editor.new.prompt': {
      zh: '请输入新文件名（与当前笔记在同一目录）。\n使用 .md 或 .rst；不写后缀则与当前笔记类型相同。',
      en: 'Enter new filename (in the same directory as current note).\nUse .md or .rst; omit extension to use current note format.'
    },
    'editor.new.empty': { zh: '未输入文件名', en: 'No filename entered' },
    'editor.new.creating': { zh: '创建中…', en: 'Creating…' },
    'editor.new.failed': { zh: '创建失败', en: 'Failed to create note' },
    'editor.new.no_url': {
      zh: '创建成功，但没有返回可打开的地址',
      en: 'Created, but server did not return an openable URL'
    },
    'editor.rename.save_first': {
      zh: '请先保存当前修改，再重命名文件',
      en: 'Save current changes before renaming the file'
    },
    'editor.rename.prompt': {
      zh: '新的文件名（可以只写主文件名）',
      en: 'New filename (extension optional)'
    },
    'editor.rename.renaming': { zh: '正在重命名…', en: 'Renaming…' },
    'editor.rename.no_url': { zh: '服务端没有返回新文件地址', en: 'Server did not return new file URL' },
    'editor.rename.failed': { zh: '重命名失败', en: 'Rename failed' },
    'editor.delete.confirm': {
      zh: '确定删除当前笔记吗？源文件将移到工程回收站（.NoteManager/trash），生成的 HTML 会从站点移除。',
      en: 'Delete current note? The source file will be moved to project trash (.NoteManager/trash) and removed from the site.'
    },
    'editor.delete.dirty_prefix': {
      zh: '当前有未保存的修改（删除后不会保存到磁盘）。\n\n',
      en: 'You have unsaved changes (they will not be saved if deleted).\n\n'
    },
    'editor.delete.deleting': { zh: '删除中…', en: 'Deleting…' },
    'editor.delete.failed': { zh: '删除失败', en: 'Delete failed' },
    'editor.init_failed': { zh: '编辑器初始化失败：{msg}', en: 'Editor initialization failed: {msg}' }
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

  /* 旧版缓存的整页 HTML 可能没有这两个按钮；注入后只需更新 _static/nm-editor.js 即可生效 */
  var NM_BTN_STYLE =
    'padding:6px 8px;border-radius:4px;cursor:pointer;font-size:15px;font-family:inherit;';
  var NM_NEW_STYLE =
    NM_BTN_STYLE + 'background:#3d4451;color:#e0e0e0;border:1px solid #5c6370;';
  var NM_DEL_STYLE =
    NM_BTN_STYLE +
    'background:#3d4451;color:#e5a3a3;border:1px solid #8b4d4d;margin-left:0;';

  function ensureNoteToolbarButtons() {
    if ((window.NM_PROFILE || {}).flavor === 'temp') return;  /* 临时页只有保存/命令行/Vim 和通用编辑 */
    var tb = document.querySelector('.nm-source-toolbar');
    if (!tb) return;
    var save = document.getElementById('nm-source-save');
    if (!save) return;
    var after = save;
    function add(id, titleKey, textKey, style) {
      var title = _t(titleKey);
      var text = _t(textKey);
      var existing = document.getElementById(id);
      if (existing) {
        existing.setAttribute('data-i18n-title', titleKey);
        existing.setAttribute('data-i18n-aria-label', textKey);
        existing.title = title;
        existing.setAttribute('aria-label', text);
        after = existing;
        return;
      }
      var icons = {
        'nm-source-new': 'new', 'nm-source-paste-image': 'image',
        'nm-source-import': 'import', 'nm-source-template-image': 'template-image',
        'nm-source-reference': 'reference',
        'nm-source-rename': 'rename', 'nm-source-delete': 'delete'
      };
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.id = id;
      btn.className = 'nm-source-secondary nm-icon-btn';
      btn.title = title;
      btn.setAttribute('aria-label', text);
      btn.setAttribute('data-i18n-title', titleKey);
      btn.setAttribute('data-i18n-aria-label', textKey);
      if (window.NmIcons) window.NmIcons.set(btn, icons[id] || 'new', text, title);
      else btn.textContent = text;
      btn.style.cssText = style || NM_NEW_STYLE;
      after.insertAdjacentElement('afterend', btn);
      after = btn;
    }
    add('nm-source-new', 'editor.btn.new_title', 'editor.btn.new', NM_NEW_STYLE);
    add('nm-source-paste-image', 'editor.btn.paste_title', 'editor.btn.paste', NM_NEW_STYLE);
    add('nm-source-import', 'editor.btn.import_title', 'editor.btn.import', NM_NEW_STYLE);
    add('nm-source-template-image', 'editor.btn.template_title', 'editor.btn.template', NM_NEW_STYLE);
    add('nm-source-reference', 'editor.btn.ref_title', 'editor.btn.ref', NM_NEW_STYLE);
    add('nm-source-rename', 'editor.btn.rename_title', 'editor.btn.rename', NM_NEW_STYLE);
    add('nm-source-delete', 'editor.btn.delete_title', 'editor.btn.delete', NM_DEL_STYLE);
  }

  /* RST 装饰行判定（标题下划线等）与模式、gq、标题折叠共用核心实现；
     这里只做一次委托，避免可编辑/只读两个脚本各维护一份规则。 */
  function nmRstAdornment(text) {
    return !!(window.NmSourceView && window.NmSourceView.rstAdornment &&
              window.NmSourceView.rstAdornment(text));
  }

  document.addEventListener('DOMContentLoaded', function () {
    try {
    /* 门禁与创建都交给 Profile：只读页由 nm-source-view.js 自动挂载，
       这里只在运行时可编辑（工程页 + /p/N/ 通道）时挂可编辑超集。 */
    var p = window.NM_PROFILE || {};
    if (typeof window.NmSourceView === 'undefined') return;
    var caps = window.NmSourceView.capabilities ? window.NmSourceView.capabilities() : null;
    if (!caps || !caps.editable) return;

    var cfg = p;
    var srcEl = document.getElementById('nm-source-json');
    var mountEl = document.getElementById('nm-editor-mount');
    if (!srcEl || !mountEl) return;

    var initial = '';
    try {
      initial = JSON.parse(srcEl.textContent);
    } catch (e2) {
      initial = '';
    }
    if (typeof initial !== 'string') initial = '';

    var ext = (cfg.source_ext || '').toLowerCase();

    /* 工程号来自 Profile 解析器（URL /p/N/）；保存、粘贴、新建等 API 都携带它。
       旧版从 URL 正则解析（projectFromPath），统一重构后曾遗漏声明，
       导致 :w / :wq 抛 ReferenceError: project is not defined。 */
    var project = cfg.project_num != null ? cfg.project_num : -1;
    var isTemp = cfg.flavor === 'temp';

    /* 隐藏末行伪空行；保存时由 NmSourceView 的挂载约定补回结尾换行。
       NmSourceView 已按 profile 自动挂载同一个实例；这里只接管可写能力，
       不再创建第二个编辑器。 */
    var editorInitial = initial.replace(/\r?\n$/, '');
    var cm = window.__nmCM || window.NmSourceView.mount({readOnly: false});
    if (!cm) return;

    window.__nmCM = cm;
    window.__nmInitialSource = editorInitial;
    window.__nmDirty = false;

    var decoratedLiteralLines = [];
    var decoratedQuoteLines = [];
    var sourceDecorateTimer = null;
    function clearSourceBlockLines() {
      decoratedLiteralLines.forEach(function (handle) {
        cm.removeLineClass(handle, 'background', 'nm-source-literal-line');
      });
      decoratedQuoteLines.forEach(function (handle) {
        cm.removeLineClass(handle, 'background', 'nm-source-quote-line');
      });
      decoratedLiteralLines = [];
      decoratedQuoteLines = [];
    }
    function updateSourceBlockLines() {
      if (!cm || (ext !== '.rst' && ext !== '.md')) return;
      var literal = [];
      var quote = [];
      if (ext === '.rst') {
        var pending = false;
        var inLiteral = false;
        var literalIndent = 0;
        for (var i = 0; i < cm.lineCount(); i++) {
          var text = cm.getLine(i) || '';
          if (inLiteral) {
            if (!text.trim()) { literal.push(i); continue; }
            var indent = (text.match(/^\s*/) || [''])[0].length;
            if (indent >= literalIndent) { literal.push(i); continue; }
            inLiteral = false;
          }
          if (pending) {
            if (!text.trim()) continue;
            if (/^\s+\S/.test(text)) {
              inLiteral = true;
              literalIndent = (text.match(/^\s*/) || [''])[0].length;
              literal.push(i);
              pending = false;
              continue;
            }
            pending = false;
          }
          if (/::\s*$/.test(text)) pending = true;
          if (/^\s*\|/.test(text)) quote.push(i);
        }
      } else {
        var fence = null;
        for (var j = 0; j < cm.lineCount(); j++) {
          var lineText = cm.getLine(j) || '';
          var fenceMatch = /^\s*(```|~~~)/.test(lineText);
          if (fenceMatch) {
            literal.push(j);
            fence = fence ? null : (lineText.match(/^\s*(```|~~~)/) || ['', '```'])[1];
            continue;
          }
          if (fence) { literal.push(j); continue; }
          if (/^\s*>/.test(lineText)) quote.push(j);
        }
      }
      clearSourceBlockLines();
      decoratedLiteralLines = [];
      decoratedQuoteLines = [];
      literal.forEach(function (line) {
        decoratedLiteralLines.push(cm.addLineClass(line, 'background', 'nm-source-literal-line'));
      });
      quote.forEach(function (line) {
        decoratedQuoteLines.push(cm.addLineClass(line, 'background', 'nm-source-quote-line'));
      });
    }
    updateSourceBlockLines();
    cm.on('changes', function () {
      clearTimeout(sourceDecorateTimer);
      sourceDecorateTimer = setTimeout(updateSourceBlockLines, 120);
    });

    function recomputeDirty() {
      window.__nmDirty = cm.getValue() !== window.__nmInitialSource;
    }

    cm.on('change', function () {
      recomputeDirty();
    });

    window.addEventListener('beforeunload', function (e) {
      if (!window.__nmDirty) return;
      e.preventDefault();
      e.returnValue = '';
    });

    var sourcePanel = document.getElementById('nm-panel-source');
    function sourcePanelVisible() {
      if (!sourcePanel) return false;
      return (
        sourcePanel.classList.contains('active') ||
        (document.body.classList && (document.body.classList.contains('nm-split') ||
          document.body.classList.contains('nm-split-diag')))
      );
    }

    var tabsLeft = document.querySelector('.nm-tabs-left');
    if (tabsLeft) {
      tabsLeft.addEventListener(
        'click',
        function (e) {
          var tab = e.target.closest && e.target.closest('.nm-tab');
          if (!tab) return;
          var name = tab.getAttribute('data-tab');
          if (!name || name === 'source') return;
          if (!sourcePanelVisible()) return;
          if (!window.__nmDirty) return;
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          var tabLabel = name === 'render' ? _t('editor.tab.render')
            : (name === 'warnings' ? _t('editor.tab.warnings') : name);
          askUnsaved(_t('editor.unsaved.switch_to', {tab: tabLabel})).then(function (choice) {
            if (choice === 'save') {
              saveSource();
            } else if (choice === 'discard') {
              discardSourceChanges();
              var target = document.querySelector('.nm-tab[data-tab="' + name + '"]');
              if (target) target.click();
            }
          });
        },
        true
      );
    }

    var saveBtn = document.getElementById('nm-source-save');
    ensureNoteToolbarButtons();
    var statusEl = document.getElementById('nm-source-status');

    function setStatus(msg, isErr) {
      if (!statusEl) return;
      statusEl.textContent = msg || '';
      statusEl.style.color = isErr ? '#f88' : '#98c379';
    }

    /* 分屏时源码和渲染并排，状态栏在源码侧，用户很可能只盯着渲染结果。
       用一个浮在渲染面板左上角的小提示表达“保存/渲染进度”，不挡操作。 */
    var renderNoticeEl = null;
    var renderNoticeTimer = null;
    function ensureRenderNotice() {
      if (renderNoticeEl) return renderNoticeEl;
      renderNoticeEl = document.createElement('div');
      renderNoticeEl.className = 'nm-render-notice';
      renderNoticeEl.innerHTML =
        '<span class="nm-spinner"></span><span class="nm-render-notice-text"></span>';
      renderNoticeEl.style.display = 'none';
      document.body.appendChild(renderNoticeEl);
      return renderNoticeEl;
    }
    function placeRenderNotice() {
      if (!renderNoticeEl || !renderNoticeEl.classList.contains('show')) return;
      var panel = document.getElementById('nm-panel-render');
      if (!panel) return;
      var rect = panel.getBoundingClientRect();
      var left = rect.width > 40 ? rect.left + 12 : 12;
      var top = rect.height > 40 ? rect.top + 12 : 12;
      renderNoticeEl.style.left = Math.max(12, left) + 'px';
      renderNoticeEl.style.top = Math.max(12, top) + 'px';
    }
    function showRenderNotice(msg, isErr, autoHideMs) {
      var el = ensureRenderNotice();
      var textEl = el.querySelector('.nm-render-notice-text');
      if (textEl) textEl.textContent = msg || '';
      el.classList.toggle('error', !!isErr);
      el.classList.add('show');
      el.style.display = 'flex';
      placeRenderNotice();
      clearTimeout(renderNoticeTimer);
      if (autoHideMs) {
        renderNoticeTimer = setTimeout(function () {
          if (renderNoticeEl) {
            renderNoticeEl.classList.remove('show');
            renderNoticeEl.style.display = 'none';
          }
        }, autoHideMs);
      }
    }
    function hideRenderNotice() {
      if (renderNoticeEl) {
        renderNoticeEl.classList.remove('show');
        renderNoticeEl.style.display = 'none';
      }
    }
    window.addEventListener('resize', placeRenderNotice);
    document.addEventListener('nm-build-failed', function (e) {
      var msg = (e && e.detail) || _t('editor.status.bg_build_failed');
      showRenderNotice(msg, true, 12000);
    });

    // 分屏保存后渲染面板局部刷新的结果反馈（__nmRefreshRenderPanel 派发）。
    document.addEventListener('nm-render-refreshed', function (e) {
      var d = e && e.detail;
      if (d && d.ok) {
        if (!window.__nmDirty && window.__nmSaveNoticeActive) {
          // 只报告“当前渲染是否已经追上保存”。后台索引/关系更新不弹给用户，
          // 由 daemon 日志定位；否则用户会以为当前渲染一直不是最新的。
          window.__nmSaveNoticeActive = false;
          window.__nmSelfSaveRenderDone = true;
          var savedText = _t('editor.status.saved');
          setStatus(savedText);
          showRenderNotice(savedText, false, 1200);
        }
      } else {
        window.__nmSaveNoticeActive = false;
        var msg = (d && d.error) || _t('editor.common.unknown_err');
        var failMsg = _t('editor.status.sync_failed', {msg: msg});
        setStatus(failMsg, true);
        showRenderNotice(failMsg, true, 8000);
      }
    });

    function askUnsaved(action) {
      return new Promise(function (resolve) {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        overlay.innerHTML =
          '<div class="nm-note-dialog" role="dialog" aria-label="' + _t('editor.unsaved.aria') + '">' +
            '<div class="nm-note-head"><h2>' + _t('editor.unsaved.heading') + '</h2>' +
              '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
            '<p class="nm-import-hint">' + _t('editor.unsaved.hint', {action: action || _t('editor.unsaved.leave')}) + '</p>' +
            '<div class="nm-note-actions">' +
              '<button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
              '<button type="button" class="nm-note-danger" data-unsaved="discard">' + _t('editor.unsaved.discard') + '</button>' +
              '<button type="button" class="nm-note-primary" data-unsaved="save">' + _t('editor.unsaved.save') + '</button>' +
            '</div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        function done(value) {
          if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
          document.body.classList.remove('nm-note-open');
          resolve(value);
        }
        overlay.querySelector('.nm-note-close').addEventListener('click', function () { done('cancel'); });
        overlay.querySelector('.nm-note-cancel').addEventListener('click', function () { done('cancel'); });
        overlay.querySelector('[data-unsaved="discard"]').addEventListener('click', function () { done('discard'); });
        overlay.querySelector('[data-unsaved="save"]').addEventListener('click', function () { done('save'); });
        overlay.addEventListener('mousedown', function (event) {
          if (event.target === overlay) done('cancel');
        });
        overlay.addEventListener('keydown', function (event) {
          if (event.key === 'Escape') done('cancel');
        });
        var save = overlay.querySelector('[data-unsaved="save"]');
        if (save) save.focus();
      });
    }

    function discardSourceChanges() {
      if (typeof window.__nmInitialSource === 'string' && cm.getValue() !== window.__nmInitialSource) {
        cm.setValue(window.__nmInitialSource);
      }
      window.__nmDirty = false;
    }

    function saveSource(options) {
      options = options || {};
      if (!options.stay && document.body.classList.contains('nm-split-diag')) {
        try { sessionStorage.setItem('nm-return-view', 'warnings'); } catch (e) {}
      }
      if (!options.stay && document.body.classList.contains('nm-split')) {
        try {
          var srcScroller = cm.getScrollerElement && cm.getScrollerElement();
          var renderEl = document.getElementById('nm-panel-render');
          sessionStorage.setItem('nm-split-restore', JSON.stringify({
            sourceScroll: srcScroller ? srcScroller.scrollTop : 0,
            renderScroll: renderEl ? renderEl.scrollTop : 0,
            ts: Date.now()
          }));
        } catch (e) {}
      }
      if (options.stay) window.__nmSuppressBuildReload = true;
      /* 这次保存触发的 build_complete 只做渲染面板局部刷新，不整页 reload：
         全局产物在页面返回之后才建完，事件到达时页面已经不是 dirty，旧的“靠 dirty
         拦住 reload”不成立。窗口取得比后台索引重建长得多；窗口内到达的构建事件都由
         __nmRefreshRenderPanel 消化。 */
      window.__nmSelfSaveBuildUntil = Date.now() + 600000;
      window.__nmSelfSaveBuildSeen = false;
      window.__nmSelfSaveGlobalsPending = true;
      window.__nmSaveNoticeActive = true;
      window.__nmSelfSaveRenderDone = false;
      var savingMsg = _t('editor.status.saving');
      setStatus(savingMsg);
      showRenderNotice(savingMsg, false, 0);
      var saveUrl = isTemp ? '/api/save_temp_source' : '/api/save_source';
      var saveBody = isTemp
        ? {temp_key: cfg.temp_key, content: cm.getValue() + (initial.endsWith('\n') ? '\n' : '')}
        : {project: project, source_rel_path: cfg.source_rel,
           content: cm.getValue() + (initial.endsWith('\n') ? '\n' : '')};
      fetch(saveUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify(saveBody),
      })
        .then(function (r) {
          if (!r.ok) {
            return r.text().then(function (t) {
              throw new Error(t || 'HTTP ' + r.status);
            });
          }
          return r.json();
        })
        .then(function (d) {
          if (d.ok) {
            window.__nmInitialSource = cm.getValue();
            window.__nmDirty = false;
            /* globals_pending=false：内容没变或首次构建已经整站建完，没有后台阶段。
               后台 build_complete 若比这个响应先到（极小概率），按已看到处理，避免
               状态栏永远停在“后台更新索引…”。 */
            var pending = d.globals_pending !== false && !window.__nmSelfSaveBuildSeen;
            window.__nmSelfSaveGlobalsPending = pending;
            /* 只有确实还在等后台阶段才维持“不整页 reload”的窗口；seen=true 说明
               build_complete 已经先到并处理过了，再挂 10 分钟会误伤后面的外部构建。 */
            window.__nmSelfSaveBuildUntil = pending ? Date.now() + 600000 : 0;
            if (options.stay) {
              var updMsg = _t('editor.status.saved_updating');
              setStatus(updMsg);
              showRenderNotice(updMsg, false, 0);
              try { cm.focus(); } catch (e) {}
              // 分屏时页面阶段已经写好当前页 HTML，立即局部刷新渲染面板；
              // 不能等后台 build_complete，否则源码和渲染会短暂/长时间不同步。
              var stayRefreshed = false;
              try {
                stayRefreshed = window.__nmRefreshRenderPanel && window.__nmRefreshRenderPanel();
              } catch (e) {}
              if (!stayRefreshed) {
                window.__nmSaveNoticeActive = false;
                showRenderNotice(_t('editor.status.refresh_failed'), true, 8000);
              }
              // 后台全局阶段完成前保持源码页签不整页 reload；其余事件仍走
              // __nmSelfSaveBuildUntil 的窗口判断。
              setTimeout(function () {
                window.__nmSuppressBuildReload = false;
              }, 3000);
              return;
            }
            window.__nmSuppressBuildReload = false;
            if (options.quit && window.nmExitSplit) window.nmExitSplit();
            switchToRenderTab();
            var updMsg2 = _t('editor.status.saved_updating');
            setStatus(updMsg2);
            showRenderNotice(updMsg2, false, 0);
            /* 保存后不整页 reload：直接取回新产物换掉渲染面板（和分屏保存同一条路）。
               整页 reload 偶发拿到浏览器的旧副本（Firefox 下反复出现“保存后渲染没变”），
               局部刷新走 fetch(cache: 'reload') 不经过页面缓存；失败再退回 reload。 */
            var refreshed = false;
            try { refreshed = window.__nmRefreshRenderPanel && window.__nmRefreshRenderPanel(); } catch (e) {}
            if (!refreshed) { window.location.reload(); return; }
            Promise.resolve(refreshed).then(function (ok) {
              if (!ok) { window.location.reload(); return; }
            }).catch(function () { window.location.reload(); });
          } else {
            window.__nmSelfSaveBuildUntil = 0;
            window.__nmSelfSaveGlobalsPending = false;
            window.__nmSaveNoticeActive = false;
            window.__nmSelfSaveRenderDone = false;
            window.__nmSuppressBuildReload = false;
            var saveFailMsg = d.error || _t('editor.status.save_failed');
            setStatus(saveFailMsg, true);
            showRenderNotice(saveFailMsg, true, 8000);
          }
        })
        .catch(function (err) {
          window.__nmSelfSaveBuildUntil = 0;
          window.__nmSelfSaveGlobalsPending = false;
          window.__nmSaveNoticeActive = false;
          window.__nmSelfSaveRenderDone = false;
          window.__nmSuppressBuildReload = false;
          try { sessionStorage.removeItem('nm-split-restore'); } catch (e) {}
          var msg = err && err.message ? err.message : _t('editor.common.net_err');
          setStatus(msg, true);
          showRenderNotice(msg, true, 8000);
        });
    }

    if (saveBtn) {
      saveBtn.addEventListener('click', function () {
        saveSource();
      });
    }

    var importOverlay = null;

    function insertAssetResult(d) {
      var line = ext === '.rst' ? d.insert_rst : d.insert_markdown;
      if (!line) {
        setStatus(_t('editor.asset.no_snippet'), true);
        return false;
      }
      cm.replaceSelection(line + '\n');
      recomputeDirty();
      setStatus(_t('editor.asset.inserted'));
      return true;
    }

    /* 上传/导入资源期间抑制整页刷新：服务端把文件写进 _static 之后可能有 build_complete 到达
       （别的标签页/外部编辑这时触发构建；daemon 自己的写入已在服务端静默），而响应要等资源
       同步完才回来——此时编辑器还没被标成“有未保存修改”，build_complete 处理器会整页 reload，
       刚插入的引用随旧文档一起丢了（Ctrl+V 粘贴图片“直接退出编辑、没生效”）。抑制窗口内到达的
       build_complete 只做渲染面板局部刷新（和 :w 留在编辑框同一条路），请求结束后再留 3 秒。 */
    var buildReloadSuppressTimer = null;
    function suppressBuildReloadWhile(start) {
      window.__nmSuppressBuildReload = true;          /* 先置位，再发请求 */
      if (buildReloadSuppressTimer) clearTimeout(buildReloadSuppressTimer);
      function release() {
        if (buildReloadSuppressTimer) clearTimeout(buildReloadSuppressTimer);
        buildReloadSuppressTimer = setTimeout(function () {
          buildReloadSuppressTimer = null;
          window.__nmSuppressBuildReload = false;
        }, 3000);
      }
      var promise;
      try { promise = start(); } catch (e) { promise = Promise.reject(e); }
      return promise.then(function (v) { release(); return v; }, function (e) { release(); throw e; });
    }

    function uploadPasteFile(file) {
      if (isTemp) {
        setStatus(_t('editor.paste.temp_unsupported'), true);
        return;
      }
      var fd = new FormData();
      fd.append('project', String(project));
      fd.append('source_rel_path', cfg.source_rel);
      fd.append('file', file, file.name || 'paste.png');
      setStatus(_t('editor.paste.uploading'));
      suppressBuildReloadWhile(function () { return fetch('/api/paste_image', { method: 'POST', body: fd }); })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(function (d) {
          if (insertAssetResult(d)) setStatus(_t('editor.paste.inserted'));
        })
        .catch(function (err) {
          setStatus(err && err.message ? err.message : _t('editor.paste.failed'), true);
        });
    }

    function pasteImageFromClipboard() {
      if (!navigator.clipboard || typeof navigator.clipboard.read !== 'function') {
        setStatus(_t('editor.paste.no_clipboard_api'), true);
        return;
      }
      setStatus(_t('editor.paste.reading'));
      navigator.clipboard.read().then(function (items) {
        for (var i = 0; i < items.length; i++) {
          var types = items[i].types || [];
          for (var j = 0; j < types.length; j++) {
            if (types[j].indexOf('image/') !== 0) continue;
            return items[i].getType(types[j]).then(function (blob) {
              var f = new File([blob], 'paste' + (blob.type === 'image/jpeg' ? '.jpg' : '.png'), {
                type: blob.type,
              });
              uploadPasteFile(f);
            });
          }
        }
        setStatus(_t('editor.paste.no_image'), true);
      }).catch(function () {
        setStatus(_t('editor.paste.read_failed'), true);
      });
    }

    function ensureImportDialog() {
      if (importOverlay) return;
      importOverlay = document.createElement('div');
      importOverlay.className = 'nm-note-overlay';
      importOverlay.hidden = true;
      var importTitle = _t('editor.btn.import');
      importOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + importTitle + '">' +
        '<div class="nm-note-head"><h2>' + importTitle + '</h2>' +
        '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
        '<p class="nm-import-hint">' + _t('editor.import.hint_html') + '</p>' +
        '<div class="nm-note-field"><label>' + _t('editor.import.local_file') + '</label>' +
        '<input type="file" id="nm-import-file"></div>' +
        '<div class="nm-note-field"><label for="nm-import-url">' + _t('editor.import.or_url') + '</label>' +
        '<input type="url" id="nm-import-url" placeholder="https://example.com/image.png" autocomplete="off"></div>' +
        '<div class="nm-note-error" id="nm-import-error" hidden></div>' +
        '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
        '<button type="button" class="nm-note-primary" id="nm-import-url-btn">' + _t('editor.import.url_btn') + '</button></div>' +
        '</div>';
      document.body.appendChild(importOverlay);
      importOverlay.addEventListener('mousedown', function (event) {
        if (event.target === importOverlay) closeImportDialog();
      });
      importOverlay.querySelector('.nm-note-close').addEventListener('click', closeImportDialog);
      importOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeImportDialog);
      importOverlay.querySelector('#nm-import-file').addEventListener('change', function () {
        if (this.files && this.files[0]) uploadImportFile(this.files[0]);
      });
      importOverlay.querySelector('#nm-import-url-btn').addEventListener('click', importFromUrl);
      importOverlay.querySelector('#nm-import-url').addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          importFromUrl();
        }
      });
    }

    function setImportError(text) {
      var err = importOverlay && importOverlay.querySelector('#nm-import-error');
      if (!err) return;
      err.textContent = text || '';
      err.hidden = !text;
    }

    function closeImportDialog() {
      if (!importOverlay) return;
      importOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }

    function openImportDialog() {
      ensureImportDialog();
      importOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
      setImportError('');
      var file = importOverlay.querySelector('#nm-import-file');
      if (file) file.value = '';
      var url = importOverlay.querySelector('#nm-import-url');
      if (url) url.value = '';
      setTimeout(function () { if (url) url.focus(); }, 0);
    }

    var templateOverlay = null;

    function ensureTemplateDialog() {
      if (templateOverlay) return;
      templateOverlay = document.createElement('div');
      templateOverlay.className = 'nm-note-overlay';
      templateOverlay.hidden = true;
      var tplTitle = _t('editor.btn.template');
      templateOverlay.innerHTML = '<div class="nm-note-dialog" role="dialog" aria-label="' + tplTitle + '">' +
        '<div class="nm-note-head"><h2>' + tplTitle + '</h2>' +
        '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
        '<p class="nm-import-hint">' + _t('editor.template.hint_html') + '</p>' +
        '<div class="nm-note-field"><label for="nm-template-kind">' + _t('editor.template.kind_label') + '</label>' +
        '<select id="nm-template-kind">' +
        '<option value="png">' + _t('editor.template.kind_png') + '</option>' +
        '<option value="jpg">' + _t('editor.template.kind_jpg') + '</option>' +
        '<option value="svg">' + _t('editor.template.kind_svg') + '</option>' +
        '<option value="drawio">' + _t('editor.template.kind_drawio') + '</option>' +
        '</select></div>' +
        '<div class="nm-note-error" id="nm-template-error" hidden></div>' +
        '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
        '<button type="button" class="nm-note-primary" id="nm-template-create">' + _t('editor.template.create_btn') + '</button></div>' +
        '</div>';
      document.body.appendChild(templateOverlay);
      templateOverlay.addEventListener('mousedown', function (event) {
        if (event.target === templateOverlay) closeTemplateDialog();
      });
      templateOverlay.querySelector('.nm-note-close').addEventListener('click', closeTemplateDialog);
      templateOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeTemplateDialog);
      templateOverlay.querySelector('#nm-template-create').addEventListener('click', createTemplateImage);
      templateOverlay.querySelector('#nm-template-kind').addEventListener('keydown', function (event) {
        if (event.key === 'Enter') {
          event.preventDefault();
          createTemplateImage();
        }
      });
    }

    function setTemplateError(text) {
      var err = templateOverlay && templateOverlay.querySelector('#nm-template-error');
      if (!err) return;
      err.textContent = text || '';
      err.hidden = !text;
    }

    function closeTemplateDialog() {
      if (!templateOverlay) return;
      templateOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }

    function openTemplateDialog() {
      if ((!isTemp && project < 0) || (isTemp && !cfg.source_path)) {
        setStatus(_t('editor.template.no_source'), true);
        return;
      }
      ensureTemplateDialog();
      templateOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
      setTemplateError('');
      var kind = templateOverlay.querySelector('#nm-template-kind');
      if (kind) kind.value = 'png';
      setTimeout(function () { if (kind) kind.focus(); }, 0);
    }
    window.nmOpenTemplateDialog = openTemplateDialog;

    function createTemplateImage(kindOverride) {
      var kind = typeof kindOverride === 'string' && kindOverride
        ? kindOverride
        : (templateOverlay ? templateOverlay.querySelector('#nm-template-kind').value : 'png');
      kind = String(kind || 'png').toLowerCase();
      var btn = templateOverlay ? templateOverlay.querySelector('#nm-template-create') : null;
      if (btn) btn.disabled = true;
      if (templateOverlay) setTemplateError('');
      setStatus(_t('editor.template.creating'));
      suppressBuildReloadWhile(function () {
        return fetch(isTemp ? '/api/temp_template_image' : '/api/template_image', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(isTemp ? {
            temp_key: cfg.temp_key,
            kind: kind
          } : {
            project: project,
            source_rel_path: cfg.source_rel,
            kind: kind
          }),
        });
      }).then(function (r) {
        return r.json().then(function (d) {
          if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
          return d;
        });
      }).then(function (d) {
        if (insertAssetResult(d)) {
          if (templateOverlay && !templateOverlay.hidden) closeTemplateDialog();
          setStatus(_t('editor.template.inserted'));
        }
      }).catch(function (err) {
        var msg = err && err.message ? err.message : _t('editor.template.failed');
        if (templateOverlay) setTemplateError(msg);
        setStatus(msg, true);
      }).finally(function () {
        if (btn) btn.disabled = false;
      });
    }
    window.nmCreateTemplateImage = createTemplateImage;

    var referenceOverlay = null;
    var referenceItems = [];

    function refEncodePath(path) {
      return String(path || '').split('/').map(encodeURIComponent).join('/');
    }

    function refFormatSize(size) {
      size = Number(size) || 0;
      if (size < 1024) return size + ' B';
      if (size < 1024 * 1024) return (size / 1024).toFixed(1) + ' KB';
      return (size / 1024 / 1024).toFixed(1) + ' MB';
    }

    function referenceRelative(sourceRel, assetRel) {
      var from = String(sourceRel || '').split('/').slice(0, -1);
      var to = String(assetRel || '').split('/');
      var common = 0;
      while (common < from.length && common < to.length && from[common] === to[common]) common++;
      var out = [];
      for (var i = common; i < from.length; i++) out.push('..');
      return out.concat(to.slice(common)).join('/');
    }

    function referenceScope(item) {
      var scope = referenceOverlay.querySelector('#nm-reference-scope').value;
      var source = String(cfg.source_rel || '').replace(/\\/g, '/');
      var dir = source.indexOf('/') >= 0 ? source.slice(0, source.lastIndexOf('/')) : '';
      var staticPrefix = (dir ? dir + '/' : '') + '_static/';
      if (scope === 'static') return item.path.indexOf(staticPrefix) === 0;
      if (scope === 'subtree') {
        if (!dir) return true;
        return item.path === dir || item.path.indexOf(dir + '/') === 0;
      }
      if (scope === 'orphan') return !Number(item.reference_count || 0);
      return true;
    }

    function referenceGlobMatch(path, query) {
      if (!query) return true;
      if (!/[*?[{]/.test(query)) {
        return path.toLowerCase().indexOf(query.toLowerCase()) >= 0;
      }
      var pattern = query.replace(/\\/g, '/');
      var out = '^';
      function escapeChar(ch) {
        return /[.+^${}()|[\]\\]/.test(ch) ? '\\' + ch : ch;
      }
      for (var i = 0; i < pattern.length; i++) {
        var ch = pattern[i];
        if (ch === '*') {
          out += '.*';
        } else if (ch === '?') {
          out += '.';
        } else if (ch === '[') {
          var close = pattern.indexOf(']', i + 1);
          if (close < 0) {
            out += '\\[';
          } else {
            var body = pattern.slice(i + 1, close);
            if (body.indexOf('|') >= 0) {
              out += '(?:' + body.split('|').map(function (part) {
                return part.split('').map(escapeChar).join('');
              }).join('|') + ')';
            } else {
              out += '[' + body.replace(/\\/g, '\\\\') + ']';
            }
            i = close;
          }
        } else if (ch === '{') {
          var braceClose = pattern.indexOf('}', i + 1);
          if (braceClose < 0) {
            out += '\\{';
          } else {
            out += '(?:' + pattern.slice(i + 1, braceClose).split(',').map(function (part) {
              return part.split('').map(escapeChar).join('');
            }).join('|') + ')';
            i = braceClose;
          }
        } else {
          out += escapeChar(ch);
        }
      }
      out += '$';
      try {
        return new RegExp(out, 'i').test(path);
      } catch (e) {
        return path.toLowerCase().indexOf(query.toLowerCase()) >= 0;
      }
    }

    function renderReferenceList() {
      if (!referenceOverlay) return;
      var query = String(referenceOverlay.querySelector('#nm-reference-search').value || '')
        .trim().toLowerCase();
      var list = referenceOverlay.querySelector('#nm-reference-list');
      var summary = referenceOverlay.querySelector('#nm-reference-summary');
      var insert = referenceOverlay.querySelector('#nm-reference-insert');
      list.textContent = '';
      var visible = referenceItems.filter(function (item) {
        return referenceScope(item) && referenceGlobMatch(item.path, query);
      });
      if (!visible.length) {
        list.textContent = _t('editor.ref.empty');
        list.className = 'nm-reference-list nm-assets-empty';
      } else {
        list.className = 'nm-reference-list';
      }
      visible.forEach(function (item) {
        var row = document.createElement('label');
        row.className = 'nm-asset-item';
        var cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'nm-reference-check';
        cb.value = item.path;
        var img = document.createElement('img');
        img.loading = 'lazy';
        img.alt = '';
        img.src = '/p/' + project + '/' + refEncodePath(item.path);
        img.addEventListener('error', function () { img.style.display = 'none'; });
        var main = document.createElement('div');
        main.className = 'nm-asset-main';
        var path = document.createElement('div');
        path.className = 'nm-asset-path';
        path.textContent = item.path;
        var meta = document.createElement('div');
        meta.className = 'nm-asset-size';
        var refs = Number(item.reference_count || 0);
        meta.textContent = (refs ? _t('editor.ref.refs_count', {count: refs}) : _t('editor.ref.unreferenced')) +
          ' · ' + refFormatSize(item.size || 0);
        main.appendChild(path);
        main.appendChild(meta);
        row.appendChild(cb);
        row.appendChild(img);
        row.appendChild(main);
        list.appendChild(row);
      });
      var n = list.querySelectorAll('.nm-reference-check').length;
      summary.textContent = _t('editor.ref.summary', {count: n});
      insert.disabled = n === 0;
    }

    function closeReferenceDialog() {
      if (!referenceOverlay) return;
      referenceOverlay.hidden = true;
      document.body.classList.remove('nm-note-open');
    }

    function openReferenceDialog() {
      if (ext !== '.md' && ext !== '.rst') {
        setStatus(_t('editor.ref.only_md_rst'), true);
        return;
      }
      if (!referenceOverlay) {
        referenceOverlay = document.createElement('div');
        referenceOverlay.className = 'nm-note-overlay';
        referenceOverlay.hidden = true;
        var refTitle = _t('editor.btn.ref');
        referenceOverlay.innerHTML = '<div class="nm-note-dialog nm-reference-dialog" role="dialog" aria-label="' + refTitle + '">' +
          '<div class="nm-note-head"><h2>' + refTitle + '</h2>' +
          '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
          '<p class="nm-import-hint">' + _t('editor.ref.hint') + '</p>' +
          '<div class="nm-reference-filters">' +
          '<select id="nm-reference-scope">' +
          '<option value="static">' + _t('editor.ref.scope_static') + '</option>' +
          '<option value="subtree">' + _t('editor.ref.scope_subtree') + '</option>' +
          '<option value="orphan">' + _t('editor.ref.scope_orphan') + '</option>' +
          '<option value="all">' + _t('editor.ref.scope_all') + '</option>' +
          '</select>' +
          '<input id="nm-reference-search" type="search" placeholder="' + _t('editor.ref.search_placeholder') + '" autocomplete="off">' +
          '</div>' +
          '<div class="nm-assets-summary" id="nm-reference-summary"></div>' +
          '<div class="nm-reference-list" id="nm-reference-list">' + _t('editor.common.loading') + '</div>' +
          '<div class="nm-note-error" id="nm-reference-error" hidden></div>' +
          '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
          '<button type="button" class="nm-note-primary" id="nm-reference-insert" disabled>' + _t('editor.ref.insert_btn') + '</button></div>' +
          '</div>';
        document.body.appendChild(referenceOverlay);
        referenceOverlay.addEventListener('mousedown', function (event) {
          if (event.target === referenceOverlay) closeReferenceDialog();
        });
        referenceOverlay.querySelector('.nm-note-close').addEventListener('click', closeReferenceDialog);
        referenceOverlay.querySelector('.nm-note-cancel').addEventListener('click', closeReferenceDialog);
        referenceOverlay.querySelector('#nm-reference-scope').addEventListener('change', renderReferenceList);
        referenceOverlay.querySelector('#nm-reference-search').addEventListener('input', renderReferenceList);
        referenceOverlay.querySelector('#nm-reference-insert').addEventListener('click', insertReferenceSelection);
      }
      referenceOverlay.hidden = false;
      document.body.classList.add('nm-note-open');
      var list = referenceOverlay.querySelector('#nm-reference-list');
      var err = referenceOverlay.querySelector('#nm-reference-error');
      err.hidden = true;
      list.textContent = _t('editor.common.loading');
      fetch('/api/list_assets', {
        method: 'POST',
        headers: {'Content-Type': 'application/json; charset=utf-8'},
        body: JSON.stringify({project: project})
      }).then(function (r) {
        return r.json().then(function (d) {
          if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
          return d;
        });
      }).then(function (data) {
        referenceItems = (data.items || []).slice();
        renderReferenceList();
      }).catch(function (e) {
        list.textContent = _t('editor.ref.load_unavailable');
        err.textContent = e && e.message ? e.message : _t('editor.common.load_failed');
        err.hidden = false;
      });
    }

    function insertReferenceSelection() {
      if (!referenceOverlay) return;
      var checked = referenceOverlay.querySelectorAll('.nm-reference-check:checked');
      if (!checked.length) return;
      var blocks = [];
      checked.forEach(function (cb) {
        var rel = referenceRelative(cfg.source_rel, cb.value);
        if (ext === '.rst') blocks.push('.. image:: ' + rel);
        else blocks.push('![' + (cb.value.split('/').pop() || '') + '](' + rel + ')');
      });
      cm.replaceSelection(blocks.join('\n\n') + '\n');
      recomputeDirty();
      closeReferenceDialog();
      setStatus(_t('editor.ref.inserted_count', {count: blocks.length}));
    }

    function finishImport(d) {
      if (!d.ok) {
        setImportError(d.error || _t('editor.import.failed'));
        return;
      }
      if (!insertAssetResult(d)) {
        setImportError(_t('editor.asset.no_snippet'));
        return;
      }
      closeImportDialog();
    }

    function uploadImportFile(file) {
      if (!importOverlay) return;
      setImportError('');
      var fd = new FormData();
      fd.append('project', String(project));
      fd.append('source_rel_path', cfg.source_rel);
      fd.append('file', file, file.name || 'resource');
      setStatus(_t('editor.import.importing'));
      suppressBuildReloadWhile(function () { return fetch('/api/import_asset', { method: 'POST', body: fd }); })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(finishImport)
        .catch(function (err) {
          setImportError(err && err.message ? err.message : _t('editor.import.failed'));
        });
    }

    function importFromUrl() {
      var urlInput = importOverlay && importOverlay.querySelector('#nm-import-url');
      if (!urlInput) return;
      var url = String(urlInput.value || '').trim();
      if (!url) {
        setImportError(_t('editor.import.enter_url'));
        urlInput.focus();
        return;
      }
      setImportError('');
      var btn = importOverlay.querySelector('#nm-import-url-btn');
      btn.disabled = true;
      setStatus(_t('editor.import.downloading'));
      suppressBuildReloadWhile(function () { return fetch('/api/import_url', {
        method: 'POST',
        headers: {'Content-Type': 'application/json; charset=utf-8'},
        body: JSON.stringify({
          project: project,
          source_rel_path: cfg.source_rel,
          url: url,
        }),
      }); })
        .then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        })
        .then(finishImport)
        .catch(function (err) {
          setImportError(err && err.message ? err.message : _t('editor.import.url_failed'));
        })
        .finally(function () { btn.disabled = false; });
    }

    var pasteImageBtn = document.getElementById('nm-source-paste-image');
    if (pasteImageBtn) {
      pasteImageBtn.addEventListener('click', pasteImageFromClipboard);
    }
    var importBtn = document.getElementById('nm-source-import');
    if (importBtn) {
      importBtn.addEventListener('click', openImportDialog);
    }
    var templateImageBtn = document.getElementById('nm-source-template-image');
    if (templateImageBtn) {
      templateImageBtn.addEventListener('click', openTemplateDialog);
    }
    var referenceBtn = document.getElementById('nm-source-reference');
    if (referenceBtn) {
      referenceBtn.addEventListener('click', openReferenceDialog);
    }

    function switchToRenderTab() {
      /* 走页签点击而不是直接改 class：与 Vim `:q`（只读版）、快捷键、`c` 键等
         路径统一经过平台层的脏检查与“切换保持位置”同步（否则渲染会停在
         切换前的旧位置）。三个调用点都在 __nmDirty 已清后，不会被脏检查拦。 */
      var tab = document.querySelector('.nm-tab[data-tab="render"]');
      if (tab && typeof tab.click === 'function') { tab.click(); return; }
      document.querySelectorAll('.nm-tab').forEach(function (t) {
        t.classList.remove('active');
      });
      document.querySelectorAll('.nm-tab-panel').forEach(function (p) {
        p.classList.remove('active');
      });
      var renderPanel = document.getElementById('nm-panel-render');
      if (tab) tab.classList.add('active');
      if (renderPanel) renderPanel.classList.add('active');
    }

    /* 从诊断分屏退出源码：回到诊断页签（用户是从那里来的），其余情况回渲染。 */
    function inDiagSplit() { return document.body.classList.contains('nm-split-diag'); }
    function leaveSourceView() {
      if (window.nmExitSplit) window.nmExitSplit();
      if (inDiagSplit()) {
        var wt = document.querySelector('.nm-tab[data-tab="warnings"]');
        if (wt) { wt.click(); return; }
      }
      switchToRenderTab();
    }
    function quitToRender() {
      if (!window.__nmDirty) {
        leaveSourceView();
        return;
      }
      var targetTab = inDiagSplit() ? _t('editor.tab.warnings') : _t('editor.tab.render');
      askUnsaved(_t('editor.unsaved.return_to', {tab: targetTab})).then(function (choice) {
        if (choice === 'save') {
          saveSource();
        } else if (choice === 'discard') {
          discardSourceChanges();
          leaveSourceView();
        }
      });
    }

    /* ex 命令的参数：vim.js 不单独解析 !，它留在 argString 开头。`:w! file`（名字后紧贴 !）
       是强制写；`:w ! cmd`（! 前有空格）在 Vim 里是把缓冲区送给外部命令，这里没实现——
       vim.js 丢了那个空格之外的信息，只能靠它区分。bang = 强制，pipe = 外部命令形式，rest = 其余参数 */
    function nmExArgs(params) {
      var raw = String((params && params.argString) || '');
      var s = raw.trim();
      var pipe = /^\s!/.test(raw);
      var bang = false;
      if (s.charAt(0) === '!') { bang = true; s = s.slice(1).trim(); }
      return {bang: bang, pipe: pipe, rest: s};
    }
    function nmRejectPipe(name) {
      setStatus(_t('editor.ex.no_pipe', {name: name}), true);
    }
    /* :w <文件名> 的文件名：Vim 里空格写成 "\ "，vim.js 不做这个反转义，这里补上
       （只动反斜杠+空格；Windows 路径里的反斜杠后面不是空格，不受影响） */
    function nmExFilePath(rest) {
      return String(rest || '').replace(/\\ /g, ' ').trim();
    }

    if (CodeMirror.Vim && typeof CodeMirror.Vim.defineEx === 'function') {
      // Ex commands are global to CodeMirror.Vim.  Wrap defineEx so a
      // CodeMirror instance can carry its own local Ex command scope (the
      // Mermaid dialog does).  Without this, :q in a nested editor would run
      // the note-level quit command.
      if (!CodeMirror.Vim.__nmScopedEx) {
        var nmOriginalDefineEx = CodeMirror.Vim.defineEx;
        /* 不接参数的命令，后面还有字符就按 Vim 报 E488（多余的尾部字符），不再静默忽略。
           以前 :w ~/tmp/1.rst 的文件名被丢掉、当成普通 :w 把当前笔记保存了，目标文件根本
           没写——参数被吞比“功能未实现”危险得多。前面的 ! 是强制修饰（:q!、:w! file），不算多余。 */
        var NM_EX_TAKES_ARGS = {
          abbreviate: 1, ab: 1, unabbreviate: 1, una: 1, colorscheme: 1, colo: 1, set: 1,
          help: 1, vimhelp: 1, write: 1, w: 1, wq: 1, x: 1,
          object: 1, editobject: 1,
          /* 诊断命令经 __nmRegisterDiagEx 登记进 ex，参数转交名称空间 */
          diag: 1, goto: 1, cc: 1, filter: 1
        };
        CodeMirror.Vim.defineEx = function (name, prefix, func) {
          return nmOriginalDefineEx.call(CodeMirror.Vim, name, prefix, function (cm, params) {
            var arg = nmExArgs(params);
            if (!NM_EX_TAKES_ARGS[name] && arg.rest) {
              setStatus(_t('editor.ex.e488', {extra: arg.rest}), true);
              return;
            }
            var local = cm && cm.__nmMermaidEditor;
            if (local) {
              if (name === 'quit') {
                local.close();
                return;
              }
              if (name === 'write') {
                /* 以前走 vim.js 内置 write → commands.save → apply({stay})；现在 write 被这里接管，
                   嵌套编辑框的 :w 仍只应用到源文件、留在编辑框。带文件名没有意义。 */
                if (arg.rest) { local.message(_t('editor.mermaid_ex.no_file', {name: 'w'})); return; }
                local.apply({stay: true});
                return;
              }
              if (name === 'wq' || name === 'x') {
                if (arg.rest) { local.message(_t('editor.mermaid_ex.no_file', {name: name})); return; }
                local.apply();
                return;
              }
              if (name === 'help' || name === 'vimhelp') {
                local.message(_t('editor.mermaid_ex.help'));
                return;
              }
              local.message(_t('editor.mermaid_ex.unavailable', {name: prefix || name}));
              return;
            }
            return func.apply(this, arguments);
          });
        };
        CodeMirror.Vim.__nmScopedEx = true;
      }
      var VIM_SETTINGS_KEY = 'nm-vim-settings';
      var vimSettings = {tw: 80, sw: 4, ai: true, colorscheme: 'afternoon'};
      try {
        var savedVimSettings = JSON.parse(localStorage.getItem(VIM_SETTINGS_KEY) || '{}');
        if (savedVimSettings && typeof savedVimSettings === 'object') {
          if (savedVimSettings.tw) vimSettings.tw = parseInt(savedVimSettings.tw, 10) || 80;
          if (savedVimSettings.sw) vimSettings.sw = parseInt(savedVimSettings.sw, 10) || 4;
          if (typeof savedVimSettings.ai === 'boolean') vimSettings.ai = savedVimSettings.ai;
          if (['morning', 'afternoon', 'evening'].indexOf(savedVimSettings.colorscheme) >= 0) {
            vimSettings.colorscheme = savedVimSettings.colorscheme;
          }
        }
      } catch (e) {}
      function persistVimSettings() {
        try { localStorage.setItem(VIM_SETTINGS_KEY, JSON.stringify(vimSettings)); } catch (e) {}
      }
      function applyVimSettings(editor) {
        if (!editor) return;
        editor.setOption('indentUnit', vimSettings.sw);
        editor.setOption('tabSize', vimSettings.sw);
        editor.setOption('smartIndent', !!vimSettings.ai);
        editor.setOption('theme', vimSettings.colorscheme);
      }
      function isCjkChar(ch) {
        return !!ch && /[\u3400-\u9fff\uf900-\ufaff]/.test(ch);
      }
      function charDisplayWidth(ch) {
        if (!ch) return 0;
        var code = ch.codePointAt(0);
        // Vim textwidth counts display cells: CJK/fullwidth characters are 2.
        if (code >= 0x1100 && (
            code <= 0x115f || code === 0x2329 || code === 0x232a ||
            (code >= 0x2e80 && code <= 0xa4cf && code !== 0x303f) ||
            (code >= 0xac00 && code <= 0xd7a3) ||
            (code >= 0xf900 && code <= 0xfaff) ||
            (code >= 0xfe10 && code <= 0xfe19) ||
            (code >= 0xfe30 && code <= 0xfe6f) ||
            (code >= 0xff00 && code <= 0xff60) ||
            (code >= 0xffe0 && code <= 0xffe6) ||
            (code >= 0x1f300 && code <= 0x1faff)
        )) return 2;
        return 1;
      }
      function displayWidth(text) {
        var width = 0;
        for (var i = 0; i < text.length; i++) {
          width += charDisplayWidth(text.charAt(i));
        }
        return width;
      }
      function joinParagraphLines(lines) {
        var out = '';
        for (var i = 0; i < lines.length; i++) {
          var line = lines[i].trim();
          if (!line) continue;
          if (!out) {
            out = line;
          } else if (isCjkChar(out.slice(-1)) || isCjkChar(line.charAt(0))) {
            out += line;
          } else {
            out += ' ' + line;
          }
        }
        return out;
      }
      function formatVimText(text, width) {
        var lines = String(text || '').split('\n');
        // Do not silently corrupt structured markup: headings, lists,
        // tables, code fences, reST directives/fields.
        for (var i = 0; i < lines.length; i++) {
          var t = lines[i].trim();
          if (/^(```|~~~|\||#|[-*+]\s|\d+\.\s|>|\.\.\s|:[A-Za-z])/.test(t)) return text;
        }
        var out = [];
        var paragraph = [];
        function flush() {
          if (!paragraph.length) return;
          var indent = (paragraph[0].match(/^\s*/) || [''])[0];
          var joined = joinParagraphLines(paragraph);
          var tokens = joined.match(/[A-Za-z0-9_]+|[\u3400-\u9fff\uf900-\ufaff]|[^\sA-Za-z0-9_\u3400-\u9fff\uf900-\ufaff]+/g) || [];
          var line = indent;
          var prev = '';
          tokens.forEach(function (token) {
            var needsSpace = line.trim() && prev && /[A-Za-z0-9_]$/.test(prev) && /^[A-Za-z0-9_]/.test(token);
            var candidate = line + (needsSpace ? ' ' : '') + token;
            if (displayWidth(candidate) > width && line.trim()) {
              out.push(line.replace(/\s+$/, ''));
              line = indent + token;
            } else {
              line = candidate;
            }
            prev = token.slice(-1);
          });
          if (line.trim()) out.push(line.replace(/\s+$/, ''));
          paragraph = [];
        }
        lines.forEach(function (raw) {
          if (!raw.trim()) {
            flush();
            out.push('');
          } else {
            paragraph.push(raw);
          }
        });
        flush();
        return out.join('\n');
      }
      function gqKindLabel(kind) {
        var k = 'editor.gq.kind.' + kind;
        return _CATALOG[k] ? _t(k) : kind;
      }

      function gqSplitLines(text) {
        return String(text || '').replace(/\r\n?/g, '\n').split('\n');
      }

      function gqJoinLines(lines) {
        var out = '';
        lines.forEach(function (line) {
          line = String(line || '').trim();
          if (!line) return;
          if (!out) out = line;
          else if (isCjkChar(out.slice(-1)) || isCjkChar(line.charAt(0))) out += line;
          else out += ' ' + line;
        });
        return out;
      }

      function gqTokenize(text) {
        return text.match(/[A-Za-z0-9_]+|[\u3400-\u9fff\uf900-\ufaff]|[^\sA-Za-z0-9_\u3400-\u9fff\uf900-\ufaff]+/g) || [];
      }

      function gqWrap(text, width, firstPrefix, restPrefix) {
        var tokens = gqTokenize(String(text || '').trim());
        if (!tokens.length) return [firstPrefix.replace(/\s+$/, '')];
        var lines = [];
        var line = firstPrefix;
        var prev = '';
        var has = false;
        tokens.forEach(function (token) {
          var needsSpace = has && prev && /[A-Za-z0-9_]$/.test(prev) &&
            /^[A-Za-z0-9_]/.test(token);
          var candidate = line + (needsSpace ? ' ' : '') + token;
          if (has && displayWidth(candidate) > width) {
            lines.push(line.replace(/\s+$/, ''));
            line = restPrefix + token;
            has = true;
          } else {
            line = candidate;
            has = true;
          }
          prev = token.slice(-1);
        });
        if (has) lines.push(line.replace(/\s+$/, ''));
        return lines.length ? lines : [firstPrefix.replace(/\s+$/, '')];
      }

      function gqFormatParagraph(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var group = [];
        function flush() {
          if (!group.length) return;
          var indent = (group[0].match(/^\s*/) || [''])[0];
          var wrapped = gqWrap(gqJoinLines(group), width, indent, indent);
          wrapped.forEach(function (line) { out.push(line); });
          group = [];
        }
        lines.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqListMarker(line) {
        var match = /^(\s*)([-+*]|\d+\.)(\s+)(.*)$/.exec(line);
        if (!match) return null;
        return {
          indent: match[1],
          marker: match[2],
          firstPrefix: match[1] + match[2] + ' ',
          content: match[4]
        };
      }

      function gqFormatList(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var item = null;
        function flushItem() {
          if (!item) return;
          var restPrefix = ' '.repeat(displayWidth(item.firstPrefix));
          item.paragraphs.forEach(function (paragraph, index) {
            if (!paragraph.length) return;
            if (index > 0) out.push('');
            var firstPrefix = index === 0 ? item.firstPrefix : restPrefix;
            var wrapped = gqWrap(gqJoinLines(paragraph), width, firstPrefix, restPrefix);
            wrapped.forEach(function (line) { out.push(line); });
          });
          item = null;
        }
        lines.forEach(function (line) {
          var marker = gqListMarker(line);
          if (marker) {
            var pending = item && item.pendingBlank;
            flushItem();
            if (pending) out.push('');
            item = {
              firstPrefix: marker.firstPrefix,
              pendingBlank: false,
              paragraphs: [[marker.content]]
            };
            return;
          }
          if (!line.trim()) {
            if (item) item.pendingBlank = true;
            else out.push('');
            return;
          }
          if (!item) {
            out.push(line);
            return;
          }
          var indent = (line.match(/^\s*/) || [''])[0].length;
          if (item.pendingBlank && indent < displayWidth(item.firstPrefix)) {
            // A non-indented paragraph ends the list item.
            flushItem();
            out.push('');
            out.push(line);
            return;
          }
          if (item.pendingBlank) {
            item.paragraphs.push([]);
            item.pendingBlank = false;
          }
          item.paragraphs[item.paragraphs.length - 1].push(line);
        });
        flushItem();
        return out.join('\n');
      }

      function gqStripPrefixedLines(text, prefixRe) {
        var lines = gqSplitLines(text);
        var prefixes = [];
        var contents = [];
        for (var i = 0; i < lines.length; i++) {
          var match = prefixRe.exec(lines[i]);
          if (!match) {
            if (!lines[i].trim()) {
              prefixes.push('');
              contents.push('');
              continue;
            }
            // Quote/line-block continuation lines may be written without the
            // prefix; normalize them under the prefix found on the first line.
            prefixes.push('');
            contents.push(lines[i].trim());
            continue;
          }
          prefixes.push(match[1]);
          contents.push(lines[i].slice(match[0].length));
        }
        return {prefix: prefixes[0] || '', contents: contents};
      }

      function gqFormatPrefixed(text, width, prefixRe) {
        var parsed = gqStripPrefixedLines(text, prefixRe);
        if (!parsed) return text;
        var prefix = parsed.prefix;
        var restPrefix = prefix;
        var out = [];
        var group = [];
        function flush() {
          if (!group.length) return;
          gqWrap(gqJoinLines(group), width, prefix, restPrefix).forEach(function (line) {
            out.push(line);
          });
          group = [];
        }
        parsed.contents.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqFormatLiteral(text, width) {
        var lines = gqSplitLines(text);
        var out = [];
        var group = [];
        var indent = '';
        for (var i = 0; i < lines.length; i++) {
          if (lines[i].trim()) { indent = (lines[i].match(/^\s*/) || [''])[0]; break; }
        }
        function flush() {
          if (!group.length) return;
          gqWrap(gqJoinLines(group), width, indent, indent).forEach(function (line) {
            out.push(line);
          });
          group = [];
        }
        lines.forEach(function (line) {
          if (!line.trim()) { flush(); out.push(''); }
          else group.push(line);
        });
        flush();
        return out.join('\n');
      }

      function gqSplitTableRow(line) {
        var trimmed = String(line || '').trim();
        if (trimmed.indexOf('|') < 0) return null;
        var leading = trimmed.charAt(0) === '|';
        var trailing = trimmed.charAt(trimmed.length - 1) === '|';
        var body = trimmed;
        if (leading) body = body.slice(1);
        if (trailing) body = body.slice(0, -1);
        return {
          leading: leading,
          trailing: trailing,
          cells: body.split(/(?<!\\)\|/).map(function (cell) { return cell.trim(); })
        };
      }

      function gqFormatRstTable(text, width) {
        var lines = gqSplitLines(text);
        var lead = 0, trail = 0;
        while (lead < lines.length && !lines[lead].trim()) lead++;
        while (trail < lines.length - lead && !lines[lines.length - 1 - trail].trim()) trail++;
        lines = lines.slice(lead, lines.length - trail);
        if (lines.length < 3) return null;
        var borderRe = /^\s*\+(?:[-=]+\+)+\s*$/;
        if (!borderRe.test(lines[0])) return null;
        function splitBorder(line) {
          var trimmed = line.trim();
          return trimmed.slice(1, -1).split('+').map(function (part) { return part.length; });
        }
        function splitCells(line) {
          var trimmed = line.trim();
          if (!/^\|.*\|$/.test(trimmed)) return null;
          return trimmed.slice(1, -1).split('|').map(function (cell) { return cell.trim(); });
        }
        var firstWidths = splitBorder(lines[0]);
        var tableRows = [];
        for (var i = 0; i < lines.length; i++) {
          var line = lines[i];
          if (!line.trim()) return null;
          if (borderRe.test(line)) {
            var lens = splitBorder(line);
            if (lens.length !== firstWidths.length) return null;
            tableRows.push({border: true, char: line.trim().indexOf('=') >= 0 ? '=' : '-', lens: lens});
          } else {
            var cells = splitCells(line);
            if (!cells || cells.length !== firstWidths.length) return null;
            tableRows.push({border: false, cells: cells});
          }
        }
        if (!tableRows.some(function (row) { return row.border; })) return null;
        var widths = firstWidths.map(function (len) { return Math.max(3, len); });
        tableRows.forEach(function (row) {
          if (row.border) return;
          row.cells.forEach(function (cell, index) {
            widths[index] = Math.max(widths[index], displayWidth(cell) + 2);
          });
        });
        function padCell(cell, field) {
          var gap = Math.max(0, field - displayWidth(cell));
          return cell + ' '.repeat(gap);
        }
        return '\n'.repeat(lead) + tableRows.map(function (row) {
          if (row.border) {
            return '+' + widths.map(function (w) { return row.char.repeat(w); }).join('+') + '+';
          }
          return '| ' + row.cells.map(function (cell, index) {
            return padCell(cell, widths[index] - 2);
          }).join(' | ') + ' |';
        }).join('\n') + '\n'.repeat(trail);
      }

      function gqFormatTable(text, width) {
        var lines = gqSplitLines(text);
        var lead = 0, trail = 0;
        while (lead < lines.length && !lines[lead].trim()) lead++;
        while (trail < lines.length - lead && !lines[lines.length - 1 - trail].trim()) trail++;
        lines = lines.slice(lead, lines.length - trail);
        if (lines.length < 2) return null;
        var rows = lines.map(gqSplitTableRow);
        for (var i = 0; i < rows.length; i++) if (!rows[i]) return null;
        var columns = rows[0].cells.length;
        if (columns < 1 || rows.some(function (row) { return row.cells.length !== columns; })) return null;
        var delimiter = rows[1].cells;
        var aligns = [];
        for (var j = 0; j < columns; j++) {
          if (!/^:?-{3,}:?$/.test(delimiter[j])) return null;
          aligns.push(
            delimiter[j].charAt(0) === ':' && delimiter[j].slice(-1) === ':' ? 'center' :
            delimiter[j].charAt(0) === ':' ? 'left' :
            delimiter[j].slice(-1) === ':' ? 'right' : 'left'
          );
        }
        var widths = [];
        for (var c = 0; c < columns; c++) {
          var w = 3;
          rows.forEach(function (row) { w = Math.max(w, displayWidth(row.cells[c])); });
          widths.push(w);
        }
        function pad(value, widthValue, align) {
          var gap = Math.max(0, widthValue - displayWidth(value));
          if (align === 'right') return ' '.repeat(gap) + value;
          if (align === 'center') {
            var left = Math.floor(gap / 2);
            return ' '.repeat(left) + value + ' '.repeat(gap - left);
          }
          return value + ' '.repeat(gap);
        }
        function renderRow(row) {
          var cells = row.cells.map(function (cell, index) {
            return pad(cell, widths[index], aligns[index]);
          });
          return (row.leading ? '| ' : '') + cells.join(' | ') + (row.trailing ? ' |' : '');
        }
        var out = rows.map(function (row, index) {
          if (index === 1) {
            return (row.leading ? '| ' : '') + delimiter.map(function (cell, index2) {
              var w = widths[index2];
              var left = aligns[index2] === 'left' || aligns[index2] === 'center' ? ':' : '-';
              var right = aligns[index2] === 'right' || aligns[index2] === 'center' ? ':' : '-';
              return left + '-'.repeat(Math.max(1, w - 2)) + right;
            }).join(' | ') + (row.trailing ? ' |' : '');
          }
          return renderRow(row);
        });
        return '\n'.repeat(lead) + out.join('\n') + '\n'.repeat(trail);
      }

      function gqClassify(text) {
        var lines = gqSplitLines(text);
        var nonblank = lines.filter(function (line) { return line.trim(); });
        if (!nonblank.length) return {kind: 'keep', candidates: ['keep']};
        var first = nonblank[0];
        if (nonblank.some(function (line) {
              return /^\s*(```|~~~)/.test(line) || /^\s*\.\.\s+/.test(line) ||
                /^\s*#{1,6}\s+/.test(line);
            })) {
          return {kind: 'keep', candidates: ['keep']};
        }
        if (ext === '.rst') {
          for (var h = 0; h < lines.length - 1; h++) {
            if (lines[h].trim() && nmRstAdornment(lines[h + 1])) {
              return {kind: 'keep', candidates: ['keep']};
            }
          }
        }
        if (/^\s*>/.test(first)) {
          return {kind: 'quote', candidates: ['quote']};
        }
        if (ext === '.rst' && /^\s*\|/.test(first)) {
          return {kind: 'line-block', candidates: ['line-block']};
        }
        if (gqListMarker(first)) {
          return {kind: 'list', candidates: ['list']};
        }
        if (ext === '.rst' && nonblank.some(function (line) {
              return /^\s*\+(?:[-=]+\+)+\s*$/.test(line);
            })) {
          var rstTable = gqFormatRstTable(text, vimSettings.tw);
          if (rstTable !== null) return {kind: 'table', candidates: ['table']};
          return {kind: 'keep', candidates: ['keep']};
        }
        if (ext === '.md' && nonblank.some(function (line) { return line.indexOf('|') >= 0; })) {
          var table = gqFormatTable(text, vimSettings.tw);
          if (table !== null) return {kind: 'table', candidates: ['table']};
          return {kind: 'paragraph', ambiguous: true,
            candidates: ['table', 'paragraph']};   // 原文本身若等于某个候选的结果，那个候选就是“保持不变”
        }
        if (nonblank.every(function (line) { return /^\s+\S/.test(line); })) {
          return {kind: 'paragraph', ambiguous: true,
            candidates: ['literal', 'paragraph']};
        }
        return {kind: 'paragraph', candidates: ['paragraph']};
      }

      function gqFormatAs(text, kind, width) {
        if (kind === 'keep') return text;
        /* RST 的 ``\\ `` 是显式转义空格，用于把行内 markup 和普通汉字分开。
           gq 的普通空白分词会把它当两个空白/标点处理并吞掉空格；在格式化前换成
           两个不可见占位字符（保留 2 列宽度），排版完成后再还原。 */
        var marker = '\uE000\uE001';
        var protectedText = String(text || '').replace(/\\ /g, marker);
        var result;
        if (kind === 'list') result = gqFormatList(protectedText, width);
        else if (kind === 'quote') result = gqFormatPrefixed(protectedText, width, /^(\s*>\s?)/);
        else if (kind === 'line-block') result = gqFormatPrefixed(protectedText, width, /^(\s*\|\s?)/);
        else if (kind === 'literal') result = gqFormatLiteral(protectedText, width);
        else if (kind === 'table') {
          var table = ext === '.rst' ? gqFormatRstTable(protectedText, width) : gqFormatTable(protectedText, width);
          result = table === null ? protectedText : table;
        } else result = gqFormatParagraph(protectedText, width);
        return String(result).replace(/\uE000\uE001/g, '\\ ');
      }

      function gqShowDialog(from, to, text, candidates) {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        var labels = candidates.map(function (kind, index) {
          var same = gqFormatAs(text, kind, vimSettings.tw) === text;
          return '<button type="button" class="nm-gq-choice" data-kind="' + kind +
            '" data-index="' + index + '">' + (index + 1) + '. ' +
            gqKindLabel(kind) + (same ? _t('editor.gq.same') : '') + '</button>';
        }).join('');
        var dlgTitle = _t('editor.gq.dialog_title');
        overlay.innerHTML =
          '<div class="nm-note-dialog nm-gq-dialog" role="dialog" aria-label="' + dlgTitle + '">' +
            '<div class="nm-note-head"><h2>' + dlgTitle + '</h2>' +
              '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
            '<p class="nm-import-hint">' + _t('editor.gq.dialog_hint') + '</p>' +
            '<div class="nm-gq-choices">' + labels + '</div>' +
            '<div class="nm-gq-preview">' +
              '<div><h3>' + _t('editor.gq.original') + '</h3><pre class="nm-gq-original"></pre></div>' +
              '<div><h3>' + _t('editor.gq.formatted') + '</h3><pre class="nm-gq-result"></pre></div>' +
            '</div>' +
            '<div class="nm-note-actions">' +
              '<button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
              '<button type="button" class="nm-note-primary" id="nm-gq-apply" disabled>' + _t('editor.common.apply') + '</button>' +
            '</div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        overlay.querySelector('.nm-gq-original').textContent = text;
        overlay.querySelector('.nm-gq-result').textContent = text;
        var selected = null;
        var apply = overlay.querySelector('#nm-gq-apply');
        overlay.querySelectorAll('.nm-gq-choice').forEach(function (button) {
          button.addEventListener('click', function () {
            selected = button.getAttribute('data-kind');
            overlay.querySelectorAll('.nm-gq-choice').forEach(function (b) {
              b.classList.toggle('active', b === button);
            });
            var result = gqFormatAs(text, selected, vimSettings.tw);
            overlay.querySelector('.nm-gq-result').textContent = result;
            apply.disabled = !selected;
          });
        });
        function close() {
          document.removeEventListener('keydown', onKey, true);
          if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
          document.body.classList.remove('nm-note-open');
          cm.focus();
        }
        function onKey(event) {
          if (event.key === 'Escape') {
            event.preventDefault();
            close();
            return;
          }
          if (event.key === 'Enter' && !apply.disabled) {
            event.preventDefault();
            apply.click();
            return;
          }
          var index = parseInt(event.key, 10);
          if (index >= 1 && index <= candidates.length) {
            event.preventDefault();
            var button = overlay.querySelector('.nm-gq-choice[data-index="' + (index - 1) + '"]');
            if (button) button.click();
          }
        }
        document.addEventListener('keydown', onKey, true);
        overlay.querySelector('.nm-note-close').addEventListener('click', close);
        overlay.querySelector('.nm-note-cancel').addEventListener('click', close);
        overlay.addEventListener('mousedown', function (event) {
          if (event.target === overlay) close();
        });
        apply.addEventListener('click', function () {
          if (!selected) return close();
          var result = gqFormatAs(text, selected, vimSettings.tw);
          if (result !== text) {
            cm.replaceRange(result, from, to);
            setStatus(_t('editor.gq.formatted_as', {kind: gqKindLabel(selected)}));
          } else {
            setStatus(_t('editor.gq.no_change'));
          }
          close();
        });
        overlay.tabIndex = -1;
        overlay.focus();
      }

      var gqAutoWrapping = false;

      function autoWrapLine(cm, change) {
        if (gqAutoWrapping || !change || !change.origin || change.origin.indexOf('+input') !== 0) return;
        if (cm.state.vim && !cm.state.vim.insertMode) return;
        var cursor = cm.getCursor();
        var line = cm.getLine(cursor.line) || '';
        if (cursor.ch < line.length || !line.trim()) return;
        if (displayWidth(line) <= vimSettings.tw) return;
        var trimmed = line.trim();
        if (/^(#|```|~~~|\.\.\s|:[A-Za-z0-9_-]+:)/.test(trimmed)) return;
        if (ext === '.md' && trimmed.indexOf('|') >= 0) return;
        var info = gqClassify(line);
        if (info.ambiguous || ['paragraph', 'list', 'quote', 'line-block'].indexOf(info.kind) < 0) return;
        var formatted = gqFormatAs(line, info.kind, vimSettings.tw);
        if (formatted === line || formatted.indexOf('\n') < 0) return;
        gqAutoWrapping = true;
        try {
          cm.replaceRange(formatted, {line: cursor.line, ch: 0},
            {line: cursor.line, ch: line.length});
          var parts = formatted.split('\n');
          cm.setCursor({
            line: cursor.line + parts.length - 1,
            ch: parts[parts.length - 1].length
          });
        } finally {
          gqAutoWrapping = false;
        }
      }

      function runGq(editor, from, to, forceDialog) {
        var text = editor.getRange(from, to);
        if (!text.trim()) {
          setStatus(_t('editor.gq.empty'), true);
          return;
        }
        var info = gqClassify(text);
        if (!forceDialog && info.kind === 'keep') {
          setStatus(_t('editor.gq.unsuitable'), true);
          return;
        }
        var candidates = info.candidates.slice();
        if (forceDialog) {
          candidates = ['paragraph', 'list', 'quote', 'literal'];
          if (ext === '.rst') candidates.push('line-block', 'table');
          if (ext === '.md') candidates.push('table');
        }
        var previews = candidates.map(function (kind) {
          return gqFormatAs(text, kind, vimSettings.tw);
        });
        var distinct = [];
        previews.forEach(function (value) {
          if (distinct.indexOf(value) < 0) distinct.push(value);
        });
        if (!forceDialog && distinct.length <= 1) {
          var only = distinct.length ? distinct[0] : text;
          if (only === text) {
            setStatus(_t('editor.gq.already_formatted'), true);
            return;
          }
          editor.replaceRange(only, from, to);
          setStatus(_t('editor.gq.formatted_as', {kind: gqKindLabel(info.kind)}));
          return;
        }
        if (!forceDialog && !info.ambiguous) {
          var formatted = gqFormatAs(text, info.kind, vimSettings.tw);
          if (formatted === text) {
            setStatus(_t('editor.gq.already_formatted'), true);
            return;
          }
          editor.replaceRange(formatted, from, to);
          setStatus(_t('editor.gq.formatted_as', {kind: gqKindLabel(info.kind)}));
          return;
        }
        gqShowDialog(from, to, text, candidates);
      }

      if (!CodeMirror.Vim.__nmBasicSettings) {
        CodeMirror.Vim.defineOperator('nmFormatText', function (cm, args, ranges) {
          if (!ranges || !ranges.length) return cm.getCursor();
          var from = ranges[0].anchor;
          var to = ranges[0].head;
          if (from.line > to.line || (from.line === to.line && from.ch > to.ch)) {
            var swap = from; from = to; to = swap;
          }
          runGq(cm, from, to, false);
          return from;
        });
        CodeMirror.Vim.mapCommand('gq', 'operator', 'nmFormatText', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('gq', 'operator', 'nmFormatText', {}, {context: 'visual'});
        CodeMirror.Vim.__nmBasicSettings = true;
      }
      applyVimSettings(cm);
      if (CodeMirror.Vim.defineAction) {
        CodeMirror.Vim.defineAction('joinLines', function (editor, args, vim) {
          args = args || {};
          var startLine;
          var endLine;
          if (vim && vim.visualMode && editor.listSelections().length) {
            var selection = editor.listSelections()[0];
            startLine = Math.min(selection.anchor.line, selection.head.line);
            endLine = Math.max(selection.anchor.line, selection.head.line);
          } else {
            startLine = editor.getCursor().line;
            var repeat = Math.max(parseInt(args.repeat, 10) || 2, 2);
            endLine = Math.min(editor.lastLine(), startLine + repeat - 1);
          }
          if (endLine <= startLine) return;
          var from = {line: startLine, ch: 0};
          var to = {line: endLine, ch: editor.getLine(endLine).length};
          var original = editor.getRange(from, to);
          var firstBreak = original.indexOf('\n');
          var joined = original.replace(/\n[ \t]*/g, function (match, offset, whole) {
            var before = whole.charAt(offset - 1);
            var after = whole.charAt(offset + match.length);
            if (args.keepSpaces || isCjkChar(before) || isCjkChar(after)) return '';
            return ' ';
          });
          editor.replaceRange(joined, from, to);
          if (firstBreak >= 0) {
            var firstLine = original.slice(0, firstBreak);
            var nextStart = firstBreak;
            while (nextStart < original.length && /[ \t]/.test(original.charAt(nextStart + 1))) nextStart++;
            var afterBreak = original.charAt(nextStart + 1);
            var separator = (args.keepSpaces || isCjkChar(firstLine.slice(-1)) || isCjkChar(afterBreak)) ? '' : ' ';
            editor.setCursor({line: startLine, ch: firstLine.length + separator.length});
          }
          if (vim && vim.visualMode) CodeMirror.Vim.exitVisualMode(editor, false);
        });
      }

      function expandRstTitleUnderline() {
        if (ext !== '.rst') return false;
        var cursor = cm.getCursor();
        if (cursor.line <= 0) return false;
        var line = cm.getLine(cursor.line) || '';
        var previous = (cm.getLine(cursor.line - 1) || '').replace(/\s+$/, '');
        var match = line.match(/^(\s*)([=\-~^*"'`#<>])\2*$/);
        if (!match || !previous.trim() || /^[=\-~^*"'`#<>]+$/.test(previous.trim())) {
          return false;
        }
        var width = displayWidth(previous.trim());
        var replacement = match[1] + match[2].repeat(width);
        cm.replaceRange(replacement, {line: cursor.line, ch: 0},
          {line: cursor.line, ch: line.length});
        cm.setCursor({line: cursor.line, ch: replacement.length});
        return true;
      }
      if (ext === '.rst') {
        cm.getInputField().addEventListener('keydown', function (event) {
          if (!(event.ctrlKey && !event.altKey && !event.metaKey) ||
              String(event.key).toLowerCase() !== 'j') return;
          if (cm.state.vim && !cm.state.vim.insertMode) return;
          if (expandRstTitleUnderline()) {
            event.preventDefault();
            event.stopImmediatePropagation();
          }
        }, true);
      }

      var ABBREV_KEY = 'nm-vim-abbrevs';
      var abbreviations = {};
      try {
        var savedAbbrevs = JSON.parse(localStorage.getItem(ABBREV_KEY) || '{}');
        if (savedAbbrevs && typeof savedAbbrevs === 'object') abbreviations = savedAbbrevs;
      } catch (e) {}
      function persistAbbreviations() {
        try { localStorage.setItem(ABBREV_KEY, JSON.stringify(abbreviations)); } catch (e) {}
      }
      function displayAbbreviation(rhs) {
        return String(rhs).replace(/\n/g, '↵');
      }
      function decodeAbbreviation(rhs) {
        return String(rhs)
          .replace(/<CR>/gi, '\n')
          .replace(/<Enter>/gi, '\n')
          .replace(/<NL>/gi, '\n')
          .replace(/\\n/g, '\n');
      }
      function listAbbreviations() {
        var keys = Object.keys(abbreviations).sort();
        setStatus(keys.length
          ? 'ab: ' + keys.map(function (k) {
              return k + ' → ' + displayAbbreviation(abbreviations[k]);
            }).join('; ')
          : _t('editor.abbrev.none'));
      }
      if (!CodeMirror.Vim.__nmAbbrevHooked) {
        CodeMirror.Vim.defineEx('abbreviate', 'ab', function (cm, params) {
          var args = (params && params.args) || [];
          if (!args.length) { listAbbreviations(); return; }
          var lhs = String(args[0]);
          var rhs = args.slice(1).join(' ');
          if (!rhs) {
            setStatus('ab ' + lhs + ' → ' +
              (abbreviations[lhs] ? displayAbbreviation(abbreviations[lhs]) : _t('editor.abbrev.undefined')));
            return;
          }
          rhs = decodeAbbreviation(rhs);
          abbreviations[lhs] = rhs;
          persistAbbreviations();
          setStatus('ab ' + lhs + ' → ' + displayAbbreviation(rhs));
        });
        CodeMirror.Vim.defineEx('unabbreviate', 'una', function (cm, params) {
          var args = (params && params.args) || [];
          if (!args.length) {
            abbreviations = {};
            persistAbbreviations();
            setStatus(_t('editor.abbrev.cleared'));
            return;
          }
          delete abbreviations[args[0]];
          persistAbbreviations();
          setStatus(_t('editor.abbrev.deleted', {name: args[0]}));
        });
        CodeMirror.Vim.__nmAbbrevHooked = true;
      }
      var expandingAbbrev = false;
      cm.on('change', function (editor, change) {
        if (expandingAbbrev) return;
        if (editor.state.vim && !editor.state.vim.insertMode) return;
        if (!change || !change.origin || change.origin.indexOf('+input') !== 0) return;
        var cursor = editor.getCursor();
        var line = editor.getLine(cursor.line).slice(0, cursor.ch);
        var match = line.match(/(\S+)([ \t,.;:!?])$/);
        if (!match || !abbreviations[match[1]]) return;
        var end = cursor;
        var start = {line: cursor.line, ch: cursor.ch - match[0].length};
        var replacement = abbreviations[match[1]] + match[2];
        expandingAbbrev = true;
        try {
          editor.replaceRange(replacement, start, end, '+nm-abbrev');
          var parts = replacement.split('\n');
          var endLine = start.line + parts.length - 1;
          var endCh = parts.length === 1
            ? start.ch + replacement.length
            : parts[parts.length - 1].length;
          editor.setCursor({line: endLine, ch: endCh});
          setStatus('ab: ' + match[1] + ' → ' +
            displayAbbreviation(abbreviations[match[1]]));
        } finally {
          expandingAbbrev = false;
        }
      });

      function foldMarkAtCursor(editor) {
        var cursor = editor.getCursor();
        var positions = [cursor, {line: cursor.line + 1, ch: 0}];
        for (var p = 0; p < positions.length; p++) {
          var marks = editor.findMarksAt(positions[p]);
          for (var i = 0; i < marks.length; i++) {
            if (marks[i].__nmFold) return marks[i];
          }
        }
        return null;
      }

      function foldRange(editor, startLine, endLine) {
        startLine = Math.max(0, Math.min(startLine, editor.lastLine()));
        endLine = Math.max(startLine, Math.min(endLine, editor.lastLine()));
        if (endLine <= startLine) return null;
        for (var i = 0; i < editor.getAllMarks().length; i++) {
          var existing = editor.getAllMarks()[i];
          if (!existing.__nmFold) continue;
          var found = existing.find();
          if (found && found.from.line <= startLine && found.to.line >= endLine) {
            return null;
          }
        }
        var widget = document.createElement('span');
        widget.className = 'nm-fold-marker';
        widget.textContent = '…';
        widget.title = _t('editor.fold.title', {start: startLine + 1, end: endLine + 1});
        var mark = editor.markText(
          {line: startLine, ch: 0},
          {line: endLine, ch: editor.getLine(endLine).length},
          {collapsed: true, replacedWith: widget}
        );
        mark.__nmFold = true;
        widget.addEventListener('mousedown', function (event) {
          event.preventDefault();
          mark.clear();
        });
        return mark;
      }

      function markerFoldRange(editor, line) {
        var text = editor.getLine(line) || '';
        if (text.indexOf('{{{') < 0) return null;
        var depth = 0;
        for (var i = line; i <= editor.lastLine(); i++) {
          var current = editor.getLine(i) || '';
          depth += (current.match(/{{{/g) || []).length;
          depth -= (current.match(/}}}/g) || []).length;
          if (i > line && depth <= 0) {
            return {from: line, to: i};
          }
        }
        return null;
      }

      function rstAdornmentOrder(editor) {
        var order = [];
        for (var i = 0; i < editor.lastLine(); i++) {
          var underline = editor.getLine(i + 1) || '';
          if (!nmRstAdornment(underline)) continue;
          var title = editor.getLine(i) || '';
          if (!title.trim() || nmRstAdornment(title)) continue;
          var ch = underline.trim().charAt(0);
          if (order.indexOf(ch) < 0) order.push(ch);
        }
        return order;
      }

      function sectionLevelAt(editor, line) {
        var text = editor.getLine(line) || '';
        if (!text.trim()) return 0;
        if (ext === '.md') {
          var md = /^(#{1,6})\s+/.exec(text);
          return md ? md[1].length : 0;
        }
        if (ext !== '.rst') return 0;
        if (nmRstAdornment(text)) return 0;
        var underline = editor.getLine(line + 1) || '';
        if (!nmRstAdornment(underline)) return 0;
        var order = rstAdornmentOrder(editor);
        var level = order.indexOf(underline.trim().charAt(0)) + 1;
        return level > 0 ? level : 0;
      }

      function sectionFoldRange(editor, line) {
        var level = sectionLevelAt(editor, line);
        if (!level) return null;
        var end = editor.lastLine();
        for (var i = line + 1; i <= editor.lastLine(); i++) {
          var nextLevel = sectionLevelAt(editor, i);
          if (nextLevel && nextLevel <= level) {
            end = i - 1;
            break;
          }
        }
        if (end <= line) return null;
        // Keep the section heading visible; fold only its body.
        return {from: line + 1, to: end};
      }

      function closeSectionAtCursor(editor) {
        // Keep section folding explicit: the cursor must be on the section
        // heading, so nested levels can be selected unambiguously.
        var range = sectionFoldRange(editor, editor.getCursor().line);
        if (!range) return false;
        foldRange(editor, range.from, range.to);
        return true;
      }

      function closeAllSectionFolds(editor) {
        editor.operation(function () {
          var levels = [];
          for (var i = 0; i <= editor.lastLine(); i++) {
            var level = sectionLevelAt(editor, i);
            if (level) levels.push({line: i, level: level});
          }
          if (!levels.length) return;
          var minLevel = Math.min.apply(null, levels.map(function (x) { return x.level; }));
          levels.forEach(function (item) {
            if (item.level !== minLevel) return;
            var range = sectionFoldRange(editor, item.line);
            if (range) foldRange(editor, range.from, range.to);
          });
        });
      }

      function openFoldAtCursor(editor) {
        var mark = foldMarkAtCursor(editor);
        if (mark) {
          mark.clear();
          return true;
        }
        return false;
      }

      function closeFoldAtCursor(editor) {
        if (foldMarkAtCursor(editor)) return false;
        var line = editor.getCursor().line;
        var range = markerFoldRange(editor, line);
        if (!range) return closeSectionAtCursor(editor);
        foldRange(editor, range.from, range.to);
        return true;
      }

      function toggleFoldAtCursor(editor) {
        if (openFoldAtCursor(editor)) return;
        closeFoldAtCursor(editor);
      }

      function closeAllMarkerFolds(editor) {
        editor.operation(function () {
          var line = 0;
          while (line <= editor.lastLine()) {
            var range = markerFoldRange(editor, line);
            if (range) {
              foldRange(editor, range.from, range.to);
              line = range.to + 1;
            } else {
              line++;
            }
          }
        });
      }

      function openAllFolds(editor) {
        editor.operation(function () {
          editor.getAllMarks().slice().forEach(function (mark) {
            if (mark.__nmFold) mark.clear();
          });
        });
      }

      if (CodeMirror.Vim.defineOperator && CodeMirror.Vim.mapCommand) {
        CodeMirror.Vim.defineOperator('nmFoldRange', function (editor, args, ranges) {
          if (!ranges || !ranges.length) return editor.getCursor();
          var first = ranges[0].anchor;
          var last = ranges[0].head;
          if (first.line > last.line) {
            var tmp = first; first = last; last = tmp;
          }
          foldRange(editor, first.line, last.line);
          return first;
        });
        CodeMirror.Vim.defineAction('nmFoldVisual', function (editor, args, vim) {
          var selections = editor.listSelections();
          if (!selections.length) return;
          var anchor = selections[0].anchor;
          var head = selections[0].head;
          if (anchor.line > head.line) {
            var swap = anchor; anchor = head; head = swap;
          }
          foldRange(editor, anchor.line, head.line);
          if (vim && vim.visualMode && CodeMirror.Vim.exitVisualMode) {
            CodeMirror.Vim.exitVisualMode(editor, false);
          }
        });
        CodeMirror.Vim.defineAction('nmFoldOpen', openFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldClose', closeFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldToggle', toggleFoldAtCursor);
        CodeMirror.Vim.defineAction('nmFoldCloseAll', function (editor) {
          closeAllMarkerFolds(editor);
          closeAllSectionFolds(editor);
        });
        CodeMirror.Vim.defineAction('nmFoldOpenAll', openAllFolds);
        CodeMirror.Vim.mapCommand('zf', 'operator', 'nmFoldRange', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zf', 'action', 'nmFoldVisual', {}, {context: 'visual'});
        CodeMirror.Vim.mapCommand('zo', 'action', 'nmFoldOpen', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zc', 'action', 'nmFoldClose', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('za', 'action', 'nmFoldToggle', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zM', 'action', 'nmFoldCloseAll', {}, {context: 'normal'});
        CodeMirror.Vim.mapCommand('zR', 'action', 'nmFoldOpenAll', {}, {context: 'normal'});
      }

      cm.on('change', function (editor, change) {
        autoWrapLine(editor, change);
      });

      function formatCurrentOrSelection(forceDialog) {
        var cursor = cm.getCursor();
        var selected = cm.getSelection();
        var from;
        var to;
        if (selected) {
          var ranges = cm.listSelections();
          from = ranges[0].anchor;
          to = ranges[0].head;
          if (from.line > to.line || (from.line === to.line && from.ch > to.ch)) {
            var swap = from; from = to; to = swap;
          }
        } else {
          from = {line: cursor.line, ch: 0};
          to = {line: cursor.line, ch: cm.getLine(cursor.line).length};
        }
        runGq(cm, from, to, !!forceDialog);
        cm.focus();
      }

      function openEditorSettings() {
        var overlay = document.createElement('div');
        overlay.className = 'nm-note-overlay';
        var abbrText = Object.keys(abbreviations).sort().map(function (k) {
          return k + ' ' + displayAbbreviation(abbreviations[k]);
        }).join('\n');
        var setTitle = _t('editor.btn.settings');
        var abbrLabelEsc = _t('editor.settings.abbr_label').replace(/</g, '&lt;').replace(/>/g, '&gt;');
        overlay.innerHTML =
          '<div class="nm-note-dialog nm-vim-settings-dialog" role="dialog" aria-label="' + setTitle + '">' +
            '<div class="nm-note-head"><h2>' + setTitle + '</h2>' +
              '<button type="button" class="nm-note-close" aria-label="' + _t('editor.common.close') + '">×</button></div>' +
            '<div class="nm-vim-settings-fields">' +
              '<label>' + _t('editor.settings.colorscheme') + '<select id="nm-vim-colorscheme">' +
                '<option value="morning">' + _t('editor.settings.morning') + '</option>' +
                '<option value="afternoon">' + _t('editor.settings.afternoon') + '</option>' +
                '<option value="evening">' + _t('editor.settings.evening') + '</option>' +
              '</select></label>' +
              '<label>' + _t('editor.settings.tw') + '<input id="nm-vim-tw" type="number" min="10" value="' + vimSettings.tw + '"></label>' +
              '<label>' + _t('editor.settings.sw') + '<input id="nm-vim-sw" type="number" min="1" value="' + vimSettings.sw + '"></label>' +
              '<label><input id="nm-vim-ai" type="checkbox"' + (vimSettings.ai ? ' checked' : '') + '>' + _t('editor.settings.ai') + '</label>' +
            '</div>' +
            '<div class="nm-vim-settings-abbr"><label>' + abbrLabelEsc + '</label>' +
              '<textarea id="nm-vim-abbr-input" rows="6" spellcheck="false"></textarea></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel">' + _t('editor.common.cancel') + '</button>' +
              '<button type="button" class="nm-note-primary" id="nm-vim-settings-save">' + _t('editor.common.save') + '</button></div>' +
          '</div>';
        document.body.appendChild(overlay);
        document.body.classList.add('nm-note-open');
        overlay.querySelector('#nm-vim-abbr-input').value = abbrText;
        overlay.querySelector('#nm-vim-colorscheme').value = vimSettings.colorscheme;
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
        overlay.querySelector('#nm-vim-settings-save').addEventListener('click', function () {
          var tw = parseInt(overlay.querySelector('#nm-vim-tw').value, 10);
          var sw = parseInt(overlay.querySelector('#nm-vim-sw').value, 10);
          if (!(tw >= 10) || !(sw >= 1)) {
            setStatus(_t('editor.settings.invalid'), true);
            return;
          }
          vimSettings.tw = tw;
          vimSettings.sw = sw;
          vimSettings.ai = overlay.querySelector('#nm-vim-ai').checked;
          vimSettings.colorscheme = overlay.querySelector('#nm-vim-colorscheme').value;
          applyVimSettings(cm);
          var next = {};
          overlay.querySelector('#nm-vim-abbr-input').value.split('\n').forEach(function (line) {
            line = line.trim();
            if (!line) return;
            var m = line.match(/^(\S+)\s+(.*)$/);
            if (m && m[2].trim()) next[m[1]] = decodeAbbreviation(m[2].trim());
          });
          abbreviations = next;
          persistVimSettings();
          persistAbbreviations();
          close();
          setStatus(_t('editor.settings.saved'));
        });
        overlay.querySelector('#nm-vim-tw').focus();
        overlay.querySelector('#nm-vim-tw').select();
      }

      /* Ex 补全机制已下沉共享核心（nm-source-view.js：SHARED_EX_COMMANDS + window.__nmVimCompletionData）。
         可编辑超集在 DOMContentLoaded 后发布全量词表覆盖之，与 ex 命令的同名后注册覆盖同构。 */
      window.__nmVimExCommands = [
        'abbreviate', 'colorscheme', 'delete', 'editobject', 'external',
        'formula', 'global', 'help', 'img', 'import', 'map', 'math',
        'mermaid', 'mv', 'new', 'nmap', 'nohlsearch', 'object', 'paste',
        'q', 'quit', 'redo', 'ref', 'registers', 'rename', 'set',
        'setglobal', 'setlocal', 'sort', 'split', 'substitute', 'sync',
        'table', 'una', 'unabbreviate', 'undo', 'unmap', 'vglobal',
        'vimhelp', 'vmap', 'w', 'write', 'wq', 'x', 'yank'
      ];
      window.__nmVimCompletionData = {
        options: ['tw', 'textwidth', 'sw', 'shiftwidth', 'ai', 'autoindent'],
        colorschemes: ['morning', 'afternoon', 'evening']
      };
      /* 源码视图名称空间（docs/command-namespaces.md）：编辑器全量命令登记进源码表并
         委托 CodeMirror ex 执行；后登记覆盖只读子集的同名命令。渲染视图的命令行
         不再落到这里——它的表里没有这些名字。 */
      if (window.NmEx) {
        NmEx.define('source', window.__nmVimExCommands, function (args, name) {
          if ((name === 'object' || name === 'editobject') && window.nmObjectCommand) {
            return window.nmObjectCommand(args || '');
          }
          if (!cm.state || !cm.state.vim) {
            var fb = NmEx.fallbackEx && NmEx.fallbackEx(name, args);
            if (fb !== null && fb !== undefined) return fb;
            var nav = {q: 1, quit: 1, split: 1, sync: 1, external: 1, ext: 1, help: 1, vimhelp: 1};
            if (nav[name]) return null;   // 回退实现已执行（无返回值）
            return {message: _t('editor.ex.need_vim'), error: true};
          }
          CodeMirror.Vim.handleEx(cm, name + (args ? ' ' + args : ''));
          return null;
        }, {args: true});   /* 参数交给 CodeMirror ex 逐命令校验（E488 在那边判） */
        /* 诊断命令登记进 CodeMirror ex：共享实现见 nm-source-view.js（只读/临时页也要） */
        window.__nmRegisterDiagEx(cm);
      }

      function addEditorActionButton(id, textKey, titleKey, handler) {
        if (document.getElementById(id)) return;
        var toolbar = document.querySelector('.nm-source-toolbar');
        var anchor = document.getElementById('nm-source-save');
        if (!toolbar || !anchor) return;
        var text = _t(textKey);
        var title = _t(titleKey);
        var button = document.createElement('button');
        button.type = 'button';
        button.id = id;
        button.className = 'nm-source-secondary nm-icon-btn';
        button.setAttribute('data-i18n-title', titleKey);
        button.setAttribute('data-i18n-aria-label', textKey);
        button.title = title;
        button.setAttribute('aria-label', text);
        if (window.NmIcons) {
          window.NmIcons.set(button, id === 'nm-source-format' ? 'format' : 'settings', text, title);
        } else {
          button.textContent = text;
        }
        button.style.cssText = NM_NEW_STYLE;
        anchor.insertAdjacentElement('afterend', button);
        button.addEventListener('click', handler);
      }
      addEditorActionButton('nm-source-format', 'editor.btn.format',
        'editor.btn.format_title', function () {
          formatCurrentOrSelection(false);
        });
      addEditorActionButton('nm-source-settings', 'editor.btn.settings',
        'editor.btn.settings_title', openEditorSettings);
      document.addEventListener('keydown', function (event) {
        if (!(event.ctrlKey || event.metaKey) || !event.altKey) return;
        var target = event.target;
        var inEditor = target && target.closest && target.closest('.CodeMirror');
        if (target && !inEditor && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || '')) return;
        if (!sourcePanelVisible() || !window.__nmCM) return;
        if (document.querySelector('.nm-note-overlay:not([hidden])')) return;
        if (event.code === 'KeyG') {
          event.preventDefault();
          formatCurrentOrSelection(!!event.shiftKey);
        } else if (event.code === 'Comma' && !event.shiftKey) {
          event.preventDefault();
          openEditorSettings();
        }
      });

      function applyEditorColorscheme(name) {
        name = String(name || '').trim().toLowerCase();
        if (['morning', 'afternoon', 'evening'].indexOf(name) < 0) {
          setStatus(_t('editor.colo.unknown', {name: name}), true);
          return false;
        }
        vimSettings.colorscheme = name;
        applyVimSettings(cm);
        persistVimSettings();
        setStatus(_t('editor.colo.current', {name: name}));
        return true;
      }
      CodeMirror.Vim.defineEx('colorscheme', 'colo', function (cm, params) {
        var args = (params && params.args) || [];
        if (!args.length) {
          setStatus(_t('editor.colo.current', {name: vimSettings.colorscheme}));
          return;
        }
        applyEditorColorscheme(args[0]);
      });

      // CodeMirror Vim's built-in :set doesn't expose custom values through
      // getOption when a callback is used.  Keep a small, explicit :set for
      // the editing options we actually support.
      CodeMirror.Vim.defineEx('set', 'set', function (cm, params) {
        var args = (params && params.args) || [];
        if (!args.length) {
          setStatus('tw=' + vimSettings.tw + ' sw=' + vimSettings.sw +
            ' ' + (vimSettings.ai ? 'ai' : 'noai'));
          return;
        }
        args.forEach(function (arg) {
          var name = String(arg);
          var value;
          var eq = name.indexOf('=');
          if (eq >= 0) {
            value = name.slice(eq + 1);
            name = name.slice(0, eq);
          }
          var getValue = false;
          if (name.charAt(name.length - 1) === '?') {
            name = name.slice(0, -1);
            getValue = true;
          }
          var negated = false;
          if (value === undefined && name.indexOf('no') === 0) {
            negated = true;
            name = name.slice(2);
          }
          if (name === 'textwidth') name = 'tw';
          if (name === 'shiftwidth') name = 'sw';
          if (name === 'autoindent') name = 'ai';
          if (name === 'tw' || name === 'sw' || name === 'ai') {
            if (getValue) {
              setStatus(name + '=' + (name === 'ai' ? String(vimSettings.ai) : vimSettings[name]));
              return;
            }
            if (value === undefined && !negated && name === 'ai') value = true;
            if (name === 'ai') {
              vimSettings.ai = negated ? false : !!value;
              cm.setOption('smartIndent', vimSettings.ai);
            } else {
              var n = parseInt(value, 10);
              if (isNaN(n) || (name === 'tw' && n < 10) || (name === 'sw' && n < 1)) {
                setStatus(_t('editor.set.invalid', {arg: arg}), true);
                return;
              }
              vimSettings[name] = n;
              if (name === 'sw') {
                cm.setOption('indentUnit', n);
                cm.setOption('tabSize', n);
              }
            }
            persistVimSettings();
            return;
          }
          if (CodeMirror.Vim.getOption && CodeMirror.Vim.setOption) {
            var old = CodeMirror.Vim.getOption(name, cm);
            if (getValue || value === undefined) {
              if (old instanceof Error) setStatus(old.message, true);
              else setStatus('  ' + name + '=' + old);
            } else {
              var result = CodeMirror.Vim.setOption(name, value, cm);
              if (result instanceof Error) setStatus(result.message, true);
            }
          }
        });
      });
      CodeMirror.commands.save = function (cm) {
        if (cm && cm.__nmMermaidEditor) {
          cm.__nmMermaidEditor.apply({stay: true});   /* :w 留在编辑框里 */
          return;
        }
        saveSource({stay: true});
      };
      /* :q[!]（:h :q）：! 丢弃修改直接离开，否则有未保存修改先确认 */
      CodeMirror.Vim.defineEx('quit', 'q', function (cm, params) {
        if (nmExArgs(params).bang) {
          discardSourceChanges();
          leaveSourceView();
          return;
        }
        quitToRender();
      });
      /* :wq / :x（:h :wq）：不带文件名 = 保存当前笔记并离开；带文件名 = 把缓冲区写到该文件后
         离开，当前笔记不动（修改过的内容只进了那个文件）；:x 只在有修改时才写。
         写到别的文件后缓冲区算“已写”（与 Vim 一致），离开时不再追问。 */
      CodeMirror.Vim.defineEx('wq', 'wq', function (cm, params) {
        nmWriteQuit(params, false);
      });
      CodeMirror.Vim.defineEx('x', 'x', function (cm, params) {
        nmWriteQuit(params, true);
      });
      /* :w / :write（:h :w）：不带参数保存当前笔记并留在编辑器；带文件名把缓冲区写到该文件，
         当前笔记不动——以前 write 用的是 vim.js 内置实现：文件名参数被静默丢掉，等同普通 :w。 */
      CodeMirror.Vim.defineEx('write', 'w', function (cm, params) {
        var arg = nmExArgs(params);
        if (arg.pipe) { nmRejectPipe('w'); return; }
        if (!arg.rest) { saveSource({stay: true}); return; }
        nmWriteBufferToFile(nmExFilePath(arg.rest), arg.bang, {quit: false}, function () {});
      });
      function nmWriteQuit(params, onlyIfDirty) {
        var arg = nmExArgs(params);
        if (arg.pipe) { nmRejectPipe('wq'); return; }
        if (!arg.rest) { saveSource({quit: true}); return; }
        if (onlyIfDirty && !window.__nmDirty) { leaveSourceView(); return; }
        nmWriteBufferToFile(nmExFilePath(arg.rest), arg.bang, {quit: true}, function (ok) {
          if (!ok) return;
          window.__nmDirty = false;
          leaveSourceView();
        });
      }
      /* 把当前缓冲区写到任意文件：路径交给 daemon 解析（~ 展开、Windows 的反斜杠/正斜杠都认、
         相对路径相对工程根目录），错误沿用 Vim 的错误号（E13 已存在需 !，E212 目录不存在）。
         目标就是当前笔记自己时改走普通保存（那条路会触发重建）。quit 为真时成功后离开编辑器。 */
      function nmWriteBufferToFile(path, force, opts, done) {
        var content = cm.getValue() + (initial.endsWith('\n') ? '\n' : '');
        setStatus(_t('editor.write.writing', {path: path}));
        fetch('/api/write_file', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
            path: path,
            content: content,
            overwrite: !!force,
          }),
        }).then(function (r) {
          return r.json().then(function (d) {
            if (d && d.same_file) { throw {sameFile: true, path: d.path}; }
            if (!r.ok || !d.ok) throw new Error((d && d.error) || ('HTTP ' + r.status));
            return d;
          });
        }).then(function (d) {
          setStatus(_t('editor.write.written', {path: d.path, lines: cm.lineCount()}));
          if (done) done(true);
        }).catch(function (e) {
          if (e && e.sameFile) {
            /* 写回自己 = 普通 :w / :wq */
            saveSource({stay: !opts.quit, quit: !!opts.quit});
            return;
          }
          setStatus(e && e.message ? e.message : _t('editor.write.failed'), true);
          if (done) done(false);
        });
      }
    }

    function clickSourceButton(id) {
      var button = document.getElementById(id);
      if (!button) {
        setStatus(_t('editor.no_button', {id: id}), true);
        return false;
      }
      button.click();
      return true;
    }


    if (CodeMirror.Vim && typeof CodeMirror.Vim.defineEx === 'function') {
      CodeMirror.Vim.defineEx('new', 'new', function () {
        clickSourceButton('nm-source-new');
      });
      CodeMirror.Vim.defineEx('paste', 'paste', function () {
        clickSourceButton('nm-source-paste-image');
      });
      CodeMirror.Vim.defineEx('img', 'img', function () {
        clickSourceButton('nm-source-paste-image');
      });
      CodeMirror.Vim.defineEx('import', 'import', function () {
        clickSourceButton('nm-source-import');
      });
      CodeMirror.Vim.defineEx('ref', 'ref', function () {
        clickSourceButton('nm-source-reference');
      });
      CodeMirror.Vim.defineEx('object', 'object', function (cm, params) {
        if (window.nmObjectCommand) {
          window.nmObjectCommand((params && params.args || []).join(' '));
        } else {
          clickSourceButton('nm-source-object');
        }
      });
      CodeMirror.Vim.defineEx('editobject', 'editobject', function (cm, params) {
        if (window.nmObjectCommand) {
          window.nmObjectCommand((params && params.args || []).join(' '));
        } else {
          clickSourceButton('nm-source-object');
        }
      });
      CodeMirror.Vim.defineEx('table', 'table', function () {
        clickSourceButton('nm-source-table');
      });
      CodeMirror.Vim.defineEx('mermaid', 'mermaid', function () {
        clickSourceButton('nm-source-mermaid');
      });
      CodeMirror.Vim.defineEx('math', 'math', function () {
        clickSourceButton('nm-source-math');
      });
      CodeMirror.Vim.defineEx('formula', 'formula', function () {
        clickSourceButton('nm-source-math');
      });
      CodeMirror.Vim.defineEx('delete', 'delete', function () {
        clickSourceButton('nm-source-delete');
      });
      CodeMirror.Vim.defineEx('rename', 'rename', function () {
        clickSourceButton('nm-source-rename');
      });
      CodeMirror.Vim.defineEx('mv', 'mv', function () {
        clickSourceButton('nm-source-rename');
      });
      CodeMirror.Vim.defineEx('external', 'external', function () {
        clickSourceButton('nm-open-external');
      });
      CodeMirror.Vim.defineEx('ext', 'ext', function () {
        clickSourceButton('nm-open-external');
      });
      CodeMirror.Vim.defineEx('split', 'split', function () {
        clickSourceButton('nm-split-btn');
      });
      CodeMirror.Vim.defineEx('sync', 'sync', function () {
        clickSourceButton('nm-sync-btn');
      });
      CodeMirror.Vim.defineEx('help', 'help', function (cm, params) {
        var args = (params && params.args) || [];
        window.NmSourceView.openHelp(args.join(' '));
      });
      CodeMirror.Vim.defineEx('vimhelp', 'vimhelp', function (cm, params) {
        var args = (params && params.args) || [];
        window.NmSourceView.openHelp(args.join(' '));
      });
    }

    function encodeHtmlRel(rel) {
      if (!rel) return '';
      return rel.split('/').map(function (seg) {
        return encodeURIComponent(seg);
      }).join('/');
    }

    var newBtn = document.getElementById('nm-source-new');
    var delBtn = document.getElementById('nm-source-delete');

    function warnLoseUnsaved(action) {
      if (!window.__nmDirty) return true;
      return window.confirm(_t('editor.confirm_lose_unsaved', {action: action}));
    }

    if (newBtn) {
      newBtn.addEventListener('click', function () {
        if (!warnLoseUnsaved(_t('editor.btn.new'))) return;
        var sugg = 'untitled' + ext;
        var name = window.prompt(_t('editor.new.prompt'), sugg);
        if (name === null) return;
        name = (name || '').trim();
        if (!name) {
          setStatus(_t('editor.new.empty'), true);
          return;
        }
        setStatus(_t('editor.new.creating'));
        window.__nmSuppressBuildReload = true;
        fetch('/api/create_note', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json; charset=utf-8' },
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
            filename: name,
            source_ext: ext,
          }),
        })
          .then(function (r) {
            if (!r.ok) {
              return r.text().then(function (t) {
                throw new Error(t || 'HTTP ' + r.status);
              });
            }
            return r.json();
          })
          .then(function (d) {
            if (!d.ok) {
              setStatus(d.error || _t('editor.new.failed'), true);
              return;
            }
            var hr = d.html_rel_path ||
              String(d.source_rel_path || '').replace(/\.(md|rst|txt)$/i, '.html');
            var target = d.open_url || (hr ? '/p/' + project + '/' + encodeHtmlRel(hr) : '');
            if (!target) {
              window.__nmSuppressBuildReload = false;
              setStatus(_t('editor.new.no_url'), true);
              return;
            }
            window.location.assign(target);
          })
          .catch(function (err) {
            window.__nmSuppressBuildReload = false;
            setStatus(err && err.message ? err.message : _t('editor.common.net_err'), true);
          });
      });
    }

    var renameBtn = document.getElementById('nm-source-rename');
    if (renameBtn) {
      renameBtn.addEventListener('click', function () {
        var oldName = String(cfg.source_rel || '').split('/').pop();
        if (!oldName) return;
        if (window.__nmDirty) {
          setStatus(_t('editor.rename.save_first'), true);
          return;
        }
        var name = window.prompt(_t('editor.rename.prompt'), oldName);
        if (name === null) return;
        name = String(name).trim();
        if (!name || name === oldName) return;
        renameBtn.disabled = true;
        setStatus(_t('editor.rename.renaming'));
        window.__nmSuppressBuildReload = true;
        fetch('/api/rename_note', {
          method: 'POST',
          headers: {'Content-Type': 'application/json; charset=utf-8'},
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
            new_name: name,
          }),
        }).then(function (r) {
          return r.json().then(function (d) {
            if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
            return d;
          });
        }).then(function (d) {
          var target = d.open_url || (d.html_rel_path
            ? '/p/' + project + '/' + d.html_rel_path.replace(/[#?]/g, encodeURIComponent)
            : '');
          if (!target) throw new Error(_t('editor.rename.no_url'));
          window.location.assign(target);
        }).catch(function (err) {
          window.__nmSuppressBuildReload = false;
          renameBtn.disabled = false;
          setStatus(err && err.message ? err.message : _t('editor.rename.failed'), true);
        });
      });
    }

    if (delBtn) {
      delBtn.addEventListener('click', function () {
        var msg = _t('editor.delete.confirm');
        if (window.__nmDirty) {
          msg = _t('editor.delete.dirty_prefix') + msg;
        }
        if (!window.confirm(msg)) return;
        setStatus(_t('editor.delete.deleting'));
        window.__nmSuppressBuildReload = true;
        fetch('/api/delete_note', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json; charset=utf-8' },
          body: JSON.stringify({
            project: project,
            source_rel_path: cfg.source_rel,
          }),
        })
          .then(function (r) {
            if (!r.ok) {
              return r.text().then(function (t) {
                throw new Error(t || 'HTTP ' + r.status);
              });
            }
            return r.json();
          })
          .then(function (d) {
            if (!d.ok) {
              setStatus(d.error || _t('editor.delete.failed'), true);
              return;
            }
            var red = d.redirect_html || 'index.html';
            window.location.href = '/p/' + project + '/' + encodeHtmlRel(red);
          })
          .catch(function (err) {
            window.__nmSuppressBuildReload = false;
            setStatus(err && err.message ? err.message : _t('editor.common.net_err'), true);
          });
      });
    }

    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
      window.NmI18n.onChange(function () {
        if (importOverlay && importOverlay.hidden) {
          if (importOverlay.parentNode) importOverlay.parentNode.removeChild(importOverlay);
          importOverlay = null;
        }
        if (templateOverlay && templateOverlay.hidden) {
          if (templateOverlay.parentNode) templateOverlay.parentNode.removeChild(templateOverlay);
          templateOverlay = null;
        }
        if (referenceOverlay && referenceOverlay.hidden) {
          if (referenceOverlay.parentNode) referenceOverlay.parentNode.removeChild(referenceOverlay);
          referenceOverlay = null;
        }
      });
    }

    cm.on('paste', function (editor, e) {
      var items = e.clipboardData && e.clipboardData.items;
      if (!items) return;
      for (var i = 0; i < items.length; i++) {
        var it = items[i];
        if (!it.type || it.type.indexOf('image/') !== 0) continue;
        e.preventDefault();
        var f = it.getAsFile();
        if (!f) continue;
        uploadPasteFile(f);
        return;
      }
    });
    } catch (e) {
      /* 初始化失败要看得见：写进源码面板并上报，而不是留一片空白 */
      var el = document.getElementById('nm-editor-mount');
      if (el) {
        var d = document.createElement('div');
        d.className = 'nm-mount-error';
        d.textContent = _t('editor.init_failed', {msg: e && e.message || e});
        el.appendChild(d);
      }
      if (window.__nmReportError) window.__nmReportError(e, 'nm-editor');
      else console.error(e);
    }
  });
})();

