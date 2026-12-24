# Setup from source: PC agent, Gemini key, phone app

Just want to download and click? Use [`INSTALL.md`](INSTALL.md). This page is for running from the source code.

This is the end-to-end guide for one person, one Windows PC and one Android phone. The agent on the PC does all the work; the phone is a remote control. The Gemini API key stays on the PC.

> Status: everything below was written and tested on Linux with a fake desktop. **No step has been run on a real Windows PC or Android phone yet.** Expect rough edges and report them.

## 1. PC agent (Windows 11)

Requirements: 64-bit Python 3.13, a **normal (non-admin)** PowerShell.

```powershell
git clone https://github.com/ampfibi1/Jarvis.git
cd Jarvis\apps\desktop
py -3.13 -m venv .venv
.venv\Scripts\pip install -e ".[windows]"
```

### AI key (free)

1. Create a key at Google AI Studio (aistudio.google.com → Get API key), or at OpenRouter (https://openrouter.ai/settings/keys; allow free models at https://openrouter.ai/settings/privacy). With both, Gemini is asked first and OpenRouter when it fails.
2. Store it in Windows Credential Manager (it is never written to a file by JARVIS):
   ```powershell
   .venv\Scripts\jarvis-desktop set-api-key
   .venv\Scripts\jarvis-desktop check-ai          # verifies the keys and shows the models
   ```
3. If `check-ai` says a Gemini model is not found, set `GEMINI_TEXT_MODEL` / `GEMINI_TRANSCRIBE_MODEL` to a current Flash model id from the AI Studio model list.

Free-tier notes: requests per minute and per day are limited, so long tasks may pause on HTTP 429 (the agent retries and switches to the models in `GEMINI_FALLBACK_MODELS`, then fails the task honestly). On the free tier Google may use your prompts and screenshots to improve its products. Set `JARVIS_PLANNER_SEND_SCREENSHOT=false` to send only window titles (planning gets much weaker).

### Run it

```powershell
.venv\Scripts\jarvis-desktop serve
```

The console title changes to show when the AI is acting. Ctrl+C stops cleanly. **Ctrl+Alt+Shift+S** anywhere on the PC, `jarvis-desktop stop`, or STOP on the phone is a latched emergency stop (resume with `jarvis-desktop resume` or from the phone).

Try a task from a second terminal before involving the phone:

```powershell
.venv\Scripts\jarvis-desktop task "open notepad and type hello"
.venv\Scripts\jarvis-desktop approvals          # pending approvals, if any
.venv\Scripts\jarvis-desktop approve <approval_id>
```

### Routines from the command line

```powershell
.venv\Scripts\jarvis-desktop tasks                                  # shows each task_id
.venv\Scripts\jarvis-desktop save-routine <task_id> "morning report"
.venv\Scripts\jarvis-desktop routines                               # list; also: routines run <n>, routines delete <n>
```

### An AI on this PC instead of a key

Any program with an OpenAI-style address works (Ollama, LM Studio, llama.cpp, Jan). Choose it in the JARVIS window, or set `JARVIS_LOCAL_AI_URL` (for example `http://127.0.0.1:11434/v1`) and `JARVIS_LOCAL_AI_MODEL`. When it is set, the screen is sent only there; a Gemini or OpenRouter key is then used only to understand speech. **Tested against a stand-in server only, not yet with a real model.**

### Let Claude Code, Cursor and others use JARVIS

`jarvis-desktop mcp` offers JARVIS to programs that speak MCP (the Model Context Protocol). JARVIS itself must be running.

Claude Code:

```powershell
claude mcp add jarvis -- "$env:LOCALAPPDATA\Programs\JARVIS\jarvis-desktop.exe" mcp
```

Cursor and most others, in their MCP settings (put your own user name in the path):

```json
{ "mcpServers": { "jarvis": { "command": "C:\\Users\\YOU\\AppData\\Local\\Programs\\JARVIS\\jarvis-desktop.exe", "args": ["mcp"] } } }
```

They can give JARVIS a task, follow it, answer its questions, cancel it, press STOP and list the routines. They cannot click or type directly, approve a step, or resume after a STOP: that stays with you, on the phone or with `jarvis-desktop approve`. What the program reads back (the results, for example text from your screen) goes to the AI behind that program.

### Optional: build an .exe and start at logon

```powershell
# from the repo root
powershell -ExecutionPolicy Bypass -File scripts\windows\build.ps1
powershell -ExecutionPolicy Bypass -File scripts\windows\install-startup.ps1 -Exe "$PWD\apps\desktop\dist\jarvis-desktop\jarvis-desktop.exe"
# undo:  ... install-startup.ps1 -Remove
```

The scheduled task runs at your logon, non-elevated, in your interactive session (a Windows service could not see or control your desktop). The build is unsigned, so SmartScreen and some antivirus tools may warn about it.

## 2. Private network (Tailscale)

The agent only ever listens on `127.0.0.1`. Tailscale Serve gives it a private HTTPS address that only devices signed in to your tailnet can reach. Nothing is opened to the internet.

1. Install Tailscale on the PC and the phone; sign in to the same account on both.
2. In the Tailscale admin console, turn on **MagicDNS** and **HTTPS certificates**.
3. On the PC:
   ```powershell
   tailscale serve --bg http://127.0.0.1:8765
   ```
4. Tell the agent its public name and restart it:
   ```powershell
   $env:JARVIS_PUBLIC_HOSTNAMES = "<pc-name>.<tailnet>.ts.net"
   .venv\Scripts\jarvis-desktop serve
   ```
5. On the phone (Tailscale connected), opening `https://<pc-name>.<tailnet>.ts.net/v1/healthz` should show `{"ok":true}`.

Do **not** use `tailscale funnel` (that is public). Pick a machine name that does not identify you: HTTPS certificate names appear in public Certificate Transparency logs. Unverified: whether Tailscale Serve forwards WebSocket upgrades and which Host header it sends; the agent accepts both the `.ts.net` name and loopback, so either should work.

## 3. Phone app (Android)

Details in [`apps/mobile/README.md`](../apps/mobile/README.md). Short version, on any computer with Node 20+:

```bash
cd apps/mobile
npm install
npm i -g eas-cli && eas login
eas build -p android --profile preview     # installable APK, download it on the phone
```

Or with Android Studio and a USB phone: `npx expo run:android`.

## 4. Pair the phone

1. On the PC: `jarvis-desktop pair`. It prints an 8-character code valid for 2 minutes.
2. In the app's **Pair** screen enter `https://<pc-name>.<tailnet>.ts.net`, the code and a phone name.
3. The phone stores its credential in the Android Keystore. List or revoke phones with `jarvis-desktop devices` and `jarvis-desktop devices revoke <device_id>`.

## 5. Use it

Hold the mic and speak in your own language ("open Edge and search weather in Dhaka", "notepad khulo ar likho ami bhalo achi"). Check the transcript, then **Send**. Watch steps on the task screen; approve or reject the cards that appear. **Screen** shows the PC; **Take control** pauses the AI and lets you tap, type and scroll yourself. **STOP** is on every screen.

What needs your approval by default: every click the AI wants to make, Enter and Space, Ctrl+Enter / Ctrl+S / Alt+F4 / closing tabs, and opening any URL whose host is not on `JARVIS_AI_URL_ALLOWLIST`. Approval cards show the target window and a crop of where the click will land. If anything changes between your approval and the action (pause, takeover, a different window in front), the approval is thrown away and the AI has to ask again.

What JARVIS cannot do, by design: run shell commands or scripts, read or delete files, launch apps outside the allowlist (`docs/examples/apps.example.toml`), type into elevated (admin) windows, or press the Windows key.
