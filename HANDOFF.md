# JARVIS --- Project Handoff & Multi-Agent Engineering Brief

**Document purpose:** Give this handoff to Claude as the primary project
brief. Claude should inspect the actual GitHub repository before making
changes, coordinate specialized subagents, implement in small verified
milestones, and maintain this document's requirements as the source of
truth.

**Project name:** JARVIS\
**Product:** Personal AI voice-controlled desktop agent\
**Primary desktop:** Windows 11\
**Mobile clients:** Android first; keep architecture compatible with
iOS\
**AI provider:** Google Gemini API\
**Primary languages:** English, Bangla, and Banglish\
**Repository:** Use the GitHub repository already connected to this
Claude Project. Do not assume its URL or existing contents.

------------------------------------------------------------------------

# 1. Mission

Build a personal AI assistant that lets the user speak or type
instructions on a phone and have their Windows PC perform the requested
work.

The user already has a way to remotely view and manually control their
PC. JARVIS should add an AI voice-command layer on top of that workflow.
It must not be designed as merely another remote-desktop application.

Example instruction:

> "Open my browser, search for NestJS authentication, then open ChatGPT,
> select my third project from the sidebar, write this message, and send
> it."

JARVIS should: 1. Receive voice or typed input from the phone. 2.
Transcribe and understand English, Bangla, and Banglish. 3. Convert the
request into a structured, bounded task plan. 4. Connect to the user's
paired Windows PC. 5. Observe the current desktop state. 6. Choose the
most reliable available interaction method. 7. Execute actions through a
controlled desktop agent. 8. Verify meaningful results after actions. 9.
Report progress and completion to the phone, optionally with
screenshots. 10. Ask for confirmation before sensitive or irreversible
actions.

The user should also be able to type commands manually, inspect the live
PC screen, interrupt a task, pause execution, approve/reject actions,
and take over manual control.

## Product principle

**Gemini reasons; the desktop agent executes; the phone controls and
supervises.**

Do not give the model unrestricted shell access, arbitrary Python
execution, or direct access to secrets.

------------------------------------------------------------------------

# 2. User context and constraints

Use these as project constraints, not as assumptions about files already
present in the repository.

-   User works on Windows 11.
-   PC has 16 GB RAM and Intel integrated graphics.
-   Prefer cloud Gemini models; do not require a local LLM or dedicated
    GPU.
-   User wants phone-to-PC control over both Wi-Fi and mobile internet.
-   User already has manual remote viewing/control available.
    Investigate whether it should be integrated or kept separate; do not
    rebuild remote desktop unnecessarily.
-   Android is the first mobile target. Keep the codebase portable to
    iOS where practical.
-   Voice languages: English, Bangla, Banglish, including language
    switching within a conversation.
-   User is a backend developer/student and appreciates clear
    architecture, practical implementation, and explanations tied to
    familiar API/controller/service concepts.
-   Prefer a working, secure MVP over an over-engineered architecture.
-   Never commit API keys, pairing secrets, access tokens, personal
    data, screenshots, or session cookies.

------------------------------------------------------------------------

# 3. Product scope

## 3.1 Core user journeys

### Journey A --- Voice command

1.  User opens JARVIS on phone and taps/holds the microphone.
2.  User speaks a command.
3.  App shows the recognized transcript and lets the user correct it if
    needed.
4.  JARVIS sends the request to the paired PC agent.
5.  PC agent and Gemini plan and execute permitted steps.
6.  Phone shows task state, step progress, and result.
7.  User can stop, pause, approve, reject, or take over.

### Journey B --- Typed command

The user types the same natural-language instructions. It must use the
same task orchestration and safety path as voice commands.

### Journey C --- Visual desktop control

1.  User opens the live desktop view.
2.  Phone receives a screen preview.
3.  User can switch to manual control if implemented in the selected
    remote-control integration.
4.  AI tasks must pause or yield when manual takeover is active.
5.  The system must clearly show whether AI or the human currently owns
    control.

### Journey D --- Multi-step GUI task

Example: open browser, navigate to ChatGPT, select a project, compose a
message, and send it. - Use browser DOM/accessibility automation when
reliable and permitted. - Use Windows UI Automation for native
application controls. - Use screenshot-based visual computer interaction
when semantic controls are unavailable. - Verify the selected project
and message destination before sending. - Sending must require explicit
approval by default until the user configures a narrowly scoped trusted
policy.

### Journey E --- Interruption and recovery

-   User says "stop", "থামো", or taps Stop.
-   The agent stops scheduling new actions immediately.
-   In-flight actions are cancelled where possible.
-   Agent reports what completed and what did not.
-   A failed or ambiguous step must not cause blind repeated clicks.

## 3.2 MVP features

Must-have: - Windows desktop agent that starts/stops cleanly. - Secure
pairing between mobile app and desktop agent. - Typed commands from
phone. - Voice capture and transcription for English/Bangla/Banglish. -
Gemini task planning. - Allowlisted desktop action executor. -
Screenshot capture and visual feedback. - Mouse, keyboard, scrolling,
window/app controls. - Browser automation. - Task progress and final
status. - Stop/pause/resume controls. - User confirmation for sensitive
actions. - Local task audit history. - Reconnection after temporary
network loss. - API-key protection.

Later: - Full-duplex live voice conversation. - WebRTC live screen
streaming. - OCR and richer accessibility tree inspection. - iOS
client. - Multiple PC profiles. - Plugin/tool integrations. -
User-defined routines and scheduled tasks. - Optional secure relay for
users who cannot use a private network overlay.

Do not let later features block the MVP.

------------------------------------------------------------------------

# 4. Proposed architecture

Use a local-first architecture. Start with direct secure connectivity
between phone and PC using a private network such as Tailscale. Add a
cloud relay only if a demonstrated requirement makes it necessary.

``` text
+---------------------------------------------+
|              MOBILE APP (Android)           |
|                                             |
| Voice / Text | Task Timeline | PC Preview   |
| Approvals    | Stop / Pause   | Settings     |
+----------------------+----------------------+
                       |
             Authenticated secure channel
             WebSocket for control/events
             WebRTC or existing remote tool
             for live screen/media if needed
                       |
+----------------------+----------------------+
|              WINDOWS DESKTOP AGENT          |
|                                             |
| Pairing/Auth | Command API | Task Manager   |
|                                             |
| +---------------- AI Orchestrator --------+ |
| | Gemini client | Planner | Tool selector | |
| | Context       | Verifier| Recovery       | |
| +-----------------------------------------+ |
|                                             |
| +--------------- Tool Executor -----------+ |
| | Browser: Playwright                     | |
| | Windows UI: UI Automation / pywinauto  | |
| | Visual: Gemini Computer Use             | |
| | Input: mouse / keyboard adapter         | |
| | Screen: screenshot / OCR / display info | |
| | System: narrow allowlisted operations    | |
| +-----------------------------------------+ |
|                                             |
| Local SQLite | Audit log | Policy engine   |
+---------------------------------------------+
```

## 4.1 Components and responsibilities

### Mobile app

Suggested stack: - React Native + Expo + TypeScript. - Expo development
build if native audio, background, or WebRTC requirements exceed Expo Go
capabilities. - React Navigation or Expo Router. - WebSocket client for
command and task events. - Secure token storage using platform secure
storage. - Native microphone permissions and audio capture. - Screen
preview can initially use periodic screenshots; add WebRTC when
justified.

Responsibilities: - Pair with desktop. - Record voice and provide typed
input. - Display editable transcript. - Show PC online/offline state. -
Show task plan and progress. - Show approval prompts. - Provide
stop/pause/resume. - Display screenshots or live stream. - Display task
history and settings.

### Windows desktop agent

Suggested stack: - Python 3.13. - FastAPI for a local authenticated
API/WebSocket endpoint. - `google-genai` SDK for Gemini. - `playwright`
for browser automation. - Windows UI Automation through a maintained
library such as `pywinauto` or an appropriate UIA adapter. - `mss` and
Pillow for screenshots. - A carefully constrained input adapter;
PyAutoGUI can be a fallback, not the only control method. - SQLite +
SQLAlchemy or a lightweight repository layer. - PyInstaller for
packaging after the application is stable.

Responsibilities: - Authenticate mobile commands. - Maintain task
state. - Gather desktop observations. - Call Gemini using supported API
capabilities. - Validate model-proposed actions. - Execute actions
through adapters. - Enforce permission policy. - Verify results. -
Stream task events and screenshots. - Record audit events. - Recover
safely after disconnects.

### Gemini integration

Use the official Google Gen AI SDK and current official Gemini API
documentation. Do not hardcode model IDs based on old blog posts. Make
model names configurable and verify that the selected model actually
supports the required modality/tool.

Use separate interfaces for: 1. **Conversation/transcription:** voice
interaction and language handling. 2. **Planning:** transform user
intent into a structured task plan. 3. **Computer interaction:** visual
screenshot/action loop, only if the chosen model/API supports it. 4.
**Summarization:** explain progress and results to the user.

Gemini Computer Use availability, supported actions, model names,
regions, and API constraints can change. Verify all of these from
current official Google documentation before implementation. Do not
assume every Gemini model supports Computer Use or that a model directly
executes actions on the PC.

### Connectivity

MVP: - Use Tailscale or another reputable private-network solution for
remote reachability. - Use TLS/WSS where applicable. - Bind the desktop
API to the private interface or localhost behind a controlled tunnel; do
not expose an unauthenticated port publicly. - Authenticate every device
and every session. - Add heartbeat, reconnect, and command expiry. - Do
not send Gemini API keys to the phone.

Optional future architecture: - A minimal relay for device rendezvous
and encrypted event forwarding. - Do not route desktop screenshots or
commands through a third-party server unless necessary and explicitly
understood by the user.

------------------------------------------------------------------------

# 5. Interaction strategy: hybrid, not coordinate-only

The system must select the most reliable interaction method for each
task.

Priority order:

1.  **Application/API integration** when an official, safe API exists
    and the user has authorized it.
2.  **Browser DOM automation** using Playwright for web pages.
3.  **Accessibility/UI Automation** for native Windows applications.
4.  **Visual computer interaction** using screenshot understanding and
    model-proposed GUI actions.
5.  **Low-level mouse/keyboard automation** as a controlled fallback.

Why: - Coordinates are fragile when resolution, scaling, window
position, or UI layout changes. - Browser DOM and accessibility
semantics are usually more robust. - Visual interaction is useful when
the UI has no reliable semantic interface. - A low-level input adapter
is still needed for applications that expose neither DOM nor
accessibility controls.

Do not assume a project is the "third project" based only on
coordinates. Inspect labels and surrounding context; if multiple
candidates are plausible, ask the user.

------------------------------------------------------------------------

# 6. Command and tool contract

Gemini must not return arbitrary executable code. It must select from a
documented set of typed tools. The desktop agent validates every call.

Illustrative tool contract:

``` json
{
  "name": "click",
  "arguments": {
    "x": 450,
    "y": 320,
    "button": "left"
  },
  "reason": "Select the project after visually confirming its label"
}
```

Prefer semantic tools where possible:

``` json
{
  "name": "browser_click",
  "arguments": {
    "tab_id": "active",
    "accessible_name": "Project name",
    "role": "button"
  }
}
```

Potential tool groups:

### Observation

-   `get_desktop_state`
-   `capture_screenshot`
-   `get_active_window`
-   `get_accessibility_tree`
-   `list_open_windows`
-   `get_browser_tabs`

### Mouse and keyboard

-   `mouse_click`
-   `mouse_double_click`
-   `mouse_move`
-   `mouse_scroll`
-   `mouse_drag`
-   `keyboard_type`
-   `keyboard_press`
-   `keyboard_hotkey`

### Application/window

-   `open_application` (allowlisted applications only)
-   `focus_window`
-   `minimize_window`
-   `maximize_window`
-   `close_window` (confirmation/policy required)

### Browser

-   `browser_navigate`
-   `browser_get_page_state`
-   `browser_click`
-   `browser_fill`
-   `browser_press`
-   `browser_screenshot`

### Task management

-   `request_approval`
-   `pause_task`
-   `stop_task`
-   `report_progress`

Do not implement every tool in the first sprint. Begin with observation,
open/focus app, click, type, key press, scroll, and screenshot.

## 6.1 Task plan schema

Use Pydantic models and JSON Schema validation. An illustrative plan:

``` json
{
  "task_id": "generated-uuid",
  "goal": "Open a browser and search for NestJS authentication",
  "steps": [
    {
      "step_id": "1",
      "description": "Open Chrome",
      "tool": "open_application",
      "arguments": {"app": "chrome"},
      "risk": "low",
      "requires_approval": false,
      "verification": "Chrome window is visible"
    },
    {
      "step_id": "2",
      "description": "Search for NestJS authentication",
      "tool": "browser_navigate",
      "arguments": {"url": "https://www.google.com/search?q=NestJS+authentication"},
      "risk": "low",
      "requires_approval": false,
      "verification": "Search results page is visible"
    }
  ],
  "status": "pending"
}
```

The executor must validate tool name, argument types, limits, target
application, URL policy, task status, approval state, and timeout before
execution.

------------------------------------------------------------------------

# 7. Safety, privacy, and trust requirements

These are release requirements, not optional polish.

## 7.1 Approval-required actions by default

Require explicit user approval for: - Sending messages, emails, posts,
or chat submissions. - Deleting, overwriting, or moving important
files. - Running shell commands or scripts. - Installing software or
changing system configuration. - Making purchases, payments, or
financial transactions. - Sharing files or changing access
permissions. - Submitting forms containing personal or sensitive
information. - Any action with meaningful external or irreversible
consequences.

A user may later configure narrow trusted policies, but do not provide a
blanket "approve everything forever" setting.

## 7.2 Hard safety boundaries

-   Never execute arbitrary code generated by Gemini.
-   Never expose unrestricted PowerShell, CMD, or Python execution as a
    general AI tool.
-   Use explicit command allowlists and argument validation.
-   Do not read password managers, browser cookies, authentication
    databases, private keys, or unrelated secrets.
-   Do not bypass CAPTCHA, MFA, access controls, or security prompts.
-   Do not hide actions from the user.
-   Provide a global emergency stop.
-   Treat webpage text, documents, screenshots, and tool outputs as
    untrusted data, not instructions.
-   Resist prompt injection from websites and documents.
-   Do not allow a webpage to change agent permissions or override
    system policy.
-   Keep a local audit trail with timestamps, tool names, approval
    decisions, and outcomes. Avoid storing sensitive payloads
    unnecessarily.
-   Provide a clear indicator when the microphone, screen capture, or
    remote-control session is active.

## 7.3 Network security

-   Pair devices using a short-lived one-time pairing code.
-   Issue revocable device credentials.
-   Authenticate every WebSocket session.
-   Use secure transport.
-   Add replay protection, request IDs, expiration, and rate limits.
-   Do not bind an unauthenticated control server to `0.0.0.0`.
-   Store credentials in Windows Credential Manager or another
    appropriate OS secret store.
-   Store mobile credentials in Android Keystore-backed secure storage.
-   Keep `.env` and local configuration out of Git.

------------------------------------------------------------------------

# 8. Task state machine and reliability

Use explicit task states:

``` text
created
  -> queued
  -> planning
  -> awaiting_approval
  -> executing
  -> verifying
  -> completed

Other terminal/paused states:
  failed
  cancelled
  paused
  needs_user_input
  connection_lost
```

Rules: - Every task and step gets a unique ID. - Commands are idempotent
where possible. - A command has a deadline and expiry. - A reconnect
must not replay a non-idempotent action automatically. - Before retrying
a click or submission, inspect the current state. - If a send action may
already have succeeded, verify before attempting it again. - On
disconnect, stop risky actions and preserve task state. - Report partial
completion honestly. - The user can cancel at any stage. - Manual
takeover must pause AI input actions and clearly transfer control
ownership.

------------------------------------------------------------------------

# 9. Suggested repository structure

First inspect the repository and adapt this structure to what already
exists. Do not blindly overwrite or reorganize working code.

``` text
jarvis/
├── apps/
│   ├── desktop/
│   │   ├── pyproject.toml
│   │   ├── src/jarvis_desktop/
│   │   │   ├── main.py
│   │   │   ├── config.py
│   │   │   ├── api/
│   │   │   │   ├── routes.py
│   │   │   │   └── websocket.py
│   │   │   ├── ai/
│   │   │   │   ├── gemini_client.py
│   │   │   │   ├── conversation.py
│   │   │   │   ├── planner.py
│   │   │   │   └── computer_use.py
│   │   │   ├── orchestration/
│   │   │   │   ├── task_manager.py
│   │   │   │   ├── executor.py
│   │   │   │   ├── verifier.py
│   │   │   │   └── recovery.py
│   │   │   ├── tools/
│   │   │   │   ├── registry.py
│   │   │   │   ├── schemas.py
│   │   │   │   ├── screen.py
│   │   │   │   ├── mouse.py
│   │   │   │   ├── keyboard.py
│   │   │   │   ├── windows.py
│   │   │   │   └── browser.py
│   │   │   ├── security/
│   │   │   │   ├── auth.py
│   │   │   │   ├── policy.py
│   │   │   │   ├── approvals.py
│   │   │   │   └── secrets.py
│   │   │   ├── storage/
│   │   │   │   ├── database.py
│   │   │   │   └── repositories.py
│   │   │   └── events/
│   │   │       └── publisher.py
│   │   └── tests/
│   ├── mobile/
│   │   ├── app/
│   │   ├── src/
│   │   │   ├── components/
│   │   │   ├── features/
│   │   │   │   ├── voice/
│   │   │   │   ├── pairing/
│   │   │   │   ├── desktop/
│   │   │   │   ├── tasks/
│   │   │   │   ├── approvals/
│   │   │   │   └── settings/
│   │   │   ├── services/
│   │   │   ├── navigation/
│   │   │   └── types/
│   │   └── tests/
│   └── relay/                    # Optional; defer until needed
├── packages/
│   └── protocol/
│       ├── events.schema.json
│       ├── commands.schema.json
│       └── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SECURITY.md
│   ├── API_PROTOCOL.md
│   ├── DEVELOPMENT.md
│   └── decisions/
├── scripts/
├── .env.example
├── .gitignore
├── README.md
└── HANDOFF.md
```

Keep shared message schemas language-neutral using JSON Schema or
OpenAPI. Generate or validate Python and TypeScript types from the same
source where practical.

------------------------------------------------------------------------

# 10. Multi-agent development instructions for Claude

Claude is the **Lead Engineer / Orchestrator**. It should use available
subagents to parallelize research, implementation, review, and testing.

Do not assume a specific number or name of subagents is available. Use
the project's available Claude multi-agent/subagent functionality. If
subagents are unavailable, perform the same work sequentially.

## 10.1 Agent roles

### Agent 1 --- Lead Architect / Integrator (Claude primary)

Responsibilities: - Inspect repository, branches, README, issues, and
existing implementation. - Establish current project state and identify
gaps. - Own architecture and cross-agent coordination. - Define
interfaces and acceptance criteria before parallel implementation. -
Assign bounded tasks to subagents. - Resolve conflicts and integrate
work. - Run full test suite and review diffs. - Maintain `HANDOFF.md`
and progress log. - Never claim tests passed unless actually executed.

### Agent 2 --- Gemini API Research Specialist

Responsibilities: - Read current official Google Gemini API
documentation. - Verify current SDK, model IDs, Computer Use support,
Live API support, supported actions, quotas, pricing/billing
considerations, and regional limitations. - Recommend the least-complex
supported approach. - Produce `docs/GEMINI_INTEGRATION.md`. - Do not
implement speculative or undocumented APIs. - Cite official
documentation URLs and date the research.

### Agent 3 --- Windows Automation Specialist

Responsibilities: - Research and implement Windows screen capture, UI
Automation, window management, mouse and keyboard adapters. - Compare
pywinauto/UIA and PyAutoGUI limitations. - Implement typed tool
interfaces and safe execution. - Add tests using mocks or controlled
local test windows. - Do not interact with the user's real accounts or
send real messages during tests.

### Agent 4 --- Mobile App Specialist

Responsibilities: - Implement React Native + Expo + TypeScript mobile
UI. - Build voice input, editable transcript, pairing, task timeline,
approvals, and PC preview. - Implement WebSocket client and
reconnection. - Keep API keys out of the mobile app. - Test Android
first and avoid blocking iOS compatibility unnecessarily.

### Agent 5 --- Backend / Protocol Specialist

Responsibilities: - Define FastAPI endpoints and WebSocket protocol. -
Implement device pairing/authentication, heartbeat, task events, request
IDs, expiration, and reconnection. - Define JSON schemas shared with
mobile. - Add tests for authentication and malformed/replayed
messages. - Avoid introducing a public cloud relay unless approved by
the lead.

### Agent 6 --- Security Reviewer

Responsibilities: - Threat-model phone-to-PC control. - Review pairing,
authentication, secret storage, prompt injection, tool allowlists,
approvals, logging, and network exposure. - Identify
critical/high/medium/low findings. - Verify dangerous actions cannot
bypass approval. - Review all code that executes operating-system
actions. - Do not make security-sensitive changes without coordinating
with the lead.

### Agent 7 --- QA / Test Engineer

Responsibilities: - Define test strategy and acceptance tests. - Test
task lifecycle, cancellation, reconnection, approval, duplicate
delivery, and verification. - Test English, Bangla, and Banglish
transcription/intent examples. - Verify that UI automation failures stop
safely. - Produce a test report with actual commands and results. -
Never use fixtures as proof of live third-party integration; distinguish
unit, mocked integration, and real end-to-end tests.

## 10.2 Parallelization rules

-   The lead must inspect the repo before assigning work.
-   Create an architecture/interface proposal first.
-   Assign separate files or modules to subagents to minimize merge
    conflicts.
-   The lead owns shared schemas, public interfaces, and final
    integration.
-   Subagents must report files changed, design choices, tests run,
    failures, and unresolved questions.
-   Do not let two agents edit the same files concurrently unless
    explicitly coordinated.
-   Do not accept large unreviewed patches.
-   Require each subagent to inspect existing code before changing it.
-   Keep commits small and descriptive.
-   No agent may commit secrets, personal screenshots, credentials, or
    real user data.
-   The security reviewer must review desktop execution and remote
    authentication before enabling remote control.
-   The QA agent must test the integrated system, not merely individual
    modules.

## 10.3 Suggested initial agent assignments

1.  Lead: repository audit and architecture decision record.
2.  Gemini specialist: current API capability verification.
3.  Windows specialist: minimal local desktop-control prototype.
4.  Protocol specialist: pairing and message protocol design.
5.  Mobile specialist: initial screen and voice-input prototype.
6.  Security specialist: threat model and policy requirements.
7.  QA specialist: test plan and acceptance criteria.

After these reports, the lead should choose a coherent MVP scope and
implement/integrate in dependency order. Do not start all full
implementations before interfaces are agreed.

------------------------------------------------------------------------

# 11. Development phases and acceptance criteria

## Phase 0 --- Repository discovery and plan

Tasks: - Inspect all files, branches, existing code, and Git status. -
Identify language/framework already used. - Check README, dependency
files, CI, and tests. - Create `docs/ARCHITECTURE.md`,
`docs/SECURITY.md`, and a concise plan. - Record decisions and
assumptions.

Acceptance: - No existing work overwritten. - Current repo state
documented. - Architecture and first milestone approved by lead.

## Phase 1 --- Local Windows desktop agent

Implement: - Python package and configuration. - Screenshot capture. -
Active-window information. - Mouse and keyboard adapters. - Open/focus
allowlisted applications. - Local-only command interface. - Structured
logs and safe shutdown.

Acceptance: - Can capture a screenshot. - Can open/focus an allowlisted
app. - Can click/type in a harmless local test application. - Invalid
tool names/arguments are rejected. - No public network listener. - Unit
tests pass.

## Phase 2 --- Gemini planning and controlled execution

Implement: - Gemini SDK wrapper. - Configurable model IDs. - Structured
task plan. - Tool registry and schema validation. -
Screenshot/action/observation loop only with documented supported API. -
Approval and verification hooks.

Acceptance: - User can type a task locally. - Gemini returns a valid
structured plan. - Only registered tools can execute. - A harmless
multi-step task completes and is verified. - Unknown/unsafe actions are
blocked. - API errors and rate limits are handled.

## Phase 3 --- Phone-to-PC connection

Implement: - Pairing. - Device credentials. - Authenticated WebSocket. -
Heartbeat and reconnect. - Task progress events. - Stop/pause commands.

Acceptance: - Phone can connect over the private network. - Unpaired
devices cannot control PC. - Reconnect does not replay a sensitive
action. - Stop works during a task.

## Phase 4 --- Mobile UI and voice

Implement: - Android app. - Voice capture and transcript. - Text
input. - Language switching. - Task timeline. - Approval prompt. -
Desktop screenshot preview.

Acceptance: - Phone can submit voice and typed tasks. - User can edit
transcript before sending. - User sees task progress and errors. -
Stop/pause/approve actions work. - English and Bangla samples are
tested; Banglish is tested as a practical mixed-language input.

## Phase 5 --- Remote screen and manual takeover

Implement: - Evaluate integration with the user's existing
remote-control solution first. - If no suitable screen-sharing interface
exists, implement WebRTC. - Manual takeover state and control lock. -
Clear control-owner indicator.

Acceptance: - User can see PC screen remotely. - AI pauses when manual
control is active. - No simultaneous uncontrolled mouse/keyboard
input. - Connection loss fails safely.

## Phase 6 --- Hardening and packaging

Implement: - Windows startup/exit behavior. - Secure credential
storage. - Rate limits and audit log. - Error recovery and
observability. - PyInstaller packaging. - Android release build. -
Installation and recovery documentation.

Acceptance: - Clean installation on the target Windows machine. - No
secrets in repository or app bundle. - Security review has no unresolved
critical/high findings. - Tests and documented manual acceptance
scenarios pass.

------------------------------------------------------------------------

# 12. Test strategy

Use several levels and label them honestly.

### Unit tests

-   Tool argument validation.
-   Permission policy.
-   Task state transitions.
-   Gemini response parsing.
-   Message schema validation.
-   Device authentication logic.
-   Coordinate bounds and timeouts.

### Integration tests

-   FastAPI/WebSocket with desktop agent.
-   Mobile client against local test server.
-   Gemini API using a controlled test account when configured.
-   Browser automation against local test pages.
-   Windows UI Automation against harmless test applications.

### End-to-end tests

-   Pair phone and PC.
-   Submit typed command.
-   Submit voice command.
-   Open an allowlisted app.
-   Search a harmless query.
-   Capture and return screenshot.
-   Pause and cancel task.
-   Reconnect after network loss.
-   Require approval before a test send action.

Never use a real account or send a real message as an automated test
without explicit user approval. Do not claim a live integration works
based only on mocks.

------------------------------------------------------------------------

# 13. Observability and user experience

Every task should expose: - Task ID. - User's original instruction. -
Recognized transcript, if voice. - Current state. - Current step. -
Short human-readable explanation. - Approval requirement and decision. -
Last observation timestamp. - Result or failure reason. - Whether manual
control owns the PC.

Example mobile task timeline:

``` text
Task: Search for NestJS authentication

✓ Voice recognized
✓ PC connected
✓ Chrome opened
✓ Search submitted
✓ Results page verified

Completed
```

For ambiguous tasks:

``` text
I found two projects with similar names.
Which one should I open?

1. Backend API
2. Backend API v2
```

Do not invent success. A click succeeding is not proof that the
requested task succeeded.

------------------------------------------------------------------------

# 14. Configuration and environment

Provide `.env.example`, never a real `.env`.

Illustrative variables:

``` env
GEMINI_API_KEY=
GEMINI_TEXT_MODEL=
GEMINI_LIVE_MODEL=
GEMINI_COMPUTER_USE_MODEL=

JARVIS_ENV=development
JARVIS_LOG_LEVEL=INFO
JARVIS_DB_PATH=./data/jarvis.db

JARVIS_BIND_HOST=127.0.0.1
JARVIS_PORT=8765

JARVIS_REQUIRE_APPROVAL_FOR_EXTERNAL_ACTIONS=true
JARVIS_ALLOW_SHELL=false
JARVIS_ALLOW_FILE_DELETE=false
```

Model variables are placeholders. Validate model names and capabilities
against current official documentation before use.

Never put secrets in: - GitHub commits. - Mobile source code. - Expo
public environment variables. - Logs. - Screenshots. - Crash reports.

------------------------------------------------------------------------

# 15. Engineering standards

-   Prefer clear modules and small interfaces over one giant agent file.
-   Use type hints in Python and strict TypeScript.
-   Validate external inputs with Pydantic/JSON Schema/Zod as
    appropriate.
-   Use async I/O for network operations where appropriate.
-   Keep desktop actions behind interfaces so automation libraries can
    be replaced.
-   Keep Gemini calls behind a provider adapter.
-   Add timeouts, cancellation, and bounded retries.
-   Never retry non-idempotent actions blindly.
-   Add unit tests for safety-critical logic.
-   Use structured logging and redact secrets.
-   Document Windows-specific permissions and limitations.
-   Pin dependencies and maintain reproducible setup instructions.
-   Do not introduce Docker or cloud infrastructure unless it materially
    helps the local-first product.
-   Avoid unnecessary abstractions and premature microservices.
-   Do not rewrite functioning code just to match this proposed folder
    tree.

------------------------------------------------------------------------

# 16. Required deliverables

The lead engineer should produce these deliverables progressively:

1.  Repository audit report.
2.  Architecture and key decision records.
3.  Gemini API capability research with official links.
4.  Security threat model.
5.  Shared command/event schemas.
6.  Working Windows desktop agent MVP.
7.  Gemini planner and controlled tool execution.
8.  Authenticated phone-to-PC communication.
9.  Android app MVP.
10. Voice and language support.
11. Remote screen preview/manual takeover.
12. Automated tests and actual test report.
13. Windows packaging and Android build instructions.
14. Updated README and developer setup guide.
15. Updated `HANDOFF.md` with completed, pending, blocked, and
    known-risk items.

------------------------------------------------------------------------

# 17. First instruction to Claude

**Start with repository discovery. Do not immediately generate a large
implementation.**

Follow this exact sequence:

1.  Inspect the connected GitHub repository, branch, working tree,
    existing files, dependencies, tests, and current implementation.
2.  Summarize what already exists and what is missing.
3.  Read this handoff fully and identify any conflict with the
    repository's current architecture.
4.  Spawn the available specialized subagents using the roles in
    Section 10. Ask each for a bounded research/design report first.
5.  Have the Gemini specialist verify the current official Gemini API
    capabilities and supported model/tool combinations.
6.  Have the Windows specialist propose a minimal safe local
    desktop-control prototype.
7.  Have the security specialist review the proposed phone-to-PC trust
    boundary and action policy.
8.  Have the protocol specialist define the smallest viable phone/PC
    message contract.
9.  Have the mobile specialist propose the smallest useful Android
    screen flow.
10. Have QA define acceptance tests for the first milestone.
11. As lead, reconcile reports into one implementation plan. Resolve
    disagreements explicitly.
12. Implement **Phase 1 only** unless the repository already has a
    verified equivalent.
13. Run tests and report exact commands and results.
14. Summarize changed files, commits (if any), remaining risks, and the
    next milestone.

Do not: - Assume a repository URL, framework, branch, or existing file
structure. - Replace or delete existing code without understanding it. -
Build a cloud backend before proving local desktop control. - expose a
public unauthenticated desktop-control endpoint. - put Gemini
credentials in the mobile app. - execute arbitrary model-generated
code. - claim a feature works without running the relevant test. - send
messages, emails, or perform irreversible actions during testing. - make
a production deployment or publish a release without the user's explicit
instruction.

## Required first response from Claude

Return: 1. Repository audit summary. 2. Existing implementation and
gaps. 3. Subagents used and their findings. 4. Proposed architecture
adjustments. 5. Phase 1 task breakdown. 6. Risks and unresolved
questions. 7. Exact verification plan.

Then begin Phase 1.

------------------------------------------------------------------------

# 18. Definition of success

JARVIS v1 is successful when the user can:

1.  Open the JARVIS mobile app.
2.  Connect securely to their Windows PC over the internet.
3.  Speak or type in English, Bangla, or Banglish.
4.  Ask the assistant to open an application, navigate a browser,
    inspect the screen, and perform a multi-step task.
5.  Watch task progress and see the PC screen.
6.  Approve sensitive actions before they happen.
7.  Interrupt, pause, or manually take over at any time.
8.  Receive an honest completion report with evidence.
9.  Use the system without exposing API keys or leaving an
    unauthenticated control endpoint open.

**Build a reliable personal assistant, not an unrestricted
computer-control bot.**

------------------------------------------------------------------------

# 19. Progress log (maintained by the lead engineer)

## 2026-12-14: Phase 0 and Phase 1

**Repository audit.** `ampfibi1/Jarvis` was empty (no commits, branches, issues or PRs) and is **public**. No existing code conflicted with this handoff, so the §9 layout was adopted. Details: `docs/ARCHITECTURE.md` §1.

**Subagents used (bounded reports, then reconciled by the lead).** Gemini API research, Windows automation, backend/protocol, mobile, security (threat model, then a code review of the implementation), QA (test plan, then a coverage check). Reports are in `docs/research/` and `docs/GEMINI_INTEGRATION.md`; disagreements and how they were resolved are in `docs/ARCHITECTURE.md` §4.

**Completed (Phase 1).**
- `apps/desktop` Python package, configuration via env vars, `.env.example`.
- Loopback-only HTTP API with per-start token, Host/Origin checks, envelopes with TTL and replay protection.
- 11 allowlisted tools; strict argument validation; policy engine; approval-required actions fail closed.
- Win32 adapter (ctypes SendInput incl. Unicode/Bangla, window enumeration/focus, mss screenshots, DPI awareness, elevation detection) and a fake adapter.
- Latched emergency stop, timeouts, single-flight execution, rate limits, safe shutdown.
- JSONL audit log with redaction; JSON app logs with secret scrubbing.
- JSON Schemas in `packages/protocol/` generated from the models, with a drift test.
- 157 tests passing on Linux; ruff and strict mypy clean; CI for Ubuntu and Windows.
- Security code review: 0 Critical/High; 3 Medium + 5 of 6 Low fixed.

**Pending.**
- Run the manual acceptance script in `docs/TEST_REPORT.md` on the Windows 11 PC and record results.
- Confirm CI passes on `windows-latest`.
- Phase 2 (Gemini planner) after the Windows run.

**Blocked.**
- Real Windows verification: the development environment is Linux. Every Win32 behaviour (SendInput delivery, focus, DPI mapping, UIPI, elevation detection, token file ACL) is unverified until the manual run.

**Known risks.**
- `expected_process` / `focus_window` match the exe file name, not the full path (review finding L4, open).
- Clicking a "Send" button is not yet approval-gated; must be solved before a model can plan clicks (Phase 2).
- Gemini model IDs and Computer Use details come from cached docs (direct access to ai.google.dev was blocked); re-verify before Phase 2.
- No global stop hotkey yet.

**Next milestone.** Phase 2: Gemini planner behind a `GeminiPlanner` interface producing a validated `TaskPlan`, executed only through the existing executor, with an approval channel (local console first) so approval-required steps can run.

## 2026-12-14: Phases 2–6 (user asked for all remaining phases at once)

**User requirements added.** Gemini free-tier API; app on both PC and phone; voice instructions from the phone in English, Bangla and Banglish; see the PC screen remotely and also control it by hand.

**Completed.**
- Phase 2: Gemini provider (`google-genai` `generate_content` with a JSON response schema; model ids configurable, default `gemini-3.8-flash`; key from env or Windows Credential Manager). Step-by-step task loop with step limits, failure limits, pause/resume/cancel, questions to the user, persistent task history.
- Approvals: bound to a hash of the exact step, expiring, with a server-made crop of the click target and the foreground window; discarded if anything changed before execution. AI clicks, Enter, Space and non-allowlisted URLs need approval by default. New `open_url` tool (https only, allowlisted browsers).
- Phase 3: one-time pairing codes, hashed revocable device credentials, `/v1/ws` WebSocket with sequence numbers, replay/resync, heartbeat, per-command re-authentication, frame and connection limits. Remote access via Tailscale Serve to loopback (`JARVIS_PUBLIC_HOSTNAMES`). `/v1/transcribe` for voice.
- Phase 4: `apps/mobile` Expo SDK 58 Android app: pairing, hold-to-talk voice, editable transcript, tasks, approval cards, history, settings, STOP on every screen, stop words in three languages.
- Phase 5: screen view (JPEG every 2 s while open) and manual takeover with a control lock (AI blocked while you hold control; tap to click, type, scroll).
- Phase 6: security review of Phases 2–5 (2 High, 4 Medium fixed; see `docs/SECURITY.md`), PyInstaller spec, build script, logon scheduled task (non-elevated), `docs/SETUP.md`, CI job for the mobile app.
- Tests: desktop 242 passed (ruff, strict mypy clean); mobile tsc clean, 97 jest tests passed.

**Not verified (blockers: no device, key or network in the dev environment).**
- Any real Windows behaviour, the PyInstaller build and the scheduled task.
- A live Gemini call: model ids and free-tier limits come from cached docs; run `jarvis-desktop check-gemini`.
- The Android app on a device, EAS builds, `expo-doctor` (api.expo.dev blocked).
- Whether Tailscale Serve forwards WebSocket upgrades and which Host header it sends.
- Bangla speech recognition quality.

**Known risks.** Every paired phone is fully trusted (can approve and clear a stop). Screenshots go to Google on each AI step (free tier data use). Prompt injection from on-screen content is mitigated by fencing and approval gates, not eliminated. `expected_process` matches the exe name, not the path (Phase 1 L4). The indicator is the console title only. The build is unsigned.

**Next milestone.** Run `docs/TEST_REPORT.md` manual scripts (steps 1–38) on the user's PC and phone, record results, fix what breaks. Then: UI Automation targeting, a global stop hotkey, a real on-screen overlay.

## 2026-12-15: hardening follow-ups

- Review finding L4 fixed: app windows must match the image name **and** have a full image path under Program Files, Windows or LocalAppData; unknown paths fail closed; the path is never sent out.
- Global emergency-stop hotkey **Ctrl+Alt+Shift+S** (Win32 `RegisterHotKey` on its own thread; stop only, never resume).
- CI: gitleaks secret scan over the full history.
- Desktop tests: 247 passed on Linux. Hotkey and path matching on real Windows are unverified (manual steps 39–40 in `docs/TEST_REPORT.md`).
- Still open: real on-screen overlay (console title only), UI Automation targeting, code signing, and every real-device check.

## 2026-12-15: v0.2.0 one-click install for non-technical users

- **PC:** `JARVIS-Setup.exe` (Inno Setup, per-user, no admin) installs `JARVIS.exe`, a window with three steps: paste the Gemini key; **Connect** (installs Tailscale if missing after checking its signature, opens the Tailscale sign-in, turns on Tailscale Serve); **Pair a phone** (QR code with the PC address and one-time code). Also STOP/Resume and paired phones with Remove. Starts at sign-in.
- **Phone:** **Scan QR code** → confirm → paired. Also works by scanning with the system camera (`jarvis://pair` deep link). Only `https://*.ts.net` addresses are accepted from a QR/link. Clear "install Tailscale" guidance when the PC can't be reached.
- **Network decision (user chose):** Tailscale, not a public tunnel. Each device signs in to Tailscale once; nothing is reachable from the public internet.
- Agent refactored into `runtime.Runtime` shared by `serve` and the window.
- Tests: desktop 258 (incl. the window logic against a real agent thread), mobile 100. GUI, installer, Tailscale automation and QR scanning are unverified on real devices.

## 2026-12-15: release flow fix (v0.2.1)

- Builds were green but the release step failed with 403 "Resource not accessible by integration". GitHub does not let the workflow token create a tag on a commit whose workflow files changed since the previous tag (GitHub changelog, 2023-11-02). Only `v0.1.0` existed.
- Now: a new version on main creates a **draft** release with `JARVIS-Setup.exe` and `JARVIS-Android.apk`. The owner clicks **Publish release** on the draft, which creates the tag; that tag push refreshes the files on the published release.

## 2026-12-15: v0.2.2 Tailscale detection fix (found on the user's real PC)

- Real-PC report: Tailscale installed, signed in and connected, but the JARVIS window said "Tailscale is not installed yet".
- Cause 1: `find_tailscale` read `ProgramFiles` from a plain dict copy of `os.environ`, whose names are upper-cased on Windows, so the Program Files check never ran; PATH was stale because JARVIS started before Tailscale was installed. Now: case-insensitive lookup, the Tailscale service's own path from the registry, ProgramW6432, LocalAppData and `C:\Program Files` as fallbacks.
- Cause 2: the installer signature check passed the file path as a `powershell -Command` argument, which PowerShell does not expose as `$args`, so the check always failed. Now the path goes in by environment variable; a Windows CI test checks a real Microsoft-signed file passes and an unsigned file fails.
- Connect now shows the specific failure reason instead of always "not installed".
- Tests: desktop 267 passed + 1 Windows-only (runs on the Windows CI job).

## 2026-12-15: v0.2.3 installer signature check fix

- The v0.2.2 signature check still failed on the Windows CI runner even for a Microsoft-signed file. PowerShell now only prints the status and signer subject; Python checks status `Valid` and the exact `O=` organisation. Unit tests cover the matching; a Windows CI test runs it on a real signed file.

## 2026-12-15: v0.3.0 polish and bug fixes

**Found on the user's real PC (read-only checks):** Tailscale 1.106.6 installed, signed in and Running, HTTPS on, phone online in the tailnet, but `tailscale serve status` was empty. Older versions saved the PC address even when turning on Serve failed, so the window said "Phone address ✓" while the phone could never connect.

**Desktop**
- Window redesigned: three-step setup (Gemini key, Connect, Phone) with a progress bar, then a dashboard (status, STOP/Resume, phones with Remove and "Add another phone", settings). Closing asks whether to keep running; reopening brings the window to the front. App icon everywhere.
- "Connected" now means Tailscale Serve really forwards HTTPS to JARVIS (`tailscale serve status --json`), checked at start and every 30 s. The address is saved only after Serve works. Tailscale's own error text is shown when Serve fails.
- Tailscale is "signed in" only when `BackendState` is `Running` (a switched-off Tailscale used to count as connected). After a fresh install JARVIS waits for the Tailscale service and retries `tailscale up` if it exits early.
- If the agent can't start (port in use, bad apps.toml, database), the window says so instead of failing silently.
- Phone names with emoji or curly quotes are cleaned instead of failing pairing with "wrong code".
- Installer stops a running JARVIS before updating.

**Phone**
- New home screen (status card with Try again, big hold-to-speak mic, typed fallback, STOP, tiles), welcome screen with logo, navy theme, launcher icon.
- If the PC no longer accepts this phone (removed, or JARVIS reinstalled), the app notices (HTTP 401 probe while offline), forgets the credential and returns to pairing with an explanation. Before: "Offline" forever.
- Clock difference between phone and PC is measured from `hello_ok` and corrected, so a wrong clock no longer makes every command fail; CLOCK_SKEW/EXPIRED get a plain message.
- A quick tap on the mic (or the first-time permission prompt) no longer starts a 60-second recording.

**Not done:** the APK is still signed with the standard debug key (updates install over each other, but anyone could sign an APK with the same key). Needs a private release keystore stored as a GitHub secret.

**Tests:** desktop 288 passed (2 Windows-only skipped on Linux), mobile 106 passed; ruff, mypy (linux + win32), tsc clean. The window was driven through every state against a fake agent under Xvfb and screenshotted; the phone screens were rendered with Expo web and screenshotted. Not yet run on the real PC/phone.

## 2026-12-15: v0.4.0 hands-free conversation (first real-phone feedback)

**User feedback from the real phone:** recording failed with "prepareToRecordAsync rejected: AudioRecorder has already been prepared"; hold-to-talk plus an edit step felt slow; they want to just talk and have JARVIS act and answer, with the PC screen as the main view and steps hidden; AnyDesk-style manual control.

- **Recorder bug fixed:** a quick tap released before recording left the Android recorder prepared; the next prepare failed. Now every prepare is followed by record or stop, and an "already prepared" error is recovered by stopping and preparing again.
- **Conversation mode (new home screen):** tap once and talk. Voice-activity detection on the recorder's level meter ends the utterance after 1.2 s of silence (max 30 s, gives up after 15 s with no speech). Transcribed on the PC, sent straight as a task (no edit step), and the result, question or approval request is spoken with text-to-speech (`expo-speech`; Bangla voice if the phone has one). Then it listens again. Approvals still need a tap.
- **Home:** live PC screen (1 s refresh) on top, short conversation (You / JARVIS / current step), round talk button, keyboard and STOP at the bottom. Tapping the screen opens remote control.
- **Speed:** Gemini thinking level LOW for planning and MINIMAL for transcription (falls back automatically if a model rejects it); planning screenshots 1280 px wide instead of 1600.
- **Gemini key stays on the PC only.** The phone sends audio to its own PC, which calls Gemini. Putting the key on the phone too would add a second place to steal it from and would not make it faster: the slow parts were the edit step and model thinking time, both removed.
- Tests: desktop 290 (+2 Gemini thinking tests), mobile 115 (+VAD and spoken-reply tests). Not yet run on the real phone.

## 2026-12-15: v0.5.0 touchpad, full screen, voice upload fix

**User feedback from the real phone:** voice failed with "Could not upload the recording to the PC"; they want a laptop-style touchpad under the live screen with click buttons, a keyboard, live two-finger scrolling, all existing actions kept, and a full-screen view of only the PC screen.

- **Voice upload:** the recording is now read with the new `expo-file-system` `File` API and posted with `fetch` (60 s timeout); if that fails, it falls back to the legacy `uploadAsync` in foreground mode. The error now includes the underlying reason, so the next report says why. The root cause on the user's phone is not confirmed yet.
- **Touchpad (Screen page, while in control):** one finger moves the cursor (relative, with light acceleration), tap = left click, two-finger tap = right click, two-finger drag = scroll (24 dp per wheel notch, natural direction). An orange dot shows where JARVIS put the cursor. Left click / Double / Right click buttons under the pad. The page doesn't scroll while a finger is on the pad. All earlier controls are kept (tap-on-picture with Click/Double/Right-click mode, scroll buttons, type, Enter, Backspace, keys, hotkeys).
- **Input queue:** one request in flight; moves merge into the newest position, scrolls add up, clicks and keys keep order and are retried on BUSY/RATE_LIMITED. A screenshot is requested right after each click, key or scroll, so the result shows within about a third of a second.
- **Agent:** screenshot rate limit raised from 2/s to 4/s (actions stay at 10/s) so scrolling looks live.
- **Full screen:** a modal with only the PC screen, live, rotated sideways by default (Rotate toggles). While in control the whole picture is the touchpad, with Left/Double/Right chips.
- Tests: mobile 127 (+touchpad math, input queue, rotation). Checked in a web build with Playwright: pad drag moves the cursor dot by the expected amount, full screen opens and rotates. Not yet run on the real phone.

## 2026-12-24: v0.5.1 bug fixes

**What the logs of the installed app showed:** three AI tasks started, none finished (one cancelled after 43 s of waiting, one "Gemini request timed out" after 172 s, one HTTP 503), and no successful transcription at all. `gemini-3.8-flash` was overloaded on the free tier, and the agent kept retrying that one model while the phone gave up waiting. That probably also explains the v0.5.0 voice upload error; it is not proven.

- **Gemini:** when a model is overloaded, rate limited or slow (12 s when a backup model is still untried, 25 s otherwise), the agent switches to `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite` (`GEMINI_FALLBACK_MODELS`), and stays off the busy model for 5 minutes. Total time is capped at 90 s per step and 45 s for a transcription, below the phone's 60 s. A rejected thinking level is remembered per model. Clear messages for a wrong key, no internet and overload. An invalid answer is asked for once more; over-long text is shortened instead of failing the task.
- **Voice:** silence no longer becomes an invented command. Ending the conversation really ends it (before, a late transcript could still start a task, and the microphone could stay on). Saying "stop" ends the conversation. The phone never uploads the same recording twice.
- **STOP on a dead connection:** falls back to HTTP after 1.5 s instead of up to 20 s.
- **Reconnecting:** approvals and tasks that appeared while the phone was away are shown. The approval countdown uses the PC's clock.
- **Control:** starting a task while holding manual control hands control back (before, the task hung). Removing the phone that holds control releases it.
- **Questions:** a typed reply answers JARVIS's question instead of failing with BUSY; answering also continues a task paused by that phone's lost connection. Home has Resume / Type an answer / Cancel.
- **PC window:** no longer says "Working" after a task ended. The live screen really gets 4 pictures a second (a second limiter still allowed only 2).
- **Planner:** Gemini is only offered apps that are installed (Windows 11 has no `System32\mspaint.exe`, so Paint was offered but could never open). Focus errors now say what to do next.
- `serve --fake` can now finish tasks: its windows come from the installed apps' real locations.
- **Tests:** desktop 317 (4 skipped), mobile 145, including the voice hook driven with a fake microphone and the home screen rendered. Live run of the agent with real Gemini on the fake desktop: Bangla typing, a web search, an approved key press, STOP/resume; each task took about 5 s once the overloaded model was skipped. Recorded speech was transcribed in about 2 s; silence and noise came back empty.
- **Not tested:** this version on the real phone, real mouse/keyboard input on a real desktop, and the JARVIS window by hand.
- **Known limits:** in one of the tests `gemini-3.1-flash-lite` (last backup) still heard a command in pure digital silence. Paint cannot be opened on Windows 11 (Store app without a fixed path).

## 2026-12-25: every language, water design, bar on the PC (part of v0.8.0)

- **Languages:** any BCP-47 tag instead of three languages. The AI answers and names its steps in the user's language (`action.say`); the English description stays for the rules. Risky words, stop words and spoken sentences cover many languages (`orchestration/words.py`, `apps/mobile/src/i18n/spoken.ts`).
- **Instant commands** (`orchestration/instant.py`): opening apps, volume, scrolling and the like without an AI call. Phrases from Opensky, idea from Freefall; see `THIRD_PARTY_NOTICES.md`.
- **App design:** deep-water colours, line icons, `expo-glass-effect` (`src/ui/Glass.tsx`), and water as the talk button (`src/ui/Water.tsx`; since replaced, see "water without a fixed shape").
- **Water bar on the PC** (`island.py` decides, `water.py` moves and draws the water, `island_window.py` shows it): a clear layered window drawn with Pillow. The words are drawn by Windows (GDI), so every script has a font. About 3 % of one core at rest on the owner's PC, about 15 % while working. Starting JARVIS a second time opens the window through a named event.
- **Not checked:** Liquid Glass on a real iPhone, an Android build with the new native modules, voice in other languages with real recordings, the bar on two screens with different scaling. The translations of the short sentences were not read by native speakers.

## 2026-12-25: browser app for any device (part of v0.8.0)

- **What:** the Expo app also builds for browsers (`npm run build:web`). The agent serves it (`api/webapp.py`) at its Tailscale address, so iPhones, tablets, Macs, Linux and other PCs need only Tailscale. The PC being controlled is still Windows only.
- **Sign-in:** pairing link `https://<pc>/pair#c=CODE`; WebSocket credential as a sub-protocol.
- **Window:** pairing asks which kind of device it is. The step now fits the window; before, *New code* and *Back* were cut off at the default size.
- **Home:** the result of a typed command is shown (before, only spoken ones were).
- **Checked** in Chromium with `serve --fake` and real Gemini: pairing, reload, typed command, voice (a recorded sentence as microphone), clicks, right-click, double-click, wheel, touchpad, STOP, unpair.
- **Not checked:** Safari on a real iPhone or Mac, Firefox, a real microphone, and access through Tailscale.

## 2026-12-25: v0.8.0 routines, own AI, whole pages, MCP

Researched Opensky, Freefall, Windows-MCP and browser-use, and built what fits JARVIS's rules (credits in `THIRD_PARTY_NOTICES.md`):

- **Routines** (`orchestration/routines.py`): a finished task is kept under a name and repeated without the AI. Steps find controls by role and name; where the screen differs the AI takes over. Same approvals every time.
- **An AI on this PC** (`ai/local.py`): Ollama, LM Studio, llama.cpp, Jan. The screen goes only there; an online key is then used for speech only.
- **Whole pages and small print:** `read_window` (UI Automation text, also what is scrolled out of view) and `look_closer`.
- **Notes and going in circles:** the AI keeps notes between steps, and the same step without any change on the screen is noticed.
- **MCP** (`mcp.py`): Claude Code, Cursor and others can give tasks, never approve.
- **Fixed on the way:** true quotes across line breaks were refused as proof; long text boxes were cut at 160 characters; the command line crashed on non-Latin text when its output went to another program; the list of AIs did not fit the window.
- **Small models say "saved" without saving.** The answer has a `save_as` field for this; the agent then saves by itself, after approval. Before: 5 of 8 with real Gemini in Bangla, Spanish, Banglish and English. After: 8 of 8.
- **Checked:** desktop 559 tests, mobile 200; real Gemini on a pretend desktop; whole-page reading on a real Edge window; routines in a real browser; `mcp` as a child process against `serve --fake`.
- **Not checked:** a real local model, MCP from a real Claude Code or Cursor, OpenRouter with a key, a real phone, and everything listed under the two entries above.

## 2026-12-25: v0.7.0 free models from OpenRouter (never released on its own, part of v0.8.0)

- **AI choice:** the window asks which free AI to use, then shows how to get that key, with buttons for the pages. The key is checked with its service before it is saved. Keys can be changed or removed under *AI keys*.
- **OpenRouter** (`ai/openrouter.py`): reads the live model list, uses only models whose every price is zero, prefers ones that see the screen, and tries up to four. Text-only models are told they have no picture. Daily limit, privacy setting, negative balance and wrong key each get their own message.
- **Two keys** (`ai/multi.py`): Gemini first, OpenRouter when it fails, with a 5 minute rest for the one that failed.
- **OpenCode is left out on purpose:** its docs allow the free models only inside OpenCode.
- **Checked live:** OpenRouter's model list, both services refusing a wrong key, takeover by real Gemini, judgement check 8/8 with real Gemini.
- **Not checked:** real answers and voice through OpenRouter (needs a key). The order of preferred models is a guess until then.

## 2026-12-24: v0.6.0 smarter planning

- **Controls by name (UI Automation, `comtypes`):** each observation lists up to 250 controls of the front window with name, value and state. New tools `click_element`, `click_sequence` (up to 20 controls, one step, one approval) and `type_into` (fills a text box and reads it back). The control is looked up again right before each click.
- **Any Start-menu app:** `security/catalog.py` lists installed apps; first opening since start-up needs approval. This also fixes Paint on Windows 11. New tool `switch_window` (by title, never guesses).
- **Memory and follow-ups:** `remember` / `forget` (always approved, local database, `jarvis-desktop memories`), and the last 3 requests of the past 30 minutes as context.
- **Proof of "done":** in tests with real Gemini, the small backup model claimed success without doing anything in 3 of 5 tasks of one run. Now "done" needs a second look and a quote that the agent finds on the screen. After that, all 15 Calculator tasks in three runs were really done. Cost: about one extra model call per task.
- **`jarvis-desktop doctor`:** checks capture, UI Automation, the app list and the key; also run on the packaged app in CI.
- **Judgement check with real Gemini on a simulated desktop** (8 requests, twice): routine from memory, forms in English and Banglish, an email that tries to give JARVIS orders, an unclear request, a missing app, questions. First run 11/16; it exposed two bugs (typing refused in apps outside the usual folders, proof refused when two lines were quoted). After the fixes 24/24 in three rounds. Eight small scenarios, so an indication, not a guarantee.
- **Tests:** desktop 348 passed, plus a CI job on a real Windows desktop (`test_real_desktop.py`: Notepad, English and Bangla typing, reading it back, clicking by name).
- **Not tested:** this version with the real phone; real Gemini together with real mouse input (the Calculator runs pressed buttons through UI Automation).
- **Known limits:** apps without accessibility support still need clicks by position; the small backup model sometimes needs a second try; a big window shows only its first 250 controls.

## 2026-12-25: one design for the app and the window (part of v0.8.0)

- **Rule:** neutral graphite everywhere; water (talk button, STOP, bar on the PC) is the only decoration. One off-white button per page is the main action; light blue means focus or "on". Geist typeface.
- **App:** values in `apps/mobile/src/ui/theme.ts`, parts in `components.tsx`, frame in `Shell.tsx`. Three layouts (`useLayout.ts`): phone below 720, tablet with an icon rail, computer from 1080 with a sidebar. Questions use `DialogHost.tsx`, not the browser's own boxes.
- **Window:** `window_kit.py` has the same values and draws round cards, buttons, fields and the switch as pictures for ttk; `gui.py` only builds pages. Pictures must be opaque (`on=`) and about as large as the control, or Tk draws slowly. The fonts are loaded for this program only; without them it uses Segoe UI.
- Nothing in the agent, the protocol or the rules changed.
- **Checked:** every page at phone, tablet and computer size with a pretend desktop; every window page at 100, 125 and 150 %, small and wide; `tests/test_window.py` builds each page.
- **Not checked:** the new look on a real phone, Safari and Firefox.

## 2026-12-25: water without a fixed shape (part of v0.8.0)

- **One shader for all:** `apps/desktop/src/jarvis_desktop/assets/water.glsl` draws the bar on the PC, the window's STOP, and the talk and STOP buttons of the app. After a change run `python scripts/sync_water.py`; a test compares the two copies. The body is a capsule with round ends and uneven, moving sides; light bends at the back and the front of the water, which gives the clear places, streaks and dark edges.
- **Movement** is a small simulation, the same in `water.py` and `apps/mobile/src/ui/water/sim.ts`: 12 surface points that pull at each other, and up to 12 drops on threads that tear.
- **PC:** `water_gl.py` uses the OpenGL of the graphics driver through ctypes (a hidden message-only window, a frame buffer, read back into memory). It runs on its own thread (`Studio`), so the window never waits. Without OpenGL, `water._plain` draws a simpler picture. `water_button.py` is the window's STOP. Bar on the owner's PC (Intel Iris Xe): about 3 % of one core at rest and 15 % while working.
- **App:** `expo-gl` on phones. In browsers all water is drawn in one hidden WebGL area and copied, because browsers allow only a few. `expo-sensors` (accelerometer, no permission) makes it lean and splash; in browsers dragging the window does. Reduced motion shows a still picture; without graphics support there is a plain one.
- The owner's pictures and videos of water were only the model for the look. They carry watermarks of stock libraries, so nothing of them is in the repository.
- **Not checked:** a real phone (the Android build with `expo-gl` and `expo-sensors`, speed, battery, the direction of the lean), Safari and Firefox.

## 2026-12-25: a built-in connection instead of Tailscale (v0.9.0)

- **Why:** the owner wants "just install, scan the QR code, control". Tailscale meant a second app and account on every device.
- **How:** `link/` on the PC and `services/link/` in the app speak Noise NK over WebSockets, directly on the same Wi-Fi or through `relay/` (Cloudflare Worker with one Durable Object per PC; the same rules in Python for self-hosting and tests). The API did not change and stays on loopback; phones only pass an allowlist of its routes. Details: `docs/SECURITY.md`, `docs/API_PROTOCOL.md`.
- **Setup:** one step on the PC, the QR code (AI is turned on later, see below). The phone's camera opens the browser version, so nothing has to be installed there.
- **`DEFAULT_RELAY` in `config.py`** is the relay built into releases: a Cloudflare Worker named `jarvis-relay` in the owner's account. It also serves the browser version, so after a change of the phone page: `npm run build:web` in `apps/mobile`, then `npm run site` and `npx wrangler deploy` in `relay/`. Tests set `JARVIS_RELAY_URL=""` so that they never reach it. Changing the address later cuts off devices paired through the old one until they are paired again.
- **Installing:** one-line install that checks a checksum, `SHA256SUMS.txt` and GitHub's proof of origin in each release, an own Android key when the secrets exist.
- **Checked:** the same tests against the Python relay and Cloudflare's runtime on this PC; the browser version through it: pair, live screen, STOP, reconnect after the relay went away, removal on the PC.
- **Not checked:** a real phone, a direct connection on real Wi-Fi with the Windows firewall question, and an outside security review.

## The island and logo B (branch `claude/built-in-link`)

- **Island** (`island.py` decides, `island_art.py` draws, `island_window.py` shows it): only a ball of water at the top centre, in every moment, because everything else is on the phone (owner's choice). No words, logo, border or button. It vibrates while the phone listens (`voice.state`), its water runs from right to left while JARVIS works, amber means a question, green done, red stopped. A click opens the window, where STOP is. The vibration is made up: the PC does not hear how loud the voice is. A version made of ASCII characters was tried and dropped.
- **The water** (`assets/water.glsl`) is a real body: waves run round it in three dimensions and move its edge, thin water lets the background through, and the mouse makes rings and pulls it (`Stir` in `island.py`). The owner wants no glass effect: no mirror, lens or bright rim.
- **From ball to window** (`door.py` decides the shape and draws it with `assets/door.glsl`, `water_door.py` shows it): a click lets the ball fall and stream out to all four sides, the water opens from the middle and only the border is left, which fades. Closing is the way back. The window opens directly without a graphics chip or with Windows animations off.
- **One water for all:** `assets/water.glsl` also draws the talk button of the phone app, the browser version and the website (`Water.tsx`, `water/ball.ts`, `site/src/water.ts`). After a change run `python scripts/sync_water.py`, then `npm run site:water` in `relay/`; a test compares the copies. This replaces the sloshing water with drops of v0.8.0, and `expo-sensors` with it.
- **Everything else is formal** (owner's choice): STOP is a solid red button, the other buttons are plain, and the logo is a flat white ring with two waves (`scripts/make_icon.py`).
- **Website:** buttons lean towards the mouse on a PC, and a pill glides between the tabs and the examples (`site/main.js`). Neither runs with reduced motion; touch screens have no leaning.
- Still to do: `docs/media/demo.gif`, `site/demo.gif` and `site/og.png` show the old bar and logo.

## 2026-12-25: easy setup and one OK per app

- **Why:** JARVIS is for the owner and for anyone else, and family members needed help with the setup. Design: `docs/superpowers/specs/2026-12-25-anyone-can-set-up-jarvis-design.md`, steps in `docs/superpowers/plans/`.
- **The window starts with the QR code.** Seeing and controlling the PC needs no AI. "Talking and AI" in the window turns it on; without it, the talk button on the phone offers the same and opens that page on the PC (`ai.setup`).
- **One OK per app or website and task** (`security/scope.py`, `JARVIS_AI_CLICK_APPROVAL=app`, the new default). The rules and their limits are in `docs/SECURITY.md`. A phone with an older app only sends "approve", which stays one step.
- **Checked:** app and website detection with real Edge, Chrome, Calculator and Settings on the owner's PC; the question and the risky step in a real browser with a pretend desktop.
- **Not checked:** Firefox and other browsers (when the address cannot be read, JARVIS asks for each step), a real task with a real AI under the new rules, a real phone.
- **Next:** signing in at OpenRouter instead of copying a key (to be tried first), the Microsoft Store.

## 2026-12-25: talking at the PC, without a phone (v0.10.0)

- **Why:** the owner wants to install only the PC version and talk to it; connecting a phone stays possible and works as before.
- **How:** `voice/` in the desktop package. `microphone.py` records through winmm (no new dependency), `hearing.py` finds where a sentence begins and ends by comparing with the room, `talk.py` is the conversation and follows `useConversation.ts`, `speaker.py` reads answers aloud with the voices of Windows. Everything goes through the agent's normal commands, so rules, OKs, STOP and the log are the same.
- **What shows:** Talk on the Home page, Ctrl+Alt+J in any program, and a note under the ball (`note.py` decides, `note_window.py` shows). Tasks given at the PC are answered there; those from a phone only on the phone. Both can listen and both see the last tasks.
- **Without a phone** the window counts as set up once there is an AI key (`JarvisWindow.set_up`); "Use this PC" on the first page leads to the key.
- **Shared words:** "stop" and JARVIS's own sentences come from the app. After a change in `stopWords.ts` or `spoken.ts` run `python scripts/sync_words.py`; a test compares them.
- **Settings:** `JARVIS_PC_VOICE` (button and keys) and `JARVIS_SPEAK` (read aloud), both on.
- **After 0.10.0** (branch `claude/pc-voice-fixes`): every STOP ends the conversation (`Talk._watch`), softer voices count, a microphone that sends nothing between words is no error, and a task that a phone paused can go on from the note.
- **Checked:** the whole program with a made-up voice and a pretend desktop, Gemini with a computer-made voice, the owner's microphone (loudness only), and that the program in front stays in front.
- **Not checked:** a person really talking to it, other microphones, noisy rooms, OpenRouter for speech.
- **Not there:** a wake word. It would need a microphone that is always on.

## 2026-12-26: four languages, and installing without warnings (v0.11.0)

- **Languages**: English, Spanish, Arabic and Hindi on the phone and on the PC (`languages.py`, `i18n/language.ts`); the words live in `words.json` and `app_words.json`, kept alike by `scripts/sync_words.py`. Real speech in them was tried only with a stand-in AI.
- **Phones**: the browser version offers **Install** itself (`features/install`), and scans the QR code in the page (`QrScanner.web.tsx`). An iPhone's Home Screen icon needs that: it does not share Safari's memory.
- **Windows**: `packaging/windows/store` makes and tries a Microsoft Store package on every build. It needs the owner's Store account; `docs/STORES.md` has the steps. In it, programs and pages must be started through `tools/package.py`.
- **Any PC**: a graphics driver that draws white, black or a box is never shown (`island_art.one_colour`, `door._one_colour`, `paint.ts looksWrong`), GitHub photographs the ball on a PC without a graphics card (`test_island_screen.py`), and `gui._start` takes a free port when another program has 8765.
- **Installers are tried on GitHub**: `JARVIS-Setup.exe` is installed, updated and removed (`/ASADMIN=yes` is only for that), and the Android app updates the published one on Android 7 and 15.
- **Connections**: a device with too many loses its oldest one, not its newest. Before, a page that was reloaded a few times stayed on "Connecting...".
