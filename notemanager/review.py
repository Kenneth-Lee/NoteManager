"""源码评审记录：构建期诊断与 AI 评注的统一格式与容器。

一条记录就是一行 vim quickfix：

    相对工程根的路径:行号:列号: 级别: 说明

级别取 ``error`` / ``warn`` / ``info``（与 refer-to-code skill 约定一致）。
构建期由渲染器与引用解析器产生，经 ``ReviewSet`` 汇总后内嵌进产物并落盘；
设计见 docs/source-review.md。
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path

LEVELS = ("error", "warn", "info")
_LINE_RE = re.compile(r"^(.*?):(\d+):(\d+):\s*(\w+):\s*(.*)$", re.S)


@dataclass
class ReviewRecord:
    path: str
    line: int                      # 0 = 无行号（只进列表视图）
    col: int = 1
    level: str = "info"
    message: str = ""
    origin: str = "build"          # build | ai
    line_text: str = ""            # AI 评注导入时的行文本快照，用于漂移检测
    stale: bool = False

    def to_quickfix(self) -> str:
        # 行号 0 = 无行号（只进列表视图，不上编辑器标记）；vim quickfix 允许 0
        return f"{self.path}:{self.line}:{self.col}: {self.level}: {self.message}"

    @classmethod
    def from_quickfix(cls, text: str, default_path: str = "", origin: str = "ai") -> "ReviewRecord | None":
        text = text.rstrip("\n")
        if not text.strip() or text.lstrip().startswith("#"):
            return None
        m = _LINE_RE.match(text)
        if not m:
            # 允许省略路径与列：'行号: 级别: 说明' 或 '行号:列: 级别: 说明'
            m2 = re.match(r"^(\d+):(?:(\d+):\s*)?(\w+):\s*(.*)$", text)
            if not m2:
                return None
            return cls(path=default_path, line=int(m2.group(1)), col=int(m2.group(2) or 1),
                       level=m2.group(3), message=m2.group(4), origin=origin)
        path, line, col, level, message = m.groups()
        if level not in LEVELS:
            level = "info"
        return cls(path=path or default_path, line=int(line), col=int(col or 1),
                   level=level, message=message, origin=origin)


@dataclass
class ReviewSet:
    """一次构建的评注集合。``ref_sites`` 是源码扫描得到的引用出现位置，
    由 builder 在引用解析后按出现顺序配对填行号。"""
    source_rel: str = ""
    records: list[ReviewRecord] = field(default_factory=list)
    built_at: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"))
    meta: dict = field(default_factory=dict)
    # 引用解析记录及其占位符原文，供 builder 配对行号：(record, refuri)
    ref_pairs: list[tuple["ReviewRecord", str]] = field(default_factory=list)

    def add(self, level: str, message: str, line: int = 0, col: int = 1) -> ReviewRecord:
        if level not in LEVELS:
            level = "info"
        rec = ReviewRecord(path=self.source_rel, line=line, col=col, level=level, message=message)
        self.records.append(rec)
        return rec

    def counts(self) -> dict[str, int]:
        out = {lv: 0 for lv in LEVELS}
        for r in self.records:
            out[r.level] = out.get(r.level, 0) + 1
        return out

    def to_quickfix(self) -> str:
        return "\n".join(r.to_quickfix() for r in self.records)

    def to_json(self) -> dict:
        return {
            "source_rel": self.source_rel,
            "built_at": self.built_at,
            "meta": self.meta,
            "lines": [r.to_quickfix() for r in self.records],
        }

    @classmethod
    def from_quickfix_text(cls, text: str, default_path: str, origin: str = "ai") -> "ReviewSet":
        rs = cls(source_rel=default_path)
        for raw in text.splitlines():
            rec = ReviewRecord.from_quickfix(raw, default_path=default_path, origin=origin)
            if rec:
                rs.records.append(rec)
        return rs


# ---------- 源码扫描：引用/链接出现位置 ----------

# RST role：:ref:`label` / :ref:`Title <label>` / :doc:`path`
_ROLE_RE = re.compile(r":(ref|doc):`([^`]*)`")
# Markdown 行内链接目标：[text](target)
_MD_LINK_RE = re.compile(r"\]\(\s*<?([^)\s>]+)>?[^)]*\)")
_MD_AUTOLINK_RE = re.compile(r"<([^<>\s]+\.(?:md|rst|txt))>", re.I)


def _role_label(kind: str, text: str) -> str:
    if "<" in text and text.rstrip().endswith(">"):
        return text[text.rindex("<") + 1:text.rstrip().rindex(">")].strip()
    return text.strip()


def scan_ref_sites(content: str, ext: str) -> list[tuple[str, int, int]]:
    """按出现顺序返回 (refuri, line, col)（1-based）。refuri 形如 ``#ref-LABEL``
    或 ``#doc-PATH``，与渲染器写入 HTML 的占位符一致。"""
    sites: list[tuple[str, int, int]] = []
    ext = ext.lower().lstrip(".")
    for ln, line in enumerate(content.split("\n"), 1):
        if ext == "rst":
            for m in _ROLE_RE.finditer(line):
                kind, text = m.group(1), m.group(2)
                sites.append((f"#{kind}-{_role_label(kind, text)}", ln, m.start() + 1))
        else:
            for m in _MD_LINK_RE.finditer(line):
                sites.append((m.group(1), ln, m.start(1) + 1))
            for m in _MD_AUTOLINK_RE.finditer(line):
                sites.append((m.group(1), ln, m.start(1) + 1))
    # 外部链接与页内锚点不被构建期改写，不会产生记录，排除以免干扰配对
    sites = [s for s in sites if not s[0].startswith(("http://", "https://", "mailto:"))
             and not (ext != "rst" and s[0].startswith("#"))]
    if ext == "rst":
        sites.extend(_toctree_sites(content))
    sites.sort(key=lambda s: (s[1], s[2]))
    return sites


def _toctree_sites(content: str) -> list[tuple[str, int, int]]:
    """``.. toctree::`` 内容行每行一个文档路径，渲染为 ``#doc-`` 占位符。"""
    out: list[tuple[str, int, int]] = []
    lines = content.split("\n")
    i = 0
    while i < len(lines):
        if re.match(r"^\s*\.\.\s+toctree::", lines[i]):
            base_indent = len(lines[i]) - len(lines[i].lstrip())
            i += 1
            while i < len(lines):
                stripped = lines[i].strip()
                cur = len(lines[i]) - len(lines[i].lstrip())
                if stripped and cur <= base_indent:
                    break
                if stripped and not stripped.startswith(":"):
                    out.append((f"#doc-{stripped}", i + 1, lines[i].index(stripped) + 1))
                i += 1
        else:
            i += 1
    return out


def pair_ref_lines(rs: ReviewSet, content: str, ext: str) -> None:
    """把引用解析记录按出现顺序与源码位置配对（设计见 source-review.md 2.2）。
    配对失败保持 line=0，记录只进列表视图，不猜行号。"""
    sites = scan_ref_sites(content, ext)
    used = [False] * len(sites)
    # 解析器按占位符类型分批处理（先 #ref- 后 #doc-），记录顺序不等于文档顺序；
    # 因此每条记录取“第一个尚未使用的同 key 位置”，同 key 多次出现仍按先后对应。
    for rec, key in rs.ref_pairs:
        for j, site in enumerate(sites):
            if not used[j] and site[0] == key:
                rec.line, rec.col = site[1], site[2]
                used[j] = True
                break


def snapshot_line_text(rs: ReviewSet, content: str) -> None:
    """AI 评注导入时快照每条记录对应行的文本（去首尾空白），供页面加载时做漂移检测：
    当前行文本一致则锚定，否则按文本重定位，仍失败标“已过期”。源码本身已内嵌在
    页面里，直接存文本而非哈希，前端比对无需哈希实现。"""
    lines = content.split("\n")
    for r in rs.records:
        if 0 < r.line <= len(lines):
            r.line_text = lines[r.line - 1].strip()


def sidecar_path(project_root: Path | str, source_rel: str) -> Path:
    root = Path(project_root)
    return root / ".NoteManager" / "review" / (Path(source_rel).as_posix().replace("/", "__") + ".json")


def save_sidecar(rs: ReviewSet, project_root: Path | str) -> Path:
    p = sidecar_path(project_root, rs.source_rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps([asdict(r) for r in rs.records], ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load_sidecar(project_root: Path | str, source_rel: str) -> list[ReviewRecord]:
    p = sidecar_path(project_root, source_rel)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    return [ReviewRecord(**{k: v for k, v in d.items() if k in ReviewRecord.__dataclass_fields__})
            for d in data if isinstance(d, dict)]


# ---------- AI 评注导入（nmr diag <LOC 文件> / nmr review --from） ----------

def looks_like_quickfix_list(text: str) -> bool:
    """文件里至少有一行 quickfix 记录（``路径:行:列: 级别: 说明``）即视为评审清单。"""
    return any(ReviewRecord.from_quickfix(ln) is not None and ":" in ln.split(": ", 1)[0]
               for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))


def import_quickfix(text: str, project_root: Path | str, only_doc: str | None = None) -> list[ReviewSet]:
    """把 quickfix 清单按源文件分组导入 sidecar（覆盖该文件此前的 AI 评注），
    并快照每条记录对应行的文本供漂移检测。路径相对工程根；不在工程内的行忽略。"""
    root = Path(project_root).resolve()
    groups: dict[str, ReviewSet] = {}
    for raw in text.splitlines():
        rec = ReviewRecord.from_quickfix(raw)
        if rec is None:
            continue
        path = rec.path.replace("\\", "/")
        if only_doc and path != str(only_doc).replace("\\", "/"):
            continue
        src = (root / path).resolve()
        try:
            rel = src.relative_to(root).as_posix()
        except ValueError:
            continue
        if not src.exists():      # 多个工程可能同路径，只导入源文件确实存在的那个
            continue
        rec.path = rel
        groups.setdefault(rel, ReviewSet(source_rel=rel)).records.append(rec)
    out: list[ReviewSet] = []
    for rel, rs in groups.items():
        content = (root / rel).read_text(encoding="utf-8") if (root / rel).exists() else ""
        snapshot_line_text(rs, content)
        rs.meta["imported_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        save_sidecar(rs, root)
        out.append(rs)
    return out
