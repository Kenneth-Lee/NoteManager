"""Renderer shell & offline export domain message catalog (`zh` / `en`)."""

from __future__ import annotations

MESSAGES: dict[str, dict[str, str]] = {
    "renderer.tab.render": {
        "zh": "渲染",
        "en": "Render",
    },
    "renderer.tab.source": {
        "zh": "源文件",
        "en": "Source",
    },
    "renderer.tab.diagnostics": {
        "zh": "诊断",
        "en": "Diagnostics",
    },
    "renderer.code.copy": {
        "zh": "复制",
        "en": "Copy",
    },
    "renderer.code.copied": {
        "zh": "已复制",
        "en": "Copied",
    },
    "renderer.quote.title": {
        "zh": "引用",
        "en": "Quote",
    },
    "renderer.code.text": {
        "zh": "文本",
        "en": "Text",
    },
    "renderer.code.code": {
        "zh": "代码",
        "en": "Code",
    },
    "renderer.code.copy_failed": {
        "zh": "复制失败",
        "en": "Copy failed",
    },
    "renderer.code.copy_title": {
        "zh": "复制原始文本",
        "en": "Copy raw text",
    },
    "renderer.quote.copy_title": {
        "zh": "复制引用文字",
        "en": "Copy quoted text",
    },
    "renderer.diag.no_issues": {
        "zh": "未发现问题",
        "en": "No issues found",
    },
    "overview.root_dir": {
        "zh": "根目录",
        "en": "Root",
    },
    "overview.default_title": {
        "zh": "项目概览",
        "en": "Project Overview",
    },
    "overview.kind.directory": {
        "zh": "目录",
        "en": "Directory",
    },
    "overview.kind.tag": {
        "zh": "标签",
        "en": "Tag",
    },
    "overview.kind.index": {
        "zh": "索引",
        "en": "Index",
    },
    "overview.kind.chapter": {
        "zh": "章节",
        "en": "Section",
    },
    "overview.kind.document": {
        "zh": "文档",
        "en": "Document",
    },
    "overview.kind.other": {
        "zh": "其他",
        "en": "Other",
    },
    "export.progress.scanned": {
        "zh": "  已扫描 {count} 个源文件",
        "en": "  Scanned {count} source files",
    },
    "export.progress.converting": {
        "zh": "  语法转换 {done}/{total}…",
        "en": "  Converting {done}/{total}…",
    },
    "export.progress.converted": {
        "zh": "  语法转换完成 ({count} 个文件)",
        "en": "  Converted {count} files",
    },
    "export.progress.refs": {
        "zh": "  解析标签与交叉引用…",
        "en": "  Resolving labels and cross-references…",
    },
    "export.progress.index": {
        "zh": "  构建搜索索引…",
        "en": "  Building search index…",
    },
    "export.progress.static": {
        "zh": "  写入导出静态资源…",
        "en": "  Writing exported static assets…",
    },
    "export.progress.assets": {
        "zh": "  同步工程内图片等资源…",
        "en": "  Copying project assets…",
    },
    "export.err.dir_not_found": {
        "zh": "工程目录不存在: {root}",
        "en": "Project directory does not exist: {root}",
    },
    "export.index.lead_html": {
        "zh": "打开一篇笔记后，屏幕只显示该篇内容。若要<strong>再次查找其他笔记</strong>，请点笔记页顶栏的<strong>首页</strong>回到本页。",
        "en": "When a note is opened, only that note is shown. To <strong>search for other notes</strong>, tap <strong>Home</strong> in the top bar.",
    },
    "export.index.search_title": {
        "zh": "查找",
        "en": "Search",
    },
    "export.index.search_hint_html": {
        "zh": "支持 <code>chapter:</code> / <code>label:</code> / <code>index:</code> / <code>dtag:</code> / <code>fname:</code> / <code>grep:</code>。",
        "en": "Supports <code>chapter:</code> / <code>label:</code> / <code>index:</code> / <code>dtag:</code> / <code>fname:</code> / <code>grep:</code>.",
    },
    "export.index.search_placeholder": {
        "zh": "关键词 或 chapter: / label: / dtag: / index: / grep:",
        "en": "Keywords or chapter: / label: / dtag: / index: / grep:",
    },
    "export.index.grep_cancel": {
        "zh": "中止 grep",
        "en": "Cancel grep",
    },
    "export.index.docs_title": {
        "zh": "文档列表",
        "en": "Documents",
    },
    "export.note.toc_summary": {
        "zh": "本页目录",
        "en": "On this page",
    },
    "export.note.home": {
        "zh": "首页",
        "en": "Home",
    },
    "export.mermaid.parse_err": {
        "zh": "Mermaid 解析错误",
        "en": "Mermaid parse error",
    },
    "export.mermaid.runtime_err": {
        "zh": "Mermaid 运行错误",
        "en": "Mermaid runtime error",
    },
    "export.mermaid.syntax_err": {
        "zh": "Mermaid 语法错误",
        "en": "Mermaid syntax error",
    },
}
