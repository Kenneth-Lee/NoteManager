"""Launch a local editor for a source file shown in the Web UI.

The default target is gvim (MacVim on macOS).  A user-supplied ``editor``
configuration can override it with an argv template; ``{file}`` and ``{dir}``
are substituted without going through a shell.
"""

from __future__ import annotations

import glob
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

_SOURCE_SUFFIXES = {".md", ".rst", ".txt"}


def _find_windows_gvim() -> str | None:
    for name in ("gvim", "gvim.exe"):
        exe = shutil.which(name)
        if exe and Path(exe).suffix.lower() == ".exe":
            return exe
    roots = []
    for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        root = os.environ.get(key)
        if root:
            roots.append(root)
    patterns = (
        ("Vim", "vim*", "gvim.exe"),
        ("Vim", "*", "gvim.exe"),
        ("Programs", "Vim", "vim*", "gvim.exe"),
        ("Programs", "Vim", "*", "gvim.exe"),
    )
    found: list[str] = []
    for root in roots:
        for pattern in patterns:
            found.extend(glob.glob(os.path.join(root, *pattern)))
    existing = [p for p in found if Path(p).is_file()]
    return sorted(existing)[-1] if existing else None


def _macvim_app_binary() -> str | None:
    candidates = [
        Path("/Applications/MacVim.app/Contents/bin/mvim"),
        Path.home() / "Applications" / "MacVim.app" / "Contents" / "bin" / "mvim",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _default_editor_tokens() -> tuple[list[str] | None, str | None]:
    """Return default argv tokens (with a ``{file}`` placeholder) and an error."""
    if sys.platform == "win32":
        exe = _find_windows_gvim()
        if not exe:
            return None, (
                "未找到 gvim.exe。请安装 gvim，或在 ~/.NoteManager/config.json "
                '中配置 "editor": ["gvim.exe", "{file}"]'
            )
        return [exe, "{file}"], None

    if sys.platform == "darwin":
        gvim = shutil.which("gvim")
        if gvim:
            return [gvim, "{file}"], None
        mvim = shutil.which("mvim") or _macvim_app_binary()
        if mvim:
            return [mvim, "{file}"], None
        if Path("/Applications/MacVim.app").exists():
            return ["open", "-a", "MacVim", "{file}"], None
        return None, (
            "未找到 gvim 或 MacVim。请安装 MacVim/gvim，或在 "
            '~/.NoteManager/config.json 中配置 "editor"'
        )

    # Linux and other POSIX desktops: gvim needs an X11/Wayland session.
    gvim = shutil.which("gvim")
    if not gvim:
        return None, (
            "未找到 gvim。请安装 gvim，或在 ~/.NoteManager/config.json "
            '中配置 "editor": ["gvim", "{file}"]'
        )
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None, (
            "没有可用的图形会话（DISPLAY / WAYLAND_DISPLAY 未设置），"
            "无法启动 gvim；请从桌面终端启动 daemon"
        )
    return [gvim, "{file}"], None


def _parse_editor_config(config) -> tuple[list[str] | None, str | None]:
    if config is None:
        return None, None
    if isinstance(config, str):
        text = config.strip()
        if not text:
            return [], None
        try:
            tokens = shlex.split(text, posix=(os.name != "nt"))
        except ValueError as e:
            return None, f"editor 配置无法解析: {e}"
        if os.name == "nt":
            # shlex(posix=False) keeps surrounding quotes on Windows tokens.
            cleaned = []
            for token in tokens:
                if len(token) >= 2 and token[0] == token[-1] and token[0] in ('"', "'"):
                    token = token[1:-1]
                cleaned.append(token)
            tokens = cleaned
        return tokens, None
    if isinstance(config, (list, tuple)):
        return [str(item) for item in config], None
    return None, 'editor 配置必须是字符串或字符串数组，例如 ["gvim", "{file}"]'


def _substitute(tokens: list[str], abs_path: str) -> list[str]:
    dir_path = str(Path(abs_path).parent)
    used_file = False
    out: list[str] = []
    for token in tokens:
        if "{file}" in token:
            used_file = True
        replaced = token.replace("{file}", abs_path).replace("{dir}", dir_path)
        if replaced:
            out.append(replaced)
    if not used_file:
        out.append(abs_path)
    return out


def _resolve_executable(exe: str) -> tuple[str | None, str | None]:
    """把命令名解析成能直接交给 Popen 的可执行文件路径。

    Windows 上 ``code`` 实际是 ``code.cmd``：``shutil.which`` 按 PATHEXT 能找到它，但
    ``CreateProcess`` 自己搜索时只补 ``.exe``——以前只用 which 做"检查"、启动时仍传裸的
    ``code``，结果检查通过、启动报 ``[WinError 2] 系统找不到指定的文件``。现在把 which
    解析到的绝对路径真正用上；找不到时给出带平台提示的说明。
    """
    if not exe:
        return None, "编辑器命令为空"
    if Path(exe).is_file():
        # 保持用户写的路径（不 resolve：/bin/echo 这类符号链接不该被改写成 /usr/bin/echo）
        return str(Path(exe).absolute()), None
    found = shutil.which(exe)
    if found:
        return found, None
    if os.name == "nt":
        return None, (f"找不到编辑器命令: {exe}（PATH 里没有 {exe}.exe / {exe}.cmd；"
                      f"VS Code 需在安装时勾选“添加到 PATH”并重新登录，或直接写完整路径，"
                      f"如 C:\\Users\\<用户名>\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe）")
    return None, f"找不到编辑器命令: {exe}（不在 PATH 中；可用 which 检查，或写完整路径）"


def _is_cmd_script(exe: str) -> bool:
    return os.name == "nt" and exe.lower().endswith((".cmd", ".bat"))


def _wrap_cmd_script(command: list[str]) -> list[str]:
    """Windows 的 .cmd/.bat 经 cmd.exe 执行；cmd /c 对引号有自己的剥离规则（首尾引号会被
    剥掉），所以把整段再包一层引号。这是 VS Code / npm 等自己生成 .cmd 启动器的通行做法。"""
    inner = subprocess.list2cmdline(command)
    if inner.startswith('"'):
        inner = '"' + inner + '"'
    return ["cmd.exe", "/d", "/c", inner]


def _friendly_launch_error(e: BaseException, exe: str) -> str:
    """把 Popen 的异常翻译成用户能行动的说明，而不是一句 "[WinError N] …"。"""
    text = str(e).strip() or repr(e)
    getattr_e = getattr(e, "winerror", None)
    code = getattr_e if getattr_e is not None else None
    hints = {
        2: "系统找不到可执行文件——命令名可能没在 PATH 里，或写的是 .cmd/.bat 却没走 cmd.exe",
        3: "路径不存在——检查编辑器路径和要打开的文件",
        5: "拒绝访问——没有执行权限，或杀毒软件拦截",
        87: "参数无效——路径里可能有无法处理的字符（引号、&、^ 等）",
        193: "不是有效的可执行文件——.cmd/.bat 需要通过 cmd.exe 启动，或请改用真正的 .exe",
        123: "文件名、目录名或卷标语法不正确——路径里有非法字符",
    }
    hint = hints.get(code, "") if isinstance(code, int) else ""
    return f"启动编辑器失败（{exe}）：{text}" + (f"。{hint}" if hint else "")


def build_editor_command(
    editor_config, file_path: str | Path,
) -> tuple[list[str] | None, str | None]:
    """Build the argv for opening *file_path*, or return an error."""
    abs_path = str(Path(file_path).expanduser().resolve())

    if editor_config is not None:
        tokens, err = _parse_editor_config(editor_config)
        if err:
            return None, err
        if not tokens:
            return None, "editor 配置为空"
        command = _substitute(tokens, abs_path)
        if not command:
            return None, "editor 配置为空"
        exe, err = _resolve_executable(command[0])
        if err:
            return None, err
        command[0] = exe
        return command, None

    tokens, err = _default_editor_tokens()
    if err:
        return None, err
    if not tokens:
        return None, "未找到可用的编辑器"
    return _substitute(tokens, abs_path), None


def launch_editor(command: list[str], file_path: str | Path) -> dict:
    """Start the editor detached and return immediately."""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        return {"ok": False, "error": f"文件不存在: {path}"}

    kwargs = {
        "cwd": str(path.parent),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        kwargs["start_new_session"] = True

    exe_display = Path(command[0]).name
    if _is_cmd_script(command[0]):
        command = _wrap_cmd_script(command)
    try:
        proc = subprocess.Popen(command, **kwargs)
    except Exception as e:  # noqa: BLE001 — 启动阶段的任何异常都要变成用户能行动的说明
        return {"ok": False, "error": _friendly_launch_error(e, exe_display)}
    return {
        "ok": True,
        "editor": exe_display,
        "file": str(path),
        "pid": getattr(proc, "pid", None),
    }


def open_in_editor(editor_config, file_path: str | Path) -> dict:
    """Build and launch the configured/default editor for *file_path*."""
    command, err = build_editor_command(editor_config, file_path)
    if err:
        return {"ok": False, "error": err}
    assert command is not None
    return launch_editor(command, file_path)


def _default_opener_tokens() -> list[str]:
    """系统默认打开方式（没给该扩展名配置编辑器时的退路）。"""
    if os.name == "nt":
        return ["cmd", "/c", "start", "", "{file}"]
    if sys.platform == "darwin":
        return ["open", "{file}"]
    return ["xdg-open", "{file}"]


def build_asset_command(image_editors_cfg, file_path: str | Path) -> tuple[list[str], str | None]:
    """按扩展名选编辑器：``image_editors`` 是 {".drawio": "drawio" | ["app", "{file}"], ".svg": …}。

    匹配先试完整后缀（``.drawio.svg``）再试普通后缀（``.svg``）；都没有就用系统默认程序。
    返回 (argv, 用了哪种来源的说明)。
    """
    path = Path(file_path).expanduser().resolve()
    name = path.name.lower()
    candidates = []
    dot = name.find(".")
    if dot >= 0:
        candidates.append(name[dot:])            # 全部后缀，如 .drawio.svg
    candidates.append(path.suffix.lower())        # 普通后缀
    cfg = image_editors_cfg if isinstance(image_editors_cfg, dict) else {}
    for ext in candidates:
        if ext in cfg:
            tokens, err = _parse_editor_config(cfg[ext])
            if err:
                return None, f"image_editors[{ext!r}] {err}"
            command = _substitute(tokens, str(path))
            exe, err = _resolve_executable(command[0])
            if err:
                return None, f"{err}（image_editors[{ext!r}]）"
            command[0] = exe
            return command, f"image_editors[{ext!r}]"
    tokens = _default_opener_tokens()
    return _substitute(tokens, str(path)), "系统默认程序"


def open_asset(image_editors_cfg, file_path: str | Path) -> dict:
    """用配置的外部编辑器（或系统默认程序）打开一个图片/资源文件。"""
    command, source = build_asset_command(image_editors_cfg, file_path)
    if isinstance(source, str) and command is None:
        return {"ok": False, "error": source}
    assert command is not None
    result = launch_editor(command, file_path)
    result["via"] = source
    return result
