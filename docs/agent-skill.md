# nmr Agent Skill

## 1. 目的

让 AI 助手（pi、Claude Code、Codex 等）会**用 nmr 把结果展示给用户**：展示一个 md/rst、
检查能不能渲染、review 渲染诊断、搜笔记、按需重建。skill 只是一份 `SKILL.md`
（`notemanager/skills/nmr/`），不含代码；模型按说明通过 bash 调用 `nmr`。

为什么是 skill 而不是 extension / MCP：零代码、不占上下文（任务匹配时才读）、随 nmr 发版、
所有认 Agent Skills 目录的 agent 通用；`nmr view` 的结果本质是"一个 URL + 几行记录"，
结构化工具收益小。

## 2. 安装

```
nmr skill install              # 复制到 ~/.agents/skills/nmr/
nmr skill install --project    # 复制到当前仓库的 .agents/skills/nmr/（找不到仓库用当前目录）
nmr skill install --dir DIR    # 复制到 DIR/nmr/
nmr skill status               # 包内位置、已安装去向
nmr skill uninstall            # 按记录删除（只删 SKILL.md 里 name: nmr 的目录）
```

去向记在 `~/.NoteManager/skill/install.json`。重复安装 = 覆盖更新。目标目录已存在且不是
我们的 skill 时不覆盖。

**不绑定任何 agent。** `.agents/skills` 是 Agent Skills 的通用位置，但不同 agent 可能要求
别处，命令结束时打印提示，由用户自己处理：

| agent | 位置 |
|---|---|
| pi | `~/.agents/skills` 或 项目 `.agents/skills`（直接可用） |
| Claude Code | `~/.claude/skills/`（复制或链接过去） |
| Codex | `~/.codex/skills/`，或在 AGENTS.md 写明路径 |
| 其他 | 查其文档的 skills 目录 |

## 3. SKILL.md 覆盖的场景

| 用户意图 | 命令 |
|---|---|
| 先确认环境 | `nmr status` → 没起则 `nmr start` |
| 展示文件 | `nmr view X.md`（`--new`/`--id` 可选） |
| 检查能否渲染 | `nmr check X.md` |
| review 诊断 | `nmr diag [文件] [--level error]`；quickfix 清单 `nmr diag 清单.json` |
| 找笔记 | `nmr search 关键词` / `grep:正文` / `-p N` |
| 全量重建 | `nmr rebuild -p N`（仅用户明确要求） |

"不要做"：`stop`/`remove`/`reload`/`default`/`main`、改配置、`searche`、`desktop`。

边界：`nmr view` 开的是 **agent 所在机器**的浏览器；SSH/容器里运行时只能把 URL 回报给用户，
skill 里写明了。

## 4. 防漂移

`tests/test_skill_install.py::test_skill_md_commands_exist_in_cli` 把 SKILL.md 代码块里的
每个 `nmr <子命令> --选项` 解析出来，对照 `cli.build_parser()` 检查都存在。改 CLI 时
忘了改 skill，测试会红。
