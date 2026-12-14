# Business Diagnosis Implementation Plan

> **For agentic workers:** Use executing-plans inline, with test-driven-development. User approved option C and delegated implementation choices. No automatic commits or external document transmission.

**Goal:** Upload a report and receive evidence-linked operating diagnostics, without manual entry or stock-price predictions.

**Architecture:** Separate extracted facts, Decimal calculations, rule-based signals and keyword-retrieved investigation leads. Keep original arithmetic checks and manual ledger independent. Future model/AgentArts integration remains unconnected and explicitly labeled.

**Tech Stack:** Existing FastAPI, SQLite, pypdf and vanilla JS/CSS; no new dependencies.

**Spec:** Approved option C in this chat: single-report growth quality, profit/cash divergence, receivables/inventory, supporting evidence, alternative explanations; later multi-period/industry/model integration.

## Global Constraints
- Preserve existing uploads, originals, manual inputs and unrelated untracked files.
- Local-only; no model calls, cloud purchases, keys or external transmission.
- Missing/conflicting/unsupported facts stay missing, never zero. Two periods do not establish a cycle or a stock-price forecast.
- Source quotes are literal; keyword matches are investigation leads, not confirmed explanations.
- Diagnostics are rule-based screening, not audit opinions, enterprise credit ratings or semantic claim verification.

## Review Focus
- Parent-company tables must not contaminate consolidated facts; test explicit section transitions.
- Restated/foreign-currency/malformed/conflicting columns must abstain; test unit, period and duplicate conflicts.
- Zero/negative baselines cannot use ordinary growth; test losses, zero revenue and missing values.
- Balance-sheet closing stock is not a turnover metric; test labels and formulas.
- Exports and older reports must remain usable without manual confirmation; test upload, rerun and MD/JSON.

## Tasks
- [x] 1. Tests RED: extraction from supported key tables and consolidated statements, section continuation, source integrity and refusal boundaries. Implement `app/diagnosis.py` facts and computation. Verify targeted tests.
- [x] 2. Tests RED: six diagnosis cards, candidate leads vs causes, Decimal thresholds, missing facts and baseline refusals. Implement signals, hypotheses, refutation checks and disclosed coverage.
- [x] 3. Tests RED: automatic upload/rerun, synthetic diagnosis demo, JSON/Markdown export. Integrate in `app/main.py`, preserve previous APIs and originals.
- [x] 4. Add default diagnosis tab, executive overview, metric strip, six evidence-linked cards, investigation leads and method disclosure; keep previous data/manual tabs. Verify JS and browser desktop/mobile.
- [x] 5. Run whole suite and six development PDFs; inspect extracted values against original text, document supported limits and missing capabilities. Read-only independent final review, fix important findings, rerun suite.

## Progress / Rulings
- Work in existing workspace: project files are untracked and user requested upgrading this running project; moving into an empty worktree would omit their app and uploads. No commit requested.
- Implement deterministic diagnosis first. Broad semantic narrative validation, true quarterly trends and causal attribution are deferred, not simulated.
- Final verification: 67 Python tests PASS, Node rendering test PASS, both JS syntax checks PASS. Six full development PDFs processed; five identify13/13 facts and6/6 computable topics, Tianfu11/13 and4/6. These are development coverage counts, not extraction accuracy estimates.
- Independent read-only reviewer found reversed balance columns, foreign currency mixing, oversized Decimal failures and substring row identity. Added RED regression tests and fixed; reviewer rechecked16 diagnosis tests and found no remaining material issues within supported scope.
- Browser verified default six-card synthetic output, source-fact expansion and export dialog; mobile390px DOM width375px with no overflow. Viewport reset; final screenshot in test-results/huoyan-diagnosis-desktop.png, browser error logs empty. No runtime user-data migration/deletion; rerun automatic upgrades old reports on demand.
