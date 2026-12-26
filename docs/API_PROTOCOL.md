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

---

# Protocol v1 additions for Phases 2–5 (phone ↔ PC)

The envelope format above is unchanged (`protocol: 1`). These are additional command types, events and routes.

## Remote reachability

The API listens only on `127.0.0.1`. Phones come through an encrypted channel (`jarvis_desktop/link`, `apps/mobile/src/services/link`) that forwards to it:

- **Ways:** `ws://<home address>:<port+1>/link` directly, or `wss://<relay>/v1/phone/<room>`. The PC holds `wss://<relay>/v1/host/<room>` with `Authorization: Bearer <relay secret>`; `room` is the first half of the secret's SHA-256, base64url.
- **Handshake:** `Noise_NK_25519_ChaChaPoly_SHA256`, prologue `jarvis-link-1`, one binary WebSocket message each way. The PC's static key is in the QR code.
- **Messages:** each Noise message holds a flag byte (`0` more follows, `1` last) and data. Joined, they are a JSON line, `\n`, and a body. One connection carries one request (`{"method","path","headers"}`, answered with `{"status","headers"}` and the body) or, with method `WS`, one `/v1/ws` session: answer `{"status":101,"direct":[…]}`, then the JSON text messages of this document.
- **Between PC and relay:** `kind` (1 open, 2 data, 3 close), phone number (4 bytes, big endian), data. Close codes: 4404 bad path, 4403 not your room, 4503 the PC is not here, 4429 too many phones, 4409 replaced by a newer connection of the same PC.
- **QR code:** `https://<relay>/pair#k=<key>&c=<code>&i=<room>[&d=<addresses>]`, or without a relay `jarvis://pair?k=…&c=…&d=…`.

With your own HTTPS proxy in front of the agent, set `JARVIS_PUBLIC_HOSTNAMES=<its name>`; clients then use `https://<name>` and `wss://<name>/v1/ws` as before 0.9.

## Credentials

- **Local token**: as in Phase 1 (`session.token`), for the CLI on the PC.
- **Device credential** (phone): `Authorization: Bearer <device_id>.<secret>`. Issued once by pairing; only `sha256(secret)` is stored on the PC. Revocable (`jarvis-desktop devices revoke <id>`).

## Routes

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/v1/pairing/start` | local token only | create a one-time pairing code (8 chars, 120 s, 5 attempts) |
| POST | `/v1/pair` | none (the code is the credential); rate-limited | `{"code","device_name"}` → `{"device_id","device_secret","agent_name"}` |
| GET | `/v1/devices` | local token only | list paired devices |
| POST | `/v1/devices/{id}/revoke` | local token only | revoke a device (closes its sockets) |
| POST | `/v1/transcribe` | local or device | body = audio bytes (`audio/mp4`, `audio/m4a`, `audio/aac`, `audio/wav`, `audio/webm`, `audio/ogg`; ≤ 4 MB, ≤ 60 s) → `{"text","language"}`; `language` is a BCP-47 tag (`en`, `es`, `zh-Hans`), `banglish` or `mixed`. The device's language setting comes with the type: `Content-Type: audio/mp4; language=es` |
| GET | `/v1/ws` | local or device (header) | WebSocket carrying command envelopes up and event envelopes down |
| GET | `/v1/tasks` | local or device | recent task history (`?limit=20`) |
| GET | `/v1/routines` | local or device | saved routines |

## WebSocket

1. Connect with `Authorization: Bearer …`. (React Native's `WebSocket(url, null, {headers})` supports this on Android/iOS.) Browsers cannot set that header; they offer the sub-protocols `jarvis.v1` and `jarvis.auth.<device_id>.<secret>`, and the agent accepts `jarvis.v1`.
2. First client frame: `{"type":"hello","last_seq":<int or null>,"boot_id":"<uuid or null>"}`.
3. Server replies `hello_ok` event with status + control owner, then replays buffered events with `seq > last_seq` if `boot_id` matches; otherwise sends `resync_required` and the client should fetch `/v1/tasks`.
4. Every later client frame is a command envelope. Each command gets exactly one response event with the same `request_id` (an `error` or a type-specific event); asynchronous events (task progress etc.) have `request_id: null`.
5. Server sends `heartbeat` every 15 s. Client should reconnect with backoff (1, 2, 5, 10, 30 s) if nothing arrives for 45 s.
6. **Commands are never replayed by the server on reconnect**, and a client must not resend an un-acknowledged command with the same `request_id` expecting it to run again (it will get `DUPLICATE_REQUEST`).

## Command types (in addition to Phase 1)

| `type` | `payload` | Response event |
|---|---|---|
| `task.submit` | `{"instruction": str ≤ 2000, "source": "text"|"voice", "language": BCP-47 tag|"banglish"|"mixed"|null}` | `task_created` |
| `task.cancel` | `{"task_id"}` | `task_updated` |
| `task.pause` | `{"task_id"}` | `task_updated` |
| `task.resume` | `{"task_id"}` | `task_updated` |
| `task.answer` | `{"task_id", "answer": str ≤ 500}` (reply to `needs_user_input`) | `task_updated` |
| `approval.respond` | `{"approval_id", "decision": "approve"|"approve_task"|"reject", "step_hash"}` | `approval_resolved` |
| `routine.save` | `{"task_id", "name": str 2–60}`; only a finished task with `can_save`; the same name replaces the old one | `routines_changed` |
| `routine.run` | `{"routine_id": int}` | `task_created` |
| `routine.delete` | `{"routine_id": int}` | `routines_changed` |
| `task.say` | `{"task_id", "text": str}`: something said while JARVIS works (only if the status says `can_interrupt`). The task stops where it is and goes on with it | `task_updated` |
| `control.take` | `{}` (human takes over; AI pauses) | `control_changed` |
| `control.release` | `{}` | `control_changed` |
| `voice.state` | `{"state": "listening"|"thinking"|"off"}`: what the phone's microphone is doing, shown on the water ball. Forgotten when the phone disconnects or after 2 minutes. No sound is sent with it | `status` |
| `ai.setup` | `{}`: opens the page of the JARVIS window on the PC where AI is turned on. The key is typed there, never on the phone. Error `PLANNER_UNAVAILABLE` if JARVIS runs without its window | `status` |
| `manual.input` | `{"tool": one of mouse_move/mouse_click/mouse_scroll/keyboard_type/keyboard_press/keyboard_hotkey, "args": {...}}` only while the human owns control | `tool_result` |
| `screen.capture` | `{"monitor": 0, "max_width": 320–1600 (default 1280), "after": number}`. Without `after`: the picture as it is now. With `after` (the `id` of the picture the phone has, 0 for none; only if the status says `live_screen`): the answer comes when something changed, or after 4 s as `{"same": true}`. Other commands do not wait behind it | `screenshot` |

`tool.invoke` from a device is treated like `manual.input` (requires human control); AI actions only come from tasks.

## Events

| `type` | `payload` |
|---|---|
| `hello_ok` | status payload + `"control_owner"`. Since 0.13 the status also has `can_interrupt`, `all_keys` (every key may be sent while in control), `handed_to` (`{"device_id","name"}` or null) and `full_access` |
| `heartbeat` | `{}` |
| `resync_required` | `{}` |
| `task_created`, `task_updated` | `{"task": Task}` |
| `step_updated` | `{"task_id", "step": Step}` |
| `approval_requested` | `{"approval": Approval}` |
| `approval_resolved` | `{"approval_id", "decision": "approved"|"rejected"|"expired"}` |
| `routines_changed` | `{"routines": [Routine]}`; also sent to the other clients |
| `control_changed` | `{"owner": "ai"|"human", "by": device name}` |
| `screenshot` | `{"mime":"image/jpeg","image_base64","width","height","origin_x","origin_y","scale","monitor"}` |

```text
Task     = {task_id, instruction, source, state, created_at, updated_at, steps: [Step], message: str|null,
            question: str|null, origin_device: str|null, can_save: bool}
Routine  = {routine_id: int, name, request, steps: [str]}
state    = created | planning | executing | awaiting_approval | verifying | paused | needs_user_input
           | completed | failed | cancelled | connection_lost
Step     = {step_id, index, description, tool, args_preview, state, error_code|null, started_at, finished_at}
           state = pending | awaiting_approval | running | succeeded | failed | rejected | skipped
Approval = {approval_id, task_id, step_id, description, tool, args, step_hash, reason, expires_at, scope}
scope    = {kind: "app"|"website", name, opens} | null
```

`scope` is what one OK can cover: `approve_task` allows everything harmless there until the task ends, `approve` only this step. With `scope: null`, `approve_task` is refused with `APPROVAL_MISMATCH`. `opens` means that the step opens the app first. `scope` is part of `step_hash`.

`args_preview` redacts typed text to its length; `Approval.args` shows the full arguments to the authenticated user so they can see exactly what will be sent.

## New error codes

`CONTROL_HELD_BY_HUMAN` (409, AI action while human has control), `NOT_IN_CONTROL` (409, manual input without taking control), `TASK_NOT_FOUND` (404), `APPROVAL_NOT_FOUND` (404), `APPROVAL_MISMATCH` (409, wrong `step_hash` or expired), `PAIRING_FAILED` (401), `PLANNER_UNAVAILABLE` (503, no API key / model), `PLANNER_ERROR` (502), `UNSUPPORTED_MEDIA` (415), `HANDED_OVER` (409, another phone was chosen on the PC; `status.get`, `emergency_stop` and `control.release` still work).
