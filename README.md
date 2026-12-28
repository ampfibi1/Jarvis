<div align="center">

# JARVIS

**Talk to your phone. Your PC does the work.**

Speak or type in your own language. JARVIS looks at your PC, presses the right buttons,
checks that it worked, and tells you when it is done.

[**Download for Windows, Mac, Linux and Android**](https://github.com/ampfibi1/Jarvis/releases/latest) ·
[Install guide](docs/INSTALL.md) ·
[How it stays safe](#you-stay-in-control)

![JARVIS works out 12 times 34 on a real Calculator, follows up, remembers a number and uses it](docs/media/demo.gif)

<sub>A real run: Gemini pressing the buttons of the real Windows Calculator. The chat panel is drawn from the
run's log, approvals were automatic for the recording, and waiting time is cut (73 s → 23 s).</sub>

</div>

## What makes it smart

- **It reads buttons by name, not by guessing pixels.** JARVIS uses the same interface as screen
  readers, so it clicks *"Save"*, not "somewhere near x=812". Just before the click it checks that the
  button is still there.
- **It proves its work.** AI models like to say "done" when nothing happened. JARVIS has to quote what is on
  the screen as proof, and the agent checks the quote. If it can't be confirmed, JARVIS tells you so.
- **It follows the conversation.** *"Now subtract 8 from that"* and *"do it again"* just work.
- **It speaks your language.** Talk or type in any language the AI knows, mixed ones like Banglish too. JARVIS
  answers in the same one. "Stop" is understood in about 40 languages. The app itself comes in English, Spanish,
  Arabic and Hindi.
- **No phone needed at the desk.** Press **Talk** in the JARVIS window or **Ctrl+Alt+J** in any program, and speak
  to the PC's own microphone. A phone can be connected at the same time, or later. The microphone is on only after
  you press, and a switch in the settings turns all of it off.
- **Simple things are instant.** *"Open Notepad"* or *"volume up"* need no AI call and even work without an AI
  key. Scrolling and opening the calculator or browser work like this in 67 languages; other languages use the AI.
- **It stays out of your way.** After setup the PC shows only a ball of real-looking water at the top of the
  screen. It vibrates while you speak, and its water runs while JARVIS works. Click it: the ball falls, flows
  out to every side and becomes the JARVIS window. Close the window and it is a ball again.

  ![The water ball falls, spreads out as water and becomes the JARVIS window; closing the window turns it back into the ball](docs/media/ball-to-window.gif)

  The water is transparent and never stands still. Move the mouse over it to make rings and drops.

  ![The water ball close up: text shows through it, and the mouse makes rings in it](docs/media/water-ball.gif)

  <sub>Drawn by the program's own water code on a plain background, with invented tasks.</sub>

- **One app on every screen.** The same calm design on a phone, a tablet and a computer.

  ![The browser app on a computer: the live PC screen, recent tasks and the talk button, with a pretend desktop](docs/media/app.png)

- **It remembers what you ask it to.** *"Remember that my editor is Notepad"* is stored only on your PC, and
  you can list or delete it any time.
- **It fills in forms.** *"Save this contact: Rahim, 5550142"* types into the right boxes and reads them back.
- **It learns your routines.** When a task went well, say *"save this as my morning report"* or tap **Save as
  routine**. Next time its name is enough: the steps run again without waiting for the AI, by button name, so a moved
  window does not matter. If the screen looks different, the AI takes over.
- **It reads whole pages.** Ask about a long page or document and it reads all of the text, not only the part you
  see. For tiny print it takes a closer look.
- **"Open Facebook" takes about a second.** The PC hears short English commands by itself, without the internet or an AI.
- **It opens your apps.** Anything in your Start menu. Terminals are never offered.
- **It runs on free AI.** Use a free Google Gemini key, a free [OpenRouter](https://openrouter.ai) key, or both. If one
  model is busy, JARVIS switches to another. It never picks a paid OpenRouter model by itself.
- **Or on the AI you pay for.** Add your own key for Claude, OpenAI, Grok or any service that works like OpenAI's, and
  choose the model. JARVIS then asks that one first.
- **Or on your own AI.** With [Ollama](https://ollama.com) or LM Studio and a strong graphics card, your screen never
  leaves the PC. *(New and experimental.)*
- **Other AI tools can use it.** Claude Code, Cursor and others can give JARVIS tasks through
  [MCP](docs/SETUP.md#let-claude-code-cursor-and-others-use-jarvis). They can press STOP, but never approve anything.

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
>
> "Summarise this page for me"
>
> "Save what you just did as my morning report"

## You stay in control

| | |
|---|---|
| **Does what you say** | What you say is done at once, also when it sends, pays or deletes something. Tasks from other AI tools need your OK. Prefer to allow each step? Switch on **Ask before every click** in the JARVIS window. |
| **STOP always works** | A red button on the phone, one in the PC window, **Ctrl+Alt+Shift+S**, or just say *"stop"*. |
| **Its own microphone sleeps** | The PC listens only after you press Talk, never by itself, and stops after 15 seconds of silence. An OK is always a click, never a word, because a microphone also hears the television. |
| **No command line** | The AI can only use a fixed list of tools. It cannot run commands or scripts. |
| **Private connection** | Built in, nothing else to install. The QR code gives the phone your PC's key, and everything between them is end-to-end encrypted. Away from home it passes through a relay that [cannot read it](docs/SECURITY.md#the-connection-between-phone-and-pc). No open port, no account. |
| **Your keys stay home** | AI keys are kept in the password store of the PC (Windows Credential Manager, GNOME Keyring, KWallet) and never sent to the phone. A key you add on the phone stays on the phone. |

**Good to know:** while a task runs, a picture and the text of your screen go to the AI you
chose: Google Gemini, OpenRouter and the company behind the model, or the paid service whose key you added. On free plans they may keep this and train on it,
so close private things first. With an AI on your own PC, only your voice goes to Gemini, and only if you talk. Details:
[docs/SECURITY.md](docs/SECURITY.md).

## Get started

You need a PC with Windows 10/11 or [Linux](docs/INSTALL.md#on-a-linux-pc), or a [Mac](docs/INSTALL.md#on-a-mac), a phone or any device with a browser, and one AI key. Free ones are enough:

| | Good for | Free limit |
|---|---|---|
| [Google Gemini](https://aistudio.google.com/app/apikey) | Voice, in any language | Set by Google per model |
| [OpenRouter](https://openrouter.ai/settings/keys) | A choice of free models with one key; voice is experimental | 50 requests a day, about 10 to 15 short tasks |
| Paid: Claude, OpenAI, Grok, others | If you already pay for one. OpenAI and Grok also hear your voice; Claude does not | None; the company charges your account |
| Your own: Ollama, LM Studio | Privacy; no key needed. Typing only, unless you add a Gemini key | None, but it needs a strong graphics card |


1. On a Windows PC, open PowerShell and paste this, or run
   [JARVIS-Setup.exe](https://github.com/ampfibi1/Jarvis/releases/latest). Then choose your AI and follow the steps
   on screen to get its key.

   ```powershell
   irm https://raw.githubusercontent.com/ampfibi1/Jarvis/main/scripts/windows/install.ps1 | iex
   ```

   On a Linux PC, open **JARVIS-Linux.deb** (Ubuntu, Linux Mint, Debian) or **JARVIS-Linux.AppImage** (others) from
   the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest). The desktop has to run on X11, not on
   Wayland: [how to see that](docs/INSTALL.md#on-a-linux-pc).

   On a Mac, open **JARVIS-Mac-AppleSilicon.dmg** (M1 or newer) or **JARVIS-Mac-Intel.dmg** and drag JARVIS onto
   Applications. macOS then asks you to allow a few things: [step by step](docs/INSTALL.md#on-a-mac).

2. Scan the QR code with your phone's camera. JARVIS opens in the browser, on any phone, tablet or computer.
   Press **Install** there to keep it as an app, without a download or a warning ([iPhone: Home
   Screen](docs/INSTALL.md#on-the-phone)).
3. Tap once and talk.

Step by step, with every screen explained: **[docs/INSTALL.md](docs/INSTALL.md)**. JARVIS has no paid certificate
yet, so Windows warns about the file from the browser, but not with the line above:
[what that means](docs/INSTALL.md#about-the-warnings). [Privacy](docs/PRIVACY.md).

No phone at hand? Choose **Use this PC** next to the QR code, add the free AI key and press **Talk**. Or type:

```powershell
jarvis-desktop task "open notepad and write a haiku about rain"
```

## How it works

```mermaid
flowchart LR
    P["Phone<br/>voice, approvals, STOP"] <-->|end-to-end encrypted| A["PC agent"]
    A -->|"screen + task"| G["Gemini, a free OpenRouter<br/>model or your own AI<br/>picks ONE next step"]
    G --> A
    A --> R{"Rules:<br/>allowed? risky?"}
    R -->|ok| W["Your apps"]
    R -->|risky| P
    W -->|"look again, prove it worked"| A
```

**The AI reasons, the agent executes, the phone supervises.** The model never touches the PC directly: each
step is one structured request that the agent validates, checks against its rules, runs and logs.

## Project status

Young and moving fast. Every change runs the unit tests, plus a test on a real Windows desktop that opens
Notepad, types in English and Bangla, reads the text back and clicks by name, one on a real Linux desktop
with GTK, Qt and Chrome windows, and one on a real Mac with TextEdit, Safari, Chrome and Firefox. The versions for
Linux and Mac are new. Voice and the phone app have
automated tests but still need more use on real phones: [reports are very welcome](https://github.com/ampfibi1/Jarvis/issues).

Ideas for what comes next: a wake word, scheduled tasks, reading files, and Linux with Wayland.

## Contributing

Bug reports, ideas and pull requests are welcome: start with [CONTRIBUTING.md](CONTRIBUTING.md).

[Architecture](docs/ARCHITECTURE.md) · [Security](docs/SECURITY.md) · [Protocol](docs/API_PROTOCOL.md) ·
[Development](docs/DEVELOPMENT.md) · [Test report](docs/TEST_REPORT.md) · [Project log](HANDOFF.md)

JARVIS is open source under the [MIT licence](LICENSE). It contains work from other open-source projects:
[credits](THIRD_PARTY_NOTICES.md). If it is useful to you, a star helps others find it.
