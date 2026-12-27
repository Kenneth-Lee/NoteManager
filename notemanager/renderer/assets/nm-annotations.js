/* Image annotation overlay and lightweight SVG editor. */
(function () {
    'use strict';

    var NS = 'http://www.w3.org/2000/svg';
    var p = window.NM_PROFILE || {};
    // 只读的帮助页/临时页也要显示已有的 .ann.svg 叠层；只有 project 页面
    // 才有 project_num，可写操作由 info.rel 和 canWrite 单独门禁。
    var project = (p.flavor === 'project' && p.project_num != null) ? p.project_num : null;
    var editor = null;
    var pendingAfterClose = null;

    function iconHtml(name) {
        return window.NmIcons ? window.NmIcons.html(name) : '';
    }

    var _CATALOG = {
        'ann.ext.default_app': { zh: '系统程序', en: 'system default app' },
        'ann.ext.opened': {
            zh: '已用 {editor} 打开，保存后页面自动刷新',
            en: 'Opened in {editor}; page refreshes automatically after saving'
        },
        'ann.ext.failed': { zh: '打开失败：{err}', en: 'Failed to open: {err}' },
        'ann.ext.net_err': { zh: '打开失败：网络错误', en: 'Failed to open: network error' },
        'ann.choice.title_svg': { zh: '编辑 SVG', en: 'Edit SVG' },
        'ann.choice.title_img': { zh: '编辑图片', en: 'Edit Image' },
        'ann.choice.desc_svg': {
            zh: '这个 SVG 可以用内置示意图编辑器、添加图片标注，或用外部编辑器编辑。',
            en: 'Edit this SVG with the built-in diagram editor, add image annotations, or open it in an external editor.'
        },
        'ann.choice.desc_img': {
            zh: '这个图片可以添加图片标注，或用外部编辑器编辑。',
            en: 'Add annotations to this image or open it in an external editor.'
        },
        'ann.choice.desc_drawio': {
            zh: '这个 draw.io 图请用外部编辑器编辑。',
            en: 'Edit this draw.io diagram in an external editor.'
        },
        'ann.choice.btn_annotate': { zh: '图片标注', en: 'Annotate Image' },
        'ann.choice.btn_external': { zh: '外部编辑', en: 'External Editor' },
        'ann.choice.btn_internal': { zh: '内置示意图编辑', en: 'Built-in Diagram Editor' },
        'ann.common.close': { zh: '关闭', en: 'Close' },
        'ann.common.cancel': { zh: '取消', en: 'Cancel' },
        'ann.common.apply': { zh: '应用', en: 'Apply' },
        'ann.common.delete': { zh: '删除', en: 'Delete' },
        'ann.common.copy': { zh: '复制', en: 'Copy' },
        'ann.common.copied': { zh: '已复制', en: 'Copied' },
        'ann.btn.edit': { zh: '编辑', en: 'Edit' },
        'ann.btn.edit_title': {
            zh: '编辑文件；可添加图片标注，SVG 还可选择示意图编辑器或外部编辑器',
            en: 'Edit file; add image annotations, or for SVG choose the diagram editor or an external editor'
        },
        'ann.svg.open_err': { zh: '无法打开 SVG 文件：{err}', en: 'Cannot open SVG file: {err}' },
        'ann.btn.svg_edit': { zh: '示意图编辑', en: 'Edit Diagram' },
        'ann.btn.svg_edit_title': {
            zh: '用内置示意图编辑器编辑这个 SVG 文件（复杂 SVG 仍可使用外部“编辑”）',
            en: 'Edit this SVG file with the built-in diagram editor (use external "Edit" for complex SVGs)'
        },
        'ann.shape.rect': { zh: '框', en: 'Rectangle' },
        'ann.shape.ellipse': { zh: '圈', en: 'Ellipse' },
        'ann.shape.line': { zh: '线', en: 'Line' },
        'ann.shape.arrow': { zh: '箭头', en: 'Arrow' },
        'ann.shape.polyline': { zh: '折线', en: 'Polyline' },
        'ann.shape.bezier': { zh: '曲线', en: 'Curve' },
        'ann.shape.text': { zh: '文字', en: 'Text' },
        'ann.shape.callout': { zh: '标注', en: 'Callout' },
        'ann.shape.group': { zh: '组合', en: 'Group' },
        'ann.shape.class': { zh: '类', en: 'Class' },
        'ann.shape.interface': { zh: '接口', en: 'Interface' },
        'ann.shape.change_arrow': { zh: '示意箭头', en: 'Block Arrow' },
        'ann.iface.provider': { zh: '提供', en: 'Provided' },
        'ann.iface.consumer': { zh: '使用', en: 'Required' },
        'ann.iface.both': { zh: '提供+使用', en: 'Provided+Required' },
        'ann.iface.mode_fmt': { zh: '{name}（{mode}）', en: '{name} ({mode})' },
        'ann.zoom.width': { zh: '宽度', en: 'Width' },
        'ann.zoom.fit': { zh: '适应窗口', en: 'Fit to window' },
        'ann.zoom.orig': { zh: '原始大小', en: 'Original size' },
        'ann.zoom.write': { zh: '写入源文件', en: 'Write to source file' },
        'ann.zoom.copy_md': { zh: '复制 Markdown 引用', en: 'Copy Markdown reference' },
        'ann.zoom.copy_rst': { zh: '复制 reST 引用', en: 'Copy reST reference' },
        'ann.zoom.note_default': { zh: '滚轮缩放、拖拽平移；', en: 'Scroll to zoom, drag to pan;' },
        'ann.zoom.dirty_err': {
            zh: '源码有未保存修改，请先保存后再改图片宽度。',
            en: 'Source has unsaved changes; please save before updating image width.'
        },
        'ann.zoom.writing': { zh: '正在写入源文件…', en: 'Writing to source file…' },
        'ann.zoom.title_img': { zh: '图片缩放', en: 'Image Zoom' },
        'ann.zoom.wrote': {
            zh: '已写入 {path}，刷新页面查看结果…',
            en: 'Wrote to {path}, refreshing page…'
        },
        'ann.zoom.write_failed': { zh: '写入失败', en: 'Write failed' },
        'ann.zoom.note_writable': {
            zh: '滚轮缩放、拖拽平移。只预览显示宽度，不会修改源文件；“写入源文件”或复制代码后即可固定该尺寸。',
            en: 'Scroll to zoom, drag to pan. Previews display width without modifying source; click "Write to source file" or copy the snippet to persist.'
        },
        'ann.zoom.note_readonly': {
            zh: '滚轮缩放、拖拽平移；关闭即恢复。',
            en: 'Scroll to zoom, drag to pan; close to restore.'
        },
        'ann.zoom.title_mermaid': { zh: '图缩放（Mermaid）', en: 'Diagram Zoom (Mermaid)' },
        'ann.zoom.note_mermaid': {
            zh: '滚轮缩放、拖拽平移；矢量图放多大都清晰。关闭即恢复。',
            en: 'Scroll to zoom, drag to pan; vector diagram stays crisp at any scale. Close to restore.'
        },
        'ann.btn.zoom': { zh: '缩放', en: 'Zoom' },
        'ann.btn.zoom_mermaid_title': {
            zh: '在新窗口里放大细看这张图（滚轮缩放、拖拽平移）',
            en: 'Inspect this diagram enlarged (scroll to zoom, drag to pan)'
        },
        'ann.btn.zoom_img_title': {
            zh: '预览图片显示宽度，并查看 Markdown/reST 写法',
            en: 'Preview image display width and view Markdown/reST syntax'
        },
        'ann.btn.delete_title': {
            zh: '删除图片引用，可选择同时删除图片文件',
            en: 'Delete image reference, optionally deleting the image file'
        },
        'ann.del.dirty_err': {
            zh: '源码有未保存修改，请先保存后再删除图片引用。',
            en: 'Source has unsaved changes; please save before deleting an image reference.'
        },
        'ann.del.title': { zh: '删除图片引用', en: 'Delete Image Reference' },
        'ann.del.desc_html': {
            zh: '将从 <code>{source}</code> 中删除这一处图片引用：<code>{image}</code>。',
            en: 'Remove this image reference from <code>{source}</code>: <code>{image}</code>.'
        },
        'ann.del.also_file': { zh: '同时删除图片文件', en: 'Also delete image file' },
        'ann.del.shared_note': {
            zh: '如果图片仍被其他笔记或本文其他位置引用，只会删除当前引用，图片文件会保留。',
            en: 'If the image is still referenced elsewhere in this note or in other notes, only this reference is removed and the file is kept.'
        },
        'ann.del.deleting': { zh: '正在删除…', en: 'Deleting…' },
        'ann.del.failed': { zh: '删除失败', en: 'Delete failed' },
        'ann.btn.annotate': { zh: '标注', en: 'Annotate' },
        'ann.btn.annotate_title': {
            zh: '在图片上添加圈注、箭头、直线和文字',
            en: 'Add circles, arrows, lines, and text annotations onto the image'
        },
        'ann.tool.select': { zh: '选择', en: 'Select' },
        'ann.tool.select_tip': { zh: '选择图元；拖动手柄调整关键节点', en: 'Select shapes; drag handles to adjust control points' },
        'ann.tool.ellipse': { zh: '圈', en: 'Ellipse' },
        'ann.tool.ellipse_tip': { zh: '拖动绘制椭圆', en: 'Drag to draw an ellipse' },
        'ann.tool.rect': { zh: '框', en: 'Rectangle' },
        'ann.tool.rect_tip': { zh: '拖动绘制矩形', en: 'Drag to draw a rectangle' },
        'ann.tool.line': { zh: '线条', en: 'Line' },
        'ann.tool.line_tip': {
            zh: '点击添加节点，双击或 Enter 完成；可设置两端 marker 和曲线',
            en: 'Click to add points, double-click or press Enter to finish; supports start/end markers and curves'
        },
        'ann.tool.change_arrow': { zh: '示意箭头', en: 'Block Arrow' },
        'ann.tool.change_arrow_tip': {
            zh: '拖动绘制粗箭头；可调弯曲度和箭身宽度',
            en: 'Drag to draw a block arrow; adjustable curvature and shaft width'
        },
        'ann.tool.callout': { zh: '标注', en: 'Callout' },
        'ann.tool.callout_tip': {
            zh: '从要标注的位置拖到空白处，生成云状文字标注',
            en: 'Drag from target point to blank space to create a cloud text callout'
        },
        'ann.tool.text': { zh: '文字', en: 'Text' },
        'ann.tool.text_tip': { zh: '点击位置输入文字', en: 'Click to insert text' },
        'ann.tool.class': { zh: '类', en: 'Class' },
        'ann.tool.class_tip': {
            zh: '插入类对象，可填写类名、类型、属性和方法',
            en: 'Insert a class box with name, stereotype, attributes, and methods'
        },
        'ann.tool.interface': { zh: '接口', en: 'Interface' },
        'ann.tool.interface_tip': {
            zh: '插入 UML 接口符号（提供/使用/组合）',
            en: 'Insert a UML interface symbol (provided / required / combined)'
        },
        'ann.tool.hotkey_fmt': { zh: '{tip}（{key}）', en: '{tip} ({key})' },
        'ann.prop.id': { zh: '对象 ID', en: 'Object ID' },
        'ann.prop.id_tip': {
            zh: '对象 ID（修改后所有引用它的对象会同步更新）',
            en: 'Object ID (renaming updates all references to it)'
        },
        'ann.prop.show_id_check': { zh: '显示 ID', en: 'Show ID' },
        'ann.prop.show_id_tip': { zh: '选中对象上方是否显示 ID', en: 'Whether to show ID badge above selected object' },
        'ann.prop.show_id': { zh: '上方 ID 标注', en: 'Top ID Badge' },
        'ann.prop.color': { zh: '颜色', en: 'Color' },
        'ann.prop.width': { zh: '线宽', en: 'Stroke Width' },
        'ann.prop.dash': { zh: '线型', en: 'Line Style' },
        'ann.prop.dash_solid': { zh: '实线', en: 'Solid' },
        'ann.prop.dash_dashed': { zh: '虚线', en: 'Dashed' },
        'ann.marker.none': { zh: '无箭头', en: 'None' },
        'ann.marker.arrow': { zh: '实心箭头', en: 'Filled Arrow' },
        'ann.marker.open': { zh: '开放箭头', en: 'Open Arrow' },
        'ann.marker.triangle': { zh: '空心三角（继承）', en: 'Hollow Triangle (Inherit)' },
        'ann.marker.diamond': { zh: '实心菱形（组合）', en: 'Filled Diamond (Compose)' },
        'ann.marker.odiamond': { zh: '空心菱形（聚合）', en: 'Hollow Diamond (Aggregate)' },
        'ann.marker.dot': { zh: '圆点', en: 'Dot' },
        'ann.marker.bar': { zh: '竖线', en: 'Bar' },
        'ann.prop.marker_start_tip': { zh: '起点箭头/marker', en: 'Start arrow / marker' },
        'ann.prop.marker_end_tip': { zh: '终点箭头/marker', en: 'End arrow / marker' },
        'ann.prop.marker_start': { zh: '起点箭头', en: 'Start Arrow' },
        'ann.prop.marker_end': { zh: '终点箭头', en: 'End Arrow' },
        'ann.prop.curve': { zh: '曲线', en: 'Curve' },
        'ann.prop.curve_tip': { zh: '新绘制的线条使用曲线', en: 'Draw smooth curves for lines' },
        'ann.prop.closed': { zh: '闭合', en: 'Closed' },
        'ann.prop.closed_tip': { zh: '首尾相连（闭合后可填充）', en: 'Connect end to start (fillable once closed)' },
        'ann.prop.bind_start_tip': { zh: '起点关联对象', en: 'Start bound object' },
        'ann.prop.bind_end_tip': { zh: '终点关联对象', en: 'End bound object' },
        'ann.prop.bind_callout_tip': { zh: '标注关联对象', en: 'Callout target object' },
        'ann.prop.bind_start': { zh: '起点关联', en: 'Start Target' },
        'ann.prop.bind_end': { zh: '终点关联', en: 'End Target' },
        'ann.prop.bind_callout': { zh: '标注关联', en: 'Callout Target' },
        'ann.prop.unbound': { zh: '未关联', en: 'Unbound' },
        'ann.prop.iface_mode': { zh: '接口角色', en: 'Interface Role' },
        'ann.prop.iface_provider_opt': { zh: '提供接口（圆）', en: 'Provided (Lollipop)' },
        'ann.prop.iface_consumer_opt': { zh: '使用接口（半圆）', en: 'Required (Socket)' },
        'ann.prop.iface_both_opt': { zh: '提供+使用（组合）', en: 'Provided + Required' },
        'ann.prop.iface_provider': { zh: '提供方对象', en: 'Provider Object' },
        'ann.prop.iface_consumer': { zh: '使用方对象', en: 'Consumer Object' },
        'ann.prop.iface_size_tip': { zh: '接口符号大小', en: 'Interface symbol size' },
        'ann.prop.iface_size': { zh: '接口大小', en: 'Interface Size' },
        'ann.prop.bend': { zh: '弯曲度', en: 'Curvature' },
        'ann.prop.thickness': { zh: '箭身宽度', en: 'Shaft Width' },
        'ann.prop.font_size': { zh: '文字大小', en: 'Font Size' },
        'ann.prop.rotation_tip': { zh: '旋转角度（度）', en: 'Rotation angle (degrees)' },
        'ann.prop.rotation': { zh: '旋转角度', en: 'Rotation' },
        'ann.prop.class_name_size': { zh: '类名字号', en: 'Class Name Size' },
        'ann.prop.class_body_size_tip': {
            zh: '类正文（类型、属性、方法）字号',
            en: 'Class body (stereotype, attributes, methods) font size'
        },
        'ann.prop.class_body_size': { zh: '类正文字号', en: 'Body Font Size' },
        'ann.prop.class_stereotype_tip': { zh: '类型（显示为 <<type>>）', en: 'Stereotype (shown as <<type>>)' },
        'ann.prop.class_stereotype': { zh: '类型', en: 'Stereotype' },
        'ann.prop.class_attrs_tip': { zh: '类属性', en: 'Class attributes' },
        'ann.prop.class_attrs_ph': { zh: '每行一个属性', en: 'One attribute per line' },
        'ann.prop.class_attrs': { zh: '属性', en: 'Attributes' },
        'ann.prop.class_methods_tip': { zh: '类方法', en: 'Class methods' },
        'ann.prop.class_methods_ph': { zh: '每行一个方法', en: 'One method per line' },
        'ann.prop.class_methods': { zh: '方法', en: 'Methods' },
        'ann.prop.class_name': { zh: '类名', en: 'Class Name' },
        'ann.prop.text': { zh: '文本内容', en: 'Text Content' },
        'ann.prop.text_width_tip': { zh: '文本宽度（自动换行）', en: 'Text width (auto-wrap)' },
        'ann.prop.text_width': { zh: '文本宽度', en: 'Text Width' },
        'ann.prop.fill_color': { zh: '填充颜色', en: 'Fill Color' },
        'ann.prop.fill': { zh: '填充', en: 'Fill' },
        'ann.prop.fill_opacity': { zh: '填充透明度', en: 'Fill Opacity' },
        'ann.info.multi': { zh: '已选：{count} 个图元', en: 'Selected: {count} shapes' },
        'ann.info.default_style': { zh: '新建对象默认样式', en: 'Default style for new shapes' },
        'ann.info.closed_prefix': { zh: '闭合{name}', en: 'Closed {name}' },
        'ann.info.single': { zh: '已选：{name}{dims}', en: 'Selected: {name}{dims}' },
        'ann.act.undo': { zh: '撤销', en: 'Undo' },
        'ann.act.undo_tip': { zh: '撤销（Ctrl/⌘+Z）', en: 'Undo (Ctrl/⌘+Z)' },
        'ann.act.redo': { zh: '重做', en: 'Redo' },
        'ann.act.redo_tip': { zh: '重做（Ctrl/⌘+Shift+Z）', en: 'Redo (Ctrl/⌘+Shift+Z)' },
        'ann.act.copy_tip': { zh: '复制选中的对象（Ctrl/⌘+C）', en: 'Copy selected shapes (Ctrl/⌘+C)' },
        'ann.act.cut': { zh: '剪切', en: 'Cut' },
        'ann.act.cut_tip': { zh: '剪切选中的对象（Ctrl/⌘+X）', en: 'Cut selected shapes (Ctrl/⌘+X)' },
        'ann.act.paste': { zh: '粘贴', en: 'Paste' },
        'ann.act.paste_tip': { zh: '粘贴对象（Ctrl/⌘+V）', en: 'Paste shapes (Ctrl/⌘+V)' },
        'ann.act.delete_tip': { zh: '删除选中图元（Delete / Backspace）', en: 'Delete selected shapes (Delete / Backspace)' },
        'ann.act.clear_canvas_tip': { zh: '清空画布对象（锁定对象保留，X）', en: 'Clear canvas shapes (locked shapes kept, X)' },
        'ann.act.clear_ann_tip': { zh: '清空所有标注（锁定对象保留，X）', en: 'Clear all annotations (locked shapes kept, X)' },
        'ann.act.clear_canvas': { zh: '清空画布对象', en: 'Clear canvas shapes' },
        'ann.act.clear_ann': { zh: '清空标注层', en: 'Clear annotation layer' },
        'ann.act.clear_canvas_confirm': {
            zh: '清空画布对象？锁定的对象会保留。',
            en: 'Clear all canvas shapes? Locked shapes will be kept.'
        },
        'ann.act.clear_ann_confirm': {
            zh: '清空所有标注？锁定的对象会保留。',
            en: 'Clear all annotations? Locked shapes will be kept.'
        },
        'ann.align.tip': { zh: '对齐选中的对象', en: 'Align selected shapes' },
        'ann.align.placeholder': { zh: '对齐…', en: 'Align…' },
        'ann.align.left': { zh: '左对齐', en: 'Align Left' },
        'ann.align.hcenter': { zh: '水平居中', en: 'Align Center' },
        'ann.align.right': { zh: '右对齐', en: 'Align Right' },
        'ann.align.top': { zh: '顶对齐', en: 'Align Top' },
        'ann.align.vcenter': { zh: '垂直居中', en: 'Align Middle' },
        'ann.align.bottom': { zh: '底对齐', en: 'Align Bottom' },
        'ann.act.zoom_out': { zh: '缩小', en: 'Zoom Out' },
        'ann.act.zoom_out_tip': {
            zh: '缩小视图（不改变画板）；Ctrl+滚轮缩放，按住中键拖动平移',
            en: 'Zoom out view (canvas size unchanged); Ctrl+wheel to zoom, middle-drag to pan'
        },
        'ann.act.zoom_in': { zh: '放大', en: 'Zoom In' },
        'ann.act.zoom_in_tip': {
            zh: '放大视图（不改变画板）；Ctrl+滚轮缩放，按住中键拖动平移',
            en: 'Zoom in view (canvas size unchanged); Ctrl+wheel to zoom, middle-drag to pan'
        },
        'ann.act.fit': { zh: '适应', en: 'Fit' },
        'ann.act.fit_tip': { zh: '视图适应窗口并重置缩放', en: 'Fit view to window and reset zoom' },
        'ann.act.snap': { zh: '吸附', en: 'Snap' },
        'ann.act.snap_tip': { zh: '移动和绘制时吸附到 40px 网格', en: 'Snap to 40px grid while moving and drawing' },
        'ann.status.snap_on': { zh: '网格吸附已开启（40px）', en: 'Grid snap enabled (40px)' },
        'ann.status.snap_off': { zh: '网格吸附已关闭', en: 'Grid snap disabled' },
        'ann.act.group': { zh: '组合', en: 'Group' },
        'ann.act.group_tip': { zh: '组合选中的对象（Ctrl/⌘+G）', en: 'Group selected shapes (Ctrl/⌘+G)' },
        'ann.act.ungroup': { zh: '取消组合', en: 'Ungroup' },
        'ann.act.ungroup_tip': { zh: '取消组合（Ctrl/⌘+Shift+G）', en: 'Ungroup selected group (Ctrl/⌘+Shift+G)' },
        'ann.act.lock': { zh: '锁定', en: 'Lock' },
        'ann.act.lock_tip': {
            zh: '锁定选中的对象，使其暂时不能选择或移动',
            en: 'Lock selected shapes so they cannot be selected or moved'
        },
        'ann.act.unlock_all': { zh: '解除全部锁定', en: 'Unlock All' },
        'ann.act.unlock_all_tip': { zh: '解除当前画布中全部对象的锁定', en: 'Unlock all locked shapes on the canvas' },
        'ann.act.canvas_resize': { zh: '画板缩放…', en: 'Resize Canvas…' },
        'ann.act.canvas_resize_tip': { zh: '缩放画板和全部内容', en: 'Resize canvas and scale all contents' },
        'ann.editor.title_svg': { zh: '示意图编辑', en: 'Diagram Editor' },
        'ann.editor.title_ann': { zh: '图片标注', en: 'Image Annotation' },
        'ann.editor.export_tip': { zh: '导出 SVG（G）', en: 'Export SVG (G)' },
        'ann.editor.export_aria': { zh: '导出 SVG', en: 'Export SVG' },
        'ann.editor.save_ann_tip': { zh: '保存标注（S）', en: 'Save Annotation (S)' },
        'ann.editor.save_ann_aria': { zh: '保存标注', en: 'Save Annotation' },
        'ann.editor.save_svg_tip': { zh: '保存 SVG（S）', en: 'Save SVG (S)' },
        'ann.editor.save_svg_aria': { zh: '保存 SVG', en: 'Save SVG' },
        'ann.editor.close_tip': { zh: '关闭（Esc）', en: 'Close (Esc)' },
        'ann.editor.object_tools': { zh: '对象工具箱', en: 'Shape Toolbox' },
        'ann.editor.edit_tools': { zh: '编辑工具箱', en: 'Edit Toolbar' },
        'ann.editor.prop_tools': { zh: '对象属性修改工具箱', en: 'Properties Panel' },
        'ann.status.min_3_pts': { zh: '至少需要 3 个点才能闭合', en: 'At least 3 points are required to close a shape' },
        'ann.class.dialog_aria': { zh: '编辑类对象', en: 'Edit Class Object' },
        'ann.class.edit_iface': { zh: '编辑接口', en: 'Edit Interface' },
        'ann.class.edit_class': { zh: '编辑类', en: 'Edit Class' },
        'ann.class.stereotype_html': {
            zh: '类型（显示为 &lt;&lt;type&gt;&gt;）',
            en: 'Stereotype (shown as &lt;&lt;type&gt;&gt;)'
        },
        'ann.status.id_empty': { zh: '对象 ID 不能为空', en: 'Object ID cannot be empty' },
        'ann.status.id_invalid': {
            zh: '对象 ID 只能包含字母、数字、汉字、下划线、点、冒号、连字符',
            en: 'Object ID may only contain letters, digits, CJK characters, underscores, dots, colons, and hyphens'
        },
        'ann.status.id_exists': { zh: '对象 ID 已存在：{id}', en: 'Object ID already exists: {id}' },
        'ann.status.id_renamed': { zh: '对象 ID 已修改：{id}', en: 'Object ID updated: {id}' },
        'ann.inline.placeholder': { zh: '输入文字', en: 'Enter text' },
        'ann.inline.aria': { zh: '在画布中编辑文字', en: 'Edit text on canvas' },
        'ann.status.callout_edit_hint': {
            zh: '拖四角改大小，拖箭头尖改指向；双击或「改文字」编辑文字',
            en: 'Drag corners to resize, drag pointer tip to retarget; double-click to edit text'
        },
        'ann.status.pen_hint': {
            zh: '点击继续加点；点击起点闭合；双击或 Enter 完成，Esc 取消',
            en: 'Click to add points; click start point to close; double-click or Enter to finish, Esc to cancel'
        },
        'ann.status.pen_closed_hint': {
            zh: '已闭合；勾选「填充」即可填充',
            en: 'Shape closed; check "Fill" to fill interior'
        },
        'ann.status.callout_drag_more': {
            zh: '请从要标注的位置拖到空白处',
            en: 'Drag from the point to annotate out to blank space'
        },
        'ann.status.callout_release_hint': {
            zh: '拖到空白处再松开；箭头会指回起点',
            en: 'Drag to blank space and release; the arrow points back to the start'
        },
        'ann.canvas.range_err': {
            zh: '画板尺寸需要在 50 到 5000 之间',
            en: 'Canvas dimensions must be between 50 and 5000'
        },
        'ann.canvas.resized': {
            zh: '画板已缩放为 {w}×{h}（显示时自动适配窗口）',
            en: 'Canvas resized to {w}×{h} (auto-fits window when displayed)'
        },
        'ann.canvas.title': { zh: '缩放画板', en: 'Resize Canvas' },
        'ann.canvas.desc': {
            zh: '当前画板 {w} × {h} 像素。缩放会同时缩放画板上的全部内容；锁定比例时，修改宽、高或比例会联动。窗口显示会自动适配画板大小。',
            en: 'Current canvas is {w} × {h} px. Resizing scales all canvas contents together; when aspect ratio is locked, width, height, and scale stay linked.'
        },
        'ann.canvas.width_px': { zh: '宽度（px）', en: 'Width (px)' },
        'ann.canvas.height_px': { zh: '高度（px）', en: 'Height (px)' },
        'ann.canvas.scale_pct': { zh: '比例（%）', en: 'Scale (%)' },
        'ann.canvas.lock_ratio': { zh: '锁定比例', en: 'Lock aspect ratio' },
        'ann.canvas.wh_range_err': {
            zh: '宽高需要在 50 到 5000 之间',
            en: 'Width and height must be between 50 and 5000'
        },
        'ann.export.title': { zh: '导出带标注 SVG', en: 'Export Annotated SVG' },
        'ann.export.ref_hint': { zh: '如果需要引用该图片，参考：', en: 'To reference the exported SVG:' },
        'ann.export.warning': {
            zh: '“删除原图和标注”会删除原图片和 .ann.svg；源文件中旧的图片引用需要你手动改成上面的 SVG。',
            en: '"Delete original image & annotation" removes both the original image and .ann.svg; update old image references in your note manually to the SVG above.'
        },
        'ann.export.keep_tip': { zh: '确定（保留原图和标注）', en: 'Confirm (keep original image & annotation)' },
        'ann.export.keep_aria': { zh: '确定，保留原图和标注', en: 'Confirm, keep original image and annotation' },
        'ann.export.del_tip': { zh: '确定（删除原图和标注）', en: 'Confirm (delete original image & annotation)' },
        'ann.export.del_aria': { zh: '确定，删除原图和标注', en: 'Confirm, delete original image and annotation' },
        'ann.export.merge_desc': {
            zh: '将把 {src} 和它的标注合并成 {out}。',
            en: 'Merge {src} and its annotations into {out}.'
        },
        'ann.export.exporting': { zh: '正在导出 SVG…', en: 'Exporting SVG…' },
        'ann.export.exported': { zh: '已导出: {path}', en: 'Exported: {path}' },
        'ann.export.failed': { zh: '导出失败', en: 'Export failed' },
        'ann.save.saving': { zh: '保存中…', en: 'Saving…' },
        'ann.save.failed': { zh: '保存失败', en: 'Save failed' },
        'ann.close.title': { zh: '有未保存的修改', en: 'Unsaved Changes' },
        'ann.close.desc': { zh: '关闭前要保存这次修改吗？', en: 'Save your changes before closing?' },
        'ann.close.discard': { zh: '放弃修改', en: 'Discard Changes' },
        'ann.close.save_close': { zh: '保存并关闭', en: 'Save & Close' },
        'ann.close.saving': { zh: '正在保存…', en: 'Saving…' }
    };
    if (window.NmI18n && typeof window.NmI18n.register === 'function') {
        window.NmI18n.register(_CATALOG);
    }
    function _t(key, params) {
        if (window.NmI18n && typeof window.NmI18n.t === 'function') {
            return window.NmI18n.t(key, params);
        }
        var entry = _CATALOG[key];
        var text = entry ? entry.zh : key;
        if (params) {
            text = text.replace(/\{(\w+)\}/g, function (_, k) {
                return params[k] != null ? String(params[k]) : '';
            });
        }
        return text;
    }

    function readShowIdBadgePreference() {
        try {
            var stored = window.localStorage.getItem('nm_show_id_badge');
            return stored === null ? true : stored !== '0';
        } catch (e) {
            return true;
        }
    }

    function saveShowIdBadgePreference(show) {
        try {
            window.localStorage.setItem('nm_show_id_badge', show ? '1' : '0');
        } catch (e) {}
    }

    function makeSvg(tag, attrs) {
        var el = document.createElementNS(NS, tag);
        Object.keys(attrs || {}).forEach(function (key) {
            el.setAttribute(key, String(attrs[key]));
        });
        return el;
    }

    /* 清掉编辑器运行时的内联样式（选中光晕、鼠标指针），保存和叠层更新时用。 */
    function cleanSvgStyles(root) {
        if (!root) return;
        var nodes = [root];
        if (root.querySelectorAll) {
            Array.prototype.push.apply(
                nodes,
                Array.prototype.slice.call(root.querySelectorAll('[style]'))
            );
        }
        nodes.forEach(function (node) {
            if (!node.style) return;
            node.style.filter = '';
            node.style.pointerEvents = '';
            node.style.cursor = '';
            if (!node.getAttribute('style')) node.removeAttribute('style');
        });
    }

    function parseProjectUrl(src) {
        try {
            var u = new URL(src, window.location.href);
            if (u.origin !== window.location.origin) return null;
            var m = u.pathname.match(/^\/p\/(\d+)\/(.+)$/);
            if (!m || parseInt(m[1], 10) !== project) return null;
            var path;
            try { path = decodeURIComponent(m[2]); } catch (e) { path = m[2]; }
            u.search = '';
            u.hash = '';
            return {url: u.href, rel: path, sidecar: u.href + '.ann.svg'};
        } catch (e) {
            return null;
        }
    }
    function parseProjectImage(img) {
        return parseProjectUrl(img.currentSrc || img.src);
    }
    /* “编辑”：按扩展名调用配置的外部编辑器（image_editors），没配置就用系统默认程序。
       保存后由 daemon 的文件监控重建页面。 */
    function openExternal(info, statusEl) {
        var tempAsset = !!info.tempAsset;
        fetch(tempAsset ? '/api/open_temp_asset' : '/api/open_asset', {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(tempAsset
                ? {file: info.tempAsset.file, base: info.tempAsset.base}
                : {project: project, path: info.rel})
        })
            .then(function (r) { return r.json(); })
            .then(function (data) {
                if (statusEl) {
                    statusEl.textContent = data.ok
                        ? _t('ann.ext.opened', { editor: data.editor || _t('ann.ext.default_app') })
                        : _t('ann.ext.failed', { err: data.error || '' });
                    statusEl.style.display = 'inline-block';
                    setTimeout(function () { statusEl.textContent = ''; statusEl.style.display = 'none'; }, 4000);
                }
            })
            .catch(function () {
                if (statusEl) {
                    statusEl.textContent = _t('ann.ext.net_err');
                    statusEl.style.display = 'inline-block';
                }
            });
    }
    function isDrawioImage(info) {
        return /\.drawio$/i.test(String((info && info.rel) || ''));
    }

    var IMAGE_EDIT_MODES = {
        annotate: 'annotate', annotation: 'annotate', mark: 'annotate', markup: 'annotate',
        external: 'external', ext: 'external',
        internal: 'internal', diagram: 'internal', builtin: 'internal'
    };

    function normalizeImageEditMode(value) {
        var raw = String(value || '').trim().toLowerCase();
        return raw ? (IMAGE_EDIT_MODES[raw] || '') : '';
    }

    function imageEditModeAllowed(info, mode) {
        var rel = String((info && info.rel) || '');
        if (mode === 'internal') return /\.svg$/i.test(rel);
        if (mode === 'annotate') return !isDrawioImage(info);
        return mode === 'external';
    }

    function annotationOverlayFor(img) {
        if (!img || !img.closest) return null;
        var wrap = img.closest('.nm-annotated-media');
        return wrap ? wrap.querySelector('.nm-annotation-layer') : null;
    }

    function openImageAnnotation(img, info) {
        var background = img;
        if (!background) {
            background = new Image();
            background.src = info.url;
        }
        openEditor(background, info, annotationOverlayFor(img));
    }

    function openImageEditMode(img, info, mode, status) {
        mode = normalizeImageEditMode(mode);
        if (!mode || !imageEditModeAllowed(info, mode)) return false;
        if (mode === 'annotate') {
            openImageAnnotation(img, info);
            return true;
        }
        if (mode === 'internal') {
            openSvgFileEditor(img, info);
            return true;
        }
        openExternal(info, status);
        return true;
    }

    function openImageEditChoice(img, info, status) {
        if (editor) {
            closeEditor(function () { openImageEditChoice(img, info, status); });
            return;
        }
        var rel = String((info && info.rel) || '');
        var isSvg = /\.svg$/i.test(rel);
        var canAnnotate = !isDrawioImage(info);
        var title = isSvg ? _t('ann.choice.title_svg') : _t('ann.choice.title_img');
        var desc = isSvg
            ? _t('ann.choice.desc_svg')
            : (canAnnotate ? _t('ann.choice.desc_img')
                           : _t('ann.choice.desc_drawio'));
        var buttons = '';
        if (canAnnotate) {
            buttons += '<button type="button" class="nm-annotate-cancel nm-edit-annotate">' + _t('ann.choice.btn_annotate') + '</button>';
        }
        buttons += '<button type="button" class="' + (isSvg ? 'nm-annotate-cancel' : 'nm-annotate-save') +
            ' nm-edit-external">' + _t('ann.choice.btn_external') + '</button>';
        if (isSvg) {
            buttons += '<button type="button" class="nm-annotate-save nm-edit-internal">' + _t('ann.choice.btn_internal') + '</button>';
        }
        var closeText = _t('ann.common.close');
        var overlay = document.createElement('div');
        overlay.className = 'nm-zoom-overlay nm-edit-choice-overlay';
        overlay.innerHTML = '<div class="nm-zoom-dialog nm-edit-choice-dialog" role="dialog" aria-label="' + title + '">' +
            '<div class="nm-zoom-head"><h2>' + title + '</h2>' +
            '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">×</button></div>' +
            '<p class="nm-export-desc">' + desc + '</p>' +
            '<div class="nm-export-actions">' + buttons + '</div></div>';
        document.body.appendChild(overlay);
        var annotateBtn = overlay.querySelector('.nm-edit-annotate');
        var externalBtn = overlay.querySelector('.nm-edit-external');
        var internalBtn = overlay.querySelector('.nm-edit-internal');
        var defaultBtn = isSvg && internalBtn ? internalBtn : externalBtn;
        function close() { if (overlay.parentNode) overlay.parentNode.removeChild(overlay); }
        overlay.querySelector('.nm-zoom-close').addEventListener('click', close);
        overlay.addEventListener('mousedown', function (event) {
            if (event.target === overlay) close();
        });
        overlay.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') {
                event.preventDefault();
                close();
                return;
            }
            if (event.key !== 'Enter') return;
            event.preventDefault();
            var active = document.activeElement;
            var target = active && overlay.contains(active) && active.tagName === 'BUTTON' &&
                !active.disabled ? active : defaultBtn;
            target.click();
        });
        if (annotateBtn) annotateBtn.addEventListener('click', function () {
            close();
            openImageAnnotation(img, info);
        });
        externalBtn.addEventListener('click', function () {
            close();
            openExternal(info, status);
        });
        if (internalBtn) internalBtn.addEventListener('click', function () {
            close();
            openSvgFileEditor(img, info);
        });
        if (defaultBtn) defaultBtn.focus();
    }

    function addEditButton(actions, img, info) {
        var edit = document.createElement('button');
        edit.type = 'button';
        edit.className = 'nm-annotate-btn nm-image-edit-btn';
        edit.textContent = _t('ann.btn.edit');
        edit.title = _t('ann.btn.edit_title');
        edit.setAttribute('data-i18n', 'ann.btn.edit');
        edit.setAttribute('data-i18n-title', 'ann.btn.edit_title');
        edit.style.display = (info.rel || info.tempAsset) ? '' : 'none';
        actions.appendChild(edit);
        var status = document.createElement('span');
        status.className = 'nm-image-edit-status';
        status.style.display = 'none';
        actions.appendChild(status);
        edit.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            if (info.rel && !isDrawioImage(info)) openImageEditChoice(img, info, status);
            else openExternal(info, status);
        });
    }

    function findRenderedImage(rel) {
        var nodes = document.querySelectorAll('#nm-panel-render img');
        for (var i = 0; i < nodes.length; i++) {
            var info = parseProjectImage(nodes[i]);
            if (info && info.rel === rel) return nodes[i];
        }
        return null;
    }

    /* 从源码里的图片引用打开图片编辑：默认弹选择框；指定 mode 时直接进入
       对应的标注/内置示意图/外部编辑入口。 */
    function openImageEditorByRef(ref, mode) {
        if (project == null) return false;
        var info;
        try {
            info = parseProjectUrl(new URL(String(ref || ''), window.location.href).href);
        } catch (e) {
            return false;
        }
        if (!info) return false;
        var requestedMode = normalizeImageEditMode(mode);
        if (mode && !requestedMode) return false;
        if (requestedMode && !imageEditModeAllowed(info, requestedMode)) return false;
        var img = findRenderedImage(info.rel);
        function proceed() {
            if (requestedMode) openImageEditMode(img, info, requestedMode, null);
            else if (isDrawioImage(info)) openExternal(info, null);
            else openImageEditChoice(img, info, null);
        }
        if (editor) {
            closeEditor(proceed);
            return true;
        }
        proceed();
        return true;
    }
    window.nmOpenImageEditorByRef = openImageEditorByRef;

    function blankSvgImageSrc(svgText) {
        var doc = new DOMParser().parseFromString(String(svgText || ''), 'image/svg+xml');
        var root = doc.documentElement;
        var viewBox = root ? String(root.getAttribute('viewBox') || '').trim() : '';
        var width = root ? parseFloat(root.getAttribute('width') || '0') : 0;
        var height = root ? parseFloat(root.getAttribute('height') || '0') : 0;
        if (viewBox) {
            var parts = viewBox.replace(/,/g, ' ').split(/\s+/).map(Number);
            if (parts.length === 4 && isFinite(parts[2]) && isFinite(parts[3]) &&
                parts[2] > 0 && parts[3] > 0) {
                width = parts[2];
                height = parts[3];
            }
        }
        if (!(width > 0) || !(height > 0)) { width = 1000; height = 700; }
        var body = '<svg xmlns="http://www.w3.org/2000/svg" width="' +
            width + '" height="' + height + '"' +
            (viewBox ? ' viewBox="' + viewBox + '"' : '') + '></svg>';
        return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(body);
    }

    function openSvgFileEditor(img, info) {
        fetch(info.url, {cache: 'no-store'})
            .then(function (response) {
                if (!response.ok) throw new Error('HTTP ' + response.status);
                return response.text();
            })
            .then(function (text) {
                var next = {};
                Object.keys(info || {}).forEach(function (key) { next[key] = info[key]; });
                next.mode = 'svg';
                next.initialSvg = text;
                openEditor(img, next, null);
            })
            .catch(function (error) {
                window.alert(_t('ann.svg.open_err', { err: error && error.message ? error.message : error }));
            });
    }

    function addSvgFileButton(actions, img, info) {
        if (!info || !info.rel || !/\.svg$/i.test(info.rel)) return;
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'nm-annotate-btn nm-svg-file-edit-btn';
        button.style.display = 'none';
        button.textContent = _t('ann.btn.svg_edit');
        button.title = _t('ann.btn.svg_edit_title');
        button.setAttribute('data-i18n', 'ann.btn.svg_edit');
        button.setAttribute('data-i18n-title', 'ann.btn.svg_edit_title');
        button.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openSvgFileEditor(img, info);
        });
        actions.appendChild(button);
    }

    function importSvgChildren(target, source) {
        target.innerHTML = '';
        var parser = new DOMParser();
        var doc;
        try {
            doc = parser.parseFromString(source, 'image/svg+xml');
        } catch (e) {
            return false;
        }
        var root = doc.documentElement;
        if (!root || root.nodeName.toLowerCase() !== 'svg') return false;
        var viewBox = root.getAttribute('viewBox');
        if (viewBox) target.setAttribute('viewBox', viewBox);
        ['width', 'height'].forEach(function (name) {
            var value = root.getAttribute(name);
            if (value) target.setAttribute(name, value);
        });
        var children = root.childNodes;
        for (var i = 0; i < children.length; i++) {
            var node = children[i];
            if (node.nodeName.toLowerCase() === 'script') continue;
            target.appendChild(document.importNode(node, true));
        }
        return true;
    }

    function naturalBox(img, svg) {
        var w = img.naturalWidth || 1000;
        var h = img.naturalHeight || 700;
        if (!svg.getAttribute('viewBox')) {
            svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
        }
        return {w: w, h: h};
    }

    /* 标注编辑器的小工具：图元种类、折线/曲线数据、云形路径和文字换行。
       这些函数不依赖编辑器状态，放在外层便于复用。 */
    var measureCtx = null;

    function textMeasure(text, fontSize) {
        if (!measureCtx) {
            try { measureCtx = document.createElement('canvas').getContext('2d'); }
            catch (e) { measureCtx = null; }
        }
        if (!measureCtx) return String(text).length * fontSize * 0.58;
        measureCtx.font = fontSize + 'px sans-serif';
        return measureCtx.measureText(String(text)).width;
    }

    function clampValue(value, min, max) {
        return Math.max(min, Math.min(max, value));
    }

    function numberOr(value, fallback) {
        var n = Number(value);
        return isFinite(n) ? n : fallback;
    }

    function round2(value) {
        return Math.round((Number(value) || 0) * 100) / 100;
    }

    function isEditableSvgElement(node) {
        if (!node || node.nodeType !== 1) return false;
        if (node.namespaceURI && node.namespaceURI !== NS) return false;
        if (node.getAttribute && node.getAttribute('data-nm-locked') === '1') return false;
        var tag = (node.localName || node.nodeName || '').toLowerCase();
        if (tag === 'defs' || tag === 'title' || tag === 'desc' ||
            tag === 'metadata' || tag === 'style' || tag === 'script') return false;
        return true;
    }

    function parseTranslateTransform(value) {
        var text = String(value || '').trim();
        if (!text) return {tx: 0, ty: 0, simple: true};
        var match = text.match(/^translate\(\s*([-\d.]+)(?:[,\s]+([-\d.]+))?\s*\)$/);
        if (!match) return {tx: 0, ty: 0, simple: false};
        return {tx: Number(match[1]) || 0, ty: Number(match[2]) || 0, simple: true};
    }

    function shapeKind(node) {
        if (!node || node.nodeType !== 1) return '';
        var explicit = node.getAttribute('data-nm-kind');
        if (explicit) return explicit;
        return node.nodeName.toLowerCase();
    }

    function shapeRotation(node) {
        return Number(node && node.getAttribute('data-nm-rotation')) || 0;
    }

    function lineLike(node) {
        var kind = shapeKind(node);
        return kind === 'line' || kind === 'polyline' || kind === 'bezier';
    }

    function textSource(node) {
        var encoded = node.getAttribute && node.getAttribute('data-nm-text-json');
        if (encoded != null) {
            try {
                var parsed = JSON.parse(encoded);
                if (typeof parsed === 'string') return parsed;
            } catch (e) {}
        }
        if (node.hasAttribute && node.hasAttribute('data-nm-text')) {
            return node.getAttribute('data-nm-text') || '';
        }
        return node.textContent || '';
    }

    function bindingTargetLabel(node, withId) {
        var kind = shapeKind(node);
        var names = {
            rect: _t('ann.shape.rect'), ellipse: _t('ann.shape.ellipse'),
            line: _t('ann.shape.line'), arrow: _t('ann.shape.arrow'),
            polyline: _t('ann.shape.polyline'), bezier: _t('ann.shape.bezier'),
            text: _t('ann.shape.text'), callout: _t('ann.shape.callout'),
            group: _t('ann.shape.group'), 'class': _t('ann.shape.class'),
            interface: _t('ann.shape.interface'), 'uml-interface': _t('ann.shape.interface'),
            'change-arrow': _t('ann.shape.change_arrow')
        };
        var name = names[kind] || kind || node.nodeName.toLowerCase();
        if (kind === 'class' || kind === 'interface') {
            var cls = node.getAttribute('data-nm-name') || '';
            if (cls) name = name + ' ' + cls;
        } else if (kind === 'uml-interface') {
            var mode = node.getAttribute('data-nm-interface-mode') || 'provider';
            var modeLabel = ({
                provider: _t('ann.iface.provider'),
                consumer: _t('ann.iface.consumer'),
                both: _t('ann.iface.both')
            }[mode] || mode);
            name = _t('ann.iface.mode_fmt', { name: name, mode: modeLabel });
        } else if (kind === 'text') {
            name = name + ' ' + String(textSource(node) || '').slice(0, 20);
        }
        var id = node.getAttribute('data-nm-id') || '';
        if (withId === false) return name;
        return name + (id ? ' [' + id + ']' : '');
    }

    function markerKind(node, position) {
        var key = 'data-nm-' + position + '-marker';
        if (node.hasAttribute && node.hasAttribute(key)) {
            return node.getAttribute(key) || '';
        }
        if (node.getAttribute && node.getAttribute('marker-' + position)) return 'arrow';
        return '';
    }

    function parsePointList(text) {
        var nums = String(text || '').trim().split(/[\s,]+/).map(Number);
        var points = [];
        for (var i = 0; i + 1 < nums.length; i += 2) {
            if (!isFinite(nums[i]) || !isFinite(nums[i + 1])) continue;
            points.push({x: nums[i], y: nums[i + 1]});
        }
        return points;
    }

    function pointListText(points) {
        return points.map(function (p) {
            return round2(p.x) + ',' + round2(p.y);
        }).join(' ');
    }

    function parseBezierNodes(text) {
        var raw;
        try { raw = JSON.parse(text || '[]'); }
        catch (e) { return []; }
        if (!Array.isArray(raw)) return [];
        return raw.map(function (node) {
            var x = numberOr(node && node.x, 0);
            var y = numberOr(node && node.y, 0);
            return {
                x: x, y: y,
                ix: numberOr(node && node.ix, x),
                iy: numberOr(node && node.iy, y),
                ox: numberOr(node && node.ox, x),
                oy: numberOr(node && node.oy, y)
            };
        });
    }

    function bezierNodesText(nodes) {
        return JSON.stringify(nodes.map(function (node) {
            return {
                x: round2(node.x), y: round2(node.y),
                ix: round2(node.ix), iy: round2(node.iy),
                ox: round2(node.ox), oy: round2(node.oy)
            };
        }));
    }

    function bezierPath(nodes, closed) {
        if (!nodes.length) return '';
        var d = 'M ' + round2(nodes[0].x) + ' ' + round2(nodes[0].y);
        for (var i = 1; i < nodes.length; i++) {
            var prev = nodes[i - 1];
            var node = nodes[i];
            d += ' C ' + round2(prev.ox) + ' ' + round2(prev.oy) +
                 ' ' + round2(node.ix) + ' ' + round2(node.iy) +
                 ' ' + round2(node.x) + ' ' + round2(node.y);
        }
        if (closed && nodes.length > 1) {
            var last = nodes[nodes.length - 1];
            var first = nodes[0];
            d += ' C ' + round2(last.ox) + ' ' + round2(last.oy) +
                 ' ' + round2(first.ix) + ' ' + round2(first.iy) +
                 ' ' + round2(first.x) + ' ' + round2(first.y) + ' Z';
        }
        return d;
    }

    /* 云状标注区：外框就是选择框，边缘用二次曲线做出云朵的凸起。 */
    function cloudPath(x, y, w, h) {
        w = Math.max(60, w);
        h = Math.max(40, h);
        var b = clampValue(Math.min(w, h) * 0.10, 5, 18);
        var l = x + b;
        var r = x + w - b;
        var t = y + b;
        var bt = y + h - b;
        var corner = Math.min(
            b,
            Math.max(2, (w - 2 * b) / 4),
            Math.max(2, (h - 2 * b) / 4)
        );
        var nTop = clampValue(Math.round((r - l) / (b * 3)), 2, 6);
        var nSide = clampValue(Math.round((bt - t) / (b * 3)), 2, 5);
        function bumpX(x1, x2, edgeY, peakY) {
            var out = '';
            var step = (x2 - x1) / nTop;
            for (var i = 0; i < nTop; i++) {
                var a = x1 + i * step;
                var c = a + step;
                out += ' Q ' + round2((a + c) / 2) + ' ' + round2(peakY) +
                       ' ' + round2(c) + ' ' + round2(edgeY);
            }
            return out;
        }
        function bumpY(y1, y2, edgeX, peakX) {
            var out = '';
            var step = (y2 - y1) / nSide;
            for (var i = 0; i < nSide; i++) {
                var a = y1 + i * step;
                var c = a + step;
                out += ' Q ' + round2(peakX) + ' ' + round2((a + c) / 2) +
                       ' ' + round2(edgeX) + ' ' + round2(c);
            }
            return out;
        }
        var d = 'M ' + round2(l + corner) + ' ' + round2(t);
        d += bumpX(l + corner, r - corner, t, y - b);
        d += ' Q ' + round2(x + w) + ' ' + round2(y) + ' ' +
             round2(r) + ' ' + round2(t + corner);
        d += bumpY(t + corner, bt - corner, r, x + w + b);
        d += ' Q ' + round2(x + w) + ' ' + round2(y + h) + ' ' +
             round2(r - corner) + ' ' + round2(bt);
        d += bumpX(r - corner, l + corner, bt, y + h + b);
        d += ' Q ' + round2(x) + ' ' + round2(y + h) + ' ' +
             round2(l) + ' ' + round2(bt - corner);
        d += bumpY(bt - corner, t + corner, l, x - b);
        d += ' Q ' + round2(x) + ' ' + round2(y) + ' ' +
             round2(l + corner) + ' ' + round2(t);
        return d + ' Z';
    }

    /* 简单换行：中文按字、拉丁文按词，单个超长词再按字拆。 */
    function wrapAnnotText(text, maxWidth, fontSize) {
        var paragraphs = String(text == null ? '' : text).split('\n');
        var lines = [];
        paragraphs.forEach(function (paragraph) {
            if (!paragraph) {
                lines.push('');
                return;
            }
            var tokens = paragraph.match(/[\u2e80-\u9fff\uf900-\ufaff]|[^\s\u2e80-\u9fff\uf900-\ufaff]+|\s+/g) || [paragraph];
            var line = '';
            function pushLine() {
                lines.push(line.replace(/\s+$/, ''));
                line = '';
            }
            tokens.forEach(function (token) {
                if (/^\s+$/.test(token) && !line) return;
                var candidate = line + token;
                if (!line || textMeasure(candidate, fontSize) <= maxWidth) {
                    line = candidate;
                    return;
                }
                pushLine();
                if (/^\s+$/.test(token)) return;
                if (textMeasure(token, fontSize) <= maxWidth) {
                    line = token;
                    return;
                }
                token.split('').forEach(function (ch) {
                    if (line && textMeasure(line + ch, fontSize) > maxWidth) pushLine();
                    line += ch;
                });
            });
            if (line) lines.push(line.replace(/\s+$/, ''));
            else if (!lines.length || lines[lines.length - 1] !== '') lines.push('');
        });
        if (!lines.length) lines.push('');
        return lines;
    }

    var zoomDialog = null;

    function pageSourceInfo() {
        var el = document.getElementById('nm-page-meta');
        if (!el) return null;
        try {
            var data = JSON.parse(el.textContent || '{}');
            if (!data || !data.editable) return null;
            var rel = String(data.source_rel || '').replace(/\\/g, '/');
            var ext = String(data.source_ext || '').toLowerCase();
            if (!rel || (ext !== '.md' && ext !== '.rst')) return null;
            return {rel: rel, ext: ext};
        } catch (e) {
            return null;
        }
    }

    function imageOccurrence(img) {
        var panel = document.getElementById('nm-panel-render') || document.body;
        var wanted = img.currentSrc || img.src;
        var n = 0;
        var imgs = panel.querySelectorAll('img');
        for (var i = 0; i < imgs.length; i++) {
            if ((imgs[i].currentSrc || imgs[i].src) === wanted) {
                if (imgs[i] === img) return n;
                n++;
            }
        }
        return 0;
    }

    /* 缩放对话框：图片和 mermaid 图共用（docs/image-annotations.md §“缩放细看”）。
       宽度滑块可以拖到远超屏幕，舞台可滚动、滚轮缩放、拖拽平移——“放大细看”就是把宽度拖大、
       不写入。图片的“写入源文件”走 /api/set_image_width；mermaid 是代码块、没有宽度语法，
       只做查看（drawio 自带缩放工具栏，不进这里）。 */
    function openFigureZoom(opts) {
        if (zoomDialog) {
            if (zoomDialog.parentNode) zoomDialog.parentNode.removeChild(zoomDialog);
            zoomDialog = null;
        }
        var natural = opts.natural || 0;
        var current = opts.current || natural || 600;
        var maxW = Math.max(opts.min || 2400, Math.round((natural || current) * 4));
        var closeText = _t('ann.common.close');
        var fitText = _t('ann.zoom.fit');
        var origText = _t('ann.zoom.orig');
        var writeText = _t('ann.zoom.write');
        var copyMdText = _t('ann.zoom.copy_md');
        var copyRstText = _t('ann.zoom.copy_rst');
        zoomDialog = document.createElement('div');
        zoomDialog.className = 'nm-zoom-overlay';
        zoomDialog.innerHTML = '<div class="nm-zoom-dialog nm-zoom-figure" role="dialog" aria-label="' + opts.title + '">' +
            '<div class="nm-zoom-head"><h2>' + opts.title + '</h2><button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
            '<div class="nm-zoom-controls"><label>' + _t('ann.zoom.width') + '</label><input type="range" min="40" max="' + maxW + '" step="10" value="' + current + '">' +
            '<span class="nm-zoom-value">' + current + 'px</span>' +
            '<button type="button" class="nm-zoom-fit" title="' + fitText + '" aria-label="' + fitText + '">' + iconHtml('zoom-fit') + '</button>' +
            (natural ? '<button type="button" class="nm-zoom-orig" title="' + origText + '" aria-label="' + origText + '">' + iconHtml('zoom-orig') + '</button>' : '') +
            (opts.write ? '<button type="button" class="nm-zoom-apply" title="' + writeText + '" aria-label="' + writeText + '">' + iconHtml('check') + '</button>' : '') + '</div>' +
            '<div class="nm-zoom-apply-status"></div>' +
            '<div class="nm-zoom-stage"><div class="nm-zoom-stage-inner"></div></div>' +
            (opts.code ? '<div class="nm-zoom-code"><label>Markdown</label><pre class="nm-zoom-md"></pre>' +
            '<button type="button" class="nm-zoom-copy" data-kind="md" title="' + copyMdText + '" aria-label="' + copyMdText + '">' + iconHtml('copy') + '</button></div>' +
            '<div class="nm-zoom-code"><label>reST</label><pre class="nm-zoom-rst"></pre>' +
            '<button type="button" class="nm-zoom-copy" data-kind="rst" title="' + copyRstText + '" aria-label="' + copyRstText + '">' + iconHtml('copy') + '</button></div>' : '') +
            '<p class="nm-zoom-note">' + (opts.note || _t('ann.zoom.note_default')) + '</p>' +
            '</div>';
        document.body.appendChild(zoomDialog);
        document.body.classList.add('nm-note-open');
        var range = zoomDialog.querySelector('input[type=range]');
        var value = zoomDialog.querySelector('.nm-zoom-value');
        var stage = zoomDialog.querySelector('.nm-zoom-stage');
        var inner = zoomDialog.querySelector('.nm-zoom-stage-inner');
        var content = opts.build(natural || current);
        inner.appendChild(content);
        if (opts.font) {
            /* 文字裁切：外观配置（字体/字号）只作用在渲染面板上，对话框继承的是页面默认字体，
               字形一宽就超出 mermaid 渲染时量好的标签框。把源节点的字体搬过来。 */
            inner.style.fontFamily = opts.font.fontFamily;
            inner.style.fontSize = opts.font.fontSize;
            inner.style.fontWeight = opts.font.fontWeight;
            inner.style.lineHeight = opts.font.lineHeight;
        }
        var mdPre = zoomDialog.querySelector('.nm-zoom-md');
        var rstPre = zoomDialog.querySelector('.nm-zoom-rst');
        function px() { return parseInt(range.value, 10) || current; }
        function update() {
            var w = px();
            value.textContent = w + 'px';
            inner.style.width = w + 'px';
            if (opts.resize) opts.resize(content, w);
            if (opts.code) {
                var code = opts.code(w);
                if (mdPre) mdPre.textContent = code.md;
                if (rstPre) rstPre.textContent = code.rst;
            }
        }
        range.addEventListener('input', update);
        update();
        /* 滚轮缩放（以指针为中心尽量保持所指位置）、拖拽平移 */
        stage.addEventListener('wheel', function (event) {
            if (!event.deltaY) return;
            event.preventDefault();
            var old = px();
            var step = Math.max(20, Math.round(old * 0.08));
            var next = Math.min(maxW, Math.max(40, old + (event.deltaY < 0 ? step : -step)));
            if (next === old) return;
            var rect = stage.getBoundingClientRect();
            var fx = (event.clientX - rect.left + stage.scrollLeft - stage.clientLeft) / Math.max(1, old);
            range.value = String(next);
            update();
            stage.scrollLeft = fx * next - (event.clientX - rect.left) - stage.clientLeft;
        }, {passive: false});
        var drag = null;
        stage.addEventListener('mousedown', function (event) {
            if (event.button !== 0 || !(event.target instanceof Element) || event.target.closest('button, input')) return;
            drag = {x: event.clientX, y: event.clientY, l: stage.scrollLeft, t: stage.scrollTop};
            stage.classList.add('nm-zoom-dragging');
            event.preventDefault();
        });
        function onMove(event) {
            if (!drag) return;
            stage.scrollLeft = drag.l - (event.clientX - drag.x);
            stage.scrollTop = drag.t - (event.clientY - drag.y);
        }
        function onUp() {
            if (!drag) return;
            drag = null;
            stage.classList.remove('nm-zoom-dragging');
        }
        window.addEventListener('mousemove', onMove);
        window.addEventListener('mouseup', onUp);
        zoomDialog._cleanup = function () {
            window.removeEventListener('mousemove', onMove);
            window.removeEventListener('mouseup', onUp);
        };
        var fitBtn = zoomDialog.querySelector('.nm-zoom-fit');
        if (fitBtn) fitBtn.addEventListener('click', function () {
            range.value = String(Math.min(maxW, Math.max(40, stage.clientWidth - 24)));
            update();
            stage.scrollTo(0, 0);
        });
        var origBtn = zoomDialog.querySelector('.nm-zoom-orig');
        if (origBtn) origBtn.addEventListener('click', function () {
            range.value = String(Math.min(maxW, Math.max(40, natural)));
            update();
        });
        zoomDialog.querySelector('.nm-zoom-close').addEventListener('click', closeZoom);
        zoomDialog.addEventListener('mousedown', function (event) {
            if (event.target === zoomDialog) closeZoom();
        });
        zoomDialog.querySelectorAll('.nm-zoom-copy').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var text = btn.dataset.kind === 'rst' ? rstPre.textContent : mdPre.textContent;
                if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () {
                    btn.textContent = _t('ann.common.copied');
                    setTimeout(function () { btn.textContent = _t('ann.common.copy'); }, 1200);
                }).catch(function () {});
            });
        });
        var applyStatus = zoomDialog.querySelector('.nm-zoom-apply-status');
        var applyBtn = zoomDialog.querySelector('.nm-zoom-apply');
        if (applyBtn && opts.write) {
            applyBtn.addEventListener('click', function () {
                if (window.__nmDirty) {
                    applyStatus.textContent = _t('ann.zoom.dirty_err');
                    return;
                }
                var w = px();
                applyBtn.disabled = true;
                applyStatus.textContent = _t('ann.zoom.writing');
                opts.write(w, applyStatus, function () { applyBtn.disabled = false; });
            });
        }
        setTimeout(function () { range.focus(); }, 0);
    }

    function openZoom(img, info) {
        var src = img.getAttribute('src') || img.currentSrc || img.src;
        var alt = img.getAttribute('alt') || '';
        var natural = img.naturalWidth || 0;
        var current = Math.round(img.getBoundingClientRect().width || natural || 600);
        var noteSource = pageSourceInfo();
        var canWrite = !!(noteSource && info.rel);
        openFigureZoom({
            title: _t('ann.zoom.title_img'),
            font: getComputedStyle(img),
            natural: natural,
            current: current,
            build: function () {
                var preview = document.createElement('img');
                preview.className = 'nm-zoom-image';
                preview.alt = alt;
                preview.src = src;
                return preview;
            },
            code: function (w) {
                return {
                    md: '![' + alt + '](' + src + '){width=' + w + 'px}',
                    rst: '.. image:: ' + src + '\n   :width: ' + w + 'px' + (alt ? '\n   :alt: ' + alt : '')
                };
            },
            write: canWrite ? function (w, status, done) {
                fetch('/api/set_image_width', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json; charset=utf-8'},
                    body: JSON.stringify({
                        project: project,
                        source_rel_path: noteSource.rel,
                        image_rel_path: info.rel,
                        width: w,
                        occurrence: info.occurrence || 0
                    })
                }).then(function (r) {
                    return r.json().then(function (d) {
                        if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                        return d;
                    });
                }).then(function (d) {
                    img.style.width = w + 'px';
                    status.textContent = _t('ann.zoom.wrote', { path: d.source_rel_path });
                    setTimeout(function () { window.location.reload(); }, 500);
                }).catch(function (e) {
                    done();
                    status.textContent = e && e.message ? e.message : _t('ann.zoom.write_failed');
                });
            } : null,
            note: canWrite
                ? _t('ann.zoom.note_writable')
                : _t('ann.zoom.note_readonly')
        });
    }

    /* mermaid 图：渲染后 pre.mermaid 里是内联 svg（矢量，放多大都清晰）。把它克隆进舞台，
       去掉 max-width，按宽度缩放。只查看，不写入（代码块没有宽度语法）。 */
    function openMermaidZoom(pre) {
        var svg = pre.querySelector('svg');
        if (!svg) return;
        var vb = String(svg.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
        var natural = vb.length === 4 && vb[2] > 0 ? Math.round(vb[2]) : Math.round(svg.getBoundingClientRect().width || 600);
        var current = Math.round(svg.getBoundingClientRect().width || natural);
        openFigureZoom({
            title: _t('ann.zoom.title_mermaid'),
            font: getComputedStyle(svg),
            natural: natural,
            current: current,
            build: function () {
                var clone = svg.cloneNode(true);
                clone.removeAttribute('width');
                clone.removeAttribute('height');
                clone.style.maxWidth = 'none';
                clone.style.width = '100%';
                clone.style.height = 'auto';
                clone.style.margin = '0';
                /* 边标签的 foreignObject 是 mermaid 按原尺寸量好的框（16.0156×16.25 这种），默认
                   overflow:hidden；缩放到非整数倍时 Firefox 里字形会宽出一两像素被裁掉边缘
                   （页面上 1:1 时看不出来）。放大查看不需要它裁。 */
                clone.querySelectorAll('foreignObject').forEach(function (fo) { fo.style.overflow = 'visible'; });
                var holder = document.createElement('div');
                holder.className = 'nm-zoom-svg';
                holder.appendChild(clone);
                return holder;
            },
            note: _t('ann.zoom.note_mermaid')
        });
    }

    function enhanceMermaid(root) {
        var nodes = (root || document).querySelectorAll('pre.mermaid[data-processed]:not([data-nm-zoom-actions])');
        Array.prototype.forEach.call(nodes, function (node) {
            if (!node.querySelector('svg')) return;
            node.setAttribute('data-nm-zoom-actions', '1');
            var actions = document.createElement('span');
            actions.className = 'nm-image-actions nm-mermaid-actions';
            var zoomBtn = document.createElement('button');
            zoomBtn.type = 'button';
            zoomBtn.className = 'nm-annotate-btn nm-image-zoom-btn';
            zoomBtn.textContent = _t('ann.btn.zoom');
            zoomBtn.title = _t('ann.btn.zoom_mermaid_title');
            zoomBtn.setAttribute('data-i18n', 'ann.btn.zoom');
            zoomBtn.setAttribute('data-i18n-title', 'ann.btn.zoom_mermaid_title');
            zoomBtn.addEventListener('click', function (event) {
                event.preventDefault();
                event.stopPropagation();
                openMermaidZoom(node);
            });
            actions.appendChild(zoomBtn);
            node.appendChild(actions);
        });
    }
    window.nmAnnotateMermaid = enhanceMermaid;
    /* mermaid.run 是异步的：盯着 pre.mermaid 出现 svg 再挂按钮 */
    var mermaidObserver = null;
    var mermaidPending = false;
    function watchMermaid() {
        if (mermaidObserver || !window.MutationObserver) return;
        if (!document.body) {
            if (mermaidPending) return;
            mermaidPending = true;
            document.addEventListener('DOMContentLoaded', watchMermaid);
            return;
        }
        mermaidObserver = new MutationObserver(function () {
            if (mermaidPending) return;
            mermaidPending = true;
            setTimeout(function () { mermaidPending = false; enhanceMermaid(document); }, 0);
        });
        mermaidObserver.observe(document.body, {childList: true, subtree: true});
        enhanceMermaid(document);
    }
    watchMermaid();

    function closeZoom() {
        if (!zoomDialog) return;
        if (zoomDialog._cleanup) zoomDialog._cleanup();
        if (zoomDialog.parentNode) zoomDialog.parentNode.removeChild(zoomDialog);
        zoomDialog = null;
        if (!editor) document.body.classList.remove('nm-note-open');
    }

    function addDeleteImageButton(actions, img, info) {
        if (!info || !info.rel || !pageSourceInfo()) return;
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'nm-annotate-btn nm-image-delete-btn';
        button.textContent = _t('ann.common.delete');
        button.title = _t('ann.btn.delete_title');
        button.setAttribute('data-i18n', 'ann.common.delete');
        button.setAttribute('data-i18n-title', 'ann.btn.delete_title');
        button.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openDeleteImageDialog(img, info);
        });
        actions.appendChild(button);
    }

    function openDeleteImageDialog(img, info) {
        var source = pageSourceInfo();
        if (!source || !info || !info.rel) return;
        if (window.__nmDirty) {
            window.alert(_t('ann.del.dirty_err'));
            return;
        }
        var delTitle = _t('ann.del.title');
        var closeText = _t('ann.common.close');
        var overlay = document.createElement('div');
        overlay.className = 'nm-zoom-overlay nm-image-delete-overlay';
        overlay.innerHTML = '<div class="nm-zoom-dialog nm-image-delete-dialog" role="dialog" aria-label="' + delTitle + '">' +
            '<div class="nm-zoom-head"><h2>' + delTitle + '</h2>' +
            '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">×</button></div>' +
            '<p class="nm-export-desc">' + _t('ann.del.desc_html', { source: source.rel, image: info.rel }) + '</p>' +
            '<label class="nm-annotate-check"><input type="checkbox" checked class="nm-image-delete-asset"> ' + _t('ann.del.also_file') + '</label>' +
            '<p class="nm-export-desc">' + _t('ann.del.shared_note') + '</p>' +
            '<div class="nm-image-delete-status"></div>' +
            '<div class="nm-note-actions"><button type="button" class="nm-note-cancel nm-image-delete-cancel">' + _t('ann.common.cancel') + '</button>' +
            '<button type="button" class="nm-note-danger nm-image-delete-confirm">' + _t('ann.common.delete') + '</button></div></div>';
        document.body.appendChild(overlay);
        var status = overlay.querySelector('.nm-image-delete-status');
        var checkbox = overlay.querySelector('.nm-image-delete-asset');
        function close() { if (overlay.parentNode) overlay.parentNode.removeChild(overlay); }
        overlay.querySelector('.nm-zoom-close').addEventListener('click', close);
        overlay.querySelector('.nm-image-delete-cancel').addEventListener('click', close);
        overlay.addEventListener('mousedown', function (event) {
            if (event.target === overlay) close();
        });
        overlay.addEventListener('keydown', function (event) {
            if (event.key === 'Escape') {
                event.preventDefault();
                event.stopPropagation();
                close();
            }
        });
        overlay.querySelector('.nm-image-delete-confirm').addEventListener('click', function () {
            var buttons = overlay.querySelectorAll('button');
            buttons.forEach(function (b) { b.disabled = true; });
            status.textContent = _t('ann.del.deleting');
            fetch('/api/delete_image_reference', {
                method: 'POST',
                headers: {'Content-Type': 'application/json; charset=utf-8'},
                body: JSON.stringify({
                    project: project,
                    source_rel_path: source.rel,
                    image_rel_path: info.rel,
                    occurrence: info.occurrence || 0,
                    delete_asset: checkbox.checked
                })
            }).then(function (response) {
                return response.json().then(function (data) {
                    if (!response.ok || !data.ok) throw new Error(data.error || ('HTTP ' + response.status));
                    return data;
                });
            }).then(function (data) {
                if (data.warning) window.alert(data.warning);
                window.location.reload();
            }).catch(function (error) {
                buttons.forEach(function (b) { b.disabled = false; });
                status.textContent = error && error.message ? error.message : _t('ann.del.failed');
            });
        });
        checkbox.focus();
    }

    function attach(img) {
        if (!img || img.getAttribute('data-nm-annotation-skip')) return;
        if (img.closest('.nm-annotated-media')) return;
        var info = parseProjectImage(img);
        if (!info) {
            // Exported/static pages may not have /p/N/ URLs, but can still
            // display an existing sidecar annotation layer.
            try {
                var u = new URL(img.currentSrc || img.src, window.location.href);
                if (u.origin !== window.location.origin) return;
                if (u.protocol !== 'http:' && u.protocol !== 'https:') return;
                var tempAsset = null;
                if (u.pathname === '/temp/asset') {
                    var tempFile = u.searchParams.get('file') || '';
                    var tempBase = u.searchParams.get('base') || '';
                    if (tempFile && tempBase) tempAsset = {file: tempFile, base: tempBase};
                }
                var originalUrl = u.href;
                u.search = '';
                u.hash = '';
                info = {url: u.href, rel: '', sidecar: u.href + '.ann.svg'};
                if (tempAsset) {
                    info.url = originalUrl;
                    info.sidecar = '';
                    info.tempAsset = tempAsset;
                }
            } catch (e) {
                return;
            }
        }
        info.occurrence = imageOccurrence(img);
        var wrap = document.createElement('span');
        wrap.className = 'nm-annotated-media';
        img.parentNode.insertBefore(wrap, img);
        wrap.appendChild(img);
        var overlay = makeSvg('svg', {
            class: 'nm-annotation-layer',
            'aria-hidden': 'true',
            preserveAspectRatio: 'none'
        });
        wrap.appendChild(overlay);
        var actions = document.createElement('span');
        actions.className = 'nm-image-actions';
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'nm-annotate-btn';
        btn.textContent = _t('ann.btn.annotate');
        btn.title = _t('ann.btn.annotate_title');
        btn.setAttribute('data-i18n', 'ann.btn.annotate');
        btn.setAttribute('data-i18n-title', 'ann.btn.annotate_title');
        actions.appendChild(btn);
        var zoomBtn = document.createElement('button');
        zoomBtn.type = 'button';
        zoomBtn.className = 'nm-annotate-btn nm-image-zoom-btn';
        zoomBtn.textContent = _t('ann.btn.zoom');
        zoomBtn.title = _t('ann.btn.zoom_img_title');
        zoomBtn.setAttribute('data-i18n', 'ann.btn.zoom');
        zoomBtn.setAttribute('data-i18n-title', 'ann.btn.zoom_img_title');
        actions.appendChild(zoomBtn);
        wrap.appendChild(actions);

        function ready() {
            naturalBox(img, overlay);
            fetch(info.sidecar, {cache: 'no-store'})
                .then(function (r) {
                    if (!r.ok) throw new Error('no annotation');
                    return r.text();
                })
                .then(function (text) { importSvgChildren(overlay, text); })
                .catch(function () {});
        }
        if (img.complete) ready();
        else img.addEventListener('load', ready, {once: true});

        addSvgFileButton(actions, img, info);
        addEditButton(actions, img, info);
        addDeleteImageButton(actions, img, info);
        btn.style.display = info.rel ? '' : 'none';
        zoomBtn.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openZoom(img, info);
        });
        btn.addEventListener('click', function (event) {
            event.preventDefault();
            event.stopPropagation();
            openEditor(img, info, overlay);
        });
    }

    function createToolbar(dialog, state) {
        var tools = [
            ['select', _t('ann.tool.select'), _t('ann.tool.select_tip')],
            ['ellipse', _t('ann.tool.ellipse'), _t('ann.tool.ellipse_tip')],
            ['rect', _t('ann.tool.rect'), _t('ann.tool.rect_tip')],
            ['line', _t('ann.tool.line'), _t('ann.tool.line_tip')],
            ['change-arrow', _t('ann.tool.change_arrow'), _t('ann.tool.change_arrow_tip')],
            ['callout', _t('ann.tool.callout'), _t('ann.tool.callout_tip')],
            ['text', _t('ann.tool.text'), _t('ann.tool.text_tip')],
            ['class', _t('ann.tool.class'), _t('ann.tool.class_tip')],
            ['interface', _t('ann.tool.interface'), _t('ann.tool.interface_tip')]
        ];
        var toolsBar = document.createElement('div');
        toolsBar.className = 'nm-annotate-toolbar nm-diagram-object-toolbar';
        var editBar = document.createElement('div');
        editBar.className = 'nm-annotate-toolbar nm-diagram-edit-toolbar';
        var propsBar = document.createElement('div');
        propsBar.className = 'nm-annotate-toolbar nm-diagram-property-toolbar';
        var toolHotkeys = {
            select: 'V', ellipse: 'O', rect: 'R', arrow: 'A',
            polyline: 'P', bezier: 'C', callout: 'N', text: 'T',
            'class': 'K', interface: 'I', 'change-arrow': 'A'
        };
        var toolIcons = {
            select: 'select', ellipse: 'ellipse', rect: 'rect', arrow: 'arrow',
            line: 'polyline', callout: 'callout', text: 'text',
            'class': 'shape-class', interface: 'shape-interface', 'change-arrow': 'shape-change-arrow'
        };
        state.syncToolButtons = function (tool) {
            toolsBar.querySelectorAll('.nm-annotate-tool').forEach(function (x) {
                x.classList.toggle('active', x.dataset.tool === tool);
            });
        };
        tools.forEach(function (pair) {
            var b = document.createElement('button');
            b.type = 'button';
            b.className = 'nm-annotate-tool';
            b.dataset.tool = pair[0];
            b.innerHTML = iconHtml(toolIcons[pair[0]] || 'select');
            b.setAttribute('aria-label', pair[1]);
            var hotkey = toolHotkeys[pair[0]] || '';
            b.title = hotkey ? _t('ann.tool.hotkey_fmt', { tip: pair[2], key: hotkey }) : pair[2];
            if (hotkey) b.setAttribute('aria-keyshortcuts', hotkey);
            if (pair[0] === 'select') b.classList.add('active');
            b.addEventListener('click', function () {
                state.setTool(pair[0]);
                state.syncToolButtons(pair[0]);
            });
            toolsBar.appendChild(b);
        });
        var propRows = {};
        function wrapProp(key, label, control) {
            var row = document.createElement('div');
            row.className = 'nm-prop-row';
            row.setAttribute('data-nm-prop', key);
            var text = document.createElement('span');
            text.className = 'nm-prop-label';
            text.textContent = label;
            row.appendChild(text);
            propsBar.insertBefore(row, control);
            row.appendChild(control);
            propRows[key] = row;
            return row;
        }

        var idInput = document.createElement('input');
        idInput.type = 'text';
        idInput.className = 'nm-annotate-width';
        idInput.title = _t('ann.prop.id_tip');
        idInput.placeholder = _t('ann.prop.id');
        idInput.addEventListener('change', function () {
            if (!state.selected) return;
            if (!state.renameShapeId || !state.renameShapeId(state.selected, idInput.value)) {
                idInput.value = state.selected ? (state.selected.getAttribute('data-nm-id') || '') : '';
            }
        });
        propsBar.appendChild(idInput);
        wrapProp('id', _t('ann.prop.id'), idInput);
        var showIdLabel = document.createElement('label');
        showIdLabel.className = 'nm-annotate-check';
        var showIdToggle = document.createElement('input');
        showIdToggle.type = 'checkbox';
        showIdToggle.title = _t('ann.prop.show_id_tip');
        showIdToggle.checked = state.showIdBadge !== false;
        showIdToggle.addEventListener('change', function () {
            state.showIdBadge = showIdToggle.checked;
            saveShowIdBadgePreference(state.showIdBadge);
            if (state.refreshSelectionBadge) state.refreshSelectionBadge();
        });
        showIdLabel.appendChild(showIdToggle);
        showIdLabel.appendChild(document.createTextNode(_t('ann.prop.show_id_check')));
        propsBar.appendChild(showIdLabel);
        wrapProp('showId', _t('ann.prop.show_id'), showIdLabel);

        var color = document.createElement('input');
        color.type = 'color';
        color.value = '#e53935';
        color.className = 'nm-annotate-color';
        color.title = _t('ann.prop.color');
        color.addEventListener('input', function () {
            state.color = color.value;
            state.applyStyle();
        });
        propsBar.appendChild(color);

        var width = document.createElement('select');
        width.className = 'nm-annotate-width';
        width.title = _t('ann.prop.width');
        [1, 2, 3, 5, 8, 12, 16, 24, 32].forEach(function (w) {
            var o = document.createElement('option');
            o.value = String(w);
            o.textContent = w + 'px';
            if (w === 5) o.selected = true;
            width.appendChild(o);
        });
        width.addEventListener('change', function () {
            state.width = Number(width.value) || 5;
            state.applyStyle();
        });
        propsBar.appendChild(width);

        var dash = document.createElement('select');
        dash.className = 'nm-annotate-width';
        dash.title = _t('ann.prop.dash');
        [['solid', _t('ann.prop.dash_solid')], ['dashed', _t('ann.prop.dash_dashed')]].forEach(function (pair) {
            var o = document.createElement('option');
            o.value = pair[0];
            o.textContent = pair[1];
            dash.appendChild(o);
        });
        dash.addEventListener('change', function () {
            state.dash = dash.value === 'dashed';
            state.applyStyle();
        });
        propsBar.appendChild(dash);

        function markerSelect(title) {
            var select = document.createElement('select');
            select.className = 'nm-annotate-width';
            select.title = title;
            [['', _t('ann.marker.none')], ['arrow', _t('ann.marker.arrow')], ['open', _t('ann.marker.open')],
             ['triangle', _t('ann.marker.triangle')], ['diamond', _t('ann.marker.diamond')],
             ['odiamond', _t('ann.marker.odiamond')], ['dot', _t('ann.marker.dot')], ['bar', _t('ann.marker.bar')]].forEach(function (pair) {
                var option = document.createElement('option');
                option.value = pair[0];
                option.textContent = pair[1];
                select.appendChild(option);
            });
            propsBar.appendChild(select);
            return select;
        }
        var markerStart = markerSelect(_t('ann.prop.marker_start_tip'));
        var markerEnd = markerSelect(_t('ann.prop.marker_end_tip'));
        markerStart.addEventListener('change', function () {
            state.markerStart = markerStart.value;
            state.applyStyle();
        });
        markerEnd.addEventListener('change', function () {
            state.markerEnd = markerEnd.value;
            state.applyStyle();
        });
        var curveLabel = document.createElement('label');
        curveLabel.className = 'nm-annotate-check';
        var curveToggle = document.createElement('input');
        curveToggle.type = 'checkbox';
        curveToggle.title = _t('ann.prop.curve_tip');
        curveToggle.addEventListener('change', function () {
            state.lineCurve = curveToggle.checked;
            if (state.selected && lineLike(state.selected) && state.convertLineKind) {
                state.convertLineKind(state.selected, curveToggle.checked ? 'bezier' : 'polyline');
            }
        });
        curveLabel.appendChild(curveToggle);
        propsBar.appendChild(curveLabel);
        state.curveToggle = curveToggle;
        var closedLabel = document.createElement('label');
        closedLabel.className = 'nm-annotate-check';
        var closedToggle = document.createElement('input');
        closedToggle.type = 'checkbox';
        closedToggle.title = _t('ann.prop.closed_tip');
        closedToggle.addEventListener('change', function () {
            if (state.selected && state.setLineClosed) {
                state.setLineClosed(state.selected, closedToggle.checked);
            }
        });
        closedLabel.appendChild(closedToggle);
        propsBar.appendChild(closedLabel);
        state.closedToggle = closedToggle;

        function bindingSelect(title) {
            var select = document.createElement('select');
            select.className = 'nm-annotate-width';
            select.title = title;
            select.disabled = true;
            propsBar.appendChild(select);
            return select;
        }
        var bindStart = bindingSelect(_t('ann.prop.bind_start_tip'));
        var bindEnd = bindingSelect(_t('ann.prop.bind_end_tip'));
        var calloutBind = bindingSelect(_t('ann.prop.bind_callout_tip'));
        bindStart.addEventListener('change', function () {
            if (state.selected && lineLike(state.selected)) {
                state.bindLineEndpoint(state.selected, 'start', bindStart.value);
            }
        });
        bindEnd.addEventListener('change', function () {
            if (state.selected && lineLike(state.selected)) {
                state.bindLineEndpoint(state.selected, 'end', bindEnd.value);
            }
        });
        calloutBind.addEventListener('change', function () {
            if (state.selected && shapeKind(state.selected) === 'callout') {
                state.bindCalloutTarget(state.selected, calloutBind.value);
            }
        });
        var interfaceMode = document.createElement('select');
        interfaceMode.className = 'nm-annotate-width';
        interfaceMode.title = _t('ann.prop.iface_mode');
        [['provider', _t('ann.prop.iface_provider_opt')], ['consumer', _t('ann.prop.iface_consumer_opt')],
         ['both', _t('ann.prop.iface_both_opt')]].forEach(function (pair) {
            var option = document.createElement('option');
            option.value = pair[0];
            option.textContent = pair[1];
            interfaceMode.appendChild(option);
        });
        propsBar.appendChild(interfaceMode);
        interfaceMode.addEventListener('change', function () {
            if (state.selected && shapeKind(state.selected) === 'uml-interface') {
                state.setInterfaceMode(state.selected, interfaceMode.value);
            }
        });
        var interfaceProvider = bindingSelect(_t('ann.prop.iface_provider'));
        var interfaceConsumer = bindingSelect(_t('ann.prop.iface_consumer'));
        interfaceProvider.addEventListener('change', function () {
            if (state.selected && shapeKind(state.selected) === 'uml-interface') {
                state.bindInterfaceTarget(state.selected, 'provider', interfaceProvider.value);
            }
        });
        interfaceConsumer.addEventListener('change', function () {
            if (state.selected && shapeKind(state.selected) === 'uml-interface') {
                state.bindInterfaceTarget(state.selected, 'consumer', interfaceConsumer.value);
            }
        });
        var interfaceSize = document.createElement('select');
        interfaceSize.className = 'nm-annotate-width';
        interfaceSize.title = _t('ann.prop.iface_size_tip');
        [12, 16, 20, 24, 28, 32, 40, 48, 64].forEach(function (size) {
            var option = document.createElement('option');
            option.value = String(size);
            option.textContent = size + 'px';
            if (size === 20) option.selected = true;
            interfaceSize.appendChild(option);
        });
        propsBar.appendChild(interfaceSize);
        interfaceSize.addEventListener('change', function () {
            if (state.selected && shapeKind(state.selected) === 'uml-interface') {
                state.setInterfaceSize(state.selected, interfaceSize.value);
            }
        });
        var changeBend = document.createElement('input');
        changeBend.type = 'range';
        changeBend.min = '-100';
        changeBend.max = '100';
        changeBend.step = '5';
        changeBend.value = String(state.changeBend == null ? 20 : state.changeBend);
        changeBend.className = 'nm-annotate-opacity';
        changeBend.title = _t('ann.prop.bend');
        var changeBendValue = document.createElement('span');
        changeBendValue.className = 'nm-annotate-opacity-value';
        changeBendValue.textContent = changeBend.value;
        changeBend.addEventListener('input', function () {
            state.changeBend = Number(changeBend.value) || 0;
            changeBendValue.textContent = changeBend.value;
            if (state.selected && shapeKind(state.selected) === 'change-arrow') {
                state.setChangeArrow(state.selected, 'bend', state.changeBend);
            }
        });
        var changeBendWrap = document.createElement('span');
        changeBendWrap.className = 'nm-annotate-opacity-wrap';
        changeBendWrap.appendChild(changeBend);
        changeBendWrap.appendChild(changeBendValue);
        propsBar.appendChild(changeBendWrap);
        var changeThickness = document.createElement('select');
        changeThickness.className = 'nm-annotate-width';
        changeThickness.title = _t('ann.prop.thickness');
        [12, 16, 20, 24, 28, 32, 40, 48, 64].forEach(function (size) {
            var option = document.createElement('option');
            option.value = String(size);
            option.textContent = size + 'px';
            if (size === (state.changeThickness || 28)) option.selected = true;
            changeThickness.appendChild(option);
        });
        changeThickness.addEventListener('change', function () {
            state.changeThickness = Number(changeThickness.value) || 28;
            if (state.selected && shapeKind(state.selected) === 'change-arrow') {
                state.setChangeArrow(state.selected, 'thickness', state.changeThickness);
            }
        });
        propsBar.appendChild(changeThickness);

        var fontSize = document.createElement('select');
        fontSize.className = 'nm-annotate-width';
        fontSize.title = _t('ann.prop.font_size');
        [12, 16, 20, 24, 28, 36, 48, 64, 80, 96].forEach(function (size) {
            var o = document.createElement('option');
            o.value = String(size);
            o.textContent = size + 'px';
            if (size === 28) o.selected = true;
            fontSize.appendChild(o);
        });
        fontSize.addEventListener('change', function () {
            state.fontSize = Number(fontSize.value) || 28;
            state.applyStyle();
        });
        propsBar.appendChild(fontSize);

        var rotation = document.createElement('input');
        rotation.type = 'number';
        rotation.min = '-360';
        rotation.max = '360';
        rotation.step = '1';
        rotation.value = '0';
        rotation.className = 'nm-annotate-width';
        rotation.title = _t('ann.prop.rotation_tip');
        rotation.addEventListener('change', function () {
            state.setRotation(rotation.value);
        });
        propsBar.appendChild(rotation);

        var classNameSize = document.createElement('select');
        classNameSize.className = 'nm-annotate-width';
        classNameSize.title = _t('ann.prop.class_name_size');
        [12, 16, 20, 24, 28, 32, 40, 48].forEach(function (size) {
            var option = document.createElement('option');
            option.value = String(size);
            option.textContent = size + 'px';
            if (size === (state.classNameSize || 20)) option.selected = true;
            classNameSize.appendChild(option);
        });
        classNameSize.addEventListener('change', function () {
            state.classNameSize = Number(classNameSize.value) || 20;
            state.applyStyle();
        });
        propsBar.appendChild(classNameSize);
        var classBodySize = document.createElement('select');
        classBodySize.className = 'nm-annotate-width';
        classBodySize.title = _t('ann.prop.class_body_size_tip');
        [10, 12, 14, 16, 18, 20, 24].forEach(function (size) {
            var option = document.createElement('option');
            option.value = String(size);
            option.textContent = size + 'px';
            if (size === (state.classBodySize || 12)) option.selected = true;
            classBodySize.appendChild(option);
        });
        classBodySize.addEventListener('change', function () {
            state.classBodySize = Number(classBodySize.value) || 12;
            state.applyStyle();
        });
        propsBar.appendChild(classBodySize);

        var classStereotype = document.createElement('input');
        classStereotype.type = 'text';
        classStereotype.className = 'nm-annotate-width';
        classStereotype.title = _t('ann.prop.class_stereotype_tip');
        classStereotype.addEventListener('input', function () {
            if (state.selected && state.applyClassField) state.applyClassField(state.selected, 'stereotype', classStereotype.value);
        });
        classStereotype.addEventListener('change', function () { if (state.history) state.history.commit(); });
        propsBar.appendChild(classStereotype);
        var classAttributes = document.createElement('textarea');
        classAttributes.className = 'nm-prop-text';
        classAttributes.rows = 2;
        classAttributes.title = _t('ann.prop.class_attrs_tip');
        classAttributes.placeholder = _t('ann.prop.class_attrs_ph');
        classAttributes.addEventListener('input', function () {
            if (state.selected && state.applyClassField) state.applyClassField(state.selected, 'attributes', classAttributes.value);
        });
        classAttributes.addEventListener('change', function () { if (state.history) state.history.commit(); });
        propsBar.appendChild(classAttributes);
        var classMethods = document.createElement('textarea');
        classMethods.className = 'nm-prop-text';
        classMethods.rows = 2;
        classMethods.title = _t('ann.prop.class_methods_tip');
        classMethods.placeholder = _t('ann.prop.class_methods_ph');
        classMethods.addEventListener('input', function () {
            if (state.selected && state.applyClassField) state.applyClassField(state.selected, 'methods', classMethods.value);
        });
        classMethods.addEventListener('change', function () { if (state.history) state.history.commit(); });
        propsBar.appendChild(classMethods);

        var textEdit = document.createElement('textarea');
        textEdit.className = 'nm-prop-text';
        textEdit.rows = 2;
        textEdit.title = _t('ann.prop.text');
        textEdit.placeholder = _t('ann.prop.text');
        textEdit.addEventListener('input', function () {
            if (state.selected && state.applyTextEdit) {
                state.applyTextEdit(state.selected, textEdit.value);
            }
        });
        textEdit.addEventListener('change', function () {
            if (state.history) state.history.commit();
        });
        propsBar.appendChild(textEdit);
        var textWidth = document.createElement('input');
        textWidth.type = 'number';
        textWidth.min = '20';
        textWidth.step = '10';
        textWidth.className = 'nm-annotate-width';
        textWidth.title = _t('ann.prop.text_width_tip');
        textWidth.placeholder = _t('ann.zoom.width');
        textWidth.addEventListener('input', function () {
            if (state.selected && shapeKind(state.selected) === 'text') {
                state.setTextWidth(state.selected, textWidth.value);
            }
        });
        textWidth.addEventListener('change', function () { if (state.history) state.history.commit(); });
        propsBar.appendChild(textWidth);

        var fillColor = document.createElement('input');
        fillColor.type = 'color';
        fillColor.value = '#ffeb3b';
        fillColor.className = 'nm-annotate-color';
        fillColor.title = _t('ann.prop.fill_color');
        fillColor.addEventListener('input', function () {
            state.fillColor = fillColor.value;
            state.fillEnabled = true;
            fillToggle.checked = true;
            state.applyStyle();
        });
        propsBar.appendChild(fillColor);

        var fillToggleLabel = document.createElement('label');
        fillToggleLabel.className = 'nm-annotate-check';
        var fillToggle = document.createElement('input');
        fillToggle.type = 'checkbox';
        fillToggle.addEventListener('change', function () {
            state.fillEnabled = fillToggle.checked;
            state.applyStyle();
        });
        fillToggleLabel.appendChild(fillToggle);
        propsBar.appendChild(fillToggleLabel);

        var fillOpacity = document.createElement('input');
        fillOpacity.type = 'range';
        fillOpacity.min = '0';
        fillOpacity.max = '100';
        fillOpacity.step = '5';
        fillOpacity.value = '30';
        fillOpacity.className = 'nm-annotate-opacity';
        fillOpacity.title = _t('ann.prop.fill_opacity');
        var fillOpacityValue = document.createElement('span');
        fillOpacityValue.className = 'nm-annotate-opacity-value';
        fillOpacityValue.textContent = '30%';
        fillOpacity.addEventListener('input', function () {
            state.fillOpacity = Number(fillOpacity.value) || 0;
            state.fillEnabled = state.fillOpacity > 0;
            fillToggle.checked = state.fillEnabled;
            fillOpacityValue.textContent = state.fillOpacity + '%';
            state.applyStyle();
        });
        var fillOpacityWrap = document.createElement('span');
        fillOpacityWrap.className = 'nm-annotate-opacity-wrap';
        fillOpacityWrap.appendChild(fillOpacity);
        fillOpacityWrap.appendChild(fillOpacityValue);
        propsBar.appendChild(fillOpacityWrap);

        wrapProp('color', _t('ann.prop.color'), color);
        wrapProp('width', _t('ann.prop.width'), width);
        wrapProp('dash', _t('ann.prop.dash'), dash);
        wrapProp('markerStart', _t('ann.prop.marker_start'), markerStart);
        wrapProp('markerEnd', _t('ann.prop.marker_end'), markerEnd);
        wrapProp('curve', _t('ann.prop.curve'), curveLabel);
        wrapProp('closed', _t('ann.prop.closed'), closedLabel);
        wrapProp('bindStart', _t('ann.prop.bind_start'), bindStart);
        wrapProp('bindEnd', _t('ann.prop.bind_end'), bindEnd);
        wrapProp('calloutBind', _t('ann.prop.bind_callout'), calloutBind);
        wrapProp('interfaceMode', _t('ann.prop.iface_mode'), interfaceMode);
        wrapProp('interfaceProvider', _t('ann.prop.iface_provider'), interfaceProvider);
        wrapProp('interfaceConsumer', _t('ann.prop.iface_consumer'), interfaceConsumer);
        wrapProp('interfaceSize', _t('ann.prop.iface_size'), interfaceSize);
        wrapProp('changeBend', _t('ann.prop.bend'), changeBendWrap);
        wrapProp('changeThickness', _t('ann.prop.thickness'), changeThickness);
        wrapProp('fontSize', _t('ann.prop.font_size'), fontSize);
        wrapProp('rotation', _t('ann.prop.rotation'), rotation);
        wrapProp('classNameSize', _t('ann.prop.class_name_size'), classNameSize);
        wrapProp('classBodySize', _t('ann.prop.class_body_size'), classBodySize);
        wrapProp('classStereotype', _t('ann.prop.class_stereotype'), classStereotype);
        wrapProp('classAttributes', _t('ann.prop.class_attrs'), classAttributes);
        wrapProp('classMethods', _t('ann.prop.class_methods'), classMethods);
        wrapProp('text', _t('ann.prop.text'), textEdit);
        wrapProp('textWidth', _t('ann.prop.text_width'), textWidth);
        wrapProp('fillColor', _t('ann.prop.fill_color'), fillColor);
        wrapProp('fillToggle', _t('ann.prop.fill'), fillToggleLabel);
        wrapProp('fillOpacity', _t('ann.prop.fill_opacity'), fillOpacityWrap);

        var info = document.createElement('span');
        info.className = 'nm-annotate-info';
        propsBar.appendChild(info);

        state.controls = {
            color: color, width: width, dash: dash, fontSize: fontSize, rotation: rotation,
            fillColor: fillColor, fillToggle: fillToggle, fillOpacity: fillOpacity,
            fillOpacityValue: fillOpacityValue, info: info
        };

        function ensureOption(select, value, label) {
            var text = String(value);
            if (!select.querySelector('option[value="' + text + '"]')) {
                var o = document.createElement('option');
                o.value = text;
                o.textContent = label;
                select.appendChild(o);
            }
        }

        function updateInfo() {
            if (state.selection.length > 1) {
                info.textContent = _t('ann.info.multi', { count: state.selection.length });
                return;
            }
            var node = state.selection.length === 1 ? state.selected : null;
            if (!node) {
                info.textContent = _t('ann.info.default_style');
                return;
            }
            var kind = shapeKind(node);
            var name = bindingTargetLabel(node);
            if ((kind === 'polyline' || kind === 'bezier') &&
                node.getAttribute('data-nm-closed') === '1') {
                name = _t('ann.info.closed_prefix', { name: name });
            }
            var box = null;
            if (kind === 'callout' || kind === 'class' || kind === 'interface') {
                box = {
                    width: numberOr(node.getAttribute('data-nm-w'), 0),
                    height: numberOr(node.getAttribute('data-nm-h'), 0)
                };
            } else if (kind === 'uml-interface') {
                var interfaceSize = clampValue(numberOr(node.getAttribute('data-nm-size'), 20), 8, 100);
                box = {width: interfaceSize * 2, height: interfaceSize * 2};
            } else {
                try { box = node.getBBox(); } catch (e) { box = null; }
            }
            var dims = box ? ' ' + Math.round(box.width) + '×' + Math.round(box.height) : '';
            info.textContent = _t('ann.info.single', { name: name, dims: dims });
        }

        state.updateInfo = updateInfo;
        function fillBindingSelect(select, node, position) {
            select.textContent = '';
            var empty = document.createElement('option');
            empty.value = '';
            empty.textContent = _t('ann.prop.unbound');
            select.appendChild(empty);
            if (!node || !lineLike(node)) {
                select.disabled = true;
                select.value = '';
                return;
            }
            select.disabled = false;
            var seen = {};
            state.shapes.forEach(function (target) {
                if (!target || target === node || lineLike(target) || target.contains(node)) return;
                var id = target.getAttribute('data-nm-id');
                if (!id && state.ensureShapeId) id = state.ensureShapeId(target);
                if (!id || seen[id]) return;
                seen[id] = true;
                var option = document.createElement('option');
                option.value = id;
                option.textContent = bindingTargetLabel(target);
                select.appendChild(option);
            });
            var current = node.getAttribute('data-nm-' + position + '-ref') || '';
            if (current && !seen[current]) {
                var target = null;
                try { target = document.querySelector('.nm-annotate-svg [data-nm-id="' + current + '"]'); } catch (e) {}
                if (target) {
                    var extra = document.createElement('option');
                    extra.value = current;
                    extra.textContent = bindingTargetLabel(target);
                    select.appendChild(extra);
                }
            }
            select.value = current;
        }
        function fillCalloutSelect(select, node) {
            select.textContent = '';
            if (!node || shapeKind(node) !== 'callout') {
                var empty = document.createElement('option');
                empty.value = '';
                empty.textContent = _t('ann.prop.unbound');
                select.appendChild(empty);
                select.disabled = true;
                select.value = '';
                return;
            }
            var blank = document.createElement('option');
            blank.value = '';
            blank.textContent = _t('ann.prop.unbound');
            select.appendChild(blank);
            select.disabled = false;
            var current = node.getAttribute('data-nm-target-ref') || '';
            var seen = {};
            state.shapes.forEach(function (target) {
                if (!target || target === node || lineLike(target) || target.contains(node)) return;
                var id = target.getAttribute('data-nm-id');
                if (!id && state.ensureShapeId) id = state.ensureShapeId(target);
                if (!id || seen[id]) return;
                seen[id] = true;
                var option = document.createElement('option');
                option.value = id;
                option.textContent = bindingTargetLabel(target);
                select.appendChild(option);
            });
            if (current && !seen[current]) {
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + current + '"]'); } catch (e) {}
                if (target) {
                    var extra = document.createElement('option');
                    extra.value = current;
                    extra.textContent = bindingTargetLabel(target);
                    select.appendChild(extra);
                }
            }
            select.value = current;
        }
        function showProp(key, visible) {
            if (propRows[key]) propRows[key].style.display = visible ? '' : 'none';
        }

        function applyPropVisibility(kind, multiple) {
            Object.keys(propRows).forEach(function (key) { showProp(key, false); });
            if (multiple) {
                ['color', 'width', 'dash', 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) {
                    showProp(key, true);
                });
                return;
            }
            if (!kind) {
                ['color', 'width', 'dash', 'markerStart', 'markerEnd', 'curve',
                 'fontSize', 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) {
                    showProp(key, true);
                });
                return;
            }
            showProp('id', true);
            showProp('showId', true);
            var isText = kind === 'text';
            var isCallout = kind === 'callout';
            var isClass = kind === 'class' || kind === 'interface';
            var isLine = kind === 'line' || kind === 'polyline' || kind === 'bezier';
            var isClosed = (kind === 'polyline' || kind === 'bezier') &&
                state.selected && state.selected.getAttribute('data-nm-closed') === '1';
            if (kind === 'uml-interface') {
                ['color', 'width', 'dash', 'interfaceMode', 'interfaceProvider', 'interfaceConsumer',
                 'interfaceSize'].forEach(function (key) {
                    showProp(key, true);
                });
                return;
            }
            if (kind === 'change-arrow') {
                ['color', 'width', 'dash', 'rotation', 'changeBend', 'changeThickness',
                 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) { showProp(key, true); });
                return;
            }
            if (isText) {
                ['color', 'fontSize', 'rotation', 'text', 'textWidth'].forEach(function (key) { showProp(key, true); });
                return;
            }
            if (isCallout) {
                ['color', 'width', 'dash', 'fontSize', 'rotation', 'calloutBind', 'text',
                 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) { showProp(key, true); });
                return;
            }
            if (isClass) {
                ['color', 'width', 'dash', 'rotation', 'classNameSize', 'classBodySize',
                 'classStereotype', 'classAttributes', 'classMethods', 'text',
                 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) { showProp(key, true); });
                return;
            }
            if (isLine) {
                ['color', 'width', 'dash', 'markerStart', 'markerEnd', 'curve',
                 'bindStart', 'bindEnd', 'rotation'].forEach(function (key) { showProp(key, true); });
                if (kind === 'polyline' || kind === 'bezier') showProp('closed', true);
                if (isClosed) {
                    ['fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) { showProp(key, true); });
                }
                return;
            }
            if (kind === 'rect' || kind === 'ellipse') {
                ['color', 'width', 'dash', 'rotation', 'fillColor', 'fillToggle', 'fillOpacity'].forEach(function (key) {
                    showProp(key, true);
                });
                return;
            }
            if (kind === 'group') {
                ['color', 'width', 'dash', 'rotation'].forEach(function (key) { showProp(key, true); });
                return;
            }
            ['color', 'width', 'dash', 'rotation'].forEach(function (key) { showProp(key, true); });
        }

        function fillInterfaceMode(select, node) {
            if (!node || shapeKind(node) !== 'uml-interface') {
                select.disabled = true;
                select.value = 'provider';
                return;
            }
            select.disabled = false;
            select.value = state.interfaceInfo(node).mode || 'provider';
        }

        function fillInterfaceSelect(select, node, role) {
            select.textContent = '';
            var blank = document.createElement('option');
            blank.value = '';
            blank.textContent = _t('ann.prop.unbound');
            select.appendChild(blank);
            if (!node || shapeKind(node) !== 'uml-interface') {
                select.disabled = true;
                select.value = '';
                return;
            }
            select.disabled = false;
            var current = node.getAttribute(role === 'provider' ? 'data-nm-provider-ref' : 'data-nm-consumer-ref') || '';
            var seen = {};
            state.shapes.forEach(function (target) {
                if (!target || target === node || lineLike(target) || shapeKind(target) === 'uml-interface' ||
                    target.contains(node)) return;
                var id = target.getAttribute('data-nm-id');
                if (!id && state.ensureShapeId) id = state.ensureShapeId(target);
                if (!id || seen[id]) return;
                seen[id] = true;
                var option = document.createElement('option');
                option.value = id;
                option.textContent = bindingTargetLabel(target);
                select.appendChild(option);
            });
            if (current && !seen[current]) {
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + current + '"]'); } catch (e) {}
                if (target) {
                    var extra = document.createElement('option');
                    extra.value = current;
                    extra.textContent = bindingTargetLabel(target);
                    select.appendChild(extra);
                }
            }
            select.value = current;
        }
        state.syncControls = function () {
            var node = state.selected;
            if (!node) {
                applyPropVisibility(null, false);
                idInput.disabled = true;
                idInput.value = '';
                showIdToggle.disabled = true;
                showIdToggle.checked = state.showIdBadge !== false;
                textEdit.value = '';
                textWidth.disabled = true;
                textWidth.value = '';
                closedToggle.disabled = true;
                closedToggle.checked = false;
                width.disabled = false;
                dash.disabled = false;
                markerStart.disabled = false;
                markerEnd.disabled = false;
                markerStart.value = state.markerStart || '';
                markerEnd.value = state.markerEnd || '';
                if (state.curveToggle) state.curveToggle.checked = !!state.lineCurve;
                fillBindingSelect(bindStart, null, 'start');
                fillBindingSelect(bindEnd, null, 'end');
                fillCalloutSelect(calloutBind, null);
                fillInterfaceMode(interfaceMode, null);
                fillInterfaceSelect(interfaceProvider, null, 'provider');
                fillInterfaceSelect(interfaceConsumer, null, 'consumer');
                interfaceSize.disabled = true;
                interfaceSize.value = '20';
                changeBend.disabled = true;
                changeBend.value = String(state.changeBend == null ? 20 : state.changeBend);
                changeBendValue.textContent = changeBend.value;
                changeThickness.disabled = true;
                changeThickness.value = String(state.changeThickness || 28);
                classNameSize.value = String(state.classNameSize || 20);
                classBodySize.value = String(state.classBodySize || 12);
                classNameSize.disabled = true;
                classBodySize.disabled = true;
                classStereotype.value = '';
                classAttributes.value = '';
                classMethods.value = '';
                fontSize.disabled = false;
                rotation.disabled = true;
                rotation.value = '0';
                fillColor.disabled = false;
                fillToggle.disabled = false;
                fillOpacity.disabled = false;
                updateInfo();
                if (state.updateLockButtons) state.updateLockButtons();
                return;
            }
            var kind = shapeKind(node);
            var multiple = state.selection.length > 1;
            applyPropVisibility(multiple ? null : kind, multiple);
            idInput.disabled = multiple;
            idInput.value = state.ensureShapeId ? state.ensureShapeId(node) : (node.getAttribute('data-nm-id') || '');
            showIdToggle.disabled = multiple;
            showIdToggle.checked = state.showIdBadge !== false;
            var isText = kind === 'text';
            var isCallout = kind === 'callout';
            var isClass = kind === 'class' || kind === 'interface';
            var isLine = kind === 'line' || kind === 'polyline' || kind === 'bezier';
            var textLabel = propRows.text ? propRows.text.querySelector('.nm-prop-label') : null;
            if (textLabel) textLabel.textContent = isClass ? _t('ann.prop.class_name') : _t('ann.prop.text');
            if (isText) {
                textEdit.value = textSource(node);
                textWidth.disabled = false;
                textWidth.value = node.getAttribute('data-nm-w') || '';
            } else if (isCallout) textEdit.value = node.getAttribute('data-nm-text') || '';
            else if (isClass) textEdit.value = state.classInfo(node).name || '';
            else textEdit.value = '';
            classNameSize.disabled = !isClass;
            classBodySize.disabled = !isClass;
            if (isClass) {
                var classMeta = state.classInfo(node);
                state.classNameSize = classMeta.nameSize;
                state.classBodySize = classMeta.bodySize;
                ensureOption(classNameSize, classMeta.nameSize, classMeta.nameSize + 'px');
                ensureOption(classBodySize, classMeta.bodySize, classMeta.bodySize + 'px');
                classNameSize.value = String(classMeta.nameSize);
                classBodySize.value = String(classMeta.bodySize);
                classStereotype.value = classMeta.stereotype || '';
                classAttributes.value = classMeta.attributes || '';
                classMethods.value = classMeta.methods || '';
            } else {
                classStereotype.value = '';
                classAttributes.value = '';
                classMethods.value = '';
            }
            markerStart.disabled = !isLine;
            markerEnd.disabled = !isLine;
            if (isLine) {
                state.markerStart = markerKind(node, 'start') || '';
                state.markerEnd = markerKind(node, 'end') || '';
                state.lineCurve = kind === 'bezier';
                if (state.curveToggle) state.curveToggle.checked = state.lineCurve;
            }
            fillBindingSelect(bindStart, node, 'start');
            fillBindingSelect(bindEnd, node, 'end');
            fillCalloutSelect(calloutBind, node);
            fillInterfaceMode(interfaceMode, node);
            fillInterfaceSelect(interfaceProvider, node, 'provider');
            fillInterfaceSelect(interfaceConsumer, node, 'consumer');
            if (kind === 'uml-interface') {
                var ifaceSizeValue = state.interfaceInfo(node).size;
                ensureOption(interfaceSize, ifaceSizeValue, ifaceSizeValue + 'px');
                interfaceSize.disabled = false;
                interfaceSize.value = String(ifaceSizeValue);
            } else {
                interfaceSize.disabled = true;
                interfaceSize.value = '20';
            }
            if (kind === 'change-arrow') {
                var caMeta = state.changeArrowInfo(node);
                state.changeBend = caMeta.bend;
                state.changeThickness = caMeta.thickness;
                changeBend.disabled = false;
                changeBend.value = String(caMeta.bend);
                changeBendValue.textContent = String(caMeta.bend);
                changeThickness.disabled = false;
                ensureOption(changeThickness, caMeta.thickness, caMeta.thickness + 'px');
                changeThickness.value = String(caMeta.thickness);
            } else {
                changeBend.disabled = true;
                changeBend.value = String(state.changeBend == null ? 20 : state.changeBend);
                changeBendValue.textContent = changeBend.value;
                changeThickness.disabled = true;
                changeThickness.value = String(state.changeThickness || 28);
            }
            if (kind === 'uml-interface') {
                var ifaceMode = state.interfaceInfo(node).mode;
                if (propRows.interfaceProvider) {
                    propRows.interfaceProvider.style.display = ifaceMode === 'consumer' ? 'none' : '';
                }
                if (propRows.interfaceConsumer) {
                    propRows.interfaceConsumer.style.display = ifaceMode === 'provider' ? 'none' : '';
                }
            }
            markerStart.value = state.markerStart || '';
            markerEnd.value = state.markerEnd || '';
            var styleNode = node;
            var textNode = isText ? node : null;
            if (isCallout) {
                styleNode = node.querySelector('[data-nm-part="cloud"]') || node;
                textNode = node.querySelector('[data-nm-part="text"]');
            } else if (isClass) {
                textNode = node.querySelector('[data-nm-part="name"]');
            }
            state.color = styleNode.getAttribute('stroke') || state.color;
            state.width = Number(styleNode.getAttribute('stroke-width')) || state.width;
            state.dash = styleNode.getAttribute('stroke-dasharray') ? true : false;
            if (textNode) {
                state.fontSize = Number(textNode.getAttribute('font-size')) || state.fontSize;
                if (isText) {
                    state.color = textNode.getAttribute('fill') || state.color;
                }
            }
            color.value = state.color;
            ensureOption(width, state.width, state.width + 'px');
            width.value = String(state.width);
            dash.value = state.dash ? 'dashed' : 'solid';
            ensureOption(fontSize, state.fontSize, state.fontSize + 'px');
            fontSize.value = String(state.fontSize);
            var closedShape = (kind === 'polyline' || kind === 'bezier') &&
                node.getAttribute('data-nm-closed') === '1';
            var canCloseLine = (kind === 'polyline' || kind === 'bezier') &&
                state.linePointCount && state.linePointCount(node) >= 3;
            closedToggle.disabled = !canCloseLine;
            closedToggle.checked = canCloseLine && closedShape;
            var closed = kind === 'rect' || kind === 'ellipse' || isCallout || isClass || closedShape;
            var fill = styleNode.getAttribute('fill') || 'none';
            state.fillEnabled = closed && fill !== 'none';
            state.fillColor = fill !== 'none' ? fill : state.fillColor;
            if (fill !== 'none' && styleNode.getAttribute('fill-opacity') !== null) {
                state.fillOpacity = Math.round((Number(styleNode.getAttribute('fill-opacity')) || 0) * 100);
            } else if (!state.fillOpacity) {
                state.fillOpacity = 30;
            }
            fillColor.disabled = !closed;
            fillToggle.disabled = !closed;
            fillOpacity.disabled = !closed;
            width.disabled = isText;
            dash.disabled = isText;
            fontSize.disabled = !(isText || isCallout);
            rotation.disabled = false;
            rotation.value = String(shapeRotation(node));
            fillToggle.checked = state.fillEnabled;
            fillColor.value = state.fillColor;
            fillOpacity.value = String(state.fillOpacity);
            fillOpacityValue.textContent = state.fillOpacity + '%';
            updateInfo();
            if (state.updateLockButtons) state.updateLockButtons();
        };

        function editAction(text, title, handler) {
            var button = document.createElement('button');
            button.type = 'button';
            button.className = 'nm-annotate-action';
            button.textContent = text;
            button.title = title;
            button.addEventListener('click', handler);
            editBar.appendChild(button);
            return button;
        }
        var undoButton = editAction(_t('ann.act.undo'), _t('ann.act.undo_tip'), function () { state.undo(); });
        var redoButton = editAction(_t('ann.act.redo'), _t('ann.act.redo_tip'), function () { state.redo(); });
        undoButton.disabled = true;
        redoButton.disabled = true;
        state.undoButton = undoButton;
        state.redoButton = redoButton;
        editAction(_t('ann.common.copy'), _t('ann.act.copy_tip'), function () { state.copySelection(); });
        editAction(_t('ann.act.cut'), _t('ann.act.cut_tip'), function () { state.cutSelection(); });
        editAction(_t('ann.act.paste'), _t('ann.act.paste_tip'), function () { state.pasteSelection(); });

        var del = document.createElement('button');
        del.type = 'button';
        del.className = 'nm-annotate-action';
        del.innerHTML = iconHtml('delete');
        del.title = _t('ann.act.delete_tip');
        del.setAttribute('aria-label', _t('ann.common.delete'));
        del.setAttribute('aria-keyshortcuts', 'Delete Backspace');
        del.addEventListener('click', function () { state.deleteSelected(); });

        var clear = document.createElement('button');
        clear.type = 'button';
        clear.className = 'nm-annotate-action';
        clear.innerHTML = iconHtml('clear');
        clear.title = state.standalone ? _t('ann.act.clear_canvas_tip') : _t('ann.act.clear_ann_tip');
        clear.setAttribute('aria-label', state.standalone ? _t('ann.act.clear_canvas') : _t('ann.act.clear_ann'));
        clear.setAttribute('aria-keyshortcuts', 'X');
        clear.addEventListener('click', function () {
            if (!state.shapes.length || window.confirm(state.standalone ?
                _t('ann.act.clear_canvas_confirm') :
                _t('ann.act.clear_ann_confirm'))) state.clear();
        });
        var alignSelect = document.createElement('select');
        alignSelect.className = 'nm-annotate-width';
        alignSelect.title = _t('ann.align.tip');
        [['', _t('ann.align.placeholder')], ['left', _t('ann.align.left')], ['hcenter', _t('ann.align.hcenter')], ['right', _t('ann.align.right')],
         ['top', _t('ann.align.top')], ['vcenter', _t('ann.align.vcenter')], ['bottom', _t('ann.align.bottom')]].forEach(function (pair) {
            var option = document.createElement('option');
            option.value = pair[0];
            option.textContent = pair[1];
            alignSelect.appendChild(option);
        });
        alignSelect.addEventListener('change', function () {
            if (alignSelect.value) state.alignSelection(alignSelect.value);
            alignSelect.value = '';
        });
        editBar.appendChild(alignSelect);
        editAction(_t('ann.act.zoom_out'), _t('ann.act.zoom_out_tip'), function () {
            state.zoomView(0.9);
        });
        editAction(_t('ann.act.zoom_in'), _t('ann.act.zoom_in_tip'), function () {
            state.zoomView(1.1);
        });
        editAction(_t('ann.act.fit'), _t('ann.act.fit_tip'), function () {
            state.resetView();
        });
        var snapToggleLabel = document.createElement('label');
        snapToggleLabel.className = 'nm-annotate-check';
        var snapToggle = document.createElement('input');
        snapToggle.type = 'checkbox';
        snapToggle.title = _t('ann.act.snap_tip');
        snapToggle.addEventListener('change', function () {
            state.snapGrid = snapToggle.checked;
            if (state.setStatus) {
                state.setStatus(state.snapGrid ? _t('ann.status.snap_on') : _t('ann.status.snap_off'));
            }
        });
        snapToggleLabel.appendChild(snapToggle);
        snapToggleLabel.appendChild(document.createTextNode(_t('ann.act.snap')));
        editBar.appendChild(snapToggleLabel);

        editAction(_t('ann.act.group'), _t('ann.act.group_tip'), function () {
            state.groupSelection();
        });
        editAction(_t('ann.act.ungroup'), _t('ann.act.ungroup_tip'), function () {
            state.ungroupSelection();
        });
        var lockButton = editAction(_t('ann.act.lock'), _t('ann.act.lock_tip'), function () {
            state.lockSelection();
        });
        var unlockButton = editAction(_t('ann.act.unlock_all'), _t('ann.act.unlock_all_tip'), function () {
            state.unlockAll();
        });
        state.lockButton = lockButton;
        state.unlockButton = unlockButton;
        if (state.standalone) {
            editAction(_t('ann.act.canvas_resize'), _t('ann.act.canvas_resize_tip'), function () {
                state.openCanvasDialog();
            });
        }
        state.updateLockButtons = function () {
            if (state.lockButton) state.lockButton.disabled = !state.selection.length;
            if (state.unlockButton) {
                state.unlockButton.disabled = !dialog.querySelector(
                    '.nm-annotate-svg [data-nm-locked="1"]'
                );
            }
        };

        var actionGroup = document.createElement('span');
        actionGroup.className = 'nm-annotate-action-group';
        actionGroup.appendChild(del);
        if (!state.standalone) actionGroup.appendChild(clear);
        editBar.appendChild(actionGroup);
        dialog.querySelector('.nm-diagram-object-tools').appendChild(toolsBar);
        dialog.querySelector('.nm-diagram-edit-tools').appendChild(editBar);
        dialog.querySelector('.nm-diagram-property-tools').appendChild(propsBar);
        dialog.querySelectorAll('.nm-annotate-action-group button[title]').forEach(function (button) {
            button.setAttribute('data-tip', button.title);
            if (!button.getAttribute('aria-label')) button.setAttribute('aria-label', button.title);
            button.removeAttribute('title');
        });
        return toolsBar;
    }

    function openEditor(img, info, originalOverlay) {
        if (editor) {
            // 已有编辑器（例如从源码里再打开另一张图）：先走未保存确认，确认
            // 关闭后再继续打开，不能把旧会话直接丢掉。
            closeEditor(function () { openEditor(img, info, originalOverlay); });
            return;
        }
        var standalone = info && info.mode === 'svg';
        var initialSvg = standalone ? String(info.initialSvg || '') : '';
        var editorTitle = standalone ? _t('ann.editor.title_svg') : _t('ann.editor.title_ann');
        editor = document.createElement('div');
        editor.className = 'nm-annotate-overlay';
        editor.innerHTML = '<div class="nm-annotate-dialog nm-diagram-dialog" role="dialog" aria-label="' + editorTitle + '">' +
            '<div class="nm-annotate-head nm-diagram-head"><h2>' + editorTitle + '</h2>' +
            '<span class="nm-annotate-status" id="nm-annotate-status"></span>' +
            '<div class="nm-diagram-head-actions">' +
            '<button type="button" class="nm-annotate-export-btn nm-annotate-action" title="' + _t('ann.editor.export_tip') + '" aria-label="' + _t('ann.editor.export_aria') + '" aria-keyshortcuts="G">' + iconHtml('export') + '</button>' +
            '<button type="button" class="nm-annotate-save" title="' + _t('ann.editor.save_ann_tip') + '" aria-label="' + _t('ann.editor.save_ann_aria') + '" aria-keyshortcuts="S">' + iconHtml('save') + '</button>' +
            '<button type="button" class="nm-annotate-close nm-annotate-cancel" title="' + _t('ann.editor.close_tip') + '" aria-label="' + _t('ann.common.close') + '" aria-keyshortcuts="Escape">' + iconHtml('close') + '</button></div></div>' +
            '<div class="nm-diagram-workspace">' +
                '<div class="nm-diagram-object-tools" aria-label="' + _t('ann.editor.object_tools') + '"></div>' +
                '<div class="nm-diagram-center">' +
                    '<div class="nm-diagram-edit-tools" aria-label="' + _t('ann.editor.edit_tools') + '"></div>' +
                    '<div class="nm-annotate-stage"><div class="nm-annotate-canvas">' +
                    '<img class="nm-annotate-image" alt="">' +
                    '<svg class="nm-annotate-svg" xmlns="http://www.w3.org/2000/svg"></svg></div></div>' +
                '</div>' +
                '<div class="nm-diagram-property-tools" aria-label="' + _t('ann.editor.prop_tools') + '"></div>' +
            '</div>' +
            '</div>';
        document.body.appendChild(editor);
        document.body.classList.add('nm-note-open');
        var dialog = editor.querySelector('.nm-annotate-dialog');
        var stage = editor.querySelector('.nm-annotate-stage');
        var canvasBox = editor.querySelector('.nm-annotate-canvas');
        var edImg = editor.querySelector('.nm-annotate-image');
        var svg = editor.querySelector('.nm-annotate-svg');
        if (standalone) svg.style.overflow = 'hidden';
        var status = editor.querySelector('#nm-annotate-status');
        var saveHeadButton = editor.querySelector('.nm-annotate-save');
        var exportHeadButton = editor.querySelector('.nm-annotate-export-btn');
        if (exportHeadButton && standalone) exportHeadButton.style.display = 'none';
        if (saveHeadButton) {
            saveHeadButton.title = standalone ? _t('ann.editor.save_svg_tip') : _t('ann.editor.save_ann_tip');
            saveHeadButton.setAttribute('aria-label', standalone ? _t('ann.editor.save_svg_aria') : _t('ann.editor.save_ann_aria'));
        }
        var shapeSeq = 0;
        var state = {
            tool: 'select',
            color: '#e53935',
            width: 5,
            dash: false,
            markerStart: '',
            markerEnd: '',
            lineCurve: false,
            viewScale: 1,
            snapGrid: false,
            showIdBadge: readShowIdBadgePreference(),
            classNameSize: 20,
            classBodySize: 12,
            changeBend: 20,
            changeThickness: 28,
            fontSize: 28,
            fillColor: '#ffeb3b',
            fillOpacity: 30,
            fillEnabled: false,
            drawing: null,
            pen: null,
            penPreview: null,
            textPrompt: false,
            calloutDraft: null,
            calloutPrompt: null,
            inlineText: null,
            nodeIndex: null,
            nodeHandle: null,
            mode: null,
            resizePart: null,
            start: null,
            original: null,
            selected: null,
            selection: [],
            moveOriginals: [],
            marquee: null,
            marqueeStart: null,
            marqueeAdd: false,
            defs: null,
            arrowSeq: 0,
            markerSeq: 0,
            shapes: [],
            clipboard: [],
            clear: function () {
                if (this.inlineText) this.inlineText.cancel();
                if (this.pen) cancelPen();
                if (this.calloutDraft || this.calloutPrompt) cancelCalloutDraft();
                this.textPrompt = false;
                this.shapes.forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); if (n.style) n.style.filter = ''; });
                this.shapes = [];
                this.selected = null;
                this.selection = [];
                this.renderSelection();
                if (this.syncControls) this.syncControls();
            },
            setTool: function (tool) {
                if (this.inlineText) this.inlineText.commit();
                if (this.pen) cancelPen();
                if (this.calloutDraft || this.calloutPrompt) cancelCalloutDraft();
                this.textPrompt = false;
                this.tool = tool;
                this.mode = null;
                this.drawing = null;
                this.nodeIndex = null;
                this.nodeHandle = null;
                this.original = null;
                if (tool !== 'select') {
                    this.selected = null;
                    this.selection = [];
                    this.shapes.forEach(function (n) { if (n.style) n.style.filter = ''; });
                    this.renderSelection();
                    if (this.syncControls) this.syncControls();
                }
                this.shapes.forEach(function (node) {
                    node.style.pointerEvents = tool === 'select' ? 'all' : 'none';
                    node.style.cursor = tool === 'select' ? 'move' : 'crosshair';
                });
                svg.style.cursor = tool === 'select' ? 'default' : (tool === 'text' ? 'text' : 'crosshair');
            },
            applyStyle: function () {
                if (!this.selection.length) return;
                this.selection.forEach(function (node) { applyStyleTo(node); });
                this.renderSelection();
            },
            editText: function () {
                var node = this.selection.length === 1 ? this.selected : null;
                if (!node) return;
                editNodeText(node);
            },
            deleteSelected: function () {
                if (!this.selection.length) return;
                var self = this;
                this.selection.forEach(function (node) {
                    var index = self.shapes.indexOf(node);
                    if (index >= 0) self.shapes.splice(index, 1);
                    if (node.style) node.style.filter = '';
                    if (node.parentNode) node.parentNode.removeChild(node);
                });
                this.selected = null;
                this.selection = [];
                this.renderSelection();
                if (this.syncControls) this.syncControls();
            },
            selectAll: function () {
                selectShapes(this.shapes.slice(), false);
            },
            nudge: function (dx, dy) {
                this.selection.forEach(function (node) {
                    var g = geometry(node);
                    moveTo(node, g, dx, dy);
                });
                updateBoundLines(this.selection);
                renderSelection();
            },
            duplicateSelection: function () {
                if (!this.selection.length) return;
                var self = this;
                var copies = [];
                this.selection.forEach(function (node) {
                    var copy = node.cloneNode(true);
                    copy.setAttribute('data-nm-shape', '1');
                    copy.style.filter = '';
                    copy.style.pointerEvents = 'all';
                    copy.style.cursor = 'move';
                    var g = geometry(node);
                    moveTo(copy, g, 16, 16);
                    svg.appendChild(copy);
                    self.shapes.push(copy);
                    copies.push(copy);
                });
                this.selection = copies;
                this.selected = copies[copies.length - 1] || null;
                applySelectionFilters();
                if (this.syncControls) this.syncControls();
                renderSelection();
            },
            renderSelection: function () {
                renderSelection();
            }
        };
        state.ensureShapeId = ensureShapeId;
        state.classInfo = classInfo;
        state.interfaceInfo = interfaceInfo;
        state.changeArrowInfo = changeArrowInfo;
        editor._nmState = state;
        var selectionGroup = null;
        var selectionNameBadge = null;

        function updateSelectionName() {
            if (!selectionNameBadge) {
                selectionNameBadge = document.createElement('div');
                selectionNameBadge.className = 'nm-selection-name';
                selectionNameBadge.setAttribute('data-nm-selection-name', '1');
                editor.appendChild(selectionNameBadge);
            }
            var node = state.selected;
            if (state.tool !== 'select' || state.selection.length !== 1 || !node) {
                selectionNameBadge.style.display = 'none';
                return;
            }
            var left = 0, top = 0;
            var kind = shapeKind(node);
            if (kind === 'callout' || kind === 'class' || kind === 'interface' || kind === 'uml-interface') {
                var imageRect = edImg.getBoundingClientRect();
                var vs = viewSize();
                var info = kind === 'callout' ? calloutInfo(node)
                    : kind === 'uml-interface' ? interfaceInfo(node) : classInfo(node);
                var badgePad = kind === 'uml-interface' && info.mode === 'both' ? interfaceGap(info) : 0;
                var vx = kind === 'uml-interface' ? info.x - info.size - badgePad : info.x;
                var vy = kind === 'uml-interface' ? info.y - info.size - badgePad : info.y;
                left = imageRect.left + vx * imageRect.width / Math.max(1, vs.w);
                top = imageRect.top + vy * imageRect.height / Math.max(1, vs.h);
            } else {
                var box = null;
                try { box = node.getBoundingClientRect(); } catch (e) { box = null; }
                if (!box || !box.width || !box.height) {
                    selectionNameBadge.style.display = 'none';
                    return;
                }
                left = box.left;
                top = box.top;
            }
            selectionNameBadge.textContent = bindingTargetLabel(node, state.showIdBadge !== false);
            selectionNameBadge.style.display = 'block';
            selectionNameBadge.style.left = Math.max(4, left) + 'px';
            selectionNameBadge.style.top = Math.max(4, top - 24) + 'px';
        }
        state.refreshSelectionBadge = updateSelectionName;

        function applyStyleTo(node) {
            var kind = shapeKind(node);
            if (kind === 'text') {
                node.setAttribute('fill', state.color);
                node.setAttribute('font-size', state.fontSize);
                redrawText(node);
                return;
            }
            if (kind === 'callout') {
                var cloud = node.querySelector('[data-nm-part="cloud"]');
                var arrow = node.querySelector('[data-nm-part="arrow"]');
                var label = node.querySelector('[data-nm-part="text"]');
                if (cloud) {
                    cloud.setAttribute('stroke', state.color);
                    cloud.setAttribute('stroke-width', state.width);
                    cloud.setAttribute('fill', state.fillEnabled ? state.fillColor : 'none');
                    if (state.fillEnabled) cloud.setAttribute('fill-opacity', state.fillOpacity / 100);
                    else cloud.removeAttribute('fill-opacity');
                    if (state.dash) cloud.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
                    else cloud.removeAttribute('stroke-dasharray');
                }
                if (arrow) {
                    arrow.setAttribute('stroke', state.color);
                    arrow.setAttribute('stroke-width', state.width);
                    if (state.dash) arrow.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
                    else arrow.removeAttribute('stroke-dasharray');
                    if (arrow.getAttribute('marker-end')) ensureArrowMarker(arrow, state.color);
                }
                if (label) {
                    label.setAttribute('fill', state.color);
                    label.setAttribute('font-size', state.fontSize);
                }
                redrawCallout(node);
                return;
            }
            if (kind === 'change-arrow') {
                node.setAttribute('stroke', state.color);
                node.setAttribute('stroke-width', state.width);
                node.setAttribute('fill', state.fillEnabled ? state.fillColor : 'none');
                if (state.fillEnabled) node.setAttribute('fill-opacity', state.fillOpacity / 100);
                else node.removeAttribute('fill-opacity');
                if (state.dash) node.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
                else node.removeAttribute('stroke-dasharray');
                redrawChangeArrow(node);
                return;
            }
            if (kind === 'uml-interface') {
                node.setAttribute('stroke', state.color);
                node.setAttribute('stroke-width', state.width);
                if (state.dash) node.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
                else node.removeAttribute('stroke-dasharray');
                redrawInterface(node);
                return;
            }
            if (kind === 'class' || kind === 'interface') {
                node.setAttribute('stroke', state.color);
                node.setAttribute('stroke-width', state.width);
                node.setAttribute('fill', state.fillEnabled ? state.fillColor : 'none');
                if (state.fillEnabled) node.setAttribute('fill-opacity', state.fillOpacity / 100);
                else node.removeAttribute('fill-opacity');
                if (state.dash) node.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
                else node.removeAttribute('stroke-dasharray');
                node.setAttribute('data-nm-name-size', state.classNameSize || 20);
                node.setAttribute('data-nm-body-size', state.classBodySize || 12);
                redrawClass(node, {fit: true});
                return;
            }
            if (kind === 'polyline' || kind === 'bezier') {
                node.setAttribute('stroke', state.color);
                node.setAttribute('stroke-width', state.width);
                var closedStroke = node.getAttribute('data-nm-closed') === '1';
                node.setAttribute('fill', closedStroke && state.fillEnabled ? state.fillColor : 'none');
                if (closedStroke && state.fillEnabled) {
                    node.setAttribute('fill-opacity', state.fillOpacity / 100);
                } else {
                    node.removeAttribute('fill-opacity');
                }
                if (state.dash) node.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
                else node.removeAttribute('stroke-dasharray');
                applyMarkersFromState(node);
                return;
            }
            if (kind === 'rect' || kind === 'ellipse') {
                node.setAttribute('stroke', state.color);
                node.setAttribute('stroke-width', state.width);
                node.setAttribute('fill', state.fillEnabled ? state.fillColor : 'none');
                if (state.fillEnabled) node.setAttribute('fill-opacity', state.fillOpacity / 100);
                else node.removeAttribute('fill-opacity');
                if (state.dash) node.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
                else node.removeAttribute('stroke-dasharray');
                return;
            }
            node.setAttribute('stroke', state.color);
            node.setAttribute('stroke-width', state.width);
            if (state.dash) node.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
            else node.removeAttribute('stroke-dasharray');
            if (node.nodeName.toLowerCase() === 'line' && node.getAttribute('marker-end')) {
                ensureArrowMarker(node, state.color);
            }
            if (kind === 'line' || kind === 'polyline' || kind === 'bezier') {
                applyMarkersFromState(node);
            }
        }

        function ensureArrowMarker(line, color) {
            if (!state.defs) return;
            var id = line.getAttribute('data-nm-marker-id');
            if (!id) {
                id = 'nm-arrow-' + (++state.arrowSeq) + '-' + Date.now().toString(36);
                line.setAttribute('data-nm-marker-id', id);
            }
            var marker = state.defs.querySelector('marker[id="' + id + '"]');
            if (!marker) {
                marker = makeSvg('marker', {
                    id: id, viewBox: '0 0 10 10', refX: '9', refY: '5',
                    markerWidth: '5', markerHeight: '5', orient: 'auto-start-reverse'
                });
                marker.appendChild(makeSvg('path', {d: 'M 0 0 L 10 5 L 0 10 z', fill: color}));
                state.defs.appendChild(marker);
            }
            var path = marker.querySelector('path');
            if (path) path.setAttribute('fill', color);
            line.setAttribute('marker-end', 'url(#' + id + ')');
        }

        function markerParts(kind) {
            if (kind === 'open') {
                return {viewBox: '0 0 12 12', refX: 10, refY: 6, markerWidth: 6, markerHeight: 6,
                    shape: {tag: 'path', attrs: {d: 'M 0 0 L 10 6 L 0 12', fill: 'none', 'stroke-width': '1.6'}}};
            }
            if (kind === 'triangle') {
                return {viewBox: '0 0 12 12', refX: 10, refY: 6, markerWidth: 6, markerHeight: 6,
                    shape: {tag: 'path', attrs: {d: 'M 0 0 L 10 6 L 0 12 Z', fill: '#fff', 'stroke-width': '1.5'}}};
            }
            if (kind === 'diamond' || kind === 'odiamond') {
                return {viewBox: '0 0 12 8', refX: 12, refY: 4, markerWidth: 7, markerHeight: 4.5,
                    shape: {tag: 'path', attrs: {d: 'M 0 4 L 6 0 L 12 4 L 6 8 Z',
                        fill: kind === 'diamond' ? 'currentColor' : '#fff', 'stroke-width': '1.5'}}};
            }
            if (kind === 'dot') {
                return {viewBox: '0 0 12 12', refX: 6, refY: 6, markerWidth: 4, markerHeight: 4,
                    shape: {tag: 'circle', attrs: {cx: 6, cy: 6, r: 4, fill: 'currentColor'}}};
            }
            if (kind === 'bar') {
                return {viewBox: '0 0 12 12', refX: 6, refY: 6, markerWidth: 5, markerHeight: 5,
                    shape: {tag: 'path', attrs: {d: 'M 6 0 L 6 12', fill: 'none', 'stroke-width': '1.5'}}};
            }
            return {viewBox: '0 0 12 12', refX: 10, refY: 6, markerWidth: 5, markerHeight: 5,
                shape: {tag: 'path', attrs: {d: 'M 0 0 L 10 6 L 0 12 Z', fill: 'currentColor'}}};
        }

        function ensureMarkerDef(id, kind, color) {
            if (!state.defs) return;
            var old = state.defs.querySelector('marker[id="' + id + '"]');
            if (old) old.parentNode.removeChild(old);
            var spec = markerParts(kind);
            var marker = makeSvg('marker', {
                id: id, viewBox: spec.viewBox, refX: spec.refX, refY: spec.refY,
                markerWidth: spec.markerWidth, markerHeight: spec.markerHeight,
                orient: 'auto-start-reverse', 'data-nm-marker-kind': kind,
                'data-nm-marker-color': color
            });
            var attrs = {};
            Object.keys(spec.shape.attrs).forEach(function (key) { attrs[key] = spec.shape.attrs[key]; });
            if (attrs.fill === 'currentColor') attrs.fill = color;
            if (attrs.stroke === undefined) attrs.stroke = color;
            var shape = makeSvg(spec.shape.tag, attrs);
            marker.appendChild(shape);
            state.defs.appendChild(marker);
        }

        function ensureShapeMarkers(node, color) {
            if (!state.defs || !node) return;
            ['start', 'end'].forEach(function (position) {
                var kind = markerKind(node, position);
                if (!kind) {
                    node.removeAttribute('marker-' + position);
                    return;
                }
                var key = 'data-nm-' + position + '-marker-id';
                var id = node.getAttribute(key);
                if (!id) {
                    id = 'nm-marker-' + position + '-' + (++state.markerSeq) + '-' + Date.now().toString(36);
                    node.setAttribute(key, id);
                }
                var current = state.defs.querySelector('marker[id="' + id + '"]');
                if (current && (current.getAttribute('data-nm-marker-kind') !== kind ||
                    current.getAttribute('data-nm-marker-color') !== color)) {
                    if (current.parentNode) current.parentNode.removeChild(current);
                    id = 'nm-marker-' + position + '-' + (++state.markerSeq) + '-' + Date.now().toString(36);
                    node.setAttribute(key, id);
                    current = null;
                }
                if (!current) ensureMarkerDef(id, kind, color);
                node.setAttribute('marker-' + position, 'url(#' + id + ')');
            });
        }

        function convertLineKind(node, targetKind, closedOverride) {
            if (!lineLike(node)) return node;
            var current = shapeKind(node);
            var currentClosed = node.getAttribute('data-nm-closed') === '1';
            if (targetKind === 'bezier' && current === 'bezier' &&
                (closedOverride == null || !!closedOverride === currentClosed)) return node;
            if (targetKind === 'polyline' && current === 'polyline' &&
                (closedOverride == null || !!closedOverride === currentClosed)) return node;
            var closed = closedOverride == null ? currentClosed : !!closedOverride;
            var points = [];
            var nodes = [];
            if (current === 'line') {
                points = [
                    {x: +node.getAttribute('x1') || 0, y: +node.getAttribute('y1') || 0},
                    {x: +node.getAttribute('x2') || 0, y: +node.getAttribute('y2') || 0}
                ];
                nodes = points.map(function (p) {
                    return {x: p.x, y: p.y, ix: p.x, iy: p.y, ox: p.x, oy: p.y};
                });
            } else if (current === 'polyline') {
                points = polylinePoints(node).map(function (p) { return {x: p.x, y: p.y}; });
                nodes = points.map(function (p) {
                    return {x: p.x, y: p.y, ix: p.x, iy: p.y, ox: p.x, oy: p.y};
                });
            } else if (current === 'bezier') {
                nodes = bezierNodes(node).map(function (n) {
                    return {x: n.x, y: n.y, ix: n.ix, iy: n.iy, ox: n.ox, oy: n.oy};
                });
                points = nodes.map(function (n) { return {x: n.x, y: n.y}; });
            } else {
                return node;
            }
            var tag = targetKind === 'bezier' ? 'path' : (closed ? 'polygon' : 'polyline');
            var newNode = makeSvg(tag, {});
            var skip = {d: 1, points: 1, x1: 1, y1: 1, x2: 1, y2: 1,
                'data-nm-nodes': 1, 'data-nm-kind': 1, 'data-nm-closed': 1, transform: 1};
            Array.prototype.forEach.call(node.attributes || [], function (attr) {
                if (skip[attr.name]) return;
                newNode.setAttribute(attr.name, attr.value);
            });
            newNode.setAttribute('data-nm-kind', targetKind);
            if (closed) newNode.setAttribute('data-nm-closed', '1');
            if (targetKind === 'polyline') {
                setPolylinePoints(newNode, points);
            } else {
                if (current !== 'bezier') smoothBezierNodes(nodes, closed);
                setBezierNodes(newNode, nodes, closed);
            }
            newNode.style.pointerEvents = 'all';
            newNode.style.cursor = 'move';
            if (node.parentNode) node.parentNode.replaceChild(newNode, node);
            var idx = state.shapes.indexOf(node);
            if (idx >= 0) state.shapes[idx] = newNode;
            state.selection = state.selection.map(function (item) {
                return item === node ? newNode : item;
            });
            if (state.selected === node) state.selected = newNode;
            ensureShapeMarkers(newNode, newNode.getAttribute('stroke') || state.color);
            applyShapeRotation(newNode);
            updateBoundLines([newNode]);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
            return newNode;
        }
        state.convertLineKind = convertLineKind;
        state.linePointCount = function (node) {
            var kind = shapeKind(node);
            if (kind === 'polyline') return polylinePoints(node).length;
            if (kind === 'bezier') return bezierNodes(node).length;
            return 0;
        };
        state.setLineClosed = function (node, closed) {
            var kind = shapeKind(node);
            if (kind !== 'polyline' && kind !== 'bezier') return;
            if (closed && state.linePointCount(node) < 3) {
                if (state.setStatus) state.setStatus(_t('ann.status.min_3_pts'));
                if (state.syncControls) state.syncControls();
                return;
            }
            var result = convertLineKind(node, kind, !!closed);
            if (result && result !== node) {
                applyStyleTo(result);
                renderSelection();
                if (state.syncControls) state.syncControls();
            }
        };

        function lineEndpoints(node) {
            var kind = shapeKind(node);
            if (kind === 'line') {
                return {
                    start: {x: +node.getAttribute('x1') || 0, y: +node.getAttribute('y1') || 0},
                    end: {x: +node.getAttribute('x2') || 0, y: +node.getAttribute('y2') || 0}
                };
            }
            if (kind === 'polyline') {
                var points = polylinePoints(node);
                return {start: points[0], end: points[points.length - 1]};
            }
            if (kind === 'bezier') {
                var nodes = bezierNodes(node);
                return {start: nodes[0], end: nodes[nodes.length - 1]};
            }
            return null;
        }

        function setLineEndpoint(node, which, point, align) {
            var kind = shapeKind(node);
            if (kind === 'line') {
                node.setAttribute(which === 'start' ? 'x1' : 'x2', point.x);
                node.setAttribute(which === 'start' ? 'y1' : 'y2', point.y);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'polyline') {
                var points = polylinePoints(node);
                if (!points.length) return;
                if (which === 'start') points[0] = {x: point.x, y: point.y};
                else points[points.length - 1] = {x: point.x, y: point.y};
                setPolylinePoints(node, points);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'bezier') {
                var nodes = bezierNodes(node);
                if (!nodes.length) return;
                var index = which === 'start' ? 0 : nodes.length - 1;
                var current = nodes[index];
                var dx = point.x - current.x;
                var dy = point.y - current.y;
                current.x = point.x;
                current.y = point.y;
                current.ix += dx;
                current.iy += dy;
                current.ox += dx;
                current.oy += dy;
                if (align && nodes.length > 1) {
                    if (which === 'start') {
                        var afterStart = nodes[1];
                        current.ox = point.x + (afterStart.x - point.x) / 3;
                        current.oy = point.y + (afterStart.y - point.y) / 3;
                    } else {
                        var beforeEnd = nodes[nodes.length - 2];
                        current.ix = point.x + (beforeEnd.x - point.x) / 3;
                        current.iy = point.y + (beforeEnd.y - point.y) / 3;
                    }
                }
                setBezierNodes(node, nodes);
                applyShapeRotation(node);
            }
        }

        function findBindingTarget(point, exclude) {
            var tolerance = 6 * screenScale();
            for (var i = state.shapes.length - 1; i >= 0; i--) {
                var node = state.shapes[i];
                if (node === exclude || lineLike(node) || node.contains(exclude)) continue;
                var box = visualBounds(node);
                if (!box) continue;
                if (point.x >= box.x - tolerance && point.x <= box.x + box.width + tolerance &&
                    point.y >= box.y - tolerance && point.y <= box.y + box.height + tolerance) {
                    return node;
                }
            }
            return null;
        }

        function boundTarget(node, which) {
            var id = node.getAttribute('data-nm-' + which + '-ref');
            if (!id) return null;
            var target = null;
            try { target = svg.querySelector('[data-nm-id="' + id + '"]'); } catch (e) {}
            return target || null;
        }

        function attachmentPoint(box, toward) {
            if (!box) return toward;
            var cx = box.x + box.width / 2;
            var cy = box.y + box.height / 2;
            var dx = toward.x - cx;
            var dy = toward.y - cy;
            if (Math.abs(dx) < 0.001 && Math.abs(dy) < 0.001) return {x: cx, y: cy};
            var sx = Math.abs(dx) > 0.001 ? (box.width / 2) / Math.abs(dx) : Infinity;
            var sy = Math.abs(dy) > 0.001 ? (box.height / 2) / Math.abs(dy) : Infinity;
            var scale = Math.min(sx, sy);
            if (!isFinite(scale)) scale = 1;
            return {x: cx + dx * scale, y: cy + dy * scale};
        }

        function updateLineBinding(node, onlyPosition) {
            if (!lineLike(node)) return;
            var endpoints = lineEndpoints(node);
            if (!endpoints) return;
            var positions = onlyPosition ? [onlyPosition] : ['start', 'end'];
            positions.forEach(function (position) {
                var target = boundTarget(node, position);
                if (!target) {
                    node.removeAttribute('data-nm-' + position + '-ref');
                    return;
                }
                var other = position === 'start' ? endpoints.end : endpoints.start;
                var box = visualBounds(target);
                if (!box) return;
                var point = attachmentPoint(box, other);
                setLineEndpoint(node, position, point, true);
                if (position === 'start') endpoints.start = point;
                else endpoints.end = point;
            });
        }

        function updateCalloutBinding(node) {
            if (shapeKind(node) !== 'callout') return;
            var id = node.getAttribute('data-nm-target-ref');
            if (!id) return;
            var target = null;
            try { target = svg.querySelector('[data-nm-id="' + id + '"]'); } catch (e) {}
            if (!target) {
                node.removeAttribute('data-nm-target-ref');
                return;
            }
            var info = calloutInfo(node);
            var box = visualBounds(target);
            if (!box) return;
            var point = attachmentPoint(box, {
                x: info.x + info.w / 2, y: info.y + info.h / 2
            });
            info.tx = point.x;
            info.ty = point.y;
            setCalloutInfo(node, info);
            redrawCallout(node, {fit: false});
            applyShapeRotation(node);
        }

        function updateBoundLines(changedNodes) {
            var changed = null;
            if (changedNodes) {
                changed = {};
                changedNodes.forEach(function (node) {
                    if (!node) return;
                    var id = node.getAttribute && node.getAttribute('data-nm-id');
                    if (id) changed[id] = true;
                    if (node.querySelectorAll) {
                        node.querySelectorAll('[data-nm-id]').forEach(function (child) {
                            changed[child.getAttribute('data-nm-id')] = true;
                        });
                    }
                });
            }
            state.shapes.forEach(function (node) {
                if (!lineLike(node)) return;
                var lineId = node.getAttribute('data-nm-id');
                var lineChanged = changed && lineId && changed[lineId];
                ['start', 'end'].forEach(function (position) {
                    if (!node.getAttribute('data-nm-' + position + '-ref')) return;
                    var target = boundTarget(node, position);
                    if (!target) {
                        node.removeAttribute('data-nm-' + position + '-ref');
                        return;
                    }
                    if (!changed || lineChanged ||
                        changed[target.getAttribute('data-nm-id')]) {
                        updateLineBinding(node, position);
                    }
                });
            });
            state.shapes.forEach(function (node) {
                if (shapeKind(node) !== 'callout') return;
                var ref = node.getAttribute('data-nm-target-ref');
                if (!ref) return;
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + ref + '"]'); } catch (e) {}
                if (!target) {
                    node.removeAttribute('data-nm-target-ref');
                    return;
                }
                var calloutId = node.getAttribute('data-nm-id');
                var calloutChanged = changed && calloutId && changed[calloutId];
                if (!changed || calloutChanged || changed[target.getAttribute('data-nm-id')]) {
                    updateCalloutBinding(node);
                }
            });
            state.shapes.forEach(function (node) {
                if (shapeKind(node) !== 'uml-interface') return;
                var nodeId = node.getAttribute('data-nm-id');
                var changedSelf = changed && nodeId && changed[nodeId];
                var provider = interfaceTarget(node, 'provider');
                var consumer = interfaceTarget(node, 'consumer');
                var providerChanged = provider && changed && changed[provider.getAttribute('data-nm-id')];
                var consumerChanged = consumer && changed && changed[consumer.getAttribute('data-nm-id')];
                if (!changed || changedSelf || providerChanged || consumerChanged) {
                    redrawInterface(node);
                }
            });
        }

        state.bindLineEndpoint = function (node, position, targetId) {
            if (!lineLike(node)) return;
            var value = String(targetId || '');
            if (!value) {
                node.removeAttribute('data-nm-' + position + '-ref');
            } else {
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + value + '"]'); } catch (e) {}
                if (!target || target === node || lineLike(target)) return;
                node.setAttribute('data-nm-' + position + '-ref', value);
            }
            updateLineBinding(node, position);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.bindCalloutTarget = function (node, targetId) {
            if (shapeKind(node) !== 'callout') return;
            var value = String(targetId || '');
            if (!value) {
                node.removeAttribute('data-nm-target-ref');
            } else {
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + value + '"]'); } catch (e) {}
                if (!target || target === node || lineLike(target)) return;
                node.setAttribute('data-nm-target-ref', value);
            }
            updateCalloutBinding(node);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.setTextWidth = function (node, value) {
            if (!node || shapeKind(node) !== 'text') return;
            var width = clampValue(Number(value) || 20, 20, 4000);
            node.setAttribute('data-nm-w', round2(width));
            redrawText(node);
            if (state.history) state.history.commit();
            renderSelection();
            if (state.updateInfo) state.updateInfo();
        };

        state.setChangeArrow = function (node, field, value) {
            if (!node || shapeKind(node) !== 'change-arrow') return;
            var info = changeArrowInfo(node);
            if (field === 'bend') {
                info.bend = clampValue(Number(value) || 0, -100, 100);
                info.mid = null;
            } else if (field === 'thickness') info.thickness = clampValue(Number(value) || 28, 1, 160);
            else return;
            setChangeArrowInfo(node, info);
            redrawChangeArrow(node);
            if (state.history) state.history.commit();
            renderSelection();
        };

        state.setInterfaceSize = function (node, size) {
            if (!node || shapeKind(node) !== 'uml-interface') return;
            var info = interfaceInfo(node);
            info.size = clampValue(Number(size) || 20, 8, 100);
            setInterfaceInfo(node, info);
            redrawInterface(node);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.setInterfaceMode = function (node, mode) {
            if (!node || shapeKind(node) !== 'uml-interface') return;
            if (mode !== 'provider' && mode !== 'consumer' && mode !== 'both') return;
            var info = interfaceInfo(node);
            info.mode = mode;
            setInterfaceInfo(node, info);
            redrawInterface(node);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.bindInterfaceTarget = function (node, role, targetId) {
            if (!node || shapeKind(node) !== 'uml-interface' || (role !== 'provider' && role !== 'consumer')) return;
            var attr = role === 'provider' ? 'data-nm-provider-ref' : 'data-nm-consumer-ref';
            var value = String(targetId || '');
            if (!value) {
                node.removeAttribute(attr);
            } else {
                var target = null;
                try { target = svg.querySelector('[data-nm-id="' + value + '"]'); } catch (e) {}
                if (!target || target === node || lineLike(target) || shapeKind(target) === 'uml-interface') return;
                node.setAttribute(attr, value);
            }
            redrawInterface(node);
            if (state.history) state.history.commit();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.applyClassField = function (node, field, value) {
            if (!node || (shapeKind(node) !== 'class' && shapeKind(node) !== 'interface')) return;
            if (field !== 'stereotype' && field !== 'attributes' && field !== 'methods') return;
            var info = classInfo(node);
            info[field] = value;
            setClassInfo(node, info);
            redrawClass(node, {fit: true});
            renderSelection();
            if (state.updateInfo) state.updateInfo();
        };

        state.applyTextEdit = function (node, value) {
            if (!node) return;
            var kind = shapeKind(node);
            if (kind === 'text') {
                setTextSource(node, value);
                redrawText(node);
            } else if (kind === 'callout') {
                var info = calloutInfo(node);
                info.text = value;
                setCalloutInfo(node, info);
                redrawCallout(node);
            } else if (kind === 'class' || kind === 'interface') {
                var info = classInfo(node);
                info.name = value;
                setClassInfo(node, info);
                redrawClass(node, {fit: true});
            } else {
                return;
            }
            renderSelection();
            if (state.updateInfo) state.updateInfo();
        };

        function applyMarkersFromState(node) {
            if (!node) return;
            var kind = shapeKind(node);
            if (kind !== 'line' && kind !== 'polyline' && kind !== 'bezier') return;
            node.setAttribute('data-nm-start-marker', state.markerStart || '');
            node.setAttribute('data-nm-end-marker', state.markerEnd || '');
            ensureShapeMarkers(node, state.color);
        }

        function applySelectionFilters() {
            Array.prototype.forEach.call(svg.querySelectorAll('[data-nm-shape]'), function (node) {
                if (!node.style) return;
                node.style.filter = state.selection.indexOf(node) >= 0
                    ? 'drop-shadow(0 0 5px #1e88e5)' : '';
            });
        }

        function selectShape(node, additive) {
            if (additive) {
                var idx = state.selection.indexOf(node);
                if (idx >= 0) {
                    state.selection.splice(idx, 1);
                    if (state.selected === node) {
                        state.selected = state.selection[state.selection.length - 1] || null;
                    }
                } else {
                    state.selection.push(node);
                    state.selected = node;
                }
            } else {
                state.selection = [node];
                state.selected = node;
            }
            state.mode = null;
            state.drawing = null;
            state.shapes.forEach(function (n) { n.style.pointerEvents = 'all'; });
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            renderSelection();
        }

        function selectShapes(nodes, additive) {
            if (!additive) state.selection = [];
            nodes.forEach(function (node) {
                if (state.selection.indexOf(node) < 0) state.selection.push(node);
            });
            state.selected = state.selection[state.selection.length - 1] || null;
            state.mode = null;
            state.drawing = null;
            state.shapes.forEach(function (n) { n.style.pointerEvents = 'all'; });
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            renderSelection();
        }

        function deselect() {
            state.selection = [];
            state.selected = null;
            state.mode = null;
            state.drawing = null;
            state.shapes.forEach(function (n) { if (n.style) n.style.filter = ''; });
            renderSelection();
            if (state.syncControls) state.syncControls();
        }

        function visualBounds(node) {
            if (shapeKind(node) === 'uml-interface') {
                var info = interfaceInfo(node);
                var radius = info.size + (info.mode === 'both' ? interfaceGap(info) : 0) + 8;
                return {x: info.x - radius, y: info.y - radius,
                    width: radius * 2, height: radius * 2};
            }
            try {
                var rect = node.getBoundingClientRect();
                var imageRect = edImg.getBoundingClientRect();
                var size = viewSize();
                if (!imageRect.width || !imageRect.height) return node.getBBox();
                return {
                    x: (rect.left - imageRect.left) * size.w / imageRect.width,
                    y: (rect.top - imageRect.top) * size.h / imageRect.height,
                    width: rect.width * size.w / imageRect.width,
                    height: rect.height * size.h / imageRect.height
                };
            } catch (e) {
                try { return node.getBBox(); } catch (e2) { return null; }
            }
        }

        function rotationBox(node) {
            if (!node) return null;
            var kind = shapeKind(node);
            if (kind === 'callout') {
                var c = calloutInfo(node);
                return {x: c.x, y: c.y, width: c.w, height: c.h};
            }
            if (kind === 'class' || kind === 'interface') {
                var cbox = classInfo(node);
                return {x: cbox.x, y: cbox.y, width: cbox.w, height: cbox.h};
            }
            if (kind === 'uml-interface') {
                var info = interfaceInfo(node);
                var radius = info.size + (info.mode === 'both' ? interfaceGap(info) : 0) + 8;
                return {x: info.x - radius, y: info.y - radius, width: radius * 2, height: radius * 2};
            }
            try { return visualBounds(node); } catch (e) {
                try {
                    var b = node.getBBox();
                    return {x: b.x, y: b.y, width: b.width, height: b.height};
                } catch (e2) { return null; }
            }
        }

        function selectionBox() {
            if (!state.selection.length) return null;
            var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
            state.selection.forEach(function (node) {
                var b = rotationBox(node);
                if (!b) return;
                minX = Math.min(minX, b.x);
                minY = Math.min(minY, b.y);
                maxX = Math.max(maxX, b.x + b.width);
                maxY = Math.max(maxY, b.y + b.height);
            });
            if (!isFinite(minX) || !isFinite(minY)) return null;
            return {x: minX, y: minY, width: maxX - minX, height: maxY - minY};
        }

        function addRotationHandleBox(group, box) {
            if (!group || !box || (!box.width && !box.height)) return;
            var size = handleSize();
            var cx = box.x + box.width / 2;
            var topY = box.y;
            var hy = Math.max(8 * screenScale(), topY - Math.max(18 * screenScale(), size * 1.8));
            group.appendChild(makeSvg('line', {
                x1: round2(cx), y1: round2(topY),
                x2: round2(cx), y2: round2(hy),
                stroke: '#1565c0', 'stroke-width': handleStroke(),
                'pointer-events': 'none'
            }));
            group.appendChild(makeSvg('circle', {
                cx: round2(cx), cy: round2(hy), r: round2(size * 0.9),
                fill: '#fff', stroke: '#1565c0', 'stroke-width': handleStroke(),
                'data-nm-rotate': '1',
                style: 'pointer-events:all;cursor:grab;'
            }));
        }

        function rotateSelectionBy(delta) {
            if (!state.rotateCenter || !state.selection.length) return;
            var center = state.rotateCenter;
            var rad = delta * Math.PI / 180;
            var cos = Math.cos(rad);
            var sin = Math.sin(rad);
            state.selection.forEach(function (node) {
                var box = rotationBox(node);
                if (!box) return;
                var cx = box.x + box.width / 2;
                var cy = box.y + box.height / 2;
                var ox = cx - center.x;
                var oy = cy - center.y;
                var nx = center.x + ox * cos - oy * sin;
                var ny = center.y + ox * sin + oy * cos;
                var g = geometry(node);
                moveTo(node, g, nx - cx, ny - cy);
                var next = shapeRotation(node) + delta;
                if (Math.abs(next) < 0.01) node.removeAttribute('data-nm-rotation');
                else node.setAttribute('data-nm-rotation', String(round2(next)));
                applyShapeRotation(node);
            });
            updateBoundLines(state.selection);
        }

        function scaleSelectionBy(ratio) {
            if (!state.multiCenter || !state.selection.length) return;
            if (!(ratio > 0) || Math.abs(ratio - 1) < 0.0001) return;
            var center = state.multiCenter;
            var offsetX = center.x * (1 - ratio);
            var offsetY = center.y * (1 - ratio);
            state.selection.forEach(function (node) {
                scaleNodeGeometry(node, ratio, ratio, offsetX, offsetY);
            });
            updateBoundLines(state.selection);
        }

        function addRotationHandle(group, node) {
            if (!group || !node) return;
            addRotationHandleBox(group, rotationBox(node));
        }

        function renderSelection() {
            if (selectionGroup && selectionGroup.parentNode) {
                selectionGroup.parentNode.removeChild(selectionGroup);
            }
            selectionGroup = null;
            if (selectionNameBadge) selectionNameBadge.style.display = 'none';
            if (state.tool !== 'select' || !state.selection.length) return;
            selectionGroup = makeSvg('g', {'data-nm-editor-only': '1'});
            if (state.selection.length > 1) {
                var mbox = selectionBox();
                if (!mbox) return;
                var mpad = 6;
                var msize = handleSize();
                var mstroke = handleStroke();
                var bx = mbox.x - mpad, by = mbox.y - mpad;
                var bw = Math.max(1, mbox.width + mpad * 2);
                var bh = Math.max(1, mbox.height + mpad * 2);
                selectionGroup.appendChild(makeSvg('rect', {
                    x: bx, y: by, width: bw, height: bh,
                    fill: 'rgba(30,136,229,.06)', stroke: '#1565c0',
                    'stroke-width': 2, 'stroke-dasharray': '7 4', 'pointer-events': 'none'
                }));
                function multiHandle(hx, hy, part, cursor) {
                    selectionGroup.appendChild(makeSvg('rect', {
                        x: hx - msize / 2, y: hy - msize / 2,
                        width: msize, height: msize, fill: '#fff', stroke: '#1565c0',
                        'stroke-width': mstroke, 'data-nm-multi-resize': part,
                        style: 'pointer-events:all;cursor:' + (cursor || 'nwse-resize') + ';'
                    }));
                }
                multiHandle(bx, by, 'nw');
                multiHandle(bx + bw, by, 'ne');
                multiHandle(bx, by + bh, 'sw');
                multiHandle(bx + bw, by + bh, 'se');
                addRotationHandleBox(selectionGroup, {x: bx, y: by, width: bw, height: bh});
                svg.appendChild(selectionGroup);
                if (state.updateInfo) state.updateInfo();
                return;
            }
            var node = state.selected;
            if (!node || !node.parentNode) return;
            var kind = shapeKind(node);
            var size = handleSize();
            var strokeW = handleStroke();
            function addBox(box, pad, fill) {
                pad = pad == null ? size * 0.45 : pad;
                fill = fill == null ? 'rgba(30,136,229,.06)' : fill;
                selectionGroup.appendChild(makeSvg('rect', {
                    x: box.x - pad, y: box.y - pad,
                    width: Math.max(1, box.width + pad * 2),
                    height: Math.max(1, box.height + pad * 2),
                    fill: fill, stroke: '#1565c0', 'stroke-width': strokeW,
                    'stroke-dasharray': (strokeW * 3) + ' ' + (strokeW * 2),
                    'pointer-events': 'none'
                }));
            }
            function addBoxHandle(hx, hy, part, cursor) {
                selectionGroup.appendChild(makeSvg('rect', {
                    x: hx - size / 2, y: hy - size / 2,
                    width: size, height: size, fill: '#fff', stroke: '#1565c0',
                    'stroke-width': strokeW, 'data-nm-resize': part,
                    style: 'pointer-events:all;cursor:' + (cursor || 'nwse-resize') + ';'
                }));
            }
            function addNodeHandle(hx, hy, attrs, cursor) {
                var el = makeSvg('rect', {
                    x: hx - size * 0.42, y: hy - size * 0.42,
                    width: size * 0.84, height: size * 0.84,
                    fill: '#fff', stroke: '#1565c0',
                    'stroke-width': strokeW,
                    style: 'pointer-events:all;cursor:' + (cursor || 'move') + ';'
                });
                Object.keys(attrs || {}).forEach(function (key) {
                    el.setAttribute(key, String(attrs[key]));
                });
                selectionGroup.appendChild(el);
            }
            function addCircleHandle(hx, hy, attrs, cursor, radius) {
                var el = makeSvg('circle', {
                    cx: hx, cy: hy, r: radius || size * 0.42,
                    fill: '#fff', stroke: '#1565c0',
                    'stroke-width': strokeW,
                    style: 'pointer-events:all;cursor:' + (cursor || 'crosshair') + ';'
                });
                Object.keys(attrs || {}).forEach(function (key) {
                    el.setAttribute(key, String(attrs[key]));
                });
                selectionGroup.appendChild(el);
            }
            if (kind === 'group') {
                var gbox = visualBounds(node);
                if (!gbox) return;
                addBox(gbox);
                if (state.selection.length === 1) addRotationHandle(selectionGroup, node);
                svg.appendChild(selectionGroup);
                if (state.updateInfo) state.updateInfo();
                updateSelectionName();
                return;
            }
            if (kind === 'line') {
                var lbox;
                try { lbox = node.getBBox(); } catch (e) { return; }
                addBox(lbox);
                addBoxHandle(+node.getAttribute('x1') || 0, +node.getAttribute('y1') || 0, 'start', 'nwse-resize');
                addBoxHandle(+node.getAttribute('x2') || 0, +node.getAttribute('y2') || 0, 'end', 'nwse-resize');
            } else if (kind === 'rect' || kind === 'ellipse') {
                var box;
                try { box = node.getBBox(); } catch (e) { return; }
                if (!box || (!box.width && !box.height)) return;
                addBox(box);
                addBoxHandle(box.x, box.y, 'nw');
                addBoxHandle(box.x + box.width, box.y, 'ne');
                addBoxHandle(box.x, box.y + box.height, 'sw');
                addBoxHandle(box.x + box.width, box.y + box.height, 'se');
            } else if (kind === 'text') {
                var tbox;
                try { tbox = node.getBBox(); } catch (e) { return; }
                if (!tbox || (!tbox.width && !tbox.height)) return;
                // 文本像标注一样用四角拖文本框；字号只在右侧属性栏修改。
                // 高度随行数自动变化，四角拖动只改宽度并重新换行。
                var textBox = {
                    x: numberOr(node.getAttribute('x'), tbox.x),
                    y: tbox.y,
                    width: Math.max(20, numberOr(node.getAttribute('data-nm-w'), tbox.width)),
                    height: tbox.height
                };
                addBox(textBox);
                addBoxHandle(textBox.x, textBox.y, 'nw', 'ew-resize');
                addBoxHandle(textBox.x + textBox.width, textBox.y, 'ne', 'ew-resize');
                addBoxHandle(textBox.x, textBox.y + textBox.height, 'sw', 'ew-resize');
                addBoxHandle(textBox.x + textBox.width, textBox.y + textBox.height, 'se', 'ew-resize');
            } else if (kind === 'polyline') {
                var points = polylinePoints(node);
                if (points.length < 2) return;
                var pbox;
                try { pbox = node.getBBox(); } catch (e) { pbox = null; }
                if (pbox) addBox(pbox);
                points.forEach(function (p, i) {
                    addNodeHandle(p.x, p.y, {'data-nm-node': i}, 'move');
                });
            } else if (kind === 'bezier') {
                var nodes = bezierNodes(node);
                if (nodes.length < 2) return;
                var bbox;
                try { bbox = node.getBBox(); } catch (e) { bbox = null; }
                if (bbox) addBox(bbox);
                nodes.forEach(function (n, i) {
                    ['in', 'out'].forEach(function (part) {
                        var hx = part === 'in' ? n.ix : n.ox;
                        var hy = part === 'in' ? n.iy : n.oy;
                        if (Math.abs(hx - n.x) < 0.01 && Math.abs(hy - n.y) < 0.01) return;
                        selectionGroup.appendChild(makeSvg('line', {
                            x1: n.x, y1: n.y, x2: hx, y2: hy,
                            stroke: '#90caf9', 'stroke-width': strokeW,
                            'stroke-dasharray': (strokeW * 2) + ' ' + (strokeW * 2),
                            'pointer-events': 'none'
                        }));
                        addCircleHandle(hx, hy, {'data-nm-handle': i + ':' + part}, 'crosshair');
                    });
                    addNodeHandle(n.x, n.y, {'data-nm-node': i}, 'move');
                });
            } else if (kind === 'callout') {
                var cinfo = calloutInfo(node);
                addBox({x: cinfo.x, y: cinfo.y, width: cinfo.w, height: cinfo.h}, null, 'none');
                addBoxHandle(cinfo.x, cinfo.y, 'nw');
                addBoxHandle(cinfo.x + cinfo.w, cinfo.y, 'ne');
                addBoxHandle(cinfo.x, cinfo.y + cinfo.h, 'sw');
                addBoxHandle(cinfo.x + cinfo.w, cinfo.y + cinfo.h, 'se');
                addCircleHandle(cinfo.tx, cinfo.ty, {'data-nm-resize': 'target'}, 'crosshair', size * 0.5);
            } else if (kind === 'class' || kind === 'interface') {
                var classBox = classInfo(node);
                addBox({x: classBox.x, y: classBox.y, width: classBox.w, height: classBox.h}, null, 'none');
                addBoxHandle(classBox.x, classBox.y, 'nw');
                addBoxHandle(classBox.x + classBox.w, classBox.y, 'ne');
                addBoxHandle(classBox.x, classBox.y + classBox.h, 'sw');
                addBoxHandle(classBox.x + classBox.w, classBox.y + classBox.h, 'se');
            } else if (kind === 'uml-interface') {
                var iface = interfaceInfo(node);
                var ifaceRadius = iface.size + (iface.mode === 'both' ? interfaceGap(iface) : 0) + 8;
                addBox({x: iface.x - ifaceRadius, y: iface.y - ifaceRadius,
                    width: ifaceRadius * 2, height: ifaceRadius * 2}, null, 'none');
            } else if (kind === 'change-arrow') {
                var ca = changeArrowInfo(node);
                var cabox;
                try { cabox = node.getBBox(); } catch (e) { cabox = null; }
                if (cabox) addBox(cabox);
                addBoxHandle(ca.x1, ca.y1, 'start');
                addBoxHandle(ca.x2, ca.y2, 'end');
                var mid = changeArrowMid(ca);
                addCircleHandle(mid.x, mid.y, {'data-nm-resize': 'mid'}, 'move', size * 0.55);
            } else {
                var obox;
                try { obox = node.getBBox(); } catch (e) { return; }
                if (obox) addBox(obox);
            }
            if (state.selection.length === 1) addRotationHandle(selectionGroup, node);
            svg.appendChild(selectionGroup);
            if (state.updateInfo) state.updateInfo();
            updateSelectionName();
        }

        function viewSize() {
            var vb = (svg.getAttribute('viewBox') || '').split(/\s+/).map(Number);
            return {
                w: vb.length === 4 && vb[2] ? vb[2] : (edImg.naturalWidth || 1000),
                h: vb.length === 4 && vb[3] ? vb[3] : (edImg.naturalHeight || 700)
            };
        }

        function screenScale() {
            var rect = edImg.getBoundingClientRect();
            var vb = viewSize();
            if (!rect.width || !rect.height) return 1;
            return Math.max(vb.w / Math.max(1, rect.width), vb.h / Math.max(1, rect.height));
        }

        function handleSize() {
            return clampValue(10 * screenScale(), 1, 80);
        }

        function handleStroke() {
            return Math.max(0.4, 1.4 * screenScale());
        }

        function polylinePoints(node) {
            var raw = node.getAttribute('data-nm-points');
            if (raw) {
                var parsed = parsePointList(raw);
                if (parsed.length >= 2) return parsed;
            }
            return parsePointList(node.getAttribute('points'));
        }

        function setPolylinePoints(node, points) {
            node.setAttribute('data-nm-points', pointListText(points));
            node.setAttribute('points', pointListText(points));
        }

        function cloneSvgAs(node, tag) {
            var out = makeSvg(tag, {});
            for (var i = 0; i < node.attributes.length; i++) {
                var attr = node.attributes[i];
                out.setAttribute(attr.name, attr.value);
            }
            return out;
        }

        function bezierNodes(node) {
            var raw = node.getAttribute('data-nm-nodes');
            if (raw) return parseBezierNodes(raw);
            return [];
        }

        function setBezierNodes(node, nodes, closed) {
            if (closed == null) closed = node.getAttribute('data-nm-closed') === '1';
            if (closed) node.setAttribute('data-nm-closed', '1');
            else node.removeAttribute('data-nm-closed');
            node.setAttribute('data-nm-nodes', bezierNodesText(nodes));
            node.setAttribute('d', bezierPath(nodes, closed));
        }

        function setTextSource(node, value) {
            var text = String(value == null ? '' : value);
            node.setAttribute('data-nm-text', text);
            node.setAttribute('data-nm-text-json', JSON.stringify(text));
        }

        function setTextNaturalWidth(node) {
            if (!node.hasAttribute('data-nm-w')) {
                var fontSize = Number(node.getAttribute('font-size')) || state.fontSize || 28;
                var lines = String(textSource(node) || '').split(/\r?\n/);
                var width = 20;
                lines.forEach(function (line) {
                    width = Math.max(width, textMeasure(line, fontSize) + 2);
                });
                node.setAttribute('data-nm-w', round2(width));
            }
        }

        function redrawText(node) {
            if (!node || node.nodeName.toLowerCase() !== 'text') return;
            var text = textSource(node);
            setTextSource(node, text);
            if (!node.hasAttribute('data-nm-w')) setTextNaturalWidth(node);
            var fontSize = Number(node.getAttribute('font-size')) || state.fontSize || 28;
            var width = numberOr(node.getAttribute('data-nm-w'), 0);
            var lines = width > 0
                ? wrapAnnotText(text, width, fontSize)
                : String(text || '').split(/\r?\n/);
            if (!lines.length) lines = [''];
            var x = numberOr(node.getAttribute('x'), 0);
            var y = numberOr(node.getAttribute('y'), 0);
            var lineHeight = fontSize * 1.25;
            node.textContent = '';
            // 每行都必须有 x 才能从同一个左边开始（只写相对 dy 会让下一行
            // 接着上一行的结尾继续排，形成阶梯）。外层 x/y 仍是唯一的位置
            // 来源；所有修改外层位置的地方都必须调用 redrawText 同步这里。
            lines.forEach(function (line, index) {
                var tspan = makeSvg('tspan', {
                    x: round2(x), y: round2(y + index * lineHeight)
                });
                tspan.textContent = line || ' ';
                node.appendChild(tspan);
            });
        }

        function adoptText(node) {
            if (!node.hasAttribute('data-nm-text') && !node.hasAttribute('data-nm-text-json')) {
                setTextSource(node, node.textContent || '');
            } else {
                setTextSource(node, textSource(node));
            }
            if (!node.hasAttribute('data-nm-w')) setTextNaturalWidth(node);
            redrawText(node);
        }

        function calloutInfo(node) {
            return {
                x: numberOr(node.getAttribute('data-nm-x'), 0),
                y: numberOr(node.getAttribute('data-nm-y'), 0),
                w: Math.max(6, numberOr(node.getAttribute('data-nm-w'), 200)),
                h: Math.max(6, numberOr(node.getAttribute('data-nm-h'), 100)),
                tx: numberOr(node.getAttribute('data-nm-target-x'), 0),
                ty: numberOr(node.getAttribute('data-nm-target-y'), 0),
                text: node.getAttribute('data-nm-text') || ''
            };
        }

        function setCalloutInfo(node, info) {
            node.setAttribute('data-nm-x', round2(info.x));
            node.setAttribute('data-nm-y', round2(info.y));
            node.setAttribute('data-nm-w', round2(info.w));
            node.setAttribute('data-nm-h', round2(info.h));
            node.setAttribute('data-nm-target-x', round2(info.tx));
            node.setAttribute('data-nm-target-y', round2(info.ty));
            node.setAttribute('data-nm-text', info.text == null ? '' : String(info.text));
        }

        function calloutParts(node) {
            return {
                cloud: node.querySelector('[data-nm-part="cloud"]'),
                arrow: node.querySelector('[data-nm-part="arrow"]'),
                text: node.querySelector('[data-nm-part="text"]')
            };
        }

        function calloutPad(info) {
            var b = clampValue(Math.min(info.w, info.h) * 0.10, 1, 18);
            return b * 2 + Math.max(1, Math.min(6, Math.min(info.w, info.h) * 0.1));
        }

        function redrawCallout(node, options) {
            options = options || {};
            var info = calloutInfo(node);
            var parts = calloutParts(node);
            if (!parts.cloud || !parts.text) return;
            info.w = Math.max(6, info.w);
            info.h = Math.max(6, info.h);
            var pad = calloutPad(info);
            var fontSize = parts.text ? (Number(parts.text.getAttribute('font-size')) || state.fontSize) : state.fontSize;
            var maxTextWidth = Math.max(20, info.w - pad * 2);
            var lines = wrapAnnotText(info.text || ' ', maxTextWidth, fontSize);
            var lineHeight = fontSize * 1.25;
            var textHeight = Math.max(1, lines.length) * lineHeight;
            var needed = textHeight + pad * 2 + 4;
            if (options.fit !== false && needed > info.h) info.h = needed;
            parts.cloud.setAttribute('d', cloudPath(info.x, info.y, info.w, info.h));
            parts.text.textContent = '';
            parts.text.setAttribute('font-size', fontSize);
            if (!parts.text.getAttribute('font-family')) {
                parts.text.setAttribute('font-family', 'sans-serif');
            }
            var textX = info.x + pad;
            var top = info.y + Math.max(pad, (info.h - textHeight) / 2);
            lines.forEach(function (line, index) {
                var tspan = makeSvg('tspan', {
                    x: round2(textX),
                    y: round2(top + fontSize * 0.8 + index * lineHeight)
                });
                tspan.textContent = line || ' ';
                parts.text.appendChild(tspan);
            });
            if (parts.arrow) {
                var cx = info.x + info.w / 2;
                var cy = info.y + info.h / 2;
                var dx = info.tx - cx;
                var dy = info.ty - cy;
                var len = Math.sqrt(dx * dx + dy * dy);
                if (len < 1) { dx = 0; dy = 1; len = 1; }
                var rx = info.w / 2;
                var ry = info.h / 2;
                var edgeScale = Math.min(
                    dx ? rx / Math.abs(dx) : Infinity,
                    dy ? ry / Math.abs(dy) : Infinity
                );
                if (!isFinite(edgeScale)) edgeScale = 1;
                parts.arrow.setAttribute('x1', round2(cx + dx * edgeScale));
                parts.arrow.setAttribute('y1', round2(cy + dy * edgeScale));
                parts.arrow.setAttribute('x2', round2(info.tx));
                parts.arrow.setAttribute('y2', round2(info.ty));
                ensureArrowMarker(parts.arrow, parts.arrow.getAttribute('stroke') || state.color);
            }
            setCalloutInfo(node, info);
        }

        function makeCallout(target, center, width, height, text) {
            var size = viewSize();
            var info = {
                x: clampValue((center ? center.x : target.x) - width / 2, 0, Math.max(0, size.w - width)),
                y: clampValue((center ? center.y : target.y) - height / 2, 0, Math.max(0, size.h - height)),
                w: width,
                h: height,
                tx: target.x,
                ty: target.y,
                text: text == null ? _t('ann.shape.text') : text
            };
            var group = makeSvg('g', {
                'data-nm-shape': '1',
                'data-nm-kind': 'callout'
            });
            group.style.pointerEvents = 'all';
            group.style.cursor = 'move';
            var cloud = makeSvg('path', {
                'data-nm-part': 'cloud',
                stroke: state.color,
                'stroke-width': state.width,
                fill: '#ffffff',
                'fill-opacity': '0.92'
            });
            var arrow = makeSvg('line', {
                'data-nm-part': 'arrow',
                stroke: state.color,
                'stroke-width': state.width
            });
            var label = makeSvg('text', {
                'data-nm-part': 'text',
                fill: state.color,
                'font-size': state.fontSize,
                'font-family': 'sans-serif'
            });
            if (state.dash) {
                cloud.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
                arrow.setAttribute('stroke-dasharray', (state.width * 3) + ' ' + (state.width * 2));
            }
            group.appendChild(cloud);
            group.appendChild(arrow);
            group.appendChild(label);
            setCalloutInfo(group, info);
            redrawCallout(group);
            ensureArrowMarker(arrow, state.color);
            return group;
        }

        function adoptCallout(node) {
            if (!node.getAttribute('data-nm-kind')) node.setAttribute('data-nm-kind', 'callout');
            var parts = calloutParts(node);
            if (!node.hasAttribute('data-nm-x') && parts.cloud) {
                try {
                    var box = parts.cloud.getBBox();
                    node.setAttribute('data-nm-x', box.x);
                    node.setAttribute('data-nm-y', box.y);
                    node.setAttribute('data-nm-w', Math.max(80, box.width));
                    node.setAttribute('data-nm-h', Math.max(50, box.height));
                } catch (e) {}
            }
            if (parts.arrow) {
                if (!node.hasAttribute('data-nm-target-x')) {
                    node.setAttribute('data-nm-target-x', parts.arrow.getAttribute('x2') || 0);
                }
                if (!node.hasAttribute('data-nm-target-y')) {
                    node.setAttribute('data-nm-target-y', parts.arrow.getAttribute('y2') || 0);
                }
            }
            if (!node.hasAttribute('data-nm-text') && parts.text) {
                node.setAttribute('data-nm-text', parts.text.textContent || '');
            }
            if (parts.arrow && parts.arrow.getAttribute('marker-end')) {
                ensureArrowMarker(parts.arrow, parts.arrow.getAttribute('stroke') || state.color);
            }
        }

        function decodeClassText(value) {
            if (value == null) return '';
            try {
                var parsed = JSON.parse(value);
                if (typeof parsed === 'string') return parsed;
            } catch (e) {}
            return String(value);
        }

        function encodeClassText(value) {
            return JSON.stringify(String(value == null ? '' : value));
        }

        function classInfo(node) {
            var kind = shapeKind(node);
            return {
                x: numberOr(node.getAttribute('data-nm-x'), 0),
                y: numberOr(node.getAttribute('data-nm-y'), 0),
                w: Math.max(10, numberOr(node.getAttribute('data-nm-w'), 200)),
                h: Math.max(10, numberOr(node.getAttribute('data-nm-h'), 140)),
                name: node.getAttribute('data-nm-name') ||
                    (kind === 'interface' ? 'Interface' : 'Class'),
                stereotype: node.getAttribute('data-nm-stereotype') || '',
                attributes: decodeClassText(node.getAttribute('data-nm-attributes-json') ||
                    node.getAttribute('data-nm-attributes') || ''),
                methods: decodeClassText(node.getAttribute('data-nm-methods-json') ||
                    node.getAttribute('data-nm-methods') || ''),
                nameSize: numberOr(node.getAttribute('data-nm-name-size'), 20),
                bodySize: numberOr(node.getAttribute('data-nm-body-size'), 12)
            };
        }

        function setClassInfo(node, info) {
            node.setAttribute('data-nm-x', round2(info.x));
            node.setAttribute('data-nm-y', round2(info.y));
            node.setAttribute('data-nm-w', round2(info.w));
            node.setAttribute('data-nm-h', round2(info.h));
            node.setAttribute('data-nm-name', info.name == null ? '' : String(info.name));
            node.setAttribute('data-nm-stereotype', info.stereotype == null ? '' : String(info.stereotype));
            node.setAttribute('data-nm-attributes', info.attributes == null ? '' : String(info.attributes));
            node.setAttribute('data-nm-methods', info.methods == null ? '' : String(info.methods));
            node.setAttribute('data-nm-attributes-json', encodeClassText(info.attributes));
            node.setAttribute('data-nm-methods-json', encodeClassText(info.methods));
            if (info.nameSize != null) node.setAttribute('data-nm-name-size', round2(info.nameSize));
            if (info.bodySize != null) node.setAttribute('data-nm-body-size', round2(info.bodySize));
        }

        function classStyle(node) {
            return {
                stroke: node.getAttribute('stroke') || state.color,
                strokeWidth: numberOr(node.getAttribute('stroke-width'), state.width),
                fill: node.getAttribute('fill') || '#ffffff',
                fillOpacity: numberOr(node.getAttribute('fill-opacity'), 1),
                dash: node.getAttribute('stroke-dasharray') || ''
            };
        }

        function displayStereotype(value) {
            var text = String(value || '').trim();
            if (!text) return '';
            if (text.charAt(0) === '<' && text.charAt(1) === '<') return text;
            return '<<' + text + '>>';
        }

        function redrawClass(node, options) {
            options = options || {};
            var info = classInfo(node);
            var style = classStyle(node);
            var textColor = style.stroke;
            var family = 'sans-serif';
            if (node.children && node.children.length) node.textContent = '';
            var nameFont = Math.max(1.5, Math.min(96, info.nameSize || 20));
            var bodyFont = Math.max(1.5, Math.min(96, info.bodySize || 12));
            var stereoFont = Math.max(1.2, Math.min(96, bodyFont - 2));
            var stereo = displayStereotype(info.stereotype);
            var headerH = nameFont * 1.7 + (stereo ? stereoFont * 1.4 : 0);
            var lineHeight = bodyFont * 1.3;
            var attrLines = info.attributes
                ? wrapAnnotText(info.attributes, Math.max(20, info.w - 16), bodyFont) : [];
            var methodLines = info.methods
                ? wrapAnnotText(info.methods, Math.max(20, info.w - 16), bodyFont) : [];
            var attrH = attrLines.length ? attrLines.length * lineHeight + bodyFont * 1.5 : bodyFont * 1.5;
            var methodH = methodLines.length ? methodLines.length * lineHeight + bodyFont * 1.5 : bodyFont * 1.5;
            if (options.fit === true) {
                info.h = Math.max(10, headerH + attrH + methodH);
                setClassInfo(node, info);
            }
            var box = makeSvg('rect', {
                'data-nm-part': 'box',
                x: round2(info.x), y: round2(info.y),
                width: round2(info.w), height: round2(info.h),
                fill: style.fill, 'fill-opacity': style.fillOpacity,
                stroke: style.stroke, 'stroke-width': style.strokeWidth
            });
            if (style.dash) box.setAttribute('stroke-dasharray', style.dash);
            node.appendChild(box);
            var headerBottom = info.y + headerH;
            var splitY = Math.min(info.y + info.h, headerBottom + attrH);
            node.appendChild(makeSvg('line', {
                'data-nm-part': 'header-line',
                x1: round2(info.x), y1: round2(headerBottom),
                x2: round2(info.x + info.w), y2: round2(headerBottom),
                stroke: style.stroke, 'stroke-width': style.strokeWidth
            }));
            node.appendChild(makeSvg('line', {
                'data-nm-part': 'method-line',
                x1: round2(info.x), y1: round2(splitY),
                x2: round2(info.x + info.w), y2: round2(splitY),
                stroke: style.stroke, 'stroke-width': style.strokeWidth
            }));
            if (stereo) {
                var stereoNode = makeSvg('text', {
                    'data-nm-part': 'stereotype',
                    x: round2(info.x + info.w / 2), y: round2(info.y + stereoFont * 1.1),
                    'text-anchor': 'middle', fill: textColor,
                    'font-size': stereoFont, 'font-family': family, stroke: 'none'
                });
                stereoNode.textContent = stereo;
                node.appendChild(stereoNode);
            }
            var nameNode = makeSvg('text', {
                'data-nm-part': 'name',
                x: round2(info.x + info.w / 2),
                y: round2(headerBottom - nameFont * 0.4),
                'text-anchor': 'middle', fill: textColor,
                'font-size': nameFont, 'font-family': family, stroke: 'none'
            });
            nameNode.textContent = info.name || '';
            node.appendChild(nameNode);
            function appendLines(lines, top, part) {
                lines.forEach(function (line, index) {
                    var el = makeSvg('text', {
                        'data-nm-part': part,
                        x: round2(info.x + bodyFont * 0.6),
                        y: round2(top + bodyFont + index * lineHeight),
                        fill: textColor, 'font-size': bodyFont, 'font-family': family, stroke: 'none'
                    });
                    el.textContent = line || ' ';
                    node.appendChild(el);
                });
            }
            appendLines(attrLines, headerBottom + bodyFont * 0.5, 'attribute');
            appendLines(methodLines, splitY + bodyFont * 0.5, 'method');
        }

        function makeClassNode(kind, x, y, width, height) {
            var group = makeSvg('g', {
                'data-nm-shape': '1',
                'data-nm-kind': kind,
                stroke: state.color,
                'stroke-width': state.width,
                fill: '#ffffff',
                'fill-opacity': '1'
            });
            if (state.dash) group.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
            group.style.pointerEvents = 'all';
            group.style.cursor = 'move';
            setClassInfo(group, {
                x: x, y: y, w: width, h: height,
                name: kind === 'interface' ? 'Interface' : 'Class',
                stereotype: kind === 'interface' ? 'interface' : '',
                attributes: '', methods: '',
                nameSize: state.classNameSize || 20,
                bodySize: state.classBodySize || 12
            });
            redrawClass(group, {fit: true});
            return group;
        }

        function adoptClass(node) {
            var kind = shapeKind(node);
            if (!node.hasAttribute('data-nm-x')) {
                var box = null;
                try { box = node.getBBox(); } catch (e) {}
                setClassInfo(node, {
                    x: box ? box.x : 0,
                    y: box ? box.y : 0,
                    w: box && box.width > 0 ? box.width : 200,
                    h: box && box.height > 0 ? box.height : 140,
                    name: kind === 'interface' ? 'Interface' : 'Class',
                    stereotype: kind === 'interface' ? 'interface' : '',
                    attributes: '', methods: ''
                });
            }
            if (!node.hasAttribute('stroke')) node.setAttribute('stroke', state.color);
            if (!node.hasAttribute('stroke-width')) node.setAttribute('stroke-width', state.width);
            if (!node.hasAttribute('fill')) node.setAttribute('fill', '#ffffff');
            redrawClass(node);
        }

        function openClassDialog(node) {
            if (!node) return;
            var info = classInfo(node);
            var closeText = _t('ann.common.close');
            var overlay = document.createElement('div');
            overlay.className = 'nm-zoom-overlay nm-class-dialog-overlay';
            overlay.innerHTML = '<div class="nm-zoom-dialog nm-class-dialog" role="dialog" aria-label="' + _t('ann.class.dialog_aria') + '">' +
                '<div class="nm-zoom-head"><h2>' + (shapeKind(node) === 'interface' ? _t('ann.class.edit_iface') : _t('ann.class.edit_class')) + '</h2>' +
                '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">×</button></div>' +
                '<div class="nm-class-fields">' +
                '<label class="nm-class-field">' + _t('ann.prop.class_name') + '<input class="nm-class-name" type="text" value="' +
                String(info.name).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;') + '"></label>' +
                '<label class="nm-class-field">' + _t('ann.class.stereotype_html') + '<input class="nm-class-stereotype" type="text" value="' +
                String(info.stereotype).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;') + '"></label>' +
                '<label class="nm-class-field">' + _t('ann.prop.class_attrs') + '<textarea class="nm-class-attributes" rows="3"></textarea></label>' +
                '<label class="nm-class-field">' + _t('ann.prop.class_methods') + '<textarea class="nm-class-methods" rows="3"></textarea></label>' +
                '</div>' +
                '<div class="nm-note-actions"><button type="button" class="nm-note-cancel nm-class-cancel">' + _t('ann.common.cancel') + '</button>' +
                '<button type="button" class="nm-note-primary nm-class-save">' + _t('ann.common.apply') + '</button></div></div>';
            editor.appendChild(overlay);
            var name = overlay.querySelector('.nm-class-name');
            var stereotype = overlay.querySelector('.nm-class-stereotype');
            var attributes = overlay.querySelector('.nm-class-attributes');
            var methods = overlay.querySelector('.nm-class-methods');
            attributes.value = info.attributes;
            methods.value = info.methods;
            function close() { if (overlay.parentNode) overlay.parentNode.removeChild(overlay); }
            overlay.querySelector('.nm-zoom-close').addEventListener('click', close);
            overlay.querySelector('.nm-class-cancel').addEventListener('click', close);
            overlay.addEventListener('mousedown', function (event) {
                if (event.target === overlay) close();
            });
            overlay.addEventListener('keydown', function (event) {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    event.stopPropagation();
                    close();
                }
            });
            overlay.querySelector('.nm-class-save').addEventListener('click', function () {
                var next = classInfo(node);
                next.name = name.value.trim() || (shapeKind(node) === 'interface' ? 'Interface' : 'Class');
                next.stereotype = stereotype.value.trim();
                next.attributes = attributes.value;
                next.methods = methods.value;
                setClassInfo(node, next);
                redrawClass(node, {fit: true});
                renderSelection();
                if (state.syncControls) state.syncControls();
                if (state.history) state.history.commit();
                close();
            });
            name.focus();
            name.select();
        }

        function ensureShapeId(node) {
            if (!node.getAttribute('data-nm-id')) {
                var id;
                do {
                    id = 'nm-shape-' + (++shapeSeq);
                } while (svg.querySelector('[data-nm-id="' + id + '"]'));
                node.setAttribute('data-nm-id', id);
            }
            return node.getAttribute('data-nm-id');
        }

        function renameShapeId(node, rawId) {
            if (!node) return false;
            var oldId = node.getAttribute('data-nm-id') || '';
            var newId = String(rawId == null ? '' : rawId).trim();
            if (!newId) {
                setStatus(_t('ann.status.id_empty'));
                return false;
            }
            if (newId === oldId) return true;
            if (!/^[A-Za-z0-9_.:\-\u4e00-\u9fff]+$/.test(newId)) {
                setStatus(_t('ann.status.id_invalid'));
                return false;
            }
            var duplicate = false;
            Array.prototype.forEach.call(svg.querySelectorAll('[data-nm-id]'), function (el) {
                if (el !== node && el.getAttribute('data-nm-id') === newId) duplicate = true;
            });
            if (duplicate) {
                setStatus(_t('ann.status.id_exists', { id: newId }));
                return false;
            }
            node.setAttribute('data-nm-id', newId);
            // 对象间引用都记在 data-nm-*-ref 里；改名后一起改，避免关联断掉。
            var refAttrs = [
                'data-nm-start-ref', 'data-nm-end-ref', 'data-nm-target-ref',
                'data-nm-provider-ref', 'data-nm-consumer-ref'
            ];
            Array.prototype.forEach.call(svg.querySelectorAll('*'), function (el) {
                if (!oldId) return;
                refAttrs.forEach(function (attr) {
                    if (el.getAttribute(attr) === oldId) el.setAttribute(attr, newId);
                });
            });
            renderSelection();
            if (state.syncControls) state.syncControls();
            updateBoundLines(state.shapes);
            if (state.history) state.history.commit();
            setStatus(_t('ann.status.id_renamed', { id: newId }));
            return true;
        }
        state.renameShapeId = renameShapeId;

        function prepareShape(copy) {
            if (!isEditableSvgElement(copy)) return false;
            copy.setAttribute('data-nm-shape', '1');
            ensureShapeId(copy);
            copy.style.pointerEvents = 'all';
            copy.style.cursor = 'move';
            var kind = shapeKind(copy);
            if (kind === 'callout') {
                adoptCallout(copy);
            } else if (kind === 'class' || kind === 'interface') {
                adoptClass(copy);
            } else if (kind === 'uml-interface') {
                adoptInterface(copy);
            } else if (kind === 'change-arrow') {
                adoptChangeArrow(copy);
            } else if (kind === 'text') {
                adoptText(copy);
            } else if (kind === 'polyline') {
                var points = parsePointList(copy.getAttribute('data-nm-points') || copy.getAttribute('points'));
                if (points.length >= 2) setPolylinePoints(copy, points);
            }
            Array.prototype.forEach.call(copy.querySelectorAll('line[marker-end]'), function (line) {
                ensureArrowMarker(line, line.getAttribute('stroke') || state.color);
            });
            if (kind === 'line' || kind === 'polyline' || kind === 'bezier') {
                ensureShapeMarkers(copy, copy.getAttribute('stroke') || state.color);
            }
            return true;
        }

        function interfaceInfo(node) {
            var mode = node.getAttribute('data-nm-interface-mode') || 'provider';
            if (mode !== 'provider' && mode !== 'consumer' && mode !== 'both') mode = 'provider';
            return {
                x: numberOr(node.getAttribute('data-nm-x'), 0),
                y: numberOr(node.getAttribute('data-nm-y'), 0),
                size: clampValue(numberOr(node.getAttribute('data-nm-size'), 20), 2, 100),
                mode: mode,
                providerRef: node.getAttribute('data-nm-provider-ref') || '',
                consumerRef: node.getAttribute('data-nm-consumer-ref') || ''
            };
        }

        function interfaceGap(info) {
            return Math.max(2, info.size * 0.5);
        }

        function setInterfaceInfo(node, info) {
            node.setAttribute('data-nm-x', round2(info.x));
            node.setAttribute('data-nm-y', round2(info.y));
            node.setAttribute('data-nm-size', round2(info.size));
            node.setAttribute('data-nm-interface-mode', info.mode || 'provider');
            if (info.providerRef) node.setAttribute('data-nm-provider-ref', info.providerRef);
            else node.removeAttribute('data-nm-provider-ref');
            if (info.consumerRef) node.setAttribute('data-nm-consumer-ref', info.consumerRef);
            else node.removeAttribute('data-nm-consumer-ref');
        }

        function interfaceTarget(node, role) {
            var attr = role === 'provider' ? 'data-nm-provider-ref' : 'data-nm-consumer-ref';
            var id = node.getAttribute(attr);
            if (!id) return null;
            var target = null;
            try { target = svg.querySelector('[data-nm-id="' + id + '"]'); } catch (e) {}
            return target;
        }

        function redrawInterface(node) {
            if (!node) return;
            var info = interfaceInfo(node);
            var stroke = node.getAttribute('stroke') || state.color;
            var width = numberOr(node.getAttribute('stroke-width'), state.width);
            var dash = node.getAttribute('stroke-dasharray') || '';
            node.textContent = '';
            var provider = info.mode === 'consumer' ? null : interfaceTarget(node, 'provider');
            var consumer = info.mode === 'provider' ? null : interfaceTarget(node, 'consumer');
            var primary = provider || consumer;
            var center = {x: info.x, y: info.y};
            var direction = {x: 0, y: 1};
            if (primary) {
                var pb = visualBounds(primary);
                if (pb) {
                    var pp = attachmentPoint(pb, center);
                    var pdx = pp.x - center.x;
                    var pdy = pp.y - center.y;
                    var plen = Math.sqrt(pdx * pdx + pdy * pdy);
                    if (plen > 0.001) {
                        direction = {x: pdx / plen, y: pdy / plen};
                        if (Math.abs(pdy) < 0.001) direction = {x: 0, y: 1};
                    }
                }
            }
            var gap = interfaceGap(info);
            var socketRadius = info.mode === 'both' ? info.size + gap : info.size;
            var stems = [];
            if (provider) stems.push({target: provider, radius: info.size});
            if (consumer) stems.push({target: consumer, radius: socketRadius});
            if (!stems.length) stems.push({target: null, radius: socketRadius});
            stems.forEach(function (stem, index) {
                var target = stem.target;
                var end;
                if (target) {
                    var box = visualBounds(target);
                    if (!box) return;
                    end = attachmentPoint(box, center);
                } else {
                    end = {x: center.x + direction.x * (stem.radius + Math.max(8, info.size * 1.5)),
                        y: center.y + direction.y * (stem.radius + Math.max(8, info.size * 1.5))};
                }
                var sdx = end.x - center.x;
                var sdy = end.y - center.y;
                var slen = Math.sqrt(sdx * sdx + sdy * sdy) || 1;
                var start = {x: center.x + sdx / slen * stem.radius,
                    y: center.y + sdy / slen * stem.radius};
                var line = makeSvg('line', {
                    'data-nm-part': 'stem-' + index,
                    x1: round2(start.x), y1: round2(start.y),
                    x2: round2(end.x), y2: round2(end.y),
                    stroke: stroke, 'stroke-width': width, fill: 'none'
                });
                if (dash) line.setAttribute('stroke-dasharray', dash);
                node.appendChild(line);
            });
            var angle = Math.atan2(direction.y, direction.x);
            var socketRot = angle * 180 / Math.PI + (info.mode === 'both' && provider ? 90 : 270);
            function addSocket(radius) {
                var path = makeSvg('path', {
                    'data-nm-part': 'socket',
                    d: 'M ' + round2(center.x - radius) + ' ' + round2(center.y) +
                        ' C ' + round2(center.x - radius) + ' ' + round2(center.y + radius * 4 / 3) + ' ' +
                        round2(center.x + radius) + ' ' + round2(center.y + radius * 4 / 3) + ' ' +
                        round2(center.x + radius) + ' ' + round2(center.y),
                    transform: 'rotate(' + round2(socketRot) + ' ' + round2(center.x) + ' ' + round2(center.y) + ')',
                    stroke: stroke, 'stroke-width': width, fill: 'none'
                });
                if (dash) path.setAttribute('stroke-dasharray', dash);
                node.appendChild(path);
            }
            function addCircle(radius) {
                node.appendChild(makeSvg('circle', {
                    'data-nm-part': 'circle',
                    cx: round2(center.x), cy: round2(center.y), r: radius,
                    stroke: stroke, 'stroke-width': width, fill: 'none'
                }));
            }
            if (info.mode === 'provider') addCircle(info.size);
            else if (info.mode === 'consumer') addSocket(info.size);
            else {
                addSocket(socketRadius);
                addCircle(info.size);
            }
        }

        function makeInterfaceNode(mode, x, y) {
            var group = makeSvg('g', {
                'data-nm-kind': 'uml-interface',
                'data-nm-shape': '1',
                'data-nm-x': round2(x), 'data-nm-y': round2(y),
                'data-nm-size': '20',
                'data-nm-interface-mode': mode || 'provider'
            });
            group.style.pointerEvents = 'all';
            group.style.cursor = 'move';
            group.setAttribute('stroke', state.color);
            group.setAttribute('stroke-width', state.width);
            if (state.dash) group.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
            redrawInterface(group);
            return group;
        }

        function adoptInterface(node) {
            if (!node.getAttribute('data-nm-kind')) node.setAttribute('data-nm-kind', 'uml-interface');
            if (!node.hasAttribute('data-nm-x') || !node.hasAttribute('data-nm-y')) {
                try {
                    var box = node.getBBox();
                    node.setAttribute('data-nm-x', box.x + box.width / 2);
                    node.setAttribute('data-nm-y', box.y + box.height / 2);
                } catch (e) {}
            }
            if (!node.hasAttribute('data-nm-size')) node.setAttribute('data-nm-size', '20');
            if (!node.hasAttribute('data-nm-interface-mode')) node.setAttribute('data-nm-interface-mode', 'provider');
            redrawInterface(node);
        }

        function changeArrowInfo(node) {
            return {
                x1: numberOr(node.getAttribute('data-nm-x1'), 0),
                y1: numberOr(node.getAttribute('data-nm-y1'), 0),
                x2: numberOr(node.getAttribute('data-nm-x2'), 0),
                y2: numberOr(node.getAttribute('data-nm-y2'), 0),
                bend: clampValue(numberOr(node.getAttribute('data-nm-bend'), 0), -100, 100),
                thickness: clampValue(numberOr(node.getAttribute('data-nm-thickness'), 28), 6, 160),
                mid: node.hasAttribute('data-nm-mid-x') && node.hasAttribute('data-nm-mid-y')
                    ? {x: numberOr(node.getAttribute('data-nm-mid-x'), 0),
                       y: numberOr(node.getAttribute('data-nm-mid-y'), 0)}
                    : null
            };
        }

        function setChangeArrowInfo(node, info) {
            node.setAttribute('data-nm-x1', round2(info.x1));
            node.setAttribute('data-nm-y1', round2(info.y1));
            node.setAttribute('data-nm-x2', round2(info.x2));
            node.setAttribute('data-nm-y2', round2(info.y2));
            node.setAttribute('data-nm-bend', round2(info.bend || 0));
            node.setAttribute('data-nm-thickness', round2(info.thickness || 28));
            if (info.mid) {
                node.setAttribute('data-nm-mid-x', round2(info.mid.x));
                node.setAttribute('data-nm-mid-y', round2(info.mid.y));
            } else {
                node.removeAttribute('data-nm-mid-x');
                node.removeAttribute('data-nm-mid-y');
            }
        }

        function changeArrowControl(info) {
            var p0 = {x: info.x1, y: info.y1};
            var p2 = {x: info.x2, y: info.y2};
            if (info.mid) {
                return {x: 2 * info.mid.x - (p0.x + p2.x) / 2,
                    y: 2 * info.mid.y - (p0.y + p2.y) / 2};
            }
            var dx = p2.x - p0.x;
            var dy = p2.y - p0.y;
            var len = Math.sqrt(dx * dx + dy * dy) || 1;
            return {
                x: (p0.x + p2.x) / 2 + (-dy / len) * len * (info.bend || 0) / 100 * 0.5,
                y: (p0.y + p2.y) / 2 + (dx / len) * len * (info.bend || 0) / 100 * 0.5
            };
        }

        function changeArrowMid(info) {
            if (info.mid) return info.mid;
            var control = changeArrowControl(info);
            return {
                x: (info.x1 + 2 * control.x + info.x2) / 4,
                y: (info.y1 + 2 * control.y + info.y2) / 4
            };
        }

        function changeArrowBendFromMid(info) {
            var p0 = {x: info.x1, y: info.y1};
            var p2 = {x: info.x2, y: info.y2};
            var dx = p2.x - p0.x;
            var dy = p2.y - p0.y;
            var len = Math.sqrt(dx * dx + dy * dy);
            if (!len || !info.mid) return info.bend || 0;
            var control = changeArrowControl(info);
            var offset = (control.x - (p0.x + p2.x) / 2) * (-dy / len) +
                (control.y - (p0.y + p2.y) / 2) * (dx / len);
            return clampValue(offset * 200 / len, -100, 100);
        }

        function changeArrowPath(info) {
            var p0 = {x: info.x1, y: info.y1};
            var p2 = {x: info.x2, y: info.y2};
            var dx = p2.x - p0.x;
            var dy = p2.y - p0.y;
            var len = Math.sqrt(dx * dx + dy * dy);
            if (len < 1) return '';
            var control = changeArrowControl(info);
            function q(t) {
                var u = 1 - t;
                return {
                    x: u * u * p0.x + 2 * u * t * control.x + t * t * p2.x,
                    y: u * u * p0.y + 2 * u * t * control.y + t * t * p2.y
                };
            }
            function tangent(t) {
                var u = 1 - t;
                var tx = 2 * u * (control.x - p0.x) + 2 * t * (p2.x - control.x);
                var ty = 2 * u * (control.y - p0.y) + 2 * t * (p2.y - control.y);
                var tl = Math.sqrt(tx * tx + ty * ty) || 1;
                return {x: tx / tl, y: ty / tl};
            }
            var samples = 64;
            var lengths = [0];
            var prev = q(0);
            for (var i = 1; i <= samples; i++) {
                var cur = q(i / samples);
                lengths.push(lengths[i - 1] + Math.sqrt(
                    (cur.x - prev.x) * (cur.x - prev.x) + (cur.y - prev.y) * (cur.y - prev.y)));
                prev = cur;
            }
            var total = lengths[samples];
            if (!(total > 0)) return '';
            var headLen = Math.min(Math.max(2, info.thickness * 1.65), total * 0.85);
            var target = Math.max(0, total - headLen);
            var baseIndex = 0;
            while (baseIndex < samples && lengths[baseIndex + 1] <= target) baseIndex++;
            var seg = lengths[baseIndex + 1] - lengths[baseIndex] || 1;
            var tBase = (baseIndex + (target - lengths[baseIndex]) / seg) / samples;
            tBase = clampValue(tBase, 0, 0.99);
            var body = [];
            var steps = 28;
            for (var j = 0; j <= steps; j++) {
                body.push(tBase * j / steps);
            }
            var half = info.thickness / 2;
            var top = [];
            var bottom = [];
            body.forEach(function (t) {
                var pt = q(t);
                var tan = tangent(t);
                var n = {x: -tan.y, y: tan.x};
                top.push({x: pt.x + n.x * half, y: pt.y + n.y * half});
                bottom.push({x: pt.x - n.x * half, y: pt.y - n.y * half});
            });
            var basePt = q(tBase);
            var baseTan = tangent(tBase);
            var baseNormal = {x: -baseTan.y, y: baseTan.x};
            var headHalf = Math.max(info.thickness * 0.65, info.thickness * 0.95);
            var headTop = {x: basePt.x + baseNormal.x * headHalf, y: basePt.y + baseNormal.y * headHalf};
            var headBottom = {x: basePt.x - baseNormal.x * headHalf, y: basePt.y - baseNormal.y * headHalf};
            var parts = [];
            parts.push('M ' + round2(top[0].x) + ' ' + round2(top[0].y));
            for (var a = 1; a < top.length; a++) {
                parts.push('L ' + round2(top[a].x) + ' ' + round2(top[a].y));
            }
            parts.push('L ' + round2(headTop.x) + ' ' + round2(headTop.y));
            parts.push('L ' + round2(p2.x) + ' ' + round2(p2.y));
            parts.push('L ' + round2(headBottom.x) + ' ' + round2(headBottom.y));
            for (var b = bottom.length - 1; b >= 0; b--) {
                parts.push('L ' + round2(bottom[b].x) + ' ' + round2(bottom[b].y));
            }
            parts.push('Z');
            return parts.join(' ');
        }

        function redrawChangeArrow(node) {
            if (!node) return;
            var info = changeArrowInfo(node);
            node.setAttribute('d', changeArrowPath(info));
            node.setAttribute('stroke-linejoin', 'round');
            node.setAttribute('stroke-linecap', 'round');
        }

        function makeChangeArrow(p) {
            var shape = makeSvg('path', {
                'data-nm-kind': 'change-arrow',
                'data-nm-shape': '1',
                'data-nm-x1': round2(p.x), 'data-nm-y1': round2(p.y),
                'data-nm-x2': round2(p.x), 'data-nm-y2': round2(p.y),
                'data-nm-bend': round2(state.changeBend || 0),
                'data-nm-thickness': round2(state.changeThickness || 28),
                stroke: state.color, 'stroke-width': state.width,
                fill: state.fillEnabled ? state.fillColor : '#ffffff',
                style: 'cursor:crosshair;'
            });
            if (state.dash) shape.setAttribute('stroke-dasharray', state.width * 3 + ' ' + state.width * 2);
            if (state.fillEnabled) shape.setAttribute('fill-opacity', state.fillOpacity / 100);
            redrawChangeArrow(shape);
            return shape;
        }

        function adoptChangeArrow(node) {
            if (!node.hasAttribute('data-nm-kind')) node.setAttribute('data-nm-kind', 'change-arrow');
            if (!node.hasAttribute('data-nm-thickness')) node.setAttribute('data-nm-thickness', '28');
            redrawChangeArrow(node);
        }

        function adoptShape(copy) {
            if (!prepareShape(copy)) return;
            svg.appendChild(copy);
            state.shapes.push(copy);
        }

        function editNodeText(node) {
            var kind = shapeKind(node);
            if (kind === 'class' || kind === 'interface') {
                openClassDialog(node);
                return;
            }
            if (kind === 'callout') {
                startInlineText({kind: 'callout', node: node});
                return;
            }
            if (kind !== 'text') return;
            startInlineText({kind: 'text', node: node});
        }

        function startInlineText(options) {
            if (state.inlineText) return;
            options = options || {};
            var kind = options.kind || 'text';
            var target = options.node || null;
            var isDraft = !!options.draft;
            var create = !target;
            var value = '';
            var fontSvg = state.fontSize;
            var textPart = null;
            if (create) {
                value = '';
                fontSvg = options.size || state.fontSize;
            } else if (kind === 'callout') {
                var info = calloutInfo(target);
                value = info.text || '';
                textPart = target.querySelector('[data-nm-part="text"]');
                if (textPart) fontSvg = Number(textPart.getAttribute('font-size')) || fontSvg;
            } else {
                value = kind === 'text' ? textSource(target) : (target.textContent || '');
                fontSvg = Number(target.getAttribute('font-size')) || fontSvg;
            }
            var imageRect = edImg.getBoundingClientRect();
            var canvasRect = canvasBox.getBoundingClientRect();
            var scale = imageRect.width / Math.max(1, viewSize().w);
            var fontPx = Math.max(8, fontSvg * scale);
            var left, top, width, height;
            if (create) {
                left = imageRect.left - canvasRect.left + options.point.x * scale;
                top = imageRect.top - canvasRect.top +
                    (options.point.y - fontSvg * 1.2) * scale;
                width = 220;
                height = fontPx * 2.6;
            } else {
                var targetRect = (kind === 'callout' && textPart ? textPart : target)
                    .getBoundingClientRect();
                left = targetRect.left - canvasRect.left - 4;
                top = targetRect.top - canvasRect.top - 3;
                width = Math.max(80, targetRect.width + 20);
                height = Math.max(fontPx * 1.5, targetRect.height + 8);
            }
            // 输入框放在 canvasBox 内；查看缩放用了 CSS zoom，屏幕坐标还要除回去，
            // 否则缩放后输入框会被二次放大并出现在错误位置。
            var viewZoom = state.viewScale || 1;
            if (Math.abs(viewZoom - 1) > 0.0001) {
                left /= viewZoom;
                top /= viewZoom;
                width /= viewZoom;
                height /= viewZoom;
                fontPx /= viewZoom;
            }
            var input = document.createElement('textarea');
            input.className = 'nm-inline-text-editor';
            input.value = value;
            input.placeholder = _t('ann.inline.placeholder');
            input.style.left = left + 'px';
            input.style.top = top + 'px';
            input.style.width = width + 'px';
            input.style.height = height + 'px';
            input.style.fontFamily = create ? 'sans-serif' :
                (target.getAttribute && target.getAttribute('font-family')) || 'sans-serif';
            input.style.fontSize = fontPx + 'px';
            if (kind === 'callout' && textPart) {
                input.style.color = textPart.getAttribute('fill') || state.color;
            } else if (!create) {
                input.style.color = (kind === 'text' ? target.getAttribute('fill') : '') ||
                    state.color;
            } else {
                input.style.color = options.color || state.color;
            }
            input.setAttribute('aria-label', _t('ann.inline.aria'));
            var hidden = [];
            if (target) {
                var hideNode = kind === 'callout' && textPart ? textPart : target;
                hidden.push({node: hideNode, visibility: hideNode.style.visibility});
                hideNode.style.visibility = 'hidden';
            }
            var done = false;
            function removeInput() {
                if (input.parentNode) input.parentNode.removeChild(input);
            }
            function restoreHidden() {
                hidden.forEach(function (item) {
                    try { item.node.style.visibility = item.visibility; } catch (e) {}
                });
            }
            function finish(commit) {
                if (done) return;
                done = true;
                var textValue = input.value;
                removeInput();
                restoreHidden();
                state.inlineText = null;
                state.textPrompt = false;
                if (!commit) {
                    if (isDraft) {
                        if (target && target.parentNode) target.parentNode.removeChild(target);
                        state.calloutPrompt = null;
                        setStatus('');
                    }
                    return;
                }
                if (kind === 'callout') {
                    if (!textValue) textValue = _t('ann.shape.text');
                    var callout = calloutInfo(target);
                    callout.text = textValue;
                    setCalloutInfo(target, callout);
                    redrawCallout(target);
                    if (isDraft) {
                        state.calloutPrompt = null;
                        target.removeAttribute('data-nm-editor-only');
                        target.style.pointerEvents = 'all';
                        target.style.cursor = 'move';
                        state.shapes.push(target);
                        activateSelect();
                        selectShape(target, false);
                        setStatus(_t('ann.status.callout_edit_hint'));
                    } else {
                        renderSelection();
                    }
                } else if (create) {
                    if (!textValue.trim()) return;
                    var textNode = makeSvg('text', {
                        x: round2(options.point.x), y: round2(options.point.y),
                        fill: options.color || state.color,
                        'font-size': options.size || state.fontSize,
                        'font-family': 'sans-serif', 'data-nm-shape': '1'
                    });
                    setTextSource(textNode, textValue);
                    setTextNaturalWidth(textNode);
                    redrawText(textNode);
                    svg.appendChild(textNode);
                    state.shapes.push(textNode);
                    activateSelect();
                    selectShape(textNode, false);
                } else {
                    if (textValue.trim()) {
                        if (kind === 'text') {
                            setTextSource(target, textValue);
                            redrawText(target);
                        } else {
                            target.textContent = textValue;
                        }
                    }
                    renderSelection();
                }
                if (state.history) state.history.commit();
                if (state.syncControls) state.syncControls();
            }
            state.inlineText = {
                commit: function () { finish(true); },
                cancel: function () { finish(false); }
            };
            input.addEventListener('keydown', function (event) {
                if (event.isComposing) return;
                if (event.key === 'Escape') {
                    event.preventDefault();
                    event.stopPropagation();
                    finish(false);
                    return;
                }
                if (event.key === 'Enter' && !event.shiftKey) {
                    event.preventDefault();
                    event.stopPropagation();
                    finish(true);
                }
            });
            input.addEventListener('blur', function () {
                setTimeout(function () {
                    if (!done) finish(true);
                }, 0);
            });
            canvasBox.appendChild(input);
            input.focus();
            if (input.select) input.select();
        }

        function activateSelect() {
            state.setTool('select');
            if (state.syncToolButtons) state.syncToolButtons('select');
        }

        function penElement(kind) {
            var attrs = {
                stroke: state.color,
                'stroke-width': state.width,
                fill: 'none',
                'data-nm-shape': '1',
                'data-nm-editor-only': '1'
            };
            if (state.dash) {
                attrs['stroke-dasharray'] = (state.width * 3) + ' ' + (state.width * 2);
            }
            var node;
            if (kind === 'polyline') {
                attrs['data-nm-kind'] = 'polyline';
                attrs.points = '';
                node = makeSvg('polyline', attrs);
            } else {
                attrs['data-nm-kind'] = 'bezier';
                attrs.d = '';
                node = makeSvg('path', attrs);
            }
            node.style.pointerEvents = 'none';
            svg.appendChild(node);
            return node;
        }

        function hidePenPreview() {
            if (state.penPreview && state.penPreview.parentNode) {
                state.penPreview.parentNode.removeChild(state.penPreview);
            }
            state.penPreview = null;
        }

        function ensurePenPreview(kind) {
            if (state.penPreview && state.penPreview.parentNode &&
                state.penPreview.getAttribute('data-nm-preview') === kind) {
                return state.penPreview;
            }
            hidePenPreview();
            var attrs = {
                'data-nm-editor-only': '1',
                'data-nm-preview': kind,
                'pointer-events': 'none',
                fill: 'none',
                stroke: state.color,
                'stroke-width': Math.max(1, state.width * 0.8),
                'stroke-dasharray': (state.width * 2) + ' ' + (state.width * 2),
                opacity: '0.55'
            };
            var node = kind === 'bezier' ? makeSvg('path', attrs) : makeSvg('line', attrs);
            svg.appendChild(node);
            state.penPreview = node;
            return node;
        }

        function updatePenPreview(p) {
            var pen = state.pen;
            if (!pen || pen.dragging) {
                hidePenPreview();
                return;
            }
            if (pen.kind === 'polyline') {
                var points = pen.points;
                if (!points.length) {
                    hidePenPreview();
                    return;
                }
                var last = points[points.length - 1];
                var line = ensurePenPreview('polyline');
                line.setAttribute('x1', round2(last.x));
                line.setAttribute('y1', round2(last.y));
                line.setAttribute('x2', round2(p.x));
                line.setAttribute('y2', round2(p.y));
                line.setAttribute('stroke', pen.node.getAttribute('stroke') || state.color);
                line.setAttribute('stroke-width', pen.node.getAttribute('stroke-width') || state.width);
                line.setAttribute('stroke-dasharray', (state.width * 2) + ' ' + (state.width * 2));
                return;
            }
            var nodes = pen.nodes;
            if (!nodes.length) {
                hidePenPreview();
                return;
            }
            var previewNodes = nodes.map(function (n) {
                return {x: n.x, y: n.y, ix: n.ix, iy: n.iy, ox: n.ox, oy: n.oy};
            });
            previewNodes.push({x: p.x, y: p.y, ix: p.x, iy: p.y, ox: p.x, oy: p.y});
            smoothBezierNodes(previewNodes);
            var prev = previewNodes[previewNodes.length - 2];
            var next = previewNodes[previewNodes.length - 1];
            var d = 'M ' + round2(prev.x) + ' ' + round2(prev.y) +
                    ' C ' + round2(prev.ox) + ' ' + round2(prev.oy) +
                    ' ' + round2(next.ix) + ' ' + round2(next.iy) +
                    ' ' + round2(next.x) + ' ' + round2(next.y);
            var path = ensurePenPreview('bezier');
            path.setAttribute('d', d);
            path.setAttribute('stroke', pen.node.getAttribute('stroke') || state.color);
            path.setAttribute('stroke-width', pen.node.getAttribute('stroke-width') || state.width);
            path.setAttribute('stroke-dasharray', (state.width * 2) + ' ' + (state.width * 2));
        }

        function startPen(kind, p) {
            hidePenPreview();
            if (state.pen && state.pen.kind !== kind) cancelPen();
            if (!state.pen) {
                state.pen = {
                    kind: kind,
                    node: penElement(kind),
                    points: [],
                    nodes: [],
                    active: -1,
                    dragging: false,
                    start: p
                };
            }
            var pen = state.pen;
            pen.dragging = true;
            pen.start = p;
            if (kind === 'polyline') {
                pen.points.push({x: p.x, y: p.y});
                pen.active = pen.points.length - 1;
                setPolylinePoints(pen.node, pen.points);
            } else {
                pen.nodes.push({x: p.x, y: p.y, ix: p.x, iy: p.y, ox: p.x, oy: p.y});
                pen.active = pen.nodes.length - 1;
                setBezierNodes(pen.node, pen.nodes);
            }
            setStatus(_t('ann.status.pen_hint'));
        }

        function updatePenDrag(p) {
            var pen = state.pen;
            if (!pen || !pen.dragging || pen.active < 0) return;
            if (pen.kind === 'polyline') {
                pen.points[pen.active] = {x: p.x, y: p.y};
                setPolylinePoints(pen.node, pen.points);
                return;
            }
            var node = pen.nodes[pen.active];
            var dx = p.x - node.x;
            var dy = p.y - node.y;
            if (dx * dx + dy * dy < 4) {
                node.ix = node.x; node.iy = node.y;
                node.ox = node.x; node.oy = node.y;
            } else {
                node.ox = p.x; node.oy = p.y;
                node.ix = node.x * 2 - p.x;
                node.iy = node.y * 2 - p.y;
            }
            setBezierNodes(pen.node, pen.nodes);
        }

        function finalizePenDrag(p) {
            var pen = state.pen;
            if (!pen) return;
            if (pen.dragging) updatePenDrag(p);
            pen.dragging = false;
            hidePenPreview();
        }

        function removeLastPenPoint() {
            var pen = state.pen;
            if (!pen) return false;
            hidePenPreview();
            if (pen.kind === 'polyline') {
                pen.points.pop();
                pen.active = pen.points.length - 1;
                if (!pen.points.length) { cancelPen(); return true; }
                setPolylinePoints(pen.node, pen.points);
            } else {
                pen.nodes.pop();
                pen.active = pen.nodes.length - 1;
                if (!pen.nodes.length) { cancelPen(); return true; }
                setBezierNodes(pen.node, pen.nodes);
            }
            return true;
        }

        function smoothBezierNodes(nodes, closed) {
            if (nodes.length < 2) return;
            if (closed) {
                var count = nodes.length;
                for (var ci = 0; ci < count; ci++) {
                    var cnode = nodes[ci];
                    var cHasIn = Math.abs(cnode.ix - cnode.x) > 0.01 || Math.abs(cnode.iy - cnode.y) > 0.01;
                    var cHasOut = Math.abs(cnode.ox - cnode.x) > 0.01 || Math.abs(cnode.oy - cnode.y) > 0.01;
                    if (cHasIn || cHasOut) continue;
                    var cprev = nodes[(ci - 1 + count) % count];
                    var cnext = nodes[(ci + 1) % count];
                    var ctx = cnext.x - cprev.x;
                    var cty = cnext.y - cprev.y;
                    var ctl = Math.sqrt(ctx * ctx + cty * cty) || 1;
                    var cd1 = Math.sqrt(Math.pow(cnode.x - cprev.x, 2) + Math.pow(cnode.y - cprev.y, 2));
                    var cd2 = Math.sqrt(Math.pow(cnext.x - cnode.x, 2) + Math.pow(cnext.y - cnode.y, 2));
                    var chl = Math.max(4, Math.min(cd1, cd2) / 3);
                    cnode.ox = cnode.x + ctx / ctl * chl;
                    cnode.oy = cnode.y + cty / ctl * chl;
                    cnode.ix = cnode.x - ctx / ctl * chl;
                    cnode.iy = cnode.y - cty / ctl * chl;
                }
                return;
            }
            for (var i = 0; i < nodes.length; i++) {
                var node = nodes[i];
                var hasIn = Math.abs(node.ix - node.x) > 0.01 || Math.abs(node.iy - node.y) > 0.01;
                var hasOut = Math.abs(node.ox - node.x) > 0.01 || Math.abs(node.oy - node.y) > 0.01;
                if (hasIn || hasOut) continue;
                if (i === 0) {
                    var dx = nodes[1].x - node.x;
                    var dy = nodes[1].y - node.y;
                    node.ox = node.x + dx / 3;
                    node.oy = node.y + dy / 3;
                } else if (i === nodes.length - 1) {
                    var pdx = node.x - nodes[i - 1].x;
                    var pdy = node.y - nodes[i - 1].y;
                    node.ix = node.x - pdx / 3;
                    node.iy = node.y - pdy / 3;
                } else {
                    var prev = nodes[i - 1];
                    var next = nodes[i + 1];
                    var tx = next.x - prev.x;
                    var ty = next.y - prev.y;
                    var tl = Math.sqrt(tx * tx + ty * ty) || 1;
                    var d1 = Math.sqrt(Math.pow(node.x - prev.x, 2) + Math.pow(node.y - prev.y, 2));
                    var d2 = Math.sqrt(Math.pow(next.x - node.x, 2) + Math.pow(next.y - node.y, 2));
                    var hl = Math.max(4, Math.min(d1, d2) / 3);
                    node.ox = node.x + tx / tl * hl;
                    node.oy = node.y + ty / tl * hl;
                    node.ix = node.x - tx / tl * hl;
                    node.iy = node.y - ty / tl * hl;
                }
            }
        }

        function finishPen() {
            var pen = state.pen;
            if (!pen) return;
            hidePenPreview();
            if (pen.kind === 'polyline') {
                if (pen.points.length < 2) { cancelPen(); return; }
                if (pen.closed) {
                    var polygon = cloneSvgAs(pen.node, 'polygon');
                    polygon.setAttribute('data-nm-closed', '1');
                    setPolylinePoints(polygon, pen.points);
                    if (pen.node.parentNode) {
                        pen.node.parentNode.replaceChild(polygon, pen.node);
                    }
                    pen.node = polygon;
                } else {
                    setPolylinePoints(pen.node, pen.points);
                }
            } else {
                if (pen.nodes.length < 2) { cancelPen(); return; }
                smoothBezierNodes(pen.nodes, pen.closed);
                setBezierNodes(pen.node, pen.nodes, pen.closed);
            }
            if (pen.closed) pen.node.setAttribute('data-nm-closed', '1');
            applyStyleTo(pen.node);
            pen.node.removeAttribute('data-nm-editor-only');
            pen.node.style.pointerEvents = 'all';
            pen.node.style.cursor = 'move';
            var node = pen.node;
            state.pen = null;
            state.shapes.push(node);
            activateSelect();
            selectShape(node, false);
            setStatus(pen.closed ? _t('ann.status.pen_closed_hint') : '');
        }

        function cancelPen() {
            hidePenPreview();
            if (!state.pen) return;
            var node = state.pen.node;
            state.pen = null;
            if (node && node.parentNode) node.parentNode.removeChild(node);
            setStatus('');
        }

        function cancelCalloutDraft() {
            if (state.calloutPrompt && state.inlineText) state.inlineText.cancel();
            if (state.calloutPrompt) {
                var pending = state.calloutPrompt;
                state.calloutPrompt = null;
                if (pending.group && pending.group.parentNode) {
                    pending.group.parentNode.removeChild(pending.group);
                }
            }
            if (!state.calloutDraft) {
                setStatus('');
                return;
            }
            var group = state.calloutDraft.group;
            state.calloutDraft = null;
            if (group && group.parentNode) group.parentNode.removeChild(group);
            setStatus('');
        }

        function finalizeCallout(event) {
            var draft = state.calloutDraft;
            state.calloutDraft = null;
            if (!draft) return;
            var p = point(event);
            var dx = p.x - draft.target.x;
            var dy = p.y - draft.target.y;
            if (dx * dx + dy * dy < 100) {
                if (draft.group.parentNode) draft.group.parentNode.removeChild(draft.group);
                setStatus(_t('ann.status.callout_drag_more'));
                return;
            }
            state.calloutPrompt = draft;
            startInlineText({kind: 'callout', node: draft.group, draft: true});
        }

        function updateNodeDrag(node, p) {
            var kind = shapeKind(node);
            var orig = state.original;
            if (!orig) return;
            var index = state.nodeIndex;
            var part = state.nodeHandle || 'anchor';
            if (kind === 'polyline') {
                var points = (orig.points || []).map(function (pt) { return {x: pt.x, y: pt.y}; });
                if (!points[index]) return;
                var dx = p.x - state.start.x;
                var dy = p.y - state.start.y;
                points[index] = {
                    x: clampValue(points[index].x + dx, 0, viewSize().w),
                    y: clampValue(points[index].y + dy, 0, viewSize().h)
                };
                setPolylinePoints(node, points);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'bezier') {
                var nodes = (orig.nodes || []).map(function (n) {
                    return {x: n.x, y: n.y, ix: n.ix, iy: n.iy, ox: n.ox, oy: n.oy};
                });
                var n = nodes[index];
                if (!n) return;
                if (part === 'anchor') {
                    var adx = p.x - state.start.x;
                    var ady = p.y - state.start.y;
                    n.x += adx; n.y += ady;
                    n.ix += adx; n.iy += ady;
                    n.ox += adx; n.oy += ady;
                } else {
                    var vx = clampValue(p.x, 0, viewSize().w);
                    var vy = clampValue(p.y, 0, viewSize().h);
                    if (part === 'in') {
                        n.ix = vx; n.iy = vy;
                        n.ox = n.x * 2 - vx; n.oy = n.y * 2 - vy;
                    } else {
                        n.ox = vx; n.oy = vy;
                        n.ix = n.x * 2 - vx; n.iy = n.y * 2 - vy;
                    }
                }
                setBezierNodes(node, nodes);
                applyShapeRotation(node);
            }
        }

        function syncStandaloneBackground() {
            if (!standalone) return;
            var src = blankSvgImageSrc(serializedSvg());
            if (edImg.src === src) return;
            edImg.src = src;
            var onLoad = function () {
                edImg.removeEventListener('load', onLoad);
                renderSelection();
                if (state.syncControls) state.syncControls();
            };
            edImg.addEventListener('load', onLoad);
        }

        function scaleSvgStyle(node, sx, sy) {
            if (!node || node.nodeType !== 1) return;
            var factor = Math.sqrt(sx * sy);
            ['stroke-width', 'stroke-dashoffset'].forEach(function (name) {
                var value = node.getAttribute(name);
                if (value !== null && String(value).trim() !== '') {
                    var number = parseFloat(value);
                    if (!isNaN(number)) node.setAttribute(name, String(round2(number * factor)));
                }
            });
            var dash = node.getAttribute('stroke-dasharray');
            if (dash && dash !== 'none') {
                node.setAttribute('stroke-dasharray', dash.trim().split(/[\s,]+/).map(function (part) {
                    var number = parseFloat(part);
                    return isNaN(number) ? part : String(round2(number * factor));
                }).join(' '));
            }
            var fontSize = node.getAttribute('font-size');
            if (fontSize !== null && String(fontSize).trim() !== '') {
                var size = parseFloat(fontSize);
                if (!isNaN(size)) node.setAttribute('font-size', String(round2(size * factor)));
            }
        }

        function scaleNodeGeometry(node, sx, sy, offsetX, offsetY) {
            if (!node || node.nodeType !== 1) return;
            var kind = shapeKind(node);
            if (kind === 'group') {
                Array.prototype.slice.call(node.children || []).forEach(function (child) {
                    scaleNodeGeometry(child, sx, sy, 0, 0);
                });
                var group = geometry(node);
                node.setAttribute('transform', 'translate(' +
                    round2((group.tx || 0) * sx + offsetX) + ' ' +
                    round2((group.ty || 0) * sy + offsetY) + ')');
                scaleSvgStyle(node, sx, sy);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'class' || kind === 'interface') {
                var classBox = classInfo(node);
                classBox.x = (classBox.x || 0) * sx + offsetX;
                classBox.y = (classBox.y || 0) * sy + offsetY;
                classBox.w = (classBox.w || 0) * sx;
                classBox.h = (classBox.h || 0) * sy;
                var classFactor = Math.sqrt(sx * sy);
                classBox.nameSize = (classBox.nameSize || 20) * classFactor;
                classBox.bodySize = (classBox.bodySize || 12) * classFactor;
                setClassInfo(node, classBox);
                scaleSvgStyle(node, sx, sy);
                redrawClass(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'uml-interface') {
                var iface = interfaceInfo(node);
                iface.x = (iface.x || 0) * sx + offsetX;
                iface.y = (iface.y || 0) * sy + offsetY;
                iface.size = Math.max(2, iface.size * Math.min(sx, sy));
                scaleSvgStyle(node, sx, sy);
                setInterfaceInfo(node, iface);
                redrawInterface(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'change-arrow') {
                var ca = changeArrowInfo(node);
                ca.x1 = (ca.x1 || 0) * sx + offsetX;
                ca.y1 = (ca.y1 || 0) * sy + offsetY;
                ca.x2 = (ca.x2 || 0) * sx + offsetX;
                ca.y2 = (ca.y2 || 0) * sy + offsetY;
                if (ca.mid) {
                    ca.mid = {x: ca.mid.x * sx + offsetX, y: ca.mid.y * sy + offsetY};
                }
                ca.thickness = Math.max(1, ca.thickness * Math.min(sx, sy));
                scaleSvgStyle(node, sx, sy);
                setChangeArrowInfo(node, ca);
                redrawChangeArrow(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'callout') {
                var info = calloutInfo(node);
                info.x = (info.x || 0) * sx + offsetX;
                info.y = (info.y || 0) * sy + offsetY;
                info.w = (info.w || 0) * sx;
                info.h = (info.h || 0) * sy;
                info.tx = (info.tx || 0) * sx + offsetX;
                info.ty = (info.ty || 0) * sy + offsetY;
                var parts = node.querySelectorAll('[data-nm-part]');
                Array.prototype.forEach.call(parts, function (part) {
                    scaleSvgStyle(part, sx, sy);
                });
                setCalloutInfo(node, info);
                redrawCallout(node, {fit: false});
                applyShapeRotation(node);
                return;
            }
            scaleSvgStyle(node, sx, sy);
            if (kind === 'rect') {
                node.setAttribute('x', round2((Number(node.getAttribute('x')) || 0) * sx + offsetX));
                node.setAttribute('y', round2((Number(node.getAttribute('y')) || 0) * sy + offsetY));
                node.setAttribute('width', round2((Number(node.getAttribute('width')) || 0) * sx));
                node.setAttribute('height', round2((Number(node.getAttribute('height')) || 0) * sy));
                if (node.hasAttribute('rx')) node.setAttribute('rx', round2((Number(node.getAttribute('rx')) || 0) * sx));
                if (node.hasAttribute('ry')) node.setAttribute('ry', round2((Number(node.getAttribute('ry')) || 0) * sy));
                applyShapeRotation(node);
                return;
            }
            if (kind === 'ellipse') {
                node.setAttribute('cx', round2((Number(node.getAttribute('cx')) || 0) * sx + offsetX));
                node.setAttribute('cy', round2((Number(node.getAttribute('cy')) || 0) * sy + offsetY));
                node.setAttribute('rx', round2((Number(node.getAttribute('rx')) || 0) * sx));
                node.setAttribute('ry', round2((Number(node.getAttribute('ry')) || 0) * sy));
                applyShapeRotation(node);
                return;
            }
            if (kind === 'line') {
                ['x1', 'x2'].forEach(function (name) {
                    node.setAttribute(name, round2((Number(node.getAttribute(name)) || 0) * sx +
                        offsetX));
                });
                ['y1', 'y2'].forEach(function (name) {
                    node.setAttribute(name, round2((Number(node.getAttribute(name)) || 0) * sy +
                        offsetY));
                });
                applyShapeRotation(node);
                return;
            }
            if (kind === 'text') {
                node.setAttribute('x', round2((Number(node.getAttribute('x')) || 0) * sx + offsetX));
                node.setAttribute('y', round2((Number(node.getAttribute('y')) || 0) * sy + offsetY));
                if (node.hasAttribute('data-nm-w')) {
                    node.setAttribute('data-nm-w', round2((Number(node.getAttribute('data-nm-w')) || 0) * sx));
                }
                redrawText(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'polyline') {
                var points = polylinePoints(node).map(function (point) {
                    return {x: point.x * sx + offsetX, y: point.y * sy + offsetY};
                });
                setPolylinePoints(node, points);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'bezier') {
                var nodes = bezierNodes(node).map(function (point) {
                    return {
                        x: point.x * sx + offsetX, y: point.y * sy + offsetY,
                        ix: point.ix * sx + offsetX, iy: point.iy * sy + offsetY,
                        ox: point.ox * sx + offsetX, oy: point.oy * sy + offsetY
                    };
                });
                setBezierNodes(node, nodes);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'image') {
                node.setAttribute('x', round2((Number(node.getAttribute('x')) || 0) * sx + offsetX));
                node.setAttribute('y', round2((Number(node.getAttribute('y')) || 0) * sy + offsetY));
                node.setAttribute('width', round2((Number(node.getAttribute('width')) || 0) * sx));
                node.setAttribute('height', round2((Number(node.getAttribute('height')) || 0) * sy));
                return;
            }
            var oldTransform = node.getAttribute('transform') || '';
            node.setAttribute('transform', 'translate(' + round2(offsetX) + ' ' + round2(offsetY) +
                ') scale(' + sx + ' ' + sy + ') ' + oldTransform);
        }

        function setViewScale(next) {
            next = clampValue(Number(next) || 1, 0.25, 5);
            var old = state.viewScale || 1;
            var centerX = stage.scrollLeft + stage.clientWidth / 2;
            var centerY = stage.scrollTop + stage.clientHeight / 2;
            state.viewScale = next;
            if (Math.abs(next - 1) < 0.001) canvasBox.style.zoom = '';
            else canvasBox.style.zoom = String(next);
            stage.scrollLeft = Math.max(0, centerX * next / old - stage.clientWidth / 2);
            stage.scrollTop = Math.max(0, centerY * next / old - stage.clientHeight / 2);
            if (state.syncControls) state.syncControls();
        }

        state.zoomView = function (factor) {
            setViewScale((state.viewScale || 1) * (Number(factor) || 1));
        };
        state.resetView = function () {
            setViewScale(1);
        };

        var viewPan = null;
        stage.addEventListener('wheel', function (event) {
            if (!(event.ctrlKey || event.metaKey)) return;
            event.preventDefault();
            state.zoomView(event.deltaY < 0 ? 1.1 : 0.9);
        }, {passive: false});
        stage.addEventListener('pointerdown', function (event) {
            if (event.button !== 1) return;
            event.preventDefault();
            viewPan = {x: event.clientX, y: event.clientY,
                left: stage.scrollLeft, top: stage.scrollTop};
            try { stage.setPointerCapture(event.pointerId); } catch (e) {}
        });
        stage.addEventListener('pointermove', function (event) {
            if (!viewPan) return;
            event.preventDefault();
            stage.scrollLeft = Math.max(0, viewPan.left - (event.clientX - viewPan.x));
            stage.scrollTop = Math.max(0, viewPan.top - (event.clientY - viewPan.y));
        });
        stage.addEventListener('pointerup', function () { viewPan = null; });
        stage.addEventListener('pointercancel', function () { viewPan = null; });

        state.setCanvasSize = function (width, height) {
            if (!standalone) return;
            var w = Math.round(Number(width) || 0);
            var h = Math.round(Number(height) || 0);
            if (w < 50 || h < 50 || w > 5000 || h > 5000) {
                if (state.syncControls) state.syncControls();
                setStatus(_t('ann.canvas.range_err'));
                return;
            }
            var oldSize = viewSize();
            if (selectionGroup && selectionGroup.parentNode) {
                selectionGroup.parentNode.removeChild(selectionGroup);
                selectionGroup = null;
            }
            var unionX = 0, unionY = 0, unionRight = oldSize.w, unionBottom = oldSize.h;
            try {
                var contentBox = svg.getBBox();
                if (contentBox && contentBox.width > 0 && contentBox.height > 0) {
                    unionX = Math.min(unionX, contentBox.x);
                    unionY = Math.min(unionY, contentBox.y);
                    unionRight = Math.max(unionRight, contentBox.x + contentBox.width);
                    unionBottom = Math.max(unionBottom, contentBox.y + contentBox.height);
                }
            } catch (e) {}
            var unionW = Math.max(1, unionRight - unionX);
            var unionH = Math.max(1, unionBottom - unionY);
            var sx = w / unionW;
            var sy = h / unionH;
            var offsetX = -unionX * sx;
            var offsetY = -unionY * sy;
            Array.prototype.slice.call(svg.children).forEach(function (node) {
                var tag = node.nodeName.toLowerCase();
                if (tag === 'defs' || node.getAttribute('data-nm-editor-only')) return;
                scaleNodeGeometry(node, sx, sy, offsetX, offsetY);
            });
            if (state.defs) {
                Array.prototype.forEach.call(state.defs.querySelectorAll('pattern'), function (pattern) {
                    var old = pattern.getAttribute('patternTransform') || '';
                    pattern.setAttribute('patternTransform', (old ? old + ' ' : '') +
                        'scale(' + sx + ' ' + sy + ')');
                });
            }
            svg.setAttribute('viewBox', '0 0 ' + w + ' ' + h);
            svg.setAttribute('width', w);
            svg.setAttribute('height', h);
            updateBoundLines();
            syncStandaloneBackground();
            renderSelection();
            if (state.syncControls) state.syncControls();
            setStatus(_t('ann.canvas.resized', { w: w, h: h }));
        };

        state.openCanvasDialog = function () {
            if (!standalone) return;
            var old = viewSize();
            var oldW = Math.max(1, old.w);
            var oldH = Math.max(1, old.h);
            var ratio = oldW / oldH;
            var existing = editor.querySelector('.nm-canvas-size-overlay');
            if (existing && existing.parentNode) existing.parentNode.removeChild(existing);
            var canvasTitle = _t('ann.canvas.title');
            var closeText = _t('ann.common.close');
            var overlay = document.createElement('div');
            overlay.className = 'nm-zoom-overlay nm-canvas-size-overlay';
            overlay.innerHTML = '<div class="nm-zoom-dialog nm-canvas-size-dialog" role="dialog" aria-label="' + canvasTitle + '">' +
                '<div class="nm-zoom-head"><h2>' + canvasTitle + '</h2>' +
                '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
                '<p class="nm-export-desc">' + _t('ann.canvas.desc', { w: Math.round(oldW), h: Math.round(oldH) }) + '</p>' +
                '<div class="nm-canvas-size-fields">' +
                '<label>' + _t('ann.canvas.width_px') + '<input class="nm-canvas-dialog-width" type="number" min="50" max="5000" step="1" value="' + Math.round(oldW) + '"></label>' +
                '<label>' + _t('ann.canvas.height_px') + '<input class="nm-canvas-dialog-height" type="number" min="50" max="5000" step="1" value="' + Math.round(oldH) + '"></label>' +
                '<label>' + _t('ann.canvas.scale_pct') + '<input class="nm-canvas-dialog-scale" type="number" min="1" max="1000" step="1" value="100"></label>' +
                '</div>' +
                '<label class="nm-annotate-check nm-canvas-size-lock"><input type="checkbox" checked> ' + _t('ann.canvas.lock_ratio') + '</label>' +
                '<div class="nm-canvas-size-status"></div>' +
                '<div class="nm-note-actions"><button type="button" class="nm-note-cancel nm-canvas-size-cancel">' + _t('ann.common.cancel') + '</button>' +
                '<button type="button" class="nm-note-primary nm-canvas-size-apply">' + _t('ann.common.apply') + '</button></div></div>';
            editor.appendChild(overlay);
            var widthInput = overlay.querySelector('.nm-canvas-dialog-width');
            var heightInput = overlay.querySelector('.nm-canvas-dialog-height');
            var scaleInput = overlay.querySelector('.nm-canvas-dialog-scale');
            var lock = overlay.querySelector('.nm-canvas-size-lock input');
            var status = overlay.querySelector('.nm-canvas-size-status');
            function close() {
                if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
            }
            function updateScale() {
                var w = Number(widthInput.value);
                var h = Number(heightInput.value);
                if (!(w > 0) || !(h > 0)) {
                    scaleInput.value = '';
                    return;
                }
                var sx = w / oldW;
                var sy = h / oldH;
                scaleInput.value = Math.abs(sx - sy) < 0.0001 ? String(round2(sx * 100)) : '';
            }
            widthInput.addEventListener('input', function () {
                var w = Number(widthInput.value);
                if (w > 0 && lock.checked) heightInput.value = String(Math.round(w / ratio));
                updateScale();
            });
            heightInput.addEventListener('input', function () {
                var h = Number(heightInput.value);
                if (h > 0 && lock.checked) widthInput.value = String(Math.round(h * ratio));
                updateScale();
            });
            scaleInput.addEventListener('input', function () {
                var percent = Number(scaleInput.value);
                if (!(percent > 0)) return;
                widthInput.value = String(Math.round(oldW * percent / 100));
                heightInput.value = String(Math.round(oldH * percent / 100));
            });
            lock.addEventListener('change', function () {
                if (lock.checked) {
                    var w = Number(widthInput.value);
                    if (w > 0) heightInput.value = String(Math.round(w / ratio));
                }
                updateScale();
            });
            overlay.querySelector('.nm-zoom-close').addEventListener('click', close);
            overlay.querySelector('.nm-canvas-size-cancel').addEventListener('click', close);
            overlay.querySelector('.nm-canvas-size-apply').addEventListener('click', function () {
                var w = Math.round(Number(widthInput.value) || 0);
                var h = Math.round(Number(heightInput.value) || 0);
                if (w < 50 || h < 50 || w > 5000 || h > 5000) {
                    status.textContent = _t('ann.canvas.wh_range_err');
                    return;
                }
                close();
                state.setCanvasSize(w, h);
            });
            overlay.addEventListener('mousedown', function (event) {
                if (event.target === overlay) close();
            });
            overlay.addEventListener('keydown', function (event) {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    event.stopPropagation();
                    close();
                } else if (event.key === 'Enter') {
                    event.preventDefault();
                    overlay.querySelector('.nm-canvas-size-apply').click();
                }
            });
            widthInput.focus();
            widthInput.select();
        };

        state.lockSelection = function () {
            if (!state.selection.length) return;
            var selected = state.selection.slice();
            selected.forEach(function (node) {
                var index = state.shapes.indexOf(node);
                if (index >= 0) state.shapes.splice(index, 1);
                node.setAttribute('data-nm-locked', '1');
                node.setAttribute('pointer-events', 'none');
                if (node.style) node.style.pointerEvents = 'none';
                if (node.style) node.style.filter = '';
            });
            state.selection = [];
            state.selected = null;
            applySelectionFilters();
            renderSelection();
            if (state.syncControls) state.syncControls();
        };

        state.unlockAll = function () {
            var locked = Array.prototype.slice.call(svg.children).filter(function (node) {
                return node.getAttribute && node.getAttribute('data-nm-locked') === '1';
            });
            if (!locked.length) return;
            locked.forEach(function (node) {
                node.removeAttribute('data-nm-locked');
                node.removeAttribute('pointer-events');
                if (node.style) node.style.pointerEvents = '';
                prepareShape(node);
                if (state.shapes.indexOf(node) < 0) state.shapes.push(node);
            });
            state.selection = [];
            state.selected = null;
            applySelectionFilters();
            renderSelection();
            if (state.syncControls) state.syncControls();
        };

        state.cancelPen = cancelPen;
        state.finishPen = finishPen;
        state.removeLastPenPoint = removeLastPenPoint;
        state.cancelCalloutDraft = cancelCalloutDraft;


        edImg.src = standalone ? blankSvgImageSrc(initialSvg) : (img.currentSrc || img.src);
        state.standalone = standalone;
        state.getViewSize = viewSize;
        createToolbar(dialog, state);
        state.syncControls();
        editor.querySelector('.nm-annotate-close').addEventListener('click', closeEditor);

        var defs = makeSvg('defs', {});
        state.defs = defs;
        svg.appendChild(defs);

        // Pull existing annotations from the current page overlay.
        if (originalOverlay && originalOverlay.childNodes.length) {
            var box = originalOverlay.getAttribute('viewBox');
            if (box) svg.setAttribute('viewBox', box);
            for (var i = 0; i < originalOverlay.childNodes.length; i++) {
                var node = originalOverlay.childNodes[i];
                if (node.nodeName.toLowerCase() === 'defs') continue;
                var copy = node.cloneNode(true);
                if (copy.nodeType === 1) adoptShape(copy);
            }
        }

        function importSidecar(text) {
            if (state.shapes.length) return;
            var temp = makeSvg('svg', {});
            if (!importSvgChildren(temp, text)) return;
            var vb = temp.getAttribute('viewBox');
            if (vb) svg.setAttribute('viewBox', vb);
            var sourceDefs = temp.querySelector('defs');
            if (sourceDefs && state.defs) {
                for (var di = 0; di < sourceDefs.childNodes.length; di++) {
                    var dchild = sourceDefs.childNodes[di];
                    if (dchild.nodeType === 1) state.defs.appendChild(dchild.cloneNode(true));
                }
            }
            function appendLocked(node, tx, ty) {
                var copy = node.cloneNode(true);
                copy.setAttribute('data-nm-locked', '1');
                copy.setAttribute('pointer-events', 'none');
                if (tx || ty) copy.setAttribute('transform', 'translate(' + round2(tx) + ' ' + round2(ty) + ')');
                var firstShape = svg.querySelector('[data-nm-shape="1"]');
                if (firstShape) svg.insertBefore(copy, firstShape);
                else svg.appendChild(copy);
            }
            function importElement(node, tx, ty) {
                if (!node || node.nodeType !== 1) return;
                if (node.getAttribute('data-nm-locked') === '1') {
                    appendLocked(node, tx, ty);
                    return;
                }
                if (!isEditableSvgElement(node)) return;
                var tag = node.nodeName.toLowerCase();
                if (standalone && tag === 'g' && !node.getAttribute('data-nm-kind')) {
                    var translate = parseTranslateTransform(node.getAttribute('transform'));
                    if (translate.simple) {
                        var children = Array.prototype.slice.call(node.childNodes);
                        children.forEach(function (child) {
                            importElement(child, tx + translate.tx, ty + translate.ty);
                        });
                        return;
                    }
                }
                var copy = node.cloneNode(true);
                if (tx || ty) {
                    adoptShape(copy);
                    var added = state.shapes[state.shapes.length - 1];
                    if (added) moveTo(added, geometry(added), tx, ty);
                } else {
                    adoptShape(copy);
                }
            }
            Array.prototype.slice.call(temp.childNodes).forEach(function (child) {
                if (child.nodeType !== 1) return;
                if (child.nodeName.toLowerCase() === 'defs') return;
                importElement(child, 0, 0);
            });
            if (standalone) {
                if (temp.getAttribute('width')) svg.setAttribute('width', temp.getAttribute('width'));
                if (temp.getAttribute('height')) svg.setAttribute('height', temp.getAttribute('height'));
                ensureStandaloneSvgSize();
            }
            if (state.syncControls) state.syncControls();
            if (state.history) state.history.reset();
        }

        if (!state.shapes.length && standalone && initialSvg) {
            importSidecar(initialSvg);
        } else if (!state.shapes.length && info.sidecar) {
            fetch(info.sidecar, {cache: 'no-store'})
                .then(function (r) { return r.ok ? r.text() : ''; })
                .then(function (text) { if (text) importSidecar(text); })
                .catch(function () {});
        }

        function setStatus(text) { status.textContent = text || ''; }
        state.setStatus = setStatus;
        function ensureStandaloneSvgSize() {
            if (!standalone) return;
            var vb = String(svg.getAttribute('viewBox') || '').trim().split(/\s+/).map(Number);
            if (vb.length !== 4 || !vb[2] || !vb[3]) return;
            if (!svg.getAttribute('width')) svg.setAttribute('width', vb[2]);
            if (!svg.getAttribute('height')) svg.setAttribute('height', vb[3]);
        }

        function finishLoad() {
            var wasDirty = !!(state.isDirty && state.isDirty());
            var box = naturalBox(edImg, svg);
            if (!svg.getAttribute('viewBox')) svg.setAttribute('viewBox', '0 0 ' + box.w + ' ' + box.h);
            svg.setAttribute('preserveAspectRatio', 'none');
            ensureStandaloneSvgSize();
            /* viewBox/preserveAspectRatio 是图片加载后的视口初始化，不是用户修改；
               它们如果落在历史基线之后，会让“没改也提示保存”。只在用户尚未改动时
               重设基线。 */
            if (!wasDirty && state.history) state.history.reset();
        }
        if (edImg.complete) finishLoad();
        else edImg.addEventListener('load', finishLoad, {once: true});

        function point(event) {
            var r = edImg.getBoundingClientRect();
            var size = viewSize();
            return {
                x: Math.max(0, Math.min(size.w, (event.clientX - r.left) * size.w / Math.max(1, r.width))),
                y: Math.max(0, Math.min(size.h, (event.clientY - r.top) * size.h / Math.max(1, r.height)))
            };
        }

        function snapPoint(p) {
            var grid = 40;
            return {
                x: clampValue(Math.round(p.x / grid) * grid, 0, viewSize().w),
                y: clampValue(Math.round(p.y / grid) * grid, 0, viewSize().h)
            };
        }

        function inputPoint(event) {
            var p = point(event);
            return state.snapGrid ? snapPoint(p) : p;
        }

        function capturePointer(event) {
            try {
                if (svg.setPointerCapture) svg.setPointerCapture(event.pointerId);
            } catch (e) {}
        }

        function normalizeBox(a, b) {
            return {
                x1: Math.min(a.x, b.x), y1: Math.min(a.y, b.y),
                x2: Math.max(a.x, b.x), y2: Math.max(a.y, b.y)
            };
        }

        function updateMarquee(a, b) {
            var box = normalizeBox(a, b);
            state.marquee.setAttribute('x', box.x1);
            state.marquee.setAttribute('y', box.y1);
            state.marquee.setAttribute('width', Math.max(0, box.x2 - box.x1));
            state.marquee.setAttribute('height', Math.max(0, box.y2 - box.y1));
        }

        function newShape(tool, p) {
            var common = {stroke: state.color, 'stroke-width': state.width, fill: 'none'};
            if (state.dash) common['stroke-dasharray'] = (state.width * 3) + ' ' + (state.width * 2);
            if ((tool === 'rect' || tool === 'ellipse') && state.fillEnabled) {
                common.fill = state.fillColor;
                common['fill-opacity'] = state.fillOpacity / 100;
            }
            var shape = null;
            if (tool === 'rect') shape = makeSvg('rect', Object.assign({x: p.x, y: p.y, width: 0, height: 0}, common));
            else if (tool === 'ellipse') shape = makeSvg('ellipse', Object.assign({cx: p.x, cy: p.y, rx: 0, ry: 0}, common));
            else if (tool === 'arrow' || tool === 'line') {
                shape = makeSvg('line', Object.assign({x1: p.x, y1: p.y, x2: p.x, y2: p.y}, common));
                shape.setAttribute('data-nm-start-marker', state.markerStart || '');
                shape.setAttribute('data-nm-end-marker', tool === 'arrow'
                    ? (state.markerEnd || 'arrow') : (state.markerEnd || ''));
            }
            else if (tool === 'change-arrow') shape = makeChangeArrow(p);
            if (shape) {
                shape.setAttribute('data-nm-shape', '1');
                shape.style.cursor = state.tool === 'select' ? 'move' : 'crosshair';
                if (tool === 'arrow' || tool === 'line') ensureShapeMarkers(shape, state.color);
            }
            return shape;
        }

        function updateShape(shape, tool, a, b) {
            if (!shape) return;
            if (tool === 'rect') {
                shape.setAttribute('x', Math.min(a.x, b.x));
                shape.setAttribute('y', Math.min(a.y, b.y));
                shape.setAttribute('width', Math.abs(b.x - a.x));
                shape.setAttribute('height', Math.abs(b.y - a.y));
            } else if (tool === 'ellipse') {
                shape.setAttribute('cx', (a.x + b.x) / 2);
                shape.setAttribute('cy', (a.y + b.y) / 2);
                shape.setAttribute('rx', Math.abs(b.x - a.x) / 2);
                shape.setAttribute('ry', Math.abs(b.y - a.y) / 2);
            } else if (tool === 'change-arrow') {
                shape.setAttribute('data-nm-x1', round2(a.x));
                shape.setAttribute('data-nm-y1', round2(a.y));
                shape.setAttribute('data-nm-x2', round2(b.x));
                shape.setAttribute('data-nm-y2', round2(b.y));
                redrawChangeArrow(shape);
            } else {
                shape.setAttribute('x2', b.x);
                shape.setAttribute('y2', b.y);
            }
        }

        function shapeFromTarget(target) {
            while (target && target !== svg) {
                if (target.getAttribute && target.getAttribute('data-nm-locked') === '1') return null;
                if (target.getAttribute && target.getAttribute('data-nm-shape') === '1') return target;
                target = target.parentNode;
            }
            return null;
        }

        function geometry(node) {
            var kind = shapeKind(node);
            if (kind === 'group') {
                var transform = node.getAttribute('transform') || '';
                var match = transform.match(/translate\(\s*([-\d.]+)[,\s]+([-\d.]+)\s*\)/);
                return {tx: match ? Number(match[1]) || 0 : 0,
                        ty: match ? Number(match[2]) || 0 : 0};
            }
            if (kind === 'rect') return {
                x: +node.getAttribute('x') || 0, y: +node.getAttribute('y') || 0,
                w: +node.getAttribute('width') || 0, h: +node.getAttribute('height') || 0
            };
            if (kind === 'ellipse') return {
                cx: +node.getAttribute('cx') || 0, cy: +node.getAttribute('cy') || 0,
                rx: +node.getAttribute('rx') || 0, ry: +node.getAttribute('ry') || 0
            };
            if (kind === 'line') return {
                x1: +node.getAttribute('x1') || 0, y1: +node.getAttribute('y1') || 0,
                x2: +node.getAttribute('x2') || 0, y2: +node.getAttribute('y2') || 0
            };
            if (kind === 'text') return {x: +node.getAttribute('x') || 0, y: +node.getAttribute('y') || 0};
            if (kind === 'polyline') return {
                points: polylinePoints(node).map(function (p) { return {x: p.x, y: p.y}; })
            };
            if (kind === 'bezier') return {
                nodes: bezierNodes(node).map(function (n) {
                    return {x: n.x, y: n.y, ix: n.ix, iy: n.iy, ox: n.ox, oy: n.oy};
                })
            };
            if (kind === 'callout') {
                var info = calloutInfo(node);
                return {
                    x: info.x, y: info.y, w: info.w, h: info.h,
                    tx: info.tx, ty: info.ty, text: info.text
                };
            }
            if (kind === 'class' || kind === 'interface') {
                var classBox = classInfo(node);
                return {x: classBox.x, y: classBox.y, w: classBox.w, h: classBox.h};
            }
            if (kind === 'uml-interface') {
                var iface = interfaceInfo(node);
                return {x: iface.x, y: iface.y, size: iface.size};
            }
            if (kind === 'change-arrow') {
                var ca = changeArrowInfo(node);
                return {x1: ca.x1, y1: ca.y1, x2: ca.x2, y2: ca.y2,
                    bend: ca.bend, thickness: ca.thickness, mid: ca.mid};
            }
            return {};
        }

        function applyShapeRotation(node) {
            if (!node) return;
            var angle = shapeRotation(node);
            var kind = shapeKind(node);
            var box = null;
            try { box = node.getBBox(); } catch (e) { box = null; }
            var cx = box ? box.x + box.width / 2 : 0;
            var cy = box ? box.y + box.height / 2 : 0;
            if (kind === 'group') {
                var group = geometry(node);
                var transform = 'translate(' + round2(group.tx || 0) + ' ' +
                    round2(group.ty || 0) + ')';
                if (angle && box) {
                    transform += ' rotate(' + round2(angle) + ' ' + round2(cx) + ' ' + round2(cy) + ')';
                }
                node.setAttribute('transform', transform);
                return;
            }
            if (angle && box && (box.width || box.height)) {
                node.setAttribute('transform', 'rotate(' + round2(angle) + ' ' +
                    round2(cx) + ' ' + round2(cy) + ')');
            } else {
                node.removeAttribute('transform');
            }
        }

        function moveTo(node, orig, dx, dy) {
            var kind = shapeKind(node);
            if (kind === 'group') {
                var group = geometry(node);
                var groupAngle = shapeRotation(node);
                var groupBox = null;
                try { groupBox = node.getBBox(); } catch (e) { groupBox = null; }
                var transform = 'translate(' +
                    round2((orig.tx || 0) + dx) + ' ' + round2((orig.ty || 0) + dy) + ')';
                if (groupAngle && groupBox) {
                    transform += ' rotate(' + round2(groupAngle) + ' ' +
                        round2(groupBox.x + groupBox.width / 2) + ' ' +
                        round2(groupBox.y + groupBox.height / 2) + ')';
                }
                node.setAttribute('transform', transform);
                return;
            }
            if (kind === 'rect' || kind === 'text') {
                node.setAttribute('x', Math.max(0, orig.x + dx));
                node.setAttribute('y', Math.max(0, orig.y + dy));
                if (kind === 'text') redrawText(node);
            } else if (kind === 'ellipse') {
                node.setAttribute('cx', Math.max(0, orig.cx + dx));
                node.setAttribute('cy', Math.max(0, orig.cy + dy));
            } else if (kind === 'line') {
                node.setAttribute('x1', orig.x1 + dx);
                node.setAttribute('y1', orig.y1 + dy);
                node.setAttribute('x2', orig.x2 + dx);
                node.setAttribute('y2', orig.y2 + dy);
            } else if (kind === 'polyline') {
                var points = (orig.points || []).map(function (p) {
                    return {
                        x: clampValue(p.x + dx, 0, viewSize().w),
                        y: clampValue(p.y + dy, 0, viewSize().h)
                    };
                });
                setPolylinePoints(node, points);
            } else if (kind === 'bezier') {
                var nodes = (orig.nodes || []).map(function (n) {
                    return {
                        x: n.x + dx, y: n.y + dy,
                        ix: n.ix + dx, iy: n.iy + dy,
                        ox: n.ox + dx, oy: n.oy + dy
                    };
                });
                setBezierNodes(node, nodes);
            } else if (kind === 'callout') {
                var info = calloutInfo(node);
                var size = viewSize();
                info.x = clampValue(orig.x + dx, 0, Math.max(0, size.w - info.w));
                info.y = clampValue(orig.y + dy, 0, Math.max(0, size.h - info.h));
                setCalloutInfo(node, info);
                redrawCallout(node, {fit: false});
            } else if (kind === 'class' || kind === 'interface') {
                var classBox = classInfo(node);
                var classSize = viewSize();
                classBox.x = clampValue(orig.x + dx, 0, Math.max(0, classSize.w - classBox.w));
                classBox.y = clampValue(orig.y + dy, 0, Math.max(0, classSize.h - classBox.h));
                setClassInfo(node, classBox);
                redrawClass(node);
            } else if (kind === 'uml-interface') {
                var iface = interfaceInfo(node);
                var ifaceSize = viewSize();
                iface.x = clampValue(orig.x + dx, 0, ifaceSize.w);
                iface.y = clampValue(orig.y + dy, 0, ifaceSize.h);
                setInterfaceInfo(node, iface);
                redrawInterface(node);
            } else if (kind === 'change-arrow') {
                var ca = changeArrowInfo(node);
                var caSize = viewSize();
                ca.x1 = clampValue(orig.x1 + dx, 0, caSize.w);
                ca.y1 = clampValue(orig.y1 + dy, 0, caSize.h);
                ca.x2 = clampValue(orig.x2 + dx, 0, caSize.w);
                ca.y2 = clampValue(orig.y2 + dy, 0, caSize.h);
                if (orig.mid) {
                    ca.mid = {x: clampValue(orig.mid.x + dx, 0, caSize.w),
                        y: clampValue(orig.mid.y + dy, 0, caSize.h)};
                }
                setChangeArrowInfo(node, ca);
                redrawChangeArrow(node);
            }
            applyShapeRotation(node);
        }

        function distanceToSegment(p, a, b) {
            var vx = b.x - a.x;
            var vy = b.y - a.y;
            var wx = p.x - a.x;
            var wy = p.y - a.y;
            var len2 = vx * vx + vy * vy;
            var t = len2 ? Math.max(0, Math.min(1, (wx * vx + wy * vy) / len2)) : 0;
            var dx = p.x - (a.x + t * vx);
            var dy = p.y - (a.y + t * vy);
            return Math.sqrt(dx * dx + dy * dy);
        }

        function nearestStroke(p, tolerance) {
            var best = null;
            var bestDist = tolerance;
            state.shapes.forEach(function (node) {
                var kind = shapeKind(node);
                if (kind === 'line') {
                    var a = {x: +node.getAttribute('x1') || 0, y: +node.getAttribute('y1') || 0};
                    var b = {x: +node.getAttribute('x2') || 0, y: +node.getAttribute('y2') || 0};
                    var dist = distanceToSegment(p, a, b);
                    if (dist <= bestDist) { best = node; bestDist = dist; }
                    return;
                }
                if (kind === 'polyline') {
                    var pts = polylinePoints(node);
                    for (var i = 1; i < pts.length; i++) {
                        var d = distanceToSegment(p, pts[i - 1], pts[i]);
                        if (d <= bestDist) { best = node; bestDist = d; }
                    }
                    if (node.getAttribute('data-nm-closed') === '1' && pts.length > 2) {
                        var closeD = distanceToSegment(p, pts[pts.length - 1], pts[0]);
                        if (closeD <= bestDist) { best = node; bestDist = closeD; }
                    }
                    return;
                }
                if (kind === 'bezier' || kind === 'path') {
                    if (typeof node.getTotalLength !== 'function') return;
                    var len;
                    try { len = node.getTotalLength(); } catch (e) { return; }
                    if (!len) return;
                    var steps = Math.max(8, Math.min(80, Math.round(len / 12)));
                    var prev = node.getPointAtLength(0);
                    for (var j = 1; j <= steps; j++) {
                        var cur = node.getPointAtLength(len * j / steps);
                        var dd = distanceToSegment(p, {x: prev.x, y: prev.y}, {x: cur.x, y: cur.y});
                        if (dd <= bestDist) { best = node; bestDist = dd; }
                        prev = cur;
                    }
                }
            });
            return best;
        }

        function resizeTo(node, p) {
            var kind = shapeKind(node);
            var part = state.resizePart;
            if (kind === 'class' || kind === 'interface') {
                var original = state.original || classInfo(node);
                var minW = 120;
                var minH = 80;
                var left0 = original.x;
                var top0 = original.y;
                var right0 = left0 + original.w;
                var bottom0 = top0 + original.h;
                var left = left0, top = top0, right = right0, bottom = bottom0;
                if (part.indexOf('w') >= 0) left = Math.min(p.x, right0 - minW);
                if (part.indexOf('e') >= 0) right = Math.max(p.x, left0 + minW);
                if (part.indexOf('n') >= 0) top = Math.min(p.y, bottom0 - minH);
                if (part.indexOf('s') >= 0) bottom = Math.max(p.y, top0 + minH);
                var classInfoNow = classInfo(node);
                classInfoNow.x = left;
                classInfoNow.y = top;
                classInfoNow.w = Math.max(minW, right - left);
                classInfoNow.h = Math.max(minH, bottom - top);
                setClassInfo(node, classInfoNow);
                redrawClass(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'callout' && part === 'target') {
                var cinfo = calloutInfo(node);
                cinfo.tx = p.x;
                cinfo.ty = p.y;
                setCalloutInfo(node, cinfo);
                redrawCallout(node, {fit: false});
                applyShapeRotation(node);
                return;
            }
            if (kind === 'change-arrow') {
                var ca = changeArrowInfo(node);
                if (part === 'mid') {
                    ca.mid = {x: p.x, y: p.y};
                    ca.bend = changeArrowBendFromMid(ca);
                } else if (part === 'start') {
                    ca.x1 = p.x;
                    ca.y1 = p.y;
                } else {
                    ca.x2 = p.x;
                    ca.y2 = p.y;
                }
                setChangeArrowInfo(node, ca);
                redrawChangeArrow(node);
                applyShapeRotation(node);
                return;
            }
            if (kind === 'line') {
                if (part === 'start') {
                    node.setAttribute('x1', p.x);
                    node.setAttribute('y1', p.y);
                } else {
                    node.setAttribute('x2', p.x);
                    node.setAttribute('y2', p.y);
                }
                applyShapeRotation(node);
                return;
            }
            if (kind === 'text') {
                var orig = state.original || {};
                var left0 = numberOr(orig.x, numberOr(node.getAttribute('x'), 0));
                var width0 = Math.max(20, numberOr(orig.width,
                    numberOr(node.getAttribute('data-nm-w'), 20)));
                var right0 = left0 + width0;
                var newWidth = width0;
                if (part.indexOf('w') >= 0) {
                    newWidth = Math.max(20, Math.min(4000, right0 - p.x));
                    node.setAttribute('x', round2(Math.max(0, right0 - newWidth)));
                } else {
                    newWidth = Math.max(20, Math.min(4000, p.x - left0));
                }
                node.setAttribute('data-nm-w', round2(newWidth));
                redrawText(node);
                applyShapeRotation(node);
                return;
            }
            if (kind !== 'rect' && kind !== 'ellipse' && kind !== 'callout') return;
            var o = state.original;
            if (!o) {
                if (kind === 'rect') o = geometry(node);
                else if (kind === 'ellipse') {
                    var e = geometry(node);
                    o = {x: e.cx - e.rx, y: e.cy - e.ry, w: e.rx * 2, h: e.ry * 2};
                } else {
                    o = calloutInfo(node);
                }
            }
            var minW = kind === 'callout' ? 100 : 5;
            var minH = kind === 'callout' ? 50 : 5;
            var left0 = kind === 'ellipse' ? o.cx - o.rx : o.x;
            var top0 = kind === 'ellipse' ? o.cy - o.ry : o.y;
            var w0 = kind === 'ellipse' ? o.rx * 2 : (o.w != null ? o.w : 0);
            var h0 = kind === 'ellipse' ? o.ry * 2 : (o.h != null ? o.h : 0);
            var right0 = left0 + w0;
            var bottom0 = top0 + h0;
            var left = left0, top = top0, right = right0, bottom = bottom0;
            if (part.indexOf('w') >= 0) left = Math.min(p.x, right0 - minW);
            if (part.indexOf('e') >= 0) right = Math.max(p.x, left0 + minW);
            if (part.indexOf('n') >= 0) top = Math.min(p.y, bottom0 - minH);
            if (part.indexOf('s') >= 0) bottom = Math.max(p.y, top0 + minH);
            var w = Math.max(minW, right - left);
            var h = Math.max(minH, bottom - top);
            if (kind === 'rect') {
                node.setAttribute('x', left);
                node.setAttribute('y', top);
                node.setAttribute('width', w);
                node.setAttribute('height', h);
            } else if (kind === 'ellipse') {
                node.setAttribute('cx', left + w / 2);
                node.setAttribute('cy', top + h / 2);
                node.setAttribute('rx', w / 2);
                node.setAttribute('ry', h / 2);
            } else {
                var info = calloutInfo(node);
                info.x = left;
                info.y = top;
                info.w = w;
                info.h = h;
                setCalloutInfo(node, info);
                redrawCallout(node, {fit: false});
            }
            applyShapeRotation(node);
        }

        svg.addEventListener('pointerdown', function (event) {
            if (event.button !== 0) return;
            var target = event.target;
            if (target.getAttribute && target.getAttribute('data-nm-rotate')) {
                if (!state.selection.length) return;
                event.preventDefault();
                var rp = point(event);
                var multiple = state.selection.length > 1;
                var rbox = multiple ? selectionBox() : rotationBox(state.selected);
                if (!rbox) return;
                state.mode = 'rotate';
                state.start = rp;
                state.rotateMulti = multiple;
                state.rotateLast = 0;
                state.rotateOriginal = multiple ? 0 : shapeRotation(state.selected);
                state.rotateCenter = {x: rbox.x + rbox.width / 2, y: rbox.y + rbox.height / 2};
                state.rotateStartAngle = Math.atan2(rp.y - state.rotateCenter.y, rp.x - state.rotateCenter.x);
                capturePointer(event);
                return;
            }
            var nodePart = target.hasAttribute && target.hasAttribute('data-nm-node')
                ? target.getAttribute('data-nm-node') : null;
            var controlPart = target.hasAttribute && target.hasAttribute('data-nm-handle')
                ? target.getAttribute('data-nm-handle') : null;
            if (nodePart !== null || controlPart !== null) {
                if (!state.selected) return;
                event.preventDefault();
                state.mode = 'node';
                state.nodeIndex = parseInt(nodePart !== null ? nodePart : String(controlPart).split(':')[0], 10);
                state.nodeHandle = controlPart ? String(controlPart).split(':')[1] : 'anchor';
                state.start = point(event);
                state.original = geometry(state.selected);
                capturePointer(event);
                return;
            }
            var multiPart = target.getAttribute && target.getAttribute('data-nm-multi-resize');
            if (multiPart) {
                if (state.selection.length < 2) return;
                event.preventDefault();
                var mp = point(event);
                var mbox = selectionBox();
                if (!mbox) return;
                state.mode = 'multi-resize';
                state.multiCenter = {x: mbox.x + mbox.width / 2, y: mbox.y + mbox.height / 2};
                state.multiStartDist = Math.max(1, Math.hypot(mp.x - state.multiCenter.x,
                    mp.y - state.multiCenter.y));
                state.multiLastScale = 1;
                capturePointer(event);
                return;
            }
            var resizePart = target.getAttribute && target.getAttribute('data-nm-resize');
            if (resizePart) {
                if (!state.selected) return;
                event.preventDefault();
                state.mode = 'resize';
                state.resizePart = resizePart;
                state.start = point(event);
                var selectedKind = shapeKind(state.selected);
                if (selectedKind === 'text') {
                    state.original = {
                        box: state.selected.getBBox(),
                        x: numberOr(state.selected.getAttribute('x'), 0),
                        width: Math.max(20, numberOr(state.selected.getAttribute('data-nm-w'), 20))
                    };
                } else {
                    state.original = geometry(state.selected);
                }
                capturePointer(event);
                return;
            }
            if (state.tool === 'select') {
                var hit = shapeFromTarget(target);
                var selectPoint = point(event);
                if (!hit) {
                    var imageRect = edImg.getBoundingClientRect();
                    var tolerance = 24 * viewSize().w / Math.max(1, imageRect.width);
                    hit = nearestStroke(selectPoint, tolerance);
                }
                var shift = event.shiftKey || event.metaKey || event.ctrlKey;
                if (hit) {
                    event.preventDefault();
                    if (shift) {
                        selectShape(hit, true);
                        return;
                    }
                    if (state.selection.indexOf(hit) < 0) {
                        selectShape(hit, false);
                    }
                    state.mode = 'move';
                    state.start = state.snapGrid ? snapPoint(selectPoint) : selectPoint;
                    state.moveOriginals = state.selection.map(function (n) {
                        return {node: n, geom: geometry(n)};
                    });
                    capturePointer(event);
                    return;
                }
                event.preventDefault();
                state.mode = 'marquee';
                state.marqueeAdd = shift;
                state.marqueeStart = selectPoint;
                state.start = selectPoint;
                state.marquee = makeSvg('rect', {
                    x: selectPoint.x, y: selectPoint.y, width: 0, height: 0,
                    fill: 'rgba(30,136,229,.10)', stroke: '#1565c0',
                    'stroke-width': 1.5, 'stroke-dasharray': '4 3',
                    'pointer-events': 'none', 'data-nm-editor-only': '1'
                });
                svg.appendChild(state.marquee);
                capturePointer(event);
                return;
            }
            if (state.tool === 'callout') {
                event.preventDefault();
                if (state.calloutPrompt) return;
                var targetPoint = inputPoint(event);
                var size = viewSize();
                var cw = Math.min(280, Math.max(140, size.w * 0.32));
                var ch = Math.min(150, Math.max(90, size.h * 0.18));
                var draft = makeCallout(targetPoint, targetPoint, cw, ch, _t('ann.shape.text'));
                draft.setAttribute('data-nm-editor-only', '1');
                draft.style.pointerEvents = 'none';
                svg.appendChild(draft);
                state.calloutDraft = {group: draft, target: targetPoint};
                state.start = targetPoint;
                capturePointer(event);
                setStatus(_t('ann.status.callout_release_hint'));
                return;
            }
            if (state.tool === 'line' || state.tool === 'polyline' || state.tool === 'bezier') {
                event.preventDefault();
                var penPoint = inputPoint(event);
                var penKind = state.tool === 'line'
                    ? (state.lineCurve ? 'bezier' : 'polyline') : state.tool;
                var pen = state.pen;
                if (pen && pen.kind === penKind) {
                    var count = pen.kind === 'polyline' ? pen.points.length : pen.nodes.length;
                    var first = pen.kind === 'polyline' ? pen.points[0] : pen.nodes[0];
                    if (count >= 1 && first) {
                        var cdx = penPoint.x - first.x;
                        var cdy = penPoint.y - first.y;
                        var closeTolerance = 14 * screenScale();
                        if (cdx * cdx + cdy * cdy <= closeTolerance * closeTolerance) {
                            if (count >= 3) {
                                pen.closed = true;
                                finishPen();
                            } else {
                                setStatus(_t('ann.status.min_3_pts'));
                            }
                            return;
                        }
                    }
                }
                startPen(penKind, penPoint);
                capturePointer(event);
                return;
            }
            if (state.tool === 'text') {
                event.preventDefault();
                if (state.inlineText) return;
                var tp = inputPoint(event);
                startInlineText({
                    kind: 'text',
                    point: tp,
                    color: state.color,
                    size: state.fontSize
                });
                return;
            }
            if (state.tool === 'interface') {
                event.preventDefault();
                var ifacePoint = inputPoint(event);
                var iface = makeInterfaceNode('provider', ifacePoint.x, ifacePoint.y);
                svg.appendChild(iface);
                state.shapes.push(iface);
                activateSelect();
                selectShape(iface, false);
                if (state.history) state.history.commit();
                return;
            }
            if (state.tool === 'class') {
                event.preventDefault();
                var cp = inputPoint(event);
                var size = viewSize();
                var w = 200;
                var h = 140;
                var x = clampValue(cp.x - w / 2, 0, Math.max(0, size.w - w));
                var y = clampValue(cp.y - h / 2, 0, Math.max(0, size.h - h));
                var cls = makeClassNode('class', x, y, w, h);
                svg.appendChild(cls);
                state.shapes.push(cls);
                activateSelect();
                selectShape(cls, false);
                if (state.history) state.history.commit();
                openClassDialog(cls);
                return;
            }
            event.preventDefault();
            deselect();
            var p = inputPoint(event);
            var shape = newShape(state.tool, p);
            if (!shape) return;
            shape.style.pointerEvents = 'none';
            svg.appendChild(shape);
            state.drawing = shape;
            state.start = p;
            capturePointer(event);
        });

        svg.addEventListener('pointermove', function (event) {
            if (state.mode === 'rotate' && state.selection.length) {
                event.preventDefault();
                var rp = point(event);
                var angle = Math.atan2(rp.y - state.rotateCenter.y, rp.x - state.rotateCenter.x);
                var delta = (angle - state.rotateStartAngle) * 180 / Math.PI;
                if (state.rotateMulti) {
                    rotateSelectionBy(delta - (state.rotateLast || 0));
                    state.rotateLast = delta;
                } else {
                    state.setRotation(state.rotateOriginal + delta);
                }
                return;
            }
            if (state.calloutDraft) {
                event.preventDefault();
                var cp = inputPoint(event);
                var cinfo = calloutInfo(state.calloutDraft.group);
                var vs = viewSize();
                cinfo.x = clampValue(cp.x - cinfo.w / 2, 0, Math.max(0, vs.w - cinfo.w));
                cinfo.y = clampValue(cp.y - cinfo.h / 2, 0, Math.max(0, vs.h - cinfo.h));
                setCalloutInfo(state.calloutDraft.group, cinfo);
                redrawCallout(state.calloutDraft.group, {fit: false});
                return;
            }
            if (state.mode === 'node' && state.selected) {
                event.preventDefault();
                updateNodeDrag(state.selected, point(event));
                renderSelection();
                return;
            }
            if (state.pen) {
                event.preventDefault();
                var penPoint = inputPoint(event);
                updatePenDrag(penPoint);
                updatePenPreview(penPoint);
                return;
            }
            if (state.mode === 'move' && state.moveOriginals.length) {
                event.preventDefault();
                var p = inputPoint(event);
                state.moveOriginals.forEach(function (item) {
                    moveTo(item.node, item.geom, p.x - state.start.x, p.y - state.start.y);
                });
                updateBoundLines(state.moveOriginals.map(function (item) { return item.node; }));
                renderSelection();
                return;
            }
            if (state.mode === 'marquee' && state.marquee) {
                event.preventDefault();
                var mp = point(event);
                updateMarquee(state.marqueeStart, mp);
                return;
            }
            if (state.mode === 'multi-resize' && state.selection.length > 1) {
                event.preventDefault();
                var mrp = point(event);
                var mdist = Math.hypot(mrp.x - state.multiCenter.x, mrp.y - state.multiCenter.y);
                var mratio = clampValue(mdist / Math.max(1, state.multiStartDist), 0.05, 20);
                var mstep = mratio / (state.multiLastScale || 1);
                state.multiLastScale = mratio;
                scaleSelectionBy(mstep);
                renderSelection();
                return;
            }
            if (state.mode === 'resize' && state.selected) {
                event.preventDefault();
                resizeTo(state.selected, inputPoint(event));
                updateBoundLines([state.selected]);
                renderSelection();
                return;
            }
            if (!state.drawing) return;
            event.preventDefault();
            updateShape(state.drawing, state.tool, state.start, inputPoint(event));
        });

        svg.addEventListener('pointerup', function (event) {
            if (state.calloutDraft) {
                event.preventDefault();
                finalizeCallout(event);
                return;
            }
            if (state.pen) {
                event.preventDefault();
                finalizePenDrag(inputPoint(event));
                return;
            }
            if (state.mode === 'rotate') {
                state.mode = null;
                state.start = null;
                state.rotateCenter = null;
                state.rotateStartAngle = null;
                state.rotateOriginal = null;
                state.rotateMulti = false;
                state.rotateLast = 0;
                if (state.history) state.history.commit();
                renderSelection();
                return;
            }
            if (state.mode === 'multi-resize') {
                state.mode = null;
                state.multiCenter = null;
                state.multiStartDist = null;
                state.multiLastScale = 1;
                if (state.history) state.history.commit();
                renderSelection();
                return;
            }
            if (state.mode === 'node') {
                state.mode = null;
                state.nodeIndex = null;
                state.nodeHandle = null;
                state.original = null;
                state.start = null;
                renderSelection();
                return;
            }
            if (state.mode === 'marquee') {
                var endPoint = point(event);
                var startPoint = state.marqueeStart || endPoint;
                var box = normalizeBox(startPoint, endPoint);
                if (state.marquee.parentNode) state.marquee.parentNode.removeChild(state.marquee);
                var hits = state.shapes.filter(function (node) {
                    var b;
                    try { b = node.getBBox(); } catch (e) { return false; }
                    var nx1 = b.x, ny1 = b.y;
                    var nx2 = b.x + b.width, ny2 = b.y + b.height;
                    return nx1 <= box.x2 && nx2 >= box.x1 && ny1 <= box.y2 && ny2 >= box.y1;
                });
                state.mode = null;
                state.marquee = null;
                state.marqueeStart = null;
                state.start = null;
                if (hits.length) selectShapes(hits, state.marqueeAdd);
                else if (!state.marqueeAdd) deselect();
                state.marqueeAdd = false;
                return;
            }
            if (state.mode === 'move' || state.mode === 'resize') {
                if (state.mode === 'resize' && state.selected &&
                    shapeKind(state.selected) === 'callout') {
                    redrawCallout(state.selected);
                }
                state.mode = null;
                state.resizePart = null;
                state.start = null;
                state.original = null;
                state.moveOriginals = [];
                renderSelection();
                return;
            }
            if (!state.drawing) return;
            updateShape(state.drawing, state.tool, state.start, inputPoint(event));
            var shape = state.drawing;
            state.drawing = null;
            state.start = null;
            if (state.tool === 'rect' || state.tool === 'ellipse') {
                var w = parseFloat(shape.getAttribute('width') || shape.getAttribute('rx') || '0');
                var h = parseFloat(shape.getAttribute('height') || shape.getAttribute('ry') || '0');
                if (w < 2 || h < 2) {
                    shape.parentNode.removeChild(shape);
                    return;
                }
            }
            if (state.tool === 'change-arrow') {
                var ca = changeArrowInfo(shape);
                var clen = Math.sqrt((ca.x2 - ca.x1) * (ca.x2 - ca.x1) + (ca.y2 - ca.y1) * (ca.y2 - ca.y1));
                if (clen < 8) {
                    shape.parentNode.removeChild(shape);
                    return;
                }
            }
            state.shapes.push(shape);
            activateSelect();
            selectShape(shape, false);
        });

        svg.addEventListener('pointerleave', function () {
            if (state.pen) hidePenPreview();
        });

        svg.addEventListener('dblclick', function (event) {
            if (state.pen) {
                event.preventDefault();
                var pen = state.pen;
                if (pen.kind === 'polyline') {
                    while (pen.points.length > 1 &&
                           Math.abs(pen.points[pen.points.length - 1].x - pen.points[pen.points.length - 2].x) < 8 &&
                           Math.abs(pen.points[pen.points.length - 1].y - pen.points[pen.points.length - 2].y) < 8) {
                        pen.points.pop();
                    }
                    setPolylinePoints(pen.node, pen.points);
                } else {
                    while (pen.nodes.length > 1 &&
                           Math.abs(pen.nodes[pen.nodes.length - 1].x - pen.nodes[pen.nodes.length - 2].x) < 8 &&
                           Math.abs(pen.nodes[pen.nodes.length - 1].y - pen.nodes[pen.nodes.length - 2].y) < 8) {
                        pen.nodes.pop();
                    }
                    setBezierNodes(pen.node, pen.nodes);
                }
                finishPen();
                return;
            }
            var hit = shapeFromTarget(event.target);
            if (!hit) return;
            var kind = shapeKind(hit);
            if (kind !== 'text' && kind !== 'callout' && kind !== 'class' && kind !== 'interface') return;
            event.preventDefault();
            editNodeText(hit);
            activateSelect();
            selectShape(hit);
        });
        function serializedSvg() {
            var serializer = svg.cloneNode(true);
            serializer.querySelectorAll('[data-nm-editor-only]').forEach(function (n) {
                if (n.parentNode) n.parentNode.removeChild(n);
            });
            cleanSvgStyles(serializer);
            return serializer.outerHTML;
        }

        function restoreDocument(snapshot) {
            if (!snapshot) return;
            if (state.pen && state.cancelPen) state.cancelPen();
            if (state.calloutDraft || state.calloutPrompt) {
                if (state.cancelCalloutDraft) state.cancelCalloutDraft();
            }
            state.textPrompt = false;
            state.setTool('select');
            if (state.syncToolButtons) state.syncToolButtons('select');
            if (!importSvgChildren(svg, snapshot.svg)) return;
            var defs = svg.querySelector('defs');
            if (!defs) {
                defs = makeSvg('defs', {});
                svg.insertBefore(defs, svg.firstChild);
            }
            state.defs = defs;
            ensureStandaloneSvgSize();
            state.shapes = [];
            Array.prototype.slice.call(svg.childNodes).forEach(function (node) {
                if (node.nodeType !== 1) return;
                if (node.nodeName.toLowerCase() === 'defs') return;
                if (node.getAttribute('data-nm-editor-only')) return;
                if (!isEditableSvgElement(node)) return;
                if (!prepareShape(node)) return;
                state.shapes.push(node);
            });
            var byId = {};
            state.shapes.forEach(function (node) {
                var id = node.getAttribute('data-nm-id');
                if (id) byId[id] = node;
            });
            state.selection = (snapshot.selection || []).map(function (id) {
                return byId[id];
            }).filter(Boolean);
            state.selected = state.selection[state.selection.length - 1] || null;
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            renderSelection();
            syncStandaloneBackground();
        }

        function snapshotDocument() {
            state.shapes.forEach(ensureShapeId);
            return {
                svg: serializedSvg(),
                selection: state.selection.map(ensureShapeId)
            };
        }

        var history = {
            entries: [],
            index: -1,
            suppress: false,
            limit: 80,
            same: function (a, b) {
                return !!a && !!b && a.svg === b.svg &&
                    (a.selection || []).join('\n') === (b.selection || []).join('\n');
            },
            reset: function () {
                if (this.suppress) return;
                this.entries = [snapshotDocument()];
                this.index = 0;
                state.savedSvg = this.entries[0].svg;
                this.update();
            },
            commit: function () {
                if (this.suppress) return;
                var snapshot = snapshotDocument();
                if (this.index >= 0 && this.same(this.entries[this.index], snapshot)) return;
                this.entries = this.entries.slice(0, this.index + 1);
                this.entries.push(snapshot);
                if (this.entries.length > this.limit) this.entries.shift();
                this.index = this.entries.length - 1;
                this.update();
            },
            undo: function () {
                if (this.index <= 0) return;
                this.suppress = true;
                this.index -= 1;
                restoreDocument(this.entries[this.index]);
                this.suppress = false;
                this.update();
            },
            redo: function () {
                if (this.index < 0 || this.index >= this.entries.length - 1) return;
                this.suppress = true;
                this.index += 1;
                restoreDocument(this.entries[this.index]);
                this.suppress = false;
                this.update();
            },
            update: function () {
                if (state.undoButton) state.undoButton.disabled = this.index <= 0;
                if (state.redoButton) state.redoButton.disabled =
                    this.index < 0 || this.index >= this.entries.length - 1;
            }
        };
        state.history = history;
        state.undo = function () { history.undo(); };
        state.redo = function () { history.redo(); };
        state.allowClose = false;
        state.isDirty = function () {
            return !!state.savedSvg && serializedSvg() !== state.savedSvg;
        };
        state.setRotation = function (angle) {
            var value = Number(angle) || 0;
            state.selection.forEach(function (node) {
                if (value) node.setAttribute('data-nm-rotation', String(round2(value)));
                else node.removeAttribute('data-nm-rotation');
                applyShapeRotation(node);
            });
            renderSelection();
            if (state.syncControls) state.syncControls();
            updateBoundLines(state.selection);
        };

        function copySelection() {
            if (!state.selection.length) return;
            state.clipboard = state.selection.map(function (node) {
                var copy = node.cloneNode(true);
                copy.removeAttribute('data-nm-id');
                cleanSvgStyles(copy);
                return copy.outerHTML;
            });
            if (state.setStatus) state.setStatus('');
        }
        function pasteSelection() {
            if (!state.clipboard.length) return;
            var copies = [];
            var parser = new DOMParser();
            state.clipboard.forEach(function (markup) {
                var doc = parser.parseFromString(
                    '<svg xmlns="http://www.w3.org/2000/svg">' + markup + '</svg>',
                    'image/svg+xml'
                );
                var node = doc.documentElement && doc.documentElement.firstElementChild;
                if (!node || node.nodeType !== 1) return;
                var copy = document.importNode(node, true);
                copy.removeAttribute('data-nm-id');
                var g = geometry(copy);
                moveTo(copy, g, 16, 16);
                adoptShape(copy);
                copies.push(copy);
            });
            if (!copies.length) return;
            state.selection = copies;
            state.selected = copies[copies.length - 1] || null;
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            renderSelection();
        }
        state.copySelection = copySelection;
        state.cutSelection = function () {
            copySelection();
            state.deleteSelected();
        };
        state.pasteSelection = pasteSelection;

        function alignSelection(mode) {
            if (state.selection.length < 2) return;
            var items = [];
            var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
            state.selection.forEach(function (node) {
                var box;
                try { box = node.getBBox(); } catch (e) { box = null; }
                if (!box) return;
                var item = {node: node, box: box};
                items.push(item);
                minX = Math.min(minX, box.x);
                minY = Math.min(minY, box.y);
                maxX = Math.max(maxX, box.x + box.width);
                maxY = Math.max(maxY, box.y + box.height);
            });
            if (items.length < 2) return;
            var centerX = (minX + maxX) / 2;
            var centerY = (minY + maxY) / 2;
            items.forEach(function (item) {
                var dx = 0, dy = 0;
                if (mode === 'left') dx = minX - item.box.x;
                else if (mode === 'right') dx = maxX - (item.box.x + item.box.width);
                else if (mode === 'hcenter') dx = centerX - (item.box.x + item.box.width / 2);
                else if (mode === 'top') dy = minY - item.box.y;
                else if (mode === 'bottom') dy = maxY - (item.box.y + item.box.height);
                else if (mode === 'vcenter') dy = centerY - (item.box.y + item.box.height / 2);
                if (dx || dy) moveTo(item.node, geometry(item.node), dx, dy);
            });
            renderSelection();
            if (state.syncControls) state.syncControls();
        }
        state.alignSelection = alignSelection;

        state.groupSelection = function () {
            if (state.selection.length < 2) return;
            var group = makeSvg('g', {
                'data-nm-shape': '1',
                'data-nm-kind': 'group'
            });
            ensureShapeId(group);
            var selected = state.selection.slice();
            selected.forEach(function (node) {
                var index = state.shapes.indexOf(node);
                if (index >= 0) state.shapes.splice(index, 1);
                if (node.parentNode) node.parentNode.removeChild(node);
                node.setAttribute('data-nm-shape', '0');
                group.appendChild(node);
            });
            svg.appendChild(group);
            state.shapes.push(group);
            state.selection = [group];
            state.selected = group;
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            renderSelection();
        };

        state.ungroupSelection = function () {
            if (state.selection.length !== 1 || !state.selected ||
                shapeKind(state.selected) !== 'group') return;
            var group = state.selected;
            var groupGeom = geometry(group);
            var children = Array.prototype.slice.call(group.children || []).filter(function (node) {
                return node.nodeType === 1;
            });
            var index = state.shapes.indexOf(group);
            if (index >= 0) state.shapes.splice(index, 1);
            if (group.parentNode) group.parentNode.removeChild(group);
            children.forEach(function (child) {
                if (child.getAttribute('data-nm-editor-only')) return;
                if (groupGeom.tx || groupGeom.ty) {
                    moveTo(child, geometry(child), groupGeom.tx || 0, groupGeom.ty || 0);
                }
                child.setAttribute('data-nm-shape', '1');
                svg.appendChild(child);
                state.shapes.push(child);
            });
            state.selection = state.shapes.filter(function (node) {
                return children.indexOf(node) >= 0;
            });
            state.selected = state.selection[state.selection.length - 1] || null;
            applySelectionFilters();
            if (state.syncControls) state.syncControls();
            updateBoundLines(children);
            renderSelection();
        };

        var historyTimer = null;
        function scheduleHistoryCommit() {
            if (history.suppress) return;
            if (historyTimer) clearTimeout(historyTimer);
            historyTimer = setTimeout(function () {
                historyTimer = null;
                history.commit();
            }, 0);
        }
        editor.addEventListener('pointerup', scheduleHistoryCommit);
        editor.addEventListener('click', scheduleHistoryCommit);
        editor.addEventListener('change', scheduleHistoryCommit);
        editor.addEventListener('keyup', scheduleHistoryCommit);

        function docRelative(target) {
            try {
                var page = decodeURIComponent(window.location.pathname)
                    .replace(/^\/p\/\d+\//, '');
                var dir = page.indexOf('/') >= 0
                    ? page.slice(0, page.lastIndexOf('/') + 1) : '';
                var from = dir.split('/').filter(Boolean);
                var to = String(target || '').split('/').filter(Boolean);
                var common = 0;
                while (common < from.length && common < to.length &&
                       from[common] === to[common]) common++;
                var out = [];
                for (var i = common; i < from.length; i++) out.push('..');
                out = out.concat(to.slice(common));
                return out.join('/') || target;
            } catch (e) {
                return target;
            }
        }

        function openExportConfirm() {
            var outputPath = info.rel + ".annotated.svg";
            var sourcePath = docRelative(outputPath);
            var closeText = _t('ann.common.close');
            var cancelText = _t('ann.common.cancel');
            var copyMdText = _t('ann.zoom.copy_md');
            var copyRstText = _t('ann.zoom.copy_rst');
            var overlay = document.createElement('div');
            overlay.className = 'nm-zoom-overlay nm-annotate-export';
            overlay.innerHTML = '<div class="nm-zoom-dialog" role="dialog" aria-label="' + _t('ann.editor.export_aria') + '">' +
                '<div class="nm-zoom-head"><h2>' + _t('ann.export.title') + '</h2>' +
                '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">' + iconHtml('close') + '</button></div>' +
                '<p class="nm-export-desc"></p>' +
                '<p class="nm-export-desc">' + _t('ann.export.ref_hint') + '</p>' +
                '<div class="nm-zoom-code"><label>Markdown</label><pre class="nm-export-md"></pre>' +
                '<button type="button" class="nm-zoom-copy" data-kind="md" title="' + copyMdText + '" aria-label="' + copyMdText + '">' + iconHtml('copy') + '</button></div>' +
                '<div class="nm-zoom-code"><label>reST</label><pre class="nm-export-rst"></pre>' +
                '<button type="button" class="nm-zoom-copy" data-kind="rst" title="' + copyRstText + '" aria-label="' + copyRstText + '">' + iconHtml('copy') + '</button></div>' +
                '<p class="nm-export-warning">' + _t('ann.export.warning') + '</p>' +
                '<div class="nm-export-actions">' +
                '<button type="button" class="nm-annotate-cancel nm-export-cancel" title="' + cancelText + '" aria-label="' + cancelText + '">' + iconHtml('close') + '</button>' +
                '<button type="button" class="nm-annotate-save nm-export-keep" title="' + _t('ann.export.keep_tip') + '" aria-label="' + _t('ann.export.keep_aria') + '">' + iconHtml('check') + '</button>' +
                '<button type="button" class="nm-export-delete" title="' + _t('ann.export.del_tip') + '" aria-label="' + _t('ann.export.del_aria') + '">' + iconHtml('delete') + '</button>' +
                '</div></div>';
            document.body.appendChild(overlay);
            var desc = overlay.querySelector('.nm-export-desc');
            desc.textContent = _t('ann.export.merge_desc', { src: info.rel, out: outputPath });
            overlay.querySelector('.nm-export-md').textContent = '![](' + sourcePath + ')';
            overlay.querySelector('.nm-export-rst').textContent = '.. image:: ' + sourcePath;
            function close() {
                if (overlay.parentNode) overlay.parentNode.removeChild(overlay);
            }
            function run(deleteOriginals) {
                var buttons = overlay.querySelectorAll('button');
                buttons.forEach(function (b) { b.disabled = true; });
                setStatus(_t('ann.export.exporting'));
                fetch('/api/export_annotated_svg', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json; charset=utf-8'},
                    body: JSON.stringify({
                        project: project,
                        image_rel_path: info.rel,
                        svg: serializedSvg(),
                        delete_originals: deleteOriginals
                    })
                }).then(function (r) {
                    return r.json().then(function (d) {
                        if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                        return d;
                    });
                }).then(function (result) {
                    close();
                    setStatus(_t('ann.export.exported', { path: result.path }));
                    if (deleteOriginals) {
                        state.allowClose = true;
                        closeEditor();
                    }
                }).catch(function (e) {
                    buttons.forEach(function (b) { b.disabled = false; });
                    setStatus(e && e.message ? e.message : _t('ann.export.failed'));
                });
            }
            overlay.querySelector('.nm-zoom-close').addEventListener('click', close);
            overlay.querySelector('.nm-export-cancel').addEventListener('click', close);
            overlay.querySelector('.nm-export-keep').addEventListener('click', function () {
                run(false);
            });
            overlay.querySelector('.nm-export-delete').addEventListener('click', function () {
                run(true);
            });
            overlay.addEventListener('mousedown', function (event) {
                if (event.target === overlay) close();
            });
            overlay.querySelectorAll('.nm-zoom-copy').forEach(function (btn) {
                btn.addEventListener('click', function () {
                    var text = btn.dataset.kind === 'rst'
                        ? overlay.querySelector('.nm-export-rst').textContent
                        : overlay.querySelector('.nm-export-md').textContent;
                    if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () {
                        btn.textContent = _t('ann.common.copied');
                        setTimeout(function () { btn.textContent = _t('ann.common.copy'); }, 1200);
                    }).catch(function () {});
                });
            });
        }

        editor.querySelector('.nm-annotate-export-btn').addEventListener('click', openExportConfirm);

        editor.querySelector('.nm-annotate-save').addEventListener('click', function () {
            var btn = this;
            btn.disabled = true;
            setStatus(_t('ann.save.saving'));
            var svgText = serializedSvg();
            var payload = standalone ? {
                project: project,
                svg_rel_path: info.rel,
                svg: svgText
            } : {
                project: project,
                image_rel_path: info.rel,
                svg: svgText
            };
            fetch(standalone ? '/api/save_svg_asset' : '/api/save_annotation', {
                method: 'POST',
                headers: {'Content-Type': 'application/json; charset=utf-8'},
                body: JSON.stringify(payload)
            }).then(function (r) {
                return r.json().then(function (d) {
                    if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
                    return d;
                });
            }).then(function () {
                state.savedSvg = svgText;
                state.allowClose = true;
                if (standalone) {
                    try { img.src = info.url + '?v=' + Date.now(); } catch (e) {}
                    closeEditor();
                    return;
                }
                if (originalOverlay) {
                    originalOverlay.setAttribute('viewBox', svg.getAttribute('viewBox') || '');
                    originalOverlay.innerHTML = '';
                    var defsSource = svg.querySelector('defs');
                    svg.childNodes.forEach(function (node) {
                        if (node.nodeName.toLowerCase() === 'defs') return;
                        if (node.nodeType === 1 && node.getAttribute('data-nm-editor-only')) return;
                        var copy = node.cloneNode(true);
                        cleanSvgStyles(copy);
                        originalOverlay.appendChild(copy);
                    });
                    if (defsSource) originalOverlay.insertBefore(defsSource.cloneNode(true), originalOverlay.firstChild);
                }
                closeEditor();
            }).catch(function (e) {
                btn.disabled = false;
                setStatus(e && e.message ? e.message : _t('ann.save.failed'));
            });
        });

        if (state.history) state.history.reset();
        setTimeout(function () { dialog.scrollIntoView({block: 'center'}); }, 0);
    }

    function openCloseChoice() {
        if (!editor) return;
        var existing = document.querySelector('.nm-close-choice-overlay');
        if (existing) {
            var cancelExisting = existing.querySelector('.nm-close-choice-cancel');
            if (cancelExisting) cancelExisting.focus();
            return;
        }
        var closeTitle = _t('ann.close.title');
        var closeText = _t('ann.common.close');
        var overlay = document.createElement('div');
        overlay.className = 'nm-zoom-overlay nm-close-choice-overlay';
        overlay.innerHTML = '<div class="nm-zoom-dialog nm-close-choice-dialog" role="dialog" aria-label="' + closeTitle + '">' +
            '<div class="nm-zoom-head"><h2>' + closeTitle + '</h2>' +
            '<button type="button" class="nm-zoom-close" aria-label="' + closeText + '" title="' + closeText + '">×</button></div>' +
            '<p class="nm-export-desc">' + _t('ann.close.desc') + '</p>' +
            '<div class="nm-export-actions">' +
            '<button type="button" class="nm-annotate-cancel nm-close-choice-cancel">' + _t('ann.common.cancel') + '</button>' +
            '<button type="button" class="nm-annotate-cancel nm-close-choice-discard">' + _t('ann.close.discard') + '</button>' +
            '<button type="button" class="nm-annotate-save nm-close-choice-save">' + _t('ann.close.save_close') + '</button>' +
            '</div></div>';
        document.body.appendChild(overlay);
        var state = editor._nmState;
        function close() { if (overlay.parentNode) overlay.parentNode.removeChild(overlay); }
        function cancel() {
            pendingAfterClose = null;
            close();
        }
        overlay.querySelector('.nm-zoom-close').addEventListener('click', cancel);
        overlay.querySelector('.nm-close-choice-cancel').addEventListener('click', cancel);
        overlay.querySelector('.nm-close-choice-discard').addEventListener('click', function () {
            state.allowClose = true;
            close();
            closeEditor();
        });
        overlay.querySelector('.nm-close-choice-save').addEventListener('click', function () {
            close();
            var saveButton = editor && editor.querySelector('.nm-annotate-save');
            if (saveButton && !saveButton.disabled) {
                saveButton.click();
            } else if (state && state.saveNow) {
                state.saveNow();
            } else if (editor) {
                // Save is already in flight; its success handler will close.
                setStatus(_t('ann.close.saving'));
            }
        });
        overlay.addEventListener('mousedown', function (event) {
            if (event.target === overlay) cancel();
        });
        var cancelButton = overlay.querySelector('.nm-close-choice-cancel');
        if (cancelButton) cancelButton.focus();
    }

    function closeEditor(afterClosed) {
        if (!editor) {
            if (afterClosed) afterClosed();
            return true;
        }
        var state = editor._nmState;
        if (state && state.isDirty && state.isDirty() && !state.allowClose) {
            pendingAfterClose = afterClosed || null;
            openCloseChoice();
            return false;
        }
        if (editor.parentNode) editor.parentNode.removeChild(editor);
        editor = null;
        document.body.classList.remove('nm-note-open');
        var after = afterClosed || pendingAfterClose;
        pendingAfterClose = null;
        if (after) after();
        return true;
    }

    window.addEventListener('beforeunload', function (event) {
        if (!editor) return;
        var state = editor._nmState;
        if (state && state.isDirty && state.isDirty() && !state.allowClose) {
            event.preventDefault();
            event.returnValue = '';
        }
    });

    // 编辑器是盖在页面上的浮层，覆盖不到所有会离开当前页面的入口（分屏里的
    // 链接、侧栏页面、命令面板等）。普通链接这里先给“保存/放弃/取消”，
    // 其余整页跳转由 beforeunload 兜底；关闭浏览器标签也走后者。
    document.addEventListener('click', function (event) {
        if (!editor) return;
        var state = editor._nmState;
        if (!state || !state.isDirty || !state.isDirty() || state.allowClose) return;
        if (event.defaultPrevented || event.button !== 0) return;
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        var link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
        if (!link || link.closest('.nm-annotate-overlay')) return;
        var rawHref = link.getAttribute('href') || '';
        if (!rawHref || rawHref.charAt(0) === '#') return;
        if (rawHref.slice(0, 4).toLowerCase() === 'nmr:') return;
        if (link.hasAttribute('data-nm-ref-candidates') ||
            link.hasAttribute('data-nm-keyword-ref')) return;
        if (link.target === '_blank' || link.hasAttribute('download')) return;
        var url;
        try {
            url = new URL(link.href, window.location.href);
        } catch (e) {
            return;
        }
        if (url.protocol !== 'http:' && url.protocol !== 'https:') return;
        event.preventDefault();
        event.stopPropagation();
        closeEditor(function () { window.location.href = url.href; });
    }, true);

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && editor) {
            var closeChoice = document.querySelector('.nm-close-choice-overlay');
            if (closeChoice) {
                event.preventDefault();
                var choiceCancel = closeChoice.querySelector('.nm-close-choice-cancel');
                if (choiceCancel) choiceCancel.click();
                return;
            }
            var exportOverlay = document.querySelector('.nm-annotate-export');
            if (exportOverlay) {
                event.preventDefault();
                var exportClose = exportOverlay.querySelector('.nm-zoom-close');
                if (exportClose) exportClose.click();
                return;
            }
            var escState = editor._nmState;
            if (escState && escState.pen && escState.cancelPen) {
                event.preventDefault();
                escState.cancelPen();
                return;
            }
            event.preventDefault();
            closeEditor();
            return;
        }
        if (event.key === 'Escape' && zoomDialog) {
            event.preventDefault();
            closeZoom();
            return;
        }
        if (!editor || !editor._nmState) return;
        var target = event.target;
        var tag = target && target.tagName ? target.tagName.toLowerCase() : '';
        if (tag === 'input' || tag === 'select' || tag === 'textarea') return;
        var state = editor._nmState;
        if (document.querySelector('.nm-annotate-export')) return;
        if (state.pen) {
            if (event.key === 'Enter') {
                event.preventDefault();
                state.finishPen();
                return;
            }
            if (event.key === 'Delete' || event.key === 'Backspace') {
                event.preventDefault();
                state.removeLastPenPoint();
                return;
            }
        }
        if (event.key === 'Delete' || event.key === 'Backspace') {
            event.preventDefault();
            if (state.selection.length) state.deleteSelected();
            return;
        }
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'a') {
            event.preventDefault();
            if (state.shapes.length) state.selectAll();
            return;
        }
        if ((event.ctrlKey || event.metaKey) && !event.altKey) {
            var commandKey = event.key.toLowerCase();
            if (commandKey === 'z') {
                event.preventDefault();
                if (event.shiftKey) state.redo();
                else state.undo();
                return;
            }
            if (commandKey === 'y') {
                event.preventDefault();
                state.redo();
                return;
            }
            if (commandKey === 'c') {
                event.preventDefault();
                state.copySelection();
                return;
            }
            if (commandKey === 'x') {
                event.preventDefault();
                state.cutSelection();
                return;
            }
            if (commandKey === 'v') {
                event.preventDefault();
                state.pasteSelection();
                return;
            }
            if (commandKey === 'g') {
                event.preventDefault();
                if (event.shiftKey) state.ungroupSelection();
                else state.groupSelection();
                return;
            }
        }
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'd') {
            if (state.selection.length) {
                event.preventDefault();
                state.duplicateSelection();
            }
            return;
        }
        if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 's') {
            event.preventDefault();
            if (state.pen) state.finishPen();
            var saveShortcut = editor.querySelector('.nm-annotate-save');
            if (saveShortcut && !saveShortcut.disabled) saveShortcut.click();
            return;
        }
        if (!event.ctrlKey && !event.metaKey && !event.altKey) {
            var singleKey = event.key.toLowerCase();
            var toolByKey = {
                v: 'select', o: 'ellipse', r: 'rect', l: 'line',
                n: 'callout', t: 'text', k: 'class', i: 'interface', a: 'change-arrow'
            };
            if (toolByKey[singleKey]) {
                event.preventDefault();
                var toolButton = editor.querySelector(
                    '.nm-annotate-tool[data-tool="' + toolByKey[singleKey] + '"]'
                );
                if (toolButton) toolButton.click();
                return;
            }
            if (singleKey === 'e') {
                event.preventDefault();
                state.editText();
                return;
            }
            if (singleKey === 'x') {
                if (state.standalone) return;
                event.preventDefault();
                if (!state.shapes.length || window.confirm(_t('ann.act.clear_ann_confirm'))) {
                    state.clear();
                }
                return;
            }
            if (singleKey === 's') {
                event.preventDefault();
                if (state.pen) state.finishPen();
                var saveButton = editor.querySelector('.nm-annotate-save');
                if (saveButton && !saveButton.disabled) saveButton.click();
                return;
            }
            if (singleKey === 'g') {
                if (standalone) return;
                event.preventDefault();
                if (state.pen) state.finishPen();
                var exportButton = editor.querySelector('.nm-annotate-export-btn');
                if (exportButton) exportButton.click();
                return;
            }
        }
        if (event.key.indexOf('Arrow') === 0 && state.selection.length) {
            event.preventDefault();
            var step = event.shiftKey ? 10 : 1;
            var dx = event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0;
            var dy = event.key === 'ArrowUp' ? -step : event.key === 'ArrowDown' ? step : 0;
            state.nudge(dx, dy);
        }
    });

    function init(root) {
        var panel = root || document.getElementById('nm-panel-render') || document.body;
        panel.querySelectorAll('img:not(.nm-annotated-media img)').forEach(attach);
    }
    window.nmAnnotateImages = init;   // 派生产物刷新后由 __nmEnhanceRenderPanel 重跑
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', function () { init(); });
    } else {
        init();
    }

    /* drawio 图（nm-drawio.js 渲染）特殊处理：只有“编辑”按钮。缩放用 viewer 工具栏自带的
       zoom，标注在 draw.io 里画（它是动态渲染的 svg，不是静态图，叠层对不上）。 */
    function enhanceDrawio(root) {
        var nodes = (root || document).querySelectorAll('.nm-drawio[data-nm-src]:not([data-nm-actions])');
        Array.prototype.forEach.call(nodes, function (node) {
            node.setAttribute('data-nm-actions', '1');
            var info = parseProjectUrl(node.getAttribute('data-nm-src') || '');
            if (!info) return;
            var actions = document.createElement('span');
            actions.className = 'nm-image-actions nm-drawio-actions';
            addEditButton(actions, null, info);
            node.appendChild(actions);
        });
    }
    window.nmAnnotateDrawio = enhanceDrawio;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { enhanceDrawio(document); });
    else enhanceDrawio(document);
})();
