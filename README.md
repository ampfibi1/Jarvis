# JARVIS

A personal AI assistant that lets you speak or type instructions on your phone and have your Windows PC carry them out, safely. **Gemini reasons; the desktop agent executes; the phone controls and supervises.**

Project brief and progress log: [`HANDOFF.md`](HANDOFF.md).

## Status

All six phases are implemented and pass their automated tests on Linux (fake desktop, scripted model). **None of it has run on a real Windows PC, Android phone, Tailscale network or live Gemini key yet**; the manual scripts in `docs/TEST_REPORT.md` are the next step.

| Phase | State |
|---|---|
| 0 Repository discovery and plan | Done (`docs/ARCHITECTURE.md`) |
| 1 Local Windows desktop agent | Implemented, tested with a fake desktop |
| 2 Gemini planning (free tier, configurable models) | Implemented, tested with a stubbed SDK and scripted model |
| 3 Phone ↔ PC connection (pairing, WebSocket, Tailscale Serve) | Implemented, tested in-process and against a real local server |
| 4 Android app with voice (English, Bangla, Banglish) | Implemented (`apps/mobile`), type-checked and unit-tested; no device build yet |
| 5 Remote screen and manual takeover | Implemented, tested with the fake desktop |
| 6 Hardening and packaging | Security review fixes in; PyInstaller spec and logon task scripts written, not run |

## How it works

You hold the mic on your phone and speak. The phone sends the audio to **your PC**, which asks Gemini to transcribe it; you check the text and press Send. The PC agent then loops: look at the screen, ask Gemini for **one** next action, check it against strict rules, ask you to approve anything that clicks, submits or leaves trusted sites, do it, look again. You watch the steps and the screen on the phone, can take over by hand at any time, and STOP is always one tap away. The phone reaches the PC only through your private Tailscale network; the PC never opens a public port, and the Gemini key never leaves the PC.

**Install: download `JARVIS-Setup.exe` and `JARVIS-Android.apk` from [Releases](https://github.com/ampfibi1/Jarvis/releases/latest) and follow [`docs/INSTALL.md`](docs/INSTALL.md).** From source: [`docs/SETUP.md`](docs/SETUP.md). Development: [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Docs

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): repo audit, design, reconciled decisions
- [`docs/SECURITY.md`](docs/SECURITY.md): enforced controls, review findings, open risks
- [`docs/API_PROTOCOL.md`](docs/API_PROTOCOL.md) and [`packages/protocol/`](packages/protocol/): wire contract
- [`docs/TEST_REPORT.md`](docs/TEST_REPORT.md): test results and the Windows acceptance script
- [`docs/SETUP.md`](docs/SETUP.md): install on PC and phone, Gemini key, Tailscale, pairing
- [`docs/GEMINI_INTEGRATION.md`](docs/GEMINI_INTEGRATION.md): Gemini API research
- [`apps/mobile/README.md`](apps/mobile/README.md): the Android app
- [`docs/research/`](docs/research/): specialist reports

## Never commit

API keys, tokens, `.env`, screenshots, logs, personal data. This repository is public.
