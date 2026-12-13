"""File system watcher for NoteManager.

Uses watchdog to monitor .rst/.md/.txt file changes and triggers incremental updates.
"""

import logging
import threading
import time
from pathlib import Path

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from notemanager.scanner import (
    INCLUDE_EXTENSIONS,
    SKIP_DIRS,
    load_ignore_rules,
    is_ignored_path,
)

logger = logging.getLogger(__name__)

_SUPPRESS_LOCK = threading.Lock()
_SUPPRESSED_UNTIL: dict[str, float] = {}


_NON_SOURCE_DIRS = {".NoteManager", "_build", "_extensions", "__pycache__", ".git", ".svn", ".hg"}


def _is_asset_event(project_root: str | Path, fpath: str | Path) -> bool:
    """工程内的非文档资源（图片、drawio 等被 _ASSET_EXTENSIONS 收录的文件）发生变化。
    不在监控范围（被忽略、.NoteManager 内、保留的运行时 _static 文件）返回 False。"""
    from notemanager.builder import _ASSET_EXTENSIONS, _is_reserved_runtime_static

    try:
        root = Path(project_root).resolve()
        p = Path(fpath).resolve()
        rel = p.relative_to(root)
    except (OSError, ValueError):
        return False
    parts = rel.parts
    # 资源不受 SKIP_DIRS 约束：那个集合里有 _static（文档扫描跳过它，图片恰恰都放在那里），
    # 只排除输出目录和版本库目录，与 _copy_project_assets 的口径一致
    if any(part in _NON_SOURCE_DIRS for part in parts):
        return False
    if p.suffix.lower() not in _ASSET_EXTENSIONS or p.suffix.lower() in INCLUDE_EXTENSIONS:
        return False
    if is_ignored_path(root, p):
        return False
    if _is_reserved_runtime_static(rel):
        return False
    return True


def suppress_path(path: str | Path, seconds: float = 2.0) -> None:
    """Suppress watcher-triggered rebuild for a path in a short time window."""
    abs_path = str(Path(path).resolve())
    until = time.time() + max(0.1, float(seconds))
    with _SUPPRESS_LOCK:
        _SUPPRESSED_UNTIL[abs_path] = until


def _is_suppressed(path: str | Path) -> bool:
    abs_path = str(Path(path).resolve())
    now = time.time()
    with _SUPPRESS_LOCK:
        until = _SUPPRESSED_UNTIL.get(abs_path)
        if until is None:
            return False
        if until <= now:
            _SUPPRESSED_UNTIL.pop(abs_path, None)
            return False
        return True


class NoteEventHandler(FileSystemEventHandler):
    """Handle file system events for .rst/.md/.txt files."""

    def __init__(self, project_root: Path, debounce_seconds: float = 0.3):
        self.project_root = project_root.resolve()
        self.debounce_seconds = debounce_seconds
        self._ignore_rules = load_ignore_rules(self.project_root)
        self._pending = {}  # abs_path -> event_type
        self._timer = None
        self._lock = threading.Lock()

    def _is_target(self, path: str) -> bool:
        """Check if this file path should be monitored."""
        p = Path(path)
        # 文档之外的资源文件（图片、drawio……）也要进 _schedule_update：同步到 html 目录
        # 由 _is_asset_event 分支处理。以前这里直接排除（_static 又在 SKIP_DIRS 里），资源同步
        # 那条分支永远走不到——外部编辑器往 _static 拷一张新图，页面里就是裂图。
        if _is_asset_event(self.project_root, path):
            return True
        if p.suffix.lower() not in INCLUDE_EXTENSIONS:
            return False
        try:
            rel = p.relative_to(self.project_root)
            if any(part in SKIP_DIRS for part in rel.parts):
                return False
            if is_ignored_path(
                self.project_root, p, is_dir=False, rules=self._ignore_rules,
            ):
                return False
            return True
        except ValueError:
            return False

    def _schedule_update(self, path: str, event_type: str):
        """Debounce rapid events for the same file."""
        abs_path = str(Path(path).resolve())
        if _is_suppressed(abs_path):
            return

        with self._lock:
            self._pending[abs_path] = event_type

            if self._timer is not None:
                self._timer.cancel()

            def process():
                with self._lock:
                    pending = dict(self._pending)
                    self._pending.clear()
                    self._timer = None

                from notemanager.builder import sync_project_asset, update_file, remove_file
                from notemanager.index_update import project_lock, update_note

                source_changed = False
                index_updated = False
                affected_unknown = False
                affected_html: set[str] = set()

                def _add_affected_paths(result) -> None:
                    for rel in result.affected_paths:
                        affected_html.add(Path(rel).with_suffix(".html").as_posix())

                with project_lock(self.project_root):
                    for fpath, etype in pending.items():
                        try:
                            if _is_asset_event(self.project_root, fpath):
                                # 资源文件（图片、drawio……）变了：同步到 html 目录并通知页面刷新即可，
                                # 不重建笔记——外部编辑器保存一张图/drawio 后页面自动更新。
                                sync_project_asset(self.project_root, fpath, deleted=(etype == "deleted"))
                                continue
                            if etype == "deleted":
                                from notemanager.index_update import remove_note

                                result = remove_note(self.project_root, fpath)
                                if result is not None:
                                    index_updated = True
                                    _add_affected_paths(result)
                                else:
                                    remove_file(self.project_root, fpath)
                                    source_changed = True
                                    affected_unknown = True
                            else:
                                if Path(fpath).exists():
                                    result = update_note(self.project_root, fpath)
                                    if result is not None:
                                        index_updated = True
                                        _add_affected_paths(result)
                                    else:
                                        update_file(
                                            self.project_root,
                                            fpath,
                                            refresh_static_assets=False,
                                            refresh_project_assets=False,
                                        )
                                        source_changed = True
                                        affected_unknown = True
                        except Exception as e:
                            logger.error("处理 %s 时出错: %s", fpath, e)
                            source_changed = True

                if source_changed:
                    try:
                        from notemanager.index_db import mark_dirty

                        mark_dirty(self.project_root)
                    except Exception:
                        pass
                    try:
                        from notemanager import idle_refresh

                        idle_refresh.schedule(self.project_root, repair_index=True)
                    except Exception:
                        logger.debug("调度索引库修复失败", exc_info=True)

                # Notify web clients immediately: page HTML/SQLite/search/relations are current.
                try:
                    from notemanager.web import notify_event

                    payload = {"directory": str(self.project_root)}
                    if index_updated and not affected_unknown:
                        payload["affected_html"] = sorted(affected_html)
                    notify_event("build_complete", payload)
                except Exception:
                    pass

                # Overview/home/activity/assets/status are O(N): let them catch up after
                # the user stops touching files.  Only index/topics pages need the late event.
                if index_updated and not source_changed:
                    try:
                        from notemanager import idle_refresh
                        from notemanager.web import notify_event

                        def _idle_done(root: Path) -> None:
                            notify_event("build_complete", {
                                "directory": str(root),
                                "affected_html": ["index.html", "topics.html"],
                            })

                        def _idle_error(root: Path, exc: Exception) -> None:
                            notify_event("build_failed", {
                                "directory": str(root), "error": str(exc),
                            })

                        idle_refresh.schedule(
                            self.project_root,
                            on_complete=_idle_done,
                            on_error=_idle_error,
                        )
                    except Exception:
                        logger.debug("调度空闲全局刷新失败", exc_info=True)

            self._timer = threading.Timer(self.debounce_seconds, process)
            self._timer.daemon = True
            self._timer.start()

    def _on_ignore_file_changed(self):
        """Reload .nmrignore and apply the change (only the files it affects).

        忽略规则一变，受影响的是“被纳入/被排除的那几篇”，不需要整工程重建：
        走分级重建的补齐档（docs/重新构建分级.md）。"""
        self._ignore_rules = load_ignore_rules(self.project_root)
        try:
            from notemanager.rebuild import tiered_build

            result = tiered_build(self.project_root)
            logger.info(".nmrignore 变更后%s", result.get("summary") or "已重建")
            from notemanager.web import notify_event

            notify_event("build_complete", {"directory": str(self.project_root)})
        except Exception as e:
            logger.error(".nmrignore 变更后重建失败: %s", e)
            # 兜底：增量走不通就整工程重建一次，别让忽略规则处于半生效状态
            try:
                from notemanager.builder import full_build

                full_build(self.project_root)
            except Exception:
                logger.exception("整工程重建也失败: %s", self.project_root)
            try:
                from notemanager.index_db import mark_dirty

                mark_dirty(self.project_root)
            except Exception:
                pass

    def on_created(self, event):
        if not event.is_directory and Path(event.src_path).name == ".nmrignore":
            self._on_ignore_file_changed()
            return
        if not event.is_directory and self._is_target(event.src_path):
            logger.info("新增: %s", event.src_path)
            self._schedule_update(event.src_path, "created")

    def on_modified(self, event):
        if not event.is_directory and Path(event.src_path).name == ".nmrignore":
            self._on_ignore_file_changed()
            return
        if not event.is_directory and self._is_target(event.src_path):
            self._schedule_update(event.src_path, "modified")

    def on_deleted(self, event):
        if not event.is_directory and Path(event.src_path).name == ".nmrignore":
            self._on_ignore_file_changed()
            return
        if not event.is_directory and self._is_target(event.src_path):
            logger.info("删除: %s", event.src_path)
            self._schedule_update(event.src_path, "deleted")

    def on_moved(self, event):
        if not event.is_directory:
            if self._is_target(event.src_path):
                logger.info("移走: %s", event.src_path)
                self._schedule_update(event.src_path, "deleted")
            if self._is_target(event.dest_path):
                logger.info("移入: %s", event.dest_path)
                self._schedule_update(event.dest_path, "created")


def start_watcher(project_root: str | Path, debounce: float = 0.3) -> Observer:
    """Start watching a directory for file changes.

    Returns the Observer instance (call .stop() to stop).
    """
    project_root = Path(project_root).resolve()

    handler = NoteEventHandler(project_root, debounce)
    observer = Observer()
    observer.schedule(handler, str(project_root), recursive=True)
    # daemon 没运行期间拷进来的图片/drawio 没有事件可收：启动时补一遍同步（按 mtime/大小比较，
    # 没变的文件不动）。在后台线程里做，不拖慢启动。
    threading.Thread(target=sync_new_assets, args=(project_root,), daemon=True).start()

    return observer


def sync_new_assets(project_root: str | Path, only_missing: bool = False) -> int:
    """把工程里 html 目录还没有（或比源旧）的资源文件同步过去，返回同步的个数。"""
    from notemanager.builder import _ASSET_EXTENSIONS, load_ignore_rules, sync_project_asset

    root = Path(project_root).resolve()
    if not (root / ".NoteManager" / "html").is_dir():
        return 0
    rules = load_ignore_rules(root)
    n = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in _ASSET_EXTENSIONS:
            continue
        rel = path.relative_to(root)
        if any(part in _NON_SOURCE_DIRS for part in rel.parts):
            continue
        if is_ignored_path(root, path, is_dir=False, rules=rules):
            continue
        if sync_project_asset(root, path):
            n += 1
    if n:
        logger.info("已同步 %d 个资源文件到 html 目录", n)
    return n
