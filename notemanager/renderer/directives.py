"""Custom docutils directives for NoteManager.

Registers Sphinx-compatible directives so that docutils can render them
without a full Sphinx build environment.
"""

import re
from pathlib import Path

from docutils import nodes
from docutils.parsers.rst import Directive, directives


INDEX_DOC_NAMES = ("index", "README")          # 目录入口文档的候选名（Sphinx 惯例）
NOTE_SUFFIXES = (".rst", ".md")                 # toctree 条目能指向的笔记扩展名


_MD_HEADING_RE = re.compile(r"^#\s+(.+?)\s*#*\s*$")
_ROLE_INLINE_RE = re.compile(r":\w+:`([^`]*)`")
_FIELD_LINE_RE = re.compile(r"^:[^:\n]+:(?:\s|$)")
_ADORN_CHARS = "=-~^*\"'`#<>+:."


def _source_title(path: Path) -> str:
    """从笔记源码头部取第一个标题（rst 的装饰线标题 / md 的 ATX 标题），失败用文件名。"""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:8000]
    except OSError:
        return path.stem
    if path.suffix.lower() == ".md":
        for line in text.splitlines():
            m = _MD_HEADING_RE.match(line)
            if m:
                return m.group(1).strip() or path.stem
        return path.stem
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        stripped = line.strip()
        if not stripped or stripped.startswith("..") or _FIELD_LINE_RE.match(stripped):
            continue
        if line[:1] in (" ", "\t"):
            continue
        under = lines[i + 1].strip()
        if len(under) >= 2 and len(set(under)) == 1 and under[0] in _ADORN_CHARS:
            title = _ROLE_INLINE_RE.sub(r"\1", stripped)
            title = re.sub(r"[*`]", "", title).strip()
            if title:
                return title
    return path.stem


class ToctreeResolver:
    """把 Sphinx 风格的 toctree 条目解析成工程里的笔记。

    Sphinx 的条目是“相对当前文档”的 docname：``执行模型`` 是同级笔记，``qemu/README`` 是
    子目录里的入口文档；``:glob:`` 时条目是通配符，要展开成本目录里所有匹配的笔记。这里按
    笔记文件系统（不是 Sphinx 的 doctree）解析，解析结果交给 directive 渲染成普通链接，
    链接目标是 ``#docrel-<相对当前文档的路径>``，由 ref_resolver 换成真正的 href。

    ``note_path`` 是当前笔记在磁盘上的绝对路径（不知道时只能解析字面条目、不能展开 glob）；
    ``diag`` 收集解析失败的条目，进“诊断”页。
    """

    def __init__(self, note_path: Path | None, diag=None):
        self.note_path = Path(note_path) if note_path else None
        self.diag = diag
        self._titles: dict[Path, str] = {}

    # ---- 文件系统 ----
    def _dir(self) -> Path | None:
        return self.note_path.parent if self.note_path else None

    def _title(self, path: Path) -> str:
        """笔记的显示标题：源码里的第一个标题（不吃 builder 里“标题以文件名开头就用文件名”
        那条侧栏规则——目录条目要显示笔记真正的名字）。"""
        if path in self._titles:
            return self._titles[path]
        title = _source_title(path)
        self._titles[path] = title
        return title

    def _entry_rel(self, path: Path) -> str:
        """链接目标：相对当前笔记目录的路径（不带扩展名）。"""
        base = self._dir()
        try:
            rel = path.with_suffix("").relative_to(base) if base else path.with_suffix("")
        except ValueError:
            rel = path.with_suffix("")
        return rel.as_posix()

    def _as_doc(self, path: Path) -> dict:
        is_index = path.stem in INDEX_DOC_NAMES and path.parent.name
        return {
            "rel": self._entry_rel(path),
            "title": self._title(path),
            "is_dir": bool(is_index),
            "dir_name": path.parent.name if is_index else "",
        }

    def _candidate_files(self, entry: str) -> list[Path]:
        """一个条目可能指向的文件：补上笔记扩展名；条目是目录时找它的入口文档。"""
        base = self._dir()
        if base is None:
            return []
        target = (base / entry).resolve()
        files: list[Path] = []
        if target.is_file():
            return [target]
        for suffix in NOTE_SUFFIXES:
            cand = target.with_name(target.name + suffix)
            if cand.is_file():
                files.append(cand)
        if not files and target.is_dir():
            for name in INDEX_DOC_NAMES:
                for suffix in NOTE_SUFFIXES:
                    cand = target / (name + suffix)
                    if cand.is_file():
                        return [cand]
        return files

    def resolve(self, entry: str, *, glob: bool) -> list[dict]:
        """解析一个条目；返回 0..n 个文档（glob 会展开成多个）。"""
        entry = entry.strip().strip("/")
        if not entry:
            return []
        if glob and ("*" in entry or "?" in entry or "[" in entry):
            return self._expand_glob(entry)
        files = self._candidate_files(entry)
        if not files:
            return []
        return [self._as_doc(f) for f in files if f != self.note_path]

    def _expand_glob(self, pattern: str) -> list[dict]:
        """``:glob:`` 的通配符：按本目录（或子目录模式）里的笔记文件名匹配。"""
        base = self._dir()
        if base is None:
            return []
        out: list[dict] = []
        try:
            matches = sorted(base.glob(pattern))
        except (ValueError, OSError):
            return []
        for path in matches:
            if path.is_dir():
                # Sphinx 的 * 只匹配文档；目录要显式写 dir/index
                continue
            if path.suffix.lower() not in NOTE_SUFFIXES or path == self.note_path:
                continue
            out.append(self._as_doc(path.resolve()))
        return out


class ToctreeDirective(Directive):
    """Sphinx 风格的 toctree：条目按“相对本文档的 docname”解析，:glob: 展开通配符。

    不支持（也不会假装支持）：``:maxdepth:`` 的折叠深度、Sphinx 的隐式文档树与 :numbered: 编号。
    """

    has_content = True
    required_arguments = 0
    optional_arguments = 0
    final_argument_whitespace = False
    option_spec = {
        "maxdepth": directives.unchanged,
        "caption": directives.unchanged,
        "numbered": directives.flag,
        "glob": directives.flag,
        "hidden": directives.flag,
        "includehidden": directives.flag,
        "titlesonly": directives.flag,
        "name": directives.unchanged,
    }

    def _resolver(self) -> ToctreeResolver | None:
        settings = self.state.document.settings
        return getattr(settings, "nm_toctree", None)

    def run(self):
        resolver = self._resolver()
        diag = getattr(self.state.document.settings, "nm_diag", None)
        glob = "glob" in self.options
        container = nodes.container(classes=["toctree", "nm-toctree"])
        if "hidden" in self.options:
            container["classes"].append("nm-toctree-hidden")
        caption = self.options.get("caption")
        if caption:
            rubric = nodes.rubric("", str(caption))
            rubric["classes"].append("nm-toctree-caption")
            container += rubric

        items: list[nodes.list_item] = []
        unresolved: list[str] = []
        for raw in self.content:
            entry = raw.strip()
            if not entry or entry.startswith(":"):
                continue
            docs = resolver.resolve(entry, glob=glob) if resolver else []
            if not docs:
                unresolved.append(entry)
                continue
            for doc in docs:
                # 目录的入口文档按目录展示：显示目录名（带目录样式），笔记标题放 title 提示
                label = doc["dir_name"] if doc["is_dir"] and doc["dir_name"] else doc["title"]
                ref = nodes.reference("", label, refuri=f"#docrel-{doc['rel']}")
                ref["classes"].append("nm-toctree-link")
                if doc["is_dir"]:
                    ref["classes"].append("nm-toctree-dir")
                    ref["data-nm-dir"] = doc["dir_name"]
                    if doc["title"] and doc["title"] != label:
                        ref["title"] = doc["title"]
                item = nodes.list_item()
                para = nodes.paragraph("", "", ref)
                item += para
                items.append(item)
        if items:
            container += nodes.bullet_list("", *items)
        if unresolved:
            if diag is not None:
                for entry in unresolved:
                    diag.add("warn", f"toctree 条目「{entry}」找不到对应的笔记（按相对本文档的路径找，"
                                     f"支持 :glob: 通配符）")
            note = nodes.paragraph("", f"（{len(unresolved)} 个条目没找到对应的笔记：" +
                                   "、".join(unresolved) + "）")
            note["classes"].append("nm-toctree-unresolved")
            container += note
        return [container]


class CnoteDirective(Directive):
    """Custom note directive with optional title.

    Ported from the Sphinx version, using docutils Directive base class.

    Usage::

        .. cnote:: Custom Title

           Content here.
    """
    has_content = True
    required_arguments = 0
    optional_arguments = 1
    option_spec = {"caption": directives.unchanged}

    def run(self):
        node = nodes.admonition(classes=["cnote"])
        if self.arguments:
            node += nodes.title(text=self.arguments[0])
        elif "caption" in self.options:
            node += nodes.title(text=self.options["caption"])
        else:
            node += nodes.title(text="说明")

        self.state.nested_parse(self.content, self.content_offset, node)
        return [node]


class CenteredDirective(Directive):
    """Centered text directive."""
    has_content = True
    required_arguments = 0
    optional_arguments = 0

    def run(self):
        container = nodes.container(classes=["centered"])
        self.state.nested_parse(self.content, self.content_offset, container)
        return [container]


def register_directives():
    """Register all custom directives with docutils."""
    directives.register_directive("toctree", ToctreeDirective)
    directives.register_directive("cnote", CnoteDirective)
    directives.register_directive("centered", CenteredDirective)
