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
| 即时生效 `LIVE_KEYS` | `editor` `image_editors` `default_project` | 改内存 + 写文件，**无提示** | 套用到内存 |
| 运行时状态 `STATE_KEYS` | `directories` | 走 `add/remove`（在线增删，本就写回文件） | 对账：文件里多的目录在线添加（后台构建，进度看控制台）；少的停止监控 |

CLI 启动覆盖（`nmr start --port`）：运行值来自命令行，文件是期望值，自然进入“待重启”。

## 2. 不一致的提示（只有两种）

- **启动参数期望值 ≠ 运行值**：“以下启动参数与运行实例不一致：TCP 端口…，`nmr start --restart` 后生效。”
- **配置文件被手工改过还没 reload**（文件指纹 ≠ nmrd 最后写入的指纹）：“配置文件被手工修改：应用（nmr reload）——即时项与监控目录立即生效，启动参数仍需重启。”

不再出现“几乎改什么都建议重启”。配置编辑器表单保存的回复里带 `applied` / `pending_fields`，
状态栏据此显示“已生效：N 项；重启后生效：M 项”。

## 3. 入口

| 动作 | 行为 |
|---|---|
| 配置编辑器表单“保存” | `POST /api/config_file`：写文件 + `apply_config` |
| 配置编辑器“应用配置文件（reload）” / 控制台横幅“应用” | `POST /api/config_reload` → `reload_config` |
| `nmr reload` | 同上，打印 已生效 / 重启后生效 / 目录对账说明 |
| 原始 JSON 保存 | 写文件 + `apply_config`（等同手改后立刻 reload） |

`Daemon.get_pending_config_changes()` 每次读文件比对启动参数，并比对指纹判断是否被手改；
`current_config(key)` 即时键直接读内存。

## 4. 历史对比

以前配置编辑器直接写文件，daemon 每次比对整个文件与运行实例，`editor`/`default_project`/
`directories` 都算“待重启”，于是几乎任何修改都提示重启；即时键实际靠“用到时读文件”绕过。
