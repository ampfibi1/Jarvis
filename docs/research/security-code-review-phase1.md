# JARVIS Phase 1 Security Review

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

The suite passes (137). I ran bypass probes with TestClient and the fake adapter (`/tmp/secreview/`).

## Findings (no Critical or High)

**M1. Stop is not a reliable latch.** (`orchestration/executor.py:110-135,161-165`; `api/app.py:167-170,211-213`)
- **Problem:** after a timeout the worker thread keeps running and the lock is released. `resume()` has no busy check, and `busy` reports False.
- **Reproduced:**
  - After a timeout, resume plus a new `keyboard_type` interleaved with the old worker: `['zombie','zombie','zombie','second']`.
  - Stop then resume during an in-flight action: the action typed every chunk and returned 200 (R7 says it must abort).
- **Fix:** keep the worker future. `resume` returns BUSY while the worker is alive. Add a stop-generation counter that the adapter checks alongside the event.

**M2. The audit log records raw, unvalidated args.** (`executor.py:89`, `storage/audit.py:20-27`)
- **Problem:** args are redacted before validation, and only a `str` `text` is redacted.
- **Reproduced:** `{"text":["MySecretPassword"]}` and `{"password":"SuperSecret123"}` were logged verbatim (violates R8).
- **Fix:** audit the validated `model_dump()`. On validation failure, log key names only.

**M3. Guards are skipped when there is no foreground window.** (`tools/registry.py:87`)
- **Problem:** `if win is not None and ...` means that when the foreground is NULL (focus transitions, secure desktop), the elevation check is skipped.
- **Reproduced:** `foreground=None` with `keyboard_type` returned 200.
- **Fix:** treat None as FOCUS_MISMATCH for input tools.

**L1. Auth backoff has no effect.** (`app.py:134-137`) The token is compared before the bucket, so a limited guess still succeeds if it is correct. The 256-bit token makes this academic. Fix: delay on failure.

**L2. Unauthenticated errors go through `state.event()`.** (`app.py:104`) Any local process or browser can advance `seq` and flush the 256-entry ring that Phase 3 resume depends on. Fix: don't record pre-auth errors.

**L3. R3 gaps.** A bad Host returns 403, not 421, and `Content-Type: text/plain` is accepted. The Origin check already blocks browsers. Fix: require `application/json`.

**L4. The app allowlist is broader than R6.** (`security/apps.py:20,129-154`)
- **Problem:**
  - Roots cover all of `%SystemRoot%` and `%LOCALAPPDATA%` (including Temp).
  - Paths outside Program Files produce no warning.
  - No interpreter deny-list, so an apps.toml entry for `cmd`, `powershell`, `mshta`, `wscript` or `rundll32` becomes a shell.
  - `focus_window` and `expected_process` match the image basename, not the path.
- **Fix:** add the deny-list and warning, and compare full paths.

**L5. The redactor scrubs only `msg`.** (`logging_setup.py:29-31,42-46`) Neither `extra.fields` nor exception text is scrubbed. Fix: scrub the final JSON line.

**L6. `/v1/stop` and `/v1/resume` have no request_id or freshness check.** Fix: allow resume only via the enveloped command.

## Probes that held

- **Host:** variants were rejected: `127.0.0.1:8765.`, uppercase, no port, `127.1`, `:08765`.
- **Origin:** rejected in any case, including `null` and empty.
- **Bodies:** chunked bodies without Content-Length got 413.
- **Typed text:** CR, NEL, U+2028, ESC and lone surrogates were rejected. ZWJ was allowed.
- **Hotkeys:**
  - `shift,ctrl,tab` was normalized and allowed.
  - `win` was invalid. `ctrl+alt+del`, `alt+tab`, `ctrl+shift+esc` and `shift+delete` were denied.
  - `ctrl+return` and `alt+f4` needed approval.
- **`expected_process`:** compared case-insensitively. The regex rejects `NOTEPAD.EXE` (usability only).
- **Caller hints:** `requires_approval` was rejected as an extra field.
- **Validation errors:** never echo values.
- **Adapter access:** only possible via `Executor.invoke`, then validation, then `decide()`.

## Requirements

| Req | Status |
|---|---|
| R1 | **Met.** |
| R2 | **Partial.** The token and `compare_digest` are correct. Keyring and the icacls ACL are deferred, and 0600 is meaningless on Windows (unverified). L1. |
| R3 | **Partial** (L3). |
| R4 | **Partial.** `expected_window` takes a process name only (no HWND). M3. |
| R5 | **Met.** Delete is allowed without approval, as R5 specifies. |
| R6 | **Partial** (L4). |
| R7 | **Partial** (M1). The global hotkey is deferred. SIGINT/shutdown trips the stop. |
| R8 | **Partial** (M2, L5). |
| R9 | **Met.** In memory, ≤1600 px, stripped from the ring. |
| R10 | **Met for `/v1/commands`.** TTL is up to 60 s versus ±30 s in R10. L6. |
| R11 | **Met** (Windows-unverified). Unknown elevation fails closed. |
| R12 | **Met.** |

**Deferred by design:** approval channel, keyring, global stop hotkey, `mouse_drag`, Phase 2 click and submit approval (clicking Send bypasses the Enter approval), and Phase 3 remote mode.

**Fix M1-M3 before Phase 2.**
