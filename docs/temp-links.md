# 引用定位：分析报告引用笔记与源码

## 1. 场景

AI Agent 分析一段代码，把结果写成 md（任意位置），里面引用别的 md/rst 和源码文件的某几行，
说明“这段总结源自哪里”。Agent 自己的渲染常常不支持 mermaid/drawio、不能按行引用、不能引用
源码；所以让 Agent 用 `nmr view 分析.md` 交给 nmr 渲染，报告里的链接由 nmr 负责打开并定位。

## 2. 语法：标准链接 + `#L` 锚点

Markdown `[设计说明](notes.rst#L11-13)`、reST `` `设计说明 <notes.rst#L11-13>`_ ``（`#L11-L13` 这种把
第二个数字也带 L 的写法也认——人很容易这么写）。不发明新语法：
`#L11`（一行）/ `#L11-13`（范围）是 GitHub 风格锚点，md/rst 渲染器原样输出。命令行同样：
`nmr view 分析.md#L11-13`、`nmr view code.py#L40`。

## 3. 打开方式：同页切换 + 返回

临时页（`/temp/<key>.html`）渲染时，`_rewrite_temp_body_links` 把指向本地文件的链接改写：

| 目标 | 改写成 | 目标页行为 |
|---|---|---|
| 笔记，在监控工程里 | `/p/N/<页>.html?highlight=11-13&from=分析.md` | 工程页（可编辑、带索引），渲染视图高亮范围 |
| 笔记，工程外 | `/temp/open?file=&base=&line=11-13&from=` → `/temp/<key>.html?highlight=11-13` | 临时页，渲染视图高亮范围 |
| 代码/配置文件（`links.TEMP_CODE_EXTS`） | `/temp/open?...&line=11` → `/temp/<key>.html?line=11` | 临时页自动切到源码视图（可编辑），光标定位行 |

**同页切换，不开新标签页**（中键 / Ctrl 点击仍是浏览器原生的新标签页）：浏览器后退就回到原页，
滚动位置由 bfcache 恢复，临时页按内容缓存不会丢；目标页页签栏上有来源芯片“← 返回 分析.md ·
引用 L11-13”（有历史就 `history.back()`，直接打开的按 `from_url=` 跳）。曾一度用新标签页，因为
每个页面持有一条 SSE 而浏览器对同一主机只给有限条连接（Firefox 6 条），开多了新页面一直
“正在传输数据”；现在后台标签页不持有 SSE（hidden 断开、回前台重连、后台期间有重建则刷新），
这个前提不成立了，少开标签页更舒服。

链接文字里没写行号的，渲染时自动在后面补一个灰色的 `L11–13`（`<span class="nm-ref-lines">`），
读者不用点开就知道指向哪几行；文字里已经有行号（`L12`、`#12`、`12-30`、“第 12 行”）的不重复补。

链接文字里没写行号的，渲染时自动在后面补一个灰色的 `L11–13`（`<span class="nm-ref-lines">`），
读者不用点开就知道指向哪几行；文字里已经有行号（`L12`、`#12`、`12-30`、“第 12 行”）的不重复补。

**为什么不像 quickfix 那样进双屏**：读者是看分析，不是改笔记，所以笔记目标直接在渲染结果上
高亮，源码面板不弹出来。

## 4. 行 → 渲染块：文本匹配，不靠解析器

md/rst 渲染器都不给“渲染块 ← 源码行”的映射，所以用文本匹配（平台脚本 `highlightRange`）：
取范围内第一条有内容的源码行，去掉标记符号（`*`、`` ` ``、`..`、`|` …）后的文本，在渲染
面板的顶层块（p/h1-6/li/pre/table/blockquote…）里找包含它的块作为起点；末尾同理（从起点往后
找）。起点到终点之间的块全部加 `.nm-ref-highlight` 并滚到起点。找不到（范围开头是指令行、
装饰线、表格分隔行之类）就退到范围内第 a 行上方最近的标题。单行引用（`#L40`）只高亮那一块。

## 5. 代码文件的临时页

`_render_temp_view` 对非笔记后缀：渲染面板只有一行说明，源码页签是可编辑的 CodeMirror（保存会写回代码文件），按后缀选
mode（`nm-source-view.js` 的 `CODE_MODES`：python / clike / javascript / css / htmlmixed / shell /
yaml / go；这些 mode 文件随 codemirror 目录一起复制。rust mode 依赖的 simplemode addon 不在
codemirror 的 npm 包里，拿不到，`.rs` 暂按纯文本）。读取走 `read_source_text`
（64 MB 上限、编码识别），二进制会报错而不是乱开。

## 6. 安全

链接目标可以是相对路径（相对当前源文件目录，`base=`）、监控目录内的路径，或**任意位置的绝对
路径**（分析对象源码常常不在任何监控目录里）。`/temp/open` 用 `_within_base` 校验 base 内的；
base 之外的绝对路径只认改写链接时用 daemon 随机密钥签过名的（`sig=`，`links.sign_path`），随手编一个
URL 读不了任意文件。后缀不在笔记/代码表里的 400。本机服务，信任模型与 `nmr view` 一致。

## 7. 临时页面列表与清理

`/temp/` 列出仍存在的临时页；每条记录对应 `temp_views/` 里的 `<key>.html` 和
`<key>.meta.json`。列表支持清理源文件已不存在的记录、清空临时缓存、按行删除，以及
按 pattern 删除（匹配源路径、标题、唯一键；`*` 为全部）。清理只删除临时记录，不删除
源文件、图片或 `_static`。

清理时正在浏览器中打开的临时页会被跳过：页面通过 `/temp/check?...&open_id=...` 维持
内存租约，`pagehide` 时调用 `/api/temp_close` 释放；异常退出由 TTL 兜底。命令行通过 `nmr temp list|clean|clear|delete <pattern>` 管理（WebUI 里写 `:nmr temp ...`）。
