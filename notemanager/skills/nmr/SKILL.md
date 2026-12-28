---
name: nmr
description: nmr（NoteManager）本地笔记服务的命令行用法。四类场景使用：(1) 向用户展示 md/rst/txt 笔记、搜索笔记（“给我看看这个 md”“帮我找笔记”）；(2) 写代码分析/设计报告给用户看时，写成 md/rst，用路径 + #L 行号引用来源笔记和代码，再用 nmr view 展示，链接由 nmr 负责打开并定位；(3) 写完含 Mermaid 或数学公式的 md/rst 后用 nmr check 自检并默默修好，用户要求“检查文档格式/渲染语法/mermaid/math”时也用它；(4) 评审文档或分析代码后要成批指出位置（校对清单、多处修改点、调用链）时，写 refer-to-code 格式的 LOC 清单（vim quickfix 格式 + 行文本锚点）；目标是 md/rst/txt 文档时用 nmr diag 在 Web UI 里打开给用户逐条处理。CLI usages for NoteManager (nmr): preview notes/reports with #L source anchors (nmr view), search notes (nmr search), self-check Markdown/reST/Mermaid/LaTeX syntax (nmr check), and open quickfix review checklists in WebUI (nmr diag).
---

# 用 nmr 展示笔记、自检渲染、交付位置清单

nmr（NoteManager）在本机后台运行：daemon 把 md/rst/txt 渲染成网页，用户在浏览器里看；
你负责调用命令行，把结果（页面 URL、诊断内容、清单路径）整理后告诉用户。

## 0. 先确认环境（每次会话第一次用 nmr 前）

```
nmr status
```

daemon 在运行 → 继续；没运行 → 只启动一次：

```
nmr start
nmr status
```

前提：nmr 和用户的浏览器在**同一台机器**。你在 SSH / 容器 / 远程机器里运行时，`nmr view`
打开的是那台机器的浏览器；仍然执行命令，并把打印出来的 URL 原样告诉用户。

## 1. 向用户展示一个文件

```
nmr view 路径/文件.md
```

- 笔记支持 `.md` `.rst` `.txt`；源码/配置文件也可以（只读源码视图）。会在用户浏览器里打开（或复用已打开的页面）。
- 文件在监控目录里：带索引、搜索、目录树，用户还能直接编辑源码；不在监控目录：临时单文件页。
  不要为了展示一个文件去 `nmr add`。
- `--new` 在新窗口打开（可计数窗口达到用户的 `max_windows` 上限时复用最旧窗口并换 id），`--id <窗口id>` 发到指定窗口；一般默认即可。
- 用户只是想知道文件内容（“讲了什么”），用你的读文件工具，不要用 nmr。
- 源码/配置文件（.py/.c/.rs/…）也能 `nmr view`：开只读源码视图，可带 `#L行号`。
- 要给用户看的是你自己写的分析/报告，看 §1.5：报告里的链接要带行号引用。

## 1.5 写分析报告给用户看（nmr 支持的笔记格式）

用户让你分析一段代码/一套文档并把结论给他看时：**写成 md 或 rst，用 `nmr view` 展示**，不要把
大段代码和结论直接贴进对话。nmr 渲染的页面就是它的笔记页，所以先说清楚笔记格式支持什么。

```
nmr view /tmp/nm-report/analysis.md
```

报告放哪都行（工程目录、/tmp 都可以；不在监控目录里就是临时页，不需要 `nmr add`）。

**临时报告页里能用的**（Markdown / reST 两套写法，普通标准语法 + 少量 nmr 扩展）：

| 内容 | Markdown | reST |
|---|---|---|
| 标题、列表、表格、代码块 | 标准 | 标准 |
| Mermaid 图 | 围栏代码块，语言写 `mermaid` | `.. code-block:: mermaid`（或 `.. mermaid::`） |
| 数学公式 | `$...$` / `$$...$$`（KaTeX） | `:math:` 角色 / `.. math::` |
| 引用笔记/代码的行 | `[说明](docs/design.md#L11-13)` | `` `说明 <docs/design.md#L11-13>`_ `` |
| 图片 | `![](_static/a.png)` | `.. image::` |

**引用规则**（标准链接 + GitHub 风格 `#L` 锚点，不发明新语法）：

- `#L11` 一行，`#L11-13` 一个范围（**范围的第二个数字前不要再写 L**：`#L11-L13` 虽然也能用，但不是
  标准写法）；链接文字不用写行号，渲染时会自动补成“sim.py L12–30”；笔记目标在渲染结果上高亮那几行，代码/配置文件开只读源码
  视图并把光标定到那一行；同一页面切换，页签栏有“← 返回 报告名”芯片。
- **相对路径相对报告文件所在目录**；也可以写绝对路径（分析对象常常不在任何监控目录里）。
- 行号要从**当前真实的文件**数出来（先读文件再写链接，别凭记忆估）；范围开头落在指令行、
  装饰线、表格分隔行上会退到最近的标题。
- 代码片段超过十几行就别贴，改成链接。报告本身也能定位：`nmr view 分析.md#L40`。

**临时报告页里不能用的**：搜索前缀链接（`[x](grep:正则)` / `[x](dtag:数学)`，它们在构建期
解析，只有监控工程里的笔记才有——见 §4 之前的说明）；drawio（临时页不渲染 `.drawio`）；
`:ref:`/`:doc:` 跨文档引用（没有工程索引，当普通文本处理）。

写完按 §3 跑一次 `nmr check`。成批修改点、校对清单不走这里，走 §4 的 LOC 清单。

### 写进监控工程里的笔记（不是临时报告）

链接目标可以写搜索框的查询语法，构建时在工程里找到位置、变成指向那一行的静态链接
（`docs/搜索策略说明.md`）：

- `` `说明 <grep:正则>`_ `` / `[说明](grep:正则)`：在工程源码里全文搜索，一处 → 直接链到那一行，
  几处 → 候选菜单；没有命中会进诊断。
- `[数学](dtag:数学)`、`[章节](chapter:标题)`、`[文件](fname:名字)`：按目标表解析，同样
  唯一直接链、多个给候选。
- `:ref:` / `:doc:` 跨文档引用照常可用（标签、标题、索引词都能当目标）。

## 2. 找笔记

```
nmr search 关键词
nmr search grep:正文片段
nmr search -c 关键词          # 仅终端输出，不跳转用户的浏览器窗口
nmr search -w 关键词          # 仅在 WebUI 中展示/跳转，不在终端打印匹配行
nmr search -p 2 关键词
```

- 第一条是索引搜索（标题、章节、标签、文件名）；`grep:` 是源文件逐行全文搜索（正则）；`-p` 指定
  工程（编号或目录名，`nmr status` 里能看到）。默认由 `nmrd` 搜索一次后同时在浏览器和命令行展示
  （也可传 `-c/--cli` 仅在终端查找而不打断浏览器，或 `-w/--web` 仅驱动浏览器）；
  把命中列表（文件 + 标题/行号）整理给用户。
- `nmr searche` 是给人用的交互式选择，**不要调用**。

## 3. 写完 md/rst 后自检（默默做，不要打扰用户）

**触发**：你新增或修改了含 Mermaid 图或数学公式的 Markdown / reST 文件；或用户要求
“检查文档格式 / 渲染语法 / mermaid / math”。

**流程（必须执行）**：先改文档，再 `nmr check`；报错就按行号和说明修源文本；再查；
直到通过，或确认是环境问题（缺 node / mermaid 运行时）才向用户说明阻塞点和下一步。
能修的就修好，**修好了就不要再向用户提起**；不要伪造“已通过”。

```
nmr check docs/design.md                      # 文件整体，自动识别 md/rst
nmr check docs/design.md --only mermaid       # 只查一类：mermaid / math
nmr check --stdin --format mermaid            # 片段：必须给 --format
nmr check --stdin --format math
nmr check --stdin --format md
nmr check --stdin --format rst
```

只改了一段 Mermaid / 数学时先做 stdin 片段检查（快），通过后再对文件做一次全量检查。
`--stdin` 不能用 auto。失败时给用户的摘要：文件、行号、错误原因。

## 4. 成批指出位置 / 评审清单（复用 refer-to-code，再用 nmr 打开）

成批指出代码或文本位置——文档评审的校对清单、多处修改点、代码调用链——按 **refer-to-code**
skill 的方式写清单（同时装了 refer-to-code 时以它为准；没装也够用）：

- 项目根下 `LOC-<用途英文名>-<YYYYMMDD-HHMMSS>.txt`，每次新文件、不覆盖；用户指定名字以用户为准。
- 每行一条，vim quickfix 格式加**行文本锚点**：

  ```
  相对项目根的路径:行号:列号: 级别: 说明 | 该行原文
  ```

  级别 error / warn / info；**不以行号为准，必须给锚点**（` | ` 后放该行原文，行号拿不准写
  `?`）：清单是边定位边改的，改完第 1 条后面的行号就偏了，定位靠行内容。
- 回复里给清单的完整相对路径、条目数（各级别几条）、最多 3～5 行样例，不贴全文；
  不替用户改源文件。vim 里 `:cfile LOC-xxx.txt` 再 `:copen` 也能看。

### 目标是 md/rst/txt 文档时，交给 nmr

```
nmr diag LOC-proofread-doc-20261207-143052.txt
```

- 把清单注册为临时 quickfix 列表，并打开第一条可导航记录的目标页面：诊断页签进入列表模式，
  用户逐条跳转、看行、改源码；列表顺序 = 清单顺序。命令行回报“行号按锚点校正 N 条”和
  “锚点在文件里找不到”的记录——后者说明锚点抄错了，修一下清单再注册一次。
- 目标可以是监控目录里的笔记，也可以是任意位置的 md/rst/txt（临时渲染页）。
- **修完一条自动“已处理”**：用户改掉那一行、保存后，那条记录灰掉打勾、不再导航，`:cn`
  直接走下一条；`x` 可恢复。这正是每条记录必须带锚点的原因。
- `--no-open` 只注册不打开；`nmr diag --list` 查看当前临时列表；`nmr diag --drop <id>` 丢弃。
- 代码清单不在 nmr 的范围，按 refer-to-code 原方式交付。

## 5. review 渲染诊断（构建期记录）

```
nmr diag                      # 当前工程所有文件的构建期记录
nmr diag 路径/文件.rst        # 单个文件的构建期记录
nmr diag --level error        # 只看 error（也可 warn / info）
```

- 输出是构建时**真实发生**的渲染记录（行号、级别、消息）。按文件分组总结给用户：先 error
  再 warn，info 只在用户要时提。
- 这是只读 review：不要顺手 `nmr rebuild`，除非用户要求全量重建。
- 和 §4 的区别：§4 是**你**评审出来的清单；§5 是 nmr 构建时自己记的。

## 6. 全量重建

```
nmr rebuild -p 0
```

只在用户明确说“重建/刷新一下”时用；会等构建完成并打印进度，用户正在看的页面会自动刷新。

## 7. 把一篇笔记转成 md / rst（发给别人用）

用户要把某篇笔记发到别人的系统里、对方要求的格式和源笔记不同时：

```
nmr convert 路径/笔记.rst --to md [-o 输出.zip]
nmr convert 路径/笔记.md --to rst --dir -o 输出目录/
```

- 产物默认是 `笔记名.md.zip`（转出的文件 + `笔记名_files/` 图片目录），对方解压就能用；
  `--dir` 直接出目录。只做 rst 与 md 互转，txt 不转。
- NoteManager 的内部设施（`:dtag:`、`:index:`、文档信息头、注释）直接删掉；指向其它笔记的
  链接改成「笔记标题」文字，文末加一句说明（`--links inline` 改成逐处行内标注）；
  `--keep-docinfo` 保留文档信息头。
- 命令输出就是转换报告（删除了什么、改写了哪些链接、图片、兜底、警告）。有“自检”警告
  说明转出文件和原文的文本对不上，把这几行原样告诉用户，不要自行判断无碍。
- 用户在 WebUI 里自己转：源码工具栏的“转成其它格式”按钮，或命令栏 `:convert`（`:convert rst`
  预选格式）。命令栏里 `%` 指当前笔记，路径可以省略。
- 控制台（`/`）页面上按 `:` 也有命令行：`help`、`nmr <子命令>`，以及公共的 `to` / `config`；
  控制台没有 `add` / `rm` / `rebuild` 等独立短写，CLI 操作统一写 `:nmr add`、`:nmr remove` 等；
  控制台的当前目录是用户主目录。
- mermaid 图和标注图默认会画成普通图片（`--static-images auto`，要 PNG 用 `png`，保留原样用
  `off`）。这需要本机有 `mmdc` 或 Chromium；没有时命令会保留代码块并在报告里说明，别当作失败。

## 不要做的事

- 不要 `nmr stop`、`nmr remove`、`nmr reload`、`nmr set-default-project`（旧名 `default`）、`nmr set-default-window`（旧名 `main`）：改变用户的运行环境。
- 不要修改 `~/.NoteManager/config.json` 或任何 `.nmrignore`。
- 不要用 `nmr searche`、`nmr desktop`。
- §3 修好的问题不要再向用户提起；§4 的清单不要替用户改源文件。
- 文件内容类问题（总结、翻译、改写）用读写文件工具；nmr 只负责展示、自检、评审清单。

## English Summary

- **Environment check**: run `nmr status` once per session; if `nmrd` is not running, start it with `nmr start`. CLI/WebUI messages support both Chinese and English (pass `--lang en` before the subcommand or set `NMR_LANG=en` if English CLI output is needed).
- **Show notes & analysis reports (`nmr view`)**: render `.md` / `.rst` / `.txt` (or read-only code files) in the user's browser. When delivering code/design analysis reports, write them as `.md` or `.rst` with GitHub-style `#L10` / `#L10-25` source anchors and open them via `nmr view <report.md>` rather than pasting long walls of text in chat.
- **Search (`nmr search`)**: query headings/tags/filenames (`nmr search <query>`) or line-by-line source text (`nmr search grep:<regex>`); `nmrd` runs the search once and shows results in both WebUI and terminal by default (pass `-c`/`--cli` for terminal-only without touching browser windows, or `-w`/`--web` for WebUI-only); never invoke interactive `nmr searche`.
- **Silent markup self-check (`nmr check`)**: after writing or editing Markdown/reST containing Mermaid diagrams or LaTeX math, always run `nmr check <file>` (or `--stdin --format mermaid|math|md|rst`) and fix any reported syntax issues silently before replying.
- **Batch review locations (`nmr diag`)**: format multi-location findings as `LOC-<topic>-<YYYYMMDD-HHMMSS>.txt` in Vim quickfix format with exact line-text anchors (`path:line:col: level: message | exact source line`), then open document checklists in the WebUI with `nmr diag LOC-...txt`.
- **Do not mutate user environment**: never run `nmr stop`, `nmr remove`, `nmr reload`, `nmr set-default-project`, `nmr set-default-window`, or `nmr desktop`, and never edit `~/.NoteManager/config.json` or `.nmrignore`.
