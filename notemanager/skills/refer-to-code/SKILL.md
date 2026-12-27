---
name: refer-to-code
description: 把成批的代码或文本位置写成一份 vim quickfix 格式的清单文件，供人逐条查看、定位和修改。用于 AI 评审文档的输出（校对清单、体例检查、多处修改点、Sphinx/.rst 校对）和分析代码后指出业务流位置（调用链、相关位置、问题点）。用户要求“成批指出位置”“评审一下哪里有问题”“给出位置清单/校对清单/调用链”，或消息里出现 refer-to-code、quickfix、位置文件、LOC 时使用。Write batch code or document locations to a Vim quickfix LOC checklist file with exact source-line anchors for proofreading reviews, call chains, and multi-spot findings.
---

# 成批指出代码或文本的位置（LOC 清单）

## 何时启用

- 你**评审**了一份文档或一批文档，要把发现的问题成批交给人处理：校对清单、体例检查、
  多处修改点、交叉引用核对。
- 你**分析了代码**，要告诉用户某些业务流、调用链或相关位置在哪里。
- 用户 @ 本 skill，或消息里出现 refer-to-code、quickfix、位置文件、LOC。

单个位置直接在回复里给“文件:行号”即可；成批的才写清单——清单以磁盘文件为准，便于
人用编辑器逐条跳转，也便于之后交给其他工具处理。

## 写清单文件

1. **目录**：项目根（workspace root）。不要写到 `.cursor/` 等子目录，除非用户指定。
2. **文件名**：`LOC-<用途英文名>-<YYYYMMDD-HHMMSS>.txt`，例如
   `LOC-proofread-to-model-a-20260331-143052.txt`。**每次新文件，禁止覆盖**；同一秒再生成
   加 `-2`、`-3`。用户给了文件名或路径以用户为准；只给基名仍追加时间戳（除非用户明说覆盖）。
3. **行格式**（vim quickfix，每行一条，行首无缩进）：

   ```
   相对项目根的路径:行号:列号: 级别: 说明 | 该行原文
   ```

   - 路径相对项目根，正斜杠。
   - **不以行号为准，必须给锚点**：清单是拿来边定位边改的，改完第 1 条，后面所有条目的
     行号就偏了。` | ` 后面放该行原文（去首尾空白，整行），定位靠它，行号只是参考
     （拿不准写 `?`）。能按锚点定位的工具（如 nmr）会据此校正行号。
   - 列号没有写 `1`；级别 `error` / `warn` / `info`（小写，也可 `e` / `w` / `i`）。
   - 说明里不要出现 ` | `（最后一个 ` | ` 之后的内容会被当成锚点）。
   - 锚点取**该行独有的一段**：多行文本相同时优先取有辨识度的一行，或把相邻行一并写进
     说明里帮助用户辨认。

   示例：

   ```
   软件构架设计/README.rst:336:1: info: 体例: 「成份」是否改为「成分」 | 体例说明：避免使用「成份」等异形词
   services/order.py:?:5: error: 未处理返回码 | resp = client.place_order(cart)
   ```

   文件前几行可用 `#` 注释说明格式与生成时间。**完整清单以磁盘文件为准**，聊天里不贴全文。

## 交给用户

- 回复里写：清单的**完整相对路径**、条目数（error / warn / info 各几条）、最多 3～5 行样例。
- vim（可选）：在项目根 `:cfile LOC-xxx.txt` 再 `:copen`（依本地 `errorformat` 调整）。
- 这类文件多是本地评审记录，`.gitignore` 加 `LOC-*.txt` 只在用户希望时由用户或你按需加，
  勿擅自大改 `.gitignore`。
- 清单是只读的评审成果：不替用户改源文件，除非用户要求。

## 目标是笔记文档且装有 nmr 时

目标是 md/rst/txt 文档且用户装了 nmr（NoteManager）时，把清单交给 nmr 在 Web UI 里逐条
处理（用户修完一条自动标“已处理”、继续下一条）：

```
nmr diag LOC-proofread-doc-20261207-143052.txt
```

细节见 nmr skill。代码清单或不装 nmr 时，按上面的方式交付即可。

## English Summary

- **When to use**: whenever delivering batch source locations (document proofreading checklists, style/cross-reference audits, code call chains, or multi-spot review findings), or when the user mentions `refer-to-code`, `quickfix`, or `LOC`.
- **File naming**: write a new file at workspace root named `LOC-<purpose>-<YYYYMMDD-HHMMSS>.txt` (never overwrite existing files unless explicitly asked).
- **Line format**: one entry per line in Vim quickfix format with a mandatory trailing line-text anchor after ` | `:
  `relative/path:line:col: level: explanation | exact trimmed source line`
  (`level` is `error`, `warn`, or `info`; use `?` for `line` if uncertain, as tools relocate lines by matching the anchor text; do not use ` | ` inside `explanation`).
- **Delivery**: report the relative path, counts per severity, and 3–5 sample lines in chat without pasting the entire file or modifying target files unprompted. When targets are `.md` / `.rst` / `.txt` notes and `nmr` is installed, open the checklist in the WebUI via `nmr diag LOC-...txt`.
