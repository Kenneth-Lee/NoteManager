"""Build engine for NoteManager.

Provides both full-build and incremental single-file update capabilities.
"""

import functools
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import datetime
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from html import escape as html_escape
from pathlib import Path

from notemanager import i18n
from notemanager.scanner import scan_directory, FileInfo, load_ignore_rules
from notemanager.page_paths import page_rel_path
from notemanager.encoding import read_source_text, SourceDecodeError
from notemanager.scan_manifest import build_manifest_payload, write_scan_manifest
from notemanager.renderer.rst_renderer import render_rst, _rst_clean_title_text
from notemanager.renderer.md_renderer import render_md, _md_collect_headings
from notemanager.renderer.txt_renderer import render_txt
from notemanager.renderer.template import wrap_html
from notemanager.review import (ReviewSet, pair_ref_lines, looks_like_quickfix_list,
                            parse_quickfix, quickfix_index)
from notemanager.ref_resolver import (
    collect_ref_targets,
    extract_label_titles,
    extract_labels,
    resolve_references,
)
from notemanager.index_body import extract_render_panel_inner_html
from notemanager.indexer import (
    build_index,
    extract_rst_index_directives,
    extract_rst_title_index_roles,
)
from notemanager.indexer import extract_dtags_from_sources
from notemanager.scanner import is_ignored_path
from notemanager.web_client_js import CLIENT_BOOTSTRAP_JS
from notemanager import overview as overview_mod
from notemanager import relations as relations_mod
from notemanager import activity as activity_mod
from notemanager import assets as assets_mod

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UiPluginBundle:
    css_files: list[str]
    js_files: list[str]
    custom_css_files: list[Path] = field(default_factory=list)


def _load_ui_plugin_bundle(project_root: Path) -> UiPluginBundle:
    """Load optional UI plugin config from project root .nmrui.json.

    Supported config (minimal):
      {"plugin": "modern"}
      {"enabled": false}
    """
    cfg_file = project_root / ".nmrui.json"
    if not cfg_file.is_file():
        return UiPluginBundle(css_files=[], js_files=[])

    try:
        data = json.loads(cfg_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        logger.warning("UI 插件配置读取失败，忽略: %s", cfg_file)
        return UiPluginBundle(css_files=[], js_files=[])

    if not isinstance(data, dict):
        return UiPluginBundle(css_files=[], js_files=[])
    if data.get("enabled", True) is False:
        return UiPluginBundle(css_files=[], js_files=[])

    plugin = str(
        data.get("render_theme") or data.get("theme") or data.get("plugin") or ""
    ).strip().lower()
    builtin = {
        "modern": "notemanager-theme-modern.css",
        "paper": "notemanager-theme-paper.css",
    }
    css_files: list[str] = []
    if plugin in builtin:
        css_files.append(builtin[plugin])

    custom = data.get("custom_css", data.get("css", []))
    if isinstance(custom, str):
        custom = [custom]
    if not isinstance(custom, list):
        custom = []
    custom_files: list[Path] = []
    for item in custom:
        path = (project_root / str(item)).resolve()
        try:
            path.relative_to(project_root)
        except ValueError:
            logger.warning("忽略工程外的自定义 CSS: %s", path)
            continue
        if path.is_file() and path.suffix.lower() == ".css":
            custom_files.append(path)
            if path.name not in css_files:
                css_files.append(path.name)
        else:
            logger.warning("自定义 CSS 不存在或不是 .css 文件: %s", path)

    return UiPluginBundle(
        css_files=css_files, js_files=[], custom_css_files=custom_files
    )


def _merge_dtag_lists(
    from_source: list[str] | None,
    from_render: list[str] | None,
) -> list[str]:
    """合并源码抽取与渲染器得到的标签，保序去重。"""
    out: list[str] = []
    seen: set[str] = set()
    for t in (from_source or []) + (from_render or []):
        t = (t or "").strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _add_output_conflict_warnings(files, rendered: dict) -> None:
    """Warn when two source formats would overwrite the same HTML path."""
    groups: dict[str, list] = {}
    for fi in files:
        html_rel = page_rel_path(fi.rel_path).as_posix()
        groups.setdefault(html_rel, []).append(fi.rel_path)
    for html_rel, sources in groups.items():
        if len(sources) < 2:
            continue
        names = ", ".join(str(x) for x in sources)
        msg = i18n.t("build.warn.output_conflict", html_rel=html_rel, names=names)
        for source in sources:
            item = rendered.get(source)
            if item is not None:
                item.setdefault("warnings", []).append(msg)


# ---- 构建序号 -------------------------------------------------------------------
# 每次构建（整体/单文件更新/删除）分配一个单调递增的序号：产出页面的 Profile 里记下“我是第几次
# 构建的产物”，status.json 里记下“工程最近一次完成的构建是第几次”（随 SSE init 下发）。浏览器
# 拿两个号一比就知道页面是否可能过期（后台期间错过重建、reload 拿到旧副本），号相同就绝不再刷。
# 以前是拿页面产出时刻 built_at 和 status 的 last_build 比时间，而两者天然相差整个索引重建的耗时
# （大工程两秒以上），刚加载的页面每次都被当成旧的而连刷两遍。
_BUILD_SEQ_LOCK = threading.Lock()
_BUILD_CTX = threading.local()


def _page_build_seq() -> int:
    """当前线程正在进行的构建的序号；不在构建中（临时页渲染等）为 0。"""
    return int(getattr(_BUILD_CTX, "seq", 0) or 0)


def _next_build_seq(nm_dir: Path) -> int:
    """分配下一个构建序号：读 status.json 里的 build_seq 加一。多线程同时构建同一工程时
    也不会发出两个相同的号。"""
    with _BUILD_SEQ_LOCK:
        cur = 0
        status_file = nm_dir / "status.json"
        try:
            cur = int(json.loads(status_file.read_text(encoding="utf-8")).get("build_seq") or 0)
        except (OSError, ValueError, TypeError):
            cur = 0
        seq = cur + 1
        _BUILD_CTX.seq = seq
        return seq


def _stamps_build_seq(fn):
    """构建函数装饰器：进入时分配序号并放进线程局部，构建期间渲染的页面从那里取号写进
    Profile；退出（含异常）时清掉，免得同一线程后面的非构建渲染带上别人的号。"""
    @functools.wraps(fn)
    def wrapper(project_root, *args, **kwargs):
        nm_dir = Path(project_root).resolve() / ".NoteManager"
        _next_build_seq(nm_dir)
        try:
            return fn(project_root, *args, **kwargs)
        finally:
            _BUILD_CTX.seq = 0
    return wrapper


@_stamps_build_seq
def full_build(
    project_root: str | Path,
    *,
    progress: Callable[[str], None] | None = None,
    page_flavor: str = "project",
    project_name: str | None = None,
) -> Path:
    """Full build: scan, render all files, rebuild index.

    ``page_flavor``：页型，见 docs/page-profile.md。常规构建是 "project"；
    打包帮助页（help.py）用 "help" 烘焙只读 Profile。

    Returns the .NoteManager directory path.
    """
    def p(msg: str) -> None:
        if progress:
            progress(msg)

    project_root = Path(project_root).resolve()
    ui_plugin = _load_ui_plugin_bundle(project_root)
    files = scan_directory(project_root)
    n = len(files)
    p(i18n.t("build.progress.scanned", count=n))

    nm_dir = project_root / ".NoteManager"
    html_dir = nm_dir / "html"
    static_dir = html_dir / "_static"
    index_dir = html_dir / "_index"

    # Clean up old directories if they exist
    for old in (nm_dir / "index", nm_dir / "static"):
        if old.exists():
            import shutil
            shutil.rmtree(old, ignore_errors=True)

    for d in (html_dir, static_dir, index_dir):
        d.mkdir(parents=True, exist_ok=True)

    # First pass: render all files。逐文件隔离：一个文件读不出/渲染炸了不该拖垮整个目录的
    # 添加（Windows 上记事本存的 UTF-16 .md 曾经让 `nmr add` 整体失败）——出占位页 +
    # 诊断记录，构建继续，末尾汇总。
    rendered = {}
    failed: list[tuple[FileInfo, str]] = []
    for fi in files:
        try:
            rendered[fi.rel_path] = _render_file(fi)
        except SourceDecodeError as e:
            failed.append((fi, str(e)))
            rendered[fi.rel_path] = _failed_file_placeholder(fi, str(e))
        except Exception as e:  # noqa: BLE001 — 渲染器内部错误也只影响这一个文件
            logger.exception("渲染失败，已跳过: %s", fi.path)
            r_err = i18n.t("build.err.renderer", etype=type(e).__name__, err=e)
            failed.append((fi, r_err))
            rendered[fi.rel_path] = _failed_file_placeholder(fi, r_err)
    if n:
        p(i18n.t("build.progress.converted", count=n))
    for fi, err in failed:
        p(i18n.t("build.progress.skipped", path=fi.rel_path, err=err))
    _add_output_conflict_warnings(files, rendered)

    # Extract labels
    p(i18n.t("build.progress.refs"))
    ref_labels, ref_candidates = extract_labels(
        project_root, files, with_candidates=True
    )
    label_titles = extract_label_titles(project_root, files)
    grep_search = _make_grep_search(files, project_root)

    # Extract .. index:: directives from RST sources
    rst_index_dirs = extract_rst_index_directives(files)
    rst_title_index_roles = extract_rst_title_index_roles(files)

    # 文档标签：以源码抽取为准（含 Markdown #标签、reST :dtag:），并与渲染结果合并；
    # 避免仅依赖 render_md 返回值时，旧安装或未同步代码导致 rebuild 后 dtag 索引为空。
    dtags_extracted = extract_dtags_from_sources(files)
    ref_target_documents = [
        {
            "path": page_rel_path(fi.rel_path).as_posix(),
            "source_path": str(fi.rel_path),
            "body": rendered[fi.rel_path].get("body", ""),
        }
        for fi in files
    ]
    ref_targets = collect_ref_targets(
        ref_target_documents,
        rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles,
        dtags_per_doc=dtags_extracted,
    )

    # Second pass: resolve references and write HTML
    documents = []
    all_dtags: dict[str, list[str]] = {}
    last_report = 0
    step = max(1, n // 15) if n else 1
    for j, fi in enumerate(files):
        r = rendered[fi.rel_path]
        key = str(fi.rel_path)
        merged = _merge_dtag_lists(dtags_extracted.get(key), r.get("dtags"))
        if merged:
            all_dtags[key] = merged
        r_out = {**r, "dtags": merged}
        doc = _write_html(
            html_dir, fi, r_out, ref_labels, ui_plugin, ref_candidates,
            label_titles, ref_targets, page_flavor=page_flavor,
            grep_search=grep_search,
        )
        documents.append(doc)
        k = j + 1
        if n and (k == n or k <= 2 or k - last_report >= step):
            p(i18n.t("build.progress.html", done=k, total=n, path=fi.rel_path))
            last_report = k

    # Build dtag index (tag -> list of html paths)
    dtag_index = _build_dtag_index(all_dtags)

    # Build search index (includes labels and index directives)
    p(i18n.t("build.progress.search_index"))
    index_count = build_index(
        documents, index_dir, ref_labels, rst_index_dirs, all_dtags,
        rst_title_index_roles,
    )

    # Write ref_labels
    (index_dir / "ref_labels.json").write_text(
        json.dumps(ref_labels, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Write dtag index
    (index_dir / "dtag_index.json").write_text(
        json.dumps(dtag_index, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Build backlinks / related documents for the per-page panel.
    _build_relations_safe(html_dir, documents)
    _build_activity_safe(project_root, html_dir, documents)
    _build_assets_safe(project_root, html_dir, documents)

    # Copy static assets
    p(i18n.t("build.progress.static"))
    _copy_static_assets(static_dir)
    _copy_ui_plugin_assets(static_dir, ui_plugin)

    # Copy project assets (images, etc.) to html directory
    _copy_project_assets(project_root, html_dir)

    # Generate the project overview/topic map (best effort).
    overview_data = _build_overview_safe(project_root, html_dir, documents)

    # Generate landing page
    p(i18n.t("build.progress.landing"))
    # 主页“第一次来？”引导条只在该次整体重建后首次访问时显示：重建换一个 build_id
    try:
        (nm_dir / "build_id").write_text(str(int(time.time())), encoding="utf-8")
    except OSError:
        pass
    _generate_landing_page(
        html_dir, documents, ui_plugin, overview_data,
        page_flavor=page_flavor, project_name=project_name,
    )

    # Write status
    _write_status(
        nm_dir,
        len(files),
        len(ref_labels),
        index_count,
        _unique_dtag_count(all_dtags),
    )

    write_scan_manifest(nm_dir, build_manifest_payload(project_root, files))
    write_project_state(project_root, files)
    try:
        (nm_dir / "search_relations_stale").unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass

    return nm_dir


_GREP_LINK_MAX_HITS = 400
BUILD_STATE_NAME = "build_state.json"


def _make_grep_search(files, project_root):
    """给 resolve_references 用的 ``grep:<正则>`` 链接解析器：构建期在工程源码里
    逐行正则搜索（只看笔记源文件），返回 (hits, error)；hit 带 html 路径 + ``#L行``。
    这样链接在构建期就变成静态链接，导出后照样可用（docs/搜索策略说明.md）。"""
    import re as _re

    state = {"sources": None}

    def _load():
        # 惰性：没有 grep: 链接的工程一次都不读
        if state["sources"] is not None:
            return state["sources"]
        sources = []
        for f in files:
            if f.ext.lower() not in (".md", ".rst", ".txt"):
                continue
            try:
                text = read_source_text(project_root / f.rel_path)[0]
            except Exception:
                continue
            sources.append((page_rel_path(f.rel_path).as_posix(), str(f.rel_path), text))
        state["sources"] = sources
        return sources

    def search(pattern: str):
        try:
            rx = _re.compile(pattern)
        except _re.error as e:
            return [], str(e)
        hits = []
        sources = _load()
        for html_path, src_path, text in sources:
            for i, line in enumerate(text.split("\n"), 1):
                if f"grep:{pattern}" in line:
                    continue   # 链接自己那一行不算命中
                if rx.search(line):
                    name = Path(src_path).name
                    hits.append({
                        "path": f"{html_path}#L{i}",
                        "title": f"{name}:{i}",
                        "label": f"{Path(src_path).with_suffix('').name}:{i}  {line.strip()[:40]}",
                    })
                    if len(hits) >= _GREP_LINK_MAX_HITS:
                        return hits, None
        return hits, None

    return search


@_stamps_build_seq
def update_file(
    project_root: str | Path,
    file_path: str | Path,
    *,
    refresh_static_assets: bool = True,
    refresh_project_assets: bool = False,
) -> None:
    """Incrementally update a single file (thin wrapper around :func:`update_files`)."""
    update_files(
        project_root, [file_path],
        refresh_static_assets=refresh_static_assets,
        refresh_project_assets=refresh_project_assets,
    )


@dataclass
class _PageBuildContext:
    """页面阶段抽出来的工程事实，供同一线程紧接着重建全局产物时复用。"""

    project_root: Path
    html_dir: Path
    index_dir: Path
    nm_dir: Path
    files: list[FileInfo]
    ui_plugin: UiPluginBundle
    ref_labels: dict
    rst_index_dirs: dict
    rst_title_index_roles: dict
    dtags_per_doc: dict


def _update_pages(
    project_root: str | Path,
    file_paths: Sequence[str | Path],
    *,
    removed: Sequence[str | Path] = (),
    refresh_static_assets: bool = True,
    refresh_project_assets: bool = False,
    progress: Callable[[str], None] | None = None,
) -> tuple[dict, _PageBuildContext | None]:
    """增量更新页面，不重建全局产物。

    返回 ``(result, context)``：``context`` 非空表示页面已写盘、调用方随后应重建全局
    产物；为空表示没有笔记改动（或首次构建已由 ``full_build`` 完成），不需要再建。
    """
    project_root = Path(project_root).resolve()
    note_exts = (".rst", ".md", ".txt")
    if isinstance(file_paths, (str, Path)):
        file_paths = [file_paths]
    if isinstance(removed, (str, Path)):
        removed = [removed]

    # 非笔记文件（图片、附件…）不是这里的输入：直接返回，别去动页面和状态
    wanted: list[Path] = []
    for raw in file_paths:
        p = Path(raw)
        rel = p.resolve().relative_to(project_root) if p.is_absolute() else Path(p)
        if rel.suffix.lower() in note_exts:
            wanted.append(rel)
    wanted_removed: list[Path] = []
    for raw in removed:
        p = Path(raw)
        rel = p.resolve().relative_to(project_root) if p.is_absolute() else Path(p)
        if rel.suffix.lower() in note_exts:
            wanted_removed.append(rel)
    if not wanted and not wanted_removed:
        return {"rendered": 0, "removed": 0, "rerendered": 0, "skipped": i18n.t("build.skip.not_note")}, None

    ui_plugin = _load_ui_plugin_bundle(project_root)

    nm_dir = project_root / ".NoteManager"
    html_dir = nm_dir / "html"
    static_dir = html_dir / "_static"
    index_dir = html_dir / "_index"

    if not nm_dir.exists():
        # No build yet: nothing to reuse.
        full_build(project_root, progress=progress)
        return {"rendered": 0, "removed": 0, "rerendered": 0, "reason": "no previous build"}, None

    static_dir.mkdir(parents=True, exist_ok=True)
    if refresh_static_assets:
        _copy_static_assets(static_dir)
    _copy_ui_plugin_assets(static_dir, ui_plugin)
    if refresh_project_assets:
        _copy_project_assets(project_root, html_dir)

    files = scan_directory(project_root)
    by_rel = {f.rel_path: f for f in files}

    # Resolve the requested paths against the current scan (a file may have vanished).
    targets: list[FileInfo] = []
    removed_rels: list[Path] = []
    for rel in wanted:
        fi = by_rel.get(rel)
        if fi is not None:
            targets.append(fi)
        else:
            removed_rels.append(rel)
    for rel in wanted_removed:
        if rel not in removed_rels:
            removed_rels.append(rel)

    if not targets and not removed_rels:
        # 文件被 .nmrignore 排除、或写到了扫描范围外：没有页面要动，也不需要重建全局产物。
        return {"rendered": 0, "removed": 0, "rerendered": 0, "skipped": i18n.t("build.skip.out_of_scope")}, None

    rendered: dict[Path, dict] = {}
    for fi in targets:
        try:
            rendered[fi.rel_path] = _render_file(fi)
        except Exception as e:  # noqa: BLE001 — 外部编辑器存成了别的编码等：出占位页，不中断增量构建
            logger.exception("渲染失败，已跳过: %s", fi.path)
            rendered[fi.rel_path] = _failed_file_placeholder(
                fi, str(e) if isinstance(e, SourceDecodeError) else i18n.t("build.err.renderer", etype=type(e).__name__, err=e)
            )

    # Re-extract global source facts (labels, index directives, dtags).
    ref_labels, ref_candidates = extract_labels(project_root, files, with_candidates=True)
    label_titles = extract_label_titles(project_root, files)
    rst_index_dirs = extract_rst_index_directives(files)
    rst_title_index_roles = extract_rst_title_index_roles(files)
    dtags_per_doc = extract_dtags_from_sources(files)

    for fi in targets:
        merged = _merge_dtag_lists(dtags_per_doc.get(str(fi.rel_path)), rendered[fi.rel_path].get("dtags"))
        rendered[fi.rel_path] = {**rendered[fi.rel_path], "dtags": merged}

    old_ref_targets = _collect_ref_targets_from_search_index(index_dir)
    if old_ref_targets is None:
        old_ref_targets = _collect_ref_targets_from_html(
            html_dir, files, rst_index_dirs=None, rst_title_index_roles=None, dtags_per_doc=None,
        )

    ref_target_documents = []
    for f in files:
        target_path = html_dir / page_rel_path(f.rel_path)
        if f.rel_path in rendered:
            body = rendered[f.rel_path].get("body", "")
        elif target_path.exists():
            try:
                body = target_path.read_text(encoding="utf-8")
            except OSError:
                body = ""
        else:
            body = ""
        ref_target_documents.append({
            "path": page_rel_path(f.rel_path).as_posix(),
            "source_path": str(f.rel_path),
            "body": body,
        })
    ref_targets = collect_ref_targets(
        ref_target_documents,
        rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles,
        dtags_per_doc=dtags_per_doc,
    )

    grep_search = _make_grep_search(files, project_root)
    for fi in targets:
        _write_html(
            html_dir, fi, rendered[fi.rel_path], ref_labels, ui_plugin, ref_candidates,
            label_titles, ref_targets, grep_search=grep_search,
        )
        logger.info("已更新: %s", fi.rel_path)

    removed_count = 0
    for rel in removed_rels:
        removed_count += _delete_page(html_dir, rel)

    # Pages with :ref: keep stale static links unless re-rendered against the new target map.
    rerendered = 0
    if _ref_targets_changed(old_ref_targets, ref_targets):
        for f in files:
            if f.rel_path in rendered or not _source_has_ref(f):
                continue
            r = _render_file(f)
            r_out = {**r}
            r_out["dtags"] = _merge_dtag_lists(dtags_per_doc.get(str(f.rel_path)), r.get("dtags"))
            _write_html(
                html_dir, f, r_out, ref_labels, ui_plugin, ref_candidates,
                label_titles, ref_targets, grep_search=grep_search,
            )
            rerendered += 1

    result = {"rendered": len(targets), "removed": removed_count, "rerendered": rerendered}
    return result, _PageBuildContext(
        project_root=project_root,
        html_dir=html_dir,
        index_dir=index_dir,
        nm_dir=nm_dir,
        files=files,
        ui_plugin=ui_plugin,
        ref_labels=ref_labels,
        rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles,
        dtags_per_doc=dtags_per_doc,
    )


@_stamps_build_seq
def update_files(
    project_root: str | Path,
    file_paths: Sequence[str | Path],
    *,
    removed: Sequence[str | Path] = (),
    refresh_static_assets: bool = True,
    refresh_project_assets: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """Incrementally update a batch of files (changed/new + removed) and refresh global artifacts.

    This is the incremental counterpart of :func:`full_build`: it re-renders only the files
    given in ``file_paths``, deletes the pages of ``removed``, re-renders pages whose free-ref
    targets changed, and then rebuilds the global artifacts (search index, dtag index,
    relations, activity, assets, overview, landing page, status, manifest) from the pages
    already on disk.  Used by the watcher and the tiered rebuild (see docs/重新构建分级.md);
    编辑器保存走 :func:`update_pages` + 后台 ``rebuild_globals_only``，不阻塞保存响应。

    Returns a summary dict: ``{"rendered": n, "removed": n, "rerendered": n}``.
    """
    result, context = _update_pages(
        project_root, file_paths,
        removed=removed,
        refresh_static_assets=refresh_static_assets,
        refresh_project_assets=refresh_project_assets,
        progress=progress,
    )
    if context is not None:
        _rebuild_globals(
            context.project_root, context.html_dir, context.index_dir, context.nm_dir,
            context.files, context.ui_plugin,
            ref_labels=context.ref_labels, rst_index_dirs=context.rst_index_dirs,
            rst_title_index_roles=context.rst_title_index_roles,
            dtags_per_doc=context.dtags_per_doc, progress=progress,
        )
    return result


@_stamps_build_seq
def update_pages(
    project_root: str | Path,
    file_paths: Sequence[str | Path],
    *,
    removed: Sequence[str | Path] = (),
    refresh_static_assets: bool = True,
    refresh_project_assets: bool = False,
    progress: Callable[[str], None] | None = None,
) -> dict:
    """只更新页面（含交叉引用重渲染），把全局产物留给调用方稍后重建。

    编辑器保存走这条路：页面写好后立即让浏览器回到渲染视图，索引/关系/概览等
    ``rebuild_globals_only`` 在后台补。返回的 dict 带 ``globals_pending``：True 表示页面
    已更新、还需要重建全局产物；False 表示没有笔记改动或首次构建已经完整建过。
    """
    result, context = _update_pages(
        project_root, file_paths,
        removed=removed,
        refresh_static_assets=refresh_static_assets,
        refresh_project_assets=refresh_project_assets,
        progress=progress,
    )
    result = dict(result)
    result["globals_pending"] = context is not None
    return result


@_stamps_build_seq
def rebuild_globals_only(
    project_root: str | Path,
    *,
    progress: Callable[[str], None] | None = None,
    refresh_static_assets: bool = True,
    refresh_project_assets: bool = True,
    write_search_relations: bool = True,
) -> None:
    """只重建全局产物：页面一个都不动（索引、dtag、关系、活动、资源、概览、首页、状态）。

    用在“文件集合没变、但影响全局的东西变了”的场合——最典型的是 `.nmrignore` 只改了和笔记
    无关的部分（图片目录之类）：页面不需要重写，可 `assets.json`、概览、首页里的数字都得跟着变。
    重建档（rebuild.tiered_build）在“忽略规则变过、没有笔记增删改”时走这里。
    """
    root = Path(project_root).resolve()
    nm_dir = root / ".NoteManager"
    html_dir = nm_dir / "html"
    index_dir = html_dir / "_index"
    ui_plugin = _load_ui_plugin_bundle(root)
    static_dir = html_dir / "_static"
    static_dir.mkdir(parents=True, exist_ok=True)
    if refresh_static_assets:
        _copy_static_assets(static_dir)
    _copy_ui_plugin_assets(static_dir, ui_plugin)
    if refresh_project_assets:
        _copy_project_assets(root, html_dir)

    files = scan_directory(root)
    ref_labels, _ref_candidates = extract_labels(root, files, with_candidates=True)
    rst_index_dirs = extract_rst_index_directives(files)
    rst_title_index_roles = extract_rst_title_index_roles(files)
    dtags_per_doc = extract_dtags_from_sources(files)
    _rebuild_globals(
        root, html_dir, index_dir, nm_dir, files, ui_plugin,
        ref_labels=ref_labels, rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles, dtags_per_doc=dtags_per_doc,
        progress=progress, write_search_relations=write_search_relations,
    )


def _current_index_entry_count(project_root: Path, nm_dir: Path) -> int:
    """Keep status.json's index_count meaningful when the live path skips JSON bake."""
    try:
        from notemanager.index_db import open_index

        index = open_index(project_root)
        try:
            row = index.conn.execute("SELECT COUNT(*) FROM search_entries").fetchone()
            return int(row[0]) if row else 0
        finally:
            index.close()
    except Exception:
        try:
            data = json.loads((nm_dir / "status.json").read_text(encoding="utf-8"))
            return int(data.get("index_count") or 0)
        except (OSError, ValueError, json.JSONDecodeError):
            return 0


def _delete_page(html_dir: Path, rel: Path) -> int:
    """删除一篇笔记的产物（页面、诊断记录）；返回删掉的页面数。"""
    html_rel = page_rel_path(rel)
    html_file = html_dir / html_rel
    n = 0
    try:
        if html_file.exists():
            html_file.unlink()
            n = 1
    except OSError:
        logger.warning("删除页面失败: %s", html_file)
    diag_file = html_dir / "_diag" / rel.with_suffix(".txt")
    try:
        if diag_file.exists():
            diag_file.unlink()
    except OSError:
        pass
    logger.info("已删除: %s", html_rel)
    return n


def _rebuild_globals(
    project_root: Path,
    html_dir: Path,
    index_dir: Path,
    nm_dir: Path,
    files,
    ui_plugin,
    *,
    ref_labels,
    rst_index_dirs,
    rst_title_index_roles,
    dtags_per_doc,
    progress: Callable[[str], None] | None = None,
    write_search_relations: bool = True,
) -> None:
    """Rebuild the project-wide artifacts from the pages already on disk.

    ``write_search_relations=False`` keeps live saves from rewriting the 23MB
    search index / 5MB relations JSON on every edit; online pages query SQLite,
    while full rebuilds and exports still bake the static fallback.
    """
    def p(msg: str) -> None:
        if progress:
            progress(msg)

    documents = []
    pending_root_index = []
    for f in files:
        html_rel = page_rel_path(f.rel_path)
        html_path = html_dir / html_rel
        if not html_path.exists():
            continue
        # 根 index.html 同时是“笔记页”和“主页 landing page”。全局刷新时磁盘上的
        # index.html 已经是 landing page，不能再拿它当入口正文，否则 overview 会把
        # landing 又嵌回 landing，越刷越空。这里从源文件重新渲染入口页。
        if html_rel == Path("index.html"):
            rendered = _render_file(f)
            doc = {
                "title": str(rendered.get("title") or f.rel_path.stem),
                "path": str(html_rel),
                "source_path": str(f.rel_path),
                "body": str(rendered.get("body") or ""),
            }
            documents.append(doc)
            pending_root_index.append(doc)
            continue
        try:
            body = html_path.read_text(encoding="utf-8")
        except OSError:
            continue
        documents.append({
            "title": _document_list_title(f, body),
            "path": str(html_rel),
            "source_path": str(f.rel_path),
            "body": body,
        })

    if pending_root_index:
        label_titles = extract_label_titles(project_root, files)
        ref_targets = collect_ref_targets(
            documents,
            rst_index_dirs=rst_index_dirs,
            rst_title_index_roles=rst_title_index_roles,
            dtags_per_doc=dtags_per_doc,
        )
        for doc in pending_root_index:
            doc["body"] = resolve_references(
                doc["body"], "index.html", ref_labels, None, label_titles,
                ref_targets, True,
            )

    index_dir.mkdir(parents=True, exist_ok=True)
    if write_search_relations:
        p(i18n.t("build.progress.rebuild_search"))
        index_count = build_index(
            documents, index_dir, ref_labels, rst_index_dirs, dtags_per_doc,
            rst_title_index_roles,
        )
    else:
        index_count = _current_index_entry_count(project_root, nm_dir)
    (index_dir / "ref_labels.json").write_text(
        json.dumps(ref_labels, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    dtag_index = _build_dtag_index(dtags_per_doc)
    (index_dir / "dtag_index.json").write_text(
        json.dumps(dtag_index, ensure_ascii=False, indent=2), encoding="utf-8",
    )

    if write_search_relations:
        _build_relations_safe(html_dir, documents)
        try:
            (nm_dir / "search_relations_stale").unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass
    else:
        # Live saves only update SQLite; the static fallback is refreshed by
        # `nmr rebuild` / export.  Leave a marker so tiered_build won't report
        # UPTODATE while the fallback JSON is stale.
        try:
            nm_dir.mkdir(parents=True, exist_ok=True)
            (nm_dir / "search_relations_stale").write_text("1", encoding="utf-8")
        except OSError:
            pass
    _build_activity_safe(project_root, html_dir, documents)
    _build_assets_safe(project_root, html_dir, documents)

    p(i18n.t("build.progress.update_landing"))
    overview_data = _build_overview_safe(project_root, html_dir, documents)
    _generate_landing_page(html_dir, documents, ui_plugin, overview_data)
    _write_status(
        nm_dir, len(files), len(ref_labels), index_count, _unique_dtag_count(dtags_per_doc),
    )
    # 这里只重写了全局产物，页面/静态资源并没有按当前代码全部重建：沿用上次整工程
    # 构建记下的运行时指纹，别让“资源变了要整工程重建”的信号被这次刷新抹掉。
    previous = read_project_state(project_root) or {}
    write_project_state(
        project_root, files,
        runtime_fp=str(previous.get("runtime_fingerprint") or ""),
    )


@_stamps_build_seq
def remove_file(project_root: str | Path, file_path: str | Path) -> None:
    """Handle file deletion: remove the page and rebuild index/global artifacts."""
    project_root = Path(project_root).resolve()
    file_path = Path(file_path).resolve()

    rel_path = file_path.relative_to(project_root)
    nm_dir = project_root / ".NoteManager"
    html_dir = nm_dir / "html"
    index_dir = html_dir / "_index"

    _delete_page(html_dir, rel_path)

    ui_plugin = _load_ui_plugin_bundle(project_root)
    files = scan_directory(project_root)
    ref_labels, _ref_candidates = extract_labels(project_root, files, with_candidates=True)
    rst_index_dirs = extract_rst_index_directives(files)
    rst_title_index_roles = extract_rst_title_index_roles(files)
    dtags_per_doc = extract_dtags_from_sources(files)
    _rebuild_globals(
        project_root, html_dir, index_dir, nm_dir, files, ui_plugin,
        ref_labels=ref_labels, rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles, dtags_per_doc=dtags_per_doc,
    )
    logger.info("已删除: %s", rel_path)


def _failed_file_placeholder(fi: FileInfo, error: str) -> dict:
    """读不出/渲染失败的文件的占位结果：页面说明原因，诊断记一条 error（列表里能看到、
    `nmr diag` 也能列出），源码视图给空内容——不影响其他文件与索引。"""
    rel = str(fi.rel_path).replace(os.sep, "/")
    diag = ReviewSet(source_rel=rel)
    diag.add("error", error, line=1)
    esc = error.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    body = ('<div class="nm-warning"><p><strong data-i18n="renderer.failed_file.title">这个文件没能渲染，已跳过。</strong></p>'
            f'<p>{esc}</p>'
            '<p data-i18n="renderer.failed_file.hint">其他文件不受影响。切到“源文件”页签可以直接看和改源码：保存会以 UTF-8 写回，'
            '保存后自动重建本页。</p></div>')
    # 源码照给（解码失败的字节按替换字符显示）：渲染失败不等于不让看、不让改——用户在
    # 源码页签里改好保存，页面就重建了。读都读不到（IO 错误）才给空。
    try:
        source = fi.path.read_bytes().decode("utf-8", errors="replace")
    except OSError:
        source = ""
    return {"body": body, "toc": "", "warnings": [], "dtags": [], "title": fi.path.stem,
            "source": source, "review": diag}


def _render_file(fi: FileInfo, *, with_review: bool = True) -> dict:
    """Render a single file to HTML body.

    ``with_review`` 时创建 ``ReviewSet``（源码评审记录，见 docs/source-review.md）
    沿管线传递；导出等不需要评注的调用可关闭。
    """
    content, enc_warning = read_source_text(fi.path)
    # quickfix 文件（docs/quickfix-diagnostics.md 2.2）：内容全是 quickfix 行的 .txt。
    # 它仍然是一个普通的 .txt 笔记——照常渲染成正文页（能读、能复制、能编辑），只是额外
    # 产出索引并让页面自动进入 quickfix 列表模式。以前会整个接管渲染（正文只剩一行提示），
    # 用户看来就是“我的 txt 被当成另一种东西了”。
    is_quickfix = fi.ext == ".txt" and looks_like_quickfix_list(content)
    qf_rel = str(fi.rel_path).replace(os.sep, "/") if is_quickfix else ""
    if is_quickfix and enc_warning:
        enc_warning = None   # 这类文件不产生构建期评审记录，编码警告没地方放；内容按原文显示
    diag = ReviewSet(source_rel=str(fi.rel_path).replace(os.sep, "/")) if with_review else None
    if is_quickfix:
        diag = None   # 清单不产生构建期评审记录：它的“诊断”就是 quickfix 列表本身
    if enc_warning:
        (diag or ReviewSet()).add("warn", enc_warning, line=1)
    if fi.ext == ".rst":
        result = render_rst(content, str(fi.rel_path), diag, note_path=fi.path)
    elif fi.ext == ".txt":
        result = render_txt(content, str(fi.rel_path), None if is_quickfix else diag)
        if is_quickfix:
            n_records = len(parse_quickfix(content))
            esc_rel = qf_rel.replace("&", "&amp;").replace('"', "&quot;")
            qf_params = html_escape(json.dumps({"n": n_records}, ensure_ascii=False), quote=True)
            result["body"] = (
                f'<p class="nm-quickfix-note"><span data-i18n="renderer.quickfix.banner_text" data-i18n-params="{qf_params}">这是一份 quickfix 清单（{n_records} 条记录）。</span>'
                f'<button type="button" class="nm-diag-split-btn" data-nm-qf-open="{esc_rel}" '
                f'data-i18n="renderer.quickfix.banner_btn" data-i18n-title="renderer.quickfix.banner_btn_title" '
                f'title="进入 quickfix 模式：列表逐条定位到源码，改完一条自动标记已处理（放弃可回到普通笔记）">'
                f'作为 quickfix 清单处理</button>'
                f'<span class="nm-quickfix-hint" data-i18n="renderer.quickfix.banner_hint">下面是原文</span></p>' + result["body"])
            result["quickfix_file"] = qf_rel
    else:
        result = render_md(content, str(fi.rel_path), diag)
    result["title"] = _resolve_page_title(content, fi, result.get("body", ""))
    result["source"] = content
    result["review"] = diag
    return result


_DRAWIO_IMG_RE = re.compile(r"<img\b[^>]*?\bsrc=\"([^\"]+\.drawio)\"[^>]*>", re.IGNORECASE)


def _convert_drawio_images(body: str, source: str) -> str:
    """``.drawio`` 不生成 <img>（浏览器显示不了），而是占位容器，页面加载后由 nm-drawio.js
    用 draw.io 的只读渲染器（GraphViewer）直接画 XML——与 mermaid 同一思路，不导出、不依赖
    外部程序。``.drawio.svg`` / ``.drawio.png` 自带图，仍走 <img>。带源码行号便于错误回灌。"""
    src_lines = source.split("\n")

    def line_of(src: str) -> int:
        name = src.split("/")[-1]
        for i, ln in enumerate(src_lines, 1):
            if name and name in ln:
                return i
        return 0

    def repl(m: re.Match) -> str:
        src = m.group(1)
        alt = re.search(r'\balt="([^"]*)"', m.group(0))
        title = re.search(r'\btitle="([^"]*)"', m.group(0))
        attrs = ' data-nm-src="' + src + '"'
        style = []
        w = re.search(r'\bwidth="(?:width=)?(\d+)(?:px)?"', m.group(0))
        h = re.search(r'\bheight="(\d+)(?:px)?"', m.group(0))
        st = re.search(r'\bstyle="([^"]*)"', m.group(0))
        if w:
            style.append("width:" + w.group(1) + "px")
        if h:
            style.append("height:" + h.group(1) + "px")
        if st:
            style.append(st.group(1))
        if style:
            attrs += ' style="' + ";".join(style) + '"'
        if alt and alt.group(1):
            attrs += ' data-nm-alt="' + alt.group(1) + '"'
        if title and title.group(1):
            attrs += ' title="' + title.group(1) + '"'
        ln = line_of(src)
        if ln:
            attrs += " data-nm-line=%d" % ln
        src_params = html_escape(json.dumps({"src": src}, ensure_ascii=False), quote=True)
        return '<div class="nm-drawio"' + attrs + '><div class="nm-drawio-placeholder" data-i18n="renderer.drawio.placeholder" data-i18n-params="' + src_params + '">drawio 图：' + src + "</div></div>"

    body = _DRAWIO_IMG_RE.sub(repl, body)
    # 图片独占一段时 <p><div>…</div></p> 不合法，去掉外层段落
    return re.sub(r"<p>(<div class=\"nm-drawio\"[\s\S]*?</div></div>)</p>", r"\1", body)


_IS_WINDOWS = os.name == "nt"
_REPLACE_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8, 1.0)


def _read_umask() -> int:
    try:
        mask = os.umask(0)
        os.umask(mask)
        return mask
    except OSError:
        return 0o022


# 新建的生成文件在 POSIX 上应与普通 open()/write_text() 一样遵守 umask。
# mkstemp() 固定创建 0600，替换到目标后会让浏览器页面、静态资源和图片变成
# 只有属主可读；替换前按目标/源文件权限恢复。
_DEFAULT_OUTPUT_MODE = 0o666 & ~_read_umask()


def _set_atomic_mode(tmp_path: Path, reference: Path) -> None:
    """Give an atomic-write temp file the target/source file mode.

    If the reference does not exist yet (first build), use the process default
    mode that a normal new file would have received.
    """
    try:
        mode = reference.stat().st_mode & 0o7777
    except OSError:
        mode = _DEFAULT_OUTPUT_MODE
    try:
        os.chmod(tmp_path, mode)
    except OSError:
        pass


def _replace_html(tmp_path: Path, html_path: Path, full_html: str) -> None:
    """把刚写好的临时页替换到目标位置。

    只有 Windows 需要特殊处理：目标文件被别的进程短暂打开（浏览器取页、杀毒/索引
    扫描、资源管理器预览）时 ``os.replace`` 会抛 ``PermissionError``（WinError 5），
    原来这会直接中断整个重建。先短暂重试；如果对方是“允许写、不允许删”的读者
    （本机 Web 服务发页时就是这样），原子替换始终会失败，就退回原地重写这一页——
    宁可这一页不是原子的，也别让整工程重建白做。仍写不进（只读、被独占写）再给出
    可读的提示。

    其他平台的文件替换本来就是原子的、不存在“被打开就删不掉”，所以只做一次
    ``os.replace``，不重试也不原地回退。
    """
    if not _IS_WINDOWS:
        os.replace(tmp_path, html_path)
        return
    for delay in _REPLACE_RETRY_DELAYS:
        try:
            os.replace(tmp_path, html_path)
            return
        except PermissionError:
            time.sleep(delay)
    try:
        os.replace(tmp_path, html_path)
        return
    except PermissionError as exc:
        try:
            with open(html_path, "w", encoding="utf-8") as f:
                f.write(full_html)
        except OSError:
            raise PermissionError(
                i18n.t("build.err.write_locked", path=html_path)
            ) from exc


def _write_html(html_dir, fi, rendered, ref_labels, ui_plugin: UiPluginBundle,
                ref_candidates=None, label_titles=None, ref_targets=None,
                keyword_fallback=True, page_flavor="project", grep_search=None,
                *, build_seq: int | None = None):
    """Resolve references and write a single HTML file.

    ``page_flavor``：页型（见 docs/page-profile.md）。构建器产出的页面
    全部是工程页；临时页/帮助页由 daemon 与 help 模块直接调 wrap_html。
    """
    html_rel = page_rel_path(fi.rel_path)
    html_path = html_dir / html_rel
    html_path.parent.mkdir(parents=True, exist_ok=True)

    diag = rendered.get("review")
    body = resolve_references(
        rendered["body"], html_rel.as_posix(), ref_labels, ref_candidates,
        label_titles, ref_targets, keyword_fallback, diag,
        grep_search=grep_search,
    )
    body = _convert_drawio_images(body, rendered.get("source", ""))
    review_lines: list[str] = []
    if diag is not None:
        # 引用记录按出现顺序与源码扫描位置配对，得到行号（见 source-review.md 2.2）
        pair_ref_lines(diag, rendered.get("source", ""), fi.ext)
        counts = diag.counts()
        diag.meta["summary"] = {k: v for k, v in counts.items() if v}
        review_lines = [r.to_quickfix() for r in diag.records]
        try:
            diag_dir = html_dir / "_diag"
            diag_dir.mkdir(parents=True, exist_ok=True)
            (diag_dir / fi.rel_path.with_suffix(".txt")).parent.mkdir(parents=True, exist_ok=True)
            (diag_dir / fi.rel_path.with_suffix(".txt")).write_text(
                "\n".join(review_lines) + ("\n" if review_lines else ""), encoding="utf-8")
        except OSError:
            pass
    quickfix_file = rendered.get("quickfix_file")
    if quickfix_file:
        # quickfix 文件的索引：记录全文，目标解析在页面加载时由 daemon 做（它知道全部工程）
        try:
            qf_dir = html_dir / "_index" / "quickfix"
            (qf_dir / fi.rel_path.parent).mkdir(parents=True, exist_ok=True)
            idx_path = qf_dir / fi.rel_path.with_suffix(".json")
            idx_path.parent.mkdir(parents=True, exist_ok=True)
            idx_path.write_text(json.dumps(quickfix_index(parse_quickfix(rendered.get("source", ""))),
                                           ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    full_html = wrap_html(
        body,
        rendered["title"],
        html_rel.as_posix(),
        build_seq=build_seq if build_seq is not None else _page_build_seq(),
        toc=rendered.get("toc", ""),
        source=rendered.get("source", ""),
        warnings=rendered.get("warnings", []),
        review_lines=review_lines,
        review_meta=(diag.meta if diag is not None else None),
        quickfix_file=quickfix_file,
        source_path=str(fi.rel_path),
        source_abs_path=str(fi.path),
        dtags=rendered.get("dtags", []),
        page_flavor=page_flavor,
        heading_lines=rendered.get("heading_lines"),
        extra_css_files=ui_plugin.css_files,
        extra_js_files=ui_plugin.js_files,
        project_id=_project_id(html_dir.parent.parent),
        project_name=Path(html_dir.parent.parent).name,
    )
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{html_path.name}.", suffix=".tmp", dir=str(html_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(full_html)
        _set_atomic_mode(tmp_path, html_path)
        _replace_html(tmp_path, html_path, full_html)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass

    return {
        "title": rendered["title"],
        "path": html_rel.as_posix(),
        "source_path": str(fi.rel_path),
        "body": body,
    }


def file_info_for(project_root: str | Path, rel_path: str | Path) -> FileInfo:
    """Build a FileInfo for one note without scanning the project."""
    root = Path(project_root).resolve()
    path = (root / Path(rel_path)).resolve()
    rel = path.relative_to(root)
    if path.suffix.lower() not in (".md", ".rst", ".txt"):
        raise ValueError(i18n.t("build.err.not_note", rel=rel))
    st = path.stat()
    return FileInfo(
        path=path,
        rel_path=rel,
        ext=path.suffix.lower(),
        mtime=st.st_mtime,
        size=st.st_size,
    )


def render_source(project_root: str | Path, rel_path: str | Path) -> tuple[FileInfo, dict]:
    """Render one note source to the same dict used by the full build."""
    fi = file_info_for(project_root, rel_path)
    return fi, _render_file(fi)


def render_pages(
    project_root: str | Path,
    rel_paths: Sequence[str | Path],
    *,
    ref_targets: dict,
    ref_labels: dict,
    ref_candidates: dict | None,
    label_titles: dict | None,
    ui_plugin: UiPluginBundle,
    grep_search=None,
    build_seq: int | None = None,
    rendered_by_path: dict | None = None,
) -> list[Path]:
    """Resolve references and atomically write the given pages.

    The save path uses this with a database-derived target map and only the
    current note plus the pages that actually reference changed targets.
    """
    root = Path(project_root).resolve()
    html_dir = root / ".NoteManager" / "html"
    cached = rendered_by_path or {}
    written: list[Path] = []
    for raw in rel_paths:
        rel = Path(raw)
        fi = file_info_for(root, rel)
        key = rel.as_posix()
        rendered = cached.get(key) or cached.get(rel) or _render_file(fi)
        _write_html(
            html_dir, fi, rendered, ref_labels, ui_plugin,
            ref_candidates=ref_candidates, label_titles=label_titles,
            ref_targets=ref_targets, grep_search=grep_search, build_seq=build_seq,
        )
        written.append(fi.rel_path)
    return written


def _build_dtag_index(all_dtags: dict) -> dict:
    """Build a mapping of tag -> list of HTML paths."""
    index = {}
    for rel_path, tags in all_dtags.items():
        html_path = page_rel_path(rel_path).as_posix()
        for tag in tags:
            index.setdefault(tag, []).append(html_path)
    return index


def _collect_ref_targets_from_search_index(index_dir: Path):
    """Read the previous search index as the old free-ref target map."""
    index_path = index_dir / "search_index.json"
    if not index_path.exists():
        return None
    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    targets = {
        kind: {} for kind in ("chapter", "index", "dtag", "fname")
    }
    for doc in data.get("documents", []):
        kind = str(doc.get("type") or "")
        if kind not in targets:
            continue
        title = str(doc.get("title") or "").strip()
        path = str(doc.get("path") or "").replace("\\", "/").strip()
        key = " ".join(title.split()).casefold()
        if not key or not path:
            continue
        bucket = targets[kind].setdefault(key, [])
        item = {"title": title, "path": path}
        if not any(entry["path"] == path for entry in bucket):
            bucket.append(item)
    return targets


def _collect_ref_targets_from_html(
    html_dir: Path,
    files,
    *,
    rst_index_dirs=None,
    rst_title_index_roles=None,
    dtags_per_doc=None,
):
    """Collect free-ref targets from already-written pages (incremental update)."""
    documents = []
    for fi in files:
        html_path = html_dir / page_rel_path(fi.rel_path)
        if not html_path.exists():
            continue
        try:
            body = html_path.read_text(encoding="utf-8")
        except OSError:
            continue
        documents.append({
            "path": page_rel_path(fi.rel_path).as_posix(),
            "source_path": str(fi.rel_path),
            "body": body,
        })
    return collect_ref_targets(
        documents,
        rst_index_dirs=rst_index_dirs,
        rst_title_index_roles=rst_title_index_roles,
        dtags_per_doc=dtags_per_doc,
    )


def _ref_targets_changed(old, new) -> bool:
    """Return True when a free-ref target was added, removed or changed."""
    kinds = set(old.keys()) | set(new.keys())
    for kind in kinds:
        old_bucket = old.get(kind, {}) if isinstance(old, dict) else {}
        new_bucket = new.get(kind, {}) if isinstance(new, dict) else {}
        if set(old_bucket.keys()) != set(new_bucket.keys()):
            return True
        for key in old_bucket.keys() & new_bucket.keys():
            old_values = sorted(
                (item.get("title", ""), str(item.get("path", "")).replace("\\", "/"))
                for item in old_bucket[key]
            )
            new_values = sorted(
                (item.get("title", ""), str(item.get("path", "")).replace("\\", "/"))
                for item in new_bucket[key]
            )
            if old_values != new_values:
                return True
    return False


def _source_has_ref(fi) -> bool:
    try:
        return ":ref:`" in read_source_text(fi.path)[0]
    except (OSError, SourceDecodeError):
        return False


def _rst_line_is_adornment(line: str) -> str | None:
    """若整行由同一非标点以外的重复符号组成（docutils 节装饰线），返回该符号。"""
    s = line.strip()
    if len(s) < 2:
        return None
    c = s[0]
    if c.isalnum():
        return None
    if all(ch == c for ch in s):
        return c
    return None


def _rst_collect_headings(lines: list[str]) -> list[tuple[str, str, int]]:
    """收集 RST 过渡标题：(标题文本, 装饰字符, 标题行行号)。含上划线+下划线形式。"""
    import re
    headings: list[tuple[str, str, int]] = []
    n = len(lines)
    i = 0
    while i < n:
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith(".."):
            i += 1
            continue
        # Skip RST field lists like ":Authors: Name" but keep role-markup
        # titles like ":index:`bash` 技巧" (no whitespace after second colon).
        if stripped.startswith(":") and re.match(r"^:[A-Za-z][\w-]*:\s+", stripped):
            i += 1
            continue

        adorn_top = _rst_line_is_adornment(lines[i])
        if adorn_top is not None and i + 2 < n:
            mid = lines[i + 1].strip()
            bot = _rst_line_is_adornment(lines[i + 2])
            if (
                mid
                and not mid.startswith("..")
                and _rst_line_is_adornment(lines[i + 1]) is None
                and bot == adorn_top
            ):
                headings.append((mid, adorn_top, i + 1))
                i += 3
                continue

        if _rst_line_is_adornment(lines[i]) is not None:
            i += 1
            continue

        if i + 1 < n:
            adorn_next = _rst_line_is_adornment(lines[i + 1])
            if adorn_next is not None:
                headings.append((stripped, adorn_next, i))
                i += 2
                continue

        i += 1

    return headings


def _rst_pick_document_title(
    headings: list[tuple[str, str, int]], stem: str = ""
) -> str | None:
    """在收集到的节标题中选「文档标题」。

    以前的规则偏好 ``=`` 装饰，但你的笔记里顶层标题可能用 ``*`` 等其它装饰符，
    且标题行可能以 ``:index:`` 开头。

    这里改为：按装饰符的首次出现顺序推断层级，取“最顶层”（装饰符层级最小）的标题。
    同时对 ``:index:`...` `` 等内容做清洗后再返回。
    """
    if not headings:
        return None

    # Determine adornment rank by first appearance in the source.
    ordered = sorted(headings, key=lambda h: h[2])
    distinct: list[str] = []
    seen: set[str] = set()
    for _text, ch, _ln in ordered:
        if ch and ch not in seen:
            distinct.append(ch)
            seen.add(ch)

    rank = {ch: i for i, ch in enumerate(distinct)}  # smaller => higher level
    min_rank = min(rank.get(ch, 10**9) for _text, ch, _ln in ordered)
    picked = min(
        (h for h in ordered if rank.get(h[1], 10**9) == min_rank),
        key=lambda h: h[2],
    )

    cleaned = _rst_clean_title_text(picked[0])
    stem_key = (stem or "").strip().lower()
    if stem_key and cleaned.lower().startswith(stem_key):
        return stem
    return cleaned or picked[0]


def _md_strip_yaml_frontmatter(content: str) -> str:
    """去掉开头的 YAML frontmatter（``---`` … ``---``），避免其中的 ``#``/``---`` 干扰标题解析。"""
    lines = content.split("\n")
    if not lines or lines[0].strip() != "---":
        return content
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return "\n".join(lines[i + 1 :])
    return content


def _md_pick_document_title(headings: list[tuple[int, int, str]]) -> str | None:
    """取「文档级」标题：全篇最低大纲级别中、最先出现的那一个（故 ``##`` 在前的先导小节
    不会压过后面出现的 ``#`` 一级标题）。
    """
    if not headings:
        return None
    min_lv = min(h[0] for h in headings)
    for level, _ln, text in headings:
        if level == min_lv:
            return text
    return None


def _extract_title(content, ext, stem: str = ""):
    """从源码提取用于侧栏/索引的文档标题（非任意首段正文）。

    ``stem``：源文件名不含扩展名；仅 RST 用于与节名对齐（见 `_rst_pick_document_title`）。
    """
    if ext == ".rst":
        lines = content.split("\n")
        picked = _rst_pick_document_title(_rst_collect_headings(lines), stem)
        return picked if picked else "Untitled"
    if ext == ".md":
        raw = _md_strip_yaml_frontmatter(content)
        lines = raw.split("\n")
        heads = _md_collect_headings(lines)
        picked = _md_pick_document_title(heads)
        return picked if picked else "Untitled"
    return "Untitled"


def _read_source_title_prefix(path: Path, ext: str, max_chars: int = 16000) -> str:
    """Read only the beginning of a source file for title extraction (cheap)."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")[:max_chars]
    except OSError:
        return ""
    t = _extract_title(raw, ext, stem=path.stem)
    return "" if t == "Untitled" else t


def _html_pick_document_heading(body: str) -> str | None:
    """在 HTML 正文中按 DOM 顺序取「最低层级」的标题（先 h1 再 h2），避免先出现 ``<h2>`` 时误取二级节名。"""
    import re

    pat = re.compile(r"<h([1-6])[^>]*>(.*?)</h[1-6]>", re.DOTALL | re.IGNORECASE)
    found: list[tuple[int, int, str]] = []
    for m in pat.finditer(body):
        level = int(m.group(1))
        inner = m.group(2)
        text = re.sub(r"<[^>]+>", "", inner).strip()
        text = re.sub(r"^\d+(?:\.\d+)*\.\s*", "", text).strip()
        if text:
            found.append((level, m.start(), text))
    if not found:
        return None
    min_lv = min(f[0] for f in found)
    for level, _pos, text in found:
        if level == min_lv:
            return text
    return None


def _extract_title_from_html(body: str, ext: str = "") -> str | None:
    """Extract document title from rendered HTML (fragment or full page).

    For full ``wrap_html`` pages, only the ``#nm-panel-render`` region is used so
    embedded JSON / sidebars cannot disturb matching.

    对 ``.rst``：docutils 的文档标题为 ``<h1 class="...title...">``；经 postproc 后节标题
    已降为 ``h2+``，故不得再退回「第一个裸 ``<h1>``」，否则会误取节名（如「介绍」）。
    """
    import re

    if 'id="nm-panel-render"' in body:
        body = extract_render_panel_inner_html(body)
    m = re.search(
        r'<h1[^>]*\bclass\s*=\s*"([^"]*\btitle\b[^"]*)"[^>]*>(.*?)</h1>',
        body,
        re.DOTALL | re.IGNORECASE,
    )
    if not m:
        m = re.search(
            r"<h1[^>]*\bclass\s*=\s*'([^']*\btitle\b[^']*)'[^>]*>(.*?)</h1>",
            body,
            re.DOTALL | re.IGNORECASE,
        )
    if m:
        inner = m.group(2)
    elif ext == ".rst":
        return None
    else:
        return _html_pick_document_heading(body)
    text = re.sub(r"<[^>]+>", "", inner).strip()
    text = re.sub(r"^\d+(?:\.\d+)*\.\s*", "", text).strip()
    return text or None


def _resolve_page_title(content: str, fi: FileInfo, rendered_body: str) -> str:
    """Prefer RST/Markdown source-derived title; fall back to HTML / stem."""
    st = _extract_title(content, fi.ext, fi.rel_path.stem)
    if st == "Untitled":
        st = ""
    ht = _extract_title_from_html(rendered_body, fi.ext) or ""
    return st or ht or fi.rel_path.stem


def _document_list_title(fi: FileInfo, full_page_html: str) -> str:
    """Title for search index + landing tree (may read only a source prefix)."""
    stem = fi.rel_path.stem
    st = _read_source_title_prefix(fi.path, fi.ext)
    ht = _extract_title_from_html(full_page_html, fi.ext) or ""
    if st:
        return st
    # 无标准 RST 下划线标题时，docutils 可能把先导段落抬成 <h1>，目录名会过长，回退文件名
    if ht and len(ht) <= max(72, len(stem) + 40):
        return ht
    return stem


def _copy_ui_plugin_assets(static_dir: Path, ui_plugin: UiPluginBundle) -> None:
    """Copy project-local custom CSS next to the generated assets."""
    for css in ui_plugin.custom_css_files:
        try:
            import shutil
            shutil.copy2(css, static_dir / css.name)
        except OSError as exc:
            logger.warning("复制自定义 CSS 失败: %s: %s", css, exc)


def _replace_asset(tmp_path: Path, dst_path: Path) -> bool:
    """把静态资源临时文件换到目标位置。

    Windows 上目标被浏览器 / HTTP 服务短暂打开时 ``os.replace`` 会失败。重试后
    仍失败就放弃这次替换（保留旧文件），绝不原地截断重写——浏览器可能正解析
    这个文件，半截内容会直接报 JS 语法错误。返回是否替换成功。
    """
    if not _IS_WINDOWS:
        os.replace(tmp_path, dst_path)
        return True
    for delay in _REPLACE_RETRY_DELAYS:
        try:
            os.replace(tmp_path, dst_path)
            return True
        except PermissionError:
            time.sleep(delay)
    try:
        os.replace(tmp_path, dst_path)
        return True
    except OSError:
        return False


def _write_static_text(path: Path, text: str) -> None:
    """Atomic write for generated CSS/JS; skip when the content did not change."""
    try:
        if path.is_file() and path.read_text(encoding="utf-8") == text:
            return
    except (OSError, UnicodeDecodeError):
        pass
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("无法创建静态资源目录 %s: %s", path.parent, exc)
        if not _IS_WINDOWS:
            raise
        return
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent),
        )
    except OSError as exc:
        logger.warning("无法创建静态资源临时文件 %s: %s", path, exc)
        if not _IS_WINDOWS:
            raise
        return
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        _set_atomic_mode(tmp_path, path)
        if not _replace_asset(tmp_path, path):
            logger.warning("写入静态资源失败（文件被占用，保留旧文件）: %s", path)
    except OSError as exc:
        logger.warning("写入静态资源失败: %s: %s", path, exc)
        if not _IS_WINDOWS:
            raise
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _copy_file_atomic(src: Path, dst: Path) -> bool:
    """Copy one static/project asset via temp + replace. Never truncates dst."""
    sst = None
    try:
        sst = src.stat()
        dst_st = dst.stat()
        if (sst.st_size == dst_st.st_size and sst.st_mtime_ns == dst_st.st_mtime_ns and
                (sst.st_mode & 0o7777) == (dst_st.st_mode & 0o7777)):
            return False
    except OSError:
        pass
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("无法创建静态资源目录 %s: %s", dst.parent, exc)
        if not _IS_WINDOWS:
            raise
        return False
    try:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{dst.name}.", suffix=".tmp", dir=str(dst.parent),
        )
    except OSError as exc:
        logger.warning("无法创建静态资源临时文件 %s: %s", dst, exc)
        if not _IS_WINDOWS:
            raise
        return False
    tmp_path = Path(tmp_name)
    try:
        with open(src, "rb") as sf, os.fdopen(fd, "wb") as df:
            shutil.copyfileobj(sf, df, length=1024 * 1024)
        try:
            st = sst or src.stat()
            os.utime(tmp_path, ns=(st.st_atime_ns, st.st_mtime_ns))
        except OSError:
            pass
        _set_atomic_mode(tmp_path, src)
        if not _replace_asset(tmp_path, dst):
            logger.warning("复制静态资源失败（文件被占用，保留旧文件）: %s", dst)
            return False
        return True
    except OSError as exc:
        logger.warning("复制静态资源失败: %s -> %s: %s", src, dst, exc)
        if not _IS_WINDOWS:
            raise
        return False
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


def _sync_asset_dir(src_dir: Path, dest_dir: Path) -> None:
    """Incrementally sync a bundled asset directory without deleting it first.

    旧实现每次 ``rmtree`` 后再 copytree：Windows 上某个文件正被浏览器读取时
    rmtree 会半途失败，静态目录就停在一半新一半旧的状态。这里逐文件原子替换，
    只删除源目录里已经不存在的文件；被占用的旧文件保留，下次构建再清理。
    """
    wanted: set[str] = set()
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("无法创建静态资源目录 %s: %s", dest_dir, exc)
        return
    for src in sorted(src_dir.rglob("*")):
        rel = src.relative_to(src_dir)
        dst = dest_dir / rel
        if src.is_dir():
            try:
                dst.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                logger.warning("无法创建静态资源目录 %s: %s", dst, exc)
            wanted.add(rel.as_posix())
        elif src.is_file():
            _copy_file_atomic(src, dst)
            wanted.add(rel.as_posix())
    for dst in sorted(dest_dir.rglob("*"), key=lambda p: len(p.parts), reverse=True):
        if dst.relative_to(dest_dir).as_posix() in wanted:
            continue
        try:
            if dst.is_dir():
                dst.rmdir()
            else:
                dst.unlink()
        except OSError:
            pass


def _copy_static_assets(static_dir):
    """Write generated CSS/JS and incrementally sync bundled static assets."""
    static_dir = Path(static_dir)
    try:
        static_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning("无法创建静态资源目录 %s: %s", static_dir, exc)
        return
    _write_static_text(static_dir / "notemanager.css", _DEFAULT_CSS)
    _write_static_text(static_dir / "notemanager.js", _DEFAULT_JS)

    # Copy bundled third-party assets (KaTeX, Mermaid, Highlight.js)
    _ASSETS_SRC = Path(__file__).parent / "renderer" / "assets"
    if _ASSETS_SRC.is_dir():
        for item in sorted(_ASSETS_SRC.iterdir()):
            # Do not overwrite the generated sidebar JS/CSS from _DEFAULT_JS/_DEFAULT_CSS.
            # renderer/assets/notemanager.js is a legacy copy.
            if item.is_file() and item.name in {"notemanager.js", "notemanager.css"}:
                continue
            if item.is_file():
                _copy_file_atomic(item, static_dir / item.name)
            elif item.is_dir():
                _sync_asset_dir(item, static_dir / item.name)


# File extensions to copy as project assets
_ASSET_EXTENSIONS = {
    ".drawio",   # drawio 图：页面直接渲染 XML（nm-drawio.js），文件要能被 /p/N/ 访问到
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".bmp", ".ico",
    ".pdf", ".zip", ".tar", ".gz",
    ".css", ".js", ".woff", ".woff2", ".ttf", ".eot",
}


_RUNTIME_STATIC_TOP_LEVEL = {
    "notemanager.css",
    "notemanager.js",
    "nm-i18n.js",
    "nm-command-core.js",
    "nm-source-view.js",
    "nm-editor.js",
    "nm-icons.js",
    "nm-help.js",
    "nm-external-editor.js",
    "nm-annotations.js",
    "nm-refs.js",
    "nm-table-rich.js",
    "nm-table-editor.js",
    "nm-math-editor.js",
    "nm-mermaid-editor.js",
    "nm-object-editor.js",
    "nm-render-vim.js",
    "nm-overview.js",
    "nm-relations.js",
    "nm-reading.js",
    "nm-command.js",
    "nm-cli.js",
    "nm-convert.js",
    "nm-filetree.js",
    "preformatted.css",
    "katex.min.css",
    "katex.min.js",
    "katex-auto-render.min.js",
    "mermaid.min.js",
    "drawio-viewer-static.min.js",
    "nm-drawio.js",
    "highlight.min.js",
    "highlight-atom-one-dark.min.css",
    "hljs-cpp.min.js",
    "hljs-java.min.js",
    "hljs-json.min.js",
    "hljs-kotlin.min.js",
    "hljs-markdown.min.js",
    "hljs-plaintext.min.js",
    "hljs-rust.min.js",
    "hljs-yaml.min.js",
    "codemirror",
    "katex-fonts",
}


def _is_reserved_runtime_static(rel: Path) -> bool:
    """Return True when a project file would overwrite NoteManager runtime static assets."""
    parts = rel.parts
    if len(parts) < 2 or parts[0] != "_static":
        return False
    return parts[1] in _RUNTIME_STATIC_TOP_LEVEL


def _copy_project_assets(project_root, html_dir):
    """Copy non-document assets (images, etc.) to the html output directory."""
    root = Path(project_root).resolve()
    rules = load_ignore_rules(root)
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if is_ignored_path(root, path, rules=rules):
            continue
        parts = path.relative_to(root).parts
        if any(part in {".NoteManager", "_build", "_extensions",
                        "__pycache__", ".git", ".svn", ".hg"} for part in parts):
            continue
        if path.suffix.lower() in _ASSET_EXTENSIONS:
            rel = path.relative_to(root)
            if _is_reserved_runtime_static(rel):
                continue
            dest = html_dir / rel
            _copy_file_atomic(path, dest)


def sync_project_asset(project_root, path, *, deleted: bool = False) -> bool:
    """把一个资源文件同步到 html 目录（或删除对应副本）。返回是否有改动。"""
    root = Path(project_root).resolve()
    html_dir = root / ".NoteManager" / "html"
    if not html_dir.is_dir():
        return False
    try:
        rel = Path(path).resolve().relative_to(root)
    except (OSError, ValueError):
        return False
    if _is_reserved_runtime_static(rel):
        return False
    dest = html_dir / rel
    try:
        if deleted or not Path(path).exists():
            if dest.is_file():
                dest.unlink()
                return True
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        return _copy_file_atomic(Path(path), dest)
    except OSError:
        return False


def _project_id(project_root) -> str:
    return hashlib.sha1(str(Path(project_root).resolve()).encode("utf-8")).hexdigest()[:12]


def _build_activity_safe(project_root, html_dir, documents) -> dict | None:
    try:
        return activity_mod.build_and_write(Path(project_root), html_dir, documents)
    except Exception:
        logger.exception("生成文档活动列表失败")
        return None


def _build_assets_safe(project_root, html_dir, documents) -> dict | None:
    try:
        return assets_mod.build_and_write(Path(project_root), html_dir, documents)
    except Exception:
        logger.exception("生成图片资源索引失败")
        return None


def _build_relations_safe(html_dir, documents) -> dict | None:
    try:
        return relations_mod.build_and_write(html_dir, documents)
    except Exception:
        logger.exception("生成文档关系失败")
        return None


def _remove_overview_outputs(html_dir) -> None:
    for path in (html_dir / "topics.html", html_dir / "_index" / "overview.json"):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("无法清理旧的概览文件: %s", path)


def _ensure_overview_assets(html_dir) -> None:
    """Refresh static CSS/JS once for projects built before this feature."""
    static_dir = html_dir / "_static"
    try:
        css = (static_dir / "notemanager.css").read_text(encoding="utf-8")
    except OSError:
        css = ""
    try:
        js = (static_dir / "notemanager.js").read_text(encoding="utf-8")
    except OSError:
        js = ""
    try:
        overview_js = (static_dir / "nm-overview.js").read_text(encoding="utf-8")
    except OSError:
        overview_js = ""
    try:
        relations_js = (static_dir / "nm-relations.js").read_text(encoding="utf-8")
    except OSError:
        relations_js = ""
    try:
        reading_js = (static_dir / "nm-reading.js").read_text(encoding="utf-8")
    except OSError:
        reading_js = ""
    try:
        command_js = (static_dir / "nm-command.js").read_text(encoding="utf-8")
    except OSError:
        command_js = ""
    try:
        filetree_js = (static_dir / "nm-filetree.js").read_text(encoding="utf-8")
    except OSError:
        filetree_js = ""
    try:
        editor_js = (static_dir / "nm-editor.js").read_text(encoding="utf-8")
    except OSError:
        editor_js = ""
    try:
        source_view_js = (static_dir / "nm-source-view.js").read_text(encoding="utf-8")
    except OSError:
        source_view_js = ""
    try:
        help_js = (static_dir / "nm-help.js").read_text(encoding="utf-8")
    except OSError:
        help_js = ""
    try:
        external_js = (static_dir / "nm-external-editor.js").read_text(encoding="utf-8")
    except OSError:
        external_js = ""
    try:
        annotations_js = (static_dir / "nm-annotations.js").read_text(encoding="utf-8")
    except OSError:
        annotations_js = ""
    try:
        refs_js = (static_dir / "nm-refs.js").read_text(encoding="utf-8")
    except OSError:
        refs_js = ""
    try:
        table_editor_js = (static_dir / "nm-table-editor.js").read_text(encoding="utf-8")
    except OSError:
        table_editor_js = ""
    try:
        math_editor_js = (static_dir / "nm-math-editor.js").read_text(encoding="utf-8")
    except OSError:
        math_editor_js = ""
    try:
        mermaid_editor_js = (static_dir / "nm-mermaid-editor.js").read_text(encoding="utf-8")
    except OSError:
        mermaid_editor_js = ""
    try:
        object_editor_js = (static_dir / "nm-object-editor.js").read_text(encoding="utf-8")
    except OSError:
        object_editor_js = ""
    if (
        ".nm-overview" not in css
        or not (static_dir / "nm-i18n.js").is_file()
        or "renderer.search.index_err" not in js
        or "nmRevealSidebarDir" not in js
        or "/api/ws" not in js
        or "Radial directory graph" not in overview_js
        or "nmOpenOverviewDir" not in overview_js
        or "backlinks / related documents" not in relations_js
        or "reading state" not in reading_js
        or "command palette" not in command_js
        or "nmOpenShortcutsHelp" not in command_js
        or "create_note_in_dir" not in filetree_js
        or "trash_restore" not in filetree_js
        or "open_url" not in filetree_js
        or "trash_orphans" not in filetree_js
        or "__nmSuppressBuildReload" not in filetree_js
        or "__nmSuppressBuildReload" not in editor_js
        or "NmSourceView.mount" not in source_view_js
        or "nm-help-back" not in help_js
        or "import_asset" not in editor_js
        or "nm-source-reference" not in editor_js
        or "__nmSuppressBuildReload" not in js
        or "nmExitSplit" not in js
        or "NM_SPLIT_HOTKEY" not in js
        or "NM_FOCUS_EDITOR_ON_SPLIT" not in js
        or "NM_FOCUS_READONLY_ON_SPLIT" not in js
        or "NM_EXTERNAL_HOTKEY" not in external_js
        or "nm-annotate-overlay" not in annotations_js
        or "nm-ref-choice-list" not in refs_js
        or "nm-source-table" not in table_editor_js
        or "NmTableRich" not in table_editor_js
        or "nm-source-math" not in math_editor_js
        or "nm-source-object" not in object_editor_js
        or "nm-source-mermaid" not in mermaid_editor_js
        or "Ctrl/⌘+Alt+S" not in command_js
        or "NmI18n.register" not in editor_js
        or "NmI18n.register" not in annotations_js
    ):
        _copy_static_assets(static_dir)
        # 移除已废弃的运行时脚本：旧构建目录里残留的副本会继续被旧 HTML
        # 引用，但新页面不再需要它们。
        for stale in ("nm-readonly-source.js", "nm-source-status.js"):
            try:
                (static_dir / stale).unlink()
            except OSError:
                pass


def _build_overview_safe(project_root, html_dir, documents) -> dict | None:
    """Build overview data; never let a summary failure break the build."""
    try:
        _ensure_overview_assets(html_dir)
        data = overview_mod.build_and_write(project_root, html_dir, documents)
        if data is None:
            _remove_overview_outputs(html_dir)
        return data
    except Exception:
        logger.exception("生成主题概览失败")
        _remove_overview_outputs(html_dir)
        return None


def _generate_landing_page(html_dir, documents, ui_plugin=None, overview_data=None,
                            page_flavor="project", project_name=None):
    """Generate the landing page: project overview + sidebar directory tree."""
    if ui_plugin is None:
        ui_plugin = UiPluginBundle(css_files=[], js_files=[])

    # 帮助工程等调用方可以指定显示名（例如 “NoteManager WebUI”）；目录面板的
    # 根节点名也来自 overview["project"]，不能只改 <h1>/<title>。
    if project_name is not None and overview_data:
        overview_data = dict(overview_data)
        overview_data["project"] = project_name

    # Build a nested tree from flat document paths
    tree = {}
    for doc in sorted(documents, key=lambda d: d["path"]):
        parts = Path(doc["path"]).parts
        node = tree
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = doc

    tree_html = _render_tree(tree, depth=0)
    body = overview_mod.render_landing_overview(overview_data)
    try:
        build_id = (html_dir.parent / "build_id").read_text(encoding="utf-8").strip() or "0"
    except OSError:
        build_id = "0"
    body = body.replace('class="nm-getting-started"', f'class="nm-getting-started" data-nm-build="{build_id}"', 1)
    if project_name is None:
        project_name = ""
        if overview_data:
            project_name = str(overview_data.get("project") or "")
        if not project_name:
            project_name = html_dir.parent.parent.name or "NoteManager"
    full_html = wrap_html(
        body,
        project_name,
        "index.html",
        toc=tree_html,
        extra_css_files=ui_plugin.css_files,
        extra_js_files=list(ui_plugin.js_files) + ["nm-overview.js"],
        page_flavor=page_flavor,
        project_id=_project_id(html_dir.parent.parent),
        project_name=project_name,
        build_seq=_page_build_seq(),
    )
    (html_dir / "index.html").write_text(full_html, encoding="utf-8")


def _render_tree(node, depth, parent_path="", interactive=True):
    """Recursively render a directory tree as nested HTML.

    Directory <details> elements get stable ids so the overview graph can
    expand the sidebar to the corresponding directory.
    """
    parts = []
    parts.append('<ul class="nm-tree">')
    for name, value in node.items():
        if isinstance(value, dict) and "path" not in value:
            child_path = f"{parent_path}/{name}" if parent_path else name
            dir_id = overview_mod.dir_node_id(child_path)
            # Directory node: collapsed by default.  Opening every
            # first-level directory made the sidebar hard to scan.
            parts.append(
                f'<li class="nm-dir" data-nm-dir="{html_escape(child_path, quote=True)}">'
                f'<details id="{html_escape(dir_id, quote=True)}">'
            )
            open_btn = ""
            add_btn = ""
            if interactive:
                name_params = html_escape(json.dumps({"name": name}, ensure_ascii=False), quote=True)
                open_btn = (
                    f'<button type="button" class="nm-tree-open" '
                    f'data-nm-open-dir="{html_escape(child_path, quote=True)}" '
                    f'data-i18n-title="renderer.tree.open_dir_title" '
                    f'data-i18n-aria-label="renderer.tree.open_dir_aria" data-i18n-params="{name_params}" '
                    f'title="打开此目录主页（o）" aria-label="打开 {html_escape(name, quote=True)} 目录主页">→</button>'
                )
                add_btn = (
                    f'<button type="button" class="nm-tree-add" '
                    f'data-nm-add-dir="{html_escape(child_path, quote=True)}" '
                    f'data-i18n-title="renderer.tree.add_dir_title" '
                    f'data-i18n-aria-label="renderer.tree.add_dir_aria" data-i18n-params="{name_params}" '
                    f'title="在此目录新建笔记" aria-label="在 {html_escape(name, quote=True)} 新建笔记">+</button>'
                )
            parts.append(
                f'<summary><span class="nm-dir-label">{html_escape(name)}</span>'
                f'{open_btn}{add_btn}</summary>'
            )
            parts.append(_render_tree(value, depth + 1, child_path, interactive))
            parts.append('</details></li>')
        else:
            # File node
            path = value["path"]
            title = value["title"]
            display_title = title
            source = value.get("source_path") or ""
            source_attr = (
                f' data-nm-source="{html_escape(str(source), quote=True)}"'
                if source and interactive else ""
            )
            delete_btn = ""
            if source and interactive:
                del_params = html_escape(json.dumps({"title": title}, ensure_ascii=False), quote=True)
                delete_btn = (
                    f'<button type="button" class="nm-file-del" '
                    f'data-nm-delete-source="{html_escape(str(source), quote=True)}" '
                    f'data-nm-delete-title="{html_escape(title, quote=True)}" '
                    f'data-i18n-title="renderer.tree.del_file_title" '
                    f'data-i18n-aria-label="renderer.tree.del_file_aria" data-i18n-params="{del_params}" '
                    f'title="删除这篇笔记（移到回收站）" aria-label="删除 {html_escape(title, quote=True)}">×</button>'
                )
            parts.append(
                f'<li class="nm-file"{source_attr} data-nm-html="{html_escape(path, quote=True)}">'
                f'<a href="{html_escape(path, quote=True)}" title="{html_escape(title)}">'
                f'{html_escape(display_title)}</a>'
                f'{delete_btn}</li>'
            )
    parts.append('</ul>')
    return "\n".join(parts)


def _unique_dtag_count(dtags_per_doc: dict[str, list[str]]) -> int:
    """工程内不重复的文档标记（dtag / #标签）个数。"""
    seen: set[str] = set()
    for tags in dtags_per_doc.values():
        for t in tags:
            t = (t or "").strip()
            if t:
                seen.add(t)
    return len(seen)


def write_project_state(project_root: str | Path, files=None, *, runtime_fp: str | None = None) -> dict:
    """Write ``.NoteManager/build_state.json``（分级重建的输入）并返回它。

    内容：每篇笔记的 [mtime_ns, size]、运行时指纹、忽略规则摘要、引擎版本。比 scan_manifest
    单独放一份：manifest 是冷启动摘要，这份是“上一次构建到底产出了哪些页面”的依据。

    ``runtime_fp`` 默认取当前进程的运行时指纹（整工程重建用）；只刷新全局产物的
    增量路径传上次构建的指纹，保持“页面/静态资源是旧代码生成的”这一事实。
    """
    import json as _json

    from notemanager.scan_manifest import build_manifest_payload, runtime_fingerprint

    root = Path(project_root).resolve()
    if files is None:
        files = scan_directory(root)
    payload = build_manifest_payload(root, files)
    state = {
        "version": 1,
        "built_at": datetime.datetime.now().isoformat(),
        "runtime_fingerprint": runtime_fp if runtime_fp is not None else runtime_fingerprint(),
        "ignore_digest": payload.get("ignore_digest", ""),
        "file_count": payload["file_count"],
        "files": payload.get("files", {}),
    }
    nm_dir = root / ".NoteManager"
    nm_dir.mkdir(parents=True, exist_ok=True)
    (nm_dir / BUILD_STATE_NAME).write_text(
        _json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8",
    )
    return state


def read_project_state(project_root: str | Path) -> dict | None:
    """Read ``.NoteManager/build_state.json``; None when missing or unreadable."""
    import json as _json

    path = Path(project_root).resolve() / ".NoteManager" / BUILD_STATE_NAME
    if not path.is_file():
        return None
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, _json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _write_status(
    nm_dir,
    file_count,
    label_count,
    index_count=0,
    dtag_count: int = 0,
):
    """Write build status file.

    ``label_count`` 为 reST 交叉引用锚点数量；``dtag_count`` 为文档标记去重后的个数；
    ``build_seq`` 为本次构建的序号（见文件头“构建序号”），与本次产出的页面 Profile 同号。
    """
    status = {
        "last_build": datetime.datetime.now().isoformat(),
        "file_count": file_count,
        "label_count": label_count,
        "dtag_count": dtag_count,
        "index_count": index_count,
        "build_seq": _page_build_seq(),
    }
    (nm_dir / "status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


_DEFAULT_CSS = """\
/* NoteManager default stylesheet */
/* 排版参数走 CSS 变量（docs/appearance.md）：用户外观配置在服务时以 :root{--nm-…} 注入，
   这里的 var() 回退值就是内置默认，必须与 config_store.APPEARANCE_DEFAULTS 一致。 */
body {
    font-family: var(--nm-font-family, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif);
    font-size: var(--nm-font-size, 16px);
    margin: 0;
    line-height: var(--nm-line-height, 1.6);
    color: #333;
}
.nm-content { max-width: var(--nm-content-width, 900px); position: relative; }
pre {
    font-size: var(--nm-code-size, 13px);
    line-height: 1.5;
    font-family: var(--nm-code-family, ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace);
    background: #f5f5f5;
    padding: 12px;
    border-radius: 4px;
    overflow-x: auto;
}
code {
    font-family: var(--nm-code-family, ui-monospace, "Cascadia Mono", "SF Mono", "Segoe UI Mono", Menlo, Consolas, monospace);
    font-size: var(--nm-code-size, 13px);
    background: #f5f5f5;
    padding: 2px 4px;
    border-radius: 2px;
}
pre code { background: none; padding: 0; }
.nm-table-shell { display: inline-block; vertical-align: top; max-width: 100%;
                  margin: 18px 0; overflow-x: auto; background: #fff;
                  border: 1px solid #e2e8f0; border-radius: 8px; }
.nm-table-shell table { width: auto; max-width: 100%; margin: 0; border-collapse: separate;
                        border-spacing: 0; background: #fff; }
.nm-table-shell th, .nm-table-shell td { border: 0; border-bottom: 1px solid #e8eef2;
                                         border-right: 1px solid #eef3f6; padding: 8px 12px;
                                         text-align: left; vertical-align: top; }
.nm-table-shell th:last-child, .nm-table-shell td:last-child { border-right: 0; }
.nm-table-shell tbody tr:last-child td { border-bottom: 0; }
.nm-table-shell thead th { background: #f1f5f9; color: #37474f; font-weight: 600; }
.nm-table-shell tbody tr:nth-child(even) { background: #fafcfe; }
.nm-table-shell tbody tr:hover { background: #f1f7fd; }
.admonition {
    padding: 12px;
    margin: 12px 0;
    border-left: 4px solid #0066cc;
    background: #f0f7ff;
}
.admonition-title { font-weight: bold; margin-bottom: 4px; }
/* toctree（Sphinx 的目录树）：条目相对本文档解析，目录入口显示目录名并带目录样式 */
.nm-toctree {
    padding: 10px 14px 10px 14px;
    margin: 16px 0;
    background: #f7f9fc;
    border: 1px solid #dde5f0;
    border-radius: 6px;
}
.nm-toctree-hidden { display: none; }
.nm-toctree .nm-toctree-caption {
    margin: 0 0 6px 0;
    font-weight: 600;
    color: #37474f;
}
.nm-toctree ul { margin: 0; padding-left: 20px; }
.nm-toctree li { margin: 2px 0; }
.nm-toctree .nm-toctree-dir::before { content: "▸ "; color: #78909c; }
.nm-toctree .nm-toctree-dir {
    background: #e8eef7;
    border: 1px solid #c9d7ea;
    border-radius: 4px;
    padding: 0 6px;
    color: #1a4f8a;
}
.nm-toctree .nm-toctree-unresolved { color: #8d6e63; font-size: 13px; margin: 6px 0 0; }
/* 目录入口区域（主页径向图上方）：概要 + 相关目录 + 该目录的入口文档 */
.nm-dir-panel {
    margin: 12px 0 18px;
    padding: 14px 16px;
    background: #fbfcfe;
    border: 1px solid #e3e8ef;
    border-radius: 8px;
}
.nm-dir-summary-title { margin: 0 0 4px; font-size: 17px; }
.nm-dir-summary-stats { color: #78909c; font-size: 13px; }
.nm-dir-children { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; margin-top: 8px; }
.nm-dir-children-label { color: #90a4ae; font-size: 12px; margin-right: 2px; }
.nm-dir-child {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 2px 10px; border-radius: 12px; text-decoration: none;
    background: #eef3fa; border: 1px solid #d3e0f0; color: #1a4f8a; font-size: 13px;
}
.nm-dir-child:hover { background: #e2ebf7; }
.nm-dir-child-count { color: #78909c; font-size: 11px; }
.nm-dir-index-doc { margin-top: 12px; border-top: 1px dashed #e0e6ee; padding-top: 10px; }
.nm-dir-index-head { color: #546e7a; font-size: 12px; margin-bottom: 4px; }
.nm-dir-index-read { margin-left: 10px; color: #1565c0; font-weight: 600; }
.nm-dir-index-head a { color: #1565c0; font-weight: 600; }
.nm-dir-index-snippet { color: #607d8b; font-size: 13px; margin: 4px 0 8px; }
.nm-dir-index-body { font-size: 14px; }
.nm-dir-index-more { color: #90a4ae; font-size: 12px; margin: 6px 0 0; }
.nm-dir-noindex { color: #90a4ae; font-size: 13px; margin: 12px 0 0; }
img { max-width: 100%; }

/* Reading page rhythm.  Keep list markers aligned with the surrounding
   heading margin instead of letting the browser default float them left. */
#nm-panel-source .CodeMirror-scroll { overflow-x: hidden; }
#nm-panel-render p { margin: .72em 0; }
#nm-panel-render ul, #nm-panel-render ol {
    margin: .55em 0 .95em .45em; padding-left: 1.55em;
}
#nm-panel-render li { margin: .32em 0; }
#nm-panel-render li > p { margin: .12em 0; }
#nm-panel-render li > ul, #nm-panel-render li > ol {
    margin: .2em 0 .35em 1.15em;
}
#nm-panel-render h1, #nm-panel-render h2, #nm-panel-render h3 {
    line-height: 1.3;
}
#nm-panel-render h2 { margin-top: 1.35em; }
#nm-panel-render h3 { margin-top: 1.1em; }
#nm-panel-render pre.mermaid {
    background: transparent; border: 0; padding: 0; margin: 1.15em 0;
    overflow-x: auto; text-align: center;
}
#nm-panel-render pre.mermaid { min-height: 0; height: auto; }
/* 类图里的 note：mermaid 10 把它画成和类节点一模一样的框（同一个 .node rect 样式），看不出是注释。
   它的 g 带 data-id="noteN"，这里单独上色（便签黄 + 虚线边）。选择器比 mermaid 自己的 `#id .node rect` 特异性高。 */
#nm-panel-render pre.mermaid svg g.node[data-id^="note"] > rect,
#nm-panel-render pre.mermaid svg g.node[id^="note"] > rect { fill: #fff6c9; stroke: #c9a227; stroke-width: 1px; stroke-dasharray: 4 2; }
#nm-panel-render pre.mermaid svg g.node[data-id^="note"] .label rect,
#nm-panel-render pre.mermaid svg g.node[id^="note"] .label rect { fill: #fff6c9; stroke: none; }
#nm-panel-render pre.mermaid svg g.note > rect, #nm-panel-render pre.mermaid svg g.note rect { fill: #fff6c9; stroke: #c9a227; }
#nm-panel-render pre.mermaid svg {
    display: block; max-width: 100%; height: auto !important;
    max-height: none; margin: 0 auto;
}
#nm-panel-render .mermaid { background: transparent; }
#nm-panel-render .mermaid svg { background: transparent; }
#nm-panel-render blockquote {
    margin: .8em 0; padding: .25em 0 .25em 1em;
    border-left: 3px solid #d5dde5; color: #555;
}
#nm-panel-render pre.literal-block {
    display: block; width: fit-content; max-width: 100%; box-sizing: border-box;
    background: #f7f7f5; border: 1px solid #e3e3de; border-radius: 6px;
    padding: 10px 13px; margin: .85em 0; line-height: 1.5;
}
#nm-panel-render .line-block {
    display: block; width: fit-content; max-width: 100%; box-sizing: border-box;
    margin: .6em 0 .8em; padding: .35em 0 .35em .9em;
    border-left: 3px solid #eadfca; background: #fffaf0; color: #5a5144;
}
#nm-panel-render .line-block .line { margin: .1em 0; }

/* Directory tree */
.nm-tree {
    list-style: none;
    padding-left: 0;
}
.nm-tree .nm-tree {
    padding-left: 20px;
}
.nm-tree li {
    margin: 2px 0;
}
.nm-dir > details > summary {
    cursor: pointer;
    font-weight: 500;
    padding: 2px 0;
    list-style: none;
}
.nm-dir > details > summary::before {
    content: "\\1F4C1 ";
}
.nm-dir > details[open] > summary::before {
    content: "\\1F4C2 ";
}
.nm-file a {
    text-decoration: none;
    color: #0066cc;
}
.nm-file a:hover { text-decoration: underline; }
.nm-file::before {
    content: "\\1F4C4 ";
}
.nm-tree-highlight { background: #fff3cd; border-radius: 3px; }

/* Project overview / topic map */
.nm-overview { max-width: var(--nm-content-width, 900px); }
.nm-overview-title { margin: 0 0 4px; font-size: 26px; }
.nm-overview-stats { color: #777; font-size: 13px; margin-bottom: 18px; }
.nm-getting-started { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; margin: 0 0 18px; padding: 10px 14px;
  background: #f5f9ff; border: 1px solid #d6e4ff; border-radius: 6px; font-size: 13px; }
.nm-getting-started .nm-gs-title { font-weight: 600; color: #1565c0; }
.nm-getting-started a { color: #1565c0; text-decoration: none; border-bottom: 1px dotted #90caf9; }
.nm-getting-started a:hover { border-bottom-style: solid; }
.nm-getting-started .nm-gs-tip { color: #777; font-size: 12px; margin-left: auto; }
.nm-getting-started code { background: #e3f2fd; padding: 0 4px; border-radius: 3px; }
.nm-getting-started .nm-gs-close { margin-left: auto; border: 0; background: transparent; color: #999; font-size: 16px; cursor: pointer; line-height: 1; }
.nm-getting-started .nm-gs-close:hover { color: #333; }
.nm-getting-started .nm-gs-tip { margin-left: 0; }
.nm-overview-heading { font-size: 17px; margin: 20px 0 10px; }
.nm-topic-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
                 gap: 14px; }
.nm-topic-card { background: #fff; border: 1px solid #e5e5e5; border-radius: 8px;
                 padding: 12px 14px; box-shadow: 0 1px 2px rgba(0,0,0,.04); }
.nm-topic-card h3 { font-size: 15px; margin: 0 0 3px; }
.nm-topic-card h3 a { color: #1565c0; text-decoration: none; }
.nm-topic-card h3 a:hover { text-decoration: underline; }
.nm-topic-meta { font-size: 11px; color: #888; margin-bottom: 6px; }
.nm-topic-summary { font-size: 12px; color: #666; margin: 6px 0; }
.nm-overview-doc-list { list-style: none; padding: 0; margin: 6px 0 0; }
.nm-overview-doc-list li { margin: 5px 0; font-size: 13px; }
.nm-overview-doc-list a { color: #0066cc; text-decoration: none; }
.nm-overview-doc-list a:hover { text-decoration: underline; }
.nm-overview-snippet { font-size: 11px; color: #888; margin-top: 2px; }
.nm-more-link { font-size: 12px; color: #0066cc; text-decoration: none; display: inline-block; margin-top: 6px; }
pre.nm-plaintext { white-space: pre-wrap; overflow-wrap: anywhere; background: #fafafa;
                   border: 1px solid #eee; border-radius: 4px; padding: 12px 14px;
                   font-family: inherit; line-height: 1.6; }
.nm-overview-more { margin-top: 10px; font-size: 13px; }
.nm-overview-more a { color: #0066cc; text-decoration: none; }
.nm-overview-columns { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; margin-top: 8px; }
.nm-overview-column { min-width: 0; }
.nm-doc-list { list-style: none; padding: 0; margin: 0; }
.nm-doc-list li { font-size: 13px; margin: 6px 0; overflow-wrap: anywhere; }
.nm-doc-list a { color: #0066cc; text-decoration: none; }
.nm-doc-list a:hover { text-decoration: underline; }
.nm-doc-meta { color: #999; font-size: 11px; }
.nm-overview-empty { color: #888; font-size: 13px; }

/* Document backlinks / related documents */
.nm-related-panel { margin-top: 36px; padding-top: 16px; border-top: 1px solid #e5e5e5; }
.nm-related-heading { display: flex; align-items: center; gap: 8px; margin-bottom: 10px; }
.nm-related-heading h2 { font-size: 17px; margin: 0; }
.nm-related-orphan { font-size: 11px; color: #8d6e63; background: #efebe9;
                     border: 1px solid #d7ccc8; border-radius: 8px; padding: 1px 7px; }
.nm-related-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
                   gap: 16px; align-items: start; }
.nm-related-col h3 { font-size: 13px; margin: 0 0 6px; color: #607d8b; }
.nm-related-col h3 a { color: #1565c0; text-decoration: none; }
.nm-related-col h3 a:hover { text-decoration: underline; }
.nm-related-col ul { list-style: none; padding: 0; margin: 0; }
.nm-related-col li { font-size: 13px; margin: 7px 0; overflow-wrap: anywhere; }
.nm-related-col a { color: #0066cc; text-decoration: none; }
.nm-related-col a:hover { text-decoration: underline; }
.nm-related-snippet { font-size: 11px; color: #999; margin-top: 2px; line-height: 1.45; }
.nm-related-empty { font-size: 12px; color: #aaa; margin: 4px 0; }
.nm-note-dialog.nm-table-dialog { max-width: min(1100px, 96vw); width: min(1100px, 96vw); }
.nm-note-dialog.nm-vim-help { max-width: 620px; }
.nm-vim-find { background: #ffe082; color: #000; border-radius: 2px; }
.nm-source-panel .CodeMirror-dialog input { caret-color: currentColor; }
.nm-source-literal-line, .nm-source-quote-line { z-index: 0; }
.CodeMirror-cursors { z-index: 3; }
.nm-source-literal-line, .nm-source-quote-line { border-radius: 0; }
.nm-fold-marker { cursor: pointer; color: #9aa5b1; background: #2c313a; border-radius: 3px;
                   padding: 0 4px; font-size: 11px; user-select: none; }
.nm-fold-marker:hover { color: #fff; background: #3b4252; }

/* Source editor color schemes.  The theme option adds cm-s-<name> to the
   CodeMirror wrapper; the toolbar stays neutral so all three remain usable. */
.cm-s-morning.CodeMirror { background: #fbfaf7; color: #2f3337; }
.cm-s-morning .CodeMirror-gutters { background: #f1efe7; border-right: 1px solid #ddd8c9; }
.cm-s-morning .CodeMirror-linenumber { color: #8a857a; }
.cm-s-morning .CodeMirror-cursor { border-left-color: #333; }
.cm-s-morning .CodeMirror-selected { background: #dbe9ff; }
.cm-s-morning .cm-keyword { color: #7b3fa0; }
.cm-s-morning .cm-atom { color: #b35c00; }
.cm-s-morning .cm-number { color: #1a6f8a; }
.cm-s-morning .cm-string, .cm-s-morning .cm-string-2 { color: #2f7a3f; }
.cm-s-morning .cm-comment { color: #8a8a7a; }
.cm-s-morning .cm-variable, .cm-s-morning .cm-variable-2 { color: #305f9b; }
.cm-s-morning .cm-def { color: #7a4b00; }
.cm-s-morning .cm-meta, .cm-s-morning .cm-qualifier { color: #7a4b00; }
.cm-s-morning .cm-operator { color: #555; }
.cm-s-morning .cm-tag { color: #b33; }
.cm-s-morning .cm-link, .cm-s-morning .cm-url { color: #1a6f8a; }
.cm-s-morning .cm-builtin { color: #0f6b6b; }
.cm-s-morning .cm-error { color: #c00; }
.cm-s-morning .nm-fold-marker { color: #5d6875; background: #e7e3d8; }
.cm-s-morning .nm-fold-marker:hover { color: #fff; background: #7b8794; }
.cm-s-morning .cm-nm-title { color: #6f3e00; font-weight: 700; }
.cm-s-morning .cm-nm-adornment { color: #a49b8c; }
.cm-s-morning .cm-nm-role { color: #7b3fa0; font-weight: 600; }
.cm-s-morning .cm-nm-index { color: #0f6b6b; font-weight: 600; }
.cm-s-morning .cm-nm-dtag { color: #b35c00; font-weight: 600; }
.cm-s-morning .cm-nm-label, .cm-s-morning .cm-nm-directive { color: #2f6f9f; }
.cm-s-morning .cm-nm-list { color: #b35c00; font-weight: 600; }
.cm-s-morning .cm-nm-field { color: #6d7f3d; }
.cm-s-morning .cm-nm-math { color: #9c3f68; }
.cm-s-morning .cm-nm-literal { color: #3d3a33; background: transparent; }
.cm-s-morning .cm-nm-quote { color: #3f5b72; background: transparent; }
.cm-s-morning .nm-source-literal-line { background: #f0ede5 !important; box-shadow: inset 2px 0 #c6bda9; }
.cm-s-morning .nm-source-quote-line { background: #eef4f8 !important; box-shadow: inset 2px 0 #b9d2e2; }
.cm-s-morning .cm-header { color: #6f3e00; font-weight: 700; }

.cm-s-afternoon.CodeMirror { background: #f3f0e8; color: #35342f; }
.cm-s-afternoon .CodeMirror-gutters { background: #e9e5da; border-right: 1px solid #d4cec0; }
.cm-s-afternoon .CodeMirror-linenumber { color: #7d786d; }
.cm-s-afternoon .CodeMirror-cursor { border-left-color: #35342f; }
.cm-s-afternoon .CodeMirror-selected { background: #e0e9f3; }
.cm-s-afternoon .cm-keyword { color: #70408f; }
.cm-s-afternoon .cm-atom { color: #9c5200; }
.cm-s-afternoon .cm-number { color: #17647c; }
.cm-s-afternoon .cm-string, .cm-s-afternoon .cm-string-2 { color: #2c6e3a; }
.cm-s-afternoon .cm-comment { color: #7d7a70; }
.cm-s-afternoon .cm-variable, .cm-s-afternoon .cm-variable-2 { color: #2b558a; }
.cm-s-afternoon .cm-def { color: #704500; }
.cm-s-afternoon .cm-meta, .cm-s-afternoon .cm-qualifier { color: #704500; }
.cm-s-afternoon .cm-operator { color: #4d4b45; }
.cm-s-afternoon .cm-tag { color: #a33; }
.cm-s-afternoon .cm-link, .cm-s-afternoon .cm-url { color: #17647c; }
.cm-s-afternoon .cm-builtin { color: #0d6262; }
.cm-s-afternoon .cm-error { color: #b00; }
.cm-s-afternoon .nm-fold-marker { color: #5f5a50; background: #ded7c8; }
.cm-s-afternoon .nm-fold-marker:hover { color: #fff; background: #6f675c; }
.cm-s-afternoon .cm-nm-title { color: #634000; font-weight: 700; }
.cm-s-afternoon .cm-nm-adornment { color: #9a9283; }
.cm-s-afternoon .cm-nm-role { color: #70408f; font-weight: 600; }
.cm-s-afternoon .cm-nm-index { color: #0d6262; font-weight: 600; }
.cm-s-afternoon .cm-nm-dtag { color: #9c5200; font-weight: 600; }
.cm-s-afternoon .cm-nm-label, .cm-s-afternoon .cm-nm-directive { color: #2f6287; }
.cm-s-afternoon .cm-nm-list { color: #9c5200; font-weight: 600; }
.cm-s-afternoon .cm-nm-field { color: #65743a; }
.cm-s-afternoon .cm-nm-math { color: #8e3b60; }
.cm-s-afternoon .cm-nm-literal { color: #3b3933; background: transparent; }
.cm-s-afternoon .cm-nm-quote { color: #3d566b; background: transparent; }
.cm-s-afternoon .nm-source-literal-line { background: #e9e4d8 !important; box-shadow: inset 2px 0 #c5bca8; }
.cm-s-afternoon .nm-source-quote-line { background: #eaf1f5 !important; box-shadow: inset 2px 0 #b5cddd; }
.cm-s-afternoon .cm-header { color: #634000; font-weight: 700; }

.cm-s-evening.CodeMirror { background: #282c34; color: #d7dae0; }
.cm-s-evening .CodeMirror-gutters { background: #20242b; border-right: 1px solid #3a404b; }
.cm-s-evening .CodeMirror-linenumber { color: #7f8794; }
.cm-s-evening .CodeMirror-cursor { border-left-color: #f0f2f5; }
.cm-s-evening .CodeMirror-selected { background: #3b4352; }
.cm-s-evening .cm-keyword { color: #c792ea; }
.cm-s-evening .cm-atom { color: #f78c6c; }
.cm-s-evening .cm-number { color: #f78c6c; }
.cm-s-evening .cm-string, .cm-s-evening .cm-string-2 { color: #c3e88d; }
.cm-s-evening .cm-comment { color: #7d8799; }
.cm-s-evening .cm-variable, .cm-s-evening .cm-variable-2 { color: #82aaff; }
.cm-s-evening .cm-def { color: #ffcb6b; }
.cm-s-evening .cm-meta, .cm-s-evening .cm-qualifier { color: #ffcb6b; }
.cm-s-evening .cm-operator { color: #89ddff; }
.cm-s-evening .cm-tag { color: #ff6b6b; }
.cm-s-evening .cm-link, .cm-s-evening .cm-url { color: #89ddff; }
.cm-s-evening .cm-builtin { color: #89ddff; }
.cm-s-evening .cm-error { color: #ff6b6b; }
.cm-s-evening .nm-fold-marker { color: #b7c0cd; background: #3b4252; }
.cm-s-evening .nm-fold-marker:hover { color: #fff; background: #4c566a; }
.cm-s-evening .cm-nm-title { color: #ffcb6b; font-weight: 700; }
.cm-s-evening .cm-nm-adornment { color: #6f7b8c; }
.cm-s-evening .cm-nm-role { color: #c792ea; font-weight: 600; }
.cm-s-evening .cm-nm-index { color: #89ddff; font-weight: 600; }
.cm-s-evening .cm-nm-dtag { color: #f78c6c; font-weight: 600; }
.cm-s-evening .cm-nm-label, .cm-s-evening .cm-nm-directive { color: #82aaff; }
.cm-s-evening .cm-nm-list { color: #f78c6c; font-weight: 600; }
.cm-s-evening .cm-nm-field { color: #c3e88d; }
.cm-s-evening .cm-nm-math { color: #ff9cac; }
.cm-s-evening .cm-nm-literal { color: #d7dae0; background: transparent; }
.cm-s-evening .cm-nm-quote { color: #a9c7dd; background: transparent; }
.cm-s-evening .nm-source-literal-line { background: #20242b !important; box-shadow: inset 2px 0 #4d5664; }
.cm-s-evening .nm-source-quote-line { background: #263442 !important; box-shadow: inset 2px 0 #4f7891; }
.cm-s-evening .cm-header { color: #ffcb6b; font-weight: 700; }
.nm-vim-completion { position: fixed; z-index: 300; min-width: 180px; max-height: 240px;
                     overflow: auto; padding: 4px; border: 1px solid #c9c9c9;
                     border-radius: 5px; background: #fff; color: #333;
                     box-shadow: 0 4px 16px rgba(0,0,0,.2); font: 12px monospace; }
.nm-vim-completion-item { display: block; width: 100%; border: 0; background: transparent;
                          text-align: left; padding: 4px 7px; cursor: pointer; color: inherit;
                          font: inherit; border-radius: 3px; }
.nm-vim-completion-item:hover, .nm-vim-completion-item:focus,
.nm-vim-completion-item.selected { background: #e8f0fe; }
.nm-vim-settings-dialog { width: min(620px, calc(100vw - 32px)); }
.nm-vim-settings-fields { display: grid; gap: 8px; margin: 12px 0; }
.nm-vim-settings-fields label { display: flex; align-items: center; gap: 8px; }
.nm-vim-settings-fields input[type="number"] { width: 90px; }
.nm-vim-settings-abbr { display: grid; gap: 6px; margin: 12px 0; }
.nm-vim-settings-abbr textarea { width: 100%; box-sizing: border-box; resize: vertical;
  font: 12px 'SFMono-Regular', Consolas, monospace; }
.nm-note-dialog.nm-gq-dialog { width: min(1080px, calc(100vw - 32px)); max-height: 90vh; }
.nm-gq-choices { display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0; }
.nm-gq-choice { border: 1px solid #cfd8dc; background: #fff; color: #455a64;
  border-radius: 5px; padding: 4px 10px; cursor: pointer; font-size: 12px; }
.nm-gq-choice.active { border-color: #1565c0; background: #e3f2fd; color: #0d47a1; }
.nm-gq-preview { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; min-height: 180px; }
.nm-gq-preview > div { min-width: 0; display: grid; grid-template-rows: auto 1fr; gap: 4px; }
.nm-gq-preview h3 { margin: 0; color: #607d8b; font-size: 12px; font-weight: 600; }
.nm-gq-preview pre { margin: 0; padding: 10px; min-height: 150px; max-height: 55vh;
  overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; border: 1px solid #dce3e8;
  border-radius: 5px; background: #f7f9fa; color: #333; font: 12px/1.55 'SFMono-Regular', Consolas, monospace; }
@media (max-width: 760px) { .nm-gq-preview { grid-template-columns: 1fr; } }
.nm-vim-search { position: fixed; top: 76px; right: 28px; z-index: 1200; display: flex;
                 align-items: center; gap: 4px; padding: 6px 8px; background: #fff;
                 border: 1px solid #cfd8dc; border-radius: 5px; box-shadow: 0 4px 18px rgba(0,0,0,.18); }
.nm-vim-search[hidden] { display: none !important; }
.nm-vim-search-input { width: 180px; padding: 3px 6px; border: 1px solid #cfd8dc; border-radius: 3px; font-size: 12px; }
.nm-vim-search button { border: 1px solid #cfd8dc; background: #fff; border-radius: 3px; cursor: pointer; padding: 2px 6px; }
/* 渲染视图命令行（: 打开）与首页树/结果光标（j/k 导航） */
.nm-cmd-line { display: flex; align-items: center; gap: 6px; position: fixed; left: 14px;
               bottom: 12px; z-index: 70; background: #1e2124; color: #e8e8e8;
               border: 1px solid #3a3f44; border-radius: 4px; padding: 5px 10px;
               font-family: 'SFMono-Regular', Consolas, monospace; font-size: 13px;
               box-shadow: 0 2px 10px rgba(0,0,0,.35); }
.nm-cmd-line[hidden] { display: none; }
.nm-cmd-line.nm-cmd-line-lift { bottom: 64px; }
.nm-cmd-line .nm-cmd-label { color: #88b6d6; font-weight: 600; }
.nm-cmd-line .nm-cmd-input { border: none; background: transparent; color: #e8e8e8;
                             outline: none; font: inherit; width: min(46vw, 420px); padding: 0; }
.nm-cmd-line .nm-cmd-msg { color: #e5a3a3; font-size: 12px; white-space: nowrap; }
.nm-tree-cursor { background: #dceafd !important; outline: 1px solid #4a90d9;
                  outline-offset: -1px; border-radius: 3px; }
.nm-note-dialog.nm-math-dialog { width: min(760px, calc(100vw - 32px)); }
.nm-math-mode { display: flex; align-items: center; gap: 14px; margin: 8px 0; font-size: 12px; color: #607d8b; }
.nm-math-mode select { margin-left: 4px; padding: 3px 6px; }
.nm-object-create-choices { display: flex; gap: 8px; margin: 12px 0 4px; flex-wrap: wrap; }
.nm-object-create { flex: 1; display: flex; flex-direction: column; gap: 3px; text-align: left;
                     padding: 10px 12px; border: 1px solid #cfd8dc; border-radius: 6px;
                     background: #fff; color: #37474f; cursor: pointer; }
.nm-object-create:hover { background: #e3f2fd; border-color: #90caf9; }
.nm-object-create strong { color: #1565c0; font-size: 13px; }
.nm-object-create span { color: #78909c; font-size: 11px; }
.nm-note-dialog.nm-mermaid-dialog { width: min(1440px, 98vw); height: min(84vh, 920px);
                                    max-height: calc(100vh - 8vh); display: flex; flex-direction: column; }
.nm-mermaid-overlay { padding-top: 4vh; }
.nm-mermaid-template { margin: 4px 0 6px; color: #607d8b; font-size: 12px; }
.nm-mermaid-template select { margin-left: 5px; padding: 3px 6px; }
.nm-mermaid-palette { margin: 2px 0 8px; padding: 5px 7px; background: #f7fafc;
                      border: 1px solid #e3ebef; border-radius: 5px; flex: 0 0 auto; }
.nm-mermaid-palette-tabs { display: flex; flex-wrap: wrap; gap: 3px; margin-bottom: 5px; }
.nm-mermaid-palette-tabs button { border: 1px solid transparent; background: transparent; color: #78909c;
                                   border-radius: 4px; padding: 2px 7px; cursor: pointer; font-size: 11px; }
.nm-mermaid-palette-tabs button:hover { background: #eef5f9; color: #1565c0; }
.nm-mermaid-palette-tabs button.active { background: #e3f2fd; color: #1565c0; border-color: #bbdefb; }
.nm-mermaid-palette-title { color: #90a4ae; font-size: 11px; align-self: center; margin-right: 3px; }
.nm-mermaid-palette-list { display: flex; flex-wrap: wrap; gap: 4px; max-height: 82px; overflow-y: auto; }
.nm-mermaid-properties { display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
                         margin-top: 5px; font-size: 11px; color: #607d8b; }
.nm-mermaid-property { display: inline-flex; align-items: center; gap: 4px; }
.nm-mermaid-property input[type=text] { width: 150px; padding: 2px 5px; border: 1px solid #cfd8dc;
                                        border-radius: 3px; font-size: 11px; }
.nm-mermaid-param-overlay { z-index: 1100; padding-top: 8vh; }
.nm-note-dialog.nm-mermaid-param-dialog { width: min(540px, calc(100vw - 32px)); max-height: 84vh; overflow-y: auto; }
.nm-mermaid-param-fields { display: grid; gap: 8px; margin-top: 10px; }
.nm-mermaid-param-field { display: grid; grid-template-columns: 130px minmax(0, 1fr); align-items: center;
                           gap: 8px; font-size: 12px; color: #607d8b; }
.nm-mermaid-param-field input, .nm-mermaid-param-field select { width: 100%; box-sizing: border-box;
                           padding: 5px 7px; border: 1px solid #cfd8dc; border-radius: 4px;
                           font-size: 12px; background: #fff; }
.nm-mermaid-param-preview-label { margin: 12px 0 4px; color: #78909c; font-size: 11px; }
.nm-mermaid-param-preview { margin: 0; padding: 8px 10px; background: #f5f7f8; border: 1px solid #e0e5e8;
                            border-radius: 4px; font-family: 'SFMono-Regular', Consolas, monospace;
                            font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
.nm-mermaid-param-diagram { min-height: 72px; max-height: 220px; overflow: auto; padding: 8px;
                            border: 1px solid #e3ebef; border-radius: 4px; background: #fff;
                            color: #90a4ae; font-size: 12px; }
.nm-mermaid-param-diagram svg { max-width: 100%; height: auto; }
.nm-mermaid-palette-list button { border: 1px solid #d5e2e7; background: #fff; color: #455a64;
                                   border-radius: 4px; padding: 3px 8px; cursor: pointer; font-size: 11px; }
.nm-mermaid-palette-list button:hover { background: #e3f2fd; border-color: #90caf9; color: #1565c0; }
.nm-mermaid-body { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 10px;
                    flex: 1 1 auto; min-height: 0; }
#nm-mermaid-input { width: 100%; height: 100%; box-sizing: border-box; resize: none;
                   font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', monospace;
                   font-size: 13px; line-height: 1.55; padding: 9px 10px; border: 1px solid #cfd8dc;
                   border-radius: 5px; background: #fbfcfd; }
#nm-mermaid-input:focus { outline: 2px solid #90caf9; border-color: #90caf9; }
.nm-mermaid-body .CodeMirror { height: 100%; border: 1px solid #cfd8dc; border-radius: 5px; font-size: 13px; }
.nm-mermaid-preview { border: 1px solid #e3ebef; border-radius: 5px; background: #fff;
                      padding: 10px; overflow: auto; min-height: 0; }
.nm-mermaid-preview svg { max-width: 100%; height: auto; }
@media (max-width: 760px) {
    .nm-note-dialog.nm-mermaid-dialog { width: calc(100vw - 24px); height: 92vh; }
    .nm-mermaid-overlay { padding-top: 2vh; }
    .nm-mermaid-body { grid-template-columns: 1fr; }
}
.nm-math-palette { margin: 4px 0 8px; padding: 6px 7px; background: #f7fafc;
                   border: 1px solid #e3ebef; border-radius: 5px; }
.nm-math-palette-tabs { display: flex; flex-wrap: wrap; gap: 3px; margin-bottom: 6px; }
.nm-math-palette-tabs button { border: 1px solid transparent; background: transparent; color: #78909c;
                                border-radius: 4px; padding: 2px 7px; cursor: pointer; font-size: 11px; }
.nm-math-palette-tabs button:hover { background: #eef5f9; color: #1565c0; }
.nm-math-palette-tabs button.active { background: #e3f2fd; color: #1565c0; border-color: #bbdefb; }
.nm-math-palette-list { display: flex; flex-wrap: wrap; gap: 4px; max-height: 104px; overflow-y: auto; }
.nm-math-symbol-btn { min-width: 38px; min-height: 34px; border: 1px solid #d5e2e7; background: #fff;
                      color: #37474f; border-radius: 4px; padding: 3px 7px; cursor: pointer;
                      display: inline-flex; align-items: center; justify-content: center; }
.nm-math-symbol-btn:hover { background: #e3f2fd; border-color: #90caf9; }
.nm-math-icon .katex { font-size: 1.05em; }
.nm-math-icon { display: inline-block; line-height: 1.15; }
.nm-math-format { color: #90a4ae; }
#nm-math-input { width: 100%; box-sizing: border-box; resize: vertical; min-height: 120px;
                 font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', monospace;
                 font-size: 13px; line-height: 1.55; padding: 9px 10px; border: 1px solid #cfd8dc;
                 border-radius: 5px; background: #fbfcfd; }
#nm-math-input:focus { outline: 2px solid #90caf9; border-color: #90caf9; }
.nm-math-preview { min-height: 64px; margin-top: 10px; padding: 14px; border: 1px solid #e3ebef;
                    border-radius: 5px; background: #fff; overflow-x: auto; color: #263238; }
.nm-vim-help-table { width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 13px; }
.nm-vim-help-table th, .nm-vim-help-table td { border-bottom: 1px solid #e8eef2;
                                                padding: 6px 8px; text-align: left; }
.nm-vim-help-table th { color: #607d8b; font-weight: 600; background: #f7fafc; }
.nm-vim-help-table code { white-space: nowrap; font-size: 12px; }
.nm-table-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                     margin: 4px 0 8px; color: #607d8b; font-size: 12px; }
.nm-table-toolbar label { display: inline-flex; align-items: center; gap: 4px; }
.nm-table-toolbar button { padding: 3px 8px; border: 1px solid #cfd8dc; border-radius: 4px;
                           background: #fff; color: #1565c0; cursor: pointer; font-size: 12px; }
.nm-table-toolbar button:hover { background: #e3f2fd; }
.nm-table-scroll { overflow: auto; max-height: 60vh; border: 1px solid #e0e6e9;
                   border-radius: 4px; padding: 8px; }
.nm-table-edit-grid { border-collapse: collapse; width: 100%; }
.nm-table-edit-grid td { border: 1px solid #dfe7eb; padding: 3px; vertical-align: middle; }
.nm-table-edit-grid, .nm-table-edit-grid input, .nm-table-edit-grid select,
.nm-table-edit-grid textarea {
    font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', monospace; }
.nm-table-edit-grid input[type=text], .nm-table-edit-grid textarea {
                                       width: 100%; min-width: 110px; box-sizing: border-box;
                                       border: 0; padding: 5px 6px; background: transparent;
                                       font-family: inherit; font-size: 13px; }
.nm-table-edit-grid textarea { display: block; line-height: 1.45; resize: vertical;
                               overflow-y: hidden; }
.nm-table-edit-grid input[type=text]:focus, .nm-table-edit-grid textarea:focus {
                                       outline: 2px solid #90caf9; background: #fff; }
.nm-table-edit-grid .nm-table-header-row input, .nm-table-edit-grid .nm-table-header-row textarea {
                                       font-weight: 600; background: #f5f9ff; }
.nm-table-edit-grid .nm-table-gutter { width: 30px; text-align: right; color: #aaa;
                                       font-size: 11px; padding-right: 5px; }
.nm-table-edit-grid .nm-table-row-actions, .nm-table-edit-grid .nm-table-col-actions td:not(.nm-table-gutter) {
    width: 26px; text-align: center; padding: 2px; }
.nm-table-del { border: 0; background: transparent; color: #b71c1c; cursor: pointer;
                font-size: 15px; line-height: 1; padding: 1px 4px; border-radius: 3px; }
.nm-table-del:hover { background: #ffebee; }
.nm-table-align-row select { width: 100%; font-size: 11px; padding: 2px; }
.nm-table-rich-wrap { overflow: auto; max-height: 60vh; border: 1px solid #e0e6e9;
                      border-radius: 4px; padding: 8px; background: #fff; }
.nm-table-rich-content { outline: none; }
.nm-table-rich-content table { border-collapse: collapse; width: 100%; table-layout: auto; }
.nm-table-rich-content th, .nm-table-rich-content td {
    border: 1px solid #dfe7eb; padding: 4px 6px; vertical-align: top; min-width: 70px;
    position: relative; }
.nm-table-rich-content th { background: #f5f9ff; font-weight: 600; }
.nm-table-rich-content p { margin: 0; white-space: pre-wrap; line-height: 1.45; }
.nm-table-rich-content td[data-nm-readonly="true"], .nm-table-rich-content th[data-nm-readonly="true"] {
    background: #f7f8fa; color: #607d8b; }
.nm-table-rich-content .selectedCell:after {
    content: ""; position: absolute; inset: 0; background: rgba(66, 133, 244, .14);
    pointer-events: none; }
.nm-table-rich-content .nm-table-selected-cell { outline: 2px solid #90caf9; }
.nm-table-toolbar .nm-table-align-group { display: inline-flex; gap: 2px; }

/* Reading state and "since last visit" */
.nm-reading-controls { display: flex; align-items: center; gap: 6px; }
.nm-reading-btn { padding: 3px 8px; border: 1px solid #bbdefb; border-radius: 4px;
                  background: #fff; color: #1565c0; cursor: pointer; font-size: 12px; }
.nm-reading-btn:hover { background: #e3f2fd; }
.nm-reading-btn.active { background: #e3f2fd; border-color: #64b5f6; }
.nm-reading-home { margin: 4px 0 24px; }
.nm-reading-panel { background: #fff; border: 1px solid #e5e5e5; border-radius: 8px;
                    padding: 12px 14px; box-shadow: 0 1px 2px rgba(0,0,0,.04); }
.nm-reading-heading { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap;
                      margin-bottom: 8px; }
.nm-reading-heading h2 { font-size: 16px; margin: 0; }
.nm-reading-stats { font-size: 11px; color: #888; }
.nm-reading-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
.nm-reading-card { min-width: 0; border-left: 2px solid #e3f2fd; padding-left: 9px; }
.nm-reading-card h3 { font-size: 12px; color: #607d8b; margin: 0 0 5px; }
.nm-reading-card ul { list-style: none; padding: 0; margin: 0; }
.nm-reading-card li { font-size: 12px; margin: 5px 0; overflow-wrap: anywhere; }
.nm-reading-card a { color: #0066cc; text-decoration: none; }
.nm-reading-card a:hover { text-decoration: underline; }
.nm-reading-date { color: #aaa; font-size: 10px; margin-left: 5px; white-space: nowrap; }
.nm-reading-empty { color: #aaa; font-size: 12px; margin: 4px 0; }

/* Saved search views + command palette */
/* 搜索结果头部的“保存视图” */
.nm-result-save { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 4px 0 6px; }
.nm-save-view-btn { font: inherit; font-size: 12px; padding: 2px 10px; border-radius: 10px;
    border: 1px solid #c5b3e0; background: #f3ecfa; color: #6a1b9a; cursor: pointer; }
.nm-save-view-btn:hover { background: #e9dcf7; }
.nm-result-save-hint { font-size: 11px; color: #9e9e9e; }
.nm-saved-views { margin: 10px 0 22px; }
.nm-saved-views-heading { display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.nm-saved-views-heading h2 { font-size: 15px; margin: 0; }
.nm-saved-views-hint { font-size: 11px; color: #999; }
.nm-saved-views-empty { font-size: 12px; color: #aaa; margin: 5px 0 0; }
.nm-saved-view-list { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 7px; }
.nm-saved-view { display: inline-flex; align-items: center; border: 1px solid #d6c6e8;
                 border-radius: 12px; background: #fff; overflow: hidden; }
.nm-saved-view a { color: #6a1b9a; text-decoration: none; font-size: 12px; padding: 3px 4px 3px 9px; }
.nm-saved-view a:hover { text-decoration: underline; }
.nm-saved-view-del { border: 0; background: transparent; color: #b39ddb; cursor: pointer;
                     font-size: 13px; line-height: 1; padding: 2px 7px 3px 3px; }
.nm-saved-view-del:hover { color: #8e24aa; }
body.nm-cmd-open { overflow: hidden; }
.nm-cmd-overlay { position: fixed; inset: 0; z-index: 1000; background: rgba(20, 20, 30, .42);
                  display: flex; align-items: flex-start; justify-content: center; padding-top: 12vh; }
.nm-cmd-overlay[hidden] { display: none !important; }
.nm-cmd-dialog { width: min(620px, calc(100vw - 32px)); max-height: 70vh; background: #fff;
                 border-radius: 10px; box-shadow: 0 18px 60px rgba(0,0,0,.28); overflow: hidden; }
#nm-cmd-input { width: 100%; border: 0; border-bottom: 1px solid #eee; padding: 14px 16px;
                font-size: 15px; outline: none; box-sizing: border-box; }
.nm-cmd-list { max-height: 52vh; overflow-y: auto; padding: 4px 0; }
.nm-cmd-item { padding: 8px 16px; cursor: pointer; border-left: 3px solid transparent; }
.nm-cmd-item.selected { background: #f3e5f5; border-left-color: #8e24aa; }
.nm-cmd-title { font-size: 13px; color: #263238; overflow-wrap: anywhere; }
.nm-cmd-detail { font-size: 11px; color: #999; margin-top: 1px; overflow-wrap: anywhere; }
.nm-cmd-empty { padding: 18px 16px; color: #999; font-size: 13px; }
.nm-cmd-hint { border-top: 1px solid #eee; padding: 7px 16px; color: #aaa; font-size: 11px; }
.nm-help-overlay { position: fixed; inset: 0; z-index: 1000; background: rgba(20, 20, 30, .42);
                   display: flex; align-items: flex-start; justify-content: center; padding-top: 16vh; }
.nm-help-overlay[hidden] { display: none !important; }
.nm-help-dialog { width: min(460px, calc(100vw - 32px)); background: #fff; border-radius: 10px;
                  box-shadow: 0 18px 60px rgba(0,0,0,.28); padding: 14px 18px 16px; box-sizing: border-box; }
.nm-help-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.nm-help-head h2 { font-size: 16px; margin: 0; }
.nm-help-close { border: 0; background: transparent; color: #999; font-size: 20px; line-height: 1;
                 cursor: pointer; padding: 0 2px; }
.nm-help-close:hover { color: #333; }
.nm-help-list { margin: 12px 0 10px; }
.nm-help-list > div { display: flex; align-items: baseline; gap: 12px; margin: 7px 0; }
.nm-help-list dt { flex: 0 0 92px; text-align: right; }
.nm-help-list dd { margin: 0; color: #555; font-size: 12px; }
.nm-help-list kbd { border: 1px solid #ccc; border-bottom-width: 2px; border-radius: 3px;
                    background: #fafafa; color: #555; padding: 1px 5px; font-family: monospace;
                    font-size: 11px; white-space: nowrap; }
.nm-help-note { color: #888; font-size: 11px; line-height: 1.6; margin: 10px 0 0; }
body.nm-note-open { overflow: hidden; }
.nm-annotated-media { position: relative; display: inline-block; max-width: 100%; line-height: 0; }
.nm-drawio { position: relative; max-width: 100%; margin: 8px 0; line-height: 1.4; }
.nm-drawio-placeholder { color: #90a4ae; font-size: 12px; padding: 6px 10px; border: 1px dashed #cfd8dc; border-radius: 4px; }
.nm-drawio.nm-drawio-error .nm-drawio-placeholder { color: #c62828; border-color: #ef9a9a; }
.nm-drawio .mxgraph { max-width: 100%; }
.nm-annotated-media > img { display: block; max-width: 100%; height: auto; }
.nm-annotation-layer { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none;
                       overflow: visible; }
.nm-image-actions { position: absolute; right: 8px; bottom: 8px; z-index: 2; display: flex;
                    flex-wrap: wrap; justify-content: flex-end; gap: 4px; opacity: 0;
                    max-width: calc(100% - 16px); }
.nm-annotated-media:hover .nm-image-actions, .nm-image-actions:focus-within { opacity: 1; }
.nm-drawio:hover .nm-image-actions, .nm-drawio .nm-image-actions:focus-within { opacity: 1; }
.nm-image-edit-status { font-size: 11px; color: #2e7d32; background: rgba(255,255,255,.92); border-radius: 4px; padding: 3px 6px; line-height: 1.4; }
.nm-annotate-btn { position: static; z-index: 2;
                   border: 1px solid #bbdefb; background: rgba(255,255,255,.92); color: #1565c0;
                   border-radius: 4px; padding: 3px 8px; font-size: 11px; cursor: pointer; }
@media (hover: none) { .nm-image-actions { opacity: 1; } }
.nm-zoom-overlay { position: fixed; inset: 0; z-index: 1100; background: rgba(20,20,30,.5);
                   display: flex; align-items: center; justify-content: center; padding: 16px;
                   box-sizing: border-box; }
.nm-zoom-dialog { background: #fff; border-radius: 8px; box-shadow: 0 18px 60px rgba(0,0,0,.35);
                  width: min(720px, 96vw); max-height: 94vh; overflow: auto; padding: 12px 14px;
                  box-sizing: border-box; }
.nm-zoom-head { display: flex; align-items: center; justify-content: space-between; }
.nm-zoom-head h2 { font-size: 16px; margin: 0; }
.nm-zoom-close { border: 0; background: transparent; color: #999; font-size: 20px; cursor: pointer; }
.nm-zoom-controls { display: flex; align-items: center; gap: 8px; margin: 10px 0; font-size: 12px; color: #607d8b; }
.nm-zoom-controls input { flex: 1; }
.nm-zoom-value { font-family: monospace; min-width: 55px; text-align: right; }
.nm-zoom-apply { border: 1px solid #2e7d32; background: #2e7d32; color: #fff; border-radius: 4px;
                 padding: 4px 9px; font-size: 12px; cursor: pointer; }
.nm-zoom-apply:disabled { opacity: .55; cursor: wait; }
.nm-zoom-apply-status { min-height: 17px; color: #c62828; font-size: 11px; margin-top: 4px; }
.nm-zoom-stage { background: #f5f5f5; overflow: auto; padding: 10px; text-align: left;
                     cursor: grab; user-select: none; flex: 1; min-height: 240px; }
.nm-zoom-stage.nm-zoom-dragging { cursor: grabbing; }
.nm-zoom-stage-inner { display: inline-block; vertical-align: top; }
.nm-zoom-image { display: block; width: 100%; max-width: none; height: auto; }
.nm-zoom-svg svg { display: block; max-width: none; height: auto; }
.nm-zoom-figure { display: flex; flex-direction: column; width: calc(100vw - 32px); height: calc(100vh - 32px);
                     max-height: none; overflow: hidden; }
.nm-zoom-figure .nm-zoom-head, .nm-zoom-figure .nm-zoom-controls, .nm-zoom-figure .nm-zoom-apply-status { flex: none; }
.nm-zoom-stage { flex: 1 1 auto; height: auto; min-height: 240px; }
.nm-zoom-figure .nm-zoom-controls { flex-wrap: wrap; }
.nm-zoom-figure .nm-zoom-controls button { border: 1px solid #cfd8dc; background: #fff; border-radius: 4px;
                     padding: 3px 8px; font-size: 11px; cursor: pointer; color: #37474f; }
.nm-zoom-figure .nm-zoom-controls button.nm-zoom-apply { border-color: #2e7d32; background: #2e7d32; color: #fff; }
.nm-zoom-figure .nm-zoom-controls button.nm-zoom-apply:disabled { opacity: .55; cursor: wait; }
.nm-zoom-figure .nm-zoom-note { flex: none; }
#nm-panel-render pre.mermaid[data-nm-zoom-actions] { position: relative; }
#nm-panel-render pre.mermaid:hover .nm-image-actions, #nm-panel-render pre.mermaid .nm-image-actions:focus-within { opacity: 1; }
.nm-zoom-code { display: grid; grid-template-columns: 48px 1fr auto; align-items: center; gap: 6px;
                margin-top: 8px; font-size: 11px; color: #607d8b; }
.nm-zoom-code pre { background: #f5f7f8; border: 1px solid #e0e5e8; border-radius: 4px;
                    padding: 5px 7px; margin: 0; overflow-x: auto; font-size: 11px; color: #37474f; }
.nm-zoom-copy { border: 1px solid #cfd8dc; background: #fff; border-radius: 4px; padding: 3px 7px;
                font-size: 11px; cursor: pointer; }
.nm-zoom-note { color: #90a4ae; font-size: 11px; line-height: 1.5; margin: 8px 0 0; }
.nm-annotate-overlay { position: fixed; inset: 0; z-index: 1100; background: rgba(20,20,30,.5);
                       display: flex; align-items: center; justify-content: center; padding: 16px;
                       box-sizing: border-box; }
.nm-annotate-dialog { background: #fff; border-radius: 8px; box-shadow: 0 18px 60px rgba(0,0,0,.35);
                      width: min(1100px, 96vw); max-height: 94vh; padding: 10px 12px; box-sizing: border-box;
                      display: flex; flex-direction: column; gap: 8px; }
.nm-annotate-head { display: flex; align-items: center; gap: 10px; }
.nm-annotate-head h2 { font-size: 16px; margin: 0; }
.nm-annotate-status { color: #c62828; font-size: 12px; flex: 1; }
.nm-annotate-close { border: 0; background: transparent; color: #999; font-size: 20px; cursor: pointer; }
.nm-annotate-toolbar { display: flex; align-items: center; gap: 6px; flex-wrap: wrap;
                       min-height: 32px; row-gap: 6px; }
.nm-annotate-tool, .nm-annotate-action { border: 1px solid #cfd8dc; background: #fff; color: #455a64;
                  border-radius: 4px; padding: 3px 8px; font-size: 12px; cursor: pointer;
                  white-space: nowrap; flex: 0 0 auto; }
.nm-annotate-tool.active { background: #e3f2fd; border-color: #64b5f6; color: #1565c0; }
.nm-annotate-action:hover, .nm-annotate-tool:hover { background: #f5f5f5; }
.nm-annotate-color { width: 28px; height: 24px; padding: 0; border: 1px solid #cfd8dc; background: #fff; }
.nm-annotate-width { border: 1px solid #cfd8dc; border-radius: 4px; padding: 2px 4px; font-size: 12px; }
.nm-annotate-check { display: inline-flex; align-items: center; gap: 2px; font-size: 12px; color: #455a64;
                     white-space: nowrap; }
.nm-annotate-opacity { width: 70px; }
.nm-annotate-opacity-wrap { display: inline-flex; align-items: center; gap: 3px; white-space: nowrap; }
.nm-annotate-action-group { display: inline-flex; align-items: center; gap: 6px;
                            margin-left: auto; flex: 0 0 auto; }
.nm-annotate-action-group .nm-annotate-action { position: relative; }
.nm-annotate-action-group .nm-annotate-action[data-tip]:hover::after {
    content: attr(data-tip); position: absolute; right: 0; top: calc(100% + 6px);
    z-index: 80; padding: 4px 7px; border-radius: 4px; background: #263238; color: #fff;
    font-size: 11px; line-height: 1.3; white-space: nowrap; pointer-events: none;
    box-shadow: 0 3px 10px rgba(0, 0, 0, .22);
}
.nm-canvas-size-fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;
                           margin: 12px 0 8px; font-size: 12px; color: #607d8b; }
.nm-canvas-size-fields label { display: flex; flex-direction: column; gap: 4px; }
.nm-canvas-size-fields input { width: 100%; box-sizing: border-box; padding: 6px 8px;
                               border: 1px solid #cfd8dc; border-radius: 4px; font-size: 13px; }
.nm-canvas-size-lock { margin: 6px 0; }
.nm-canvas-size-status { min-height: 17px; color: #c62828; font-size: 11px; }
.nm-class-dialog { width: min(560px, 96vw); }
.nm-edit-choice-dialog { width: min(520px, 96vw); }
.nm-close-choice-overlay { z-index: 1300; }
.nm-close-choice-dialog { width: min(460px, 96vw); }
.nm-class-fields { display: grid; gap: 8px; margin: 10px 0; }
.nm-class-field { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #607d8b; }
.nm-class-field input, .nm-class-field textarea { width: 100%; box-sizing: border-box; padding: 6px 8px;
    border: 1px solid #cfd8dc; border-radius: 4px; font-size: 13px; font-family: inherit; }
.nm-class-field textarea { resize: vertical; min-height: 58px; }
.nm-canvas-size-apply { border-color: #1565c0; background: #1565c0; color: #fff; }
.nm-image-delete-dialog { width: min(520px, 96vw); }
.nm-image-delete-status { min-height: 17px; color: #c62828; font-size: 11px; margin-top: 6px; }
.nm-annotate-key { display: inline-block; margin-left: 3px; padding: 0 3px;
                   border: 1px solid #cfd8dc; border-radius: 3px; background: #f5f7f8;
                   color: #78909c; font-family: monospace; font-size: 10px; line-height: 14px; }
.nm-annotate-actions button { white-space: nowrap; }
.nm-annotate-opacity-value { font-size: 11px; color: #607d8b; min-width: 34px; display: inline-block; }
.nm-annotate-info { flex: 0 0 170px; margin-left: auto; color: #607d8b; font-size: 12px;
                    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.nm-annotate-stage { position: relative; min-height: 120px; overflow: auto; background: #f5f5f5;
                     text-align: center; }
.nm-annotate-canvas { position: relative; display: inline-block; max-width: 100%; line-height: 0; }
.nm-annotate-image { display: block; max-width: 100%; max-height: 68vh; user-select: none;
                     -webkit-user-drag: none; }
.nm-annotate-svg { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none;
                   cursor: default; overflow: visible; pointer-events: all; }
.nm-inline-text-editor { position: absolute; z-index: 30; box-sizing: border-box; margin: 0;
                         padding: 2px 4px; border: 1px solid #1565c0; border-radius: 3px;
                         background: #fff; color: #111; font-family: sans-serif; line-height: 1.2;
                         outline: none; resize: none; overflow: hidden; white-space: pre-wrap;
                         box-shadow: 0 2px 8px rgba(0, 0, 0, .18); }
.nm-annotate-actions { display: flex; justify-content: flex-end; gap: 8px; }
.nm-annotate-save { border: 1px solid #1565c0; background: #1565c0; color: #fff; border-radius: 4px;
                    padding: 5px 12px; cursor: pointer; }
.nm-annotate-cancel { border: 1px solid #cfd8dc; background: #fff; border-radius: 4px; padding: 5px 12px;
                      cursor: pointer; }
.nm-annotate-export-btn { border: 1px solid #2e7d32; background: #2e7d32; color: #fff;
                          border-radius: 4px; padding: 5px 12px; cursor: pointer; }
.nm-annotate-export-btn:disabled { opacity: .55; cursor: wait; }
.nm-annotate-export-btn:disabled { opacity: .55; cursor: wait; }
.nm-annotate-dialog.nm-diagram-dialog { width: min(1400px, 96vw); height: min(92vh, 920px);
    max-height: 94vh; }
.nm-diagram-head-actions { display: flex; align-items: center; gap: 6px; flex: 0 0 auto; }
.nm-annotate-head .nm-annotate-close.nm-annotate-cancel { border: 0; background: transparent;
    padding: 0 2px; color: #999; }
.nm-diagram-workspace { flex: 1 1 auto; min-height: 0; display: grid;
    grid-template-columns: 52px minmax(0, 1fr) 230px; gap: 8px; }
.nm-diagram-object-tools, .nm-diagram-property-tools { min-height: 0; overflow: auto;
    border: 1px solid #e0e0e0; border-radius: 6px; background: #fafafa; padding: 6px; }
.nm-diagram-center { min-width: 0; min-height: 0; display: flex; flex-direction: column; gap: 6px; }
.nm-diagram-edit-tools { flex: 0 0 auto; min-height: 34px; }
.nm-diagram-center .nm-annotate-stage { flex: 1 1 auto; min-height: 0; }
.nm-diagram-object-toolbar { flex-direction: column; align-items: center; gap: 4px; min-height: 0; }
.nm-diagram-object-toolbar .nm-annotate-tool { width: 34px; height: 32px; padding: 4px;
    display: inline-flex; align-items: center; justify-content: center; }
.nm-diagram-property-toolbar { flex-direction: column; align-items: stretch; gap: 6px; min-height: 0; }
.nm-diagram-property-toolbar .nm-annotate-info { flex: 0 0 auto; margin-left: 0; width: 100%; }
.nm-prop-row { display: flex; align-items: center; gap: 6px; min-width: 0; }
.nm-prop-label { flex: 0 0 62px; text-align: right; font-size: 11px; color: #78909c; white-space: nowrap; }
.nm-prop-row .nm-annotate-width, .nm-prop-row .nm-prop-text,
.nm-prop-row .nm-annotate-opacity-wrap { flex: 1 1 auto; min-width: 0; }
.nm-prop-row .nm-annotate-color { flex: 0 0 auto; }
.nm-prop-row .nm-annotate-check { justify-content: flex-start; }
.nm-prop-text { box-sizing: border-box; width: 100%; border: 1px solid #cfd8dc; border-radius: 4px;
                padding: 4px 6px; font-size: 12px; font-family: inherit; resize: vertical; min-height: 42px; }
.nm-selection-name { position: fixed; z-index: 1050; pointer-events: none; max-width: min(360px, 80vw);
                     overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                     background: rgba(21,101,192,.94); color: #fff; border-radius: 4px;
                     padding: 2px 7px; font-size: 11px; line-height: 1.5; box-shadow: 0 2px 8px rgba(0,0,0,.18); }
.nm-diagram-edit-toolbar { flex-direction: row; flex-wrap: wrap; align-items: center;
    gap: 4px; min-height: 32px; }
.nm-diagram-edit-toolbar .nm-annotate-action { padding: 3px 7px; }
.nm-annotate-export { z-index: 1300; }
.nm-annotate-export-path { color: #37474f; font-family: monospace; font-size: 12px;
                           overflow-wrap: anywhere; margin: 4px 0; }
.nm-export-desc { color: #455a64; font-size: 13px; line-height: 1.6; margin: 6px 0; }
.nm-export-warning { color: #b26a00; background: #fff8e1; border: 1px solid #ffe0a3;
                     border-radius: 4px; padding: 6px 8px; font-size: 12px; line-height: 1.5; }
.nm-export-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; margin-top: 4px; }
.nm-export-delete { border: 1px solid #c62828; background: #c62828; color: #fff;
                    border-radius: 4px; padding: 5px 12px; cursor: pointer; }
.nm-export-delete:disabled, .nm-export-actions button:disabled { opacity: .55; cursor: wait; }
.nm-note-overlay { position: fixed; inset: 0; z-index: 1000; background: rgba(20, 20, 30, .42);
                   display: flex; align-items: flex-start; justify-content: center; padding-top: 14vh; }
.nm-note-overlay[hidden] { display: none !important; }
.nm-note-dialog { width: min(480px, calc(100vw - 32px)); background: #fff; border-radius: 10px;
                  box-shadow: 0 18px 60px rgba(0,0,0,.28); padding: 16px 18px; box-sizing: border-box; }
.nm-note-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.nm-note-head h2 { font-size: 16px; margin: 0; }
.nm-note-close { border: 0; background: transparent; color: #999; font-size: 20px; line-height: 1;
                 cursor: pointer; padding: 0 2px; }
.nm-note-close:hover { color: #333; }
.nm-note-field { margin-top: 12px; }
.nm-note-field label { display: block; color: #607d8b; font-size: 11px; margin-bottom: 4px; }
.nm-note-dir { font-family: monospace; font-size: 12px; color: #455a64; background: #f5f7f8;
               border: 1px solid #e0e5e8; border-radius: 4px; padding: 6px 8px; overflow-wrap: anywhere; }
.nm-note-field input, .nm-note-field select { width: 100%; box-sizing: border-box; padding: 7px 9px;
               border: 1px solid #cfd8dc; border-radius: 4px; font-size: 13px; outline: none; background: #fff; }
.nm-note-field input:focus, .nm-note-field select:focus { border-color: #1565c0; }
.nm-note-error { color: #c62828; background: #ffebee; border-radius: 4px; padding: 5px 8px;
                 font-size: 12px; margin-top: 10px; }
.nm-note-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.nm-note-actions button { border-radius: 4px; padding: 5px 12px; font-size: 12px; cursor: pointer; }
.nm-note-cancel { border: 1px solid #cfd8dc; background: #fff; color: #555; }
.nm-note-primary { border: 1px solid #1565c0; background: #1565c0; color: #fff; }
.nm-note-primary:disabled { opacity: .55; cursor: default; }
.nm-note-danger { border: 1px solid #c62828; background: #c62828; color: #fff; }
.nm-note-danger:disabled { opacity: .55; cursor: default; }
.nm-note-file { font-size: 13px; color: #263238; margin-top: 8px; overflow-wrap: anywhere; }
.nm-import-hint { color: #78909c; font-size: 11px; line-height: 1.55; margin: 8px 0 0; }
.nm-reference-dialog { width: min(720px, calc(100vw - 32px)); max-height: 88vh; overflow-y: auto; }
.nm-reference-dialog .nm-note-actions { position: sticky; bottom: 0; background: #fff;
                                        padding-top: 8px; padding-bottom: 2px; z-index: 1; }
.nm-reference-filters { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
.nm-reference-filters select, .nm-reference-filters input { border: 1px solid #cfd8dc; border-radius: 4px;
                                                          padding: 5px 7px; font-size: 12px; }
.nm-reference-filters select { min-width: 150px; }
.nm-reference-filters input { flex: 1; min-width: 160px; }
.nm-reference-list { max-height: 330px; overflow-y: auto; border: 1px solid #eceff1; border-radius: 5px;
                     margin-top: 8px; }
.nm-import-hint code { background: #eceff1; padding: 0 3px; border-radius: 2px; }
.nm-ref-choice-list { display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
.nm-ref-choice-btn { text-align: left; border: 1px solid #cfd8dc; background: #fafafa; color: #37474f;
                     border-radius: 4px; padding: 7px 9px; font-family: monospace; font-size: 12px;
                     cursor: pointer; overflow-wrap: anywhere; }
.nm-ref-choice-btn:hover { background: #e3f2fd; border-color: #90caf9; }
#nm-import-file { padding: 4px 0; border: 0; background: transparent; font-size: 12px; }
.nm-note-impact { font-size: 12px; color: #555; background: #f7f9fa; border: 1px solid #eceff1;
                  border-radius: 5px; padding: 8px 10px; margin-top: 10px; line-height: 1.6; }
.nm-note-impact-main { margin-top: 3px; color: #37474f; }
.nm-note-impact-list { color: #78909c; font-size: 11px; padding-left: 8px; margin-top: 2px;
                       overflow-wrap: anywhere; }
.nm-note-warning { font-size: 11px; color: #8d6e63; background: #fff8e1; border-radius: 4px;
                   padding: 6px 8px; margin-top: 10px; line-height: 1.55; }
.nm-note-warning code { background: #fff3cd; padding: 0 3px; border-radius: 2px; }
.nm-note-asset-choice { display: block; font-size: 12px; color: #37474f; background: #f5f9ff;
                        border: 1px solid #e1ecf8; border-radius: 4px; padding: 6px 8px;
                        margin-top: 9px; cursor: pointer; }
.nm-note-asset-choice input { vertical-align: middle; margin: 0 4px 0 0; }
.nm-trash-list { margin-top: 10px; max-height: 330px; overflow-y: auto; border: 1px solid #eceff1;
                 border-radius: 5px; }
.nm-trash-empty { padding: 18px 12px; color: #999; font-size: 12px; text-align: center; }
.nm-trash-item { display: flex; align-items: center; gap: 10px; padding: 8px 10px;
                 border-bottom: 1px solid #f0f0f0; }
.nm-trash-item:last-child { border-bottom: 0; }
.nm-trash-main { min-width: 0; flex: 1; }
.nm-trash-title { font-size: 13px; color: #263238; overflow-wrap: anywhere; }
.nm-trash-path { font-size: 10px; color: #90a4ae; font-family: monospace; overflow-wrap: anywhere; }
.nm-trash-meta { font-size: 10px; color: #aaa; margin-top: 2px; }
.nm-trash-restore { border: 1px solid #a5d6a7; background: #e8f5e9; color: #2e7d32;
                    border-radius: 4px; padding: 3px 9px; font-size: 11px; cursor: pointer; }
.nm-trash-restore:hover { background: #c8e6c9; }
.nm-trash-restore:disabled { opacity: .55; cursor: default; }
.nm-assets-dialog { width: min(620px, calc(100vw - 32px)); }
.nm-assets-summary { font-size: 12px; color: #607d8b; margin-top: 8px; }
.nm-assets-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 10px;
                      margin: 9px 0; flex-wrap: wrap; }
.nm-assets-all { font-size: 12px; color: #455a64; cursor: pointer; }
.nm-assets-all input { vertical-align: middle; margin: 0 4px 0 0; }
#nm-assets-trash, .nm-assets-insert { padding: 4px 9px; border-radius: 4px; font-size: 11px; }
.nm-assets-insert { border: 1px solid #90caf9; background: #e3f2fd; color: #1565c0; cursor: pointer; }
.nm-assets-insert:disabled { opacity: .5; cursor: default; }
.nm-assets-status { min-height: 17px; margin-top: 7px; color: #2e7d32; font-size: 11px; }
.nm-assets-list { max-height: 300px; overflow-y: auto; border: 1px solid #eceff1; border-radius: 5px; }
.nm-assets-empty { padding: 16px 12px; color: #999; font-size: 12px; text-align: center; }
.nm-asset-item { display: flex; align-items: center; gap: 9px; padding: 7px 9px;
                 border-bottom: 1px solid #f2f2f2; cursor: pointer; }
.nm-asset-item:last-child { border-bottom: 0; }
.nm-asset-item:hover { background: #fafafa; }
.nm-asset-item input { flex: 0 0 auto; }
.nm-asset-item img { width: 38px; height: 38px; object-fit: cover; border-radius: 3px;
                     border: 1px solid #eee; background: #fafafa; flex: 0 0 auto; }
.nm-asset-main { min-width: 0; flex: 1; }
.nm-asset-path { font-size: 11px; color: #455a64; font-family: monospace; overflow-wrap: anywhere; }
.nm-asset-size { font-size: 10px; color: #aaa; margin-top: 1px; }
.nm-assets-missing { margin-top: 8px; }
.nm-assets-missing-title { font-size: 11px; color: #b71c1c; margin-bottom: 2px; }
.nm-asset-missing { font-size: 10px; color: #c62828; font-family: monospace; overflow-wrap: anywhere; }
@media (max-width: 600px) {
    .nm-note-overlay { padding-top: 7vh; }
}
@media (max-width: 600px) {
    .nm-cmd-overlay { padding-top: 6vh; }
    .nm-cmd-dialog { max-height: 80vh; }
}
@media (max-width: 900px) {
    .nm-reading-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
    .nm-reading-grid { grid-template-columns: 1fr; }
}
@media (max-width: 1100px) {
    .nm-related-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 800px) {
    .nm-related-grid { grid-template-columns: 1fr; }
}

/* Directory graph overview */
.nm-dir-hint { color: #888; font-size: 12px; margin: -4px 0 10px; }
.nm-dir-graph-wrap { overflow: auto; max-height: 80vh; background: #fff;
                     border: 1px solid #e5e5e5; border-radius: 8px; padding: 8px; }
.nm-dir-graph { display: block; width: 100%; height: auto; margin: 0 auto; }
.nm-dir-nav { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
              margin: 4px 0; color: #777; font-size: 12px; }
.nm-dir-nav button { padding: 2px 8px; border: 1px solid #bbdefb; border-radius: 4px;
                     background: #fff; color: #1565c0; cursor: pointer; font-size: 12px; }
.nm-dir-nav button:hover:not(:disabled) { background: #e3f2fd; }
.nm-dir-nav button:disabled { opacity: .45; cursor: default; }
#nm-dir-breadcrumb { margin-left: 4px; }
.nm-crumb { border: 0; background: none; color: #1565c0; cursor: pointer;
            font: inherit; padding: 0; }
button.nm-crumb:hover { text-decoration: underline; }
.nm-crumb-sep { color: #bbb; }
.nm-dir-graph-tools { display: flex; align-items: center; gap: 8px; flex-wrap: wrap;
                      margin: 4px 0 8px; color: #777; font-size: 12px; }
.nm-dir-graph-tools input[type=range] { width: 130px; }
.nm-dir-graph-tools button { padding: 2px 8px; border: 1px solid #bbdefb; border-radius: 4px;
                             background: #fff; color: #1565c0; cursor: pointer; font-size: 12px; }
.nm-dir-graph-tools button:hover { background: #e3f2fd; }
.nm-g-edge { fill: none; stroke: #cfd8dc; stroke-width: 1.4; }
.nm-g-node circle { transition: filter .12s; }
.nm-g-node:hover circle { filter: brightness(.95); }
a.nm-g-node { cursor: pointer; }
@media (max-width: 700px) {
    .nm-overview-columns { grid-template-columns: 1fr; }
}
/* 分屏/保存后的渲染面板浮动提示：让用户在看渲染结果时也能注意到后台状态。 */
.nm-render-notice {
    position: fixed; z-index: 4200; display: none; align-items: center; gap: 8px;
    max-width: min(440px, 82vw); padding: 8px 12px; border-radius: 8px;
    background: rgba(255, 255, 255, .96); color: #37474f; font-size: 12px; line-height: 1.5;
    border: 1px solid #cfd8dc; box-shadow: 0 6px 20px rgba(0, 0, 0, .16);
    pointer-events: none; transition: opacity .18s ease;
}
.nm-render-notice.show { display: flex; }
.nm-render-notice.error { color: #b71c1c; border-color: #ef9a9a; background: rgba(255, 235, 238, .97); }
.nm-render-notice .nm-spinner {
    width: 13px; height: 13px; flex: 0 0 auto; border-radius: 50%;
    border: 2px solid #bbdefb; border-top-color: #1565c0;
    animation: nm-render-notice-spin .8s linear infinite;
}
.nm-render-notice.error .nm-spinner { display: none; }
@keyframes nm-render-notice-spin { to { transform: rotate(360deg); } }
"""

_DEFAULT_JS = """\
__NM_CLIENT_BOOTSTRAP__
/* Reveal a directory node in the sidebar tree from the overview graph. */
window.nmRevealSidebarDir = function(id) {
    var el = document.getElementById(id);
    if (!el) return false;
    var node = el;
    while (node && node !== document.body) {
        if (node.tagName === 'DETAILS') node.open = true;
        node = node.parentElement;
    }
    var tocBtn = document.getElementById('nm-sidebar-view-toc');
    if (tocBtn) tocBtn.click();
    var summary = el.querySelector('summary');
    if (summary) {
        summary.classList.remove('nm-tree-highlight');
        void summary.offsetWidth;
        summary.classList.add('nm-tree-highlight');
        setTimeout(function() { summary.classList.remove('nm-tree-highlight'); }, 1800);
        summary.scrollIntoView({block: 'center'});
    } else {
        el.scrollIntoView({block: 'center'});
    }
    return false;
};

/* NoteManager sidebar search */
(function() {
    (function removeLegacyFulltextUI() {
        var g = document.getElementById('nm-search-grep');
        if (g) {
            var lb = g.closest('.nm-search-grep-label') || g.closest('label');
            if (lb) lb.remove();
            else g.remove();
        }
        var prog = document.getElementById('nm-grep-progress');
        if (prog) prog.remove();
        var oldRow = document.querySelector('.nm-search-row');
        var inp = document.getElementById('nm-search');
        if (oldRow && inp && oldRow.contains(inp)) {
            var par = oldRow.parentNode;
            var btn = oldRow.querySelector('.nm-search-help');
            par.insertBefore(inp, oldRow);
            if (btn) par.insertBefore(btn, oldRow);
            oldRow.remove();
        } else if (oldRow) {
            oldRow.remove();
        }
    })();

    var searchInput = document.getElementById('nm-search');
    if (!searchInput) return;

    var sidebarToc = document.getElementById('nm-sidebar-toc');
    /* 目录内容会在保存后局部换新（innerHTML），所以平滑滚动用事件委托，
       不能在加载时逐个 anchor 绑监听。 */
    document.addEventListener('click', function(event) {
        var a = event.target.closest && event.target.closest('.nm-sidebar-toc a');
        if (!a || event.defaultPrevented) return;
        var href = a.getAttribute('href') || '';
        if (href.charAt(0) !== '#') return;
        var target = document.getElementById(href.slice(1));
        if (!target) return;
        event.preventDefault();
        target.scrollIntoView({behavior: 'smooth', block: 'start'});
    }, false);
    var sidebarResults = document.getElementById('nm-sidebar-search-results');
    var sidebarViewTocBtn = document.getElementById('nm-sidebar-view-toc');
    var sidebarViewResultsBtn = document.getElementById('nm-sidebar-view-results');
    var SIDEBAR_VIEW_KEY = 'nm-sidebar-view';
    var storedSidebarView = null;
    try {
        var sv = sessionStorage.getItem(SIDEBAR_VIEW_KEY);
        if (sv === 'results' || sv === 'toc') {
            storedSidebarView = sv;
        }
    } catch (e) {}
    var savedSidebarView = storedSidebarView || 'toc';

    var searchData = null;
    var searchDataPrefix = null;
    var debounceTimer = null;

    var prefix = window.NM_PREFIX || '';
    function _st(key, params, fallback) {
        return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
    }

    var TYPE_LABELS = {
        chapter: '章节',
        label: '标签',
        index: '索引',
        dtag: '标记',
        grep: '全文',
        dgrep: '目录全文',
        fname: '文件名',
        fn: '文件/目录',
        dir: '目录'
    };
    var TYPE_KEYS = {
        chapter: 'renderer.search.cat.chapter',
        label: 'renderer.search.cat.label',
        index: 'renderer.search.cat.index',
        dtag: 'renderer.search.cat.dtag',
        grep: 'renderer.search.cat.grep',
        dgrep: 'renderer.search.cat.dgrep',
        fname: 'renderer.search.cat.fname',
        fn: 'renderer.search.cat.fn',
        dir: 'renderer.search.cat.dir'
    };

    function escapeHtml(s) {
        if (!s) return '';
        return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    }

    function escAttr(s) {
        return String(s).replace(/&/g,'&amp;').replace(/"/g,'&quot;');
    }

    function showIndexLoadError(err) {
        console.error(err || 'search index load failed');
        setSidebarView('results');
        if (sidebarResults) {
            sidebarResults.innerHTML = '<div class="nm-no-results">' +
                escapeHtml(_st('renderer.search.index_err', null, '无法加载搜索索引（请确认已构建并执行 nmr rebuild）')) +
                '</div>';
        }
    }

    function setSidebarView(view, remember) {
        if (remember) {
            savedSidebarView = view === 'results' ? 'results' : 'toc';
            try { sessionStorage.setItem(SIDEBAR_VIEW_KEY, savedSidebarView); } catch (e) {}
        }
        if (view === 'results') {
            if (sidebarToc) sidebarToc.style.display = 'none';
            if (sidebarResults) sidebarResults.style.display = 'block';
            if (sidebarViewResultsBtn) sidebarViewResultsBtn.classList.add('active');
            if (sidebarViewTocBtn) sidebarViewTocBtn.classList.remove('active');
        } else {
            if (sidebarToc) sidebarToc.style.display = '';
            if (sidebarResults) sidebarResults.style.display = 'none';
            if (sidebarViewResultsBtn) sidebarViewResultsBtn.classList.remove('active');
            if (sidebarViewTocBtn) sidebarViewTocBtn.classList.add('active');
        }
    }

    // Keep q in URL so that when user opens a search result and comes back,
    // the sidebar can re-show the same search results.
    function upsertQParam(url, q) {
        if (!q) return url;
        var u = String(url || '');
        var hash = '';
        var hi = u.indexOf('#');
        if (hi >= 0) {
            hash = u.slice(hi);
            u = u.slice(0, hi);
        }
        if (/[?&]q=/.test(u)) {
            u = u.replace(/([?&])q=[^&#]*/g, '$1q=' + encodeURIComponent(q));
            return u + hash;
        }
        var sep = u.indexOf('?') >= 0 ? '&' : '?';
        return u + sep + 'q=' + encodeURIComponent(q) + hash;
    }

    function loadIndex() {
        if (searchData && searchDataPrefix === prefix) {
            return Promise.resolve(searchData);
        }
        return fetch(prefix + '_index/search_index.json')
            .then(function(r) {
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.json();
            })
            .then(function(d) {
                searchData = d;
                searchDataPrefix = prefix;
                return d;
            });
    }

    /* build_complete 后索引文件变了；下一次搜索重新 fetch，不要求整页刷新。 */
    window.nmInvalidateSearchIndex = function() {
        searchData = null;
        searchDataPrefix = null;
    };
    window.nmRefreshSearchResults = function() {
        // 后台索引更新后，如果搜索结果正显示着，直接重跑当前查询；不要等用户再输入。
        if (!searchInput || !sidebarResults) return;
        if (sidebarResults.style.display !== 'block') return;
        var q = String(searchInput.value || '').trim();
        if (q) showSearchResults(q, false);
    };

    /* Command palette and sidebar share this search, so dgrep scope/filtering
       and API/offline fallback cannot drift apart again. */
    var paletteGrep = {jobId: null, token: 0};
    function stopPaletteGrep() {
        paletteGrep.token++;
        if (paletteGrep.jobId == null) return;
        try {
            fetch('/api/grep_cancel', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({job_id: paletteGrep.jobId})}).catch(function() {});
        } catch (e) {}
        paletteGrep.jobId = null;
    }

    function fulltextPaletteFallback(query, limit) {
        return resolveIndexSearch(query).then(function(results) {
            return (results || []).slice(0, limit);
        }).catch(function() { return []; });
    }

    function fulltextSearchDocs(query, limit) {
        var parsed = parseQuery(query);
        if (!(parsed.type === 'grep' || parsed.type === 'dgrep')) return null;
        var project = (window.NM_PROFILE || {}).project_num;
        if (project == null) return fulltextPaletteFallback(query, limit);
        stopPaletteGrep();
        var myToken = ++paletteGrep.token;
        var scope = parsed.type === 'dgrep' ? currentSearchDir() : '';
        return new Promise(function(resolve) {
            fetch('/api/grep_start', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({project: project, query: parsed.query, filters: [],
                    type: parsed.type, scope: scope})})
                .then(function(r) { return r.json(); })
                .then(function(d) {
                    if (!d.ok) throw new Error(d.error || 'grep_start failed');
                    if (myToken !== paletteGrep.token) {
                        try { fetch('/api/grep_cancel', {method: 'POST', headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({job_id: d.job_id})}).catch(function() {}); } catch (e) {}
                        resolve([]);
                        return;
                    }
                    paletteGrep.jobId = d.job_id;
                    var since = 0;
                    var all = [];
                    function poll() {
                        fetch('/api/grep_status', {method: 'POST', headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify({job_id: paletteGrep.jobId, since: since})})
                            .then(function(r) { return r.json(); })
                            .then(function(st) {
                                if (!st.ok) throw new Error(st.error || 'grep_status failed');
                                if (myToken !== paletteGrep.token) { resolve([]); return; }
                                since = st.total_results || since;
                                all = all.concat(st.results || []);
                                if (st.done || all.length >= limit) {
                                    if (!st.done) {
                                        try { fetch('/api/grep_cancel', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                            body: JSON.stringify({job_id: paletteGrep.jobId})}).catch(function() {}); } catch (e) {}
                                    }
                                    paletteGrep.jobId = null;
                                    resolve(all.slice(0, limit));
                                    return;
                                }
                                setTimeout(poll, 120);
                            })
                            .catch(function() {
                                if (myToken !== paletteGrep.token) { resolve([]); return; }
                                if (all.length) { resolve(all.slice(0, limit)); return; }
                                fulltextPaletteFallback(query, limit).then(resolve);
                            });
                    }
                    poll();
                })
                .catch(function() {
                    if (myToken !== paletteGrep.token) { resolve([]); return; }
                    fulltextPaletteFallback(query, limit).then(resolve);
                });
        });
    }

    window.nmSearchDocs = function(query, limit) {
        var q = String(query || '').trim();
        if (!q) return Promise.resolve([]);
        var max = parseInt(limit, 10);
        if (!(max > 0)) max = 8;
        var parsed = parseQuery(q);
        if (parsed.type === 'grep' || parsed.type === 'dgrep') return fulltextSearchDocs(q, max);
        stopPaletteGrep();
        return apiSearch(q, max).then(function(results) {
            if (results !== null) return (results || []).slice(0, max);
            return loadIndex().then(function() {
                return regexSearch(q).slice(0, max);
            });
        });
    };

    /* dgrep 的搜索范围是当前操作对象的目录：笔记取其父目录，目录页取 #nm-dir，
       工程首页/根目录为空（仍为整个工程）。 */
    function currentSearchDir() {
        var p = window.NM_PROFILE || {};
        var source = String(p.source_rel || '').replace(/\\\\/g, '/');
        if (source) {
            var slash = source.lastIndexOf('/');
            return slash >= 0 ? source.slice(0, slash) : '';
        }
        var m = String(window.location.hash || '').match(/^#nm-dir=(.*)$/);
        if (m) {
            try { return decodeURIComponent(m[1]); } catch (e) { return m[1]; }
        }
        return '';
    }

    /* 在线页面优先问 daemon 查 SQLite；只有 API 不可用（导出页、静态服务器、
       daemon 停机）才退回下载 search_index.json。 */
    function apiSearch(query, limit) {
        var profile = window.NM_PROFILE || {};
        if (profile.project_num === null || profile.project_num === undefined) {
            return Promise.resolve(null);
        }
        var parsed = parseQuery(query);
        var scope = parsed.type === 'dgrep' ? currentSearchDir() : '';
        var max = parseInt(limit, 10);
        if (!(max > 0)) max = 200;
        var url = '/api/index/search?project=' + encodeURIComponent(profile.project_num)
            + '&q=' + encodeURIComponent(query) + '&limit=' + encodeURIComponent(max)
            + '&scope=' + encodeURIComponent(scope);
        return fetch(url, {cache: 'no-store'})
            .then(function(r) {
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.json();
            })
            .then(function(d) {
                if (!d || !d.ok || !Array.isArray(d.results)) return null;
                return d.results;
            })
            .catch(function() { return null; });
    }
    var searchSeq = 0;

    function parseQuery(query) {
        var raw = String(query || '').trim();
        var match = raw.match(/^(chapter|label|index|dtag|fname|grep|dgrep|fn):\\s*(.*)$/i);
        if (match) {
            var core = (match[2] || '').trim();
            var type = match[1].toLowerCase();
            if (type === 'fname') type = 'fn';   // fname is an alias of fn
            return { type: type, query: core };
        }
        return { type: null, query: raw };
    }

    function directorySearchDocs(docs) {
        var seen = {};
        var out = [];
        for (var i = 0; i < docs.length; i++) {
            var path = String((docs[i] && docs[i].path) || '').split('#')[0].replace(/\\\\/g, '/');
            var slash = path.lastIndexOf('/');
            var dir = slash >= 0 ? path.slice(0, slash) : '';
            while (dir) {
                if (!seen[dir]) {
                    seen[dir] = true;
                    out.push({
                        type: 'dir',
                        title: dir.split('/').pop(),
                        path: 'index.html#nm-dir=' + encodeURIComponent(dir),
                        text: dir + '/',
                        snippet: _st('renderer.search.dir_snippet', {dir: dir}, '目录: ' + dir + '/')
                    });
                }
                var parentSlash = dir.lastIndexOf('/');
                dir = parentSlash >= 0 ? dir.slice(0, parentSlash) : '';
            }
        }
        return out;
    }

    function regexSearch(query) {
        var parsed = parseQuery(query);
        if (!searchData || !searchData.documents || !parsed.query) return [];
        var re;
        try {
            re = new RegExp(parsed.query, 'i');
        } catch(e) {
            re = new RegExp(parsed.query.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&'), 'i');
        }
        var results = [];
        var docs = searchData.documents;
        var fnMode = parsed.type === 'fn';
        if (fnMode) docs = docs.concat(directorySearchDocs(docs));
        var wantedType = parsed.type === 'dgrep' ? 'grep' : parsed.type;
        var scope = parsed.type === 'dgrep' ? currentSearchDir() : '';
        var scopePrefix = String(scope || '').replace(/\\\\/g, '/').replace(/^\\/+|\\/+$/g, '');
        if (scopePrefix) scopePrefix += '/';
        for (var i = 0; i < docs.length; i++) {
            var doc = docs[i];
            var docPath = String(doc.path || '').replace(/\\\\/g, '/');
            if (scopePrefix && docPath.indexOf(scopePrefix) !== 0) continue;
            if (fnMode) {
                if (doc.type !== 'fname' && doc.type !== 'dir') continue;
            } else {
                // Default (mapped) search: do NOT include grep/render blocks unless user
                // explicitly uses `grep:`. This matches docs/搜索策略说明.md.
                if (!parsed.type && doc.type === 'grep') continue;
                if (wantedType && doc.type !== wantedType) continue;
            }
            var sn = doc.snippet || '';
            re.lastIndex = 0;
            if (re.test(doc.title || '') || re.test(doc.text || '') || re.test(sn)) {
                results.push(doc);
                if (results.length >= 200) break;
            }
        }
        return results;
    }

    function docHref(path) {
        return prefix + path;
    }

    function typeBadge(type) {
        var key = TYPE_KEYS[type];
        var label = key ? _st(key, null, TYPE_LABELS[type] || type) : (TYPE_LABELS[type] || type);
        return '<span class="nm-type-badge nm-type-' + type + '">' + escapeHtml(label) + '</span>';
    }

    function saveViewButton(query) {
        /* 保存这一个查询，之后在首页“快捷视图”里一键重跑（命令面板里也有同样的动作，
           但那藏在一串结果后面，这里给个显眼的入口） */
        var q = String(query || '').trim();
        if (!q) return '';
        return '<div class="nm-result-save">' +
            '<button type="button" class="nm-save-view-btn" data-nm-save-query="' +
            escAttr(q) + '" title="' + escAttr(_st('renderer.search.save_view_title', null, '把这个查询保存到首页“快捷视图”，以后一键重跑')) + '">' +
            escapeHtml(_st('renderer.search.save_view', null, '保存视图')) + '</button>' +
            '<span class="nm-result-save-hint">' + escapeHtml(_st('renderer.search.save_view_hint', null, '或按 Ctrl/⌘ K 面板里选“保存查询为视图”')) + '</span>' +
            '</div>';
    }

    function buildResultHref(doc, query) {
        // 旧版 Windows 产物里的 path 是反斜杠；链接统一按 URL 用 '/'。
        var href = docHref(String((doc && doc.path) || '').replace(/\\\\/g, '/'));
        href = upsertQParam(href, query);
        if (doc && (doc.type === 'grep' || doc.type === 'dgrep') && doc.line_start) {
            var lsep = href.indexOf('?') >= 0 ? '&' : '?';
            href = href + lsep + 'highlight=' + encodeURIComponent(String(doc.line_start));
        }
        return href;
    }

    function uniqueAutoOpenHref(query, results) {
        if (!results || !results.length) return '';
        var seenDocs = {};
        var docCount = 0;
        for (var i = 0; i < results.length; i++) {
            var rawPath = String((results[i] && results[i].path) || '').replace(/\\\\/g, '/');
            if (!rawPath) continue;
            var docKey = (results[i] && results[i].type === 'dir') ? rawPath : rawPath.split('#')[0];
            if (!docKey) continue;
            if (!seenDocs[docKey]) {
                seenDocs[docKey] = true;
                docCount++;
                if (docCount > 1) return '';
            }
        }
        return docCount === 1 ? buildResultHref(results[0], query) : '';
    }

    function maybeAutoNavigate(targetHref, sid) {
        if (!targetHref) return false;
        try {
            var targetUrl = new URL(targetHref, window.location.href);
            var curUrl = new URL(window.location.href);
            var targetHl = targetUrl.searchParams.get('highlight') || '';
            if (targetUrl.pathname === curUrl.pathname) {
                if (targetUrl.hash && targetUrl.hash !== curUrl.hash) {
                    window.location.hash = targetUrl.hash;
                }
                if (targetHl && typeof window.__nmHighlightSourceRange === 'function') {
                    var ln = parseInt(targetHl, 10);
                    if (ln > 0) window.__nmHighlightSourceRange(ln, ln);
                }
                return false;
            }
            if (sid && !targetUrl.searchParams.get('nm_sid')) {
                targetUrl.searchParams.set('nm_sid', sid);
            }
            setSidebarView('results', true);
            window.location.href = targetUrl.pathname + targetUrl.search + targetUrl.hash;
            return true;
        } catch (e) {
            return false;
        }
    }

    function renderResults(query, results) {
        if (!results.length) {
            return '<div class="nm-no-results">' + escapeHtml(_st('renderer.search.no_results', null, '无搜索结果')) + '</div>' + saveViewButton(query);
        }
        var html = '<div class="nm-result-count">' + escapeHtml(_st('renderer.search.result_count', {n: results.length}, '找到 ' + results.length + ' 个结果')) + '</div>' +
            saveViewButton(query);
        var parsedQuery = parseQuery(query).query;
        for (var i = 0; i < results.length; i++) {
            var doc = results[i];
            var snippet = doc.snippet || '';
            try {
                var rx = new RegExp('(' + parsedQuery + ')', 'gi');
                snippet = escapeHtml(snippet).replace(rx, '<mark>$1</mark>');
            } catch(e) {
                snippet = escapeHtml(snippet);
            }
            var href = buildResultHref(doc, query);
            var dp = escAttr(doc.path || '');
            html += '<a class="nm-result-item" data-doc-path="' + dp + '" href="' + escAttr(href) + '">' +
                '<div class="nm-result-title">' + typeBadge(doc.type) + escapeHtml(doc.title || '') + '</div>' +
                '<div class="nm-result-path">' + escapeHtml(doc.path || '') + '</div>' +
                '<div class="nm-result-snippet">' + snippet + '</div>' +
                '</a>';
        }
        return html;
    }

    var MODE_LABELS = {
        chapter: '章节标题', label: '文档标签', index: '索引词', dtag: '文档标签',
        fname: '文件名', fn: '文件/目录', dgrep: '当前目录全文'
    };
    var modeLine = null;
    function updateSearchMode(parsed, extra) {
        if (!modeLine) {
            modeLine = document.createElement('div');
            modeLine.className = 'nm-search-mode';
            modeLine.id = 'nm-search-mode';
            var box = searchInput.closest ? searchInput.closest('.nm-search-box') : searchInput.parentNode;
            if (box && box.parentNode) box.parentNode.insertBefore(modeLine, box.nextSibling);
        }
        var text;
        if (!parsed || !parsed.query) text = '';
        else if (parsed.type === 'grep') text = _st('renderer.search.mode_grep', null, '全文搜索（正则）：扫描工程里所有笔记的源文件') + (extra ? ' · ' + extra : '');
        else if (parsed.type === 'dgrep') text = _st('renderer.search.mode_dgrep', null, '当前目录全文搜索（正则）：扫描当前目录下的笔记源文件') + (extra ? ' · ' + extra : '');
        else if (parsed.type) {
            var mKey = 'renderer.search.mode.' + parsed.type;
            var targetName = _st(mKey, null, MODE_LABELS[parsed.type] || parsed.type);
            text = _st('renderer.search.mode_scoped', {target: targetName, q: parsed.query}, '映射搜索：只在' + targetName + '里找；要搜正文用 grep:' + parsed.query);
        } else {
            text = _st('renderer.search.mode_default', null, '映射搜索：只在标题、章节、索引词、标签、文件名里找——不是全文');
        }
        modeLine.textContent = text;
    }

    var grepState = {jobId: null, since: 0, token: 0};
    function stopGrepJob() {
        grepState.token++;
        if (grepState.jobId == null) return;
        try {
            fetch('/api/grep_cancel', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({job_id: grepState.jobId})}).catch(function() {});
        } catch (e) {}
        grepState.jobId = null;
    }

    function runFulltext(q, pattern, searchType, openFirst) {
        var project = (window.NM_PROFILE || {}).project_num;
        var myToken = ++grepState.token;
        grepState.since = 0;
        sidebarResults._grepResults = [];
        if (sidebarResults) sidebarResults.innerHTML = '<div class="nm-no-results">' + escapeHtml(_st('renderer.search.searching_grep', null, '全文搜索中…')) + '</div>';
        setSidebarView('results', true);
        if (project == null) {
            fallbackIndexFromFulltext(q, !!openFirst, myToken);
            return;
        }
        var scope = searchType === 'dgrep' ? currentSearchDir() : '';
        fetch('/api/grep_start', {method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({project: project, query: pattern, filters: [], type: searchType, scope: scope})})
            .then(function(r) { return r.json(); })
            .then(function(d) {
                if (!d.ok) throw new Error(d.error || 'grep_start failed');
                if (myToken !== grepState.token) return;
                grepState.jobId = d.job_id;
                poll();
            })
            .catch(function() {
                if (myToken !== grepState.token) return;
                fallbackIndexFromFulltext(q, !!openFirst, myToken);
            });
        function poll() {
            if (myToken !== grepState.token || grepState.jobId == null) return;
            fetch('/api/grep_status', {method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({job_id: grepState.jobId, since: grepState.since})})
                .then(function(r) { return r.json(); })
                .then(function(d) {
                    if (!d.ok) throw new Error(d.error || 'grep_status failed');
                    if (myToken !== grepState.token) return;
                    grepState.since = d.total_results || 0;
                    var rs = sidebarResults._grepResults.concat(d.results || []);
                    sidebarResults._grepResults = rs;
                    var tip = d.done
                        ? (d.truncated ? _st('renderer.search.grep_truncated', {n: rs.length}, '命中太多，只显示前 ' + rs.length + ' 条') : '')
                        : _st('renderer.search.grep_progress', {scanned: d.scanned || 0, total: d.total || 0}, '已扫描 ' + (d.scanned || 0) + '/' + (d.total || 0) + ' 个文件');
                    updateSearchMode({type: searchType, query: pattern}, tip);
                    if (d.error && !rs.length) {
                        sidebarResults.innerHTML = '<div class="nm-no-results">' + escapeHtml(d.error) + '</div>';
                        return;
                    }
                    var fullQuery = searchType + ':' + pattern;
                    sidebarResults.innerHTML = renderResults(fullQuery, rs) +
                        (tip ? '<div class="nm-grep-progress">' + escapeHtml(tip) + '</div>' : '');
                    if (!d.done) {
                        setTimeout(poll, 220);
                    } else if (openFirst) {
                        maybeAutoNavigate(uniqueAutoOpenHref(fullQuery, rs));
                    }
                })
                .catch(function() {
                    if (myToken !== grepState.token) return;
                    fallbackIndexFromFulltext(q, !!openFirst, myToken);
                });
        }
    }

    function renderSearchResults(q, results, openFirst, sid) {
        var html = renderResults(q, results);
        var parsedNow = parseQuery(q);
        if (!parsedNow.type && parsedNow.query && results.length < 3) {
            html += '<button type="button" class="nm-fulltext-suggest" data-nm-query="' +
                escAttr(parsedNow.query) + '">' +
                escapeHtml(_st('renderer.search.try_fulltext', {q: parsedNow.query}, '在全文中搜索 “' + parsedNow.query + '”')) +
                '</button>';
        }
        if (sidebarResults) sidebarResults.innerHTML = html;
        setSidebarView('results', true);
        restoreSearchScrollAndSelection(q);
        if (openFirst) {
            maybeAutoNavigate(uniqueAutoOpenHref(q, results), sid || '');
        }
    }

    function renderCachedSearchResults(query, results, openFirst, sid) {
        var q = String(query || '').trim();
        ++searchSeq;
        stopGrepJob();
        updateSearchMode(parseQuery(q));
        renderSearchResults(q, Array.isArray(results) ? results : [], !!openFirst, sid || '');
    }

    function resolveIndexSearch(q) {
        return apiSearch(q).then(function(results) {
            if (results !== null) return results;
            return loadIndex().then(function() { return regexSearch(q); });
        });
    }

    function fallbackIndexFromFulltext(q, openFirst, token) {
        return resolveIndexSearch(q).then(function(results) {
            if (token !== grepState.token) return;
            updateSearchMode(parseQuery(q), _st('renderer.search.fallback_offline', null, '索引回退（daemon 不可用）'));
            renderSearchResults(q, results, openFirst);
        }).catch(showIndexLoadError);
    }

    function showSearchResults(query, openFirst) {
        var q = String(query || '').trim();
        var parsed = parseQuery(q);
        if (parsed.type === 'grep' || parsed.type === 'dgrep') {
            ++searchSeq;
            stopGrepJob();
            runFulltext(q, parsed.query, parsed.type, !!openFirst);
            return Promise.resolve(true);
        }
        var seq = ++searchSeq;
        stopGrepJob();
        updateSearchMode(parsed);
        return resolveIndexSearch(q).then(function(results) {
            if (seq !== searchSeq) return false;
            renderSearchResults(q, results, openFirst);
            return true;
        }).catch(function(err) {
            showIndexLoadError(err);
            return false;
        });
    }

    function hideSearchResults() {
        stopGrepJob();
        updateSearchMode(null);
        setSidebarView('toc');
    }

    function searchKey(q) {
        try { return encodeURIComponent(String(q || '')); } catch(e) { return String(q || ''); }
    }
    function selKey(q) { return 'nm_search_sel_' + searchKey(q); }
    function scrollKey(q) { return 'nm_search_scroll_' + searchKey(q); }
    function hoverYKey(q) { return 'nm_search_hover_y_' + searchKey(q); }
    function selTopKey(q) { return 'nm_search_sel_top_' + searchKey(q); }

    function restoreSearchScrollAndSelection(q) {
        if (!sidebarResults) return;
        // Ensure we restore after layout.
        try {
            var sel = sessionStorage.getItem(selKey(q));
            var st = parseInt(sessionStorage.getItem(scrollKey(q)) || '', 10);
            var hoverY = parseFloat(sessionStorage.getItem(hoverYKey(q)) || 'NaN');
            var selTop = parseFloat(sessionStorage.getItem(selTopKey(q)) || 'NaN');
            if (isNaN(st)) st = null;
            if (isNaN(hoverY)) hoverY = null;
            if (isNaN(selTop)) selTop = null;
            if (sel) {
                var nodes = sidebarResults.querySelectorAll('.nm-result-item');
                for (var i = 0; i < nodes.length; i++) {
                    if (nodes[i].getAttribute('data-doc-path') === sel) {
                        if (hoverY !== null && selTop !== null) {
                            // itemTop is relative to scroll content; to make item stay under cursor
                            // with the same relative offset (hoverY), we set scrollTop so that
                            // itemTop - scrollTop == hoverY.
                            var desired = selTop - hoverY;
                            if (desired < 0) desired = 0;
                            var max = sidebarResults.scrollHeight - sidebarResults.clientHeight;
                            if (desired > max) desired = max;
                            sidebarResults.scrollTop = desired;
                        } else if (hoverY !== null) {
                            // Fallback to approximate delta alignment.
                            nodes[i].scrollIntoView({ block: 'nearest' });
                        } else {
                            nodes[i].scrollIntoView({ block: 'nearest' });
                        }
                        return;
                    }
                }
            }
            if (st !== null) sidebarResults.scrollTop = st;
        } catch (err) {}
    }

    if (sidebarResults) {
        sidebarResults.addEventListener('click', function(e) {
            var a = e.target.closest('.nm-result-item');
            if (!a) return;
            var q = '';
            // Derive current query from the input (preferred).
            if (searchInput) q = String(searchInput.value || '').trim();
            if (!q) {
                // Fallback: attempt from URL param.
                var params = new URLSearchParams(window.location.search);
                q = params.get('q') || '';
            }
            var dp = a.getAttribute('data-doc-path') || '';
            try {
                sessionStorage.setItem(selKey(q), dp);
                sessionStorage.setItem(scrollKey(q), String(sidebarResults.scrollTop || 0));
                // Save the pointer Y offset relative to results container,
                // and the selected item top relative to scroll content.
                var cRect = sidebarResults.getBoundingClientRect();
                var y = (typeof e.clientY === 'number' ? e.clientY : cRect.top) - cRect.top;
                var nRect = a.getBoundingClientRect();
                var itemTop = (nRect.top - cRect.top) + (sidebarResults.scrollTop || 0);
                sessionStorage.setItem(hoverYKey(q), String(y));
                sessionStorage.setItem(selTopKey(q), String(itemTop));
            } catch (err) {}
        });
    }

    /* 搜索结果里的“保存视图”按钮（事件委托：结果区每次重渲染都不用重新绑） */
    document.addEventListener('click', function (event) {
        var btn = event.target && event.target.closest && event.target.closest('[data-nm-save-query]');
        if (!btn) return;
        event.preventDefault();
        var query = btn.getAttribute('data-nm-save-query') || '';
        if (window.nmSaveView) {
            window.nmSaveView(query);
        } else if (window.nmOpenCommandPalette) {
            window.nmOpenCommandPalette();
        }
    });

    document.addEventListener('click', function (event) {
        var btn = event.target && event.target.closest ? event.target.closest('.nm-fulltext-suggest') : null;
        if (!btn) return;
        event.preventDefault();
        var q = btn.getAttribute('data-nm-query') || '';
        searchInput.value = 'grep:' + q;
        showSearchResults(searchInput.value, false);
        try { searchInput.focus(); } catch (e) {}
    });

    searchInput.addEventListener('input', function() {
        clearTimeout(debounceTimer);
        var query = this.value.trim();
        if (!query) {
            hideSearchResults();
            return;
        }
        debounceTimer = setTimeout(function() {
            showSearchResults(searchInput.value.trim(), false);
        }, 200);
    });

    searchInput.addEventListener('keydown', function(e) {
        if (e.key !== 'Enter') return;
        if (e.isComposing) return;
        e.preventDefault();
        var q = searchInput.value.trim();
        if (!q) return;
        clearTimeout(debounceTimer);
        showSearchResults(q, true);
    });

    var initialSearchActive = false;
    (function() {
        var params = new URLSearchParams(window.location.search);
        var q = params.get('q');
        var forceSearch = params.get('nm_search') === '1';
        var autoOpen = params.get('nm_auto') === '1';
        var sid = params.get('nm_sid') || '';
        if (forceSearch || autoOpen || sid) {
            try {
                var cleanUrl = new URL(window.location.href);
                cleanUrl.searchParams.delete('nm_search');
                cleanUrl.searchParams.delete('nm_auto');
                cleanUrl.searchParams.delete('nm_sid');
                history.replaceState(null, '', cleanUrl.pathname + cleanUrl.search + cleanUrl.hash);
            } catch (e) {}
        }
        if (q) {
            searchInput.value = q;
            if (forceSearch || autoOpen || storedSidebarView !== 'toc') {
                initialSearchActive = true;
                setSidebarView('results', true);
                if (sid) {
                    fetch('/api/search_cache?sid=' + encodeURIComponent(sid), {cache: 'no-store'})
                        .then(function(r) { return r.ok ? r.json() : null; })
                        .then(function(d) {
                            if (d && d.ok && Array.isArray(d.results)) {
                                renderCachedSearchResults(q, d.results, autoOpen, sid);
                            } else {
                                showSearchResults(q, autoOpen);
                            }
                        })
                        .catch(function() {
                            showSearchResults(q, autoOpen);
                        });
                } else {
                    showSearchResults(q, autoOpen);
                }
            }
        }
    })();

    // Sidebar view switches: keep search results and TOC independent.
    if (sidebarViewTocBtn) {
        sidebarViewTocBtn.addEventListener('click', function() { setSidebarView('toc', true); });
    }
    if (sidebarViewResultsBtn) {
        sidebarViewResultsBtn.addEventListener('click', function() { setSidebarView('results', true); });
    }
    function onSidebarViewKey(event) {
        if (!(event.ctrlKey || event.metaKey) || !event.altKey || event.shiftKey) return;
        var target = event.target;
        if (target && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName || '') ||
                (target.closest && target.closest('.CodeMirror')))) return;
        if (event.code === 'KeyD') {
            event.preventDefault();
            setSidebarView('toc', true);
        } else if (event.code === 'KeyF') {
            event.preventDefault();
            setSidebarView('results', true);
        }
    }
    if (window.NmKeys) window.NmKeys.register('global', onSidebarViewKey);
    else document.addEventListener('keydown', onSidebarViewKey);
    if (!initialSearchActive) {
        setSidebarView(savedSidebarView === 'results' ? 'results' : 'toc');
    }
    window.nmRunSearch = function(query) {
        if (!searchInput) return false;
        var q = String(query || '').trim();
        if (!q) return false;
        searchInput.value = q;
        showSearchResults(q, false);
        return true;
    };
    /* 笔记里的搜索链接：nmr:grep:<正则> / nmr:search:<查询>（docs/搜索策略说明.md）。
       点击 = 在搜索框里填入并执行，结果在侧栏“结果”视图。事件委托：局部刷新换掉正文后
       不用重新绑定。 */
    document.addEventListener('click', function(event) {
        var a = event.target && event.target.closest
            ? event.target.closest('#nm-panel-render a[href^="nmr:"]') : null;
        if (!a) return;
        var raw = '';
        try { raw = decodeURIComponent(a.getAttribute('href').slice(4)); } catch (e) { raw = a.getAttribute('href').slice(4); }
        var m = raw.match(/^(grep|search):([\\s\\S]*)$/);
        if (!m) return;
        event.preventDefault();
        var query = m[1] === 'grep' ? 'grep:' + m[2] : m[2];
        if (window.nmRunSearch) window.nmRunSearch(query);
        try { searchInput.focus(); } catch (e) {}
    });
    document.querySelectorAll('#nm-panel-render a[href^="nmr:"]').forEach(function(a) {
        var q0 = a.getAttribute('href').slice(4);
        a.title = _st('renderer.search.nmr_link_title', {q: q0}, '在工程内搜索：' + q0);
    });
    if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function() {
            window.nmRefreshSearchResults();
            var qCur = String(searchInput.value || '').trim();
            if (qCur) updateSearchMode(parseQuery(qCur));
        });
    }
    document.addEventListener('click', function(event) {
        var badge = event.target.closest && event.target.closest('.nm-dtag-badge');
        if (!badge) return;
        var tag = badge.getAttribute('data-dtag');
        if (!tag) return;
        searchInput.value = 'dtag:' + tag;
        showSearchResults('dtag:' + tag, false);
    });
    (function() {
        /* 经平台脚本的登记表挂监听：后台标签页回前台会换 EventSource 对象，直接绑在
           加载时的那个对象上，切过一次标签页后就收不到 build_complete / cli_search 了。 */
        var on = window.NM_ON_SSE;
        var evtSource = on ? null : window.NM_EVENT_SOURCE;
        if (!on && !evtSource) return;
        function listen(type, fn) {
            if (on) on(type, fn);
            else evtSource.addEventListener(type, fn);
        }
        listen('cli_search', function(e) {
            var data = JSON.parse(e.data);
            var query = data.query || '';
            var sid = data.sid || '';
            var precomputed = Array.isArray(data.results) ? data.results : null;
            if (data.open_url) {
                setSidebarView('results', true);
                try {
                    var openTarget = new URL(data.open_url, window.location.href);
                    if (openTarget.pathname === window.location.pathname) {
                        if (query) {
                            searchInput.value = query;
                            clearTimeout(debounceTimer);
                            if (precomputed !== null) {
                                renderCachedSearchResults(query, precomputed, false, sid);
                            } else {
                                showSearchResults(query, false);
                            }
                        }
                        if (openTarget.hash && window.location.hash !== openTarget.hash) {
                            window.location.hash = openTarget.hash;
                        }
                        var hlLine = parseInt(openTarget.searchParams.get('highlight') || '', 10);
                        if (hlLine > 0 && typeof window.__nmHighlightSourceRange === 'function') {
                            window.__nmHighlightSourceRange(hlLine, hlLine);
                        }
                        window.focus();
                        return;
                    }
                } catch (err) {}
                window.location.href = data.open_url;
                return;
            }
            if (!query) return;
            var parts = window.location.pathname.split('/').filter(function(s) { return s; });
            var curProject = (parts.length >= 2 && parts[0] === 'p')
                ? parseInt(parts[1], 10) : null;
            if (data.project !== undefined && data.project !== null
                    && curProject !== data.project) {
                setSidebarView('results', true);
                var sidParam = sid ? '&nm_sid=' + encodeURIComponent(sid) : '';
                window.location.href = '/p/' + data.project + '/?q=' + encodeURIComponent(query) + '&nm_search=1&nm_auto=1' + sidParam;
                return;
            }
            searchInput.value = query;
            clearTimeout(debounceTimer);
            if (precomputed !== null) {
                renderCachedSearchResults(query, precomputed, true, sid);
            } else {
                showSearchResults(query, true);
            }
            window.focus();
        });
        listen('build_complete', function(e) {
            /* 这次页面保存的全局阶段完成：页面本身已经在保存响应里换新，这里只补
               关系/索引等派生产物，并让状态栏从“后台更新索引…”落到“已渲染同步”。
               不能走下面的整页 reload：此时页面早已不是 dirty，reload 会打断用户。 */
            if (window.__nmSelfSaveBuildUntil && Date.now() < window.__nmSelfSaveBuildUntil) {
                window.__nmSelfSaveBuildSeen = true;
                window.__nmSelfSaveGlobalsPending = false;
                // 这次保存的后台阶段已经结束，恢复普通的“构建完成”处理（外部改动仍可整页刷新）。
                window.__nmSelfSaveBuildUntil = 0;
                if (typeof window.nmInvalidateSearchIndex === 'function') {
                    window.nmInvalidateSearchIndex();
                }
                if (typeof window.nmRefreshSearchResults === 'function') {
                    window.nmRefreshSearchResults();
                }
                if (typeof window.nmReloadRelations === 'function') {
                    window.nmReloadRelations();
                }
                // 当前页的渲染在保存响应后已经刷新过，后台索引/关系更新不再弹提示，
                // 也不重复刷新页面正文；只有当时刷新失败（renderDone=false）才补一次。
                // 如果保存响应后的刷新还在进行中，保留 noticeActive 让那一次刷新负责收尾。
                if (window.__nmSelfSaveRenderDone) {
                    window.__nmSaveNoticeActive = false;
                } else if (typeof window.__nmRefreshRenderPanel === 'function') {
                    window.__nmRefreshRenderPanel();
                }
                return;
            }
            // A page that is creating/deleting a note is about to navigate to a
            // different URL; don't let this event reload the current page first.
            if (window.__nmSuppressBuildReload) {
                // 抑制窗口 = 用户选择留在编辑器的保存（:w 等）：rebuild 已完成，原地刷新
                // 页面的全部派生产物（渲染面板、评审记录、标题映射），而不是看布局 class
                // 决定刷不刷——诊断分屏/普通源码页签以前在这里被整个吞掉。
                if (typeof window.nmInvalidateSearchIndex === 'function') {
                    window.nmInvalidateSearchIndex();
                }
                if (typeof window.nmRefreshSearchResults === 'function') {
                    window.nmRefreshSearchResults();
                }
                if (typeof window.nmReloadRelations === 'function') {
                    window.nmReloadRelations();
                }
                if (typeof window.__nmRefreshRenderPanel === 'function') {
                    window.__nmRefreshRenderPanel();
                }
                return;
            }
            // Another application changed some note while this page has unsaved
            // source edits.  Reloading now would trigger the browser's
            // "leave page?" prompt even when the edited note is untouched.
            // Keep the editor open; the user's next save/reload will pick up
            // the external changes.
            if (window.__nmDirty) return;
            var data;
            try { data = JSON.parse(e.data); } catch (err) { return; }
            if (data.project === undefined || data.project === null) return;
            var parts = window.location.pathname.split('/').filter(function(s) { return s; });
            if (parts.length < 2 || parts[0] !== 'p') return;
            var cur = parseInt(parts[1], 10);
            if (isNaN(cur) || cur !== data.project) return;
            /* 外部新建/删除/改名可能只影响索引，不影响当前页正文。watcher 会带上
               affected_html；当前页不在列表里就不整页刷新，避免“后台加了一篇笔记，
               正在看的页面突然刷新”。没有 affected_html 的全局重建仍按旧逻辑刷新。 */
            if (Array.isArray(data.affected_html)) {
                var currentPath = document.body
                    ? (document.body.getAttribute('data-nm-page-path') || '') : '';
                if (currentPath && data.affected_html.indexOf(currentPath) < 0) {
                    if (typeof window.nmInvalidateSearchIndex === 'function') {
                        window.nmInvalidateSearchIndex();
                    }
                    if (typeof window.nmRefreshSearchResults === 'function') {
                        window.nmRefreshSearchResults();
                    }
                    if (typeof window.nmReloadRelations === 'function') {
                        window.nmReloadRelations();
                    }
                    return;
                }
            }
            // Break potential reload loops: if build_complete is emitted on
            // reconnect or too frequently, we only reload once per time window.
            try {
                var key = 'nm_build_reload_ts';
                var last = parseInt(sessionStorage.getItem(key) || '0', 10) || 0;
                var now = Date.now();
                if (now - last < 10000) return;
                sessionStorage.setItem(key, String(now));
            } catch (err) {
                // Ignore sessionStorage errors; fall back to a plain reload.
            }
            window.location.reload();
        });
        listen('build_failed', function(e) {
            var data;
            try { data = JSON.parse(e.data); } catch (err) { return; }
            var parts = window.location.pathname.split('/').filter(function(s) { return s; });
            var cur = (parts.length >= 2 && parts[0] === 'p') ? parseInt(parts[1], 10) : null;
            if (data.project !== undefined && data.project !== null && cur !== data.project) return;
            window.__nmSelfSaveGlobalsPending = false;
            var st = document.getElementById('nm-source-status');
            if (st) { st.textContent = _st('renderer.build.failed_status', null, '已保存，但后台索引/关系重建失败'); st.style.color = '#f88'; }
            var errMsg = data.error || _st('renderer.build.unknown_err', null, '未知错误');
            var msg = _st('renderer.build.failed_toast', {err: errMsg}, '保存已写入，但后台索引/关系重建失败：' + errMsg + '（可运行 nmr rebuild 重试；页面正文已保存）');
            var el = document.getElementById('nm-build-toast');
            if (!el) {
                el = document.createElement('div');
                el.id = 'nm-build-toast';
                el.style.cssText = 'position:fixed;left:12px;bottom:12px;z-index:5000;'
                    + 'max-width:min(720px,92vw);background:#fff3e0;color:#4e2c00;'
                    + 'border:1px solid #ffb74d;border-radius:6px;box-shadow:0 6px 24px rgba(0,0,0,.18);'
                    + 'font:12px/1.5 -apple-system,"Segoe UI",sans-serif;padding:8px 10px;';
                document.body.appendChild(el);
            }
            el.textContent = msg;
            clearTimeout(el._nmTimer);
            el._nmTimer = setTimeout(function() {
                if (el.parentNode) el.parentNode.removeChild(el);
            }, 15000);
            try {
                document.dispatchEvent(new CustomEvent('nm-build-failed', { detail: msg }));
            } catch (err) {}
        });
    })();
})();

/* 引用定位（docs/temp-links.md）：分析报告用 [说明](notes.rst#L11-28) 引用别的笔记/代码，
   目标页同页打开（来源芯片可“返回”）：笔记 → 渲染视图里把源码第 11-28 行对应的内容高亮出来（不进双屏：
   读者是看分析，不是改笔记）；代码文件 → 临时页自动切到只读源码视图并定位行。
   ?highlight=11-28（或 11）+ ?from=<来源名>（页签栏上的来源芯片）。 */
(function () {
  function qs(name) { try { return new URLSearchParams(location.search).get(name) || ''; } catch (e) { return ''; } }
  function normText(s) {
    return String(s || '').replace(/[^\\w\\s\\u4e00-\\u9fff]/g, ' ').replace(/\\s+/g, ' ').trim();
  }
  function sourceLines() {
    try { var el = document.getElementById('nm-source-json'); return el ? JSON.parse(el.textContent).split('\\n') : []; } catch (e) { return []; }
  }
  function topLevelBlocks(root) {
    var sel = 'p, h1, h2, h3, h4, h5, h6, li, pre, table, blockquote, dt, dd, div.admonition, div.figure, hr';
    var all = Array.prototype.slice.call(root.querySelectorAll(sel));
    return all.filter(function (el) { return !(el.parentElement && el.parentElement.closest(sel) && el.parentElement.closest(sel) !== el && root.contains(el.parentElement.closest(sel))); });
  }
  /* 源码行 → 渲染块：没有解析器给的行号，用文本匹配——取范围内第一条有内容的源码行（去掉标记符号
     后的文本），在渲染块里找包含它的块；末尾同理。找不到就退到最近的标题。 */
  function locateRange(a, b) {
    var lines = sourceLines();
    var root = document.getElementById('nm-panel-render');
    if (!root || !lines.length) return null;
    a = Math.max(1, Math.min(a, lines.length)); b = Math.max(a, Math.min(b, lines.length));
    function pickText(from, step) {
      for (var i = from; i >= a && i <= b; i += step) {
        var tx = normText(lines[i - 1]);
        if (tx.length >= 4) return tx;   /* 中文一句四五个字也够定位 */
      }
      return '';
    }
    var startText = pickText(a, 1), endText = pickText(b, -1);
    var blocks = topLevelBlocks(root);
    var texts = blocks.map(function (el) { return normText(el.textContent); });
    /* 匹配打分：块文本以源码行开头（列表项、标题、段落开头）最好，其次完全相等，再次包含。
       只靠“包含”会把前面恰好提到同一个词的段落当成起点（“Markdown”在文档前面就出现过）。 */
    function score(bt, text) {
      if (!bt || !text) return 0;
      if (bt === text) return 3;
      if (bt.indexOf(text) === 0) return 2;
      if (text.length > 24 && text.indexOf(bt) === 0 && bt.length >= 12) return 2;
      if (bt.indexOf(text) >= 0) return 1;
      return 0;
    }
    function find(text, fromIdx) {
      if (!text) return -1;
      var best = -1, bestScore = 0;
      for (var i = fromIdx; i < texts.length; i++) {
        var sc = score(texts[i], text);
        if (sc > bestScore) { best = i; bestScore = sc; }
        if (sc === 3) break;
      }
      return best;
    }
    var s = find(startText, 0);
    if (s < 0 && startText.length > 24) s = find(startText.slice(0, 24), 0);
    var e = s < 0 ? -1 : find(endText, s);
    if (e < 0 && endText.length > 24) e = find(endText.slice(0, 24), s);
    if (s < 0) return null;
    return { start: blocks[s], end: blocks[e >= 0 ? e : s], a: a, b: b };
  }
  function nearestHeadingLine() {
    try {
      var m = document.getElementById('nm-heading-map');
      return m ? JSON.parse(m.textContent) : {};
    } catch (e) { return {}; }
  }
  function clearHighlight() {
    Array.prototype.forEach.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { el.classList.remove('nm-ref-highlight'); });
    var c = document.getElementById('nm-ref-chip'); if (c) c.parentNode.removeChild(c);
    try { var u = new URL(location.href); u.searchParams.delete('highlight'); history.replaceState(null, '', u.pathname + (u.search ? '?' + u.search : '') + u.hash); } catch (e) {}
  }
  function _hlT(key, params, fallback) {
    return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
  }
  function addChip(text) {
    var bar = document.querySelector('.nm-tabs-left');
    if (!bar || document.getElementById('nm-ref-chip')) return;
    var span = document.createElement('span'); span.id = 'nm-ref-chip'; span.className = 'nm-ref-chip';
    var from = qs('from'), fromUrl = qs('from_url');
    if (fromUrl && history.length > 1) {
      /* 同页切换来的：后退回到原页（滚动位置由 bfcache 恢复）；没有历史就按地址跳 */
      var srcName = from || _hlT('renderer.ref_chip.source', null, '来源');
      var back = document.createElement('a'); back.href = fromUrl;
      back.textContent = _hlT('renderer.ref_chip.back', {from: srcName}, '← 返回 ' + srcName);
      back.title = _hlT('renderer.ref_chip.back_title', null, '回到引用它的页面'); back.className = 'nm-ref-back';
      back.addEventListener('click', function (ev) { ev.preventDefault(); history.back(); });
      span.appendChild(back);
      span.appendChild(document.createTextNode(' · ' + text));
    } else {
      span.textContent = text + (from ? _hlT('renderer.ref_chip.from', {from: from}, ' · 来自 ' + from) : '');
    }
    var x = document.createElement('button'); x.type = 'button'; x.className = 'nm-ref-chip-close'; x.textContent = '×';
    x.title = _hlT('renderer.ref_chip.clear_title', null, '清除高亮');
    x.addEventListener('click', function (ev) { ev.stopPropagation(); clearHighlight(); });
    span.appendChild(x);
    bar.appendChild(span);
  }
  function highlightRange(a, b) {
    Array.prototype.forEach.call(document.querySelectorAll('.nm-ref-highlight'), function (el) { el.classList.remove('nm-ref-highlight'); });
    var r = locateRange(a, b);
    var label = 'L' + a + (b > a ? '-' + b : '');
    var from = qs('from'); if (from) { try { from = decodeURIComponent(from); } catch (e) {} }
    addChip(_hlT('renderer.ref_chip.quote', {label: label}, '引用 ' + label) + (from ? _hlT('renderer.ref_chip.from', {from: from}, ' · 来自 ' + from) : ''));
    if (r) {
      var blocks = topLevelBlocks(document.getElementById('nm-panel-render'));
      var si = blocks.indexOf(r.start), ei = blocks.indexOf(r.end);
      for (var i = si; i <= ei; i++) blocks[i].classList.add('nm-ref-highlight');
      try { r.start.scrollIntoView({ block: 'start' }); } catch (e) {}
      r.start.setAttribute('tabindex', '-1'); try { r.start.focus({ preventScroll: true }); } catch (e) {}
      return true;
    }
    /* 退路：范围第一条在渲染里找不到（比如是标题下的装饰线、表格分隔行）：滚到最近的标题 */
    var hm = nearestHeadingLine(), best = null;
    Object.keys(hm).forEach(function (k) { var ln = parseInt(hm[k], 10); if (ln <= a && (!best || ln > best.line)) best = { line: ln, title: k }; });
    if (best) {
      var hs = Array.prototype.slice.call(document.querySelectorAll('#nm-panel-render h1, #nm-panel-render h2, #nm-panel-render h3, #nm-panel-render h4, #nm-panel-render h5, #nm-panel-render h6'));
      var h = hs.filter(function (el) { return normText(el.textContent) === normText(best.title); })[0];
      if (h) { h.classList.add('nm-ref-highlight'); try { h.scrollIntoView({ block: 'start' }); } catch (e) {} }
    }
    return false;
  }
  function run() {
    var p = window.NM_PROFILE || {};
    var ext = String(p.source_ext || '').toLowerCase();
    var isNote = ext === '.md' || ext === '.rst' || ext === '.txt';
    /* 代码文件的临时页：渲染面板只有一行说明，直接切到只读源码视图并定位 ?line */
    if (p.flavor === 'temp' && !isNote) {
      var st = document.querySelector('.nm-tab[data-tab="source"]');
      if (st) st.click();
      var ln = parseInt(qs('line'), 10) || 0;
      if (ln) {
        var n = 0;
        (function waitCm() {
          /* 只读视图挂载后可能把光标重置到开头：定位两次（立刻 + 稳定后） */
          if (window.__nmCM && window.__nmCM.lineCount && window.__nmCM.lineCount() > 1) {
            window.__nmGotoSourceLine(ln);
            setTimeout(function () { if (window.__nmCM) { window.__nmCM.setCursor({ line: Math.min(ln - 1, window.__nmCM.lineCount() - 1), ch: 0 }); window.__nmCM.scrollIntoView({ line: ln - 1, ch: 0 }, 80); } }, 700);
            return;
          }
          if (++n < 40) setTimeout(waitCm, 250);
        })();
      }
      return;
    }
    var hl = qs('highlight') || (function () { var m = String(location.hash || '').match(/^#L(\\d+)(?:-L?(\\d+))?$/); return m ? m[1] + (m[2] ? '-' + m[2] : '') : ''; })();
    /* 同一页再点另一个 #L 锚点（不重载）：按新锚点重新高亮 */
    window.addEventListener('hashchange', function () { var mm = String(location.hash || '').match(/^#L(\\d+)(?:-L?(\\d+))?$/); if (mm) { var rr = run; highlightRange(parseInt(mm[1], 10), mm[2] ? parseInt(mm[2], 10) : parseInt(mm[1], 10)); } });
    if (!hl) return;
    var m2 = hl.match(/^(\\d+)(?:-(\\d+))?$/);
    if (!m2) return;
    var a = parseInt(m2[1], 10), b = m2[2] ? parseInt(m2[2], 10) : a;
    var n2 = 0;
    (function waitRender() {
      var root = document.getElementById('nm-panel-render');
      if (root && root.querySelector('p, h1, h2, h3, pre, li, table')) { highlightRange(a, b); return; }
      if (++n2 < 40) setTimeout(waitRender, 250);
    })();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { setTimeout(run, 0); }); else setTimeout(run, 0);
  window.__nmHighlightSourceRange = highlightRange;
})();

/* Layout features: split view, back-to-top, TOC -> source line jump, readonly line jump */
(function () {
    function ready(fn) {
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn);
        else fn();
    }
    ready(function () {
        function _lt(key, params, fallback) {
            return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
        }
        var body = document.body;
        var splitBtn = document.getElementById('nm-split-btn');
        var renderPanel = document.getElementById('nm-panel-render');
        var sourcePanel = document.getElementById('nm-panel-source');
        var warningsPanel = document.getElementById('nm-panel-warnings');
        function layoutChanged() {
            try { document.dispatchEvent(new CustomEvent('nm-layout-change')); } catch (e) {}
        }
        function inDiagSplit() { return body.classList.contains('nm-split-diag'); }
        function sourceVisible() {
            return !!sourcePanel && (sourcePanel.classList.contains('active') ||
                body.classList.contains('nm-split') || inDiagSplit());
        }
        /* 工具按钮可见性由 body[data-nm-view] 驱动（CSS）：render | source | warnings | split | split-diag */
        function setViewFlag(v) { try { body.setAttribute('data-nm-view', v); } catch (e) {} }
        function currentViewFlag() {
            if (body.classList.contains('nm-split')) return 'split';
            if (inDiagSplit()) return 'split-diag';
            var tab = document.querySelector('.nm-tab.active');
            return tab ? (tab.getAttribute('data-tab') || 'render') : 'render';
        }
        function refreshViewFlag() { setViewFlag(currentViewFlag()); }
        function panelVisible(el) {
            return !!el && !!(el.offsetWidth || el.offsetHeight);
        }
        function setSplit(on) {
            var wasSplit = body.classList.contains('nm-split');
            var cm = window.__nmCM;
            /* 跨模式对齐用“源码行号”做基准（布局无关），而不是像素：分屏开关后
               面板宽度变了，像素坐标系就变了，而行号不变。
               - 进入分屏：以当前可见侧为基准（渲染侧 → 标题映射反查行号）。
               - 退出分屏：退出后始终回到渲染页签（:wq/页签/快捷键三条路径都是），
                 源码侧即将隐藏，写入无效；所以把源码当前行号带到渲染面板即可。 */
            var baseLine = 0;
            if (cm && renderPanel && sourcePanel && wasSplit !== !!on) {
                baseLine = on && !sourcePanel.classList.contains('active')
                    ? renderLineAtTop()
                    : sourceLineAtTop();
            }
            if (on) body.classList.remove('nm-split-diag');
            body.classList.toggle('nm-split', !!on);
            if (splitBtn) {
                splitBtn.classList.toggle('active', !!on);
                splitBtn.textContent = _lt(on ? 'renderer.btn.split_on' : 'renderer.btn.split_off', null, on ? '\u9000\u51fa\u5206\u5c4f' : '\u5206\u5c4f');
            }
            refreshViewFlag();
            if (on) {
                var tabs = document.querySelectorAll('.nm-tab');
                for (var i = 0; i < tabs.length; i++) tabs[i].classList.remove('active');
                var panels = document.querySelectorAll('.nm-tab-panel');
                for (var j = 0; j < panels.length; j++) panels[j].classList.remove('active');
                var rt = document.querySelector('.nm-tab[data-tab="render"]');
                if (rt) rt.classList.add('active');
                if (renderPanel) renderPanel.classList.add('active');
                hookCM();
            }
            layoutChanged();
            if (cm && renderPanel && sourcePanel && wasSplit !== !!on) {
                var applyAlign = function () {
                    if (!on) { alignSide('render', baseLine); return; }
                    /* 进入分屏：编辑器先取渲染的位置（光标一起落到基准行——分屏会
                       focus 编辑器，CM 的 focus 会把视口滚回光标处）。 */
                    alignSide('source', baseLine);
                    /* 分屏后编辑器宽度减半、行重新折行，行高坐标随之变化；等 CM
                       refresh 稳定后，渲染再跟随编辑器的当前位置（编辑器主导）。 */
                    var followEditor = function () {
                        markAnchorsDirty();
                        alignSide('render', sourceLineAtTop());
                    };
                    setTimeout(followEditor, 180);
                    setTimeout(followEditor, 400);
                };
                alignAfterLayout(applyAlign);
            }
            if (on) {
                setTimeout(function () {
                    if (window.__nmCM && typeof window.__nmCM.refresh === 'function') {
                        window.__nmCM.refresh();
                    }
                }, 60);
                setTimeout(function () {
                    if (window.__nmCM && typeof window.__nmCM.focus === 'function') {
                        window.__nmCM.focus();
                    } else if (sourcePanel && typeof sourcePanel.focus === 'function') {
                        sourcePanel.focus();
                    }
                }, 30);
            }
        }
        window.nmSetSplit = setSplit;
        /* 诊断分屏：源码与诊断列表并排，点记录直接在旁边定位源码行（设计见
           docs/source-review.md 2.4）。与渲染分屏互斥；点任一页签退出。 */
        function setDiagSplit(on) {
            if (on) body.classList.remove('nm-split');
            if (on) {
                var tabs = document.querySelectorAll('.nm-tab');
                for (var i = 0; i < tabs.length; i++) tabs[i].classList.remove('active');
                var panels = document.querySelectorAll('.nm-tab-panel');
                for (var j = 0; j < panels.length; j++) panels[j].classList.remove('active');
                var wt = document.querySelector('.nm-tab[data-tab="warnings"]');
                if (wt) wt.classList.add('active');
                if (warningsPanel) warningsPanel.classList.add('active');
                if (splitBtn) { splitBtn.classList.remove('active'); splitBtn.textContent = _lt('renderer.btn.split_off', null, '\u5206\u5c4f'); }
                hookCM();
            }
            body.classList.toggle('nm-split-diag', !!on);
            if (!on) body.classList.remove('nm-diag-collapsed'); else ensureDiagLayoutControls();
            var dbgBtn = document.getElementById('nm-diag-split-btn');
            if (dbgBtn) dbgBtn.classList.toggle('active', !!on);
            layoutChanged();
            refreshViewFlag();
            if (on) {
                setTimeout(function () {
                    if (window.__nmCM && typeof window.__nmCM.refresh === 'function') window.__nmCM.refresh();
                }, 60);
                setTimeout(function () {
                    if (window.__nmCM && typeof window.__nmCM.focus === 'function') window.__nmCM.focus();
                }, 30);
            }
        }
        window.nmSetDiagSplit = setDiagSplit;
        /* ---- 诊断分屏的布局控制：中间一条可拖动的分隔条调宽度（诊断列表占 --nm-diag-w），
           诊断面板可整个收起成一条竖条（看代码要宽度时用）。比例记在 localStorage。 */
        var DIAG_W_KEY = 'nm-diag-width';
        function diagWidth() {
            var v = parseFloat((function () { try { return localStorage.getItem(DIAG_W_KEY); } catch (e) { return ''; } })() || '');
            return isNaN(v) ? 38 : Math.min(80, Math.max(15, v));   /* 百分比，默认诊断列表 38% */
        }
        function applyDiagWidth(pct) {
            body.style.setProperty('--nm-diag-w', pct + '%');
            try { localStorage.setItem(DIAG_W_KEY, String(pct)); } catch (e) {}
        }
        function refreshCMLater() {
            setTimeout(function () { if (window.__nmCM && window.__nmCM.refresh) window.__nmCM.refresh(); }, 60);
        }
        function ensureDiagLayoutControls() {
            var panels = document.querySelector('.nm-tab-panels');
            if (!panels || !warningsPanel) return;
            if (!document.getElementById('nm-diag-splitter')) {
                var sp = document.createElement('div'); sp.id = 'nm-diag-splitter';
                sp.setAttribute('data-i18n-title', 'renderer.diag.splitter_title');
                sp.title = _lt('renderer.diag.splitter_title', null, '拖动调整源码与诊断的宽度；双击恢复默认');
                sp.addEventListener('pointerdown', function (ev) {
                    ev.preventDefault(); try { sp.setPointerCapture(ev.pointerId); } catch (e) {} sp.classList.add('dragging');
                  var move = function (e) {
                    var rect = panels.getBoundingClientRect();
                    var pct = (rect.right - e.clientX) / rect.width * 100;
                    applyDiagWidth(Math.min(80, Math.max(15, pct))); layoutChanged();
                  };
                  var up = function () { sp.classList.remove('dragging'); sp.removeEventListener('pointermove', move); sp.removeEventListener('pointerup', up); refreshCMLater(); };
                  sp.addEventListener('pointermove', move); sp.addEventListener('pointerup', up);
                });
                sp.addEventListener('dblclick', function () { applyDiagWidth(38); layoutChanged(); refreshCMLater(); });
                panels.insertBefore(sp, warningsPanel);
            }
            if (!document.getElementById('nm-diag-collapse-btn')) {
                var cb = document.createElement('button'); cb.type = 'button'; cb.id = 'nm-diag-collapse-btn';
                cb.className = 'nm-diag-split-btn'; cb.textContent = '«';
                cb.setAttribute('data-i18n-title', 'renderer.diag.collapse_title');
                cb.title = _lt('renderer.diag.collapse_title', null, '收起诊断列表（给源码让出宽度；点右侧竖条展开）');
                cb.addEventListener('click', function () { setDiagCollapsed(true); });
                var strip = document.createElement('div'); strip.id = 'nm-diag-strip';
                strip.setAttribute('data-i18n', 'renderer.diag.strip_label');
                strip.setAttribute('data-i18n-title', 'renderer.diag.expand_title');
                strip.title = _lt('renderer.diag.expand_title', null, '展开诊断列表');
                strip.textContent = _lt('renderer.diag.strip_label', null, '诊断列表 »');
                strip.addEventListener('click', function () { setDiagCollapsed(false); });
                warningsPanel.insertBefore(cb, warningsPanel.firstChild);
                warningsPanel.insertBefore(strip, warningsPanel.firstChild);
            }
            applyDiagWidth(diagWidth());
        }
        function setDiagCollapsed(on) {
            body.classList.toggle('nm-diag-collapsed', !!on);
            layoutChanged(); refreshCMLater();
            if (!on) { renderDiagListSafe(); if (window.__nmCM && window.__nmCM.focus) window.__nmCM.focus(); }
        }
        function renderDiagListSafe() { try { if (window.nmDiag && window.nmDiag.reload) window.nmDiag.reload(); } catch (e) {} }
        window.nmSetDiagCollapsed = setDiagCollapsed;
        /* ---- 分屏保存后的渲染面板局部刷新：build_complete 到达时（suppress 窗口内），
           fetch 同页新产物替换 #nm-panel-render 内容，保持滚动，重跑前端增强
           （mermaid/KaTeX），同步滚动锚点置脏重算。编辑会话不被整页 reload 打断。 */
        var renderRefreshInFlight = false;
        var renderRefreshPending = false;
        window.__nmRefreshRenderPanel = function () {
            if (!renderPanel) return Promise.resolve(false);
            if (renderRefreshInFlight) { renderRefreshPending = true; return Promise.resolve(false); }
            renderRefreshInFlight = true;
            var scrollTop = renderPanel.scrollTop;
            var emit = function (detail) {
                try {
                    document.dispatchEvent(new CustomEvent('nm-render-refreshed', { detail: detail }));
                } catch (e) {}
            };
            return fetch(window.location.pathname, { cache: 'reload' })
                .then(function (r) {
                    if (!r.ok) throw new Error('HTTP ' + r.status);
                    return r.text();
                })
                .then(function (html) {
                    var doc = new DOMParser().parseFromString(html, 'text/html');
                    var fresh = doc.getElementById('nm-panel-render');
                    if (!fresh) throw new Error(_lt('renderer.refresh.missing_panel', null, '产物缺少渲染面板'));
                    renderPanel.innerHTML = fresh.innerHTML;
                    if (doc.title) {
                        if (typeof window.nmSetPageTitle === 'function') {
                            window.nmSetPageTitle(doc.title);
                        } else {
                            document.title = doc.title;
                        }
                    }
                    renderPanel.scrollTop = scrollTop;
                    /* 页面的派生产物一并换新：评审记录（诊断列表 + gutter 标记）、
                       标题→行号映射（保存后标题可能增删）和内嵌源码（quickfix 记录按行内容
                       重定位要读它；不换新的话，保存后新增/删除的行会让后面的记录全错位）。
                       隐藏的面板同样更新，切过去就是新内容——刷新不依赖当前是什么布局。 */
                    ['nm-review', 'nm-heading-map', 'nm-source-json'].forEach(function (id) {
                        var oldEl = document.getElementById(id);
                        var newEl = doc.getElementById(id);
                        if (oldEl && newEl) oldEl.textContent = newEl.textContent;
                    });
                    /* 目录和标签也在页面 HTML 里，不只正文：保存改了标题/章节/标签时
                       必须一起换，否则侧边栏还停在旧目录。事件已改为委托，换 innerHTML 安全。 */
                    var oldToc = document.getElementById('nm-sidebar-toc');
                    var freshToc = doc.getElementById('nm-sidebar-toc');
                    if (oldToc && freshToc) {
                        var tocScroll = oldToc.scrollTop;
                        oldToc.innerHTML = freshToc.innerHTML;
                        if (window.NmI18n && typeof window.NmI18n.applyDom === 'function') {
                            try { window.NmI18n.applyDom(oldToc); } catch (e) {}
                        }
                        oldToc.scrollTop = tocScroll;
                    }
                    var oldDtags = document.querySelector('.nm-sidebar .nm-sidebar-dtags');
                    var freshDtags = doc.querySelector('.nm-sidebar .nm-sidebar-dtags');
                    if (oldDtags && freshDtags) {
                        oldDtags.innerHTML = freshDtags.innerHTML;
                        if (window.NmI18n && typeof window.NmI18n.applyDom === 'function') {
                            try { window.NmI18n.applyDom(oldDtags); } catch (e) {}
                        }
                    } else if (oldDtags) {
                        oldDtags.remove();
                    } else if (freshDtags && oldToc && oldToc.parentNode) {
                        var clonedDtags = freshDtags.cloneNode(true);
                        if (window.NmI18n && typeof window.NmI18n.applyDom === 'function') {
                            try { window.NmI18n.applyDom(clonedDtags); } catch (e) {}
                        }
                        oldToc.parentNode.insertBefore(clonedDtags, oldToc.nextSibling);
                    }
                    if (typeof window.nmReloadRelations === 'function') {
                        // #nm-related 在渲染面板里，刚被 innerHTML 换成新的空节点。
                        window.nmReloadRelations();
                    }
                    var oldDelete = document.getElementById('nm-delete-current');
                    var freshDelete = doc.getElementById('nm-delete-current');
                    if (oldDelete && freshDelete) {
                        oldDelete.setAttribute(
                            'data-nm-delete-title',
                            freshDelete.getAttribute('data-nm-delete-title') || ''
                        );
                    }
                    var freshWarn = doc.getElementById('nm-panel-warnings');
                    if (freshWarn && warningsPanel) {
                        warningsPanel.setAttribute('data-nm-errors', freshWarn.getAttribute('data-nm-errors') || '0');
                        warningsPanel.setAttribute('data-nm-warns', freshWarn.getAttribute('data-nm-warns') || '0');
                        var sum = warningsPanel.querySelector('.nm-review-summary');
                        var freshSum = freshWarn.querySelector('.nm-review-summary');
                        if (sum && freshSum) sum.textContent = freshSum.textContent;
                    }
                    if (typeof window.nmReview === 'function' || (window.nmReview && typeof window.nmReview.reload === 'function')) {
                        try { window.nmReview.reload(); } catch (e) {}
                    }
                    markAnchorsDirty();
                    if (typeof window.__nmEnhanceRenderPanel === 'function') {
                        try { window.__nmEnhanceRenderPanel(renderPanel); } catch (e) {}
                    }
                    emit({ ok: true });
                    return true;
                })
                .catch(function (err) {
                    emit({ ok: false, error: String(err && err.message || err) });
                    return false;
                })
                .then(function (result) {
                    renderRefreshInFlight = false;
                    if (renderRefreshPending) {
                        renderRefreshPending = false;
                        window.__nmRefreshRenderPanel();
                    }
                    return result;
                });
        };
        window.nmExitSplit = function () { setSplit(false); };
        var NM_SPLIT_HOTKEY = 'Ctrl/⌘+Alt+S';
        var NM_FOCUS_EDITOR_ON_SPLIT = true;
        var NM_FOCUS_READONLY_ON_SPLIT = true;
        function onSplitKey(event) {
            if (event.repeat) return;
            if (!(event.ctrlKey || event.metaKey) || !event.altKey) return;
            if (String(event.key || '').toLowerCase() !== 's') return;
            if (!splitBtn) return;
            event.preventDefault();
            event.stopPropagation();
            setSplit(!body.classList.contains('nm-split'));
        }
        if (window.NmKeys) window.NmKeys.register('global', onSplitKey);
        else document.addEventListener('keydown', onSplitKey, true);
        if (splitBtn) {
            splitBtn.addEventListener('click', function () {
                setSplit(!body.classList.contains('nm-split'));
            });
            document.addEventListener('click', function (e) {
                var tab = e.target.closest && e.target.closest('.nm-tab');
                if (!tab) return;
                if (body.classList.contains('nm-split')) {
                    /* 分屏内点页签 = 退出分屏：走 setSplit 以保留滚动基准与对齐逻辑。 */
                    setSplit(false);
                } else if (inDiagSplit()) {
                    setDiagSplit(false);
                }
                /* capture 阶段 active 尚未切换，直接按点击的页签置标记（即时、不等观察者） */
                setViewFlag(tab.getAttribute('data-tab') || 'render');
            }, true);
            /* 页签切换有不经点击的路径（快捷键、Vim 命令），用 active 变化兜底维护标记 */
            if (window.MutationObserver) {
                new MutationObserver(refreshViewFlag).observe(document.querySelector('.nm-tabs-left') || document.body,
                    { attributes: true, subtree: true, attributeFilter: ['class'] });
            }
        }

        /* ---- split scroll sync: render <-> source, anchored on heading map ---- */
        var syncBtn = document.getElementById('nm-sync-btn');
        var syncEnabled = true;
        try { syncEnabled = localStorage.getItem('nm-sync-scroll') !== '0'; } catch (e) {}
        var syncAnchors = [];
        var syncAnchorsDirty = true;
        var syncLockUntil = 0;
        var syncCmHooked = false;

        function syncReady() {
            return body.classList.contains('nm-split') && syncEnabled && window.__nmCM;
        }
        function markAnchorsDirty() { syncAnchorsDirty = true; }
        // 源码侧真正滚动的容器是 #nm-panel-source 面板（CodeMirror 为
        // height:auto 全高展开，自身不产生滚动），所有同步以面板像素为准。
        var sourcePanel = document.getElementById('nm-panel-source');
        function sourceScroller() {
            var cm = window.__nmCM;
            return cm && cm.getScrollerElement ? cm.getScrollerElement() : sourcePanel;
        }
        function sourceTop() {
            var el = sourceScroller();
            return el ? el.scrollTop : 0;
        }
        function setSourceTop(value) {
            var el = sourceScroller();
            if (el) el.scrollTop = Math.max(0, value);
        }
        /* 渲染面板最后还有文档关系（#nm-related）等附加区；源码末尾没有对应内容。
           跨模式对齐时以笔记正文末端为渲染侧终点，避免 G 跳到源码末尾就把
           文档关系也滚进视口。 */
        function renderMaxScroll() {
            if (!renderPanel) return 0;
            var full = Math.max(0, renderPanel.scrollHeight - renderPanel.clientHeight);
            var related = document.getElementById('nm-related');
            if (!related || related.hidden || !(related.offsetHeight || related.offsetWidth)) return full;
            if (!panelVisible(renderPanel)) return full;
            var top = related.getBoundingClientRect().top - renderPanel.getBoundingClientRect().top +
                renderPanel.scrollTop;
            if (!(top > 0)) return full;
            var gap = parseFloat(window.getComputedStyle(related).marginTop) || 0;
            return Math.max(0, Math.min(full, Math.round(top - gap - renderPanel.clientHeight)));
        }
        function buildSyncAnchors() {
            syncAnchorsDirty = false;
            syncAnchors = [];
            var cm = window.__nmCM;
            if (!cm || !renderPanel || !sourcePanel) return;
            var map = getHeadingMap();
            var keys = Object.keys(map);
            if (keys.length < 2) return;
            var rTop = renderPanel.getBoundingClientRect().top;
            /* src = 源码面板内容坐标系里标题行的像素位置；dst = 渲染面板滚动像素。
               两端钉住 0/max，滚动条首尾精确对齐，标题锚点精确、其间线性插值。 */
            var srcScroller = sourceScroller();
            /* src 坐标约定 = “把该行放到面板顶部所需的 scroller.scrollTop”
               = 行高 + wrapper 相对面板的固定偏移。wrapper 在 scroller 外、不随
               滚动移动，所以不能再加 scrollTop（以前多加了一次，与
               renderScrollForLine 的插值相差整个滚动量，进入分屏时渲染被算到 0）。 */
            var cmBase = cm.getWrapperElement().getBoundingClientRect().top
                - sourcePanel.getBoundingClientRect().top;
            var pts = [{ src: 0, dst: 0 }];
            var lastLine = Math.max(0, cm.lineCount() - 1);
            keys.forEach(function (id) {
                var el = document.getElementById(id);
                if (!el) return;
                var y = el.getBoundingClientRect().top - rTop + renderPanel.scrollTop;
                if (y < 0) y = 0;
                var px = cmBase + cm.heightAtLine(Math.max(0, Math.min(map[id] - 1, lastLine)), 'local');
                pts.push({ src: px, dst: y });
            });
            var maxSrc = Math.max(
                0,
                (srcScroller ? srcScroller.scrollHeight : sourcePanel.scrollHeight) -
                (srcScroller ? srcScroller.clientHeight : sourcePanel.clientHeight)
            );
            var maxDst = renderMaxScroll();
            pts.push({ src: maxSrc, dst: maxDst });
            pts.sort(function (a, b) { return a.src - b.src; });
            var out = [];
            pts.forEach(function (pt) {
                if (out.length && out[out.length - 1].src === pt.src) {
                    if (pt.dst < out[out.length - 1].dst) out[out.length - 1].dst = pt.dst;
                    return;
                }
                out.push({ src: pt.src, dst: pt.dst });
            });
            /* 保持 dst 单调不减，反向插值才有定义 */
            for (var i = 1; i < out.length; i++) {
                if (out[i].dst < out[i - 1].dst) out[i].dst = out[i - 1].dst;
            }
            syncAnchors = out;
        }
        function ensureSyncAnchors() {
            if (syncAnchorsDirty || !syncAnchors.length) buildSyncAnchors();
        }
        function interpSrcToDst(srcPx) {
            var n = syncAnchors.length;
            if (!n) return 0;
            if (srcPx <= syncAnchors[0].src) return syncAnchors[0].dst;
            for (var i = 1; i < n; i++) {
                var a = syncAnchors[i];
                if (srcPx <= a.src) {
                    var pv = syncAnchors[i - 1];
                    var d = a.src - pv.src;
                    return pv.dst + (d > 0 ? (a.dst - pv.dst) * (srcPx - pv.src) / d : 0);
                }
            }
            return syncAnchors[n - 1].dst;
        }
        function interpDstToSrc(dstPx) {
            var n = syncAnchors.length;
            if (!n) return 0;
            if (dstPx <= syncAnchors[0].dst) return syncAnchors[0].src;
            for (var j = 1; j < n; j++) {
                var b = syncAnchors[j];
                if (dstPx <= b.dst) {
                    var q = syncAnchors[j - 1];
                    var dy = b.dst - q.dst;
                    return q.src + (dy > 0 ? (b.src - q.src) * (dstPx - q.dst) / dy : 0);
                }
            }
            return syncAnchors[n - 1].src;
        }
        function syncSourceFromRender() {
            if (!sourcePanel) return;
            markAnchorsDirty();
            ensureSyncAnchors();
            if (syncAnchors.length < 2) return;
            var target = interpDstToSrc(renderPanel.scrollTop);
            syncLockUntil = Date.now() + 120;
            setSourceTop(target);
        }
        function syncRenderFromSource() {
            if (!sourcePanel) return;
            markAnchorsDirty();
            ensureSyncAnchors();
            if (syncAnchors.length < 2) return;
            var target = interpSrcToDst(sourceTop());
            syncLockUntil = Date.now() + 120;
            renderPanel.scrollTop = Math.max(0, target);
        }
        function hookCM() {
            if (syncCmHooked || !window.__nmCM) return;
            syncCmHooked = true;
            var cm = window.__nmCM;
            /* 源文件编辑器现在可能有自己的滚动容器（CodeMirror），也可能
               由外层面板滚动；两个容器都监听，真正坐标以 sourceScroller() 为准。 */
            var onSourceScroll = function () {
                sourceLineAtTop();   /* 可见时刷新缓存 */
                if (Date.now() < syncLockUntil) return;
                if (!syncReady()) return;
                syncRenderFromSource();
            };
            sourcePanel.addEventListener('scroll', onSourceScroll, { passive: true });
            var scroller = cm.getScrollerElement && cm.getScrollerElement();
            if (scroller) scroller.addEventListener('scroll', onSourceScroll, { passive: true });
            cm.on('change', function () { markAnchorsDirty(); if (panelVisible(sourcePanel)) lastSourceLine = sourceLineAtTop(); });
            cm.on('swapDoc', markAnchorsDirty);
            renderPanel.addEventListener('scroll', function () {
                if (Date.now() < syncLockUntil) return;
                if (!syncReady()) return;
                syncSourceFromRender();
            }, { passive: true });
        }
        /* ---- 跨模式位置同步：分屏开/关、页签切换时，把“可见的那一侧”的位置
           带到另一侧。复用分屏内的标题锚点插值（锚点坐标不依赖分屏状态，
           只要两端面板能量到尺寸）。锚点不足（无标题/单标题）时按滚动比例对齐。 */
        function syncPairReady() {
            return !!(window.__nmCM && renderPanel && sourcePanel);
        }
        function relativePos(el) {
            if (!el) return 0;
            var max = el.scrollHeight - el.clientHeight;
            return max > 0 ? Math.max(0, Math.min(1, el.scrollTop / max)) : 0;
        }
        function setRelativePos(el, ratio) {
            if (!el) return;
            var max = el.scrollHeight - el.clientHeight;
            el.scrollTop = Math.max(0, Math.min(max, Math.round(ratio * max)));
        }
        /* 行号 → 渲染面板像素：标题锚点插值（段落内线性），锚点不足退回滚动比例。
           渲染面板必须可见（标题坐标靠 getBoundingClientRect）。 */
        function renderScrollForLine(line) {
            var cm = window.__nmCM;
            if (!cm || !renderPanel) return 0;
            var maxDst = renderMaxScroll();
            var map = getHeadingMap();
            var keys = Object.keys(map);
            if (!keys.length || !sourcePanel) return Math.round(relativePos(sourceScroller()) * maxDst);
            markAnchorsDirty();
            ensureSyncAnchors();
            if (syncAnchors.length >= 2 && panelVisible(sourcePanel)) {
                var lastLine = Math.max(0, cm.lineCount() - 1);
                var srcPx = cm.heightAtLine(Math.min(line - 1, lastLine), 'local') +
                    (cm.getWrapperElement().getBoundingClientRect().top - sourcePanel.getBoundingClientRect().top);
                return Math.max(0, interpSrcToDst(srcPx));
            }
            /* 源码面板不可见（页签切换后）：用标题映射直接算。 */
            var bestId = null, bestLine = 0;
            keys.forEach(function (id) {
                var n = parseInt(map[id], 10) || 0;
                if (n <= line && n >= bestLine) { bestLine = n; bestId = id; }
            });
            var el = bestId ? document.getElementById(bestId) : null;
            if (!el) return 0;
            var y = el.getBoundingClientRect().top - renderPanel.getBoundingClientRect().top + renderPanel.scrollTop;
            return Math.max(0, y - 16);
        }
        /* 渲染面板像素 → 源码行号：顶部最近的标题行；无标题按比例折算行号。 */
        function sourceLineForRenderTop() {
            var cm = window.__nmCM;
            if (!cm || !renderPanel) return 1;
            var map = getHeadingMap();
            if (Object.keys(map).length) return renderLineAtTop();
            var maxDst = renderMaxScroll();
            var ratio = maxDst > 0 ? Math.min(1, renderPanel.scrollTop / maxDst) : 0;
            return 1 + Math.round(ratio * Math.max(0, cm.lineCount() - 1));
        }
        /* 统一的位置主控：把某一侧对齐到“源码行号”。对齐期间锁定实时滚动同步
           （scroll 事件异步到达，若不加锁会用过期锚点把另一侧拉走），谁调用谁主导：
             进入分屏 → 先编辑器取渲染位置，布局稳定后渲染跟随编辑器（编辑器主导）；
             退出分屏 → 渲染对齐编辑器退出位置；
             页签切换 → 后一个视图对齐前一个视图。 */
        function alignSide(side, line) {
            var cm = window.__nmCM;
            if (!cm || line <= 0) return;
            syncLockUntil = Date.now() + 400;
            var l = Math.min(line - 1, Math.max(0, cm.lineCount() - 1));
            if (side === 'source') {
                /* 编辑器可能刚从 display:none 变可见：先 refresh 让行高就位。 */
                try { if (typeof cm.refresh === 'function') cm.refresh(); } catch (e) {}
                cm.setCursor({line: l, ch: 0});
                /* 必须经 cm.scrollTo：直接写 scrollTop 会被 setCursor 后 CM 的异步
                   scrollCursorIntoView 覆盖回去。 */
                cm.scrollTo(0, Math.max(0, cm.heightAtLine(l, 'local') + 2));
                lastSourceLine = sourceLineAtTop();
            } else {
                renderPanel.scrollTop = renderScrollForLine(line);
            }
        }
        function alignAfterLayout(fn) {
            // 等布局切换生效（display/flex、CodeMirror refresh）后再量坐标。
            // 两次 rAF 是首选；headless/virtual-time 环境 rAF 可能不推进，
            // 用 setTimeout 兜底，谁先到谁执行，另一个作废。
            var done = false;
            var run = function () { if (done) return; done = true; try { fn(); } catch (e) {} };
            try {
                requestAnimationFrame(function () {
                    requestAnimationFrame(run);
                });
            } catch (e) {}
            setTimeout(run, 80);
        }

        function restoreSplitScroll() {
            var raw = null;
            try { raw = sessionStorage.getItem('nm-split-restore'); } catch (e) {}
            if (!raw) return;
            var data;
            try { data = JSON.parse(raw); } catch (e) { return; }
            try { sessionStorage.removeItem('nm-split-restore'); } catch (e) {}
            if (!data || !data.ts || Date.now() - data.ts > 15000) return;
            setSourceTop(data.sourceScroll || 0);
            markAnchorsDirty();
            setTimeout(function () {
                ensureSyncAnchors();
                if (syncEnabled && syncReady()) {
                    syncRenderFromSource();
                } else if (renderPanel) {
                    renderPanel.scrollTop = Math.max(0, data.renderScroll || 0);
                }
            }, 120);
        }

        function refreshSyncBtn() {
            if (!syncBtn) return;
            var show = body.classList.contains('nm-split') && !!window.__nmCM;
            syncBtn.style.display = show ? '' : 'none';
            syncBtn.classList.toggle('active', syncEnabled);
            syncBtn.textContent = _lt(syncEnabled ? 'renderer.btn.sync_on' : 'renderer.btn.sync_off', null, syncEnabled ? '\u540c\u6b65\u5f00' : '\u540c\u6b65\u5173');
        }
        if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
            window.NmI18n.onChange(function () {
                refreshSyncBtn();
                if (splitBtn && !splitBtn.querySelector('[data-nm-icon]')) {
                    var isSp = body.classList.contains('nm-split');
                    splitBtn.textContent = _lt(isSp ? 'renderer.btn.split_on' : 'renderer.btn.split_off', null, isSp ? '\u9000\u51fa\u5206\u5c4f' : '\u5206\u5c4f');
                }
            });
        }
        if (syncBtn) {
            syncBtn.addEventListener('click', function () {
                syncEnabled = !syncEnabled;
                try { localStorage.setItem('nm-sync-scroll', syncEnabled ? '1' : '0'); } catch (e) {}
                refreshSyncBtn();
                if (syncEnabled && syncReady()) syncSourceFromRender();
            });
        }
        var syncCmPollCount = 0;
        var syncCmPoll = setInterval(function () {
            if (window.__nmCM && window.__nmCM.getScrollerElement) {
                hookCM();
                markAnchorsDirty();
                refreshSyncBtn();
                restoreSplitScroll();
                clearInterval(syncCmPoll);
            } else if (++syncCmPollCount > 40) {
                clearInterval(syncCmPoll);
            }
        }, 500);
        function renderLineAtTop() {
            var map = getHeadingMap();
            var keys = Object.keys(map);
            if (!keys.length || !renderPanel) return 1;
            var top = renderPanel.scrollTop + 40;
            var bestLine = 1;
            var bestY = -Infinity;
            keys.forEach(function (id) {
                var el = document.getElementById(id);
                if (!el) return;
                var y = el.getBoundingClientRect().top -
                    renderPanel.getBoundingClientRect().top + renderPanel.scrollTop;
                if (y <= top && y >= bestY) {
                    bestY = y;
                    bestLine = parseInt(map[id], 10) || 1;
                }
            });
            return bestLine;
        }
        var lastSourceLine = 1;   /* 源码可见时最后一次实测的顶部行号 */
        /* 源码顶部行号（1-based）。只在源码面板可见时实测并缓存；面板 display:none
           时 scrollHeight 为 0、scrollTop 被钳为 0，实测会得到垃圾值 1——退出分屏
           时页签点击 handler 就是在面板已隐藏后才读的，与 setSplit 读到的正确值
           不一致，两个对齐者谁后跑谁赢，表现为“位置时对时错”。统一后所有对齐者
           拿到同一个行号，与时序无关。实测对 cm.heightAtLine 二分而不用 lineAtHeight
           （后者在 Vim ex 命令后按渲染视口内部坐标折算，返回错误行）。 */
        function sourceLineAtTop() {
            var cm = window.__nmCM;
            if (!cm || !cm.heightAtLine) return lastSourceLine;
            if (!panelVisible(sourcePanel)) return lastSourceLine;
            var top = sourceTop() + 1;
            var lo = 0, hi = cm.lineCount() - 1;
            while (lo < hi) {
                var mid = (lo + hi + 1) >> 1;
                if (cm.heightAtLine(mid, 'local') <= top) lo = mid; else hi = mid - 1;
            }
            lastSourceLine = lo + 1;
            return lastSourceLine;
        }
        function renderAnchorForSourceLine(line) {
            var map = getHeadingMap();
            var keys = Object.keys(map);
            var bestId = null;
            var bestLine = 0;
            keys.forEach(function (id) {
                var n = parseInt(map[id], 10) || 0;
                if (n <= line && n >= bestLine) {
                    bestLine = n;
                    bestId = id;
                }
            });
            return bestId;
        }
        document.addEventListener('click', function (event) {
            var tab = event.target && event.target.closest && event.target.closest('.nm-tab');
            if (!tab) return;
            var name = tab.getAttribute('data-tab');
            if (name === 'source') {
                /* ?src&line 跳转刚接管了光标：本次点击不参与位置同步。 */
                if (window.__nmSourceJump) {
                    window.__nmSourceJump = false;
                    return;
                }
                /* 渲染→源码：切换前（两侧可量）取行号，切换后把光标与滚动带过去。 */
                var line = sourceLineForRenderTop();
                setTimeout(function () { alignSide('source', line); }, 0);
            } else if (name === 'render') {
                /* 源码→渲染：切换前取源码顶部行号，切换后对齐渲染面板。 */
                var sourceLine = sourceLineAtTop();
                setTimeout(function () { alignSide('render', sourceLine); }, 0);
            }
        }, true);

        window.addEventListener('resize', markAnchorsDirty);
        window.addEventListener('load', markAnchorsDirty, true);
        document.addEventListener('nm-layout-change', function () {
            markAnchorsDirty();
            refreshSyncBtn();
        });
        var headingMap = null;
        function getHeadingMap() {
            if (headingMap !== null) return headingMap;
            headingMap = {};
            var el = document.getElementById('nm-heading-map');
            if (el) {
                try { headingMap = JSON.parse(el.textContent || '{}') || {}; } catch (e) { headingMap = {}; }
            }
            return headingMap;
        }
        function flashRect(rect) {
            if (!rect) return;
            var d = document.createElement('div');
            d.className = 'nm-src-flash';
            d.style.left = rect.left + 'px';
            d.style.top = rect.top + 'px';
            d.style.width = Math.max(rect.width || 0, 80) + 'px';
            d.style.height = Math.max(rect.height || 0, 16) + 'px';
            document.body.appendChild(d);
            setTimeout(function () { d.className = 'nm-src-flash fade'; }, 900);
            setTimeout(function () { if (d.parentNode) d.parentNode.removeChild(d); }, 1600);
        }
        function gotoReadonlyLine(line) {
            var pre = sourcePanel ? sourcePanel.querySelector('pre') : null;
            if (!pre) return;
            var walker = document.createTreeWalker(pre, NodeFilter.SHOW_TEXT, null, false);
            var node, target = null, remaining = line - 1;
            outerLoop:
            while ((node = walker.nextNode())) {
                var text = node.data;
                for (var i = 0; i < text.length; i++) {
                    if (text.charAt(i) === '\\n') {
                        remaining--;
                        if (remaining <= 0) { target = { node: node, offset: i + 1 }; break outerLoop; }
                    }
                }
            }
            if (!target) { sourcePanel.scrollTop = sourcePanel.scrollHeight; return; }
            var range = document.createRange();
            range.setStart(target.node, target.offset);
            range.setEnd(target.node, Math.min(target.node.length, target.offset + 40));
            var rect = range.getBoundingClientRect();
            var pRect = sourcePanel.getBoundingClientRect();
            sourcePanel.scrollTop += rect.top - pRect.top - 12;
            requestAnimationFrame(function () { flashRect(range.getBoundingClientRect()); });
        }
        function gotoSourceLine(line) {
            var ln = parseInt(line, 10);
            if (!ln || ln < 1) return;
            if (window.__nmCM) {
                var cm = window.__nmCM;
                var l = Math.min(ln - 1, Math.max(0, cm.lineCount() - 1));
                if (!sourceVisible()) {
                    var srcTab = document.querySelector('.nm-tab[data-tab="source"]');
                    if (srcTab) srcTab.click();
                }
                cm.setCursor({ line: l, ch: 0 });
                cm.scrollIntoView({ line: l, ch: 0 }, 80);
                try {
                    cm.addLineClass(l, 'background', 'nm-flash-line');
                    setTimeout(function () { cm.removeLineClass(l, 'background', 'nm-flash-line'); }, 1500);
                } catch (e) {}
                return;
            }
            if (!sourcePanel) return;
            if (!sourceVisible()) {
                var tab = document.querySelector('.nm-tab[data-tab="source"]');
                if (tab) tab.click();
            }
            setTimeout(function () { gotoReadonlyLine(ln); }, 30);
        }
        window.__nmGotoSourceLine = gotoSourceLine;
        document.addEventListener('click', function (e) {
            var a = e.target.closest && e.target.closest('.nm-sidebar-toc a');
            if (!a) return;
            var href = a.getAttribute('href') || '';
            if (href.charAt(0) !== '#') return;
            if (!sourceVisible()) return;
            var line = getHeadingMap()[href.slice(1)];
            if (!line) return;
            e.preventDefault();
            e.stopImmediatePropagation();
            gotoSourceLine(line);
        }, true);
        (function initJumpParams() {
            try {
                var u = new URL(window.location.href);
                var src = (u.searchParams.get('src') || '').trim().replace(/\\\\/g, '/');
                var ln = parseInt(u.searchParams.get('line') || '0', 10);
                if (!src || !ln) return;
                if (window.__nmCM) return;
                var expected = '';
                var metaEl = document.getElementById('nm-temp-meta') || document.getElementById('nm-page-meta');
                if (metaEl) {
                    try { expected = String((JSON.parse(metaEl.textContent) || {}).source_path || ''); } catch (err) {}
                }
                if (expected && expected.replace(/\\\\/g, '/') !== src) return;
                gotoSourceLine(ln);
                u.searchParams.delete('src');
                u.searchParams.delete('line');
                window.history.replaceState({}, '', u.pathname + (u.search || '') + u.hash);
            } catch (e) {}
        })();
    });
})();

/* Diagnostics = quickfix list (docs/quickfix-diagnostics.md).
   Two modes over one render component:
   - note mode: the build-time records embedded in #nm-review of this page;
   - list mode: records from a quickfix source named by ?qf= (file:<rel> | adhoc:<id>),
     or automatically for a page that IS a quickfix file (meta.quickfix_file).
   In list mode, records pointing at the current note behave like note mode (jump,
   gutter marks); other records are an index: clicking navigates to that note
   carrying ?qf= so the list follows the user across notes. */
(function () {
  var LINE_RE = /^(.*?):(\\d+):(\\d+):\\s*(\\w+):\\s*([\\s\\S]*)$/;
  var state = {qf: '', records: [], targets: null, currentPath: '', hiddenLevels: {error: false, warn: false, info: true}, loaded: false,
                done: {}, undone: {}, doneDirty: false,
               runtime: [], currentKey: '', lastLine: 0};
  function _dt(key, params, fallback) {
    return window.NmI18n ? window.NmI18n.t(key, params) : fallback;
  }
  function $(id) { return document.getElementById(id); }
  function param(name) {
    try { return new URLSearchParams(location.search).get(name) || ''; } catch (e) { return ''; }
  }
  function profile() { return window.NM_PROFILE || {}; }
  function prefix() { return window.NM_PREFIX || ''; }
  function embedded() {
    var el = $('nm-review');
    if (!el) return {lines: [], meta: {}};
    try { return JSON.parse(el.textContent || '{}') || {}; } catch (e) { return {lines: [], meta: {}}; }
  }
  function mk(rec) {
    rec.origin = rec.origin || 'build';
    rec.stale = false;
    rec.level = (rec.level === 'error' || rec.level === 'warn') ? rec.level : 'info';
    return rec;
  }
  function parseLine(ln, origin) {
    var m = LINE_RE.exec(ln);
    if (!m) return null;
    return mk({path: m[1], line: parseInt(m[2], 10) || 0, col: parseInt(m[3], 10) || 1,
               level: m[4], message: m[5], origin: origin});
  }
  function sourceLines() {
    try {
      var el = $('nm-source-json');
      return el ? JSON.parse(el.textContent).split('\\n') : [];
    } catch (e) { return []; }
  }
  function isListMode() { return !!state.qf; }
  /* quickfix 模式跨页跳转时，级别开关随会话保持（每页都是同一份列表） */
  var LV_KEY = 'nm-qf-levels';
  function persistLevels() { try { sessionStorage.setItem(LV_KEY, JSON.stringify(state.hiddenLevels)); } catch (e) {} }
  function restoreLevels() {
    try { var v = sessionStorage.getItem(LV_KEY); if (v) { var o = JSON.parse(v); if (o && typeof o === 'object') state.hiddenLevels = o; } } catch (e) {}
  }
  function relMatchesCurrent(path) {
    var p = path.replace(/\\\\/g, '/');
    if (state.currentPath) return p === state.currentPath;
    var rel = String(profile().source_rel || '').replace(/\\\\/g, '/');
    return !!rel && p === rel;
  }
  function currentRecords() { return state.records.filter(function (r) { return relMatchesCurrent(r.path); }); }
  /* quickfix 语义：列表按源码行顺序排列（级别只是过滤），有“当前错误”概念，
     上一个/下一个沿行号走；修完一个保存刷新后，当前自动推进到行号不小于它的下一条。 */
  function byLine(a, b) {
    if (!!a.line !== !!b.line) return a.line ? -1 : 1;
    if (a.line !== b.line) return a.line - b.line;
    if (a.path !== b.path) return a.path < b.path ? -1 : 1;
    return 0;
  }
  function sortRecords(list) { return list.slice().sort(byLine); }
  /* 记录 key：quickfix 清单用清单序号（行号会随重定位变化，不能进 key——当前项、done 集合
     都靠 key 跨页保持）；笔记模式的构建期记录没有序号，沿用路径+行号+说明。 */
  function keyOf(r) {
    if (isListMode() || (r.seq !== undefined && r.seq !== null)) return (r.path || '') + '#' + (r.seq === undefined ? '' : r.seq) + '|' + r.col + '|' + r.message;
    return (r.path || '') + '|' + r.line + '|' + r.col + '|' + r.message;
  }
  /* 可导航的记录 = 本笔记显示中的记录（带行号、未过期）。级别开关只是显示开关：
     隐藏 info 时 j/cn 不走 info，显示时一起走；不是按级别硬排除。 */
  function navigable() {
    var pool = isListMode() ? state.records : currentRecords();   // quickfix：整份列表一路走过去，不分文件
    var list = pool.filter(function (r) { return r.line && !r.stale && !r.done && !state.hiddenLevels[r.level]; });
    /* quickfix 的顺序就是清单里的顺序（用户自己排的，如 nmr check 的输出）；笔记模式按行号 */
    return isListMode() ? list.slice().sort(function (a, b) { return (a.seq || 0) - (b.seq || 0); }) : sortRecords(list);
  }
  function isOtherFile(rec) { return !!rec.path && !relMatchesCurrent(rec.path); }
  function actionable() { return navigable(); }
  /* 没有可导航项时告诉用户为什么（通常是被级别开关全隐藏了），而不是毫无反应 */
  function explainNoTarget() {
    var all = currentRecords().filter(function (r) { return r.line && !r.stale; });
    var hiddenLevels = [];
    ['error', 'warn', 'info'].forEach(function (lv) { if (state.hiddenLevels[lv] && all.some(function (r) { return r.level === lv; })) hiddenLevels.push(lv); });
    var pos = document.querySelector('.nm-review-nav-pos');
    var doneN = (isListMode() ? state.records : currentRecords()).filter(function (r) { return r.done; }).length;
    if (pos && !all.length && doneN) {
      var old0 = pos.textContent;
      pos.textContent = _dt('renderer.diag.all_done', {n: doneN}, '全部处理完：' + doneN + ' 条已处理（x 可恢复当前条）');
      pos.classList.add('nm-review-nav-hint');
      clearTimeout(explainNoTarget._t);
      explainNoTarget._t = setTimeout(function () { pos.textContent = old0; pos.classList.remove('nm-review-nav-hint'); }, 4000);
      return null;
    }
    if (pos && hiddenLevels.length) {
      var old = pos.textContent;
      pos.textContent = _dt('renderer.diag.hidden_by_filter',
        {n: all.length, levels: hiddenLevels.join('/'), cmds: hiddenLevels.join(' ')},
        all.length + ' 条记录被级别开关隐藏（点 ' + hiddenLevels.join('/') + ' 按钮或 :filter ' + hiddenLevels.join(' ') + ' 显示）');
      pos.classList.add('nm-review-nav-hint');
      clearTimeout(explainNoTarget._t);
      explainNoTarget._t = setTimeout(function () { pos.textContent = old; pos.classList.remove('nm-review-nav-hint'); }, 4000);
    }
    return null;
  }
  function reconcileCurrent() {
    var act = actionable();
    if (!act.length) { state.currentKey = ''; return; }
    if (state.currentKey && act.some(function (r) { return keyOf(r) === state.currentKey; })) return;
    var next = null;
    if (state.currentKey) next = act.filter(function (r) { return r.line >= state.lastLine; })[0] || null;
    state.currentKey = keyOf(next || act[0]);
  }
  function currentRecord() {
    var k = state.currentKey;
    return actionable().filter(function (r) { return keyOf(r) === k; })[0] || null;
  }
  function setCurrent(rec) {
    if (!rec) return;
    state.currentKey = keyOf(rec); state.lastLine = rec.line;
  }
  function step(dir) {
    var act = actionable();
    if (!act.length) return explainNoTarget();
    var cur = currentRecord();
    var i = cur ? act.indexOf(cur) : -1;
    var rec = act[i + dir];
    if (!rec) {   // 不循环：quickfix 是按顺序一个个修的，走到头就是修完了
      if (!cur) rec = act[dir > 0 ? 0 : act.length - 1];
      else { explainEnd(dir); return null; }
    }
    setCurrent(rec);
    if (isDiagPage()) { renderList(); scrollCurrentIntoView(); return rec; }   // 浏览列表：随便移，Enter 才跳
    locate(rec); scrollCurrentIntoView();   // 源码可见时也要让列表里的当前项滚进视野（分屏里列表在旁边）
    return rec;
  }
  function explainEnd(dir) {
    var pos = document.querySelector('.nm-review-nav-pos');
    if (!pos) return;
    var old = pos.textContent;
    pos.textContent = dir > 0
      ? _dt('renderer.diag.at_last', null, '已经是最后一条（按顺序修完即结束，不循环）')
      : _dt('renderer.diag.at_first', null, '已经是第一条');
    pos.classList.add('nm-review-nav-hint');
    clearTimeout(explainEnd._t);
    explainEnd._t = setTimeout(function () { pos.textContent = old; pos.classList.remove('nm-review-nav-hint'); }, 2500);
  }
  /* :set quickfix_level=ewi / qfl? —— 级别显示开关的 Vim 风格写法 */
  function parseLevelSpec(spec) {
    var hl = {error: false, warn: false, info: false}, seen = false;
    String(spec || '').toLowerCase().split(/[\\s,]+/).forEach(function (w) {
      w = w.replace(/^no/, '');
      var lv = {e: 'error', error: 'error', err: 'error', w: 'warn', warn: 'warn', warning: 'warn', i: 'info', info: 'info'}[w];
      if (lv) { hl[lv] = false; seen = true; }
    });
    // 字母串形式：ewi / ei / e …（在 ewi 之外的字母忽略）
    var letters = String(spec || '').toLowerCase().replace(/[^ewi]/g, '');
    if (letters) { ['error', 'warn', 'info'].forEach(function (k) { hl[k] = true; }); letters.split('').forEach(function (c) { hl[{e: 'error', w: 'warn', i: 'info'}[c]] = false; }); seen = true; }
    return seen ? hl : null;
  }
  function levelSpec() {
    var s = '';
    if (!state.hiddenLevels.error) s += 'e';
    if (!state.hiddenLevels.warn) s += 'w';
    if (!state.hiddenLevels.info) s += 'i';
    return s;
  }
  function runSet(args) {
    var a = String(args || '').trim();
    var m = /^(quickfix_level|qfl)([=?])?(.*)$/.exec(a);
    if (!m) return {message: _dt('renderer.diag.set_only_qfl', null, '只能设置 quickfix_level（qfl），如 :set qfl=ewi'), error: true};
    if (m[2] === '?') return {message: 'quickfix_level=' + levelSpec(), error: false};
    if (!m[2]) return {message: 'quickfix_level=' + levelSpec(), error: false};
    var hl = m[3] === '' ? {error: false, warn: false, info: true} : parseLevelSpec(m[3]);
    if (!hl) return {message: _dt('renderer.diag.set_letters', null, '级别用字母：e/w/i（显示），如 ewi、ei；空值恢复默认 ew'), error: true};
    state.hiddenLevels = hl; persistLevels(); renderList();
    return {message: 'quickfix_level=' + levelSpec(), error: false};
  }
  /* 把当前项落到源码上：其他文件 → 跳到那页（qf + nm_path + nm_line，当前项随行）；诊断页（源码
     不可见）只移动列表；源码可见（分屏/源码页签）直接定位光标。 */
  /* quickfix 的使用习惯：列表上随便移，只有源码可见（分屏/源码页签）时移动才跟随定位，
     跨文件的跳转也只在那时发生；诊断页/渲染页上移动只换当前项。 */
  function sourceShown() {
    var body = document.body;
    return ($('nm-panel-source') || {}).classList.contains('active') || body.classList.contains('nm-split') || body.classList.contains('nm-split-diag');
  }
  function locate(rec) {
    if (!sourceShown()) { renderList(); scrollCurrentIntoView(); return rec; }
    if (isOtherFile(rec)) { persistCurrent(rec); navigate(rec); return rec; }
    goto(rec); renderList();
    return rec;
  }
  var CUR_KEY = 'nm-qf-current';
  function persistCurrent(rec) {
    try {
      sessionStorage.setItem(CUR_KEY, state.qf + '\\n' + keyOf(rec));
      /* 出发时是纯源码页签（没分屏）→ 到达后也落源码页签；否则落诊断分屏 */
      var srcTab = document.querySelector('.nm-tab[data-tab="source"]');
      var pureSource = srcTab && srcTab.classList.contains('active') && !document.body.classList.contains('nm-split') && !document.body.classList.contains('nm-split-diag');
      sessionStorage.setItem('nm-return-view', pureSource ? 'source' : 'split');
    } catch (e) {}
  }
  function takePersistedCurrent() {
    try {
      var v = sessionStorage.getItem(CUR_KEY) || '';
      sessionStorage.removeItem(CUR_KEY);
      var i = v.indexOf('\\n');
      if (i > 0 && v.slice(0, i) === state.qf) return v.slice(i + 1);
    } catch (e) {}
    return '';
  }
  /* 上一个/下一个：诊断页（源码不可见）上只在列表里移动当前项——这是“浏览错误列表”；
     源码可见（分屏）时同时把光标定位过去。Enter 在诊断页上才进入源码（诊断分屏）。 */
  function isDiagPage() { return window.NmEx ? window.NmEx.currentView() === 'warnings' : false; }
  function scrollCurrentIntoView() {
    var el = document.querySelector('.nm-review-item.current');
    if (el && el.scrollIntoView) { try { el.scrollIntoView({block: 'nearest'}); } catch (e) {} }
  }
  function activateCurrent() {
    var rec = currentRecord();
    if (!rec) return null;
    if (isDiagPage() && window.nmSetDiagSplit) window.nmSetDiagSplit(true);   // Enter = 进源码查看这条
    var r = locate(rec);
    /* 诊断分屏里 Enter：光标落到源码那一行并把焦点交给编辑器，接着就能改 */
    if (r && (document.body.classList.contains('nm-split-diag') || document.body.classList.contains('nm-split')) && window.__nmCM) {
      try { window.__nmCM.focus(); } catch (e) {}
    }
    return r;
  }
  function addRuntime(rec) {
    /* 浏览器端真实发生的渲染错误（如 mermaid）：按 key 去重，跨派生产物刷新保留 */
    rec.origin = 'runtime'; rec.path = state.currentPath || String(profile().source_rel || '');
    rec.col = rec.col || 1; rec.stale = false; rec.seq = 1e9;   // 运行时记录不在清单里：排到序列末尾
    if (state.runtime.some(function (r) { return r.key === rec.key; })) return;
    state.runtime.push(rec);
    if (state.loaded && !isListMode()) {   // quickfix 清单是用户给的；运行时记录渲染页已提供，不并入
      state.records.push(mk({path: rec.path, line: rec.line, col: rec.col, level: rec.level, message: rec.message, detail: rec.detail, origin: 'runtime'}));
      state.records.sort(byLine);
      reconcileCurrent();   // 浏览器端回灌的记录可能在加载后才到，当前项要重新对账
      renderList(); badge(); applyMarks();
    }
  }
  function otherRecords() { return state.records.filter(function (r) { return !relMatchesCurrent(r.path); }); }

  /* 漂移检测：带行文本快照的记录，当前行不一致则按文本重定位，仍失败标“已过期” */
  /* 文本相似度：归一化空白后的 bigram Dice 系数（0..1）。 tolerate 本行上的小改动。 */
  function normText(s) { return String(s || '').replace(/\\s+/g, ' ').trim(); }
  function similarity(a, b) {
    if (!a && !b) return 1;
    if (!a || !b || a === b) return a === b ? 1 : 0;
    var A = {}, B = {}, ga, i, inter = 0, na = 0, nb = 0;
    for (i = 0; i < a.length - 1; i++) { ga = a.substr(i, 2); if (A[ga] === undefined) { A[ga] = 1; na++; } }
    for (i = 0; i < b.length - 1; i++) { gb = b.substr(i, 2); if (B[gb] === undefined) { B[gb] = 1; nb++; } if (A[gb] !== undefined) inter++; }
    if (!na || !nb) return 0;
    return 2 * inter / (na + nb);
  }
  /* 定位指纹：[前一行, 本行, 后一行] + 原行号仲裁（docs/quickfix-diagnostics.md 2.5）。
     全文扫描打分：本行相似度 ×3 + 前后行相似度 − 离原行号的相对距离 ×0.5；
     本行相似度 < 0.5 的位置不考虑。相同文本的多行靠前后行区分，仍分不出时离原行号近者胜
     （修改造成的偏移通常只有几行，原行号是最强的先验）。找不到返回 0。 */
  function locateLine(lines, rec, priorLine) {
    var ctx = rec.ctx || [rec.ctx_prev || '', rec.line_text || '', rec.ctx_next || ''];
    var p = normText(ctx[0]), t = normText(ctx[1] || rec.line_text), n = normText(ctx[2]);
    if (!t) return 0;
    var N = lines.length, best = 0, bestScore = -Infinity, ref = priorLine || rec.line;
    for (var i = 0; i < N; i++) {
      var sL = similarity(t, normText(lines[i]));
      if (sL < 0.5) continue;
      var sP = p ? similarity(p, normText(lines[i - 1])) : 0.5;   // 没有前文（文件开头）算中性
      var sN = n ? similarity(n, normText(lines[i + 1])) : 0.5;
      var score = sL * 3 + sP + sN - Math.abs(i + 1 - ref) / Math.max(N, 1) * 0.5;
      if (score > bestScore + 1e-9) { bestScore = score; best = i + 1; }
    }
    return best;
  }
  /* “已处理”：清单是边定位边改的，用户修完这一条，锚点行本身变了、指纹找不到——这不是
     失效，是完成了。记录标 done（灰掉、不再导航），x 可恢复（恢复后行号照旧，不再重定位）。
     done / undone 都随列表存 sessionStorage，跨页不丢。 */
  var DONE_KEY = 'nm-qf-done', UNDONE_KEY = 'nm-qf-undone';
  function loadSet(key) {
    var o = {};
    try { var v = sessionStorage.getItem(key); if (v) JSON.parse(v).forEach(function (k) { o[k] = 1; }); } catch (e) {}
    return o;
  }
  function persistSet(key, set) {
    try { var a = Object.keys(set); if (a.length) sessionStorage.setItem(key, JSON.stringify(a)); else sessionStorage.removeItem(key); } catch (e) {}
  }
  function restoreDoneSets() { state.done = loadSet(DONE_KEY); state.undone = loadSet(UNDONE_KEY); state.doneDirty = false; }
  function persistDoneSets() { if (state.doneDirty) { persistSet(DONE_KEY, state.done); persistSet(UNDONE_KEY, state.undone); state.doneDirty = false; } }
  function toggleDone(rec) {
    if (!rec) return null;
    var k = keyOf(rec);
    if (state.done[k]) { delete state.done[k]; state.undone[k] = 1; rec.done = false; rec.stale = false; }
    else { state.done[k] = 1; delete state.undone[k]; rec.done = true; }
    state.doneDirty = true; persistDoneSets();
    if (rec.done) {   // 标记完成 → 当前项推进到清单里的下一条未处理
      var act = actionable();
      var nxt = isListMode() ? act.filter(function (r) { return (r.seq || 0) > (rec.seq || 0); })[0] : act.filter(function (r) { return r.line >= rec.line; })[0];
      if (nxt) setCurrent(nxt); else state.currentKey = keyOf(rec);
    } else setCurrent(rec);
    renderList(); badge(); applyMarks();
    return rec;
  }
  /* 两遍重定位：先给文本唯一的记录定位，用它们估出各处的净行偏移（用户改一处、后面全偏），
     再给文本不唯一/相似的记录以“原行号 + 邻近偏移”为先验去找。只靠原行号仲裁，改到几十行
     之后就偏到别处去了。 */
  function relocateAll(list) {
    var lines = sourceLines();
    var todo = list.filter(function (r) { return !state.done[keyOf(r)] && !state.undone[keyOf(r)] && r.line && normText(r.line_text || (r.ctx && r.ctx[1])); });
    if (!lines.length || !todo.length) { list.forEach(relocate); return; }
    var stripped = lines.map(function (s) { return normText(s); });
    var anchors = {};   /* 精确文本 → 记录数 */
    todo.forEach(function (r) { var a = normText(r.line_text || (r.ctx && r.ctx[1])); anchors[a] = (anchors[a] || 0) + 1; });
    var pinned = [];    /* 文件里唯一出现的精确匹配 {orig, found, rec} */
    todo.forEach(function (r) {
      var a = normText(r.line_text || (r.ctx && r.ctx[1]));
      if (anchors[a] > 1) return;
      var hits = [];
      for (var i = 0; i < stripped.length; i++) if (stripped[i] === a) hits.push(i + 1);
      if (hits.length === 1) pinned.push({orig: r.line, found: hits[0], rec: r});
    });
    function prior(line) {   /* 离 line 最近的已定位记录的偏移；没有就 0 */
      var best = null;
      for (var i = 0; i < pinned.length; i++) {
        var d = Math.abs(pinned[i].orig - line);
        if (!best || d < best.d) best = {d: d, shift: pinned[i].found - pinned[i].orig};
      }
      return best ? line + best.shift : line;
    }
    todo.forEach(function (r) {
      var k = keyOf(r);
      var pin = pinned.filter(function (x) { return x.rec === r; })[0];
      if (pin) { r.relocated = pin.found !== r.line; r.line = pin.found; return; }
      var found = locateLine(lines, r, prior(r.line));
      if (found) { r.relocated = found !== r.line; r.line = found; return; }
      r.done = true; state.done[k] = 1; state.doneDirty = true;
    });
  }
  function relocate(rec) {
    var k = keyOf(rec);
    if (state.done[k]) { rec.done = true; return; }
    if (state.undone[k]) return;   // 用户说这条还没处理完：行号照旧
    if (!rec.line || !normText(rec.line_text || (rec.ctx && rec.ctx[1]))) return;
    var lines = sourceLines();
    if (!lines.length) return;
    var found = locateLine(lines, rec);
    if (found) { rec.relocated = found !== rec.line; rec.line = found; return; }
    rec.done = true; state.done[k] = 1; state.doneDirty = true;
  }

  function loadNoteMode() {
    var data = embedded();
    state.qf = '';
    state.records = (data.lines || []).map(function (ln) { return parseLine(ln, 'build'); }).filter(Boolean);
    state.currentPath = '';
    return Promise.resolve();
  }
  function fetchJson(url) {
    return fetch(url, {cache: 'no-cache'}).then(function (r) {
      if (r.ok) return r.json();
      return r.text().then(function (txt) {
        var msg = 'HTTP ' + r.status;
        try { var j = JSON.parse(txt); if (j && j.error) msg = j.error; } catch (e) {}
        throw new Error(msg);
      });
    });
  }
  function postJson(url, body) {
    return fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})
      .then(function (r) { return r.text().then(function (txt) { try { return txt ? JSON.parse(txt) : {}; } catch (e) { return {}; } }); });
  }
  function loadListMode() {
    var qf = state.qf;
    var src = qf.indexOf('adhoc:') === 0 ? ['adhoc', qf.slice(6)] : ['file', qf.slice(5)];
    var proj = parseInt(profile().project_num, 10);   /* URL 里的工程序号；profile.project 是哈希 */
    var ready;
    if (src[0] === 'adhoc') {
      ready = fetchJson('/api/quickfix/' + encodeURIComponent(src[1])).then(function (data) {
        if (!data.ok && data.error) throw new Error(data.error);
        var lt = data.line_text || {};
        state.records = (data.lines || []).map(function (ln, i) {
          var r = parseLine(ln, 'adhoc'); if (r) { r.line_text = lt[String(i)] || ''; r.seq = i; r.ctx = (data.ctx || {})[String(i)] || null; } return r;
        }).filter(Boolean);
      });
    } else {
      var rel = src[1];
      var url = prefix() + '_index/quickfix/' + rel.replace(/\\.txt$/i, '.json').split('/').map(encodeURIComponent).join('/');
      ready = fetchJson(url).then(function (data) {
        state.records = (data.lines || []).map(function (ln, i) { var r = parseLine(ln, 'file'); if (r) r.seq = i; return r; }).filter(Boolean);
      });
    }
    state.currentPath = param('nm_path');
    return ready.then(function () {
      var paths = [];
      state.records.forEach(function (r) { if (paths.indexOf(r.path) < 0) paths.push(r.path); });
      if (!paths.length) { state.targets = {}; return; }
      var want = state.records.filter(function (r) { return r.line && !r.ctx; });
      return postJson('/api/quickfix/targets', {paths: paths, project: isNaN(proj) ? -1 : proj, id: src[0] === 'adhoc' ? src[1] : '',
                                                 records: want.map(function (r) { return {path: r.path, line: r.line}; })})
        .then(function (data) {
          state.targets = (data && data.targets) || {};
          /* 定位指纹（前一行/本行/后一行）：quickfix 文件的记录构建期没有快照，这里补 */
          (data && data.contexts || []).forEach(function (c, i) { if (c && want[i]) { want[i].ctx = c; if (!want[i].line_text) want[i].line_text = c[1] || ''; } });
        });
    }).catch(function (err) {
      state.records = []; state.targets = {}; state.error = String(err && err.message || err);
    });
  }
  /* quickfix 模式是会话状态（docs/quickfix-diagnostics.md 2.4）：URL 的 qf 优先（页内跳转
     带着它），否则沿用本标签页会话里的列表——侧栏点文件、nmr view、重建后的重载都不带 qf，
     模式不应因此中断；直到用户在页面上「放弃 quickfix 模式」。 */
  var QF_KEY = 'nm-qf';
  function load() {
    var meta = embedded().meta || {};
    var stored = '';
    try { stored = sessionStorage.getItem(QF_KEY) || ''; } catch (e) {}
    /* 页面本身是清单（meta.quickfix_file）不再自动进入列表模式：正文照常显示，由页面上的
       “作为 quickfix 清单处理”按钮（enterListMode）或 ?qf= 进入。 */
    state.qf = param('qf') || stored;
    try {
      if (state.qf) sessionStorage.setItem(QF_KEY, state.qf); else sessionStorage.removeItem(QF_KEY);
    } catch (e) {}
    var p = isListMode() ? loadListMode() : loadNoteMode();
    return p.then(function () {
      /* 漂移检测只对本笔记的记录：其他笔记的行文本在它们自己的页面里比 */
      restoreDoneSets();
      relocateAll(state.records.filter(function (r) { return relMatchesCurrent(r.path); }));
      persistDoneSets();
      /* 浏览器端运行时记录（本会话内已发生的渲染错误）并入 */
      state.runtime.forEach(function (r) {
        state.records.push(mk({path: r.path, line: r.line, col: r.col, level: r.level, message: r.message, origin: 'runtime'}));
      });
      state.records.sort(byLine);
      if (isListMode()) restoreLevels();
      state.records.forEach(function (r) { if (state.done[keyOf(r)]) r.done = true; });
      var persisted = takePersistedCurrent();
      if (persisted) { state.currentKey = persisted; state.lastLine = 0; }
      reconcileCurrent();
      state.loaded = true;
      try { document.body.classList.toggle('nm-qf', isListMode()); } catch (e) {}
      /* quickfix 模式下页签叫 quickfix，一眼分出“这份清单”与“本笔记的诊断” */
      var wtab = document.querySelector('.nm-tab[data-tab="warnings"]');
      if (wtab) {
        var label = wtab.querySelector('.nm-tab-label');
        if (!label) {
          label = document.createElement('span'); label.className = 'nm-tab-label';
          Array.prototype.slice.call(wtab.childNodes).forEach(function (n) { if (n.nodeType === 3) wtab.removeChild(n); });
          wtab.insertBefore(label, wtab.firstChild);
        }
        var tabKey = isListMode() ? 'renderer.tab.quickfix' : 'renderer.tab.diagnostics';
        label.setAttribute('data-i18n', tabKey);
        label.textContent = _dt(tabKey, null, isListMode() ? 'quickfix' : '诊断');
      }
    });
  }

  function goto(rec) {
    if (!rec.line || !window.__nmGotoSourceLine) return;
    setCurrent(rec);   // 显示中的 info 也是可导航记录（点一条就成当前项）
    var body = document.body;
    var sourceActive = ($('nm-panel-source') || {}).classList.contains('active');
    if (!sourceActive && !body.classList.contains('nm-split') && !body.classList.contains('nm-split-diag')) {
      if (window.nmSetDiagSplit) window.nmSetDiagSplit(true);
    }
    window.__nmGotoSourceLine(rec.line);
    if (window.__nmCM && rec.col > 1) {
      try { window.__nmCM.setCursor({line: Math.max(0, rec.line - 1), ch: Math.max(0, rec.col - 1)}); } catch (e) {}
    }
    showCurrent(rec);
  }
  /* 纯源码模式没有并排的列表：把当前记录写到状态栏，用户知道落在哪条上 */
  function showCurrent(rec) {
    var el = $('nm-source-status');
    if (!el) return;
    var name = (rec.path || '').replace(/\\\\/g, '/').split('/').pop();
    el.textContent = (rec.relocated ? _dt('renderer.diag.relocated_prefix', null, '（行号已重定位）') : '') + name + ':' + rec.line + ' [' + rec.level + '] ' + rec.message;
    el.title = el.textContent;
  }
  /* 索引记录：跳到目标笔记，并把当前列表（qf）与“它指涉的路径”一起带过去 */
  /* 返回跳转 URL（目标页 + qf + nm_path [+ nm_line]），目标不可达返回 null */
  function navigateUrl(rec) {
    var t = state.targets && state.targets[rec.path];
    if (!t || t.url === null || t.url === undefined) return null;
    var q = 'qf=' + encodeURIComponent(state.qf) + '&nm_path=' + encodeURIComponent(rec.path) +
            (rec.line ? '&nm_line=' + rec.line : '');
    return t.url + (t.url.indexOf('?') >= 0 ? '&' : '?') + q;
  }
  function navigate(rec) {
    var url = navigateUrl(rec);
    if (!url) { setStatus(_dt('renderer.diag.unreachable', {path: rec.path}, '该记录的源文件不在任何监控目录，也找不到文件：' + rec.path)); return; }
    location.href = url;
  }
  function setStatus(msg) {
    var el = $('nm-source-status'); if (el) el.textContent = msg;
  }
  function withQuery(parts) {
    var u = new URL(location.href);
    parts.forEach(function (kv) {
      if (kv[1] === null) u.searchParams.delete(kv[0]); else u.searchParams.set(kv[0], kv[1]);
    });
    return u.pathname + (u.search ? '?' + u.search : '') + u.hash;
  }

  function row(rec, clickable, onClick) {
    var el = document.createElement('div');
    el.className = 'nm-review-item ' + rec.level + (clickable ? ' has-line' : '') +
      (rec.stale ? ' stale' : '') + (rec.done ? ' done' : '') +
      (relMatchesCurrent(rec.path) ? '' : ' other') +
      (state.currentKey && keyOf(rec) === state.currentKey ? ' current' : '');
    var loc = document.createElement('span'); loc.className = 'nm-review-loc';
    var name = rec.path ? rec.path.split('/').pop() : '';
    loc.textContent = rec.line ? name + ':' + rec.line + (rec.col > 1 ? ':' + rec.col : '') : '—';   // quickfix 平铺列表每行都带文件名
    var lvl = document.createElement('span'); lvl.className = 'nm-review-lvl'; lvl.textContent = rec.level;
    var msg = document.createElement('span'); msg.className = 'nm-review-msg';
    var t = state.targets && state.targets[rec.path];
    var where = '';
    if (t && t.kind === 'project') where = _dt('renderer.diag.tag_project', {p: t.project}, '[工程 ' + t.project + '] ');
    else if (t && t.kind === 'external') where = _dt('renderer.diag.tag_external', null, '[外部] ');
    msg.textContent = (rec.origin === 'adhoc' ? _dt('renderer.diag.tag_adhoc', null, '[临时] ') : rec.origin === 'file' ? _dt('renderer.diag.tag_file', null, '[清单] ') : '') +
      where + (rec.done ? _dt('renderer.diag.tag_done', null, '[已处理] ') : rec.stale ? _dt('renderer.diag.tag_stale', null, '[已过期] ') : '') + (relMatchesCurrent(rec.path) ? '' : (rec.path ? rec.path + ' — ' : '')) + rec.message;
    el.appendChild(loc); el.appendChild(lvl); el.appendChild(msg);
    /* 记录可以带详情（如 mermaid 运行时错误附上真正送给渲染器的源码）：定位问题靠它，
       不用现场加调试代码。展开/选择详情文字不触发“点击定位”。 */
    if (rec.detail) {
      var det = document.createElement('details'); det.className = 'nm-review-detail';
      var sum = document.createElement('summary'); sum.textContent = _dt('renderer.err.details', null, '详情'); det.appendChild(sum);
      var pre = document.createElement('pre'); pre.textContent = rec.detail; det.appendChild(pre);
      det.addEventListener('click', function (ev) { ev.stopPropagation(); });
      el.appendChild(det);
    }
    if (clickable && onClick) { el.title = _dt('renderer.diag.click_to_jump', null, '点击定位'); el.addEventListener('click', onClick); }
    return el;
  }
  function renderList() {
    var host = $('nm-review-list');
    if (!host) return;
    host.innerHTML = '';
    var bar = document.createElement('div'); bar.className = 'nm-review-filters';
    var list = state.records;
    // 级别开关：error/warn 默认显示，info 默认隐藏；点按钮切换显示与否，序列始终按行
    if (!state.hiddenLevels) state.hiddenLevels = {error: false, warn: false, info: true};
    ['error', 'warn', 'info'].forEach(function (lv) {
      var n = list.filter(function (r) { return r.level === lv; }).length;
      if (!n) return;
      var b = document.createElement('button'); b.type = 'button';
      b.className = 'nm-review-filter' + (state.hiddenLevels[lv] ? '' : ' active');
      b.textContent = lv + ' ' + n;
      b.title = state.hiddenLevels[lv]
        ? _dt('renderer.diag.filter_show', {lv: lv}, '点击显示 ' + lv)
        : _dt('renderer.diag.filter_hide', {lv: lv}, '点击隐藏 ' + lv);
      b.addEventListener('click', function () { state.hiddenLevels[lv] = !state.hiddenLevels[lv]; persistLevels(); renderList(); });
      bar.appendChild(b);
    });
    if (!isListMode()) {
      var toggle = document.createElement('button'); toggle.type = 'button'; toggle.id = 'nm-diag-split-btn';
      toggle.className = 'nm-diag-split-btn' + (document.body.classList.contains('nm-split-diag') ? ' active' : '');
      toggle.textContent = _dt('renderer.diag.side_by_side', null, '与源码并排');
      toggle.title = _dt('renderer.diag.side_by_side_title', null, '源码与诊断列表左右并排，点记录直接定位到源码行');
      toggle.addEventListener('click', function () { if (window.nmSetDiagSplit) window.nmSetDiagSplit(!document.body.classList.contains('nm-split-diag')); });
      bar.appendChild(toggle);
    } else {
      var back = document.createElement('button'); back.type = 'button'; back.className = 'nm-diag-split-btn';
      back.textContent = _dt('renderer.diag.abandon_qf', null, '放弃 quickfix 模式');
      back.title = _dt('renderer.diag.abandon_qf_title', null, '退出列表模式：本标签页不再跟随这份列表，诊断页回到当前笔记的构建期记录');
      back.addEventListener('click', function () {
        try { sessionStorage.removeItem(QF_KEY); } catch (e) {}
        location.href = withQuery([['qf', null], ['nm_path', null], ['nm_line', null]]);
      });
      bar.appendChild(back);
    }
    /* 当前错误导航：‹ 上一个 · k/n · 下一个 ›（沿行号，循环） */
    var act = actionable();
    var anyRecords = currentRecords().some(function (r) { return r.line && !r.stale; });
    if (act.length || anyRecords) {   // 全被级别开关隐藏时也渲染导航条，用来放提示
      var cur = currentRecord();
      var k = cur ? act.indexOf(cur) + 1 : 0;
      var nav = document.createElement('div'); nav.className = 'nm-review-nav';
      var mkBtn = function (label, fn, title) {
        var b = document.createElement('button'); b.type = 'button'; b.className = 'nm-diag-split-btn'; b.textContent = label; b.title = title;
        b.addEventListener('click', fn); return b;
      };
      nav.appendChild(mkBtn(_dt('renderer.diag.prev_btn', null, '‹ 上一个'), function () { step(-1); }, _dt('renderer.diag.prev_title', null, '上一条（不循环）')));
      var pos = document.createElement('span'); pos.className = 'nm-review-nav-pos';
      pos.textContent = k ? (k + ' / ' + act.length) + (cur ? _dt('renderer.diag.pos_line', {line: cur.line}, '  行 ' + cur.line) : '')
        : (act.length ? _dt('renderer.diag.pos_count', {n: act.length}, act.length + ' 个问题') : _dt('renderer.diag.pos_all_hidden', null, '可切换的记录都被级别开关隐藏了（j/k 无目标；点 error/warn/info 按钮或 :filter 显示）'));
      nav.appendChild(pos);
      nav.appendChild(mkBtn(_dt('renderer.diag.next_btn', null, '下一个 ›'), function () { step(1); }, _dt('renderer.diag.next_title', null, '下一条（不循环）；修完一个保存后自动推进')));
      host.appendChild(nav);
    }
    host.appendChild(bar);
    if (state.error) {
      var err = document.createElement('div'); err.className = 'nm-review-item warn';
      err.textContent = _dt('renderer.diag.load_failed', {err: state.error}, '列表加载失败：' + state.error);
      host.appendChild(err); return;
    }
    var cur = sortRecords(currentRecords());
    var visible = function (r) { return !state.hiddenLevels[r.level]; };
    if (isListMode()) {
      /* quickfix：一份平铺的列表，顺序就是清单顺序，不分“本笔记/其他”；点一条 = 选中并跳过去 */
      var info = document.createElement('div'); info.className = 'nm-review-summary';
      var qfName = state.qf.indexOf('adhoc:') === 0
        ? _dt('renderer.diag.qf_adhoc_name', {id: state.qf.slice(6)}, '（临时 ' + state.qf.slice(6) + '）')
        : state.qf.slice(5);
      var otherN = state.records.filter(function (r) { return r.path && !relMatchesCurrent(r.path); }).length;
      info.textContent = _dt('renderer.diag.qf_summary', {name: qfName, total: list.length, other: otherN},
        'quickfix 列表 ' + qfName + '：共 ' + list.length + ' 条，' + otherN + ' 条在其他笔记');
      host.appendChild(info);
      state.records.slice().sort(function (a, b) { return (a.seq || 0) - (b.seq || 0); }).filter(visible).forEach(function (rec) {
        host.appendChild(row(rec, !!(rec.line && !rec.stale), rec.done ? (function (r) { return function () { setCurrent(r); toggleDone(r); }; })(rec) : function () { setCurrent(rec); locate(rec); }));
      });
    } else {
      // 单一序列按源码行排列，不分级别；级别只是显示开关（info 默认隐藏）
      cur.filter(visible).forEach(function (rec) {
        host.appendChild(row(rec, !!(rec.line && !rec.stale), rec.done ? (function (r) { return function () { setCurrent(r); toggleDone(r); }; })(rec) : function () { goto(rec); }));
      });
    }
    if (!list.length) {
      var empty = document.createElement('div'); empty.className = 'nm-review-item info';
      empty.textContent = isListMode()
        ? _dt('renderer.diag.list_empty', null, '列表为空')
        : _dt('renderer.diag.no_issues', null, '未发现问题');
      host.appendChild(empty);
    }
    renderSummaryText(cur);
    scrollCurrentIntoView();   /* 当前项始终在视野里：分屏里从源码 :cn 走到看不见的记录也能看到它 */
  }
  function renderSummaryText(scope) {
    var el = document.querySelector('.nm-warnings-panel > .nm-review-summary');
    if (!el) return;
    el.removeAttribute('data-i18n');
    var n = {error: 0, warn: 0, info: 0};
    scope.forEach(function (r) { n[r.level] = (n[r.level] || 0) + 1; });
    el.textContent = 'error ' + n.error + ' · warn ' + n.warn + ' · info ' + n.info + (isListMode() ? _dt('renderer.diag.this_note_suffix', null, '（本笔记）') : '');
  }
  function badge() {
    var tab = document.querySelector('.nm-tab[data-tab="warnings"]');
    if (!tab) return;
    var old = tab.querySelector('.nm-tab-badge'); if (old) old.parentNode.removeChild(old);
    var n = currentRecords().filter(function (r) { return r.level === 'error' && !r.stale && !r.done; }).length;
    if (n > 0) { var b = document.createElement('span'); b.className = 'nm-tab-badge'; b.textContent = String(n); tab.appendChild(b); }
  }
  function applyMarks() {
    var cm = window.__nmCM;
    if (!cm || !cm.setGutterMarker) return;
    try { cm.setOption('gutters', ['CodeMirror-linenumbers', 'nm-review-gutter']); } catch (e) {}
    if (applyMarks.markedLines) {
      applyMarks.markedLines.forEach(function (l) {
        try { cm.setGutterMarker(l, 'nm-review-gutter', null);
              cm.removeLineClass(l, 'background', 'nm-review-line-warn');
              cm.removeLineClass(l, 'background', 'nm-review-line-error'); } catch (e) {}
      });
    }
    applyMarks.markedLines = [];
    var marks = {};
    state.records.forEach(function (rec) {
      if (rec.level === 'info' || !rec.line || rec.stale || rec.done || !relMatchesCurrent(rec.path)) return;
      var l = rec.line - 1;
      if (l >= cm.lineCount()) return;
      if (!marks[l] || rec.level === 'error') marks[l] = rec;
    });
    Object.keys(marks).forEach(function (l) {
      var rec = marks[l], line = parseInt(l, 10);
      var el = document.createElement('span');
      el.className = 'nm-review-mark ' + rec.level; el.textContent = rec.level === 'error' ? '×' : '!';
      el.title = rec.message;
      cm.setGutterMarker(line, 'nm-review-gutter', el);
      cm.addLineClass(line, 'background', 'nm-review-line-' + rec.level);
      applyMarks.markedLines.push(line);
    });
  }
  function openFromHashOrLine() {
    var h = String(location.hash || '');
    var line = 0;
    if (h.indexOf('#nm-review') === 0) line = parseInt(h.split('=')[1] || '0', 10) || 0;
    if (!line) line = parseInt(param('nm_line'), 10) || 0;
    var wantList = h.indexOf('#nm-review') === 0 || !!param('nm_line') || (!!param('qf') && !param('nm_path'));
    if (!wantList && !line) return;
    var from = '';
    try { from = sessionStorage.getItem('nm-return-view') || ''; if (from) sessionStorage.removeItem('nm-return-view'); } catch (e) {}
    if (from === 'source') {
      /* 从纯源码模式跳过来：落源码页签，当前记录显示在状态栏 */
      window.__nmSourceJump = true;   // 本次页签点击不参与“渲染→源码位置同步”，光标由记录决定
      var st = document.querySelector('.nm-tab[data-tab="source"]'); if (st) st.click();
    } else {
      var tab = document.querySelector('.nm-tab[data-tab="warnings"]');
      if (tab) tab.click();
      if (window.nmSetDiagSplit) window.nmSetDiagSplit(true);
    }
    if (!line) return;
    var rec = state.records.filter(function (r) { return r.path && relMatchesCurrent(r.path) && r.line === line && !r.stale; })[0] || currentRecords().filter(function (r) { return r.line === line && !r.stale; })[0];
    if (!rec) return;
    var n = 0;
    (function waitCm() {
      if (window.__nmCM && window.__nmGotoSourceLine) { goto(rec); return; }
      if (++n < 40) setTimeout(waitCm, 500);
    })();
  }
  /* 页面上的“作为 quickfix 清单处理”：本文件自己的索引（file:<相对路径>）进入列表模式，
     不整页跳转——重载列表、改页签名、URL 换成带 qf 的、分屏展示列表 + 源码。 */
  function enterListMode(rel) {
    rel = String(rel || '').replace(/\\\\/g, '/').replace(/^\\/+/, '');
    if (!rel) return false;
    state.qf = 'file:' + rel;
    try { sessionStorage.setItem(QF_KEY, state.qf); } catch (e) {}
    try { history.replaceState(null, '', withQuery([['qf', state.qf]])); } catch (e) {}
    document.body.classList.add('nm-qf');
    return load().then(function () {
      renderList(); badge(); applyMarks();
      var wtab = document.querySelector('.nm-tab[data-tab="warnings"]');
      if (wtab) wtab.click();
      if (window.nmSetDiagSplit) window.nmSetDiagSplit(true);
      return true;
    });
  }
  document.addEventListener('click', function (ev) {
    var btn = ev.target && ev.target.closest ? ev.target.closest('[data-nm-qf-open]') : null;
    if (!btn) return;
    ev.preventDefault();
    enterListMode(btn.getAttribute('data-nm-qf-open'));
  });
  window.nmDiag = {
    reload: function () {
      load().then(function () { renderList(); badge(); applyMarks(); });
    },
    enterListMode: enterListMode,
    navigateUrl: navigateUrl,
    addRuntime: addRuntime,
    next: function () { return step(1); },
    prev: function () { return step(-1); },
    activate: activateCurrent,
    /* :set quickfix_level 的实现（CodeMirror.Vim 的选项回调直接调这里，不经名称空间——
       分屏里 :set 是编辑器自己的命令，走名称空间会绕回 CodeMirror） */
    setLevels: runSet,
    levelSpec: levelSpec,
    toggleDone: toggleDone,
    current: currentRecord,
    actionable: actionable,
    state: state,
  };
  /* 兼容旧名：保存后的派生产物统一刷新调用它 */
  window.nmReview = window.nmDiag;
  /* 诊断视图名称空间（docs/command-namespaces.md 2.3）：quickfix 风格命令。
     分屏里同样可用（分屏 = 源码表 ∪ 诊断表）。 */
  /* first/last/goto 与 next/prev 同一规则：诊断页上只移动当前项，源码可见时定位光标 */
  function jumpTo(rec) {
    if (!rec) return null;
    setCurrent(rec);
    return locate(rec);
  }
  function registerDiagCommands() {
    if (!window.NmEx) return;
    var NmEx = window.NmEx;
    var noRecErr = function () { return {message: _dt('renderer.diag.no_records', null, '没有问题记录'), error: true}; };
    NmEx.define('warnings', ['next', 'cn'], function () { var r = step(1); return r ? null : (actionable().length ? null : noRecErr()); }, {usage: _dt('renderer.diag.usage_next', null, '下一条问题（不循环，走到头即修完）')});
    NmEx.define('warnings', ['prev', 'cp'], function () { var r = step(-1); return r ? null : (actionable().length ? null : noRecErr()); }, {usage: _dt('renderer.diag.usage_prev', null, '上一条问题（不循环）')});
    NmEx.define('warnings', ['set'], runSet, {usage: _dt('renderer.diag.usage_set', null, 'set quickfix_level=ewi（缩写 qfl）：选择显示的级别，set qfl? 查询'), args: true});
    NmEx.define('warnings', ['first', 'cfirst'], function () { var act = actionable(); return jumpTo(act[0] || null) ? null : noRecErr(); }, {usage: _dt('renderer.diag.usage_first', null, '第一条')});
    NmEx.define('warnings', ['last', 'clast'], function () { var act = actionable(); return jumpTo(act[act.length - 1] || null) ? null : noRecErr(); }, {usage: _dt('renderer.diag.usage_last', null, '最后一条')});
    NmEx.define('warnings', ['goto', 'cc'], function (args) {
      var act = actionable(); var n = parseInt(args, 10);
      var rec = isNaN(n) ? currentRecord() : act[n - 1];
      if (!rec) {
        var which = isNaN(n) ? _dt('renderer.diag.cur_word', null, '当前') : n;
        return {message: _dt('renderer.diag.no_nth', {n: which}, '没有第 ' + which + ' 条问题'), error: true};
      }
      jumpTo(rec); return null;
    }, {usage: _dt('renderer.diag.usage_goto', null, '跳到第 n 条（省略 n 为当前）'), args: true});
    NmEx.define('warnings', ['filter'], function (args) {
      var lv = String(args || '').trim().toLowerCase();
      if (!state.hiddenLevels) state.hiddenLevels = {error: false, warn: false, info: true};
      if (!lv) {
        var shown = ['error', 'warn', 'info'].filter(function (k) { return !state.hiddenLevels[k]; }).join(' ');
        var hidden = ['error', 'warn', 'info'].filter(function (k) { return state.hiddenLevels[k]; }).join(' ');
        return {message: _dt('renderer.diag.filter_status', {shown: shown, hidden: hidden}, '显示中: ' + shown + '；隐藏: ' + hidden), error: false};
      }
      if (lv !== 'error' && lv !== 'warn' && lv !== 'info') return {message: _dt('renderer.diag.filter_bad_lv', null, '级别只能是 error/warn/info'), error: true};
      state.hiddenLevels[lv] = !state.hiddenLevels[lv];
      persistLevels(); renderList();
      return {message: state.hiddenLevels[lv] ? _dt('renderer.diag.filter_hidden', {lv: lv}, '隐藏 ' + lv) : _dt('renderer.diag.filter_shown', {lv: lv}, '显示 ' + lv), error: false};
    }, {usage: _dt('renderer.diag.usage_filter', null, '不带参数列出级别开关；filter info 切换 info 显示'), args: true});
    NmEx.define('warnings', ['split'], function () {
      if (!window.nmSetDiagSplit) return {message: _dt('renderer.diag.no_split', null, '本页没有诊断分屏'), error: true};
      window.nmSetDiagSplit(!document.body.classList.contains('nm-split-diag'));
      return null;
    }, {usage: _dt('renderer.diag.usage_split', null, '切换与源码并排')});
    NmEx.define('warnings', ['abandon', 'qa'], function () {
      if (!state.qf) return {message: _dt('renderer.diag.not_in_qf', null, '当前不在 quickfix 模式'), error: true};
      try { sessionStorage.removeItem('nm-qf'); } catch (e) {}
      location.href = withQuery([['qf', null], ['nm_path', null], ['nm_line', null]]);
      return null;
    }, {usage: _dt('renderer.diag.usage_abandon', null, '放弃 quickfix 模式，回到本笔记的诊断')});
    NmEx.define('warnings', ['q', 'quit'], function () {
      var tab = document.querySelector('.nm-tab[data-tab="render"]');
      if (tab) tab.click();
      return null;
    }, {usage: _dt('renderer.diag.usage_quit', null, '退出诊断视图，回到渲染')});
  }
  /* 分屏里诊断列表获得焦点时的单键：j/k 切换当前问题，Enter 定位，n/p 同 j/k */
  /* 诊断视图键位：诊断页签激活时是页面级的（j/k/n/p 切换当前问题、Enter 进源码）；
     诊断分屏里这些单键属于编辑器，只有列表获得焦点时才生效（点一下列表）。 */
  function listKeys() {
    if (document.body.dataset.nmDiagKeys) return;
    document.body.dataset.nmDiagKeys = '1';
    var host = document.getElementById('nm-review-list');
    if (host) {
      host.setAttribute('tabindex', '0');
      host.addEventListener('focus', function () { host.classList.add('nm-review-list-focus'); });
      host.addEventListener('blur', function () { host.classList.remove('nm-review-list-focus'); });
    }
    function onDiagKey(ev) {
      if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
      var view = window.NmEx ? window.NmEx.currentView() : document.body.getAttribute('data-nm-view');
      var inList = !!(host && (ev.target === host || (host.compareDocumentPosition && (host.compareDocumentPosition(ev.target) & 8) === 8)));
      var pageLevel = view === 'warnings';
      if (!pageLevel && !((view === 'split' || view === 'split-diag') && inList)) return;
      var t = ev.target;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || (t.closest && t.closest('.CodeMirror, .cm-editor'))) && !inList) return;
      var k = ev.key;
      if (k === 'x') {   // 切换当前条的“已处理”
        ev.preventDefault(); ev.stopPropagation();
        if ('stopImmediatePropagation' in ev) ev.stopImmediatePropagation();
        var cur0 = currentRecord() || (state.records.filter(function (r) { return state.currentKey && keyOf(r) === state.currentKey; })[0]);
        toggleDone(cur0);
        return;
      }
      var handled = (k === 'j' || k === 'n' || k === 'ArrowDown') ? 1 : (k === 'k' || k === 'p' || k === 'ArrowUp') ? -1 : (k === 'Enter' ? 0 : null);
      if (handled === null) return;
      ev.preventDefault(); ev.stopPropagation();
      if ('stopImmediatePropagation' in ev) ev.stopImmediatePropagation();
      if (handled === 0) activateCurrent(); else step(handled);
    }
    if (window.NmKeys) window.NmKeys.register('info', onDiagKey, {priority: 10});
    else document.addEventListener('keydown', onDiagKey, true);
  }
  window.addEventListener('hashchange', openFromHashOrLine);
  function ready(fn) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', fn); else fn();
  }
  ready(function () {
    var tab0 = document.querySelector('.nm-tab.active');
    if (tab0) document.body.setAttribute('data-nm-view', tab0.getAttribute('data-tab') || 'render');
    registerDiagCommands();
    listKeys();
    /* 诊断分屏里 :wq 保存会整页重载：用户是从诊断页来的，重载后回到诊断页签 */
    try {
      if (sessionStorage.getItem('nm-return-view') === 'warnings') {
        sessionStorage.removeItem('nm-return-view');
        var wt0 = document.querySelector('.nm-tab[data-tab="warnings"]');
        if (wt0) setTimeout(function () { wt0.click(); }, 0);
      }
    } catch (e) {}
    load().then(function () {
      renderList(); badge(); listKeys(); openFromHashOrLine();
      if (window.NmI18n && typeof window.NmI18n.onChange === 'function') {
        window.NmI18n.onChange(function () {
          renderList();
          registerDiagCommands();
        });
      }
      var n = 0;
      var poll = setInterval(function () {
        if (window.__nmCM) { applyMarks(); clearInterval(poll); }
        else if (++n > 40) clearInterval(poll);
      }, 500);
    });
  });
})();

/* Document tab shortcuts: Ctrl/⌘+Alt+1/2/3, with C as a source fallback. */
(function () {
    var TAB_KEYS = {
        Digit1: 'render', Digit2: 'source', Digit3: 'warnings',
        KeyC: 'source'
    };
    function onTabKey(event) {
        if (!(event.ctrlKey || event.metaKey) || !event.altKey || event.shiftKey) return;
        var name = TAB_KEYS[String(event.code || '')];
        if (!name) return;
        var tab = document.querySelector('.nm-tab[data-tab="' + name + '"]');
        if (!tab) return;
        event.preventDefault();
        tab.click();
        if (name === 'source' && window.__nmCM) {
            setTimeout(function () { window.__nmCM.focus(); }, 0);
        }
    }
    if (window.NmKeys) window.NmKeys.register('global', onTabKey);
    else document.addEventListener('keydown', onTabKey);
})();

/* Collapsible sidebar: width 0 and a floating button to bring it back (给源码/诊断让宽度)。 */
(function initSidebarCollapse() {
    var sidebar = document.querySelector('.nm-sidebar');
    if (!sidebar || document.getElementById('nm-sidebar-toggle')) return;
    var KEY = 'nm-sidebar-collapsed';
    var hide = document.createElement('button'); hide.type = 'button'; hide.id = 'nm-sidebar-toggle';
    hide.className = 'nm-sidebar-toggle'; hide.textContent = '«';
    hide.setAttribute('data-i18n-title', 'renderer.sidebar.collapse_title');
    hide.title = window.NmI18n ? window.NmI18n.t('renderer.sidebar.collapse_title') : '收起侧边栏（给内容让出宽度）';
    var show = document.createElement('button'); show.type = 'button'; show.id = 'nm-sidebar-show';
    show.className = 'nm-sidebar-show'; show.textContent = '»';
    show.setAttribute('data-i18n-title', 'renderer.sidebar.expand_title');
    show.title = window.NmI18n ? window.NmI18n.t('renderer.sidebar.expand_title') : '展开侧边栏';
    function apply(on) {
        document.body.classList.toggle('nm-sidebar-collapsed', !!on);
        try { localStorage.setItem(KEY, on ? '1' : '0'); } catch (e) {}
        setTimeout(function () { if (window.__nmCM && window.__nmCM.refresh) window.__nmCM.refresh(); }, 60);
    }
    hide.addEventListener('click', function () { apply(true); show.focus(); });
    show.addEventListener('click', function () { apply(false); hide.focus(); });
    window.nmToggleSidebar = function (on) { apply(typeof on === 'boolean' ? on : !document.body.classList.contains('nm-sidebar-collapsed')); };
    /* 热键 Ctrl/⌘+Alt+B（与 Ctrl/⌘+Alt+S 分屏、Ctrl/⌘+Alt+1/2/3 页签同一族） */
    function onSidebarKey(event) {
        if (event.repeat || event.shiftKey) return;
        if (!(event.ctrlKey || event.metaKey) || !event.altKey) return;
        if (String(event.code || event.key || '').replace(/^Key/, '').toLowerCase() !== 'b') return;
        event.preventDefault(); event.stopPropagation();
        window.nmToggleSidebar();
    }
    if (window.NmKeys) window.NmKeys.register('global', onSidebarKey);
    else document.addEventListener('keydown', onSidebarKey, true);
    (document.querySelector('.nm-sidebar-crumbs') || sidebar).appendChild(hide);
    document.body.appendChild(show);
    var want = false;
    try { want = localStorage.getItem(KEY) === '1'; } catch (e) {}
    if (want) apply(true);
})();

/* Resizable sidebar.  Width is global per browser and survives navigation. */
(function initSidebarResizer() {
    var resizer = document.getElementById('nm-sidebar-resizer');
    if (!resizer) return;
    var KEY = 'nm-sidebar-width';
    var MIN = 220;
    var MAX = 600;
    var dragging = false;
    function maxWidth() {
        return Math.max(MIN, Math.min(MAX, window.innerWidth - 360));
    }
    function setWidth(width, persist) {
        width = Math.round(Math.max(MIN, Math.min(maxWidth(), width)));
        document.documentElement.style.setProperty('--nm-sidebar-width', width + 'px');
        resizer.setAttribute('aria-valuenow', String(width));
        resizer.setAttribute('aria-valuemin', String(MIN));
        resizer.setAttribute('aria-valuemax', String(maxWidth()));
        if (persist) {
            try { localStorage.setItem(KEY, String(width)); } catch (e) {}
        }
        return width;
    }
    function readWidth() {
        try {
            var value = parseInt(localStorage.getItem(KEY), 10);
            return isNaN(value) ? 280 : value;
        } catch (e) {
            return 280;
        }
    }
    setWidth(readWidth(), false);
    function stopDrag() {
        if (!dragging) return;
        dragging = false;
        document.body.classList.remove('nm-sidebar-resizing');
        var current = parseInt(
            document.documentElement.style.getPropertyValue('--nm-sidebar-width'), 10
        );
        if (!isNaN(current)) {
            try { localStorage.setItem(KEY, String(current)); } catch (e) {}
        }
    }
    resizer.addEventListener('pointerdown', function (event) {
        if (event.button !== 0) return;
        dragging = true;
        document.body.classList.add('nm-sidebar-resizing');
        try { resizer.setPointerCapture(event.pointerId); } catch (e) {}
        event.preventDefault();
    });
    document.addEventListener('pointermove', function (event) {
        if (!dragging) return;
        setWidth(event.clientX, false);
        event.preventDefault();
    });
    document.addEventListener('pointerup', stopDrag);
    document.addEventListener('pointercancel', stopDrag);
    resizer.addEventListener('dblclick', function () {
        setWidth(280, true);
    });
    resizer.addEventListener('keydown', function (event) {
        var current = parseInt(
            document.documentElement.style.getPropertyValue('--nm-sidebar-width'), 10
        ) || 280;
        var step = event.shiftKey ? 32 : 8;
        var next = null;
        if (event.key === 'ArrowLeft') next = current - step;
        else if (event.key === 'ArrowRight') next = current + step;
        else if (event.key === 'Home') next = 280;
        if (next === null) return;
        event.preventDefault();
        setWidth(next, true);
    });
    window.addEventListener('resize', function () {
        var current = parseInt(
            document.documentElement.style.getPropertyValue('--nm-sidebar-width'), 10
        );
        if (!isNaN(current)) setWidth(current, false);
    });
})();

"""

# 共用页面 id/EventSource 引导脚本：维护 window.name 中的 tab id，并上报活跃时间。
_DEFAULT_JS = _DEFAULT_JS.replace("__NM_CLIENT_BOOTSTRAP__", CLIENT_BOOTSTRAP_JS)
