# AgentArts Filing Questions Implementation Plan

**Goal:** Run model-powered viewpoint verification through the existing AgentArts runtime for annual, quarterly, and half-year reports, without changing the local-only check.

**Architecture:** Keep evidence search, financial calculations, and result verification in Huoyan. Add a separate runtime phase for grounded question analysis, reusing workload identity and configured model access without invoking the whole-report workflow. Gate activation explicitly so the new web app can still run against the deployed legacy runtime.

- [x] Test that the authenticated runtime handles question capability and structured question analysis, and keeps the existing filing protocol compatible.
- [x] Test the HTTP question route with and without AgentArts enabled, including consent, quote/number verification, no relevant evidence, and an upstream error without direct fallback.
- [x] Identify the actual provider in the response and website, and update the consent dialog to identify where question text and selected evidence go.
- [x] Add the startup flag and document the order: keep an alias on the working version, publish the ARM64 image, test capability, and then activate question mode.
- [x] Run Python and JS regression tests and verify the packaged ARM64 image offline. Leave the live runtime and production process untouched during local testing.
- [x] Deploy to the existing private SWR/runtime and verify one live public-filing question after cloud rollout. On 2026-11-23, `Latest` ran `v4` (image `1.0.2`), `Stable` retained `v3`, and the public filing question returned `answered` via AgentArts with a verified page 3 quote. A separate revenue question reached the model but returned `no_evidence`; numeric question coverage is not claimed by this smoke test.
