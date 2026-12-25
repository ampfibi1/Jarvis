# One OK per app: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One OK lets JARVIS work in one app, or on one website, until the task ends. Risky steps are asked every time.

**Architecture:** A new `security/scope.py` says what the window in front belongs to: an app, a website, or nothing that can be allowed for a whole task. The task keeps the scopes that were allowed, and the phone each OK came from. The executor compares the scope again right before every click and key, so an OK can never act somewhere else.

**Tech stack:** Python 3 (`apps/desktop`), Windows UI Automation, Expo / React Native (`apps/mobile`).

**Spec:** `docs/superpowers/specs/2026-12-25-anyone-can-set-up-jarvis-design.md`, part 2.

## Global constraints

- Copy, exactly: "Let JARVIS work in Calculator for this task?", buttons "OK", "Only this step", "No"; the PC setting "Ask before every click".
- Always asked: buttons on the risky list or without a name; clicks by position; Enter and Space; unknown websites; saving a fact or routine; everything in Windows Settings, Windows Security, installers.
- When the scope cannot be read, ask for each step.
- Every rule has a test that fails without it.
- An OK from a phone that does not know scopes means "only this step".

## Decisions

- **Mode** `JARVIS_AI_CLICK_APPROVAL`: `app` (new default), `always`, `risky` (unchanged, for those who set it).
- **App:** program file name plus its folder. Calculator, Settings and the Store all report `ApplicationFrameHost.exe`, so the program of the window inside it counts; if that cannot be found, there is no scope.
- **Website:** scheme, host and port of the page. The address comes from the topmost UI Automation document, which the browser fills in. The address bar is not used: it also shows what was typed but not opened, and a page can imitate it.
- **No scope, so ask for each step:** Settings, Security, Store, installers, every program in `BLOCKED_EXECUTABLES` (shells, Explorer, registry…), JARVIS itself, browser pages that are not http(s).
- **Needs the OK:** `click_element`, `click_sequence`, `type_into`, `keyboard_type`, `keyboard_press`, `keyboard_hotkey`. Not the fixed phrases a person says themselves ("scroll down", "new tab").

## Review focus

1. A link leads to another website in the middle of `click_sequence`: the rest is not clicked.
2. The phone that gave the OK loses its connection and comes back: JARVIS asks again.
3. Calculator was allowed, then Settings comes to the front: JARVIS asks.
4. A page contains its own "address bar" or a frame from another website: the real address counts.
5. While an app opens, another program jumps to the front: it does not get the OK.

### Task 1: What the window in front belongs to

**Files:** create `security/scope.py`; modify `security/apps.py` (takes `BROWSER_PROCESSES` from `instant.py`), `tools/desktop.py`, `tools/win32.py`, `tools/uia.py`, `tools/fake.py`; test `tests/test_scope.py`.

**Produces:**
- `Program(process: str, image_path: str | None, name: str)`; adapter `program(win: WindowInfo) -> Program | None` and `page_url(hwnd: int) -> str | None`.
- `Scope(kind: Literal["app", "website"], key: str, name: str)`, equal by `kind` and `key`; `scope_of(adapter, win: WindowInfo | None) -> Scope | None`.

- [ ] Tests: same name in another folder is another scope; Settings inside the frame host is `None`, Calculator is an app; each group in "No scope" is `None`; `https://a.example/x` and `https://a.example/y` are equal; `http://a.example`, `https://b.example`, `https://a.example:8443` differ from it; `edge://settings`, `file:///c:/x`, an empty address and an error are `None`; login data in an address never reaches the name.
- [ ] Fail, implement, pass. Check `page_url` and `program` against real windows of my own, off the screen. Commit.

### Task 2: The OK lasts for the task

**Files:** modify `orchestration/approvals.py`, `orchestration/tasks.py`, `orchestration/executor.py`, `tools/registry.py`, `protocol/envelopes.py`, `api/app.py`, `config.py`, `orchestration/words.py`; tests `tests/test_one_ok.py`, `tests/test_tasks.py`.

**Consumes:** `Scope`, `scope_of`.
**Produces:** decision `approve_task` in `approval.respond`; `Approval.scope` as `{"kind", "name", "opens"} | null` in events, part of the step hash; `ApprovalManager.request(...) -> Answer(decision, by, device_id)`; `Task.allowed: dict[Scope, str | None]`; `Executor.invoke(..., within: Scope | None)`; `ToolContext.within`.

- [ ] Tests, one for each rule: three buttons, one question; second app asks again; second website asks again; next task asks again; "only this step" asks again; risky name, no name, position, Enter, Space ask although the app is allowed; STOP, taking control and losing the phone end it; `approve_task` without a scope, or while a person has control, is refused; the five lines of the review focus; opening an app with one OK also allows work in it; a routine follows the same rule; `always` asks for each click; the audit log names who allowed what and which steps used it.
- [ ] Fail, implement, pass. Take out each rule once and see its test fail. Commit.

### Task 3: The card and the setting

**Files:** modify `apps/mobile/src/features/approvals/ApprovalCard.tsx`, `src/protocol/types.ts`, `src/services/session.ts`; create `src/features/approvals/scope.ts` with a test; modify `gui.py`, `controller.py`; tests `tests/test_controller.py`, `tests/test_window.py`.

**Produces:** `question(a: Approval): string | null`; `Controller.set_ask_every_click(on: bool)`.

- [ ] Tests: the question for an app, a website ("Let JARVIS work on example.com for this task?") and an app that is opened first ("Let JARVIS open Calculator and work in it for this task?"); `null` without a scope, which keeps the card of today; the setting is saved and works at once.
- [ ] Fail, implement, pass. Look at it in a real browser. Commit.

### Task 4: The guides

- [ ] `docs/SECURITY.md`, `docs/ARCHITECTURE.md`, `docs/API_PROTOCOL.md`, `README.md`, `HANDOFF.md`, `CHANGELOG`: what the OK covers, what is always asked, and that the list of risky words can miss an unusual button. All checks. Commit.
