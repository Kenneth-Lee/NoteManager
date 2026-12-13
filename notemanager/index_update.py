"""Incremental note updates shared by save, watcher and note creation.

The save API, the file watcher and the "new note" path all need the same
operation: render one note, update its index rows, find pages affected through
the reverse reference index, render those pages, and keep the database clean.
Keeping that sequence in one module prevents the three callers from drifting.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

from notemanager import index_db
from notemanager.builder import (
    _delete_page,
    _load_ui_plugin_bundle,
    _make_grep_search,
    render_pages,
    render_source,
)
from notemanager.note_facts import extract_note_facts

logger = logging.getLogger(__name__)

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def project_lock(project_root: str | Path) -> threading.RLock:
    """One re-entrant lock per project, shared by save/watcher/background jobs."""
    key = str(Path(project_root).resolve())
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _LOCKS[key] = lock
        return lock


def open_usable_index(project_root: str | Path):
    """Open the index only when it is enabled, clean and schema-complete."""
    try:
        index = index_db.open_index(project_root)
    except Exception:
        return None
    try:
        if (
            (index.get_meta("dirty") or "") == "1"
            or not index.get_meta("source")
            or index.get_meta("refs_ready") != "1"
            or index.get_meta("facts_version") != str(index_db.INDEX_FACTS_VERSION)
        ):
            index.close()
            return None
    except Exception:
        index.close()
        return None
    return index


@dataclass(frozen=True)
class UpdateResult:
    build_seq: int
    affected: int
    written: int
    affected_paths: tuple[str, ...] = ()


def _mark_dirty(index) -> None:
    try:
        with index.transaction():
            index.set_meta("dirty", "1")
    except Exception:
        logger.debug("标记索引库 dirty 失败", exc_info=True)


def _relative(root: Path, path: str | Path) -> Path:
    p = Path(path)
    if p.is_absolute():
        return p.resolve().relative_to(root)
    return p


def update_note(project_root: str | Path, rel_path: str | Path) -> UpdateResult | None:
    """Incrementally update one already-written note.

    Returns ``None`` when the index is unavailable/dirty; the caller must use the
    legacy page path in that case. Source content must already be on disk.
    """
    root = Path(project_root).resolve()
    rel = _relative(root, rel_path)
    with project_lock(root):
        index = open_usable_index(root)
        if index is None:
            return None
        try:
            fi, rendered = render_source(root, rel)
            doc_paths = {
                f.rel_path.with_suffix(".html").as_posix() for f in index.files()
            }
            raw_facts = extract_note_facts(root, fi, rendered, doc_paths=doc_paths)
            with index.transaction():
                seq = index.next_build_seq()
                sync = index.sync_note(raw_facts, build_seq=seq)
                affected = index.affected_pages(
                    sync.changed_target_keys, exclude=rel.as_posix(),
                )
            targets = index.targets()
            labels, candidates, titles = index.labels()
            files = index.files()
            ui_plugin = _load_ui_plugin_bundle(root)
            grep_search = _make_grep_search(files, root)
            written = render_pages(
                root,
                [rel.as_posix()] + sorted(p.as_posix() for p in affected),
                ref_targets=targets,
                ref_labels=labels,
                ref_candidates=candidates,
                label_titles=titles,
                ui_plugin=ui_plugin,
                grep_search=grep_search,
                build_seq=seq,
                rendered_by_path={rel.as_posix(): rendered},
            )
            resolved_facts = extract_note_facts(
                root, fi, rendered, doc_paths=doc_paths,
                resolve_targets=targets,
                resolve_labels=labels,
                resolve_candidates=candidates,
                resolve_titles=titles,
                grep_search=grep_search,
            )
            with index.transaction():
                index.sync_note(resolved_facts, build_seq=seq)
                index.set_meta("dirty", "0")
            affected_facts = []
            for page in sorted(affected):
                afi, arendered = render_source(root, page)
                affected_facts.append(extract_note_facts(
                    root, afi, arendered, doc_paths=doc_paths,
                    resolve_targets=targets,
                    resolve_labels=labels,
                    resolve_candidates=candidates,
                    resolve_titles=titles,
                    grep_search=grep_search,
                ))
            if affected_facts:
                with index.transaction():
                    for afacts in affected_facts:
                        index.sync_note(afacts, build_seq=seq)
            return UpdateResult(
                build_seq=seq,
                affected=len(affected),
                written=len(written),
                affected_paths=tuple(sorted(
                    {rel.as_posix()} | {p.as_posix() for p in affected}
                )),
            )
        except Exception:
            _mark_dirty(index)
            logger.exception("索引增量更新失败: %s", rel)
            return None
        finally:
            index.close()


def _render_affected_and_sync(
    root: Path,
    index,
    affected: set[Path],
    *,
    doc_paths: set[str],
    seq: int,
) -> int:
    """Render affected pages with current DB targets and sync their facts."""
    if not affected:
        return 0
    targets = index.targets()
    labels, candidates, titles = index.labels()
    files = index.files()
    ui_plugin = _load_ui_plugin_bundle(root)
    grep_search = _make_grep_search(files, root)
    written = render_pages(
        root,
        sorted(p.as_posix() for p in affected),
        ref_targets=targets,
        ref_labels=labels,
        ref_candidates=candidates,
        label_titles=titles,
        ui_plugin=ui_plugin,
        grep_search=grep_search,
        build_seq=seq,
    )
    affected_facts = []
    for page in sorted(affected):
        afi, arendered = render_source(root, page)
        affected_facts.append(extract_note_facts(
            root, afi, arendered, doc_paths=doc_paths,
            resolve_targets=targets,
            resolve_labels=labels,
            resolve_candidates=candidates,
            resolve_titles=titles,
            grep_search=grep_search,
        ))
    if affected_facts:
        with index.transaction():
            for afacts in affected_facts:
                index.sync_note(afacts, build_seq=seq)
    return len(written)


def remove_note(project_root: str | Path, rel_path: str | Path) -> UpdateResult | None:
    """Remove one note from the index and re-render pages that referenced it."""
    root = Path(project_root).resolve()
    rel = _relative(root, rel_path)
    with project_lock(root):
        index = open_usable_index(root)
        if index is None:
            return None
        try:
            with index.transaction():
                seq = index.next_build_seq()
                sync = index.remove_note_rows(rel.as_posix(), build_seq=seq)
                affected = index.affected_pages(sync.changed_target_keys)
            _delete_page(root / ".NoteManager" / "html", rel)
            doc_paths = {
                f.rel_path.with_suffix(".html").as_posix() for f in index.files()
            }
            written = _render_affected_and_sync(
                root, index, affected, doc_paths=doc_paths, seq=seq,
            )
            with index.transaction():
                index.set_meta("dirty", "0")
            return UpdateResult(
                build_seq=seq,
                affected=len(affected),
                written=written,
                affected_paths=tuple(sorted(
                    {rel.as_posix()} | {p.as_posix() for p in affected}
                )),
            )
        except Exception:
            _mark_dirty(index)
            logger.exception("索引删除更新失败: %s", rel)
            return None
        finally:
            index.close()


def rename_note(
    project_root: str | Path,
    old_rel_path: str | Path,
    new_rel_path: str | Path,
) -> UpdateResult | None:
    """Rename one note in the index and re-render pages affected by old/new keys."""
    root = Path(project_root).resolve()
    old_rel = _relative(root, old_rel_path)
    new_rel = _relative(root, new_rel_path)
    with project_lock(root):
        index = open_usable_index(root)
        if index is None:
            return None
        try:
            fi, rendered = render_source(root, new_rel)
            doc_paths = {
                f.rel_path.with_suffix(".html").as_posix() for f in index.files()
            }
            doc_paths.add(new_rel.with_suffix(".html").as_posix())
            raw_facts = extract_note_facts(root, fi, rendered, doc_paths=doc_paths)
            with index.transaction():
                seq = index.next_build_seq()
                old_sync = index.remove_note_rows(old_rel.as_posix(), build_seq=seq)
                new_sync = index.sync_note(raw_facts, build_seq=seq)
                keys = set(old_sync.changed_target_keys) | set(new_sync.changed_target_keys)
                affected = index.affected_pages(keys, exclude=new_rel.as_posix())
            _delete_page(root / ".NoteManager" / "html", old_rel)
            targets = index.targets()
            labels, candidates, titles = index.labels()
            files = index.files()
            ui_plugin = _load_ui_plugin_bundle(root)
            grep_search = _make_grep_search(files, root)
            written = render_pages(
                root,
                [new_rel.as_posix()] + sorted(p.as_posix() for p in affected),
                ref_targets=targets,
                ref_labels=labels,
                ref_candidates=candidates,
                label_titles=titles,
                ui_plugin=ui_plugin,
                grep_search=grep_search,
                build_seq=seq,
                rendered_by_path={new_rel.as_posix(): rendered},
            )
            resolved_facts = extract_note_facts(
                root, fi, rendered, doc_paths=doc_paths,
                resolve_targets=targets,
                resolve_labels=labels,
                resolve_candidates=candidates,
                resolve_titles=titles,
                grep_search=grep_search,
            )
            with index.transaction():
                index.sync_note(resolved_facts, build_seq=seq)
                index.set_meta("dirty", "0")
            written_count = len(written) + _render_affected_and_sync(
                root, index, affected, doc_paths=doc_paths, seq=seq,
            )
            return UpdateResult(
                build_seq=seq,
                affected=len(affected),
                written=written_count,
                affected_paths=tuple(sorted(
                    {old_rel.as_posix(), new_rel.as_posix()}
                    | {p.as_posix() for p in affected}
                )),
            )
        except Exception:
            _mark_dirty(index)
            logger.exception("索引重命名更新失败: %s -> %s", old_rel, new_rel)
            return None
        finally:
            index.close()
