# JARVIS

A personal AI assistant that lets you speak or type instructions on your phone and have your Windows PC carry them out, safely. **Gemini reasons; the desktop agent executes; the phone controls and supervises.**

Project brief and progress log: [`HANDOFF.md`](HANDOFF.md).

## Status

| Phase | State |
|---|---|
| 0 Repository discovery and plan | Done (`docs/ARCHITECTURE.md`) |
| 1 Local Windows desktop agent | **Implemented and tested with a fake desktop on Linux; awaiting a manual run on Windows 11** |
| 2 Gemini planning | Not started (research in `docs/GEMINI_INTEGRATION.md`) |
| 3 Phone ↔ PC connection | Not started |
| 4 Mobile UI and voice | Not started (design notes in `docs/research/mobile-specialist-report.md`) |
| 5 Remote screen / takeover | Not started |
| 6 Hardening and packaging | Not started |

## Phase 1 in one paragraph

`apps/desktop` is a Python 3.13 agent that listens **only on 127.0.0.1**, requires a per-start bearer token, and exposes 11 typed tools (screenshot, active/list windows, open/focus allowlisted apps, mouse move/click/scroll, Unicode typing incl. Bangla, allowlisted keys/hotkeys). Every call is validated, checked by a policy engine, rate-limited, guarded against wrong-window and elevated-window input, and written to a redacted audit log. A latched emergency stop halts input mid-action. There is no shell, file or arbitrary-process access.

Quick start: see [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): repo audit, design, reconciled decisions
- [`docs/SECURITY.md`](docs/SECURITY.md): enforced controls, review findings, open risks
- [`docs/API_PROTOCOL.md`](docs/API_PROTOCOL.md) and [`packages/protocol/`](packages/protocol/): wire contract
- [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md): test results and the Windows acceptance script
- [`docs/GEMINI_INTEGRATION.md`](docs/GEMINI_INTEGRATION.md): Gemini API research for Phase 2
- [`docs/research/`](docs/research/): specialist reports

## Never commit

API keys, tokens, `.env`, screenshots, logs, personal data. This repository is public.
