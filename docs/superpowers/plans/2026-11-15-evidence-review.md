# Evidence Review Implementation Plan

Goal: Replace generic customer homework with automatic report-local evidence search and an explicit, bounded, optionally billed model review. Fix free-form questions in the claim tab.

Design: Local review scans uploaded page text against fixed questions and returns excerpts, source pages, existing calculated facts, and search limitations. Model review performs one batch call, can only select verbatim quotes from supplied candidates, and never supplies financial verdicts or calculations. Exact quote checks prove provenance, not semantic entailment. Results remain labeled as model-organized evidence, not verified causal conclusions.

Costs: No training, fine tuning, GPU or external search. No model call on GET/upload/local analysis. Explicit POST cost consent, one model call per uncached review, bounded prompt/output, in-process cache and global request limits. No paid requests during development verification. Existing normal ask behavior remains potentially billed.

Tasks:
- [x] TDD: retrieval, grounded quote selection, model failure, cache/budget, no-secret errors and free-form claim routing.
- [x] Implement evidence review module and endpoints, preserving existing rules and model fallbacks.
- [x] Add readable automatic-review cards, model cost consent and cache feedback; render general questions as answers rather than zero scorecards.
- [x] Run Python/JS and desktop/mobile browser checks against a keyless isolated server; update docs and restart current services without changing tunnel.

Limits: Searching all pages for configured terms is not exhaustive semantic verification. Missing hits mean this search did not find evidence, not company nondisclosure. No findings of fraud, causal certainty, market-price prediction or buy/sell recommendation. External-model use must still be checked against competition rules.


## Execution Ledger

- Continued existing in-place implementation; repository files are untracked, with no reliable committed base. No user files reverted, no commit or worktree relocation.
- Retrieval, consent, quote validation, cache invalidation, failure quota, concurrent lock, no-candidate budget, API status, general-question routing and alternative-answer context are covered with keyless tests.
- Ruling: no external research or model training in this increment. Local search + exact-quote validation is not a completed semantic/causal financial investigation.
- Ruling: AI results remain in process cache/current UI; existing exports do not preserve the temporary AI selection. Documented rather than silently claiming export coverage.
- Fresh-context read-only review identified metric-question routing, no-candidate quota and claim-alternative context defects. Each fixed with failing regression then passing tests; no remaining Important/Critical findings identified in scope after those corrections.
- Verification: 159 Python tests passed, 9 CJS suites passed, all web JS syntax checks passed. Existing Starlette/httpx deprecation warning remains.
- Browser verification: isolated SQLite backup on port 8767, empty provider key and provider networking blocked. Desktop 1440px and mobile 390px passed; four review topics, collapsed candidates, investment-question answers and alternate-intent context confirmed; no JS errors or positive page overflow.
- Screenshots inspected: automatic-review-desktop.png and automatic-question-mobile.png. Artifacts in ignored test-results/.
- Dev 8765 and protected sharing 8766 restarted to v0.6.0; public HTTPS tunnel retained. Authenticated public status and local report GET verified without model calls. Sharing process metadata updated. Temporary keyless server stopped.
- No real-provider model calls made by this increment's automated tests or status/report smoke checks; paid-provider semantic selection still requires user-initiated acceptance and evaluation.
