"""Desktop integration helpers and Windows install/uninstall round-trip."""

from __future__ import annotations

import json
import os
import sys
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


def test_install_path_recognises_own_user_scripts(monkeypatch, tmp_path, capsys):
    """pip --user：python.exe 和 nmr.exe 不在同一目录，但仍是同一份安装，不能误报“另一份”。"""
    user_scripts = tmp_path / "Roaming" / "Python" / "Python314" / "Scripts"
    nmr = user_scripts / "nmr.exe"
    nmr.parent.mkdir(parents=True)
    nmr.write_bytes(b"")
    fake_exe = tmp_path / "Python314" / "python.exe"
    fake_exe.parent.mkdir()
    fake_exe.write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(desktop.sysconfig, "get_scheme_names", lambda: ["nt_user"])
    monkeypatch.setattr(
        desktop.sysconfig, "get_path",
        lambda name, scheme=None: str(user_scripts if (scheme or "").endswith("_user") else fake_exe.parent / "Scripts"),
    )
    monkeypatch.setattr(desktop, "_read_user_path", lambda: (r"C:\Windows", 2))

    monkeypatch.setattr(desktop.shutil, "which", lambda name: str(nmr))
    assert desktop._is_my_launcher(nmr)
    record = desktop._install_path(dry_run=False)
    assert record == {"added": False, "entry": str(user_scripts), "reason": "already-on-path"}
    assert "另一份" not in capsys.readouterr().out

    other = tmp_path / "Other" / "nmr.exe"
    monkeypatch.setattr(desktop.shutil, "which", lambda name: str(other))
    assert not desktop._is_my_launcher(other)
    desktop._install_path(dry_run=False)
    assert "另一份" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# 归属规则：每一项看它指向哪个解释器。另一份安装的项不删（install 时接管），
# 0.7.2 之前的清单没有 executable 也要能判断。

OTHER_PYTHONW = r"C:\Other Install\pythonw.exe"
OTHER_ARGS = "-m notemanager.cli launch"
OTHER_INVOKE = f'"{OTHER_PYTHONW}" -m notemanager.cli desktop invoke open "%1"'


def _make_lnk(path: Path, target: str, arguments: str) -> Path:
    """造一个指向任意目标的 .lnk（desktop._create_shortcut 只会指向本解释器）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    script = (
        "$ws = New-Object -ComObject WScript.Shell\n"
        f"$s = $ws.CreateShortcut({desktop._ps_quote(str(path))})\n"
        f"$s.TargetPath = {desktop._ps_quote(target)}\n"
        f"$s.Arguments = {desktop._ps_quote(arguments)}\n"
        "$s.Save()\n"
    )
    desktop._run_powershell(script)
    assert path.is_file(), path
    return path


def _write_manifest(features: dict, executable: str | None = None) -> None:
    data: dict = {"schema": "1", "app_version": "0.7.1", "features": features}
    if executable:
        data["executable"] = executable
    path = desktop._state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _fake_windows(monkeypatch, tmp_path: Path) -> Path:
    fake_desktop = tmp_path / "Desktop"
    fake_desktop.mkdir()
    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path / "home")
    monkeypatch.setattr(desktop, "windows_desktop_dir", lambda: fake_desktop)
    return fake_desktop


def _test_registry(monkeypatch) -> tuple[desktop._Registry, str, str]:
    test_root = r"Software\NoteManagerTest_" + uuid.uuid4().hex
    monkeypatch.setattr(desktop, "_STAR_ROOT", test_root + r"\*")
    monkeypatch.setattr(desktop, "_SFA_ROOT", test_root + r"\SystemFileAssociations")
    return desktop._Registry(), test_root, desktop._context_verbs()[0]


def test_ownership_helpers_classify_items(monkeypatch):
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    mine = str(desktop._pythonw_executable())
    ours = {"target": mine, "arguments": OTHER_ARGS}
    other = {"target": OTHER_PYTHONW, "arguments": OTHER_ARGS}
    foreign = {"target": r"C:\Windows\notepad.exe", "arguments": ""}
    assert desktop._shortcut_owner(ours) == desktop.OWNER_MINE
    assert desktop._shortcut_owner(other) == desktop.OWNER_OTHER
    assert desktop._shortcut_owner(foreign) == desktop.OWNER_FOREIGN
    assert desktop._shortcut_owner(None) == desktop.OWNER_FOREIGN
    assert desktop._shortcut_is_ours(ours)
    assert not desktop._shortcut_is_ours(other)

    assert desktop._interpreter_in_command(OTHER_INVOKE) == OTHER_PYTHONW
    assert desktop._interpreter_in_command("python.exe -m x") == "python.exe"
    assert desktop._interpreter_in_command("") == ""

    # python.exe / pythonw.exe 并排算同一份安装；别的目录算另一份
    assert desktop._same_install(sys.executable, mine)
    assert desktop._same_install(r"C:\A\python.exe", r"c:\a\pythonw.exe")
    assert not desktop._same_install(sys.executable, OTHER_PYTHONW)
    assert not desktop._same_install("", mine)
    assert desktop._is_my_interpreter(mine)
    assert not desktop._is_my_interpreter(OTHER_PYTHONW)


def test_load_state_infers_owner_from_legacy_manifest(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path)
    # 0.7.1 写的清单：没有 executable，但记录了各项指向谁
    _write_manifest({
        "icon": {"kind": "lnk", "target": OTHER_PYTHONW},
        "context-menu": {"commands": {"open": OTHER_INVOKE}},
    })
    assert desktop._load_state()["executable"] == OTHER_PYTHONW
    _write_manifest({"context-menu": {"commands": {"open": OTHER_INVOKE}}})
    assert desktop._load_state()["executable"] == OTHER_PYTHONW
    _write_manifest({"path": {"added": False, "entry": r"C:\X"}})
    assert desktop._load_state().get("executable", "") == ""


def test_save_state_keeps_recorded_owner(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "HOME_NM_DIR", tmp_path)
    _write_manifest({}, executable=OTHER_PYTHONW)
    desktop._save_state(desktop._load_state())   # 卸载路径也会保存，归属不能被改成当前解释器
    assert desktop._load_state()["executable"] == OTHER_PYTHONW


def test_cleanup_icons_keeps_icons_referenced_by_other_install(monkeypatch, tmp_path):
    fake_desktop = _fake_windows(monkeypatch, tmp_path)
    icons = desktop._icon_dir()
    icons.mkdir(parents=True)
    old = icons / "notemanager-0.7.1-aaaa.ico"
    new = icons / "notemanager-0.7.2-bbbb.ico"
    old.write_bytes(b"old")
    new.write_bytes(b"new")
    (fake_desktop / "NoteManager.lnk").write_bytes(b"")
    # 桌面上的 .lnk 是另一份安装的，还在引用旧图标
    monkeypatch.setattr(desktop, "_read_shortcut", lambda p: {
        "target": OTHER_PYTHONW, "arguments": OTHER_ARGS,
        "icon": f"{old},0", "working_directory": "",
    })
    assert desktop._referenced_icons() == {old}
    desktop._cleanup_icons(keep=new, also_keep=desktop._referenced_icons())
    assert old.exists() and new.exists()
    # 那个 .lnk 没了，旧图标才可以清
    (fake_desktop / "NoteManager.lnk").unlink()
    desktop._cleanup_icons(keep=new, also_keep=desktop._referenced_icons())
    assert not old.exists() and new.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop/registry integration")
def test_install_takes_over_shortcut_from_other_install(monkeypatch, tmp_path, capsys):
    _fake_windows(monkeypatch, tmp_path)
    shortcut = _make_lnk(tmp_path / "Desktop" / "NoteManager.lnk", OTHER_PYTHONW, OTHER_ARGS)
    _write_manifest({"icon": {"kind": "lnk", "target": OTHER_PYTHONW}})

    assert desktop.install([desktop.FEATURE_ICON]) == 0
    assert "另一份" in capsys.readouterr().out
    assert desktop._shortcut_owner(desktop._read_shortcut(shortcut)) == desktop.OWNER_MINE
    state = desktop._load_state()
    assert state["executable"] == sys.executable
    assert state["features"][desktop.FEATURE_ICON]["target"] == str(desktop._pythonw_executable())


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop/registry integration")
def test_uninstall_skips_items_owned_by_other_install(monkeypatch, tmp_path, capsys):
    """0.7.1 清单 + 另一份安装的项：不删、不清图标、清单不说谎、status 说是谁的；--force 才删。"""
    _fake_windows(monkeypatch, tmp_path)
    registry, test_root, open_key = _test_registry(monkeypatch)
    shortcut = _make_lnk(tmp_path / "Desktop" / "NoteManager.lnk", OTHER_PYTHONW, OTHER_ARGS)
    registry.set(open_key, "AppliesTo", desktop._CONTEXT_APPLIES_TO)
    registry.set(open_key, desktop._OWNER_VALUE, "0.7.1")
    registry.set(open_key + r"\command", "", OTHER_INVOKE)
    _write_manifest({
        "icon": {"kind": "lnk", "target": OTHER_PYTHONW},
        "context-menu": {"commands": {"open": OTHER_INVOKE}},
    })
    ico = desktop._icon_dir() / "notemanager-0.7.1-old.ico"
    ico.parent.mkdir(parents=True)
    ico.write_bytes(b"x")
    features = [desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU]
    try:
        assert desktop.uninstall(features, yes=True) == 1
        assert "另一份安装" in capsys.readouterr().err
        assert shortcut.is_file()
        assert registry.exists(open_key)
        assert ico.exists()
        assert set(desktop._load_state()["features"]) == {"icon", "context-menu"}

        assert desktop.status() == 0
        out = capsys.readouterr().out
        assert "归属: 另一份安装" in out
        assert out.count("由另一份安装创建") == 2

        assert desktop.uninstall(features, yes=True, force=True) == 0
        assert not shortcut.exists()
        assert not registry.exists(open_key)
        assert not desktop._state_path().exists()
        assert not ico.exists()
    finally:
        registry.delete_tree(test_root)


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop/registry integration")
def test_uninstall_in_mixed_state_only_touches_own_items(monkeypatch, tmp_path, capsys):
    """A 装了图标+菜单，B 只接管了图标（Setup 里只勾 desktopicon）。

    A 卸 all：B 的图标留着、A 的菜单删掉、不需要 --force、归属不被 A 的保存改写。
    """
    _fake_windows(monkeypatch, tmp_path)
    registry, test_root, open_key = _test_registry(monkeypatch)
    real_exe = sys.executable
    try:
        assert desktop.install([desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU]) == 0
        # B（另一份安装）只接管图标
        monkeypatch.setattr(sys, "executable", OTHER_PYTHONW)
        assert desktop.install([desktop.FEATURE_ICON]) == 0
        monkeypatch.setattr(sys, "executable", real_exe)
        state = desktop._load_state()
        assert state["executable"] == OTHER_PYTHONW            # 最后一次 install 为准
        assert desktop._shortcut_owner(desktop._read_shortcut(desktop._shortcut_path())) == desktop.OWNER_OTHER
        assert desktop._verb_owner(registry, open_key) == desktop.OWNER_MINE

        capsys.readouterr()
        assert desktop.status() == 0
        out = capsys.readouterr().out
        assert "归属: 混合——本安装: 右键菜单；另一份安装: 快捷方式" in out

        assert desktop.uninstall([desktop.FEATURE_ICON, desktop.FEATURE_CONTEXT_MENU], yes=True) == 1
        assert desktop._shortcut_path().is_file()              # B 的图标：留
        assert not registry.exists(open_key)                   # A 的菜单：删
        state = desktop._load_state()
        assert desktop.FEATURE_ICON in state["features"]
        assert desktop.FEATURE_CONTEXT_MENU not in state["features"]
        assert state["executable"] == OTHER_PYTHONW
        assert desktop._icon_dir().is_dir()                    # B 的 .lnk 还在用图标
    finally:
        monkeypatch.setattr(sys, "executable", real_exe)
        registry.delete_tree(test_root)
