# Protocol report: smallest viable phone<->PC contract (Backend/Protocol Specialist)

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

Goal: Phase 1 (local FastAPI on 127.0.0.1) and Phase 3 (phone over Tailscale, WSS) use the **same JSON envelopes**. Only transport and credential issuance change.

## 1. Verified dependency versions (PyPI JSON API, checked 2026-12-14)

| Package | Latest | requires_python | 3.13 classifier |
|---|---|---|---|
| fastapi | 0.168.1 | >=3.11 | yes (also 3.14) |
| uvicorn | 0.57.0 | >=3.11 | yes (also 3.14) |
| pydantic | 2.14.4 | >=3.10 | yes (also 3.14) |
| httpx (tests, TestClient) | 0.29.0 | >=3.10 | yes (also 3.14) |

Pin exact versions in `uv.lock`; pyproject uses `fastapi>=0.168,<0.169` style (FastAPI is 0.x and breaks on minors). Install `uvicorn` without `[standard]` at first; add `websockets` only when the WS endpoint lands (version unverified).

## 2. Command envelope (client -> agent)

```
request_id   UUIDv4 string, client-generated, required
issued_at    RFC 3339 UTC timestamp, required
expires_at   RFC 3339 UTC, required; must satisfy issued_at < expires_at <= issued_at + 60 s
type         enum (below)
payload      object, schema selected by type
protocol     integer, = 1 (version gate)
task_id      UUID, optional (Phase 2+ binds commands to tasks)
```

Validation order: auth -> size limit (64 KiB) -> schema -> protocol version -> clock checks -> replay check -> policy -> dispatch.

**Clock / TTL rules:** reject if `expires_at < now - skew` (`EXPIRED`), if `issued_at > now + skew` (`CLOCK_SKEW`), or TTL > 60 s (`INVALID_ENVELOPE`). Skew tolerance 30 s (configurable). Server time is authoritative; `/v1/status` returns `server_time` so the phone can compute its offset.

**Replay protection:** in-memory dict `request_id -> (expires_at, cached_response)`; entries kept until `expires_at + skew`, then pruned; hard cap 10,000 entries (oldest evicted; once evicted the TTL has necessarily expired so replay is still rejected by the clock check). A command outside its window can never execute, so the cache never needs persistence across restarts *provided* the agent refuses commands whose `issued_at` predates process start minus skew (cheap restart-replay guard).

**Idempotency:** same `request_id` + identical payload hash inside the window -> return the cached response, never re-execute (`replayed: true` in response). Same `request_id` + different payload -> `409 DUPLICATE_REQUEST`. Retries after network failure must reuse the `request_id`; a new `request_id` is a new action. `emergency_stop` and `get_status` are naturally idempotent. Non-idempotent tool calls (click/type) are never auto-retried by the agent (handoff section 8).

## 3. Event envelope (agent -> client)

```
event_id   UUIDv4
seq        int64, monotonic per agent process, starting at 1
boot_id    UUID, regenerated on agent start (seq resets are detectable)
ts         RFC 3339 UTC
type       enum
task_id    UUID or null
request_id UUID or null (correlates to the command)
payload    object
```

A phone reconnecting in Phase 3 sends `last_seq` + `boot_id`; the agent replays events from a bounded ring buffer (e.g. 1,000), or emits `resync_required` if the gap is too large or `boot_id` changed. Replay of *events* is safe; replay of *commands* is not.

## 4. Phase 1 types

Commands:
- `tool.invoke` - payload `{tool: string, args: object, reason?: string}`; tool must be in registry, args validated against that tool's Pydantic model (`extra="forbid"`).
- `status.get` - payload `{}`.
- `emergency_stop` - payload `{scope: "all"}`; cancels running tool, sets agent to `stopped`, blocks further `tool.invoke` until `resume` (or restart). Must bypass the task queue and rate limiter.
- `resume` - payload `{}` (smallest way to leave stopped state; optional in Phase 1).

Events: `tool_result` (`{tool, ok, result, duration_ms}`), `error` (`{code, message, details?}`), `status` (`{state, server_time, version, stopped}`), `stopped`, `heartbeat` (WS only, Phase 3), `resync_required`.

## 5. Error codes (string enum, `errors.schema.json`)

`UNAUTHORIZED` 401, `FORBIDDEN` 403, `INVALID_ENVELOPE` 400, `UNSUPPORTED_PROTOCOL` 400, `PAYLOAD_TOO_LARGE` 413, `EXPIRED` 400, `CLOCK_SKEW` 400, `DUPLICATE_REQUEST` 409, `UNKNOWN_COMMAND` 400, `UNKNOWN_TOOL` 400, `INVALID_ARGS` 422, `POLICY_DENIED` 403, `AGENT_STOPPED` 423, `BUSY` 409, `RATE_LIMITED` 429, `TOOL_TIMEOUT` 504, `TOOL_FAILED` 500, `INTERNAL` 500. Error messages must never echo secrets or full args.

## 6. Transport: HTTP in Phase 1, WS added in Phase 3

Phase 1 uses plain HTTP request/response on 127.0.0.1: trivial to test with `TestClient`, no connection state. The handler returns the resulting **event envelope** as the response body, so the same event objects later flow over WS. Phase 3 adds `GET /v1/ws` (WSS via Tailscale/TLS) carrying the *same* command envelopes up and event envelopes down; the HTTP route stays for tests/CLI.

Phase 1 routes (all under `/v1`, all require auth except `/healthz`):

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/healthz` | liveness, no data, no auth |
| POST | `/v1/commands` | single entry point; any command envelope |
| GET | `/v1/status` | convenience alias for `status.get` |
| POST | `/v1/stop` | emergency stop (also accepted via `/v1/commands`) |
| GET | `/v1/tools` | registry listing (names + JSON Schemas of args) |

Disable `/docs`, `/redoc`, `/openapi.json` by default (`FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`), enable via dev flag.

## 7. Auth

**Phase 1:** at startup generate `secrets.token_urlsafe(32)`, write to `%LOCALAPPDATA%\Jarvis\session.token` (Linux test: `$XDG_RUNTIME_DIR`), created with user-only ACL (`0o600` on POSIX; on Windows the per-user profile dir is user-only by default - verify, *unverified*). Rotated on every start; deleted on clean shutdown. Clients send `Authorization: Bearer <token>`; compare with `hmac.compare_digest`. Never log the token. Also reject requests whose `Host` header is not `127.0.0.1:<port>`/`localhost:<port>` (DNS-rebinding defense) and any `Origin` header (browser CSRF defense) - no CORS middleware.

**Phase 3 pairing:** desktop shows a one-time code (8+ chars, base32, 120 s TTL, single use, max 5 attempts then invalidate) -> phone `POST /v1/pair {code, device_name, device_pubkey?}` -> agent issues a per-device credential (`device_id` + 256-bit secret), stores only `SHA-256(secret)` in SQLite with `created_at`, `last_seen`, `revoked_at`. Phone stores it in Android Keystore-backed storage. The WS handshake sends the bearer; agent checks hash with `compare_digest` on every connect. Revocation = set `revoked_at` + close live sockets. Envelope is unchanged; the auth dependency is swapped from "session token" to "device credential lookup". (Optional hardening later: HMAC-signed envelopes with the device secret.)

## 8. Binding and rate limiting

- Phase 1 config validator **refuses to start** unless host is `127.0.0.1` or `::1` (check with `ipaddress.ip_address(host).is_loopback`; reject `0.0.0.0`, `localhost` strings resolved elsewhere, and empty). Launch uvicorn programmatically with that host; no CLI override in Phase 1. Phase 3 adds an explicit allow for the Tailscale interface IP only (100.64.0.0/10), never `0.0.0.0`.
- Rate limiting: in-process token bucket keyed by credential (Phase 1: single key), e.g. 10 commands/s burst 20 for `tool.invoke`, separate looser bucket for `status.get`; `emergency_stop` exempt. Pairing endpoint: 5 attempts/min per source IP. No external dependency needed (~30 lines); avoid slowapi unless needed.
- Concurrency: one `tool.invoke` executing at a time (asyncio lock); a second returns `BUSY`.

## 9. Schema files (`packages/protocol/`)

`command.envelope.schema.json`, `event.envelope.schema.json`, `commands/tool.invoke.schema.json`, `commands/status.get.schema.json`, `commands/emergency_stop.schema.json`, `events/tool_result.schema.json`, `events/error.schema.json`, `events/status.schema.json`, `errors.schema.json`, `README.md`. JSON Schema draft 2020-12. Source of truth: the JSON files; Python Pydantic models are tested against them (contract test generates `Model.model_json_schema()` and validates fixtures with `jsonschema`), TS types generated later for mobile.

Minimal command envelope schema:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://jarvis.local/protocol/command.envelope.schema.json",
  "type": "object",
  "additionalProperties": false,
  "required": ["protocol", "request_id", "issued_at", "expires_at", "type", "payload"],
  "properties": {
    "protocol":   { "const": 1 },
    "request_id": { "type": "string", "format": "uuid" },
    "issued_at":  { "type": "string", "format": "date-time" },
    "expires_at": { "type": "string", "format": "date-time" },
    "task_id":    { "type": ["string", "null"], "format": "uuid" },
    "type":       { "enum": ["tool.invoke", "status.get", "emergency_stop", "resume"] },
    "payload":    { "type": "object" }
  }
}
```

(TTL <= 60 s and per-type payload are enforced in code / via `if-then` refs; `format` is not asserted by default validators - enforce in Pydantic.)

## 10. Open questions / risks

- Windows ACL on token file needs verification on real Windows (unverified here).
- Whether Phase 1 needs `resume` or restart-only after emergency stop.
- Ring-buffer size and whether events persist to SQLite for audit (recommend yes, separate from replay buffer).
- Tailscale-only binding: interface IP can change; Phase 3 should resolve it at startup and refuse otherwise.
- Emergency stop must interrupt blocking input calls; depends on Windows adapter design.
