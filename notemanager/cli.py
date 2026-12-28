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
    _remove_daemon_info,
    _load_config,
    terminate_process,
)
from notemanager.protocol import (
    send_command, DEFAULT_PORT, DEFAULT_UNIX_SOCKET,
)
from notemanager.indexer import (
    filter_search_documents,
    parse_search_query,
    search_project_entries,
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


def _t(_key: str, /, *, lang: str | None = None, **kwargs) -> str:
    return i18n.t(_key, lang=lang, **kwargs)


def _list_sep(lang: str | None = None) -> str:
    effective = lang or i18n.get_language()
    return ", " if effective == "en" else "、"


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
        print(_t("cli.daemon.starting"))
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
                _t("cli.daemon.still_waiting"),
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
    print(_t("cli.stale.header"))
    for item in stale:
        if isinstance(item, dict):
            path = item.get("directory", "")
            reason = item.get("reason", "")
            print(_t("cli.stale.item_reason", name=Path(path).name, path=path, reason=reason))
        else:
            print(f"  - {item}")
    print(_t("cli.stale.run_rebuild"))
    print(_t("cli.stale.run_rebuild_proj"))


def cmd_start(args):
    if getattr(args, "restart", False):
        _restart_daemon(args)
        return
    pid = is_daemon_running()
    if pid:
        web_port = get_daemon_web_port()
        print(_t("cli.daemon.already_running", pid=pid))
        if web_port:
            print(f"Web UI: http://localhost:{web_port}")
        print(_t("cli.daemon.restart_hint"))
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
        print(_t("cli.daemon.start_failed"))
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
            print(_t("cli.err.prefix", err=e), file=sys.stderr)
            return 1
        if not args.dry_run:
            for name, i in info["installed"].items():
                key = "skill.cli.updated" if i.get("replaced") else "skill.cli.installed"
                print(_t(key, name=name, path=i["path"]))
            if not args.quiet:
                hints = S.legacy_hints(root)
                if hints:
                    print("\n".join(hints))
                print("\n".join(S.agent_hints()))
        return 0
    if action == "uninstall":
        info = S.uninstall(root, dry_run=args.dry_run)
        for p in info["removed"]:
            print(_t("skill.cli.removed", path=p))
        if not info["removed"] and not args.dry_run:
            print(_t("skill.cli.none_found"))
        return 0
    if action == "status":
        st = S.status()
        if args.json:
            print(json.dumps(st, ensure_ascii=False, indent=2))
        else:
            for name, path in st["bundled"].items():
                print(_t("skill.cli.bundled", name=name, path=path))
            if not st["installed"]:
                print(_t("skill.cli.not_installed"))
            for path, present in st["installed"].items():
                print(_t("skill.cli.present" if present else "skill.cli.missing", path=path))
        return 0
    return 1


def cmd_stop(args):
    pid = is_daemon_running()
    if not pid:
        print(_t("cli.daemon.not_running"))
        return
    port = _get_daemon_port()
    try:
        resp = send_command(
            {"cmd": "stop"},
            port=port,
            timeout=3,
            socket_path=_get_daemon_socket_path(),
        )
        print(resp.get("message", _t("cli.daemon.stop_sent")))
    except ConnectionError:
        print(_t("cli.daemon.stop_force_clean"))
        from notemanager.daemon import _remove_daemon_info
        _remove_daemon_info()


# Allow up to 25s (250 * 0.1s) for graceful exit so even an older daemon
# (e.g. v0.13.0 on Windows stopping many directories serially during upgrade)
# can exit cleanly before we fall back to forced termination.
_RESTART_STOP_WAIT_STEPS = 250
_RESTART_STOP_POLL_S = 0.1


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
        print(_t("cli.daemon.stopping_pid", pid=pid))
        try:
            resp = send_command(
                {"cmd": "stop"},
                port=old_port,
                timeout=3,
                socket_path=_get_daemon_socket_path(),
            )
            print(resp.get("message", _t("cli.daemon.stopping")))
        except (ConnectionError, TimeoutError):
            print(_t("cli.daemon.stop_connect_err"))
            sys.exit(1)

        # The stop command only sets the shutdown event.  daemon.json is
        # removed during cleanup, before the process has necessarily exited
        # and released the Web port.  Wait for the actual PID too, not just
        # for the metadata file to disappear.
        exited = False
        for _ in range(_RESTART_STOP_WAIT_STEPS):
            if not _pid_exists(pid) and not is_daemon_running():
                exited = True
                break
            time.sleep(_RESTART_STOP_POLL_S)

        if not exited:
            # The old daemon already acknowledged our 'stop' command above, so
            # we know PID belongs to the shutting-down NoteManager daemon.
            # Force-terminate as a last resort so upgrades/restarts never stall.
            print(_t("cli.daemon.stop_force_kill", pid=pid))
            if terminate_process(pid) and not _pid_exists(pid):
                _remove_daemon_info()
            else:
                print(_t("cli.daemon.stop_timeout_err"))
                sys.exit(1)
    else:
        print(_t("cli.daemon.not_running_starting"))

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
        return _t("cli.age.sec", n=delta)
    if delta < 3600:
        return _t("cli.age.min", n=delta // 60)
    return _t("cli.age.hour", n=delta // 3600)


def _print_web_clients_hint(clients, directories=None) -> None:
    """列出当前在线窗口。"""
    clients = list(clients or [])
    if not clients:
        print(_t("cli.win.none_open"))
        return

    def label_of(c):
        project = c.get("project")
        if isinstance(project, int):
            if directories and 0 <= project < len(directories):
                return f"[{project}] {Path(directories[project]).name}"
            return f"[{project}]"
        if str(c.get("path") or "").startswith("/temp/"):
            return _t("cli.win.label_temp")
        return _t("cli.win.label_console")

    print(_t("cli.win.online_header"))
    default_mark = _t("cli.win.default_mark")
    blank_mark = " " * (6 if default_mark == "[默认]" else len(default_mark))
    for c in clients:
        mark = default_mark if c.get("is_main") else blank_mark
        print(
            f"    {mark} {c.get('id')}  {label_of(c)}  {c.get('path')}  "
            f"{_format_age(c.get('last_active'))}"
        )


def cmd_status(args):
    pid = is_daemon_running()
    if not pid:
        print(_t("cli.status.version", version=__version__))
        print(_t("cli.daemon.not_running"))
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
            print(_t("cli.err.prefix", err=resp.get("error")))
            return
        data = resp["data"]
        if getattr(args, "json", False):
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return
        daemon_version = data.get("version") or _t("cli.status.unknown")
        print(_t("cli.status.version", version=daemon_version))
        if daemon_version != __version__:
            print(_t("cli.status.cli_version_mismatch", version=__version__))
        print(f"Daemon PID: {data['pid']}")
        if data.get("transport") == "unix":
            print(_t("cli.status.listen_unix", socket_path=data.get("socket_path")))
        else:
            print(_t("cli.status.listen_tcp", port=data["port"]))
        print(f"Web UI: http://localhost:{data['web_port']}")
        print(_t("cli.status.dir_count", count=data["directory_count"]))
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
                    _t(
                        "cli.status.dir_stats",
                        idx=i,
                        name=name,
                        marker=marker,
                        files=files,
                        refs=ref_lbl,
                        dtags=dtags,
                        indices=index_count,
                        last=str(last)[:19],
                    )
                )
        if default:
            print(_t("cli.status.default_legend"))

        stale = data.get("stale_projects") or []
        if stale:
            print(_t("cli.status.stale_header"))
            for item in stale:
                if isinstance(item, dict):
                    path = item.get("directory", "")
                    reason = item.get("reason", "")
                    print(_t("cli.stale.item_reason", name=Path(path).name, path=path, reason=reason))
                else:
                    print(f"  - {item}")
            print(_t("cli.status.stale_hint"))
            print(_t("cli.stale.run_rebuild_proj"))

        clients = data.get("clients") or []
        main = data.get("main_client")
        main_connected = data.get("main_connected")
        if main and main_connected:
            suffix = _t("cli.status.win_main_ok", main=main)
        elif main:
            suffix = _t("cli.status.win_main_reconnecting", main=main)
        else:
            suffix = ""
        max_windows = data.get("max_windows")
        if isinstance(max_windows, int) and max_windows > 0:
            suffix += _t("cli.status.win_counted", count=data.get("window_count", 0), limit=max_windows)
        elif isinstance(max_windows, int):
            suffix += _t("cli.status.win_unlimited")
        print(_t("cli.status.win_line", count=len(clients), suffix=suffix))
        _print_web_clients_hint(clients, data.get("directories"))
        if main and not main_connected:
            print(_t("cli.status.win_reconnect_hint"))
        if isinstance(max_windows, int) and max_windows > 0 and data.get("window_count", 0) >= max_windows:
            print(_t("cli.status.win_limit_hint", limit=max_windows))

        if data.get("config_pending_error"):
            print(_t("cli.status.cfg_parse_err", err=data.get("config_pending_error")))
        elif data.get("config_pending"):
            from notemanager import config_store
            fields = [
                config_store.key_label(f)
                for f in (data.get("config_pending_fields") or [])
            ]
            print(_t("cli.status.cfg_pending", fields=_list_sep().join(fields)))
    except ConnectionError:
        print(_t("cli.daemon.connect_pid_failed"))


def cmd_add(args):
    directory = str(Path(args.directory).resolve())
    if not Path(directory).is_dir():
        print(_t("cli.add.dir_not_found", directory=directory))
        sys.exit(1)
    requested_port = args.port or None
    requested_web_port = args.web_port or None
    if not _ensure_daemon(requested_port, requested_web_port):
        print(_t("cli.daemon.start_failed"))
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
            err_str = str(resp.get("error", ""))
            if "未知命令" in err_str or "Unknown command" in err_str:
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
                print(_t("cli.err.prefix", err=legacy.get("error")))
                return
            print(_t("cli.err.prefix", err=resp.get("error")))
            return

        job_id = resp.get("job_id")
        if job_id is None:
            print(_t("cli.add.no_job_id"))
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
                print(_t("cli.err.prefix", err=st.get("error")))
                sys.exit(1)

            new_lines = st.get("new_lines") or []
            for line in new_lines:
                print(line)
            since = int(st.get("total_lines", since))

            if st.get("done"):
                if st.get("success"):
                    msg = st.get("message") or _t("cli.add.done_fallback", directory=directory)
                    print(msg)
                    web_port = get_daemon_web_port()
                    if web_port:
                        print(f"Web UI: http://localhost:{web_port}")
                    return
                print(_t("cli.err.prefix", err=st.get("error") or _t("cli.add.failed_fallback")))
                sys.exit(1)

            time.sleep(0.2)
    except ConnectionError:
        print(_t("cli.daemon.connect_failed"))


def cmd_reload(args):
    """nmr reload：重读 config.json 并按配置模型套用（即时键生效、目录对账、启动参数提示重启）。"""
    if not is_daemon_running():
        print(_t("cli.daemon.not_running"))
        sys.exit(1)
    try:
        resp = send_command({"cmd": "reload"}, port=_get_daemon_port(), timeout=30,
                            socket_path=_get_daemon_socket_path())
    except ConnectionError:
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        sys.exit(1)
    applied = resp.get("applied") or []
    pending = resp.get("pending") or []
    sep = _list_sep()
    print(_t("cli.reload.done"))
    if applied:
        print(_t("cli.reload.applied", fields=sep.join(applied)))
    for n in resp.get("notes") or []:
        print("  " + n)
    if pending:
        print(_t("cli.reload.pending", fields=sep.join(pending)))
    if not applied and not pending:
        print(_t("cli.reload.no_changes"))
    for w in resp.get("warnings") or []:
        print(_t("cli.hint.prefix", msg=w))


def cmd_remove(args):
    directory = str(Path(args.directory).resolve())
    pid = is_daemon_running()
    if not pid:
        print(_t("cli.daemon.not_running"))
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
            print(_t("cli.err.prefix", err=resp.get("error")))
    except ConnectionError:
        print(_t("cli.daemon.connect_failed"))


def cmd_list(args):
    pid = is_daemon_running()
    if not pid:
        print(_t("cli.daemon.not_running"))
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
            print(_t("cli.err.prefix", err=resp.get("error")))
            return
        data = resp["data"]
        if data["count"] == 0:
            print(_t("cli.list.empty"))
            return
        default = data.get("default_project")
        print(_t("cli.list.header", count=data["count"]))
        for i, d in enumerate(data["directories"]):
            marker = " *" if d == default else ""
            print(f"  [{i}] {Path(d).name}{marker} ({d})")
        if default:
            print(_t("cli.status.default_legend"))
        web_port = get_daemon_web_port()
        if web_port:
            print(f"\nWeb UI: http://localhost:{web_port}")
    except ConnectionError:
        print(_t("cli.daemon.connect_failed"))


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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        sys.exit(1)
    dirs = resp["data"]["directories"]
    if not dirs:
        print(_t("cli.proj.none_watched"))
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
        print(_t("cli.proj.not_found", project=project))
        print(_t("cli.proj.available"))
        for i, d in enumerate(dirs):
            print(f"  [{i}] {Path(d).name}")
        sys.exit(1)

    # Use default project if set
    default = resp["data"].get("default_project")
    if default and default in dirs:
        return dirs.index(default)
    return 0


def cmd_search(args):
    """Run search via nmrd and display results in CLI, WebUI, or both."""
    only_cli = bool(getattr(args, "cli", False))
    only_web = bool(getattr(args, "web", False))
    if only_cli and (getattr(args, "target", None) or getattr(args, "new", None) is not None):
        print(_t("cli.search.err.cli_with_window"))
        sys.exit(2)
    ui_mode = "cli" if only_cli else ("web" if only_web else "both")

    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
        sys.exit(1)

    port = _get_daemon_port()
    sock = _get_daemon_socket_path()
    proj_arg = _resolve_project(args) if getattr(args, "project", None) else None
    payload: dict = {
        "cmd": "search",
        "query": args.query,
        "project": proj_arg,
        "ui_mode": ui_mode,
    }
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
            timeout=15,
            socket_path=sock,
        )
    except ConnectionError:
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)

    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)

    if ui_mode != "cli":
        if resp.get("new_client_id"):
            web_port = resp.get("web_port") or get_daemon_web_port() or DEFAULT_WEB_PORT
            url = resp.get("new_url") or resp.get("url")
            full_url = f"http://localhost:{web_port}{url}"
            webbrowser.open_new_tab(full_url)
            print(_t("cli.win.opened_new", url=full_url))
            print(_t("cli.win.new_id_hint", cid=resp["new_client_id"]))
        elif resp.get("message"):
            print(resp.get("message", ""))

    if ui_mode == "web":
        if not resp.get("new_client_id") and not resp.get("delivered") and not resp.get("reused"):
            sys.exit(1)
        return

    if "project_dir" in resp and "results" in resp:
        project_dir = Path(resp["project_dir"])
        if not resp.get("index_available", True):
            fallback_idx = resp.get("index_path") or (
                project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
            )
            print(_t("cli.search.index_missing", path=fallback_idx))
            return
        results = resp.get("results") or []
    else:
        try:
            list_resp = send_command(
                {"cmd": "list"},
                port=port,
                timeout=3,
                socket_path=sock,
            )
        except ConnectionError:
            print(_t("cli.search.list_err"))
            sys.exit(1)
        if not list_resp.get("ok"):
            print(_t("cli.err.prefix", err=list_resp.get("error")))
            sys.exit(1)
        dirs = list_resp["data"]["directories"]
        resolved_idx = proj_arg if isinstance(proj_arg, int) else 0
        project_dir = Path(dirs[resolved_idx])
        typ, _ = parse_search_query(args.query)
        if typ != "grep":
            index_db_file = project_dir / ".NoteManager" / "index.db"
            index_file = project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
            if not index_db_file.is_file() and not index_file.is_file():
                print(_t("cli.search.index_missing", path=index_file))
                return
        results = search_project_entries(project_dir, args.query, limit=200)

    search_rex = _compile_search_regex(args.query)
    use_color = _stdout_supports_color()

    for item in results:
        if item.get("type") == "dir":
            dir_path = _resolve_dir_from_result(project_dir, item)
            if dir_path is not None:
                print(f"{dir_path.resolve()}: {item.get('text', '')}")
            continue
        source_rel = item.get("source_path")
        src = (project_dir / source_rel) if source_rel else _resolve_source_from_result(project_dir, item.get("path", ""))
        if src is None or not src.is_file():
            src = _resolve_source_from_result(project_dir, item.get("path", ""))
        if src is None:
            continue
        full = str(src.resolve())
        line_start = item.get("line_start")
        raw_text = (
            item.get("snippet", "")
            if item.get("type") in ("grep", "dgrep") and line_start
            else (item.get("text", "") or item.get("snippet", "") or "")
        )
        body = _format_search_result_text(
            raw_text,
            search_rex,
            max_len=80,
            use_color=use_color,
        )
        if line_start:
            print(f"{full}:{line_start}: {body}")
        else:
            print(f"{full}: {body}")

    if ui_mode == "both" and not getattr(args, "target", None) and not resp.get("new_client_id") \
            and not resp.get("delivered") and not resp.get("reused"):
        print(_t("cli.search.terminal_only_hint"))

def cmd_default(args):
    """Set or show the default project (nmr set-default-project)."""
    pid = is_daemon_running()
    if not pid:
        print(_t("cli.daemon.not_running"))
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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)

    if resp.get("ok"):
        print(resp["message"])
    else:
        print(_t("cli.err.prefix", err=resp.get("error")))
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
    candidates_base = [base_rel]
    if base_rel == "index-note":
        candidates_base.append("index")
    for cand_base in candidates_base:
        for ext in (".rst", ".md", ".txt"):
            candidate = project_dir / (cand_base + ext)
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
        print(_t("cli.daemon.start_failed"))
        sys.exit(1)

    project_dir = Path(_resolve_project_dir(args))
    typ, _ = parse_search_query(args.query)
    if typ != "grep":
        index_db_file = project_dir / ".NoteManager" / "index.db"
        index_file = project_dir / ".NoteManager" / "html" / "_index" / "search_index.json"
        if not index_db_file.is_file() and not index_file.is_file():
            print(_t("cli.searche.index_missing", path=index_file))
            sys.exit(1)
    results = search_project_entries(project_dir, args.query, limit=500)

    if not results:
        print(_t("cli.searche.no_results"))
        return

    print(_t("cli.searche.found_header", count=len(results)))
    shown = results[:30]
    for i, item in enumerate(shown, start=1):
        print(f"[{i}] {item.get('title', '')} ({item.get('type', '')})")
        print(f"    {item.get('path', '')}")

    sel = input(_t("cli.searche.prompt")).strip().lower()
    if not sel or sel == "0":
        return
    m = re.match(r"^(\d+)$", sel)
    if not m:
        print(_t("cli.searche.invalid_input"))
        return
    idx = int(m.group(1)) - 1
    if idx < 0 or idx >= len(shown):
        print(_t("cli.searche.out_of_range"))
        return

    chosen = shown[idx]
    if chosen.get("type") == "dir":
        dir_path = _resolve_dir_from_result(project_dir, chosen)
        print(_t("cli.searche.dir_result", path=dir_path.resolve() if dir_path is not None else chosen.get("path", "")))
        return
    target = _resolve_source_from_result(project_dir, chosen.get("path", ""))
    if target is None:
        print(_t("cli.searche.no_source_map"))
        return

    editor = os.environ.get("EDITOR")
    if not editor:
        print(_t("cli.searche.no_editor_env"))
        sys.exit(1)
    try:
        editor_parts = _parse_editor_command(editor)
    except ValueError as e:
        print(_t("cli.searche.editor_parse_err", err=e))
        sys.exit(1)
    if not editor_parts:
        print(_t("cli.searche.editor_empty"))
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
        print(_t("cli.searche.editor_not_found", exe=exe))
        if os.name == "nt":
            print(_t("cli.searche.vscode_win_hint"))
        sys.exit(1)


def cmd_rebuild(args):
    """重建监控工程（默认分级：只重做变化的文件），阻塞至完成并打印进度。"""
    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        sys.exit(1)
    job_id = resp.get("job_id")
    if job_id is None:
        print(_t("cli.rebuild.no_job_id"))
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
            print(_t("cli.rebuild.poll_disconnected"))
            sys.exit(1)
        if not pr.get("ok"):
            print(_t("cli.err.prefix", err=pr.get("error")))
            sys.exit(1)
        for line in pr.get("new_lines") or []:
            print(line, flush=True)
        since = pr.get("total_lines", since)
        if pr.get("done"):
            if pr.get("success") is not True:
                err = pr.get("error") or _t("cli.rebuild.failed_fallback")
                print(_t("cli.err.prefix", err=err), file=sys.stderr)
                sys.exit(1)
            print(_t("cli.rebuild.all_done"), flush=True)
            break
        time.sleep(0.15)


def cmd_export(args):
    """导出手机用 .html.zip（独立渲染树，不打包 .NoteManager/html）。"""
    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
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
        print(_t("cli.err.prefix", err=e))
        sys.exit(1)
    print(path)


def cmd_convert(args):
    """把一篇笔记转成 md 或 rst（图片随 zip 打包）。设计见 docs/单篇笔记格式转换设计.md。

    不依赖 daemon：工程索引用来解析跨笔记链接，按配置的工程目录找笔记所属工程。
    """
    note = Path(args.note).expanduser().resolve()
    if not note.is_file():
        print(_t("cli.convert.note_missing", note=note))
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
        print(_t("cli.err.prefix", err=e))
        sys.exit(1)
    report = result.report_text()
    if report:
        print(report)
        print()
    kind = _t("cli.convert.kind_dir") if args.dir else "zip"
    print(_t("cli.convert.done", note=note, output=result.output, kind=kind))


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
    print(_t("cli.convert.proj_not_found", spec=spec))
    sys.exit(1)


def cmd_view(args):
    """Open a source file in the main (or specified) browser page."""
    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)

    web_port = resp.get("web_port") or get_daemon_web_port() or DEFAULT_WEB_PORT
    if resp.get("new_client_id"):
        url = resp.get("new_url") or resp.get("url")
        full_url = f"http://localhost:{web_port}{url}"
        webbrowser.open_new_tab(full_url)
        print(_t("cli.win.opened_new", url=full_url))
        print(_t("cli.win.new_id_hint", cid=resp["new_client_id"]))
        return

    if resp.get("delivered") or resp.get("reused"):
        print(resp.get("message", _t("cli.win.sent_view")))
        return

    if getattr(args, "target", None):
        print(resp.get("message", _t("cli.win.target_unavailable", target=args.target)))
        _print_web_clients_hint(resp.get("clients"), directories=None)
        return

    # 走到这里只会是旧版 daemon 的响应（新版在 daemon 里就已决定 new_url / 复用）：按原样打开。
    url = resp.get("url")
    if url:
        full_url = f"http://localhost:{web_port}{url}"
        webbrowser.open_new_tab(full_url)
        print(_t("cli.win.opened_browser", url=full_url))
        if resp.get("message"):
            print(resp.get("message"))
    else:
        print(resp.get("message", _t("cli.win.none_available")))


def cmd_temp(args):
    """List or clean temporary-page records through the daemon."""
    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
        sys.exit(1)
    op = getattr(args, "temp_op", None) or "list"
    payload = {"cmd": "temp", "op": op}
    if op == "delete":
        pattern = str(getattr(args, "pattern", "") or "")
        if not pattern:
            print(_t("cli.temp.delete_need_pattern"))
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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        sys.exit(1)
    if op == "list":
        items = resp.get("items") or []
        if not items:
            print(_t("cli.temp.empty"))
            return
        print(_t("cli.temp.header", count=len(items)))
        for item in items:
            flags = []
            if item.get("open"):
                flags.append(_t("cli.temp.flag_open"))
            if not item.get("source_exists"):
                flags.append(_t("cli.temp.flag_missing"))
            suffix = " [" + " / ".join(flags) + "]" if flags else ""
            print(f"  {item.get('key')}  {item.get('title')}{suffix}")
            print(_t("cli.temp.source_line", path=item.get("source_path")))
        return
    deleted = resp.get("deleted") or []
    skipped = resp.get("skipped_open") or []
    message = _t("cli.temp.deleted_count", count=len(deleted))
    if skipped:
        message += _t("cli.temp.skipped_open", count=len(skipped))
    print(message)


def cmd_main(args):
    """Show or change the default window used by view/search (nmr set-default-window)."""
    if not is_daemon_running():
        print(_t("cli.daemon.not_running"))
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
        print(_t("cli.daemon.connect_failed"))
        sys.exit(1)
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        _print_web_clients_hint(resp.get("clients"))
        sys.exit(1)
    print(resp.get("message", ""))
    if not args.client:
        _print_web_clients_hint(resp.get("clients"))
        if resp.get("main_client") and not resp.get("main_connected"):
            print(_t("cli.win.main_grace_hint"))


def _cmd_diag_import(target: Path, args=None) -> None:
    """quickfix 清单 → 注册为临时列表（daemon 内存，不碰任何工程），再像 nmr view 一样
    打开第一条可解析记录的目标笔记，URL 带 qf=adhoc:<id>（见 docs/quickfix-diagnostics.md）。"""
    if not _ensure_daemon():
        print(_t("cli.daemon.start_failed"))
        sys.exit(1)
    text = target.read_text(encoding="utf-8") if target.is_file() else ""
    port, sock = _get_daemon_port(), _get_daemon_socket_path()

    def call(payload):
        try:
            return send_command(payload, port=port, timeout=8, socket_path=sock)
        except ConnectionError:
            print(_t("cli.daemon.connect_failed"))
            sys.exit(1)

    if getattr(args, "list_lists", False):
        resp = call({"cmd": "quickfix", "op": "list"})
        for item in resp.get("lists") or []:
            print(_t("cli.diag.list_item", id=item["id"], count=item["count"], created=item["created"]))
        if not resp.get("lists"):
            print(_t("cli.diag.no_lists"))
        return
    drop = getattr(args, "drop", None)
    if drop:
        resp = call({"cmd": "quickfix", "op": "drop", "id": drop})
        print(_t("cli.diag.dropped") if resp.get("ok") else _t("cli.err.prefix", err=resp.get("error")))
        return

    from notemanager.review import parse_quickfix
    records = parse_quickfix(text)
    resp = call({"cmd": "quickfix", "op": "register", "text": text, "base": str(Path.cwd())})
    if not resp.get("ok"):
        print(_t("cli.err.prefix", err=resp.get("error")))
        sys.exit(1)
    qid = resp["id"]
    n = {"error": 0, "warn": 0, "info": 0}
    for r in records:
        n[r.level] = n.get(r.level, 0) + 1
    print(_t("cli.diag.registered", qid=qid, total=len(records), err=n["error"], warn=n["warn"], info=n["info"]))
    unmatched = resp.get("unmatched") or []
    if resp.get("relocated"):
        print(_t("cli.diag.relocated", count=resp["relocated"]))
    if unmatched:
        print(_t("cli.diag.unmatched", count=len(unmatched)))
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
    sep_comma = ", " if i18n.get_language() == "en" else "，"
    print(_t("cli.diag.targets", kinds=sep_comma.join(f"{k} {v}" for k, v in kinds.items()), total=len(paths)))
    if getattr(args, "no_open", False):
        return
    first = next((r for r in records if r.level in ("error", "warn") and targets.get(r.path, {}).get("url")), None) or \
        next((r for r in records if targets.get(r.path, {}).get("url")), None)
    if not first:
        print(_t("cli.diag.no_openable"))
        return
    tg = targets[first.path]
    query = f"qf=adhoc:{qid}&nm_path={first.path}" + (f"&nm_line={first.line}" if first.line else "")
    resp = call({"cmd": "view", "file": tg.get("abs") or first.path, "query": query})
    if resp.get("ok"):
        print(_t("cli.diag.opened_webui", path=first.path))
    else:
        print(_t("cli.diag.open_failed", err=resp.get("error")))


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
        print(_t("cli.diag.need_file"))
        sys.exit(1)
    target = Path(args.file).expanduser().resolve()
    if not target.exists():
        print(_t("cli.diag.file_missing", path=args.file))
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
            print(_t("cli.diag.no_records", rel=rel))
            sys.exit(0)
        lines = diag_file.read_text(encoding="utf-8").splitlines()
        if args.level != "all":
            lines = [ln for ln in lines if f": {args.level}: " in ln]
        if lines:
            print("\n".join(lines))
        print(_t("cli.diag.record_count", count=len(lines), path=diag_file))
        return
    print(_t("cli.diag.not_in_watched", path=args.file))
    sys.exit(1)


def cmd_check(args):
    """Check a Markdown/RST file for renderer-visible issues and exit nonzero on problems."""
    fmt = args.format.lower()
    scope = args.only.lower()
    if scope not in CHECK_SCOPES:
        print(_t("cli.check.bad_scope", scope=scope))
        sys.exit(1)

    if args.stdin:
        if args.file:
            print(_t("cli.check.stdin_with_file"))
            sys.exit(1)
        if fmt == "auto":
            print(_t("cli.check.stdin_need_fmt"))
            sys.exit(1)
        if fmt not in INPUT_FORMATS:
            print(_t("cli.check.bad_fmt", fmt=fmt))
            sys.exit(1)
        content = sys.stdin.read()
        from notemanager.checker import check_text

        diags = check_text(content, input_format=fmt, source_name="<stdin>", scope=scope)
        source_label = "<stdin>"
    else:
        if not args.file:
            print(_t("cli.check.need_input"))
            sys.exit(1)
        path = Path(args.file).expanduser()
        if not path.exists():
            print(_t("cli.diag.file_missing", path=path))
            sys.exit(1)
        if fmt not in {"auto", *INPUT_FORMATS}:
            print(_t("cli.check.bad_fmt", fmt=fmt))
            sys.exit(1)
        diags = check_file_with_options(path, input_format=fmt, scope=scope)
        source_label = str(path)

    if not diags:
        print(_t("cli.check.ok", source=source_label))
        return

    for diag in diags:
        print(diag.format())
    sys.exit(1)


def build_parser(lang: str | None = None) -> argparse.ArgumentParser:
    """命令行解析器（单独成函数，测试用它核对 SKILL.md / 帮助文档里写的命令都存在）。"""
    def h(key: str) -> str:
        return _t(key, lang=lang)

    parser = argparse.ArgumentParser(
        prog="notemanager",
        description=h("cli.app.description"),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"NoteManager {__version__}",
        help=h("cli.opt.version.help"),
    )
    parser.add_argument(
        "--lang",
        choices=["zh", "en"],
        default=None,
        help=h("cli.opt.lang.help"),
    )
    subparsers = parser.add_subparsers(dest="command", help=h("cli.subcommands.help"))

    start_p = subparsers.add_parser("start", help=h("cli.help.start"))
    start_p.add_argument("--port", type=int, default=0,
                         help=h("cli.help.start.port"))
    start_p.add_argument("--web-port", type=int, default=0,
                         help=h("cli.help.start.web_port"))
    start_p.add_argument("--restart", "-r", action="store_true",
                         help=h("cli.help.start.restart"))
    subparsers.add_parser("stop", help=h("cli.help.stop"))
    subparsers.add_parser("launch", help=h("cli.help.launch"))
    desktop_p = subparsers.add_parser(
        "desktop",
        help=h("cli.help.desktop"),
    )
    desktop_sub = desktop_p.add_subparsers(dest="desktop_action")

    desktop_install_p = desktop_sub.add_parser(
        "install", help=h("cli.help.desktop.install")
    )
    desktop_install_p.add_argument(
        "--features",
        default="all",
        metavar="LIST",
        help=h("cli.help.desktop.install_features"),
    )
    desktop_install_p.add_argument("--dry-run", action="store_true", help=h("cli.help.dry_run"))
    desktop_install_p.add_argument("--force", action="store_true", help=h("cli.help.desktop.force_install"))

    desktop_uninstall_p = desktop_sub.add_parser(
        "uninstall", help=h("cli.help.desktop.uninstall")
    )
    desktop_uninstall_p.add_argument(
        "--features",
        default="all",
        metavar="LIST",
        help=h("cli.help.desktop.uninstall_features"),
    )
    desktop_uninstall_p.add_argument("--dry-run", action="store_true", help=h("cli.help.dry_run"))
    desktop_uninstall_p.add_argument("--yes", "-y", action="store_true", help=h("cli.help.desktop.yes"))
    desktop_uninstall_p.add_argument("--force", action="store_true", help=h("cli.help.desktop.force_uninstall"))

    desktop_status_p = desktop_sub.add_parser("status", help=h("cli.help.desktop.status"))
    desktop_status_p.add_argument("--json", action="store_true", help=h("cli.help.json"))

    desktop_icon_p = desktop_sub.add_parser("icon", help=h("cli.help.desktop.icon"))
    desktop_icon_p.add_argument(
        "--output", "-o", default="notemanager.ico", help=h("cli.help.desktop.icon_output")
    )

    skill_p = subparsers.add_parser(
        "skill",
        help=h("cli.help.skill"),
    )
    skill_sub = skill_p.add_subparsers(dest="skill_action")
    skill_install_p = skill_sub.add_parser("install", help=h("cli.help.skill.install"))
    skill_install_p.add_argument("--project", action="store_true",
                                 help=h("cli.help.skill.project"))
    skill_install_p.add_argument("--dir", metavar="DIR", help=h("cli.help.skill.dir"))
    skill_install_p.add_argument("--dry-run", action="store_true", help=h("cli.help.dry_run"))
    skill_install_p.add_argument("--quiet", "-q", action="store_true", help=h("cli.help.skill.quiet"))
    skill_uninstall_p = skill_sub.add_parser("uninstall", help=h("cli.help.skill.uninstall"))
    skill_uninstall_p.add_argument("--dir", metavar="DIR", help=h("cli.help.skill.uninstall_dir"))
    skill_uninstall_p.add_argument("--dry-run", action="store_true", help=h("cli.help.dry_run"))
    skill_status_p = skill_sub.add_parser("status", help=h("cli.help.skill.status"))
    skill_status_p.add_argument("--json", action="store_true", help=h("cli.help.json"))

    status_p = subparsers.add_parser("status", help=h("cli.help.status"))
    status_p.add_argument("--json", action="store_true", help=h("cli.help.status.json"))

    add_p = subparsers.add_parser("add", help=h("cli.help.add"))
    add_p.add_argument("directory", help=h("cli.help.add.dir"))
    add_p.add_argument("--port", type=int, default=0, help=h("cli.help.add.port"))
    add_p.add_argument("--web-port", type=int, default=0, help=h("cli.help.add.web_port"))

    subparsers.add_parser("reload", help=h("cli.help.reload"))

    rm_p = subparsers.add_parser("remove", help=h("cli.help.remove"))
    rm_p.add_argument("directory", help=h("cli.help.remove.dir"))

    subparsers.add_parser("list", help=h("cli.help.list"))

    rebuild_p = subparsers.add_parser(
        "rebuild",
        help=h("cli.help.rebuild"),
    )
    rebuild_p.add_argument(
        "--project",
        "-p",
        help=h("cli.help.rebuild.project"),
    )
    rebuild_p.add_argument(
        "--full", action="store_true",
        help=h("cli.help.rebuild.full"),
    )

    export_p = subparsers.add_parser(
        "export",
        help=h("cli.help.export"),
    )
    export_p.add_argument(
        "--project",
        "-p",
        help=h("cli.help.export.project"),
    )
    export_p.add_argument(
        "--output",
        "-o",
        dest="output",
        help=h("cli.help.export.output"),
    )

    convert_p = subparsers.add_parser(
        "convert",
        help=h("cli.help.convert"),
    )
    convert_p.add_argument("note", help=h("cli.help.convert.note"))
    convert_p.add_argument("--to", required=True, choices=["md", "rst"], help=h("cli.help.convert.to"))
    convert_p.add_argument(
        "--output", "-o", dest="output",
        help=h("cli.help.convert.output"),
    )
    convert_p.add_argument("--dir", action="store_true", help=h("cli.help.convert.dir"))
    convert_p.add_argument(
        "--links", choices=["foot", "inline"], default="foot",
        help=h("cli.help.convert.links"),
    )
    convert_p.add_argument("--keep-docinfo", action="store_true", help=h("cli.help.convert.keep_docinfo"))
    convert_p.add_argument(
        "--static-images", dest="static_images", default="auto",
        choices=["auto", "png", "svg", "off"],
        help=h("cli.help.convert.static_images"),
    )
    convert_p.add_argument(
        "--downloads", action="store_true",
        help=h("cli.help.convert.downloads"),
    )
    convert_p.add_argument(
        "--project", "-p",
        help=h("cli.help.convert.project"),
    )

    search_p = subparsers.add_parser("search", help=h("cli.help.search"))
    search_p.add_argument(
        "query",
        help=h("cli.help.search.query"),
    )
    search_p.add_argument("--project", "-p", help=h("cli.help.project_opt"))
    search_ui = search_p.add_mutually_exclusive_group()
    search_ui.add_argument(
        "--cli", "-c",
        action="store_true",
        help=h("cli.help.search.cli"),
    )
    search_ui.add_argument(
        "--web", "-w",
        action="store_true",
        help=h("cli.help.search.web"),
    )
    search_target = search_p.add_mutually_exclusive_group()
    search_target.add_argument("--id", dest="target", help=h("cli.help.win_id"))
    search_target.add_argument(
        "--new", nargs="?", const="", default=None, metavar="ID",
        help=h("cli.help.search.new"),
    )
    searche_p = subparsers.add_parser("searche", help=h("cli.help.searche"))
    searche_p.add_argument(
        "query",
        help=h("cli.help.searche.query"),
    )
    searche_p.add_argument("--project", "-p", help=h("cli.help.project_opt"))
    view_p = subparsers.add_parser("view", help=h("cli.help.view"))
    view_p.add_argument("file", help=h("cli.help.view.file"))
    view_p.add_argument(
        "--temp",
        action="store_true",
        help=h("cli.help.view.temp"),
    )
    view_target = view_p.add_mutually_exclusive_group()
    view_target.add_argument("--id", dest="target", help=h("cli.help.win_id"))
    view_target.add_argument(
        "--new", nargs="?", const="", default=None, metavar="ID",
        help=h("cli.help.view.new"),
    )

    check_p = subparsers.add_parser("check", help=h("cli.help.check"))
    check_p.add_argument("file", nargs="?", help=h("cli.help.check.file"))
    check_p.add_argument("--stdin", action="store_true", help=h("cli.help.check.stdin"))
    check_p.add_argument(
        "--format",
        default="auto",
        choices=["auto", "md", "rst", "mermaid", "math"],
        help=h("cli.help.check.format"),
    )
    check_p.add_argument(
        "--only",
        default="all",
        choices=["all", "math", "mermaid"],
        help=h("cli.help.check.only"),
    )

    diag_p = subparsers.add_parser("diag", help=h("cli.help.diag"))
    diag_p.add_argument("file", nargs="?", default="",
                        help=h("cli.help.diag.file"))
    diag_p.add_argument("--list", dest="list_lists", action="store_true", help=h("cli.help.diag.list"))
    diag_p.add_argument("--drop", metavar="ID", help=h("cli.help.diag.drop"))
    diag_p.add_argument("--level", default="all", choices=["all", "error", "warn", "info"],
                        help=h("cli.help.diag.level"))
    diag_p.add_argument("--no-open", action="store_true", help=h("cli.help.diag.no_open"))
    temp_p = subparsers.add_parser("temp", help=h("cli.help.temp"))
    temp_sub = temp_p.add_subparsers(dest="temp_op")
    temp_sub.add_parser("list", help=h("cli.help.temp.list"))
    temp_sub.add_parser("clean", help=h("cli.help.temp.clean"))
    temp_sub.add_parser("clear", help=h("cli.help.temp.clear"))
    temp_del = temp_sub.add_parser("delete", help=h("cli.help.temp.delete"))
    temp_del.add_argument("pattern", help=h("cli.help.temp.pattern"))
    # 名字直接说出动作与对象（docs/窗口管理设计.md §2.5）；旧名 default / main 由 main() 在
    # argparse 之前改名，照常可用但不出现在 --help 里。
    default_p = subparsers.add_parser(
        "set-default-project", help=h("cli.help.set_default_project"))
    default_p.add_argument("project", nargs="?", default="",
                           help=h("cli.help.set_default_project.arg"))
    main_p = subparsers.add_parser(
        "set-default-window",
        help=h("cli.help.set_default_window"))
    main_p.add_argument("client", nargs="?", default="",
                        help=h("cli.help.set_default_window.arg"))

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


def _extract_cli_lang_override(argv: list[str]) -> str | None:
    """Pre-scan argv for `--lang <zh|en>` or `--lang=<zh|en>` before building argparse help."""
    for idx, tok in enumerate(argv):
        if tok == "--":
            break
        if tok == "--lang" and idx + 1 < len(argv):
            mode = i18n.normalize_lang_mode(argv[idx + 1])
            if mode in i18n.SUPPORTED_LANGS:
                return mode
        elif tok.startswith("--lang="):
            mode = i18n.normalize_lang_mode(tok.split("=", 1)[1])
            if mode in i18n.SUPPORTED_LANGS:
                return mode
    return None


def _format_aliases_epilog(aliases, *, lang: str | None = None) -> str:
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
    lines = [_t("cli.epilog.aliases_title", lang=lang)]
    for name, val in rows:
        lines.append(f"  {name.ljust(width)} {val}")
    return "\n".join(lines)


def main(argv: list[str] | None = None):
    if argv is None:
        argv = sys.argv[1:]
    argv = list(argv)
    cfg, cfg_err = _load_config_with_error()
    i18n.set_configured_language(cfg.get("language") if isinstance(cfg, dict) else None)
    cli_lang = _extract_cli_lang_override(argv)
    if cli_lang is not None:
        i18n.set_default_language(cli_lang)
    try:
        active_lang = cli_lang or i18n.get_language()
        parser = build_parser(lang=active_lang)
        aliases = extract_aliases(cfg)
        epilog = _format_aliases_epilog(aliases, lang=active_lang)
        if epilog:
            parser.formatter_class = argparse.RawDescriptionHelpFormatter
            parser.epilog = epilog
        # Expand alias on the first positional subcommand (even when preceded by --lang zh/en)
        cmd_idx = 0
        while cmd_idx < len(argv):
            if argv[cmd_idx] == "--lang" and cmd_idx + 1 < len(argv):
                cmd_idx += 2
                continue
            if argv[cmd_idx].startswith("--lang="):
                cmd_idx += 1
                continue
            break
        if (
            cmd_idx < len(argv)
            and not argv[cmd_idx].startswith("-")
            and argv[cmd_idx] not in RESERVED_COMMANDS
            and cfg_err is not None
        ):
            print(_t("cli.warn.config_read_failed_no_alias", lang=active_lang, err=cfg_err), file=sys.stderr)
        try:
            if cmd_idx < len(argv):
                argv = argv[:cmd_idx] + expand_command_alias(argv[cmd_idx:], aliases)
        except AliasExpansionError as e:
            print(_t("cli.err.prefix", lang=active_lang, err=e), file=sys.stderr)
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
    finally:
        if cli_lang is not None:
            i18n.set_default_language(None)


if __name__ == "__main__":
    main()
