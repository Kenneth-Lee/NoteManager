# 渲染页面主题

NoteManager 的笔记正文由一张基础样式表控制；项目可以在根目录用
`.nmrui.json` 选择内置主题，或追加自己的 CSS。

## 选择内置主题

在项目根目录创建或修改 `.nmrui.json`：

```json
{
  "render_theme": "paper"
}
```

可用值：

| 值 | 风格 |
| --- | --- |
| `classic` | 默认的简洁阅读样式 |
| `modern` | 清爽卡片和蓝灰色界面 |
| `paper` | 暖色纸张和偏阅读的排版 |

不配置或写 `classic` 时使用基础样式。

兼容旧配置：

```json
{
  "plugin": "modern"
}
```

然后执行：

```bash
nmr rebuild
```

## 追加自己的 CSS

在项目根目录放一个 CSS 文件，例如 `my-theme.css`：

```json
{
  "render_theme": "paper",
  "custom_css": "my-theme.css"
}
```

`custom_css` 也接受列表：

```json
{
  "render_theme": "modern",
  "custom_css": ["my-theme.css", "print.css"]
}
```

文件必须位于项目目录内，并且以 `.css` 结尾。构建时会复制到
`.NoteManager/html/_static/`，并在内置主题之后加载，因此可以覆盖颜色、间距和
个别组件。

## 最小自定义模板

```css
:root {
    --nm-accent: #8a5a2b;
    --nm-border: #e5ded0;
}

body {
    background: #fbf8f1;
    color: #302c26;
}

#nm-panel-render {
    background: #fffdf8;
    border: 1px solid var(--nm-border);
    border-radius: 10px;
}

#nm-panel-render h2 {
    color: #3d2a18;
    margin-top: 1.4em;
}

#nm-panel-render ul,
#nm-panel-render ol {
    padding-left: 1.6em;
}

#nm-panel-render pre.mermaid {
    background: transparent;
}

#nm-panel-render pre.mermaid svg {
    max-width: 100%;
    height: auto;
}
```

## 样式边界

主题和自定义 CSS 只控制阅读页的呈现，不改变：

- 源文件内容；
- 侧边栏和编辑器行为；
- 搜索索引；
- Markdown / reST 的语义解析。

修改 `.nmrui.json` 或自定义 CSS 后执行一次 `nmr rebuild` 即可生效。
