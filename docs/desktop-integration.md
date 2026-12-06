# Windows 桌面集成（nmr desktop）

`nmr desktop` 把 NoteManager 接入 Windows 桌面和资源管理器。所有操作都只影响
当前用户（`HKCU` 与当前用户的 Desktop 文件夹），不需要管理员权限。

## 命令

```bash
nmr desktop                              # 兼容旧行为：安装桌面图标
nmr desktop install [--features LIST]    # 默认 all
nmr desktop uninstall [--features LIST] [--yes]
nmr desktop status [--json]
nmr desktop icon [-o PATH]
```

`LIST` 可取 `all`、`icon`、`context-menu`、`path`，逗号分隔；`icon` 也接受
别名 `shortcut` / `desktop`，`context-menu` 接受 `menu` / `contextmenu`。

## 功能

### icon

- 从包内 `notemanager/assets/notemanager.ico` 取多尺寸 ICO（16–256）；
- 复制到 `~/.NoteManager/desktop/icons/notemanager-<version>-<hash>.ico`，
  文件名带内容哈希，避免 Windows 图标缓存导致旧图标不更新；
- 通过 PowerShell `WScript.Shell` 创建 `NoteManager.lnk`，目标为
  `pythonw.exe -m notemanager.cli launch`，窗口样式为最小化；
- 如果 PowerShell 不可用，回退为旧的 `.cmd` 启动入口（没有自定义图标）；
- 安装时清理旧的 `NoteManager.cmd`；卸载时只删除能确认属于 NoteManager 的
  快捷方式。

### context-menu

为 `.md` / `.rst` / `.txt` 在下面位置注册一个顶层动词：

```text
HKCU\Software\Classes\*\shell\NoteManager.Open
    MUIVerb = "在 NoteManager 中打开"
    Icon = "<ico>,0"
    AppliesTo = 'System.FileExtension:=".md" OR System.FileExtension:=".rst" OR System.FileExtension:=".txt"'
    MultiSelectModel = "Single"
    NoteManagerOwned = "<version>"
    command = "<pythonw>" -m notemanager.cli desktop invoke open "%1"
```

- 注册在 `*` 下，再用 `AppliesTo` 按扩展名过滤；这样即使 `.md`/`.rst`
  没有默认关联程序，菜单也会出现；
- 只有一个菜单项，`open` 自动判断：文件属于已监控工程时打开工程页，
  否则打开 `/temp` 临时页；
- 旧版本安装的 `NoteManager.Temp` 和
  `SystemFileAssociations\<ext>\shell\NoteManager` 会在安装时清理；
- 菜单不改变文件默认打开程序；
- `desktop invoke` 是隐藏入口：它在 pythonw 下运行，默认不发送 `new`，
  因此 daemon 会优先把请求发给当前主页面并复用该标签页；只有没有可用
  页面时才调用 `webbrowser.open(new=0)` 打开/复用浏览器窗口；
- 失败时写 `~/.NoteManager/desktop/desktop.log` 并弹出 MessageBox；
- 每次修改后调用 `SHChangeNotify(SHCNE_ASSOCCHANGED)` 刷新资源管理器。
- 项目首页/控制台页也会运行最小 SSE 绑定；升级后首次需要刷新一次已经打开
  的页面，之后 `nmr view` / 右键菜单会复用该标签页，而不再新开。

Windows 11 把传统注册表动词收进「显示更多选项」。要让命令出现在新的
一级右键菜单，需要实现 `IExplorerCommand` 原生 COM DLL，并通过 MSIX 或
sparse package 提供包标识；这不适合 pip 安装的纯 Python 工具。

### path

- 只在 `shutil.which("nmr")` 找不到时执行；
- 通过 `HKCU\Environment` 的 `Path` 读写，保留 `REG_EXPAND_SZ`；
- 修改后调用 `SendMessageTimeoutW(WM_SETTINGCHANGE, "Environment")`；
- 不使用 `setx`（会截断 1024 字符以上的 PATH）；
- 安装前已存在的条目不会在卸载时删除；新增的条目记录在安装清单里。

## 安装清单、归属与卸载

`~/.NoteManager/desktop/install.json` 记录已安装功能及其路径、注册表根键、
PATH 条目，以及 `executable`（最后一次执行 `install` 的那份安装的解释器）。

pip/uv 安装与 Windows 安装程序可能并存。**每一项的归属由它指向哪个解释器决定**
（`.lnk` 的目标、注册表 `command` 里的 pythonw 路径）；`NoteManagerOwned` 标记只
说明"是 NoteManager 做的"，不说明是哪份。据此：

- `install`：发现项由另一份安装创建时**提示并接管**（最后一次 install 为准），不算冲突；
  只有确实不是 NoteManager 的同名项才要求 `--force`（原项会备份）。
- `uninstall`：只删属于当前安装的项；另一份安装的项**跳过并说明**，返回 1，不需要
  `--force` 就能精确卸载自己的部分（例如只卸 `context-menu`）。`--force` 才连同另一份
  的一起删。顶层只按清单给提示，不做整体拒绝。
- 0.7.2 之前的清单没有 `executable`，从记录的快捷方式目标 / 右键菜单命令反推归属。
- `status` 对每一项报告归属（已安装 / 由另一份安装创建 → 路径 / 未安装），并显示登录自启。
- 两份安装共用 `icons/` 目录：清理旧图标时会保留仍被其他 `.lnk` 引用的文件。
- 只有真的删掉了才从清单移除；被跳过的项留在清单里，`status` 才说实话。

卸载时：

- 只删除带 `NoteManagerOwned` 标记、且 `command` 指向本解释器的注册表树；
- 只删除目标/参数匹配 NoteManager 的 `.lnk`；
- 只移除安装时新增的 PATH 条目；
- 所有功能都移除后，再删除 ICO 和安装清单；
- 不删除用户笔记、配置文件或 daemon 数据。

## 测试

`tests/test_desktop.py` 覆盖功能解析、图标导出、PATH 拼接、快捷方式识别，
以及 Windows 上的临时桌面 + 测试注册表根键安装/卸载往返；归属规则有一组用例：
接管另一份安装的快捷方式、旧清单下跳过另一份的项（`--force` 才删）、混合状态下
只动自己的项、清理图标时保留仍被引用的文件。
`tests/test_view_temp_flag.py` 覆盖 `view --temp` 的 daemon 分流。
