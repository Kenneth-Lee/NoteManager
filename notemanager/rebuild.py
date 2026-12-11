"""分级重建：只重做真正变了的部分，其余页面复用（设计见 docs/重新构建分级.md）。

`full_build` 每次都重新渲染整个工程。多数“重建”其实只改了一点点：编辑了两篇笔记、
改了 `.nmrignore`、删掉一个文件。这些情况下可以：

1. 扫一遍工程，和上次构建记下的逐篇摘要（``.NoteManager/build_state.json``）比较，得到
   “新增 / 修改 / 删除”三个集合；
2. 只重新渲染变化的那几篇（复用 ``builder.update_files``：渲染、写页、删页、重建索引、
   关系、概览、首页、状态、摘要），其余页面原样留着；
3. 变化太大、缺少上次状态、运行时（渲染器/模板/样式）变过、或产物目录不完整时，退回
   全量构建——这时全量反而更快、也更可靠。

“简单变化”和“需要全量”的判据都写在这里，命令行和 daemon 用的是同一个入口。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from notemanager.builder import full_build, read_project_state, update_files
from notemanager.scan_manifest import build_manifest_payload, runtime_fingerprint
from notemanager.scanner import FileInfo, scan_directory

logger = logging.getLogger(__name__)

FULL = "full"           # 整工程重建
INCREMENTAL = "incremental"   # 只重做变化的文件
NOOP = "noop"           # 什么都没变

# 变化量大到这个程度就不划算再走增量：增量会重渲染几乎全部页面，还要额外读写旧页面。
# 门槛用“比例”和“绝对数”里的较大者，避免巨型工程因为 1% 波动就全量重建。
FULL_RATIO = 0.5
FULL_MIN_COUNT = 40


@dataclass
class RebuildPlan:
    """一次重建的计划：走哪一档、为什么、变化集是什么。"""

    tier: str
    reason: str
    files: list[FileInfo] = field(default_factory=list)
    added: list[FileInfo] = field(default_factory=list)
    changed: list[FileInfo] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    total: int = 0

    @property
    def dirty_count(self) -> int:
        return len(self.added) + len(self.changed) + len(self.removed)

    def summary(self) -> str:
        if self.tier == NOOP:
            return f"没有变化（{self.total} 篇），跳过重建"
        if self.tier == FULL:
            return f"全量重建：{self.reason}（{self.total} 篇）"
        return (
            f"增量重建：{self.dirty_count} 个变化"
            f"（新增 {len(self.added)}、修改 {len(self.changed)}、删除 {len(self.removed)}），"
            f"另外 {self.total - self.dirty_count} 篇复用"
        )


def _rel_key(fi: FileInfo) -> str:
    return fi.rel_path.as_posix()


def plan_rebuild(project_root: str | Path, *, force_full: bool = False) -> RebuildPlan:
    """比较磁盘和上次构建状态，决定走哪一档。"""
    root = Path(project_root).resolve()
    files = scan_directory(root)
    total = len(files)

    if force_full:
        return RebuildPlan(tier=FULL, reason="指定了全量重建", files=files, total=total)

    nm_dir = root / ".NoteManager"
    html_dir = nm_dir / "html"
    if not (html_dir / "index.html").is_file() or not (html_dir / "_index").is_dir():
        return RebuildPlan(tier=FULL, reason="没有可复用的产物", files=files, total=total)

    state = read_project_state(root)
    if not state or not isinstance(state.get("files"), dict):
        return RebuildPlan(tier=FULL, reason="缺少上次构建的逐篇摘要", files=files, total=total)
    if str(state.get("runtime_fingerprint") or "") != runtime_fingerprint():
        return RebuildPlan(tier=FULL, reason="渲染器/模板/样式有变化", files=files, total=total)

    prev: dict[str, list] = {}
    for rel, meta in (state.get("files") or {}).items():
        if isinstance(meta, (list, tuple)) and len(meta) == 2:
            prev[str(rel)] = [int(meta[0]), int(meta[1])]
        elif isinstance(meta, dict):
            prev[str(rel)] = [
                int(meta.get("mtime_ns") or 0),
                int(meta.get("size") or 0),
            ]

    live = {_rel_key(f): f for f in files}
    added = [f for key, f in live.items() if key not in prev]
    changed = [
        f for key, f in live.items()
        if key in prev and prev[key] != [int(f.mtime * 1_000_000_000), int(f.size)]
    ]
    removed = [Path(rel) for rel in prev if rel not in live]

    plan = RebuildPlan(
        tier=INCREMENTAL, reason="", files=files,
        added=added, changed=changed, removed=removed, total=total,
    )
    if plan.dirty_count == 0:
        if str(state.get("ignore_digest") or "") == build_manifest_payload(root, files).get("ignore_digest", ""):
            plan.tier = NOOP
        else:
            # 忽略规则变了但文件集合没变（比如 ignore 的只是非笔记文件）：只要刷新全局产物
            plan.tier = INCREMENTAL
            plan.reason = "忽略规则有变化（文件集合未变）"
        return plan

    limit = max(FULL_MIN_COUNT, int(total * FULL_RATIO))
    if plan.dirty_count > limit:
        return RebuildPlan(
            tier=FULL,
            reason=f"变化太多（{plan.dirty_count} 篇超过门槛 {limit}）",
            files=files, total=total,
        )
    return plan


def tiered_build(
    project_root: str | Path,
    *,
    progress=None,
    force_full: bool = False,
) -> dict:
    """按 ``plan_rebuild`` 的结果重建一个工程；返回执行摘要。

    摘要字段：``tier``（full/incremental/noop）、``reason``、``plan``（RebuildPlan）、
    ``elapsed``（秒）、``summary``（给人看的一句话）。
    """
    root = Path(project_root).resolve()

    def p(msg: str) -> None:
        if progress:
            progress(msg)

    started = time.perf_counter()
    plan = plan_rebuild(root, force_full=force_full)
    p("  " + plan.summary())

    if plan.tier == NOOP:
        elapsed = time.perf_counter() - started
        return {"tier": NOOP, "reason": plan.reason, "plan": plan, "elapsed": elapsed,
                "summary": plan.summary()}

    if plan.tier == FULL:
        full_build(root, progress=progress)
    else:
        changed_paths = [f.path for f in plan.added] + [f.path for f in plan.changed]
        update_files(
            root,
            changed_paths,
            removed=[root / rel for rel in plan.removed],
            progress=progress,
        )

    elapsed = time.perf_counter() - started
    summary = f"{plan.summary()}，用时 {elapsed:.1f} 秒"
    p("  ✓ " + summary)
    return {"tier": plan.tier, "reason": plan.reason, "plan": plan, "elapsed": elapsed,
            "summary": summary}
