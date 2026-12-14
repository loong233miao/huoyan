# 访客工作台 Implementation Plan

> **For agentic workers:** 使用 executing-plans 按步骤执行。

**Goal:** 不注册即可使用私有工作台，公共目录不受影响。

**Architecture:** `ShareGate` 校验团队口令后建立签名 Cookie，只通过可信 ASGI scope 传入访客身份。FastAPI 依赖给每次请求绑定只访问当前所有者的 `Store`，后台回写也使用这个实例。

**Tech Stack:** FastAPI、Starlette、SQLite、Python 标准库、原有静态前端。

**Spec:** `docs/superpowers/specs/2026-11-18-visitor-workspace-design.md`

## Global Constraints

现有分享入口口令、全市场目录和外观保留。本机继续按原方式使用；旧报告无可靠归属，不自动认领。测试不调用外部模型。

## Review Focus

直接报告地址、附件、导出、变更账本、同期配对和目录导入标记均要隔离。缺少或失效的 Cookie 不开启隐式共享库。重启保持访客身份；旧库保留。跨访客写入返回不存在，不改变报告。

## Tasks

- [x] 在 `tests/test_share.py` 验证两个独立会话的报表列表、详情、原件、导出、对比、编辑、删除、配对、目录标记，先确认旧实现不满足测试。
- [x] 在 `app/sharing.py` 签发持久访客 Cookie，使用独立 `guest-reports.db`。在 `app/main.py` 为全部报告 SQL 和后台保存绑定所有者；保留本机行为。
- [x] 补充 `web/app.js` 的私有工作台提示与无法打开报告时的提示；更新 `README.md`、`scripts/share_state.py`，不再创建共享快照。
- [x] 重建资产，执行全量测试和两个会话的 HTTP 验证；更新已运行的同一分享链接，核对旧数据库未改变。
