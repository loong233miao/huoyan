# Responses Adapter Implementation Plan

Goal: Add the user-approved Responses adapter to Huoyan without changing Codex or requiring a key in chat.

Design: Keep the existing LLM interface and Chat Completions default. Add an explicit `responses` API choice, parse message/output_text content only, and reject failed, incomplete, refused or empty responses. Load optional private JSON settings from `data/runtime/model.json`; explicit environment variables take precedence. Never treat configuration as proof of connectivity.

Constraints: No provider keys in source, tests, logs or UI. No automatic paid requests, credential discovery, provider switching or server restarts. Preserve rule fallback and the existing numeric filter. Official reference fetch returned 403, so provider compatibility must remain unverified until an authorized live call.

## Tasks

- [x] Add failing adapter/configuration/fallback tests, then implement both request paths and private configuration loading.
- [x] Add a local interactive configuration helper and an explicit live-check command, with secret-free errors and documented costs/data scope.
- [x] Run full Python/JS suites, check the local settings are ignored and keyless, and document the exact next user step.

Verification: 145 Python tests pass; all seven JavaScript suites pass; PowerShell helper parses; git ignores private settings; private file has not been created. Independent review found test isolation risk after real-key configuration; API/share tests now inject disabled models and block provider transport, with regression coverage. No provider request, key discovery or server restart was performed. Configured-instance business verification remains the user's explicit next step after local key entry.

Acceptance: Responses uses `/responses`, instructions/input, store=false and an adequate reasoning-inclusive output budget, without temperature. Reasoning/tool output never becomes answer text. Existing Chat Completions requests remain compatible. Bad configuration or bad model replies do not fabricate success; no API key is needed for automated tests.
