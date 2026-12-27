"""Lightweight syntax checking for NoteManager source files."""

from __future__ import annotations

import io
import json
import re
import subprocess
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from docutils.core import publish_doctree

from notemanager import i18n
from notemanager.renderer.md_renderer import render_md


SUPPORTED_MARKDOWN_SUFFIXES = {".md", ".markdown", ".mdown"}
SUPPORTED_RST_SUFFIXES = {".rst"}
CHECK_SCOPES = {"all", "math", "mermaid"}
INPUT_FORMATS = {"md", "rst", "mermaid", "math"}


@dataclass(frozen=True)
class Diagnostic:
    """Single source-level syntax problem discovered while checking a file."""

    path: str
    line: int
    kind: str
    message: str

    def format(self) -> str:
        return f"{self.path}:{self.line}: {self.kind}: {self.message}"


def _extract_line_number_from_warning(line: str) -> int:
    m = re.search(r"(?P<line>\d+)", line)
    if not m:
        return 1
    return int(m.group("line"))


def _parse_rst_warnings(source: str, path: str, warning_text: str) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for raw in warning_text.splitlines():
        text = raw.strip()
        if not text:
            continue
        line = _extract_line_number_from_warning(text)
        if text.startswith("<string>"):
            text = text.split(":", 2)[-1].strip()
        if not text:
            continue
        kind = "RST"
        if "WARNING" in text.upper():
            kind = "RST Warning"
        elif "ERROR" in text.upper() or "SEVERE" in text.upper():
            kind = "RST Error"
        diagnostics.append(Diagnostic(path=path, line=line, kind=kind, message=text))
    return diagnostics


def _check_markdown_math(content: str, path: str) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    lines = content.splitlines()

    odd_dollar = 0
    dol_line = 1
    for i, line in enumerate(lines, start=1):
        count = len(re.findall(r"(?<!\\)\$\$", line))
        if count % 2:
            odd_dollar += count
            dol_line = i
    if odd_dollar % 2:
        diagnostics.append(
            Diagnostic(
                path=path,
                line=dol_line,
                kind="Markdown Math",
                message=i18n.t("check.math.unclosed_dollar"),
            )
        )

    env_stack: list[tuple[str, int]] = []
    env_re = re.compile(r"(?<!\\)\\begin\s*\{(\w+\*?)\}")
    end_re = re.compile(r"(?<!\\)\\end\s*\{(\w+\*?)\}")
    for i, line in enumerate(lines, start=1):
        for env_match in env_re.finditer(line):
            env_stack.append((env_match.group(1), i))
        for end_match in end_re.finditer(line):
            env_name = end_match.group(1)
            if not env_stack:
                diagnostics.append(
                    Diagnostic(
                        path=path,
                        line=i,
                        kind="Markdown Math",
                        message=i18n.t("check.math.unmatched_end", env=env_name),
                    )
                )
                continue
            open_name, open_line = env_stack.pop()
            if open_name != env_name:
                diagnostics.append(
                    Diagnostic(
                        path=path,
                        line=i,
                        kind="Markdown Math",
                        message=i18n.t(
                            "check.math.mismatched_env",
                            line=open_line,
                            open_env=open_name,
                            close_env=env_name,
                        ),
                    )
                )
    for env_name, env_line in env_stack:
        diagnostics.append(
            Diagnostic(
                path=path,
                line=env_line,
                kind="Markdown Math",
                message=i18n.t("check.math.unclosed_env", env=env_name),
            )
        )

    # Inline/Display math in \( ... \), \[ ... \]
    for open_pat, close_pat, open_token, close_token, label_key in (
        (r"(?<!\\)\\\(", r"(?<!\\)\\\)", r"\(", r"\)", "check.math.label_inline"),
        (r"(?<!\\)\\\[", r"(?<!\\)\\\]", r"\[", r"\]", "check.math.label_display"),
    ):
        label = i18n.t(label_key)
        opens = []
        for i, line in enumerate(lines, start=1):
            for match in re.finditer(open_pat, line):
                opens.append((i, match.start()))
            for match in re.finditer(close_pat, line):
                if not opens:
                    diagnostics.append(
                        Diagnostic(
                            path=path,
                            line=i,
                            kind="Markdown Math",
                            message=i18n.t("check.math.missing_open", label=label, token=open_token),
                        )
                    )
                    continue
                opens.pop()
        while opens:
            line, _ = opens.pop()
            diagnostics.append(
                Diagnostic(
                    path=path,
                    line=line,
                    kind="Markdown Math",
                    message=i18n.t("check.math.missing_close", label=label, token=close_token),
                )
            )

    return diagnostics


_MD_MERMAID_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*mermaid\b[^\n]*\n([\s\S]*?)^[ \t]*\1[ \t]*$", re.M | re.I)
_RST_MERMAID_DIRECTIVE_RE = re.compile(r"^\.\.\s+(?:(?:code-block|code)::\s*mermaid|mermaid::?)\s*$", re.I)
_RST_ANY_DIRECTIVE_RE = re.compile(r"^\.\.\s+[\w-]+::")


def _rst_mermaid_blocks(content: str) -> list[tuple[int, str]]:
    """reST 里的 mermaid 块（指令所在行, 内容）。

    逐行扫，跳过字面块（``::`` 之后缩进的内容）和其它指令的缩进正文：在字面块里演示
    ``.. mermaid::`` 是文字，不是块。"""
    lines = content.split("\n")
    out: list[tuple[int, str]] = []
    opaque = -1          # 正在一个“内容是文字”的块里（该块起始缩进）
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        indent = len(line) - len(line.lstrip())
        if opaque >= 0:
            if indent > opaque:
                i += 1
                continue
            opaque = -1
        stripped = line.strip()
        if _RST_MERMAID_DIRECTIVE_RE.match(stripped):
            start = i + 1
            i += 1
            body: list[str] = []
            while i < len(lines):
                nxt = lines[i]
                if nxt.strip() and (len(nxt) - len(nxt.lstrip())) <= indent:
                    break
                body.append(nxt)
                i += 1
            out.append((start, _dedent_block("\n".join(body))))
            continue
        if _RST_ANY_DIRECTIVE_RE.match(stripped) or stripped.endswith("::"):
            opaque = indent          # 这个指令/字面块的缩进正文都是文字
        i += 1
    return out


def _dedent_block(text: str) -> str:
    lines = [l for l in text.split("\n") if l.strip()]
    if not lines:
        return ""
    indent = min(len(l) - len(l.lstrip()) for l in lines)
    return "\n".join(l[indent:] if len(l) > indent else "" for l in lines).strip("\n")


def _iter_mermaid_blocks(content: str, fmt: str) -> list[tuple[int, str]]:
    """源码里的 mermaid 块（起始行, 内容）。按源码找，不依赖渲染结果：围栏语言写错、内容以
    未知图类型开头时也照样交给 mermaid 解析，笔误才能被报出来（以前靠内容关键字白名单，
    ``sflowchart`` 这类笔误整块静默消失）。"""
    blocks: list[tuple[int, str]] = []
    if fmt == "md":
        for m in _MD_MERMAID_FENCE_RE.finditer(content):
            line = content.count("\n", 0, m.start()) + 1
            blocks.append((line, m.group(2).strip("\n")))
    else:
        blocks.extend(_rst_mermaid_blocks(content))
    return blocks


def _check_mermaid_blocks(blocks: list[tuple[int, str]], path: str, label: str = "Markdown") -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for start_line, block_code in blocks:
        block_code = block_code.strip()
        if not block_code:
            continue
        for msg in _run_mermaid_parse(block_code):
            if _is_ignorable_mermaid_runtime_noise(msg):
                continue
            kind, text = _classify_mermaid_message(msg, label)
            diagnostics.append(
                Diagnostic(
                    path=path,
                    line=start_line,
                    kind=kind,
                    message=text,
                )
            )
    return diagnostics


def _check_markdown_mermaid(content: str, path: str) -> list[Diagnostic]:
    """检查 Markdown 里的 mermaid 围栏（按源码找块，见 _iter_mermaid_blocks）。"""
    return _check_mermaid_blocks(_iter_mermaid_blocks(content, "md"), path)


def _check_rst_mermaid(content: str, path: str) -> list[Diagnostic]:
    """检查 reST 里的 mermaid 块（``.. mermaid::`` 和 ``.. code-block:: mermaid``）。"""
    return _check_mermaid_blocks(_iter_mermaid_blocks(content, "rst"), path, "RST")


def _classify_mermaid_message(msg: str, label: str = "Markdown") -> tuple[str, str]:
    lowered = msg.lower()
    runtime_markers = (
        "addhook is not a function",
        "sanitize is not a function",
        "document is not defined",
        "window is not defined",
        "structuredclone is not defined",
        "运行时缺失",
        "运行环境缺失",
        "解析器执行失败",
        "输出不可解析",
        "mermaid runtime missing",
        "mermaid parser execution failed",
        "mermaid parser returned unparseable output",
    )
    if any(marker in lowered for marker in runtime_markers):
        return (
            f"{label} Mermaid Runtime",
            i18n.t("check.mermaid.runtime_err", msg=msg),
        )
    if "parse error" in lowered:
        return (f"{label} Mermaid", i18n.t("check.mermaid.syntax_err", msg=msg))
    return (f"{label} Mermaid", i18n.t("check.mermaid.generic_err", msg=msg))


def _is_ignorable_mermaid_runtime_noise(msg: str) -> bool:
    lowered = msg.lower()
    # Known Node sandbox-only noise: these do not indicate source syntax issues.
    markers = (
        "addhook is not a function",
        "sanitize is not a function",
        "createdocument is not a function",
        "document is not defined",
        "window is not defined",
    )
    return any(marker in lowered for marker in markers)


class _MermaidPreExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._in_mermaid = False
        self._buf: list[str] = []
        self.blocks: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "pre":
            return
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = attr_map.get("class", "")
        if "mermaid" in classes.split():
            self._in_mermaid = True
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_mermaid:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "pre" and self._in_mermaid:
            self.blocks.append("".join(self._buf))
            self._in_mermaid = False
            self._buf = []


def _extract_mermaid_blocks_from_html(html_body: str) -> list[str]:
    parser = _MermaidPreExtractor()
    try:
        parser.feed(html_body)
        parser.close()
    except Exception:
        return []
    return parser.blocks


def _list_mermaid_start_lines(markdown_content: str) -> list[int]:
    block_re = re.compile(r"```\s*mermaid\s*\n([\s\S]*?)```", re.IGNORECASE)
    return [markdown_content.count("\n", 0, match.start()) + 1 for match in block_re.finditer(markdown_content)]


def _run_mermaid_parse(block_code: str) -> list[str]:
    js_path = Path(__file__).resolve().parent / "renderer" / "assets" / "mermaid.min.js"
    if not js_path.is_file():
        return [i18n.t("check.mermaid.missing_bundle")]

    script = r"""
const fs = require('fs');
const vm = require('vm');
const code = process.argv[1];
const jsPath = process.argv[2];
const js = fs.readFileSync(jsPath, 'utf8');
const quietConsole = { log() {}, warn() {}, error() {} };

function NodeLike() {}
NodeLike.prototype = { nodeType: 1, childNodes: [], ownerDocument: null };

function ElementLike() {
        this.style = {};
        this.classList = { add() {}, remove() {}, contains() { return false; } };
        this.attributes = {};
        this.childNodes = [];
        this.ownerDocument = null;
}
ElementLike.prototype = Object.create(NodeLike.prototype);
ElementLike.prototype.appendChild = function() { return new ElementLike(); };
ElementLike.prototype.insertBefore = function() { return new ElementLike(); };
ElementLike.prototype.setAttribute = function() {};
ElementLike.prototype.setAttributeNS = function() {};
ElementLike.prototype.getAttribute = function() { return null; };
ElementLike.prototype.hasAttribute = function() { return false; };
ElementLike.prototype.removeAttribute = function() {};
ElementLike.prototype.querySelector = function() { return null; };
ElementLike.prototype.querySelectorAll = function() { return []; };
ElementLike.prototype.addEventListener = function() {};
ElementLike.prototype.removeEventListener = function() {};
ElementLike.prototype.getBBox = function() { return { width: 0, height: 0 }; };

function makeNode() {
        const node = new ElementLike();
        node.ownerDocument = null;
        node.firstChild = null;
        node.parentNode = null;
        return node;
}

const ElementCtor = ElementLike;
const NodeCtor = NodeLike;
const NamedNodeMapCtor = function NamedNodeMapCtor() {};
const HTMLTemplateElementCtor = function HTMLTemplateElementCtor() {
        this.content = { ownerDocument: null };
};
const HTMLFormElementCtor = function HTMLFormElementCtor() {};
const NodeFilterCtor = function NodeFilterCtor() {};
const DOMParserCtor = function DOMParserCtor() {
        this.parseFromString = function(text) {
                return { body: { innerHTML: text } };
        };
};

const documentStub = {
        nodeType: 9,
        currentScript: null,
        implementation: {
                createHTMLDocument() {
                        return { body: makeNode(), documentElement: makeNode() };
                },
        createDocument() {
            return { body: makeNode(), documentElement: makeNode() };
        },
        },
        createElement() { return makeNode(); },
        createElementNS() { return makeNode(); },
        createDocumentFragment() { return makeNode(); },
        querySelector() { return null; },
        querySelectorAll() { return []; },
        getElementsByTagName() { return []; },
        addEventListener() {},
        removeEventListener() {},
        body: makeNode(),
        documentElement: makeNode(),
};

const domPurifyStub = {
        addHook() {},
        removeHook() {},
        removeHooks() {},
        sanitize(input) { return input; },
        isSupported: true,
};

const windowStub = {
        document: documentStub,
        Document: function Document() {},
        Element: ElementCtor,
        Node: NodeCtor,
        NamedNodeMap: NamedNodeMapCtor,
        HTMLFormElement: HTMLFormElementCtor,
        HTMLTemplateElement: HTMLTemplateElementCtor,
        NodeFilter: NodeFilterCtor,
        DOMParser: DOMParserCtor,
        addEventListener() {},
        removeEventListener() {},
        location: { href: '' },
        navigator: {},
        Error,
        TypeError,
        SyntaxError,
        Promise,
        structuredClone: (x) => JSON.parse(JSON.stringify(x)),
        DOMPurify: domPurifyStub,
        getComputedStyle() { return {}; },
};

documentStub.defaultView = windowStub;
documentStub.ownerDocument = null;
documentStub.documentElement.ownerDocument = documentStub;
documentStub.body.ownerDocument = documentStub;
windowStub.window = windowStub;
windowStub.self = windowStub;

const sandbox = {
        module: { exports: {} },
        exports: {},
        require,
        console: quietConsole,
        window: windowStub,
        document: documentStub,
        Document: function Document() {},
        navigator: windowStub.navigator,
        location: windowStub.location,
        DOMPurify: domPurifyStub,
        Element: ElementCtor,
        Node: NodeCtor,
        NamedNodeMap: NamedNodeMapCtor,
        HTMLTemplateElement: HTMLTemplateElementCtor,
        HTMLFormElement: HTMLFormElementCtor,
        NodeFilter: NodeFilterCtor,
        DOMParser: DOMParserCtor,
        globalThis: windowStub,
        setTimeout,
        clearTimeout,
        Error,
        TypeError,
        SyntaxError,
        Promise,
        structuredClone: windowStub.structuredClone,
};
sandbox.global = sandbox;
sandbox.self = sandbox;
new vm.Script(js, { filename: 'mermaid.min.js' }).runInNewContext(sandbox);
const mermaid = sandbox.module.exports || sandbox.mermaid || sandbox.window.mermaid;
(async () => {
    try {
        if (!mermaid) {
            process.stdout.write('[]');
            return;
        }
        mermaid.initialize({ startOnLoad: false, theme: 'default' });
        await mermaid.parse(code);
        process.stdout.write('[]');
    } catch (e) {
        const msg = e && e.message ? e.message : String(e);
        process.stdout.write(JSON.stringify([{ message: msg }]));
    }
})();
"""
    try:
        proc = subprocess.run(
            ["node", "-e", script, block_code, str(js_path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return [i18n.t("check.mermaid.missing_node")]

    stdout = (proc.stdout or "").strip()
    if not stdout:
        err = (proc.stderr or "").strip()
        if err:
            return [i18n.t("check.mermaid.exec_failed", err=err.splitlines()[0])]
        return []
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return [i18n.t("check.mermaid.bad_output", out=stdout[:120])]
    messages: list[str] = []
    for item in payload:
        msg = str(item.get("message") or i18n.t("check.mermaid.parse_failed")).strip()
        if msg:
            messages.append(msg)
    return messages


def _check_markdown_file(path: Path, *, scope: str = "all") -> list[Diagnostic]:
    content = path.read_text(encoding="utf-8", errors="replace")
    return check_text(content, input_format="md", source_name=str(path), scope=scope)


def _check_rst_content(content: str, source_name: str) -> list[Diagnostic]:
    """RST 检查走真实渲染管线（notemanager.renderer.rst_renderer.render_rst）。

    以前这里用裸 docutils 且 report_level=5，WARNING/ERROR 全被吞掉——行内代码结束串后
    跟中文标点这类“页面上一堆 System Message”的问题，`nmr check` 却报 OK。渲染管线注册了
    NoteManager 自己的 role/directive，report_level=2，和页面诊断看到的是同一份警告；
    ``.. index::`` 由索引器单独处理，渲染器报的“Unknown directive index”不算问题。"""
    from notemanager.renderer.rst_renderer import render_rst

    try:
        result = render_rst(content, source_name)
    except Exception as exc:  # pragma: no cover - renderer crash conversion path
        msg = str(exc).strip() or i18n.t("check.rst.docutils_failed")
        line = _extract_line_number_from_warning(msg)
        return [Diagnostic(path=source_name, line=line, kind="RST Error", message=msg)]

    diagnostics: list[Diagnostic] = []
    warnings = [str(w) for w in result.get("warnings", [])]
    skip_next = False
    for text in warnings:
        text = text.strip()
        if skip_next:          # “Unknown directive index”后面跟着它的源码行，一起跳过
            skip_next = False
            continue
        if not text or text.startswith("[RST诊断]"):   # 页面诊断用的源码块，不是问题
            continue
        if text.startswith(("已忽略不支持的 role", "Ignored unsupported role")):
            diagnostics.append(Diagnostic(path=source_name, line=1, kind="RST Info", message=text))
            continue
        m = re.match(r"^(?P<pfx>.*?):(?P<ln>\d+):\s*(?:\((?P<lvl>[A-Z]+)/\d+\)\s*)?(?P<msg>.*)$", text)
        if m:
            line = int(m.group("ln"))
            lvl = {"WARNING": "Warning", "ERROR": "Error", "SEVERE": "Error", "INFO": "Info"}.get(m.group("lvl") or "", "")
            msg = m.group("msg").strip()
            kind = f"RST {lvl}" if lvl else "RST"
        else:
            line, kind, msg = _extract_line_number_from_warning(text), "RST", text
        if 'Unknown directive type "index"' in msg:
            skip_next = True
            continue
        diagnostics.append(Diagnostic(path=source_name, line=line, kind=kind, message=msg))
    return sorted(diagnostics, key=lambda d: (d.line, d.kind, d.message))


def _check_rst_file(path: Path) -> list[Diagnostic]:
    from notemanager.encoding import read_source_text, SourceDecodeError

    try:
        content, enc_warning = read_source_text(path)
    except (OSError, SourceDecodeError) as exc:
        return [Diagnostic(path=str(path), line=1, kind="RST Error", message=str(exc))]
    diags = _check_rst_content(content, str(path))
    diags.extend(_check_rst_mermaid(content, str(path)))
    if enc_warning:
        diags.append(Diagnostic(path=str(path), line=1, kind="RST Warning", message=enc_warning))
    return diags


def check_text(content: str, *, input_format: str, source_name: str = "<stdin>", scope: str = "all") -> list[Diagnostic]:
    """Check text input by explicit format.

    Args:
        content: Source text to check.
        input_format: One of md/rst/mermaid/math.
        source_name: Display name in diagnostics.
        scope: all/math/mermaid; only meaningful for Markdown input.
    """
    fmt = input_format.lower().strip()
    scp = scope.lower().strip()
    if fmt not in INPUT_FORMATS:
        return [Diagnostic(path=source_name, line=1, kind="Check", message=i18n.t("check.err.unknown_format", fmt=input_format))]
    if scp not in CHECK_SCOPES:
        return [Diagnostic(path=source_name, line=1, kind="Check", message=i18n.t("check.err.unknown_scope", scope=scope))]

    if fmt == "math":
        return sorted(_check_markdown_math(content, source_name), key=lambda d: (d.line, d.kind, d.message))
    if fmt == "mermaid":
        return sorted(_check_mermaid_text(content, source_name), key=lambda d: (d.line, d.kind, d.message))
    if fmt == "rst":
        if scp != "all":
            return [
                Diagnostic(
                    path=source_name,
                    line=1,
                    kind="Check",
                    message=i18n.t("check.err.rst_scope_only_all"),
                )
            ]
        diags = _check_rst_content(content, source_name)
        diags.extend(_check_rst_mermaid(content, source_name))
        return sorted(diags, key=lambda d: (d.line, d.kind, d.message))

    diags: list[Diagnostic] = []
    if scp in {"all", "math"}:
        diags.extend(_check_markdown_math(content, source_name))
    if scp in {"all", "mermaid"}:
        diags.extend(_check_markdown_mermaid(content, source_name))
    return sorted(diags, key=lambda d: (d.line, d.kind, d.message))


def _check_mermaid_text(content: str, source_name: str) -> list[Diagnostic]:
    text = content.strip()
    if not text:
        return []
    diagnostics: list[Diagnostic] = []
    for msg in _run_mermaid_parse(text):
        if _is_ignorable_mermaid_runtime_noise(msg):
            continue
        kind, text_msg = _classify_mermaid_message(msg)
        normalized_kind = "Mermaid" if kind == "Markdown Mermaid" else "Mermaid Runtime"
        diagnostics.append(
            Diagnostic(
                path=source_name,
                line=1,
                kind=normalized_kind,
                message=text_msg,
            )
        )
    return diagnostics


def check_file(path: str | Path) -> list[Diagnostic]:
    """Check a single Markdown or reStructuredText source file.

    The checker intentionally focuses on syntax problems that are meaningful to the
    current NoteManager renderers: Markdown math delimiters, Mermaid fences, and
    docutils parsing warnings from the RST pipeline.
    """
    p = Path(path)
    if not p.is_file():
        return [Diagnostic(path=str(p), line=1, kind="File", message=i18n.t("check.err.file_missing"))]

    suffix = p.suffix.lower()
    if suffix in SUPPORTED_MARKDOWN_SUFFIXES:
        return _check_markdown_file(p, scope="all")
    if suffix in SUPPORTED_RST_SUFFIXES:
        return _check_rst_file(p)
    return []


def check_file_with_options(path: str | Path, *, input_format: str = "auto", scope: str = "all") -> list[Diagnostic]:
    p = Path(path)
    if not p.is_file():
        return [Diagnostic(path=str(p), line=1, kind="File", message=i18n.t("check.err.file_missing"))]

    fmt = input_format.lower().strip()
    if fmt == "auto":
        suffix = p.suffix.lower()
        if suffix in SUPPORTED_MARKDOWN_SUFFIXES:
            fmt = "md"
        elif suffix in SUPPORTED_RST_SUFFIXES:
            fmt = "rst"
        else:
            return [Diagnostic(path=str(p), line=1, kind="File", message=i18n.t("check.err.auto_format_unknown"))]

    content = p.read_text(encoding="utf-8", errors="replace")
    return check_text(content, input_format=fmt, source_name=str(p), scope=scope)


def check_files(paths: list[str | Path]) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    for path in paths:
        diags.extend(check_file(path))
    return sorted(diags, key=lambda d: (d.path, d.line, d.kind, d.message))
