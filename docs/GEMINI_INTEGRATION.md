# GEMINI_INTEGRATION.md (research notes, Phase 2 input)

Research date: 2026-12-14. Author: Gemini API research subagent.

**How this was checked.** Direct HTTPS to `ai.google.dev` is blocked by this session's network policy (HTTP 403 from the proxy). I read the Google pages through a fetch tool that served **cached copies retrieved 2026-10-21 to 2026-11-02**. The PyPI JSON and the GitHub README were fetched live. Before coding, re-check every claim marked *(cached)*. Model IDs change fast: one model in the computer-use docs is deprecated on 2026-12-15.

## 1. SDK

- **`google-genai==3.9.0`** is the latest on PyPI, uploaded 2026-12-10. It needs Python >=3.11 and depends on pydantic>=2.12.5 and websockets. Live check: https://pypi.org/pypi/google-genai/json
- The SDK README says to use the **Interactions API** for new code: `client.interactions.create()`. `client.models.generate_content()` is now "the legacy API", though it is still fully supported. SDK v3 also changed the default API version to `v1`. https://github.com/googleapis/python-genai (README, live)
- **Client:** `genai.Client()` reads `GEMINI_API_KEY`. Use `genai.Client(enterprise=True, project=..., location='global')` for Google Cloud (formerly Vertex AI).
- **Structured output with Pydantic** (README):
  ```python
  i = client.interactions.create(model=MODEL, input=prompt,
      response_format={"type": "text", "mime_type": "application/json",
                       "schema": TaskPlan.model_json_schema()})
  plan = TaskPlan.model_validate_json(i.output_text)
  ```
  The legacy `generate_content` path uses `response_json_schema=Model.model_json_schema()`. https://ai.google.dev/gemini-api/docs/structured-output *(cached, page dated 2026-05-18, partly stale)*
- **Function calling:** pass `tools=[{"type": "function", "name", "description", "parameters": <JSON Schema>}]`. Read the steps where `step.type == "function_call"` (`step.name`, `step.arguments`, `step.id`). Return `{"type": "function_result", "call_id", "name", "result"}` with `previous_interaction_id`.
- **Privacy:** `store=False` keeps interactions off the server (README).

## 2. Models (configure them, never hardcode)

Source: https://aistudio.google.com/docs/models. The `ai.google.dev/gemini-api/docs/models` URL redirects there. *(cached)*

| Purpose | Candidate ID | Evidence |
|---|---|---|
| Planner (JSON + function calling) | `gemini-3.8-flash` (Stable) | Model card lists structured outputs, function calling, computer use, thinking and 1M context, all Supported; Live API not supported. https://aistudio.google.com/docs/models/gemini-3.8-flash *(cached)* |
| Planner (alt) | `gemini-4-hydrogen` | All SDK README examples use it, including structured output and function calling (live). Free tier available. Its model card has no capability table. |
| Live voice | `gemini-4-live` (recommended), `gemini-3.8-live` (Stable, previous generation) | WebSocket Live API only. Live API supports function calling. Input audio is 16 kHz PCM16; output is 24 kHz. https://ai.google.dev/gemini-api/docs/live *(cached)* |
| Computer Use | `gemini-3.8-flash`, which the docs call "the recommended model for computer use" | https://ai.google.dev/gemini-api/docs/computer-use *(cached)* |

- **Deprecated:** `gemini-4-argon` routes to `gemini-4-carbon` after 2026-12-15. `gemini-2.5-flash` and `gemini-2.5-pro` are rerouted to newer models.
- **Shut down:** `gemini-2.5-computer-use-preview-10-2025` and the 2.0 Flash models. Old blog-post model IDs will fail.

## 3. Computer Use

Source: https://ai.google.dev/gemini-api/docs/computer-use (Interactions API) and https://ai.google.dev/gemini-api/docs/generate-content/computer-use (legacy, updated 2026-10-30). Both *(cached)*.

- **Environments:** `ENVIRONMENT_BROWSER`, `ENVIRONMENT_DESKTOP` (OS-level cursor commands) and `ENVIRONMENT_MOBILE` (Android-optimized). Desktop is officially listed. The pages I read do **not** name a supported OS, so Windows support specifically is *unverified*.
- **Actions** (every action carries an `intent` string):
  - Pointer: `click`, `double_click`, `triple_click`, `middle_click`, `right_click`, `mouse_down`, `mouse_up`, `move`, `drag_and_drop`.
  - Keyboard: `type` (with `press_enter`), `press_key`, `key_down`, `key_up`, `hotkey`.
  - Other: `scroll` (direction, `magnitude_in_pixels`), `wait`, `take_screenshot`.
  - Browser only: `navigate`, `go_back`, `go_forward`.
  - You can remove actions with `excluded_predefined_functions` and add your own functions, for example `yield_to_user`.
- **Coordinates:** integers normalized to **0-999**. The client converts them with `x/1000*width`. One sentence on the legacy page contradicts this, so test it.
- **The model does not execute anything.** The client performs every action and sends back a screenshot.
- **Safety:**
  - A call may include `safety_decision` with `{decision, explanation}`.
  - `require_confirmation` means the client must ask the user. If the user approves, send `safety_acknowledgement` in the function result. Handle this even if you configure overrides.
  - A blocked decision means halt.
  - Policy categories include FINANCIAL_TRANSACTIONS, COMMUNICATION_TOOL, ACCOUNT_CREATION and DATA_MODIFICATION. They can be turned off with `disabled_safety_policies`; JARVIS should keep them on.
  - Prompt-injection detection is opt-in.
  - The docs advise sandboxing, close supervision, allowlists, full logging and avoiding irreversible tasks.

## 4. Bangla / Banglish speech

- **Live API:** lists 99 languages, including Bengali (`bn`). Native-audio models choose the language themselves and **do not accept an explicit language code**; you can steer them with the system instruction. Sessions last 15 min for audio only and 2 min for audio plus video, extendable with session management. https://ai.google.dev/gemini-api/docs/live-guide *(cached, updated 2026-10-29)*
- **Live transcription:** lists `bn-BD` and `bn-IN`. It "dynamically detects ... code-switching". https://ai.google.dev/gemini-api/docs/live-api/live-transcribe *(cached)*
  - The model ID is inconsistent: this page says `gemini-3.5-transcribe-live`, while the models page lists `gemini-transcribe-live-1` and `gemini-3.5-transcribe`. *Verify.*
- **Banglish:** I found no official statement on romanized Bengali, either as input or as output script. *Unverified.* Test empirically, and normalize Banglish text with the planner LLM rather than relying on STT.

## 5. Quotas, billing, region

- **Free tier:** includes `gemini-4-hydrogen`, `gemini-3.8-flash` and the Live models. On the free tier, **"Content used to improve our products"**; on the paid tier it is not. Gemini 4 Carbon, Neon and Argon have no free tier. https://aistudio.google.com/docs/pricing *(cached)*
- **Paid prices, `gemini-3.8-flash`:** $0.75 input / $3.75 output per 1M tokens until 2026-12-31. From 2027-01-01 this **doubles** to $1.50 / $7.50.
- **Paid prices, `gemini-4-live`:** $3.00 per 1M audio input tokens and $12.00 per 1M audio output tokens.
- **Computer Use pricing:** not found. *Unverified.*
- **Rate limits:** not retrieved (`ai.google.dev` is blocked). See https://ai.google.dev/gemini-api/docs/rate-limits. *Unverified.*
- **Available regions:** the cached copy of https://aistudio.google.com/docs/available-regions was empty, so whether Bangladesh is supported, and any EEA/UK free-tier limits, are **unverified**. Check this before Phase 2.
- **Privacy implication:** screenshots sent on the free tier may be used by Google. Recommend a paid key, or at least clear disclosure to the user, together with `store=False`.

## 6. Recommendations

**Phase 2 planner (least complex):**
- Make one `client.interactions.create()` call with `model=$GEMINI_TEXT_MODEL` (default `gemini-3.8-flash`).
- Pass `response_format` set to the Pydantic `TaskPlan` JSON Schema, then validate the result locally with Pydantic.
- Keep the tool catalogue inside the schema as an `enum` of allowlisted tool names. Do not use native function calling for planning yet. This keeps one round-trip, makes the output fully validatable, and fits handoff §6. Add native function calling later if you need interleaved observe/act.
- Pin `google-genai==3.9.0`.
- Wrap the SDK behind a `GeminiPlanner` interface and mock it in tests.

**Computer Use on Windows:**
- Not for Phase 2. Prefer semantic tools (UIA, allowlisted apps, browser automation) as handoff §5 already intends.
- Later, Computer Use with `ENVIRONMENT_DESKTOP` is a reasonable *fallback* for visual-only steps, under these rules:
  - Map its actions onto JARVIS's validated tools.
  - Treat `require_confirmation` as JARVIS approval.
  - Exclude risky actions with `excluded_predefined_functions`.
  - Never auto-acknowledge safety decisions.
- Windows OS support is not stated. Run a spike before committing to it.

**.env:**
- `GEMINI_TEXT_MODEL=gemini-3.8-flash`
- `GEMINI_LIVE_MODEL=gemini-4-live`
- `GEMINI_COMPUTER_USE_MODEL=gemini-3.8-flash`
- At startup, validate them by listing models through the API.

**Open risks:**
- Docs were read from cached copies only.
- The structured-output page is stale (May 2026).
- The transcription model ID is inconsistent between pages.
- Region availability for Bangladesh is unknown.
- `gemini-3.8-flash` prices rise in January 2027.
