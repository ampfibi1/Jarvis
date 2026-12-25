# Setup without AI: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Install, scan, control. The AI key is asked for only when somebody wants to talk.

**Architecture:** The PC window has three states: scan, AI page, dashboard. The phone learns from the status it already receives (`planner`) whether AI is on, and asks the PC to open the AI page with one new command.

**Tech stack:** Python 3 / tkinter / FastAPI (`apps/desktop`), Expo / React Native (`apps/mobile`).

**Spec:** `docs/superpowers/specs/2026-12-25-anyone-can-set-up-jarvis-design.md`, part 1.

## Global constraints

- Copy, exactly: "Scan this with your phone's camera", "Talking and AI", "To talk to JARVIS, turn on free AI. It takes about 2 minutes on your PC.", "Turn on", "Not now", "You can talk now".
- The key is never typed on or sent to a phone.
- No other question on the way to the live screen. The direct connection stays off by default when there is a relay.
- Nobody with a saved key sees a change in how JARVIS works. The confirmed design stays.
- Old phones with a new PC, and new phones with an old PC, keep working.

## Review focus

1. A phone asks for the AI page while the window is hidden behind the water ball: the window comes up on that page.
2. JARVIS runs without a window (`serve`): the phone says what to do instead of waiting for ever.
3. The key is saved while the phone's card is open: the card closes without a reload.
4. A PC with a key but no phone, and a PC with a phone but no key: both start on the right page.
5. "Open Notepad" typed without AI just runs; no card.

### Task 1: The window starts with the QR code

**Files:** modify `apps/desktop/src/jarvis_desktop/gui.py`; tests `tests/test_gui_logic.py`, `tests/test_window.py`.

**Produces:** `page(has_phone: bool, ai_open: bool) -> Literal["ai", "pair", "dash"]`; `JarvisWindow.open_ai(service: str | None = None)`, `JarvisWindow.close_ai()`; `STEP_TITLES`, `DONE`, `current_step`, `go_to_step`, `render_stepper` are removed.

- [ ] Tests: `page(False, False) == "pair"`, `page(True, False) == "dash"`, `page(False, True) == page(True, True) == "ai"`. Window without key and phone shows "Scan this with your phone's camera" and "New code", and none of "Google Gemini", "AI key". Window with a phone and no key shows the dashboard with "Talking and AI", "Off", "Turn on". `open_ai()` shows "Google Gemini", "OpenRouter", "Set up"; its back button returns to the page before.
- [ ] Run them: they fail. Implement. Run them: they pass.
- [ ] A first phone pairs: no "Device paired" question appears (it stays for "Add another device"). Test: `on_devices` with `pair_window is None` does not call `kit.ask`.
- [ ] `run_window` hides the window at the start when there is a paired device, not when there is a key.
- [ ] Commit.

### Task 2: The phone can ask for the AI page, and learns when AI is on

**Files:** modify `protocol/envelopes.py`, `api/app.py`, `runtime.py`, `gui.py`, `docs/API_PROTOCOL.md`; tests `tests/test_api*.py`, `tests/test_controller.py`, `tests/test_window.py`.

**Produces:** command `ai.setup` (empty payload) answered by `status`; `AgentState.open_ai_setup: Callable[[], None] | None = None`; `Runtime.reload_api_key()` broadcasts `status` to connected phones.

- [ ] Tests: `ai.setup` calls the hook once and answers `status`; without a hook it answers error `PLANNER_UNAVAILABLE`; a phone's WebSocket gets a `status` event with `planner == "configured"` after `reload_api_key`; the window, when asked, is shown on the AI page although it was hidden.
- [ ] Fail, implement, pass, commit.

### Task 3: The card on the phone

**Files:** create `apps/mobile/src/features/ai/TurnOnAi.tsx`, `apps/mobile/src/features/ai/needsAi.ts`; modify `app/home.tsx`, `src/protocol/types.ts`, `src/services/session.ts`; test `src/features/ai/__tests__/needsAi.test.ts`.

**Produces:** `aiIsOff(status: StatusPayload | null): boolean` (true only for `planner === 'not_configured'`; an unknown value counts as on); `needsAi(e: unknown): boolean` (an `AgentRequestError` with code `PLANNER_UNAVAILABLE`); `openAiSetup(): Promise<…>` sending `ai.setup`; `<TurnOnAi onClose />`.

- [ ] Tests for both functions, with a missing status, an old PC without the field, and another error code.
- [ ] Fail, implement, pass. The talk button opens the card when `aiIsOff`; a typed request opens it when `needsAi(error)` and keeps the text in the box. After "Turn on" the card says "Go on at your PC. This closes by itself." When AI turns on while the card is open, it closes and "You can talk now" is shown until the next request.
- [ ] Look at it in a real browser against a pretend PC: no key, card, Turn on, key saved, card gone. Commit.

### Task 4: OpenRouter sign-in, a throwaway test

- [ ] A script outside the repository that signs in with OAuth PKCE on `http://localhost`, asks one free model one question with a picture and one with sound, and prints only yes or no. It never prints or keeps the key. The owner runs it, because the sign-in is theirs. The answer decides by the table in the spec; nothing is built before.
