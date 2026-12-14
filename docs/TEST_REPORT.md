# Phase 1 test report

Run date: 2026-12-14, Linux x86-64 cloud container, CPython 3.13.18. **No Windows machine was available**, so nothing below proves real desktop control.

## Levels

| Level | What it means here | Where |
|---|---|---|
| Unit | Pure logic: config, bind rule, validation, policy, allowlist, auth, replay, rate limits, redaction, SendInput struct layout | `test_config.py`, `test_schemas_policy.py`, `test_apps.py`, `test_security_units.py`, `test_win32_structs.py`, `test_protocol_contract.py` |
| Mocked integration (in-process) | FastAPI app + executor + policy + **fake desktop adapter** via TestClient | `test_api.py` |
| Mocked integration (real process) | `jarvis-desktop serve --fake` on a real loopback port, driven by the CLI; checks Ctrl+C shutdown, token removal, audit | `test_process.py` (POSIX only) |
| Real Windows integration | Win32 adapter against a real desktop | **Not run. Blocker: needs a Windows 11 PC.** |
| Manual acceptance | Script below | **Not run.** |

## Commands and results

```
cd apps/desktop
uv venv -p 3.13 .venv && uv pip install -p .venv -e ".[dev,windows]"
.venv/bin/ruff check src tests ../../scripts            -> All checks passed!
.venv/bin/ruff format --check src tests ../../scripts   -> all files formatted
.venv/bin/mypy                                          -> Success: no issues found in 28 source files (strict, platform=win32)
.venv/bin/mypy --platform linux --exclude 'tools/win32\.py' -> Success: no issues found in 27 source files
.venv/bin/python -m pytest -q -rs                       -> 157 passed, 1 warning in 3.63s
```

The one warning is Starlette's notice that its TestClient prefers `httpx2` over `httpx`; it does not affect the agent.

Per file: test_api 46, test_schemas_policy 37, test_config 22, test_security_units 22, test_apps 15, test_protocol_contract 8, test_win32_structs 5, test_process 2.

## Phase 1 acceptance criteria (HANDOFF.md §11)

| Criterion | Status |
|---|---|
| Can capture a screenshot | Fake adapter: yes. Real Windows: **unverified** (manual step 12). |
| Can open/focus an allowlisted app | Fake: yes. Real: **unverified** (steps 6, 13). |
| Can click/type in a harmless local test app | Fake: yes, incl. Bangla. Real: **unverified** (steps 8–11). |
| Invalid tool names/arguments rejected | **Yes** (unit + integration). |
| No public network listener | **Yes**: non-loopback binds refused at startup; real-process test confirms the port is not reachable on the host's non-loopback address. |
| Unit tests pass | **Yes**, 157/157 on Linux. CI also runs them on `windows-latest` (results appear on the PR). |

## Security review

A security reviewer pass over the implemented code found 0 Critical, 0 High, 3 Medium and 6 Low issues; all Mediums and 5 of 6 Lows are fixed with regression tests (see `docs/SECURITY.md`).

## Manual acceptance script — Windows 11 (harmless, Notepad only)
Rules: save/close your work first; run in a **normal (non-admin)** PowerShell 7 (`winget install Microsoft.PowerShell`; PS 7.3+ passes JSON args to .exe correctly, 5.1 does not). Never type anything you would not paste publicly. Record PASS/FAIL + screenshot per step.

**Install**
```powershell
winget install Python.Python.3.13          # x64 installer
py -3.13 -c "import sys,struct;print(sys.version, struct.calcsize('P')*8)"   # expect 3.13.x 64
git clone https://github.com/ampfibi1/Jarvis; cd Jarvis; git checkout claude/project-thread-hk60a1; cd apps\desktop
py -3.13 -m venv .venv
.venv\Scripts\pip install -e ".[windows,dev]"
.venv\Scripts\python -m pytest -q -rs     # expect all pass; test_process.py skipped on Windows
```
**Terminal A — start agent**
```powershell
.venv\Scripts\jarvis-desktop serve
```
1. Log shows `JARVIS agent listening` url `http://127.0.0.1:8765`, adapter `win32`. (From an *admin* shell it must refuse with exit code 2 — optional check.)

**Terminal B — setup**
```powershell
cd Jarvis\apps\desktop; $env:PYTHONUTF8 = "1"
$J = ".\.venv\Scripts\jarvis-desktop.exe"
$TokFile = "$env:LOCALAPPDATA\Jarvis\session.token"; $Audit = "$env:LOCALAPPDATA\Jarvis\logs\audit.jsonl"
$T = (Get-Content $TokFile -Raw).Trim()      # do not print or share
$B = "http://127.0.0.1:8765"
function Code($sb){ try { (& $sb).StatusCode } catch { [int]$_.Exception.Response.StatusCode } }
```
2. Loopback only: `Get-NetTCPConnection -LocalPort 8765 -State Listen | Select LocalAddress` → only `127.0.0.1`.
3. Token ACL: `icacls $TokFile` → only your user, SYSTEM, Administrators (record output; not yet verified).
4. Health (no auth): `Invoke-WebRequest "$B/v1/healthz" -UseBasicParsing` → 200 `{"ok":true}`.

**Negative transport checks** (each must print the code shown)
```powershell
Code { Invoke-WebRequest "$B/v1/status" -UseBasicParsing }                                            # 401
Code { Invoke-WebRequest "$B/v1/status" -Headers @{Authorization="Bearer wrong"} -UseBasicParsing }   # 401
Code { Invoke-WebRequest "$B/v1/status?token=$T" -UseBasicParsing }                                   # 401
Code { Invoke-WebRequest "$B/v1/stop" -Method Post -UseBasicParsing }                                 # 401
Code { Invoke-WebRequest "$B/v1/status" -Headers @{Authorization="Bearer $T"; Origin="https://evil.example"} -UseBasicParsing }  # 403
Code { Invoke-WebRequest "$B/v1/status" -Headers @{Authorization="Bearer $T"; Host="evil.example:8765"} -UseBasicParsing }       # 421
Code { Invoke-WebRequest "$B/v1/status" -Headers @{Authorization="Bearer $T"} -UseBasicParsing }      # 200
```
(If PowerShell refuses to set `Host`, use `curl.exe -s -o NUL -w "%{http_code}" -H "Host: evil.example:8765" -H "Authorization: Bearer $T" $B/v1/status` → 421.) Wait 20 s before continuing (auth-failure rate limit).

**Positive CLI checks**
5. `& $J status` → `state: ready`. `& $J tools` → 11 tools, no shell/file tools.
6. `& $J invoke open_application --args '{"app":"notepad"}'` → Notepad opens in front; `focused.process_name` = `notepad.exe`.
7. `& $J invoke get_active_window` → notepad.exe, note `rect`. `& $J invoke list_open_windows` → includes it.
8. `& $J invoke keyboard_type --args '{"text":"Hello from JARVIS","expected_process":"notepad.exe"}'` → text appears.
9. `& $J invoke keyboard_type --args '{"text":" আমি জার্ভিস, ami Jarvis","expected_process":"notepad.exe"}'` → Bangla renders correctly (W-004).
10. `& $J invoke keyboard_hotkey --args '{"keys":["ctrl","a"],"expected_process":"notepad.exe"}'` → all selected; `& $J invoke keyboard_press --args '{"key":"right"}'` → deselects.
11. Using `rect` from step 7: `mouse_move` to rect centre → pointer lands there (also at 125%/150% scaling, W-007); `mouse_click` same point with `expected_process` → caret moves; `mouse_scroll --args '{"x":..,"y":..,"notches":-2}'` → no error.
12. `& $J screenshot --out "$env:TEMP\jarvis-shot.png"; start "$env:TEMP\jarvis-shot.png"` → real, non-black image covering all monitors.
13. Focus guard: click your desktop by hand, then step 8 again → `FOCUS_MISMATCH`, nothing typed.

**Policy negatives** (nothing must happen on screen)
14. `open_application {"app":"cmd"}` → APP_NOT_ALLOWED; `{"app":"powershell"}` → APP_NOT_ALLOWED; `invoke run_shell` → UNKNOWN_TOOL.
15. `keyboard_hotkey {"keys":["win","r"]}` → INVALID_ARGS; `["alt","tab"]` → POLICY_DENIED; `["ctrl","s"]` and `keyboard_press {"key":"enter"}` → APPROVAL_REQUIRED.
16. `mouse_click {"x":30000,"y":10}` → OUT_OF_BOUNDS; `keyboard_type {"text":"a\nb"}` → INVALID_ARGS.
17. (Optional) Run Notepad as administrator, focus it, `keyboard_type {"text":"x"}` → TARGET_ELEVATED.

**Envelope checks (raw API)**
```powershell
$now=[DateTime]::UtcNow; $env1=@{protocol=1;request_id=[guid]::NewGuid().ToString();issued_at=$now.ToString("o");expires_at=$now.AddSeconds(30).ToString("o");type="tool.invoke";payload=@{tool="get_active_window";args=@{}}}|ConvertTo-Json -Depth 5
$h=@{Authorization="Bearer $T"}
Code { Invoke-WebRequest "$B/v1/commands" -Method Post -Headers $h -ContentType "application/json" -Body $env1 -UseBasicParsing }  # 200
Code { Invoke-WebRequest "$B/v1/commands" -Method Post -Headers $h -ContentType "application/json" -Body $env1 -UseBasicParsing }  # 409 replay
```
18. Wait 35 s and send `$env1` with a new `request_id` but old times → 400 EXPIRED.

**Emergency stop**
19. `& $J stop` → `stopped`. Step 8 → AGENT_STOPPED (423). `& $J resume` → `ready`; step 8 works again.
20. Mid-action: in B run `& $J invoke keyboard_type --args ('{"text":"' + ('a'*400) + '"}')` (Notepad focused); within 2 s in Terminal C run `& $J stop` → typing halts, B shows AGENT_STOPPED; press Shift/Ctrl by hand — none stuck. `& $J resume`.

**Shutdown and audit**
21. Ctrl+C in Terminal A → `JARVIS agent stopped`; `Test-Path $TokFile` → False; type by hand in Notepad: no stuck modifiers (W-009). Repeat once closing the console window with X and record whether the token file remains.
22. `Select-String -Path $Audit -Pattern "Hello from JARVIS","আমি",$T -SimpleMatch` → no matches. First line `agent_start`, last `agent_stop`, `emergency_stop` present: `Get-Content $Audit -Encoding utf8 | % { ($_ | ConvertFrom-Json).event }`.
23. Close Notepad by hand → Don't Save.
