# Mobile App Specialist report (design input only; no Phase 1 mobile code)

> Point-in-time specialist report written on 2026-12-14 during Phase 0/1. Where it disagrees with `docs/ARCHITECTURE.md` (section "Reconciled decisions"), the architecture doc wins.

## 1. Smallest useful Android flow (Expo Router, 5 screens)
1. **Pair**: scan the QR shown by the desktop (`expo-camera` barcode scanning), or type the host and a 6-8 digit one-time code. The QR holds `{host, port, pair_code, expires_at, protocol_version}`. Store the returned `device_id` and `device_token` in `expo-secure-store`.
2. **Home**: PC online/offline badge and who has control (`ai|human|none`). There is a text box and a mic button: hold to record, release to upload. The returned transcript goes into the same box so the user can edit it before pressing Send. A language chip offers `auto|en|bn`.
3. **Task timeline** (`/task/[id]`): a list of plan steps and their states. An approval card offers Approve and Reject and shows a countdown to expiry. A **Stop** button is always visible, and Pause/Resume sit next to it.
4. **Screenshot preview**: the latest frame for a task, with a manual "refresh" button. Pinch-zoom uses `expo-image`.
5. **Settings**: paired PC, re-pair or revoke, language default, Wi-Fi-only screenshots, app and protocol version.

## 2. Stack (versions checked on registry.npmjs.org `/latest`, 2026-12-14)
| Package | Version | Notes |
|---|---|---|
| expo (SDK 58) | 58.1.3 | bundles react-native **0.88.2** and react 19.3.0 (from `bundledNativeModules.json`). npm `react-native@latest` is 0.89.0, but use the version Expo pins |
| expo-router | 58.1.0 | |
| expo-secure-store | 58.0.4 | Keystore-backed on Android (unverified for this version, but long-standing behaviour) |
| expo-audio | 58.0.12 | recording. `expo-av` (16.0.8) is no longer in SDK 58's bundled modules, so do not use it |
| expo-camera | 58.0.15 | QR scan |
| expo-image | 58.0.19 | |
| expo-dev-client | 58.0.23 | |
| expo-build-properties | 58.0.12 | Android manifest/network config |
| expo-speech-recognition (jamsch) | 58.2.0 | only if we add on-device STT later |

WebSocket: use the built-in React Native `WebSocket`. No extra library is needed. Write our own reconnect with backoff.

**Expo Go vs dev build:** the camera, audio and secure-store modules work in Expo Go. Expo Go only runs the latest SDK, and it cannot apply our network-security config or third-party native modules. **Recommendation: use a dev build (`expo-dev-client`) from day one.** Build it with EAS Build or local `npx expo run:android`. The developer has no Mac, which is fine for Android.

## 3. Voice: recommendation
- **Option A, on-device `SpeechRecognizer` (bn-BD).** It depends on the Google app and installed language packs on the device. Offline Bangla support varies by device and is unverified. Mixed Banglish/English is likely poor. It also needs a native module, so a dev build is required.
- **Option B (recommended): record on the phone, then transcribe on the PC.** Record mono AAC/m4a at 16 kHz and about 32 kbps; 30 s comes to roughly 120 KB. Upload to the PC agent, which calls Gemini and returns `{transcript, detected_lang}`. The user edits the transcript, then submits it. This keeps the Gemini key off the phone (spec 4.1/7.3). It gives one transcription path for en, bn and Banglish, and it is testable on the PC.
- **Costs of Option B:** an extra round-trip of about 1-3 s, and nothing works while the PC is offline. Cap recordings at 60 s or 1 MB. Option A can be added later as an offline fallback.

## 4. What mobile needs from the desktop protocol (please reserve these now)
- **Envelope:** `{v, type, id (uuid), ts, task_id?, seq?}`. Requests carry a `client_request_id` (idempotency key) and `expires_at`. The server rejects duplicates and expired requests.
- **Auth:** the first WS frame is `hello {device_id, token, app_version, protocol_version}`, answered by `hello_ok {session_id, server_seq, agent_status}`. Prefer the first frame over a query-string token, which can leak into logs.
- **Client to PC:** `command.submit {text, lang, source: voice|text, original_transcript?}`, `task.stop|pause|resume {task_id}`, `approval.respond {approval_id, decision, step_hash}`, `screenshot.request {task_id?}`, `ping`.
- **PC to client:**
  - `agent.status {online, busy, control_owner}`
  - `task.created`
  - `task.plan {steps[]}`
  - `task.step {step_id, state, summary}`
  - `approval.required {approval_id, step_id, step_hash, human_summary, risk, expires_at}`
  - `task.finished {status, completed[], not_completed[]}`
  - `screenshot.available {screenshot_id, w, h, bytes, mime}`
  - `error {code, message, retryable}`
- **Reconnect:**
  - Events have a monotonic global `seq`. The client sends `resume {last_seq}`. The server replays the missing *events*, or sends a `state.snapshot` if too far behind.
  - **Commands and approvals are never replayed.** Any pending approval is re-sent with its original `expires_at`. An approval whose `step_hash` no longer matches is rejected.
  - Heartbeat: ping every 15 s; the connection counts as dead after 45 s.
  - Policy question: should a disconnect auto-pause a task that is waiting on approval? (Suggest: yes.)
- **Stop:** it must be accepted even while other messages are queued (priority handling). A mirror `POST /v1/tasks/{id}/stop` would help when the WS is half-dead.
- **Binary transport:**
  - Keep WS JSON frames small, under 64 KB. Send screenshots as a `screenshot.available` notice, then fetch with `GET /v1/screenshots/{id}` (bearer token). Use JPEG/WebP at most 1280 px on the long edge, quality about 60, roughly 100-250 KB, with a hard cap of 1 MB. Screenshots expire after N minutes.
  - Audio upload is `POST /v1/transcribe` (multipart, at most 1 MB), returning a transcript. No task is started.

Phase 1 impact: the local command interface should already use this envelope, `client_request_id`, `seq`, and stop-as-priority. The future phone handler then becomes a transport change, not a schema change.

## 5. Connectivity (Tailscale)
- Install the Tailscale app on Android and the Tailscale client on Windows. The phone reaches the PC at its `100.x` IP, or at `pc-name.<tailnet>.ts.net` via MagicDNS.
- **Cleartext:** Android blocks cleartext by default for apps targeting API 28 and above. Plain `ws://100.x` would need `usesCleartextTraffic` set through `expo-build-properties`, or a custom network-security-config domain exception. Tailscale's WireGuard layer does encrypt the traffic, but the spec says "use secure transport" and cleartext flags are easy to leak into release builds.
- **Recommendation: TLS via Tailscale HTTPS certificates.** Turn on HTTPS in the tailnet admin, then either run `tailscale serve` (TLS terminates there and proxies to the agent on `127.0.0.1:<port>`) or run `tailscale cert` and have uvicorn serve TLS. The phone then uses `wss://pc-name.<tailnet>.ts.net`. That is a publicly trusted Let's Encrypt certificate, so no Android trust config is needed.
- This also satisfies "don't bind to 0.0.0.0", because the agent stays bound to localhost.
- Caveats (unverified details):
  - Certificate names appear in public Certificate Transparency logs, so pick a non-identifying machine name.
  - The phone must have Tailscale connected, so the app should show "Tailscale not connected?" when the host does not resolve.
  - Android Private DNS can interfere with MagicDNS on some devices.
  - Whether `tailscale serve` handles WebSocket upgrade correctly has not been checked yet.

## 6. Open questions / risks
- Gemini audio transcription quality for Bangla/Banglish: the Gemini specialist needs to check it (ai.google.dev was blocked from here).
- Is `tailscale serve` acceptable, versus the agent owning TLS itself (cert renewal about every 90 days)?
- Should the device token be rotated on each reconnect, and how is a lost phone revoked from the PC UI?
- Live streaming (WebRTC) is deferred. The screenshot pull model must not assume it.
