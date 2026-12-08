# NoteManager 项目注意事项

> 由 pi 在启动时自动加载（见 pi 文档 "Context Files"）。记录本项目特有的协作约定。

## 分支与提交

- **AI 不直接修改主线**（`master` 及用户的开发主线）。每个特性拉一个 `fea-dev-<特性名>` 分支，
  AI 在该分支上可以自由 commit（一步步解决问题，便于回溯）；用户负责 merge 回主线。
- 特性分支的生命周期 = 直到该特性**符合用户期望**：用户在分支上持续提意见，AI 在同一分支上
  迭代并提交；用户认可后才 merge。merge 完成后再开始下一个特性，不在同一分支混入其他特性。
- 主线上的修改由用户操作；AI 不在主线上 commit、不 push。
- 特性开工前：确认当前分支、`git status` 干净或已归属到正确的特性分支。
- 提交信息沿用仓库风格：中文、一句话说清做了什么（参考 `git log`）；末尾加一行 `CoAuth` 署名。
  `CoAuth` 由**实际执行本次修改的 AI Agent** 决定，使用该 Agent 的正式名称和邮箱，不要沿用其他
  Agent 的签名。例如：DeepSeek 使用 `CoAuth: Deepseek <deepseek@deepseek.com>`，GLM 使用
  `CoAuth: GLM@pi`。
