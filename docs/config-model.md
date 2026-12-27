# 配置模型

## 1. 原则

**nmrd 内存是真相，`config.json` 是持久化副本。**

```
启动    config.json ──► nmrd 内存（running config）
程序修改 改内存 ──► 写回文件（备份 + 原子写），按类别立即生效或记为“待重启”
手改文件 只改了文件；nmrd 不动。nmr reload（或控制台/配置页的“应用”）时读入，按同一规则套用
```

配置文件是 JSON，没有注释、没有用户特有信息，程序随时可以重写（未知键原样保留）。
每个键显式归入一类（`notemanager/config_store.py`）：

| 类别 | 键 | 程序修改时 | 手改 + `nmr reload` |
|---|---|---|---|
| 启动参数 `STARTUP_KEYS` | `port` `web_port` `transport` `socket_path` | 写文件；与运行值不同 → 提示“重启后生效” | 同左 |
| 即时生效 `LIVE_KEYS` | `language` `editor` `image_editors` `default_project` `appearance` `max_windows` `alias` | 改内存 + 写文件，**无提示** | 套用到内存 |
| 运行时状态 `STATE_KEYS` | `directories` | 只通过控制台 / `nmr add` `remove` 在线增删（本就写回文件）；**配置页不呈现** | 不对账（构建慢、同步问题多）：提示“目录请用控制台增减，或重启按文件加载”。目录归运行时所有：**程序任何一次写配置都把文件里的 `directories` 重置为运行中的列表**——手改目录被视为错误使用，随后的 `nmr add` 不会把手改的目录留在文件里 |

CLI 启动覆盖（`nmr start --port`）：运行值来自命令行，文件只是记录。

## 2. 提示（只陈述事实，不唠叨）

- **启动参数与文件不同**：“启动参数由启动命令决定，与配置文件不同（TCP 端口：当前运行 19832，配置文件 19999）。要让配置文件的值生效，执行 `nmr start --restart`。”
- **配置文件被手工改过还没 reload**（文件指纹 ≠ nmrd 最后写入的指纹）：“配置文件被手工修改：应用即时项（nmr reload）；监控目录与启动参数需重启。”

于是配置页能改的几项（`language` / `editor` / `image_editors` / `default_project` / `max_windows` / `alias` 等）全是即时的，
几乎没有“改了要重启”的情况。`language`（界面语言：`auto` / `zh` / `en`，默认 `auto`）见 [多语言支持设计](多语言支持设计.md)；`max_windows`（窗口数上限，默认 6，0 不限）见
[窗口管理设计](窗口管理设计.md)；`alias`（兼容 `aliases`）为仿 Git 的自定义子命令前缀展开（如 `"tv": "view --new tmp"`，修改 `config.json` 或在配置页保存后下次运行 `nmr` 命令立即生效，禁覆盖内置命令、不执行外部 shell）。配置编辑器表单保存的回复里带 `applied` / `pending_fields` / `notes`。

即时键里的 `appearance`（外观）见 [appearance.md](appearance.md)：配置编辑器里有带实时示例的卡片。

## 3. 入口

| 动作 | 行为 |
|---|---|
| 配置编辑器表单“保存” | `POST /api/config_file`：写文件 + `apply_config` |
| 配置编辑器“应用配置文件（reload）” / 控制台横幅“应用” | `POST /api/config_reload` → `reload_config` |
| `nmr reload` | 同上，打印 已生效 / 重启后生效 / 目录提示 |
| 原始 JSON 保存 | 写文件 + `apply_config`（等同手改后立刻 reload） |

`Daemon.get_pending_config_changes()` 每次读文件比对启动参数，并比对指纹判断是否被手改；
`current_config(key)` 即时键直接读内存。

## 4. 历史对比

以前配置编辑器直接写文件，daemon 每次比对整个文件与运行实例，`editor`/`default_project`/
`directories` 都算“待重启”，于是几乎任何修改都提示重启；即时键实际靠“用到时读文件”绕过。
