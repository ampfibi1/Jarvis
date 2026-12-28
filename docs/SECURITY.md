# JARVIS security model

The full threat model is in `docs/research/security-specialist-report.md` (threats T1–T12, requirements R1–R12). Code reviews: Phase 1 in `docs/research/security-code-review-phase1.md`, Phases 2–5 in `docs/research/security-code-review-phases2-5.md`. This page summarises what is enforced in code today and what is still open.

## Enforced in Phase 1

| Control | Where | Test |
|---|---|---|
| Binds only to a literal loopback IP; `0.0.0.0`, `::`, LAN addresses and hostnames refuse to start. Phones come through the encrypted connection described below | `config.py::validate_bind_host` | `test_config.py`, `test_process.py::test_serve_refuses_unsafe_startups` |
| Bearer token, 256-bit, regenerated every start, constant-time compare, never logged, deleted on shutdown; no cookies or query tokens | `security/auth.py`, `api/app.py` | `test_api.py`, `test_process.py` |
| DNS-rebinding defence: Host must be `127.0.0.1`/`localhost`/`[::1]` on our port (else 421) | `api/app.py` | `test_wrong_host_header_rejected` |
| Browser/CSRF defence: any `Origin` header refused, no CORS, JSON content type required | `api/app.py` | `test_browser_origin_rejected`, `test_commands_require_json_content_type` |
| Failed auth: 250 ms delay, audited, rate-limited, not stored in the event buffer | `api/app.py` | `test_auth_failures_are_rate_limited`, `test_preauth_errors_not_kept_and_auth_failures_audited` |
| Envelope: strict schema, 64 KiB cap, TTL ≤60 s, ±30 s skew, replayed ids rejected, pre-boot requests rejected | `api/app.py`, `security/replay.py` | `test_expired_future_and_replayed`, `test_replayed_request_reaches_adapter_once` |
| Only registered tools; strict typed args, extra fields rejected; errors never echo values | `tools/schemas.py`, `orchestration/executor.py` | `test_schemas_policy.py`, `test_api.py` |
| Policy from tool + args only; caller "risk" hints rejected; failures deny | `security/policy.py` | `test_policy_table`, `test_caller_risk_hints_are_ignored` |
| Approval-required actions fail closed unless a bound approval exists | `executor.py` | `test_approval_required_actions_do_not_execute` |
| The AI: only allowlisted hotkeys, never the Windows key. With full access it gets sound keys, other shortcuts and Win + M, D, E, Tab, Home and the arrows, but still not Win+R, Win+X, Win+L, the Start menu or Task Manager. A person who has control may use all keys | `tools/keys.py`, `policy.py` | `test_denied_hotkeys` |
| App launch: allowlist id → absolute exe under fixed roots; no PATH, no shell, no args; shells/script hosts/Temp refused; junction escape refused | `security/apps.py`, `win32.py::launch` | `test_apps.py` |
| Coordinates inside virtual screen and on a real monitor | `tools/registry.py` | `test_coordinates_out_of_bounds`, `test_edge_coordinates` |
| Input refused when foreground is missing, not the `expected_process`, elevated, or of unknown elevation | `tools/registry.py` | `test_input_refused_without_foreground_window`, `test_elevated_or_unknown_target_refused`, `test_expected_process_mismatch` |
| Agent refuses to run as Administrator | `main.py` | Windows only, manual |
| Window matching uses image name **and** full image path under Program Files / Windows / LocalAppData; the path is never sent to clients or the model | `security/apps.py::is_trusted_image`, `tools/registry.py` | `test_same_named_exe_outside_trusted_roots_is_not_the_app`, `test_unknown_image_path_fails_closed`, `test_trusted_image_paths` |
| Global stop hotkey **Ctrl+Alt+Shift+S** latches the emergency stop from any app; it can only stop, never resume | `tools/win32.py::StopHotkey`, `api/app.py::stop_from_thread` | `test_stop_from_another_thread_cancels_task`; hotkey itself Windows only, manual |
| Latched emergency stop, checked between input chunks; releases modifiers; timeouts trip it; resume refused while an aborted worker is alive | `killswitch.py`, `executor.py`, adapters | `test_emergency_stop_blocks_until_resume`, `test_stop_mid_action_aborts`, `test_tool_timeout_latches_stop`, `test_resume_refused_while_timed_out_worker_alive` |
| Audit log: JSONL, rotated; only allowlisted arg keys verbatim, typed text as length, unvalidated args as key names only; titles truncated; no screenshots | `storage/audit.py` | `test_audit_log_has_no_sensitive_payload`, `test_unvalidated_args_never_audited` |
| Screenshots in memory only (the agent never writes them), not kept in the event buffer | `registry.py`, `api/app.py` | `test_event_ring_buffer_drops_screenshots` |
| App logs: JSON lines, token and `Bearer …` scrubbed from the whole line; uvicorn access log off | `logging_setup.py` | `test_log_redaction`, `test_json_formatter_scrubs_extra_fields` |
| Rate limits: 10 actions/s, 4 screenshots/s, 5000 typed chars/min; one action at a time | `executor.py` | `test_token_bucket` (unit) |
| No secrets in repo: `.gitignore` covers `.env`, tokens, data, logs, screenshots | `.gitignore` | Manual review |

## Added in Phases 2–6 (AI planner, phone, remote screen)

| Control | Where | Test |
|---|---|---|
| AI keys only on the PC: env var or Windows Credential Manager (`keyring`); never sent to the phone, logged or stored in the DB | `security/secrets.py`, `ai/` | `test_gemini.py`, `test_openrouter.py`, `test_paid_ai.py` |
| Paid services are asked only with a key the user added on their page. The key of another service goes only to the https address it was saved with | `controller.py::save_other_ai`, `config.py::validate_other_ai_url` | `test_another_service`, `test_the_key_only_goes_to_an_encrypted_address` |
| OpenRouter: only models listed as free, with every price at zero, are asked, so a key with credit on it is not charged | `ai/openrouter.py::free_models`, `config.py::_free_models` | `test_only_usable_free_models_are_listed_best_first`, `test_paid_models_can_never_be_configured` |
| The model never runs commands: it returns one structured decision (JSON schema) naming a registered tool; args are re-validated, policy-checked and executed by the same executor as manual calls | `ai/models.py`, `orchestration/tasks.py` | `test_tasks.py` |
| Untrusted text (window titles, tool results, history) is fenced, with `<`, `>`, `&` escaped so it cannot close the fence | `ai/prompts.py` | `test_window_title_cannot_close_the_fence`, `test_untrusted_screen_text_is_fenced_as_data` |
| AI-only extra approval (tasks from other AI programs, and all tasks with **Ask before every click**): buttons with a risky name (send, delete, pay, allow, download… in many languages) or no name, clicks by position, Enter, Space, Delete, single typed characters, and `open_url` to hosts not on `JARVIS_AI_URL_ALLOWLIST`; decided from tool + args + the program's own names. The model's words can only add a question, never remove one | `orchestration/tasks.py::_ai_extra_approval` | `test_tasks.py` |
| One OK per app or website (tasks from other AI programs): every other click and key needs it once per task. The app is its program file, a website is scheme + host + port as the browser itself reports it (not the address bar, not the page). It is looked up again right before each click and key, also inside one step. It ends with the task, when somebody takes control, on STOP, and when the phone that gave it is lost. Never offered for Windows settings and security, the Store, installers, terminals, File Explorer, the registry, JARVIS's own window and page (there the AI could answer its own questions), browser pages without a web address, or a program Windows does not identify: there JARVIS asks for each step | `security/scope.py`, `tasks.py`, `tools/registry.py::_check_input_target` | `test_scope.py`, `test_one_ok.py` |
| Approvals bound to `step_hash` (task, step, tool, args), expire (120 s → reject), single use; card shows a server-made crop and the foreground window; thrown away if the task paused, control changed or the foreground window changed before execution | `orchestration/approvals.py`, `tasks.py` | `test_stale_approval_is_not_executed` |
| Approval refused while a human holds control | `api/app.py` | `test_remote.py` / `test_tasks.py` |
| Control lock: while a human has control, AI input/launch/URL tools fail `CONTROL_HELD_BY_HUMAN`; phone input without control fails `NOT_IN_CONTROL` | `orchestration/executor.py` | `test_tasks.py` |
| Starting a task from the phone that holds control hands control back, only once the task is accepted; from any other client it fails `CONTROL_HELD_BY_HUMAN`, unless that phone was connected and is gone. Removing the phone that holds control releases it | `api/app.py` | `test_remote.py` |
| Clicks by control name: the agent re-reads the window and clicks only if the same window is in front and the same, enabled control is still there; look-alikes must also be in the same place. Risk is judged on the program's own control name, not only on what the model wrote; a sequence shows every name in one approval | `tools/registry.py::_find_again`, `orchestration/tasks.py::_ai_extra_approval` | `test_smarter.py`, `test_real_desktop.py` |
| `expected_process`: for built-in apps the program must also be in a trusted folder, so a same-named exe in Downloads is refused; for other apps, which may be installed anywhere, the name is compared | `tools/registry.py::_check_input_target` | `test_apps_installed_anywhere_can_be_typed_into_but_not_impostors` |
| Start-menu apps: the model picks from a list made by the agent and never sees the launch id; terminals, script hosts, installers and non-programs are left out by name and by target; the first opening since start-up needs approval | `security/catalog.py` | `test_catalog_leaves_out_terminals_and_non_programs`, `test_start_menu_app_needs_approval_once` |
| **What a person says is done at once**: a task that is spoken, or comes from a paired phone, runs without any question, also when it sends, pays or deletes something: the instruction is the permission. Refused, not asked: clicks and keys in JARVIS's own window and page, so the AI cannot change its switches, and in terminals (unless **Full access** is on). Still asked: keeping a fact or a routine if the person did not say so. If another AI program answers a question of the task, its steps need an OK again. What is always blocked stays blocked (no terminals, no Administrator windows, denied tools and keys), and STOP, the limits and the log stay. Tasks from other AI programs keep all questions. **Weaker by design:** the AI is told to send, pay or delete only what the task asks for, but nothing stops it if it misunderstands, or if text on the screen misleads it. **Ask before every click** in the JARVIS window brings every question back | `security/spoken.py`, `tasks.py::_execute_step` | `test_spoken.py` |
| Memory: a fact that the user did not ask to keep needs approval, so screen text cannot plant one; stored in the local database, given to Gemini as fenced data, never in the audit log; readable and deletable only on the PC | `storage/memory.py`, `security/policy.py` | `test_smarter.py` |
| Routines: saving one by asking always needs approval, so screen text cannot plant one. Every replayed step passes the same validation, policy, window check and approvals as the first time. Controls are found again by role and name, never by position. Passwords are never stored: there the AI takes over. **Other typed text is stored** in the local database, readable by anyone who uses this Windows account | `orchestration/routines.py`, `storage/routines.py` | `test_routines.py` |
| Reading a whole window (`read_window`) and the close-up leave out password fields and follow `JARVIS_PLANNER_SEND_SCREENSHOT=false` | `tools/registry.py`, `tools/uia.py` | `test_routines.py` |
| An AI on this PC: when set, the screen and its text go only to that address and never to an online service, also when it fails; an online key is then used only for speech. If the address is another computer, plain `http` is not encrypted | `ai/local.py` | `test_local_ai.py` |
| MCP: another AI program can give tasks, answer questions, cancel and stop. It cannot call single tools, approve, resume or change settings. It runs as the Windows user with the local token; what it reads back goes to its own AI service | `mcp.py` | `test_mcp.py` |
| "Done" is checked: text quoted as proof must really be on the screen or in a step result, otherwise the task goes on or ends as not confirmed. It catches false claims; it does not prove that a result is right | `orchestration/tasks.py::_proof_problem` | `test_smarter.py` |
| Text of the front window (never password fields) goes to the AI together with the screenshot: to Gemini, or to OpenRouter and the company behind the free model (which may store it and train on it). A paid service whose key the user added gets the same. With several keys any of them may receive it; `JARVIS_PLANNER_SEND_SCREENSHOT=false` turns off both | `tools/uia.py`, `orchestration/tasks.py` | `test_screen_text_is_not_sent_when_screenshots_are_off` |
| A task paused by a lost connection continues only when the phone that started it resumes it or answers its question | `orchestration/tasks.py` | `test_tasks.py` |
| Step limit (25), 3 consecutive failures or a repeated failing action stop the task; tasks left running at restart are marked failed | `tasks.py` | `test_tasks.py` |
| Pairing: started only with the local token; 8-char code, 120 s, single use, 5 attempts, 5/min limit; device secret 256-bit, stored as SHA-256; revocable; phone keeps it in Android Keystore (SecureStore) | `security/devices.py`, `api/app.py`, mobile `credentials.ts` | `test_remote.py` |
| Browser app: only files built into the program are open without sign-in, matched by exact name; they hold no data. A strict Content-Security-Policy allows scripts only from the PC itself and connections only to it and to Google Gemini and OpenRouter (for a key kept on the phone), and no other site may frame the page. **Weaker than the phone app:** the device secret is in the browser's site storage, not in a hardware-backed store, so whoever can use that browser profile can use it until it is removed on the PC | `api/webapp.py`, mobile `*.web.ts` | `test_webapp.py` |
| Browser sign-in on the WebSocket: the credential is offered as a sub-protocol (a request header) because browsers cannot set `Authorization`; never in the address, never sent back; same Host, Origin and revocation checks as other clients | `api/app.py::ws_credential` | `test_webapp.py` |
| Remote Host allowed only if listed in `JARVIS_PUBLIC_HOSTNAMES` (lowercased); Origin allowed only if it is one of our own https origins | `api/app.py::check_transport` | `test_remote.py` |
| WebSocket: `hello` within 10 s, credential re-checked on every command, 64 KiB frame cap (`ws_max_size`), max 5 connections per device (a new one replaces the oldest), revocation closes sockets with 1008 even when the queue is backlogged | `api/app.py`, `main.py` | `test_remote.py`, `test_process.py` |
| Event replay buffer holds only broadcast events, redacted (typed text and screenshots removed) | `api/app.py::_redact_for_buffer` | `test_api.py`, `test_remote.py` |
| Transcription: audio MIME allowlist, 4 MB cap, rate limited; audio is not stored | `api/app.py` | `test_remote.py` |
| **Short commands heard on the PC** (since 0.17): what the listener understands is not sent anywhere, and the log keeps only how long it took. Its file (41 MB) is fetched once from alphacephei.com over HTTPS, without redirects, and only used if its size and SHA-256 are the ones built into JARVIS; strange names and too large contents are refused. It can only start what a person could open by name; everything else is unknown to it | `voice/listener_file.py`, `voice/listener.py`, `orchestration/simple.py` | `test_listener.py`, `test_pc_listener.py`, `test_real_listener.py` |
| Silence is not a command: the model must first say whether the recording holds speech; "no speech" always becomes empty text. A small fallback model can still get this wrong, and a transcript runs as a task with the same policy and approvals | `ai/models.py`, `ai/gemini.py` | `test_gemini.py` |
| Instant commands (no AI) are ordinary tasks: same allowlist, policy, approvals and audit log, with the actor `instant` | `orchestration/instant.py`, `orchestration/tasks.py::_run_instant` | `test_languages.py` |
| The water ball only opens the window and can never approve anything, because the AI can use the mouse. It is left out of screenshots and steps aside when JARVIS uses the mouse at that place | `island.py`, `island_window.py` | `test_island.py` (what it shows); the window by hand |
| The PC's microphone is opened only after the user presses Talk or Ctrl+Alt+J, and closed while JARVIS thinks, works or speaks, when the conversation ends, on every STOP, and after 15 s without speech. Only what is clearly louder than the room is sent to the AI service, as from the phone; nothing is stored | `voice/talk.py`, `voice/hearing.py`, `voice/microphone.py` |
| At the PC an OK is a click on the note below the ball, never a word (a microphone also hears a television or a call). The AI cannot give it: its task stands still while it waits, the note is not in its picture, and whatever moves the mouse for JARVIS hides the note first. The buttons work only 0.6 s after the note appears, so a click that was already on its way does not count | `note.py`, `note_window.py::let_through` |
| The note never takes the keyboard focus, so the window an OK was given for stays in front | `note_window.py` |
| `open_website`: only a name from the built-in list of well-known sites; the address is JARVIS's own, never the AI's. Words to search for are put, encoded, into the site's own search address; they are never in the log, but the AI could write other text there, which that site then sees. Opens in the default browser, or in the site's own program if it is installed | `orchestration/sites.py`, `tools/schemas.py` | `test_instant.py` |
| Names for apps: once a key is connected, the AI gets the numbered names of the installed apps (no paths, no launch ids) and answers with what people call them. An answer can only add a name to an app that JARVIS found itself, never take one from another app. With the user's own AI (Ollama), the list stays on the PC | `orchestration/app_names.py`, `orchestration/instant.py` | `test_app_names.py` |
| `open_url`: https only, hostname required, no userinfo, whitespace or control chars; app must be marked `accepts_url`; argv launch, no shell | `tools/schemas.py`, `security/apps.py` | `test_schemas_policy.py` |
| Deep JSON nesting and unexpected errors return a typed error instead of crashing the socket | `api/app.py` | `test_remote.py` |
| **Full access** (off at first; switched on only in the JARVIS window, after a warning): the AI's steps need no OK, also for tasks from a phone and from other AI programs over MCP. What stays: the denied tools and keys, no terminals, no Administrator windows, nothing while a person has control, the limits, STOP, and the audit log (`approved_by:full_access`). In JARVIS's own window or page it still asks, so it cannot change its own settings. **Weaker by design:** text on the screen that misleads the AI is no longer stopped by an OK | `orchestration/tasks.py`, `security/policy.py` | `test_full_access.py` |
| **Handover**: one paired phone, chosen in the JARVIS window, alone may give tasks, talk, see the screen and take control; all others get `HANDED_OVER`, the PC's own microphone stays closed. STOP works from everywhere, and the PC can always resume, answer an approval and take it back. Removing that phone ends it | `api/app.py::refuse_others`, `controller.py` | `test_handover.py` |
| **An AI key on the phone** (optional, for answers without the PC): in the Android Keystore or iOS Keychain; in a browser in its site storage, which is weaker. It is sent only to the service it belongs to, and never to the PC or the relay. It answers questions; work on the PC still goes through the PC's own rules | mobile `features/ai/phoneAi.ts` | `phoneAi.test.ts` |
| On-screen indicator: the agent console title shows when the AI is acting | `tasks.py`, adapters | fake adapter only |
| JARVIS window: talks to the agent only via the loopback API with the per-start token; single instance; closing it shuts the agent down safely | `gui.py`, `controller.py`, `runtime.py` | `test_controller.py` (agent in a thread); window itself Windows only, manual |
| Pairing QR / `jarvis://pair` link holds only the PC address and the one-time code (no secrets); the phone accepts only `https://*.ts.net` addresses from it and always asks for a tap to confirm | `controller.py::pairing_link`, mobile `pairLink.ts` | `test_pairing_link_round_trip`, `__tests__/pairLink.test.ts` |
| Installer is per-user (no admin), autostart via the user's Run key, uninstall removes it | `packaging/windows/jarvis.iss` | built in CI; install not run |
| Packaged agent runs at logon non-elevated (scheduled task, RunLevel Limited), never as a service or admin | `scripts/windows/install-startup.ps1` | Not run (Windows only) |

## The connection between phone and PC

Since 0.9.0 JARVIS brings its own connection. There is no VPN app, no account and no open port in the router.

**How it works.** The PC makes a key pair once and keeps the private key in its data folder (`link.json`). The QR code holds the public key and a one-time pairing code. Phone and PC then speak the [Noise protocol](https://noiseprotocol.org/noise.html) (`Noise_NK_25519_ChaChaPoly_SHA256`, the family WireGuard and WhatsApp use): each connection has fresh keys, and only the PC with that key can answer. The one-time code, the device's own key and every picture, word and click travel inside.

- On the same Wi-Fi, if the PC allows it, the app connects directly.
- Otherwise both sides connect **out** to a relay, which passes the sealed messages on.

| Who | Can | Cannot |
|---|---|---|
| The relay, or somebody who took it over | See the IP addresses, when a phone is connected and how much is sent; cut the connection | Read or change anything, pretend to be the PC or the phone, repeat an old message |
| Somebody in the same Wi-Fi or on the way | The same | The same |
| A stranger who finds the PC's room at the relay | Open a sealed connection that is refused without a paired device's key | See the screen, start anything, learn the PC's name |
| Somebody who photographs the QR code | Pair a device within 2 minutes, **if they are first**. The PC then shows the new device, and your own scan fails | Use it later, or after it was used |

**The browser version trusts the relay's owner more than the app does.** The page itself comes from the relay's address, like any website. Whoever controls that address could serve a changed page. The Android app contains its own code and has no such weakness. If this matters to you, use the app, or [run your own relay](../relay/README.md).

| Control | Where | Test |
|---|---|---|
| The encryption follows the official test vector, on the PC and in the app | `link/noise.py`, `services/link/noise.ts` | `test_official_noise_vector`, `link.test.ts` |
| A wrong key, a changed, cut or repeated message ends the connection | same | `test_wrong_key_changed_and_repeated_messages_are_refused` |
| Encryption gives no rights: every request still needs a paired device's credential, which can be removed at any time | `link/channel.py`, `api/app.py` | `test_connecting_gives_no_rights`, `test_pair_then_control` |
| Phones reach only the routes meant for them. Pairing codes, the device list and memories stay on the PC | `link/channel.py` | `test_only_the_phones_part_of_the_api` |
| Limits on message size, waiting time and number of phones | `link/channel.py`, `link/relay.py`, `relay/src/index.ts` | `test_a_message_has_a_limit`, `test_relay_limits_phones` |
| A room at the relay belongs to whoever knows the secret it is named after; nobody can take over the PC's place | `link/relay.py`, `relay/src/index.ts` | `test_relay_rooms` |
| The app connects directly only to addresses of home networks | `services/link/target.ts` | `link.test.ts` |
| The relay keeps no request logs and stores no messages | `relay/wrangler.jsonc` | by reading the code |

**A removed device** can do nothing on the PC any more, but it still knows where the PC is and could occupy its connections, so that your phone does not get through. If that happens, close JARVIS, delete `link.json` in `%LOCALAPPDATA%\Jarvis` and start it again: the PC gets a new key and a new place at the relay, and you pair your own devices again.

Open: the connection has had no outside review.

## Updates

An update replaces the program that controls the PC, so nobody else may be able to send one.

- **PC.** JARVIS looks at this project's releases on GitHub, over HTTPS and at GitHub's own addresses only, and compares the installer with the release's `SHA256SUMS.txt`. The checksum finds a damaged download. It does not protect against somebody who can publish releases of this project: that person could change both.
- **Android, small updates.** The app takes only what is signed with the project's update key; its public half is built into the app. The key is not at GitHub and not at Cloudflare, so somebody who controls the server can hold updates back, but cannot change the app. Every build on GitHub tries a forged update on a real Android (`scripts/android/try_update.py`).
- **Android, new versions.** The button opens this project's releases page address in the browser, whatever the server answers. Android itself refuses an app that is signed with another key.

## Code review findings and status

Phase 1, from `docs/research/security-code-review-phase1.md` (no Critical/High):

| Finding | Status |
|---|---|
| M1 stop/resume could let a timed-out worker keep typing | **Fixed**: worker tracking, BUSY on overlap, resume refused while a worker is alive. |
| M2 raw args audited before validation | **Fixed**: validated args only, allowlisted keys verbatim. |
| M3 guards skipped when no foreground window | **Fixed**: FOCUS_MISMATCH. |
| L1 auth backoff ineffective | **Fixed**: per-failure delay plus limiter. |
| L2 unauthenticated requests could flush the event buffer | **Fixed**: pre-auth errors not recorded. |
| L3 421 for bad Host, JSON content type | **Fixed.** |
| L4 allowlist too broad | **Fixed**: shells/script hosts and Temp/WindowsApps refused; `expected_process`, `focus_window` and `open_application` also require the window's full image path to be under a trusted root (unknown path fails closed). |
| L5 redaction only on message | **Fixed**: whole line scrubbed. |
| L6 `/v1/resume` without envelope | **Fixed**: removed; resume needs a fresh envelope. |

Phases 2–5, from `docs/research/security-code-review-phases2-5.md` (no Critical):

| Finding | Status |
|---|---|
| H1 AI could click Send, press Space or open an exfiltration URL without approval | **Fixed** with a question before every click. Since 0.9 one OK covers the harmless clicks in one app or website for one task; risky names, unnamed buttons, clicks by position and Space/Enter still need approval each time, `open_url` needs approval unless host is allowlisted; decided by origin, not model text. Since 0.17 spoken tasks and tasks from a paired phone ask nothing (`security/spoken.py`). |
| H2 approved action could run stale after pause/takeover | **Fixed**: approval discarded if the task waited or the foreground window changed; approval refused while a human holds control. |
| M1 prompt fence could be closed by a window title | **Fixed**: `<`, `>`, `&` escaped; history fenced too. |
| M2 approval text written by the model | **Fixed**: cards show a server-made crop around the click and the foreground window. |
| M3 revoked/slow client kept receiving events | **Fixed**: backlog drained, close marker always delivered, socket closed. |
| M4 replay buffer held secrets, shared by all devices | **Fixed**: only broadcast events, redacted. |
| L1 deep JSON / SDK errors → 500 or dropped socket | **Fixed.** |
| L2 no WS frame or connection limits | **Fixed**: 64 KiB frames, a limit of connections per device. |
| L3 anyone on the tailnet can burn a pairing code (DoS only) | **Accepted**: start a new code; brute force is not feasible. |
| L4 mixed-case hostnames rejected; any paired device can resume after stop or approve | **Fixed** (lowercased). **Accepted and documented**: every paired phone is fully trusted; revoke lost phones. |

## Known risks / not yet verified

- **Nothing here has run on real Windows.** Struct layouts are unit-tested; SendInput delivery, focus workarounds, DPI mapping, UIPI behaviour and elevation detection need the manual acceptance run in `docs/TEST_REPORT.md`.
- Token file protection on Windows relies on `%LOCALAPPDATA%` being user-only by default (unverified; check with `icacls`).
- Any process running as the same Windows user can read the token file and drive the agent. Malware already running as the user is out of scope (it could drive the desktop directly).
- **OpenRouter has not run with a real key yet.** Its public model list and its refusal of a wrong key were checked live; answers and voice only against a stand-in.
- **Claude, OpenAI, Grok and other paid services have not run with a real key yet**, only against stand-ins built from their documentation.
- **An AI on this PC has not run with a real model yet**, only against a stand-in server.
- **This version has not run on a real Android phone.** Check the AI keys and models with `jarvis-desktop check-ai`.
- Every paired phone is fully trusted: it can approve steps, take control and clear an emergency stop. A stolen unlocked phone is a full remote control; remove it in the JARVIS window or with `jarvis-desktop devices revoke`.
- Prompt injection: a web page or document the AI is looking at can try to steer it. Mitigations are the fence, the approval gates and the allowlists; with `JARVIS_AI_CLICK_APPROVAL=risky` the click gate is weaker.
- One OK per app trusts the names of buttons. A program or website that calls a button "Next" although it sends something is not noticed, and neither are a program's own keyboard shortcuts in longer typed text. On a website you do not trust, choose **Only this step**, or turn on **Ask before every click** in the JARVIS window.
- Screenshots go to Google on every AI step (free tier data may be used to improve products). Do not run AI tasks with sensitive content on screen, or set `JARVIS_PLANNER_SEND_SCREENSHOT=false`.
- The packaged `.exe` has no code-signing certificate. Releases since 0.9.0 come with checksums and GitHub's proof of origin (`gh attestation verify`).
- The stop hotkey is not registered if another app already owns Ctrl+Alt+Shift+S (a warning is logged); stop then works via the phone, `jarvis-desktop stop` or Ctrl+C.
- LocalAppData is a trusted root (per-user Chrome lives there) but is writable by the user, so a same-named exe placed under it would still match.
- Closing the console window with X (instead of Ctrl+C) may skip cleanup; the token is rotated at next start anyway.

## Remote-control gate (from Phase 1), status

| Requirement | Status |
|---|---|
| One-time pairing, revocable hashed per-device credentials, Keystore on phone | Done |
| Encrypted transport, never `0.0.0.0` | Done: end-to-end encrypted by JARVIS itself (below). The API stays on loopback; only the encrypted listener for the home network, when switched on, uses `0.0.0.0` |
| Approvals bound to an argument hash | Done |
| Remote and local stop tested | Done (fake adapter) |
| Prompt-injection tests | Done (fence and approval-gate tests) |
| On-screen "AI is controlling" indicator | Console title only; a proper overlay is still open |
| Secret scanning in CI | Done (gitleaks over full history) |
| No open Critical/High findings | Done |
