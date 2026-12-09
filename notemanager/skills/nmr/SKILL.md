---
name: nmr
description: nmr（NoteManager）本地笔记服务的命令行用法。三类场景使用：(1) 向用户展示 md/rst/txt 笔记、搜索笔记（“给我看看这个 md”“帮我找笔记”）；(2) 写完含 Mermaid 或数学公式的 md/rst 后用 nmr check 自检并默默修好，用户要求“检查文档格式/渲染语法/mermaid/math”时也用它；(3) 评审文档或分析代码后要成批指出位置（校对清单、多处修改点、调用链）时，写 refer-to-code 格式的 LOC 清单（vim quickfix 格式 + 行文本锚点）；目标是 md/rst/txt 文档时用 nmr diag 在 Web UI 里打开给用户逐条处理。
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
- `--new` 在新页面打开，`--id <页面id>` 发到指定页面；一般默认即可。
- 用户只是想知道文件内容（“讲了什么”），用你的读文件工具，不要用 nmr。
- 报告里引用别的笔记或源码：用**标准链接 + `#L` 锚点**，`[说明](notes.rst#L11-13)`、
  `` `说明 <code.py#L40>`_ ``、`nmr view 分析.md#L11-13`。目标同页打开（页签栏有“返回”芯片）：笔记在渲染结果上
  高亮那几行，代码文件开只读源码视图定位行。写分析报告时就这样引用来源。
- 源码/配置文件（.py/.c/.rs/…）也能 `nmr view`：开只读源码视图，可带 `#L行号`。

## 2. 找笔记

```
nmr search 关键词
nmr search grep:正文片段
nmr search -p 2 关键词
```

- 第一条是索引搜索（标题、章节、标签、文件名）；`grep:` 是全局正文块搜索（正则）；`-p` 指定
  工程（编号或目录名，`nmr status` 里能看到）。结果在浏览器里打开，命令行同时打印；
  把命中列表（文件 + 标题）整理给用户。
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

## 不要做的事

- 不要 `nmr stop`、`nmr remove`、`nmr reload`、`nmr default`、`nmr main`：改变用户的运行环境。
- 不要修改 `~/.NoteManager/config.json` 或任何 `.nmrignore`。
- 不要用 `nmr searche`、`nmr desktop`。
- §3 修好的问题不要再向用户提起；§4 的清单不要替用户改源文件。
- 文件内容类问题（总结、翻译、改写）用读写文件工具；nmr 只负责展示、自检、评审清单。
