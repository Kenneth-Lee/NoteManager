# NoteManager 项目注意事项

> 由 pi 在启动时自动加载（见 pi 文档 "Context Files"）。记录本项目特有的协作约定。

## 分支与提交

- **AI 不直接修改主线**（`master` 及用户的开发主线）。开工时拉一个 `fea-dev-<特性名>` 分支，
  AI 在该分支上可以自由 commit（一步步解决问题，便于回溯）；用户负责 merge 回主线。
- 开发分支首先服务于用户合入前的自测与检查：**用户没有合入时，AI 复用当前开发分支**继续
  迭代或做后续工作，不必等 merge，也不必另起分支（用户另有要求除外）。用户认可后由用户
  merge 回主线。
- 主线上的修改由用户操作；AI 不在主线上 commit、不 push。
- 特性开工前：确认当前分支、`git status` 干净或已归属到正确的特性分支。
- 提交信息沿用仓库风格：中文、一句话说清做了什么（参考 `git log`）；正文末尾加一行标准 git
  trailer 署名 `Co-authored-by: <Agent 名> <邮箱>`（不是自定义的 `CoAuth:` 行——`git log
  --format=%(trailers)` 取不到，托管平台也不认）。署名由**实际执行本次修改的 AI Agent** 决定，
  不要沿用其他 Agent 的签名。例如：DeepSeek 使用 `Co-authored-by: DeepSeek <deepseek@deepseek.com>`，
  GLM 使用 `Co-authored-by: GLM <glm@pi.local>`。
- 非交互环境提交时不要让 git 打开编辑器：`GIT_EDITOR=true git commit -m "<标题>" -m "Co-authored-by: …"`
  （或 `--trailer "Co-authored-by: …"`；amend 时加 `--no-edit`）。
