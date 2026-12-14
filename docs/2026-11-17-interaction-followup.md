# Interaction and failure-state follow-up

## Scope

- Keep the restored warm ink / ivory paper / cinnabar design and existing intro.
- Rename the viewpoint entry to `输入你的观点`.
- Replace only the lower workspace tab panel for tab, period and filter changes.
- Preserve mounted overview, analyst desk, open reading details and question drafts.
- Reject silent model-to-rules fallback after an attempted model request fails.
- Keep intentionally configured local-only analysis available and explicitly labelled.
- Add a common numeric axis, zero reference, grid marks and cumulative endpoints to the cash bridge.
- Use red positive adjustments and green negative adjustments; keep start/end totals ink-colored.
- Explain the optional advanced workflow and distinguish financial metrics, original disclosures and user opinions.

## Failure handling

- Ask: classification failure, summary exception or fully rejected summary returns `mode=unavailable`, `model_failed=true`, no blocks or fabricated summary.
- Question routing inside viewpoint verification shares the same failure contract.
- Evidence review returns an explicit failure marker; the UI shows an alert rather than fallback evidence as an AI result.
- Analyst jobs retain their failed status. The UI preserves prior analysis and explains that it is not this request's AI output.
- HTTP failures also get an explicit model-unavailable state in model-driven interactions.
- Raw upstream errors and secrets are not included in user-facing responses. No automatic paid retries are added.

## Verification

- Python: `python -m unittest discover -s tests -p 'test_*.py'` (183 tests).
- UI: all ten `tests/*_ui.cjs` suites.
- Browser: `node tests/glass_browser_check.mjs`, with the keyless isolated fixture on port 8771.
- Browser coverage includes 1440 / 1024 / 390 widths, upper DOM identity across eight tabs, period switching, chart colors and axis, expanded help, existing source reader and intro behavior.
- Model failures are mocked in tests; no paid model calls are required or claimed successful.
- Chart unit coverage includes negative cumulative amounts and all-zero input without fabricated minimum bar lengths.
- Browser screenshots and latest results are in `test-results/v3-final/`.

## Running instance

- Updated backend started at `http://127.0.0.1:8772/`, using the existing local report database.
- `/`, `/library` and `/api/status` returned HTTP 200 there.
- Existing services on ports 8765/8766 could not be restarted by this session; their already-loaded Python behavior is not claimed updated. Their static frontend assets are shared with the new build.
- No public tunnel availability is claimed.
