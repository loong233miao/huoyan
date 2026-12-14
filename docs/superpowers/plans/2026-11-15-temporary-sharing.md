# Protected Temporary Sharing Implementation Plan

**Goal:** Share Huoyan with two trusted teammates without exposing the unprotected development server.
**Architecture:** A separate loopback-only ASGI entry point uses a SQLite backup of the development library. An outer HTTP Basic authentication gate protects every URL, validates the public hostname and browser write origin, and forwards only authenticated requests into the unchanged application. Cloudflare Quick Tunnel supplies temporary HTTPS; the computer must stay online.
**Tech Stack:** Python, FastAPI/Starlette ASGI, uvicorn, cloudflared portable executable, PowerShell.
**Spec:** User approved password-protected temporary sharing. This is a small trusted-team demo, not production multi-tenant hosting. Teammates share one copied library. No cloud purchases, router changes, system service installation or startup registration.

- [x] Write and run failing tests for unauthenticated access, valid/invalid credentials, hostname checks, cross-origin writes and database isolation.
- [x] Implement the separate sharing entry point and a repeatable start/stop helper; keep credentials and binaries under ignored data/runtime.
- [x] Download the official cloudflared executable and verify its published SHA-256 before running.
- [x] Run the full backend and JS suites; start the protected service and tunnel; test HTTPS login and authenticated report access.
- [x] Write teammate instructions, state tested limits and supply URL and credentials only after verification.

Verification: 102 Python tests and all JS suites passed. Public HTTPS anonymous library/source requests returned 401; authenticated library/home returned 200; cross-origin writes 403; same-origin temporary upload 200 and deletion of only that new test report 204. Browser desktop/mobile diagnostic provenance cards had no positive overflow, raw extracts collapsed by default and no JavaScript errors. Actual teammate networks and prolonged availability remain untested.

Security: HTTPS terminates at Cloudflare, which relays traffic. Do not upload confidential reports. Basic credentials protect all paths but are a shared account, not individual authorization. Restart rotates the URL; revoke access by stopping the sharing process. PDF process isolation and adversarial load protection remain outside this trusted-demo scope.
