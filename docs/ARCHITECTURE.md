# JARVIS architecture (Phase 1 baseline)

Status date: 2026-12-14. Scope implemented: **Phase 1 only** (local Windows desktop agent).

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
client (CLI now; phone in Phase 3)
   |  HTTP on 127.0.0.1 only, Bearer token, JSON envelopes (packages/protocol)
   v
api/app.py            Host + Origin guard -> auth -> size/content-type -> envelope schema
                      -> freshness/replay -> dispatch
orchestration/
  executor.py         validate args (Pydantic strict) -> policy -> stop check -> rate limits
                      -> single-flight lock -> worker thread with timeout -> audit
  killswitch.py       latched emergency stop shared with the adapters
security/
  policy.py           allow / require_approval / deny from tool name + validated args only
  apps.py             app allowlist -> absolute exe (no PATH, no shell, no args)
  auth.py replay.py ratelimit.py
tools/
  schemas.py          typed argument models (extra fields forbidden)
  registry.py         the 11 registered tools + guards (bounds, focus, elevation)
  desktop.py          DesktopAdapter Protocol
  win32.py            ctypes SendInput / Win32 windows / mss screenshots (Windows only)
  fake.py             in-memory adapter for tests and `serve --fake`
storage/audit.py      JSONL audit trail with redaction
protocol/             wire models; JSON Schemas generated into packages/protocol/
```

In backend terms: `api/app.py` is the controller, `Executor` is the service, `policy.py` is the authorization layer, and `DesktopAdapter` is the repository/driver interface that hides the OS.

## 3. Phase 1 tools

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
| `keyboard_hotkey` | `keys` (mods + 1 key) | allowlisted combos only; Alt+F4, Ctrl+W, Ctrl+Shift+W, Ctrl+S, Ctrl+Enter need approval; Win key never |

Phase 1 has no approval channel, so "needs approval" fails closed with `APPROVAL_REQUIRED`. There are no shell, file, drag, close-window or browser tools.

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
| Remote transport | WSS via Tailscale Serve vs binding the Tailscale IP | Deferred to Phase 3. Phase 1 refuses every non-loopback bind. |
| Computer Use | Use Gemini Computer Use for desktop vs semantic tools | **Not in Phase 2.** Desktop-environment support on Windows is unverified; semantic tools first. See docs/GEMINI_INTEGRATION.md. |

## 5. Deliberately deferred

Gemini planner (Phase 2), approvals UI, browser/Playwright tools, UI Automation tree, pairing + WebSocket + Tailscale (Phase 3), mobile app (Phase 4), screen streaming/manual takeover (Phase 5), global stop hotkey, PyInstaller packaging, keyring storage (Phase 6).
