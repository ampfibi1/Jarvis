# ADR 0001: Phase 1 local desktop agent shape

- Status: accepted (2026-12-14)
- Context: empty public repository; HANDOFF.md asks for a secure, local-only Windows agent before any Gemini or phone work; the build environment is Linux.

## Decision

1. Python 3.13 package at `apps/desktop` (FastAPI + uvicorn + Pydantic; `mss` + Pillow only as the `windows` extra).
2. All OS access behind a `DesktopAdapter` Protocol: ctypes/Win32 implementation for Windows, in-memory fake for tests and `serve --fake`.
3. One command endpoint with versioned envelopes so Phase 3 can add WebSocket without changing messages.
4. Loopback-only bind enforced at config load; per-start bearer token in a user-profile file.
5. Validation and policy live above the adapter, so all safety logic is testable on Linux.
6. Fail closed for approvals until an approval channel exists.

## Consequences

- Safety logic has real unit/integration coverage on Linux; Win32 behaviour is only verified by the manual Windows run.
- Swapping in UI Automation or Playwright later means adding adapters/tools, not changing the API.
- Phase 3 must replace the per-start token with paired device credentials.
