# Local API and message protocol (v1)

Source of truth: the Pydantic models in `apps/desktop/src/jarvis_desktop/protocol/envelopes.py`, published as JSON Schema (draft 2020-12) in `packages/protocol/`. A test fails if the published schemas drift from the models.

## Transport (Phase 1)

Plain HTTP on `127.0.0.1:8765` (loopback only). Every route except `/v1/healthz` needs `Authorization: Bearer <token>`; the token is in `%LOCALAPPDATA%\Jarvis\session.token` and changes on every start. Requests with an `Origin` header, or a `Host` other than `127.0.0.1|localhost|[::1]:<port>`, are refused. Phase 3 adds `GET /v1/ws` (WSS) carrying the same envelopes.

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/healthz` | liveness, no auth, no data |
| POST | `/v1/commands` | any command envelope (`Content-Type: application/json`, ≤64 KiB) |
| GET | `/v1/status` | status event |
| GET | `/v1/tools` | tool names, descriptions, argument JSON Schemas |
| POST | `/v1/stop` | emergency stop (latched). No body needed so it always works. |

## Command envelope (client → agent)

```json
{
  "protocol": 1,
  "request_id": "6f1c…-uuid",
  "issued_at": "2026-12-14T19:00:00Z",
  "expires_at": "2026-12-14T19:00:30Z",
  "type": "tool.invoke",
  "task_id": null,
  "payload": {"tool": "keyboard_type", "args": {"text": "Hello", "expected_process": "notepad.exe"}}
}
```

- `type`: `tool.invoke` | `status.get` | `emergency_stop` | `resume`.
- Timestamps must include a timezone. `expires_at - issued_at` ≤ 60 s; ±30 s clock skew; requests issued before the agent started are refused.
- `request_id` is single-use: a repeat gets `409 DUPLICATE_REQUEST` and is **never** re-executed.
- `emergency_stop` is honoured even if stale or duplicated. `resume` requires a fresh envelope and fails with `BUSY` while an aborted action is still winding down.

Check order: Host/Origin → auth → content type and size → JSON → protocol version → schema → freshness/replay → tool exists → args valid → policy → stopped? → rate limit → busy → execute.

## Event envelope (agent → client)

Every response body is an event:

```json
{
  "protocol": 1, "event_id": "uuid", "seq": 42, "boot_id": "uuid",
  "ts": "2026-12-14T19:00:01Z", "type": "tool_result",
  "request_id": "uuid", "task_id": null,
  "payload": {"tool": "keyboard_type", "result": {"typed_chars": 5}}
}
```

`type`: `tool_result` | `error` | `status` | `stopped` | `resumed`. `seq` increases per boot; the last 256 authenticated events are kept in memory (screenshots stripped) for Phase 3 resume.

Error payload: `{"code": "<ErrorCode>", "message": "<safe text>"}`. Messages never echo submitted values.

## Error codes

| Code | HTTP | Meaning |
|---|---|---|
| UNAUTHORIZED | 401 | missing/wrong token |
| FORBIDDEN | 403 / 421 | Origin present (403) or bad Host (421) |
| INVALID_ENVELOPE | 400 | bad JSON, schema, content type |
| UNSUPPORTED_PROTOCOL | 400 | `protocol` ≠ 1 |
| PAYLOAD_TOO_LARGE | 413 | body > 64 KiB |
| EXPIRED / CLOCK_SKEW | 400 | freshness checks |
| DUPLICATE_REQUEST | 409 | replayed `request_id` |
| UNKNOWN_COMMAND / UNKNOWN_TOOL | 400 | not registered |
| INVALID_ARGS | 422 | argument validation |
| POLICY_DENIED | 403 | denied by policy |
| APPROVAL_REQUIRED | 403 | needs approval (not available in Phase 1) |
| APP_NOT_ALLOWED / APP_NOT_FOUND | 403 / 404 | allowlist / not installed |
| OUT_OF_BOUNDS | 422 | point not on a monitor |
| FOCUS_MISMATCH / FOCUS_FAILED | 409 | foreground guard / could not focus |
| TARGET_ELEVATED | 403 | foreground is admin or unknown |
| AGENT_STOPPED | 423 | emergency stop latched |
| BUSY | 409 | an action is running |
| RATE_LIMITED | 429 | |
| TOOL_TIMEOUT | 504 | action exceeded timeout (stop is latched) |
| TOOL_FAILED / INTERNAL | 500 | adapter error / unexpected |
