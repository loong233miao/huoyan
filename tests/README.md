# 自动化测试与浏览器验收（`tests/`）

包含 Python `unittest` 规则/接口单测、Node.js `.cjs` 前端单测以及 Playwright `.mjs` 浏览器端到端检查。

- `main` 分支：`38` 套 Python + `19` 套 Node UI + `9` 套浏览器检查
- `codex/research-preview` 分支：`59` 套 Python（`491+` 用例）+ `23` 套 Node UI + `8` 套浏览器检查
- 测试使用隔离 SQLite 副本并默认禁用外部模型网络。
