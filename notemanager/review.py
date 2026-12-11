"""源码评审记录：构建期诊断与 AI 评注的统一格式与容器。

一条记录就是一行 vim quickfix：

    相对工程根的路径:行号:列号: 级别: 说明

级别取 ``error`` / ``warn`` / ``info``（与 refer-to-code skill 约定一致）。

可选的**行文本锚点**跟在说明后面（`` | `` 分隔）：

    相对工程根的路径:行号:列号: 级别: 说明 | 该行原文

AI 写清单时行号常数错，锚点才是定位依据：注册时 :func:`snapshot_line_text` 用锚点在文件里
找那一行（精确匹配优先、原行号仲裁、其次 bigram 相似度），把 ``line`` 改正后再做三行指纹。
行号不确定时可以写 ``?`` 或 ``0``，此时必须有锚点。vim 打开这种文件不受影响（锚点只是
说明的一部分）。
构建期由渲染器与引用解析器产生，经 ``ReviewSet`` 汇总后内嵌进产物并落盘；
设计见 docs/source-review.md。
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from dataclasses import dataclass, field, asdict
from pathlib import Path

LEVELS = ("error", "warn", "info")
_LINE_RE = re.compile(r"^(.*?):(\d+|\?|\*):(\d+):\s*(\w+):\s*(.*)$", re.S)
_ANCHOR_SEP = " | "
_ANCHOR_SIMILAR = 0.6


@dataclass
class ReviewRecord:
    path: str
    line: int                      # 0 = 无行号（只进列表视图）
    col: int = 1
    level: str = "info"
    message: str = ""
    origin: str = "build"          # build | ai
    line_text: str = ""            # 行文本快照，用于漂移检测（定位指纹的本行）
    ctx_prev: str = ""             # 前一行文本：指纹的一部分，用来区分相同文本的多行
    ctx_next: str = ""             # 后一行文本
    stale: bool = False
    anchor: str = ""               # 清单里给的行文本锚点（| 之后），注册时用来改正行号
    anchor_match: str = ""         # exact | similar | none（只有给了锚点时才有值）

    def context(self) -> list[str]:
        """定位指纹：[前一行, 本行, 后一行]（去首尾空白）。"""
        return [self.ctx_prev, self.line_text, self.ctx_next]

    def to_quickfix(self) -> str:
        # 行号 0 = 无行号（只进列表视图，不上编辑器标记）；vim quickfix 允许 0
        return f"{self.path}:{self.line}:{self.col}: {self.level}: {self.message}"

    @classmethod
    def from_quickfix(cls, text: str, default_path: str = "", origin: str = "ai") -> "ReviewRecord | None":
        text = text.rstrip("\n")
        if not text.strip() or text.lstrip().startswith("#"):
            return None
        lv_alias = {"e": "error", "w": "warn", "i": "info"}
        # 1. 完整形式：路径:行:列: 级别: 说明
        m = _LINE_RE.match(text)
        if m:
            path, line, col, level, message = m.groups()
            level = lv_alias.get(level.lower(), level)
            anchor = ""
            if _ANCHOR_SEP in message:
                message, anchor = (s.strip() for s in message.rsplit(_ANCHOR_SEP, 1))
            return cls(path=path or default_path, line=int(line) if line.isdigit() else 0,
                       col=int(col or 1), level=level if level in LEVELS else "info",
                       message=message, origin=origin, anchor=anchor)
        # 2. 省略列（vim 常见）：路径:行: [级别:] 说明；级别缺省为 warn
        m = re.match(r"^(.+?):(\d+):\s*(?:(error|warn|info|[ewi]):\s*)?(.*)$", text)
        if m and not re.match(r"^\d+$", m.group(1)):
            path, line, level, message = m.groups()
            level = lv_alias.get((level or "").lower(), level)
            return cls(path=path or default_path, line=int(line), col=1,
                       level=level if level in LEVELS else "warn", message=message, origin=origin)
        # 3. 省略路径：行[:列]: 级别: 说明
        m = re.match(r"^(\d+):(?:(\d+):\s*)?(\w+):\s*(.*)$", text)
        if m:
            return cls(path=default_path, line=int(m.group(1)), col=int(m.group(2) or 1),
                       level=lv_alias.get(m.group(3).lower(), m.group(3)), message=m.group(4), origin=origin)
        return None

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
_RST_PREFIX_LINK_RE = re.compile(r"`[^`<]+<((?:chapter|label|index|dtag|fname|grep):[^`>]*)>`_")
_PREFIX_LINK_TARGET_RE = re.compile(r"^(?:chapter|label|index|dtag|fname|grep):")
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
            # 带搜索前缀的普通链接 `文字 <grep:…>`_：构建期按 #ref- 占位解析（ref_resolver）
            for m in _RST_PREFIX_LINK_RE.finditer(line):
                sites.append((f"#ref-{m.group(1)}", ln, m.start() + 1))
        else:
            for m in _MD_LINK_RE.finditer(line):
                target = m.group(1)
                if _PREFIX_LINK_TARGET_RE.match(target):
                    target = f"#ref-{target}"
                sites.append((target, ln, m.start(1) + 1))
            for m in _MD_AUTOLINK_RE.finditer(line):
                sites.append((m.group(1), ln, m.start(1) + 1))
    # 外部链接与页内锚点不被构建期改写，不会产生记录，排除以免干扰配对
    sites = [s for s in sites if not s[0].startswith(("http://", "https://", "mailto:"))
             and not (ext != "rst" and s[0].startswith("#")
                      and not s[0].startswith(("#ref-", "#doc-")))]
    if ext == "rst":
        sites.extend(_toctree_sites(content))
    sites.sort(key=lambda s: (s[1], s[2]))
    return sites


def _toctree_sites(content: str) -> list[tuple[str, int, int]]:
    """``.. toctree::`` 内容行每行一个文档路径，渲染为 ``#docrel-`` 占位符（条目相对本文档）。

    ``:glob:`` 的条目展开成多个文档，占位符个数和源码行数对不上，这时候这一行不登记——
    宁可记录没有行号，也不要配错行。"""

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
                    out.append((f"#docrel-{stripped}", i + 1, lines[i].index(stripped) + 1))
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


# ---------- quickfix 列表（docs/quickfix-diagnostics.md） ----------

def looks_like_quickfix_list(text: str) -> bool:
    """除注释（# 开头）与空行外，每一行都是 quickfix 记录且至少有一行。
    这是“quickfix 文件”的识别规则：靠内容不靠文件名，skill 输出的旧清单直接可用。"""
    seen = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ReviewRecord.from_quickfix(raw) is None or ":" not in stripped.split(": ", 1)[0]:
            return False
        seen = True
    return seen


def parse_quickfix(text: str) -> list[ReviewRecord]:
    out: list[ReviewRecord] = []
    for raw in text.splitlines():
        rec = ReviewRecord.from_quickfix(raw)
        if rec is not None:
            out.append(rec)
    return out


def _bigrams(s: str) -> set[str]:
    return {s[i:i + 2] for i in range(len(s) - 1)}


def dice(a: str, b: str) -> float:
    """bigram Dice 相似度（与页面端 locateLine 同一口径），短串退化为字符集比较。"""
    if not a or not b:
        return 0.0
    ba, bb = _bigrams(a), _bigrams(b)
    if not ba or not bb:
        return 1.0 if a == b else 0.0
    return 2 * len(ba & bb) / (len(ba) + len(bb))


def locate_by_anchor(lines: list[str], anchor: str, line: int) -> tuple[int, str]:
    """用行文本锚点找行：精确匹配（原行号 > 0 时取离它最近的）→ 相似度 ≥ 阈值的最佳者。

    返回 (行号, 匹配方式)；找不到返回 (line, "none")。
    """
    a = anchor.strip()
    if not a:
        return line, ""
    exact = [i + 1 for i, s in enumerate(lines) if s.strip() == a]
    if exact:
        if line > 0:
            return min(exact, key=lambda n: abs(n - line)), "exact"
        return exact[0], "exact"
    best, best_score = 0, 0.0
    for i, s in enumerate(lines):
        score = dice(s.strip(), a)
        if score > best_score:
            best, best_score = i + 1, score
    if best and best_score >= _ANCHOR_SIMILAR:
        return best, "similar"
    return line, "none"


def snapshot_line_text(records: list[ReviewRecord], contents: dict[str, list[str]]) -> None:
    """按路径取源文件行文本快照（去首尾空白），供页面加载时做漂移检测。

    快照是三行：前一行、本行、后一行。只靠本行文本搜索会在多行相同时找错；三行一起
    作为指纹，再用原行号做仲裁（修改造成的偏移通常只有几行），见 docs/quickfix-diagnostics.md。
    记录带锚点（``anchor``）时先按锚点改正 ``line``：AI 写的行号不可靠，锚点才是依据。
    """
    for r in records:
        lines = contents.get(r.path.replace("\\", "/"))
        if lines and r.anchor:
            r.line, r.anchor_match = locate_by_anchor(lines, r.anchor, r.line)
        if lines and 0 < r.line <= len(lines):
            r.line_text = lines[r.line - 1].strip()
            r.ctx_prev = lines[r.line - 2].strip() if r.line >= 2 else ""
            r.ctx_next = lines[r.line].strip() if r.line < len(lines) else ""


def line_context(lines: list[str], line: int) -> list[str]:
    """源文件 lines（split('\\n')）第 line 行的三行指纹；行号越界返回空串。"""
    if not lines or line < 1 or line > len(lines):
        return ["", "", ""]
    prev_s = lines[line - 2].strip() if line >= 2 else ""
    next_s = lines[line].strip() if line < len(lines) else ""
    return [prev_s, lines[line - 1].strip(), next_s]


def resolve_targets(paths: list[str], dirs: list[Path | str], current_project: int) -> dict[str, dict]:
    """把记录里的路径解析成目标笔记（相对某个工程根）。

    顺序：当前工程优先 → 其他监控工程（按配置顺序）→ 都没有则 external，
    url 为 None（由调用方决定临时渲染）。路径相对工程根、正斜杠。
    返回 {path: {"kind": "current"|"project"|"external", "project": N|-1, "rel": ..., "url": ...}}。
    """
    out: dict[str, dict] = {}
    root_dirs = [Path(d).expanduser().resolve() for d in dirs]
    for raw in paths:
        path = raw.replace("\\", "/")
        if path in out:
            continue
        hit = None
        order = ([current_project] if 0 <= current_project < len(root_dirs) else []) + \
            [i for i in range(len(root_dirs)) if i != current_project]
        for idx in order:
            root = root_dirs[idx]
            src = (root / path).resolve()
            try:
                src.relative_to(root)
            except ValueError:
                continue
            if src.is_file():
                hit = (idx, src)
                break
        if hit is None:
            out[path] = {"path": path, "kind": "external", "project": -1, "rel": path, "url": None}
            continue
        idx, src = hit
        rel = src.relative_to(root_dirs[idx]).as_posix()
        html_rel = str(Path(rel).with_suffix(".html")).replace("\\", "/")
        out[path] = {
            "path": path, "kind": "current" if idx == current_project else "project",
            "project": idx, "rel": rel, "abs": str(src),
            "url": f"/p/{idx}/{urllib.parse.quote(html_rel, safe='/')}",
        }
    return out


def quickfix_index(records: list[ReviewRecord]) -> dict:
    """构建期为 quickfix 文件写的索引（``_index/quickfix/<rel>.json``）。"""
    return {"lines": [r.to_quickfix() for r in records],
            "paths": sorted({r.path for r in records}),
            "counts": {lv: sum(1 for r in records if r.level == lv) for lv in LEVELS}}
