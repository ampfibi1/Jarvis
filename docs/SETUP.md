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

1. Create a key at Google AI Studio (aistudio.google.com → Get API key), or at OpenRouter (https://openrouter.ai/settings/keys; allow free models at https://openrouter.ai/settings/privacy). With both, Gemini is asked first and OpenRouter when it fails. Paid keys (Claude, OpenAI, Grok) work the same way and are asked before the free ones; choose their models in the window. JARVIS does not use the keys of other programs, such as `OPENAI_API_KEY`; its own variables are `JARVIS_CLAUDE_KEY`, `JARVIS_OPENAI_KEY` and `JARVIS_GROK_KEY`. Any other service with an OpenAI-style address: choose **Another AI service** in the window, or set `JARVIS_OTHER_AI_URL`, `JARVIS_OTHER_AI_MODEL` and `JARVIS_OTHER_AI_KEY`.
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

## 2. Connection

Nothing to set up: the QR code connects phone and PC, end-to-end encrypted (see [SECURITY.md](SECURITY.md#the-connection-between-phone-and-pc)). In `%LOCALAPPDATA%\Jarvis\settings.env` you can change:

| Setting | Meaning |
|---|---|
| `JARVIS_RELAY_URL` | Your own relay ([how](../relay/README.md)), or `off` for the same Wi-Fi only |
| `JARVIS_DIRECT` | `true`: phones on the same Wi-Fi connect directly. Windows asks once whether to allow it. Also a switch in the window's settings |
| `JARVIS_PC_VOICE` | `false` removes the Talk button and Ctrl+Alt+J on the PC. Also a switch in the window's settings |
| `JARVIS_AUTO_UPDATE` | `false`: small new versions wait for the Update button too. Also a switch in the window's settings. Only for JARVIS from JARVIS-Setup.exe |
| `JARVIS_SPEAK` | `false`: answers given at the PC are only shown, not read aloud. Also a switch in the window's settings |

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

1. On the PC: the QR code in the JARVIS window, or `jarvis-desktop pair`, which draws it in the terminal. It works once, for 2 minutes.
2. In the app tap **Scan QR code**, or scan with the phone's camera to use the browser.
3. The phone stores its credential in the Android Keystore. List or revoke phones with `jarvis-desktop devices` and `jarvis-desktop devices revoke <device_id>`.

## 5. Use it

Hold the mic and speak in your own language ("open Edge and search weather in Dhaka", "notepad khulo ar likho ami bhalo achi"). Check the transcript, then **Send**. Watch steps on the task screen. **Screen** shows the PC; **Take control** pauses the AI and lets you tap, type and scroll yourself. **STOP** is on every screen.

What you say, or send from your phone, is done at once. JARVIS asks only before something that cannot be undone: buttons that send, delete, pay, allow, install or download something, Enter in a chat or mail, Delete and Ctrl+Enter; and before every step in windows that protect the PC. **Ask before every click** in the JARVIS window makes it ask each time. Tasks from other AI programs (MCP) are also asked about once for each app or website. Approval cards show the target window and a crop of where the click will land. If anything changes between your approval and the action (pause, takeover, a different window in front), the approval is thrown away and the AI has to ask again.

What JARVIS cannot do, by design: run shell commands or scripts, read or delete files, launch apps outside the allowlist (`docs/examples/apps.example.toml`), type into elevated (admin) windows, or open the Start menu or the Run box with the keyboard.

**Full access** (Settings → Safety, off at first) lets JARVIS do what you ask without asking for your OK. The limits above and STOP stay.

**Handover** (on the start page or under Devices) gives JARVIS to one phone: only that phone talks to it and controls the PC, and the PC's own microphone stays off, until you press **Take back**.
