"""NoteManager daemon process.

Runs as a background process, listens on TCP for CLI commands
and on HTTP for web UI, manages watchers for all registered directories.
"""

import errno
import fnmatch
import inspect
import json
import logging
import os
import re
import secrets
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import datetime
import hashlib
import time
import shutil
import mimetypes
import unicodedata
import urllib.parse
from pathlib import Path, PurePosixPath
from urllib.parse import quote, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

from notemanager import __version__ as NOTEMANAGER_VERSION
from notemanager.protocol import (
    DEFAULT_HOST, DEFAULT_PORT, DEFAULT_UNIX_SOCKET, recv_command, send_response,
    send_command,
    use_unix_socket,
)
from notemanager.builder import full_build, _set_atomic_mode
from notemanager.encoding import read_source_text, SourceDecodeError
from notemanager.scan_manifest import (
    MANIFEST_VERSION,
    live_payload_and_files,
    read_scan_manifest,
    runtime_fingerprint,
)
from notemanager.watcher import start_watcher
from notemanager.watcher import suppress_path
from notemanager.web import broadcaster, notify_event
from notemanager.indexer import (
    filter_search_documents,
    parse_search_query,
    search_project_entries,
)
from notemanager.page_paths import page_rel_path
from notemanager import editor_launcher
from notemanager import config_store
from notemanager import i18n
from notemanager.renderer.rst_renderer import render_rst
from notemanager.renderer.md_renderer import render_md
from notemanager.renderer.txt_renderer import render_txt
from notemanager.renderer.template import wrap_html
from notemanager.scanner import SKIP_DIRS, is_ignored_path, load_ignore_rules
from notemanager.page_paths import page_rel_path

logger = logging.getLogger(__name__)


def _mark_index_dirty_safe(root: Path) -> None:
    """Best-effort dirty marker for callers that may be test fakes."""
    try:
        from notemanager.index_db import mark_dirty

        mark_dirty(root)
    except Exception:
        logger.debug("标记索引库 dirty 失败", exc_info=True)

DEFAULT_WEB_PORT = 19833

_ANNOTATION_BAD_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)


def _annotation_svg_error(text: str) -> str | None:
    """Return an error string for unsafe/invalid annotation SVG."""
    if len(text.encode("utf-8")) > 2 * 1024 * 1024:
        return i18n.t("daemon.svg.ann_too_large")
    if not text.strip().startswith("<svg") or "</svg>" not in text:
        return i18n.t("daemon.svg.invalid")
    lowered = text.lower()
    for bad in ("<script", "<foreignobject", "<iframe", "<object", "<embed",
                "javascript:"):
        if bad in lowered:
            return i18n.t("daemon.svg.disallowed_tag")
    if _ANNOTATION_BAD_RE.search(text):
        return i18n.t("daemon.svg.disallowed_event")
    return None

def _svg_asset_error(text: str) -> str | None:
    """Validate an SVG file written by the internal diagram editor."""
    if len(text.encode("utf-8")) > 8 * 1024 * 1024:
        return i18n.t("daemon.svg.file_too_large")
    stripped = text.lstrip()
    lowered = text.lower()
    if not (stripped.startswith("<svg") or stripped.startswith("<?xml")) or "</svg>" not in lowered:
        return i18n.t("daemon.svg.invalid")
    for bad in ("<script", "<foreignobject", "<iframe", "<object", "<embed",
                "javascript:"):
        if bad in lowered:
            return i18n.t("daemon.svg.disallowed_tag")
    if _ANNOTATION_BAD_RE.search(text):
        return i18n.t("daemon.svg.disallowed_event")
    return None


# 同标签页导航换页时的短暂重连宽限期（秒）：保留默认窗口角色，并吸收连续命令撞上换页的百毫秒缝隙。
WEB_MAIN_GRACE_SECONDS = 3.0
WEB_GRACE_SECONDS = 3.0
# 下发导航事件后同步等待客户端回传跳转 ACK（或完成换页重连）的最长耗时（秒）。
WEB_ACK_TIMEOUT_SECONDS = 1.5
# 窗口数上限（docs/窗口管理设计.md）：--new / 兜底要开新窗口时数一遍可计数窗口，达到上限就复用
# 最旧的并把它的 id 换掉。daemon 发出新窗口地址后先记进“开页中”表，页面登记或超时后删除，
# 否则连敲几次 --new 时每次数的都是“还没有新窗口”。
DEFAULT_MAX_WINDOWS = 6
WEB_OPENING_TTL_SECONDS = 60.0
# 自动生成的窗口 id：nm- 加 8～16 位十六进制（daemon 的 token_hex(4)/(8)，页面 bootstrap 的 12 位）。
# 不匹配的是用户经 --new ID 起的名字，不计入上限、也不被复用。
_AUTO_WINDOW_ID_RE = re.compile(r"^nm-[0-9a-f]{8,16}$")
# 可计数窗口的路径：临时页 /temp/<16 位 hex>.html，工程笔记页 /p/N/<相对路径>.html（首页 index.html 除外）。
_TEMP_PAGE_PATH_RE = re.compile(r"^/temp/[0-9a-f]{16}\.html$")
_NOTE_PAGE_PATH_RE = re.compile(r"^/p/\d+/.+\.html$")
_WEB_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _temp_renderer_fingerprint() -> str:
    """Fingerprint renderer sources to invalidate stale temp HTML cache.

    assets 目录整体参与哈希：临时页加载哪几个脚本只存在于 template.py 的
    引用清单里，新增/改名脚本时不需要同步维护这里的文件列表。
    """
    base = Path(__file__).resolve().parent
    files = [
        base / "renderer" / "md_renderer.py",
        base / "renderer" / "rst_renderer.py",
        base / "renderer" / "txt_renderer.py",
        base / "renderer" / "template.py",
        base / "renderer" / "export_template.py",
        # Temp pages load notemanager.js generated from builder._DEFAULT_JS.
        base / "builder.py",
        base / "web_client_js.py",
    ]
    assets_dir = base / "renderer" / "assets"
    if assets_dir.is_dir():
        for f in sorted(assets_dir.rglob("*")):
            if f.is_file():
                files.append(f)
    sig: list[str] = []
    for f in files:
        try:
            st = f.stat()
            sig.append(f"{f.name}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            sig.append(f"{f.name}:missing")
    raw = "|".join(sig).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:16]


def _temp_renderer_signature() -> str:
    """Compatibility wrapper for temp view render signature."""
    return _temp_renderer_fingerprint()

_PASTE_IMAGE_MAX_BYTES = 8 * 1024 * 1024
_IMPORT_ASSET_MAX_BYTES = 32 * 1024 * 1024
_IMPORT_BLOCKED_EXTS = frozenset({
    ".html", ".htm", ".xhtml", ".js", ".mjs", ".svg",
})
_IMPORT_IMAGE_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
})
_PASTE_IMAGE_TYPES: dict[str, str] = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


_SEARCH_CACHE_TTL_S = 30.0
_SEARCH_CACHE_MAX = 16


def _first_search_hit_open_url(
    project_idx: int,
    project_dir: Path,
    query: str,
    *,
    results: list[dict] | None = None,
    search_id: str = "",
) -> str | None:
    """当搜索结果唯一指向同一篇目标文档（或唯一目录）时返回首条命中的打开 URL；多篇文档命中返回 None，由前端展示列表。"""
    if results is None:
        results = search_project_entries(project_dir, query, limit=200)
    if not results:
        return None
    doc_bases: set[str] = set()
    for item in results:
        rel_item = (item.get("path") or "").strip()
        if not rel_item:
            continue
        if item.get("type") == "dir":
            doc_bases.add(rel_item)
        else:
            base_part = rel_item.partition("#")[0].strip().strip("/")
            if base_part:
                doc_bases.add(base_part)
        if len(doc_bases) > 1:
            return None
    if len(doc_bases) != 1:
        return None
    first = results[0]
    rel = (first.get("path") or "").strip()
    if not rel:
        return None
    base, _, frag = rel.partition("#")
    base = base.strip().strip("/")
    if not base:
        return None
    path_enc = "/".join(quote(seg, safe="") for seg in Path(base).parts)
    q_params = [f"q={quote(str(query), safe='')}", "nm_search=1"]
    line_start = first.get("line_start")
    if first.get("type") in ("grep", "dgrep") and line_start:
        q_params.append(f"highlight={quote(str(line_start), safe='')}")
    if search_id:
        q_params.append(f"nm_sid={quote(str(search_id), safe='')}")
    url = f"/p/{project_idx}/{path_enc}?{'&'.join(q_params)}"
    if frag:
        frag_enc = frag if frag.startswith("nm-dir=") else quote(frag, safe="")
        url += "#" + frag_enc
    return url

# 父进程等子进程写完索引再返回；首次 full_build 可能远超 1 分钟。
_DAEMON_PARENT_STARTUP_POLL_S = 0.2
_DAEMON_PARENT_STARTUP_MAX_STEPS = 6000  # ×0.2s ≈ 20 分钟
_DAEMON_STARTUP_FAIL_GRACE_STEPS = 50  # ×0.2s ≈ 10s

# CLI `_ensure_daemon` 轮询（与父进程等待同量级，避免 daemon 已在跑但构建未结束）
DAEMON_ENSURE_WAIT_STEPS = 2400  # ×0.5s ≈ 20 分钟

# Global config directory
HOME_NM_DIR = Path.home() / ".NoteManager"
CONFIG_FILE = HOME_NM_DIR / "config.json"
CONFIG_BACKUP_FILE = HOME_NM_DIR / "config.json.bak"
DAEMON_FILE = HOME_NM_DIR / "daemon.json"


def _text_display_width(text: str) -> int:
    """Width used by monospace/reST title adornments (CJK counts as 2)."""
    width = 0
    for ch in str(text):
        if unicodedata.combining(ch):
            continue
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def _default_config() -> dict:
    return {
        "directories": [],
        "port": DEFAULT_PORT,
        "web_port": DEFAULT_WEB_PORT,
        "max_windows": DEFAULT_MAX_WINDOWS,   # 窗口数上限（docs/窗口管理设计.md）；0 = 不限
    }


def _load_config() -> dict:
    """Load daemon config from ~/.NoteManager/config.json."""
    if not CONFIG_FILE.exists():
        return _default_config()
    data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise config_store.ConfigValidationError(i18n.t("config.err.top_not_object"))
    # 防线：配置文件里没有监控目录（曾经配置页保存会把这个键删掉），重启后一个目录都不监控。
    # 不自动恢复（用户可能真想全删），但把备份里的目录明确提示出来，让用户一眼能 nmr add 回来。
    if not data.get("directories") and CONFIG_BACKUP_FILE.is_file():
        try:
            bak = json.loads(CONFIG_BACKUP_FILE.read_text(encoding="utf-8"))
            dirs = [d for d in (bak.get("directories") or []) if isinstance(d, str) and Path(d).is_dir()]
            if dirs:
                logging.getLogger(__name__).warning(
                    "配置文件里没有监控目录，但上一版备份（%s）里有：%s；如需恢复：nmr add <目录>",
                    CONFIG_BACKUP_FILE, ", ".join(dirs))
        except (OSError, ValueError):
            pass
    return data


def _read_config_for_write() -> dict:
    text, _ = config_store.read_text(CONFIG_FILE)
    if text is None:
        return _default_config()
    return config_store.parse_config_text(text)


def _config_file_mode() -> int:
    try:
        return CONFIG_FILE.stat().st_mode & 0o777
    except OSError:
        return 0o600


def _write_config_data(config: dict) -> None:
    """Write a full config dict; caller holds CONFIG_WRITE_LOCK."""
    config_store.write_text_atomic(
        CONFIG_FILE, config_store.dump_config(config), mode=_config_file_mode(),
    )


from notemanager.links import TEMP_CODE_EXTS as _TEMP_CODE_EXTS, line_from_fragment as _line_from_fragment, NOTE_EXTS as _TEMP_NOTE_EXTS, first_line as _links_first_line, sign_path as _links_sign


def _backup_config() -> Path | None:
    return config_store.backup_file(CONFIG_FILE, CONFIG_BACKUP_FILE)


def _mutate_config_file(mutator, runtime_dirs: list[str] | None = None) -> dict | None:
    """Read the current file, apply *mutator*, and write it back atomically.

    Runtime operations (add/remove/default) use this instead of writing their
    possibly stale in-memory config, so a config-editor save is not clobbered.

    ``runtime_dirs``：监控目录归运行时所有（只在控制台/命令增减）。用户手改了文件里的
    directories 属于错误使用，程序任何一次写配置都把它重置为运行中的列表——否则下一次
    ``nmr add`` 会把手改的目录一起留在文件里，与运行实例冲突。
    """
    with config_store.CONFIG_WRITE_LOCK:
        try:
            current = _read_config_for_write()
        except (OSError, config_store.ConfigValidationError) as e:
            logger.error("读取配置文件失败，未写入: %s", e)
            return None
        if runtime_dirs is not None and current.get("directories") != runtime_dirs:
            current["directories"] = list(runtime_dirs)
        updated = mutator(current)
        if updated is None:
            updated = current
        try:
            _backup_config()
            _write_config_data(updated)
        except OSError as e:
            logger.error("写入配置文件失败: %s", e)
            return None
        return updated


def _cfg_add_directory(cfg: dict, directory: str) -> dict:
    dirs = cfg.get("directories")
    if not isinstance(dirs, list):
        dirs = []
    if directory not in dirs:
        dirs.append(directory)
    cfg["directories"] = dirs
    return cfg


def _cfg_remove_directory(cfg: dict, directory: str) -> dict:
    dirs = cfg.get("directories")
    if isinstance(dirs, list):
        cfg["directories"] = [d for d in dirs if d != directory]
    return cfg


def _cfg_set_default(cfg: dict, default_project: str) -> dict:
    cfg["default_project"] = default_project
    return cfg


def _write_daemon_info(pid: int, port: int, web_port: int,
                       transport: str, socket_path: str = "") -> None:
    """Write daemon runtime info (PID is valid while process is up)."""
    HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
    DAEMON_FILE.write_text(
        json.dumps({
            "pid": pid,
            "port": port,
            "web_port": web_port,
            "transport": transport,
            "socket_path": socket_path,
            "started": datetime.datetime.now().isoformat(),
        }, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _remove_daemon_info() -> None:
    """Remove daemon runtime info and the actual Unix socket (if any)."""
    info: dict = {}
    if DAEMON_FILE.exists():
        try:
            info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            info = {}
        try:
            DAEMON_FILE.unlink()
        except OSError:
            pass
    transport = info.get("transport")
    if transport == "unix" or (transport is None and use_unix_socket()):
        raw = info.get("socket_path") or str(DEFAULT_UNIX_SOCKET)
        try:
            Path(raw).unlink(missing_ok=True)
        except OSError:
            pass


def is_daemon_running() -> int | None:
    """Check if daemon is running. Returns PID or None."""
    if not DAEMON_FILE.exists():
        return None
    try:
        info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
        pid = info.get("pid")
        if pid and _pid_exists(pid):
            return pid
        _remove_daemon_info()
        return None
    except (json.JSONDecodeError, KeyError):
        return None


def _daemon_responded_startup_complete() -> bool:
    """True if we can reach the daemon and status says startup is finished."""
    if not is_daemon_running() or not DAEMON_FILE.exists():
        return False
    try:
        info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
        sock = info.get("socket_path", str(DEFAULT_UNIX_SOCKET))
        port = info.get("port", DEFAULT_PORT)
        resp = send_command(
            {"cmd": "status"},
            port=port,
            timeout=2,
            socket_path=sock,
        )
        if not resp.get("ok"):
            return False
        return resp["data"].get("startup_complete", True)
    except (ConnectionError, OSError, TimeoutError, json.JSONDecodeError, KeyError):
        return False


def get_daemon_web_port() -> int | None:
    """Get the web UI port of the running daemon."""
    if not DAEMON_FILE.exists():
        return None
    try:
        info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
        return info.get("web_port")
    except (json.JSONDecodeError, KeyError):
        return None


def _win32_kernel32():
    """Return kernel32 with explicit 64-bit HANDLE/DWORD/BOOL ctypes prototypes."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel32.TerminateProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    return kernel32


def _pid_exists(pid: int) -> bool:
    """Check if a process with given PID exists.

    On Windows, ``os.kill(pid, 0)`` is not a harmless existence probe: Python
    documents that any signal other than CTRL_C_EVENT/CTRL_BREAK_EVENT causes
    unconditional process termination. The parent startup check used it and
    killed the freshly-started daemon right after it wrote daemon.json.
    """
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            SYNCHRONIZE = 0x00100000
            STILL_ACTIVE = 259
            WAIT_OBJECT_0 = 0
            kernel32 = _win32_kernel32()
            handle = kernel32.OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid
            )
            has_sync = bool(handle)
            if not handle:
                handle = kernel32.OpenProcess(
                    PROCESS_QUERY_LIMITED_INFORMATION, False, pid
                )
            if not handle:
                # ERROR_ACCESS_DENIED means the process exists but is protected.
                return ctypes.get_last_error() == 5
            try:
                if has_sync:
                    wait_rc = kernel32.WaitForSingleObject(handle, 0)
                    if wait_rc == WAIT_OBJECT_0:
                        return False
                code = wintypes.DWORD()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return code.value == STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def terminate_process(pid: int, *, wait_seconds: float = 3.0) -> bool:
    """Force-terminate *pid* after a graceful stop timeout and return True once dead."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return True
    if pid <= 0 or not _pid_exists(pid):
        return True
    if os.name == "nt":
        try:
            PROCESS_TERMINATE = 0x0001
            SYNCHRONIZE = 0x00100000
            WAIT_OBJECT_0 = 0
            kernel32 = _win32_kernel32()
            handle = kernel32.OpenProcess(
                PROCESS_TERMINATE | SYNCHRONIZE, False, pid
            )
            has_sync = bool(handle)
            if not handle:
                handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
            if handle:
                try:
                    kernel32.TerminateProcess(handle, 1)
                    if has_sync:
                        wait_ms = max(0, int(wait_seconds * 1000))
                        if kernel32.WaitForSingleObject(handle, wait_ms) == WAIT_OBJECT_0:
                            return True
                finally:
                    kernel32.CloseHandle(handle)
        except Exception:
            pass
    else:
        try:
            import signal

            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return True
        except OSError:
            pass

    steps = max(1, int(wait_seconds / 0.05))
    for _ in range(steps):
        if not _pid_exists(pid):
            return True
        time.sleep(0.05)
    return not _pid_exists(pid)


_GREP_MAX_HITS = 5000


def _need_rebuild_on_startup(directory: str | Path) -> bool:
    """Whether a project needs full rebuild before watcher restore."""
    root = Path(directory).resolve()
    nm_dir = root / ".NoteManager"
    status_file = nm_dir / "status.json"
    search_index_file = nm_dir / "html" / "_index" / "search_index.json"
    if not status_file.is_file() or not search_index_file.is_file():
        return True

    try:
        status = json.loads(status_file.read_text(encoding="utf-8"))
        last_build_raw = status.get("last_build")
        last_build = datetime.datetime.fromisoformat(last_build_raw)
        built_file_count = int(status.get("file_count", -1))
    except (json.JSONDecodeError, ValueError, TypeError):
        return True

    saved = read_scan_manifest(nm_dir)
    if saved is not None:
        # 运行时指纹和 manifest 版本无关：旧版本 manifest（例如 version=2）也要拿来
        # 判断渲染器/模板/资源是否变过，否则升级后启动会误报“未检测到变更”，
        # 页面继续加载旧代码生成的 _static/*.js。
        saved_fp = saved.get("runtime_fingerprint")
        if saved_fp and saved_fp != runtime_fingerprint():
            return True

    # A directory mtime only changes when entries are added/removed.  Editing
    # an existing note, or replacing a renderer asset, must also invalidate the
    # cold-start shortcut.  The scan is cheap relative to a full build.
    try:
        live, _files = live_payload_and_files(root)
    except Exception:
        return True

    if (
        saved is not None
        and int(saved.get("version", -1)) == MANIFEST_VERSION
        and live["tree_rollup"] == saved.get("tree_rollup")
        and live["file_count"] == int(saved.get("file_count", -1))
        and live["file_count"] == built_file_count
    ):
        return False

    if saved is not None and int(saved.get("version", -1)) == MANIFEST_VERSION:
        return True

    if live["file_count"] != built_file_count:
        return True
    if not _files:
        return False

    return any(datetime.datetime.fromtimestamp(f.mtime) > last_build for f in _files)


def _write_source_atomic(path: Path, content: str) -> None:
    """Write a note source via temp + os.replace (no half-written source on crash)."""
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent),
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        _set_atomic_mode(tmp, path)
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


_TO_CHOICE_LIMIT = 40


def _to_fold(value: str) -> str:
    return unicodedata.normalize("NFKC", str(value or "")).casefold()


def _to_name_match_key(query: str, name: str):
    q = _to_fold(query)
    n = _to_fold(name)
    if not q or not n or q not in n:
        return None
    if q == n:
        return (2, 0, -len(name), name)
    return (1, -n.find(q), -len(name), name)


def _to_path_match_key(query: str, rel: str):
    """Match a case-insensitive contiguous substring of the relative path."""
    q = _to_fold(query)
    p = _to_fold(rel)
    if not q or not p or q not in p:
        return None
    name = _to_fold(PurePosixPath(rel).name)
    return (2 if q in name else 1, -p.find(q), -len(rel), rel)


def _to_project_candidate(index: int, directory: str, detail: str = "") -> dict:
    root = Path(directory)
    name = root.name
    return {
        "kind": "project",
        "project": index,
        "project_name": name,
        "path": "",
        "title": name,
        "detail": detail or i18n.t("daemon.to.project_detail", index=index),
        "url": f"/p/{index}/",
    }


def _to_note_candidate(index: int, root: Path, rel: str) -> dict:
    rel = Path(rel).as_posix()
    html_rel = page_rel_path(rel).as_posix()
    return {
        "kind": "note",
        "project": index,
        "project_name": root.name,
        "path": rel,
        "title": rel,
        "detail": i18n.t("daemon.to.note_detail", index=index, name=root.name),
        "url": f"/p/{index}/" + quote(html_rel, safe="/"),
    }


def _to_dir_candidate(index: int, root: Path, rel: str) -> dict:
    rel = Path(rel).as_posix()
    return {
        "kind": "dir",
        "project": index,
        "project_name": root.name,
        "path": rel,
        "title": rel + "/",
        "detail": i18n.t("daemon.to.dir_detail", index=index, name=root.name),
        "url": f"/p/{index}/#nm-dir={quote(rel, safe='')}",
    }


def _to_path_candidates(root: Path, index: int) -> list[dict]:
    """Enumerate note files and directories by name (never note body/index)."""
    rules = load_ignore_rules(root)
    out: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(root):
        parent = Path(dirpath)
        kept: list[str] = []
        for name in sorted(dirnames):
            if name in SKIP_DIRS:
                continue
            path = parent / name
            if is_ignored_path(root, path, is_dir=True, rules=rules):
                continue
            kept.append(name)
            out.append(_to_dir_candidate(index, root, path.relative_to(root).as_posix()))
        dirnames[:] = kept
        for name in sorted(filenames):
            path = parent / name
            if path.suffix.lower() not in (".md", ".rst", ".txt"):
                continue
            if is_ignored_path(root, path, is_dir=False, rules=rules):
                continue
            out.append(_to_note_candidate(index, root, path.relative_to(root).as_posix()))
    return out


def _to_path_matches(root: Path, index: int, query: str) -> list[dict]:
    query = str(query or "").replace("\\", "/").strip("/")
    if not query:
        return []
    scored = []
    for candidate in _to_path_candidates(root, index):
        key = _to_path_match_key(query, candidate["path"])
        if key is not None:
            scored.append((key, candidate))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [candidate for _, candidate in scored]


def _to_sort_path_candidates(query: str, candidates: list[dict]) -> list[dict]:
    query = str(query or "").replace("\\", "/").strip("/")
    return sorted(
        candidates,
        key=lambda c: _to_path_match_key(query, c["path"]) or (0, 0, 0, ""),
        reverse=True,
    )


def _to_project_matches(dirs: list[str], query: str) -> list[int]:
    scored = []
    for index, directory in enumerate(dirs):
        name = Path(directory).name
        key = _to_name_match_key(query, name)
        if key is not None:
            scored.append((key, index))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [index for _, index in scored]


def _to_exact_path_result(root: Path, index: int, rel: str):
    """Resolve an exact directory/note path before fuzzy fallback."""
    raw_rel = Path(rel)
    if raw_rel.is_absolute() or any(part == ".." for part in raw_rel.parts):
        return ("error", i18n.t("daemon.err.path_outside"))
    candidate = (root / raw_rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return ("error", i18n.t("daemon.err.path_outside"))
    candidates = [candidate]
    if candidate.suffix.lower() not in (".md", ".rst", ".txt"):
        candidates = [candidate.with_name(candidate.name + ext) for ext in (".md", ".rst", ".txt")]
    existing = [c for c in candidates if c.is_file()]
    if candidate.is_dir():
        return ("hit", _to_dir_candidate(index, root, candidate.relative_to(root).as_posix()))
    if len(existing) > 1:
        return ("candidates", [
            _to_note_candidate(index, root, c.relative_to(root).as_posix())
            for c in existing
        ])
    if not existing:
        return ("miss", None)
    return ("hit", _to_note_candidate(index, root, existing[0].relative_to(root).as_posix()))


def _to_choice_response(candidates: list[dict], target: str) -> dict:
    if len(candidates) == 1:
        return {"ok": True, "url": candidates[0]["url"]}
    total = len(candidates)
    shown = candidates[:_TO_CHOICE_LIMIT]
    return {
        "ok": True,
        "target": target,
        "candidates": shown,
        "candidate_count": total,
        "truncated": total > len(shown),
    }


class NoteManagerDaemon:
    """The main daemon that manages all project watchers."""

    def __init__(self, port: int = DEFAULT_PORT, web_port: int = DEFAULT_WEB_PORT):
        self.port = port
        self.web_port = web_port
        try:
            self.config = _load_config()  # 启动快照：之后内存是真相（docs/config-model.md）
        except (OSError, ValueError, json.JSONDecodeError) as e:
            logger.error("读取配置文件失败，使用默认配置: %s", e)
            self.config = _default_config()
        if not isinstance(self.config.get("directories"), list):
            self.config["directories"] = []
        i18n.set_configured_language(self.config.get("language"))
        self._config_file_sha: str | None = None   # nmrd 最后一次写入/读入的文件指纹；变了 = 有人手改
        try:
            _txt, self._config_file_sha = config_store.read_text(CONFIG_FILE)
        except OSError:
            pass
        self._reload_lock = threading.Lock()

        transport = str(self.config.get("transport") or "").strip().lower()
        if transport not in ("unix", "tcp"):
            transport = "unix" if use_unix_socket() else "tcp"
        if os.name == "nt":
            transport = "tcp"
        self.transport = transport
        if transport == "unix":
            raw_socket = str(self.config.get("socket_path") or "").strip()
            if raw_socket and not Path(raw_socket).is_absolute():
                logger.warning("socket_path 不是绝对路径，回退默认值: %s", raw_socket)
                raw_socket = ""
            self.socket_path = raw_socket or str(DEFAULT_UNIX_SOCKET)
        else:
            self.socket_path = ""
 
        self._observers = {}  # directory -> Observer
        self._lock = threading.Lock()
        self._shutdown = threading.Event()
        self._startup_complete_event = threading.Event()
        self._tcp_server = None
        self._web_server = None
        self._rebuild_job_lock = threading.Lock()
        self._rebuild_jobs: dict[int, dict] = {}
        self._rebuild_next_id = 1
        self._rebuild_active_job_id: int | None = None
        self._grep_job_lock = threading.Lock()
        self._grep_jobs: dict[int, dict] = {}
        self._grep_next_id = 1
        self._add_job_lock = threading.Lock()
        self._add_jobs: dict[int, dict] = {}
        self._add_next_id = 1
        self._export_progress_lock = threading.Lock()
        self._export_progress: dict[int, dict] = {}
        # WebUI 里跑 `nmr …`（docs/web-cli.md）：daemon 替页面起一个真正的 nmr 子进程，
        # 逐行把输出经 SSE 推回发起的页面；不在进程内调 cli.main()——那会经 socket 回连
        # daemon，和 API 线程持有的锁纠缠。每个任务留最近 N 行给页面重连后补看。
        self._link_secret = secrets.token_hex(16)   # 引用定位：改写链接时给 base 外的绝对路径签名
        self._cli_job_lock = threading.Lock()
        self._cli_jobs: dict[int, dict] = {}
        self._cli_next_id = 1
        self._add_active_job_id: int | None = None
        self._web_lock = threading.RLock()
        self._web_cond = threading.Condition(self._web_lock)
        self._web_state_path = HOME_NM_DIR / "web_state.json"
        self._main_id: str | None = None
        self._main_disconnected_since: float | None = None
        # 开页中：daemon 刚发出新窗口地址、页面还没完成首次 WebSocket 握手的 id（≤60s）。
        self._web_opening: dict[str, dict] = {}
        # 换页宽限：连接刚断开后等待同标签页新页面重连的短期过渡记录（≤3s），对外不暴露“后台”状态。
        self._web_grace: dict[str, dict] = {}
        # 被复用窗口的 id 换代：旧 id → {"new_id": str, "at": float}。新 id 握手时清理旧 id 宽限记录。
        self._web_reid: dict[str, dict] = {}
        # 正在同步等待客户端跳转确认（ack）的请求：request_id → {"target_id": str, "event": Event}。
        self._web_acks: dict[str, dict] = {}
        self._load_web_state()
        self._stale_dirs: dict[str, str] = {}
        self._stale_dirs_lock = threading.Lock()
        # 临时页正在浏览器中打开的时间租约：token -> monotonic 时间。
        # 清理临时记录时跳过租约内的记录；页面 pagehide 时主动撤租，异常退出由 TTL 兜底。
        self._temp_open: dict[str, dict[str, float]] = {}
        self._temp_open_lock = threading.Lock()
        self._search_cache: dict[str, dict] = {}
        self._search_cache_lock = threading.Lock()
        self._init_save_build_state()

    def _ensure_search_cache_state(self) -> tuple[threading.Lock, dict[str, dict]]:
        lock = getattr(self, "_search_cache_lock", None)
        if lock is None:
            lock = threading.Lock()
            self._search_cache_lock = lock
        cache = getattr(self, "_search_cache", None)
        if cache is None:
            cache = {}
            self._search_cache = cache
        return lock, cache

    def _put_search_cache(self, sid: str, entry: dict) -> None:
        lock, cache = self._ensure_search_cache_state()
        now = time.monotonic()
        with lock:
            expired = [k for k, v in cache.items() if now - float(v.get("created") or 0) > _SEARCH_CACHE_TTL_S]
            for k in expired:
                cache.pop(k, None)
            while len(cache) >= _SEARCH_CACHE_MAX:
                oldest = next(iter(cache))
                cache.pop(oldest, None)
            cache[sid] = {**entry, "created": now}

    def get_search_cache(self, sid: str) -> dict:
        sid = str(sid or "").strip()
        if not sid:
            return {"ok": False}
        lock, cache = self._ensure_search_cache_state()
        now = time.monotonic()
        with lock:
            entry = cache.get(sid)
            if not entry:
                return {"ok": False}
            if now - float(entry.get("created") or 0) > _SEARCH_CACHE_TTL_S:
                cache.pop(sid, None)
                return {"ok": False}
            return {
                "ok": True,
                "project": entry.get("project"),
                "query": entry.get("query"),
                "results": entry.get("results") or [],
            }

    def clear_search_cache(self) -> None:
        lock, cache = self._ensure_search_cache_state()
        with lock:
            cache.clear()

    def _init_save_build_state(self) -> None:
        """编辑器保存的两阶段构建状态（见 save_managed_source）。

        单独抽成方法，测试里用 ``object.__new__`` 造 daemon 时也能补上；每个工程一把
        构建锁，串行化页面阶段与后台全局阶段，避免同一份索引/页面被并发写。
        """
        self._save_build_lock = threading.Lock()
        self._save_project_locks: dict[str, threading.Lock] = {}
        self._save_globals_timers: dict[str, threading.Timer] = {}
        self._save_globals_gen: dict[str, int] = {}

    # ---- Web window (persistent WebSocket) registry ---------------------
    @staticmethod
    def _valid_web_client_id(client_id: str) -> bool:
        return bool(_WEB_CLIENT_ID_RE.fullmatch(str(client_id or "").strip()))

    def _load_web_state(self) -> None:
        main_id = None
        try:
            raw = self._web_state_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            candidate = str(data.get("main_client_id") or "").strip()
            if self._valid_web_client_id(candidate):
                main_id = candidate
        except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
            main_id = None
        self._main_id = main_id
        self._main_disconnected_since = time.time() if main_id else None

    def _save_web_state_locked(self) -> None:
        try:
            self._web_state_path.parent.mkdir(parents=True, exist_ok=True)
            self._web_state_path.write_text(
                json.dumps(
                    {"main_client_id": self._main_id},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError as e:
            logger.warning("保存 Web 窗口状态失败: %s", e)

    def _new_web_client_id(self) -> str:
        for _ in range(30):
            client_id = "nm-" + secrets.token_hex(4)
            if (
                client_id != self._main_id
                and broadcaster.get_client(client_id) is None
                and client_id not in self._web_opening
                and client_id not in self._web_grace
            ):
                return client_id
        return "nm-" + secrets.token_hex(8)

    def ack_web_client(self, client_id: str, request_id: str) -> bool:
        """Record an explicit jump/delivery ACK sent by a window before navigating."""
        rid = str(request_id or "").strip()
        if not rid:
            return False
        with self._web_lock:
            rec = self._web_acks.get(rid)
            if not rec:
                return False
            rec["acked"] = True
            rec["event"].set()
            return True

    def set_web_client_dirty(self, client_id: str, dirty: bool) -> dict:
        """Update real-time unsaved-changes flag reported over WebSocket."""
        cid = str(client_id or "").strip()
        if not self._valid_web_client_id(cid):
            return {"ok": False, "error": i18n.t("daemon.err.bad_window_id")}
        known = broadcaster.set_dirty(cid, bool(dirty))
        return {"ok": True, "known": known}

    def _deliver_with_ack(
        self,
        cid: str,
        event_type: str,
        payload: dict,
        timeout: float | None = None,
    ) -> bool:
        """Deliver a navigation/search event to *cid* and wait for ACK.

        If *cid* just disconnected for an in-tab page transition (present in
        ``_web_grace``), waits up to *timeout* for the new page to reconnect
        first.  If the window does not reconnect or fails to ACK within
        *timeout*, drops the stalled connection/grace entry and returns False.
        """
        if not cid:
            return False
        if timeout is None:
            timeout = WEB_ACK_TIMEOUT_SECONDS
        deadline = time.monotonic() + max(0.05, timeout)

        with self._web_lock:
            client = broadcaster.get_client(cid)
            while client is None:
                self._prune_grace_locked(time.time())
                if cid not in self._web_grace:
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._web_grace.pop(cid, None)
                    if self._main_id == cid:
                        self._main_disconnected_since = 0.0
                        self._maybe_elect_main_locked(time.time())
                    return False
                self._web_cond.wait(remaining)
                client = broadcaster.get_client(cid)

            if not getattr(client, "supports_ack", False):
                data = dict(payload or {})
                needs_ack = False
            else:
                rid = secrets.token_hex(8)
                data = dict(payload or {})
                data["request_id"] = rid
                ack_event = threading.Event()
                self._web_acks[rid] = {
                    "target_id": cid,
                    "event": ack_event,
                    "acked": False,
                }
                needs_ack = True

        sent = broadcaster.send_to(cid, event_type, data)
        if not needs_ack:
            return sent
        try:
            if not sent:
                return False
            remaining = max(0.05, deadline - time.monotonic())
            if ack_event.wait(remaining):
                return True
            broadcaster.drop_client(cid, client)
            with self._web_lock:
                self._web_grace.pop(cid, None)
                if self._main_id == cid and broadcaster.get_client(cid) is None:
                    self._main_disconnected_since = 0.0
                    self._maybe_elect_main_locked(time.time())
            return False
        finally:
            with self._web_lock:
                self._web_acks.pop(rid, None)

    def _new_page_with_optional_id(
        self,
        cmd: dict,
        target_url: str,
        event_type: str,
        event_payload: dict,
    ) -> dict:
        """Create a new window, or reuse an existing window with the requested id."""
        requested = str(cmd.get("new_id", "") or "").strip()
        if requested and not self._valid_web_client_id(requested):
            return {
                "ok": False,
                "error": i18n.t("daemon.err.window_id_format"),
            }

        if requested:
            if self._deliver_with_ack(requested, event_type, event_payload):
                return {
                    "ok": True,
                    "message": i18n.t("daemon.win.sent_existing", cid=requested),
                    "url": target_url,
                    "web_port": self.web_port,
                    "delivered": True,
                    "target_client": requested,
                }
            with self._web_lock:
                self._prune_opening_locked(time.time())
                opening_rec = self._web_opening.get(requested)
                if opening_rec is not None:
                    pending = [
                        (t, p)
                        for t, p in opening_rec.get("pending", [])
                        if t != event_type
                    ]
                    pending.append((event_type, dict(event_payload or {})))
                    opening_rec["pending"] = pending
                    opening_rec["path"] = self._normalize_web_path(target_url)
                    return {
                        "ok": True,
                        "message": i18n.t("daemon.win.pending_jump", cid=requested),
                        "url": target_url,
                        "web_port": self.web_port,
                        "delivered": True,
                        "target_client": requested,
                    }

        return self._open_or_reuse(requested, target_url)

    # ---- 窗口数上限与复用（docs/窗口管理设计.md） ------------------------------
    def _max_windows(self) -> int:
        """可计数窗口的上限；配置里没有或为空时取默认值，0 表示不限。"""
        value = self.config.get("max_windows")
        if value in (None, ""):
            return DEFAULT_MAX_WINDOWS
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return DEFAULT_MAX_WINDOWS

    @staticmethod
    def _window_kind(client_id: str, path: str) -> str:
        """固定 / 命名 / 可计数：固定窗口（帮助、控制台、首页等）与命名窗口不计数也不被动。"""
        p = NoteManagerDaemon._normalize_web_path(path)
        countable_path = bool(_TEMP_PAGE_PATH_RE.match(p)) or (
            bool(_NOTE_PAGE_PATH_RE.match(p)) and not p.endswith("/index.html")
        )
        if not countable_path:
            return "fixed"
        return "countable" if _AUTO_WINDOW_ID_RE.match(str(client_id or "")) else "named"

    def _prune_reid_locked(self, now: float) -> None:
        expired = [
            old
            for old, rec in self._web_reid.items()
            if now - float((rec or {}).get("at") or 0) > WEB_OPENING_TTL_SECONDS
        ]
        for old in expired:
            self._web_reid.pop(old, None)

    def _retire_replaced_window_locked(self, cid: str) -> None:
        """cid 是某次复用换出来的新 id：旧 id 的宽限与开页中记录一并清理。"""
        for old, rec in list(self._web_reid.items()):
            new = rec.get("new_id") if isinstance(rec, dict) else rec
            if new != cid:
                continue
            self._web_reid.pop(old, None)
            self._web_grace.pop(old, None)
            self._web_opening.pop(old, None)

    def _prune_opening_locked(self, now: float) -> None:
        expired = [
            cid
            for cid, rec in self._web_opening.items()
            if now - float(rec.get("at") or 0) > WEB_OPENING_TTL_SECONDS
        ]
        for cid in expired:
            self._web_opening.pop(cid, None)

    def _prune_grace_locked(self, now: float) -> dict[str, dict]:
        expired = [
            cid
            for cid, rec in self._web_grace.items()
            if now - float(rec.get("at") or 0) > WEB_GRACE_SECONDS
        ]
        for cid in expired:
            self._web_grace.pop(cid, None)
        return self._web_grace

    def _window_records_locked(self, now: float | None = None) -> list[dict]:
        """合成的窗口记录（调用方持 _web_lock）：在线、换页宽限、开页中。"""
        now = time.time() if now is None else now
        self._prune_opening_locked(now)
        self._prune_grace_locked(now)
        self._prune_reid_locked(now)
        seen: set[str] = set()
        recs = []
        for c in broadcaster.list_clients():
            seen.add(c.id)
            recs.append({
                "id": c.id,
                "path": c.path,
                "online": True,
                "grace": False,
                "opening": False,
                "dirty": bool(c.dirty),
                "last_active": c.last_active,
                "kind": self._window_kind(c.id, c.path),
            })
        for cid, rec in self._web_grace.items():
            if cid in seen or cid in self._web_reid:
                continue
            seen.add(cid)
            path = str(rec.get("path") or "/")
            recs.append({
                "id": cid,
                "path": path,
                "online": False,
                "grace": True,
                "opening": False,
                "dirty": bool(rec.get("dirty")),
                "last_active": float(rec.get("last_active") or rec.get("at") or 0),
                "kind": self._window_kind(cid, path),
            })
        for cid, rec in self._web_opening.items():
            if cid in seen:
                continue
            seen.add(cid)
            path = str(rec.get("path") or "")
            recs.append({
                "id": cid,
                "path": path,
                "online": False,
                "grace": False,
                "opening": True,
                "dirty": False,
                "last_active": float(rec.get("at") or 0),
                "kind": self._window_kind(cid, path),
            })
        return recs

    def _open_new_window_locked(
        self, requested: str, target_url: str, now: float
    ) -> dict:
        new_id = requested or self._new_web_client_id()
        new_url = self._append_query_param(target_url, "nm_client_id", new_id)
        self._web_opening[new_id] = {
            "at": now,
            "path": self._normalize_web_path(target_url),
            "pending": [],
        }
        return {
            "ok": True,
            "message": i18n.t("daemon.win.opened_new", url=target_url),
            "url": new_url,
            "new_url": new_url,
            "new_client_id": new_id,
            "web_port": self.web_port,
            "delivered": False,
        }

    def _open_or_reuse(self, requested: str, target_url: str) -> dict:
        """要开一个新窗口时的决策：未到上限新开；到了上限挑最旧且非 dirty 的可计数窗口复用并等 ACK。

        若候选窗口无响应（ACK 超时被剔除），自动顺延尝试下一个候选；无可用候选时退回新开。
        """
        tried: set[str] = set()
        while True:
            now = time.time()
            with self._web_lock:
                limit = self._max_windows()
                countable = [
                    r
                    for r in self._window_records_locked(now)
                    if r["kind"] == "countable"
                ]
                if not limit or len(countable) < limit:
                    return self._open_new_window_locked(requested, target_url, now)
                candidates = [
                    r
                    for r in countable
                    if not r["dirty"]
                    and not r["opening"]
                    and r["id"] not in tried
                ]
                if not candidates:
                    note = i18n.t("daemon.win.all_protected_note")
                    result = self._open_new_window_locked(requested, target_url, now)
                    result["limit_note"] = note
                    result["message"] += i18n.t("daemon.win.note_suffix", note=note)
                    return result
                victim = min(candidates, key=lambda r: (r["last_active"], r["id"]))
                old = victim["id"]
                tried.add(old)
                new_id = requested or self._new_web_client_id()
                new_url = self._append_query_param(
                    target_url, "nm_client_id", new_id
                )

            if self._deliver_with_ack(old, "cli_view", {"url": new_url}):
                with self._web_lock:
                    self._web_reid[old] = {"new_id": new_id, "at": time.time()}
                    self._web_grace.pop(old, None)
                    if self._main_id == old:
                        self._main_id = new_id
                        self._main_disconnected_since = None
                        self._save_web_state_locked()
                return {
                    "ok": True,
                    "reused": True,
                    "via": "direct",
                    "delivered": True,
                    "old_client": old,
                    "target_client": new_id,
                    "message": i18n.t("daemon.win.reused_oldest", limit=limit, old=old, new_id=new_id),
                    "url": target_url,
                    "web_port": self.web_port,
                }

    @staticmethod
    def _normalize_web_path(path: str) -> str:
        p = str(path or "").strip()
        if not p.startswith("/"):
            p = "/" + p if p else "/"
        p = p.split("?", 1)[0].split("#", 1)[0]
        return p or "/"

    @staticmethod
    def _project_from_path(path: str) -> int | None:
        m = re.match(r"^/p/(\d+)(?:/|$)", path or "")
        return int(m.group(1)) if m else None

    def _web_client_payloads_locked(self) -> list[dict]:
        clients = broadcaster.list_clients()
        out = []
        for client in clients:
            out.append({
                "id": client.id,
                "path": client.path,
                "project": client.project,
                "connected_at": round(client.connected_at, 3),
                "last_active": round(client.last_active, 3),
                "is_main": client.id == self._main_id,
                "dirty": bool(client.dirty),
                "kind": self._window_kind(client.id, client.path),
            })
        out.sort(key=lambda c: (not c["is_main"], -c["last_active"], c["id"]))
        return out

    def _find_web_client_locked(
        self, raw: str, *, include_grace: bool = False, now: float | None = None
    ) -> str | None:
        wanted = str(raw or "").strip()
        if not wanted:
            return None
        online_ids = [c.id for c in broadcaster.list_clients()]
        pool = list(online_ids)
        if include_grace:
            ts = time.time() if now is None else now
            for gid in self._prune_grace_locked(ts):
                if gid not in pool and gid not in self._web_reid:
                    pool.append(gid)
        if wanted in pool:
            return wanted
        matches = [cid for cid in pool if cid.startswith(wanted)]
        return matches[0] if len(matches) == 1 else None

    def _maybe_elect_main_locked(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        if self._main_id and broadcaster.get_client(self._main_id) is not None:
            self._main_disconnected_since = None
            return

        if self._main_id is not None:
            if self._main_disconnected_since is None:
                self._main_disconnected_since = now
            if now - self._main_disconnected_since < WEB_MAIN_GRACE_SECONDS:
                return

        clients = broadcaster.list_clients()
        if not clients:
            if self._main_id is not None:
                self._main_id = None
                self._main_disconnected_since = None
                self._save_web_state_locked()
            return

        best = max(clients, key=lambda c: (c.last_active, c.connected_at, c.id))
        if best.id != self._main_id:
            self._main_id = best.id
            self._main_disconnected_since = None
            self._save_web_state_locked()

    def register_web_client(
        self,
        wfile,
        client_id: str,
        path: str,
        dirty: bool = False,
        *,
        id_source: str = "random",
        tab_token: str = "",
        supports_ack: bool = False,
    ) -> dict:
        """Register a WebSocket window, arbitrating any duplicate ID collisions."""
        now = time.time()
        cid = str(client_id or "").strip()
        src = str(id_source or "random").strip().lower()
        if src not in ("url", "name", "random"):
            src = "random"
        tab = str(tab_token or "").strip()
        if not self._valid_web_client_id(cid):
            cid = self._new_web_client_id()
            src = "random"
        norm_path = self._normalize_web_path(path)
        project = self._project_from_path(norm_path)
        post_sends: list = []

        with self._web_lock:
            self._prune_opening_locked(now)
            self._prune_grace_locked(now)
            self._prune_reid_locked(now)

            existing = broadcaster.get_client(cid)
            replaced = False
            if existing is not None and existing.wfile is not wfile:
                same_tab = (bool(tab) and existing.tab_token == tab) or (
                    not tab and not existing.tab_token
                )
                if same_tab:
                    replaced = True
                elif src == "url":
                    # daemon 明确签发的新窗口地址优先：既有同名窗口让出并改用新的自动 id
                    displaced_id = self._new_web_client_id()
                    broadcaster.rename_client(cid, displaced_id)
                    post_sends.append(
                        lambda did=displaced_id: broadcaster.send_to(
                            did,
                            "reid",
                            {"client_id": did},
                            touch_active=False,
                        )
                    )
                else:
                    # 复制标签页或卸载页恢复撞上已有同名在线窗口：新来者改用新的自动 id
                    cid = self._new_web_client_id()

            broadcaster.add_client(
                cid,
                wfile,
                norm_path,
                project,
                dirty=dirty,
                tab_token=tab,
                supports_ack=supports_ack,
            )
            opening_rec = self._web_opening.pop(cid, None)
            pending = list((opening_rec or {}).get("pending") or [])
            self._web_grace.pop(cid, None)
            self._retire_replaced_window_locked(cid)

            if self._main_id is None:
                self._main_id = cid
                self._main_disconnected_since = None
                self._save_web_state_locked()
            elif cid == self._main_id:
                self._main_disconnected_since = None
            else:
                self._maybe_elect_main_locked(now)

            self._web_cond.notify_all()
            clients = self._web_client_payloads_locked()
            return {
                "client_id": cid,
                "is_main": self._main_id == cid,
                "main_client": self._main_id,
                "main_connected": bool(
                    self._main_id and broadcaster.get_client(self._main_id) is not None
                ),
                "clients": clients,
                "replaced_existing": replaced,
                "pending": pending,
                "post_sends": post_sends,
            }

    def unregister_web_client(self, wfile) -> None:
        """Remove a disconnected window; keep a 3s grace record for same-tab transitions."""
        now = time.time()
        with self._web_lock:
            removed = broadcaster.remove_client(wfile)
            if (
                removed is not None
                and broadcaster.get_client(removed.id) is None
                and removed.id not in self._web_reid
            ):
                self._web_grace[removed.id] = {
                    "tab_token": removed.tab_token,
                    "path": removed.path,
                    "project": removed.project,
                    "last_active": removed.last_active,
                    "dirty": removed.dirty,
                    "at": now,
                }
            if self._main_id and broadcaster.get_client(self._main_id) is None:
                if self._main_disconnected_since is None:
                    self._main_disconnected_since = now

    def touch_web_client(
        self, client_id: str, dirty: bool | None = None
    ) -> dict:
        """窗口聚焦 / 可见性激活时刷新活跃时间与未保存状态。"""
        cid = str(client_id or "").strip()
        if not self._valid_web_client_id(cid):
            return {"ok": False, "error": i18n.t("daemon.err.bad_window_id")}
        known = broadcaster.touch(cid, dirty=dirty)
        return {"ok": True, "known": known}

    def handle_main(self, cmd: dict) -> dict:
        """Show or change the default window (target of view/search)."""
        raw = str(cmd.get("client", "") or "").strip()
        now = time.time()
        with self._web_lock:
            self._maybe_elect_main_locked(now)
            clients = self._web_client_payloads_locked()
            if not raw:
                main = self._main_id
                message = (
                    i18n.t("daemon.win.current_default", main=main)
                    if main
                    else i18n.t("daemon.win.no_default")
                )
                return {
                    "ok": True,
                    "message": message,
                    "main_client": main,
                    "main_connected": bool(
                        main and broadcaster.get_client(main) is not None
                    ),
                    "clients": clients,
                }
            cid = self._find_web_client_locked(raw, now=now)
            if not cid:
                return {
                    "ok": False,
                    "error": i18n.t("daemon.win.not_found", target=raw),
                    "clients": clients,
                }
            self._main_id = cid
            self._main_disconnected_since = None
            self._save_web_state_locked()
            return {
                "ok": True,
                "message": i18n.t("daemon.win.set_default_ok", cid=cid),
                "main_client": cid,
                "main_connected": True,
                "clients": self._web_client_payloads_locked(),
            }

    @staticmethod
    def _append_query_param(url: str, key: str, value: str) -> str:
        base, sep, fragment = str(url or "").partition("#")
        joiner = "&" if "?" in base else "?"
        out = f"{base}{joiner}{key}={quote(str(value), safe='')}"
        if sep:
            out += "#" + fragment
        return out

    # 这些键在用到时现读配置文件，改了立即生效，不算“待重启”
    DYNAMIC_CONFIG_KEYS = ("editor", "image_editors")

    def current_config(self, key: str):
        """即时键：内存是真相（程序修改改内存，手改经 nmr reload 进内存）。"""
        return self.config.get(key)

    def configured_language(self) -> str:
        """返回配置中的语言模式：'auto' | 'zh' | 'en'。"""
        return i18n.normalize_lang_mode(self.config.get("language"))

    def current_language(self, accept_language: str | None = None) -> str:
        """返回当前生效的界面语言：'zh' | 'en'。"""
        return i18n.resolve_language(
            self.config.get("language"),
            accept_language=accept_language,
        )

    def open_editor(self, payload: dict) -> dict:
        """Open the source associated with a Web page in the configured editor.

        Managed pages identify their source with (project, source_rel_path);
        temp pages use the temp key so the server resolves the path from its
        own metadata instead of trusting an arbitrary client path.
        """
        if not isinstance(payload, dict):
            return {"ok": False, "error": i18n.t("daemon.err.bad_request")}
        kind = str(payload.get("kind") or "").strip()

        abs_path: Path | None = None
        if kind == "temp" or (not kind and payload.get("temp_key")):
            key = str(payload.get("temp_key") or "").strip()
            if not re.fullmatch(r"[0-9a-f]{16}", key):
                return {"ok": False, "error": i18n.t("daemon.err.bad_temp_id")}
            meta_path = self.get_temp_view_dir() / f"{key}.meta.json"
            if not meta_path.is_file():
                return {"ok": False, "error": i18n.t("daemon.err.temp_expired")}
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                return {"ok": False, "error": i18n.t("daemon.err.temp_read_meta")}
            raw_source = str(meta.get("source_path") or "").strip()
            if not raw_source:
                return {"ok": False, "error": i18n.t("daemon.err.temp_no_source")}
            candidate = Path(raw_source).expanduser().resolve()
            if candidate.suffix.lower() not in (".md", ".rst", ".txt"):
                return {"ok": False, "error": i18n.t("daemon.err.only_note_exts")}
            if not candidate.is_file():
                return {"ok": False, "error": i18n.t("daemon.err.file_not_found", path=candidate)}
            abs_path = candidate
        else:
            try:
                project_idx = int(payload.get("project", -1))
            except (TypeError, ValueError):
                return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
            with self._lock:
                dirs = list(self._observers.keys())
            if not (0 <= project_idx < len(dirs)):
                return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
            root, rel = self._validated_source_rel(
                Path(dirs[project_idx]), str(payload.get("source_rel_path") or ""),
            )
            if rel is None:
                return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
            candidate = (root / rel).resolve()
            if not candidate.is_file():
                return {"ok": False, "error": i18n.t("daemon.err.file_not_found", path=candidate)}
            abs_path = candidate

        editor_config = self.current_config("editor")   # 现读配置文件，改了立即生效

        try:
            result = editor_launcher.open_in_editor(editor_config, abs_path)
        except Exception as e:  # noqa: BLE001 — 任何异常都变成用户能行动的说明，而不是 500
            logger.exception("外部编辑器启动异常: %s", abs_path)
            result = {"ok": False, "error": editor_launcher._friendly_launch_error(e, str(editor_config))}
        result["source_path"] = str(abs_path)
        if result.get("ok"):
            logger.info("外部编辑器打开: %s", abs_path)
        else:
            logger.warning("外部编辑器打开失败: %s: %s", abs_path, result.get("error"))
        return result

    def open_temp_asset(self, payload: dict) -> dict:
        """Open an asset referenced by a temporary rendered page externally."""
        raw = str(payload.get("file", "") or "")
        base_raw = str(payload.get("base", "") or "")
        if not raw or not base_raw:
            return {"ok": False, "error": i18n.t("daemon.err.bad_asset_path")}
        try:
            candidate = Path(raw).expanduser().resolve()
            base = Path(base_raw).expanduser().resolve()
            candidate.relative_to(base)
        except (OSError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.err.bad_path")}
        if not candidate.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_not_found", path=candidate)}
        try:
            result = editor_launcher.open_asset(self.current_config("image_editors"), candidate)
        except Exception as e:  # noqa: BLE001
            logger.exception("临时资源外部编辑器启动异常: %s", candidate)
            result = {"ok": False, "error": editor_launcher._friendly_launch_error(e, str(candidate))}
        result["path"] = str(candidate)
        if result.get("ok"):
            logger.info("临时资源外部编辑器打开: %s（%s）", candidate, result.get("via"))
        else:
            logger.warning("临时资源外部编辑器打开失败: %s: %s", candidate, result.get("error"))
        return result

    def open_asset(self, payload: dict) -> dict:
        """用外部编辑器打开工程里的一个资源文件（图片、drawio……），按扩展名分派。

        payload: {"project": 序号, "path": 工程内相对路径}。路径限制在工程目录内。
        """
        try:
            proj = int(payload.get("project", -1))
            rel = str(payload.get("path", "") or "")
        except (TypeError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.err.bad_request_short")}
        dirs = self._managed_dirs()
        if proj < 0 or proj >= len(dirs):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[proj]).resolve()
        try:
            candidate = (root / rel).resolve()
            candidate.relative_to(root)
        except (OSError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.err.bad_path")}
        if not candidate.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_not_found", path=candidate)}
        if candidate.suffix.lower() in (".md", ".rst", ".txt") and candidate.suffix.lower() != ".txt":
            return {"ok": False, "error": i18n.t("daemon.err.source_use_ext_editor")}
        try:
            result = editor_launcher.open_asset(self.current_config("image_editors"), candidate)
        except Exception as e:  # noqa: BLE001
            logger.exception("资源外部编辑器启动异常: %s", candidate)
            result = {"ok": False, "error": editor_launcher._friendly_launch_error(e, str(candidate))}
        result["path"] = str(candidate)
        if result.get("ok"):
            logger.info("资源外部编辑器打开: %s（%s）", candidate, result.get("via"))
        else:
            logger.warning("资源外部编辑器打开失败: %s: %s", candidate, result.get("error"))
        return result

    @staticmethod
    def _tokenize_search_query(query: str) -> list[str]:
        toks: list[str] = []
        cur = []
        in_quote = False
        esc = False
        for ch in str(query or ""):
            if esc:
                cur.append(ch)
                esc = False
                continue
            if ch == "\\":
                esc = True
                continue
            if ch == '"':
                in_quote = not in_quote
                continue
            if ch.isspace() and not in_quote:
                if cur:
                    toks.append("".join(cur).strip())
                    cur = []
                continue
            cur.append(ch)
        if cur:
            toks.append("".join(cur).strip())
        return [t for t in toks if t]

    @staticmethod
    def _parse_search_terms(query: str) -> list[dict]:
        out: list[dict] = []
        for tok in NoteManagerDaemon._tokenize_search_query(query):
            m = re.match(r"^(chapter|label|index|dtag|fname|grep|dgrep|fn):(.*)$", tok, re.IGNORECASE)
            if m:
                typ = m.group(1).lower()
                q = (m.group(2) or "").strip()
            else:
                typ = None
                q = tok.strip()
            if q:
                out.append({"type": typ, "query": q})
        return out

    @staticmethod
    def _build_regex(pattern: str):
        try:
            return re.compile(pattern, re.IGNORECASE)
        except re.error:
            return re.compile(re.escape(pattern), re.IGNORECASE)

    def _grep_worker(self, job_id: int) -> None:
        with self._grep_job_lock:
            job = self._grep_jobs.get(job_id)
        if not job:
            return
        project_root = Path(job["project_root"])
        html_dir = project_root / ".NoteManager" / "html"
        rgx = self._build_regex(job["pattern"])
        filters = job.get("filters") or []
        search_type = job.get("type") or "grep"
        scope = str(job.get("scope") or "").replace("\\", "/").strip("/")
        if scope:
            scope += "/"
        allowed_html: set[str] | None = None
        try:
            if filters:
                # 映射条件先缩小到命中的文档，再在这些文档的源文件里做全文扫描。
                idx_file = html_dir / "_index" / "search_index.json"
                data = json.loads(idx_file.read_text(encoding="utf-8")) if idx_file.is_file() else {}
                docs = data.get("documents") or []
                matched_paths: set[str] | None = None
                for f in filters:
                    q = (f.get("query") or "").strip()
                    if not q:
                        continue
                    ft = f.get("type")
                    r = self._build_regex(q)
                    cur = set()
                    for d in docs:
                        if ft and d.get("type") != ft:
                            continue
                        blob = " ".join([str(d.get("title", "")), str(d.get("text", "")), str(d.get("snippet", ""))])
                        if r.search(blob):
                            p = str(d.get("path", "")).split("#", 1)[0]
                            if p:
                                cur.add(p)
                    if matched_paths is None:
                        matched_paths = cur
                    else:
                        matched_paths &= cur
                allowed_html = matched_paths if matched_paths is not None else set()
            from notemanager.scanner import scan_directory

            files: list[Path] = []
            for fi in scan_directory(project_root):
                rel = fi.rel_path
                if scope and not rel.as_posix().startswith(scope):
                    continue
                html_rel = page_rel_path(rel).as_posix()
                if allowed_html is not None and html_rel not in allowed_html:
                    continue
                files.append(fi.path)
            with job["lock"]:
                job["total"] = len(files)
            for i, fp in enumerate(files, start=1):
                with job["lock"]:
                    if job.get("cancelled"):
                        job["done"] = True
                        return
                try:
                    text = read_source_text(fp)[0]
                except Exception:
                    with job["lock"]:
                        job["scanned"] = i
                    continue
                rel = fp.relative_to(project_root)
                html_path = page_rel_path(rel).as_posix()
                truncated = False
                # 每一条命中行都是一条结果，便于定位源码中的角色、指令和注释；
                # 结果用 highlight= 链到渲染页对应源码行。
                for lineno, ltext in enumerate(text.split("\n"), 1):
                    if not rgx.search(ltext):
                        continue
                    sn = re.sub(r"\s+", " ", ltext).strip()
                    if len(sn) > 200:
                        mpos = rgx.search(sn)
                        s = max(0, mpos.start() - 90) if mpos else 0
                        sn = ("…" if s else "") + sn[s:s + 200]
                    entry = {
                        "type": search_type,
                        "title": f"{rel.stem}:{lineno}",
                        "path": html_path,
                        "text": rel.as_posix(),
                        "snippet": sn,
                        "source_path": rel.as_posix(),
                        "line_start": lineno,
                    }
                    with job["lock"]:
                        if len(job["results"]) < _GREP_MAX_HITS:
                            job["results"].append(entry)
                        else:
                            truncated = True
                            break
                with job["lock"]:
                    job["scanned"] = i
                    if truncated:
                        job["truncated"] = True
                if truncated:
                    break
            with job["lock"]:
                job["done"] = True
        except Exception as e:
            with job["lock"]:
                job["error"] = str(e)
                job["done"] = True

    def start_grep_search(
        self, project_idx: int, query: str, filters: list[dict] | None = None,
        scope: str = "", search_type: str = "grep",
    ) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        pattern = (query or "").strip()
        if not pattern:
            return {"ok": False, "error": i18n.t("daemon.err.missing_grep")}
        if search_type not in ("grep", "dgrep"):
            search_type = "grep"
        with self._grep_job_lock:
            for jid in [k for k, v in self._grep_jobs.items() if v.get("done")]:
                self._grep_jobs.pop(jid, None)
            job_id = self._grep_next_id
            self._grep_next_id += 1
            self._grep_jobs[job_id] = {
                "project_root": str(Path(dirs[project_idx]).resolve()),
                "pattern": pattern,
                "filters": filters or [],
                "scope": scope or "",
                "type": search_type,
                "results": [],
                "scanned": 0,
                "total": 0,
                "done": False,
                "cancelled": False,
                "error": None,
                "truncated": False,
                "lock": threading.Lock(),
            }
        t = threading.Thread(target=self._grep_worker, args=(job_id,), daemon=True)
        t.start()
        return {"ok": True, "job_id": job_id}

    def get_grep_status(self, job_id: int, since: int = 0) -> dict:
        with self._grep_job_lock:
            job = self._grep_jobs.get(job_id)
        if not job:
            return {"ok": False, "error": i18n.t("daemon.err.bad_grep_job")}
        with job["lock"]:
            rs = job["results"]
            new = rs[since:] if since < len(rs) else []
            return {
                "ok": True,
                "results": new,
                "total_results": len(rs),
                "scanned": job["scanned"],
                "total": job["total"],
                "done": bool(job["done"]),
                "error": job["error"],
                "truncated": bool(job.get("truncated")),
            }

    def cancel_grep_search(self, job_id: int) -> dict:
        with self._grep_job_lock:
            job = self._grep_jobs.get(job_id)
        if not job:
            return {"ok": True}
        with job["lock"]:
            job["cancelled"] = True
            job["done"] = True
        return {"ok": True}

    def _resolve_rebuild_targets(self, cmd: dict, dirs: list[str]) -> list[str]:
        """解析要重建的监控目录列表（全部 / 按 --project / 按 directory）。"""
        if not dirs:
            return []
        if cmd.get("directory"):
            p = str(Path(cmd["directory"]).resolve())
            if p not in dirs:
                raise ValueError(i18n.t("daemon.err.not_watched", path=p))
            return [p]
        proj = cmd.get("project")
        if proj is not None and proj != "":
            idx = self._resolve_project_index(proj, dirs)
            if idx is None:
                raise ValueError(i18n.t("daemon.err.bad_project_spec", proj=proj))
            return [dirs[idx]]
        return list(dirs)

    def _rebuild_worker(self, job_id: int, cmd: dict) -> None:
        job = self._rebuild_jobs.get(job_id)
        if not job:
            return

        def progress(msg: str) -> None:
            with job["lock"]:
                job["lines"].append(msg)

        try:
            with self._lock:
                dirs = list(self._observers.keys())
            targets = self._resolve_rebuild_targets(cmd, dirs)
            if not targets:
                raise ValueError(i18n.t("daemon.err.no_rebuild_dirs"))
            from notemanager.rebuild import tiered_build

            force_full = bool(cmd.get("full"))
            progress(
                i18n.t("daemon.rebuild.start_full", count=len(targets))
                if force_full
                else i18n.t("daemon.rebuild.start_tiered", count=len(targets))
            )
            for i, d in enumerate(targets):
                progress(f"[{i + 1}/{len(targets)}] {Path(d).name} — {d}")
                tiered_build(Path(d), progress=progress, force_full=force_full)
                progress(i18n.t("daemon.rebuild.project_done"))
                # 先清 stale，再通知页面 reload：否则页面带着 build_complete
                # 重载时仍会拿到旧的 stale 标记，注入一张重建后不该出现的横幅。
                with self._stale_dirs_lock:
                    self._stale_dirs.pop(str(Path(d).resolve()), None)
                    self._stale_dirs.pop(str(d), None)
                self._notify_change(
                    "build_complete",
                    {"directory": str(Path(d).resolve())},
                )
            job["success"] = True
        except Exception as e:
            logger.exception("重建任务失败")
            job["success"] = False
            job["error"] = str(e)
            # 错误只走 job["error"]：CLI 会在结束时单独打印；这里再塞进进度行会重复一遍。
        finally:
            job["done"].set()
            with self._rebuild_job_lock:
                if self._rebuild_active_job_id == job_id:
                    self._rebuild_active_job_id = None

    def handle_rebuild(self, cmd: dict) -> dict:
        """启动异步全量重建；CLI 用 rebuild_progress 轮询输出。"""
        with self._lock:
            dirs = list(self._observers.keys())
        try:
            targets = self._resolve_rebuild_targets(cmd, dirs)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if not targets:
            return {"ok": False, "error": i18n.t("daemon.err.no_watched_dirs")}

        with self._rebuild_job_lock:
            for stale_id in [
                jid for jid, j in self._rebuild_jobs.items() if j["done"].is_set()
            ]:
                self._rebuild_jobs.pop(stale_id, None)
            if self._rebuild_active_job_id is not None:
                cur = self._rebuild_jobs.get(self._rebuild_active_job_id)
                if cur is not None and not cur["done"].is_set():
                    return {"ok": False, "error": i18n.t("daemon.err.rebuild_busy")}
            job_id = self._rebuild_next_id
            self._rebuild_next_id += 1
            job = {
                "lines": [],
                "lock": threading.Lock(),
                "done": threading.Event(),
                "success": None,
                "error": None,
            }
            self._rebuild_jobs[job_id] = job
            self._rebuild_active_job_id = job_id

        t = threading.Thread(
            target=self._rebuild_worker,
            args=(job_id, cmd),
            daemon=True,
        )
        t.start()
        return {"ok": True, "job_id": job_id}

    def handle_rebuild_progress(self, cmd: dict) -> dict:
        """拉取重建日志增量；全部消费且任务结束后移除 job。"""
        job_id = cmd.get("job_id")
        since = int(cmd.get("since", 0))
        if job_id is None:
            return {"ok": False, "error": i18n.t("daemon.err.need_job_id")}
        with self._rebuild_job_lock:
            job = self._rebuild_jobs.get(job_id)
        if not job:
            return {"ok": False, "error": i18n.t("daemon.err.bad_job_id")}
        with job["lock"]:
            lines = job["lines"]
            new_lines = lines[since:]
            total = len(lines)
            done = job["done"].is_set()
        resp = {
            "ok": True,
            "new_lines": new_lines,
            "total_lines": total,
            "done": done,
            "success": job["success"] if done else None,
            "error": job["error"] if done else None,
        }
        if done and since >= total:
            with self._rebuild_job_lock:
                self._rebuild_jobs.pop(job_id, None)
        return resp

    def _add_directory_impl(self, directory: str, progress=None) -> dict:
        """Shared add-directory implementation with optional progress callback."""
        if progress is None:
            progress = lambda _msg: None
        raw = str(directory or "").strip()
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in '\"\'':
            raw = raw[1:-1].strip()
        path = Path(raw).resolve()
        if not raw:
            return {"ok": False, "error": i18n.t("daemon.err.need_directory")}
        if not path.is_dir():
            return {"ok": False, "error": i18n.t("daemon.err.dir_not_found", path=path)}

        dir_str = str(path)

        with self._lock:
            if dir_str in self._observers:
                return {"ok": False, "error": i18n.t("daemon.err.already_watched", path=path)}

        logger.info("构建目录: %s", path)
        progress(i18n.t("daemon.add.starting", path=path))
        progress(i18n.t("daemon.add.building"))
        try:
            full_build(path, progress=progress)
        except Exception as e:
            logger.error("构建失败: %s: %s", path, e)
            return {"ok": False, "error": i18n.t("daemon.err.build_failed", err=e)}

        progress(i18n.t("daemon.add.starting_watch"))
        try:
            observer = start_watcher(path)
            observer.start()
            with self._lock:
                self._observers[dir_str] = observer
        except Exception as e:
            logger.error("启动监控失败: %s: %s", path, e)
            return {"ok": False, "error": i18n.t("daemon.err.watch_failed", err=e)}

        progress(i18n.t("daemon.add.updating_cfg"))
        with self._lock:
            if dir_str not in self.config["directories"]:
                self.config["directories"].append(dir_str)
        with self._lock:
            _mutate_config_file(lambda cfg: _cfg_add_directory(cfg, dir_str), runtime_dirs=list(self.config["directories"]))
        self._refresh_config_sha()

        logger.info("已添加监控: %s", path)
        self._notify_change("directories_changed")
        progress(i18n.t("daemon.add.done_step"))
        return {"ok": True, "message": i18n.t("daemon.add.done_msg", path=path)}

    def add_directory(self, directory: str) -> dict:
        """Add a directory to monitoring."""
        return self._add_directory_impl(directory, progress=None)

    def get_log_tail(self, max_lines: int = 300) -> dict:
        """Return the tail of the daemon log for the control panel."""
        path = HOME_NM_DIR / "daemon.log"
        try:
            lines = max(1, min(int(max_lines or 300), 2000))
        except (TypeError, ValueError):
            lines = 300
        try:
            # Only read the tail for large logs; never load a multi-hundred-MB
            # log into the Web UI process.
            with path.open("rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 512 * 1024))
                data = f.read()
            text = data.decode("utf-8", errors="replace")
        except FileNotFoundError:
            return {"ok": True, "path": str(path), "text": ""}
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.err.read_log", err=e), "path": str(path)}
        tail = "\n".join(text.splitlines()[-lines:])
        return {"ok": True, "path": str(path), "text": tail}

    def _add_worker(self, job_id: int, directory: str) -> None:
        with self._add_job_lock:
            job = self._add_jobs.get(job_id)
        if not job:
            return

        def progress(msg: str) -> None:
            with job["lock"]:
                job["lines"].append(msg)

        try:
            result = self._add_directory_impl(directory, progress=progress)
            if result.get("ok"):
                job["success"] = True
                job["message"] = result.get("message", i18n.t("daemon.add.done_short"))
            else:
                job["success"] = False
                job["error"] = result.get("error") or i18n.t("daemon.add.failed_short")
                progress(i18n.t("daemon.err.prefix", err=job["error"]))
        except Exception as e:
            logger.exception("添加监控任务失败")
            job["success"] = False
            job["error"] = str(e)
            progress(i18n.t("daemon.err.prefix", err=e))
        finally:
            job["done"].set()
            with self._add_job_lock:
                if self._add_active_job_id == job_id:
                    self._add_active_job_id = None

    def handle_add_with_progress(self, cmd: dict) -> dict:
        raw = str(cmd.get("directory", "")).strip()
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in '\"\'':
            raw = raw[1:-1].strip()
        directory = str(Path(raw).resolve())
        if not raw:
            return {"ok": False, "error": i18n.t("daemon.err.need_directory")}

        with self._add_job_lock:
            for stale_id in [jid for jid, j in self._add_jobs.items() if j["done"].is_set()]:
                self._add_jobs.pop(stale_id, None)
            if self._add_active_job_id is not None:
                cur = self._add_jobs.get(self._add_active_job_id)
                if cur is not None and not cur["done"].is_set():
                    return {"ok": False, "error": i18n.t("daemon.err.add_busy")}
            job_id = self._add_next_id
            self._add_next_id += 1
            job = {
                "lines": [],
                "lock": threading.Lock(),
                "done": threading.Event(),
                "success": None,
                "error": None,
                "message": None,
            }
            self._add_jobs[job_id] = job
            self._add_active_job_id = job_id

        t = threading.Thread(target=self._add_worker, args=(job_id, directory), daemon=True)
        t.start()
        return {"ok": True, "job_id": job_id}

    def handle_add_progress(self, cmd: dict) -> dict:
        job_id = cmd.get("job_id")
        since = int(cmd.get("since", 0))
        if job_id is None:
            return {"ok": False, "error": i18n.t("daemon.err.need_job_id")}

        with self._add_job_lock:
            job = self._add_jobs.get(job_id)
        if not job:
            return {"ok": False, "error": i18n.t("daemon.err.bad_add_job")}

        with job["lock"]:
            lines = job["lines"]
            new_lines = lines[since:]
            total = len(lines)
            done = job["done"].is_set()

        resp = {
            "ok": True,
            "new_lines": new_lines,
            "total_lines": total,
            "done": done,
            "success": job["success"] if done else None,
            "error": job["error"] if done else None,
            "message": job.get("message") if done else None,
        }

        if done and since >= total:
            with self._add_job_lock:
                self._add_jobs.pop(job_id, None)
        return resp

    def remove_directory(self, directory: str) -> dict:
        """Remove a directory from monitoring."""
        path = str(Path(directory).resolve())

        with self._lock:
            observer = self._observers.pop(path, None)
            if path in self.config["directories"]:
                self.config["directories"].remove(path)
        _mutate_config_file(lambda cfg: _cfg_remove_directory(cfg, path), runtime_dirs=[d for d in self.config.get("directories", []) if d != path])
        self._refresh_config_sha()

        if observer:
            observer.stop()
            observer.join(timeout=5)
            logger.info("已停止监控: %s", path)

        nm_dir = Path(path) / ".NoteManager"
        if nm_dir.exists():
            import shutil
            shutil.rmtree(nm_dir, ignore_errors=True)
            logger.info("已删除: %s", nm_dir)

        logger.info("已移除: %s", path)
        self._notify_change("directories_changed")
        return {"ok": True, "message": i18n.t("daemon.remove.done", path=path)}

    def rebuild_directory(self, directory: str, *, full: bool = False) -> dict:
        """Rebuild a directory (tiered by default: only changed files are re-rendered)."""
        path = Path(directory).resolve()
        dir_str = str(path)

        logger.info("重建目录%s: %s", "（全量）" if full else "", path)
        try:
            from notemanager.rebuild import tiered_build

            result = tiered_build(path, force_full=full)
            # 同步重建成功后清掉启动时记录的过期标记：Web 控制面板状态列
            # 和工程页 stale 横幅都依赖它消失（异步 _rebuild_worker 同样会清）。
            with self._stale_dirs_lock:
                self._stale_dirs.pop(dir_str, None)
                self._stale_dirs.pop(directory, None)
            self._notify_change("build_complete", {"directory": dir_str})
            return {"ok": True, "message": i18n.t("daemon.rebuild.single_done", path=path, summary=result.get("summary") or ""),
                    "tier": result.get("tier")}
        except Exception as e:
            logger.error("重建失败: %s: %s", path, e)
            return {"ok": False, "error": i18n.t("daemon.err.rebuild_failed", err=e)}

    def export_project_mobile_zip(self, project_idx: int) -> tuple[bytes, str]:
        """生成供手机本地管家使用的 .html.zip（内存），不写入工程 .NoteManager/html。"""
        from notemanager.export_bundle import export_mobile_html_zip_bytes

        with self._lock:
            dirs = list(self._observers.keys())
        if not 0 <= project_idx < len(dirs):
            raise ValueError(i18n.t("daemon.err.invalid_project"))
        root = Path(dirs[project_idx])
        lock = self._export_progress_lock
        with lock:
            state = self._export_progress.get(project_idx)
            if state and state.get("active"):
                raise ValueError(i18n.t("daemon.err.export_busy"))
            self._export_progress[project_idx] = {
                "active": True, "message": i18n.t("daemon.export.preparing"), "started": time.time(),
            }

        def progress(message: str) -> None:
            logger.info("%s", message)
            with lock:
                state = self._export_progress.get(project_idx)
                if state and state.get("active"):
                    state["message"] = message.strip()

        logger.info("导出 mobile zip: %s", root)
        try:
            params = inspect.signature(export_mobile_html_zip_bytes).parameters
            supports_lang = "lang" in params or any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
            )
            if supports_lang:
                blob, name = export_mobile_html_zip_bytes(root, progress=progress, lang=self.current_language())
            else:
                blob, name = export_mobile_html_zip_bytes(root, progress=progress)
        except Exception as exc:
            with lock:
                self._export_progress[project_idx] = {
                    "active": False, "message": str(exc), "started": time.time(),
                }
            raise
        with lock:
            self._export_progress[project_idx] = {
                "active": False, "message": i18n.t("daemon.export.done"), "started": time.time(),
            }
        return blob, name

    def export_progress(self, project_idx: int) -> dict:
        try:
            project_idx = int(project_idx)
        except (TypeError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        lock = getattr(self, "_export_progress_lock", None)
        states = getattr(self, "_export_progress", {})
        if lock is None:
            return {"ok": True, "active": False, "message": ""}
        with lock:
            state = dict(states.get(project_idx) or {})
        started = float(state.get("started") or 0)
        return {
            "ok": True,
            "active": bool(state.get("active")),
            "message": str(state.get("message") or ""),
            "elapsed": round(max(0.0, time.time() - started), 1) if started else 0,
        }

    def convert_note_zip(
        self, project_idx: int, source_rel_posix: str, to: str, *,
        links: str = "foot", keep_docinfo: bool = False, static_images: str = "auto",
    ) -> tuple[bytes, str, str]:
        """把工程内的一篇笔记转成 md/rst，图片随包打成 zip（内存）。

        返回 (zip 字节, 建议文件名, 转换报告文本)。页面上的“转成其它格式”对话框走这里，
        和命令行 `nmr convert` 是同一条实现（docs/单篇笔记格式转换设计.md）。
        """
        from notemanager.convert_note import ConvertError, ConvertOptions, convert_note

        with self._lock:
            dirs = list(self._observers.keys())
        if not 0 <= project_idx < len(dirs):
            return b"", "", i18n.t("daemon.err.invalid_project")
        root = Path(dirs[project_idx]).resolve()
        rel = Path(str(source_rel_posix or "").replace("\\", "/"))
        if rel.is_absolute() or any(part == ".." for part in rel.parts):
            raise ValueError(i18n.t("daemon.err.bad_note_path"))
        if rel.suffix.lower() not in (".rst", ".md"):
            raise ValueError(i18n.t("daemon.err.only_rst_md"))
        note = (root / rel).resolve()
        try:
            note.relative_to(root)
        except ValueError as e:
            raise ValueError(i18n.t("daemon.err.path_denied")) from e
        if not note.is_file():
            raise FileNotFoundError(i18n.t("daemon.err.note_missing", path=rel.as_posix()))

        with tempfile.TemporaryDirectory(prefix="nm-convert-") as td:
            out_zip = Path(td) / f"{note.stem}.{to}.zip"
            options = ConvertOptions(
                to=to, links=links, keep_docinfo=keep_docinfo, output=out_zip, project_root=root,
                static_images=static_images if static_images in ("auto", "png", "svg", "off") else "auto",
            )
            try:
                result = convert_note(root, note, to, options=options)
            except ConvertError as e:
                raise ValueError(str(e)) from e
            return (
                out_zip.read_bytes(),
                out_zip.name,
                result.report_text(),
            )

    def _runtime_config_info(self) -> dict:
        return {
            "pid": os.getpid(),
            "port": self.port,
            "web_port": self.web_port,
            "transport": self.transport,
            "socket_path": self.socket_path,
        }

    def _port_warnings(self, data: dict) -> list[str]:
        """Soft warnings for ports that cannot be bound (best effort)."""
        warnings: list[str] = []
        effective_transport = str(data.get("transport") or self.transport).lower()
        checks = [("web_port", self.web_port)]
        if effective_transport != "unix":
            checks.append(("port", self.port))
        for key, current in checks:
            value = data.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value == current:
                continue
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    sock.bind(("127.0.0.1", value))
            except OSError:
                warnings.append(i18n.t("daemon.warn.port_in_use", key=key, value=value))
        return warnings

    # ---- 配置模型（docs/config-model.md）----
    # 启动参数（STARTUP_KEYS）：文件里的值是“期望值”，与运行值不一致 → 提示重启；
    # 即时键（LIVE_KEYS）：改内存即生效；运行时状态（directories）：在线增删，reload 时对账。
    def _running_startup(self) -> dict:
        return {"port": self.port, "web_port": self.web_port,
                "transport": self.transport, "socket_path": self.socket_path}

    def _normalized_startup(self, cfg: dict) -> dict:
        """文件里的启动参数按启动时同样的规则归一化，才能和运行值比较。"""
        def _int_or(value, default):
            if isinstance(value, bool):
                return default
            try:
                n = int(value)
            except (TypeError, ValueError):
                return default
            return n if 1 <= n <= 65535 else default

        cfg_transport = str(cfg.get("transport") or "").strip().lower()
        if cfg_transport not in ("unix", "tcp"):
            cfg_transport = "unix" if use_unix_socket() else "tcp"
        if os.name == "nt":
            cfg_transport = "tcp"
        socket_path = ""
        if cfg_transport == "unix":
            raw_socket = str(cfg.get("socket_path") or "").strip()
            if raw_socket and not Path(raw_socket).is_absolute():
                raw_socket = ""
            socket_path = raw_socket or str(DEFAULT_UNIX_SOCKET)
        return {"port": _int_or(cfg.get("port"), DEFAULT_PORT),
                "web_port": _int_or(cfg.get("web_port"), DEFAULT_WEB_PORT),
                "transport": cfg_transport, "socket_path": socket_path}

    def get_pending_config_changes(self) -> dict:
        """运行实例与配置的不一致（只针对启动参数）。

        - ``fields``：期望值与运行值不同的启动参数，重启生效；
        - ``file_edited``：配置文件被手工改过而还没 ``nmr reload``——即时键和目录会在 reload
          时应用，启动参数 reload 后进入 ``fields``。
        """
        fields: list[str] = []
        try:
            cfg = _load_config()
        except (OSError, ValueError, json.JSONDecodeError) as e:
            return {"fields": [], "changed": False, "error": str(e), "file_edited": False}
        running = self._running_startup()
        desired = self._normalized_startup(cfg)
        for key in config_store.STARTUP_KEYS:
            if desired[key] != running[key]:
                fields.append(key)
        file_edited = False
        try:
            _txt, sha = config_store.read_text(CONFIG_FILE)
            file_edited = bool(sha) and sha != self._config_file_sha
        except OSError:
            pass
        return {"fields": fields, "changed": bool(fields), "error": None, "file_edited": file_edited,
                "running": running, "file": {k: cfg.get(k) for k in config_store.STARTUP_KEYS}}

    def _refresh_config_sha(self) -> None:
        try:
            _txt, self._config_file_sha = config_store.read_text(CONFIG_FILE)
        except OSError:
            pass

    def _write_config_file(self, text: str) -> dict:
        """写回 config.json（备份 + 原子写），并记下指纹。"""
        backup_path = None
        try:
            backup_path = _backup_config()
            config_store.write_text_atomic(CONFIG_FILE, text, mode=_config_file_mode())
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.err.save_cfg", err=e)}
        self._config_file_sha = config_store.sha256_text(text)
        return {"ok": True, "backup_path": str(backup_path) if backup_path else ""}

    def apply_config(self, data: dict, *, source: str = "editor") -> dict:
        """把一份完整的配置数据套用到运行实例（程序修改与 nmr reload 共用）。

        即时键 → 改内存；启动参数 → 记为期望值（与运行值不同才提示）；目录 → 对账。
        调用方负责先写文件。返回 applied / pending / notes。
        """
        applied: list[str] = []
        pending: list[str] = []
        notes: list[str] = []
        if "appearance" in data:
            data["appearance"] = config_store.normalize_appearance(data.get("appearance"))
        new_lang_mode = i18n.normalize_lang_mode(data.get("language"))
        cur_lang_mode = self.configured_language()
        if new_lang_mode != cur_lang_mode:
            if new_lang_mode == "auto":
                self.config.pop("language", None)
            else:
                self.config["language"] = new_lang_mode
            i18n.set_configured_language(new_lang_mode)
            applied.append("language")
        new_alias = config_store.extract_aliases(data)
        cur_alias = config_store.extract_aliases(self.config)
        if new_alias != cur_alias:
            self.config.pop("aliases", None)
            if new_alias:
                self.config["alias"] = new_alias
            else:
                self.config.pop("alias", None)
            applied.append("alias")
        for key in config_store.LIVE_KEYS:
            if key in ("alias", "aliases", "language"):
                continue
            new, cur = data.get(key), self.config.get(key)
            same = (new == cur) or (new in (None, "") and cur in (None, ""))   # 缺省与空串视为相同
            if key in data and not same:
                self.config[key] = new
                applied.append(key)
        running = self._running_startup()
        desired = self._normalized_startup(data)
        for key in config_store.STARTUP_KEYS:
            if desired[key] != running[key]:
                pending.append(key)
        if isinstance(data.get("directories"), list):
            # directories 由控制台 / nmr add|remove 在线管理，配置页不呈现；手改了文件里的目录
            # 不做对账（构建慢、同步问题多），明确告诉用户重启或用命令增减
            file_dirs = sorted(str(Path(d).resolve()) for d in data["directories"] if isinstance(d, str) and d and Path(d).is_dir())
            with self._lock:
                runtime_dirs = sorted(str(d) for d in self._observers.keys())
            if file_dirs != runtime_dirs:
                notes.append(i18n.t("daemon.reload.dirs_differ_note"))
        logger.info("配置已套用（%s）: 即时=%s 待重启=%s %s", source, applied, pending, notes)
        if "appearance" in applied:
            try:
                from notemanager.web import invalidate_appearance_cache
                invalidate_appearance_cache()
            except Exception:
                pass
            self._broadcast_appearance()
        if "language" in applied:
            self._broadcast_language()
        return {"applied": applied, "pending": pending, "notes": notes}

    _APPEARANCE_SAMPLE = r"""外观示例
========

这是一段正文，用来看字号、行高、字体和颜色的效果。中文与 English 混排，包含
``行内代码`` 和 *强调*。配置页左侧的控件改动会立刻反映到这里。

第二级标题
----------

- 列表项一：看列表间距是否合适。
- 列表项二：看行高对多行文本的影响，这一行故意写得长一些，看看换行之后的样子。
- 列表项三。

代码块
~~~~~~

.. code-block:: python

    def greet(name: str) -> str:
        # 注释也用代码字体
        return f"你好, {name}!"

表格
~~~~

=====  =====  =====
名称   数值   说明
=====  =====  =====
字号   16px   正文字号
行高   1.6    行与行的距离
=====  =====  =====

数学公式
~~~~~~~~

.. math::

   E = mc^2, \qquad \int_0^1 x^2 \, dx = \frac{1}{3}
"""

    _APPEARANCE_SAMPLE_EN = r"""Appearance Preview
==================

This sample paragraph previews font size, line height, typeface, and colors.
Mixed English and 中文 text with ``inline code`` and *emphasis* updates live as
you adjust controls on the left.

Section Heading
---------------

- Item one: check list spacing.
- Item two: check multi-line line height when a longer sentence wraps across the column width.
- Item three.

Code Block
~~~~~~~~~~

.. code-block:: python

    def greet(name: str) -> str:
        # Comments also use the monospace font
        return f"Hello, {name}!"

Table
~~~~~

=========  =====  ======================
Property   Value  Description
=========  =====  ======================
Font size  16px   Body text size
Leading    1.6    Line-to-line spacing
=========  =====  ======================

Mathematics
~~~~~~~~~~~

.. math::

   E = mc^2, \qquad \int_0^1 x^2 \, dx = \frac{1}{3}
"""

    def appearance_sample_path(self) -> Path:
        is_en = self.current_language() == "en"
        p = HOME_NM_DIR / ("appearance-sample-en.rst" if is_en else "appearance-sample.rst")
        sample = self._APPEARANCE_SAMPLE_EN if is_en else self._APPEARANCE_SAMPLE
        try:
            HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
            if not p.is_file() or p.read_text(encoding="utf-8") != sample:
                p.write_text(sample, encoding="utf-8")
        except OSError:
            pass
        return p

    def appearance_sample_url(self) -> dict:
        """配置页“外观”卡片的示例：走真实渲染管线的临时页（服务时同样注入外观变量）。"""
        try:
            return {"ok": True, "url": self._render_temp_view(self.appearance_sample_path())}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def appearance(self) -> dict:
        return config_store.normalize_appearance(self.config.get("appearance"))

    def appearance_bg_path(self) -> Path | None:
        for ext in ("png", "jpg", "jpeg", "webp", "gif"):
            p = HOME_NM_DIR / f"appearance-bg.{ext}"
            if p.is_file():
                return p
        return None

    def appearance_style_html(self) -> str:
        style = config_store.appearance_style_html(self.config.get("appearance"))
        bg = self.appearance_bg_path()
        if bg is not None and "/api/appearance_bg" in style:
            # 图片换了要让它重新加载：URL 带 mtime，浏览器的缓存才会失效
            style = style.replace("/api/appearance_bg", f"/api/appearance_bg?v={int(bg.stat().st_mtime)}")
        return style

    def save_appearance_bg(self, data: bytes, content_type: str) -> dict:
        """配置页“外观”上传背景图：存到 ~/.NoteManager/appearance-bg.<ext>，页面用 /api/appearance_bg 取。"""
        ext = _PASTE_IMAGE_TYPES.get((content_type or "").split(";")[0].strip().lower())
        if not ext:
            return {"ok": False, "error": i18n.t("daemon.err.bg_img_type")}
        if not data:
            return {"ok": False, "error": i18n.t("daemon.err.bg_img_empty")}
        if len(data) > 8 * 1024 * 1024:
            return {"ok": False, "error": i18n.t("daemon.err.bg_img_too_large")}
        try:
            HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
            for old in self.appearance_bg_path(), *(HOME_NM_DIR / f"appearance-bg.{e}" for e in ("png", "jpg", "jpeg", "webp", "gif")):
                if old is not None and old.is_file():
                    old.unlink()
            (HOME_NM_DIR / f"appearance-bg{ext}").write_bytes(data)
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.err.bg_img_save", err=e)}
        self._touch_appearance()
        return {"ok": True, "url": f"/api/appearance_bg?v={int(time.time())}"}

    def delete_appearance_bg(self) -> dict:
        p = self.appearance_bg_path()
        if p is not None:
            try:
                p.unlink()
            except OSError as e:
                return {"ok": False, "error": str(e)}
        if isinstance(self.config.get("appearance"), dict) and self.config["appearance"].get("bg_image"):
            self.config["appearance"] = dict(self.config["appearance"], bg_image="")
        self._touch_appearance()
        return {"ok": True}

    def _touch_appearance(self) -> None:
        try:
            from notemanager.web import invalidate_appearance_cache
            invalidate_appearance_cache()
        except Exception:
            pass
        self._broadcast_appearance()


    def _broadcast_appearance(self) -> None:
        """外观变了：让所有打开的页面把变量写到自己的根上（不用刷新）。"""
        try:
            from notemanager.web import notify_event
            ap = self.appearance()
            bg = self.appearance_bg_path()
            if bg is not None:
                ap["bg_v"] = int(bg.stat().st_mtime)
            notify_event("appearance_changed", {"appearance": ap})
        except Exception as e:
            logger.debug("广播外观变更失败: %s", e)

    def _broadcast_language(self) -> None:
        """界面语言变了：经 WebSocket 通知所有打开的页面即时切换，无需重建工程。"""
        try:
            from notemanager.web import notify_event
            notify_event(
                "language_changed",
                {
                    "language": self.current_language(),
                    "configured": self.configured_language(),
                },
            )
        except Exception as e:
            logger.debug("广播语言变更失败: %s", e)

    def reload_config(self) -> dict:
        """nmr reload：重读 config.json（手改的入口），按配置模型套用。"""
        with self._reload_lock:
            try:
                text, sha = config_store.read_text(CONFIG_FILE)
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.err.read_cfg", err=e)}
            if text is None:
                return {"ok": False, "error": i18n.t("daemon.err.cfg_missing")}
            try:
                data = config_store.parse_config_text(text)
            except config_store.ConfigValidationError as e:
                return {"ok": False, "error": str(e)}
            errors, warnings = config_store.validate_config_data(data)
            if errors:
                sep = "; " if self.current_language() == "en" else "；"
                return {"ok": False, "error": sep.join(errors), "errors": errors}
            result = self.apply_config(data, source="reload")
            self._config_file_sha = sha
            pending = self.get_pending_config_changes()
            return {"ok": True, "changed": True, "sha256": sha, "runtime": self._runtime_config_info(),
                    "language": self.current_language(),
                    "applied": result["applied"], "pending": result["pending"], "notes": result["notes"],
                    "warnings": warnings, "restart_required": pending["changed"],
                    "pending_fields": pending["fields"], "pending_error": pending["error"],
                    "file_edited": False}

    def get_config_file(self, source: str = "") -> dict:
        """Return config.json text for the Web config editor."""
        pending = self.get_pending_config_changes()
        try:
            if source == "backup":
                text, sha = config_store.read_text(CONFIG_BACKUP_FILE)
                return {
                    "ok": True,
                    "source": "backup",
                    "path": str(CONFIG_BACKUP_FILE),
                    "exists": text is not None,
                    "text": text or "",
                    "sha256": sha,
                    "runtime": self._runtime_config_info(),
                    "pending_restart": pending["changed"],
                    "pending_fields": pending["fields"],
                    "pending_error": pending["error"],
                }

            text, sha = config_store.read_text(CONFIG_FILE)
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.err.read_cfg", err=e)}
        exists = text is not None
        if text is None:
            text = config_store.dump_config(_default_config())
            sha = None
        return {
            "ok": True,
            "source": "config",
            "path": str(CONFIG_FILE),
            "exists": exists,
            "text": text,
            "sha256": sha,
            "backup_path": str(CONFIG_BACKUP_FILE),
            "backup_exists": CONFIG_BACKUP_FILE.is_file(),
            "runtime": self._runtime_config_info(),
            "pending_restart": pending["changed"],
            "pending_fields": pending["fields"],
            "pending_error": pending["error"],
        }

    def save_config_text(
        self, text: str, base_sha256: str | None = None, force: bool = False,
    ) -> dict:
        """Validate and write config.json; never applies it to this process."""
        if not isinstance(text, str):
            return {"ok": False, "error": i18n.t("daemon.err.cfg_must_be_str")}
        try:
            data = config_store.parse_config_text(text)
        except config_store.ConfigValidationError as e:
            return {"ok": False, "error": str(e)}

        errors, warnings = config_store.validate_config_data(data)
        if errors:
            sep = "; " if self.current_language() == "en" else "；"
            return {
                "ok": False,
                "error": sep.join(errors),
                "errors": errors,
                "warnings": warnings,
            }
        editor_warning = config_store.editor_command_warning(data)
        if editor_warning:
            warnings.append(editor_warning)
        warnings.extend(self._port_warnings(data))
        # directories 归运行时所有：页面/原始 JSON 里带来的目录若与运行中不同，视为错误使用，直接覆盖
        with self._lock:
            runtime_dirs = list(self.config.get("directories") or [])
        if data.get("directories") != runtime_dirs:
            # 表单不带 directories（它不在表单里）、手改的与运行中不同，都按运行实例写回。
            # 曾经只在“带了且不同”时才写回：表单保存把键删掉，文件里就没有目录了，
            # 下一次重启 daemon 一个目录都不监控——等于丢用户数据。
            data["directories"] = runtime_dirs
            text = config_store.dump_config(data)
            warnings.append(i18n.t("daemon.warn.dirs_reset_to_running"))
        norm_ap = config_store.normalize_appearance(data.get("appearance")) if "appearance" in data else None
        if norm_ap is not None and (norm_ap != data.get("appearance") or not norm_ap):
            if norm_ap:
                data["appearance"] = norm_ap
                warnings.append(i18n.t("daemon.warn.appearance_clamped"))
                text = config_store.dump_config(data)
            else:
                # 全部默认：文件里不留键（缺省即默认）；套用到运行实例时仍要清掉旧值
                file_data = dict(data)
                file_data.pop("appearance", None)
                data["appearance"] = {}
                text = config_store.dump_config(file_data)

        with config_store.CONFIG_WRITE_LOCK:
            try:
                current_text, current_sha = config_store.read_text(CONFIG_FILE)
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.err.read_cfg", err=e)}
            if base_sha256 and not force and current_sha != base_sha256:
                return {
                    "ok": False,
                    "conflict": True,
                    "error": i18n.t("daemon.err.cfg_conflict"),
                    "current_sha256": current_sha,
                    "warnings": warnings,
                }
            if current_text == text:
                pending = self.get_pending_config_changes()
                return {
                    "ok": True,
                    "changed": False,
                    "path": str(CONFIG_FILE),
                    "sha256": current_sha,
                    "runtime": self._runtime_config_info(),
                    "warnings": warnings,
                    "restart_required": pending["changed"],
                    "pending_restart": pending["changed"],
                    "pending_fields": pending["fields"],
                    "pending_error": pending["error"],
                }

            backup_path = None
            try:
                backup_path = _backup_config()
                config_store.write_text_atomic(
                    CONFIG_FILE, text, mode=_config_file_mode(),
                )
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.err.save_cfg", err=e)}

        saved = {
            "port": data.get("port"),
            "web_port": data.get("web_port"),
            "transport": data.get("transport"),
            "socket_path": data.get("socket_path"),
        }
        saved_web = saved.get("web_port")
        if isinstance(saved_web, int) and saved_web != self.web_port:
            warnings.append(
                i18n.t("daemon.warn.web_port_changed", old=self.web_port, new=saved_web)
            )
        # 配置模型：写文件后立即套用——即时键生效，启动参数进期望值，目录对账（docs/config-model.md）
        self._config_file_sha = config_store.sha256_text(text)
        result = self.apply_config(data, source="editor")
        pending = self.get_pending_config_changes()
        return {
            "ok": True,
            "changed": True,
            "path": str(CONFIG_FILE),
            "sha256": self._config_file_sha,
            "backup_path": str(backup_path) if backup_path else "",
            "runtime": self._runtime_config_info(),
            "language": self.current_language(),
            "saved": saved,
            "warnings": warnings,
            "applied": result["applied"],
            "notes": result["notes"],
            "restart_required": pending["changed"],
            "pending_restart": pending["changed"],
            "pending_fields": pending["fields"],
            "pending_error": pending["error"],
        }

    def list_directories(self) -> dict:
        """List all monitored directories."""
        with self._lock:
            dirs = list(self._observers.keys())
        return {
            "ok": True,
            "data": {
                "directories": dirs,
                "count": len(dirs),
                "default_project": self.config.get("default_project"),
            },
        }

    def get_status(self) -> dict:
        """Get daemon status."""
        with self._lock:
            dirs = list(self._observers.keys())
        status_info = {}
        for d in dirs:
            nm_status = Path(d) / ".NoteManager" / "status.json"
            if nm_status.exists():
                try:
                    status_info[d] = json.loads(
                        nm_status.read_text(encoding="utf-8")
                    )
                except Exception:
                    status_info[d] = {"error": i18n.t("daemon.status.err_read")}
            else:
                status_info[d] = {"error": i18n.t("daemon.status.not_built")}
        config_pending = self.get_pending_config_changes()
        with self._stale_dirs_lock:
            stale_projects = [
                {"directory": d, "reason": reason}
                for d, reason in sorted(self._stale_dirs.items())
            ]
        now = time.time()
        with self._web_lock:
            self._maybe_elect_main_locked(now)
            web_clients = self._web_client_payloads_locked()
            window_count = sum(
                1 for r in self._window_records_locked(now) if r["kind"] == "countable"
            )
            main_client = self._main_id
            main_connected = bool(
                main_client and broadcaster.get_client(main_client) is not None
            )
        return {
            "ok": True,
            "data": {
                "version": NOTEMANAGER_VERSION,
                "pid": os.getpid(),
                "port": self.port,
                "transport": self.transport,
                "socket_path": self.socket_path,
                "web_port": self.web_port,
                "directories": dirs,
                "directory_count": len(dirs),
                "details": status_info,
                "default_project": self.config.get("default_project"),
                "language": self.current_language(),
                "configured_language": self.configured_language(),
                "startup_complete": self._startup_complete_event.is_set(),
                "clients": web_clients,
                "client_count": len(web_clients),
                "max_windows": self._max_windows(),
                "window_count": window_count,
                "main_client": main_client,
                "main_connected": main_connected,
                "config_pending": config_pending["changed"],
                "config_pending_fields": config_pending["fields"],
                "config_pending_error": config_pending["error"],
                "stale_projects": stale_projects,
            },
        }

    # ---- WebUI 里的 `:nmr …`（docs/web-cli.md） ----
    _CLI_MAX_JOBS = 20
    _CLI_KEEP_LINES = 400
    _CLI_PROGRAMS = ("nmr", "notemanager")

    @staticmethod
    def validate_cli_argv(argv: list) -> list[str]:
        """只允许 `nmr`/`notemanager` 自己的子命令：不做 shell，不解释管道/重定向。"""
        args = [str(a) for a in (argv or [])]
        if not args or args[0] not in NoteManagerDaemon._CLI_PROGRAMS:
            raise ValueError(i18n.t("daemon.nmr.only_self"))
        args = args[1:]
        if any(("\n" in a) or ("\r" in a) or ("\x00" in a) for a in args):
            raise ValueError(i18n.t("daemon.nmr.bad_chars"))
        if any(a in ("|", ";", "&&", ">", ">>", "<") for a in args):
            raise ValueError(i18n.t("daemon.nmr.no_pipe"))
        return args

    def handle_cli(self, cmd: dict) -> dict:
        """起一个 `python -m notemanager.cli <args>` 子进程；输出经 SSE cli_output/cli_done 推给 client_id。"""
        from notemanager.web import broadcaster
        try:
            args = self.validate_cli_argv(cmd.get("argv") or [])
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        client_id = str(cmd.get("client_id", "") or "")
        cwd = str(cmd.get("cwd", "") or "")
        if not cwd:
            # 没指定就按发起页面的工程目录：`:nmr view 学习笔记/x.md` 这类相对路径才对得上；
            # 控制台页面不属于任何工程，按用户主目录（`:nmr add ~/notes`、相对路径都以 home 为准）
            client = broadcaster.get_client(client_id) if client_id else None
            if client is not None:
                with self._lock:
                    dirs = list(self._observers.keys())
                if client.project is not None and 0 <= client.project < len(dirs):
                    cwd = dirs[client.project]
        if not cwd:
            cwd = str(Path.home())
        if cwd and not Path(cwd).is_dir():
            cwd = ""
        with self._cli_job_lock:
            # 只保留最近 N 个已结束的任务；运行中的不动
            finished = [k for k, v in self._cli_jobs.items() if v.get("proc") is not None and v["proc"].poll() is not None]
            for k in sorted(finished)[:-self._CLI_MAX_JOBS:]:
                self._cli_jobs.pop(k, None)
            job_id = self._cli_next_id
            self._cli_next_id += 1
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env.setdefault("NMR_NO_COLOR", "1")
        env.setdefault("NMR_LANG", self.current_language())
        popen_kwargs = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "notemanager.cli", *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=cwd or None,
                env=env,
                **popen_kwargs,
            )
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.nmr.start_failed", err=e)}
        job = {"id": job_id, "argv": args, "proc": proc, "lines": [], "client_id": client_id,
               "started": time.time(), "code": None, "killed": False}
        with self._cli_job_lock:
            self._cli_jobs[job_id] = job

        def reader() -> None:
            assert proc.stdout is not None
            try:
                for raw in iter(proc.stdout.readline, b""):
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    job["lines"].append(line)
                    if len(job["lines"]) > self._CLI_KEEP_LINES:
                        del job["lines"][: len(job["lines"]) - self._CLI_KEEP_LINES]
                    if client_id:
                        try:
                            broadcaster.send_to(client_id, "cli_output", {"job": job_id, "line": line})
                        except Exception:
                            pass
            finally:
                code = proc.wait()
                job["code"] = code
                job["ended"] = time.time()
                try:
                    if client_id:
                        broadcaster.send_to(client_id, "cli_done", {"job": job_id, "code": code, "killed": job["killed"]})
                except Exception:
                    pass

        threading.Thread(target=reader, daemon=True).start()
        return {"ok": True, "job": job_id, "argv": args}

    def handle_cli_kill(self, cmd: dict) -> dict:
        job_id = int(cmd.get("job") or 0)
        with self._cli_job_lock:
            job = self._cli_jobs.get(job_id)
        if not job:
            return {"ok": False, "error": i18n.t("daemon.nmr.no_job", job_id=job_id)}
        proc = job["proc"]
        if proc.poll() is not None:
            return {"ok": True, "already": True, "code": proc.returncode}
        job["killed"] = True
        try:
            if os.name == "nt":
                # /T 连子进程（如 nmr check 起的 node）一起结束
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            else:
                import signal
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
        except Exception as e:
            try:
                proc.kill()
            except Exception:
                pass
            return {"ok": True, "warning": str(e)}
        return {"ok": True}

    def handle_search(self, cmd: dict) -> dict:
        """Handle CLI 'search' command: run search once in nmrd and share results with CLI & WebUI."""
        query = cmd.get("query", "")
        if not query:
            return {"ok": False, "error": i18n.t("daemon.search.need_query")}

        ui_mode = str(cmd.get("ui_mode") or "both").strip().lower()
        if ui_mode not in ("both", "cli", "web"):
            ui_mode = "both"

        with self._lock:
            dirs = list(self._observers.keys())

        if not dirs:
            return {"ok": False, "error": i18n.t("daemon.err.no_watched_dirs")}

        project = cmd.get("project")
        idx = self._resolve_project_index(project, dirs)
        if idx is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_project_spec", proj=project)}

        project_dir = Path(dirs[idx])
        typ, _ = parse_search_query(query)
        index_db_file = project_dir / ".NoteManager" / "index.db"
        index_file = project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
        index_available = (typ == "grep") or index_db_file.is_file() or index_file.is_file()
        results = search_project_entries(project_dir, query, limit=200) if index_available else []

        if ui_mode == "cli":
            return {
                "ok": True,
                "ui_mode": "cli",
                "project": idx,
                "project_dir": str(project_dir),
                "index_available": index_available,
                "index_path": str(index_file),
                "results": results,
                "delivered": False,
            }

        sid = secrets.token_hex(8)
        self._put_search_cache(
            sid,
            {"project": idx, "query": query, "results": results},
        )

        hit_params = inspect.signature(_first_search_hit_open_url).parameters
        if "results" in hit_params:
            open_url = _first_search_hit_open_url(
                idx, project_dir, query, results=results, search_id=sid
            )
        else:
            open_url = _first_search_hit_open_url(idx, project_dir, query)

        payload: dict = {
            "query": query,
            "project": idx,
            "sid": sid,
            "results": results,
        }
        if open_url:
            payload["open_url"] = open_url

        if cmd.get("new"):
            base_url = (
                open_url
                or f"/p/{idx}/?q={quote(str(query), safe='')}&nm_search=1&nm_auto=1&nm_sid={sid}"
            )
            result = self._new_page_with_optional_id(
                cmd, base_url, "cli_search", payload
            )
            if result.get("ok"):
                if result.get("new_client_id"):
                    result["message"] = i18n.t("daemon.search.opened_new", query=query)
                result["ui_mode"] = ui_mode
                result["project"] = idx
                result["project_dir"] = str(project_dir)
                result["index_available"] = index_available
                result["index_path"] = str(index_file)
                result["sid"] = sid
                if ui_mode != "web":
                    result["results"] = results
            return result

        raw_target = str(cmd.get("target", "") or "").strip()
        now = time.time()
        with self._web_lock:
            self._maybe_elect_main_locked(now)
            clients = self._web_client_payloads_locked()
            if raw_target:
                target = self._find_web_client_locked(
                    raw_target, include_grace=True, now=now
                )
                if not target:
                    return {
                        "ok": False,
                        "error": i18n.t("daemon.win.not_found", target=raw_target),
                        "clients": clients,
                    }
            else:
                target = (
                    self._main_id
                    if self._main_id
                    and (
                        broadcaster.get_client(self._main_id) is not None
                        or self._main_id in self._prune_grace_locked(now)
                    )
                    else None
                )

        delivered = (
            self._deliver_with_ack(target, "cli_search", payload)
            if target
            else False
        )
        if not delivered and raw_target:
            with self._web_lock:
                clients = self._web_client_payloads_locked()
            return {
                "ok": False,
                "error": i18n.t("daemon.win.unresponsive", target=target),
                "clients": clients,
            }
        if not delivered and not raw_target:
            # 默认窗口在换页宽限期内实际已关闭：若此时已选出新的默认窗口，再投一次
            with self._web_lock:
                self._maybe_elect_main_locked(time.time())
                fallback = (
                    self._main_id
                    if self._main_id
                    and self._main_id != target
                    and broadcaster.get_client(self._main_id) is not None
                    else None
                )
            if fallback and self._deliver_with_ack(fallback, "cli_search", payload):
                target = fallback
                delivered = True

        with self._web_lock:
            clients = self._web_client_payloads_locked()
            main_client = self._main_id
            main_connected = bool(
                main_client and broadcaster.get_client(main_client) is not None
            )

        if delivered:
            message = i18n.t("daemon.search.sent", query=query)
            if target:
                message += i18n.t("daemon.win.suffix", target=target)
        elif ui_mode == "web":
            message = i18n.t("daemon.search.web_no_window")
        else:
            message = i18n.t("daemon.search.terminal_only")
        return {
            "ok": True,
            "ui_mode": ui_mode,
            "message": message,
            "url": open_url,
            "web_port": self.web_port,
            "delivered": delivered,
            "target_client": target if delivered else None,
            "main_client": main_client,
            "main_connected": main_connected,
            "clients": clients,
            "project": idx,
            "project_dir": str(project_dir),
            "index_available": index_available,
            "index_path": str(index_file),
            "sid": sid,
            "results": results if ui_mode != "web" else [],
        }

    def handle_default(self, cmd: dict) -> dict:
        """Set the default project."""
        project = cmd.get("project", "")
        if not project:
            # Show current default
            default = self.config.get("default_project")
            if default:
                return {"ok": True, "message": i18n.t("daemon.default.current", default=default)}
            return {"ok": True, "message": i18n.t("daemon.default.unset")}

        with self._lock:
            dirs = list(self._observers.keys())
        if not dirs:
            return {"ok": False, "error": i18n.t("daemon.err.no_watched_dirs")}

        idx = self._resolve_project_index(project, dirs)
        if idx is None:
            return {"ok": False, "error": i18n.t("daemon.default.proj_not_found", project=project)}

        self.config["default_project"] = dirs[idx]
        _mutate_config_file(lambda cfg: _cfg_set_default(cfg, dirs[idx]), runtime_dirs=list(self.config["directories"]))
        self._refresh_config_sha()
        self._notify_change("default_changed")
        return {"ok": True, "message": i18n.t("daemon.default.set_ok", idx=idx, name=Path(dirs[idx]).name)}

    # ---- quickfix 列表（docs/quickfix-diagnostics.md）----
    # 临时列表存内存，daemon 重启即消失；目标解析在这里做，因为只有 daemon 知道全部工程。
    def _quickfix_lists(self) -> dict:
        """临时 quickfix 列表。落盘在 ~/.NoteManager/quickfix/<id>.json，daemon 重启不丢——
        用户正按清单逐条修改，重启一次就“列表加载失败”是不可接受的。"""
        lst = getattr(self, "_quickfix_registry", None)
        if lst is None:
            lst = self._quickfix_registry = {}
            store = self._quickfix_store_dir()
            if store.is_dir():
                for f in sorted(store.glob("*.json")):
                    try:
                        data = json.loads(f.read_text(encoding="utf-8"))
                        if isinstance(data, dict) and data.get("id"):
                            lst[str(data["id"])] = data
                    except (OSError, ValueError):
                        continue
        return lst

    def _quickfix_store_dir(self) -> Path:
        d = Path.home() / ".NoteManager" / "quickfix"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _save_quickfix_list(self, entry: dict) -> None:
        try:
            f = self._quickfix_store_dir() / f"{entry['id']}.json"
            f.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            logging.getLogger(__name__).warning("临时 quickfix 列表落盘失败: %s", e)

    def _drop_quickfix_list_file(self, qid: str) -> None:
        try:
            (self._quickfix_store_dir() / f"{qid}.json").unlink(missing_ok=True)
        except OSError:
            pass

    def _managed_dirs(self) -> list[str]:
        with self._lock:
            return list(self._observers.keys())

    def handle_quickfix(self, cmd: dict) -> dict:
        op = str(cmd.get("op", "") or "")
        if op == "register":
            from notemanager.review import parse_quickfix, snapshot_line_text
            text = str(cmd.get("text", "") or "")
            records = parse_quickfix(text)
            if not records:
                return {"ok": False, "error": i18n.t("daemon.qf.empty_list")}
            dirs = self._managed_dirs()
            base = Path(str(cmd.get("base", "") or "."))   # CLI 的当前目录：外部/代码文件也按锚点校正行号
            contents: dict[str, list[str]] = {}
            for r in records:
                if r.path in contents:
                    continue
                for src in [Path(r.path) if Path(r.path).is_absolute() else None,
                            *[Path(d) / r.path for d in dirs], base / r.path]:
                    if src is None or not src.is_file():
                        continue
                    try:
                        contents[r.path] = read_source_text(src)[0].split("\n")
                    except (OSError, UnicodeDecodeError, SourceDecodeError):
                        pass
                    break
            snapshot_line_text(records, contents)
            qid = time.strftime("%Y%m%d-%H%M%S") + f"-{len(self._quickfix_lists()) + 1}"
            while qid in self._quickfix_lists():
                qid = qid.rsplit("-", 1)[0] + f"-{int(qid.rsplit('-', 1)[1]) + 1}"
            self._quickfix_lists()[qid] = {
                "id": qid,
                "base": str(cmd.get("base", "") or ""),
                "lines": [r.to_quickfix() for r in records],
                "line_text": {str(i): r.line_text for i, r in enumerate(records)},
                "ctx": {str(i): r.context() for i, r in enumerate(records)},
                "created": time.time(),
            }
            self._save_quickfix_list(self._quickfix_lists()[qid])
            return {"ok": True, "id": qid, "count": len(records),
                    "unmatched": [r.to_quickfix() for r in records if r.anchor and r.anchor_match == "none"],
                    "relocated": sum(1 for r in records if r.anchor and r.anchor_match in ("exact", "similar"))}
        if op == "list":
            return {"ok": True, "lists": [
                {"id": v["id"], "count": len(v["lines"]),
                 "created": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(v["created"]))}
                for v in self._quickfix_lists().values()]}
        if op == "drop":
            qid = str(cmd.get("id", "") or "")
            if qid in self._quickfix_lists():
                del self._quickfix_lists()[qid]
                self._drop_quickfix_list_file(qid)
                return {"ok": True}
            return {"ok": False, "error": i18n.t("daemon.qf.no_such_list", qid=qid)}
        if op == "resolve":
            from notemanager.review import resolve_targets
            paths = [str(x) for x in (cmd.get("paths") or [])]
            try:
                proj = int(cmd.get("project", -1))
            except (TypeError, ValueError):
                proj = -1
            qid = str(cmd.get("id", "") or "")
            base = str(cmd.get("base", "") or "") or (self._quickfix_lists().get(qid) or {}).get("base", "")
            targets = resolve_targets(paths, self._managed_dirs(), proj)
            # 解析不到任何工程的路径（外部笔记）：按清单所在目录找文件，走只读临时渲染页
            for item in targets.values():
                if item.get("kind") == "external":
                    src = (Path(base) / item["path"]).resolve() if base else None
                    item["abs"] = str(src) if src else ""
                    if src and src.is_file() and src.suffix.lower() in (".md", ".rst", ".txt"):
                        try:
                            item["url"] = self._render_temp_view(src)
                        except Exception:
                            item["url"] = None
                    else:
                        item["url"] = None
            # 记录的定位指纹：按需读目标文件的三行上下文（quickfix 文件的记录在构建期没有快照，
            # 页面加载时向 daemon 要一次；adhoc 列表注册时已快照，优先用注册时的）
            contexts: list[list[str] | None] = []
            for item in cmd.get("records") or []:
                path, line = str(item.get("path", "")), int(item.get("line", 0) or 0)
                ctx = None
                lst = self._quickfix_lists().get(qid)
                if lst:
                    for i, ln in enumerate(lst["lines"]):
                        if ln.startswith(path + ":") and (lst.get("ctx") or {}).get(str(i)):
                            parts = ln.split(":", 2)
                            if len(parts) >= 2 and parts[1].isdigit() and int(parts[1]) == line:
                                ctx = lst["ctx"][str(i)]
                                break
                if ctx is None:
                    tg = targets.get(path) or {}
                    src = Path(tg.get("abs") or "")   # current/project 都是绝对路径；external 由上面按 base 解析
                    if src and src.is_file():
                        try:
                            from notemanager.review import line_context
                            ctx = line_context(src.read_text(encoding="utf-8").split("\n"), line)
                        except (OSError, UnicodeDecodeError):
                            ctx = None
                contexts.append(ctx)
            return {"ok": True, "targets": targets, "contexts": contexts}
        if op == "temp_url":
            try:
                return {"ok": True, "url": self._render_temp_view(Path(str(cmd.get("file", ""))))}
            except Exception as e:
                return {"ok": False, "error": str(e)}
        return {"ok": False, "error": i18n.t("daemon.qf.unknown_op", op=op)}

    def get_quickfix_list(self, qid: str) -> dict | None:
        return self._quickfix_lists().get(qid)

    def handle_view(self, cmd: dict) -> dict:
        """Handle CLI 'view' command: show a source file in one web page."""
        file_path = cmd.get("file", "")
        if not file_path:
            return {"ok": False, "error": i18n.t("daemon.view.need_file")}
        # `nmr view 分析.md#L11-28`：行/范围锚点（docs/temp-links.md）→ 笔记页 #L11-28 高亮，代码页 ?line=
        frag = str(cmd.get("hash", "") or "")
        if "#" in file_path and not frag:
            file_path, _, frag = file_path.partition("#")
        source = Path(file_path).expanduser().resolve()
        if not source.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_not_found", path=source)}
        ext = source.suffix.lower()
        is_note = ext in _TEMP_NOTE_EXTS
        if not is_note and ext not in _TEMP_CODE_EXTS:
            return {"ok": False, "error": i18n.t("daemon.view.unsupported_ext")}

        with self._lock:
            dirs = list(self._observers.keys())

        target_url = ""
        message = ""
        force_temp = bool(cmd.get("temp")) or not is_note
        # If file belongs to a managed project, jump to that project HTML directly.
        # ``temp`` forces the standalone /temp page even for managed files.
        if not force_temp:
            for idx, d in enumerate(dirs):
                root = Path(d)
                try:
                    rel = source.relative_to(root)
                except ValueError:
                    continue
                target_url = f"/p/{idx}/{rel.with_suffix('.html').as_posix()}"
                message = i18n.t("daemon.view.jumped", url=target_url)
                break
        if not target_url:
            target_url = self._render_temp_view(source)
            message = i18n.t("daemon.view.temp_rendered", url=target_url)
        # 可选查询串与片段（如 qf=adhoc:<id>&nm-line=84）：页面脚本据此进入对应视图
        query = str(cmd.get("query", "") or "").strip().lstrip("?")
        if query:
            target_url += ("&" if "?" in target_url else "?") + query
        hash_frag = (frag or str(cmd.get("hash", "") or "")).strip().lstrip("#")
        line_spec = _line_from_fragment(hash_frag)
        if not is_note and line_spec:
            target_url += ("&" if "?" in target_url else "?") + "line=" + str(_links_first_line(line_spec))
        elif hash_frag:
            from urllib.parse import quote
            target_url += "#" + quote(hash_frag, safe="=-_./")

        if cmd.get("new"):
            return self._new_page_with_optional_id(
                cmd, target_url, "cli_view", {"url": target_url}
            )

        raw_target = str(cmd.get("target", "") or "").strip()
        now = time.time()
        with self._web_lock:
            self._maybe_elect_main_locked(now)
            clients = self._web_client_payloads_locked()
            if raw_target:
                target = self._find_web_client_locked(
                    raw_target, include_grace=True, now=now
                )
                if not target:
                    return {
                        "ok": False,
                        "error": i18n.t("daemon.win.not_found", target=raw_target),
                        "clients": clients,
                    }
            elif cmd.get("prefer_active"):
                target = (
                    max(clients, key=lambda c: c["last_active"])["id"]
                    if clients
                    else None
                )
            else:
                target = (
                    self._main_id
                    if self._main_id
                    and (
                        broadcaster.get_client(self._main_id) is not None
                        or self._main_id in self._prune_grace_locked(now)
                    )
                    else None
                )

        delivered = (
            self._deliver_with_ack(target, "cli_view", {"url": target_url})
            if target
            else False
        )
        if not delivered and raw_target:
            with self._web_lock:
                clients = self._web_client_payloads_locked()
            return {
                "ok": False,
                "error": i18n.t("daemon.win.unresponsive", target=target),
                "clients": clients,
            }
        if not delivered and not raw_target:
            # 默认窗口刚被关闭（宽限期超时已清掉）：若选出了其他在线窗口则投给它，否则走开新窗口/上限复用
            with self._web_lock:
                self._maybe_elect_main_locked(time.time())
                fallback = (
                    self._main_id
                    if self._main_id
                    and self._main_id != target
                    and broadcaster.get_client(self._main_id) is not None
                    else None
                )
            if fallback and self._deliver_with_ack(
                fallback, "cli_view", {"url": target_url}
            ):
                target = fallback
                delivered = True

        with self._web_lock:
            clients = self._web_client_payloads_locked()
            main_client = self._main_id
            main_connected = bool(
                main_client and broadcaster.get_client(main_client) is not None
            )

        if not delivered and not raw_target:
            result = self._open_or_reuse("", target_url)
            if result.get("new_client_id"):
                result["message"] = i18n.t("daemon.win.no_window_prefix", msg=result["message"])
            result.update({
                "main_client": main_client,
                "main_connected": main_connected,
                "clients": clients,
            })
            return result
        if delivered:
            message += i18n.t("daemon.win.suffix", target=target)
        return {
            "ok": True,
            "message": message,
            "url": target_url,
            "web_port": self.web_port,
            "delivered": delivered,
            "target_client": target,
            "main_client": main_client,
            "main_connected": main_connected,
            "clients": clients,
        }

    def get_help_html_dir(self, lang: str | None = None) -> Path:
        """Return the lazily-built packaged help project HTML directory for *lang*."""
        from notemanager.help import ensure_help_html
        effective = lang or self.current_language()
        return ensure_help_html(lang=effective)

    def get_temp_view_dir(self) -> Path:
        """Directory for temporary rendered single-file pages."""
        temp_dir = HOME_NM_DIR / "temp_views"
        temp_dir.mkdir(parents=True, exist_ok=True)
        return temp_dir

    TEMP_OPEN_TTL = 300.0

    def _temp_open_prune(self, key: str, now: float | None = None) -> dict[str, float]:
        now = time.monotonic() if now is None else now
        with self._temp_open_lock:
            leases = self._temp_open.get(key) or {}
            live = {token: ts for token, ts in leases.items() if now - ts <= self.TEMP_OPEN_TTL}
            if live:
                self._temp_open[key] = live
            else:
                self._temp_open.pop(key, None)
            return live

    def mark_temp_open(self, key: str, token: str = "", *, load: bool = False) -> None:
        if not re.fullmatch(r"[0-9a-f]{16}", str(key or "")):
            return
        token = str(token or "__legacy__")
        now = time.monotonic()
        with self._temp_open_lock:
            leases = self._temp_open.setdefault(key, {})
            if load:
                leases["__load__"] = now
            else:
                leases.pop("__load__", None)
                leases[token] = now
            self._temp_open[key] = {
                t: ts for t, ts in leases.items() if now - ts <= self.TEMP_OPEN_TTL
            }

    def mark_temp_closed(self, key: str, token: str = "") -> None:
        if not re.fullmatch(r"[0-9a-f]{16}", str(key or "")):
            return
        token = str(token or "__legacy__")
        with self._temp_open_lock:
            leases = self._temp_open.get(key)
            if not leases:
                return
            leases.pop(token, None)
            now = time.monotonic()
            live = {t: ts for t, ts in leases.items() if now - ts <= self.TEMP_OPEN_TTL}
            if live:
                self._temp_open[key] = live
            else:
                self._temp_open.pop(key, None)

    def is_temp_open(self, key: str) -> bool:
        if not re.fullmatch(r"[0-9a-f]{16}", str(key or "")):
            return False
        return bool(self._temp_open_prune(key))

    def _remove_temp_record(self, key: str) -> None:
        root = self.get_temp_view_dir().resolve()
        for name in (f"{key}.html", f"{key}.meta.json"):
            path = (root / name).resolve()
            if path.parent != root:
                raise OSError(i18n.t("daemon.err.temp_path_escape"))
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def clean_temp_views(self, mode: str = "all", pattern: str = "", key: str = "") -> dict:
        """Delete temporary-page records, never source files or open pages.

        mode=all|missing|pattern|key. A record is the temp HTML + meta pair only.
        """
        mode = str(mode or "").strip().lower()
        if mode not in ("all", "missing", "pattern", "key"):
            return {"ok": False, "error": i18n.t("daemon.temp.bad_clean_mode")}
        if mode == "key":
            key = str(key or "").strip()
            if not re.fullmatch(r"[0-9a-f]{16}", key):
                return {"ok": False, "error": i18n.t("daemon.err.bad_temp_num")}
            if self.is_temp_open(key):
                return {"ok": False, "skipped_open": True, "error": i18n.t("daemon.err.temp_open_cannot_del")}
            root = self.get_temp_view_dir()
            if not (root / f"{key}.html").is_file() and not (root / f"{key}.meta.json").is_file():
                return {"ok": False, "error": i18n.t("daemon.err.temp_not_found")}
            try:
                self._remove_temp_record(key)
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.temp.delete_failed", err=e)}
            return {"ok": True, "deleted": [key], "skipped_open": [], "mode": mode}

        if mode == "pattern":
            pattern = str(pattern or "").strip()
            if not pattern:
                return {"ok": False, "error": i18n.t("daemon.temp.empty_pattern")}
        needle = pattern.lower() if mode == "pattern" else ""
        items = self.list_temp_views(limit=None)
        deleted: list[str] = []
        skipped_open: list[str] = []
        matched = 0
        for item in items:
            key = item["key"]
            if not item.get("source_path") and mode == "missing":
                select = True
            elif mode == "missing":
                select = not item.get("source_exists")
            elif mode == "all":
                select = True
            else:
                fields = [item.get("source_path", ""), item.get("title", ""),
                          item.get("key", ""), item.get("url", "")]
                select = any(fnmatch.fnmatchcase(str(f).lower(), needle) for f in fields)
            if not select:
                continue
            matched += 1
            if self.is_temp_open(key):
                skipped_open.append(key)
                continue
            try:
                self._remove_temp_record(key)
                deleted.append(key)
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.temp.delete_failed", err=e), "deleted": deleted,
                        "skipped_open": skipped_open, "mode": mode}
        return {"ok": True, "deleted": deleted, "skipped_open": skipped_open,
                "matched": matched, "mode": mode, "pattern": pattern}

    def resolve_to(self, target: str) -> dict:
        """Resolve the colon command ``:to`` target to a WebUI URL.

        Exact project/path resolution wins. If nothing matches exactly, a
        case-insensitive contiguous substring search is attempted over entry
        paths within the selected/default project. A unique match returns a URL;
        multiple matches return ``candidates`` so the WebUI can show a picker
        instead of silently choosing one.
        """
        target = str(target or "").strip()
        if target == "$$":
            return {"ok": True, "url": "/"}

        def fail(message: str) -> dict:
            return {"ok": False, "error": message}

        with self._lock:
            dirs = list(self._observers.keys())
        if not dirs:
            return fail(i18n.t("daemon.to.no_projects"))

        idx: int | None = None
        rel = ""
        matched_projects: list[int] | None = None
        if target.startswith("$"):
            rest = target[1:]
            if rest.startswith("#"):
                num, sep, path = rest[1:].partition("/")
                try:
                    idx = int(num)
                except ValueError:
                    return fail(i18n.t("daemon.to.bad_proj_num", num=num))
                if idx < 0 or idx >= len(dirs):
                    return fail(i18n.t("daemon.to.proj_num_missing", idx=idx))
                rel = path if sep else ""
            else:
                name, sep, path = rest.partition("/")
                if not name:
                    return fail(i18n.t("daemon.to.need_proj_name"))
                exact = [i for i, d in enumerate(dirs) if Path(d).name == name]
                if exact:
                    idx = exact[0]
                    rel = path
                else:
                    matched_projects = _to_project_matches(dirs, name)
                    if not matched_projects:
                        return fail(i18n.t("daemon.default.proj_not_found", project=name))
                    if len(matched_projects) == 1:
                        idx = matched_projects[0]
                        rel = path
                        matched_projects = None
                    else:
                        rel = path
                        if not rel.strip("/"):
                            candidates = [
                                _to_project_candidate(i, dirs[i]) for i in matched_projects
                            ]
                            return _to_choice_response(candidates, target)
        else:
            try:
                idx = self._resolve_project_index(None, dirs)
            except Exception:
                idx = 0
            if idx is None or idx < 0 or idx >= len(dirs):
                return fail(i18n.t("daemon.to.no_default_proj"))
            rel = target

        rel = str(rel or "").replace("\\", "/").strip("/")

        if matched_projects:
            # Multiple projects matched the project-name substring. Prefer an
            # exact path in any of them; otherwise combine path substring matches.
            exact_candidates: list[dict] = []
            for i in matched_projects:
                root_i = Path(dirs[i]).resolve()
                status, payload = _to_exact_path_result(root_i, i, rel)
                if status == "error":
                    return fail(str(payload))
                if status == "hit":
                    exact_candidates.append(payload)
                elif status == "candidates":
                    exact_candidates.extend(payload)
            if exact_candidates:
                return _to_choice_response(exact_candidates, target)
            path_candidates: list[dict] = []
            for i in matched_projects:
                root_i = Path(dirs[i]).resolve()
                path_candidates.extend(_to_path_matches(root_i, i, rel))
            if not path_candidates:
                return fail(i18n.t("daemon.to.target_not_found", target=target or rel))
            return _to_choice_response(_to_sort_path_candidates(rel, path_candidates), target)

        if idx is None or idx < 0 or idx >= len(dirs):
            return fail(i18n.t("daemon.to.no_default_proj"))
        root = Path(dirs[idx]).resolve()
        if not rel or rel == ".":
            return {"ok": True, "url": f"/p/{idx}/"}

        status, payload = _to_exact_path_result(root, idx, rel)
        if status == "error":
            return fail(str(payload))
        if status == "hit":
            return {"ok": True, "url": payload["url"]}
        if status == "candidates":
            return _to_choice_response(payload, target)

        path_candidates = _to_path_matches(root, idx, rel)
        if not path_candidates:
            return fail(i18n.t("daemon.to.target_not_found", target=target or rel))
        return _to_choice_response(path_candidates, target)

    def handle_temp(self, cmd: dict) -> dict:
        op = str(cmd.get("op") or "list").strip().lower()
        if op == "list":
            return {"ok": True, "items": self.list_temp_views(limit=None)}
        if op == "clean":
            return self.clean_temp_views("missing")
        if op == "clear":
            return self.clean_temp_views("all")
        if op == "delete":
            pattern = str(cmd.get("pattern") or "").strip()
            if not pattern:
                return {"ok": False, "error": i18n.t("daemon.temp.need_pattern")}
            return self.clean_temp_views("pattern", pattern=pattern)
        return {"ok": False, "error": i18n.t("daemon.temp.unknown_op", op=op)}

    def list_temp_views(self, limit: int | None = 200) -> list[dict]:
        """Return existing temporary pages, newest first (for the /temp/ index)."""
        root = self.get_temp_view_dir()
        items: list[dict] = []
        for meta_path in root.glob("*.meta.json"):
            key = meta_path.name[:-len(".meta.json")]
            if not re.fullmatch(r"[0-9a-f]{16}", key):
                continue
            html_path = root / f"{key}.html"
            if not html_path.is_file():
                continue
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            source = Path(str(meta.get("source_path", ""))).expanduser()
            items.append({
                "key": key,
                "url": f"/temp/{key}.html",
                "title": str(meta.get("title") or source.stem or key),
                "source_path": str(source) if meta.get("source_path") else "",
                "source_exists": source.is_file() if meta.get("source_path") else False,
                "open": self.is_temp_open(key),
                "rendered_at": float(meta.get("rendered_at") or 0),
            })
        items.sort(key=lambda item: (item["rendered_at"], item["key"]), reverse=True)
        return items if limit is None else items[:limit]

    def save_temp_source(self, temp_key: str, content: str) -> dict:
        """Save a built-in editor buffer for a temporary page.

        Only files that already have a temporary-page meta entry can be saved;
        the client never supplies a path. The page is re-rendered immediately.
        """
        if not re.fullmatch(r"[0-9a-f]{16}", str(temp_key or "")):
            return {"ok": False, "error": i18n.t("daemon.err.bad_temp_num")}
        root = self.get_temp_view_dir()
        meta_path = root / f"{temp_key}.meta.json"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {"ok": False, "error": i18n.t("daemon.err.temp_expired_reopen")}
        source_path = str(meta.get("source_path") or "")
        if not source_path:
            return {"ok": False, "error": i18n.t("daemon.err.temp_missing_source")}
        source = Path(source_path).expanduser().resolve()
        if not source.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.source_missing")}
        if self._temp_key_for_source(source) != temp_key:
            return {"ok": False, "error": i18n.t("daemon.err.temp_source_mismatch")}
        try:
            old = read_source_text(source)[0]
        except (OSError, UnicodeDecodeError, SourceDecodeError) as e:
            return {"ok": False, "error": i18n.t("daemon.temp.read_src_failed", err=e)}
        if old == content:
            return {"ok": True, "globals_pending": False, "temp": True,
                    "source_path": str(source), "same": True}
        try:
            _write_source_atomic(source, content)
            self._render_temp_view(source, force=True)
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.temp.save_failed", err=e)}
        return {"ok": True, "globals_pending": False, "temp": True,
                "source_path": str(source), "temp_url": f"/temp/{self._temp_key_for_source(source)}.html"}

    @staticmethod
    def _temp_key_for_source(source: Path) -> str:
        return hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _current_temp_renderer_signature() -> str:
        return _temp_renderer_signature()

    def _refresh_temp_view_if_stale(self, html_path: Path) -> None:
        """If source file changed, re-render the temporary HTML in-place."""
        try:
            key = html_path.name[:-len(".html")]
        except Exception:
            return
        meta_path = html_path.with_suffix(".meta.json")
        if not meta_path.is_file():
            return
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return
        source_path = meta.get("source_path")
        if not source_path:
            return
        source = Path(source_path).expanduser().resolve()
        if not source.is_file():
            return
        try:
            current_mtime = source.stat().st_mtime_ns
        except OSError:
            return
        current_sig = self._current_temp_renderer_signature()
        is_code_temp = source.suffix.lower() not in (".md", ".rst", ".txt")
        same_lang = (not is_code_temp) or (str(meta.get("lang") or "zh") == self.current_language())
        if int(meta.get("mtime_ns", -1)) == current_mtime and str(meta.get("renderer_sig", "")) == current_sig and same_lang:
            return
        self._render_temp_view(source, force=True)

    def _render_temp_view(self, source: Path, *, force: bool = False) -> str:
        """Render one unmanaged source file to temporary HTML.

        A cached temp page is refreshed automatically when the source file's mtime changes.
        """
        ext = source.suffix.lower()
        if ext in (".md", ".rst", ".txt"):
            content = read_source_text(source)[0]
            if ext == ".rst":
                rendered = render_rst(content, str(source))
            elif ext == ".txt":
                rendered = render_txt(content, str(source))
            else:
                rendered = render_md(content, str(source))
        else:
            # 代码/配置文件（引用定位打开 .py/.c/…）：渲染面板只有一行说明，源码页可编辑
            content = read_source_text(source)[0]
            rendered = {"body": i18n.t("daemon.temp.code_file_banner", name=source.name),
                        "toc": "", "warnings": [], "dtags": [], "title": source.stem}

        title = source.stem
        key = self._temp_key_for_source(source)
        body = rendered.get("body", "")
        body = self._rewrite_temp_body_links(body, source)
        toc = rendered.get("toc", "")
        warnings = rendered.get("warnings", [])
        html = wrap_html(
            body=body,
            title=title,
            html_rel_path="index.html",
            toc=toc,
            source=content,
            warnings=warnings,
            source_path=str(source),
            source_abs_path=str(source),
            dtags=rendered.get("dtags", []),
            page_flavor="temp",
            temp_key=key,
            heading_lines=rendered.get("heading_lines"),
            # 临时单文件不属于任何工程，没有工程首页；Home 回控制台让用户选工程。
            home_href="/",
        )

        temp_dir = self.get_temp_view_dir()
        static_dir = temp_dir / "_static"
        static_dir.mkdir(parents=True, exist_ok=True)
        from notemanager.builder import _copy_static_assets  # local import
        _copy_static_assets(static_dir)

        out_name = f"{key}.html"
        meta_name = f"{key}.meta.json"
        meta = {
            "source_path": str(source),
            "mtime_ns": source.stat().st_mtime_ns,
            "content_sha1": hashlib.sha1(content.encode("utf-8")).hexdigest(),
            "renderer_sig": self._current_temp_renderer_signature(),
            "rendered_at": time.time(),
            "title": title,
            "lang": self.current_language(),
        }
        (temp_dir / out_name).write_text(html, encoding="utf-8")
        (temp_dir / meta_name).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"/temp/{out_name}"

    def _temp_link_for_target(self, target: Path, frag: str, base_dir: Path, source: Path) -> str:
        """临时页里指向别的笔记的链接：在监控工程里 → 工程页（可编辑、带索引）；否则 → 临时页。
        都带 #L 行号/范围（highlight=）、来源名（from=）和来源页地址（from_url=，目标页的“返回”）。
        同页切换不开新标签页：浏览器后退就能回到原页（滚动位置由 bfcache 恢复）。"""
        line = _line_from_fragment(frag)
        rel = self._project_rel_for_path(target)
        from_url = f"/temp/{self._temp_key_for_source(source)}.html"
        if rel is not None:
            idx, rel_path = rel
            url = f"/p/{idx}/{quote(rel_path.with_suffix('.html').as_posix())}"
            params = {"from_url": from_url}
            if line:
                params["highlight"] = line
            params["from"] = source.name
            if frag and not line and frag.startswith("L"):
                pass
            elif frag and not line:
                url += "#" + quote(frag, safe="")
            return url + ("?" + urlencode(params) if params else "")
        q = {"file": str(target), "base": str(base_dir), "from": source.name, "from_url": from_url}
        q.update(self._link_sig_for(target, base_dir))
        if line:
            q["line"] = line   # /temp/open 会把 line 转成目标页的 ?highlight=（笔记）或 ?line=（代码）
        elif frag:
            q["anchor"] = frag
        return "/temp/open?" + urlencode(q)

    def _link_sig_for(self, target: Path, base_dir: Path) -> dict[str, str]:
        """目标不在 base 目录下（报告用绝对路径引用别处的源码）→ 带签名，/temp/open 只认带签名的。"""
        try:
            target.resolve().relative_to(base_dir.resolve())
            return {}
        except (ValueError, OSError):
            return {"sig": _links_sign(self._link_secret, str(target))}

    def _project_rel_for_path(self, target: Path):
        with self._lock:
            dirs = list(self._observers.keys())
        for idx, d in enumerate(dirs):
            try:
                return idx, target.resolve().relative_to(Path(d).resolve())
            except ValueError:
                continue
        return None

    def _rewrite_temp_body_links(self, html_body: str, source: Path) -> str:
        """Rewrite unmanaged-body local links/assets to temp handlers."""
        if not html_body:
            return html_body
        from html.parser import HTMLParser
        import urllib.parse

        base_dir = source.parent

        def _is_external_scheme(s: str) -> bool:
            sl = s.lower()
            return sl.startswith(("http://", "https://", "mailto:", "javascript:", "data:"))

        def _resolve_local_ref(raw: str) -> tuple[Path | None, str]:
            parsed = urllib.parse.urlparse(raw)
            frag = parsed.fragment or ""
            if parsed.scheme and parsed.scheme.lower() != "file":
                return None, frag
            if parsed.netloc and parsed.scheme.lower() != "file":
                return None, frag
            p_raw = parsed.path or ""
            if parsed.scheme.lower() == "file":
                p_raw = urllib.parse.unquote(p_raw)
            if not p_raw:
                return None, frag
            cand = Path(p_raw)
            if not cand.is_absolute():
                cand = (base_dir / cand).resolve()
            else:
                cand = cand.resolve()
            return cand, frag

        def _note_target_from_href(raw_href: str) -> tuple[Path | None, str]:
            target, frag = _resolve_local_ref(raw_href)
            if target is None:
                return None, frag
            suf = target.suffix.lower()
            if suf in (".md", ".rst", ".txt") and target.is_file():
                return target, frag
            if suf == ".html":
                stem = target.with_suffix("")
                for ext in (".md", ".rst", ".txt"):
                    cand = stem.with_suffix(ext)
                    if cand.is_file():
                        return cand, frag
            return None, frag

        daemon = self   # 嵌套类里的 self 是解析器，不是 daemon

        class _TempLinkRewriter(HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=False)
                self.parts: list[str] = []
                # 带行号的链接：文字里没写行号时，渲染出来补上（sim.py L12-30），读者一眼知道指向哪几行
                self._a_line: str | None = None
                self._a_start = 0

            def _fmt(self, tag: str, attrs) -> str:
                if attrs:
                    return "<" + tag + " " + " ".join(f'{k}="{v}"' for k, v in attrs) + ">"
                return f"<{tag}>"

            def handle_starttag(self, tag: str, attrs):
                new_attrs = list(attrs)
                for i, (k, v) in enumerate(new_attrs):
                    if not isinstance(v, str):
                        continue
                    if k == "href":
                        href = v.strip()
                        if not href or href.startswith("#") or _is_external_scheme(href):
                            continue
                        note_target, frag = _note_target_from_href(href)
                        if note_target is not None:
                            new_href = daemon._temp_link_for_target(note_target, frag, base_dir, source)
                            if new_href:
                                new_attrs[i] = (k, new_href)
                                continue
                        local_target, frag2 = _resolve_local_ref(href)
                        if local_target is not None and local_target.is_file():
                            if local_target.suffix.lower() in _TEMP_CODE_EXTS:
                                # 代码文件：临时页（只读源码视图），新标签页打开，#L 行号 → ?line
                                line = _line_from_fragment(frag2)
                                q = {"file": str(local_target), "base": str(base_dir), "from": source.name,
                                     "from_url": f"/temp/{daemon._temp_key_for_source(source)}.html"}
                                q.update(daemon._link_sig_for(local_target, base_dir))
                                if line:
                                    q["line"] = line
                                new_attrs[i] = (k, "/temp/open?" + urlencode(q))
                                continue
                            q = urlencode({"file": str(local_target), "base": str(base_dir)})
                            new_attrs[i] = (k, f"/temp/asset?{q}")
                    elif k == "src":
                        src = v.strip()
                        if not src or _is_external_scheme(src):
                            continue
                        local_target, _ = _resolve_local_ref(src)
                        if local_target is not None and local_target.is_file():
                            q = urlencode({"file": str(local_target), "base": str(base_dir)})
                            new_attrs[i] = (k, f"/temp/asset?{q}")
                tag_html = self._fmt(tag, new_attrs)
                if tag == "a":
                    self._a_line = None
                    href = dict((k, v) for k, v in new_attrs if k == "href").get("href", "")
                    m = re.search(r"[?&](?:line|highlight)=([0-9]+(?:-[0-9]+)?)", href or "")
                    if m:
                        self._a_line = m.group(1)
                        self._a_start = len(self.parts)
                self.parts.append(tag_html)

            def handle_endtag(self, tag: str):
                if tag == "a" and self._a_line:
                    text = "".join(self.parts[self._a_start:])
                    plain = re.sub(r"<[^>]+>", "", text)
                    if not re.search(r"(^|[^A-Za-z])L\d|#\d|\d+\s*[-~–]\s*\d+|行", plain):
                        self.parts.append(f'<span class="nm-ref-lines">L{self._a_line.replace("-", "–")}</span>')
                    self._a_line = None
                self.parts.append(f"</{tag}>")

            def handle_data(self, data: str):
                self.parts.append(data)

            def handle_entityref(self, name: str):
                self.parts.append(f"&{name};")

            def handle_charref(self, name: str):
                self.parts.append(f"&#{name};")

            def handle_comment(self, data: str):
                self.parts.append(f"<!--{data}-->")

            def handle_decl(self, decl: str):
                self.parts.append(f"<!{decl}>")

            def handle_pi(self, data: str):
                self.parts.append(f"<?{data}>")

            def get_result(self) -> str:
                return "".join(self.parts)

        parser = _TempLinkRewriter()
        try:
            parser.feed(html_body)
            parser.close()
            return parser.get_result()
        except Exception:
            return html_body

    def _validated_source_rel(
        self, project_root: Path, source_rel_posix: str,
    ) -> tuple[Path, Path] | tuple[None, None]:
        """若合法则返回 (工程根 pathlib.Path, 源文件相对 Path)，否则 (None, None)。"""
        rel = Path(source_rel_posix.replace("\\", "/"))
        if rel.is_absolute() or any(p == ".." for p in rel.parts):
            return None, None
        if rel.suffix.lower() not in (".md", ".rst", ".txt"):
            return None, None
        root = project_root.resolve()
        abs_src = (root / rel).resolve()
        if not str(abs_src).startswith(str(root)):
            return None, None
        return root, rel

    def write_text_file(
        self,
        project_idx: int,
        source_rel_posix: str,
        path: str,
        content: str,
        overwrite: bool = False,
    ) -> dict:
        """Vim 的 ``:w {file}``：把编辑器缓冲区写到一个任意文件，当前笔记不动。

        路径在这里解析（浏览器只负责原样传来）：``~`` 用 expanduser 展开（Windows 走
        USERPROFILE，同样有效），Windows 的反斜杠和正斜杠 pathlib 都认，绝对路径照写，
        相对路径相对工程根目录（这个编辑器的 cwd）。只写普通文件：目标是目录拒绝；
        已存在必须 overwrite（E13）；父目录不存在不隐式创建（E212）。错误文案沿用 Vim 的
        错误号，用户一看就知道怎么改。目标就是当前笔记自己时返回 same_file，前端改走
        普通保存（那条路会触发重建）。"""
        path = str(path or "").strip()
        if not path:
            return {"ok": False, "error": i18n.t("daemon.save.e32")}
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        expanded = Path(os.path.expanduser(path))
        target = (expanded if expanded.is_absolute() else root / expanded).resolve()
        root_rel, rel = self._validated_source_rel(root, source_rel_posix)
        if root_rel is not None and rel is not None and target == (root / rel).resolve():
            return {"ok": False, "same_file": True, "path": str(target)}
        if target.is_dir():
            return {"ok": False, "error": i18n.t("daemon.save.e212_is_dir", path=path)}
        if target.exists() and not overwrite:
            return {"ok": False, "error": i18n.t("daemon.save.e13_exists", path=path)}
        if not target.parent.is_dir():
            return {"ok": False, "error": i18n.t("daemon.save.e212_no_parent", path=path, parent=target.parent)}
        try:
            target.write_text(content, encoding="utf-8", newline="\n")
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.save.e212_err", path=path, err=e)}
        return {"ok": True, "path": str(target), "bytes": len(content.encode("utf-8"))}

    def _save_project_lock(self, root: Path):
        """同一工程的保存、watcher 和后台阶段共用一把可重入锁。"""
        from notemanager.index_update import project_lock

        return project_lock(root)

    def _schedule_globals_build(self, root: Path, delay: float = 3.0) -> None:
        """页面写完后空闲几秒，再后台重建全局产物。

        保存路径上的页面/SQLite 已经同步返回；概览/首页/活动/资源/状态这类 O(N)
        产物等到连续输入停下来再做。窗口用来合并连续保存：用户连按 :w 时页面阶段各走
        各的（很快），全局产物只建最后一次。等待期间页面已经可见，浏览器不会再停在
        “保存中…”。
        """
        key = str(Path(root).resolve())
        with self._save_build_lock:
            self._save_globals_gen[key] = self._save_globals_gen.get(key, 0) + 1
            gen = self._save_globals_gen[key]
            old = self._save_globals_timers.pop(key, None)
            if old is not None:
                old.cancel()
            timer = threading.Timer(delay, self._run_globals_build, args=(key, gen))
            timer.daemon = True
            self._save_globals_timers[key] = timer
            timer.start()

    def _run_globals_build(self, key: str, gen: int) -> None:
        """后台重建全局产物；完成后广播 build_complete，失败广播 build_failed。"""
        with self._save_build_lock:
            if self._save_globals_gen.get(key) != gen:
                return  # 有更新的保存排了队，这次结果会过期，直接让位
            self._save_globals_timers.pop(key, None)
        root = Path(key)
        with self._save_project_lock(root):
            # 等锁期间可能又来了保存；那时页面阶段已经写进新内容，这次全局重建让位给新任务。
            with self._save_build_lock:
                if self._save_globals_gen.get(key) != gen:
                    return
            try:
                from notemanager.builder import rebuild_globals_only

                started = time.perf_counter()
                rebuild_globals_only(
                    root,
                    refresh_static_assets=False,
                    refresh_project_assets=False,
                    write_search_relations=False,
                )
                logger.info(
                    "保存后后台产物更新完成: %s（%.2fs）",
                    root, time.perf_counter() - started,
                )
            except Exception as e:
                logger.exception("保存后重建全局产物失败: %s", root)
                self._notify_change("build_failed", {"directory": key, "error": str(e)})
                return
        # 全局产物完成只对概览/首页有意义；普通笔记页不要因为这次扫描整页刷新。
        self._notify_change("build_complete", {
            "directory": key,
            "affected_html": ["index.html", "topics.html"],
        })

    def save_managed_source(self, project_idx: int, source_rel_posix: str, content: str) -> dict:
        """将源码写回磁盘并增量重建该文件。

        页面阶段可以用 SQLite 索引库只处理当前页和反向索引找到的受影响页；索引库不可用
        或标记为 dirty 时回退到现有 ``update_pages``。全局产物（搜索索引/关系/概览/首页/
        状态）仍在后台补，完成后用 SSE ``build_complete`` 通知页面局部刷新。
        """
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        abs_src = (root / rel).resolve()
        project_lock = self._save_project_lock(root)
        page_result = None
        indexed = None
        try:
            with project_lock:
                try:
                    old = abs_src.read_text(encoding="utf-8")
                    if old == content:
                        return {"ok": True, "globals_pending": False}
                except OSError:
                    pass
                suppress_path(abs_src)
                _write_source_atomic(abs_src, content)
                from notemanager.index_update import update_note

                indexed = update_note(root, rel)
                if indexed is not None:
                    page_result = {
                        "ok": True,
                        "indexed": True,
                        "globals_pending": True,
                        "build_seq": indexed.build_seq,
                        "affected": indexed.affected,
                        "written": indexed.written,
                        "affected_paths": list(indexed.affected_paths),
                    }
                else:
                    from notemanager.builder import update_pages

                    page_result = update_pages(
                        root,
                        abs_src,
                        refresh_static_assets=False,
                        refresh_project_assets=False,
                    )
                    page_result["indexed"] = False
                    try:
                        from notemanager.idle_refresh import schedule

                        schedule(root, repair_index=True)
                    except Exception:
                        pass
        except OSError as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            logger.exception("保存后渲染页面失败")
            return {"ok": False, "error": i18n.t("daemon.err.render_failed", err=e)}

        pending = bool(page_result.get("globals_pending"))
        if page_result.get("reason") == "no previous build":
            # 首次构建已经整站建完，没有单独的全局阶段要等。
            self._notify_change("build_complete", {"directory": str(root.resolve())})
            pending = False
        elif pending:
            # 页面/SQLite/搜索/关系已经可用，先让受影响页面立刻刷新；概览等 O(N)
            # 产物由空闲定时器后来补，完成时只通知 index/topics 刷新。
            payload = {"directory": str(root.resolve())}
            affected = page_result.get("affected_paths") or []
            if affected:
                payload["affected_html"] = [
                    Path(p).with_suffix(".html").as_posix() for p in affected
                ]
            self._notify_change("build_complete", payload)
            self._schedule_globals_build(root)
        return {
            "ok": True,
            "globals_pending": pending,
            "indexed": bool(page_result.get("indexed")),
            "build_seq": page_result.get("build_seq"),
            "affected": page_result.get("affected"),
        }

    def create_note_same_dir(
        self,
        project_idx: int,
        source_rel_posix: str,
        filename: str,
        default_ext: str,
    ) -> dict:
        """在与当前源文件同一目录下新建 .md / .rst 笔记并增量构建。"""
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        return self._create_note_in_parent(
            project_idx, rel.parent.as_posix(), filename, default_ext
        )

    def create_note_in_dir(
        self,
        project_idx: int,
        dir_rel_posix: str,
        filename: str,
        default_ext: str,
    ) -> dict:
        """在指定目录下新建 .md / .rst 笔记并增量构建。"""
        return self._create_note_in_parent(
            project_idx, dir_rel_posix, filename, default_ext
        )

    def _initial_note_content(
        self,
        root: Path,
        parent_abs: Path,
        out_name: str,
        out_ext: str,
    ) -> str:
        """Use ``template.<ext>`` from the project or user config, or default content.

        Template locations, in priority order:
          1. <project>/.NoteManager/template.md|rst|txt
          2. ~/.NoteManager/template.md|rst|txt
        """
        raw_stem = Path(out_name).stem
        title = raw_stem.replace("_", " ").replace("-", " ").strip() or "Untitled"
        now = datetime.datetime.now()
        today = now.date().isoformat()
        try:
            rel_dir = parent_abs.relative_to(root).as_posix()
        except ValueError:
            rel_dir = ""
        if rel_dir == ".":
            rel_dir = ""

        candidates = [
            root / ".NoteManager" / f"template{out_ext}",
            HOME_NM_DIR / f"template{out_ext}",
        ]
        for template in candidates:
            try:
                if not template.is_file():
                    continue
                text = template.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                logger.warning("读取笔记模板失败 %s: %s", template, e)
                continue
            replacements = {
                "{{filename}}": out_name,
                "{{stem}}": raw_stem,
                "{{title}}": title,
                "{{date}}": today,
                "{{year}}": now.strftime("%Y"),
                "{{time}}": now.strftime("%H:%M:%S"),
                "{{datetime}}": now.strftime("%Y-%m-%d %H:%M:%S"),
                "{{project}}": root.name,
                "{{dir}}": rel_dir,
            }
            for key, value in replacements.items():
                text = text.replace(key, value)
            title_width = _text_display_width(title)
            text = re.sub(
                r"\{\{multi:(.*?)\}\}",
                lambda m: (m.group(1) or "=") * title_width,
                text,
            )
            return text

        if out_ext == ".rst":
            title_line = "=" * max(len(title), 3)
            return (
                f"{title}\n"
                f"{title_line}\n\n"
                + i18n.t("daemon.tpl.rst_created", today=today)
                + ("TODO:\n\n" if i18n.get_language() == "en" else "TODO：\n\n")
                + "- [ ] TODO\n"
            )
        if out_ext == ".txt":
            return i18n.t("daemon.tpl.txt_created", title=title, today=today)
        return (
            f"# {title}\n\n"
            + i18n.t("daemon.tpl.md_created", today=today)
            + "## TODO\n\n"
            + "- [ ] TODO\n"
        )

    def _create_note_in_parent(
        self,
        project_idx: int,
        parent_rel_posix: str,
        filename: str,
        default_ext: str,
    ) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        root_r = root.resolve()

        raw_parent = str(parent_rel_posix or "").strip().replace("\\", "/")
        if raw_parent in ("", "."):
            parent = Path(".")
        else:
            pp = PurePosixPath(raw_parent)
            if pp.is_absolute() or any(part in ("", "..") for part in pp.parts):
                return {"ok": False, "error": i18n.t("daemon.note.bad_dir")}
            if ".NoteManager" in pp.parts:
                return {"ok": False, "error": i18n.t("daemon.note.deny_nm_dir")}
            parent = Path(*pp.parts)
        try:
            parent_abs = (root / parent).resolve()
            parent_abs.relative_to(root_r)
        except (OSError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.note.deny_dir")}
        if not parent_abs.is_dir():
            return {"ok": False, "error": i18n.t("daemon.note.dir_missing")}

        ext = (default_ext or "").lower()
        if ext not in (".md", ".rst", ".txt"):
            ext = ".md"
        name = (filename or "").strip()
        if not name:
            return {"ok": False, "error": i18n.t("daemon.note.empty_name")}
        if name in (".", ".."):
            return {"ok": False, "error": i18n.t("daemon.note.bad_name")}
        if any(c in name for c in '<>:"|?*\\\x00') or "/" in name or "\\" in name:
            return {"ok": False, "error": i18n.t("daemon.note.illegal_chars")}
        if len(name) > 160:
            return {"ok": False, "error": i18n.t("daemon.note.name_too_long")}
        bn = Path(name).name
        if bn != name:
            return {"ok": False, "error": i18n.t("daemon.note.single_name_only")}
        low = name.lower()
        if low.endswith(".md"):
            out_name = name[:-3] + ".md"
            out_ext = ".md"
        elif low.endswith(".rst"):
            out_name = name[:-4] + ".rst"
            out_ext = ".rst"
        elif low.endswith(".txt"):
            out_name = name[:-4] + ".txt"
            out_ext = ".txt"
        else:
            out_ext = ext
            out_name = name + out_ext

        new_rel = (parent / out_name).as_posix()
        try:
            new_abs = (root / Path(new_rel)).resolve()
            new_abs.relative_to(root_r)
        except (OSError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if new_abs.exists():
            return {"ok": False, "error": i18n.t("daemon.note.exists")}
        # Two source extensions in one directory map to the same HTML path
        # (foo.md and foo.rst both become foo.html).  Reject the second one
        # instead of creating a file that cannot appear in the tree.
        for sibling in new_abs.parent.iterdir():
            if not sibling.is_file() or sibling == new_abs:
                continue
            if sibling.suffix.lower() not in (".md", ".rst", ".txt"):
                continue
            if sibling.stem == new_abs.stem:
                return {
                    "ok": False,
                    "error": i18n.t("daemon.note.html_conflict", sibling=sibling.name),
                }

        initial = self._initial_note_content(
            root_r, parent_abs, out_name, out_ext
        )
        try:
            suppress_path(new_abs)
            new_abs.parent.mkdir(parents=True, exist_ok=True)
            new_abs.write_text(initial, encoding="utf-8", newline="\n")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        indexed = None
        try:
            from notemanager.index_update import update_note

            indexed = update_note(root_r, new_rel)
            if indexed is None:
                from notemanager.builder import update_file

                update_file(
                    root,
                    new_abs,
                    refresh_static_assets=False,
                    refresh_project_assets=False,
                )
                _mark_index_dirty_safe(root_r)
                try:
                    from notemanager.idle_refresh import schedule

                    schedule(root_r, repair_index=True)
                except Exception:
                    pass
        except Exception as e:
            try:
                if new_abs.is_file():
                    new_abs.unlink()
            except OSError:
                pass
            logger.exception("新建笔记后重建失败")
            return {"ok": False, "error": i18n.t("daemon.err.rebuild_failed", err=e)}
        if indexed is not None:
            self._schedule_globals_build(root_r)
        html_rel = Path(new_rel).with_suffix(".html").as_posix()
        open_url = "/p/%d/%s" % (
            project_idx,
            "/".join(quote(part, safe="") for part in Path(html_rel).parts),
        )
        payload = {"directory": str(root_r)}
        if indexed is not None:
            payload["affected_html"] = [
                Path(p).with_suffix(".html").as_posix() for p in indexed.affected_paths
            ]
        self._notify_change("build_complete", payload)
        return {
            "ok": True,
            "source_rel_path": new_rel,
            "html_rel_path": html_rel,
            "open_url": open_url,
        }

    def _read_asset_index(self, root: Path) -> dict:
        path = root / ".NoteManager" / "html" / "_index" / "assets.json"
        if not path.is_file():
            return {"assets": {}}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"assets": {}}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {"assets": {}}

    def _asset_usage(self, root: Path, source_rel: str) -> tuple[list[str], list[str]]:
        """Return (all referenced local images, exclusively referenced images)."""
        data = self._read_asset_index(root)
        all_refs = []
        exclusive = []
        for rel, entry in (data.get("assets") or {}).items():
            refs = entry.get("referenced_by") or []
            if not any(r.get("source_path") == source_rel for r in refs):
                continue
            if not entry.get("exists"):
                continue
            all_refs.append(rel)
            if len(refs) == 1 and refs[0].get("source_path") == source_rel:
                exclusive.append(rel)
        return sorted(all_refs), sorted(exclusive)

    def note_delete_info(self, project_idx: int, source_rel_posix: str) -> dict:
        """Return impact data before moving a note to trash."""
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        abs_src = (root / rel).resolve()
        try:
            abs_src.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not abs_src.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_missing_short")}

        html_rel = rel.with_suffix(".html").as_posix()
        title = rel.stem
        backlinks = []
        relations_file = root / ".NoteManager" / "html" / "_index" / "relations.json"
        if relations_file.is_file():
            try:
                rel_data = json.loads(relations_file.read_text(encoding="utf-8"))
                doc = (rel_data.get("docs") or {}).get(html_rel) or {}
                backlinks = doc.get("backlinks") or []
                if doc.get("title"):
                    title = str(doc["title"])
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                backlinks = []

        source_rel = rel.as_posix()
        images, exclusive = self._asset_usage(root_r, source_rel)

        return {
            "ok": True,
            "source_rel_path": source_rel,
            "html_rel_path": html_rel,
            "title": title,
            "backlink_count": len(backlinks),
            "backlinks": backlinks[:20],
            "image_count": len(images),
            "images": images[:20],
            "exclusive_image_count": len(exclusive),
            "exclusive_images": exclusive[:20],
            "shared_image_count": max(0, len(images) - len(exclusive)),
        }

    def _trash_root(self, root: Path) -> Path:
        return root / ".NoteManager" / "trash"

    def _new_trash_batch(self, root: Path) -> Path:
        trash = self._trash_root(root)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        batch = trash / stamp
        n = 1
        while batch.exists():
            batch = trash / f"{stamp}-{n}"
            n += 1
        batch.mkdir(parents=True)
        return batch

    def _restore_batch(self, root: Path, batch: Path, meta: dict) -> None:
        source_rel = meta.get("source_rel") or ""
        if source_rel:
            src = batch / "source" / source_rel
            dst = root / source_rel
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
        for asset in meta.get("assets") or []:
            src = batch / "assets" / asset
            dst = root / asset
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
        for asset in meta.get("sidecars") or []:
            src = batch / "assets" / asset
            dst = root / asset
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
        shutil.rmtree(batch, ignore_errors=True)

    def rename_managed_source(
        self,
        project_idx: int,
        source_rel_posix: str,
        new_name: str,
    ) -> dict:
        """Rename one managed note in place and rebuild its HTML/index entries."""
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        abs_src = (root / rel).resolve()
        try:
            abs_src.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not abs_src.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_missing_short")}

        raw = str(new_name or "").strip()
        if not raw:
            return {"ok": False, "error": i18n.t("daemon.note.new_empty_name")}
        if any(c in raw for c in '<>:"|?*\\\x00') or "/" in raw or "\\" in raw:
            return {"ok": False, "error": i18n.t("daemon.note.illegal_chars")}
        if len(raw) > 160:
            return {"ok": False, "error": i18n.t("daemon.note.name_too_long")}
        if Path(raw).name != raw:
            return {"ok": False, "error": i18n.t("daemon.note.single_name_only")}
        old_ext = rel.suffix.lower()
        new_ext = Path(raw).suffix.lower()
        if new_ext in (".md", ".rst", ".txt"):
            out_name = raw
        elif new_ext:
            return {"ok": False, "error": i18n.t("daemon.note.only_note_exts")}
        else:
            out_name = raw + old_ext
        new_rel = rel.parent / out_name
        new_abs = (root / new_rel).resolve()
        try:
            new_abs.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if new_abs == abs_src:
            return {"ok": True, "source_rel_path": rel.as_posix(),
                    "html_rel_path": rel.with_suffix(".html").as_posix()}
        if new_abs.exists():
            return {"ok": False, "error": i18n.t("daemon.note.target_exists")}
        for sibling in new_abs.parent.iterdir():
            if not sibling.is_file() or sibling == abs_src:
                continue
            if sibling.suffix.lower() not in (".md", ".rst", ".txt"):
                continue
            if sibling.stem == new_abs.stem:
                return {
                    "ok": False,
                    "error": i18n.t("daemon.note.html_conflict", sibling=sibling.name),
                }
        if new_abs.parent == abs_src.parent and old_ext != new_ext:
            # Extension changes are allowed only when the content format is
            # explicitly selected by the new name.
            pass

        html_root = root / ".NoteManager" / "html"
        old_html = html_root / rel.with_suffix(".html")
        new_html = html_root / new_rel.with_suffix(".html")
        try:
            suppress_path(abs_src)
            abs_src.rename(new_abs)
            if old_html.is_file():
                old_html.unlink()
        except OSError as e:
            return {"ok": False, "error": str(e)}

        indexed = None
        try:
            from notemanager.index_update import rename_note

            indexed = rename_note(root_r, rel, new_rel)
            if indexed is None:
                from notemanager.builder import update_file
                update_file(
                    root,
                    new_abs,
                    refresh_static_assets=False,
                    refresh_project_assets=False,
                )
                _mark_index_dirty_safe(root_r)
                try:
                    from notemanager.idle_refresh import schedule

                    schedule(root_r, repair_index=True)
                except Exception:
                    pass
        except Exception as e:
            logger.exception("重命名后重建失败")
            return {"ok": False, "error": i18n.t("daemon.note.rename_rebuild_err", err=e)}

        if indexed is not None:
            self._schedule_globals_build(root_r)
        payload = {"directory": str(root_r)}
        if indexed is not None:
            payload["affected_html"] = [
                Path(p).with_suffix(".html").as_posix() for p in indexed.affected_paths
            ]
        notify = getattr(self, "_notify_change", None)
        if notify is not None:
            notify("build_complete", payload)
        return {
            "ok": True,
            "source_rel_path": new_rel.as_posix(),
            "html_rel_path": new_html.as_posix(),
            "open_url": f"/p/{project_idx}/{new_html.as_posix()}",
        }

    def delete_managed_source(
        self,
        project_idx: int,
        source_rel_posix: str,
        delete_assets: bool = False,
    ) -> dict:
        """把当前监控工程内的源文件移到工程回收站并更新索引与 HTML。"""
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        abs_src = (root / rel).resolve()
        try:
            abs_src.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not abs_src.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.file_missing_short")}

        source_rel = rel.as_posix()
        all_refs, exclusive = self._asset_usage(root_r, source_rel)
        assets_to_move = exclusive if delete_assets else []
        sidecars_to_move = []
        for asset in assets_to_move:
            sidecar = asset + ".ann.svg"
            if (root_r / sidecar).is_file():
                sidecars_to_move.append(sidecar)
        batch = None
        meta = {
            "version": 1,
            "kind": "note",
            "source_rel": source_rel,
            "html_rel": rel.with_suffix(".html").as_posix(),
            "assets": assets_to_move,
            "sidecars": sidecars_to_move,
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        try:
            batch = self._new_trash_batch(root_r)
            src_dest = batch / "source" / rel
            src_dest.parent.mkdir(parents=True, exist_ok=True)
            suppress_path(abs_src)
            shutil.move(str(abs_src), str(src_dest))
            moved_assets = []
            for asset in assets_to_move:
                asset_abs = (root_r / asset).resolve()
                try:
                    asset_abs.relative_to(root_r)
                except ValueError:
                    continue
                if not asset_abs.is_file():
                    continue
                asset_dest = batch / "assets" / asset
                asset_dest.parent.mkdir(parents=True, exist_ok=True)
                suppress_path(asset_abs)
                shutil.move(str(asset_abs), str(asset_dest))
                moved_assets.append(asset)
            meta["assets"] = moved_assets
            moved_sidecars = []
            for sidecar in sidecars_to_move:
                side_abs = (root_r / sidecar).resolve()
                try:
                    side_abs.relative_to(root_r)
                except ValueError:
                    continue
                if not side_abs.is_file():
                    continue
                side_dest = batch / "assets" / sidecar
                side_dest.parent.mkdir(parents=True, exist_ok=True)
                suppress_path(side_abs)
                shutil.move(str(side_abs), str(side_dest))
                moved_sidecars.append(sidecar)
            meta["sidecars"] = moved_sidecars
            (batch / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError as e:
            if batch is not None:
                try:
                    self._restore_batch(root_r, batch, meta)
                except OSError:
                    pass
            return {"ok": False, "error": i18n.t("daemon.trash.move_failed", err=e)}

        indexed = None
        try:
            from notemanager.index_update import remove_note

            indexed = remove_note(root_r, rel)
            if indexed is None:
                from notemanager.builder import remove_file

                remove_file(root, abs_src)
                _mark_index_dirty_safe(root_r)
                try:
                    from notemanager.idle_refresh import schedule

                    schedule(root_r, repair_index=True)
                except Exception:
                    pass
        except Exception as e:
            logger.exception("删除笔记后更新索引失败")
            if batch is not None:
                try:
                    self._restore_batch(root_r, batch, meta)
                except OSError:
                    pass
            return {"ok": False, "error": i18n.t("daemon.trash.index_failed", err=e)}
        if indexed is not None:
            self._schedule_globals_build(root_r)
        html_dir = root_r / ".NoteManager" / "html"
        for asset in list(meta.get("assets") or []) + list(meta.get("sidecars") or []):
            try:
                generated = (html_dir / asset).resolve()
                generated.relative_to(html_dir.resolve())
                if generated.is_file():
                    generated.unlink()
            except (OSError, ValueError):
                pass
        payload = {"directory": str(root_r)}
        if indexed is not None:
            payload["affected_html"] = [
                Path(p).with_suffix(".html").as_posix() for p in indexed.affected_paths
            ]
        self._notify_change("build_complete", payload)
        return {
            "ok": True,
            "redirect_html": "index.html",
            "trash_rel": batch.relative_to(root_r).as_posix(),
            "trash_id": batch.name,
            "assets_deleted": meta["assets"],
        }

    def _write_asset_index(self, root: Path, data: dict) -> None:
        path = root / ".NoteManager" / "html" / "_index" / "assets.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _remove_assets_from_index(self, root: Path, paths: list[str]) -> None:
        data = self._read_asset_index(root)
        assets = data.setdefault("assets", {})
        remove = set(paths)
        for path in remove:
            assets.pop(path, None)
        data["orphans"] = [p for p in (data.get("orphans") or []) if p not in remove]
        data["missing"] = [p for p in (data.get("missing") or []) if p not in remove]
        self._write_asset_index(root, data)

    def _add_assets_to_index(self, root: Path, paths: list[str]) -> None:
        data = self._read_asset_index(root)
        assets = data.setdefault("assets", {})
        for rel in paths:
            abs_path = root / rel
            try:
                size = abs_path.stat().st_size
            except OSError:
                size = 0
            entry = assets.setdefault(rel, {
                "path": rel,
                "referenced_by": [],
                "exists": True,
                "size": 0,
            })
            entry["exists"] = abs_path.is_file()
            entry["size"] = size
            entry.setdefault("referenced_by", [])
        data["orphans"] = sorted(set(data.get("orphans") or []) | {
            p for p in paths if (root / p).is_file()
        })
        self._write_asset_index(root, data)

    def list_orphan_assets(self, project_idx: int) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        data = self._read_asset_index(root)
        items = []
        for rel in data.get("orphans") or []:
            abs_path = root / rel
            if not abs_path.is_file():
                continue
            try:
                size = abs_path.stat().st_size
            except OSError:
                size = 0
            items.append({"path": rel, "size": size})
        missing = [
            p for p in (data.get("missing") or [])
            if not (root / p).is_file()
        ]
        return {
            "ok": True,
            "items": items,
            "missing": missing,
            "total_images": len(data.get("assets") or {}),
        }

    def list_assets(self, project_idx: int) -> dict:
        """List all managed image resources, including referenced ones."""
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        data = self._read_asset_index(root)
        items = []
        orphan_count = 0
        for rel, entry in (data.get("assets") or {}).items():
            if not entry.get("exists"):
                continue
            refs = entry.get("referenced_by") or []
            if not refs:
                orphan_count += 1
            items.append({
                "path": rel,
                "size": entry.get("size", 0),
                "reference_count": len(refs),
                "referenced_by": [r.get("source_path", "") for r in refs[:12]],
            })
        missing = [
            p for p in (data.get("missing") or [])
            if not (root / p).is_file()
        ]
        items.sort(key=lambda item: (item["reference_count"] > 0, item["path"]))
        return {
            "ok": True,
            "items": items,
            "missing": missing,
            "total_images": len(items),
            "orphan_count": orphan_count,
        }

    def trash_orphan_assets(
        self, project_idx: int, paths: list, allow_referenced: bool = False
    ) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        data = self._read_asset_index(root)
        allowed_set = (
            set(data.get("assets") or {})
            if allow_referenced else set(data.get("orphans") or [])
        )
        selected = []
        for raw in paths or []:
            rel = str(raw or "").replace("\\", "/").strip()
            if rel not in allowed_set or rel in selected:
                continue
            abs_path = (root / rel).resolve()
            try:
                abs_path.relative_to(root)
            except ValueError:
                continue
            if abs_path.is_file():
                selected.append(rel)
        if not selected:
            return {"ok": False, "error": i18n.t("daemon.trash.no_assets")}

        batch = None
        sidecars = []
        for rel in selected:
            sidecar = rel + ".ann.svg"
            if (root / sidecar).is_file():
                sidecars.append(sidecar)
        try:
            batch = self._new_trash_batch(root)
            moved = []
            moved_sidecars = []
            for rel in selected:
                src = (root / rel).resolve()
                dest = batch / "assets" / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                suppress_path(src)
                shutil.move(str(src), str(dest))
                moved.append(rel)
                generated = (root / ".NoteManager" / "html" / rel).resolve()
                try:
                    generated.relative_to((root / ".NoteManager" / "html").resolve())
                    if generated.is_file():
                        generated.unlink()
                except (OSError, ValueError):
                    pass
            for sidecar in sidecars:
                side_src = (root / sidecar).resolve()
                if not side_src.is_file():
                    continue
                side_dest = batch / "assets" / sidecar
                side_dest.parent.mkdir(parents=True, exist_ok=True)
                suppress_path(side_src)
                shutil.move(str(side_src), str(side_dest))
                moved_sidecars.append(sidecar)
                generated = (root / ".NoteManager" / "html" / sidecar).resolve()
                try:
                    generated.relative_to((root / ".NoteManager" / "html").resolve())
                    if generated.is_file():
                        generated.unlink()
                except (OSError, ValueError):
                    pass
            meta = {
                "version": 1,
                "kind": "assets",
                "title": i18n.t("daemon.trash.orphan_cleanup_title"),
                "assets": moved,
                "sidecars": moved_sidecars,
                "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            (batch / "meta.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as e:
            if batch is not None:
                for rel in selected + sidecars:
                    src = batch / "assets" / rel
                    dst = root / rel
                    if src.is_file():
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(src), str(dst))
                shutil.rmtree(batch, ignore_errors=True)
            return {"ok": False, "error": i18n.t("daemon.trash.clean_failed", err=e)}
        self._remove_assets_from_index(root, selected)
        self._notify_change("build_complete", {"directory": str(root)})
        return {
            "ok": True,
            "trash_id": batch.name,
            "asset_count": len(selected),
        }

    def list_trash(self, project_idx: int) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        trash = self._trash_root(root)
        if not trash.is_dir():
            return {"ok": True, "items": []}
        items = []
        for batch in sorted(trash.iterdir(), reverse=True):
            if not batch.is_dir():
                continue
            meta_file = batch / "meta.json"
            meta = None
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                    meta = None
            kind = "note"
            if meta and meta.get("kind") == "assets":
                source_rel = ""
                assets = list(meta.get("assets") or [])
                raw_title = str(meta.get("title") or "")
                title = (
                    i18n.t("daemon.trash.orphan_cleanup_title")
                    if raw_title in ("", "未引用图片清理", "Unreferenced image cleanup")
                    else raw_title
                )
                kind = "assets"
            elif meta and meta.get("source_rel"):
                source_rel = str(meta["source_rel"])
                assets = list(meta.get("assets") or [])
                title = Path(source_rel).stem
                source = batch / "source" / source_rel
            else:
                # Compatibility with the original trash layout:
                # .NoteManager/trash/<timestamp>/<source_rel>
                candidates = [
                    p for p in batch.rglob("*")
                    if p.is_file() and p.suffix.lower() in (".md", ".rst", ".txt")
                ]
                if not candidates:
                    continue
                source = candidates[0]
                source_rel = source.relative_to(batch).as_posix()
                assets = []
                title = source.stem
                meta = {"kind": "legacy", "source_rel": source_rel, "assets": []}
                kind = "legacy"
            try:
                size = sum(p.stat().st_size for p in batch.rglob("*") if p.is_file())
            except OSError:
                size = 0
            items.append({
                "trash_id": batch.name,
                "source_rel_path": source_rel,
                "title": title,
                "kind": kind,
                "asset_count": len(assets),
                "assets": assets,
                "created_at": (meta or {}).get("created_at", ""),
                "legacy": not (batch / "meta.json").is_file(),
                "size": size,
            })
        items.sort(key=lambda x: (x["trash_id"], x["source_rel_path"]), reverse=True)
        return {"ok": True, "items": items}

    def restore_trash(self, project_idx: int, trash_id: str) -> dict:
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        trash = self._trash_root(root)
        raw = str(trash_id or "").strip()
        if not raw or "/" in raw or "\\" in raw or raw in (".", ".."):
            return {"ok": False, "error": i18n.t("daemon.trash.bad_id")}
        batch = (trash / raw).resolve()
        try:
            batch.relative_to(trash.resolve())
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not batch.is_dir():
            return {"ok": False, "error": i18n.t("daemon.trash.not_found")}

        meta = None
        meta_file = batch / "meta.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                meta = None
        if meta and meta.get("kind") == "assets":
            assets = list(meta.get("assets") or [])
            sidecars = list(meta.get("sidecars") or [])
            if not assets:
                return {"ok": False, "error": i18n.t("daemon.trash.no_images")}
            for asset in assets + sidecars:
                target = (root / asset).resolve()
                try:
                    target.relative_to(root)
                except ValueError:
                    return {"ok": False, "error": i18n.t("daemon.trash.deny_asset_path")}
                if target.exists():
                    return {"ok": False, "error": i18n.t("daemon.trash.img_exists", asset=asset)}
                if not (batch / "assets" / asset).is_file():
                    return {"ok": False, "error": i18n.t("daemon.trash.img_missing", asset=asset)}
            try:
                for asset in assets + sidecars:
                    target = root / asset
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(batch / "assets" / asset), str(target))
                shutil.rmtree(batch, ignore_errors=True)
            except OSError as e:
                return {"ok": False, "error": i18n.t("daemon.trash.restore_failed", err=e)}
            self._add_assets_to_index(root, assets)
            self._notify_change("build_complete", {"directory": str(root)})
            return {"ok": True, "asset_count": len(assets)}
        if meta and meta.get("source_rel"):
            source_rel = str(meta["source_rel"])
            assets = list(meta.get("assets") or [])
            sidecars = list(meta.get("sidecars") or [])
            src = batch / "source" / source_rel
        else:
            candidates = [
                p for p in batch.rglob("*")
                if p.is_file() and p.suffix.lower() in (".md", ".rst", ".txt")
            ]
            if not candidates:
                return {"ok": False, "error": i18n.t("daemon.trash.no_source")}
            src = candidates[0]
            source_rel = src.relative_to(batch).as_posix()
            assets = []
            sidecars = []
            meta = {"kind": "legacy", "source_rel": source_rel, "assets": []}

        dst = (root / source_rel).resolve()
        try:
            dst.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.trash.deny_restore_path")}
        if dst.exists():
            return {"ok": False, "error": i18n.t("daemon.trash.target_exists")}
        for asset in assets + sidecars:
            target = (root / asset).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                return {"ok": False, "error": i18n.t("daemon.trash.deny_asset_path")}
            if target.exists():
                return {"ok": False, "error": i18n.t("daemon.trash.img_exists", asset=asset)}
        if not src.is_file():
            return {"ok": False, "error": i18n.t("daemon.trash.source_missing")}
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            for asset in assets + sidecars:
                asset_src = batch / "assets" / asset
                if asset_src.is_file():
                    target = root / asset
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(asset_src), str(target))
            shutil.rmtree(batch, ignore_errors=True)
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.trash.restore_failed", err=e)}
        try:
            from notemanager.builder import update_file

            update_file(root, dst, refresh_static_assets=False, refresh_project_assets=True)
        except Exception as e:
            logger.exception("恢复笔记后重建失败")
            return {"ok": False, "error": i18n.t("daemon.trash.restore_rebuild_err", err=e)}
        self._notify_change("build_complete", {"directory": str(root)})
        return {"ok": True, "source_rel_path": source_rel}

    def _asset_filename(self, root_static: Path, filename: str) -> str:
        original = unquote(str(filename or "")).strip().replace("\\", "/")
        original = Path(original).name
        ext = Path(original).suffix.lower()
        if ext in _IMPORT_BLOCKED_EXTS:
            raise ValueError(i18n.t("daemon.asset.disallowed_ext", ext=ext))
        safe_ext = ext if re.fullmatch(r"\.[A-Za-z0-9]{1,10}", ext or "") else ""
        stem = re.sub(
            r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "-", Path(original).stem
        ).strip("-_. ") or "resource"
        stem = stem[:80]
        candidate = stem + safe_ext
        if (root_static / candidate).exists():
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            candidate = f"{stem}-{stamp}-{secrets.token_hex(3)}{safe_ext}"
        return candidate

    def save_svg_asset(
        self, project_idx: int, svg_rel_posix: str, svg_text: str
    ) -> dict:
        """Save a standalone SVG asset edited by the internal diagram editor."""
        text = str(svg_text or "")
        error = _svg_asset_error(text)
        if error:
            return {"ok": False, "error": error}

        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        rel = Path(str(svg_rel_posix or "").replace("\\", "/"))
        if rel.is_absolute() or any(part == ".." for part in rel.parts):
            return {"ok": False, "error": i18n.t("daemon.svg.bad_path")}
        if rel.suffix.lower() != ".svg":
            return {"ok": False, "error": i18n.t("daemon.svg.only_svg")}
        if rel.parts and rel.parts[0] in {".NoteManager", ".git"}:
            return {"ok": False, "error": i18n.t("daemon.svg.deny_internal")}
        asset_abs = (root / rel).resolve()
        try:
            asset_abs.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not asset_abs.is_file():
            return {"ok": False, "error": i18n.t("daemon.svg.missing")}
        suppress_path(asset_abs)
        tmp_name = None
        try:
            fd, tmp_name = tempfile.mkstemp(
                prefix=".nm-svg-", suffix=".tmp", dir=str(asset_abs.parent)
            )
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            _set_atomic_mode(Path(tmp_name), asset_abs)
            os.replace(tmp_name, asset_abs)
            tmp_name = None
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.svg.write_failed", err=e)}
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
        html_dir = root / ".NoteManager" / "html"
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, asset_abs)
            except Exception as ex:
                logger.warning("保存 SVG 文件后同步 html 资源目录失败: %s", ex)
        return {"ok": True, "svg_rel_path": rel.as_posix()}

    def save_annotation(self, project_idx: int, image_rel_posix: str, svg_text: str) -> dict:
        """Save a transparent SVG annotation layer next to an image."""
        text = str(svg_text or "")
        error = _annotation_svg_error(text)
        if error:
            return {"ok": False, "error": error}

        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        rel = Path(str(image_rel_posix or "").replace("\\", "/"))
        if rel.is_absolute() or any(part == ".." for part in rel.parts):
            return {"ok": False, "error": i18n.t("daemon.img.bad_path")}
        if rel.suffix.lower() not in _IMPORT_IMAGE_EXTS:
            return {"ok": False, "error": i18n.t("daemon.img.only_image")}
        image_abs = (root / rel).resolve()
        try:
            image_abs.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not image_abs.is_file():
            return {"ok": False, "error": i18n.t("daemon.img.missing")}
        sidecar = image_abs.with_name(image_abs.name + ".ann.svg")
        try:
            suppress_path(sidecar)
            sidecar.write_text(text, encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": str(e)}
        html_dir = root / ".NoteManager" / "html"
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, sidecar)
            except Exception as ex:
                logger.warning("保存标注后同步 html 资源目录失败: %s", ex)
        return {
            "ok": True,
            "annotation_rel_path": sidecar.relative_to(root).as_posix(),
            "image_rel_path": rel.as_posix(),
        }

    def set_image_width(
        self, project_idx: int, source_rel_posix: str, image_rel_posix: str,
        width_px: int, occurrence: int = 0,
    ) -> dict:
        """Update only the image width in the source file, preserving all other text."""
        import os as _os
        import re as _re
        from urllib.parse import unquote as _unquote

        try:
            width = int(width_px)
        except (TypeError, ValueError):
            return {"ok": False, "error": i18n.t("daemon.img.bad_width")}
        width = max(40, min(4000, width))
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        suffix = rel.suffix.lower()
        if suffix not in (".md", ".rst"):
            return {"ok": False, "error": i18n.t("daemon.img.width_fmt_only")}
        source_path = (root / rel).resolve()
        image_rel = Path(str(image_rel_posix or "").replace("\\", "/"))
        if image_rel.is_absolute() or any(p == ".." for p in image_rel.parts):
            return {"ok": False, "error": i18n.t("daemon.img.bad_path")}
        image_abs = (root / image_rel).resolve()
        try:
            image_abs.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not image_abs.is_file():
            return {"ok": False, "error": i18n.t("daemon.img.missing")}
        try:
            with source_path.open("r", encoding="utf-8", newline="") as f:
                text = f.read()
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.img.read_src_err", err=e)}
        target_rel = image_rel.as_posix()

        def resolve_ref(raw: str) -> str | None:
            raw = _unquote(str(raw or "")).strip().strip("<>\"'")
            if not raw or raw.startswith(("http://", "https://", "data:", "#")):
                return None
            p = Path(raw)
            if p.is_absolute():
                return None
            try:
                resolved = (source_path.parent / p).resolve()
                return resolved.relative_to(root).as_posix()
            except (ValueError, OSError):
                return None

        changed = False
        if suffix == ".md":
            pattern = _re.compile(
                r'!\[[^\]]*\]\(\s*<?([^)\s>]+)(?:\s+["\'][^"\']*["\'])?\s*\)(\{[^}\n]*\})?'
            )
            matches = list(pattern.finditer(text))
            target_matches = [
                m for m in matches if resolve_ref(m.group(1)) == target_rel
            ]
            idx = max(0, int(occurrence or 0))
            if idx >= len(target_matches):
                return {"ok": False, "error": i18n.t("daemon.img.ref_not_found")}
            match = target_matches[idx]
            attrs = match.group(2)
            if attrs:
                body = attrs[1:-1].strip()
                body = _re.sub(r'(^|\s)width\s*=\s*\S+', r'\1', body).strip()
                if body:
                    body += " "
                body += f"width={width}px"
                new_attrs = "{" + body + "}"
                start = match.start(2)
                end = match.end(2)
            else:
                new_attrs = f"{{width={width}px}}"
                start = end = match.end()
            text = text[:start] + new_attrs + text[end:]
            changed = True
        else:
            lines = text.splitlines(keepends=True)
            directive = _re.compile(
                r'^([ \t]*)\.\.\s+(?:image|figure)::\s*(\S+)\s*$'
            )
            target_indices = []
            for i, line in enumerate(lines):
                m = directive.match(line.rstrip("\r\n"))
                if m and resolve_ref(m.group(2)) == target_rel:
                    target_indices.append((i, m.group(1)))
            idx = max(0, int(occurrence or 0))
            if idx >= len(target_indices):
                return {"ok": False, "error": i18n.t("daemon.img.ref_not_found")}
            i, indent = target_indices[idx]
            m = directive.match(lines[i].rstrip("\r\n"))
            option_re = _re.compile(r'^(\s*):width:\s*.*$')
            j = i + 1
            found = None
            while j < len(lines):
                raw_line = lines[j]
                stripped = raw_line.strip()
                if not stripped:
                    break
                leading = len(raw_line) - len(raw_line.lstrip(" \t"))
                if leading <= len(indent):
                    break
                if option_re.match(raw_line.rstrip("\r\n")):
                    found = j
                    break
                j += 1
            if found is not None:
                nl = "\r\n" if lines[found].endswith("\r\n") else ("\n" if lines[found].endswith("\n") else "")
                lines[found] = option_re.sub(
                    lambda om: om.group(1) + f":width: {width}px", lines[found].rstrip("\r\n")
                ) + nl
            else:
                nl = "\r\n" if lines[i].endswith("\r\n") else ("\n" if lines[i].endswith("\n") else "\n")
                lines.insert(i + 1, indent + f"   :width: {width}px{nl}")
            text = "".join(lines)
            changed = True
        if not changed:
            return {"ok": False, "error": i18n.t("daemon.img.no_change")}
        tmp = source_path.with_name(source_path.name + ".nmr-width.tmp")
        try:
            suppress_path(tmp)
            with tmp.open("w", encoding="utf-8", newline="") as f:
                f.write(text)
            _os.replace(tmp, source_path)
        except OSError as e:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return {"ok": False, "error": i18n.t("daemon.img.write_src_err", err=e)}
        try:
            from notemanager.builder import update_file

            update_file(
                root, source_path,
                refresh_static_assets=False,
                refresh_project_assets=False,
            )
        except Exception as e:
            logger.exception("更新图片宽度后重建失败")
            return {"ok": False, "error": i18n.t("daemon.img.src_updated_rebuild_err", err=e)}
        return {"ok": True, "width": width, "source_rel_path": rel.as_posix()}

    def remove_image_reference(
        self, project_idx: int, source_rel_posix: str, image_rel_posix: str,
        occurrence: int = 0, delete_asset: bool = False,
    ) -> dict:
        """Remove one image reference from a note, optionally deleting its asset.

        The source file is updated atomically and rebuilt.  The image file is
        moved to the recycle bin only when the asset is orphaned afterwards;
        shared images are always preserved.
        """
        import os as _os
        from urllib.parse import unquote as _unquote

        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        suffix = rel.suffix.lower()
        if suffix not in (".md", ".rst"):
            return {"ok": False, "error": i18n.t("daemon.img.del_fmt_only")}
        source_path = (root / rel).resolve()
        image_rel = Path(str(image_rel_posix or "").replace("\\", "/"))
        if image_rel.is_absolute() or any(p == ".." for p in image_rel.parts):
            return {"ok": False, "error": i18n.t("daemon.img.bad_path")}
        image_abs = (root / image_rel).resolve()
        try:
            image_abs.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not image_abs.is_file():
            return {"ok": False, "error": i18n.t("daemon.img.missing")}
        try:
            with source_path.open("r", encoding="utf-8", newline="") as f:
                text = f.read()
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.img.read_src_err", err=e)}
        target_rel = image_rel.as_posix()

        def resolve_ref(raw: str) -> str | None:
            raw = _unquote(str(raw or "")).strip().strip("<>\"'")
            if not raw or raw.startswith(("http://", "https://", "data:", "#")):
                return None
            p = Path(raw)
            if p.is_absolute():
                return None
            try:
                resolved = (source_path.parent / p).resolve()
                return resolved.relative_to(root).as_posix()
            except (ValueError, OSError):
                return None

        def remove_line_if_only(start: int, end: int, matched: str) -> str:
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", end)
            if line_end < 0:
                line_end = len(text)
            else:
                line_end += 1
            line = text[line_start:line_end]
            if line.strip() == matched.strip():
                return text[:line_start] + text[line_end:]
            return text[:start] + text[end:]

        if suffix == ".md":
            pattern = re.compile(
                r'!\[[^\]]*\]\(\s*<?([^)\s>]+)(?:\s+["\'][^"\']*["\'])?\s*\)(\{[^}\n]*\})?'
            )
            matches = list(pattern.finditer(text))
            target_matches = [
                m for m in matches if resolve_ref(m.group(1)) == target_rel
            ]
            idx = max(0, int(occurrence or 0))
            if idx >= len(target_matches):
                return {"ok": False, "error": i18n.t("daemon.img.ref_not_found")}
            match = target_matches[idx]
            text = remove_line_if_only(match.start(), match.end(), match.group(0))
        else:
            lines = text.splitlines(keepends=True)
            directive = re.compile(
                r'^([ \t]*)\.\.\s+(?:image|figure)::\s*(\S+)\s*$'
            )
            target_indices = []
            for i, line in enumerate(lines):
                m = directive.match(line.rstrip("\r\n"))
                if m and resolve_ref(m.group(2)) == target_rel:
                    target_indices.append((i, m.group(1)))
            idx = max(0, int(occurrence or 0))
            if idx >= len(target_indices):
                return {"ok": False, "error": i18n.t("daemon.img.ref_not_found")}
            i, indent = target_indices[idx]
            j = i + 1
            while j < len(lines):
                raw = lines[j]
                if not raw.strip():
                    break
                leading = len(raw) - len(raw.lstrip(" \t"))
                if leading <= len(indent):
                    break
                j += 1
            del lines[i:j]
            text = "".join(lines)

        tmp = source_path.with_name(source_path.name + ".nmr-delete-image.tmp")
        try:
            suppress_path(tmp)
            with tmp.open("w", encoding="utf-8", newline="") as f:
                f.write(text)
            _os.replace(tmp, source_path)
        except OSError as e:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            return {"ok": False, "error": i18n.t("daemon.img.write_src_err", err=e)}
        try:
            from notemanager.builder import update_file

            update_file(
                root, source_path,
                refresh_static_assets=False,
                refresh_project_assets=False,
            )
        except Exception as e:
            logger.exception("删除图片引用后重建失败")
            return {"ok": False, "error": i18n.t("daemon.img.src_updated_rebuild_err", err=e)}
        result = {"ok": True, "source_rel_path": rel.as_posix(), "image_deleted": False}
        if delete_asset:
            trashed = self.trash_orphan_assets(project_idx, [target_rel])
            if trashed.get("ok"):
                result["image_deleted"] = True
            else:
                result["warning"] = i18n.t("daemon.img.still_referenced_warn")
        return result

    def export_annotated_svg(
        self, project_idx: int, image_rel_posix: str, svg_text: str,
        delete_originals: bool = False,
    ) -> dict:
        """Write a self-contained SVG (image + annotations) for sharing."""
        import base64
        import xml.etree.ElementTree as ET
        from xml.sax.saxutils import escape as xml_escape

        text = str(svg_text or "")
        error = _annotation_svg_error(text)
        if error:
            return {"ok": False, "error": error}
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root = Path(dirs[project_idx]).resolve()
        rel = Path(str(image_rel_posix or "").replace("\\", "/"))
        if rel.is_absolute() or any(part == ".." for part in rel.parts):
            return {"ok": False, "error": i18n.t("daemon.img.bad_path")}
        if rel.suffix.lower() not in _IMPORT_IMAGE_EXTS:
            return {"ok": False, "error": i18n.t("daemon.img.only_image")}
        image_abs = (root / rel).resolve()
        try:
            image_abs.relative_to(root)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        if not image_abs.is_file():
            return {"ok": False, "error": i18n.t("daemon.img.missing")}

        try:
            ann_root = ET.fromstring(text)
        except ET.ParseError as e:
            return {"ok": False, "error": i18n.t("convert.err.ann_svg_parse", err=e)}
        view_box = (ann_root.get("viewBox") or "").strip()
        parts = view_box.replace(",", " ").split()
        if len(parts) != 4:
            return {"ok": False, "error": i18n.t("convert.err.ann_no_viewbox")}
        try:
            width = float(parts[2])
            height = float(parts[3])
        except ValueError:
            return {"ok": False, "error": i18n.t("convert.err.ann_bad_viewbox")}
        if width <= 0 or height <= 0:
            return {"ok": False, "error": i18n.t("convert.err.ann_bad_size")}
        mime = mimetypes.guess_type(image_abs.name)[0] or "application/octet-stream"
        if not mime.startswith("image/"):
            return {"ok": False, "error": i18n.t("convert.err.bad_img_type")}
        try:
            data = base64.b64encode(image_abs.read_bytes()).decode("ascii")
        except OSError as e:
            return {"ok": False, "error": i18n.t("convert.err.read_img", err=e)}

        ET.register_namespace("", "http://www.w3.org/2000/svg")
        inner = "".join(
            ET.tostring(child, encoding="unicode") for child in ann_root
        )
        out = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<svg xmlns="http://www.w3.org/2000/svg" '
            f'viewBox="{xml_escape(view_box)}" width="{width:g}" height="{height:g}">\n'
            f'<image x="0" y="0" width="{width:g}" height="{height:g}" '
            'preserveAspectRatio="none" '
            f'href="data:{mime};base64,{data}"/>\n'
            f'<g>{inner}</g>\n</svg>\n'
        )
        out_abs = image_abs.with_name(image_abs.name + ".annotated.svg")
        try:
            suppress_path(out_abs)
            out_abs.write_text(out, encoding="utf-8")
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.svg.write_failed", err=e)}
        html_dir = root / ".NoteManager" / "html"
        out_rel = out_abs.relative_to(root).as_posix()
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, out_abs)
                self._add_assets_to_index(root, [out_rel])
            except Exception as ex:
                logger.warning("导出标注 SVG 后同步资源失败: %s", ex)

        deleted = []
        if delete_originals:
            originals = [rel.as_posix(), rel.as_posix() + ".ann.svg"]
            for original in originals:
                src = (root / original).resolve()
                try:
                    src.relative_to(root)
                except ValueError:
                    continue
                if not src.is_file():
                    continue
                try:
                    suppress_path(src)
                    src.unlink()
                    generated = (html_dir / original).resolve()
                    generated.relative_to(html_dir.resolve())
                    if generated.is_file():
                        generated.unlink()
                    deleted.append(original)
                except (OSError, ValueError) as e:
                    return {
                        "ok": False,
                        "error": i18n.t("daemon.svg.exported_del_err", path=original, err=e),
                        "path": out_rel,
                    }
            self._remove_assets_from_index(root, deleted)
        return {
            "ok": True,
            "path": out_rel,
            "markdown": f"![]({out_rel})",
            "rst": f".. image:: {out_rel}",
            "deleted_originals": deleted,
        }

    def save_imported_asset(
        self,
        project_idx: int,
        source_rel_posix: str,
        filename: str,
        data: bytes,
        content_type: str = "",
    ) -> dict:
        """Import a local file into the note directory's _static/ and return insert syntax."""
        if len(data) > _IMPORT_ASSET_MAX_BYTES:
            return {"ok": False, "error": i18n.t("daemon.asset.too_large")}
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        dest_dir = (root / rel.parent / "_static").resolve()
        try:
            dest_dir.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.asset.bad_save_dir")}
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            name = self._asset_filename(dest_dir, filename)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if not Path(name).suffix and content_type:
            guessed = mimetypes.guess_extension(content_type.split(";")[0].strip())
            if guessed:
                name += guessed
        if Path(name).suffix.lower() in _IMPORT_BLOCKED_EXTS:
            return {"ok": False, "error": i18n.t("daemon.asset.disallowed_ext", ext=Path(name).suffix.lower())}
        if (dest_dir / name).exists():
            stem = Path(name).stem
            suffix = Path(name).suffix
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            name = f"{stem}-{stamp}-{secrets.token_hex(3)}{suffix}"
        out = (dest_dir / name).resolve()
        try:
            out.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        # 静默 watcher：资源文件由这里直接同步到 html 目录，再让 watcher 走一遍资源同步分支只会
        # 多广播一次 build_complete——编辑中的页面还在等这个请求的响应、没被标成“有未保存修改”，
        # 收到就整页 reload，刚导入/粘贴的资源引用随旧文档一起丢了（和保存源码的 suppress_path 同理）
        suppress_path(out)
        try:
            out.write_bytes(data)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        src_dir = (root / rel.parent).resolve()
        rel_insert = Path(os.path.relpath(out, src_dir)).as_posix()
        is_image = out.suffix.lower() in _IMPORT_IMAGE_EXTS
        if is_image:
            insert_markdown = f"![]({rel_insert})"
            insert_rst = f".. image:: {rel_insert}"
        else:
            insert_markdown = f"[{name}]({rel_insert})"
            insert_rst = f"`{name} <{rel_insert}>`_"
        html_dir = root / ".NoteManager" / "html"
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, out)
            except Exception as ex:
                logger.warning("导入资源后同步 html 资源目录失败: %s", ex)
        return {
            "ok": True,
            "saved_rel_path": rel_insert,
            "filename": name,
            "insert_markdown": insert_markdown,
            "insert_rst": insert_rst,
        }

    def create_temp_template_image(self, temp_key: str, kind: str) -> dict:
        """Create a blank template image beside a temp-rendered source file."""
        ext = str(kind or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        if ext not in {".jpg", ".png", ".svg", ".drawio"}:
            return {"ok": False, "error": i18n.t("daemon.asset.tpl_types")}
        if not re.fullmatch(r"[0-9a-f]{16}", str(temp_key or "")):
            return {"ok": False, "error": i18n.t("daemon.err.bad_temp_num")}
        root = self.get_temp_view_dir()
        meta_path = root / f"{temp_key}.meta.json"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {"ok": False, "error": i18n.t("daemon.err.temp_expired_reopen")}
        source_path = str(meta.get("source_path") or "")
        if not source_path:
            return {"ok": False, "error": i18n.t("daemon.err.temp_missing_source")}
        source = Path(source_path).expanduser().resolve()
        if not source.is_file():
            return {"ok": False, "error": i18n.t("daemon.err.source_missing")}
        if self._temp_key_for_source(source) != temp_key:
            return {"ok": False, "error": i18n.t("daemon.err.temp_source_mismatch")}
        dest_dir = (source.parent / "_static").resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)
        template = Path(__file__).resolve().parent / "assets" / "templates" / ("blank" + ext)
        try:
            data = template.read_bytes()
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.asset.tpl_unavailable", err=e)}
        safe_stem = re.sub(
            r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "-", source.stem
        ).strip("-_. ") or "note"
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"diagram-{safe_stem[:50]}-{stamp}-{secrets.token_hex(4)}{ext}"
        out = (dest_dir / filename).resolve()
        try:
            out.relative_to(source.parent.resolve())
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        try:
            out.write_bytes(data)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        return {
            "ok": True,
            "saved_rel_path": f"_static/{filename}",
            "filename": filename,
            "insert_markdown": f"![](_static/{filename})",
            "insert_rst": f".. image:: _static/{filename}",
        }

    def create_template_image(
        self,
        project_idx: int,
        source_rel_posix: str,
        kind: str,
    ) -> dict:
        """Create a blank template image beside the note and return its insert snippet.

        This is intentionally separate from ``save_imported_asset``: SVG is
        blocked as a user-uploaded import, while a blank SVG/drawio template
        is a trusted, server-generated drawing canvas for the external editor.
        """
        ext = str(kind or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        if ext not in {".jpg", ".png", ".svg", ".drawio"}:
            return {"ok": False, "error": i18n.t("daemon.asset.tpl_types")}
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        dest_dir = (root / rel.parent / "_static").resolve()
        try:
            dest_dir.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.asset.bad_save_dir")}
        if dest_dir.exists() and not dest_dir.is_dir():
            return {"ok": False, "error": i18n.t("daemon.asset.static_not_dir")}
        dest_dir.mkdir(parents=True, exist_ok=True)
        template_dir = Path(__file__).resolve().parent / "assets" / "templates"
        template = template_dir / ("blank" + ext)
        try:
            data = template.read_bytes()
        except OSError as e:
            return {"ok": False, "error": i18n.t("daemon.asset.tpl_unavailable", err=e)}
        safe_stem = re.sub(
            r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "-", rel.stem
        ).strip("-_. ") or "note"
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        filename = f"diagram-{safe_stem[:50]}-{stamp}-{secrets.token_hex(4)}{ext}"
        out = (dest_dir / filename).resolve()
        try:
            out.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        suppress_path(out)
        try:
            out.write_bytes(data)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        src_dir = (root / rel.parent).resolve()
        try:
            rel_insert = Path(os.path.relpath(out, src_dir)).as_posix()
        except ValueError:
            rel_insert = filename
        html_dir = root / ".NoteManager" / "html"
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, out)
            except Exception as ex:
                logger.warning("创建模板图片后同步 html 资源目录失败: %s", ex)
        return {
            "ok": True,
            "saved_rel_path": rel_insert,
            "filename": filename,
            "insert_markdown": f"![]({rel_insert})",
            "insert_rst": f".. image:: {rel_insert}",
        }

    def import_asset_from_url(
        self,
        project_idx: int,
        source_rel_posix: str,
        url: str,
    ) -> dict:
        parsed = urlparse(str(url or "").strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {"ok": False, "error": i18n.t("daemon.asset.http_only")}
        try:
            req = Request(
                url,
                headers={"User-Agent": "NoteManager/import"},
            )
            with urlopen(req, timeout=20) as resp:
                data = resp.read(_IMPORT_ASSET_MAX_BYTES + 1)
                ctype = resp.headers.get("Content-Type", "")
                disposition = resp.headers.get("Content-Disposition", "")
                if len(data) > _IMPORT_ASSET_MAX_BYTES:
                    return {"ok": False, "error": i18n.t("daemon.asset.too_large")}
        except Exception as e:
            return {"ok": False, "error": i18n.t("daemon.asset.download_err", err=e)}
        filename = ""
        if disposition:
            match = re.search(r"filename\*?=(?:UTF-8''|\")?([^\";]+)", disposition, re.I)
            if match:
                filename = unquote(match.group(1).strip())
        if not filename:
            filename = Path(unquote(parsed.path)).name or "resource"
        return self.save_imported_asset(
            project_idx, source_rel_posix, filename, data, ctype
        )

    def save_paste_image(
        self,
        project_idx: int,
        source_rel_posix: str,
        data: bytes,
        raw_content_type: str,
    ) -> dict:
        """把粘贴的图片存到源文件目录的 _static，返回插入片段。"""
        ct = raw_content_type.split(";")[0].strip().lower()
        ext = _PASTE_IMAGE_TYPES.get(ct)
        if ext is None:
            return {"ok": False, "error": i18n.t("daemon.asset.bad_img_ct", ct=ct)}
        if len(data) > _PASTE_IMAGE_MAX_BYTES:
            return {"ok": False, "error": i18n.t("daemon.asset.img_too_large")}
        with self._lock:
            dirs = list(self._observers.keys())
        if not (0 <= project_idx < len(dirs)):
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        root, rel = self._validated_source_rel(Path(dirs[project_idx]), source_rel_posix)
        if rel is None:
            return {"ok": False, "error": i18n.t("daemon.err.bad_source_path")}
        root_r = root.resolve()
        # Keep images next to the note inside its directory-level _static/.
        dest_dir = (root / rel.parent / "_static").resolve()
        try:
            dest_dir.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.asset.bad_save_dir")}
        if dest_dir.exists() and not dest_dir.is_dir():
            return {"ok": False, "error": i18n.t("daemon.asset.static_not_dir")}
        dest_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(
            r"[^0-9A-Za-z_.\-\u4e00-\u9fff]+", "-", rel.stem
        ).strip("-_. ") or "note"
        safe_stem = safe_stem[:60]
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        fn = f"nm-paste-{safe_stem}-{stamp}-{secrets.token_hex(4)}{ext}"
        out = (dest_dir / fn).resolve()
        try:
            out.relative_to(root_r)
        except ValueError:
            return {"ok": False, "error": i18n.t("daemon.err.path_denied")}
        suppress_path(out)   # 理由同 save_imported_asset：自己的写入不要触发 watcher 的 build_complete
        try:
            out.write_bytes(data)
        except OSError as e:
            return {"ok": False, "error": str(e)}
        src_dir = (root / rel.parent).resolve()
        try:
            rel_insert = Path(os.path.relpath(out, src_dir)).as_posix()
        except ValueError:
            rel_insert = fn
        html_dir = root / ".NoteManager" / "html"
        if html_dir.is_dir():
            try:
                from notemanager.builder import sync_project_asset

                sync_project_asset(root, out)
            except Exception as ex:
                logger.warning("粘贴图片后同步 html 资源目录失败: %s", ex)
        return {
            "ok": True,
            "insert_markdown": f"![]({rel_insert})",
            "insert_rst": f".. image:: {rel_insert}",
        }

    def _api_project_root(self, project):
        """Resolve the exact project index used by a page URL for index APIs."""
        with self._lock:
            dirs = list(self._observers.keys())
        if not dirs:
            return None
        try:
            idx = int(project)
        except (TypeError, ValueError):
            idx = self._resolve_project_index(project, dirs)
        if idx is None or not (0 <= idx < len(dirs)):
            return None
        return Path(dirs[idx]).resolve()

    def index_search(self, project, query: str, limit: int = 200, scope: str = "") -> dict:
        root = self._api_project_root(project)
        if root is None:
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        from notemanager.index_query import search

        results = search(root, query, limit=limit, scope=scope)
        if results is None:
            return {"ok": False, "fallback": True, "error": i18n.t("daemon.index.unavailable")}
        return {"ok": True, "results": results}

    def index_relations(self, project, path: str) -> dict:
        root = self._api_project_root(project)
        if root is None:
            return {"ok": False, "error": i18n.t("daemon.err.invalid_project")}
        from notemanager.index_query import relations_for

        doc = relations_for(root, path)
        if doc is None:
            return {"ok": False, "fallback": True, "error": i18n.t("daemon.index.unavailable")}
        return {"ok": True, "doc": doc}

    def _resolve_project_index(self, project, dirs):
        """Resolve a project identifier (index, name, or None) to an index."""
        if project is None or (isinstance(project, int) and project == 0):
            # Use default_project if set
            default = self.config.get("default_project")
            if default and default in dirs:
                return dirs.index(default)
            return 0
        try:
            idx = int(project)
            if 0 <= idx < len(dirs):
                return idx
            return None
        except (ValueError, TypeError):
            pass
        # Match by directory basename
        for i, d in enumerate(dirs):
            if Path(d).name == project:
                return i
        for i, d in enumerate(dirs):
            if project.lower() in Path(d).name.lower():
                return i
        return None

    def _notify_change(self, event_type: str, extra: dict | None = None):
        """Push an event to all connected web UI clients."""
        if event_type in ("build_complete", "directories_changed"):
            self.clear_search_cache()
        try:
            status = self.get_status()
            payload = dict(status.get("data", {}))
            if extra:
                payload.update(extra)
            notify_event(event_type, payload)
        except Exception as e:
            logger.error("通知事件失败: %s", e)

    def stop_daemon(self) -> dict:
        """Stop the daemon."""
        logger.info("收到停止命令")
        self._shutdown.set()
        return {"ok": True, "message": i18n.t("daemon.cmd.stopping")}

    def handle_command(self, cmd: dict) -> dict:
        """Dispatch a command (for TCP/CLI)."""
        action = cmd.get("cmd")
        if action == "stop":
            return self.stop_daemon()
        if action == "status":
            return self.get_status()
        if action == "cli":
            return self.handle_cli(cmd)
        if action == "cli_kill":
            return self.handle_cli_kill(cmd)
        # Avoid empty _observers while config directories are still being restored.
        if not self._startup_complete_event.wait(timeout=600):
            return {"ok": False, "error": i18n.t("daemon.cmd.startup_timeout")}
        if action == "reload":
            return self.reload_config()
        if action == "add":
            return self.add_directory(cmd["directory"])
        elif action == "add_with_progress":
            return self.handle_add_with_progress(cmd)
        elif action == "add_progress":
            return self.handle_add_progress(cmd)
        elif action == "remove":
            return self.remove_directory(cmd["directory"])
        elif action == "list":
            return self.list_directories()
        elif action == "search":
            return self.handle_search(cmd)
        elif action == "default":
            return self.handle_default(cmd)
        elif action == "main":
            return self.handle_main(cmd)
        elif action == "open_editor":
            return self.open_editor(cmd)
        elif action == "view":
            return self.handle_view(cmd)
        elif action == "quickfix":
            return self.handle_quickfix(cmd)
        elif action == "temp":
            return self.handle_temp(cmd)
        elif action == "rebuild":
            return self.handle_rebuild(cmd)
        elif action == "rebuild_progress":
            return self.handle_rebuild_progress(cmd)
        else:
            return {"ok": False, "error": i18n.t("daemon.cmd.unknown", action=action)}

    def run(self) -> None:
        """Run the daemon main loop."""
        # Leave a trace in daemon.log if the process dies from a native crash
        # (e.g. in a C extension) - Python-level tracebacks would miss those.
        import faulthandler
        try:
            faulthandler.enable()
        except Exception:
            pass

        _write_daemon_info(
            os.getpid(), self.port, self.web_port, self.transport, self.socket_path,
        )

        # Start TCP server for CLI
        daemon_ref = self

        class TCPHandler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    cmd = recv_command(self.request)
                    resp = daemon_ref.handle_command(cmd)
                    send_response(self.request, resp)
                except (ConnectionError, json.JSONDecodeError) as e:
                    logger.error("处理请求出错: %s", e)

        class QuietTCPServer(socketserver.ThreadingTCPServer):
            allow_reuse_address = True

            def handle_error(self, request, client_address):
                exc = sys.exc_info()[1]
                if isinstance(exc, (ConnectionError, TimeoutError)):
                    logger.debug("CLI 客户端 %s 断开: %r", client_address, exc)
                    return
                logger.exception("处理来自 %s 的 CLI 请求时出错", client_address)

        if self.transport == "unix":
            class ReuseUnixServer(socketserver.ThreadingUnixStreamServer):
                daemon_threads = True

                def handle_error(self, request, client_address):
                    exc = sys.exc_info()[1]
                    if isinstance(exc, (ConnectionError, TimeoutError)):
                        logger.debug("CLI 客户端 %s 断开: %r", client_address, exc)
                        return
                    logger.exception("处理来自 %s 的 CLI 请求时出错", client_address)

            sock_path = Path(self.socket_path)
            sock_path.parent.mkdir(parents=True, exist_ok=True)
            if sock_path.exists():
                sock_path.unlink()
            self._tcp_server = ReuseUnixServer(self.socket_path, TCPHandler)
        else:
            tcp_deadline = time.time() + 5.0
            while True:
                try:
                    self._tcp_server = QuietTCPServer(
                        (DEFAULT_HOST, self.port), TCPHandler,
                    )
                    break
                except OSError as exc:
                    in_use = exc.errno in (
                        errno.EADDRINUSE,
                        errno.EACCES,
                        getattr(errno, "WSAEADDRINUSE", 10048),
                        getattr(errno, "WSAEACCES", 10013),
                    )
                    if in_use and time.time() < tcp_deadline:
                        time.sleep(0.2)
                        continue
                    raise
        self._tcp_server.daemon_threads = True

        def _tcp_serve_with_guard() -> None:
            try:
                self._tcp_server.serve_forever()
            except Exception:
                logger.exception("CLI server 线程异常退出")
                raise

        tcp_thread = threading.Thread(target=_tcp_serve_with_guard)
        tcp_thread.daemon = True
        tcp_thread.start()

        if self.transport == "unix":
            logger.info("Unix Socket 已启动 %s", self.socket_path)
        else:
            logger.info("TCP 已启动 %s:%d", DEFAULT_HOST, self.port)

        # Start HTTP server for web UI
        from notemanager.web import start_web_server
        self._web_server = start_web_server(daemon_ref, self.web_port)
        logger.info("Web UI 已启动 http://localhost:%d", self.web_port)

        # Restore previously monitored directories
        for directory in list(self.config["directories"]):
            if Path(directory).is_dir():
                logger.info("恢复监控: %s", directory)
                try:
                    if _need_rebuild_on_startup(directory):
                        reason = i18n.t("daemon.stale.startup_reason")
                        with self._stale_dirs_lock:
                            self._stale_dirs[directory] = reason
                        logger.warning(
                            "检测到变更，未自动重建；请执行 nmr rebuild: %s",
                            directory,
                        )
                    else:
                        logger.info("未检测到变更，跳过重建: %s", directory)
                    observer = start_watcher(directory)
                    observer.start()
                    with self._lock:
                        self._observers[directory] = observer
                    try:
                        from notemanager.idle_refresh import schedule

                        # 启动时若索引库缺失/dirty/版本不匹配，空闲后自动修复；
                        # 不阻塞启动，也不和用户刚打开页面抢锁。
                        schedule(Path(directory), delay=10.0, repair_index=True)
                    except Exception:
                        logger.debug("调度启动索引修复失败: %s", directory, exc_info=True)
                except Exception as e:
                    logger.error("恢复监控失败: %s: %s", directory, e)
            else:
                logger.warning("目录不存在，移除: %s", directory)
                self.config["directories"].remove(directory)
                _mutate_config_file(lambda cfg: _cfg_remove_directory(cfg, directory),
                                    runtime_dirs=[d for d in self.config.get("directories", []) if d != directory])
                self._refresh_config_sha()

        self._startup_complete_event.set()
        logger.info("Daemon 就绪")

        # Wait for shutdown signal
        self._shutdown.wait()
        self._shutdown_cleanup()

    def _cancel_save_globals_timers(self) -> None:
        lock = getattr(self, "_save_build_lock", None)
        timers_map = getattr(self, "_save_globals_timers", None)
        gen_map = getattr(self, "_save_globals_gen", None)
        if lock is None or timers_map is None:
            return
        with lock:
            if isinstance(gen_map, dict):
                for key in list(gen_map.keys()):
                    gen_map[key] = gen_map.get(key, 0) + 1
            timers = list(timers_map.values())
            timers_map.clear()
        for timer in timers:
            try:
                timer.cancel()
            except Exception:
                pass

    def _shutdown_cleanup(self, *, stop_timeout: float = 3.0) -> None:
        """Concurrently shut down TCP/Web servers, WebSocket streams, and watchers.

        On Windows, ``watchdog``'s ``observer.stop()`` synchronously joins its
        ``WindowsApiEmitter``, which can block up to ``DEFAULT_EMITTER_TIMEOUT``
        (1.0s) per directory on ``_buf_queue.get(timeout=1.0)``.  Stopping all
        observers and servers concurrently reduces ``O(N)`` seconds to <= ~1s.
        """
        logger.info("正在关闭...")
        try:
            from notemanager import idle_refresh

            idle_refresh.cancel_all()
        except Exception:
            pass
        self._cancel_save_globals_timers()

        try:
            from notemanager.web import broadcaster

            broadcaster.close_all()
        except Exception:
            pass

        with self._lock:
            observers = list(self._observers.values())

        workers: list[threading.Thread] = []

        def _spawn_cleanup(fn, name: str) -> None:
            t = threading.Thread(target=fn, name=name, daemon=True)
            workers.append(t)
            t.start()

        tcp_srv = getattr(self, "_tcp_server", None)
        if tcp_srv is not None:
            def _stop_tcp() -> None:
                try:
                    tcp_srv.shutdown()
                except Exception:
                    pass
                try:
                    tcp_srv.server_close()
                except Exception:
                    pass

            _spawn_cleanup(_stop_tcp, "nm-stop-tcp")

        web_srv = getattr(self, "_web_server", None)
        if web_srv is not None:
            def _stop_web() -> None:
                try:
                    web_srv.shutdown()
                except Exception:
                    pass
                # shutdown() stops serve_forever() but does not close the
                # listening socket; server_close() releases the Web port.
                try:
                    web_srv.server_close()
                except Exception:
                    pass

            _spawn_cleanup(_stop_web, "nm-stop-web")

        for idx, obs in enumerate(observers):
            def _stop_obs(o=obs) -> None:
                try:
                    o.stop()
                except Exception:
                    pass
                try:
                    o.join(timeout=2.0)
                except Exception:
                    pass

            _spawn_cleanup(_stop_obs, f"nm-stop-obs-{idx}")

        deadline = time.monotonic() + max(0.1, float(stop_timeout))
        for t in workers:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            t.join(timeout=remaining)

        _remove_daemon_info()
        logger.info("Daemon 已停止")

    def run_foreground(self) -> None:
        """Run daemon in foreground (for debugging)."""
        stream = sys.stdout
        if stream is None:
            # pythonw.exe has no stdio; log to the normal daemon log instead.
            try:
                HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
                stream = open(HOME_NM_DIR / "daemon.log", "a", encoding="utf-8")
            except OSError:
                stream = sys.stderr
        self._setup_logging(stream=stream)
        self.run()

    @staticmethod
    def _windows_pythonw_executable() -> str:
        """Prefer pythonw.exe so the detached daemon has no console window."""
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.is_file():
            return str(pythonw)
        return str(exe)

    def run_background(self) -> bool:
        """Run daemon in background (POSIX fork or Windows detached process).

        Returns True once the child reports ``startup_complete`` (or False on timeout).
        """
        if hasattr(os, "fork"):
            pid = os.fork()
            if pid > 0:
                for step in range(_DAEMON_PARENT_STARTUP_MAX_STEPS):
                    time.sleep(_DAEMON_PARENT_STARTUP_POLL_S)
                    if _daemon_responded_startup_complete():
                        info = {}
                        if DAEMON_FILE.exists():
                            try:
                                info = json.loads(
                                    DAEMON_FILE.read_text(encoding="utf-8")
                                )
                            except (json.JSONDecodeError, OSError):
                                pass
                        real_pid = info.get("pid", pid)
                        print(i18n.t("daemon.bg.started", pid=real_pid))
                        print(f"Web UI: http://localhost:{self.web_port}")
                        return True
                    # A child that crashes before writing daemon.json (or is
                    # removed after its PID dies) must fail fast instead of
                    # leaving the CLI blocked for the full startup timeout.
                    if (
                        step >= _DAEMON_STARTUP_FAIL_GRACE_STEPS
                        and not DAEMON_FILE.exists()
                    ):
                        print(
                            i18n.t("daemon.bg.exited_err", log=HOME_NM_DIR / "daemon.log"),
                            file=sys.stderr,
                        )
                        return False
                    if step > 0 and step % 150 == 0:
                        print(
                            i18n.t("daemon.bg.still_waiting"),
                            file=sys.stderr,
                        )
                print(i18n.t("daemon.bg.timeout_err"), file=sys.stderr)
                return False

            os.setsid()

            pid = os.fork()
            if pid > 0:
                os._exit(0)

            # Detach stdio at the OS level: merely rebinding sys.stdout leaves the
            # inherited pipe/tty fds open, so callers piping CLI output (e.g.
            # `nmr view f.md | tail`) would hang until the daemon exits.
            HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
            log_file = HOME_NM_DIR / "daemon.log"
            devnull_fd = os.open(os.devnull, os.O_RDONLY)
            os.dup2(devnull_fd, 0)
            if devnull_fd > 0:
                os.close(devnull_fd)
            sys.stdin = os.fdopen(0, "r", encoding="utf-8")
            log_fd = os.open(
                log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644
            )
            os.dup2(log_fd, 1)
            os.dup2(log_fd, 2)
            if log_fd > 2:
                os.close(log_fd)
            sys.stdout = os.fdopen(1, "a", encoding="utf-8", buffering=1)
            sys.stderr = os.fdopen(2, "a", encoding="utf-8", buffering=1)

            self._setup_logging(stream=sys.stderr)
            self.run()
            return

        # Windows: start a fully detached Python child process.
        HOME_NM_DIR.mkdir(parents=True, exist_ok=True)
        log_file = HOME_NM_DIR / "daemon.log"
        child_cmd = [
            self._windows_pythonw_executable(),
            "-c",
            (
                "from notemanager.daemon import NoteManagerDaemon; "
                f"NoteManagerDaemon(port={self.port}, web_port={self.web_port}).run_foreground()"
            ),
        ]
        creationflags = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
            | subprocess.CREATE_NO_WINDOW
        )

        log_fp = open(log_file, "a", encoding="utf-8")
        try:
            breakaway = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
            try:
                proc = subprocess.Popen(
                    child_cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=log_fp,
                    stderr=log_fp,
                    creationflags=creationflags | breakaway,
                    close_fds=True,
                )
            except OSError:
                # Some Windows job objects forbid breakaway; still detach the
                # console and hide the child window.
                proc = subprocess.Popen(
                    child_cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=log_fp,
                    stderr=log_fp,
                    creationflags=creationflags,
                    close_fds=True,
                )
        finally:
            log_fp.close()

        # Restore may run full_build per project; wait until status reports ready.
        for step in range(_DAEMON_PARENT_STARTUP_MAX_STEPS):
            time.sleep(_DAEMON_PARENT_STARTUP_POLL_S)
            if _daemon_responded_startup_complete():
                print(i18n.t("daemon.bg.started", pid=proc.pid))
                print(f"Web UI: http://localhost:{self.web_port}")
                return True
            if (
                step >= _DAEMON_STARTUP_FAIL_GRACE_STEPS
                and (not DAEMON_FILE.exists() or proc.poll() is not None)
            ):
                print(
                    i18n.t("daemon.bg.exited_err", log=HOME_NM_DIR / "daemon.log"),
                    file=sys.stderr,
                )
                return False
            if step > 0 and step % 150 == 0:
                print(
                    i18n.t("daemon.bg.still_waiting"),
                    file=sys.stderr,
                )

        print(i18n.t("daemon.bg.timeout_err"), file=sys.stderr)
        return False

    @staticmethod
    def _setup_logging(stream=None) -> None:
        """Configure logging for the daemon."""
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            stream=stream,
        )
