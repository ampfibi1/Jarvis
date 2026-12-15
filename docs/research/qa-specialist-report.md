# JARVIS Phase 1 — QA Test Plan (desktop agent)

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

Scope: Phase 1 only (handoff §11). Sources: handoff §7.2/7.3, §8, §11, §12. **Assumed API shape** (to be confirmed by lead/protocol): `POST /v1/tools/invoke` with body `{request_id, tool, args, issued_at, expires_at}`, header `Authorization: Bearer <token>`; `POST /v1/emergency-stop`, `POST /v1/emergency-stop/reset`, `GET /v1/health`. The desktop layer is accessed only through a `DesktopAdapter` protocol so it can be faked.

## 1. Test levels (labelled honestly)

| Level | Code | Runs where | Proves | Does NOT prove |
|---|---|---|---|---|
| Unit | `U` | Linux + Windows CI | Validation, policy, auth, replay, config, audit logic | Anything about Win32 |
| Mocked integration | `M` | Linux + Windows CI | FastAPI routing, middleware, e-stop wiring, audit writes, via `TestClient` + `FakeDesktopAdapter` (records calls) | Real input/screens |
| Real Windows integration | `W` | Windows only — **BLOCKED in this Linux env** | pywin32/mss/SendInput adapters actually work | User's PC config |
| Manual acceptance | `A` | User's Windows 11 PC | Phase 1 acceptance criteria | — |

Rule: a `U`/`M` pass is never reported as "works on Windows".

## 2. Test cases

### Unit (P1-U)
| ID | Case | Expected |
|---|---|---|
| P1-U-001 | Unknown tool `format_disk` | `ValidationError` code `unknown_tool`; adapter not called |
| P1-U-002 | `mouse_click` missing `x` | rejected `invalid_args` |
| P1-U-003 | Extra arg `{"x":1,"y":1,"shell":"cmd"}` | rejected (schema `extra="forbid"`) |
| P1-U-004 | Wrong types (`x:"10"`, bool for int) | rejected (strict mode) |
| P1-U-005 | `x=-1`, `y=height`, `x=width` vs virtual-screen bounds `(0,0,1920,1080)` | rejected `out_of_bounds`; `x=width-1` accepted |
| P1-U-006 | Multi-monitor negative origin (`left=-1920`) | `x=-100` accepted when inside virtual bounds |
| P1-U-007 | `mouse_scroll` amount beyond limit (e.g. ±50 clicks) | rejected |
| P1-U-008 | `keyboard_type` text length = max (e.g. 500) / max+1 | accepted / rejected `text_too_long` |
| P1-U-009 | `keyboard_type` Bangla `"আমি জার্ভিস"` and Banglish mix `"ami Jarvis, ঠিক আছে"` | accepted; length counted in code points, NFC-normalised, round-trips unchanged |
| P1-U-010 | `keyboard_type` with control chars (`\x1b`, `\x00`) | rejected (allow `\n`, `\t` only if policy says so) |
| P1-U-011 | Hotkey `ctrl+s` (allowlisted) / `win+r`, `ctrl+alt+del`, `alt+f4` (not) | accepted / rejected `hotkey_not_allowed`; key names case-insensitive, order-normalised |
| P1-U-012 | `open_application` `notepad` / `powershell`, `cmd`, `C:\x.exe`, `notepad & calc` | accepted / rejected `app_not_allowlisted`; no path or args passthrough |
| P1-U-013 | Token compare: missing, wrong, correct, wrong-length | constant-time compare (`hmac.compare_digest`); only correct passes |
| P1-U-014 | Host header check: `127.0.0.1:PORT`, `localhost:PORT` / `evil.com`, `127.0.0.1.nip.io` | allowed / rejected (DNS-rebinding defence) |
| P1-U-015 | Expiry: `expires_at` past, `issued_at` > now+skew, TTL > max | rejected `expired`/`invalid_time` (inject fake clock) |
| P1-U-016 | Replay cache: same `request_id` twice within TTL | second rejected `replayed`; cache bounded, entries evicted after TTL |
| P1-U-017 | E-stop state machine: `running→stopped→running` only via reset; double-stop idempotent | correct transitions |
| P1-U-018 | Bind policy: host `0.0.0.0`, `::`, `192.168.1.5` | config load fails `non_loopback_bind`; `127.0.0.1`/`::1` ok |
| P1-U-019 | Config defaults: no file | host `127.0.0.1`, safe default port, default allowlists, max text length, log dir under `%LOCALAPPDATA%` (path faked) |
| P1-U-020 | Config: unknown key / bad type / env override | rejected / rejected / override applied |
| P1-U-021 | Token absent from config | agent refuses to start (or generates one, stored outside repo — decision needed) |
| P1-U-022 | Audit record builder for `keyboard_type` | contains ts, request_id, tool, outcome, duration, `text_len`; **no text**, no token, no screenshot bytes |

### Mocked integration (P1-M) — `TestClient` + `FakeDesktopAdapter`
| ID | Case | Expected |
|---|---|---|
| P1-M-001 | No `Authorization` | 401; adapter untouched; audit `auth_failed` |
| P1-M-002 | Wrong token | 401 (same body as 001, no oracle) |
| P1-M-003 | `Host: evil.com` with valid token | 400/421; adapter untouched |
| P1-M-004 | Unknown tool / extra args / OOB / long text / bad hotkey / non-allowlisted app via HTTP | 422 with machine-readable code; adapter untouched |
| P1-M-005 | Expired request | 4xx `expired` |
| P1-M-006 | Replayed `request_id` | first 200, second 409 `replayed`; adapter called once |
| P1-M-007 | `POST /emergency-stop`, then any tool | 423 `emergency_stopped`; adapter calls 0 |
| P1-M-008 | E-stop while a slow fake action runs | in-flight action cancelled or finishes, then no further input; documented behaviour asserted |
| P1-M-009 | Reset e-stop (auth required) then tool | 200 |
| P1-M-010 | E-stop endpoint without token | decide: allowed (safety-first) or 401 — test asserts chosen policy |
| P1-M-011 | `keyboard_type` Bangla via JSON (UTF-8) | 200; fake adapter received identical string |
| P1-M-012 | `capture_screenshot` | 200; PNG bytes/base64 or file ref; audit has size only |
| P1-M-013 | Audit file after mixed calls | JSONL parseable; one line per call; grep for typed text and token finds nothing |
| P1-M-014 | Adapter raises | 500 with generic message, no traceback leak; audit `error` |
| P1-M-015 | Safe shutdown (lifespan exit) | e-stop engaged, adapter `release_all_keys/buttons()` called, audit flushed, `shutdown` record |
| P1-M-016 | OpenAPI/docs endpoints | disabled or auth-gated |

### Real Windows integration (P1-W) — **BLOCKER: needs Windows; cannot run here**
P1-W-001 screenshot returns non-black image with real dimensions; 002 `get_active_window`/`list_open_windows` include a Notepad launched by test; 003 `open_application notepad` then `focus_window`; 004 `keyboard_type` ASCII + Bangla into Notepad, read back via UIA/clipboard-free `WM_GETTEXT`; 005 `mouse_move` lands at target (`GetCursorPos`); 006 `keyboard_hotkey ctrl+a`; 007 DPI scaling 125/150% coordinates map correctly; 008 server bound only to loopback (`Get-NetTCPConnection -LocalPort`); 009 Ctrl+C/console close → no stuck modifier keys; 010 UAC/secure desktop present → action fails safely, not hangs.

## 3. Tooling
pytest, pytest-asyncio **or** anyio's pytest plugin (FastAPI already depends on anyio — prefer anyio, fewer deps), httpx (TestClient), pytest-cov, hypothesis (fuzz arg validation, Unicode), freezegun or injected clock, ruff (lint+format), mypy `--strict` or pyright (pick one; pyright handles pywin32 stubs poorly — unverified). Mark Windows tests `@pytest.mark.windows` and skip unless `sys.platform == "win32"`. Versions: pin in lockfile via uv; not verified here.

## 4. CI suggestion (GitHub Actions)
- `ubuntu-latest`: ruff, type-check, `pytest -m "not windows"` (U + M).
- `windows-latest`: same, plus `pytest -m windows` smoke.
- Hosted runners (all **unverified**): Windows images reportedly run the runner with an interactive desktop session (~1024×768), so screenshots via mss and SendInput into Notepad often work; no GPU, no real monitors/DPI variation, Win Server not Win 11, Notepad version differs, no UAC prompts. Treat W-tests there as smoke only; never as Phase 1 acceptance. Fallback: self-hosted runner — not recommended on the user's daily PC.
- Public repo: no secrets needed for Phase 1; generate tokens in tests.

## 5. Manual acceptance script (user's Windows 11 PC, harmless actions only)
Pre: close unsaved work; agent only touches Notepad. Keep a hand on the mouse — moving to a screen corner / e-stop hotkey must also stop it (if implemented).
1. `git clone https://github.com/ampfibi1/Jarvis; cd Jarvis\apps\desktop; uv sync`
2. Set token (PowerShell, not saved to repo): `$env:JARVIS_TOKEN = [guid]::NewGuid().ToString()`
3. Start: `uv run jarvis-desktop` → log shows `listening on 127.0.0.1:<PORT>`.
4. Verify loopback only: `Get-NetTCPConnection -LocalPort <PORT> | Select LocalAddress` → only `127.0.0.1`.
5. Helper:
   ```powershell
   $H=@{Authorization="Bearer $env:JARVIS_TOKEN"}; $U="http://127.0.0.1:<PORT>/v1/tools/invoke"
   function J($t,$a){ $b=@{request_id=[guid]::NewGuid();tool=$t;args=$a;expires_at=(Get-Date).ToUniversalTime().AddSeconds(30).ToString("o")}|ConvertTo-Json
     Invoke-RestMethod $U -Method Post -Headers $H -Body ([Text.Encoding]::UTF8.GetBytes($b)) -ContentType "application/json; charset=utf-8" }
   ```
6. No token: `Invoke-RestMethod $U -Method Post -Body '{}'` → 401.
7. `J open_application @{name="notepad"}` → Notepad opens. `J get_active_window @{}` → title contains Notepad.
8. `J keyboard_type @{text="Hello from JARVIS"}` → text appears in Notepad.
9. `J keyboard_type @{text="আমি জার্ভিস"}` → Bangla appears correctly.
10. `J mouse_move @{x=200;y=200}`; `J mouse_click @{x=<inside Notepad text area>;y=...}` → cursor moves/clicks inside Notepad.
11. `J capture_screenshot @{}` → returns image; open saved file and confirm it shows the desktop.
12. Negative: `J open_application @{name="cmd"}`, `J keyboard_press @{keys="win+r"}`, `J mouse_click @{x=99999;y=0}` → all rejected, nothing happens.
13. `Invoke-RestMethod http://127.0.0.1:<PORT>/v1/emergency-stop -Method Post -Headers $H`; repeat step 8 → rejected (423). Reset → step 8 works again.
14. Ctrl+C the agent → clean `shutdown` log; Shift/Ctrl not stuck.
15. Open audit log → entries exist; your typed text and token do **not** appear.
16. Close Notepad without saving.
Record pass/fail per step with screenshots in `docs/test-reports/phase1-manual.md`.

## 6. Open questions / risks
- Exact endpoint/envelope and e-stop auth policy (M-010) — need lead decision.
- Clock skew rules for `expires_at`; replay cache persistence across restart (in-memory loses it — acceptable if restart also rotates nothing? decide).
- Bangla rendering depends on Notepad font; validation ≠ rendering.
- In-flight action semantics on e-stop (M-008).
- Hosted Windows runner capabilities unverified.
