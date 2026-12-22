# 后端核心模块（`app/`）

基于 FastAPI、SQLite 与 `Decimal` 的确定性财报核查与研究引擎。

- `main.py`：API 路由、上传校验、访客隔离与导出
- `automatic.py` / `diagnosis.py` / `periodic.py`：指标自动提取、六大经营诊断与季报单季还原
- `bridge.py` / `claims.py` / `changes.py`：利润→现金对账单、观点验真与跨年变化账本
- `listing_rules.py` / `catalog.py`：深交所主板 ST/退市核查与巨潮全市场目录索引
- `ocr.py` / `preview.py` / `agentarts.py` / `llm.py`：OCR、PDF 原页渲染与模型适配

> 最新 `codex/research-preview` 分支已扩展至 **59** 个后端模块（新增周期核对、大师视角、全市场筛选、十年三表等）。
