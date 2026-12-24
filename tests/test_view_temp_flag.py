"""``view --temp`` bypasses project matching and uses the temp renderer."""

from pathlib import Path
from types import SimpleNamespace

from notemanager import cli
from notemanager import daemon as daemon_module
from notemanager.daemon import NoteManagerDaemon


def _daemon(monkeypatch, tmp_path: Path, root: Path) -> NoteManagerDaemon:
    daemon = NoteManagerDaemon()
    daemon._web_state_path = tmp_path / "web_state.json"
    daemon._main_id = None
    daemon._main_disconnected_since = None
    daemon._observers = {str(root): None}
    monkeypatch.setattr(daemon, "get_temp_view_dir", lambda: tmp_path / "temp_views")
    return daemon


def test_handle_view_uses_project_page_by_default(monkeypatch, tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    note = root / "note.md"
    note.write_text("# Demo\n", encoding="utf-8")
    daemon = _daemon(monkeypatch, tmp_path, root)

    result = daemon.handle_view({"file": str(note), "new": True})

    assert result["ok"] is True
    assert result["new_url"].startswith("/p/0/")


def test_handle_view_temp_bypasses_project_page(monkeypatch, tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    note = root / "note.md"
    note.write_text("# Demo\n", encoding="utf-8")
    daemon = _daemon(monkeypatch, tmp_path, root)

    result = daemon.handle_view({"file": str(note), "new": True, "temp": True})

    assert result["ok"] is True
    assert result["new_url"].startswith("/temp/")


def test_cmd_view_sends_temp_flag(monkeypatch, tmp_path: Path, capsys) -> None:
    source = tmp_path / "note.md"
    source.write_text("# Demo\n", encoding="utf-8")
    calls: list[dict] = []

    monkeypatch.setattr(cli, "_ensure_daemon", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: "test-socket")
    monkeypatch.setattr(
        cli,
        "send_command",
        lambda payload, **kwargs: (
            calls.append(payload)
            or {"ok": True, "delivered": True, "message": "ok"}
        ),
    )

    cli.cmd_view(
        SimpleNamespace(file=str(source), temp=True, target=None, new=None)
    )

    assert calls and calls[0]["temp"] is True
    assert calls[0]["file"] == str(source.resolve())


def test_handle_view_prefer_active_targets_last_active(
    monkeypatch, tmp_path: Path
) -> None:
    root = tmp_path / "project"
    root.mkdir()
    source = tmp_path / "unmanaged.md"
    source.write_text("# Demo\n", encoding="utf-8")
    daemon = _daemon(monkeypatch, tmp_path, root)
    daemon._main_id = "main"
    clients = [
        SimpleNamespace(
            id="main", path="/p/1/index.html", project=1,
            connected_at=1.0, last_active=1.0, dirty=False,
        ),
        SimpleNamespace(
            id="active", path="/p/1/技术分析/note.html", project=1,
            connected_at=2.0, last_active=10.0, dirty=False,
        ),
    ]
    sent: list[str] = []
    monkeypatch.setattr(
        daemon_module.broadcaster, "list_clients", lambda: clients
    )
    monkeypatch.setattr(
        daemon_module.broadcaster,
        "get_client",
        lambda client_id: next(
            (c for c in clients if c.id == client_id), None
        ),
    )
    monkeypatch.setattr(
        daemon_module.broadcaster,
        "send_to",
        lambda client_id, event, payload: sent.append(client_id) or True,
    )

    result = daemon.handle_view(
        {"file": str(source), "temp": True, "prefer_active": True}
    )

    assert result["ok"] is True
    assert result["target_client"] == "active"
    assert sent == ["active"]
