"""重建的分档（设计见 docs/重新构建分级.md）：重建是**兜底**，不是日常更新手段。

日常的笔记增删改由文件监控（``watcher.py`` → ``builder.update_files``）自动处理，不需要
``rebuild``。``rebuild`` 存在的理由是监控看不到的那些变化：

* 样式、脚本、模板、渲染器代码更新了（页面里嵌着 ``?v=<asset_version>``，必须重写页面）；
* daemon 停机期间编辑过笔记（监控没在跑），或者文件系统/编辑器让事件漏掉了；
* 忽略规则、产物被外部动过、上次构建没做完。

所以这里只做三件事：

1. 有上面这些痕迹时**补齐**：和上次构建的逐篇摘要比较，只重做变化的那几篇
   （``builder.update_files``：渲染、写页、删页、重建索引/关系/概览/首页/状态）；
2. 渲染资源变过时**整工程重建**（所有页面都可能过期）；
3. 什么都没变就说清楚“监控已经建好了，不用重建”，一个文件都不写。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

from notemanager.builder import full_build, read_project_state, rebuild_globals_only, update_files
from notemanager.scan_manifest import build_manifest_payload, runtime_fingerprint
from notemanager.scanner import FileInfo, scan_directory

logger = logging.getLogger(__name__)

FULL = "full"           # 整工程重建：监控看不到的变化（样式/脚本/模板）或产物不可复用
CATCHUP = "catchup"     # 补齐监控遗漏的改动：只重做变化的文件
UPTODATE = "uptodate"   # 监控已经把改动都建好了，不用重建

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
        if self.tier == UPTODATE:
            return f"监控已经把改动都建好了，不用重建（{self.total} 篇；要强制重来请用 --full）"
        if self.tier == FULL:
            return f"整工程重建：{self.reason}（{self.total} 篇）"
        if self.dirty_count == 0:
            return f"{self.reason or '只影响全局产物的改动'}：页面不重写，只重建索引/概览/资源索引"
        reuse = max(0, self.total - self.dirty_count)
        return (
            f"补齐监控遗漏的改动：{self.dirty_count} 篇"
            f"（新增 {len(self.added)}、修改 {len(self.changed)}、删除 {len(self.removed)}），"
            f"其余 {reuse} 篇复用"
        )


def _rel_key(fi: FileInfo) -> str:
    return fi.rel_path.as_posix()


def plan_rebuild(project_root: str | Path, *, force_full: bool = False) -> RebuildPlan:
    """比较磁盘和上次构建状态，决定走哪一档。"""
    root = Path(project_root).resolve()
    files = scan_directory(root)
    total = len(files)

    if force_full:
        return RebuildPlan(tier=FULL, reason="指定了 --full", files=files, total=total)

    nm_dir = root / ".NoteManager"
    html_dir = nm_dir / "html"
    if not (html_dir / "index.html").is_file() or not (html_dir / "_index").is_dir():
        return RebuildPlan(tier=FULL, reason="产物不完整，没有可复用的页面", files=files, total=total)

    state = read_project_state(root)
    if not state or not isinstance(state.get("files"), dict):
        return RebuildPlan(tier=FULL, reason="没有上次构建的逐篇摘要（构建产物来源不明）", files=files, total=total)
    if str(state.get("runtime_fingerprint") or "") != runtime_fingerprint():
        # 页面里嵌着 ?v=<asset_version>，样式/脚本/模板改过之后只能重写页面
        return RebuildPlan(
            tier=FULL, reason="样式/脚本/模板或渲染器变过（监控看不到这类改动）", files=files, total=total
        )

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
        tier=CATCHUP, reason="监控没看到这些改动（daemon 停机期间的编辑、漏掉的事件等）", files=files,
        added=added, changed=changed, removed=removed, total=total,
    )
    if plan.dirty_count == 0:
        if (nm_dir / "search_relations_stale").is_file():
            # 日常保存走 SQLite，不再重写大 JSON；nmr rebuild 要把静态回退补烘焙。
            plan.tier = CATCHUP
            plan.reason = "搜索/关系静态回退需要刷新"
        elif str(state.get("ignore_digest") or "") == build_manifest_payload(root, files).get("ignore_digest", ""):
            plan.tier = UPTODATE
        else:
            # 忽略规则变了但文件集合没变（比如 ignore 的只是非笔记文件）：只要刷新全局产物
            plan.tier = CATCHUP
            plan.reason = "忽略规则变过（文件集合没变，只刷新全局产物）"
        return plan

    limit = max(FULL_MIN_COUNT, int(total * FULL_RATIO))
    if plan.dirty_count > limit:
        return RebuildPlan(
            tier=FULL,
            reason=f"要补的改动太多（{plan.dirty_count} 篇超过门槛 {limit}），整工程重建更快",
            files=files, total=total,
        )
    return plan


def _rebuild_index_safe(root: Path, progress, *, force: bool = True) -> None:
    """Rebuild the SQLite index after a rebuild; failure keeps the JSON path."""
    try:
        from notemanager.index_db import needs_rebuild, rebuild_index

        if not force and not needs_rebuild(root):
            progress("  索引库已是最新，跳过重建")
            return
        progress("  重建索引库…")
        status = rebuild_index(root)
        progress(
            f"  索引库就绪：{status.note_count} 篇、{status.entry_count} 条搜索条目"
            + ("（FTS5）" if status.fts5 else "（表扫描）")
        )
    except Exception as exc:  # noqa: BLE001 - index DB is optional
        logger.warning("索引库重建失败，继续使用 JSON 路径: %s", exc)


def tiered_build(
    project_root: str | Path,
    *,
    progress=None,
    force_full: bool = False,
) -> dict:
    """按 ``plan_rebuild`` 的结果重建一个工程；返回执行摘要。

    摘要字段：``tier``（full/catchup/uptodate）、``reason``、``plan``（RebuildPlan）、
    ``elapsed``（秒）、``summary``（给人看的一句话）。
    """
    root = Path(project_root).resolve()

    def p(msg: str) -> None:
        if progress:
            progress(msg)

    started = time.perf_counter()
    plan = plan_rebuild(root, force_full=force_full)
    p("  " + plan.summary())

    if plan.tier == UPTODATE:
        _rebuild_index_safe(root, p, force=False)
        elapsed = time.perf_counter() - started
        return {"tier": UPTODATE, "reason": plan.reason, "plan": plan, "elapsed": elapsed,
                "summary": plan.summary()}

    if plan.tier == FULL:
        full_build(root, progress=progress)
    elif plan.dirty_count == 0:
        # 文件集合没变，只是影响全局的东西变了（典型：忽略规则改了和笔记无关的部分）
        rebuild_globals_only(root, progress=progress)
    else:
        changed_paths = [f.path for f in plan.added] + [f.path for f in plan.changed]
        update_files(
            root,
            changed_paths,
            removed=[root / rel for rel in plan.removed],
            progress=progress,
        )

    _rebuild_index_safe(root, p)
    elapsed = time.perf_counter() - started
    summary = f"{plan.summary()}，用时 {elapsed:.1f} 秒"
    p("  ✓ " + summary)
    return {"tier": plan.tier, "reason": plan.reason, "plan": plan, "elapsed": elapsed,
            "summary": summary}
