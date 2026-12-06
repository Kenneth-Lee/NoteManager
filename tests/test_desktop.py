"""Desktop integration helpers and Windows install/uninstall round-trip."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from notemanager import desktop


def test_parse_features_accepts_all_and_aliases() -> None:
    assert desktop.parse_features("all") == list(desktop.ALL_FEATURES)
    assert desktop.parse_features(None) == list(desktop.ALL_FEATURES)
    assert desktop.parse_features("icon,menu") == [
        desktop.FEATURE_ICON,
        desktop.FEATURE_CONTEXT_MENU,
    ]
    assert desktop.parse_features("shortcut;path") == [
        desktop.FEATURE_ICON,
        desktop.FEATURE_PATH,
    ]
    assert desktop.parse_features("none") == []


def test_parse_features_rejects_unknown_name() -> None:
    with pytest.raises(desktop.DesktopError):
        desktop.parse_features("icon,bogus")


def test_packaged_icon_is_a_multi_size_ico() -> None:
    data = desktop._icon_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"
    assert len(data) > 10_000


def test_export_icon(tmp_path: Path) -> None:
    output = tmp_path / "mascot.ico"
    assert desktop.export_icon(output) == 0
    assert output.read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_shortcut_marker_recognises_our_launcher() -> None:
    info = {
        "target": str(desktop._pythonw_executable()),
        "arguments": "-m notemanager.cli launch",
    }
    assert desktop._shortcut_is_ours(info)
    assert not desktop._shortcut_is_ours(
        {"target": str(Path.home() / "other.exe"), "arguments": ""}
    )
    assert not desktop._shortcut_is_ours(None)


def test_user_path_helpers() -> None:
    assert desktop._path_contains(r"C:\A;C:\B", r"C:\B")
    assert not desktop._path_contains(r"C:\A;C:\B", r"C:\C")
    assert desktop._add_path_entry(r"C:\A;", r"C:\B") == r"C:\A;C:\B"
    assert desktop._add_path_entry("", r"C:\B") == r"C:\B"
    assert desktop._remove_path_entry(r"C:\A;C:\B", r"C:\B") == r"C:\A"


def test_path_install_and_uninstall_roundtrip(monkeypatch, tmp_path: Path) -> None:
    fake_path = {"value": r"C:\Existing"}
    launcher = tmp_path / "tools" / "nmr.exe"
    launcher.parent.mkdir()
    launcher.write_bytes(b"stub")

    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path / "home")
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    monkeypatch.setattr(desktop, "_find_nmr_launcher", lambda: launcher)
    monkeypatch.setattr(
        desktop, "_read_user_path", lambda: (fake_path["value"], 2)
    )
    monkeypatch.setattr(
        desktop,
        "_write_user_path",
        lambda value, kind: fake_path.update(value=value),
    )

    state = {"features": {}}
    desktop._install_path_feature(state, dry_run=False)
    record = state["features"][desktop.FEATURE_PATH]
    assert record["added"] is True
    assert record["entry"] == str(launcher.parent)
    assert record["entry"] in fake_path["value"]

    desktop._uninstall_path_feature(state, dry_run=False)
    assert desktop.FEATURE_PATH not in state["features"]
    assert fake_path["value"] == r"C:\Existing"


@pytest.mark.skipif(os.name != "nt", reason="desktop install is Windows-only")
def test_dry_run_writes_nothing(monkeypatch, tmp_path: Path, capsys) -> None:
    desktop_home = tmp_path / "home"
    fake_desktop = tmp_path / "Desktop"
    fake_desktop.mkdir()
    monkeypatch.setattr(desktop, "HOME_NM_DIR", desktop_home)
    monkeypatch.setattr(desktop, "windows_desktop_dir", lambda: fake_desktop)

    rc = desktop.install([desktop.FEATURE_ICON], dry_run=True)
    assert rc == 0
    out = capsys.readouterr().out
    assert "dry-run" in out
    assert not (fake_desktop / "NoteManager.lnk").exists()
    assert not (desktop_home / "desktop" / "install.json").exists()


@pytest.mark.skipif(os.name != "nt", reason="desktop CLI is Windows-only")
def test_run_legacy_desktop_defaults_to_icon(monkeypatch, capsys) -> None:
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(
        desktop,
        "install",
        lambda features, **kwargs: calls.append((features, kwargs)) or 0,
    )
    assert desktop.run(SimpleNamespace(desktop_action=None)) == 0
    assert calls[0][0] == [desktop.FEATURE_ICON]
    assert "install --features icon" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "nt", reason="desktop CLI is Windows-only")
def test_run_install_parses_features(monkeypatch) -> None:
    calls: list[tuple[list[str], dict]] = []
    monkeypatch.setattr(
        desktop,
        "install",
        lambda features, **kwargs: calls.append((features, kwargs)) or 0,
    )
    args = SimpleNamespace(
        desktop_action="install",
        features="icon,menu",
        dry_run=True,
        force=True,
    )
    assert desktop.run(args) == 0
    assert calls == [([desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU],
                      {"dry_run": True, "force": True})]


@pytest.mark.skipif(os.name != "nt", reason="context-menu invoke is Windows-only")
def test_invoke_maps_temp_action(monkeypatch) -> None:
    calls: list[tuple[str, bool]] = []
    monkeypatch.setattr(
        desktop,
        "_invoke_view",
        lambda path, force_temp: calls.append((path, force_temp)) or 0,
    )
    assert desktop.invoke("temp", r"C:\note.md") == 0
    assert calls == [(r"C:\note.md", True)]


@pytest.mark.skipif(os.name != "nt", reason="context-menu invoke is Windows-only")
def test_invoke_reports_error(monkeypatch) -> None:
    shown: list[str] = []

    def boom(path, force_temp):
        raise desktop.DesktopError("nope")

    monkeypatch.setattr(desktop, "_invoke_view", boom)
    monkeypatch.setattr(desktop, "_show_error", lambda message: shown.append(message))
    assert desktop.invoke("open", r"C:\note.md") == 1
    assert shown and "nope" in shown[0]


def test_open_url_reuses_browser_window(monkeypatch) -> None:
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        desktop.webbrowser,
        "open",
        lambda url, new=0: calls.append((url, new)) or True,
    )
    desktop._open_url("http://localhost:19833/temp/x.html")
    assert calls == [("http://localhost:19833/temp/x.html", 0)]


def test_invoke_view_targets_main_page_without_new(monkeypatch, tmp_path: Path) -> None:
    from notemanager import cli

    source = tmp_path / "note.md"
    source.write_text("# Demo\n", encoding="utf-8")
    calls: list[dict] = []
    monkeypatch.setattr(desktop, "_log", lambda message: None)
    monkeypatch.setattr(cli, "_ensure_daemon", lambda *a, **k: True)
    monkeypatch.setattr(cli, "_get_daemon_port", lambda: 19832)
    monkeypatch.setattr(cli, "_get_daemon_socket_path", lambda: "test-socket")
    monkeypatch.setattr(
        "notemanager.protocol.send_command",
        lambda payload, **kwargs: calls.append(payload) or {
            "ok": True, "delivered": True, "message": "ok"
        },
    )
    assert desktop._invoke_view(str(source), force_temp=False) == 0
    assert calls and "new" not in calls[0]
    assert "temp" not in calls[0]
    assert calls[0].get("prefer_active") is True

    calls.clear()
    assert desktop._invoke_view(str(source), force_temp=True) == 0
    assert calls and calls[0]["temp"] is True


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop/registry integration")
def test_install_replaces_legacy_cmd(monkeypatch, tmp_path: Path) -> None:
    fake_desktop = tmp_path / "Desktop"
    fake_desktop.mkdir()
    legacy = fake_desktop / "NoteManager.cmd"
    legacy.write_text(
        '@echo off\n"python.exe" -m notemanager.cli launch\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path / "home")
    monkeypatch.setattr(desktop, "windows_desktop_dir", lambda: fake_desktop)

    assert desktop.install([desktop.FEATURE_ICON]) == 0
    assert not legacy.exists()
    assert (fake_desktop / "NoteManager.lnk").is_file()


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop/registry integration")
def test_install_and_uninstall_roundtrip(monkeypatch, tmp_path: Path) -> None:
    test_root = r"Software\NoteManagerTest_" + uuid.uuid4().hex
    fake_desktop = tmp_path / "Desktop"
    fake_desktop.mkdir()
    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path / "home")
    monkeypatch.setattr(desktop, "windows_desktop_dir", lambda: fake_desktop)
    monkeypatch.setattr(desktop, "_STAR_ROOT", test_root + r"\*")
    monkeypatch.setattr(
        desktop, "_SFA_ROOT", test_root + r"\SystemFileAssociations"
    )
    registry = desktop._Registry()
    try:
        rc = desktop.install(
            [desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU],
        )
        assert rc == 0
        shortcut = fake_desktop / "NoteManager.lnk"
        assert shortcut.is_file()
        info = desktop._read_shortcut(shortcut)
        assert desktop._shortcut_is_ours(info)
        assert desktop._context_menu_installed() == list(desktop._CONTEXT_EXTS)
        open_key, temp_key = desktop._context_verbs()
        assert registry.get(open_key, "MUIVerb")[0] == "在 NoteManager 中打开"
        assert registry.get(open_key, desktop._OWNER_VALUE) is not None
        applies = registry.get(open_key, "AppliesTo")[0]
        assert ".md" in applies and ".rst" in applies and ".txt" in applies
        command = registry.get(open_key + r"\command", "")[0]
        assert "desktop invoke open" in command
        assert not registry.exists(temp_key)

        # The previous release installed a second "temp" verb; a reinstall
        # must remove it and keep a single auto-detecting entry.
        registry.set(temp_key, desktop._OWNER_VALUE, "0.5.1")
        legacy = desktop._context_legacy_root(".md")
        registry.set(legacy, desktop._OWNER_VALUE, "0.5.1")
        assert desktop.install([desktop.FEATURE_CONTEXT_MENU]) == 0
        assert not registry.exists(temp_key)
        assert not registry.exists(legacy)
        assert desktop._context_menu_installed() == list(desktop._CONTEXT_EXTS)
        state = desktop._load_state()
        assert desktop.FEATURE_ICON in state["features"]
        assert desktop.FEATURE_CONTEXT_MENU in state["features"]

        rc = desktop.uninstall(
            [desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU],
            yes=True,
        )
        assert rc == 0
        assert not shortcut.exists()
        assert desktop._context_menu_installed() == []
        assert not (tmp_path / "home" / "desktop" / "install.json").exists()
    finally:
        registry.delete_tree(test_root)


def test_find_nmr_launcher_supports_bundled_cmd(tmp_path, monkeypatch):
    """安装程序的私有 Python 旁放的是 nmr.cmd；path 功能要能找到它（pip 安装是 Scripts/nmr.exe）。"""
    import notemanager.desktop as D
    fake_py = tmp_path / "python.exe"
    fake_py.write_text("")
    (tmp_path / "nmr.cmd").write_text("@echo off")
    monkeypatch.setattr(D.sys, "executable", str(fake_py))
    monkeypatch.setattr(D.shutil, "which", lambda name: None)
    assert D.FEATURE_STARTUP in D.ALL_FEATURES
    assert D._find_nmr_launcher() == tmp_path / "nmr.cmd"
    monkeypatch.setenv("NMR_LAUNCHER_DIR", str(tmp_path / "other"))
    (tmp_path / "other").mkdir(); (tmp_path / "other" / "nmr.cmd").write_text("")
    assert D._find_nmr_launcher() == tmp_path / "other" / "nmr.cmd"
