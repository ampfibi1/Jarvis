# Development guide

## Windows 11 (target)

Requirements: 64-bit CPython 3.13, a **normal (non-admin)** terminal, PowerShell 7.3+ recommended.

```powershell
cd apps\desktop
py -3.13 -m venv .venv
.venv\Scripts\pip install -e ".[windows,dev]"
.venv\Scripts\jarvis-desktop serve            # terminal A; Ctrl+C to stop cleanly
```

In a second terminal:

```powershell
cd apps\desktop
.venv\Scripts\jarvis-desktop status
.venv\Scripts\jarvis-desktop tools
.venv\Scripts\jarvis-desktop invoke open_application --args '{"app":"notepad"}'
.venv\Scripts\jarvis-desktop invoke keyboard_type --args '{"text":"Hello আমি","expected_process":"notepad.exe"}'
.venv\Scripts\jarvis-desktop screenshot --out "$env:TEMP\shot.png"
.venv\Scripts\jarvis-desktop stop      # emergency stop (latched)
.venv\Scripts\jarvis-desktop resume

# Phases 2-5
.venv\Scripts\jarvis-desktop set-api-key            # AI key -> Credential Manager
.venv\Scripts\jarvis-desktop check-ai
.venv\Scripts\jarvis-desktop task "open notepad and type hello"   # follows progress
.venv\Scripts\jarvis-desktop tasks | approvals
.venv\Scripts\jarvis-desktop approve <approval_id>   # or: reject <approval_id>
.venv\Scripts\jarvis-desktop answer <task_id> "text" # reply to a question from JARVIS
.venv\Scripts\jarvis-desktop cancel <task_id>
.venv\Scripts\jarvis-desktop pair                    # one-time code for the phone
.venv\Scripts\jarvis-desktop devices [list|revoke <device_id>]
```

End-user setup (phone, autostart): `docs/SETUP.md`.

Files (all under `%LOCALAPPDATA%\Jarvis`, override with `JARVIS_DATA_DIR`):

| File | Purpose |
|---|---|
| `session.token` | bearer token for this run; recreated at start, deleted at clean exit |
| `logs\audit.jsonl` | audit trail (rotated at 5 MB × 5) |
| `jarvis.db` | paired devices (secret hashes only) and task history. A damaged one becomes `jarvis.db.damaged`, and JARVIS starts with a new one |
| `apps.toml` | optional allowlist override (see `docs/examples/apps.example.toml`) |

Settings are environment variables; see `.env.example`.

Windows notes:
- The agent refuses to run elevated. Windows also blocks input to elevated windows from a normal process (UIPI); such targets return `TARGET_ELEVATED`.
- The process opts into per-monitor-v2 DPI awareness, so all coordinates are physical pixels in the virtual desktop (monitors left of/above the primary have negative coordinates). Screenshots are downscaled to ≤1600 px wide; the result includes `scale` and `origin_x/y` to map image pixels back: `screen = image / scale + origin`.
- Windows 11 Notepad is a Store app: the launched pid differs from the window's pid, so windows are matched by process name.
- Antivirus may flag tools that use `SendInput` (unverified).

## Linux

The real adapter is `tools/x11.py` (windows, mouse, keyboard) with `tools/atspi.py` (names and texts, over D-Bus) and `tools/linux_apps.py`. It needs an X11 session.

```bash
cd apps/desktop
uv venv -p 3.13 .venv && uv pip install -p .venv -e ".[dev,linux]"
.venv/bin/jarvis-desktop doctor
```

`scripts/linux/test_desktop.sh` runs the tests `test_real_linux*.py` on a desktop of their own with real programs; CI does that for every change. **Do not run them in your own session:** they use the real mouse and keyboard.

Setup files, on Ubuntu 22.04 or a container of it (programs made there also run on newer systems):

```bash
.venv/bin/pip install ".[linux,packaging]"
.venv/bin/pyinstaller ../../packaging/jarvis-desktop.spec --noconfirm
bash ../../packaging/linux/make.sh   # dist/JARVIS-Linux.deb and .AppImage
```

## Mac

The real adapter is `tools/mac.py` (windows, mouse, keyboard) with `tools/ax.py` (names and texts) and `tools/mac_apps.py`; the ball and the note are `overlay_mac.py` and `island_mac.py`. Allow your terminal *Accessibility* and *Screen Recording* in System Settings.

```bash
cd apps/desktop
uv venv -p 3.13 .venv && uv pip install -p .venv -e ".[dev,mac]"
.venv/bin/jarvis-desktop doctor
```

CI runs `tests/test_real_mac*.py` on real Macs for every change. **Do not run them on your own:** they use the real mouse and keyboard.

Setup file, for the chip of the Mac it is made on:

```bash
.venv/bin/pip install ".[mac,packaging]"
.venv/bin/pyinstaller ../../packaging/jarvis-desktop.spec --noconfirm
bash ../../packaging/mac/make.sh   # dist/JARVIS-Mac-….dmg
```

## Elsewhere (development only)

Without Windows, X11 or a Mac use the fake desktop:

```bash
cd apps/desktop
uv venv -p 3.13 .venv && uv pip install -p .venv -e ".[dev,windows]"
.venv/bin/jarvis-desktop serve --fake
```

## Checks

```bash
cd apps/desktop
.venv/bin/ruff check src tests ../../scripts ../../packaging && .venv/bin/ruff format --check src tests ../../scripts ../../packaging
.venv/bin/mypy && .venv/bin/mypy --platform linux --exclude 'tools/win32\.py' && .venv/bin/mypy --platform darwin --exclude 'tools/win32\.py'
.venv/bin/python -m pytest -q -rs
.venv/bin/python ../../scripts/gen_protocol_schemas.py   # after changing protocol/tool models
```

Mobile:

```bash
cd apps/mobile
npm ci && npm run typecheck && npm test
npm run build:web   # the browser app, into apps/desktop/src/jarvis_desktop/web (not in Git)
```

The agent serves the browser app when that folder exists at start-up. Files ending in `.web.ts(x)` replace their neighbours in the browser.

CI (`.github/workflows/ci.yml`) runs the desktop checks on `ubuntu-latest` and `windows-latest`, and the mobile checks on `ubuntu-latest`. Hosted runners do not prove real desktop input; use the manual script in `docs/TEST_REPORT.md`.

## Adding a tool

1. Argument model in `tools/schemas.py` (`ToolArgs` subclass, strict, no extras).
2. Handler + `ToolSpec` in `tools/registry.py` (call guards for input tools).
3. Policy rule in `security/policy.py` (unknown tools are denied).
4. Adapter method in `tools/desktop.py`, `fake.py`, `win32.py`.
5. Tests, regenerate `packages/protocol`, update `docs/ARCHITECTURE.md`.

## The Microsoft Store

`packaging/windows/store` packs the built program for the Store; `docs/STORES.md` says how it gets there. In the Store version Windows gives JARVIS its own copy of AppData. Programs it starts through `tools/package.py` are outside of that and use the person's own folders; every build checks it (`try_msix.ps1`).

## Updates

**PC:** publishing a release is all. 0.14.0 to 0.14.1 is a small update and installs itself; 0.14 to 0.15 shows the button (`update.py`).

**Android, a small update** (JavaScript, words, pictures, fonts): set the version, build the browser version, then

```bash
cd relay
npm run site
JARVIS_UPDATE_KEY=<path of private-key.pem> npm run app
npm run deploy
```

`npm run app` stops when the Android parts are not those of the installed apps.

**Android, a new version to install** (a library with Android code, a permission, Expo or React Native): the test `native.test.ts` fails. Run `node scripts/native.mjs --new` in `apps/mobile`, publish the release with its APK first, then the same commands. Older apps then show the Update button.

The key was made once with `npx expo-updates codesigning:generate`. Its public half is `apps/mobile/certs/updates.pem`. Without that file, as in a fork, the app takes no updates. A lost key means that everyone has to install the next version by hand.

## Signing the Android app

Android accepts an update only when it is signed with the same key as the installed app. Without a key of its own the project's APK carries Android's public debug key, which anybody has, and which Play Protect trusts less. To give it one, once:

```powershell
keytool -genkeypair -keystore release.keystore -alias jarvis -keyalg RSA -keysize 4096 -validity 10000
```

Store it in the repository's secrets as `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD` and `ANDROID_KEY_ALIAS`, and keep a copy somewhere safe: a lost key cannot be replaced. After the change everyone has to uninstall the old app once.
