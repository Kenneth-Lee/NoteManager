"""冷启动时用于判断是否需要 full_build 的源树摘要（scan_manifest.json）。"""

from __future__ import annotations

import datetime
import hashlib
import json
import logging
from pathlib import Path

from notemanager import __version__
from notemanager.scanner import FileInfo, scan_directory

logger = logging.getLogger(__name__)

MANIFEST_VERSION = 3   # v3 起 manifest 带逐文件摘要（分级重建用）
SCAN_MANIFEST_NAME = "scan_manifest.json"
RUNTIME_FINGERPRINT_SCHEMA = 2


def _compute_runtime_fingerprint() -> str:
    """Fingerprint the renderer/runtime code as loaded by this process.

    Third-party bundles (mermaid, KaTeX, CodeMirror, fonts) are intentionally
    excluded; they do not change during normal development and are large.
    """
    root = Path(__file__).resolve().parent
    h = hashlib.sha256()
    h.update(f"runtime-fingerprint-v{RUNTIME_FINGERPRINT_SCHEMA}".encode("utf-8"))
    h.update(b"\0")
    paths: list[Path] = []
    # Only modules that can affect generated HTML/index/static output should
    # invalidate every project.  Changing daemon/CLI code should not force a
    # full rebuild of all notes on the next `nmr start -r`.
    for name in (
        "builder.py",
        "overview.py",
        "scanner.py",
        "indexer.py",
        "assets.py",
        "ref_resolver.py",
        "web_client_js.py",
        "web.py",
    ):
        path = root / name
        if path.is_file():
            paths.append(path)
    renderer = root / "renderer"
    if renderer.is_dir():
        paths.extend(sorted(renderer.rglob("*.py")))
    assets = root / "renderer" / "assets"
    if assets.is_dir():
        paths.extend(sorted(assets.glob("nm-*.js")))
        paths.extend(sorted(assets.glob("preformatted.css")))
    for path in paths:
        try:
            rel = path.relative_to(root).as_posix()
            data = path.read_bytes()
        except OSError:
            continue
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()


# Captured once, at import time.  A long-running daemon may keep old renderer
# modules in memory while the source files on disk have already changed; reading
# those files during a later build would stamp the *new* code fingerprint onto
# pages rendered with the *old* code, making the next restart skip the rebuild.
_RUNTIME_FINGERPRINT = _compute_runtime_fingerprint()


def runtime_fingerprint() -> str:
    """Return the runtime fingerprint captured when this process imported code.

    Third-party bundles (mermaid, KaTeX, CodeMirror, fonts) are intentionally
    excluded; they do not change during normal development and are large.
    """
    return _RUNTIME_FINGERPRINT


def build_manifest_payload(project_root: Path, files: list[FileInfo]) -> dict:
    """由已扫描的 FileInfo 列表计算摘要（与 docs/快速统计缓存设计.md 一致）。

    v3 起带 ``files``：逐篇的相对路径 → [mtime_ns, size]，分级重建靠它算变化集；
    另带 ``ignore``：影响文件集合的忽略规则摘要（.nmrignore 内容 + 目录 mtime），
    让“只有忽略规则变了、文件集合没变”的情况也能被识别出来。"""
    root = project_root.resolve()
    lines: list[str] = []
    max_mtime_ns = 0
    for f in files:
        mtime_ns = int(f.mtime * 1_000_000_000)
        max_mtime_ns = max(max_mtime_ns, mtime_ns)
        lines.append(f"{f.rel_path.as_posix()}\0{mtime_ns}\0{f.size}\n")
    lines.sort()
    blob = "".join(lines).encode("utf-8")
    tree_rollup = hashlib.sha256(blob).hexdigest()

    root_stat = root.stat()
    r_ns = getattr(root_stat, "st_mtime_ns", int(root_stat.st_mtime * 1_000_000_000))
    root_anchor = f"{r_ns}:{root_stat.st_ino}"

    return {
        "version": MANIFEST_VERSION,
        "files": {
            f.rel_path.as_posix(): [
                int(f.mtime * 1_000_000_000),
                int(f.size),
            ]
            for f in files
        },
        "ignore_digest": ignore_digest(root),
        "generated_at": datetime.datetime.now().isoformat(),
        "tree_rollup": tree_rollup,
        "file_count": len(files),
        "max_mtime_ns": max_mtime_ns,
        "root_anchor": root_anchor,
        "engine": f"notemanager-{__version__}",
        "runtime_fingerprint": runtime_fingerprint(),
    }


def ignore_digest(root: Path) -> str:
    """忽略规则的摘要：工程根与各层 .nmrignore 的内容 + 目录 mtime。

    只是摘要，不是规则解析结果：用来判断“忽略规则可能变了”，真正生效与否由 scan_directory 决定。"""
    h = hashlib.sha256()
    try:
        for path in sorted(root.rglob(".nmrignore")):
            try:
                rel = path.relative_to(root).as_posix()
                h.update(rel.encode("utf-8"))
                h.update(b"\0")
                h.update(path.read_bytes())
                h.update(b"\0")
            except OSError:
                continue
    except OSError:
        pass
    return h.hexdigest()


def write_scan_manifest(nm_dir: Path, payload: dict) -> None:
    nm_dir.mkdir(parents=True, exist_ok=True)
    path = nm_dir / SCAN_MANIFEST_NAME
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def read_scan_manifest(nm_dir: Path) -> dict | None:
    path = nm_dir / SCAN_MANIFEST_NAME
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.warning("scan_manifest.json 损坏，将忽略: %s", path)
        return None


def live_payload_and_files(project_root: str | Path) -> tuple[dict, list[FileInfo]]:
    """扫描项目并返回摘要 + FileInfo 列表（单次遍历）。"""
    root = Path(project_root).resolve()
    files = scan_directory(root)
    return build_manifest_payload(root, files), files
