"""Windows desktop integration for NoteManager.

``nmr desktop`` used to drop a single ``NoteManager.cmd`` on the desktop.  This
module turns that into an idempotent, feature-based installer:

* ``icon``          - mascot ICO + ``NoteManager.lnk`` shortcut
* ``context-menu``  - per-user Explorer verbs for ``.md`` / ``.rst`` / ``.txt``
* ``path``          - optionally add the ``nmr`` launcher directory to the
                      current user's PATH

Everything is installed for the current user only (``HKCU`` and the Desktop
folder), so no administrator rights are required.  Installed items are recorded
in ``~/.NoteManager/desktop/install.json`` and uninstall only removes items that
NoteManager created.

The module deliberately imports no Windows-only module at import time, so the
rest of the test suite keeps working on Linux/macOS.
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import time
import traceback
import webbrowser
from pathlib import Path
from typing import Iterable

from notemanager import __version__, i18n
from notemanager.config_store import write_text_atomic


def _t(key: str, **kwargs) -> str:
    return i18n.t(key, **kwargs)

APP_NAME = "NoteManager"
HOME_NM_DIR = Path.home() / ".NoteManager"

FEATURE_ICON = "icon"
FEATURE_PATH = "path"
FEATURE_CONTEXT_MENU = "context-menu"
FEATURE_STARTUP = "startup"      # 登录自启：当前用户 Startup 目录里的 .lnk（透明、可用）
ALL_FEATURES = (FEATURE_ICON, FEATURE_CONTEXT_MENU, FEATURE_PATH, FEATURE_STARTUP)

_FEATURE_ALIASES = {
    "startup": FEATURE_STARTUP,
    "autostart": FEATURE_STARTUP,
    "login": FEATURE_STARTUP,
    "icon": FEATURE_ICON,
    "shortcut": FEATURE_ICON,
    "desktop": FEATURE_ICON,
    "context-menu": FEATURE_CONTEXT_MENU,
    "contextmenu": FEATURE_CONTEXT_MENU,
    "menu": FEATURE_CONTEXT_MENU,
    "path": FEATURE_PATH,
}

_CONTEXT_EXTS = (".md", ".rst", ".txt")
_SOURCE_SUFFIXES = frozenset(_CONTEXT_EXTS)
_REG_CLASSES = r"Software\Classes"
_STAR_ROOT = _REG_CLASSES + r"\*"
_SFA_ROOT = _REG_CLASSES + r"\SystemFileAssociations"
_CONTEXT_APPLIES_TO = (
    'System.FileExtension:=".md" OR '
    'System.FileExtension:=".rst" OR '
    'System.FileExtension:=".txt"'
)
_REG_ENV = r"Environment"
_OWNER_VALUE = "NoteManagerOwned"
_OWNER_SCHEMA = "1"

_CREATE_NO_WINDOW = 0x08000000
_WM_SETTINGCHANGE = 0x001A
_HWND_BROADCAST = 0xFFFF
_SMTO_ABORTIFHUNG = 0x0002
_SHCNE_ASSOCCHANGED = 0x08000000
_SHCNF_IDLIST = 0x0000


class DesktopError(RuntimeError):
    """A desktop integration operation failed in a user-visible way."""


class DesktopConflict(DesktopError):
    """An existing item belongs to the user and must not be overwritten."""


class DesktopPowerShellError(DesktopError):
    """PowerShell/WScript.Shell could not create a shortcut."""


# ---------------------------------------------------------------------------
# paths and state


def desktop_dir() -> Path:
    return HOME_NM_DIR / "desktop"


def _icon_dir() -> Path:
    return desktop_dir() / "icons"


def _state_path() -> Path:
    return desktop_dir() / "install.json"


def _log_path() -> Path:
    return desktop_dir() / "desktop.log"


def windows_desktop_dir() -> Path:
    """Return the real Desktop folder, honouring OneDrive redirection."""
    if os.name == "nt":
        try:
            import ctypes as _ctypes

            buf = _ctypes.create_unicode_buffer(260)
            # CSIDL_DESKTOPDIRECTORY = 0x0010
            _ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Desktop"


def _shortcut_path() -> Path:
    return windows_desktop_dir() / f"{APP_NAME}.lnk"


def windows_startup_dir() -> Path:
    """当前用户的 Startup 目录（CSIDL_STARTUP = 0x0007），登录自启的 .lnk 放这里。"""
    if os.name == "nt":
        try:
            import ctypes as _ctypes

            buf = _ctypes.create_unicode_buffer(260)
            _ctypes.windll.shell32.SHGetFolderPathW(None, 0x0007, None, 0, buf)
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _startup_shortcut_path() -> Path:
    return windows_startup_dir() / f"{APP_NAME}.lnk"


def _legacy_cmd_path() -> Path:
    return windows_desktop_dir() / f"{APP_NAME}.cmd"


def _load_state() -> dict:
    path = _state_path()
    if not path.is_file():
        return {"schema": _OWNER_SCHEMA, "app_version": __version__, "features": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        _log(_t("desktop.log.corrupt_manifest", path=path))
        return {"schema": _OWNER_SCHEMA, "app_version": __version__, "features": {}}
    if not isinstance(data, dict):
        return {"schema": _OWNER_SCHEMA, "app_version": __version__, "features": {}}
    if not isinstance(data.get("features"), dict):
        data["features"] = {}
    data.setdefault("schema", _OWNER_SCHEMA)
    data["app_version"] = __version__
    if not data.get("executable"):
        # 0.7.2 之前的清单不记归属；从记录的目标/命令反推是哪份安装写的
        inferred = _infer_owner(data)
        if inferred:
            data["executable"] = inferred
    return data


def _save_state(state: dict) -> None:
    path = _state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    state["schema"] = _OWNER_SCHEMA
    state["app_version"] = __version__
    # 归属（executable）只由 install 接管时写入；这里不碰，免得卸载/部分保存把归属改成当前解释器
    state["updated_at"] = _now()
    write_text_atomic(path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")


def _feature_state(state: dict, feature: str) -> dict:
    value = state.get("features", {}).get(feature)
    return value if isinstance(value, dict) else {}


def _set_feature_state(state: dict, feature: str, value: dict) -> None:
    state.setdefault("features", {})[feature] = value


def _drop_feature_state(state: dict, feature: str) -> None:
    state.get("features", {}).pop(feature, None)


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(message: str) -> None:
    try:
        path = _log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > 1_000_000:
            try:
                path.replace(path.with_name(path.name + ".1"))
            except OSError:
                pass
        with path.open("a", encoding="utf-8") as f:
            f.write(f"[{_now()}] {message}\n")
    except OSError:
        pass


# ---------------------------------------------------------------------------
# feature parsing


def parse_features(raw: str | None) -> list[str]:
    """Parse ``all`` / comma-separated feature names with a few aliases."""
    if raw is None:
        return list(ALL_FEATURES)
    text = str(raw).strip().lower()
    if not text or text == "all":
        return list(ALL_FEATURES)
    if text in {"none", "no", "off"}:
        return []
    result: list[str] = []
    for part in text.replace(";", ",").split(","):
        name = part.strip()
        if not name:
            continue
        canonical = _FEATURE_ALIASES.get(name)
        if not canonical:
            known = ", ".join(ALL_FEATURES)
            raise DesktopError(_t("desktop.err.unknown_feature", name=name, known=known))
        if canonical not in result:
            result.append(canonical)
    if not result:
        raise DesktopError(_t("desktop.err.no_features"))
    return result


def _require_windows() -> None:
    if os.name != "nt":
        raise DesktopError(_t("desktop.err.windows_only"))


# ---------------------------------------------------------------------------
# ICON


def _icon_source() -> Path:
    return Path(__file__).resolve().parent / "assets" / "notemanager.ico"


def _icon_bytes() -> bytes:
    path = _icon_source()
    if not path.is_file():
        raise DesktopError(_t("desktop.err.icon_missing", path=path))
    try:
        data = path.read_bytes()
    except OSError as e:
        raise DesktopError(_t("desktop.err.icon_read", err=e)) from e
    if len(data) < 6 or data[:4] != b"\x00\x00\x01\x00":
        raise DesktopError(_t("desktop.err.icon_format", path=path))
    return data


def _icon_target() -> Path:
    data = _icon_bytes()
    digest = hashlib.sha256(data).hexdigest()[:10]
    return _icon_dir() / f"notemanager-{__version__}-{digest}.ico"


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _ensure_icon(*, dry_run: bool = False) -> Path:
    target = _icon_target()
    if target.is_file():
        return target
    if not dry_run:
        try:
            _write_bytes_atomic(target, _icon_bytes())
        except OSError as e:
            raise DesktopError(_t("desktop.err.icon_write", err=e)) from e
    return target


def _cleanup_icons(*, keep: Path | None, also_keep: Iterable[Path] = ()) -> None:
    """Remove our older icon files after the shortcut/menu were updated.

    ``also_keep``：还留在桌面上、不属于本安装的快捷方式正在引用的 ICO（见 _referenced_icons）。
    """
    directory = _icon_dir()
    if not directory.is_dir():
        return
    try:
        entries = list(directory.glob("notemanager-*.ico"))
    except OSError:
        return
    protected = {p.resolve() for p in also_keep if p}
    for path in entries:
        if keep is not None and path.resolve() == keep.resolve():
            continue
        if path.resolve() in protected:
            continue
        try:
            path.unlink()
        except OSError:
            pass


def _referenced_icons() -> set[Path]:
    """还留在桌面 / Startup 上、不属于本安装的快捷方式正在引用的 ICO。

    两份安装共用 icons 目录；升级或卸载时不能把对方 .lnk 正在用的图标删掉。"""
    keep: set[Path] = set()
    for shortcut in (_shortcut_path(), _startup_shortcut_path()):
        if not shortcut.is_file():
            continue
        info = _read_shortcut(shortcut)
        if _shortcut_owner(info) == OWNER_MINE:
            continue
        location = str((info or {}).get("icon", ""))
        icon_path = location.rsplit(",", 1)[0].strip() if location else ""
        if icon_path and Path(icon_path).is_file():
            keep.add(Path(icon_path))
    return keep


def export_icon(output: str | Path) -> int:
    """Write the packaged multi-size ICO to *output*."""
    data = _icon_bytes()
    dest = Path(output).expanduser()
    try:
        _write_bytes_atomic(dest, data)
    except OSError as e:
        print(_t("desktop.err.icon_write_cli", err=e), file=sys.stderr)
        return 1
    print(_t("desktop.msg.icon_exported", path=dest.resolve()))
    return 0


# ---------------------------------------------------------------------------
# shortcut (.lnk)


def _pythonw_executable() -> Path:
    raw = sys.executable or shutil.which("pythonw") or shutil.which("python")
    if not raw:
        raise DesktopError(_t("desktop.err.no_python"))
    exe = Path(raw)
    candidates = [exe]
    if exe.name.lower() == "python.exe":
        candidates.insert(0, exe.with_name("pythonw.exe"))
    elif exe.name.lower() != "pythonw.exe":
        candidates.insert(0, exe.with_name("pythonw.exe"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return exe


def _ps_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _run_powershell(script: str) -> str:
    exe = shutil.which("powershell") or shutil.which("powershell.exe")
    if not exe:
        raise DesktopPowerShellError(_t("desktop.err.no_powershell"))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    command = [
        exe,
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-EncodedCommand",
        encoded,
    ]
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    try:
        proc = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            **kwargs,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise DesktopPowerShellError(_t("desktop.err.ps_invoke", err=e)) from e
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise DesktopPowerShellError(
            _t("desktop.err.ps_shortcut", code=proc.returncode)
            + (f": {detail}" if detail else "")
        )
    return proc.stdout


def _read_shortcut(path: Path) -> dict | None:
    if not path.is_file():
        return None
    script = (
        "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()\n"
        "$ws = New-Object -ComObject WScript.Shell\n"
        f"$s = $ws.CreateShortcut({_ps_quote(str(path))})\n"
        "[Console]::Out.WriteLine($s.TargetPath)\n"
        "[Console]::Out.WriteLine($s.Arguments)\n"
        "[Console]::Out.WriteLine($s.IconLocation)\n"
        "[Console]::Out.WriteLine($s.WorkingDirectory)\n"
    )
    try:
        out = _run_powershell(script)
    except DesktopError:
        return None
    lines = out.splitlines()
    while len(lines) < 4:
        lines.append("")
    return {
        "target": lines[0].strip(),
        "arguments": lines[1].strip(),
        "icon": lines[2].strip(),
        "working_directory": lines[3].strip(),
    }


def _normalized(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(os.path.expandvars(str(path))))


# 一项桌面集成（快捷方式 / 右键菜单）与“当前这份安装”的关系。
# 归属看它指向哪个解释器；NoteManagerOwned 标记只说明“是 NoteManager 做的”，不说明是哪份。
OWNER_MINE = "mine"        # 本安装创建的：可以改、可以删
OWNER_OTHER = "other"      # 另一份 NoteManager 安装创建的：不删；install 时接管
OWNER_FOREIGN = "foreign"  # 不是 NoteManager 创建的：不碰，--force 才动


def _interpreter_in_command(command: str) -> str:
    """从 '"C:\\x\\pythonw.exe" -m …' 里取出解释器路径。"""
    text = str(command or "").strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        return text[1:end].strip() if end > 0 else ""
    parts = text.split()
    return parts[0] if parts else ""


def _same_install(path_a: str | Path | None, path_b: str | Path | None) -> bool:
    """两个解释器是否属于同一份安装：同一个文件，或同一个目录（python.exe / pythonw.exe 并排）。"""
    if not path_a or not path_b:
        return False
    a, b = _normalized(path_a), _normalized(path_b)
    if not a or not b:
        return False
    if a == b:
        return True
    return os.path.dirname(a) == os.path.dirname(b)


def _is_my_interpreter(path: str | Path | None) -> bool:
    if not path:
        return False
    mine = [p for p in (sys.executable, str(_pythonw_executable())) if p]
    return any(_same_install(path, m) for m in mine)


def _is_my_launcher(path: str | Path | None) -> bool:
    """nmr 启动器（或它所在的目录）是否属于当前安装。

    pip --user: %APPDATA%\\Python\\<ver>\\Scripts\\nmr.exe；venv: Scripts/；安装程序: python/nmr.cmd。
    """
    if not path:
        return False
    dirs = {os.path.dirname(_normalized(sys.executable))}
    override = os.environ.get("NMR_LAUNCHER_DIR")
    if override:
        dirs.add(_normalized(override))
    candidates: list[str | None] = []
    try:
        candidates.append(sysconfig.get_path("scripts"))
        for scheme in sysconfig.get_scheme_names():
            if scheme.endswith("_user"):
                candidates.append(sysconfig.get_path("scripts", scheme))
    except (KeyError, TypeError):
        pass
    candidates.append(str(Path(sys.executable).parent / "Scripts"))
    dirs.update(_normalized(c) for c in candidates if c)
    target = _normalized(path)
    return target in dirs or os.path.dirname(target) in dirs


def _shortcut_owner(info: dict | None) -> str:
    if not info:
        return OWNER_FOREIGN
    args = str(info.get("arguments", "")).lower()
    if not ("notemanager.cli" in args or "notemanager" in args or "launch" in args):
        return OWNER_FOREIGN
    target = str(info.get("target", ""))
    if not target:
        return OWNER_FOREIGN
    nmr = _find_nmr_launcher()
    if nmr and _normalized(target) == _normalized(nmr):
        return OWNER_MINE
    if _is_my_interpreter(target):
        return OWNER_MINE
    return OWNER_OTHER


def _shortcut_is_ours(info: dict | None) -> bool:
    return _shortcut_owner(info) == OWNER_MINE


def _infer_owner(state: dict) -> str:
    """清单没有 executable 时，从已记录的快捷方式目标 / 右键菜单命令反推归属。"""
    features = state.get("features", {})
    for name in (FEATURE_ICON, FEATURE_STARTUP):
        record = features.get(name)
        if isinstance(record, dict) and record.get("kind") == "lnk" and record.get("target"):
            return str(record["target"])
    menu = features.get(FEATURE_CONTEXT_MENU)
    commands = menu.get("commands") if isinstance(menu, dict) else None
    if isinstance(commands, dict):
        for command in commands.values():
            exe = _interpreter_in_command(str(command))
            if exe:
                return exe
    return ""


def _backup_path(path: Path) -> Path | None:
    if not path.exists():
        return None
    backup = path.with_name(path.name + f".bak-{time.strftime('%Y%m%d-%H%M%S')}")
    try:
        path.replace(backup)
        return backup
    except OSError:
        return None


def _create_shortcut(icon: Path, *, force: bool = False, path: Path | None = None) -> dict:
    shortcut = path or _shortcut_path()
    shortcut.parent.mkdir(parents=True, exist_ok=True)
    if shortcut.exists():
        info = _read_shortcut(shortcut)
        owner = _shortcut_owner(info)
        if owner == OWNER_OTHER:
            # 另一份 NoteManager 安装留下的：直接接管（最后一次 install 为准），不算冲突
            print(_t("desktop.hint.takeover_shortcut", shortcut=shortcut, target=(info or {}).get("target", "")))
        elif owner == OWNER_FOREIGN:
            if not force:
                raise DesktopConflict(_t("desktop.err.foreign_shortcut", shortcut=shortcut))
            backup = _backup_path(shortcut)
            if backup is not None:
                print(_t("desktop.msg.shortcut_backed_up", backup=backup))
    target = _pythonw_executable()
    arguments = "-m notemanager.cli launch"
    working_directory = str(Path.home())
    icon_location = f"{icon},0"
    script = (
        "$ws = New-Object -ComObject WScript.Shell\n"
        f"$s = $ws.CreateShortcut({_ps_quote(str(shortcut))})\n"
        f"$s.TargetPath = {_ps_quote(str(target))}\n"
        f"$s.Arguments = {_ps_quote(arguments)}\n"
        f"$s.WorkingDirectory = {_ps_quote(working_directory)}\n"
        f"$s.IconLocation = {_ps_quote(icon_location)}\n"
        f"$s.Description = {_ps_quote(_t('desktop.shortcut.desc', app=APP_NAME))}\n"
        "$s.WindowStyle = 7\n"
        "$s.Save()\n"
    )
    _run_powershell(script)
    if not shortcut.is_file():
        raise DesktopPowerShellError(_t("desktop.err.shortcut_not_created", shortcut=shortcut))
    info = _read_shortcut(shortcut)
    if _shortcut_is_ours(info):
        return {
            "kind": "lnk",
            "path": str(shortcut),
            "target": str(target),
            "arguments": arguments,
            "icon": icon_location,
        }
    # Some environments create the file but do not persist properties the way
    # we expect.  Keep it, but record enough to uninstall it conservatively.
    return {
        "kind": "lnk",
        "path": str(shortcut),
        "target": str(target),
        "arguments": arguments,
        "icon": icon_location,
        "verify": "unconfirmed",
    }


def _create_cmd_fallback(icon: Path) -> dict:
    """Last-resort launcher when WScript.Shell is unavailable."""
    cmd = _legacy_cmd_path()
    content = (
        "@echo off\r\n"
        f"\"{sys.executable}\" -m notemanager.cli launch\r\n"
        "if errorlevel 1 pause\r\n"
    )
    try:
        cmd.write_text(content, encoding="utf-8")
    except OSError as e:
        raise DesktopError(_t("desktop.err.cmd_write", err=e)) from e
    return {
        "kind": "cmd",
        "path": str(cmd),
        "icon": str(icon),
        "note": _t("desktop.note.cmd_no_icon"),
    }


def _remove_legacy_cmd() -> Path | None:
    """Remove the old ``NoteManager.cmd`` written by previous versions."""
    cmd = _legacy_cmd_path()
    if not cmd.is_file():
        return None
    try:
        text = cmd.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    if "notemanager.cli" not in text.lower():
        return None
    try:
        cmd.unlink()
        return cmd
    except OSError:
        return None


def _delete_shortcut(*, force: bool = False) -> list[str]:
    removed: list[str] = []
    shortcut = _shortcut_path()
    if shortcut.is_file():
        info = _read_shortcut(shortcut)
        owner = _shortcut_owner(info)
        if owner == OWNER_MINE or force:
            try:
                shortcut.unlink()
                removed.append(str(shortcut))
            except OSError as e:
                print(_t("desktop.warn.delete_failed", path=shortcut, err=e), file=sys.stderr)
        elif owner == OWNER_OTHER:
            print(
                _t("desktop.skip.other_shortcut", shortcut=shortcut, target=(info or {}).get("target", "")),
                file=sys.stderr,
            )
        else:
            print(
                _t("desktop.skip.foreign_shortcut", shortcut=shortcut),
                file=sys.stderr,
            )
    legacy = _remove_legacy_cmd()
    if legacy is not None:
        removed.append(str(legacy))
    return removed


# ---------------------------------------------------------------------------
# registry


def _winreg():
    try:
        import winreg  # type: ignore
    except ImportError as e:  # pragma: no cover - only on non-Windows
        raise DesktopError(_t("desktop.err.winreg_only")) from e
    return winreg


class _Registry:
    def __init__(self) -> None:
        self.reg = _winreg()
        self.root = self.reg.HKEY_CURRENT_USER

    def exists(self, path: str) -> bool:
        try:
            with self.reg.OpenKey(self.root, path):
                return True
        except OSError:
            return False

    def get(self, path: str, name: str = "") -> tuple[object, int] | None:
        try:
            with self.reg.OpenKey(self.root, path) as key:
                return self.reg.QueryValueEx(key, name)
        except OSError:
            return None

    def set(self, path: str, name: str, value: object, kind: int | None = None) -> None:
        if kind is None:
            kind = self.reg.REG_SZ
        with self.reg.CreateKeyEx(
            self.root, path, 0, self.reg.KEY_SET_VALUE | self.reg.KEY_QUERY_VALUE
        ) as key:
            self.reg.SetValueEx(key, name, 0, kind, value)

    def delete_value(self, path: str, name: str = "") -> None:
        try:
            with self.reg.OpenKey(self.root, path, 0, self.reg.KEY_SET_VALUE) as key:
                self.reg.DeleteValue(key, name)
        except OSError:
            pass

    def delete_tree(self, path: str) -> bool:
        try:
            with self.reg.OpenKey(
                self.root, path, 0, self.reg.KEY_READ | self.reg.KEY_WRITE
            ) as key:
                children = []
                index = 0
                while True:
                    try:
                        children.append(self.reg.EnumKey(key, index))
                    except OSError:
                        break
                    index += 1
        except OSError:
            return False
        for child in children:
            self.delete_tree(path + "\\" + child)
        try:
            self.reg.DeleteKey(self.root, path)
            return True
        except OSError:
            return False


def _context_verbs() -> tuple[str, str]:
    """Top-level verbs under ``*\\shell``; AppliesTo limits them to note files."""
    base = _STAR_ROOT + r"\shell"
    return base + r"\NoteManager.Open", base + r"\NoteManager.Temp"


def _context_legacy_root(ext: str) -> str:
    """Layout used by the first release; only kept for cleanup."""
    return rf"{_SFA_ROOT}\{ext}\shell\{APP_NAME}"


def _context_keys() -> list[str]:
    open_key, temp_key = _context_verbs()
    return [
        open_key,
        open_key + r"\command",
        temp_key,
        temp_key + r"\command",
    ]


def _invoke_command(action: str) -> str:
    pythonw = _pythonw_executable()
    return f'"{pythonw}" -m notemanager.cli desktop invoke {action} "%1"'


def _shchange_notify() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SHChangeNotify(
            _SHCNE_ASSOCCHANGED, _SHCNF_IDLIST, None, None
        )
    except Exception:
        pass


def _context_menu_installed() -> list[str]:
    reg = _Registry()
    open_key, _temp_key = _context_verbs()
    if reg.get(open_key, _OWNER_VALUE) is None:
        return []
    if reg.get(open_key, "AppliesTo") is None:
        return []
    command = reg.get(open_key + r"\command", "")
    if not command or not command[0]:
        return []
    return list(_CONTEXT_EXTS)


def _verb_owner(reg: "_Registry", key: str) -> str:
    """一个 shell 动词与当前安装的关系：看标记，也看 command 指向哪个解释器。"""
    if not reg.exists(key):
        return OWNER_FOREIGN
    if reg.get(key, _OWNER_VALUE) is None:
        return OWNER_FOREIGN
    cmd_key = key + r"\command"
    if reg.exists(cmd_key):
        command = reg.get(cmd_key, "")
        if command and command[0]:
            if _is_my_interpreter(_interpreter_in_command(command[0])):
                return OWNER_MINE
            return OWNER_OTHER
    # 有标记、没有 command：本安装留下的残留，清掉是安全的
    return OWNER_MINE


def _context_menu_command() -> str:
    reg = _Registry()
    open_key, _temp_key = _context_verbs()
    command = reg.get(open_key + r"\command", "")
    return command[0] if command and command[0] else ""


def _install_context_menu(icon: Path, *, dry_run: bool, force: bool) -> dict:
    reg = _Registry()
    open_key, temp_key = _context_verbs()
    if reg.exists(open_key) and not force:
        marker = reg.get(open_key, _OWNER_VALUE)
        if marker is None:
            raise DesktopConflict(_t("desktop.err.foreign_reg", key=open_key))
    if dry_run:
        print(_t("desktop.dry_run.install_menu", key=open_key))
        return {"extensions": list(_CONTEXT_EXTS), "dry_run": True}

    open_cmd = _invoke_command("open")
    icon_value = f"{icon},0"
    reg.set(open_key, "MUIVerb", _t("desktop.menu.verb"))
    reg.set(open_key, "Icon", icon_value)
    reg.set(open_key, "MultiSelectModel", "Single")
    reg.set(open_key, "AppliesTo", _CONTEXT_APPLIES_TO)
    reg.set(open_key, _OWNER_VALUE, __version__)
    reg.set(open_key + r"\command", "", open_cmd)
    # Drop the extra "temp" verb from the previous release; open now picks
    # project page vs temporary page automatically.
    if reg.exists(temp_key):
        marker = reg.get(temp_key, _OWNER_VALUE)
        if marker is not None or force:
            reg.delete_tree(temp_key)
    # Remove the unsupported SystemFileAssociations layouts from earlier
    # releases.  Explorer sometimes ignored them without any visible warning.
    for ext in _CONTEXT_EXTS:
        legacy = _context_legacy_root(ext)
        if reg.exists(legacy):
            marker = reg.get(legacy, _OWNER_VALUE)
            if marker is not None or force:
                reg.delete_tree(legacy)
    _shchange_notify()
    return {
        "extensions": list(_CONTEXT_EXTS),
        "keys": _context_keys(),
        "icon": icon_value,
        "applies_to": _CONTEXT_APPLIES_TO,
        "commands": {"open": open_cmd},
    }


def _uninstall_context_menu(*, dry_run: bool, force: bool) -> dict:
    reg = _Registry()
    removed: list[str] = []
    skipped: list[str] = []
    keys = list(_context_verbs())
    keys.extend(_context_legacy_root(ext) for ext in _CONTEXT_EXTS)
    for key in keys:
        if not reg.exists(key):
            continue
        owner = _verb_owner(reg, key)
        if owner == OWNER_OTHER and not force:
            skipped.append(key)
            print(
                _t("desktop.dry_run.skip_other_reg" if dry_run else "desktop.skip.other_reg", key=key),
                file=sys.stderr,
            )
            continue
        marker = reg.get(key, _OWNER_VALUE)
        if marker is None and not force:
            skipped.append(key)
            continue
        if dry_run:
            print(_t("desktop.dry_run.remove_menu", key=key))
            removed.append(key)
            continue
        if reg.delete_tree(key):
            removed.append(key)
        else:
            skipped.append(key)
    if not dry_run:
        _shchange_notify()
    for key in skipped:
        if reg.get(key, _OWNER_VALUE) is None and reg.exists(key):
            print(
                _t("desktop.skip.foreign_reg", key=key),
                file=sys.stderr,
            )
    return {"removed": removed, "skipped": skipped}


# ---------------------------------------------------------------------------
# PATH (current user only)


def _read_user_path() -> tuple[str, int]:
    reg = _winreg()
    try:
        with reg.OpenKey(reg.HKEY_CURRENT_USER, _REG_ENV) as key:
            value, kind = reg.QueryValueEx(key, "Path")
    except FileNotFoundError:
        return "", reg.REG_EXPAND_SZ
    except OSError as e:
        raise DesktopError(_t("desktop.err.read_path", err=e)) from e
    return str(value), int(kind)


def _write_user_path(value: str, kind: int) -> None:
    reg = _winreg()
    try:
        with reg.CreateKeyEx(
            reg.HKEY_CURRENT_USER, _REG_ENV, 0, reg.KEY_SET_VALUE | reg.KEY_QUERY_VALUE
        ) as key:
            safe_kind = (
                kind if kind in (reg.REG_SZ, reg.REG_EXPAND_SZ) else reg.REG_EXPAND_SZ
            )
            reg.SetValueEx(key, "Path", 0, safe_kind, value)
    except OSError as e:
        raise DesktopError(_t("desktop.err.write_path", err=e)) from e
    _broadcast_environment_change()


def _broadcast_environment_change() -> None:
    if os.name != "nt":
        return
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.SendMessageTimeoutW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        user32.SendMessageTimeoutW.restype = wintypes.LPARAM
        result = ctypes.c_size_t()
        user32.SendMessageTimeoutW(
            _HWND_BROADCAST,
            _WM_SETTINGCHANGE,
            0,
            ctypes.c_wchar_p("Environment"),
            _SMTO_ABORTIFHUNG,
            5000,
            ctypes.byref(result),
        )
    except Exception:
        # The registry write is the important part; a failed broadcast only
        # means existing shells need a restart.
        pass


def _split_path(value: str) -> list[str]:
    return [part.strip() for part in value.split(";") if part.strip()]


def _path_contains(value: str, entry: str) -> bool:
    wanted = _normalized(entry)
    return any(_normalized(part) == wanted for part in _split_path(value))


def _add_path_entry(value: str, entry: str) -> str:
    parts = _split_path(value)
    if not parts:
        return entry
    return value.rstrip(";") + ";" + entry


def _remove_path_entry(value: str, entry: str) -> str:
    wanted = _normalized(entry)
    parts = value.split(";")
    kept = [
        part for part in parts
        if not (part.strip() and _normalized(part.strip()) == wanted)
    ]
    return ";".join(kept)


def _find_nmr_launcher() -> Path | None:
    found = shutil.which("nmr")
    if found:
        return Path(found)
    exe = Path(sys.executable) if sys.executable else None
    if exe is None:
        return None
    # 安装程序（installer/build_installer.py）的私有 Python 旁放的是 nmr.cmd
    candidates = [
        exe.with_name("nmr.exe"),
        exe.with_name("nmr"),
        exe.with_name("nmr.cmd"),
        exe.parent / "Scripts" / "nmr.exe",
        exe.parent / "Scripts" / "nmr",
        exe.parent / "Scripts" / "nmr.cmd",
    ]
    override = os.environ.get("NMR_LAUNCHER_DIR")
    if override:
        candidates.insert(0, Path(override) / "nmr.cmd")
    try:
        scripts = sysconfig.get_path("scripts")
    except (KeyError, TypeError):
        scripts = None
    if scripts:
        candidates.extend([Path(scripts) / "nmr.exe", Path(scripts) / "nmr"])
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _install_path(*, dry_run: bool) -> dict:
    on_path = shutil.which("nmr")
    if on_path:
        if not _is_my_launcher(on_path):
            print(_t("desktop.hint.other_nmr_on_path", path=on_path))
        else:
            print(_t("desktop.msg.nmr_on_path", path=on_path))
        return {"added": False, "entry": str(Path(on_path).parent), "reason": "already-on-path"}
    launcher = _find_nmr_launcher()
    if launcher is None:
        raise DesktopError(_t("desktop.err.no_launcher"))
    entry = str(launcher.parent)
    value, kind = _read_user_path()
    if _path_contains(value, entry):
        print(_t("desktop.msg.user_path_has", entry=entry))
        return {"added": False, "entry": entry, "reason": "already-in-user-path"}
    if len(value) > 30000:
        raise DesktopError(_t("desktop.err.path_too_long", entry=entry))
    if dry_run:
        print(_t("desktop.dry_run.add_path", entry=entry))
        return {"added": True, "entry": entry, "dry_run": True}
    _write_user_path(_add_path_entry(value, entry), kind)
    print(_t("desktop.msg.added_path", entry=entry))
    print(_t("desktop.msg.reopen_terminal"))
    return {"added": True, "entry": entry}


def _uninstall_path(state_data: dict, *, dry_run: bool) -> dict:
    entry = str(state_data.get("entry") or "")
    if not entry:
        return {"removed": False, "reason": "no-record"}
    if not state_data.get("added"):
        return {"removed": False, "reason": "already-present"}
    value, kind = _read_user_path()
    if not _path_contains(value, entry):
        return {"removed": False, "reason": "not-found"}
    if dry_run:
        print(_t("desktop.dry_run.remove_path", entry=entry))
        return {"removed": True, "entry": entry, "dry_run": True}
    _write_user_path(_remove_path_entry(value, entry), kind)
    print(_t("desktop.msg.removed_path", entry=entry))
    return {"removed": True, "entry": entry}


# ---------------------------------------------------------------------------
# install / uninstall / status


def _install_icon_feature(state: dict, *, dry_run: bool, force: bool) -> None:
    icon = _ensure_icon(dry_run=dry_run)
    if dry_run:
        print(_t("desktop.dry_run.use_icon", icon=icon))
        print(_t("desktop.dry_run.create_shortcut", path=_shortcut_path()))
        return
    try:
        record = _create_shortcut(icon, force=force)
    except DesktopPowerShellError as e:
        print(_t("desktop.warn.prefix", err=e), file=sys.stderr)
        print(_t("desktop.warn.fallback_cmd"), file=sys.stderr)
        record = _create_cmd_fallback(icon)
    if record.get("kind") == "lnk":
        removed_cmd = _remove_legacy_cmd()
        if removed_cmd is not None:
            record["legacy_cmd_removed"] = str(removed_cmd)
            print(_t("desktop.msg.removed_legacy_cmd", path=removed_cmd))
    _set_feature_state(state, FEATURE_ICON, record)
    print(_t("desktop.msg.installed_launcher", path=record.get("path")))


def _install_startup_feature(state: dict, *, dry_run: bool, force: bool) -> None:
    path = _startup_shortcut_path()
    if dry_run:
        print(_t("desktop.dry_run.create_startup", path=path))
        return
    try:
        record = _create_shortcut(_ensure_icon(), force=force, path=path)
    except DesktopPowerShellError as e:
        raise DesktopError(str(e)) from e
    state.setdefault("features", {})[FEATURE_STARTUP] = record


def _uninstall_startup_feature(state: dict, *, dry_run: bool) -> str:
    path = _startup_shortcut_path()
    if dry_run:
        if path.is_file() and _shortcut_owner(_read_shortcut(path)) == OWNER_OTHER:
            print(_t("desktop.dry_run.skip_other_startup", path=path))
            return "skipped-other"
        print(_t("desktop.dry_run.remove_startup", path=path))
        return "removed"
    if path.is_file():
        owner = _shortcut_owner(_read_shortcut(path))
        if owner == OWNER_MINE:
            try:
                path.unlink()
                print(_t("skill.cli.removed", path=path))
            except OSError as e:
                print(_t("desktop.warn.delete_failed", path=path, err=e), file=sys.stderr)
        elif owner == OWNER_OTHER:
            print(_t("desktop.skip.other_startup", path=path))
        else:
            print(_t("desktop.skip.foreign_startup", path=path))
    else:
        print(_t("desktop.msg.no_startup"))
    # 只有真的不在了才从清单里移除；还在（被跳过）就留着，status 才说实话
    if not path.is_file():
        _drop_feature_state(state, FEATURE_STARTUP)
        return "removed"
    return "skipped-other" if _shortcut_owner(_read_shortcut(path)) == OWNER_OTHER else "skipped-foreign"


def _uninstall_icon_feature(
    state: dict, *, dry_run: bool, force: bool
) -> str:
    shortcut = _shortcut_path()
    if dry_run:
        if shortcut.is_file() and not force and _shortcut_owner(_read_shortcut(shortcut)) == OWNER_OTHER:
            print(_t("desktop.dry_run.skip_other_shortcut", path=shortcut))
            return "skipped-other"
        print(_t("desktop.dry_run.remove_shortcut", path=shortcut))
        print(_t("desktop.dry_run.remove_legacy_cmd", path=_legacy_cmd_path()))
        return "removed"
    removed = _delete_shortcut(force=force)
    for path in removed:
        print(_t("skill.cli.removed", path=path))
    if not removed and not _shortcut_path().is_file():
        print(_t("desktop.msg.no_shortcut"))
    # .lnk 还在（被跳过）就留在清单里；.cmd 回退入口按内容判断，不是我们的删不掉也不该记
    if _shortcut_path().is_file():
        return "skipped-other" if _shortcut_owner(_read_shortcut(_shortcut_path())) == OWNER_OTHER else "skipped-foreign"
    _drop_feature_state(state, FEATURE_ICON)
    return "removed" if removed else "absent"


def _install_context_menu_feature(
    state: dict, *, dry_run: bool, force: bool
) -> None:
    icon = _ensure_icon(dry_run=dry_run)
    record = _install_context_menu(icon, dry_run=dry_run, force=force)
    if not dry_run:
        _set_feature_state(state, FEATURE_CONTEXT_MENU, record)
        print(_t("desktop.msg.installed_menu"))
        print(_t("desktop.msg.win11_menu_hint"))
    else:
        print(_t("desktop.dry_run.install_menu_summary"))


def _uninstall_context_menu_feature(
    state: dict, *, dry_run: bool, force: bool
) -> str:
    record = _uninstall_context_menu(dry_run=dry_run, force=force)
    if any(_verb_owner(_Registry(), k) == OWNER_OTHER for k in record["skipped"]):
        return "skipped-other"
    if dry_run:
        return "removed"
    if not _Registry().exists(_context_verbs()[0]):
        _drop_feature_state(state, FEATURE_CONTEXT_MENU)
    if not record["removed"] and not record["skipped"]:
        print(_t("desktop.msg.no_menu"))
        return "absent"
    return "removed" if record["removed"] else "skipped-foreign"


def _install_path_feature(state: dict, *, dry_run: bool) -> None:
    record = _install_path(dry_run=dry_run)
    if not dry_run:
        _set_feature_state(state, FEATURE_PATH, record)


def _uninstall_path_feature(
    state: dict, *, dry_run: bool
) -> None:
    record = _uninstall_path(_feature_state(state, FEATURE_PATH), dry_run=dry_run)
    if not dry_run:
        _drop_feature_state(state, FEATURE_PATH)
    if not record.get("removed") and record.get("reason") not in {
        "no-record",
        "already-present",
        "not-found",
    }:
        print(_t("desktop.msg.path_not_removed", reason=record.get("reason")))
    return "removed" if record.get("removed") else "absent"


def install(features: list[str], *, dry_run: bool = False, force: bool = False) -> int:
    _require_windows()
    ordered = [f for f in ALL_FEATURES if f in features]
    state = _load_state()
    errors: list[str] = []
    installed: list[str] = []
    owner = str(state.get("executable") or "")
    if state.get("features") and owner and not _same_install(owner, sys.executable):
        print(_t("desktop.hint.takeover_install", owner=owner, current=sys.executable))
    needs_icon = FEATURE_ICON in ordered or FEATURE_CONTEXT_MENU in ordered or FEATURE_STARTUP in ordered
    icon = _ensure_icon(dry_run=dry_run) if needs_icon else None
    for feature in ordered:
        try:
            if feature == FEATURE_ICON:
                _install_icon_feature(state, dry_run=dry_run, force=force)
            elif feature == FEATURE_CONTEXT_MENU:
                _install_context_menu_feature(state, dry_run=dry_run, force=force)
            elif feature == FEATURE_PATH:
                _install_path_feature(state, dry_run=dry_run)
            elif feature == FEATURE_STARTUP:
                _install_startup_feature(state, dry_run=dry_run, force=force)
            installed.append(feature)
        except DesktopConflict as e:
            errors.append(f"{feature}: {e}")
        except DesktopError as e:
            errors.append(f"{feature}: {e}")
        except OSError as e:
            errors.append(f"{feature}: {e}")
    if not dry_run and installed:
        state["last_install_at"] = _now()
        # 接管：从此桌面集成指向本安装（最后一次 install 为准）
        state["executable"] = sys.executable or owner
        _save_state(state)
        if needs_icon and icon is not None and not errors:
            _cleanup_icons(keep=icon, also_keep=_referenced_icons())
    if errors:
        for error in errors:
            print(_t("cli.err.prefix", err=error), file=sys.stderr)
        return 1
    if dry_run:
        print(_t("desktop.msg.dry_run_no_write"))
        return 0
    if not installed:
        print(_t("desktop.msg.nothing_installed"))
        return 1
    print(_t("desktop.msg.installed_list", features=", ".join(installed)))
    return 0


def _confirm_uninstall(features: list[str]) -> bool:
    if not sys.stdin or not getattr(sys.stdin, "isatty", lambda: False)():
        return False
    answer = input(_t("desktop.prompt.uninstall", features=", ".join(features))).strip().lower()
    return answer in {"y", "yes"}


def uninstall(
    features: list[str],
    *,
    dry_run: bool = False,
    yes: bool = False,
    force: bool = False,
) -> int:
    _require_windows()
    ordered = [f for f in ALL_FEATURES if f in features]
    if not dry_run and not yes and not _confirm_uninstall(ordered):
        if not sys.stdin or not getattr(sys.stdin, "isatty", lambda: False)():
            print(_t("desktop.err.noninteractive_yes"), file=sys.stderr)
            return 1
        print(_t("desktop.msg.cancelled"))
        return 0
    state = _load_state()
    if not ordered:
        print(_t("desktop.msg.no_uninstall_features"))
        return 1
    owner = str(state.get("executable") or "")
    foreign_manifest = bool(state.get("features")) and bool(owner) and not _same_install(owner, sys.executable)
    if foreign_manifest:
        if force:
            print(_t("desktop.hint.foreign_force", owner=owner), file=sys.stderr)
        else:
            print(_t("desktop.hint.foreign_keep", owner=owner, current=sys.executable), file=sys.stderr)
    errors: list[str] = []
    skipped_other: list[str] = []
    # Remove menu/shortcut before the icon file they reference.
    for feature in ordered:
        try:
            if feature == FEATURE_CONTEXT_MENU:
                outcome = _uninstall_context_menu_feature(state, dry_run=dry_run, force=force)
            elif feature == FEATURE_ICON:
                outcome = _uninstall_icon_feature(state, dry_run=dry_run, force=force)
            elif feature == FEATURE_PATH:
                outcome = _uninstall_path_feature(state, dry_run=dry_run)
            elif feature == FEATURE_STARTUP:
                outcome = _uninstall_startup_feature(state, dry_run=dry_run)
            else:  # pragma: no cover - parse_features guarantees a known name
                outcome = "absent"
            if outcome == "skipped-other":
                skipped_other.append(feature)
        except DesktopError as e:
            errors.append(f"{feature}: {e}")
        except OSError as e:
            errors.append(f"{feature}: {e}")
    if dry_run:
        print(_t("desktop.msg.dry_run_no_mod"))
        return 0
    remaining = set(state.get("features", {}))
    _save_state(state)
    if not remaining:
        _cleanup_icons(keep=None, also_keep=_referenced_icons())
        try:
            _state_path().unlink(missing_ok=True)
        except OSError:
            pass
        try:
            _icon_dir().rmdir()
        except OSError:
            pass
    if errors:
        for error in errors:
            print(_t("cli.err.prefix", err=error), file=sys.stderr)
        print(_t("desktop.msg.uninstall_incomplete"))
        return 1
    if skipped_other:
        print(_t("desktop.msg.skipped_other", items=", ".join(skipped_other)), file=sys.stderr)
        return 1
    print(_t("desktop.msg.uninstall_done"))
    return 0


def _status_icon(state: dict) -> dict:
    shortcut = _shortcut_path()
    info = _read_shortcut(shortcut) if shortcut.is_file() else None
    owner = _shortcut_owner(info) if info else OWNER_FOREIGN
    legacy = _legacy_cmd_path()
    legacy_ours = False
    if legacy.is_file():
        try:
            legacy_ours = "notemanager.cli" in legacy.read_text(
                encoding="utf-8", errors="ignore"
            ).lower()
        except OSError:
            legacy_ours = False
    return {
        "installed": owner == OWNER_MINE or legacy_ours,
        "owner": owner,
        "target": str((info or {}).get("target", "")),
        "shortcut": str(shortcut),
        "exists": shortcut.is_file(),
        "shortcut_exists": shortcut.is_file(),
        "shortcut_matches": owner == OWNER_MINE,
        "legacy_cmd": str(legacy),
        "legacy_cmd_ours": legacy_ours,
    }


def _status_context_menu() -> dict:
    reg = _Registry()
    installed = _context_menu_installed()
    owner = _verb_owner(reg, _context_verbs()[0]) if installed else OWNER_FOREIGN
    command = _context_menu_command() if installed else ""
    return {
        "installed": len(installed) == len(_CONTEXT_EXTS) and owner == OWNER_MINE,
        "owner": owner,
        "command": command,
        "exists": bool(installed),
        "extensions": installed,
        "missing": [ext for ext in _CONTEXT_EXTS if ext not in installed],
    }


def _status_startup() -> dict:
    path = _startup_shortcut_path()
    info = _read_shortcut(path) if path.is_file() else None
    owner = _shortcut_owner(info) if info else OWNER_FOREIGN
    return {
        "installed": path.is_file() and owner == OWNER_MINE,
        "owner": owner,
        "path": str(path),
        "exists": path.is_file(),
    }


def _status_path(state: dict) -> dict:
    data = _feature_state(state, FEATURE_PATH)
    entry = str(data.get("entry") or "")
    try:
        value, _kind = _read_user_path()
    except DesktopError:
        value = ""
    on_path = shutil.which("nmr")
    in_user_path = bool(entry and _path_contains(value, entry)) if value else False
    launcher = (Path(entry) / "nmr.cmd") if entry else (Path(on_path) if on_path else None)
    if _is_my_launcher(launcher):
        launcher_owner = OWNER_MINE
    else:
        launcher_owner = OWNER_OTHER if (entry or on_path) else OWNER_FOREIGN
    # 没有记录在清单里的 PATH 条目不算“已安装的集成项”，只是环境里碰巧有 nmr
    owner = launcher_owner if entry else OWNER_FOREIGN
    return {
        "installed": in_user_path,
        "owner": owner,
        "launcher_owner": launcher_owner,
        "exists": bool(entry),
        "entry": entry,
        "in_user_path": in_user_path,
        "nmr": on_path or "",
    }


def status(as_json: bool = False) -> int:
    _require_windows()
    state = _load_state()
    report = {
        "app_version": __version__,
        "state_file": str(_state_path()),
        "owner": str(state.get("executable") or ""),
        "features": {
            FEATURE_ICON: _status_icon(state),
            FEATURE_CONTEXT_MENU: _status_context_menu(),
            FEATURE_PATH: _status_path(state),
            FEATURE_STARTUP: _status_startup(),
        },
    }
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    icon = report["features"][FEATURE_ICON]
    menu = report["features"][FEATURE_CONTEXT_MENU]
    path = report["features"][FEATURE_PATH]
    startup = report["features"][FEATURE_STARTUP]
    print(_t("desktop.status.header", version=__version__))
    lbl_icon = _t("desktop.status.item_icon")
    lbl_menu = _t("desktop.status.item_menu")
    lbl_startup = _t("desktop.status.item_startup")
    lbl_path = _t("desktop.status.item_path")
    items = {lbl_icon: icon, lbl_menu: menu, lbl_startup: startup, lbl_path: path}
    present = {k: v["owner"] for k, v in items.items() if v["owner"] != OWNER_FOREIGN or v.get("exists")}
    mine = [k for k, v in present.items() if v == OWNER_MINE]
    other = [k for k, v in present.items() if v == OWNER_OTHER]
    if mine and not other:
        print(_t("desktop.status.owner_mine"))
    elif other and not mine:
        points_to = icon["target"] or _interpreter_in_command(menu["command"]) or report["owner"]
        print(_t("desktop.status.owner_other", target=points_to))
    elif mine and other:
        print(_t("desktop.status.owner_mixed", mine=", ".join(mine), other=", ".join(other)))

    def _line(name: str, item: dict, points_to: str = "") -> None:
        if item["owner"] == OWNER_OTHER:
            arrow = f" → {points_to}" if points_to else ""
            print(_t("desktop.status.line_other", name=name, arrow=arrow))
        elif item["owner"] == OWNER_FOREIGN and item.get("exists"):
            print(_t("desktop.status.line_foreign", name=name))
        else:
            st = _t("desktop.status.installed" if item["installed"] else "desktop.status.not_installed")
            print(f"  {name}: {st}")

    if icon["shortcut_matches"]:
        print(_t("desktop.status.icon_lnk"))
    elif icon["legacy_cmd_ours"]:
        print(_t("desktop.status.icon_legacy_cmd"))
    else:
        _line(lbl_icon, icon, icon["target"])
    if icon["shortcut_exists"]:
        print(f"    {icon['shortcut']}")
    if menu["owner"] == OWNER_OTHER:
        print(_t("desktop.status.menu_other", exe=_interpreter_in_command(menu["command"])))
    else:
        st_menu = _t("desktop.status.installed" if menu["installed"] else "desktop.status.not_installed")
        exts = ""
        if menu["extensions"]:
            exts = (f" ({', '.join(menu['extensions'])})" if i18n.get_language() == "en"
                    else f"（{', '.join(menu['extensions'])}）")
        print(_t("desktop.status.menu_line", state=st_menu, exts=exts))
    if menu["missing"]:
        print(_t("desktop.status.menu_missing", missing=", ".join(menu["missing"])))
    _line(lbl_startup, startup)
    if startup["exists"]:
        print(f"    {startup['path']}")
    whose = _t("desktop.status.whose_other") if path["launcher_owner"] == OWNER_OTHER else ""
    if path["entry"]:
        st_path = _t("desktop.status.path_included" if path["in_user_path"] else "desktop.status.path_excluded")
        print(_t("desktop.status.path_line", state=st_path, entry=path["entry"], whose=whose))
    elif path["nmr"]:
        print(f"  nmr: {path['nmr']}{whose}")
    print(_t("desktop.status.manifest", path=report["state_file"]))
    return 0

# ---------------------------------------------------------------------------
# context-menu invocation


def _show_error(message: str) -> None:
    _log(message)
    if sys.stderr is not None and getattr(sys.stderr, "isatty", lambda: False)():
        print(message, file=sys.stderr)
        return
    if os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
        except Exception:
            pass


def _open_url(url: str) -> None:
    # Reuse the current browser window/tab when possible.  The normal path
    # targets the main NoteManager page via SSE and does not open anything.
    try:
        opened = webbrowser.open(url, new=0)
    except Exception:
        opened = False
    if not opened and hasattr(os, "startfile"):
        try:
            os.startfile(url)  # type: ignore[attr-defined]
        except OSError:
            pass


def _invoke_view(path: str, *, force_temp: bool) -> int:
    from notemanager.cli import (
        _ensure_daemon,
        _get_daemon_port,
        _get_daemon_socket_path,
        DEFAULT_WEB_PORT,
    )
    from notemanager.daemon import get_daemon_web_port
    from notemanager.protocol import send_command

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise DesktopError(_t("desktop.err.file_missing", path=source))
    if source.suffix.lower() not in _SOURCE_SUFFIXES:
        raise DesktopError(_t("desktop.err.unsupported_ext"))
    if not _ensure_daemon(timeout_seconds=60):
        raise DesktopError(_t("desktop.err.daemon_timeout", log=_log_path()))
    payload = {"cmd": "view", "file": str(source), "prefer_active": True}
    if force_temp:
        payload["temp"] = True
    try:
        resp = send_command(
            payload,
            port=_get_daemon_port(),
            timeout=8,
            socket_path=_get_daemon_socket_path(),
        )
    except (ConnectionError, TimeoutError) as e:
        raise DesktopError(_t("desktop.err.daemon_connect", err=e)) from e
    if not resp.get("ok"):
        raise DesktopError(str(resp.get("error") or _t("desktop.err.view_failed")))
    web_port = resp.get("web_port") or get_daemon_web_port() or DEFAULT_WEB_PORT
    url = resp.get("new_url") or resp.get("url")
    if resp.get("new_client_id") and url:
        full_url = f"http://localhost:{web_port}{url}"
        _open_url(full_url)
        _log(_t("cli.win.opened_browser", url=full_url))
        return 0
    if resp.get("delivered") or resp.get("reused"):
        _log(str(resp.get("message") or f"{_t('cli.win.sent_view')}: {source}"))
        return 0
    if url:
        # 旧版 daemon 的响应（新版在 daemon 里就已决定 new_url / 复用）：按原样打开
        full_url = f"http://localhost:{web_port}{url}"
        _open_url(full_url)
        _log(_t("cli.win.opened_browser", url=full_url))
        return 0
    raise DesktopError(str(resp.get("message") or _t("cli.win.none_available")))


def invoke(action: str, path: str) -> int:
    try:
        if os.name != "nt":
            raise DesktopError(_t("desktop.err.invoke_windows_only"))
        if action == "open":
            return _invoke_view(path, force_temp=False)
        if action == "temp":
            return _invoke_view(path, force_temp=True)
        raise DesktopError(_t("desktop.err.unknown_verb", action=action))
    except DesktopError as e:
        _show_error(_t("desktop.dlg.cannot_open", path=path, err=e, log=_log_path()))
        return 1
    except Exception as e:  # pragma: no cover - defensive for pythonw
        _log(traceback.format_exc())
        _show_error(_t("desktop.dlg.unexpected_err", path=path, err=e, log=_log_path()))
        return 1


# ---------------------------------------------------------------------------
# CLI entry point


def run(args) -> int:
    if os.name != "nt":
        print(_t("desktop.msg.windows_only"))
        return 0
    action = getattr(args, "desktop_action", None)
    try:
        if action is None:
            print(_t("desktop.hint.bare_command"))
            return install([FEATURE_ICON])
        if action == "install":
            features = parse_features(getattr(args, "features", "all"))
            return install(
                features,
                dry_run=bool(getattr(args, "dry_run", False)),
                force=bool(getattr(args, "force", False)),
            )
        if action == "uninstall":
            features = parse_features(getattr(args, "features", "all"))
            return uninstall(
                features,
                dry_run=bool(getattr(args, "dry_run", False)),
                yes=bool(getattr(args, "yes", False)),
                force=bool(getattr(args, "force", False)),
            )
        if action == "status":
            return status(as_json=bool(getattr(args, "json", False)))
        if action == "icon":
            return export_icon(getattr(args, "output", "notemanager.ico"))
        if action == "invoke":
            return invoke(
                str(getattr(args, "action", "")),
                str(getattr(args, "path", "")),
            )
        raise DesktopError(_t("desktop.err.unknown_subcmd", action=action))
    except DesktopError as e:
        print(_t("cli.err.prefix", err=e), file=sys.stderr)
        return 1
