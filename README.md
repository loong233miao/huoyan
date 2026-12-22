<p align="center">
  <img src="docs/images/01-intro.png" alt="火眼 HUOYAN 先导页" width="100%" />
</p>

<h1 align="center">火眼 HUOYAN — 智能财报核查与 AI 双轨研判系统</h1>

<p align="center">
  <strong>让每一条财报结论都能回到数字计算与 PDF 原文页码——先用规则引擎算清账，再用受控 AI 辅助研判。</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11--3.14-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.162-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/SQLite-Local_%2B_Guest_Isolation-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/AI-Responses_%2F_AgentArts-C2432A?style=flat-square" alt="AI Track" />
  <img src="https://img.shields.io/badge/Tests-66_Test_Files-16a34a?style=flat-square" alt="Tests" />
  <img src="https://img.shields.io/badge/Frontend-Zero_Build_%26_No_CDN-1E2521?style=flat-square" alt="Zero Build" />
</p>

> **参赛背景**：华为 ICT 大赛创新赛参赛项目 ｜ **角色**：全栈开发、测试与验收 ｜ **周期**：2026.11 – 至今  
> **核心理念**：不让大模型做心算，也不把「未搜到」当作「未披露」。事实、计算、规则与模型推论严格分层。

---

## 🎯 30 秒速览（给面试官）

- **解决什么痛点**：上市公司年报动辄数百页，人工核对利润与经营现金流差异、验证管理层解释、排查 ST/退市条款耗时且容易漏项；而直接把整份 PDF 丢给大模型又容易产生数字幻觉与无出处结论。
- **核心工程解法**：设计 **「确定性规则轨道 + 可选 AI 深度研判轨道 + 数字防火墙」** 架构——本地使用 `Decimal` 精确复算 13 项事实与 6 项派生比率，原文摘录逐字校验并由程序锁定物理页码；仅在用户确认后调用大模型，且过滤含未计算数字的模型输出。
- **可核验指标**：
  - **`37` 个** Python 后端模块（`app/`）｜ **`66` 个**自动化测试文件（`38` 套 `unittest` + `19` 套 Node UI 单测 + `9` 套 Playwright 浏览器检查）
  - **「利润 → 现金」对账单**在 4 份真实 A 股年报样本（中际旭创 2025、新易盛 2024/2025、光迅科技 2025）上**两期勾稽残差均为 `0.00` 元**
  - 前端 **零构建依赖、零外部 CDN**（由 `scripts/build_assets.py` 生成哈希静态包），支持打印备忘录与 CSV / Markdown / JSON 导出
  - 实现基于 **180 天 Cookie 的访客工作台隔离**，支持 Docker Compose + Caddy 的阿里云 ECS 部署配置

---

## 🏗️ 系统架构

<p align="center">
  <img src="docs/images/architecture.svg" alt="火眼双轨系统架构图" width="100%" />
</p>

### 关键工程取舍

1. **为什么坚持 `Decimal` + 显式拒判，而不是让 LLM 直接算同比？**  
   金融口径容错率极低。火眼规定同比容差 `0.05` 个百分点、金额容差 `0.01`；外币、逆序列、负/零基期、合并范围不一致或 ST 核查数据不足时，**严格拒判为「证据不足」**，杜绝模型强行编造结论。
2. **为什么引入「数字防火墙」与程序锁页码？**  
   AI 深度研判与「问火眼」启用时，仅发送复算指标与限量候选原文片段（正文与附注最多 27 个片段）；返回内容必须通过逐字摘录校验、物理页码由程序确定，包含未计算数字的模型句子会被数字防火墙拦截。
3. **为什么做「双模式」与按需确认费用？**  
   「仅规则核对」零 API 费用、完全离线可用；模型调用必须经用户确认，结果持久化缓存，支持 OpenAI 兼容协议（`Responses` / `Chat Completions`）与华为云 `AgentArts` 运行时（`agentarts_runtime/`）。
4. **PDF 原件预览并发安全**：  
   使用 `pypdfium2` + 串行锁完成本机渲染，限定像素与页面尺寸，避免高分辨率并发渲染打爆内存；扫描/混合 PDF 接入 `RapidOCR` + `pdfplumber` 输出待核对候选单元格。

---

## 🖼️ 实机界面演示

> 以下截图均来自本仓库代码在本机隔离副本（零外网模型调用）上的实机渲染；报告页使用仓库内置的**合成演示数据（澄川制造，`app/diagnosis_demo.py`）**，点云页使用**模拟 PLY 数据**，均已在界面明确标注，不冒充真实上市公司披露。

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/02-workbench.png" alt="核查工作台" width="100%" /><br/>
      <sub><b>核查工作台</b>：拖入 PDF / UTF-8 TXT 即刻启动复算，配套「我的跟踪台」与 Ctrl+K 全局检索</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/03-library.png" alt="全市场财报目录" width="100%" /><br/>
      <sub><b>全市场财报目录</b>：索引巨潮资讯沪深北年报/季报/半年报，支持简拼（如 <code>zjxc</code>）与年度筛选</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/04-report-dashboard.png" alt="自动分析报告驾驶舱" width="100%" /><br/>
      <sub><b>自动分析报告驾驶舱（合成数据演示）</b>：四项核心 KPI、三大分析透镜入口与信号雷达（<code>6/6 关注信号</code>）</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/05-diagnosis-cards.png" alt="火眼已核对诊断卡片" width="100%" /><br/>
      <sub><b>「火眼已核对」诊断卡（合成数据演示）</b>：展示复算增速差、毛利率变动与「核对原文」溯源按钮</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/06-rules.png" alt="规则与方法页" width="100%" /><br/>
      <sub><b>规则与方法</b>：公开 6 大诊断主题、13 项财务事实与显式初筛阈值，不藏黑盒逻辑</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/07-ply-3d.png" alt="同行点云三维演示" width="100%" /><br/>
      <sub><b>三维同行点云（PLY 模拟数据）</b>：支持 K 均值分群、密度投影、拖拽旋转与缩放交互</sub>
    </td>
  </tr>
</table>

<details>
<summary><b>🎨 查看品牌升级提案：烛微 LUCERNA（设计稿，网页尚未替换）</b></summary>
<br/>
<p align="center">
  <img src="docs/brand/brand-board.png" alt="烛微 LUCERNA 品牌提案" width="90%" />
</p>
<p align="center"><sub>详见 <a href="docs/brand/品牌规范.md">docs/brand/品牌规范.md</a>：完整定义了 Ink / Paper / Cinnabar / Sage 色板与 SVG 标志规范。</sub></p>
</details>

> 更多真实 A 股财报（中际旭创、新易盛等）逐页复盘与功能说明见 [`docs/我用Qoder开发火眼的过程.md`](docs/我用Qoder开发火眼的过程.md)（其中历史截图路径待从本地工作区补传）。

---

## 🧰 核心技术栈

| 层级 | 技术选型 | 职责 |
| --- | --- | --- |
| **后端与 API** | Python 3.11–3.14 · FastAPI · Uvicorn · Pydantic | REST API、上传校验、Host/跨源拦截、任务路由与导出 |
| **精确计算与规则** | `Decimal` · 自研解析/勾稽/核查模块 | 指标复算、六大经营诊断、三大分析透镜、深交所 2026 ST/退市条款核查 |
| **文档解析与 OCR** | `pypdf` · `pypdfium2` · `pdfplumber` · Pillow · `RapidOCR` · `onnxruntime` | PDF 文字提取、原页串行渲染、有框/无框/扫描表候选识别 |
| **AI 编排与防幻觉** | OpenAI 兼容协议 (`Responses` / `Chat Completions`) · 华为云 `AgentArts` | 双模式深度研判、正文与附注研读、数字防火墙与引文校验 |
| **存储与部署** | SQLite (`reports.db` / `catalog.db` / `guest-reports.db`) · Docker Compose · Caddy | 本机持久化、全市场索引库、180 天 Cookie 访客隔离、HTTPS 容器化部署 |
| **前端与可视化** | 原生 HTML / CSS / JS · SVG · WebGL/PLY 点云 | 零构建零 CDN、响应式驾驶舱、打印备忘录、三维经营坐标 |
| **测试体系** | `unittest` (38) · Node `.cjs` (19) · Playwright `.mjs` (9) | 规则单测、接口回归、隔离数据库浏览器验收 |

---

## 📁 目录结构

```text
huoyan/
├── app/                  # 37 个后端功能模块
│   ├── main.py           # FastAPI 路由、上传校验、访客隔离与导出
│   ├── automatic.py      # 主要指标表自动提取与同比初筛
│   ├── diagnosis.py      # 六大经营诊断（13 项事实 + 6 项派生比率）
│   ├── bridge.py         # 利润 → 现金对账单（两期勾稽容差 1 元）
│   ├── claims.py         # 观点验真（拆解事实与推论）
│   ├── changes.py        # 跨年变化账本与追溯调整提示
│   ├── listing_rules.py  # 深交所主板 ST/退市条款核查（2026 修订）
│   ├── periodic.py       # 季报 / 半年报单季还原与环比分析
│   ├── catalog.py        # 巨潮资讯全市场财报目录索引
│   ├── llm.py / analyst.py / ask.py  # 模型协议、深度研判与数字防火墙
│   ├── agentarts.py      # 华为云 AgentArts 适配器
│   ├── ocr.py / preview.py / table_layout.py  # OCR、PDFium 渲染与表格识别
│   └── sharing.py        # 180 天 Cookie 访客工作台隔离
├── agentarts_runtime/    # AgentArts 容器化运行时（含独立 Dockerfile）
├── web/                  # 零构建前端源码与 PLY 点云数据
├── deploy/               # 阿里云 ECS 部署配置（Dockerfile / compose.yml / Caddyfile）
├── scripts/              # build_assets.py、sync_catalog.py、model_setup.py 等工具脚本
├── tests/                # 38 套 Python 单测 + 19 套 Node UI 测试 + 9 套浏览器检查
└── docs/                 # 开发过程复盘、各版本说明、品牌规范与 SVG/截图资源
```

---

## 🚀 快速启动与测试

### 1. 本机运行（Windows PowerShell）

环境要求：Python 3.11+（实测 Python 3.14）、可选 Node.js（用于前端检查）。

```powershell
# 一键启动（或按下方手动步骤）
./start.ps1

# 手动步骤
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
./.venv/Scripts/python.exe scripts/build_assets.py
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8765
```

访问 <http://127.0.0.1:8765>（Swagger API 文档：<http://127.0.0.1:8765/docs>）。

> **说明**：配置大模型请运行 `./configure-model.ps1`（密钥仅保存于被 `.gitignore` 忽略的 `data/runtime/model.json`，无密钥时自动以零费用的规则模式运行）。阿里云 ECS 容器化部署详见 [`deploy/README.md`](deploy/README.md)。

### 2. 运行自动化测试

```powershell
# Python 规则与接口测试（使用临时 SQLite，不修改业务库）
./.venv/Scripts/python.exe -m unittest discover -s tests -v

# 前端语法与浏览器隔离检查（禁用外部模型网络）
node --check web/app.js
./.venv/Scripts/python.exe tests/review_browser_server.py
node tests/browser_check.mjs
```

---

## 📜 演进历程与更新记录

项目坚持小步迭代与文档留痕，完整过程记录见 [`docs/我用Qoder开发火眼的过程.md`](docs/我用Qoder开发火眼的过程.md) 及各版本说明：

| 日期 / 版本 | 核心迭代 | 验证与交付 |
| --- | --- | --- |
| **2026-11-14** · MVP / v0.2 | 搭建 FastAPI + SQLite 工作台，实现 `Decimal` 金额换算与同比规则、「上传即出结果」与六大经营诊断 | 合成素材 + 6 份真实年报版式回归；见 [本地 MVP 验收](docs/本地MVP验收记录.md) |
| **2026-11-15** · v0.3–v0.5 | 分析师驾驶舱、并排对比、三大分析透镜（对账单/观点验真/变化账本）、一页结论与「问火眼」+ 数字防火墙 | 4 份真实年报两期勾稽残差均为 `0.00` 元；接入 `Responses` 与 `Chat Completions` 双协议 |
| **2026-11-15** · v0.6–v0.8 | 自动补查证据、AI 分析师研判结论、正文与附注一次请求研读（最多 27 个候选片段）与逐字摘录校验 | 新易盛 2024 年报完成一次真实模型联调并保存九条披露 |
| **2026-11-17** · v0.9 | 报告页吸顶导航、白话化比率卡片、交互与液态玻璃视觉打磨 | 见 [交互复验](docs/2026-11-17-interaction-followup.md) |
| **2026-11-18 – 11-19** | 接入巨潮资讯全市场财报目录、季报/半年报单季还原、深交所主板 ST/退市条款核查、180 天 Cookie 访客隔离 | 见 [临时分享说明](docs/临时分享使用说明.md) |
| **2026-11-22 – 11-23** | 将三维点云升级为真实年报经营坐标、落地年报/季报「速读顺序」与「按生意选指标」、验证华为云 AgentArts 问答 | 见 [AgentArts 与扫描财报](docs/AgentArts-和扫描财报.md) |
| **2026-11-24 – 11-25** | 整理 26 条可复用开发指令、补充阿里云 ECS Docker 部署方案（`deploy/`）与 `烛微 LUCERNA` 品牌规范提案 | 见 [部署说明](deploy/README.md) 与 [品牌规范](docs/brand/品牌规范.md) |
| **2026-12-14** · Git 基线 | 建立公开仓库基线 `850caa1`（排除私有数据与运行库），在 [`codex/private-workflow`](../../tree/codex/private-workflow) 分支约定审核与变更记录规范 | 保留完整基线提交 |
| **2026-12-21** · 文档分支 | 在 [`codex/research-preview`](../../tree/codex/research-preview) 分支补充错列与并发写回说明、访客工作区、AgentArts 观点验真配置与 PR 模板 | 10 条细化文档提交 |
| **2026-12-22** · 展示升级 | 重构面试官可读版 `README.md`，补充双轨架构 SVG 图、6 张本机实机渲染截图与完整演进时间线 | 保留原有提交历史与分支 |

---

## ⚠️ 使用边界与免责声明

- 本项目是一致性核查与经营研读辅助工具，**不构成审计意见、舞弊认定或任何投资建议**，也不预测股价。
- 财务报表解析仅针对支持的中文人民币版式（文件上限 `12 MB` / `500` 页 / `200 万` 字符）；扫描页 OCR 候选及复杂跨页表格仍需结合 PDF 原件人工复核。
- 本地版仅绑定 `127.0.0.1`；面向不可信公网输入前，需补充正式身份认证、HTTPS、上传进程隔离、异步超时与资源限制治理。
- **方法参考**：事实优先与原文溯源交互思路参考自 [ai-azhou/pdf-to-interactive-web](https://github.com/ai-azhou/pdf-to-interactive-web)（MIT），为面向财务场景的独立实现；速读框架参考了知乎公开财报读法讨论。

---

## 📎 延伸阅读

- [火眼完整使用说明](docs/火眼完整使用说明.md) ｜ [高级功能完整操作示例](docs/高级功能完整操作示例.md)
- [我用 Qoder 开发火眼的过程](docs/我用Qoder开发火眼的过程.md) ｜ [AgentArts 和扫描财报](docs/AgentArts-和扫描财报.md)
- [阿里云 ECS 部署说明](deploy/README.md) ｜ [烛微品牌规范提案](docs/brand/品牌规范.md)
