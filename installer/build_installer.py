#!/usr/bin/env python3
"""生成 Windows 安装程序的 staging 目录（并在有 Inno Setup 时编译出 Setup.exe）。

设计见 docs/windows-installer.md。原则：

- 永远使用自带的私有 Python（官方 Windows embeddable package），**不看、不碰**用户的 Python
  环境：不改系统 PATH、不写注册表关联、不装 pip。
- 依赖全是纯 Python：在构建机上 ``pip download`` 成 wheel，安装时直接解压进私有 Python 的
  ``Lib/site-packages``，整个安装离线完成。
- 桌面集成（图标 / 右键菜单 / 用户 PATH / 登录自启）**不由安装程序自己做**，而是安装后用
  私有解释器执行 ``nmr desktop install``——与 pip/uv 用户走同一套机制，互不踩脚（归属规则见
  desktop.py）。

构建机只需要一个带 pip 的 Python（3.10+）；不需要额外安装 build 等打包工具。

用法（Windows 构建机或 CI；Linux/macOS 也能跑到 staging 完成，只是没有 iscc 不能编译）：

    python installer/build_installer.py            # staging + 尝试编译
    python installer/build_installer.py --no-compile
    python installer/build_installer.py --fresh    # 清空 staging 重新来

目录结构（staging，全部会被打进安装包）::

    stage/
      python/            embeddable Python + Lib/site-packages（依赖 + notemanager 本体）
      python/nmr.cmd     CLI 入口（控制台）：%~dp0python.exe -m notemanager.cli %*
      python/NoteManager.cmd  图形入口（无控制台）：pythonw.exe -m notemanager.cli launch
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGE = HERE / "stage"

# 私有运行时：固定版本，校验哈希；升级时随 NoteManager 发版一起改这里
PYTHON_VER = "3.12.7"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VER}/python-{PYTHON_VER}-embed-amd64.zip"
PYTHON_SHA256 = "0d57bb6cb078b74d23dbfe91f77d6780d45bed328911609f1f7ee2ba1606bf44"

# 运行依赖（与 pyproject.toml 的 dependencies 一致；全是纯 Python，win_amd64 用通用 wheel）
DEPS = ["docutils>=0.20", "Markdown>=3.4", "pygments>=2.14", "watchdog>=3.0"]
TARGET_PLATFORM = "win_amd64"

NM_CMD = r"""@echo off
rem NoteManager CLI（安装程序自带的私有 Python，不影响系统里的 Python）
setlocal
set "NMR_LAUNCHER_DIR=%~dp0"
"%~dp0python.exe" -m notemanager.cli %*
endlocal
"""

LAUNCH_CMD = r"""@echo off
rem NoteManager 图形入口：无控制台窗口，启动 daemon 并打开浏览器
setlocal
set "NMR_LAUNCHER_DIR=%~dp0"
start "" "%~dp0pythonw.exe" -m notemanager.cli launch %*
endlocal
"""


def log(msg: str) -> None:
    print(f"[installer] {msg}")


def run(cmd: list[str], **kw) -> None:
    log("$ " + " ".join(str(c) for c in cmd))
    try:
        subprocess.run(cmd, check=True, **kw)
    except subprocess.CalledProcessError as e:
        # 子命令自己的输出已经原样打在终端上了，这里只收尾，不再叠一屏 traceback
        raise SystemExit(f"命令失败（退出码 {e.returncode}）：{' '.join(str(c) for c in cmd)}") from None
    except OSError as e:
        raise SystemExit(f"无法启动命令 {cmd[0]}：{e}") from None


def check_prerequisites() -> None:
    """开工前先确认工具链，别等下载完十几兆才发现缺东西。"""
    if sys.version_info < (3, 10):
        raise SystemExit(f"需要 Python 3.10+，当前是 {sys.version.split()[0]}（{sys.executable}）")
    try:
        probe = subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except OSError as e:
        raise SystemExit(f"无法启动 pip：{e}") from None
    if probe.returncode != 0:
        raise SystemExit(
            f"这个 Python 没有 pip（{sys.executable}），构建脚本依赖 pip 下载依赖和打包。"
            "换一个带 pip 的 Python，或先 python -m ensurepip。"
        )
    log(f"构建解释器: {sys.executable}（{sys.version.split()[0]}），{probe.stdout.strip()}")


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_embeddable(cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    zip_path = cache_dir / f"python-{PYTHON_VER}-embed-amd64.zip"
    if not zip_path.is_file() or sha256_of(zip_path) != PYTHON_SHA256:
        log(f"下载 embeddable Python {PYTHON_VER} …")
        tmp = zip_path.with_suffix(".part")
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as resp, tmp.open("wb") as out:
            shutil.copyfileobj(resp, out)
        if sha256_of(tmp) != PYTHON_SHA256:
            tmp.unlink(missing_ok=True)
            raise SystemExit(f"embeddable Python 哈希不符，拒绝使用：{PYTHON_URL}")
        tmp.replace(zip_path)
    return zip_path


def stage_python(zip_path: Path) -> None:
    py_dir = STAGE / "python"
    if py_dir.exists():
        shutil.rmtree(py_dir)
    py_dir.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(py_dir)
    # embeddable 包默认不看 site-packages、不 import site：打开这两个开关
    pth = next(py_dir.glob("python*._pth"))
    lines = [ln for ln in pth.read_text(encoding="utf-8").splitlines() if ln.strip()]
    for extra in ("Lib/site-packages", "import site"):
        if extra not in lines:
            lines.append(extra)
    pth.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (py_dir / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)
    log(f"私有 Python 就位: {py_dir}（{pth.name}: {lines[-2:]}）")


def download_wheels(wheel_dir: Path) -> list[Path]:
    wheel_dir.mkdir(parents=True, exist_ok=True)
    for old in wheel_dir.glob("*.whl"):
        old.unlink()
    cmd = [sys.executable, "-m", "pip", "download", "--dest", str(wheel_dir), "--only-binary=:all:",
           "--platform", TARGET_PLATFORM, "--python-version", ".".join(PYTHON_VER.split(".")[:2]), "--implementation", "cp",
           *DEPS]
    run(cmd)
    return sorted(wheel_dir.glob("*.whl"))


def build_own_wheel(dist_dir: Path) -> Path:
    """用 pip wheel 打包本体：pip 是脚本本来就依赖的，构建机不必再装 build 包。"""
    dist_dir.mkdir(parents=True, exist_ok=True)
    for old in dist_dir.glob("notemanager-*.whl"):
        old.unlink()
    run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--wheel-dir", str(dist_dir), str(ROOT)])
    wheels = sorted(dist_dir.glob("notemanager-*.whl"))
    if not wheels:
        raise SystemExit("没有构建出 notemanager 的 wheel")
    return wheels[-1]


def install_wheels(py_dir: Path, wheels: list[Path]) -> None:
    site = py_dir / "Lib" / "site-packages"
    for whl in wheels:
        log(f"解压 {whl.name}")
        with zipfile.ZipFile(whl) as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                # 过滤 .dist-info 里的脚本目录（Windows 的 exe 启动器我们自己写）
                if ".dist-info/" in info.filename and "/Scripts/" in info.filename:
                    continue
                zf.extract(info, site)
        # 解压时 zipfile 不做路径穿越检查之外的事，这里显式拒绝绝对路径/..
        for name in zipfile.ZipFile(whl).namelist():
            if name.startswith("/") or ".." in Path(name).parts:
                raise SystemExit(f"wheel 里有可疑路径: {whl.name}!{name}")


def check_sqlite_runtime(py_dir: Path) -> None:
    """确认私有 Python 自带可用的 sqlite3；Windows 上再实跑一次 FTS5。

    ``sqlite3`` 是 CPython 标准库的一部分，但 embeddable 包是手工裁剪的：漏掉
    ``_sqlite3.pyd`` 或 ``sqlite3.dll`` 时，装出来的 NoteManager 会在首次保存才
    报错。这里把“文件在”升级为“模块能导入、FTS5 能建表”。
    """
    for name in ("_sqlite3.pyd", "sqlite3.dll"):
        path = py_dir / name
        if not path.is_file():
            raise SystemExit(f"私有 Python 缺少 {name}，无法启用索引库: {path}")
    stdlib = next(py_dir.glob("python*[0-9].zip"), None)
    has_sqlite3_pkg = False
    if stdlib is not None:
        with zipfile.ZipFile(stdlib) as zf:
            has_sqlite3_pkg = any(name.startswith("sqlite3/") for name in zf.namelist())
    if not has_sqlite3_pkg:
        raise SystemExit(f"私有 Python 的 stdlib zip 缺少 sqlite3 包: {stdlib}")

    if os.name != "nt":
        log("sqlite3 文件布局检查通过；FTS5 实跑留到 Windows 构建机/CI")
        return
    probe = (
        "import sqlite3;"
        "con=sqlite3.connect(':memory:');"
        "con.execute('CREATE VIRTUAL TABLE t USING fts5(x)');"
        "con.execute(\"INSERT INTO t VALUES ('hello')\");"
        "assert con.execute(\"SELECT count(*) FROM t WHERE t MATCH 'hello'\").fetchone()[0] == 1;"
        "print(sqlite3.sqlite_version)"
    )
    result = subprocess.run(
        [str(py_dir / "python.exe"), "-c", probe],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise SystemExit(
            "私有 Python 的 sqlite3/FTS5 自检失败：\n"
            f"{result.stdout}\n{result.stderr}"
        )
    log(f"sqlite3/FTS5 自检通过（SQLite {result.stdout.strip()}）")


def write_launchers(py_dir: Path) -> None:
    (py_dir / "nmr.cmd").write_text(NM_CMD, encoding="utf-8", newline="\r\n")
    (py_dir / "notemanager.cmd").write_text(NM_CMD, encoding="utf-8", newline="\r\n")
    (py_dir / "NoteManager.cmd").write_text(LAUNCH_CMD, encoding="utf-8", newline="\r\n")
    log("启动器: nmr.cmd / notemanager.cmd（控制台）、NoteManager.cmd（无窗口）")


def copy_assets() -> None:
    # Inno 脚本需要的杂项：图标（desktop.py 也能从包内导出，这里直接给安装程序用）
    ico = ROOT / "notemanager" / "assets" / "notemanager.ico"
    if ico.is_file():
        shutil.copy2(ico, STAGE / "notemanager.ico")


def app_version() -> str:
    """从 notemanager/__init__.py 读 __version__（不 import：构建解释器未必装了本包）。"""
    text = (ROOT / "notemanager" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', text, re.M)
    if not match:
        raise SystemExit("无法从 notemanager/__init__.py 读取 __version__")
    return match.group(1)


def compile_inno() -> None:
    iscc = shutil.which("iscc") or shutil.which("ISCC")
    if not iscc:
        for cand in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                     Path("C:/Program Files (x86)/Inno Setup 6/ISCC.exe")):
            if cand.is_file():
                iscc = str(cand)
                break
    if not iscc:
        log("没有找到 Inno Setup（ISCC），跳过编译。安装 Windows 版 Inno Setup 6 后重跑，或看 docs/windows-installer.md。")
        return
    version = app_version()
    run([iscc, f"/DAppVersion={version}", str(HERE / "notemanager.iss")])
    setup = HERE / "out" / f"NoteManager-Setup-{version}.exe"
    if not setup.is_file():
        raise SystemExit(f"ISCC 返回成功但没有找到产物: {setup}")
    log(f"安装程序: {setup}（{setup.stat().st_size / 1024 / 1024:.1f} MB）")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-compile", action="store_true", help="只做 staging，不调用 ISCC")
    ap.add_argument("--fresh", action="store_true", help="清空 staging 后重来")
    ap.add_argument("--cache", default=str(HERE / "cache"), help="下载缓存目录")
    args = ap.parse_args()
    check_prerequisites()
    if args.fresh and STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True, exist_ok=True)
    cache = Path(args.cache)

    # 先打自己的 wheel：最快暴露工具链/网络问题，不用等大文件下载完
    own = build_own_wheel(cache / "dist")
    zip_path = fetch_embeddable(cache)
    stage_python(zip_path)
    wheels = download_wheels(cache / "wheels")
    install_wheels(STAGE / "python", [*wheels, own])
    check_sqlite_runtime(STAGE / "python")
    write_launchers(STAGE / "python")
    copy_assets()
    # 自检：staging 里用 python.exe 跑不了（Linux），只检查文件布局
    required = ["python/python.exe", "python/pythonw.exe", "python/nmr.cmd",
                "python/_sqlite3.pyd", "python/sqlite3.dll",
                "python/Lib/site-packages/notemanager/cli.py", "python/Lib/site-packages/docutils/__init__.py"]
    missing = [r for r in required if not (STAGE / r).is_file()]
    if missing:
        raise SystemExit(f"staging 缺文件: {missing}")
    log(f"staging 完成: {STAGE}")
    if not args.no_compile:
        compile_inno()
    return 0


if __name__ == "__main__":
    sys.exit(main())
