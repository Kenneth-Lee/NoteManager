"""HTML template wrapper for rendered content."""

import json
import re
import time
from pathlib import Path
from urllib.parse import quote

try:
    from pygments.formatters import HtmlFormatter
    _PYGMENTS_CSS = HtmlFormatter(style="friendly").get_style_defs(".highlight")
    # docutils 的 code-block 也走 Pygments，但类名是短名（rst_renderer 里设了
    # syntax_highlight="short"），所以再加一份 pre.code 的选择器。
    _PYGMENTS_CSS += "\n" + HtmlFormatter(style="friendly").get_style_defs("pre.code")
except ImportError:
    _PYGMENTS_CSS = ""


def _static_prefix(html_rel_path: str) -> str:
    """Compute relative path from an HTML file to the static/ directory."""
    depth = Path(html_rel_path).parent
    if str(depth) == ".":
        return ""
    parts = depth.parts
    return "/".join([".."] * len(parts)) + "/"


# 静态资源缓存版本号：进程启动时确定一次，所有页面共用。
_ASSET_VERSION = str(int(time.time()))


def wrap_html(body: str, title: str, html_rel_path: str,
              toc: str = "", source: str = "", warnings: list | None = None,
              source_path: str = "", dtags: list | None = None,
              source_abs_path: str = "",
              *, page_flavor: str = "project", temp_key: str = "",
              heading_lines: dict[str, int] | None = None,
              review_lines: list | None = None,
              review_meta: dict | None = None,
              quickfix_file: str = "",
              extra_css_files: list[str] | None = None,
              extra_js_files: list[str] | None = None,
              home_href: str | None = None,
              project_id: str = "",
              project_name: str = "",
              build_seq: int = 0) -> str:
    """Wrap an HTML body fragment in a full HTML5 page.

    Args:
        body: Rendered HTML body content.
        title: Page title.
        html_rel_path: Relative path of this HTML file (for computing static paths).
        toc: Optional TOC HTML fragment.
        source: Optional raw source text for source view.
        warnings: Optional list of warning strings for diagnostics view.
        source_path: Optional original source file path for display.
        source_abs_path: Optional absolute source path for the copyable badge.
        dtags: Optional list of dtag strings for this document.
        page_flavor: "project" (editable, served from a managed project), "temp"
            (read-only single-file view) or "help" (packaged read-only docs).
            Editability and the per-page profile are derived from it; every
            other difference between the flavors is data in the profile, never
            a separate code path.
        temp_key: 16-hex key of the temp page (flavor="temp" only).
        build_seq: Sequence number of the build producing this page (0 outside
            a build); recorded in the page profile next to built_at and compared
            with status.json's build_seq by the page reload rule.
        heading_lines: Optional mapping of heading anchor id -> 1-based source line number,
            used by the frontend to jump from TOC entries to source positions.
        home_href: Optional target of the sidebar Home link. Defaults to the project
            landing page next to this document. Temp single-file views have no
            project home and pass "/" so Home falls back to the console.

    Returns:
        Complete HTML document string.
    """
    prefix = _static_prefix(html_rel_path)
    if home_href is None:
        home_href = prefix + "index.html"
    is_home_doc = bool(project_name and title == project_name)
    doc_label = "首页" if is_home_doc else title
    doc_i18n_attr = ' data-i18n="renderer.crumb.home"' if is_home_doc else ""
    project_crumb_html = (
        '<a href="' + _escape(home_href) + '" title="项目首页" data-i18n-title="renderer.crumb.project_title">' +
        _escape(project_name) + '</a><span class="nm-crumb-sep">›</span>'
        if project_name else ""
    )
    dir_crumb_html = ""
    if project_name:
        current_parts: list[str] = []
        for part in Path(html_rel_path).parent.parts:
            if part in ("", "."):
                continue
            current_parts.append(str(part))
            dir_path = "/".join(current_parts)
            dir_href = f"{home_href}#nm-dir={quote(dir_path, safe='')}"
            dir_params = _escape(json.dumps({"dir": dir_path}, ensure_ascii=False))
            dir_crumb_html += (
                f'<a href="{_escape(dir_href)}" title="打开目录 {_escape(dir_path)}" '
                f'data-i18n-title="renderer.crumb.dir_title" data-i18n-params="{dir_params}">'
                f'{_escape(str(part))}</a><span class="nm-crumb-sep">›</span>'
            )
    warnings = warnings or []
    dtags = dtags or []
    extra_css_files = extra_css_files or []
    extra_js_files = extra_js_files or []

    source_path_display = _escape(source_path) if source_path else ""
    raw_source_abs = source_abs_path or source_path
    source_abs_display = _escape(raw_source_abs) if raw_source_abs else ""
    src_badge_params = _escape(json.dumps({"path": raw_source_abs}, ensure_ascii=False)) if raw_source_abs else ""
    source_badge_html = (
        f'<span id="nm-source-file-badge" class="nm-source-file-badge" '
        f'data-nm-copy="{source_abs_display}" data-nm-copy-label="源: {source_abs_display}" '
        f'data-i18n="renderer.source_badge.label" data-i18n-title="renderer.source_badge.title" '
        f'data-i18n-params="{src_badge_params}" '
        f'title="源文件: {source_abs_display}（点击复制）">源: {source_abs_display}</span>'
        if source_abs_display else ""
    )
    delete_current_button = ""
    source_editable = page_flavor in ("project", "temp")
    if page_flavor == "project" and source_path:
        delete_current_button = (
            f'<button type="button" class="nm-delete-current-btn" id="nm-delete-current" '
            f'data-nm-delete-source="{_escape(source_path)}" '
            f'data-nm-delete-title="{_escape(str(title))}" '
            f'data-i18n-title="renderer.delete_cur.title" data-i18n-aria-label="renderer.delete_cur.aria" '
            f'title="删除当前笔记（移到回收站）" aria-label="删除当前笔记"><span data-nm-icon="delete"></span></button>'
        )
    heading_map_json = (
        json.dumps(heading_lines or {}, ensure_ascii=False).replace("<", "\\u003c")
    )
    # 版本号在进程启动时固定一次（见 _ASSET_VERSION）。以前每次渲染都取一次
    # time.time()，同一站点里不同页面的 ?v= 各不相同，每次重建后浏览器都要
    # 整包重新下载 JS/CSS，白白拖慢导航。
    asset_version = _ASSET_VERSION

    extra_css_tags = "\n".join(
        f'<link rel="stylesheet" href="{prefix}_static/{_escape(name)}">'
        for name in extra_css_files
    )
    extra_js_tags = "\n".join(
        f'<script src="{prefix}_static/{_escape(name)}"></script>'
        for name in extra_js_files
    )

    source_panel_attrs = f' data-nm-source-editable="{str(source_editable).lower()}"'

    # 页面 Profile：页面风味的唯一真理来源，所有脚本读它而不是嗅探 URL/DOM。
    # 可编辑性（editable）是构建时事实；工程号与运行时可编辑性是服务时事实，
    # 由 body 顶部的内联解析器从 URL 补齐（见 docs/page-profile.md）。
    profile = {
        "flavor": page_flavor,
        "editable": source_editable,
        "project": project_id or "",
        "source_rel": source_path.replace("\\", "/") if (source_path and page_flavor != "temp") else "",
        "source_ext": Path(source_path).suffix.lower() if source_path else "",
        "has_source": bool(source),
        "source_path": source_path,
        "temp_key": temp_key,
        # 产出这份页面的构建序号：平台脚本拿它和 init 下发的 status.json build_seq 比，
        # 工程的号更大 = 页面可能旧（后台期间错过重建 / reload 拿到旧副本）→ 刷一次；
        # 同号绝不刷。以前用产出时刻 built_at 和 last_build 比时间，两者天然相差整个
        # 索引重建耗时，刚加载的页面每次都被当成旧的连刷两遍。built_at 仅留作排查信息。
        "built_at": int(time.time()),
        "build_seq": int(build_seq or 0),
    }
    profile_json = json.dumps(profile, ensure_ascii=False).replace("<", "\u003c")

    if source:
        cm_head = (
            f'<link rel="stylesheet" href="{prefix}_static/codemirror/lib/codemirror.css?v={asset_version}">\n'
            f'<link rel="stylesheet" href="{prefix}_static/codemirror/theme/dracula.css?v={asset_version}">\n'
            f'<link rel="stylesheet" href="{prefix}_static/codemirror/addon/dialog/dialog.css?v={asset_version}">'
        )
        # 三种页面加载同一组脚本；页面差异只体现在 Profile 数据里。
        # 无源码的页面（索引页等）不加载 CodeMirror。
        cm_foot = (
            f'<script src="{prefix}_static/codemirror/lib/codemirror.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/xml/xml.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/markdown/markdown.js?v={asset_version}"></script>\n'            f'<script src="{prefix}_static/codemirror/mode/python/python.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/clike/clike.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/javascript/javascript.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/css/css.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/htmlmixed/htmlmixed.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/shell/shell.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/yaml/yaml.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/mode/go/go.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/addon/edit/matchbrackets.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/addon/search/searchcursor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/addon/dialog/dialog.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/codemirror/keymap/vim.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-i18n.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-icons.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-command-core.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-source-view.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-editor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-table-rich.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-table-editor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-math-editor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-mermaid-editor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-object-editor.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-render-vim.js?v={asset_version}"></script>'
        )
        sjson = json.dumps(source, ensure_ascii=False)
        source_toolbar_html = ""
        if source_editable:
            temp_page = page_flavor == "temp"
            project_before = "" if temp_page else (
                '<button type="button" class="nm-source-secondary nm-icon-btn" id="nm-source-new" title="在与当前笔记相同的目录下新建文件" aria-label="新建笔记" data-i18n-title="renderer.src.new_title" data-i18n-aria-label="renderer.tools.new_aria"><span data-nm-icon="new"></span></button>'
                '<button type="button" class="nm-source-secondary nm-icon-btn" id="nm-source-paste-image" title="把剪贴板中的图片粘贴到当前笔记目录的 _static" aria-label="粘贴图片" data-i18n-title="renderer.src.paste_title" data-i18n-aria-label="renderer.src.paste_aria"><span data-nm-icon="image"></span></button>'
                '<button type="button" class="nm-source-secondary nm-icon-btn" id="nm-source-import" title="把本地文件或 URL 导入到当前笔记目录的 _static" aria-label="导入资源" data-i18n-title="renderer.src.import_title" data-i18n-aria-label="renderer.src.import_aria"><span data-nm-icon="import"></span></button>'
                '<button type="button" class="nm-source-secondary nm-icon-btn" id="nm-source-template-image" title="在当前笔记目录创建空白模板图片并插入引用" aria-label="插入模板图片" data-i18n-title="renderer.src.tpl_img_title" data-i18n-aria-label="renderer.src.tpl_img_aria"><span data-nm-icon="template-image"></span></button>'
            )
            project_after = "" if temp_page else (
                '<button type="button" class="nm-source-secondary nm-source-delete nm-icon-btn" id="nm-source-delete" title="删除磁盘上的当前源文件" aria-label="删除当前笔记" data-i18n-title="renderer.src.del_title" data-i18n-aria-label="renderer.delete_cur.aria"><span data-nm-icon="delete"></span></button>'
            )
            source_toolbar_html = (
                '<div class="nm-source-toolbar">'
                '<button type="button" class="nm-source-save nm-icon-btn" id="nm-source-save" title="保存并退出源码视图" aria-label="保存并退出" data-i18n-title="renderer.src.save_title" data-i18n-aria-label="renderer.src.save_aria"><span data-nm-icon="save"></span></button>'
                + project_before +
                '<button type="button" class="nm-source-secondary nm-icon-btn" id="nm-source-cmdline" title="打开命令行（:）；Vim 模式下也可在编辑器内按 :" aria-label="打开命令行" data-i18n-title="renderer.src.cmdline_title" data-i18n-aria-label="renderer.src.cmdline_aria"><span data-nm-icon="command"></span></button>'
                + project_after +
                '<label class="nm-source-vim-wrap" title="启用 CodeMirror 内置 Vim 子集（默认关闭；:help 查看命令；偏好会保存在本机）" data-i18n-title="renderer.src.vim_title">'
                '<input type="checkbox" id="nm-source-vim" autocomplete="off" aria-label="Vim 模式" data-i18n-aria-label="renderer.src.vim_label"><span class="nm-source-vim-text" data-i18n="renderer.src.vim_label">Vim 模式</span></label>'
                '</div>'
            )
        ro_hidden = " hidden" if source_editable else ""
        source_panel_inner = (
            f'{source_toolbar_html}'
            f'<div class="nm-source-path">{source_path_display}</div>\n'
            f'<script type="application/json" id="nm-source-json">{sjson}</script>\n'
            '<div id="nm-editor-mount"></div>\n'
            '<div class="nm-source-statusbar" id="nm-source-statusbar">'
            f'<span class="nm-ro-badge" id="nm-source-ro"{ro_hidden} title="只读（read-only）" data-i18n-title="renderer.src.ro_title">ro</span>'
            '<span class="nm-source-status" id="nm-source-status"></span>'
            '<span class="nm-source-position" id="nm-source-position"></span>'
            '<span class="nm-source-count" id="nm-source-count"></span></div>'
        )
    else:
        # 无源码页（工程首页等）：不渲染源文件/诊断页签、面板与分屏/同步/
        # 外部编辑按钮——没有源代码就没有可切换的东西，也别让键盘导航
        # 落进空面板（曾经按 1 回不到主页）。脚本侧全部按元素缺失处理。
        cm_head = ""
        # 无 CodeMirror 也加载共享核心：mount/registerModes 自行按缺失退出，
        # 但命令分发（runEx）、命令行补全与帮助路由在首页同样可用。
        cm_foot = (
            f'<script src="{prefix}_static/nm-i18n.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-icons.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-command-core.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-source-view.js?v={asset_version}"></script>\n'
            f'<script src="{prefix}_static/nm-render-vim.js?v={asset_version}"></script>'
        )
        source_panel_inner = ""
        source_tabs_html = ""
        split_buttons_html = ""
        source_panels_html = ""
    if page_flavor == "help":
        # 帮助页专属 chrome（返回栏、q 关闭）；诊断页签在帮助页由
        # nm-help.js 隐藏（模板层按有无源码处理，这里是双保险）。
        cm_foot += f'\n<script src="{prefix}_static/nm-help.js?v={asset_version}"></script>'
    # 源码评审记录（docs/source-review.md）：quickfix 行数组内嵌为 JSON，由平台脚本
    # 渲染成可过滤/可跳转的列表并锚定到编辑器；无脚本时退化为纯文本。
    # 只传 warnings 字符串的帮助页/临时页也走同一格式（级别 warn、行号尽力解析）。
    review_lines = list(review_lines or [])
    if not review_lines:
        review_lines = [f"{source_path}:{_warn_line(w)}:1: warn: {w}" for w in (warnings or [])]
    review_payload = {"lines": review_lines, "meta": review_meta or {},
                      "quickfix_file": quickfix_file or ""}
    review_json = json.dumps(review_payload, ensure_ascii=False).replace("<", "\\u003c")
    n_err = sum(1 for ln in review_lines if ": error: " in ln)
    n_warn = sum(1 for ln in review_lines if ": warn: " in ln)
    n_total = len(review_lines)
    review_summary = (f"error {n_err} · warn {n_warn} · info {n_total - n_err - n_warn}"
                      if n_total else "未发现问题")
    review_summary_attr = '' if n_total else ' data-i18n="renderer.diag.no_issues"'
    warnings_text = review_summary + "\n" + "\n".join(review_lines)
    if source:
        # 有源码才有页签与面板：页签、分屏按钮、面板整体由模板门禁渲染。
        source_tabs_html = (
            '<button class="nm-tab" data-tab="source" data-i18n="renderer.tab.source">源文件</button>\n'
            '<button class="nm-tab" data-tab="warnings"><span class="nm-tab-label" data-i18n="renderer.tab.diagnostics">诊断</span></button>'
        )
        split_buttons_html = (
            '<button class="nm-split-btn nm-icon-btn" id="nm-open-external" type="button" '
            'title="外部编辑器打开当前源文件（Ctrl/⌘+Alt+E）" aria-label="外部编辑" data-i18n-title="renderer.btn.external_title" data-i18n-aria-label="renderer.btn.external_aria" style="display:none"><span data-nm-icon="external"></span></button>\n'
            '<button class="nm-split-btn nm-icon-btn" id="nm-split-btn" type="button" '
            'title="左右分屏，同时查看渲染与源文件" aria-label="分屏" data-i18n-title="renderer.btn.split_title" data-i18n-aria-label="renderer.btn.split_aria"><span data-nm-icon="split"></span></button>\n'
            '<button class="nm-split-btn nm-icon-btn" id="nm-sync-btn" type="button" '
            'title="分屏时双向同步滚动" aria-label="同步滚动" data-i18n-title="renderer.btn.sync_title" data-i18n-aria-label="renderer.btn.sync_aria"><span data-nm-icon="sync"></span></button>'
        )
        source_panels_html = (
            f'<div id="nm-panel-source" class="nm-tab-panel nm-source-panel"{source_panel_attrs}>\n'
            f'{source_panel_inner}\n'
            '</div>\n'
            f'<div id="nm-panel-warnings" class="nm-tab-panel nm-warnings-panel" '
            f'data-nm-errors="{n_err}" data-nm-warns="{n_warn}">\n'
            f'<div class="nm-review-summary"{review_summary_attr}>{_escape(review_summary)}</div>\n'
            f'<div class="nm-review-list" id="nm-review-list"><pre>{_escape(chr(10).join(review_lines))}</pre></div>\n'
            '</div>\n'
            f'<script type="application/json" id="nm-review">{review_json}</script>'
        )

    temp_banner_html = ""
    body_class = ""
    if page_flavor == "temp":
        body_class = "nm-temp-page"
        temp_banner_html = (
            '<div class="nm-temp-banner" role="note">'
            '<span class="nm-temp-label" data-i18n="renderer.temp.label">临时渲染</span>'
            '<span class="nm-temp-text" data-i18n="renderer.temp.text">此页不属于任何笔记工程，保存会直接写回源文件。</span>'
            '<a href="/temp/" data-i18n="renderer.temp.all_link">所有临时页面</a>'
            '</div>'
        )
    temp_monitor_script = ""
    if page_flavor == "temp":
        temp_monitor_script = f"""
<script type="application/json" id="nm-temp-meta">{json.dumps({"source_path": source_path}, ensure_ascii=False)}</script>
<script>
(function() {{
    var metaEl = document.getElementById('nm-temp-meta');
    if (!metaEl) return;
    var meta;
    try {{ meta = JSON.parse(metaEl.textContent || '{{}}'); }} catch (e) {{ return; }}
    var file = meta.source_path || '';
    if (!file) return;
    var key = (window.NM_PROFILE || {{}}).temp_key || '';
    var openId = 'p' + Date.now().toString(36) + Math.random().toString(36).slice(2);
    function checkUrl() {{
        return '/temp/check?file=' + encodeURIComponent(file) +
          (key ? '&key=' + encodeURIComponent(key) : '') +
          (openId ? '&open_id=' + encodeURIComponent(openId) : '');
    }}
    function checkNow() {{
        fetch(checkUrl(), {{cache: 'no-store'}})
          .then(function(r) {{ return r.ok ? r.json() : null; }})
          .then(function(d) {{
            if (d && d.reload) window.location.reload();
          }})
          .catch(function() {{}});
    }}
    checkNow();
    var timer = setInterval(checkNow, 2000);
    function release() {{
        clearInterval(timer);
        if (!key) return;
        try {{
            fetch('/api/temp_close', {{
                method: 'POST',
                headers: {{'Content-Type': 'application/json'}},
                body: JSON.stringify({{key: key, open_id: openId}}),
                keepalive: true,
            }});
        }} catch (e) {{}}
    }}
    if (typeof window !== 'undefined') {{
        window.addEventListener('pagehide', release);
        window.addEventListener('beforeunload', function() {{ clearInterval(timer); }});
    }}
}})();
</script>
"""

    # Build dtag badge HTML
    dtag_badges = ""
    if dtags:
        parts = ['<div class="nm-sidebar-dtags">']
        parts.append('<div class="nm-sidebar-section-title" data-i18n="renderer.sidebar.dtags_title">标签</div>')
        for tag in dtags:
            tag_escaped = _escape(tag)
            parts.append(f'<span class="nm-dtag-badge" data-dtag="{tag_escaped}">{tag_escaped}</span>')
        parts.append('</div>')
        dtag_badges = "\n".join(parts)

    return f"""\
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<link rel="icon" type="image/x-icon" href="/favicon.ico?v=2">
<title>{_escape(title)}</title>
<script>
try {{
  var nmSidebarW = parseInt(localStorage.getItem('nm-sidebar-width'), 10);
  if (nmSidebarW >= 220) {{
    var nmSidebarMax = Math.max(240, Math.min(600, window.innerWidth - 360));
    nmSidebarW = Math.min(nmSidebarW, nmSidebarMax);
    document.documentElement.style.setProperty('--nm-sidebar-width', nmSidebarW + 'px');
  }}
}} catch (e) {{}}
</script>
<link rel="stylesheet" href="{prefix}_static/notemanager.css?v={asset_version}">
<link rel="stylesheet" href="{prefix}_static/preformatted.css">
<link rel="stylesheet" href="{prefix}_static/katex.min.css">
{extra_css_tags}
{cm_head}
<style>
{_PYGMENTS_CSS}
/* Sidebar */
:root {{ --nm-sidebar-width: 280px; }}
.nm-sidebar {{ position: fixed; top: 0; left: 0; width: var(--nm-sidebar-width); height: 100vh;
               background: #f8f9fa; border-right: 1px solid #e0e0e0; overflow-y: auto;
               z-index: 50; display: flex; flex-direction: column; }}
.nm-sidebar-resizer {{ position: fixed; top: 0; left: calc(var(--nm-sidebar-width) - 4px);
                      width: 9px; height: 100vh; z-index: 60; cursor: col-resize;
                      touch-action: none; }}
.nm-sidebar-resizer::after {{ content: ""; position: absolute; top: 0; bottom: 0; left: 4px;
                             width: 1px; background: transparent; transition: background .12s ease; }}
.nm-sidebar-resizer:hover::after, .nm-sidebar-resizer:focus::after,
body.nm-sidebar-resizing .nm-sidebar-resizer::after {{ background: #64b5f6; }}
.nm-sidebar-resizer:focus {{ outline: none; }}
body.nm-sidebar-resizing {{ cursor: col-resize; user-select: none; }}
.nm-sidebar-crumbs {{ padding: 10px 14px 8px; border-bottom: 1px solid #e0e0e0; font-size: 12px;
                      display: flex; align-items: center; gap: 5px; row-gap: 4px;
                      flex-wrap: wrap; min-width: 0; }}
.nm-sidebar-crumbs a {{ color: #1565c0; text-decoration: none; font-weight: 600; white-space: nowrap; }}
.nm-sidebar-crumbs a:hover {{ text-decoration: underline; }}
.nm-crumb-sep {{ color: #b0bec5; flex: 0 0 auto; }}
.nm-crumb-doc {{ color: #37474f; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                 min-width: 0; }}
.nm-sidebar-tools {{ padding: 6px 14px 9px; border-bottom: 1px solid #e0e0e0;
                     display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }}
.nm-new-note-btn {{ border: 1px solid #bbdefb; background: #f5f9ff; color: #1565c0; border-radius: 4px;
                    font-size: 11px; padding: 2px 6px; cursor: pointer; font-weight: 400; white-space: nowrap; }}
.nm-new-note-btn:hover {{ background: #e3f2fd; }}
.nm-trash-btn {{ border: 1px solid #e0e0e0; background: #fafafa; color: #777; border-radius: 4px;
                 font-size: 10px; padding: 2px 5px; cursor: pointer; font-weight: 400; white-space: nowrap; }}
.nm-trash-btn:hover {{ background: #f0f0f0; color: #333; }}
.nm-sidebar-search {{ padding: 8px 12px; border-bottom: 1px solid #e0e0e0; }}
.nm-search-box {{ display: flex; align-items: center; gap: 4px; position: relative; }}
.nm-sidebar-search input {{ flex: 1 1 auto; width: auto; min-width: 0; padding: 6px 10px; border: 1px solid #ccc; border-radius: 4px;
                            font-size: 13px; box-sizing: border-box; }}
.nm-sidebar-search input:focus {{ outline: none; border-color: #0066cc; }}
.nm-search-mode {{ font-size: 11px; color: #78909c; line-height: 1.4; padding: 2px 2px 4px; }}
.nm-search-mode:empty {{ display: none; }}
.nm-fulltext-suggest {{ display: block; width: 100%; margin: 8px 0 0; padding: 6px 8px; font-size: 12px; text-align: left;
    border: 1px dashed #90a4ae; background: #fafafa; color: #0066cc; border-radius: 4px; cursor: pointer; }}
.nm-fulltext-suggest:hover {{ background: #eef3f6; }}
.nm-grep-progress {{ font-size: 11px; color: #78909c; padding: 6px 4px; }}
.nm-search-help {{ flex: 0 0 auto; background: none; border: none; color: #999; cursor: pointer; font-size: 15px;
                    padding: 0 4px; line-height: 1; }}
.nm-search-help:hover {{ color: #0066cc; }}
.nm-search-cat-btn {{ flex: 0 0 auto; background: none; border: none; color: #777; cursor: pointer; font-size: 11px;
    padding: 0 2px; line-height: 1; }}
.nm-search-cat-btn:hover {{ color: #0066cc; }}
.nm-search-cat-popup {{ display: none; position: absolute; top: 100%; left: 0; right: 0;
    background: white; border: 1px solid #ddd; border-radius: 6px; padding: 8px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.15); z-index: 200; flex-wrap: wrap; gap: 4px; }}
.nm-search-cat-popup.show {{ display: flex; }}
.nm-search-cat-popup button {{ border: 1px solid #dce8f5; background: #f7fbff; color: #1565c0;
    border-radius: 4px; padding: 3px 7px; font-size: 11px; cursor: pointer; }}
.nm-search-cat-popup button:hover {{ background: #e3f2fd; }}
.nm-search-shortcut-hint {{ display: flex; align-items: center; gap: 5px; flex-wrap: wrap;
    margin-top: 6px; padding: 4px 6px; background: #f5f9ff; border: 1px solid #e1ecf8;
    border-radius: 4px; color: #607d8b; font-size: 11px; }}
.nm-search-shortcut-hint kbd {{ border: 1px solid #c5d9ed; border-bottom-width: 2px; border-radius: 3px;
    background: #fff; color: #455a64; padding: 1px 4px; font-family: monospace; font-size: 10px; }}
.nm-shortcut-link {{ border: 0; background: none; color: #1565c0; cursor: pointer; padding: 0;
    font-size: 11px; text-decoration: none; }}
.nm-shortcut-link:hover {{ color: #0d47a1; text-decoration: underline; }}
.nm-sidebar-switch {{ padding: 8px 12px; border-bottom: 1px solid #e0e0e0; display: flex; gap: 8px; }}
.nm-sidebar-switch-btn {{ flex: 1; padding: 6px 8px; border: 1px solid #bbdefb; border-radius: 4px;
    background: #fff; color: #1565c0; cursor: pointer; font-size: 12px; }}
.nm-sidebar-switch-btn:hover {{ background: #e3f2fd; }}
.nm-sidebar-switch-btn.active {{ background: #e3f2fd; font-weight: 600; }}
.nm-sidebar-toc {{ flex: 1; overflow-y: auto; padding: 8px 12px; }}
.nm-sidebar-search-results {{ display: none; flex: 1; overflow-y: auto; padding: 0; }}
.nm-sidebar-search-results .nm-result-item {{ display: block; padding: 8px 12px; text-decoration: none;
    color: #333; border-bottom: 1px solid #eee; font-size: 13px; }}
.nm-sidebar-search-results .nm-result-item:hover {{ background: #e8f0fe; }}
.nm-sidebar-search-results .nm-result-title {{ font-weight: 500; color: #0066cc; }}
.nm-sidebar-search-results .nm-result-path {{ font-size: 11px; color: #888; font-family: monospace; }}
.nm-sidebar-search-results .nm-result-snippet {{ font-size: 12px; color: #666; margin-top: 2px; }}
.nm-sidebar-search-results .nm-result-snippet mark {{ background: #ffe066; padding: 0 2px; border-radius: 2px; }}
.nm-sidebar-search-results .nm-no-results {{ padding: 20px; text-align: center; color: #999; font-size: 13px; }}
.nm-sidebar-search-results .nm-result-count {{ padding: 6px 12px; font-size: 12px; color: #888;
    border-bottom: 1px solid #eee; background: #f0f0f0; }}
.nm-sidebar-dtags {{ padding: 8px 12px; border-top: 1px solid #e0e0e0; }}
.nm-sidebar-section-title {{ font-size: 12px; color: #888; font-weight: 600; margin-bottom: 6px;
                              text-transform: uppercase; letter-spacing: 0.5px; }}
.nm-dtag-badge {{ display: inline-block; font-size: 12px; padding: 2px 8px; margin: 2px;
                   background: #e3f2fd; color: #1565c0; border-radius: 12px; cursor: pointer;
                   border: 1px solid #bbdefb; }}
.nm-dtag-badge:hover {{ background: #bbdefb; }}
/* TOC styles */
.toc {{ margin: 0; }}
.toc ul {{ list-style: none; padding-left: 0; margin: 0; }}
.toc ul ul {{ padding-left: 15px; margin-top: 2px; }}
.toc li {{ margin: 3px 0; }}
.toc a {{ color: #0066cc; text-decoration: none; font-size: 13px; }}
.toc a:hover {{ text-decoration: underline; }}
.section-number {{ color: #666; margin-right: 0.5em; }}
/* Main content area with tabs */
.nm-main {{ margin-left: var(--nm-sidebar-width); height: 100vh; display: flex; flex-direction: column; }}
/* 侧边栏收起： crumbs 里的「«」收起，左上角浮动「»」展开；状态记在 localStorage */
.nm-sidebar-toggle {{ margin-left: auto; border: 1px solid #d0d7de; background: #fff; color: #546e7a; border-radius: 4px;
    padding: 0 7px; line-height: 18px; cursor: pointer; }}
.nm-sidebar-toggle:hover {{ background: #e3f2fd; color: #1565c0; }}
.nm-sidebar-show {{ display: none; position: fixed; top: 8px; left: 6px; z-index: 70; border: 1px solid #bbdefb;
    background: #e3f2fd; color: #1565c0; border-radius: 4px; padding: 0 8px; line-height: 22px; cursor: pointer; }}
.nm-sidebar-show:hover {{ background: #bbdefb; }}
body.nm-sidebar-collapsed .nm-sidebar, body.nm-sidebar-collapsed .nm-sidebar-resizer {{ display: none; }}
body.nm-sidebar-collapsed .nm-main {{ margin-left: 0; }}
body.nm-sidebar-collapsed .nm-sidebar-show {{ display: block; }}
.nm-temp-banner {{ display: flex; align-items: center; gap: 10px; flex: 0 0 auto;
                   padding: 8px 20px; background: #fff8e1; border-bottom: 2px solid #f0b429;
                   color: #6d4c00; font-size: 12px; }}
.nm-temp-banner .nm-temp-label {{ font-weight: 700; color: #8a5a00; }}
.nm-temp-banner .nm-temp-text {{ flex: 1 1 auto; }}
.nm-temp-banner a {{ color: #8a5a00; font-weight: 600; }}
body.nm-temp-page .nm-sidebar-tools,
body.nm-temp-page .nm-sidebar-search {{ display: none; }}
.nm-tabs {{ display: flex; align-items: center; justify-content: space-between;
           border-bottom: 1px solid #e0e0e0; background: #fafafa; padding: 0 20px; flex: 0 0 auto; }}
.nm-tabs-left {{ display: flex; align-items: center; gap: 0; }}
.nm-tabs-right {{ display: flex; align-items: center; gap: 10px; }}
.nm-help-btn {{ width: 26px; height: 26px; border-radius: 50%; border: 1px solid #90caf9; background: #e3f2fd; color: #1565c0;
  font-size: 14px; font-weight: 700; line-height: 1; cursor: pointer; padding: 0; }}
.nm-help-btn:hover {{ background: #bbdefb; }}
.nm-page-id {{ max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
              font-size: 11px; color: #607d8b; background: #f5f7f8; border: 1px solid #dde5e8;
              border-radius: 10px; padding: 3px 9px; cursor: pointer; user-select: none; }}
.nm-page-id:hover {{ background: #e8f1f5; border-color: #b0bec5; color: #37474f; }}
.nm-page-id.copied {{ background: #e8f5e9; border-color: #a5d6a7; color: #2e7d32; }}
.nm-source-file-badge {{ max-width: 300px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                        font-size: 11px; color: #607d8b; background: #f5f7f8; border: 1px solid #dde5e8;
                        border-radius: 10px; padding: 3px 9px; cursor: pointer; user-select: none;
                        font-family: 'SFMono-Regular', Consolas, monospace; }}
.nm-source-file-badge:hover {{ background: #e8f1f5; border-color: #b0bec5; color: #37474f; }}
.nm-source-file-badge.copied {{ background: #e8f5e9; border-color: #a5d6a7; color: #2e7d32; }}
.nm-split-btn {{ font-size: 12px; color: #1565c0; border: 1px solid #bbdefb; background: #e3f2fd;
                 border-radius: 4px; padding: 4px 10px; cursor: pointer; }}
.nm-split-btn:hover {{ background: #bbdefb; color: #0d47a1; }}
.nm-split-btn.active {{ background: #1565c0; color: #fff; border-color: #1565c0; font-weight: 600; }}
@media (max-width: 1000px) {{ .nm-split-btn {{ display: none; }} }}
body:not(.nm-split) #nm-sync-btn {{ display: none; }}
/* 工具按钮只在渲染视图出现：编辑源码时不再开外部编辑器，看诊断时无需分屏；
   分屏中保留“退出分屏/同步”，隐藏“外部编辑”。body[data-nm-view] 由平台脚本维护。 */
body[data-nm-view="source"] .nm-split-btn, body[data-nm-view="warnings"] .nm-split-btn,
body[data-nm-view="split-diag"] .nm-split-btn {{ display: none !important; }}
body[data-nm-view="split"] #nm-open-external {{ display: none !important; }}
/* 诊断分屏：源码 + 诊断并排，点记录直接在旁边定位（设计见 docs/source-review.md） */
body.nm-split-diag .nm-tab-panels {{ display: flex; }}
body.nm-split-diag .nm-tab-panel {{ position: static; }}
body.nm-split-diag #nm-panel-source, body.nm-split-diag #nm-panel-warnings {{ display: flex !important;
    flex: 1 1 0; min-width: 0; height: 100%; flex-direction: column; position: relative; }}
/* 宽度：诊断列表占 --nm-diag-w（平台脚本按拖动设置，默认 38%），源码占其余 */
body.nm-split-diag #nm-panel-source {{ flex: 1 1 auto; }}
body.nm-split-diag #nm-panel-warnings {{ flex: 0 0 var(--nm-diag-w, 38%); border-left: none; }}
#nm-diag-splitter {{ display: none; }}
body.nm-split-diag #nm-diag-splitter {{ display: block; flex: 0 0 7px; cursor: col-resize; background: #e0e0e0;
    border-left: 1px solid #fff; border-right: 1px solid #fff; position: relative; }}
body.nm-split-diag #nm-diag-splitter:hover, body.nm-split-diag #nm-diag-splitter.dragging {{ background: #90caf9; }}
#nm-diag-splitter::after {{ content: ''; position: absolute; top: 50%; left: 1px; width: 3px; height: 24px;
    margin-top: -12px; border-left: 1px solid #9e9e9e; border-right: 1px solid #9e9e9e; }}
/* 收起：诊断面板变成一条竖条，内容隐藏；点竖条展开 */
#nm-diag-collapse-btn {{ position: absolute; top: 4px; right: 6px; z-index: 2; padding: 0 6px; line-height: 18px; }}
#nm-diag-strip {{ display: none; }}
body:not(.nm-split-diag) #nm-diag-collapse-btn, body:not(.nm-split-diag) #nm-diag-strip {{ display: none !important; }}
body.nm-diag-collapsed #nm-panel-warnings {{ flex: 0 0 22px !important; min-width: 22px; overflow: hidden; background: #e3f2fd; cursor: pointer; }}
body.nm-diag-collapsed #nm-panel-warnings > *:not(#nm-diag-strip) {{ display: none !important; }}
body.nm-diag-collapsed #nm-diag-strip {{ display: block; position: absolute; top: 0; left: 0; right: 0; bottom: 0;
    writing-mode: vertical-rl; text-orientation: mixed; font-size: 12px; color: #1565c0; padding: 6px 2px;
    white-space: nowrap; overflow: hidden; }}
body.nm-diag-collapsed #nm-diag-splitter {{ display: none; }}
body.nm-split-diag #nm-panel-render {{ display: none !important; }}
body.nm-split-diag .nm-review-list {{ flex: 1 1 auto; min-height: 0; overflow: auto; }}
body.nm-split-diag #nm-panel-warnings > pre {{ display: none; }}
.nm-quickfix-note {{ padding: 8px 12px; margin: 0 0 12px; background: #fff8e1; border: 1px solid #ffe082; border-radius: 6px; color: #6d4c00; font-size: 13px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
.nm-quickfix-note .nm-quickfix-hint {{ color: #9e7c2e; font-size: 12px; }}
.nm-diag-split-btn {{ font-size: 12px; padding: 2px 10px; border: 1px solid #bbdefb; background: #e3f2fd;
    color: #1565c0; border-radius: 4px; cursor: pointer; }}
.nm-diag-split-btn.active {{ background: #1565c0; color: #fff; border-color: #1565c0; }}
/* :nmr 命令输出对话框（docs/web-cli.md）：居中、可滚动、带“终止” */
.nm-ref-highlight {{ background: rgba(255, 235, 59, .35) !important; box-shadow: 0 0 0 4px rgba(255, 235, 59, .35); border-radius: 3px; transition: background .3s; }}
.nm-ref-chip {{ margin-left: 10px; display: inline-flex; align-items: center; gap: 4px; font-size: 12px; color: #6d4c00; background: #fff8e1;
    border: 1px solid #ffe082; border-radius: 12px; padding: 1px 4px 1px 10px; }}
.nm-ref-lines {{ color: #78909c; font-size: 0.85em; margin-left: 2px; }}
.nm-ref-chip a.nm-ref-back {{ color: #1565c0; text-decoration: none; font-weight: 600; }}
.nm-ref-chip a.nm-ref-back:hover {{ text-decoration: underline; }}
.nm-ref-chip-close {{ border: 0; background: transparent; color: #9e7c2e; cursor: pointer; font-size: 14px; line-height: 1; padding: 0 4px; }}
/* 转成其它格式对话框（docs/单篇笔记格式转换设计.md）：选目标和选项，下载 zip 并显示报告 */
.nm-convert-overlay {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 1000;
    align-items: center; justify-content: center; }}
.nm-convert-overlay.open {{ display: flex; }}
.nm-convert-box {{ width: min(620px, 92vw); max-height: 84vh; overflow: auto; background: #fff; color: #212121;
    border-radius: 8px; box-shadow: 0 8px 32px rgba(0,0,0,.35); font: 13px/1.6 -apple-system, "Segoe UI", sans-serif; }}
.nm-convert-head {{ padding: 10px 14px; border-bottom: 1px solid #e0e0e0; font-weight: 600; }}
.nm-convert-note {{ padding: 8px 14px 0; color: #616161; font-size: 12px; }}
.nm-convert-row {{ display: flex; align-items: center; gap: 12px; padding: 6px 14px; }}
.nm-convert-label {{ color: #616161; min-width: 84px; }}
.nm-convert-actions {{ display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-top: 1px solid #e0e0e0; }}
.nm-convert-run {{ border: 1px solid #1565c0; background: #1565c0; color: #fff; border-radius: 4px; padding: 4px 12px; cursor: pointer; }}
.nm-convert-run[disabled] {{ opacity: .6; cursor: default; }}
.nm-convert-close {{ border: 1px solid #cfd8dc; background: #eceff1; color: #37474f; border-radius: 4px; padding: 4px 12px; cursor: pointer; }}
.nm-convert-status {{ color: #616161; font-size: 12px; }}
.nm-convert-status.nm-convert-error {{ color: #c62828; }}
.nm-convert-report {{ margin: 0; padding: 10px 14px; border-top: 1px solid #e0e0e0; background: #fafafa;
    white-space: pre-wrap; font: 12px/1.5 ui-monospace, Menlo, Consolas, monospace; max-height: 36vh; overflow: auto; }}
.nm-cli-overlay {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,.35); z-index: 1000;
    align-items: center; justify-content: center; }}
.nm-cli-overlay.open {{ display: flex; }}
.nm-cli-box {{ width: min(900px, 90vw); max-height: 80vh; background: #fff; color: #212121; border-radius: 8px;
    box-shadow: 0 8px 32px rgba(0,0,0,.35); display: flex; flex-direction: column; font: 13px/1.5 -apple-system, "Segoe UI", sans-serif; }}
.nm-cli-head {{ display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid #e0e0e0; }}
.nm-cli-title {{ font-family: ui-monospace, Menlo, Consolas, monospace; font-weight: 600; color: #1565c0; flex: 1 1 auto;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
.nm-cli-status {{ color: #616161; font-size: 12px; white-space: nowrap; }}
.nm-cli-kill {{ border: 1px solid #ef9a9a; background: #ffebee; color: #b71c1c; border-radius: 4px; padding: 2px 10px; cursor: pointer; }}
.nm-cli-kill:hover {{ background: #ffcdd2; }}
.nm-cli-close {{ border: none; background: transparent; color: #757575; font-size: 20px; line-height: 1; cursor: pointer; padding: 0 4px; }}
.nm-cli-close:hover {{ color: #212121; }}
.nm-cli-out {{ flex: 1 1 auto; min-height: 120px; margin: 0; padding: 10px 12px; overflow: auto; white-space: pre-wrap;
    word-break: break-all; font: 12.5px/1.5 ui-monospace, Menlo, Consolas, monospace; background: #fafafa; }}
.nm-cli-foot {{ padding: 6px 12px; border-top: 1px solid #e0e0e0; color: #9e9e9e; font-size: 11px; }}
.nm-review-summary {{ display: flex; align-items: center; gap: 12px; }}
.nm-delete-current-btn {{ font-size: 12px; color: #b71c1c; border: 1px solid #ef9a9a;
                         background: #ffebee; border-radius: 4px; padding: 4px 9px; cursor: pointer; }}
.nm-delete-current-btn:hover {{ background: #ffcdd2; color: #8e0000; }}
.nm-console-btn {{ text-decoration: none; font-size: 12px; color: #1565c0; border: 1px solid #bbdefb;
                  background: #e3f2fd; border-radius: 4px; padding: 4px 10px; }}
.nm-console-btn:hover {{ background: #bbdefb; color: #0d47a1; }}
.nm-tab {{ padding: 8px 16px; cursor: pointer; border: 1px solid transparent; border-bottom: none;
           background: none; font-size: 13px; color: #666; border-radius: 4px 4px 0 0; margin-top: 4px; }}
.nm-tab:hover {{ color: #333; background: #f0f0f0; }}
.nm-tab.active {{ background: white; color: #333; border-color: #e0e0e0; font-weight: 500; }}
.nm-tab-panels {{ flex: 1 1 auto; position: relative; overflow: hidden; min-height: 0; }}
.nm-tab-panel {{ display: none; padding: 20px 20px 48px; overflow-y: auto; height: 100%;
                 box-sizing: border-box; overscroll-behavior: contain; }}
.nm-tab-panel.active {{ display: block; position: absolute; top: 0; left: 0; right: 0; bottom: 0; }}
/* 正文宽度（外观配置）：两侧留白把正文限制在 --nm-content-width 内居中；默认 100% = 铺满（和以前一样） */
#nm-panel-render {{
  padding-left: max(20px, calc((100% - var(--nm-content-width, 100%)) / 2));
  padding-right: max(20px, calc((100% - var(--nm-content-width, 100%)) / 2));
}}
/* Split view: render + source side by side */
body.nm-split .nm-tab-panels {{ display: flex; }}
body.nm-split .nm-tab-panel {{ position: static; }}
body.nm-split #nm-panel-render, body.nm-split #nm-panel-source {{ display: block !important;
    flex: 1 1 0; min-width: 0; height: 100%; }}
body.nm-split #nm-panel-source {{ border-left: 1px solid #e0e0e0; }}
body.nm-split #nm-panel-warnings {{ display: none !important; }}
/* Anchor jump offset inside the scrolling panel */
#nm-panel-render [id] {{ scroll-margin-top: 16px; }}
/* Source line jump flash highlight */
.nm-src-flash {{ position: fixed; background: rgba(255,213,79,0.4); border-radius: 3px;
                 pointer-events: none; z-index: 95; transition: opacity 0.6s ease; }}
.nm-src-flash.fade {{ opacity: 0; }}
#nm-editor-mount .CodeMirror .nm-flash-line {{ background: rgba(255,213,79,0.22); }}
@media print {{
  .nm-sidebar, .nm-sidebar-resizer, .nm-tabs,
  .nm-cmd-line, .nm-vim-search {{ display: none !important; }}
  .nm-main {{ margin-left: 0; height: auto; }}
  .nm-tab-panels {{ overflow: visible; display: block; }}
  .nm-tab-panel {{ display: none !important; height: auto; overflow: visible; position: static; }}
  .nm-tab-panel.active {{ display: block !important; }}
  body.nm-split .nm-tab-panels {{ display: block; }}
  body.nm-split #nm-panel-render, body.nm-split #nm-panel-source {{ display: block !important; }}
}}
/* Source view */
.nm-source-panel {{ background: #282c34; color: #f8f8f2; }}
.nm-source-panel pre, .nm-source-panel code {{ background: none; color: #f8f8f2; padding: 0; border-radius: 0;
    white-space: pre-wrap; font-size: 13px; line-height: 1.5; }}
.nm-source-path {{ color: #98c379; font-size: 12px; font-family: 'SFMono-Regular', Consolas, monospace;
                   margin-bottom: 12px; padding-bottom: 8px; border-bottom: 1px solid #555; }}
.nm-source-toolbar {{ position: sticky; top: 0; z-index: 20; background: #282c34;
    margin: -6px 0 10px; padding: 6px 0 10px; display: flex; align-items: center;
    gap: 6px; flex-wrap: wrap; }}
.nm-icon {{ display: inline-flex; align-items: center; justify-content: center;
    font-size: 16px; line-height: 1; }}
.nm-icon-svg {{ display: block; width: 18px; height: 18px; flex: 0 0 auto; }}
.nm-icon-btn {{ min-width: 32px; padding: 6px 8px; text-align: center; }}
.nm-source-toolbar .nm-icon-btn {{ padding: 6px; }}
.nm-source-toolbar .nm-icon-svg {{ width: 20px; height: 20px; }}
.nm-source-vim-wrap {{ font-size: 13px; color: #abb2bf; cursor: pointer; user-select: none; display: inline-flex;
    align-items: center; gap: 6px; }}
.nm-source-vim-wrap input {{ margin: 0; cursor: pointer; }}
.nm-source-save {{ padding: 6px 14px; background: #3d4451; color: #e0e0e0; border: 1px solid #5c6370;
                   border-radius: 4px; cursor: pointer; font-size: 13px; font-weight: 600; }}
.nm-source-save:hover {{ background: #4a5260; }}
.nm-source-secondary {{ padding: 6px 12px; background: #3d4451; color: #e0e0e0; border: 1px solid #5c6370;
    border-radius: 4px; cursor: pointer; font-size: 13px; }}
.nm-source-secondary:hover {{ background: #4a5260; }}
.nm-source-delete {{ color: #e5a3a3; border-color: #8b4d4d; }}
.nm-source-delete:hover {{ background: #5c3d3d; }}
.nm-source-statusbar {{ flex: 0 0 auto; display: flex; align-items: center; gap: 10px;
                        min-height: 28px; margin-top: 6px; padding: 3px 2px;
                        border-top: 1px solid #4a505c; color: #9aa4b2;
                        font-size: 12px; font-family: 'SFMono-Regular', Consolas, monospace;
                        background: #282c34; position: sticky; bottom: 0; z-index: 4; }}
.nm-source-status {{ font-size: 12px; min-height: 1.2em; flex: 0 1 auto;
                     white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.nm-source-position {{ margin-left: auto; color: #9aa4b2; font-size: 12px;
                       white-space: nowrap; }}
.nm-source-count {{ margin-left: 12px; color: #9aa4b2; font-size: 12px;
                    white-space: nowrap; }}
.nm-ro-badge {{ display: inline-block; padding: 1px 6px; border: 1px solid #5c6370;
                border-radius: 3px; color: #e5c07b; font-weight: 700; line-height: 1.3;
                background: #3d4451; }}
.nm-ro-badge[hidden] {{ display: none; }}
/* CodeMirror：避免在 display:none 中初始化后行号与正文重叠；由 JS refresh 配合 */
.nm-source-panel.nm-tab-panel {{ overflow-x: hidden; }}
/* Editable source: header is outside the CodeMirror scroll area. */
#nm-panel-source[data-nm-source-editable] {{
  flex-direction: column; overflow: hidden;
  /* 通用页签面板底部 padding 在 flex 列布局里变成状态栏下方的死空间；
     可编辑页编辑器要填满面板，收到底部。 */
  padding: 20px 20px 0;
}}
#nm-panel-source[data-nm-source-editable].active {{
  display: flex;
}}
body.nm-split #nm-panel-source[data-nm-source-editable] {{
  display: flex !important;
}}
#nm-panel-source[data-nm-source-editable] .nm-source-toolbar {{
  position: static; flex: 0 0 auto; margin: 0 0 10px; padding: 0;
}}
#nm-panel-source[data-nm-source-editable] .nm-source-path {{
  flex: 0 0 auto;
}}
#nm-panel-source[data-nm-source-editable] #nm-editor-mount {{
  flex: 1 1 auto; min-height: 0; display: flex; flex-direction: column;
}}
#nm-editor-mount .CodeMirror {{
  height: 100% !important; flex: 1 1 auto; min-height: 0;
}}
#nm-panel-source[data-nm-source-editable] #nm-editor-mount .CodeMirror-scroll {{
  height: 100% !important; min-height: 0; overflow: auto !important;
}}
#nm-editor-mount .CodeMirror {{
  border: 1px solid #444; border-radius: 4px; font-size: var(--nm-editor-size, 13px);
  height: auto !important;
}}
#nm-editor-mount .CodeMirror-scroll {{ min-height: 320px; overflow-y: auto !important; }}
#nm-editor-mount .CodeMirror-gutters {{
  background: #21222c !important; border-right: 1px solid #444 !important;
  width: auto !important; min-width: 3.2em;
}}
/* 兜底：编辑器若在隐藏时创建，行号列宽度测量可能塌成 1px（JS 侧
   scheduleRefresh 会同步重测）；最小宽度保证行号列始终可见。 */
#nm-editor-mount .CodeMirror-gutter.CodeMirror-linenumbers {{ min-width: 2.4em; }}
#nm-editor-mount .CodeMirror-linenumber {{
  color: #6272a4 !important; padding: 0 10px 0 6px !important; text-align: right;
}}
#nm-editor-mount .CodeMirror-sizer {{ min-width: 0 !important; }}
.nm-source-readonly-hint {{
  font-size: 12px; color: #bd93f9; margin-bottom: 10px; line-height: 1.5;
  padding: 8px 10px; background: #3d3f4a; border-radius: 4px; border: 1px solid #6272a4;
  flex: 0 0 auto;
}}
/* Warnings panel */
.nm-warnings-panel {{ font-size: 13px; line-height: 1.5; background: #fffaf0; color: #5f4b32; }}
.nm-review-summary {{ font-weight: 600; padding: 4px 0 10px; color: #5f4b32; }}
.nm-review-filters {{ display: flex; gap: 6px; margin-bottom: 8px; }}
.nm-review-filter {{ font-size: 12px; padding: 2px 10px; border: 1px solid #d7c9b8; border-radius: 12px;
                     background: #fff; color: #7a6a55; cursor: pointer; }}
.nm-review-filter.active {{ background: #8d6e4f; color: #fff; border-color: #8d6e4f; }}
.nm-review-item {{ display: flex; gap: 8px; padding: 4px 6px; border-left: 3px solid transparent;
                   border-radius: 2px; cursor: default; align-items: baseline; }}
.nm-review-item.has-line {{ cursor: pointer; }}
.nm-review-item:hover {{ background: #fff5e6; }}
.nm-review-item .nm-review-detail {{ margin: 4px 0 0 0; font-size: 11px; }}
.nm-review-item .nm-review-detail summary {{ cursor: pointer; color: #607d8b; }}
.nm-review-item .nm-review-detail pre {{ white-space: pre-wrap; word-break: break-all; background: #f5f7f8; padding: 6px; margin: 4px 0 0; max-height: 240px; overflow: auto; }}
.nm-review-item .nm-review-loc {{ font-family: 'SFMono-Regular', Consolas, monospace; color: #8d6e4f;
                                  min-width: 5em; text-align: right; flex: none; }}
.nm-review-item .nm-review-lvl {{ font-size: 11px; font-weight: 600; min-width: 3em; flex: none; }}
.nm-review-item.error {{ border-left-color: #c62828; }} .nm-review-item.error .nm-review-lvl {{ color: #c62828; }}
.nm-review-item.warn {{ border-left-color: #ef6c00; }} .nm-review-item.warn .nm-review-lvl {{ color: #ef6c00; }}
.nm-review-item.info {{ border-left-color: #90a4ae; }} .nm-review-item.info .nm-review-lvl {{ color: #607d8b; }}
.nm-review-item.stale {{ opacity: 0.55; }}
.nm-review-item.done {{ opacity: 0.55; }}
.nm-review-item.done .nm-review-loc::after {{ content: ' ✓已处理'; color: #7fbf7f; font-size: 11px; }}
html[lang="en"] .nm-review-item.done .nm-review-loc::after {{ content: ' ✓done'; }}
.nm-review-item.done .nm-review-msg {{ text-decoration: line-through; }}
.nm-review-group {{ font-size: 12px; font-weight: 600; color: #8d6e4f; margin: 10px 0 4px; letter-spacing: 0.02em; }}
.nm-review-item.other {{ border-left-style: dashed; }}
.nm-review-toggle {{ cursor: pointer; user-select: none; }}
.nm-review-nav {{ display: flex; align-items: center; gap: 8px; margin: 0 0 8px; }}
.nm-review-list:focus, .nm-review-list-focus {{ outline: 1px solid #90caf9; outline-offset: 2px; }}
.nm-review-list::before {{ content: '点击列表后 j/k 切换问题，Enter 定位，: 输入命令'; display: block; font-size: 11px; color: #a1887f; margin: -4px 0 6px; }}
html[lang="en"] .nm-review-list::before {{ content: 'Click list then j/k to navigate, Enter to jump, : for commands'; }}
.nm-review-nav-pos {{ font-size: 12px; color: #5f4b32; min-width: 7em; text-align: center; }}
.nm-review-item.current {{ background: #fff1d6; border-left-color: #1565c0; box-shadow: inset 3px 0 0 #1565c0; }}
.nm-review-item.current .nm-review-msg {{ font-weight: 600; color: #3e2723; }}
.nm-review-item.current::before {{ content: '▶'; color: #1565c0; flex: none; width: 1em; }}
.nm-review-item.current .nm-review-lvl::after {{ content: ' 当前'; color: #1565c0; }}
html[lang="en"] .nm-review-item.current .nm-review-lvl::after {{ content: ' current'; }}
.nm-review-nav-pos.nm-review-nav-hint {{ color: #c62828; font-weight: 600; }}
.nm-review-info.collapsed {{ display: none; }}
.nm-review-item.other .nm-review-msg {{ color: #6d5f4d; }}
.nm-quickfix-note {{ padding: 12px; color: #7a6a55; background: #fffaf0; border: 1px dashed #d7c9b8; }}
.nm-review-item.stale .nm-review-loc::after {{ content: ' 已过期'; color: #9e9e9e; font-size: 11px; }}
html[lang="en"] .nm-review-item.stale .nm-review-loc::after {{ content: ' (stale)'; }}
.nm-tab-badge {{ background: #c62828; color: #fff; border-radius: 9px; font-size: 10px;
    padding: 0 5px; margin-left: 4px; vertical-align: top; }}
.CodeMirror .nm-review-gutter {{ width: 14px; }}
.CodeMirror .nm-review-mark {{ font-weight: 700; text-align: center; cursor: help; }}
.CodeMirror .nm-review-mark.error {{ color: #c62828; }} .CodeMirror .nm-review-mark.warn {{ color: #ef6c00; }}
.CodeMirror .nm-review-line-error {{ background: rgba(198, 40, 40, 0.08); }}
.CodeMirror .nm-review-line-warn {{ background: rgba(239, 108, 0, 0.08); }}
:target {{ background-color: #fff8dc; padding-top: 20px; margin-top: -20px; }}
/* Type badges */
.nm-type-badge {{ display: inline-block; font-size: 10px; padding: 1px 5px; border-radius: 3px;
                   margin-right: 4px; font-weight: 600; vertical-align: middle; }}
.nm-type-chapter {{ background: #e8f5e9; color: #2e7d32; }}
.nm-type-label {{ background: #e3f2fd; color: #1565c0; }}
.nm-type-index {{ background: #fff3e0; color: #e65100; }}
.nm-type-dtag {{ background: #f3e5f5; color: #7b1fa2; }}
.nm-type-grep {{ background: #eceff1; color: #37474f; }}
/* Directory tree */
.nm-tree {{ list-style: none; padding-left: 0; }}
.nm-tree .nm-tree {{ padding-left: 20px; }}
.nm-tree li {{ margin: 2px 0; }}
.nm-dir > details > summary {{ cursor: pointer; font-weight: 500; padding: 2px 0; list-style: none;
                               display: flex; align-items: center; gap: 3px; }}
.nm-dir > details > summary::before {{ content: "\\1F4C1 "; }}
.nm-dir > details[open] > summary::before {{ content: "\\1F4C2 "; }}
.nm-dir-label {{ flex: 1; min-width: 0; overflow-wrap: anywhere; }}
.nm-tree-open, .nm-tree-add {{ border: 0; background: transparent; color: #1565c0; cursor: pointer; font-size: 15px;
                line-height: 1; padding: 0 3px; opacity: 0; border-radius: 3px; }}
.nm-dir > details > summary:hover .nm-tree-open,
.nm-dir > details > summary:focus-within .nm-tree-open,
.nm-dir > details > summary.nm-dir-active .nm-tree-open,
.nm-dir > details > summary:hover .nm-tree-add,
.nm-dir > details > summary:focus-within .nm-tree-add {{ opacity: 1; }}
.nm-tree-open:hover, .nm-tree-add:hover {{ color: #0d47a1; background: #e3f2fd; }}
.nm-dir > details > summary.nm-dir-active {{ background: #e8f1fc; color: #0d47a1; font-weight: 600;
                border-radius: 4px; padding: 2px 4px; margin: 0 -4px; }}
.nm-file {{ display: flex; align-items: center; gap: 3px; }}
.nm-file a {{ text-decoration: none; color: #0066cc; flex: 1; min-width: 0; overflow-wrap: anywhere; }}
.nm-file a:hover {{ text-decoration: underline; }}
.nm-file::before {{ content: "\\1F4C4 "; flex: 0 0 auto; }}
.nm-file-del {{ border: 0; background: transparent; color: #b71c1c; cursor: pointer; font-size: 15px;
                line-height: 1; padding: 0 3px; opacity: 0; }}
.nm-file:hover .nm-file-del, .nm-file:focus-within .nm-file-del {{ opacity: 1; }}
.nm-file-del:hover {{ background: #ffebee; border-radius: 3px; }}
@media (hover: none) {{
    .nm-tree-open, .nm-tree-add, .nm-file-del {{ opacity: 1; }}
}}
</style>
</head>
<body class="{body_class}" data-nm-project="{_escape(project_id)}" data-nm-page-path="{_escape(str(html_rel_path))}" data-nm-source-path="{_escape(source_path)}">
<script type="application/json" id="nm-page-meta">{profile_json}</script>
<script>
/* 页面 Profile 解析器：页面事实由模板烘焙在 nm-page-meta 里；工程号与运行时
   可编辑性是 URL 属性，在此处补齐。所有功能脚本读 window.NM_PROFILE，
   不再嗅探 URL 或 DOM 巧合。 */
window.NM_PROFILE = (function () {{
  var p = {{}};
  try {{
    p = JSON.parse(document.getElementById('nm-page-meta').textContent) || {{}};
  }} catch (e) {{ p = {{}}; }}
  if (!p.flavor) p.flavor = 'project';
  var m = (window.location.pathname || '').match(/^\\/p\\/(\\d+)\\//);
  p.project_num = m ? parseInt(m[1], 10) : null;
  if (!p.temp_key) {{
    var t = (window.location.pathname || '').match(/^\\/temp\\/([0-9a-f]{{16}})\\.html$/);
    if (t) p.temp_key = t[1];
  }}
  p.editable_runtime = !!(p.editable && (p.project_num != null || p.flavor === 'temp'));
  return p;
}})();
/* 页面级错误上报：任何脚本异常（error / unhandledrejection）都在页面底部弹一条可展开的提示，
   带文件、行号、页面与版本，点“复制”即可整段反馈。没有它，异常只是控制台里一行红字，
   用户看到的是“内容没了”。记录在 window.__nmErrors 供排查。 */
(function () {{
  var errors = window.__nmErrors = [];
  var box = null;
  function _et(k, p, fb) {{ return window.NmI18n ? window.NmI18n.t(k, p) : fb; }}
  function show(entry) {{
    if (!document.body) {{ setTimeout(function () {{ show(entry); }}, 0); return; }}
    if (!box) {{
      box = document.createElement('div');
      box.id = 'nm-error-toast';
      box.innerHTML = '<div class="nm-error-head"><span class="nm-error-count"></span>' +
        '<button type="button" class="nm-error-toggle" data-i18n="renderer.err.details">' + _et('renderer.err.details', null, '详情') + '</button>' +
        '<button type="button" class="nm-error-copy" data-i18n="renderer.err.copy">' + _et('renderer.err.copy', null, '复制') + '</button>' +
        '<button type="button" class="nm-error-close" data-i18n-aria-label="renderer.err.close" aria-label="' + _et('renderer.err.close', null, '关闭') + '">×</button></div>' +
        '<pre class="nm-error-body"></pre>';
      document.body.appendChild(box);
      box.querySelector('.nm-error-close').addEventListener('click', function () {{ box.remove(); box = null; }});
      box.querySelector('.nm-error-toggle').addEventListener('click', function () {{ box.classList.toggle('open'); }});
      box.querySelector('.nm-error-copy').addEventListener('click', function () {{
        var text = errors.map(function (e) {{ return e.text; }}).join('\\n');
        if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () {{ box.querySelector('.nm-error-copy').textContent = _et('renderer.err.copied', null, '已复制'); }});
      }});
    }}
    box.querySelector('.nm-error-count').textContent = _et('renderer.err.count', {{n: errors.length}}, '页面脚本错误 ' + errors.length + ' 处（显示可能不完整）');
    box.querySelector('.nm-error-body').textContent = errors.map(function (e) {{ return e.text; }}).join('\\n\\n');
    box.classList.add('show');
  }}
  function report(msg, src, line, col, err) {{
    var where = (src ? src.replace(/^.*\\/(_static\\/)/, '$1') : '') + (line ? ':' + line + (col ? ':' + col : '') : '');
    var page = location.pathname + location.search;
    var text = '[' + (window.NM_PROFILE && window.NM_PROFILE.flavor || 'project') + '] ' + msg + (where ? '  @ ' + where : '') + '\\n  page: ' + page + '\\n  ua: ' + navigator.userAgent;
    if (err && err.stack) text += '\\n' + String(err.stack).split('\\n').slice(0, 4).join('\\n');
    var key = msg + '|' + where;
    if (errors.some(function (e) {{ return e.key === key; }})) return;
    errors.push({{key: key, text: text}});
    try {{ console.error('[NoteManager]', msg, where); }} catch (e) {{}}
    show(errors[errors.length - 1]);
  }}
  window.__nmReportError = function (err, tag) {{
    report((tag ? '(' + tag + ') ' : '') + (err && err.message || String(err)), '', 0, 0, err);
  }};
  window.addEventListener('error', function (ev) {{
    if (!ev || !ev.message) return;
    report(ev.message, ev.filename || '', ev.lineno || 0, ev.colno || 0, ev.error);
  }});
  window.addEventListener('unhandledrejection', function (ev) {{
    var r = ev && ev.reason;
    report(_et('renderer.err.unhandled_promise', null, '未处理的 Promise 拒绝：') + (r && r.message || String(r)), '', 0, 0, r && r.stack ? r : null);
  }});
}})();
</script>
<style>
#nm-error-toast {{ position: fixed; left: 12px; bottom: 12px; z-index: 5000; max-width: min(720px, 92vw);
  background: #fff3e0; color: #4e2c00; border: 1px solid #ffb74d; border-radius: 6px;
  box-shadow: 0 6px 24px rgba(0,0,0,.18); font: 12px/1.5 -apple-system, "Segoe UI", sans-serif; display: none; }}
#nm-error-toast.show {{ display: block; }}
.nm-error-head {{ display: flex; align-items: center; gap: 8px; padding: 6px 10px; }}
.nm-error-count {{ flex: 1; font-weight: 600; }}
.nm-error-head button {{ border: 1px solid #ffb74d; background: #fff; color: #4e2c00; border-radius: 4px; padding: 1px 8px; font-size: 12px; cursor: pointer; }}
.nm-error-body {{ display: none; margin: 0; padding: 8px 10px; border-top: 1px solid #ffcc80; white-space: pre-wrap; word-break: break-all; max-height: 40vh; overflow: auto; }}
#nm-error-toast.open .nm-error-body {{ display: block; }}
.nm-mount-error {{ padding: 12px 14px; margin: 10px; border: 1px solid #ef9a9a; background: #fff4f4; color: #b71c1c; border-radius: 6px; font: 13px/1.6 -apple-system, "Segoe UI", sans-serif; line-height: 1.6; }}
</style>
<div class="nm-sidebar" tabindex="-1" aria-label="工程侧边栏" data-i18n-aria-label="renderer.sidebar.aria">
<div class="nm-sidebar-crumbs">
<a href="/" title="返回控制台" data-i18n="renderer.crumb.console" data-i18n-title="renderer.crumb.console_title">控制台</a>
<span class="nm-crumb-sep">›</span>
{project_crumb_html}{dir_crumb_html}<span class="nm-crumb-doc" id="nm-sidebar-current" title="{_escape(title)}"{doc_i18n_attr}>{_escape(doc_label)}</span>
</div>
<div class="nm-sidebar-tools">
<button type="button" id="nm-new-root" class="nm-new-note-btn nm-icon-btn" title="在当前目录新建笔记" aria-label="新建笔记" data-i18n-title="renderer.tools.new_title" data-i18n-aria-label="renderer.tools.new_aria"><span data-nm-icon="new"></span></button>
<button type="button" id="nm-trash-open" class="nm-trash-btn nm-icon-btn" title="回收站" aria-label="回收站" data-i18n-title="renderer.tools.trash_title" data-i18n-aria-label="renderer.tools.trash_aria"><span data-nm-icon="delete"></span></button>
<button type="button" id="nm-assets-open" class="nm-trash-btn nm-icon-btn" title="清理未引用图片" aria-label="资源清理" data-i18n-title="renderer.tools.assets_title" data-i18n-aria-label="renderer.tools.assets_aria"><span data-nm-icon="assets"></span></button>
</div>
<div class="nm-sidebar-search">
<div class="nm-search-box">
<input type="text" id="nm-search" placeholder="搜索..." data-i18n-placeholder="renderer.search.placeholder">
<button type="button" id="nm-search-cat-btn" class="nm-search-cat-btn" onclick="return nmToggleSearchCategories()" title="选择搜索类别" aria-haspopup="true" data-i18n="renderer.search.cat_btn" data-i18n-title="renderer.search.cat_title">类别</button>
<button class="nm-search-help" onclick="return nmHelpSearchDoc(event)" title="搜索帮助" data-i18n-title="renderer.search.help_title">?</button>
<div id="nm-search-categories" class="nm-search-cat-popup" role="menu" aria-label="搜索类别" data-i18n-aria-label="renderer.search.cat_menu_aria">
<button type="button" role="menuitem" data-search-prefix="" data-i18n="renderer.search.cat.all">全部</button>
<button type="button" role="menuitem" data-search-prefix="chapter:" data-i18n="renderer.search.cat.chapter">章节</button>
<button type="button" role="menuitem" data-search-prefix="label:" data-i18n="renderer.search.cat.label">标签</button>
<button type="button" role="menuitem" data-search-prefix="index:" data-i18n="renderer.search.cat.index">索引</button>
<button type="button" role="menuitem" data-search-prefix="dtag:" data-i18n="renderer.search.cat.dtag">标记</button>
<button type="button" role="menuitem" data-search-prefix="fn:" data-i18n="renderer.search.cat.fn">文件/目录</button>
<button type="button" role="menuitem" data-search-prefix="grep:" data-i18n="renderer.search.cat.grep">全文</button>
<button type="button" role="menuitem" data-search-prefix="dgrep:" data-i18n="renderer.search.cat.dgrep">当前目录全文</button>
</div>
</div>
<div class="nm-search-shortcut-hint">
<kbd>Ctrl/⌘ K</kbd>
<button type="button" id="nm-command-hint-btn" class="nm-shortcut-link" data-i18n="renderer.search.cmd_palette">命令面板</button>
</div>
</div>
<div class="nm-sidebar-switch">
<button id="nm-sidebar-view-toc" class="nm-sidebar-switch-btn active" data-view="toc" type="button"
        title="显示目录（Ctrl/⌘+Alt+D）" aria-keyshortcuts="Control+Alt+D Meta+Alt+D" data-i18n="renderer.sidebar.toc" data-i18n-title="renderer.sidebar.toc_title">目录</button>
<button id="nm-sidebar-view-results" class="nm-sidebar-switch-btn" data-view="results" type="button"
        title="显示搜索结果（Ctrl/⌘+Alt+F）" aria-keyshortcuts="Control+Alt+F Meta+Alt+F" data-i18n="renderer.sidebar.results" data-i18n-title="renderer.sidebar.results_title">搜索结果</button>
</div>
<div id="nm-sidebar-toc" class="nm-sidebar-toc">{toc}</div>
<div id="nm-sidebar-search-results" class="nm-sidebar-search-results"></div>
{dtag_badges}
</div>
<div id="nm-sidebar-resizer" class="nm-sidebar-resizer" role="separator"
     aria-orientation="vertical" aria-label="调整侧边栏宽度" data-i18n-aria-label="renderer.sidebar.resizer_aria" tabindex="0"></div>
<div class="nm-main">
{temp_banner_html}
<div class="nm-tabs">
<div class="nm-tabs-left">
<button class="nm-tab active" data-tab="render" data-i18n="renderer.tab.render">渲染</button>
{source_tabs_html}
</div>
<div class="nm-tabs-right">
<button type="button" class="nm-help-btn" id="nm-open-help" title="帮助：从哪开始、快捷键、命令（或按 :help）" data-i18n-title="renderer.help.btn_title" onclick="nmOpenHelp('')">?</button>
<span id="nm-page-id" class="nm-page-id" role="button" tabindex="0"
      title="当前浏览器标签页 ID；点击复制，可用于 nmr view/search --id" data-i18n="renderer.page_id.loading" data-i18n-title="renderer.page_id.title_static">页面: …</span>
{source_badge_html}
<span id="nm-reading-controls" class="nm-reading-controls"></span>
{delete_current_button}
{split_buttons_html}
</div>
</div>
<div class="nm-tab-panels">
<div id="nm-panel-render" class="nm-tab-panel active">
{body}
<div id="nm-related" class="nm-related"
     data-nm-related-src="{prefix}_index/relations.json"
     data-nm-related-path="{_escape(str(html_rel_path))}"
     data-nm-related-prefix="{prefix}"></div>
</div>
{source_panels_html}
</div>
</div>
<script type="application/json" id="nm-heading-map">{heading_map_json}</script>
{temp_monitor_script}
<script>window.NM_PREFIX="{prefix}";</script>
{cm_foot}
<script src="{prefix}_static/notemanager.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-external-editor.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-relations.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-annotations.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-drawio.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-refs.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-reading.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-command.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-cli.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-convert.js?v={asset_version}"></script>
<script src="{prefix}_static/nm-filetree.js?v={asset_version}"></script>
<script src="{prefix}_static/katex.min.js?v={asset_version}"></script>
<script src="{prefix}_static/katex-auto-render.min.js?v={asset_version}"></script>
<script src="{prefix}_static/mermaid.min.js?v={asset_version}"></script>
{extra_js_tags}
<script>
function _nmRt(key, params, fallback) {{
    return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
}}
if(typeof mermaid!=='undefined'){{
    function nmRenderMermaidError(node, title, msg) {{
        if(!node) return;
        var text = msg && msg.message ? msg.message : String(msg || 'Mermaid error');
        node.setAttribute('data-nm-mermaid-error', text);
        /* 真实的 mermaid 渲染发生在浏览器，错误也在这里产生：回灌为诊断记录
           （error，定位到块起始行），与构建期记录同列表、同过滤、同跳转。 */
        if(window.nmDiag && window.nmDiag.addRuntime) {{
            try {{
                var ln = parseInt(node.getAttribute('data-nm-line') || '0', 10) || 0;
                var src0 = node.getAttribute('data-nm-mermaid-src') || '';
                var sum0 = _nmRt('renderer.mermaid.src_summary', {{n: src0.split('\\n').length}}, '送给渲染器的源码（' + src0.split('\\n').length + ' 行）');
                window.nmDiag.addRuntime({{key: 'mermaid:' + ln + ':' + title, level: 'error', line: ln,
                    message: title + ': ' + text.replace(/\\s+/g, ' ').slice(0, 300),
                    detail: src0 ? sum0 + ':\\n' + src0 : ''}});
            }} catch (e) {{}}
        }}
        /* 把真正送给渲染器的源码也列出来：排查“编辑器预览对、页面错”这类问题时，第一件事
           就是看页面喂给 mermaid 的到底是什么（可能是被别的处理改过的文本）。 */
        var src = node.getAttribute('data-nm-mermaid-src') || '';
        var esc = function (s) {{ return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }};
        var srcSum = src ? _nmRt('renderer.mermaid.src_summary', {{n: src.split('\\n').length}}, '送给渲染器的源码（' + src.split('\\n').length + ' 行）') : '';
        node.innerHTML = '<div class="nmMermaidError"><strong>' + esc(title) + '</strong><div>' + esc(text) + '</div>' +
            (src ? '<details><summary>' + esc(srcSum) + '</summary><pre>' + esc(src) + '</pre></details>' : '') +
            '</div>';
    }}

    mermaid.initialize({{startOnLoad:false,theme:'default'}});
    mermaid.parseError = function(err, hash) {{
        var node = document.querySelector('pre.mermaid[data-mermaid-hash="' + (hash || '') + '"]');
        if(node) {{
            var msg = err && err.message ? err.message : String(err || 'Mermaid parse error');
            nmRenderMermaidError(node, _nmRt('renderer.mermaid.parse_err', null, 'Mermaid 解析错误'), msg);
        }}
    }};
    var nmMermaidPendingRoots = [];
    /* Firefox 不排版后台标签页：隐藏时量节点尺寸全是 0，mermaid 布局会报
       “Could not find a suitable point for the given distance”。隐藏时就先不渲染，
       回到前台再渲。 */
    function nmRenderMermaidNodes(root) {{
        if (document.hidden) {{
            if (!nmMermaidPendingRoots.length) {{
                document.addEventListener('visibilitychange', function () {{
                    if (document.hidden) return;
                    var roots = nmMermaidPendingRoots; nmMermaidPendingRoots = [];
                    roots.forEach(function (r) {{ nmRenderMermaidNodes(r); }});
                }});
            }}
            nmMermaidPendingRoots.push(root);
            return;
        }}
        (root || document).querySelectorAll('pre.mermaid').forEach(function(node) {{
            /* 防重：mermaid.run 完成后节点带 data-processed 且内容为 svg；
               渲染中的节点标记 busy。重复调用（DOMContentLoaded 与面板增强、
               局部刷新与页签切换的叠加）若不加防护，第二次会把第一次已生成
               的 svg 文本当源码再解析，把渲染好的图替换成解析错误框。 */
            if(node.getAttribute('data-processed')) return;
            if(node.querySelector('svg')) return;
            if(node.getAttribute('data-nm-mermaid-busy')) return;
            node.setAttribute('data-nm-mermaid-busy', 'true');
            node.setAttribute('data-nm-mermaid-root', 'true');
            var text = (node.textContent || '').trim();
            if(!text) {{ node.removeAttribute('data-nm-mermaid-busy'); return; }}
            node.setAttribute('data-nm-mermaid-src', text);
            try {{
                mermaid.parse(text).then(function() {{
                    return mermaid.run({{nodes:[node]}});
                }}).catch(function(e) {{
                    var msg = e && e.message ? e.message : String(e || 'Mermaid render error');
                    nmRenderMermaidError(node, _nmRt('renderer.mermaid.run_err', null, 'Mermaid 运行错误'), msg);
                }});
            }} catch (e) {{
                var msg = e && e.message ? e.message : String(e || 'Mermaid render error');
                nmRenderMermaidError(node, _nmRt('renderer.mermaid.syntax_err', null, 'Mermaid 语法错误'), msg);
            }}
        }});
    }}
    document.addEventListener('DOMContentLoaded', function() {{
        nmRenderMermaidNodes(document);
    }});
}}
/* 渲染面板前端增强（mermaid + KaTeX）：分屏保存后 __nmRefreshRenderPanel
   替换面板内容时会重新调用，保证新内容与首次加载同等渲染。 */
/* 代码框（GitHub/MkDocs 那种）：标题栏左边语言名、右边“复制”按钮。mermaid/drawio 不算。
   局部刷新后 __nmEnhanceRenderPanel 会再调一次：已包过的不重复包。 */
/* 复制按钮的公共部分：优先 navigator.clipboard，退回 execCommand；按钮文字给反馈 */
function nmCopyText(btn, text) {{
    function done() {{
        btn.textContent = _nmRt('renderer.code.copied', null, '已复制');
        setTimeout(function() {{ btn.textContent = _nmRt('renderer.code.copy', null, '复制'); }}, 1200);
    }}
    if(navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(text).then(done, function() {{ btn.textContent = _nmRt('renderer.code.copy_failed', null, '复制失败'); }});
    }} else {{
        var ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        try {{ document.execCommand('copy'); done(); }} catch(e) {{ btn.textContent = _nmRt('renderer.code.copy_failed', null, '复制失败'); }}
        document.body.removeChild(ta);
    }}
}}
function nmEnhanceCodeblocks(panel) {{
    if(!panel) return;
    var nodes = panel.querySelectorAll('.highlight > pre, pre.literal-block');
    Array.prototype.forEach.call(nodes, function(pre) {{
        if(pre.closest('.nm-codeblock') || pre.closest('pre.mermaid') || pre.closest('.nmMermaidError')) return;
        var wrap = document.createElement('div'); wrap.className = 'nm-codeblock';
        pre.parentNode.insertBefore(wrap, pre);
        var lang = '';
        var holder = pre.closest('.highlight');
        if(holder && holder.getAttribute('data-nm-lang')) lang = holder.getAttribute('data-nm-lang');
        else {{
            var m = (pre.className || '').match(/(?:^|\\s)code(?:\\s+([^\\s]+))?/);
            if(m) lang = m[1] || '';
        }}
        var bar = document.createElement('div'); bar.className = 'nm-codeblock-bar';
        var label = document.createElement('span'); label.className = 'nm-codeblock-lang';
        if (lang) {{
            label.textContent = lang;
        }} else {{
            var lk = pre.classList.contains('literal-block') ? 'renderer.code.text' : 'renderer.code.code';
            label.setAttribute('data-i18n', lk);
            label.textContent = _nmRt(lk, null, pre.classList.contains('literal-block') ? '文本' : '代码');
        }}
        bar.appendChild(label);
        var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'nm-codeblock-copy';
        btn.setAttribute('data-i18n', 'renderer.code.copy');
        btn.setAttribute('data-i18n-title', 'renderer.code.copy_title');
        btn.textContent = _nmRt('renderer.code.copy', null, '复制');
        btn.title = _nmRt('renderer.code.copy_title', null, '复制原始文本');
        btn.addEventListener('click', function(ev) {{
            ev.preventDefault(); ev.stopPropagation();
            nmCopyText(btn, pre.innerText.replace(/\\n$/, ''));
        }});
        bar.appendChild(btn);
        wrap.appendChild(bar);
        wrap.appendChild(pre);
    }});
}}
/* 引用框：rst 竖线行块（.line-block）与 rst/md 引用块（blockquote）包成与代码框同样的形态——标题栏
   左边“引用”、右边“复制”按钮复制引用文字；正文按正常文字显示（行内格式照旧），不再是一块叠上去
   的奶油色面板。只包最外层，嵌套的引用留一道细线表示层级。局部刷新后 __nmEnhanceRenderPanel 会
   再调一次：已包过的不重复包。 */
function nmQuoteText(node) {{
    if(node.classList.contains('line-block')) {{
        return Array.prototype.map.call(node.querySelectorAll('.line'), function(l) {{ return l.innerText.trim(); }}).join('\\n');
    }}
    return node.innerText.trim();
}}
function nmEnhanceQuoteblocks(panel) {{
    if(!panel) return;
    var nodes = panel.querySelectorAll('blockquote, .line-block');
    Array.prototype.forEach.call(nodes, function(node) {{
        if(node.closest('.nm-quoteblock')) return;
        if(node.parentElement && node.parentElement.closest('blockquote, .line-block')) return;
        var wrap = document.createElement('div'); wrap.className = 'nm-quoteblock';
        node.parentNode.insertBefore(wrap, node);
        var bar = document.createElement('div'); bar.className = 'nm-quoteblock-bar';
        var label = document.createElement('span'); label.className = 'nm-quoteblock-label';
        label.setAttribute('data-i18n', 'renderer.quote.title');
        label.textContent = _nmRt('renderer.quote.title', null, '引用');
        bar.appendChild(label);
        var btn = document.createElement('button'); btn.type = 'button'; btn.className = 'nm-quoteblock-copy';
        btn.setAttribute('data-i18n', 'renderer.code.copy');
        btn.setAttribute('data-i18n-title', 'renderer.quote.copy_title');
        btn.textContent = _nmRt('renderer.code.copy', null, '复制');
        btn.title = _nmRt('renderer.quote.copy_title', null, '复制引用文字');
        btn.addEventListener('click', function(ev) {{
            ev.preventDefault(); ev.stopPropagation();
            nmCopyText(btn, nmQuoteText(node));
        }});
        bar.appendChild(btn);
        wrap.appendChild(bar);
        wrap.appendChild(node);
    }});
}}
function nmEnhanceRenderPanel(panel) {{
    try {{ nmEnhanceCodeblocks(panel); }} catch (e) {{}}
    try {{ nmEnhanceQuoteblocks(panel); }} catch (e) {{}}
    if(window.NmI18n && typeof window.NmI18n.applyDom === 'function' && panel) {{
        try {{ window.NmI18n.applyDom(panel); }} catch (e) {{}}
    }}
    if(typeof window.nmEnhanceTables === 'function') {{
        try {{ window.nmEnhanceTables(panel); }} catch (e) {{}}
    }}
    if(typeof mermaid !== 'undefined' && typeof nmRenderMermaidNodes === 'function') {{
        try {{ nmRenderMermaidNodes(panel); }} catch (e) {{}}
    }}
    if(typeof nmRenderDrawioNodes === 'function') {{
        try {{ nmRenderDrawioNodes(panel); }} catch (e) {{}}
    }}
    if(typeof nmAnnotateImages === 'function') {{
        try {{ nmAnnotateImages(panel); nmAnnotateDrawio(panel); }} catch (e) {{}}
    }}
    if(typeof renderMathInElement !== 'undefined' && panel) {{
        try {{
            renderMathInElement(panel, {{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}},{{left:'\\\\[',right:'\\\\]',display:true}},{{left:'\\\\(',right:'\\\\)',display:false}},{{left:'\\\\begin{{equation*}}',right:'\\\\end{{equation*}}',display:true}},{{left:'\\\\begin{{equation}}',right:'\\\\end{{equation}}',display:true}},{{left:'\\\\begin{{align*}}',right:'\\\\end{{align*}}',display:true}},{{left:'\\\\begin{{align}}',right:'\\\\end{{align}}',display:true}}],throwOnError:false,strict:'ignore'}});
        }} catch (e) {{}}
    }}
}}
window.__nmEnhanceRenderPanel = nmEnhanceRenderPanel;
/* 首次加载也要包代码框和引用框（其它增强由各自脚本在 DOMContentLoaded 时自己做） */
(function () {{
    function run() {{
        var panel = document.getElementById('nm-panel-render');
        try {{ nmEnhanceCodeblocks(panel); }} catch (e) {{}}
        try {{ nmEnhanceQuoteblocks(panel); }} catch (e) {{}}
    }}
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () {{ setTimeout(run, 0); }});
    else setTimeout(run, 0);
}})();
</script>
<style>
.nm-codeblock {{ margin: 1em 0; border: 1px solid #e0e4e8; border-radius: 6px; background: #f6f8fa; overflow: hidden; }}
.nm-codeblock-bar {{ display: flex; align-items: center; justify-content: space-between; padding: 3px 10px;
    font-size: 11px; color: #6a737d; border-bottom: 1px solid #e0e4e8; background: #eef1f4; user-select: none; }}
.nm-codeblock-lang {{ font-family: 'SFMono-Regular', Consolas, monospace; }}
.nm-codeblock-copy {{ border: 1px solid #cfd8dc; background: #fff; border-radius: 4px; padding: 1px 8px; font-size: 11px;
    cursor: pointer; color: #37474f; }}
.nm-codeblock-copy:hover {{ background: #f0f4f6; }}
#nm-panel-render .nm-codeblock pre, #nm-panel-render .nm-codeblock .highlight pre,
#nm-panel-render .nm-codeblock .highlight {{ margin: 0; border: 0; background: transparent; box-shadow: none;
    padding: 10px 12px; }}
.nm-codeblock .highlight {{ margin: 0; background: transparent; }}
/* 引用框：与代码框同一形态，底色偏暖以示区别；正文就是正常文字，不带底色、不带左边线 */
.nm-quoteblock {{ margin: 1em 0; border: 1px solid #e6e0d2; border-radius: 6px; background: #fcfbf7; overflow: hidden; }}
.nm-quoteblock-bar {{ display: flex; align-items: center; justify-content: space-between; padding: 3px 10px;
    font-size: 11px; color: #6a737d; border-bottom: 1px solid #e6e0d2; background: #f6f3ec; user-select: none; }}
.nm-quoteblock-label {{ font-weight: 600; color: #555; }}
.nm-quoteblock-copy {{ border: 1px solid #cfd8dc; background: #fff; border-radius: 4px; padding: 1px 8px; font-size: 11px;
    cursor: pointer; color: #37474f; }}
.nm-quoteblock-copy:hover {{ background: #f0f4f6; }}
#nm-panel-render .nm-quoteblock blockquote, #nm-panel-render .nm-quoteblock .line-block {{
    margin: 0; padding: 8px 14px; border: 0; background: transparent; color: inherit;
    width: auto; font-size: inherit; line-height: inherit; box-sizing: border-box; }}
#nm-panel-render .nm-quoteblock blockquote > p:first-child, #nm-panel-render .nm-quoteblock .line-block > .line:first-child {{ margin-top: 0; }}
#nm-panel-render .nm-quoteblock blockquote > p:last-child, #nm-panel-render .nm-quoteblock .line-block > .line:last-child {{ margin-bottom: 0; }}
/* 引用块里的竖线行块（缩进写的 | 行，docutils 解析成 blockquote 套 line-block）是同一段引文：
   没有自己的边线与内边距，由外面的引用块统一留白 */
#nm-panel-render .nm-quoteblock blockquote .line-block {{ padding: 0; margin: 0; border: 0; }}
/* 嵌套引用（引用里的引用）：只留一道细线表示层级 */
#nm-panel-render .nm-quoteblock > blockquote blockquote, #nm-panel-render .nm-quoteblock .line-block .line-block {{
    margin: .4em 0 .2em; padding: .1em 0 .1em .8em; border-left: 2px solid #e0d8c6; background: transparent; }}
.nmMermaidError details {{ text-align: left; margin-top: 6px; font-size: 12px; }}
.nmMermaidError summary {{ cursor: pointer; color: #555; }}
.nmMermaidError pre {{ white-space: pre; overflow-x: auto; font-size: 12px; margin: 4px 0 0; }}
.nmMermaidError {{
    border: 1px solid #f0b8b8;
    background: #fff4f4;
    color: #8f2d2d;
    padding: 10px 12px;
    border-radius: 6px;
    font-family: sans-serif;
    line-height: 1.5;
}}
.nmMermaidError strong {{
    display: block;
    margin-bottom: 4px;
}}
</style>
<script>
/* Tab switching */
document.querySelectorAll('.nm-tab').forEach(function(tab){{
    tab.addEventListener('click',function(){{
        var name=this.getAttribute('data-tab');
        document.querySelectorAll('.nm-tab').forEach(function(t){{t.classList.remove('active');}});
        document.querySelectorAll('.nm-tab-panel').forEach(function(p){{p.classList.remove('active');}});
        this.classList.add('active');
        document.getElementById('nm-panel-'+name).classList.add('active');
    }});
}});
/* 搜索类别按钮：选择后替换/添加搜索前缀，完整语法在帮助里。 */
function nmToggleSearchCategories(){{
    var p=document.getElementById('nm-search-categories');
    if (p) p.classList.toggle('show');
    return false;
}}
function nmChooseSearchCategory(prefix){{
    var input=document.getElementById('nm-search');
    if (!input) return false;
    var value=String(input.value || '');
    var types=['chapter:','label:','index:','dtag:','fname:','fn:','grep:','dgrep:'];
    var rest=value;
    for (var i=0;i<types.length;i++) {{
        if (value.toLowerCase().indexOf(types[i]) === 0) {{
            rest=value.slice(types[i].length);
            break;
        }}
    }}
    input.value=(prefix || '') + rest;
    input.focus();
    try {{ input.setSelectionRange(input.value.length, input.value.length); }} catch (e) {{}}
    var p=document.getElementById('nm-search-categories');
    if (p) p.classList.remove('show');
    input.dispatchEvent(new Event('input', {{bubbles:true}}));
    return false;
}}
/* 帮助入口（页面右上角 ?、主页新手引导、控制台链接）：复用同一个帮助窗口（命名 nm-help），
   按主题定位；nmHelp 由平台脚本提供，缺失时退化为直接打开帮助首页。 */
function nmOpenHelp(topic) {{
    topic = topic || '';
    try {{
      var from = encodeURIComponent(location.href);
      var url = '/help/index.html?' + (topic ? 'q=' + encodeURIComponent(topic) + '&' : '') + 'from=' + from;
      if (window.nmHelp && typeof window.nmHelp.open === 'function' && topic) {{ window.nmHelp.open(topic); return false; }}
      var w = window.open(url, 'nm-help'); if (w && w.focus) w.focus();
    }} catch (e) {{}}
    return false;
}}
/* 搜索提示 → 帮助：复用同一个帮助窗口（命名 nm-help），按主题定位到“搜索”一节 */
function nmHelpSearchDoc(ev){{
    try {{
      var topic=_nmRt('renderer.help.topic_search', null, '搜索');
      if (window.nmHelp && typeof window.nmHelp.open === 'function') {{ window.nmHelp.open(topic); }}
      else {{ var w=window.open('/help/index.html?q='+encodeURIComponent(topic)+'&from='+encodeURIComponent(location.href),'nm-help'); if (w) w.focus(); }}
      var p=document.getElementById('nm-search-categories'); if (p) p.classList.remove('show');
    }} catch (e) {{}}
    return false;
}}
document.addEventListener('click',function(e){{
    var cat = e.target.closest && e.target.closest('[data-search-prefix]');
    if (cat) {{ nmChooseSearchCategory(cat.getAttribute('data-search-prefix') || ''); return; }}
    if(!e.target.closest('.nm-sidebar-search')){{
        var p=document.getElementById('nm-search-categories');
        if(p)p.classList.remove('show');
    }}
}});
/* Math rendering: 首次加载只做 KaTeX；mermaid 由 DOMContentLoaded 统一渲染，
   保存后的局部刷新走 __nmEnhanceRenderPanel（带防重）。 */
if(typeof renderMathInElement!=='undefined')renderMathInElement(document.getElementById('nm-panel-render'),{{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}},{{left:'\\\\[',right:'\\\\]',display:true}},{{left:'\\\\(',right:'\\\\)',display:false}},{{left:'\\\\begin{{equation*}}',right:'\\\\end{{equation*}}',display:true}},{{left:'\\\\begin{{equation}}',right:'\\\\end{{equation}}',display:true}},{{left:'\\\\begin{{align*}}',right:'\\\\end{{align*}}',display:true}},{{left:'\\\\begin{{align}}',right:'\\\\end{{align}}',display:true}}],throwOnError:false,strict:'ignore'}});
</script>
</body>
</html>
"""


_WARN_LINE_RE = re.compile(r"(?:第|line\s*)(\d+)\s*行?", re.I)


def _warn_line(message: str) -> int:
    m = _WARN_LINE_RE.search(message or "")
    return int(m.group(1)) if m else 0


def _escape(text: str) -> str:
    """Escape HTML special characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")

