> 本文描述的是旧的“按视图分名称空间”模型，已由 `docs/command-context-design.md` 取代；保留作为设计历史。

# 冒号命令的视图名称空间 设计文档

## 1. 设计目的

起点（master `94e34de`，2026-12-04）：页面有三种视图——渲染、源码、诊断——它们各有自己的
Vim 风格键位与冒号命令行，但命令的实现没有按视图分开：

- 渲染视图的冒号命令行（`nm-render-vim.js` 的 `executeCommandLine`）拿到文本后，第一步就是
  交给**源码编辑器**的 CodeMirror Vim ex 注册表（`CodeMirror.Vim.handleEx(cm, text)`）。于是在
  渲染页按 `:` 输入 `w` 真的会保存源码——渲染视图根本没有“源码未保存”的概念，这个命令
  在这里是错的。
- 另有一张 `SHARED_EX_HANDLERS`（`nm-source-view.js`）登记 help/split/sync/q/external，
  由源码视图的只读页与渲染视图共用；其中 `q` 的语义是“切回渲染页签”，对渲染视图而言
  是“回到自己”，没有意义。
- 诊断视图没有命令。quickfix 的 next/prev 目前只是按钮。

用户要求的模型很简单：**三者是三个名称空间，命令针对本页面的功能**。渲染的 `q` 是关闭本
页面回到渲染（关闭帮助页/临时页、从工程页回首页），源码的 `q` 是关掉源码回到渲染，诊断
视图才有 `next`/`prev`。本设计把这个模型落成一张分派规则与三张命令登记表，准备实现为
一个特性。范围：冒号命令的分派、三张登记表、诊断视图的命令与列表键位、帮助文档里按视图
分组的命令说明。不包含 Ctrl+K 命令面板（它是导航，与本设计正交）。

## 2. 设计逻辑

### 2.1 概念

- **视图**：页面当前处于哪种工作模式。已由平台脚本维护在 `body[data-nm-view]`
  （`render` / `source` / `warnings` / `split` / `split-diag`），本设计直接沿用，不另造状态。
- **名称空间**：视图 → 该视图可用的命令集合。命令只在它登记的名称空间里可见。
- **命令**：`{names, run(args) → message?}`，登记到某个名称空间；`names` 首项为正名，
  其余为缩写（如 `next` / `cn` / `n`）。
- **跨视图命令**：语义在多个视图里**完全相同**的命令（如 `help`），显式登记到共享表并被
  各名称空间引用；语义不同的（`split` 在三个视图里分别是什么）**不共享**，各表各自登记。

### 2.2 分派规则

冒号命令行是页面级组件（`nm-render-vim.js` 已有，含补全与历史），哪个视图下按 `:` 都打开
它。执行时只做一件事：按**当前视图**取名称空间，在该表与共享表里查名字；查不到就报
“渲染视图没有命令 w（这是源码视图的命令）”，**不再落到源码编辑器的 ex 注册表**。源码
视图里的编辑器命令（`w`、`set`、对象编辑……）仍由 CodeMirror 的 Vim ex 机制实现——源码
名称空间的表只是把它们**列出来**，执行委托给 `CodeMirror.Vim.handleEx`。这样编辑器的几十
个命令一行不改，而渲染视图再也碰不到它们。

只读页（帮助页、临时页）的源码视图是源码名称空间的子集：没有 `w`，有 `q`、查找等。

**多余的尾部字符**（2026-12-11）：登记时用 `{args: true}` 声明命令接参数（`help`、`sidebar`、
`diag`、`nmr`、诊断表的 `set`/`goto`/`filter`，以及把编辑器命令整体委托给 CodeMirror ex 的那条）。
没声明的命令后面还有字符就按 Vim 报 `E488: 多余的尾部字符：…`，不执行——参数被静默忽略比
“功能未实现”危险：`CodeMirror.Vim` 内置的 `write` 把 `:w ~/tmp/1.rst` 的文件名丢掉，实际保存了
当前笔记，目标文件根本没写。CodeMirror ex 这一侧对编辑器命令做同样的检查（`nm-editor.js` 的
`defineEx` 包装，开头的 `!` 算强制修饰）。

**分屏布局**下编辑器是工作重心，名称空间以源码为准；但诊断与源码并排时，诊断的命令必须
仍可用，否则“看着记录按 `:next`”这个最常用的动作就没了。所以分屏不是第四个名称空间，
而是**组合**：渲染分屏与诊断分屏都是“源码表 ∪ 诊断表”，冲突时源码表优先（`q` 是编辑器的
退出、`split` 是编辑器的分屏）。单键命令（诊断的 `n`/`p`/`j`/`k`）在分屏里属于编辑器的
Vim 键位，不在此列——它们只在诊断列表本身获得焦点时生效（见 2.4）。

| `body[data-nm-view]` | 名称空间 |
| --- | --- |
| `render` | 渲染表 |
| `source` | 源码表（只读页为子集） |
| `warnings` | 诊断表 |
| `split` / `split-diag` | 源码表 ∪ 诊断表，源码优先 |

### 2.3 三张登记表

| 视图 | 命令 | 语义 |
| --- | --- | --- |
| 渲染 | `q` | 关闭本页面：帮助页/临时页关闭；工程页回项目首页 |
| | `help` `h` / `vimhelp [主题]` | 跨视图，打开内置帮助 |
| | `split` | 进入渲染分屏（渲染 + 源码） |
| | `diag` `[行]` | 打开诊断分屏（源码 + 诊断），可带行号定位 |
| | `external` `ext` | 用外部编辑器打开本页源文件（这是渲染页对源码的操作，按钮也只在渲染视图显示） |
| 源码 | 编辑器全部命令 | `w` `wq` `x` `q` `set` `ab` 对象编辑……委托 CodeMirror ex，现状不变 |
| | `q` | 关掉源码回到渲染（现有 `quitToRender`，含未保存守卫） |
| | `split` / `sync` | 渲染分屏 / 滚动同步（现有） |
| | `diag` `[行]` | 打开诊断分屏，光标行作为定位目标 |
| | `help` | 跨视图 |
| 诊断 | `next` `cn` `n` / `prev` `cp` `p` | 下一条 / 上一条问题（沿行号循环，即“当前错误”的推进） |
| | `first` `cfirst` / `last` `clast` | 第一条 / 最后一条 |
| | `goto` `cc` `[n]` | 跳到第 n 条（省略 n 为当前） |
| | `filter` `[level…]` | 不带参数列出级别开关；`filter info` 切换 info 显示 |
| | `split` | 与源码并排（切换诊断分屏） |
| | `abandon` `qa` | 放弃 quickfix 模式，回到本笔记的诊断 |
| | `q` | 退出诊断分屏，回到渲染 |
| | `help` | 跨视图 |

缩写沿用 vim quickfix 的习惯（`cn`/`cp`/`cfirst`/`clast`/`cc`），`n`/`p` 只在诊断视图
里作为单键命令生效，不与渲染视图的搜索“下一个”冲突——名称空间隔离正是为了这个。

### 2.4 诊断视图的键位

诊断页签激活（`warnings`）时，页面级键位改为面向记录列表：`j`/`k` 下一条/上一条，
`Enter` 定位到源码行并成为当前，`:` 打开命令行；渲染视图的 j/k 滚动、`/` 搜索不生效。
诊断分屏里页面级键位属于编辑器，这些单键改为在**诊断列表获得焦点**（点一下列表）时生效，
失焦即回到编辑器键位。列表的鼠标行为不变。

### 2.5 与现有机制的关系

`SHARED_EX_HANDLERS` 被本设计取代：其中 `help` 进共享表，`split`/`sync`/`external`/`q`
按视图各自登记。`nm-editor.js` 里的 `defineEx` 调用保留（它们是源码名称空间的实现），
新增的只是把它们的名字收进源码表以便补全与帮助文档统一生成。内置帮助
（`help/editor.rst`、`help/hotkey_cmd.rst`）的命令列表改为按视图三段陈述。

## 3. 核心数据结构

```mermaid
classDiagram
  class Command {
    +list~str~ names
    +str view
    +str usage
    +run(args) Message
    +complete(prefix) list~str~
  }
  class Registry {
    +dict~str_list~ tables
    +list~Command~ shared
    +register(cmd)
    +resolve(view, name) Command
    +names(view, prefix) list~str~
  }
  class CommandLine {
    +open(view)
    +execute(text)
  }
  CommandLine ..> Registry : resolve by data-nm-view
  Registry "1" --> "*" Command
```

`Registry` 以视图为键；`resolve` 先查本视图表再查共享表；`names` 供补全与帮助文档。
`CommandLine` 即现有页面级命令行组件，只多了一个“当前视图”的输入。

## 4. 接口定义

- `NmEx.define(view, names, run, {usage, complete})`：登记命令；`view === '*'` 表示共享。
- `NmEx.run(view, text)`：分派；返回 `{message, error}`；未知命令给出上面那句提示。
- `NmEx.names(view, prefix)`：补全。
- 渲染命令行 `executeCommandLine` 改调 `NmEx.run(currentView(), text)`；删除落到
  `CodeMirror.Vim.handleEx` 的默认路径。
- `body[data-nm-view]` 是唯一真相；诊断分屏算 `split-diag`，其名称空间是诊断。

串起来：用户在某视图按 `:`，命令行带着视图去登记表查名字，命中即执行并给出消息；
视图没有的命令一律拒绝并指路。诊断视图下 `n`/`p`/`Enter` 直接操作“当前错误”，
`:filter info` 控制显示，`:abandon` 退出 quickfix 模式，`:q` 回渲染；分屏里同一套
`:next`/`:prev`/`:filter` 照常可用，而 `:q` 是编辑器的退出。

## 5. 一致性校验

- 概念：视图/名称空间/命令/跨视图命令全文同义；没有“命令表”“注册表”混用。
- 接口完备：2.3 三张表每条命令都有登记位置；分派规则覆盖“视图没有的命令”这一情形。
- 层次：登记表只负责分派与文档，编辑器命令的实现仍在 CodeMirror ex，不重复实现。
- 放大检验：命令数量几十条，表查找无性能问题；补全列表按视图过滤后更短。

## 6. 变更历史

| 日期 | 变更原因 |
| --- | --- |
| 2026-12-04 | 首版：冒号命令按渲染/源码/诊断三个名称空间分派，取代“渲染命令落到源码 ex”与共享命令表 |
| 2026-12-04 | 补分屏规则：分屏 = 源码表 ∪ 诊断表（源码优先），诊断单键只在列表获得焦点时生效 |
| 2026-12-11 | 不接参数的命令带多余字符一律 E488（登记时 `{args: true}` 声明接参数）；补 `:w <文件>` 等 Vim 的写文件语义 |
