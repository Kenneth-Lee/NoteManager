"""CLI entry point for NoteManager."""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from notemanager import __version__
from notemanager import i18n
from notemanager.daemon import (
    is_daemon_running,
    NoteManagerDaemon,
    DAEMON_FILE,
    get_daemon_web_port,
    DEFAULT_WEB_PORT,
    DAEMON_ENSURE_WAIT_STEPS,
    _daemon_responded_startup_complete,
    _pid_exists,
    _load_config,
)
from notemanager.protocol import (
    send_command, DEFAULT_PORT, DEFAULT_UNIX_SOCKET,
)
from notemanager.indexer import (
    filter_search_documents,
    parse_search_query,
)
from notemanager.checker import check_file_with_options, CHECK_SCOPES, INPUT_FORMATS
from notemanager.config_store import (
    ALIAS_NAME_RE,
    AliasExpansionError,
    LEGACY_COMMAND_ALIASES,
    RESERVED_COMMANDS,
    expand_command_alias,
    extract_aliases,
    format_alias_value,
    parse_alias_tokens,
)


def _load_config_with_error() -> tuple[dict, Exception | None]:
    try:
        return _load_config(), None
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return {}, e


def _load_config_safe() -> dict:
    cfg, _ = _load_config_with_error()
    return cfg


def _valid_port(value) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        port = int(value)
    except (TypeError, ValueError):
        return None
    return port if 1 <= port <= 65535 else None


def _startup_ports(
    port=None,
    web_port=None,
    *,
    fallback_port=None,
    fallback_web_port=None,
) -> tuple[int, int]:
    """Resolve startup ports: explicit CLI > config.json > fallback > default."""
    cfg = _load_config_safe()
    resolved_port = (
        _valid_port(port)
        or _valid_port(cfg.get("port"))
        or _valid_port(fallback_port)
        or DEFAULT_PORT
    )
    resolved_web = (
        _valid_port(web_port)
        or _valid_port(cfg.get("web_port"))
        or _valid_port(fallback_web_port)
        or DEFAULT_WEB_PORT
    )
    return resolved_port, resolved_web


def _ensure_daemon(
    port: int | None = None,
    web_port: int | None = None,
    *,
    timeout_seconds: float | None = None,
) -> bool:
    """Make sure daemon is running and finished restoring projects. Start if needed."""
    if not is_daemon_running():
        start_port, start_web_port = _startup_ports(port, web_port)
        print("Daemon 未运行，正在启动...")
        daemon = NoteManagerDaemon(port=start_port, web_port=start_web_port)
        if not daemon.run_background():
            return False

    # PID 存在不等于已恢复完监控目录；须等 status.startup_complete（见 daemon.handle_command）。
    if timeout_seconds is None:
        steps = DAEMON_ENSURE_WAIT_STEPS
    else:
        steps = max(1, int(timeout_seconds / 0.5))
    for step in range(steps):
        time.sleep(0.5)
        if is_daemon_running() and _daemon_responded_startup_complete():
            return True
        if step > 0 and step % 60 == 0:
            print(
                "仍在等待 daemon 完成首次构建与恢复监控…",
                file=sys.stderr,
            )
    return False


def _get_daemon_port() -> int:
    if DAEMON_FILE.exists():
        try:
            info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
            return info.get("port", DEFAULT_PORT)
        except (json.JSONDecodeError, KeyError):
            pass
    return DEFAULT_PORT


def _get_daemon_socket_path() -> str:
    if DAEMON_FILE.exists():
        try:
            info = json.loads(DAEMON_FILE.read_text(encoding="utf-8"))
            return info.get("socket_path", str(DEFAULT_UNIX_SOCKET))
        except (json.JSONDecodeError, KeyError):
            pass
    return str(DEFAULT_UNIX_SOCKET)


def _parse_editor_command(editor: str) -> list[str]:
    """Split EDITOR like a shell command; Windows needs posix=False for shlex."""
    posix = os.name != "nt"
    return shlex.split(editor, posix=posix)


def _resolve_windows_editor(parts: list[str]) -> list[str]:
    """Resolve editor executable on Windows (e.g. code -> code.cmd/full path)."""
    if os.name != "nt" or not parts:
        return parts
    exe = parts[0]
    if shutil.which(exe):
        return parts
    if exe.lower() == "code" and shutil.which("code.cmd"):
        return ["code.cmd"] + parts[1:]
    if exe.lower() in ("code", "code.cmd", "code.exe"):
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd",
            Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft VS Code" / "bin" / "code.cmd",
            Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft VS Code" / "bin" / "code.cmd",
        ]
        for p in candidates:
            if p.is_file():
                return [str(p)] + parts[1:]
    return parts


def _print_stale_rebuild_hint() -> None:
    """After an explicit start, tell the user if pages were left stale."""
    if not is_daemon_running():
        return
    try:
        resp = send_command(
            {"cmd": "status"},
            port=_get_daemon_port(),
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
    except (ConnectionError, TimeoutError):
        return
    data = resp.get("data") if resp.get("ok") else None
    if not isinstance(data, dict):
        return
    stale = data.get("stale_projects") or []
    if not stale:
        return
    print("")
    print("提示: 检测到工程文件或渲染资源有变化，启动时未自动重建：")
    for item in stale:
        if isinstance(item, dict):
            path = item.get("directory", "")
            reason = item.get("reason", "")
            print(f"  - {Path(path).name}: {path}（{reason}）")
        else:
            print(f"  - {item}")
    print("  请执行: nmr rebuild")
    print("  或只重建指定工程: nmr rebuild -p <工程目录>")


def cmd_start(args):
    if getattr(args, "restart", False):
        _restart_daemon(args)
        return
    pid = is_daemon_running()
    if pid:
        web_port = get_daemon_web_port()
        print(f"Daemon 已在运行 (PID: {pid})")
        if web_port:
            print(f"Web UI: http://localhost:{web_port}")
        print("提示: 使用 nmr start --restart 重启")
        _print_stale_rebuild_hint()
        return
    port, web_port = _startup_ports(
        getattr(args, "port", 0), getattr(args, "web_port", 0),
    )
    daemon = NoteManagerDaemon(port=port, web_port=web_port)
    if not daemon.run_background():
        sys.exit(1)
    _print_stale_rebuild_hint()


def cmd_launch(args):
    """Start the daemon if needed and open its Web UI."""
    was_running = bool(is_daemon_running())
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    port = get_daemon_web_port() or DEFAULT_WEB_PORT
    url = f"http://localhost:{port}"
    # run_background() already prints the URL when it starts a new daemon.
    # Only print here when we attached to an existing daemon.
    if was_running:
        print(f"Web UI: {url}")
    webbrowser.open(url)


def cmd_desktop(args):
    """Install/uninstall Windows desktop integration."""
    from notemanager.desktop import run as run_desktop

    sys.exit(run_desktop(args))


def cmd_skill(args):
    """Install/uninstall the bundled Agent Skills (refer-to-code + nmr; pure instructions, no code)."""
    import notemanager.skill_install as S

    action = args.skill_action
    root = (Path(getattr(args, "dir", None)).expanduser().resolve() if getattr(args, "dir", None)
            else S.skills_root(project=bool(getattr(args, "project", False))))
    if action == "install":
        try:
            info = S.install(root, dry_run=args.dry_run)
        except S.SkillInstallError as e:
            print(f"错误: {e}", file=sys.stderr)
            return 1
        if not args.dry_run:
            for name, i in info["installed"].items():
                print(f"{'已更新' if i.get('replaced') else '已安装'} {name} skill: {i['path']}")
            if not args.quiet:
                print("\n".join(S.legacy_hints(root)))
                print("\n".join(S.AGENT_HINTS))
        return 0
    if action == "uninstall":
        info = S.uninstall(root, dry_run=args.dry_run)
        for p in info["removed"]:
            print(f"已删除: {p}")
        if not info["removed"] and not args.dry_run:
            print("没有找到已安装的 skill。")
        return 0
    if action == "status":
        st = S.status()
        if args.json:
            print(json.dumps(st, ensure_ascii=False, indent=2))
        else:
            for name, path in st["bundled"].items():
                print(f"包内 {name} skill: {path}")
            if not st["installed"]:
                print("未安装到任何 agent skills 目录。")
            for path, present in st["installed"].items():
                print(f"{'存在' if present else '缺失'}  {path}")
        return 0
    return 1


def cmd_stop(args):
    pid = is_daemon_running()
    if not pid:
        print("Daemon 未运行")
        return
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "stop"},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
        print(resp.get("message", "已发送停止命令"))
    except ConnectionError:
        print("无法连接 Daemon，强制清理")
        from notemanager.daemon import _remove_daemon_info
        _remove_daemon_info()


def _restart_daemon(args):
    """Stop the running daemon (if any) and start a fresh one.

    Used by ``nmr start --restart``.  Without explicit CLI ports, config.json
    wins over the current runtime values; explicit flags only override this
    run and are not written back to the config file.
    """
    pid = is_daemon_running()
    old_port = None
    old_web_port = None
    if pid:
        old_port = _get_daemon_port()
        old_web_port = get_daemon_web_port()
        print(f"正在停止 Daemon (PID: {pid})...")
        try:
            resp = send_command(
                {"cmd": "stop"},
                port=old_port,
                timeout=3,
                socket_path=_get_daemon_socket_path(),
            )
            print(resp.get("message", "正在停止..."))
        except (ConnectionError, TimeoutError):
            print("错误: 无法连接 Daemon，无法确认其已停止；请先检查 nmr status")
            sys.exit(1)

        # The stop command only sets the shutdown event.  daemon.json is
        # removed during cleanup, before the process has necessarily exited
        # and released the Web port.  Wait for the actual PID too, not just
        # for the metadata file to disappear.
        for _ in range(100):  # up to ~10s
            if not _pid_exists(pid) and not is_daemon_running():
                break
            time.sleep(0.1)
        else:
            print("错误: Daemon 未在预期时间内退出，未启动新实例")
            sys.exit(1)
    else:
        print("Daemon 未运行，直接启动")

    port, web_port = _startup_ports(
        args.port,
        args.web_port,
        fallback_port=old_port,
        fallback_web_port=old_web_port,
    )
    daemon = NoteManagerDaemon(port=port, web_port=web_port)
    if not daemon.run_background():
        sys.exit(1)
    _print_stale_rebuild_hint()


def _format_age(timestamp) -> str:
    try:
        delta = max(0, int(time.time() - float(timestamp)))
    except (TypeError, ValueError):
        return "?"
    if delta < 60:
        return f"{delta}s 前"
    if delta < 3600:
        return f"{delta // 60}m 前"
    return f"{delta // 3600}h 前"


def _print_web_clients_hint(clients, directories=None) -> None:
    """列出当前在线窗口。"""
    clients = list(clients or [])
    if not clients:
        print("  当前没有打开的窗口。")
        return

    def label_of(c):
        project = c.get("project")
        if isinstance(project, int):
            if directories and 0 <= project < len(directories):
                return f"[{project}] {Path(directories[project]).name}"
            return f"[{project}]"
        if str(c.get("path") or "").startswith("/temp/"):
            return "(临时页)"
        return "(控制台)"

    print("  在线窗口：")
    for c in clients:
        mark = "[默认]" if c.get("is_main") else "      "
        print(
            f"    {mark} {c.get('id')}  {label_of(c)}  {c.get('path')}  "
            f"{_format_age(c.get('last_active'))}"
        )


def cmd_status(args):
    pid = is_daemon_running()
    if not pid:
        print(f"NoteManager 版本: {__version__}")
        print("Daemon 未运行")
        return
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "status"},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
        if not resp.get("ok"):
            print(f"错误: {resp.get('error')}")
            return
        data = resp["data"]
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        daemon_version = data.get("version") or "未知"
        print(f"NoteManager 版本: {daemon_version}")
        if daemon_version != __version__:
            print(f"  CLI 版本: {__version__}（与 Daemon 不一致，建议重启 Daemon）")
        print(f"Daemon PID: {data['pid']}")
        if data.get("transport") == "unix":
            print(f"监听方式: unix ({data.get('socket_path')})")
        else:
            print(f"监听端口: {data['port']}")
        print(f"Web UI: http://localhost:{data['web_port']}")
        print(f"监控目录数: {data['directory_count']}")
        default = data.get("default_project")
        for i, d in enumerate(data["directories"]):
            detail = data.get("details", {}).get(d, {})
            files = detail.get("file_count", "?")
            ref_lbl = detail.get("label_count", "?")
            dtags = detail.get("dtag_count")
            if dtags is None:
                dtags = "?"
            index_count = detail.get("index_count", "?")
            last = detail.get("last_build", "?")
            err = detail.get("error")
            marker = " *" if d == default else ""
            name = Path(d).name
            if err:
                print(f"  [{i}] {name}{marker} — {err}")
            else:
                print(
                    f"  [{i}] {name}{marker} — {files} 文件, {ref_lbl} 交叉引用, "
                    f"{dtags} 文档标记, {index_count} 索引, {last[:19]}"
                )
        if default:
            print("  * = 默认工程")

        stale = data.get("stale_projects") or []
        if stale:
            print("需要重建的工程:")
            for item in stale:
                if isinstance(item, dict):
                    path = item.get("directory", "")
                    reason = item.get("reason", "")
                    print(f"  - {Path(path).name}: {path}（{reason}）")
                else:
                    print(f"  - {item}")
            print("  提示: 执行 nmr rebuild")
            print("  或只重建指定工程: nmr rebuild -p <工程目录>")

        clients = data.get("clients") or []
        main = data.get("main_client")
        main_connected = data.get("main_connected")
        if main and main_connected:
            suffix = f"，默认窗口 {main}"
        elif main:
            suffix = f"，默认窗口 {main} 正在重连"
        else:
            suffix = ""
        max_windows = data.get("max_windows")
        if isinstance(max_windows, int) and max_windows > 0:
            suffix += f"，可计数窗口 {data.get('window_count', 0)}/{max_windows}"
        elif isinstance(max_windows, int):
            suffix += "，窗口数不限"
        print(f"窗口: {len(clients)}{suffix}")
        _print_web_clients_hint(clients, data.get("directories"))
        if main and not main_connected:
            print("  提示: 默认窗口正在换页重连宽限期内；可用 nmr set-default-window <id> 手动切换。")
        if isinstance(max_windows, int) and max_windows > 0 and data.get("window_count", 0) >= max_windows:
            print(f"  提示: 可计数窗口已达上限 {max_windows}，--new 将复用最旧窗口（nmr set-default-window 查看列表）。")

        if data.get("config_pending_error"):
            print(f"配置: 无法解析（{data.get('config_pending_error')}）")
        elif data.get("config_pending"):
            labels = {
                "port": "TCP 端口", "web_port": "Web 端口",
                "transport": "传输方式", "socket_path": "Socket 路径",
                "directories": "监控目录", "default_project": "默认工程",
                "language": "界面语言",
                "editor": "外部编辑器", "alias": "命令别名", "aliases": "命令别名",
            }
            fields = [labels.get(f, f) for f in (data.get("config_pending_fields") or [])]
            print(f"配置: 有未重启修改（{'、'.join(fields)}）；执行 nmr start --restart 生效")
    except ConnectionError:
        print("无法连接 Daemon（PID 存在但连接失败）")


def cmd_add(args):
    directory = str(Path(args.directory).resolve())
    if not Path(directory).is_dir():
        print(f"错误: 目录不存在: {directory}")
        sys.exit(1)
    requested_port = args.port or None
    requested_web_port = args.web_port or None
    if not _ensure_daemon(requested_port, requested_web_port):
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "add_with_progress", "directory": directory},
            port=port,
            socket_path=_get_daemon_socket_path(),
            timeout=8,
        )
        if not resp.get("ok"):
            # Backward-compatible fallback for older daemon versions.
            if "未知命令" in str(resp.get("error", "")):
                legacy = send_command(
                    {"cmd": "add", "directory": directory},
                    port=port,
                    socket_path=_get_daemon_socket_path(),
                )
                if legacy.get("ok"):
                    print(legacy["message"])
                    web_port = get_daemon_web_port()
                    if web_port:
                        print(f"Web UI: http://localhost:{web_port}")
                    return
                print(f"错误: {legacy.get('error')}")
                return
            print(f"错误: {resp.get('error')}")
            return

        job_id = resp.get("job_id")
        if job_id is None:
            print("错误: Daemon 未返回 add 任务 ID")
            sys.exit(1)

        since = 0
        while True:
            st = send_command(
                {"cmd": "add_progress", "job_id": job_id, "since": since},
                port=port,
                socket_path=_get_daemon_socket_path(),
                timeout=20,
            )
            if not st.get("ok"):
                print(f"错误: {st.get('error')}")
                sys.exit(1)

            new_lines = st.get("new_lines") or []
            for line in new_lines:
                print(line)
            since = int(st.get("total_lines", since))

            if st.get("done"):
                if st.get("success"):
                    msg = st.get("message") or f"已添加监控: {directory}"
                    print(msg)
                    web_port = get_daemon_web_port()
                    if web_port:
                        print(f"Web UI: http://localhost:{web_port}")
                    return
                print(f"错误: {st.get('error') or '添加失败'}")
                sys.exit(1)

            time.sleep(0.2)
    except ConnectionError:
        print("错误: 无法连接 Daemon")


def cmd_reload(args):
    """nmr reload：重读 config.json 并按配置模型套用（即时键生效、目录对账、启动参数提示重启）。"""
    if not is_daemon_running():
        print("Daemon 未运行")
        sys.exit(1)
    try:
        resp = send_command({"cmd": "reload"}, port=_get_daemon_port(), timeout=30,
                            socket_path=_get_daemon_socket_path())
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        sys.exit(1)
    applied = resp.get("applied") or []
    pending = resp.get("pending") or []
    print("已重读配置文件。")
    if applied:
        print("  已生效: " + "、".join(applied))
    for n in resp.get("notes") or []:
        print("  " + n)
    if pending:
        print("  重启后生效: " + "、".join(pending) + f"（nmr start --restart）")
    if not applied and not pending:
        print("  没有变化。")
    for w in resp.get("warnings") or []:
        print(f"提示: {w}")


def cmd_remove(args):
    directory = str(Path(args.directory).resolve())
    pid = is_daemon_running()
    if not pid:
        print("Daemon 未运行")
        sys.exit(1)
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "remove", "directory": directory},
            port=port,
            timeout=5,
            socket_path=_get_daemon_socket_path(),
        )
        if resp.get("ok"):
            print(resp["message"])
        else:
            print(f"错误: {resp.get('error')}")
    except ConnectionError:
        print("错误: 无法连接 Daemon")


def cmd_list(args):
    pid = is_daemon_running()
    if not pid:
        print("Daemon 未运行")
        return
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "list"},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
        if not resp.get("ok"):
            print(f"错误: {resp.get('error')}")
            return
        data = resp["data"]
        if data["count"] == 0:
            print("没有监控中的目录")
            return
        default = data.get("default_project")
        print(f"监控目录 ({data['count']}):")
        for i, d in enumerate(data["directories"]):
            marker = " *" if d == default else ""
            print(f"  [{i}] {Path(d).name}{marker} ({d})")
        if default:
            print("  * = 默认工程")
        web_port = get_daemon_web_port()
        if web_port:
            print(f"\nWeb UI: http://localhost:{web_port}")
    except ConnectionError:
        print("错误: 无法连接 Daemon")


def _compile_search_regex(query: str) -> re.Pattern[str]:
    """与 filter_search_documents 一致：核心串为正则，非法则按字面转义。"""
    _, core = parse_search_query(query)
    if not core:
        return re.compile(r"(?!.)")
    try:
        return re.compile(core, re.IGNORECASE)
    except re.error:
        return re.compile(re.escape(core), re.IGNORECASE)


def _stdout_supports_color() -> bool:
    if os.environ.get("NO_COLOR", "").strip():
        return False
    return sys.stdout.isatty()


def _highlight_regex_matches(segment: str, rex: re.Pattern[str], hi: str, reset: str) -> str:
    parts: list[str] = []
    pos = 0
    for m in rex.finditer(segment):
        parts.append(segment[pos : m.start()])
        parts.append(hi)
        parts.append(segment[m.start() : m.end()])
        parts.append(reset)
        pos = m.end()
    parts.append(segment[pos:])
    return "".join(parts)


def _format_search_result_text(
    text: str,
    rex: re.Pattern[str],
    *,
    max_len: int = 80,
    use_color: bool,
) -> str:
    """截取关键字附近至多 max_len 字符，并对匹配子串加终端高亮。"""
    hi = "\033[1;33m" if use_color else ""
    reset = "\033[0m" if use_color else ""
    if not text:
        return ""
    n = len(text)
    if n <= max_len:
        return _highlight_regex_matches(text, rex, hi, reset)
    m = rex.search(text)
    if not m:
        return text[:max_len] + "…"
    m0, m1 = m.span()
    if m1 - m0 >= max_len:
        start, end = m0, m0 + max_len
    else:
        start = max(0, min(m0, n - max_len))
        if start + max_len < m1:
            start = m1 - max_len
        start = max(0, start)
        end = min(n, start + max_len)
    segment = text[start:end]
    out = _highlight_regex_matches(segment, rex, hi, reset)
    if start > 0:
        out = "…" + out
    if end < n:
        out = out + "…"
    return out


def _resolve_project(args):
    """Resolve --project flag to a project index. Returns index or exits."""
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "list"},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        sys.exit(1)
    dirs = resp["data"]["directories"]
    if not dirs:
        print("错误: 没有监控中的目录，请先使用 notemanager add 添加")
        sys.exit(1)

    project = getattr(args, "project", None)
    if project:
        # Try as index number
        try:
            idx = int(project)
            if 0 <= idx < len(dirs):
                return idx
        except ValueError:
            pass
        for i, d in enumerate(dirs):
            if Path(d).name == project:
                return i
        for i, d in enumerate(dirs):
            if project.lower() in Path(d).name.lower():
                return i
        print(f"错误: 未找到工程 '{project}'")
        print("可用工程:")
        for i, d in enumerate(dirs):
            print(f"  [{i}] {Path(d).name}")
        sys.exit(1)

    # Use default project if set
    default = resp["data"].get("default_project")
    if default and default in dirs:
        return dirs.index(default)
    return 0


def cmd_search(args):
    """Send search query to the running web UI."""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)

    port = _get_daemon_port()
    sock = _get_daemon_socket_path()
    payload: dict = {"cmd": "search", "query": args.query, "project": _resolve_project(args)}
    if getattr(args, "target", None):
        payload["target"] = args.target
    if getattr(args, "new", None) is not None:
        payload["new"] = True
        if args.new:
            payload["new_id"] = args.new
    try:
        resp = send_command(
            payload,
            port=port,
            timeout=5,
            socket_path=sock,
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)

    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)

    if resp.get("new_client_id"):
        web_port = resp.get("web_port") or get_daemon_web_port() or DEFAULT_WEB_PORT
        url = resp.get("new_url") or resp.get("url")
        full_url = f"http://localhost:{web_port}{url}"
        webbrowser.open_new_tab(full_url)
        print(f"已在新窗口打开: {full_url}")
        print(f"新窗口 id: {resp['new_client_id']}（之后可用 --id 指定）")
    else:
        print(resp.get("message", ""))
    try:
        list_resp = send_command(
            {"cmd": "list"},
            port=port,
            timeout=3,
            socket_path=sock,
        )
    except ConnectionError:
        print("错误: 无法获取工程列表")
        sys.exit(1)
    if not list_resp.get("ok"):
        print(f"错误: {list_resp.get('error')}")
        sys.exit(1)
    dirs = list_resp["data"]["directories"]

    project_dir = Path(dirs[payload["project"]])
    index_file = project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
    if not index_file.is_file():
        print(f"未找到索引文件: {index_file}")
        return
    data = json.loads(index_file.read_text(encoding="utf-8"))
    docs = data.get("documents", [])
    results = filter_search_documents(docs, args.query, limit=200)
    search_rex = _compile_search_regex(args.query)
    use_color = _stdout_supports_color()

    for item in results:
        if item.get("type") == "dir":
            dir_path = _resolve_dir_from_result(project_dir, item)
            if dir_path is not None:
                print(f"{dir_path.resolve()}: {item.get('text', '')}")
            continue
        src = _resolve_source_from_result(project_dir, item.get("path", ""))
        if src is None:
            continue
        full = str(src.resolve())
        body = _format_search_result_text(
            item.get("text", "") or "",
            search_rex,
            max_len=80,
            use_color=use_color,
        )
        print(f"{full}: {body}")

    if not getattr(args, "target", None) and not resp.get("new_client_id") \
            and not resp.get("delivered") and not resp.get("reused"):
        print("（没有可用的默认窗口，以上结果仅在终端显示）")

def cmd_default(args):
    """Set or show the default project (nmr set-default-project)."""
    pid = is_daemon_running()
    if not pid:
        print("Daemon 未运行")
        sys.exit(1)
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "default", "project": args.project or ""},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)

    if resp.get("ok"):
        print(resp["message"])
    else:
        print(f"错误: {resp.get('error')}")
        sys.exit(1)


def _resolve_project_dir(args) -> str:
    idx = _resolve_project(args)
    port = _get_daemon_port()
    resp = send_command(
        {"cmd": "list"},
        port=port,
        timeout=3,
        socket_path=_get_daemon_socket_path(),
    )
    return resp["data"]["directories"][idx]


def _resolve_source_from_result(project_dir: Path, result_path: str) -> Path | None:
    html_rel = result_path.split("#", 1)[0].replace("\\", "/")
    if not html_rel.lower().endswith(".html"):
        return None
    # 只去掉末尾 .html，再依次试 .rst/.md/.txt：文件名本身带点（easytxt.vim.rst）
    # 时 Path.with_suffix() 会把 .vim 当后缀替换掉，结果找不到源文件。
    base_rel = html_rel[:-len(".html")]
    for ext in (".rst", ".md", ".txt"):
        candidate = project_dir / (base_rel + ext)
        if candidate.is_file():
            return candidate
    return None


def _resolve_dir_from_result(project_dir: Path, result: dict) -> Path | None:
    """``fn:`` 的目录结果是 ``index.html#nm-dir=<dir>``；解析回目录路径。"""
    text = str(result.get("text") or "").strip().rstrip("/")
    if not text:
        return None
    return project_dir / Path(text)


def cmd_searche(args):
    """Search and choose an entry to cd/edit source file."""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)

    project_dir = Path(_resolve_project_dir(args))
    index_file = project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
    if not index_file.is_file():
        print(f"错误: 搜索索引不存在: {index_file}")
        sys.exit(1)
    data = json.loads(index_file.read_text(encoding="utf-8"))
    docs = data.get("documents", [])
    results = filter_search_documents(docs, args.query, limit=500)

    if not results:
        print("没有搜索结果")
        return

    print(f"找到 {len(results)} 个结果（显示前 30 条）：")
    shown = results[:30]
    for i, item in enumerate(shown, start=1):
        print(f"[{i}] {item.get('title', '')} ({item.get('type', '')})")
        print(f"    {item.get('path', '')}")

    sel = input("选择编号（输入数字直接编辑，0 取消）: ").strip().lower()
    if not sel or sel == "0":
        return
    m = re.match(r"^(\d+)$", sel)
    if not m:
        print("输入无效")
        return
    idx = int(m.group(1)) - 1
    if idx < 0 or idx >= len(shown):
        print("编号越界")
        return

    chosen = shown[idx]
    if chosen.get("type") == "dir":
        dir_path = _resolve_dir_from_result(project_dir, chosen)
        print(f"目录: {dir_path.resolve() if dir_path is not None else chosen.get('path', '')}")
        return
    target = _resolve_source_from_result(project_dir, chosen.get("path", ""))
    if target is None:
        print("该结果无法映射到源文件")
        return

    editor = os.environ.get("EDITOR")
    if not editor:
        print("错误: 未设置 EDITOR 环境变量")
        sys.exit(1)
    try:
        editor_parts = _parse_editor_command(editor)
    except ValueError as e:
        print(f"错误: 无法解析 EDITOR（检查引号与空格）: {e}")
        sys.exit(1)
    if not editor_parts:
        print("错误: EDITOR 解析结果为空")
        sys.exit(1)
    editor_parts = _resolve_windows_editor(editor_parts)
    cmd = editor_parts + [str(target)]
    try:
        subprocess.run(cmd, check=False)
    except FileNotFoundError:
        if os.name == "nt":
            shell_cmd = editor + " " + subprocess.list2cmdline([str(target)])
            try:
                subprocess.run(["cmd", "/c", shell_cmd], check=False)
                return
            except OSError:
                pass
        exe = cmd[0] if cmd else editor
        print(f"错误: 找不到编辑器「{exe}」。请确认其在 PATH 中。")
        if os.name == "nt":
            print("提示: VS Code 可设置 EDITOR=\"code --wait\"，或直接设为 code.cmd 的完整路径。")
        sys.exit(1)


def cmd_rebuild(args):
    """重建监控工程（默认分级：只重做变化的文件），阻塞至完成并打印进度。"""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    port = _get_daemon_port()
    sock = _get_daemon_socket_path()
    payload: dict = {"cmd": "rebuild"}
    if getattr(args, "project", None):
        payload["project"] = args.project
    if getattr(args, "full", False):
        payload["full"] = True
    try:
        resp = send_command(payload, port=port, timeout=30, socket_path=sock)
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        sys.exit(1)
    job_id = resp.get("job_id")
    if job_id is None:
        print("错误: 未返回 job_id")
        sys.exit(1)
    since = 0
    while True:
        try:
            pr = send_command(
                {"cmd": "rebuild_progress", "job_id": job_id, "since": since},
                port=port,
                timeout=120,
                socket_path=sock,
            )
        except ConnectionError:
            print("错误: 轮询进度时断开连接")
            sys.exit(1)
        if not pr.get("ok"):
            print(f"错误: {pr.get('error')}")
            sys.exit(1)
        for line in pr.get("new_lines") or []:
            print(line, flush=True)
        since = pr.get("total_lines", since)
        if pr.get("done"):
            if pr.get("success") is not True:
                err = pr.get("error") or "重建失败"
                print(f"错误: {err}", file=sys.stderr)
                sys.exit(1)
            print("重建全部完成。", flush=True)
            break
        time.sleep(0.15)


def cmd_export(args):
    """导出手机用 .html.zip（独立渲染树，不打包 .NoteManager/html）。"""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    root = Path(_resolve_project_dir(args)).resolve()
    out = (
        Path(args.output).expanduser().resolve()
        if getattr(args, "output", None)
        else None
    )
    from notemanager.export_bundle import export_mobile_html_zip

    try:
        path = export_mobile_html_zip(root, out, progress=print)
    except OSError as e:
        print(f"错误: {e}")
        sys.exit(1)
    print(path)


def cmd_convert(args):
    """把一篇笔记转成 md 或 rst（图片随 zip 打包）。设计见 docs/单篇笔记格式转换设计.md。

    不依赖 daemon：工程索引用来解析跨笔记链接，按配置的工程目录找笔记所属工程。
    """
    note = Path(args.note).expanduser().resolve()
    if not note.is_file():
        print(f"错误: 笔记不存在: {note}")
        sys.exit(1)
    project_root = None
    if getattr(args, "project", None):
        project_root = Path(_convert_project_dir(args.project))
    from notemanager.convert_note import ConvertError, ConvertOptions, convert_note

    output = Path(args.output).expanduser() if args.output else None
    if output is None and args.downloads:
        out_dir = _downloads_dir()
        output = (out_dir / (f"{note.stem}.{args.to}" if args.dir else f"{note.stem}.{args.to}.zip"))
    options = ConvertOptions(
        to=args.to, links=args.links, keep_docinfo=args.keep_docinfo, as_dir=args.dir,
        output=output, project_root=project_root, static_images=args.static_images,
    )
    try:
        result = convert_note(project_root, note, args.to, options=options)
    except ConvertError as e:
        print(f"错误: {e}")
        sys.exit(1)
    report = result.report_text()
    if report:
        print(report)
        print()
    kind = "目录" if args.dir else "zip"
    print(f"已转换: {note} -> {result.output}（{kind}）")


def _downloads_dir() -> Path:
    """--downloads：产物放到用户的下载目录（xdg 的 DOWNLOAD，退回 ~/Downloads，再退回家目录）。"""
    import subprocess
    try:
        r = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=2)
        d = Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else None
        if d and d.is_dir():
            return d
    except Exception:
        pass
    for cand in (Path.home() / "Downloads", Path.home() / "下载"):
        if cand.is_dir():
            return cand
    return Path.home()


def _convert_project_dir(spec: str) -> str:
    """--project：编号按配置里的工程目录列表；否则当目录路径（或目录名）。"""
    dirs: list[str] = []
    try:
        cfg = json.loads((Path.home() / ".NoteManager" / "config.json").read_text(encoding="utf-8"))
        dirs = [str(d) for d in (cfg.get("directories") or [])]
    except Exception:
        dirs = []
    if spec.isdigit() and int(spec) < len(dirs):
        return dirs[int(spec)]
    p = Path(spec).expanduser()
    if p.is_dir():
        return str(p.resolve())
    for d in dirs:
        if Path(d).name == spec:
            return d
    print(f"错误: 找不到工程 {spec}")
    sys.exit(1)


def cmd_view(args):
    """Open a source file in the main (or specified) browser page."""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    src = str(Path(args.file).expanduser().resolve())
    port = _get_daemon_port()
    payload = {"cmd": "view", "file": src}
    if getattr(args, "temp", False):
        payload["temp"] = True
    if getattr(args, "target", None):
        payload["target"] = args.target
    if getattr(args, "new", None) is not None:
        payload["new"] = True
        if args.new:
            payload["new_id"] = args.new
    try:
        resp = send_command(
            payload,
            port=port,
            timeout=8,
            socket_path=_get_daemon_socket_path(),
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)

    web_port = resp.get("web_port") or get_daemon_web_port() or DEFAULT_WEB_PORT
    if resp.get("new_client_id"):
        url = resp.get("new_url") or resp.get("url")
        full_url = f"http://localhost:{web_port}{url}"
        webbrowser.open_new_tab(full_url)
        print(f"已在新窗口打开: {full_url}")
        print(f"新窗口 id: {resp['new_client_id']}（之后可用 --id 指定）")
        return

    if resp.get("delivered") or resp.get("reused"):
        print(resp.get("message", "已发送查看请求"))
        return

    if getattr(args, "target", None):
        print(resp.get("message", f"窗口 {args.target} 不可用"))
        _print_web_clients_hint(resp.get("clients"), directories=None)
        return

    # 走到这里只会是旧版 daemon 的响应（新版在 daemon 里就已决定 new_url / 复用）：按原样打开。
    url = resp.get("url")
    if url:
        full_url = f"http://localhost:{web_port}{url}"
        webbrowser.open_new_tab(full_url)
        print(f"已在浏览器打开: {full_url}")
        if resp.get("message"):
            print(resp.get("message"))
    else:
        print(resp.get("message", "没有可用的窗口"))


def cmd_temp(args):
    """List or clean temporary-page records through the daemon."""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    op = getattr(args, "temp_op", None) or "list"
    payload = {"cmd": "temp", "op": op}
    if op == "delete":
        pattern = str(getattr(args, "pattern", "") or "")
        if not pattern:
            print("错误: delete 需要 pattern（* 表示全部，建议加引号）")
            sys.exit(1)
        payload["pattern"] = pattern
    try:
        resp = send_command(
            payload,
            port=_get_daemon_port(),
            timeout=8,
            socket_path=_get_daemon_socket_path(),
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        sys.exit(1)
    if op == "list":
        items = resp.get("items") or []
        if not items:
            print("没有临时页面记录")
            return
        print(f"临时页面 ({len(items)}):")
        for item in items:
            flags = []
            if item.get("open"):
                flags.append("正在打开")
            if not item.get("source_exists"):
                flags.append("源文件不存在")
            suffix = " [" + " / ".join(flags) + "]" if flags else ""
            print(f"  {item.get('key')}  {item.get('title')}{suffix}")
            print(f"      源: {item.get('source_path')}")
        return
    deleted = resp.get("deleted") or []
    skipped = resp.get("skipped_open") or []
    message = f"已删除 {len(deleted)} 条临时记录"
    if skipped:
        message += f"；跳过 {len(skipped)} 条正在打开的记录"
    print(message)


def cmd_main(args):
    """Show or change the default window used by view/search (nmr set-default-window)."""
    if not is_daemon_running():
        print("Daemon 未运行")
        sys.exit(1)
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "main", "client": args.client or ""},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
    except ConnectionError:
        print("错误: 无法连接 Daemon")
        sys.exit(1)
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)
    print(resp.get("message", ""))
    if not args.client:
        _print_web_clients_hint(resp.get("clients"))
        if resp.get("main_client") and not resp.get("main_connected"):
            print("  默认窗口正在换页重连宽限期内。")


def _cmd_diag_import(target: Path, args=None) -> None:
    """quickfix 清单 → 注册为临时列表（daemon 内存，不碰任何工程），再像 nmr view 一样
    打开第一条可解析记录的目标笔记，URL 带 qf=adhoc:<id>（见 docs/quickfix-diagnostics.md）。"""
    if not _ensure_daemon():
        print("错误: 无法启动 Daemon")
        sys.exit(1)
    text = target.read_text(encoding="utf-8") if target.is_file() else ""
    port, sock = _get_daemon_port(), _get_daemon_socket_path()

    def call(payload):
        try:
            return send_command(payload, port=port, timeout=8, socket_path=sock)
        except ConnectionError:
            print("错误: 无法连接 Daemon")
            sys.exit(1)

    if getattr(args, "list_lists", False):
        resp = call({"cmd": "quickfix", "op": "list"})
        for item in resp.get("lists") or []:
            print(f"{item['id']}  {item['count']} 条  {item['created']}")
        if not resp.get("lists"):
            print("没有临时列表")
        return
    drop = getattr(args, "drop", None)
    if drop:
        resp = call({"cmd": "quickfix", "op": "drop", "id": drop})
        print("已丢弃" if resp.get("ok") else f"错误: {resp.get('error')}")
        return

    from notemanager.review import parse_quickfix
    records = parse_quickfix(text)
    resp = call({"cmd": "quickfix", "op": "register", "text": text, "base": str(Path.cwd())})
    if not resp.get("ok"):
        print(f"错误: {resp.get('error')}")
        sys.exit(1)
    qid = resp["id"]
    n = {"error": 0, "warn": 0, "info": 0}
    for r in records:
        n[r.level] = n.get(r.level, 0) + 1
    print(f"已注册临时列表 {qid}：{len(records)} 条（error {n['error']} · warn {n['warn']} · info {n['info']}）")
    unmatched = resp.get("unmatched") or []
    if resp.get("relocated"):
        print(f"行号按锚点校正：{resp['relocated']} 条")
    if unmatched:
        print(f"锚点在文件里找不到（行号按清单原样，可能定位不准）：{len(unmatched)} 条")
        for line in unmatched[:5]:
            print(f"  {line}")
    paths = []
    for r in records:
        if r.path not in paths:
            paths.append(r.path)
    # 当前目录所在的工程优先解析（与页面上的“当前工程优先”一致）
    cwd = Path.cwd().resolve()
    proj = -1
    for i, d in enumerate(_load_config_safe().get("directories") or []):
        try:
            cwd.relative_to(Path(d).expanduser().resolve())
            proj = i
            break
        except ValueError:
            continue
    targets = (call({"cmd": "quickfix", "op": "resolve", "paths": paths, "project": proj,
                     "id": qid, "base": str(cwd)}).get("targets") or {})
    kinds = {}
    for tg in targets.values():
        kinds[tg["kind"]] = kinds.get(tg["kind"], 0) + 1
    print("目标解析：" + "，".join(f"{k} {v}" for k, v in kinds.items()) + f"（共 {len(paths)} 个文件）")
    if getattr(args, "no_open", False):
        return
    first = next((r for r in records if r.level in ("error", "warn") and targets.get(r.path, {}).get("url")), None) or \
        next((r for r in records if targets.get(r.path, {}).get("url")), None)
    if not first:
        print("提示: 没有能打开的目标（路径不在任何监控目录，也不在当前目录下）")
        return
    tg = targets[first.path]
    query = f"qf=adhoc:{qid}&nm_path={first.path}" + (f"&nm_line={first.line}" if first.line else "")
    resp = call({"cmd": "view", "file": tg.get("abs") or first.path, "query": query})
    if resp.get("ok"):
        print(f"已在 Web UI 打开: {first.path}（quickfix 列表模式）")
    else:
        print(f"提示: 未能打开页面: {resp.get('error')}")


def cmd_diag(args):
    """两种用法：
    - 源文件（md/rst）：打印其构建期评审记录（quickfix 行格式，可直接 :cfile）；
    - quickfix 清单（如 LOC-*.txt）：导入为 AI 评注并重建相关页面（见 docs/source-review.md）。
    """
    from notemanager.review import looks_like_quickfix_list

    if getattr(args, "list_lists", False) or getattr(args, "drop", None):
        _cmd_diag_import(Path("."), args)
        return
    if not args.file:
        print("错误: 请提供源文件路径或 quickfix 清单文件（或 --list / --drop）")
        sys.exit(1)
    target = Path(args.file).expanduser().resolve()
    if not target.exists():
        print(f"错误: 文件不存在: {args.file}")
        sys.exit(1)
    cfg = _load_config_safe()
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = ""
    if looks_like_quickfix_list(text):
        _cmd_diag_import(target, args)
        return
    for d in cfg.get("directories") or []:
        root = Path(d).expanduser().resolve()
        try:
            rel = target.relative_to(root)
        except ValueError:
            continue
        diag_file = root / ".NoteManager" / "html" / "_diag" / rel.with_suffix(".txt")
        if not diag_file.exists():
            print(f"{rel} 尚无评审记录（尚未构建？先执行 nmr rebuild）")
            sys.exit(0)
        lines = diag_file.read_text(encoding="utf-8").splitlines()
        if args.level != "all":
            lines = [ln for ln in lines if f": {args.level}: " in ln]
        if lines:
            print("\n".join(lines))
        print(f"-- {len(lines)} 条记录  ({diag_file})")
        return
    print(f"错误: 文件不在任何监控目录内: {args.file}")
    sys.exit(1)


def cmd_check(args):
    """Check a Markdown/RST file for renderer-visible issues and exit nonzero on problems."""
    fmt = args.format.lower()
    scope = args.only.lower()
    if scope not in CHECK_SCOPES:
        print(f"错误: 不支持的检查范围: {scope}")
        sys.exit(1)

    if args.stdin:
        if args.file:
            print("错误: 使用 --stdin 时不能同时提供文件路径")
            sys.exit(1)
        if fmt == "auto":
            print("错误: 使用 --stdin 时必须通过 --format 指定输入格式（md/rst/mermaid/math）")
            sys.exit(1)
        if fmt not in INPUT_FORMATS:
            print(f"错误: 不支持的输入格式: {fmt}")
            sys.exit(1)
        content = sys.stdin.read()
        from notemanager.checker import check_text

        diags = check_text(content, input_format=fmt, source_name="<stdin>", scope=scope)
        source_label = "<stdin>"
    else:
        if not args.file:
            print("错误: 请提供要检查的文件路径，或使用 --stdin 从标准输入读取")
            sys.exit(1)
        path = Path(args.file).expanduser()
        if not path.exists():
            print(f"错误: 文件不存在: {path}")
            sys.exit(1)
        if fmt not in {"auto", *INPUT_FORMATS}:
            print(f"错误: 不支持的输入格式: {fmt}")
            sys.exit(1)
        diags = check_file_with_options(path, input_format=fmt, scope=scope)
        source_label = str(path)

    if not diags:
        print(f"OK: {source_label} 没有检测到渲染语法问题")
        return

    for diag in diags:
        print(diag.format())
    sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    """命令行解析器（单独成函数，测试用它核对 SKILL.md / 帮助文档里写的命令都存在）。"""
    parser = argparse.ArgumentParser(
        prog="notemanager",
        description="本地笔记管理工具",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"NoteManager {__version__}",
        help="显示 NoteManager 版本并退出",
    )
    subparsers = parser.add_subparsers(dest="command", help="可用命令")

    start_p = subparsers.add_parser("start", help="启动后台 daemon")
    start_p.add_argument("--port", type=int, default=0,
                         help="TCP 端口（默认 19832；--restart 时默认沿用当前 daemon）")
    start_p.add_argument("--web-port", type=int, default=0,
                         help="Web UI 端口（默认 19833；--restart 时默认沿用当前 daemon）")
    start_p.add_argument("--restart", "-r", action="store_true",
                         help="先停止当前 daemon，再用相同端口启动新实例")
    subparsers.add_parser("stop", help="停止后台 daemon")
    subparsers.add_parser("launch", help="启动 daemon 并打开 Web UI")
    desktop_p = subparsers.add_parser(
        "desktop",
        help="安装/卸载 Windows 桌面集成（图标、右键菜单、用户 PATH）",
    )
    desktop_sub = desktop_p.add_subparsers(dest="desktop_action")

    desktop_install_p = desktop_sub.add_parser(
        "install", help="安装桌面集成功能（默认全部）"
    )
    desktop_install_p.add_argument(
        "--features",
        default="all",
        metavar="LIST",
        help="要安装的功能：all、icon、context-menu、path，可逗号分隔",
    )
    desktop_install_p.add_argument("--dry-run", action="store_true", help="只显示将要执行的操作")
    desktop_install_p.add_argument("--force", action="store_true", help="覆盖同名的非 NoteManager 项")

    desktop_uninstall_p = desktop_sub.add_parser(
        "uninstall", help="卸载桌面集成功能（默认全部）"
    )
    desktop_uninstall_p.add_argument(
        "--features",
        default="all",
        metavar="LIST",
        help="要卸载的功能：all、icon、context-menu、path，可逗号分隔",
    )
    desktop_uninstall_p.add_argument("--dry-run", action="store_true", help="只显示将要执行的操作")
    desktop_uninstall_p.add_argument("--yes", "-y", action="store_true", help="不询问，直接卸载")
    desktop_uninstall_p.add_argument("--force", action="store_true", help="删除同名的非 NoteManager 项")

    desktop_status_p = desktop_sub.add_parser("status", help="查看桌面集成安装状态")
    desktop_status_p.add_argument("--json", action="store_true", help="以 JSON 输出")

    desktop_icon_p = desktop_sub.add_parser("icon", help="导出多尺寸吉祥物图标")
    desktop_icon_p.add_argument(
        "--output", "-o", default="notemanager.ico", help="输出路径（默认当前目录 notemanager.ico）"
    )

    skill_p = subparsers.add_parser(
        "skill",
        help="安装/卸载随包的 Agent Skill：refer-to-code（位置清单格式）+ nmr（展示、自检、nmr diag）",
    )
    skill_sub = skill_p.add_subparsers(dest="skill_action")
    skill_install_p = skill_sub.add_parser("install", help="复制到 ~/.agents/skills/<name>")
    skill_install_p.add_argument("--project", action="store_true",
                                 help="装到当前仓库的 .agents/skills/（找不到仓库就用当前目录）")
    skill_install_p.add_argument("--dir", metavar="DIR", help="装到指定目录（skills 根目录）")
    skill_install_p.add_argument("--dry-run", action="store_true", help="只显示将要执行的操作")
    skill_install_p.add_argument("--quiet", "-q", action="store_true", help="不打印各 agent 位置提示")
    skill_uninstall_p = skill_sub.add_parser("uninstall", help="删除已安装的随包 skill 目录")
    skill_uninstall_p.add_argument("--dir", metavar="DIR", help="只删指定 skills 根目录下的")
    skill_uninstall_p.add_argument("--dry-run", action="store_true", help="只显示将要执行的操作")
    skill_status_p = skill_sub.add_parser("status", help="查看安装状态")
    skill_status_p.add_argument("--json", action="store_true", help="以 JSON 输出")

    status_p = subparsers.add_parser("status", help="查看 daemon、项目与 Web 页面状态")
    status_p.add_argument("--json", action="store_true", help="以 JSON 输出完整状态")

    add_p = subparsers.add_parser("add", help="添加目录到监控")
    add_p.add_argument("directory", help="要监控的目录路径")
    add_p.add_argument("--port", type=int, default=0, help="TCP 端口")
    add_p.add_argument("--web-port", type=int, default=0, help="Web UI 端口")

    reload_p = subparsers.add_parser("reload", help="重读配置文件并套用（即时项生效，启动参数提示重启）")

    rm_p = subparsers.add_parser("remove", help="移除目录监控")
    rm_p.add_argument("directory", help="要移除的目录路径")

    subparsers.add_parser("list", help="列出所有监控中的目录")

    rebuild_p = subparsers.add_parser(
        "rebuild",
        help="兜底重建（监控看不到的变化：样式/脚本/模板、停机期间的编辑等）；--full 强制整工程重建",
    )
    rebuild_p.add_argument(
        "--project",
        "-p",
        help="仅重建指定工程（编号或目录名）；省略则重建全部监控目录",
    )
    rebuild_p.add_argument(
        "--full", action="store_true",
        help="整工程重建（所有页面重新渲染）。默认只重做新增/修改/删除的文件，"
             "变化太多或渲染器、模板、样式变过时才自动退回整工程重建",
    )

    export_p = subparsers.add_parser(
        "export",
        help="导出手机本地管家用 .html.zip（仅阅读与离线索引查找，不含编辑与 grep）",
    )
    export_p.add_argument(
        "--project",
        "-p",
        help="指定工程（编号或目录名）；省略则用默认工程或列表第 0 项",
    )
    export_p.add_argument(
        "--output",
        "-o",
        dest="output",
        help="输出 zip 路径；默认当前目录下 <工程目录名>.html.zip",
    )

    convert_p = subparsers.add_parser(
        "convert",
        help="把一篇笔记转成 md 或 rst（图片随 zip 打包；:nmr convert 在页面命令栏同样可用）",
    )
    convert_p.add_argument("note", help="要转换的笔记路径（.rst 或 .md）")
    convert_p.add_argument("--to", required=True, choices=["md", "rst"], help="目标格式")
    convert_p.add_argument(
        "--output", "-o", dest="output",
        help="产物路径：默认当前目录下 <笔记名>.<格式>.zip；--dir 时是目录",
    )
    convert_p.add_argument("--dir", action="store_true", help="直接写出目录，不打包 zip")
    convert_p.add_argument(
        "--links", choices=["foot", "inline"], default="foot",
        help="跨笔记链接的说明放哪：foot（文末一段，默认）或 inline（每处行内标注）",
    )
    convert_p.add_argument("--keep-docinfo", action="store_true", help="保留文档信息头（默认删除）")
    convert_p.add_argument(
        "--static-images", dest="static_images", default="auto",
        choices=["auto", "png", "svg", "off"],
        help="动态图和标注图怎么输出：auto（默认，mermaid 画成 SVG、标注图光栅化成 PNG）、"
             "png / svg（指定图片格式）、off（保持原样：mermaid 代码块、合并 SVG）",
    )
    convert_p.add_argument(
        "--downloads", action="store_true",
        help="没给 -o 时把产物放到下载目录（页面命令栏 :nmr convert %% 会自动带上），而不是当前目录",
    )
    convert_p.add_argument(
        "--project", "-p",
        help="笔记所在工程（编号或目录）；省略则按配置的工程目录自动判断",
    )

    search_p = subparsers.add_parser("search", help="在 Web UI 中搜索并显示结果")
    search_p.add_argument(
        "query",
        help="搜索关键词（正则）；grep: 为全局正文块搜索，chapter:/label:/ 等仅当前工程",
    )
    search_p.add_argument("--project", "-p", help="指定工程 (编号或目录名)")
    search_target = search_p.add_mutually_exclusive_group()
    search_target.add_argument("--id", dest="target", help="发送到指定在线窗口 id（可用唯一前缀；不存在或无响应时报错）")
    search_target.add_argument(
        "--new", nargs="?", const="", default=None, metavar="ID",
        help="在新窗口中打开搜索结果；可跟自定义窗口 id，已存在则直接复用该窗口；可计数窗口达到 max_windows 上限时复用最旧窗口并换成该 id",
    )
    searche_p = subparsers.add_parser("searche", help="搜索并交互选择后进入目录或编辑")
    searche_p.add_argument(
        "query",
        help="搜索关键词（正则）；grep: 为当前工程正文块全局搜索",
    )
    searche_p.add_argument("--project", "-p", help="指定工程 (编号或目录名)")
    view_p = subparsers.add_parser("view", help="在 Web UI 查看指定 md/rst/txt 文件或源码文件（可用 文件#L11-28 定位行/范围）")
    view_p.add_argument("file", help="要查看的 md/rst/txt 文件路径")
    view_p.add_argument(
        "--temp",
        action="store_true",
        help="即使文件属于已监控工程，也强制使用临时单文件页渲染",
    )
    view_target = view_p.add_mutually_exclusive_group()
    view_target.add_argument("--id", dest="target", help="发送到指定在线窗口 id（可用唯一前缀；不存在或无响应时报错）")
    view_target.add_argument(
        "--new", nargs="?", const="", default=None, metavar="ID",
        help="在新窗口中打开；可跟自定义窗口 id，已存在则直接复用该窗口；可计数窗口达到 max_windows 上限时复用最旧窗口并换成该 id",
    )

    check_p = subparsers.add_parser("check", help="检查文件或标准输入中的渲染语法问题")
    check_p.add_argument("file", nargs="?", help="要检查的文件路径（md/rst）。若使用 --stdin 可省略")
    check_p.add_argument("--stdin", action="store_true", help="从标准输入读取内容进行检查")
    check_p.add_argument(
        "--format",
        default="auto",
        choices=["auto", "md", "rst", "mermaid", "math"],
        help="输入格式：auto(仅文件)、md、rst、mermaid(纯 mermaid 文本)、math(纯数学片段)",
    )
    check_p.add_argument(
        "--only",
        default="all",
        choices=["all", "math", "mermaid"],
        help="检查范围：all(默认)、math(仅数学)、mermaid(仅 mermaid)。仅对 md 输入生效。",
    )

    diag_p = subparsers.add_parser("diag", help="诊断：打印源文件的构建期记录；quickfix 清单则注册为临时列表并在 Web UI 打开")
    diag_p.add_argument("file", nargs="?", default="",
                        help="源文件路径（md/rst，打印其构建期记录）或 quickfix 清单文件（注册为临时列表并打开）")
    diag_p.add_argument("--list", dest="list_lists", action="store_true", help="列出当前的临时 quickfix 列表")
    diag_p.add_argument("--drop", metavar="ID", help="丢弃一个临时 quickfix 列表")
    diag_p.add_argument("--level", default="all", choices=["all", "error", "warn", "info"],
                        help="只显示某一级别")
    diag_p.add_argument("--no-open", action="store_true", help="注册后不在 Web UI 中打开页面")
    temp_p = subparsers.add_parser("temp", help="查看或清理临时页面记录（只删记录，不删源文件）")
    temp_sub = temp_p.add_subparsers(dest="temp_op")
    temp_sub.add_parser("list", help="列出临时页面记录")
    temp_sub.add_parser("clean", help="清理源文件已不存在的记录")
    temp_sub.add_parser("clear", help="清空临时记录（正在打开的会跳过）")
    temp_del = temp_sub.add_parser("delete", help="按 pattern 删除记录（* 表示全部，建议加引号）")
    temp_del.add_argument("pattern", help="匹配源路径、标题或唯一键；* 为全部")
    # 名字直接说出动作与对象（docs/窗口管理设计.md §2.5）；旧名 default / main 由 main() 在
    # argparse 之前改名，照常可用但不出现在 --help 里。
    default_p = subparsers.add_parser(
        "set-default-project", help="查看或设置默认工程（工程编号、目录名或路径；省略则查看）")
    default_p.add_argument("project", nargs="?", default="",
                           help="工程编号、目录名或路径 (省略则查看当前默认)")
    main_p = subparsers.add_parser(
        "set-default-window",
        help="查看或设置默认窗口：view/search 不带 --id 时的目标（窗口 id 或唯一前缀；省略则查看）")
    main_p.add_argument("client", nargs="?", default="",
                        help="窗口 id（可用唯一前缀）；省略则查看当前默认窗口与窗口列表")

    # Hidden entry point used by Explorer context-menu verbs.  Handling it
    # before argparse keeps it out of the user-facing help.
    if (
        len(sys.argv) >= 4
        and sys.argv[1] == "desktop"
        and sys.argv[2] == "invoke"
        and sys.argv[3] in {"open", "temp"}
    ):
        from notemanager.desktop import invoke as invoke_desktop

        path = sys.argv[4] if len(sys.argv) > 4 else ""
        sys.exit(invoke_desktop(sys.argv[3], path))

    return parser


# 旧命令名 → 新名（docs/窗口管理设计.md §2.5）。在 argparse 之前改名：照常可用，--help 里不出现。
COMMAND_ALIASES = LEGACY_COMMAND_ALIASES


def _format_aliases_epilog(aliases) -> str:
    """把当前配置中合法的命令别名整理为 --help 末尾提示段。"""
    if not isinstance(aliases, dict) or not aliases:
        return ""
    rows: list[tuple[str, str]] = []
    for name, raw in aliases.items():
        if not isinstance(name, str) or not ALIAS_NAME_RE.match(name) or name in RESERVED_COMMANDS:
            continue
        tokens, err = parse_alias_tokens(raw)
        if err or not tokens:
            continue
        rows.append((name, format_alias_value(raw)))
    if not rows:
        return ""
    width = max(18, min(28, max(len(name) for name, _ in rows) + 2))
    lines = ["自定义命令别名 (~/.NoteManager/config.json):"]
    for name, val in rows:
        lines.append(f"  {name.ljust(width)} {val}")
    return "\n".join(lines)


def main(argv: list[str] | None = None):
    if argv is None:
        argv = sys.argv[1:]
    argv = list(argv)
    cfg, cfg_err = _load_config_with_error()
    i18n.set_configured_language(cfg.get("language") if isinstance(cfg, dict) else None)
    parser = build_parser()
    aliases = extract_aliases(cfg)
    epilog = _format_aliases_epilog(aliases)
    if epilog:
        parser.formatter_class = argparse.RawDescriptionHelpFormatter
        parser.epilog = epilog
    if argv and not argv[0].startswith("-") and argv[0] not in RESERVED_COMMANDS and cfg_err is not None:
        print(f"提示: 读取配置文件失败（{cfg_err}），自定义命令别名未加载", file=sys.stderr)
    try:
        argv = expand_command_alias(argv, aliases)
    except AliasExpansionError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    args = parser.parse_args(argv)
    commands = {
        "start": cmd_start,
        "stop": cmd_stop,
        "launch": cmd_launch,
        "desktop": cmd_desktop,
        "skill": cmd_skill,
        "status": cmd_status,
        "add": cmd_add,
        "remove": cmd_remove,
        "reload": cmd_reload,
        "list": cmd_list,
        "rebuild": cmd_rebuild,
        "export": cmd_export,
        "convert": cmd_convert,
        "search": cmd_search,
        "searche": cmd_searche,
        "view": cmd_view,
        "check": cmd_check,
        "diag": cmd_diag,
        "set-default-project": cmd_default,
        "set-default-window": cmd_main,
        "temp": cmd_temp,
    }
    handler = commands.get(args.command)
    if handler:
        handler(args)
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
