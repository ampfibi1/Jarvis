<div align="center">

# JARVIS

**Talk to your phone. Your Windows PC does the work.**

Speak or type in English, Bangla or Banglish. JARVIS looks at your PC, presses the right buttons,
checks that it worked, and asks you before anything risky.

[**Download for Windows and Android**](https://github.com/ampfibi1/Jarvis/releases/latest) ·
[Install guide](docs/INSTALL.md) ·
[How it stays safe](#you-stay-in-control)

![JARVIS works out 12 times 34 on a real Calculator, follows up, remembers a number and uses it](docs/media/demo.gif)

<sub>A real run: Gemini pressing the buttons of the real Windows Calculator. The chat panel is drawn from the
run's log, approvals were automatic for the recording, and waiting time is cut (73 s → 23 s).</sub>

</div>

## What makes it smart

- **It reads buttons by name, not by guessing pixels.** JARVIS uses the same Windows interface as screen
  readers, so it clicks *"Save"*, not "somewhere near x=812". Just before the click it checks that the
  button is still there.
- **It proves its work.** AI models like to say "done" when nothing happened. JARVIS has to quote what is on
  the screen as proof, and the agent checks the quote. If it can't be confirmed, JARVIS tells you so.
- **It follows the conversation.** *"Now subtract 8 from that"* and *"do it again"* just work.
- **It remembers what you ask it to.** *"Remember that my editor is Notepad"* is stored only on your PC, and
  you can list or delete it any time.
- **It fills in forms.** *"Save this contact: Rahim, 5550142"* types into the right boxes and reads them back.
- **It learns your routines.** *"Remember that start my work day means open Outlook, then Excel"*, then just say
  *"start my work day"*.
- **It opens your apps.** Anything in your Start menu, after you allow it once. Terminals are never offered.
- **It runs on free AI.** Use a free Google Gemini key, a free [OpenRouter](https://openrouter.ai) key, or both. If one
  model is busy, JARVIS switches to another. It never picks a paid OpenRouter model.

## Things to try

> "Search Google for cheap flights to Cox's Bazar"
>
> "Open the calculator and work out 15 percent of 2,340"
>
> "নোটপ্যাডে লিখো আমি আজ দেরি করে আসব"
>
> "What does the error on my screen say?"
>
> "Remember that my project folder is called Thesis 2026"

## You stay in control

| | |
|---|---|
| **Asks first** | By default every AI click, Enter, unknown website, new app and saved fact needs your OK on the phone. You see the real button name and a picture of the spot. |
| **STOP always works** | A red button on the phone, one in the PC window, **Ctrl+Alt+Shift+S**, or just say *"stop"*. |
| **No command line** | The AI can only use a fixed list of tools. It cannot run commands or scripts. |
| **Private connection** | Phone and PC talk over your own [Tailscale](https://tailscale.com) network. No public port, no JARVIS server in between. |
| **Your keys stay home** | AI keys are kept in Windows Credential Manager, never on the phone. |

**Good to know:** while a task runs, a picture and the text of your screen go to the AI you
chose: Google Gemini, or OpenRouter and the company behind the model. On free plans they may keep this and train on it,
so close private things first. Details:
[docs/SECURITY.md](docs/SECURITY.md).

## Get started

You need a Windows 10/11 PC, an Android phone, a free Tailscale account and one free AI key:

| | Good for | Free limit |
|---|---|---|
| [Google Gemini](https://aistudio.google.com/app/apikey) | Voice, Bangla and Banglish | Set by Google per model |
| [OpenRouter](https://openrouter.ai/settings/keys) | A choice of free models with one key; voice is experimental | 50 requests a day, about 10 to 15 short tasks |


1. Run **JARVIS-Setup.exe** on the PC, choose your AI and follow the steps on screen to get its key.
2. Install **JARVIS-Android.apk** on the phone.
3. Scan the QR code. Tap once and talk.

Step by step, with every screen explained: **[docs/INSTALL.md](docs/INSTALL.md)**. The files are not
code-signed, so Windows and Android show a warning first.

No phone at hand? The PC part works alone:

```powershell
jarvis-desktop task "open notepad and write a haiku about rain"
```

## How it works

```mermaid
flowchart LR
    P["Phone<br/>voice, approvals, STOP"] <-->|Tailscale| A["PC agent"]
    A -->|"screen + task"| G["Gemini or a free<br/>OpenRouter model<br/>picks ONE next step"]
    G --> A
    A --> R{"Rules:<br/>allowed? risky?"}
    R -->|ok| W["Windows apps"]
    R -->|risky| P
    W -->|"look again, prove it worked"| A
```

**The AI reasons, the agent executes, the phone supervises.** The model never touches the PC directly: each
step is one structured request that the agent validates, checks against its rules, runs and logs.

## Project status

Young and moving fast. Every change runs the unit tests, plus a test on a real Windows desktop that opens
Notepad, types in English and Bangla, reads the text back and clicks by name. Voice and the phone app have
automated tests but still need more use on real phones: [reports are very welcome](https://github.com/ampfibi1/Jarvis/issues).

Ideas for what comes next: a wake word, scheduled tasks, reading files, macOS and Linux.

## Contributing

Bug reports, ideas and pull requests are welcome: start with [CONTRIBUTING.md](CONTRIBUTING.md).

[Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) · [Protocol](docs/API_PROTOCOL.md) ·
[Development](docs/DEVELOPMENT.md) · [Test report](docs/TEST_REPORT.md) · [Project log](HANDOFF.md)

JARVIS is open source under the [MIT licence](LICENSE). If it is useful to you, a star helps others find it.
