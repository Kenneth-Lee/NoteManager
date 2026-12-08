# 外观配置（appearance）

## 1. 原则

- **少数关键参数，对正文整体生效**：字号、行高、字体、正文宽度、代码字号、编辑器字号、
  背景色、文字色。标题按正文字号比例缩放，界面外壳（侧栏、工具栏、按钮）不随之变化。
  不做逐对象的 CSS 属性配置。
- **不 rebuild**：产物 HTML 不动。用户外观在 web 服务送出页面时以
  `<style id="nm-appearance">:root{--nm-…}</style>` 注入到 `</head>` 前（所有样式表之后，
  覆盖主题）；工程页、临时页、帮助页都走 `_send_file`，一处注入。
- **所见即所得**：配置编辑器的“外观”卡片右侧是真实渲染管线生成的示例页（标题、段落、
  列表、代码、表格、公式，`/api/appearance_sample` → 临时页），左侧控件一改，变量写到示例
  iframe 的根上，立刻变；保存才写配置。打开的其他页面通过 SSE `appearance_changed` 把变量
  写到自己的根上（`NM_APPLY_APPEARANCE`），不用刷新；源码编辑器 `refresh()`。
- **全局一份、持久化、可复位**：是 `config.json` 的 `appearance` 对象（即时键，
  `config_store.LIVE_KEYS`），nmrd 内存是真相。缺省即默认：等于默认值的字段不写进文件，
  全部默认时键整个不出现——“恢复默认”就是把字段清回默认再保存。

## 2. 字段（`config_store.APPEARANCE_DEFAULTS`）

| 字段 | 含义 | 范围 | 默认 |
|---|---|---|---|
| `font_size` | 正文字号 | 14–22 px | 16 |
| `line_height` | 行高 | 1.4–2.2 | 1.6 |
| `font_family` | 正文字体：`sans` / `serif` / `mono` / 自定义字体串 | 字体串只允许字母数字、逗号、引号、空格、连字符 | `sans` |
| `content_width` | 正文最大宽度（居中）；0 = 铺满 | 720–1200 px | 0（铺满） |
| `code_size` | 代码块与行内代码字号 | 12–20 | 13 |
| `editor_size` | 源码编辑器字号 | 12–20 | 13 |
| `bg_color` | 页面背景色 | `#rgb` / `#rrggbb` / 颜色名 | 跟主题 |
| `text_color` | 正文文字色 | 同上 | 跟主题 |
| `bg_pattern` | 背景纹理：`dots` 点阵 / `grid` 网格 / `lines` 横线 / `paper` 纸面（纯 CSS 渐变） | 枚举 | 无 |
| `bg_image` | 背景图片：`uploaded` = 用配置页上传的那张（`~/.NoteManager/appearance-bg.*`，页面经 `/api/appearance_bg?v=<mtime>` 取） | png/jpg/webp/gif，≤8 MB（svg 可带脚本，不收） | 无 |
| `bg_opacity` | 纹理/图片这层的不透明度 | 0.1–1 | 0.4（没有纹理/图片时不写） |
| `theme` | 页面主题：`modern` / `paper`；空 = 跟工程 `.nmrui.json` 的 `render_theme` | 枚举 | 跟工程 |

`normalize_appearance` 是唯一的校验/归一化入口：超范围取边界，非法颜色/字体忽略，字体串
禁止 `; { } < > @ \\`（防 CSS 注入）。保存路径 `save_config_text` 在写文件前归一化
（文件里永远是干净的），`apply_config` 套用前再归一化一次并在变化时广播。

## 2'. 全局主题

主题原来只能按工程在 `.nmrui.json` 里指定（构建期 `<link>`）。全局外观里的 `theme` 在服务时
再注入一个 `<link id="nm-appearance-theme">`，放在页面最后一张样式表之后——所以设了就覆盖
工程自己的主题，没设就跟工程。资源前缀（`/p/N/`、`/temp/`…）从页面里现成的
`notemanager.css` 链接推出来；两套主题 css 本来就随 `_static` 复制到每个工程，不用重建。
页面内的即时更新（`NM_APPLY_APPEARANCE`）与配置页示例（`apApply`）同样换这个 `<link>`。

## 2a. 背景纹理 / 图片

纹理和图片都是 `body::before` 的一层：`position:fixed; inset:0; z-index:-1`，画在主题背景之上、
所有内容之下，`opacity` 取 `bg_opacity`——所以是半透明地叠在背景色/主题配色上，面板本身没有
底色，透过来就是。纹理是四种纯 CSS 渐变（`config_store.APPEARANCE_PATTERNS`），图片是用户上传的
一张（`POST /api/appearance_bg` 原始字节；`GET /api/appearance_bg_info` 告诉配置页有没有）。
换图后 URL 的 `?v=<mtime>` 变化让浏览器缓存失效。页面内的即时更新（`NM_APPEARANCE_CSS`）和
服务时注入（`appearance_style_html`）、配置页示例（`apCss`）三处是同一套规则，改一处要同步三处。

## 2b. 字体选择

浏览器不能枚举系统字体，只能检测：用 canvas 量一段中西文混合文本在 `"某字体", monospace`
和 `monospace` 下的宽度，不同就是装了。配置页对一组候选（正文：微软雅黑/苹方/Noto/思源/
宋体/楷体/仿宋/Segoe UI/Georgia…；代码：Cascadia/Consolas/SF Mono/JetBrains Mono/Fira Code/
Sarasa Mono…）逐个检测，只列出装了的；值写进配置的是 `"字体名, 回退"`（config_store 允许的
字体串），不在候选里的用“自定义…”手填。

## 3. CSS 侧

默认值以 `var(--nm-…, 默认)` 的回退形式写在样式里，**必须与 `APPEARANCE_DEFAULTS` 一致**
（测试 `test_appearance_style_html_and_defaults_match_css_fallbacks` 守着）：`notemanager.css`
（body / pre / code / `.nm-overview`）、`preformatted.css`（代码字体）、模板内联
（`#nm-editor-mount .CodeMirror` 字号；`#nm-panel-render` 两侧留白
`max(20px, calc((100% - var(--nm-content-width, 100%)) / 2))`）。

这一步是把硬编码改成变量的一次性升级改动：老工程不重建的话页面里还是硬编码值，注入的
变量对它无效——升级后 `nmr rebuild`（现有的“工程过期”提示会跟着出现）。

## 4. 与主题的关系

`.nmrui.json` 的 `render_theme`（modern / paper）定义 `--nm-bg` 等主题变量，在样式表里；
用户外观注入在所有样式表之后，背景用 `!important`，所以用户配置优先。页面内的即时更新
（`NM_APPLY_APPEARANCE`）先摘掉服务时注入的 `<style id="nm-appearance">`，再用内联
`!important` 写背景/文字色，避免两处打架。
