<p align="center">
  <img src="docs/images/01-intro.png" alt="火眼 HUOYAN 最新研究预览版先导页" width="100%" />
</p>

<h1 align="center">火眼 HUOYAN — A 股财报确定性核查与深度研究工作台</h1>

<p align="center">
  <strong>把年报、半年报或季报拖进来，先用确定性规则算清收入、利润与经营现金，再把每一条判断钉回 PDF 原文页码；需要追问时，由华为云 AgentArts 承担受控的「观点验真」。</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11--3.14-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/FastAPI-0.162-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Latest_Branch-codex%2Fresearch--preview-C2432A?style=flat-square" alt="Latest Branch" />
  <img src="https://img.shields.io/badge/Backend-59_Modules-1E2521?style=flat-square" alt="Modules" />
  <img src="https://img.shields.io/badge/Tests-491%2B_Python_%2F_23_Node_UI-16a34a?style=flat-square" alt="Tests" />
  <img src="https://img.shields.io/badge/Frontend-Zero_Build_%26_No_CDN-8C9A7E?style=flat-square" alt="Zero Build" />
</p>

> **分支说明（重要）**：仓库当前默认分支 `main` 保存 **2026-12-14** 重构前稳定基线（`37` 个后端模块）；**项目最新进度位于 [`codex/research-preview`](../../tree/codex/research-preview) 分支（2026-12-21，领先 `main` `101` 次提交，`59` 个后端模块、`90` 个测试文件）**。下方架构图与实机截图均基于最新的 **`codex/research-preview`** 分支本机运行截取。  
> **参赛背景**：华为 ICT 大赛创新赛参赛项目 ｜ **角色**：全栈开发、测试与验收 ｜ **周期**：2026.11 – 至今

---

## 🎯 30 秒速览（给面试官）

- **解决什么痛点**：上市公司财报动辄数百页，人工核对利润现金差、产销存矛盾、附注口径变更与 ST/退市条款耗时易漏；直接把整份 PDF 丢给大模型又容易产生数字幻觉与无出处结论。
- **从「核查工具」升级为「研究工作台」（101 次迭代）**：
  - **本地确定性研究引擎**：`59` 个 Python 模块覆盖 `Decimal` 精确复算、「利润 → 现金」对账单、产销存与经营周期交叉核对、附注账龄/跌价/资本化研发勾稽、全市场单季快照筛选、十年三表与五年经营目标核对、深交所 2026 修订 ST/退市条款核查。
  - **火眼观点与大师视角**：用白话比率卡片（如「每 100 元收入留下 X 元毛利」）呈现变化，接入 6 种公开投资方法推演分歧、反证与改判条件；数据不足时**严格拒判、绝不硬演**。
  - **独立「我的跟踪」逐期复盘**：保留原判断、反证与历史修订，新财报入库后自动对照复核。
  - **「观点验真」统一为唯一 AgentArts 持久化后台任务**：移除重复的旧版「问火眼」入口，后台分析支持切页续查并锁定并发输入；保留数字防火墙与程序锁页码。
- **可核验实证**：
  - 实测复现**新易盛 2025 年报第 16 页**：产销存 `1,634 − 1,603 = 31 万只` 与库存 `144 → 175 万只` 吻合，但重算同比 `(175−144)/144 ≈ 21.53%` 与表内披露 `22.53%` 存在差异，自动标出「库存同比待核」并直链原页。
  - **「利润 → 现金」对账单**在 4 份真实 A 股年报样本（中际旭创 2025、新易盛 2024/2025、光迅科技 2025）上**两期勾稽残差均为 `0.00` 元**。
  - `codex/research-preview` `CHANGELOG.md` 记录 **`491–510` 项 Python 测试、`23–24` 组 Node 前端测试**持续回归通过。

---

## 🏗️ 最新架构设计（`codex/research-preview`）

<p align="center">
  <img src="docs/images/architecture.svg" alt="火眼最新研究预览版架构图" width="100%" />
</p>

### 关键工程取舍

1. **为什么坚持「规则算清 + 缺据拒判」，不让模型做心算？**  
   同比容差 `0.05` 个百分点、金额容差 `0.01`；外币、逆序列、负/零基期、列序冲突、附注口径变化或缺乏可比原文时一律显式拒判为「证据不足 / 暂不推演」。
2. **为什么把「观点验真」收口为唯一的 AgentArts 持久化后台任务？**  
   早期同时存在「问火眼」和「观点验真」容易误导用户以为走的是不同模型或免费规则分支；最新迭代已彻底清理死代码与重复入口，分析任务按工作区和报告持久化，切页自动续查并锁定并发输入。
3. **为什么要区分「披露时点版本」与「事后追溯快照」？**  
   在长期十年三表与全市场筛选中，火眼保存披露时点观察记录，严格阻止公告日之后的追溯调整污染当时的经营推论，避免把「事后视角」误当「当时证据」。
4. **零构建零 CDN 与访客隔离**：  
   前端通过 `scripts/build_assets.py` 打包为带哈希的静态资源，支持 `180` 天 Cookie 访客工作台隔离、本机串行锁 PDFium 原页渲染与 Docker Compose + Caddy 部署。

---

## 🖼️ 最新实机界面演示（`codex/research-preview`）

> 以下截图均来自 **`codex/research-preview` 分支（`c05e4b2`，2026-12-21）** 在本机隔离副本（零外网模型调用）上的实机渲染；报告页使用仓库内置**合成演示数据（澄川制造，`app/diagnosis_demo.py`）**，仅用于展示界面与交互流程，不冒充真实上市公司披露。

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/02-workbench.png" alt="新版研究工作台首页" width="100%" /><br/>
      <sub><b>新版顶部导航与研究工作台</b>：精简为「首页 / 公司研究 / 对比研究 / 我的跟踪」，拖入财报即刻分析</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/03-library.png" alt="报告资料库与全市场筛选" width="100%" /><br/>
      <sub><b>报告资料库</b>：整合「全市场财报 / 全市场筛选 / 已入库」，支持按关注信号与定期报告类型筛选</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/04-report-overview.png" alt="报告研究概览与四项趋势曲线" width="100%" /><br/>
      <sub><b>公司研究概览（合成数据演示）</b>：整合「综合解读 / 财务数据 / 历史趋势 / 原文与公告 / 完整核查」与四项同口径趋势小图</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/05-ratio-cards.png" alt="白话化比率卡片" width="100%" /><br/>
      <sub><b>白话比率卡片（合成数据演示）</b>：以「每 100 元收入…」直观展示盈利、现金、应收、存货、毛利与费用变化</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/images/06-opinion-landscape.png" alt="火眼观点与大师视角入口" width="100%" /><br/>
      <sub><b>火眼观点与大师视角（合成数据演示）</b>：展示核心增速差判断、「看看大师怎么说」推演入口与同口径自选对照</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/images/07-tracking.png" alt="独立我的跟踪页" width="100%" /><br/>
      <sub><b>独立「我的跟踪」页</b>：从火眼观点一键关注问题，按新财报逐期复盘判断与反证（本地浏览器持久化）</sub>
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

---

## 🧰 核心技术栈

| 层级 | 技术选型 | 职责 |
| --- | --- | --- |
| **后端与 API** | Python 3.11–3.14 · FastAPI · Uvicorn · Pydantic | REST API、上传校验、Host/跨源拦截、后台任务持久化与导出 |
| **确定性研究引擎** | `Decimal` · `59` 个业务模块（`codex/research-preview`） | 指标复算、对账单、产销存与周期核对、附注勾稽、全市场筛选、十年三表、ST 条款核查 |
| **检索与观点推演** | `reading_ranker` 本地概念排序 · `master_views` | 口语问题定位财报附注、6 种公开投资方法交叉检验与反证 |
| **文档解析与 OCR** | `pypdf` · `pypdfium2` · `pdfplumber` · Pillow · `RapidOCR` · `onnxruntime` | PDF 文字提取、原页串行渲染、扫描页候选 OCR（上限 16 页） |
| **AI 接入与防幻觉** | 华为云 `AgentArts`（`8764` 独立启动）· OpenAI 兼容协议 | 唯一「观点验真」模型通道、后台持久化任务、逐字引文校验与数字防火墙 |
| **存储与部署** | SQLite · Docker Compose · Caddy | 本机报告库、全市场目录索引、180 天 Cookie 访客隔离、HTTPS ECS 部署 |
| **前端与可视化** | 原生 HTML / CSS / JS · SVG · 趋势曲线 · WebGL/PLY | 零构建零 CDN、响应式研究工作台、打印备忘录 |
| **测试体系** | `unittest` (59 文件 / 491+ 用例) · Node `.cjs` (23) · Playwright `.mjs` (8) | 规则单测、接口回归、实报核对与浏览器端到端验收 |

---

## 📁 目录结构（`main` 基线与 `codex/research-preview` 对照）

```text
huoyan/
├── app/                  # 后端引擎（main: 37 模块；codex/research-preview: 59 模块）
│   ├── main.py           # FastAPI 路由、上传校验、访客隔离与导出
│   ├── automatic.py / diagnosis.py / bridge.py / claims.py / changes.py
│   ├── periodic.py / catalog.py / listing_rules.py / ocr.py / preview.py / sharing.py
│   ├── [预览分支新增] cycle_reading.py · growth_drivers.py · industry_chain.py
│   ├── [预览分支新增] long_review.py · market_screen.py · master_views.py
│   └── [预览分支新增] reading_ranker.py · note_amounts.py · capital_review.py 等
├── agentarts_runtime/    # 华为云 AgentArts 容器化运行时（独立 Dockerfile）
├── web/                  # 零构建前端源码（预览分支新增 research.js / market-screen.js 等）
├── deploy/               # 阿里云 ECS 部署配置（Dockerfile / compose.yml / Caddyfile）
├── scripts/              # build_assets.py、sync_catalog.py、model_setup.py 等工具脚本
├── tests/                # 自动化测试（预览分支：59 Python + 23 Node UI + 8 浏览器检查）
├── data/samples/         # 公开年报样本元数据与来源清单（不含 PDF 本体）
└── docs/                 # 架构图、品牌规范、最新预览版实机截图与过程文档
```

---

## 🚀 快速启动与测试

### 1. 本机运行（Windows PowerShell）

环境要求：Python 3.11+（实测 Python 3.14.4）；推荐切换至最新预览分支体验完整研究工作台：

```powershell
# 可选：切换到最新研究预览分支
git checkout codex/research-preview

# 一键建环境、装依赖、构建前端并启动（http://127.0.0.1:8765）
.\start.ps1

# 接入华为云 AgentArts「观点验真」（独立端口 http://127.0.0.1:8764）
.\start-agentarts.ps1
```

### 2. 运行自动化测试

```powershell
.\.venv\Scripts\python.exe scripts/build_assets.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
Get-ChildItem tests -Filter *.cjs | ForEach-Object {
    node $_.FullName
    if ($LASTEXITCODE) { throw $_.Name }
}
```

> 阿里云 ECS 部署见 [`deploy/README.md`](deploy/README.md)；无模型密钥时所有规则复算、趋势曲线与原文回查仍可离线完整运行。

---

## 📜 演进历程与分支记录（保留全部历史）

| 日期 / 分支 | 核心迭代 | 验证与交付 |
| --- | --- | --- |
| **2026-11-14 – 11-25** | MVP → v0.9 全栈落地：六大经营诊断、三大分析透镜、全市场目录、季报单季还原、ST/退市核查、访客隔离、三维坐标、AgentArts 联调与阿里云部署方案 | 4 份真实年报勾稽残差 `0.00` 元；见 [我用 Qoder 开发火眼的过程](docs/我用Qoder开发火眼的过程.md) |
| **2026-12-14** · `main` (`850caa1`) | 建立重构前源码与测试基线（排除私有数据与运行库），在 [`codex/private-workflow`](../../tree/codex/private-workflow) 约定 PR 与变更记录规范 | 328 项 Python 测试、19 组前端检查通过 |
| **2026-12-14 – 12-15** · `codex/research-preview` | 上线观点优先研究工作台、恢复先导页、独立「我的跟踪」页、四项同口径趋势曲线、本地财务概念排序检索、五类经营核查 | 377 项 Python、21 组前端测试通过 |
| **2026-12-18** · `codex/research-preview` | 季报与半年报统一进研究视图、补齐上年分季度扣非比较、接入方法卡与巨潮公告检索、修复千元/整数/跨行单位识别 | 395 项 Python、21 组前端测试通过 |
| **2026-12-19 – 12-20** · `codex/research-preview` | 全市场单季快照筛选（`5,529` 家三季报实跑）、6 种大师视角推演、产销存与上下游对照、十年三表、五年经营目标与附注勾稽、一页七问 | 491–510 项 Python、24 组前端测试通过 |
| **2026-12-21** · `codex/research-preview` (`c05e4b2`) | 收口「观点验真」为唯一 AgentArts 持久化后台任务，清理旧版死代码，用新易盛年报实证重写文档并简化 PR 模板 | 491 项 Python、23 组前端测试通过；领先 `main` `101` 次提交 |
| **2026-12-22** · 展示升级 | 切换全部实机截图与架构图至最新 **`codex/research-preview`** 版本，并补齐各顶层目录/文件作用说明与简洁提交记录 | 完整保留全部提交与分支历史 |

---

## ⚠️ 使用边界与免责声明

- 本项目是一致性核查与经营研读辅助工具，**不构成审计意见、舞弊认定或任何投资建议**，也不预测股价。
- 文件上限 `12 MB` / `500` 页 / `200 万` 字符，扫描件最多自动识别 `16` 个无文字层页面；OCR 金额与复杂跨页表格需结合 PDF 原件核对。
- 本地版默认仅绑定 `127.0.0.1`；面向公网开放前需补充正式身份认证、HTTPS、上传进程隔离与资源限制治理。
