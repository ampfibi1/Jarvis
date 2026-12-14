# JARVIS security model (Phase 1)

The full threat model is in `docs/research/security-specialist-report.md` (threats T1–T12, requirements R1–R12). The code review of the Phase 1 implementation is in `docs/research/security-code-review-phase1.md`. This page summarises what is enforced in code today and what is still open.

## Enforced in Phase 1

| Control | Where | Test |
|---|---|---|
| Binds only to a literal loopback IP; `0.0.0.0`, `::`, LAN, Tailscale IPs and hostnames refuse to start | `config.py::validate_bind_host` | `test_config.py`, `test_process.py::test_serve_refuses_unsafe_startups` |
| Bearer token, 256-bit, regenerated every start, constant-time compare, never logged, deleted on shutdown; no cookies or query tokens | `security/auth.py`, `api/app.py` | `test_api.py`, `test_process.py` |
| DNS-rebinding defence: Host must be `127.0.0.1`/`localhost`/`[::1]` on our port (else 421) | `api/app.py` | `test_wrong_host_header_rejected` |
| Browser/CSRF defence: any `Origin` header refused, no CORS, JSON content type required | `api/app.py` | `test_browser_origin_rejected`, `test_commands_require_json_content_type` |
| Failed auth: 250 ms delay, audited, rate-limited, not stored in the event buffer | `api/app.py` | `test_auth_failures_are_rate_limited`, `test_preauth_errors_not_kept_and_auth_failures_audited` |
| Envelope: strict schema, 64 KiB cap, TTL ≤60 s, ±30 s skew, replayed ids rejected, pre-boot requests rejected | `api/app.py`, `security/replay.py` | `test_expired_future_and_replayed`, `test_replayed_request_reaches_adapter_once` |
| Only registered tools; strict typed args, extra fields rejected; errors never echo values | `tools/schemas.py`, `orchestration/executor.py` | `test_schemas_policy.py`, `test_api.py` |
| Policy from tool + args only; caller "risk" hints rejected; failures deny | `security/policy.py` | `test_policy_table`, `test_caller_risk_hints_are_ignored` |
| Approval-required actions fail closed (no approval channel yet) | `executor.py` | `test_approval_required_actions_do_not_execute` |
| Win key never; only allowlisted hotkeys | `tools/keys.py`, `policy.py` | `test_denied_hotkeys` |
| App launch: allowlist id → absolute exe under fixed roots; no PATH, no shell, no args; shells/script hosts/Temp refused; junction escape refused | `security/apps.py`, `win32.py::launch` | `test_apps.py` |
| Coordinates inside virtual screen and on a real monitor | `tools/registry.py` | `test_coordinates_out_of_bounds`, `test_edge_coordinates` |
| Input refused when foreground is missing, not the `expected_process`, elevated, or of unknown elevation | `tools/registry.py` | `test_input_refused_without_foreground_window`, `test_elevated_or_unknown_target_refused`, `test_expected_process_mismatch` |
| Agent refuses to run as Administrator | `main.py` | Windows only, manual |
| Latched emergency stop, checked between input chunks; releases modifiers; timeouts trip it; resume refused while an aborted worker is alive | `killswitch.py`, `executor.py`, adapters | `test_emergency_stop_blocks_until_resume`, `test_stop_mid_action_aborts`, `test_tool_timeout_latches_stop`, `test_resume_refused_while_timed_out_worker_alive` |
| Audit log: JSONL, rotated; only allowlisted arg keys verbatim, typed text as length, unvalidated args as key names only; titles truncated; no screenshots | `storage/audit.py` | `test_audit_log_has_no_sensitive_payload`, `test_unvalidated_args_never_audited` |
| Screenshots in memory only (the agent never writes them), not kept in the event buffer | `registry.py`, `api/app.py` | `test_event_ring_buffer_drops_screenshots` |
| App logs: JSON lines, token and `Bearer …` scrubbed from the whole line; uvicorn access log off | `logging_setup.py` | `test_log_redaction`, `test_json_formatter_scrubs_extra_fields` |
| Rate limits: 10 actions/s, 2 screenshots/s, 5000 typed chars/min; one action at a time | `executor.py` | `test_token_bucket` (unit) |
| No secrets in repo: `.gitignore` covers `.env`, tokens, data, logs, screenshots | `.gitignore` | Manual review |

## Code review findings and status

From `docs/research/security-code-review-phase1.md` (no Critical/High):

| Finding | Status |
|---|---|
| M1 stop/resume could let a timed-out worker keep typing | **Fixed**: worker tracking, BUSY on overlap, resume refused while a worker is alive. |
| M2 raw args audited before validation | **Fixed**: validated args only, allowlisted keys verbatim. |
| M3 guards skipped when no foreground window | **Fixed**: FOCUS_MISMATCH. |
| L1 auth backoff ineffective | **Fixed**: per-failure delay plus limiter. |
| L2 unauthenticated requests could flush the event buffer | **Fixed**: pre-auth errors not recorded. |
| L3 421 for bad Host, JSON content type | **Fixed.** |
| L4 allowlist too broad | **Partly fixed**: shells/script hosts and Temp/WindowsApps refused. **Open:** `expected_process`/`focus_window` compare the image file name, not the full path, so a same-named exe elsewhere would match. |
| L5 redaction only on message | **Fixed**: whole line scrubbed. |
| L6 `/v1/resume` without envelope | **Fixed**: removed; resume needs a fresh envelope. |

## Known risks / not yet verified

- **Nothing here has run on real Windows.** Struct layouts are unit-tested; SendInput delivery, focus workarounds, DPI mapping, UIPI behaviour and elevation detection need the manual acceptance run in `docs/TEST_REPORT.md`.
- Token file protection on Windows relies on `%LOCALAPPDATA%` being user-only by default (unverified; check with `icacls`).
- Any process running as the same Windows user can read the token file and drive the agent. Malware already running as the user is out of scope (it could drive the desktop directly).
- Clicking a "Send" button is not yet treated as approval-worthy (only Enter / Ctrl+Enter are). Phase 2 must add target-aware approval before any model can plan clicks.
- No global stop hotkey yet: stop is via `jarvis-desktop stop`, `POST /v1/stop`, or Ctrl+C in the agent console.
- Closing the console window with X (instead of Ctrl+C) may skip cleanup; the token is rotated at next start anyway.

## Gate before Phase 3 (remote control)

Pairing with one-time codes and revocable per-device credentials (hashed at rest, Credential Manager on PC, Keystore on phone); WSS only; bind extended to the Tailscale address only, never `0.0.0.0`; approvals bound to an argument hash; remote and local stop tested; prompt-injection tests; on-screen "AI is controlling" indicator; secret scanning in CI; no open Critical/High findings.
