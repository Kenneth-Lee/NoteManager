"""Per-project idle refresh for the expensive, project-wide derived artifacts.

Pages, SQLite facts, search and relations are updated synchronously by the save
and watcher paths.  Overview/home/activity/assets/status still read every page;
they are allowed to catch up after the user stops editing instead of running on
the save path.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from notemanager.index_update import project_lock

logger = logging.getLogger(__name__)

IDLE_DELAY = 3.0
_TIMERS: dict[str, threading.Timer] = {}
_GENERATION: dict[str, int] = {}
_LOCK = threading.Lock()


def schedule(
    project_root: str | Path,
    *,
    delay: float = IDLE_DELAY,
    on_complete: Callable[[Path], None] | None = None,
    on_error: Callable[[Path, Exception], None] | None = None,
    repair_index: bool = False,
) -> None:
    """(Re)schedule one idle global rebuild or SQLite repair for a project."""
    key = str(Path(project_root).resolve())
    with _LOCK:
        _GENERATION[key] = _GENERATION.get(key, 0) + 1
        gen = _GENERATION[key]
        old = _TIMERS.pop(key, None)
        if old is not None:
            old.cancel()
        timer = threading.Timer(
            delay, _run, args=(key, gen, on_complete, on_error, repair_index),
        )
        timer.daemon = True
        _TIMERS[key] = timer
        timer.start()


def cancel_all() -> None:
    """Cancel all pending idle refresh timers during daemon shutdown."""
    with _LOCK:
        for key in list(_GENERATION.keys()):
            _GENERATION[key] = _GENERATION.get(key, 0) + 1
        timers = list(_TIMERS.values())
        _TIMERS.clear()
    for timer in timers:
        try:
            timer.cancel()
        except Exception:
            pass


def _run(key: str, gen: int, on_complete, on_error, repair_index: bool) -> None:
    with _LOCK:
        if _GENERATION.get(key) != gen:
            return
        _TIMERS.pop(key, None)
    root = Path(key)
    with project_lock(root):
        with _LOCK:
            if _GENERATION.get(key) != gen:
                return
        try:
            started = time.perf_counter()
            if repair_index:
                from notemanager.index_db import needs_rebuild, rebuild_index

                if not needs_rebuild(root):
                    return
                status = rebuild_index(root)
                logger.info(
                    "空闲索引库修复完成: %s（%d 篇，%.2fs）",
                    root, status.note_count, time.perf_counter() - started,
                )
            else:
                from notemanager.builder import rebuild_globals_only

                rebuild_globals_only(
                    root,
                    refresh_static_assets=False,
                    refresh_project_assets=False,
                    write_search_relations=False,
                )
                logger.info(
                    "空闲全局产物更新完成: %s（%.2fs）",
                    root, time.perf_counter() - started,
                )
        except Exception as exc:
            logger.exception("空闲全局产物更新失败: %s", root)
            if on_error is not None:
                try:
                    on_error(root, exc)
                except Exception:
                    logger.debug("空闲全局刷新失败回调出错", exc_info=True)
            return
    if on_complete is not None:
        try:
            on_complete(root)
        except Exception:
            logger.debug("空闲全局刷新完成回调出错", exc_info=True)
