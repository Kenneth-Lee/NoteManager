"""Mobile / offline zip export: single page at a time — search only on index.html."""

import json

from notemanager import i18n
from notemanager.renderer.template import _static_prefix


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _resolve_export_lang(lang: str | None) -> str:
    if lang:
        mode = i18n.normalize_lang_mode(lang)
        if mode in i18n.SUPPORTED_LANGS:
            return mode
    return i18n.get_language()


def wrap_export_index_html(title: str, tree_html: str, *, lang: str | None = None) -> str:
    """首页：唯一提供全局查找与文档树；无弹层、无 KaTeX（首页无公式正文）。"""
    active_lang = _resolve_export_lang(lang)
    html_lang = i18n.html_lang_attr(active_lang)
    title_esc = _escape(title)
    lead_html = i18n.t("export.index.lead_html", lang=active_lang)
    search_title = _escape(i18n.t("export.index.search_title", lang=active_lang))
    search_hint_html = i18n.t("export.index.search_hint_html", lang=active_lang)
    search_ph = _escape(i18n.t("export.index.search_placeholder", lang=active_lang))
    grep_cancel = _escape(i18n.t("export.index.grep_cancel", lang=active_lang))
    docs_title = _escape(i18n.t("export.index.docs_title", lang=active_lang))
    return f"""<!DOCTYPE html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title_esc}</title>
<link rel="stylesheet" href="_static/export.css">
</head>
<body class="nm-export nm-export-index">
<header class="nm-exp-header nm-exp-header-index">
  <span class="nm-exp-title">{title_esc}</span>
</header>
<main class="nm-exp-main nm-exp-index-main">
  <p class="nm-exp-index-lead">{lead_html}</p>
  <section class="nm-exp-block" aria-labelledby="nm-h-search">
    <h2 id="nm-h-search" class="nm-exp-block-title">{search_title}</h2>
    <p class="nm-exp-muted">{search_hint_html}</p>
    <input type="search" id="nm-export-search-input" class="nm-exp-search-input" placeholder="{search_ph}" autocomplete="off">
    <div id="nm-export-grep-status" class="nm-exp-grep-status"></div>
    <button type="button" id="nm-export-grep-cancel" class="nm-exp-grep-cancel" hidden>{grep_cancel}</button>
    <div id="nm-export-search-results" class="nm-exp-search-results"></div>
  </section>
  <section class="nm-exp-block" aria-labelledby="nm-h-tree">
    <h2 id="nm-h-tree" class="nm-exp-block-title">{docs_title}</h2>
    <div class="nm-exp-tree-wrap">{tree_html}</div>
  </section>
</main>
<script>window.NM_PREFIX="";</script>
<script src="_static/export-search.js"></script>
<script src="_static/export.js"></script>
</body>
</html>
"""


def wrap_export_note_html(
    body: str,
    title: str,
    html_rel_path: str,
    *,
    toc: str = "",
    lang: str | None = None,
) -> str:
    """笔记页：仅顶栏「首页」+ 标题；本页目录用 details 内联；无查找、无弹层。

    ``id="nm-panel-render"`` 供 ``build_index`` 使用。
    """
    active_lang = _resolve_export_lang(lang)
    html_lang = i18n.html_lang_attr(active_lang)
    prefix = _static_prefix(html_rel_path)
    title_esc = _escape(title)
    meta = json.dumps({"rel_path": html_rel_path.replace("\\", "/")}, ensure_ascii=False)
    toc_summary = _escape(i18n.t("export.note.toc_summary", lang=active_lang))
    home_label = _escape(i18n.t("export.note.home", lang=active_lang))
    mermaid_parse_err = json.dumps(i18n.t("export.mermaid.parse_err", lang=active_lang), ensure_ascii=False)
    mermaid_runtime_err = json.dumps(i18n.t("export.mermaid.runtime_err", lang=active_lang), ensure_ascii=False)
    mermaid_syntax_err = json.dumps(i18n.t("export.mermaid.syntax_err", lang=active_lang), ensure_ascii=False)
    toc_block = ""
    if toc.strip():
        toc_block = f"""<details class="nm-exp-toc-details">
<summary class="nm-exp-toc-summary">{toc_summary}</summary>
<div class="nm-exp-toc-inner">{toc}</div>
</details>
"""

    return f"""<!DOCTYPE html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title_esc}</title>
<link rel="stylesheet" href="{prefix}_static/export.css">
<link rel="stylesheet" href="{prefix}_static/preformatted.css">
<link rel="stylesheet" href="{prefix}_static/katex.min.css">
</head>
<body class="nm-export nm-export-note">
<header class="nm-exp-header">
  <a class="nm-exp-home" href="{prefix}index.html">{home_label}</a>
  <span class="nm-exp-title">{title_esc}</span>
</header>
<main class="nm-exp-main">
{toc_block}<div id="nm-panel-render" class="nm-exp-body">
{body}
</div>
</main>
<script type="application/json" id="nm-export-meta">{meta}</script>
<script>window.NM_PREFIX={json.dumps(prefix)};</script>
<script src="{prefix}_static/katex.min.js"></script>
<script src="{prefix}_static/katex-auto-render.min.js"></script>
<script src="{prefix}_static/mermaid.min.js"></script>
<script>
if(typeof mermaid!=="undefined"){{
    function nmRenderMermaidError(node, title, msg) {{
        if(!node) return;
        var text = msg && msg.message ? msg.message : String(msg || 'Mermaid error');
        node.setAttribute('data-nm-mermaid-error', text);
        node.innerHTML = '<div class="nmMermaidError"><strong>' + title + '</strong><div>' + text + '</div></div>';
    }}
    mermaid.initialize({{startOnLoad:false,theme:"default"}});
    mermaid.parseError = function(err, hash) {{
        var node = document.querySelector('pre.mermaid[data-mermaid-hash="' + (hash || '') + '"]');
        if(node) {{
            var msg = err && err.message ? err.message : String(err || 'Mermaid parse error');
            nmRenderMermaidError(node, {mermaid_parse_err}, msg);
        }}
    }};
    document.addEventListener('DOMContentLoaded', function() {{
        document.querySelectorAll('pre.mermaid').forEach(function(node) {{
            node.setAttribute('data-nm-mermaid-root', 'true');
            var text = (node.textContent || '').trim();
            if(!text) return;
            try {{
                mermaid.parse(text).then(function() {{
                    return mermaid.run({{nodes:[node]}});
                }}).catch(function(e) {{
                    var msg = e && e.message ? e.message : String(e || 'Mermaid render error');
                    nmRenderMermaidError(node, {mermaid_runtime_err}, msg);
                }});
            }} catch (e) {{
                var msg = e && e.message ? e.message : String(e || 'Mermaid render error');
                nmRenderMermaidError(node, {mermaid_syntax_err}, msg);
            }}
        }});
    }});
}}
</script>
<style>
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
if(typeof renderMathInElement!=="undefined")renderMathInElement(document.getElementById("nm-panel-render"),{{delimiters:[{{left:"$$",right:"$$",display:true}},{{left:"$",right:"$",display:false}},{{left:"\\\\[",right:"\\\\]",display:true}},{{left:"\\\\(",right:"\\\\)",display:false}},{{left:"\\\\begin{{equation*}}",right:"\\\\end{{equation*}}",display:true}},{{left:"\\\\begin{{equation}}",right:"\\\\end{{equation}}",display:true}},{{left:"\\\\begin{{align*}}",right:"\\\\end{{align*}}",display:true}},{{left:"\\\\begin{{align}}",right:"\\\\end{{align}}",display:true}}],throwOnError:false,strict:"ignore"}});
</script>
</body>
</html>
"""
