# JARVIS architecture

Status date: 2026-12-14. Scope implemented: **Phases 1–6** (desktop agent, Gemini planner, phone pairing and WebSocket, Android app with voice, remote screen and takeover, packaging). Verified only on Linux with a fake desktop and a scripted model; see `docs/TEST_REPORT.md`.

## 1. Repository audit (Phase 0)

Checked on 2026-12-14 before any change:

| Item | Finding |
|---|---|
| GitHub repo `ampfibi1/Jarvis` | Created 2026-12-14 18:58 UTC, **empty**: no commits, no branches, no issues, no PRs. |
| Visibility | **Public.** Anything committed is world-readable, so the no-secrets rule is strict. |
| Existing code / framework / CI / tests | None. Nothing to preserve or migrate, so the suggested layout from HANDOFF.md §9 was adopted. |
| Conflicts with HANDOFF.md | None with existing code. The handoff's "Do not assume ... existing file structure" was satisfied by the audit above. |

## 2. Shape

```
phone app (apps/mobile)                 CLI on the PC
   |  link/: end-to-end encrypted, over    |  http://127.0.0.1, per-start token
   |  the home network or relay/           |
   |  device credential                    |
   +--------------- 127.0.0.1:8765 --------+   JSON envelopes (packages/protocol)
   v
api/app.py            Host + Origin guard -> auth -> size/content-type -> envelope schema
                      -> freshness/replay -> dispatch; /v1/ws event hub (seq, replay, heartbeat);
                      /v1/pair, /v1/transcribe
orchestration/
  executor.py         validate args (Pydantic strict) -> policy -> stop check -> rate limits
                      -> single-flight lock -> worker thread with timeout -> audit
  killswitch.py       latched emergency stop shared with the adapters
  tasks.py            task loop: observe -> ask the AI for ONE action -> validate -> policy
                      -> AI extra approval -> bound approval -> executor -> re-observe
  routines.py         turns a finished task into steps that can be repeated without the AI
  approvals.py        approvals bound to step_hash, expiring, with server-made crop
ai/
  gemini.py           google-genai generate_content with response_json_schema; on 429/5xx/timeouts
                      switches to a fallback model, within a time budget
  openrouter.py       the free models on OpenRouter, picked from its live list; never a paid one
  claude.py           Claude, with Anthropic's SDK; hears nothing
  compatible.py       OpenAI, Grok and services with the same dialect; leaves out what a model refuses
  multi.py            several services as one: when one fails, the next is asked
  local.py            an AI on this PC (Ollama, LM Studio, ...); online ones then only hear speech
  models.py prompts.py  decision schema; fenced untrusted observations
  fake.py             scripted provider for tests
security/
  policy.py           allow / require_approval / deny from tool name + validated args only
  apps.py             app allowlist -> absolute exe (no PATH, no shell, no args)
  auth.py replay.py ratelimit.py
  devices.py          pairing codes, hashed device credentials, revocation
  secrets.py          AI keys from env or Windows Credential Manager
tools/
  schemas.py          typed argument models (extra fields forbidden)
  registry.py         the registered tools + guards (bounds, focus, elevation, control still there)
  uia.py com_worker.py  names, values and places of controls (UI Automation, own thread)
  desktop.py          DesktopAdapter Protocol
  win32.py            ctypes SendInput / Win32 windows / mss screenshots (Windows only)
  fake.py             in-memory adapter for tests and `serve --fake`
storage/audit.py      JSONL audit trail with redaction
storage/database.py   sqlite: paired devices (hashed), task history, facts, routines
mcp.py                offers JARVIS to other AI programs (stdio), as a client of the local API
protocol/             wire models; JSON Schemas generated into packages/protocol/
```

In backend terms: `api/app.py` is the controller, `Executor` is the service, `policy.py` is the authorization layer, and `DesktopAdapter` is the repository/driver interface that hides the OS.

## 3. Tools

| Tool | Args | Policy |
|---|---|---|
| `capture_screenshot` | `monitor` (0 = all) | allow |
| `get_active_window`, `list_open_windows` | none | allow |
| `open_application` | `app` (allowlist id) | allow, allowlist only |
| `focus_window` | `app` (allowlist id) | allow, allowlist only |
| `mouse_move` | `x`, `y` | allow, bounds-checked |
| `mouse_click` | `x`, `y`, `button`, `count` ≤2, `expected_process?` | allow, bounds + focus + elevation guard |
| `mouse_scroll` | `x`, `y`, `notches` ±20, `expected_process?` | allow, same guards |
| `keyboard_type` | `text` ≤500 chars, no control/line-break chars, `expected_process?` | allow, same guards |
| `keyboard_press` | `key` | allow; **Enter needs approval** |
| `keyboard_hotkey` | `keys` (mods + 1 key) | allowlisted combos only; Alt+F4, Ctrl+W, Ctrl+Shift+W, Ctrl+S, Ctrl+Enter need approval; the Windows key never. A person who has control may use every key and combination except those Windows keeps to itself; with full access the AI gets a few more (`security/policy.py`) |
| `open_website` | `site` (id from the built-in list), `search?` (words, for sites whose search address is known) | allow |
| `open_url` | `app` (browser with `accepts_url`), `url` (https only) | allow for manual use |

A task that a person spoke, or sent from a paired phone, runs without questions (`security/spoken.py`). When the **AI** proposes a step in any other task, extra rules apply on top of this table: working in an app or on a website needs one OK per task (`security/scope.py`); risky or unnamed buttons, clicks by position, Space, Delete and single characters need approval each time; and `open_url` needs approval unless the host is on `JARVIS_AI_URL_ALLOWLIST`. Approval comes from the phone or the CLI and is bound to a hash of the exact step. There are no shell, file, drag or close-window tools.

### Task loop (Phase 2)

One action per model call, not a whole plan up front. Each step: capture window list plus a 1280 px JPEG, send them fenced as untrusted data together with the user's instruction and the step history, receive a JSON decision (`act` / `ask_user` / `done` / `fail`), then run the action through the executor. Limits: 25 steps, 3 consecutive failures, no identical failing action twice. Pause, cancel, manual takeover, emergency stop and loss of the phone connection all stop the loop at the next checkpoint; an approval that was granted before such a wait is discarded.

### Voice (Phase 4)

**Short commands (since 0.17).** While somebody talks to the PC, Vosk hears along (`voice/listener.py`). It knows only what can be opened on this PC and a few fixed phrases (`orchestration/simple.py`); everything else is unknown to it. If all that was said is one of these, half a second of quiet ends the sentence and the command runs without the internet and without the AI. If not, the sentence goes online as before, already sent after half a second of quiet and used if nobody speaks on. A phone asks `GET /v1/simple` for the same list and also ends the sentence after half a second. The words for Vosk are fetched once (`voice/listener_file.py`), loaded when a conversation begins and let go five minutes after it.

The phone records AAC; the PC sends it to Gemini (`/v1/transcribe`) with an instruction to transcribe in the spoken script (any language, for example Bengali script for Bangla and Latin for Banglish). The same answer holds the command in English: JARVIS matches it with its simple commands, and gives it to the AI beside the words that were spoken. It counts only for exactly these words; a corrected transcript goes without it. The user sees and can edit the transcript before sending. Stop words are recognised on the phone in about 40 languages.

## 4. Reconciled decisions (where specialist reports disagreed)

| Topic | Options in reports | Decision and reason |
|---|---|---|
| Endpoint shape | QA assumed `/v1/tools/invoke`; protocol proposed one `POST /v1/commands` with envelopes | **`/v1/commands`** with the protocol envelope, so Phase 3 WebSocket reuses identical messages. |
| Token storage | Security: Windows Credential Manager via `keyring`; Protocol: per-start token file | **Per-start random token in `%LOCALAPPDATA%\Jarvis\session.token`**, deleted on clean shutdown. Short-lived and local, and `keyring` behaviour was unverified. Long-lived device credentials move to Credential Manager in Phase 3. |
| Max typed text | Windows: 2000; Security: 500 | **500** (smaller blast radius per call). |
| Newlines in typed text | Windows: translate to Enter; Security: reject | **Reject.** Enter is a submit and needs approval. |
| Duplicate request_id | Protocol: return cached response if same payload; Security: reject | **Always reject (409).** Never re-run or re-serve a non-idempotent action. |
| Replay window | Security: 10 min cache, ±30 s; Protocol: TTL ≤60 s + 30 s skew, refuse pre-boot requests | **Protocol's rule.** TTL ≤60 s, skew 30 s, ids remembered until expiry+skew, requests issued before boot refused. |
| Focus target | Windows: hwnd; Security: allowlisted process only | **Allowlist id → process name.** Window titles are attacker-controlled. |
| Stop/resume | Protocol: optional resume; Security: latched stop | **Latched stop** (`POST /v1/stop` or `emergency_stop` command, accepted even if stale). **Resume only via a fresh command envelope**, and refused while an aborted worker is still running. |
| UI Automation library | pywinauto vs comtypes | **Neither in Phase 1.** Raw ctypes Win32. pywinauto's Python 3.13 support is unverified; decide in Phase 2 with a spike. |
| Input library | pyautogui / pynput / SendInput | **ctypes SendInput** (Unicode typing for Bangla; pyautogui is stale and VK-based). |
| Mobile voice path | On-device bn-BD STT vs record on phone → PC → Gemini | **Phone records, PC transcribes via Gemini** (Phase 4). Keeps the API key off the phone. |
| Remote transport | Tailscale (until 0.8), WebRTC, public tunnels, an own channel | **An own channel over WebSockets** (`link/`), because a second app and account were the hardest part of setup. Noise NK with established libraries (`cryptography`, `@noble`), a relay that cannot read anything. The API itself never binds anything but loopback. |
| Computer Use | Use Gemini Computer Use for desktop vs semantic tools | **Not in Phase 2.** Desktop-environment support on Windows is unverified; semantic tools first. See docs/GEMINI_INTEGRATION.md. |
| Gemini API surface | Interactions API (SDK's recommendation) vs `generate_content` | **`generate_content` with `response_json_schema`.** Still fully supported, simpler to stub in tests, and stateless (nothing kept server-side). Revisit if it is deprecated. |
| Plan up front vs step by step | Full `TaskPlan` vs one action per call | **One action per call.** The screen changes after each action; a fixed plan goes stale and is harder to approve safely. Costs more requests on the free tier. |
| OpenCode free models | Support them like OpenRouter vs leave out | **Left out.** Its docs say free chat models require OpenCode itself (checked 2026-12-24). |
| Live API voice | Gemini Live streaming vs record-then-transcribe | **Record then transcribe.** Fits free-tier limits, keeps the key on the PC, and lets the user correct the transcript before anything runs. |
| Click approval | Only "risky" clicks (by model description) vs all clicks | **For a person's own task none** (since 0.17); for tasks from other AI programs once per app or website and task, plus every risky step (`app`, since 0.9). Asking before every click (`always`, the default until 0.8) meant one question per click, too many for a longer task. It stays as a switch in the PC window. `risky` is an opt-in in the settings file. |
| Screen view | Video stream vs on-demand JPEG | **On-demand JPEG every 2 s** while the screen view is open. No extra transport, works over the same socket, cheap. |

## 5. Deliberately deferred

UI Automation tree (better targeting than pixels), browser automation via Playwright/CDP, Gemini Computer Use, a real on-screen overlay (only the console title today), iOS app, code signing, secret scanning in CI, live video streaming.
