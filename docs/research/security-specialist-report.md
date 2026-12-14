# JARVIS Security Review: Threat Model and Phase 1 Policy Requirements

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

Scope: Phase 1, plus hooks for Phases 2 and 3. "Unverified" means not yet tested on Windows.

## 1. Trust boundaries

- **Phone (Phase 3+):** authenticated but untrusted. It can be lost or stolen.
- **Tailnet:** gives reachability, not identity. App-level auth is still needed.
- **Desktop API (loopback):** reachable by any local process and any browser tab.
- **Policy engine:** trusted. It is the only component that allows actions, and its config comes only from disk.
- **Tool executor:** trusted and high-impact. It runs only policy-approved calls.
- **Gemini (Phase 2):** an untrusted planner. Its output is only a proposal.
- **Web content, documents, screenshots, window titles:** hostile data, never instructions.
- **Out of scope:** malware already running as the same user.

## 2. Top threats (STRIDE)

| # | Threat | STRIDE | Sev | Mitigation |
|---|---|---|---|---|
| T1 | A website makes requests to 127.0.0.1 (CSRF, DNS rebinding) | S/E | Critical | R2, R3 |
| T2 | The API binds to 0.0.0.0 or a LAN IP | E | Critical | R1 |
| T3 | Arbitrary exe launch or PATH hijack | E | Critical | R6 |
| T4 | Hotkey becomes a shell (Win+R, then typed command) | E | High | R5 |
| T5 | Prompt injection leads to send or delete (Phase 2) | T/E | High | Per-tool policy (§4) |
| T6 | Input lands in the wrong window after focus changes | T | High | R4 `expected_window` |
| T7 | Token is stolen from a readable file | I/S | High | R2 |
| T8 | Secrets leak into logs | I | High | R8 |
| T9 | Screenshots are persisted or committed | I | Medium | R9 |
| T10 | Runaway loop, flood or replay | D/T | Medium | R7, R10 |
| T11 | Input drives elevated or UAC windows | E | Medium | R11 |
| T12 | No record of what ran | R | Medium | R8 |

## 3. Phase 1 requirements (MUST)

**R1 Bind.** `config.api_host` must parse with `ipaddress.ip_address()` and satisfy `.is_loopback` (127.0.0.0/8 or ::1). Reject hostnames, `0.0.0.0`, `::` and LAN IPs with a fatal error before uvicorn starts. Pass `host` to uvicorn from the validated value only. A future `authenticated_remote` mode must be a separate code path that requires TLS and device auth (Phase 3). Unit-test the rejection cases.

**R2 Token auth.**
- `secrets.token_urlsafe(32)`, stored with `keyring` in Windows Credential Manager (unverified).
- Fallback: `%LOCALAPPDATA%\Jarvis\token` with a user-only ACL and inheritance off (`icacls /inheritance:r /grant:r "%USERNAME%:F"`; unverified).
- Every route requires `Authorization: Bearer`, compared with `hmac.compare_digest`. No cookies or query tokens. Auth failures get backoff.

**R3 Browser hardening.**
- `Host` must be `127.0.0.1`, `localhost` or `[::1]` on our port, otherwise 421 (blocks DNS rebinding).
- Reject any request or WebSocket upgrade that has an `Origin` header.
- No CORS. JSON only, bodies ≤ 64 KB. `/docs` is off unless dev mode.

**R4 Tool validation.**
- Use Pydantic models with `extra="forbid"` and strict types. Unknown tools are rejected with `UNKNOWN_TOOL`.
- Coordinates must be inside the virtual-screen bounds, read at execution time with per-monitor DPI awareness.
- Scroll amount: |n| ≤ 20.
- `keyboard_type`: at most 500 chars. Reject `\r`, `\n` and other control chars except `\t`.
- `mouse_drag` is deferred.
- Input tools accept an optional `expected_window` (process name and/or HWND). The executor aborts with `FOCUS_MISMATCH` if the foreground window differs.

**R5 Keys.** Keys are checked against an allowlist; anything not listed is denied.
- Single keys: printable keys, arrows, Tab, Esc, Backspace, Delete, Home/End, PgUp/PgDn, F1–F12. Enter is allowed but needs approval.
- Hotkey modifiers: Ctrl, Shift and Alt only. The Win key is denied entirely in Phase 1 (Win+R, Win+X, Win+L, Win+I and similar).
- Deny Ctrl+Shift+Esc, Ctrl+Alt+Del and Alt+Tab spam (use `focus_window` instead).
- Allow-list: Ctrl+C/V/X/A/Z/Y/F/T/L, Ctrl+Tab and Shift+Tab.
- Approval needed for Alt+F4, Ctrl+W, Ctrl+Shift+W, Ctrl+S and Ctrl+Enter.
- On completion, error or stop, release every modifier and mouse button.

**R6 Apps.**
- `apps.toml` maps an ID to an absolute exe path plus fixed args.
- The path must exist and be absolute. Warn if it is outside Program Files or `%LOCALAPPDATA%\Programs`.
- Launch with `subprocess.Popen([path, *fixed_args], shell=False, cwd=<app dir>)`. Never use `os.startfile`, `start`, `cmd /c`, `shutil.which`, or caller-supplied args, URLs or paths.
- `focus_window` only targets windows whose process image matches an allowlisted path.
- No shell or file tools. Config cannot be written through the API.

**R7 Emergency stop.**
- `POST /v1/stop` (still authenticated) skips the queue and rate limits and sets a latched `threading.Event`.
- The executor checks the event before each action and between 32-char typing chunks.
- After a stop, in-flight actions abort, held inputs are released, and the state stays `stopped` until an explicit `POST /v1/resume`.
- Also triggered by a local global hotkey (library unverified) and by SIGINT/shutdown.

**R8 Audit log.**
- Format: `%LOCALAPPDATA%\Jarvis\logs\audit.jsonl`, append-only, rotated.
- Each record holds: `ts, request_id, client_id, tool, args (redacted), decision, rule_id, approval, outcome, error_code, duration_ms, fg_process`.
- Typed text is logged as `{len, redacted:true}` only, not hashed. Titles are truncated to 40 chars or omitted. Tokens and headers are never logged; filter the uvicorn access log.
- Verbatim logging is an opt-in debug flag, off by default.

**R9 Screenshots.**
- Captured in memory with `mss` and returned in the response. Never written to disk, never cached.
- Downscaled to ≤ 1600 px wide.
- The audit log records only that a capture happened, plus its dimensions.

**R10 Rate limits and replay.**
- Every mutating request needs a UUID `request_id` and a `ts` within ±30 s.
- Duplicate IDs are rejected (10-minute cache).
- Limits: 10 input actions/s, 2 screenshots/s, 5,000 typed chars/min. Over the limit returns 429.

**R11 Process.** The agent refuses to start elevated (`IsUserAnAdmin()`). It does not read browser profiles, cookies, credential stores (except its own token) or password managers.

**R12 Fail closed.** If the policy engine raises an error, the action is denied. In Phase 1 there is no approval channel yet, so any `require_approval` decision returns `APPROVAL_REQUIRED` and does not execute. A local interactive console confirm can be added later.

## 4. Phase 1 policy table

The policy decision comes from the tool name and its arguments. The model's or caller's `risk` and `requires_approval` fields are ignored.

| Tool | Decision | Conditions |
|---|---|---|
| capture_screenshot, get_active_window, list_open_windows | allow (low) | |
| open_application | allow (low) | Allowlisted ID only, otherwise deny. |
| focus_window | allow (low) | Allowlisted process only. |
| mouse_move, mouse_scroll | allow (low) | Bounds checked. |
| mouse_click / double_click | allow (medium) | Bounds and `expected_window`. Phase 2: approval for send/submit/delete/pay targets. |
| keyboard_type | allow (medium) | ≤ 500 chars, no newlines. |
| keyboard_press Enter / Ctrl+Enter | require_approval (high) | Submit semantics. |
| keyboard_hotkey: Alt+F4, Ctrl+W, Ctrl+S | require_approval (high) | Closes windows or overwrites files. |
| keyboard_hotkey with Win, Ctrl+Shift+Esc, or unlisted keys | deny | |
| close_window | require_approval | |
| mouse_drag, shell, file, browser_* | deny / not registered | |

Open question: approval on Enter adds friction. Phase 2 should prefer `browser_navigate` with a URL policy.

## 5. Before enabling remote control (Phase 3 gate)

1. **Pairing:** one-time code with a TTL of 2 minutes or less and an attempt limit. Each device gets a revocable credential (hashed on the PC, in Keystore on the phone). Test revocation.
2. **Listener:** binds only to the tailnet IP or uses loopback behind `tailscale serve`. Extend the R1 check rather than removing it, and test that nothing listens on the LAN IP or 0.0.0.0.
3. **Transport:** WSS or verified Tailscale identity. Every message is authenticated and checked for expiry and replay, and a reconnect never replays a non-idempotent action.
4. **Approvals:** single-use and bound to the task, the step and a hash of the args.
5. **Stop:** works both remotely and locally during a running task.
6. **Prompt injection:** tests show that page text cannot change policy or reach a denied tool.
7. **Visibility:** an indicator shows on the PC while capture or streaming is active, and manual takeover locks AI input.
8. **Review:** no open critical or high findings, and gitleaks runs in CI because the repo is public.
