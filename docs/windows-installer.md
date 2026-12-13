# Windows 安装程序

## 1. 原则

**自带私有 Python，不看、不碰用户的 Python 环境。** 不检测用户有没有 Python、不改系统
PATH（唯一可选的 PATH 修改是当前用户级别、只加我们自己的目录）、不写文件关联到 HKLM、
不往系统装 pip。有 Python 环境的高级用户不需要安装程序：`pipx install notemanager`
（pipx 自动建隔离 venv）或 `pip install --user`，然后 `nmr desktop install`。

这也是一条路径覆盖所有用户：安装程序的行为与用户机器上有没有 Python 无关，测试一次即可。

## 2. 组成

```
installer/
  build_installer.py   跨平台：下载/校验 embeddable Python → pip download 依赖 wheel → 构建并解压
                       我们的 wheel → 写启动器 → staging 自检 → （有 ISCC 时）编译
  notemanager.iss      Inno Setup 6 脚本：每用户安装到 %LOCALAPPDATA%\Programs\NoteManager
  ChineseSimplified.isl  简体中文语言文件（随仓库携带：Inno Setup 6.x 安装包不自带，维护者
                       Zhenghan Yang/Kira，https://github.com/kira-96/Inno-Setup-Chinese-Simplified-Translation ）
  stage/ cache/ out/   生成物（gitignore）
```

- **私有运行时**：官方 Windows embeddable package（固定 3.12.x，SHA-256 校验，`build_installer.py`
  顶部两行常量；升级随 NoteManager 发版一起改）。`python312._pth` 加 `Lib/site-packages` 与
  `import site`。运行时的 `_sqlite3.pyd`、`sqlite3.dll` 和 stdlib 里的 `sqlite3` 包随
  embeddable 包一起进入安装目录；`build_installer.py` 的 `check_sqlite_runtime()` 会在 staging
  后检查文件布局，并在 Windows 构建机/CI 上用私有 `python.exe` 实跑 `import sqlite3` 与 FTS5，
  漏文件直接让构建失败（参见 docs/保存路径与增量索引设计.md 2.2.1）。
- **依赖**：docutils / Markdown / pygments / watchdog 全有通用或 cp312 win_amd64 wheel，
  构建时 `pip download --platform win_amd64 --python-version 3.12 --only-binary=:all:`，安装时
  直接解压进私有 Python 的 `Lib/site-packages`——安装过程**不需要网络**。
- **入口**：`python\nmr.cmd` / `notemanager.cmd`（控制台）、`python\NoteManager.cmd`（无窗口，
  `pythonw -m notemanager.cli launch`）。设置 `NMR_LAUNCHER_DIR` 让 `desktop install` 的
  path 功能找到它。
- **安装程序**（Inno）：每用户、不需管理员；开始菜单三项；任务页勾选映射到 `nmr desktop install`
  的 feature（icon / context-menu / path / startup）；安装后用**私有解释器**执行
  `desktop install --features …`；卸载时 `desktop uninstall --yes --features all`。卸载不删
  `%USERPROFILE%\.NoteManager`（用户数据）。

## 3. 与 pip/uv 安装、`nmr desktop install` 的关系

桌面集成只有一套机制（`desktop.py`），安装程序和 pip 用户都走它。归属看每一项指向
哪个解释器（详见 docs/desktop-integration.md）：

- `install.json` 记录解释器路径；`desktop install` 发现项由另一份安装创建时**提示并接管**
  （最后一次为准，显式）；
- `desktop uninstall` 只删属于当前安装的项，另一份的项跳过并说明（`--force` 才删）；
  因此 Setup 卸载时不会拆掉 pip 版的集成，pip 版也不需要 `--force` 就能卸自己的部分；
- `path` 功能发现 PATH 里的 `nmr` 属于另一份安装时不重复添加，提示先卸载那份的 path 功能。

因此两份安装并存不会互相破坏，只是“谁最后集成就指向谁”。README 建议：二选一，不要同时装。

## 4. 构建与验证

```
python installer/build_installer.py            # staging；Windows 上有 Inno Setup 6 时同时编译
python installer/build_installer.py --no-compile
```

Windows 构建机（或 GitHub Actions `windows-latest`，自带 ISCC）：`build_installer.py` 会从
`notemanager/__init__.py` 读 `__version__` 并以 `/DAppVersion=…` 传给 ISCC，产物
`installer/out/NoteManager-Setup-<版本>.exe`。需要 **Inno Setup 6.5 以上**（简体中文语言文件
6.5 起随官方安装包自带）；`winget install --id JRSoftware.InnoSetup -e` 默认装到当前用户，
脚本会去 `%LOCALAPPDATA%\Programs\Inno Setup 6\` 找，不必改 PATH。手工编译等价于：
`iscc /DAppVersion=0.7.2 installer/notemanager.iss`。CI 可做的验证：静默安装到临时目录
`/VERYSILENT /DIR=…` 后运行 `python\nmr.cmd status`。真机体验（SmartScreen“未知发布者”提示、
首次启动、卸载）需要在 Windows 上人工过一遍。

## 5. 待办

- [ ] GitHub Actions 工作流（tag 触发：build → stage → iscc → 上传 artifact）
- [x] Inno 脚本在 Windows 上编译通过（6.7.3）：语言文件随仓库携带；`{userprofile}` 不是 Inno 常量，
      已改为 `{%USERPROFILE}`
- [ ] Inno 脚本真机实跑：图标、任务勾选、静默安装参数、SmartScreen、卸载
- [ ] 代码签名（可选；没有签名 SmartScreen 会拦一次）
