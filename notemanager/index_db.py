"""Per-project SQLite index database.

This module is the first (non-integrated) step of the save/index redesign described
in ``docs/保存路径与增量索引设计.md``.  It owns the schema and a read/import path
that builds the database from the existing static artifacts.  The save path is not
switched to it yet; ``builder.update_pages`` remains the active implementation.

The database lives at ``<project>/.NoteManager/index.db``.  ``files``,
``headings``, ``labels``, ``dtags``, ``links``, ``refs``, ``ref_targets`` and
``search_entries`` hold per-note facts; the JSON artifacts remain the export and
fallback representation until the later phases.

Phase 1 imports from the existing static artifacts.  The ``refs`` table is
intentionally empty here: source-reference extraction belongs to the per-note
sync path (Phase 2), where the renderer can record the exact reference keys.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from notemanager.indexer import filter_search_documents
from notemanager.note_facts import NoteFacts
from notemanager.scanner import FileInfo, scan_directory

logger = logging.getLogger(__name__)

INDEX_DB_NAME = "index.db"
SCHEMA_VERSION = 1
# 逐篇事实/搜索条目/反向索引语义的版本。改动 note_facts/ref_resolver/indexer
# 的抽取规则时要加一，强制下一次 rebuild 重建索引库。
INDEX_FACTS_VERSION = 2


class IndexUnavailable(RuntimeError):
    """sqlite3 is missing or the project index cannot be opened."""


class IndexSchemaError(RuntimeError):
    """The on-disk schema is not compatible with this code."""


@dataclass(frozen=True)
class IndexCapabilities:
    available: bool
    fts5: bool
    sqlite_version: str = ""
    reason: str = ""


@dataclass(frozen=True)
class IndexStatus:
    note_count: int
    entry_count: int
    heading_count: int
    label_count: int
    dtag_count: int
    link_count: int
    target_count: int
    build_seq: int
    fts5: bool


@dataclass(frozen=True)
class SyncResult:
    """Result of replacing one note's rows in the index."""

    rel_path: Path
    build_seq: int
    changed_target_keys: tuple[tuple[str, str], ...] = ()


_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS files (
    rel_path TEXT PRIMARY KEY,
    ext TEXT NOT NULL,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL,
    html_rel TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    main_anchor TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS headings (
    rel_path TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    anchor TEXT NOT NULL,
    level INTEGER NOT NULL,
    title TEXT NOT NULL,
    line INTEGER,
    PRIMARY KEY (rel_path, anchor)
);

CREATE TABLE IF NOT EXISTS labels (
    rel_path TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    label TEXT NOT NULL,
    anchor TEXT NOT NULL,
    title TEXT,
    PRIMARY KEY (rel_path, label)
);
CREATE INDEX IF NOT EXISTS labels_by_label ON labels(label);

CREATE TABLE IF NOT EXISTS dtags (
    rel_path TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (rel_path, tag)
);

CREATE TABLE IF NOT EXISTS links (
    src_rel TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    dst_html TEXT NOT NULL,
    anchor TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'link',
    PRIMARY KEY (src_rel, dst_html, anchor, kind)
);
CREATE INDEX IF NOT EXISTS links_by_dst ON links(dst_html);

CREATE TABLE IF NOT EXISTS refs (
    src_rel TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    key_norm TEXT NOT NULL,
    PRIMARY KEY (src_rel, kind, key_norm)
);
CREATE INDEX IF NOT EXISTS refs_by_key ON refs(kind, key_norm);

CREATE TABLE IF NOT EXISTS ref_targets (
    rel_path TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    key_norm TEXT NOT NULL,
    html_path TEXT NOT NULL,
    title TEXT NOT NULL,
    PRIMARY KEY (kind, key_norm, html_path)
);
CREATE INDEX IF NOT EXISTS ref_targets_by_key ON ref_targets(kind, key_norm);
CREATE INDEX IF NOT EXISTS ref_targets_by_rel ON ref_targets(rel_path);

CREATE TABLE IF NOT EXISTS search_entries (
    id INTEGER PRIMARY KEY,
    rel_path TEXT NOT NULL REFERENCES files(rel_path) ON DELETE CASCADE,
    type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    path TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    snippet TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS search_entries_by_rel ON search_entries(rel_path);
CREATE INDEX IF NOT EXISTS search_entries_by_type ON search_entries(type);
"""

_FTS_SCHEMA_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS search_fts USING fts5(
    title, text, snippet,
    content='search_entries', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS search_entries_ai AFTER INSERT ON search_entries BEGIN
    INSERT INTO search_fts(rowid, title, text, snippet)
    VALUES (new.id, new.title, new.text, new.snippet);
END;
CREATE TRIGGER IF NOT EXISTS search_entries_ad AFTER DELETE ON search_entries BEGIN
    INSERT INTO search_fts(search_fts, rowid, title, text, snippet)
    VALUES ('delete', old.id, old.title, old.text, old.snippet);
END;
CREATE TRIGGER IF NOT EXISTS search_entries_au AFTER UPDATE ON search_entries BEGIN
    INSERT INTO search_fts(search_fts, rowid, title, text, snippet)
    VALUES ('delete', old.id, old.title, old.text, old.snippet);
    INSERT INTO search_fts(rowid, title, text, snippet)
    VALUES (new.id, new.title, new.text, new.snippet);
END;
"""


def probe_capabilities() -> IndexCapabilities:
    """Check whether the runtime can open the index database (and FTS5)."""
    try:
        import sqlite3 as _sqlite3
    except Exception as exc:  # pragma: no cover - platform-specific missing stdlib
        return IndexCapabilities(False, False, reason=f"sqlite3 不可用: {exc}")
    con = _sqlite3.connect(":memory:")
    try:
        try:
            con.execute("CREATE VIRTUAL TABLE _nm_probe_fts USING fts5(x)")
            fts5 = True
        except _sqlite3.OperationalError:
            fts5 = False
    finally:
        con.close()
    return IndexCapabilities(True, fts5, _sqlite3.sqlite_version)


def _norm_key(value: str) -> str:
    return " ".join(str(value or "").split()).casefold()


def _norm_html_path(value: str) -> str:
    """HTML 相对路径统一成 POSIX 分隔符后再查 ``html_to_src``。

    旧版本在 Windows 生成的 search_index.json / ref_labels.json 里是反斜杠；
    表里的文件和目标路径一直是 posix，不归一化就会整批对不上而被跳过。
    """
    return str(value or "").replace("\\", "/")


def _html_to_source(files: list[FileInfo]) -> dict[str, str]:
    return {f.rel_path.with_suffix(".html").as_posix(): f.rel_path.as_posix() for f in files}


def _source_to_html(files: list[FileInfo]) -> dict[str, str]:
    return {f.rel_path.as_posix(): f.rel_path.with_suffix(".html").as_posix() for f in files}


def open_index(project_root: str | Path, *, create: bool = False) -> "ProjectIndex":
    """Open (or create) ``<project>/.NoteManager/index.db``.

    Raises :class:`IndexUnavailable` when sqlite3 is unavailable or the database
    does not exist in read-only mode, and :class:`IndexSchemaError` for an
    incompatible schema.
    """
    root = Path(project_root).resolve()
    caps = probe_capabilities()
    if not caps.available:
        raise IndexUnavailable(caps.reason or "sqlite3 不可用")

    db_path = root / ".NoteManager" / INDEX_DB_NAME
    if not db_path.is_file() and not create:
        raise IndexUnavailable(f"索引库不存在: {db_path}")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    try:
        _ensure_schema(conn, caps, create=create)
    except Exception:
        conn.close()
        raise
    return ProjectIndex(root, db_path, conn, caps)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def _schema_version(conn: sqlite3.Connection) -> int | None:
    if not _table_exists(conn, "meta"):
        return None
    row = conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    if row is None:
        return None
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return None


def _ensure_schema(conn: sqlite3.Connection, caps: IndexCapabilities, *, create: bool) -> None:
    version = _schema_version(conn)
    if version is None:
        if not create:
            raise IndexSchemaError("索引库为空或缺少 schema_version")
        conn.executescript(_SCHEMA_SQL)
        if caps.fts5:
            conn.executescript(_FTS_SCHEMA_SQL)
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        conn.commit()
        return
    if version != SCHEMA_VERSION:
        raise IndexSchemaError(f"索引库 schema 版本不兼容: {version} != {SCHEMA_VERSION}")
    # 同一工程可能在装配了 FTS5 和没有 FTS5 的 Python 之间切换。保持
    # search_entries 为唯一真相：有 FTS5 时补建并回填；没有时拆掉 FTS，
    # 避免旧触发器在新运行时插入时把保存路径打挂。
    has_fts = _table_exists(conn, "search_fts")
    if caps.fts5 and not has_fts:
        conn.executescript(_FTS_SCHEMA_SQL)
        conn.execute(
            "INSERT INTO search_fts(rowid, title, text, snippet) "
            "SELECT id, title, text, snippet FROM search_entries"
        )
        conn.commit()
    elif not caps.fts5 and has_fts:
        conn.executescript(
            "DROP TRIGGER IF EXISTS search_entries_ai;"
            "DROP TRIGGER IF EXISTS search_entries_ad;"
            "DROP TRIGGER IF EXISTS search_entries_au;"
            "DROP TABLE IF EXISTS search_fts;"
        )
        conn.commit()


class ProjectIndex:
    """Thin owner of one project's SQLite connection and derived facts."""

    def __init__(
        self,
        root: Path,
        db_path: Path,
        conn: sqlite3.Connection,
        capabilities: IndexCapabilities,
    ):
        self.root = root
        self.db_path = db_path
        self.conn = conn
        self.capabilities = capabilities

    def __enter__(self) -> "ProjectIndex":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def snapshot(self):
        """Read-only-ish context; Phase 1 keeps the connection open for the block."""
        yield self

    @contextmanager
    def transaction(self):
        """One writer transaction. Nested transactions are not supported."""
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            yield self
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def clear(self) -> None:
        """Remove all per-note rows; metadata is kept for schema/version."""
        for table in (
            "search_entries", "ref_targets", "refs", "links", "dtags",
            "labels", "headings", "files",
        ):
            self.conn.execute(f"DELETE FROM {table}")

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES(?, ?)", (key, value)
        )

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if row is None else str(row[0])

    def insert_files(self, files: list[FileInfo]) -> None:
        for fi in files:
            self.conn.execute(
                "INSERT INTO files(rel_path, ext, mtime_ns, size, html_rel, title, main_anchor) "
                "VALUES(?, ?, ?, ?, ?, ?, ?)",
                (
                    fi.rel_path.as_posix(),
                    fi.ext,
                    int(fi.mtime * 1_000_000_000),
                    int(fi.size),
                    fi.rel_path.with_suffix(".html").as_posix(),
                    fi.rel_path.stem,
                    "",
                ),
            )

    def insert_search_entries(self, entries: list[dict], html_to_src: dict[str, str]) -> int:
        inserted = 0
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            path = _norm_html_path(entry.get("path") or "")
            html = path.split("#", 1)[0]
            rel = html_to_src.get(html)
            if rel is None:
                continue
            self.conn.execute(
                "INSERT INTO search_entries(rel_path, type, title, path, text, snippet) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    rel,
                    str(entry.get("type") or ""),
                    str(entry.get("title") or ""),
                    path,
                    str(entry.get("text") or ""),
                    str(entry.get("snippet") or ""),
                ),
            )
            inserted += 1
        return inserted

    def insert_headings(self, entries: list[dict], html_to_src: dict[str, str]) -> int:
        inserted = 0
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("type") != "chapter":
                continue
            path = _norm_html_path(entry.get("path") or "")
            html, _, anchor = path.partition("#")
            rel = html_to_src.get(html)
            if rel is None or not anchor:
                continue
            snippet = str(entry.get("snippet") or "")
            level = 0
            if snippet.startswith("H") and ":" in snippet:
                try:
                    level = int(snippet[1:snippet.index(":")])
                except ValueError:
                    level = 0
            self.conn.execute(
                "INSERT OR IGNORE INTO headings(rel_path, anchor, level, title, line) "
                "VALUES(?, ?, ?, ?, NULL)",
                (rel, anchor, level, str(entry.get("title") or "")),
            )
            inserted += 1
        return inserted

    def insert_dtags(self, entries: list[dict], html_to_src: dict[str, str]) -> int:
        inserted = 0
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("type") != "dtag":
                continue
            path = _norm_html_path(entry.get("path") or "")
            rel = html_to_src.get(path.split("#", 1)[0])
            tag = str(entry.get("title") or "").strip()
            if rel is None or not tag:
                continue
            self.conn.execute(
                "INSERT OR IGNORE INTO dtags(rel_path, tag) VALUES(?, ?)", (rel, tag)
            )
            inserted += 1
        return inserted

    def insert_labels(
        self,
        labels: dict,
        html_to_src: dict[str, str],
        label_titles: dict | None = None,
    ) -> int:
        titles = label_titles or {}
        inserted = 0
        for label, target in labels.items():
            html, _, anchor = _norm_html_path(target or "").partition("#")
            rel = html_to_src.get(html)
            if rel is None or not anchor:
                continue
            self.conn.execute(
                "INSERT OR IGNORE INTO labels(rel_path, label, anchor, title) VALUES(?, ?, ?, ?)",
                (rel, str(label), anchor, str(titles.get(label) or label)),
            )
            inserted += 1
        return inserted

    def insert_ref_targets(self, targets: dict, html_to_src: dict[str, str]) -> int:
        inserted = 0
        for kind, bucket in targets.items():
            for key_norm, items in bucket.items():
                for item in items:
                    html_path = _norm_html_path(item.get("path") or "")
                    rel = html_to_src.get(html_path.split("#", 1)[0])
                    if rel is None:
                        continue
                    self.conn.execute(
                        "INSERT OR IGNORE INTO ref_targets"
                        "(rel_path, kind, key_norm, html_path, title) VALUES(?, ?, ?, ?, ?)",
                        (rel, kind, key_norm, html_path, str(item.get("title") or "")),
                    )
                    inserted += 1
        return inserted

    def insert_links(
        self,
        files: list[FileInfo],
        html_dir: Path,
        html_to_src: dict[str, str],
    ) -> int:
        from notemanager.relations import _LinkParser, _target

        doc_paths = set(html_to_src)
        inserted = 0
        for fi in files:
            html_rel = fi.rel_path.with_suffix(".html").as_posix()
            html_path = html_dir / fi.rel_path.with_suffix(".html")
            if not html_path.is_file():
                continue
            try:
                text = html_path.read_text(encoding="utf-8")
            except OSError:
                continue
            parser = _LinkParser()
            try:
                parser.feed(text)
                parser.close()
            except Exception:
                continue
            for href in parser.hrefs:
                dst = _target(href, html_rel, doc_paths)
                if not dst:
                    continue
                anchor = urlparse(href).fragment
                self.conn.execute(
                    "INSERT OR IGNORE INTO links(src_rel, dst_html, anchor, kind) "
                    "VALUES(?, ?, ?, 'link')",
                    (fi.rel_path.as_posix(), dst, anchor),
                )
                inserted += 1
        return inserted

    def _target_rows(self, rel_path: str) -> set[tuple[str, str, str, str]]:
        rows = self.conn.execute(
            "SELECT kind, key_norm, html_path, title FROM ref_targets WHERE rel_path=?",
            (rel_path,),
        ).fetchall()
        return {(str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows}

    def _delete_note_rows(self, rel_path: str) -> None:
        for table in ("search_entries", "ref_targets", "dtags", "labels", "headings"):
            self.conn.execute(f"DELETE FROM {table} WHERE rel_path=?", (rel_path,))
        for table in ("refs", "links"):
            self.conn.execute(f"DELETE FROM {table} WHERE src_rel=?", (rel_path,))
        self.conn.execute("DELETE FROM files WHERE rel_path=?", (rel_path,))

    def _insert_note_targets(self, rel_path: str, html_rel: str, targets: dict) -> None:
        for kind, bucket in targets.items():
            for key_norm, items in bucket.items():
                for item in items:
                    html_path = str((item or {}).get("path") or "")
                    if not html_path or html_path.split("#", 1)[0] != html_rel:
                        continue
                    self.conn.execute(
                        "INSERT OR REPLACE INTO ref_targets"
                        "(rel_path, kind, key_norm, html_path, title) VALUES(?, ?, ?, ?, ?)",
                        (
                            rel_path, str(kind), str(key_norm), html_path,
                            str((item or {}).get("title") or ""),
                        ),
                    )

    def next_build_seq(self) -> int:
        """Allocate the next page/status sequence from status.json.

        The background JSON rebuild also allocates from status.json, so pages
        written by several saves before that rebuild all share one sequence and
        the eventual status write matches them.
        """
        status = _load_json(self.root / ".NoteManager" / "status.json", {})
        current = 0
        if isinstance(status, dict):
            try:
                current = int(status.get("build_seq") or 0)
            except (TypeError, ValueError):
                current = 0
        seq = current + 1
        self.set_meta("build_seq", str(seq))
        return seq

    def sync_note(self, facts: NoteFacts, *, build_seq: int | None = None) -> SyncResult:
        """Replace one note's rows. Must be called inside :meth:`transaction`."""
        rel = facts.rel_path
        old_rows = self._target_rows(rel)
        self._delete_note_rows(rel)
        self.conn.execute(
            "INSERT INTO files(rel_path, ext, mtime_ns, size, html_rel, title, main_anchor) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            (
                rel, facts.ext, int(facts.mtime_ns), int(facts.size),
                facts.html_rel, facts.title, facts.main_anchor,
            ),
        )
        for heading in facts.headings:
            self.conn.execute(
                "INSERT OR REPLACE INTO headings(rel_path, anchor, level, title, line) "
                "VALUES(?, ?, ?, ?, ?)",
                (rel, heading.anchor, int(heading.level), heading.title, heading.line),
            )
        for label in facts.labels:
            self.conn.execute(
                "INSERT OR REPLACE INTO labels(rel_path, label, anchor, title) VALUES(?, ?, ?, ?)",
                (rel, label.label, label.anchor, label.title),
            )
        for tag in facts.dtags:
            self.conn.execute(
                "INSERT OR IGNORE INTO dtags(rel_path, tag) VALUES(?, ?)", (rel, tag)
            )
        for link in facts.links:
            self.conn.execute(
                "INSERT OR IGNORE INTO links(src_rel, dst_html, anchor, kind) VALUES(?, ?, ?, ?)",
                (rel, link.dst_html, link.anchor, link.kind),
            )
        for ref in facts.refs:
            self.conn.execute(
                "INSERT OR IGNORE INTO refs(src_rel, kind, key_norm) VALUES(?, ?, ?)",
                (rel, ref.kind, ref.key_norm),
            )
        for entry in facts.search_entries:
            self.conn.execute(
                "INSERT INTO search_entries(rel_path, type, title, path, text, snippet) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (
                    rel,
                    str(entry.get("type") or ""),
                    str(entry.get("title") or ""),
                    str(entry.get("path") or ""),
                    str(entry.get("text") or ""),
                    str(entry.get("snippet") or ""),
                ),
            )
        self._insert_note_targets(rel, facts.html_rel, facts.ref_targets)
        seq = int(build_seq if build_seq is not None else (self.get_meta("build_seq") or 0))
        if seq:
            self.set_meta("build_seq", str(seq))
        new_rows = self._target_rows(rel)
        changed_keys = {
            (kind, key_norm)
            for kind, key_norm, _html_path, _title in (old_rows ^ new_rows)
        }
        return SyncResult(
            rel_path=Path(rel),
            build_seq=seq,
            changed_target_keys=tuple(sorted(changed_keys)),
        )

    def remove_note_rows(self, rel_path: str, *, build_seq: int | None = None) -> SyncResult:
        """Delete one note's rows; returns the target keys it provided."""
        old_rows = self._target_rows(rel_path)
        self._delete_note_rows(rel_path)
        seq = int(build_seq if build_seq is not None else (self.get_meta("build_seq") or 0))
        if seq:
            self.set_meta("build_seq", str(seq))
        changed = {(kind, key_norm) for kind, key_norm, _p, _t in old_rows}
        return SyncResult(
            rel_path=Path(rel_path),
            build_seq=seq,
            changed_target_keys=tuple(sorted(changed)),
        )

    def targets(self) -> dict:
        out: dict = {}
        for row in self.conn.execute(
            "SELECT kind, key_norm, html_path, title FROM ref_targets"
        ):
            kind, key_norm, html_path, title = row
            out.setdefault(str(kind), {}).setdefault(str(key_norm), []).append({
                "title": str(title),
                "path": str(html_path),
            })
        return out

    def labels(self) -> tuple[dict[str, str], dict[str, list[str]], dict[str, str]]:
        labels: dict[str, str] = {}
        candidates: dict[str, list[str]] = {}
        titles: dict[str, str] = {}
        rows = self.conn.execute(
            "SELECT l.label, l.anchor, l.title, f.html_rel "
            "FROM labels l JOIN files f ON f.rel_path = l.rel_path "
            "ORDER BY l.label, f.html_rel, l.anchor"
        ).fetchall()
        for label, anchor, title, html_rel in rows:
            label = str(label)
            target = f"{html_rel}#{anchor}"
            labels[label] = target
            candidates.setdefault(label, []).append(target)
            titles[label] = str(title or label)
        return labels, candidates, titles

    def files(self) -> list[FileInfo]:
        rows = self.conn.execute(
            "SELECT rel_path, ext, mtime_ns, size FROM files ORDER BY rel_path"
        ).fetchall()
        out: list[FileInfo] = []
        for rel, ext, mtime_ns, size in rows:
            rel_path = Path(str(rel))
            out.append(FileInfo(
                path=self.root / rel_path,
                rel_path=rel_path,
                ext=str(ext),
                mtime=int(mtime_ns) / 1_000_000_000,
                size=int(size),
            ))
        return out

    def affected_pages(
        self,
        changed_target_keys: tuple[tuple[str, str], ...] | list[tuple[str, str]],
        *,
        exclude: str | Path | None = None,
    ) -> set[Path]:
        affected: set[Path] = set()
        for kind, key_norm in changed_target_keys:
            rows = self.conn.execute(
                "SELECT DISTINCT src_rel FROM refs WHERE kind=? AND key_norm=?",
                (kind, key_norm),
            ).fetchall()
            for (src_rel,) in rows:
                affected.add(Path(str(src_rel)))
        if exclude is not None:
            affected.discard(Path(str(exclude)))
        return affected

    def search(self, query: str, *, limit: int = 500) -> list[dict]:
        """Mapping search over ``search_entries``; regex semantics are preserved."""
        rows = self.conn.execute(
            "SELECT type, title, path, text, snippet FROM search_entries"
        ).fetchall()
        entries = [dict(row) for row in rows]
        return filter_search_documents(entries, query, limit=limit)

    def counts(self) -> dict[str, int]:
        result = {}
        for table in (
            "files", "search_entries", "headings", "labels", "dtags", "links", "ref_targets",
        ):
            row = self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            result[table] = int(row[0]) if row else 0
        return result


def rebuild_index(project_root: str | Path, *, full: bool = True) -> IndexStatus:
    """Build the index database from the project's current static artifacts.

    The full save path uses per-note ``sync_note``; this migration/rebuild
    function imports the existing search index and rendered HTML, then fills the
    reverse-reference table from source. It does not change the save path.
    """
    root = Path(project_root).resolve()
    html_dir = root / ".NoteManager" / "html"
    index_dir = html_dir / "_index"
    search_index = index_dir / "search_index.json"
    if not search_index.is_file():
        from notemanager.builder import full_build

        full_build(root)

    files = scan_directory(root)
    html_to_src = _html_to_source(files)
    entries = _load_json(search_index, {"documents": []}).get("documents") or []
    ref_labels = _load_json(index_dir / "ref_labels.json", {})
    status = _load_json(root / ".NoteManager" / "status.json", {})
    try:
        build_seq = int(status.get("build_seq") or 0) if isinstance(status, dict) else 0
    except (TypeError, ValueError):
        build_seq = 0

    from notemanager.builder import _collect_ref_targets_from_search_index
    from notemanager.encoding import read_source_text
    from notemanager.note_facts import extract_ref_keys
    from notemanager.ref_resolver import extract_label_titles

    label_titles = extract_label_titles(root, files)
    targets = _collect_ref_targets_from_search_index(index_dir) or {}
    for label, target in ref_labels.items():
        html_path = str(target or "").split("#", 1)[0]
        if not html_path:
            continue
        targets.setdefault("label", {}).setdefault(_norm_key(label), []).append({
            "title": str(label_titles.get(label) or label),
            "path": str(target),
        })

    with open_index(root, create=True) as index:
        with index.transaction():
            index.clear()
            index.insert_files(files)
            entry_count = index.insert_search_entries(entries, html_to_src)
            if entry_count != len(entries):
                logger.warning(
                    "索引导入跳过了 %d 条 search_index 条目（目标页不在文件集合内）",
                    len(entries) - entry_count,
                )
            index.insert_headings(entries, html_to_src)
            index.insert_labels(ref_labels, html_to_src, label_titles)
            index.insert_dtags(entries, html_to_src)
            index.insert_ref_targets(targets, html_to_src)
            index.insert_links(files, html_dir, html_to_src)
            for fi in files:
                try:
                    source = read_source_text(fi.path)[0]
                except Exception:
                    continue
                for ref in extract_ref_keys(source):
                    index.conn.execute(
                        "INSERT OR IGNORE INTO refs(src_rel, kind, key_norm) VALUES(?, ?, ?)",
                        (fi.rel_path.as_posix(), ref.kind, ref.key_norm),
                    )
            index.set_meta("schema_version", str(SCHEMA_VERSION))
            index.set_meta("build_seq", str(build_seq))
            index.set_meta("source", "static-artifacts")
            index.set_meta("fts5", "1" if index.capabilities.fts5 else "0")
            index.set_meta("refs_ready", "1")
            index.set_meta("facts_version", str(INDEX_FACTS_VERSION))
            index.set_meta("dirty", "0")
        counts = index.counts()
        return IndexStatus(
            note_count=counts["files"],
            entry_count=counts["search_entries"],
            heading_count=counts["headings"],
            label_count=counts["labels"],
            dtag_count=counts["dtags"],
            link_count=counts["links"],
            target_count=counts["ref_targets"],
            build_seq=build_seq,
            fts5=index.capabilities.fts5,
        )


def needs_rebuild(project_root: str | Path) -> bool:
    """True when the index is missing, dirty, or from an older/incomplete build."""
    root = Path(project_root).resolve()
    if not (root / ".NoteManager" / INDEX_DB_NAME).is_file():
        return True
    try:
        with open_index(root) as index:
            return (
                (index.get_meta("dirty") or "") == "1"
                or not index.get_meta("source")
                or index.get_meta("refs_ready") != "1"
                or index.get_meta("facts_version") != str(INDEX_FACTS_VERSION)
            )
    except Exception:
        return True


def mark_dirty(project_root: str | Path) -> None:
    """Mark an existing index stale after an external edit.

    The watcher/legacy path can update pages without maintaining the SQLite
    database.  The save path sees ``dirty=1`` and falls back to the old page
    phase until ``nmr rebuild`` rebuilds the index.
    """
    root = Path(project_root).resolve()
    if not (root / ".NoteManager" / INDEX_DB_NAME).is_file():
        return
    try:
        with open_index(root) as index:
            with index.transaction():
                index.set_meta("dirty", "1")
    except Exception:
        logger.debug("标记索引库 dirty 失败: %s", root, exc_info=True)


def _load_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return default
    return data if isinstance(data, type(default)) else default
