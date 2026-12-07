# nmr Agent Skill

## 1. 目的

随包两个 Agent Skill（纯 `SKILL.md`，不含代码；模型按说明通过 bash 调用命令），`nmr skill install`
一起装：

- **refer-to-code**：把成批的代码或文本位置写成一份 vim quickfix 格式的清单文件（`LOC-*.txt`），
  供人逐条查看、定位、修改。两个目标场景：AI **评审文档**的输出（校对清单、体例检查、多处
  修改点、rst 校对）；AI **分析代码**后指出业务流/调用链/问题点的位置。格式加了**行文本锚点**
  `| 该行原文`（行号可写 `?`）：清单是边定位边改的，行号会漂移，定位靠行内容。
- **nmr**：用 nmr 把结果展示给用户——`nmr view` 展示 md/rst、`nmr search` 找笔记、写完含
  Mermaid/公式的文档 `nmr check` 自检并默默修好（并入原 `nmr-check-markup`）；成批指出位置时
  **复用 refer-to-code 的格式**写清单，目标是 md/rst/txt 文档的再用 `nmr diag` 在 Web UI 里
  逐条处理（修完一条自动“已处理”）。两个 skill 都装时格式以 refer-to-code 为准，nmr 自己也
  写了足够用的格式要点。

为什么是 skill 而不是 extension / MCP：零代码、不占上下文（任务匹配时才读）、随 nmr 发版、
所有认 Agent Skills 目录的 agent 通用；`nmr view` 的结果本质是"一个 URL + 几行记录"，
结构化工具收益小。

## 2. 安装

```
nmr skill install              # 复制到 ~/.agents/skills/{refer-to-code,nmr}/
nmr skill install --project    # 复制到当前仓库的 .agents/skills/（找不到仓库用当前目录）
nmr skill install --dir DIR    # 复制到 DIR/{refer-to-code,nmr}/
nmr skill status               # 包内位置、已安装去向
nmr skill uninstall            # 按记录删除（只删 SKILL.md 的 name 与随包 skill 名相同的目录）
```

去向记在 `~/.NoteManager/skill/install.json`。重复安装 = 覆盖更新；用户原有的 `refer-to-code`
（frontmatter `name: refer-to-code`）视为旧版直接升级。目标目录已存在且不是我们的 skill 时不覆盖。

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
| 节 | 用户意图 | 命令 / 产出 |
|---|---|---|
| 0 | 先确认环境 | `nmr status` → 没起则 `nmr start` |
| 1 | 展示文件 | `nmr view X.md`（`--new`/`--id` 可选；只支持 md/rst/txt） |
| 2 | 找笔记 | `nmr search 关键词` / `grep:正文` / `-p N` |
| 3 | 写完 md/rst 自检 | `nmr check 文件 [--only mermaid|math]`、`--stdin --format …` 片段检查；修好不再提 |
| 4 | 成批位置 / review（复用 refer-to-code） | 项目根 `LOC-<用途>-<时间戳>.txt`，每行 `路径:行:列: 级别: 说明 \| 该行原文`（行号可 `?`，锚点为准；格式以 refer-to-code skill 为准）；目标主要是 md/rst/txt 时 `nmr diag LOC-….txt` 在 Web UI 打开，回报校正/未命中条数 |
| 5 | review 构建期诊断 | `nmr diag [文件] [--level error]` |
| 6 | 全量重建 | `nmr rebuild -p N`（仅用户明确要求） |

§4 的清单是标准 vim quickfix 格式（格式要求，与 nmr 无关）；nmr 只处理 md/rst/txt 目标，
这些用 `nmr diag` 在 Web UI 里逐条定位。记录不以行号为准：清单是边定位边改的，改完前面的
条目后面的行号就偏了——注册时按锚点校正行号，之后页面按行内容把记录找回来
（`docs/quickfix-diagnostics.md` §2.2a）。

"不要做"：`stop`/`remove`/`reload`/`default`/`main`、改配置、`searche`、`desktop`。

边界：`nmr view` 开的是 **agent 所在机器**的浏览器；SSH/容器里运行时只能把 URL 回报给用户，
skill 里写明了。

## 4. 防漂移

`tests/test_skill_install.py::test_skill_md_commands_exist_in_cli` 把 SKILL.md 代码块里的
每个 `nmr <子命令> --选项` 解析出来，对照 `cli.build_parser()` 检查都存在。改 CLI 时
忘了改 skill，测试会红。
