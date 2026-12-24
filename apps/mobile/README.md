# JARVIS mobile (Android first, Expo SDK 58)

The phone app for JARVIS. It pairs with your PC, sends typed or spoken instructions,
shows task progress and approval requests, and has an always-visible **STOP** button.
It can also show the PC screen and let you take manual control (tap to click, type and scroll).

The phone never talks to Gemini and holds no API keys. Voice is recorded on the phone
and transcribed **by your PC** (`POST /v1/transcribe`). The only secret on the phone is
the per-device credential from pairing, which is kept in `expo-secure-store` (Android Keystore).

Protocol contract: [`docs/API_PROTOCOL.md`](../../docs/API_PROTOCOL.md) (protocol v1 plus the
Phase 2–5 additions). TypeScript mirror: `src/protocol/types.ts`.

## Stack

| | |
|---|---|
| expo 58.1.3, react-native 0.88.2, react 19.3.0 | versions pinned to SDK 58's `bundledNativeModules.json` |
| expo-router | file-based routes in `app/` |
| expo-secure-store | device credential |
| expo-audio | hold-to-talk recording, mono AAC `.m4a`, 16 kHz, 32 kbps, max 60 s |
| expo-file-system (legacy `uploadAsync`) | raw-body audio upload |
| expo-dev-client | development build (Expo Go is not supported) |
| built-in RN `WebSocket` | `wss://…/v1/ws` with an `Authorization` header |

State is a ~30-line store (pure reducer + `useSyncExternalStore`), with no state library.

## Layout

```
app/                     expo-router routes
  _layout.tsx            stack, header STOP button, restore session, reconnect on foreground
  index.tsx              redirects to /pair or /home
  pair.tsx  home.tsx  task/[id].tsx  screen.tsx  history.tsx  settings.tsx
src/protocol/            types.ts (schemas + Phase 2–5 events), envelope.ts (uuid, issued_at, +30 s)
src/services/            agentClient.ts (WS), http.ts (pair/transcribe/tasks/stop), credentials.ts,
                         session.ts (wires client → store), upload.ts, url.ts
src/state/               reducer.ts (pure), store.ts
src/features/            voice/ pairing/ tasks/ approvals/ screen/
src/ui/                  small components, StopButton, ConnectionBadge, theme
__tests__/               jest unit tests
```

## Setup

Requirements: Node 20+ (tested with Node 22), Android Studio with an SDK and emulator or a USB
device (for local builds), or an Expo account (for EAS cloud builds). You do not need a Mac.

```bash
cd apps/mobile
npm install            # .npmrc sets legacy-peer-deps (upstream peer range lag)
npm run typecheck      # tsc --noEmit
npm test               # jest
```

### Development build (local)

```bash
npx expo run:android          # builds and installs the dev client, then starts Metro
# later, only JS changes:
npm start                     # expo start --dev-client
```

### Cloud builds (EAS)

```bash
npm i -g eas-cli && eas login
eas build -p android --profile development   # dev client APK
eas build -p android --profile preview       # installable release APK (sideload)
eas build -p android --profile production    # AAB for Play
```

## Connection and pairing

1. The PC shows a QR code (JARVIS window, or `jarvis-desktop pair`) with its public key, a one-time code and
   the ways to reach it. It works once, for 120 s.
2. **Scan QR code** reads it, connects (`src/services/link`), and exchanges the code for this device's own key.
3. The app stores `{link, deviceId, secret}` in SecureStore.

Everything runs through one encrypted channel: `reach.ts` decides, per stored PC, between it and plain
`https://` for a PC behind its owner's own proxy. On the same Wi-Fi the app uses `ws://` to home addresses only;
that is why the manifest allows cleartext. What travels there is encrypted by the channel.

To unpair, go to **Settings → Unpair**. This deletes the credential from the phone. Also
remove it on the PC, in the JARVIS window or with `jarvis-desktop devices revoke <device_id>`.

## Using it

- **Home**: the connection badge shows Online / Reconnecting / Offline and who has control
  (AI / You). Type an instruction, or **hold the mic**, speak (English, Bangla or Banglish),
  and release. The transcript appears in the box with its detected language. Edit it if needed,
  then tap **Send**. If the whole input is just a stop word (`stop`, `cancel`, `থামো`, `thamo`,
  `বন্ধ`, `bondho koro`, …), the app sends an emergency stop instead of a task. A spoken stop
  word is sent immediately.
- **STOP** (red, on every screen) sends `emergency_stop` over the socket. If the socket is
  down, it falls back to `POST /v1/stop`.
- **Task**: the task state, steps (✓ ✗ ▶ …), and the message or question. It has Pause,
  Resume and Cancel buttons. When JARVIS asks a question, an answer box appears.
  **Approval cards** show the description, the tool and the *full* arguments, with a countdown,
  and offer Approve or Reject (sent with the `step_hash`).
- **Screen**: the screenshot refreshes every 2 s while the screen is open (1280 px wide).
  Tap **Take control** to pause the AI. Then tap the image to click on the PC, type text, and
  scroll. Tap **Give back to AI** when you are done.
- **History** (`GET /v1/tasks`) and **Settings** (server, device id, reconnect, unpair).

## Reliability rules the client follows

- Each command is sent once, with a fresh `request_id` and `expires_at = issued_at + 30 s`.
- Commands are **never queued while offline and never re-sent after a reconnect**. If the
  socket drops before the answer arrives, the UI says "connection lost, check the task list".
- On reconnect the client sends `hello {last_seq, boot_id}`. The server replays the missed
  events, or sends `resync_required`, and then the app refetches `/v1/tasks`.
- A heartbeat watchdog reconnects after 45 s of silence. The backoff is 1, 2, 5, 10, then 30 s.
