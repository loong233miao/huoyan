# 火眼开发约定

## 私有仓库

- 仅使用项目所有者的个人 GitHub 私有仓库。推送或创建 PR 前核对 `origin`、当前账号、仓库所有者和 `visibility=PRIVATE`；无法确认就停止。不得公开、邀请协作者或添加第三方服务。
- 只按明确路径暂存本次修改，核对 `git diff --cached --stat` 和实际差异。不得提交密钥、个人联系方式、用户财报、运行数据库、日志、截图、交付包或带访问凭据的链接。不要强行添加被忽略的文件。
- 不在聊天、提交、PR 或日志中粘贴令牌和口令。登录由用户在 GitHub 官方页面完成。

## 记录与合并

- 初次导入以当前源码为基线，不伪造历史提交。之后从最新 `main` 开独立的 `codex/<简短主题>` 分支；先检查工作区，不覆盖或夹带已有改动。
- 每个独立改动单独提交，中文说明改了什么、为什么。需要用户确认的改动保持在分支内，不直接向 `main` 推送，不强推或改写已共享历史。
- 提交前运行相关测试。新检出或修改前端后，先用 `.\.venv\Scripts\python.exe scripts/build_assets.py` 生成资源；不提交 `web/assets/` 下的生成包。完整检查使用 `.\.venv\Scripts\python.exe -m unittest discover -s tests` 和 `tests/` 下各个 `.cjs` 测试。OCR 实报用例依赖本地样本，来源和校验值见 `data/samples/annual-reports/sources.json`。
- 按用户授权推送功能分支并开草稿 PR，说明变更范围、验证结果、未验证项和风险，交付 PR 链接。之后的反馈在同一分支追加提交。
- 必须等用户明确批准当前 PR 的最新版本后才可合并。使用 **Create a merge commit** 保留每个提交和合并节点；不自动合并、不 squash、不 rebase 合并。若有新提交，重新请用户确认。
