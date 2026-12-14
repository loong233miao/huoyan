# AgentArts and OCR implementation plan

**Goal** — Run the financial-analysis workflow on a configurable AgentArts runtime and surface page-linked OCR table candidates.

**Architecture** — The runtime requests an allowlisted filing check and writes the interpretation. 火眼 selects official filings, computes comparisons, and validates output. Local OCR uses page coordinates and explicit period and unit labels. OCR candidates stay outside the verified facts used by rules and models.

**Checks**

- [x] Exercise both analysis endpoints with a local stand-in for the cloud runtime. Cover consent, rejected actions, cache reuse, and outages.
- [x] Ship the deployable runtime, configuration guide, and visible result provider.
- [x] Exercise guarded table extraction on annual and interim scans with mismatched columns, units, and low-confidence numbers.
- [x] Test a mixed PDF and a real raster-only PDF. Verify the amounts and the original-page preview through the upload API.
- [x] Rebuild frontend assets and run the full Python and UI checks.

Cloud acceptance remains pending until a competition runtime, invocation credential, and model access are available.
