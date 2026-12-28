"""CLI start/restart: config.json is authoritative unless CLI flags override."""

from types import SimpleNamespace

from notemanager import cli


def _fake_running_sequence():
    state = {"running": 2}

    def fake_running():
        # First call (before stop) sees the daemon; the wait loop then sees it gone.
        if state["running"] > 0:
            state["running"] -= 1
            return 123
        return None

    return fake_running


class FakeDaemon:
    def __init__(self, port, web_port):
        self.port = port
        self.web_port = web_port
        self.created = {"port": port, "web_port": web_port}


def _patch_restart(monkeypatch, *, config, created, calls=None, current=(19999, 19998)):
    monkeypatch.setattr(cli, "is_daemon_running", _fake_running_sequence())
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: current[0])
    monkeypatch.setattr(cli, "get_daemon_web_port", lambda: current[1])
    monkeypatch.setattr(cli, "_load_config", lambda: config)
    monkeypatch.setattr(
        cli, "send_command",
        lambda *a, **k: (calls.append((a, k)) if calls is not None else None)
        or {"ok": True, "message": "正在停止..."},
    )
    monkeypatch.setattr(cli, "NoteManagerDaemon", lambda port, web_port: _Capture(FakeDaemon, created, port, web_port))
    monkeypatch.setattr(cli.time, "sleep", lambda _s: None)


class _Capture:
    def __init__(self, cls, created, port, web_port):
        self.inner = cls(port, web_port)
        created.update(self.inner.created)

    def run_background(self):
        return True


def test_start_restart_falls_back_to_current_ports_when_config_has_none(monkeypatch):
    calls = []
    created = {}
    _patch_restart(monkeypatch, config={}, created=created, calls=calls)

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert calls and calls[0][0][0] == {"cmd": "stop"}
    assert created == {"port": 19999, "web_port": 19998}


def test_start_restart_prefers_config_ports_over_current(monkeypatch):
    created = {}
    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert created == {"port": 18888, "web_port": 18889}


def test_start_restart_cli_flags_override_config(monkeypatch):
    created = {}
    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )

    cli.cmd_start(SimpleNamespace(restart=True, port=17777, web_port=17778))

    assert created == {"port": 17777, "web_port": 17778}


def test_start_restart_starts_when_daemon_is_not_running(monkeypatch):
    created = {}

    class Fake:
        def __init__(self, port, web_port):
            created["port"] = port
            created["web_port"] = web_port

        def run_background(self):
            return True

    monkeypatch.setattr(cli, "is_daemon_running", lambda: None)
    monkeypatch.setattr(cli, "_load_config", lambda: {})
    monkeypatch.setattr(cli, "NoteManagerDaemon", Fake)

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert created == {"port": cli.DEFAULT_PORT, "web_port": cli.DEFAULT_WEB_PORT}


def test_plain_start_uses_default_ports(monkeypatch):
    created = {}

    class Fake:
        def __init__(self, port, web_port):
            created["port"] = port
            created["web_port"] = web_port

        def run_background(self):
            return True

    monkeypatch.setattr(cli, "is_daemon_running", lambda: None)
    monkeypatch.setattr(cli, "_load_config", lambda: {})
    monkeypatch.setattr(cli, "NoteManagerDaemon", Fake)

    cli.cmd_start(SimpleNamespace(restart=False, port=0, web_port=0))

    assert created == {"port": cli.DEFAULT_PORT, "web_port": cli.DEFAULT_WEB_PORT}


def test_plain_start_uses_config_ports(monkeypatch):
    created = {}

    class Fake:
        def __init__(self, port, web_port):
            created["port"] = port
            created["web_port"] = web_port

        def run_background(self):
            return True

    monkeypatch.setattr(cli, "is_daemon_running", lambda: None)
    monkeypatch.setattr(cli, "_load_config", lambda: {"port": 18888, "web_port": 18889})
    monkeypatch.setattr(cli, "NoteManagerDaemon", Fake)

    cli.cmd_start(SimpleNamespace(restart=False, port=0, web_port=0))

    assert created == {"port": 18888, "web_port": 18889}


def test_restart_waits_for_old_pid_to_exit(monkeypatch):
    created = {}
    checks = {"count": 0}

    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )

    def fake_pid_exists(pid):
        checks["count"] += 1
        assert pid == 123
        return checks["count"] < 3

    monkeypatch.setattr(cli, "_pid_exists", fake_pid_exists)

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert checks["count"] >= 3
    assert created == {"port": 18888, "web_port": 18889}


def test_restart_accommodates_legacy_slow_windows_exit_over_10s(monkeypatch):
    """Upgrading from v0.13.0 on Windows: an old daemon stopping >10 watched projects
    serially takes ~15s (150 * 0.1s steps). New CLI waits gracefully without force-kill."""
    created = {}
    checks = {"count": 0}
    terminated = []

    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )

    def slow_pid_exists(pid):
        checks["count"] += 1
        return checks["count"] < 150  # 15s > old 10s limit, within new 25s grace

    monkeypatch.setattr(cli, "_pid_exists", slow_pid_exists)
    monkeypatch.setattr(cli, "terminate_process", lambda pid: terminated.append(pid) or True)

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert checks["count"] >= 150
    assert terminated == []
    assert created == {"port": 18888, "web_port": 18889}


def test_restart_force_terminates_hung_daemon_and_starts_new_instance(monkeypatch, capsys):
    """If the old daemon acknowledged 'stop' but hangs past the grace window,
    CLI force-terminates it, cleans daemon.json, and launches the new daemon."""
    created = {}
    alive = {"value": True}
    cleaned = []

    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )
    monkeypatch.setattr(cli, "_pid_exists", lambda pid: alive["value"])

    def fake_terminate(pid):
        assert pid == 123
        alive["value"] = False
        return True

    monkeypatch.setattr(cli, "terminate_process", fake_terminate)
    monkeypatch.setattr(cli, "_remove_daemon_info", lambda: cleaned.append(True))

    cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert alive["value"] is False
    assert cleaned == [True]
    assert created == {"port": 18888, "web_port": 18889}
    out = capsys.readouterr().out
    assert "123" in out


def test_restart_aborts_if_hung_daemon_cannot_be_terminated(monkeypatch, capsys):
    import pytest

    created = {}
    _patch_restart(
        monkeypatch,
        config={"port": 18888, "web_port": 18889},
        created=created,
    )
    monkeypatch.setattr(cli, "_pid_exists", lambda pid: True)
    monkeypatch.setattr(cli, "terminate_process", lambda pid: False)

    with pytest.raises(SystemExit) as exc_info:
        cli.cmd_start(SimpleNamespace(restart=True, port=0, web_port=0))

    assert exc_info.value.code == 1
    assert created == {}


def test_daemon_shutdown_cleanup_stops_many_slow_observers_concurrently(tmp_path, monkeypatch):
    """Simulate 12 Windows watchdog observers that each block 0.35s inside stop():
    serial stop() would take >4.2s, whereas concurrent _shutdown_cleanup finishes in <1.0s."""
    import threading
    import time
    from notemanager import daemon as daemon_mod, idle_refresh, web

    nm_home = tmp_path / ".NoteManager"
    nm_home.mkdir()
    daemon_file = nm_home / "daemon.json"
    daemon_file.write_text('{"pid": 99999}', encoding="utf-8")
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", nm_home)
    monkeypatch.setattr(daemon_mod, "DAEMON_FILE", daemon_file)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", nm_home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", nm_home / "config.json.bak")

    d = daemon_mod.NoteManagerDaemon()
    stopped_count = 0
    count_lock = threading.Lock()

    class SlowWindowsObserver:
        def stop(self):
            nonlocal stopped_count
            time.sleep(0.35)
            with count_lock:
                stopped_count += 1

        def join(self, timeout=None):
            pass

    class FakeServer:
        def __init__(self):
            self.closed = False

        def shutdown(self):
            time.sleep(0.15)

        def server_close(self):
            self.closed = True

    for i in range(12):
        d._observers[f"C:/notes/proj_{i}"] = SlowWindowsObserver()
    d._tcp_server = FakeServer()
    d._web_server = FakeServer()

    closed_ws = []
    monkeypatch.setattr(web.broadcaster, "close_all", lambda: closed_ws.append(True))

    idle_fired = []
    idle_refresh.schedule(tmp_path, delay=0.5, on_complete=lambda p: idle_fired.append(p))

    t0 = time.monotonic()
    d._shutdown_cleanup(stop_timeout=3.0)
    elapsed = time.monotonic() - t0

    assert elapsed < 1.2, f"Expected concurrent observer shutdown <1.2s, took {elapsed:.2f}s"
    assert stopped_count == 12
    assert d._tcp_server.closed is True
    assert d._web_server.closed is True
    assert closed_ws == [True]
    assert not daemon_file.exists()


def test_daemon_shutdown_cleanup_bounds_pathological_hung_observer(tmp_path, monkeypatch):
    import threading
    import time
    from notemanager import daemon as daemon_mod

    nm_home = tmp_path / ".NoteManager"
    nm_home.mkdir()
    daemon_file = nm_home / "daemon.json"
    daemon_file.write_text('{"pid": 99999}', encoding="utf-8")
    monkeypatch.setattr(daemon_mod, "HOME_NM_DIR", nm_home)
    monkeypatch.setattr(daemon_mod, "DAEMON_FILE", daemon_file)
    monkeypatch.setattr(daemon_mod, "CONFIG_FILE", nm_home / "config.json")
    monkeypatch.setattr(daemon_mod, "CONFIG_BACKUP_FILE", nm_home / "config.json.bak")

    d = daemon_mod.NoteManagerDaemon()
    release = threading.Event()

    class HungObserver:
        def stop(self):
            release.wait(timeout=5.0)

        def join(self, timeout=None):
            pass

    d._observers["Z:/network_share/notes"] = HungObserver()
    t0 = time.monotonic()
    try:
        d._shutdown_cleanup(stop_timeout=0.3)
        elapsed = time.monotonic() - t0
        assert elapsed < 0.8
        assert not daemon_file.exists()
    finally:
        release.set()


def test_win64_pid_exists_and_terminate_process_handle_64bit_handles(monkeypatch):
    from notemanager import daemon as daemon_mod

    HANDLE_64 = 0x1_0000_0040  # > 32-bit signed int to verify no truncation
    closed_handles = []
    terminated_handles = []
    state = {"signaled": False, "exit_code": 259}

    class FakeKernel32:
        def OpenProcess(self, access, inherit, pid):
            assert pid == 4321
            return HANDLE_64

        def WaitForSingleObject(self, handle, ms):
            assert handle == HANDLE_64
            return 0 if state["signaled"] else 0x102  # WAIT_OBJECT_0 vs WAIT_TIMEOUT

        def GetExitCodeProcess(self, handle, code_ptr):
            assert handle == HANDLE_64
            code_ptr._obj.value = state["exit_code"]
            return 1

        def TerminateProcess(self, handle, exit_code):
            assert handle == HANDLE_64
            terminated_handles.append((handle, exit_code))
            state["signaled"] = True
            state["exit_code"] = 1
            return 1

        def CloseHandle(self, handle):
            assert handle == HANDLE_64
            closed_handles.append(handle)
            return 1

    monkeypatch.setattr(daemon_mod.os, "name", "nt", raising=False)
    monkeypatch.setattr(daemon_mod, "_win32_kernel32", lambda: FakeKernel32())

    assert daemon_mod._pid_exists(4321) is True
    assert closed_handles[-1] == HANDLE_64

    assert daemon_mod.terminate_process(4321, wait_seconds=0.5) is True
    assert terminated_handles == [(HANDLE_64, 1)]
    assert daemon_mod._pid_exists(4321) is False
