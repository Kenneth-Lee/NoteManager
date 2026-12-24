# 页面 Profile 与统一源码视图 设计文档

> 更新（临时页面改进）：临时页现在也可由内置编辑器编辑并写回源文件；本文中描述“临时页只读”的内容是统一化完成时的历史状态。当前行为见 `docs/web-source-editor.md` 与 `docs/temp-links.md`。

## 1. 设计目的

nmrd Web 服务三类页面：工程内笔记页（`/p/<工程号>/…`，可编辑）、工程外临时渲染页（`/temp/<key>.html`，只读）、内置帮助页（`/help/…`，只读）。三者的渲染页签本就共享同一实现，但源码页签长期是三份独立实现：`nm-editor.js`（约 2900 行，可编辑超集）挂载 `#nm-editor-mount`，`nm-readonly-source.js`（临时页）挂载 `#nm-readonly-editor-mount`，`nm-help.js`（帮助页）又在页内内联创建第三份。页面身份的判定同样分裂：功能脚本各自用 URL 正则 `/p/(\d+)/`、body 属性或 DOM 元素存在性嗅探自己"在什么页面上"。

这带来两类反复发生的故障。一是**同源 Bug 双份修复**：状态栏、只读 Vim 视图这类两个实现都要有的能力，修好一份另一份依然带病——近期对源码状态栏和只读编辑器的多轮修改均止步于此，行为文档与测试先行写成了统一口径，实现却始终收敛不回去。二是**平台契约静默失效**：`notemanager.js`（由 `builder._DEFAULT_JS` 生成）的分屏焦点、滚动同步、`?src&line` 行跳转都依赖 `window.__nmCM`，而该全局只在可编辑页存在；只读页的 `<pre>` 又被改成 `display:none`，TreeWalker 兜底拿到零尺寸矩形，行跳转退化为滚到顶部。此外三处缓存指纹（临时页渲染指纹、帮助页签名、静态资产清单）靠手工列举文件名，新增脚本漏登记时改动"看起来不生效"，放大了排查成本。

修复"改一边漏一边"不能靠继续打补丁：只要页面差异继续以代码路径存在（模板按 `source_editable` 分叉出两套面板结构和两套脚本集、脚本各自嗅探环境），每份实现都会持续偏离。本设计把差异整体翻转为**数据**：一个页面模板、所有页面同一组脚本，每页在 body 顶部携带一份 Profile 声明，脚本只读 Profile 决定启停与降级。目标定性：对现有 Web 前端的结构重构，行为保持不变（工程页可编辑、临时/帮助页只读、Vim 偏好与 `:help` 等现有交互保留），并顺带修复两个已知回归：临时页只读视图丢失语法高亮（此前为纯文本模式）、只读页行跳转失效。

有三件事明确不做。导出页（`export_template.py` + `export.js`）刻意保持极简独立，不纳入统一。渲染侧八个功能脚本（标注、目录树、阅读状态、命令面板等）本身各是单一实现，不合并——它们的病灶只是门禁机制，逐个换成读 Profile 即可。脚本加载量的死代码成本（只读页加载编辑功能脚本后立即退出）可以接受：本地守护进程、`?v=` 共享缓存，懒加载留作未来优化而非架构驱动因素。

设计基线：master 分支（含暂存的 19 个文件、统一口径的行为文档与测试）。

## 2. 设计逻辑

### 2.1 视图一：页面身份如何声明

本视图回答的问题：页面差异的"真理来源"如何从分散在各脚本的嗅探，收敛为模板的单点声明。

给每页 body 顶部（先于所有脚本）输出一个全局元素 `#nm-page-meta`，内容是本页的 Profile JSON；紧随其后的内联解析脚本把它实例化为 `window.NM_PROFILE`。Profile 的字段见第 3 节；所有页面风味差异此后只体现在这个 JSON 的内容里，模板的其余输出对所有页面一致。

有一个字段无法烘焙：`project_num`（URL `/p/N/` 里的工程号）由 daemon 在**服务时**分配，构建 HTML 时未知，同一份 HTML 还可能被拷到别处以静态方式打开。因此解析器在运行时从 URL 补齐它，并进一步推导出 `editable_runtime`（= 烘焙的 `editable` 且 URL 带工程号）。这样把两类事实分干净了：flavor、工程 id、源码路径是**页面事实**（生产者知道，烘焙进数据）；工程号、是否走 `/p/` 通道是**服务事实**（URL 属性）。URL 正则没有消失，但从此只存在于解析器这一处——它解析的是 URL 自身的编号，而不是"闻一闻这是什么页面"。`editable_runtime` 为假的场合正是旧逻辑的 `mountReadonlyFallback` 场合：导出拷贝的目录走静态服务，没有保存通道，核心自动改挂只读实例并给出提示。

```mermaid
flowchart TD
  A["模板输出 nm-page-meta 与 NM_PROFILE 解析器"] --> B{"editable_runtime"}
  B -- "真" --> C["nm-editor.js 调用 NmSourceView.mount 挂可编辑实例"]
  B -- "假" --> D["NmSourceView 自动挂只读实例"]
  C --> E["window.__nmCM 与只读标志"]
  D --> E
  E --> F["平台脚本与功能脚本只消费 __nmCM 与 Profile"]
```

上面引入的概念：

* **Profile**：模板烘焙的页面身份数据（flavor、editable、project、source_rel、source_ext、source_path、temp_key、has_source），加上解析器运行时补齐的 `project_num` 与 `editable_runtime`，全局暴露为 `window.NM_PROFILE`。`has_source`（无源码页为假）驱动两件事：渲染页键盘导航只在无源码页启用文件树 j/k/h/l 模式，无源码页也加载共享命令分发（`:` 命令栏、补全与帮助路由）。
* **flavor**（页面风味）：`project`（工程内）、`temp`（临时单文件）、`help`（内置帮助），三值枚举，由页面生产者（builder / daemon / 帮助构建）声明。
* **editable_runtime**：本页此刻是否可编辑——需要构建时声明可编辑，且确实通过 `/p/<工程号>/` 通道被服务。

### 2.2 视图二：源码视图核心与 `__nmCM` 契约

本视图回答的问题：编辑器实例由谁创建、平台脚本依赖的全局契约由谁保证，才能让三种页面共享同一实现。

新建 `nm-source-view.js` 作为唯一的源码视图核心，吸收四处既有实现：`nm-source-status.js`（状态栏）、`nm-readonly-source.js`（只读挂载）、`nm-help.js` 的编辑器创建段、`nm-editor.js` 的创建段。它拥有唯一的 `CodeMirror.fromTextArea` 调用点、统一的编辑器选项、Vim 偏好（localStorage 读写、复选框绑定、`nm-vim-pref` 事件）、状态栏安装、`scheduleRefresh` 生命周期（页签激活、`nm-layout-change`、resize、IntersectionObserver）、`?src&line` 跳转参数处理，以及从 `nm-editor.js` 迁入的 `nm-rst` / `nm-md` 语法定义。**无论只读与否，挂载成功即设置 `window.__nmCM`**（另设 `window.__nmSourceReadOnly` 标志）。由此平台脚本的全部既有分支自动覆盖只读页：分屏进入时刷新并聚焦源码、滚动同步 `hookCM`、Ctrl+Alt+2 聚焦、`gotoSourceLine` 的 CodeMirror 分支——这正是 TODO 中"渲染和源代码切换的时候，对上对应的位置"在只读页的缺口。`?src&line` 跳转从 `nm-editor.js` 迁入核心后，临时页不再依赖那块已被隐藏的 `<pre>` 兜底。

创建的发起只有一条规则：`editable_runtime` 为真时，由 `nm-editor.js`（可编辑功能超集）在注册完 Vim 扩展后调用 `NmSourceView.mount()`，核心此时不自动挂载（等待超集接管）；其余一切场合（临时页、帮助页、静态打开的导出目录、构建时即只读的页面）由核心在 DOMContentLoaded 自动挂只读实例。模式注册迁入核心的直接收益：只读页同样获得 `nm-rst`/`nm-md` 语法高亮，修复临时页退化为纯文本的回归。工程页的"可编辑超集"——保存、脏检查、装饰线、`gq`、`:ab`、粘贴图片、未保存离开确认——全部留在 `nm-editor.js`，其门禁由"`cfg.editable` + URL 正则"换成 `editable_runtime`；`mountReadonlyFallback` 与其静态 `<pre>` 整体删除，由核心的只读挂载和导出场景提示取代。

Vim ex 命令的归属同样按"是否碰缓冲区"划分：页面级命令（`:help`/`:vimhelp`/`:split`/`:sync`/`:q`/`:external`，只依赖页签、底部按钮和帮助路由）由共享核心在模块加载时注册，只读页的 Vim 键位因此不再"命令不存在"；CodeMirror.Vim 的 ex 注册表是全局的，可编辑页上 `nm-editor.js` 在 DOMContentLoaded（晚于核心的顶层执行）重新注册同名命令覆盖为带保存/未保存守卫的版本。写入类命令（`:w`/`:wq`/`:new`/`:object` 等）仍只在超集注册。

### 2.3 视图三：功能脚本的启停矩阵

本视图回答的问题：每个功能脚本依据 Profile 的哪个字段启停，行为是否保持不变。

| 脚本 | 旧门禁 | 新门禁 | 行为变化 |
| --- | --- | --- | --- |
| nm-annotations.js | URL 正则 `/p/(\d+)/` | `flavor = project` 且 `project_num` 非空 | 无 |
| nm-filetree.js | URL 正则 `/p/(\d+)/` | 同上 | 无 |
| nm-external-editor.js | `nm-page-meta` + URL 正则 + `nm-temp-meta` 三段探测 | Profile：`editable_runtime` 判 managed，`temp_key` 判 temp | 无 |
| nm-reading.js / nm-command.js | body 属性 `data-nm-project` 等（声明式） | 保留不动 | 无 |
| nm-table/math/mermaid/object-editor | 读 `nm-page-meta` 的 `editable`（碰巧声明式） | 保留不动，只读页 Profile 中 `editable` 为假，自然退出 | 无 |
| nm-refs.js / nm-relations.js | 无门禁，临时页请求 `_index/*.json` 得 404 | `flavor = temp` 时退出 | 消除临时页 404 |
| nm-help.js | URL 判 `/help/`，且自建第三份只读编辑器 | 只保留帮助 chrome：返回栏、q 关闭、隐藏诊断页签 | 编辑器创建由核心接管 |
| notemanager.js（平台层） | 依赖 `__nmCM`，只读页缺失 | 不改代码，契约由核心补齐 | 只读页分屏/同步/跳转生效 |

值得说明的是"声明式"的判定标准：body 属性和 `nm-page-meta` 都是模板单点输出的数据，脚本读它们不属于嗅探；要消灭的是从 URL 或 DOM 巧合推断页面身份的路径。`initJumpParams` 的 `nm-temp-meta`/`nm-page-meta` 回退链保留——它只在 `__nmCM` 不存在（无源码的页面）时运行。

### 2.4 视图四：模板合并与缓存失效自动化

本视图回答的问题：模板的分叉如何收敛、三处手工清单如何变成自动枚举。

`wrap_html` 的 `source_editable` 参数替换为 `page_flavor`（`project`/`temp`/`help` 三值），可编辑性在模板内部派生（`flavor = project`）。面板骨架只剩一份：路径行、`nm-source-json`、`#nm-editor-mount`、状态栏对三种页面完全一致；可编辑工具栏只在派生可编辑时输出。脚本加载合并为单一组（含 dracula 主题与全部功能脚本），唯一的条件是"本页有无源码"——无源码的索引页不加载 CodeMirror。无源码页进一步**整体不渲染**源文件/诊断页签、两个面板与分屏/同步/外部编辑按钮：没有源代码就没有可切换的东西，键盘切换（Ctrl+Alt+2 等）也因页签缺失而被平台层既有守卫挡住，不会再出现"切进空源码页、按 1 回不去"的死胡同。这里需要澄清"数据驱动"与"模板分支"的边界：模板按数据决定**某元素是否存在**（工具栏、源码、目录树），与按页面风味对**同一个组件**走两套实现是两回事；前者是结构存在性，后者才是本设计要消灭的双重真理。`data-nm-readonly-source` 属性及其 CSS 块删除，只读面板改带 `data-nm-source-editable="false"`，与可编辑页共享同一组布局规则（属性选择器不区分值）。

三处缓存清单统一为目录级枚举。临时页渲染指纹改为哈希 `renderer/assets/` 全部文件加 `template.py`、`builder.py`、`web_client_js.py` 与三个渲染器；帮助页签名同理（rst 源 + assets 目录 + 两个 py 模块）；`builder._RUNTIME_STATIC_TOP_LEVEL` 与资产新鲜度检查补入新脚本名。此后新增或修改任何前端资产，三类缓存自动失效，不再出现"改了文件但页面用旧缓存"的假象。帮助页去补丁化：`full_build` 增加 `page_flavor` 参数，帮助构建传 `help`，模板直接产出 `editable: false` 的 Profile，`help.py` 里事后把 `"editable": true` 字符串替换成 false 的补丁连同运行时隐藏工具栏的代码一并删除，`_inject_help_script` 只负责注入 `nm-help.js` 标签。

一致性自检：Profile 单一来源，无脚本再从 URL 推断页面身份（工程号提取除外，它属于 URL 事实）；`__nmCM` 契约由唯一挂载点保证；放大检验——页面数量与脚本数量增长时，Profile 是 O(1) 的头部数据、目录哈希对文件数线性，均无按页面分支累积；对照成熟做法（服务端渲染框架的页面 metadata 注入 + 客户端统一 bootstrap），本设计与之同构，仅把"框架"压缩为两个文件。

## 3. 核心数据结构

唯一的页面级核心数据是 Profile，模板烘焙的 JSON 与运行时解析器补齐后的完整形态如下（解析器输出即 `window.NM_PROFILE`）：

| 字段 | 类型 | 生产者 | 说明 |
| --- | --- | --- | --- |
| flavor | `"project" \| "temp" \| "help"` | 页面生产者烘焙 | 页面风味三值枚举 |
| editable | bool | 烘焙（`flavor = project`） | 构建时是否声明可编辑 |
| project | str | 烘焙 | 工程 id（帮助/临时页为空串） |
| source_rel | str | 烘焙 | 工程相对源码路径；temp 页为空 |
| source_ext | str | 烘焙 | 源码扩展名（决定语法模式） |
| source_path | str | 烘焙 | 工程页为相对路径，临时页为绝对路径 |
| temp_key | str | 烘焙（daemon） | 临时页 16 位十六进制 key，URL 可回填 |
| has_source | bool | 烘焙 | 是否携带源码（无源码页如工程首页为假） |
| project_num | int \| null | 解析器 | `/p/N/` 的 N；静态打开为 null |
| editable_runtime | bool | 解析器 | `editable` 且 `project_num` 非空 |

## 4. 接口定义

重构的对外接口多数已存在，此处列签名与主要修改点，供编码与测试对照。

前端核心（`nm-source-view.js`，全局 `NmSourceView`）：

```
mount(opts) -> CodeMirror | null
openHelp(topic)
```

读取 `#nm-source-json` 与 `#nm-editor-mount`，按 Profile 的 `source_ext` 选模式，创建唯一的编辑器实例；`opts.readOnly` 为真时挂只读实例并展示导出场景提示（当烘焙 `editable` 为真而 `editable_runtime` 为假）。挂载成功设置 `window.__nmCM`、`window.__nmSourceReadOnly`、`window.__nmVimEnabled`，安装状态栏与生命周期，并处理 `?src&line` 跳转。`editable_runtime` 为假时由核心自动调用（只读挂载），为真时由 `nm-editor.js` 调用（可编辑超集）。核心另在模块加载时注册页面级 ex 命令（`:help`/`:vimhelp`/`:split`/`:sync`/`:q`/`:external`，见 3.2），供只读页使用；可编辑页由 `nm-editor.js` 后注册的同名命令覆盖。`openHelp` 与 `:help`/`:vimhelp` 的主题跳转委托给平台脚本的 `window.nmHelp.open(topic)`：`nmHelp`（`builder.py` `_DEFAULT_JS` 内嵌）解析帮助搜索索引（结构化命中优先于全文命中、标题精确命中优先于前缀/包含），命中后直达该页并保留 `q=`，未命中回帮助首页。ex 命令 Tab 补全机制同样在核心：只读页补全 `SHARED_EX_COMMANDS`（页面级命令 + vim.js 内建命令）与帮助主题（`nmHelp.topics()`，异步、缓存、过期快照丢弃）；可编辑页由 `nm-editor.js` 发布 `window.__nmVimExCommands` / `window.__nmVimCompletionData`（选项/配色词表）覆盖为全量词表，与 ex 命令的同名后注册覆盖同构。注意 `renderer/assets/notemanager.js` 是遗留副本（`builder._copy_static_assets` 跳过之），平台脚本的真实来源是 `builder.py` 的 `_DEFAULT_JS`。

Python 侧：

```
wrap_html(..., page_flavor: str = "project", temp_key: str = "") -> str
full_build(project_root, *, progress=None, page_flavor: str = "project") -> Path
```

`page_flavor` 取代 `source_editable`，内部派生可编辑性与工具栏输出，并烘焙 Profile。调用方三处：`builder._write_html`（随 `full_build` 线程传递）、`builder` 索引页、`daemon._render_temp_view`（`page_flavor="temp"` + `temp_key`）、`help.ensure_help_html`（`page_flavor="help"`）。

主要修改点清单：新增 `nm-source-view.js`；删除 `nm-readonly-source.js`、`nm-source-status.js`；`nm-editor.js` 删除创建段改调核心；`nm-help.js` 删除编辑器创建段；`nm-annotations.js`、`nm-filetree.js`、`nm-external-editor.js`、`nm-refs.js`、`nm-relations.js` 门禁换 Profile；`template.py` 合并面板与脚本分支、输出 Profile；`builder.py` 线程传递 flavor、更新静态资产清单；`daemon.py` 传递 temp 风味、指纹改目录哈希；`help.py` 去字符串补丁。测试同步：`__nmReadonlyCM`/`__nmHelpCM` 断言改指 `__nmCM`，并新增回归测试：临时页行跳转、工程页行跳转胜过页签同步、只读页分屏聚焦、只读页 ex 命令（含 Tab 补全）、帮助主题解析直达、侧边栏快捷键主题查询、帮助主题 Tab 补全、帮助窗口命名复用、无源码页不渲染源码页签。

实现时落定的两个细节：

- **Vim 偏好在页签点击时同步，但仅当存储值相对上次应用发生变化**：避免覆盖程序性 keyMap（对象编辑器跟随主编辑器的 Vim 设置）。
- **`?src&line` 跳转与页签位置同步的竞态**：跳转先 `setCursor` 再 `click(source)`，而 notemanager.js 的页签点击处理器会把光标同步到渲染页顶部行，两者方向相反；工程页上此竞态一直存在（跳转被覆盖回首行）。修复：跳转置 `window.__nmSourceJump` 标记，页签同步消费一次即让路（新增工程页/临时页行跳转回归测试覆盖）。

## 5. 变更历史

| 日期 | 变更原因和内容 |
| --- | --- |
| 2026-12-02 | 首版：统一三份源码视图实现与页面身份声明机制，消除按页面风味的代码路径分叉 |
| 2026-12-02 | 实施完成；补充 Vim 偏好同步细节、?src&line 跳转与页签位置同步的竞态修复 |
| 2026-12-04 | 帮助窗口命名复用（重复 :help 不再堆积页签）；无源码页不渲染源码/诊断页签与分屏按钮 |
| 2026-12-03 | 页面级 ex 命令（:help 等）下沉到共享核心，只读页 Vim 键位不再"命令不存在"；新增只读页 ex 命令回归测试 |
| 2026-12-03 | 帮助查询直达：新增平台层 `window.nmHelp`（主题解析/打开/主题列表，随 `_DEFAULT_JS` 分发），`:help <主题>` 与侧边栏「快捷键说明」直达最匹配帮助页；ex Tab 补全机制下沉核心，只读页补全共享词表 + 帮助主题，`nm-editor.js` 删除本地补全块与死代码 `showVimHelp`，改为发布词表数据；新增三项回归测试（主题解析直达、侧边栏快捷键主题查询、主题 Tab 补全） |
| 2026-12-23 | 帮助主题解析 `window.nmHelp` 从平台脚本 `_DEFAULT_JS` 移入共享核心 `nm-command-core.js`：控制台页只加载共享核心，原先 `:help 索引` 在控制台退化为打开帮助首页；现在所有带 `:` 命令行的页面（含控制台）一致直达 |
