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

from notemanager import i18n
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
            return i18n.t("rebuild.summary.uptodate", total=self.total)
        if self.tier == FULL:
            return i18n.t("rebuild.summary.full", reason=self.reason, total=self.total)
        if self.dirty_count == 0:
            reason = self.reason or i18n.t("rebuild.reason.globals_only_default")
            return i18n.t("rebuild.summary.globals_only", reason=reason)
        reuse = max(0, self.total - self.dirty_count)
        return i18n.t(
            "rebuild.summary.catchup",
            dirty=self.dirty_count,
            added=len(self.added),
            changed=len(self.changed),
            removed=len(self.removed),
            reuse=reuse,
        )


def _rel_key(fi: FileInfo) -> str:
    return fi.rel_path.as_posix()


def plan_rebuild(project_root: str | Path, *, force_full: bool = False) -> RebuildPlan:
    """比较磁盘和上次构建状态，决定走哪一档。"""
    root = Path(project_root).resolve()
    files = scan_directory(root)
    total = len(files)

    if force_full:
        return RebuildPlan(tier=FULL, reason=i18n.t("rebuild.reason.force_full"), files=files, total=total)

    nm_dir = root / ".NoteManager"
    html_dir = nm_dir / "html"
    if not (html_dir / "index.html").is_file() or not (html_dir / "_index").is_dir():
        return RebuildPlan(tier=FULL, reason=i18n.t("rebuild.reason.incomplete"), files=files, total=total)

    state = read_project_state(root)
    if not state or not isinstance(state.get("files"), dict):
        return RebuildPlan(tier=FULL, reason=i18n.t("rebuild.reason.no_manifest"), files=files, total=total)
    if str(state.get("runtime_fingerprint") or "") != runtime_fingerprint():
        # 页面里嵌着 ?v=<asset_version>，样式/脚本/模板改过之后只能重写页面
        return RebuildPlan(
            tier=FULL, reason=i18n.t("rebuild.reason.runtime_changed"), files=files, total=total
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
        tier=CATCHUP, reason=i18n.t("rebuild.reason.missed_changes"), files=files,
        added=added, changed=changed, removed=removed, total=total,
    )
    if plan.dirty_count == 0:
        if (nm_dir / "search_relations_stale").is_file():
            # 日常保存走 SQLite，不再重写大 JSON；nmr rebuild 要把静态回退补烘焙。
            plan.tier = CATCHUP
            plan.reason = i18n.t("rebuild.reason.search_stale")
        elif str(state.get("ignore_digest") or "") == build_manifest_payload(root, files).get("ignore_digest", ""):
            plan.tier = UPTODATE
        else:
            # 忽略规则变了但文件集合没变（比如 ignore 的只是非笔记文件）：只要刷新全局产物
            plan.tier = CATCHUP
            plan.reason = i18n.t("rebuild.reason.ignore_changed")
        return plan

    limit = max(FULL_MIN_COUNT, int(total * FULL_RATIO))
    if plan.dirty_count > limit:
        return RebuildPlan(
            tier=FULL,
            reason=i18n.t("rebuild.reason.too_many_dirty", dirty=plan.dirty_count, limit=limit),
            files=files, total=total,
        )
    return plan


def _rebuild_index_safe(root: Path, progress, *, force: bool = True) -> None:
    """Rebuild the SQLite index after a rebuild; failure keeps the JSON path."""
    try:
        from notemanager.index_db import needs_rebuild, rebuild_index

        if not force and not needs_rebuild(root):
            progress(i18n.t("rebuild.index.uptodate"))
            return
        progress(i18n.t("rebuild.index.building"))
        status = rebuild_index(root)
        mode = i18n.t("rebuild.index.mode_fts5" if status.fts5 else "rebuild.index.mode_scan")
        progress(
            i18n.t("rebuild.index.ready", notes=status.note_count, entries=status.entry_count, mode=mode)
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
    summary = i18n.t("rebuild.summary.elapsed", summary=plan.summary(), elapsed=f"{elapsed:.1f}")
    p("  ✓ " + summary)
    return {"tier": plan.tier, "reason": plan.reason, "plan": plan, "elapsed": elapsed,
            "summary": summary}
