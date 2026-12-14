# JARVIS protocol schemas (v1)

Generated, language-neutral JSON Schemas (draft 2020-12) for the phone/CLI ↔ desktop contract. Do not edit by hand:

```
cd apps/desktop && .venv/bin/python ../../scripts/gen_protocol_schemas.py
```

| File | Contents |
|---|---|
| `command.envelope.schema.json` | client → agent command |
| `event.envelope.schema.json` | agent → client event |
| `tool.invoke.payload.schema.json` | payload of `tool.invoke` |
| `tools.schema.json` | argument schema per tool |
| `error.payload.schema.json`, `errors.schema.json` | error payload and code enum |

Semantics (TTL, replay, ordering) are in `docs/API_PROTOCOL.md`. The mobile app (Phase 4) should generate TypeScript types from these files.
