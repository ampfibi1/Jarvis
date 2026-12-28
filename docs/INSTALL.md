# Install JARVIS

You need a PC with Windows 10/11 or Linux, or a Mac, a phone (or any device with a browser), and a free AI key. It takes about 5 minutes, and there is nothing else to install and no JARVIS account. After that, the phone controls the PC from anywhere. Only devices you pair can control it.

## Which one for which device

| Device | Take this |
|---|---|
| **Windows 10/11 PC** that is to be controlled | The one line below, or **JARVIS-Setup.exe** |
| The same, without installing | **JARVIS-Windows-Portable.zip**: unpack it and start `JARVIS.exe` |
| **Linux PC** that is to be controlled: Ubuntu, Linux Mint, Debian | **JARVIS-Linux.deb**, see [On a Linux PC](#on-a-linux-pc) |
| Other Linux: Fedora, Arch, openSUSE | **JARVIS-Linux.AppImage** |
| **Mac** that is to be controlled, with an M1 or newer chip | **JARVIS-Mac-AppleSilicon.dmg**, see [On a Mac](#on-a-mac) |
| The same, with an Intel chip | **JARVIS-Mac-Intel.dmg** |
| **Android phone** from about 2017 on | **JARVIS-Android-arm64.apk** (small), or the browser |
| Older or unknown Android | **JARVIS-Android.apk** (for every processor) |
| **iPhone, iPad** | The browser, then **Add to Home Screen** |
| **Chromebook**, Mac or another PC as the remote | The browser (Chrome or Edge), then **Install** |

All files are on the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest). JARVIS can control Windows, Linux and Mac computers; every other device is the remote for them.

## On the PC

For step 1 on Linux read [On a Linux PC](#on-a-linux-pc), on a Mac [On a Mac](#on-a-mac). Then go on with step 2.

1. Install JARVIS, one of two ways:
   - **With one line.** Open **PowerShell** from the Start menu, paste this and press Enter:

     ```powershell
     irm https://raw.githubusercontent.com/ampfibi1/Jarvis/main/scripts/windows/install.ps1 | iex
     ```

     It downloads JARVIS from this project's releases, compares it with the published checksum and installs it. You can [read the script](../scripts/windows/install.ps1) first.
   - **With a file.** Download **JARVIS-Setup.exe** from the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest) and double-click it. If Edge or Windows warns about it: see [About the warnings](#about-the-warnings).

   It installs for your user only (no administrator needed) and opens when done. JARVIS also starts by itself when you sign in to Windows.
2. The JARVIS window shows a QR code. Scan it with your phone's camera. It works once and for 2 minutes; **New code** makes another. Seeing and controlling the PC needs nothing else.
3. After pairing, the window closes and only the **water ball** stays at the top of the screen.
4. To talk to JARVIS or let it do tasks, turn on AI: on the phone press **Turn on**, or in the JARVIS window open **Talking and AI**. Choose **Google Gemini** (best for voice, in any language) or **OpenRouter** (free models from many companies). The next page shows how to get that key, with buttons for the right websites. Paste it and press **Save key**; JARVIS checks it first. With both keys, one takes over when the other is busy.

   Do you pay for an AI already? The same page has **Claude**, **OpenAI** (ChatGPT, Codex), **Grok** and **Another AI service** (DeepSeek, Mistral, Kimi, paid models of OpenRouter and every other service that works like OpenAI's). See [Paid AI](#paid-ai).

### Talking to the PC itself, without a phone

1. On the first page press **Use this PC** next to the QR code. (With a phone connected, skip this step.)
2. Add a free AI key as in step 4 above. **Google Gemini** understands speech best.
3. Press **Talk** on the **Home** page, or **Ctrl+Alt+J** in any program, and say what to do in your own language. The window turns into the ball, and a note below it shows what JARVIS heard and answers.
4. JARVIS does it, says the result and listens again. Press **End**, the same keys, or stay quiet for 15 seconds to end. A task that is running goes on.

- **Short English commands are the fastest:** *"open Facebook"*, *"open Calculator"*, *"scroll down"* run about a second after your last word, and these words never leave the PC. The first time you talk, JARVIS fetches the listener for this (41 MB, from its makers, checked before use). Until it is there, and for longer sentences and other languages, the online service writes down what you say, which takes a few seconds.
- **An OK**, where one is needed, is given with the buttons on the note, never by voice. A connected phone shows the same question; either answer counts.
- **"Stop"** said aloud stops everything, like the STOP button. While JARVIS works it does not listen: use **Ctrl+Alt+Shift+S** then.
- **Answers are read aloud** if Windows has a voice for the language (*Windows Settings → Time & language → Speech*). Windows has none for Bangla and some others; the note always shows the words.
- **Any STOP** also ends the talking: the microphone goes off at once, and JARVIS stops reading aloud.
- **Somebody takes control from a phone?** The task waits. When they give control back, press **Continue** on the note.
- **It hears nothing?** Speak a little louder or come closer. Windows uses the microphone chosen in *Settings → System → Sound*. *Settings → Privacy & security → Microphone* must allow desktop apps.
- **Switch it off** in **Settings → Talking on this PC**. A phone can be connected at any time under **Devices**; it works as before.

### The water ball

- While JARVIS waits it is just a small ball of water. **While you speak** to your phone or to the PC the ball vibrates.
- Its water runs while JARVIS works. It turns amber when JARVIS has a question and green when it is done; the words are on your phone, or below the ball when you talk to the PC.
- **Colours:** blue is ready or working, an amber edge needs you, green is done or controlled from your phone, red is stopped.
- **Click the water** to open the JARVIS window: the ball drops, streams out to all sides and becomes the window. Close the window and it turns back into the ball. Its menu has **Home** (what JARVIS does and the last tasks), **Devices** (add or remove a phone), **Talking and AI** and **Settings**; **STOP** is on every page. Starting JARVIS again from the Start menu does the same.
- It always stays at the top center of the display. It hides by itself while a film, game or presentation fills the screen, unless JARVIS is working or needs you.
- It keeps still when Windows' animation effects are off. On PCs whose graphics driver cannot draw the water, it shows a recording of it.
- To turn it off, use the **Water ball** switch in **Settings**. Then closing the window asks whether to keep running in the background.
- **Quit** in **Settings** ends it. It starts by itself when you sign in to Windows.

## On the phone

**On any device, without a warning:** point the phone's camera at the QR code, open the link and press **Connect**. JARVIS runs in the browser. This also works on an iPhone, a tablet, a Mac or another PC. Allow the microphone when the browser asks.

To keep it as an app, with its own icon and window:

- **Android, Windows, Mac, Chromebook** (Chrome or Edge): press **Install** on JARVIS' first page. The browser installs it; there is no file to download and nothing to allow. On Android use Chrome, not the camera's small preview window.
- **iPhone and iPad:** tap **Share → Add to Home Screen**. Open JARVIS from the Home Screen, tap **Scan QR code** and point at the code on the PC. The icon is an app of its own, so it has to be connected itself, also when Safari was connected before.

**With the Android app file:** download **JARVIS-Android-arm64.apk** (or **JARVIS-Android.apk** for an old phone) from the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest), open it, and allow your browser to install apps when Android asks. Open JARVIS, tap **Scan QR code** and point at the code on the PC. That is all. The app keeps its key in the phone's protected storage and connects directly when both are on the same Wi-Fi and that is switched on, which the browser version cannot. Android asks before it installs files from outside the Play Store.

**Updates come by themselves.**

- **PC, from JARVIS-Setup.exe or the one-line install:** a small update installs itself while nobody uses JARVIS. For a bigger one **Update** appears in the menu on the left. A switch in **Settings** makes small ones wait for the button too.
- **PC, from the Microsoft Store:** Windows updates it.
- **Android app:** changes of the screens, words, pictures and logic download in the background and start the next time you open JARVIS. When a new version has to be installed, JARVIS shows an **Update** button.
- **In the browser:** always the newest version.

Your phones, keys and settings stay. Versions up to 0.13 do not look for updates: install the next one yourself, for the last time.

**Different networks are fine.** The PC on Wi-Fi and the phone on mobile data, or on another Wi-Fi in another country: there is nothing to set up. Both connect to the relay, which passes on what it cannot read. The picture of the PC comes as soon as something changes, mostly only the changed part, so it needs little data.

**Did the Android app close right after pairing?** Versions 0.8 to 0.11 did that. Install 0.12 over it; there is no need to delete anything.

**Updating from 0.8 or older:** install the new version on the PC and the phone, then scan the new QR code once. JARVIS no longer needs Tailscale; you can keep it or remove it.

Only pair devices that are yours: a browser has no protected key storage like a phone, so anyone who uses that browser profile can control the PC until you press **Remove** in the JARVIS window.

On a computer you can click, right-click, double-click and use the wheel directly on the picture of the PC after **Take control**. **Enter** sends a typed instruction.

## On a Linux PC

**First look at your desktop.** JARVIS needs **X11** (also called Xorg). On **Wayland** no program may see or operate the others, so JARVIS cannot work there and says so when it starts. To see which one you have, open a terminal and run `echo $XDG_SESSION_TYPE`.

| Desktop | X11? |
|---|---|
| Linux Mint (Cinnamon, MATE, Xfce), Xubuntu, Ubuntu MATE | Yes, already |
| Ubuntu 22.04 and 24.04, Debian 12 and 13 with GNOME | Choose **Ubuntu on Xorg** or **GNOME on Xorg** at the gear on the sign-in screen, after clicking your name |
| KDE Plasma 5 and 6 | Choose **Plasma (X11)** on the sign-in screen, if your system still has it |
| Newest GNOME (Ubuntu 26.04, new Fedora) | No: it comes with Wayland only. Another desktop such as Xfce can be installed next to it |

**Then install it,** for a 64-bit Intel or AMD PC:

- **Ubuntu, Linux Mint, Debian 12 or newer:** download **JARVIS-Linux.deb** from the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest) and open it with the software centre, or run `sudo apt install ./JARVIS-Linux.deb` in the folder of the download. JARVIS is then in the menu of your programs.
- **Others:** download **JARVIS-Linux.AppImage**, allow it to run (right-click → *Properties* → *Run as program*, or `chmod +x JARVIS-Linux.AppImage`) and double-click it. There is nothing to install.

Good to know:

- Start JARVIS as yourself, not with `sudo`. It refuses to run as root.
- **JARVIS keeps your AI key** in GNOME Keyring or KWallet. Without either of them there is no safe place for it, and JARVIS does not write it into a file.
- **It reads answers aloud** if *speech-dispatcher* has a voice for the language; the Debian package brings it along.
- **It cannot find buttons by name in a program?** Close that program and open it again. Programs tell others about their buttons only if they were started after JARVIS had asked for it once.
- **Start with this PC** is a switch in the JARVIS window under **Settings**. It is off at first.
- **Updates:** the **Update** button opens the releases page. Install the new file over the old one.
- **What works?** `jarvis-desktop doctor` (or `./JARVIS-Linux.AppImage doctor`) shows it.
- **Uninstall:** `sudo apt remove jarvis-desktop`, or delete the AppImage. Settings and history are in `~/.local/state/jarvis`.

## On a Mac

You need macOS 12 or newer. The Apple menu → **About This Mac** says which chip it has.

1. Download **JARVIS-Mac-AppleSilicon.dmg** (Apple M1 or newer) or **JARVIS-Mac-Intel.dmg** (Intel) from the [releases page](https://github.com/ampfibi1/Jarvis/releases/latest), open it, and drag **JARVIS** onto **Applications**.
2. Open JARVIS from **Applications**. The first time macOS says that it could not verify JARVIS, because JARVIS has no paid Apple certificate. Press **Done**, then open **System Settings → Privacy & Security**, scroll down to the line about JARVIS and press **Open Anyway**. That is needed once for each version. If you would rather check the file first: [About the warnings](#about-the-warnings).
3. Pair your phone, or choose **Use this PC**. The page **Home** then shows what macOS wants you to allow. Press **Allow** in both lines:
   - **Accessibility**, to use the mouse and the keyboard, and to find buttons by name.
   - **Screen Recording**, to see the screen. Afterwards quit JARVIS and open it again.

   Without these two, JARVIS runs but can neither see nor click.

Good to know:

- **Stop** everything with **Control+Option+Shift+S**. **Control+Option+J** starts talking. Both work in any program after you allowed *Accessibility*.
- The first time you press **Talk**, macOS asks for the microphone.
- **JARVIS keeps your AI key** in the Keychain of the Mac.
- **It reads answers aloud** with the voices of macOS. More of them are in System Settings → Accessibility → Spoken Content.
- JARVIS never answers the questions of macOS itself, such as those for your password or for a permission. You do that.
- **Updates:** the **Update** button opens the releases page. Put the new JARVIS into **Applications** in place of the old one. macOS then takes it for another program, so allow both things once more. If it asks for your password so that JARVIS may read its key in the Keychain, enter it and press **Always Allow**.
- *Allow "JARVIS" to find devices on local networks?* **Allow** lets a phone on the same Wi-Fi reach the Mac directly. JARVIS also works without it.
- **Start with this PC** is a switch under **Settings**. It is off at first.
- **What works?** `/Applications/JARVIS.app/Contents/MacOS/jarvis-desktop doctor` in the Terminal shows it.
- **Uninstall:** quit JARVIS and drag it from **Applications** to the Bin. Settings and history are in `~/Library/Application Support/Jarvis`.

## About the warnings

Windows and Android warn about programs whose maker has not paid for a certificate or is not in their store. JARVIS is free and open source and does not have one yet. The one-line install on the PC and the browser version on the phone avoid these warnings:

- **Edge, "JARVIS-Setup.exe isn't commonly downloaded":** Edge says this about any new file that few people have downloaded. It is not a virus report. First check that the file came from this project's [releases page](https://github.com/ampfibi1/Jarvis/releases/latest). Then, in the list of downloads, point at the file and choose **… → Keep → Show more → Keep anyway**. The one-line install does not go through the browser, so it does not ask.
- **Windows, "Windows protected your PC":** appears for the file from the browser. Click **More info → Run anyway**. It does not appear with the one-line install, which checks the file itself. *Smart App Control*, on some new PCs, may still refuse any program without a certificate.
- **Android, "App not installed" or "package appears to be invalid":** remove the JARVIS that is already on the phone (also under other users or in the Secure Folder), download the file again and open it. The browser version above always works in the meantime.
- **Android, "install unknown apps":** Android asks this for every app from outside the Play Store. The browser version needs no installation at all.

You do not have to take our word for it. Every file is built in public by GitHub from the code you can read here. To check one: `gh attestation verify JARVIS-Setup.exe --repo ampfibi1/Jarvis`, or compare it with `SHA256SUMS.txt` on the releases page.

## Using it

- **Language:** under **Settings → Language**, on the phone and in the JARVIS window, choose English, Español, العربية or हिन्दी. JARVIS then listens for that language, answers in it, and the app itself is in it. **Automatic** understands any language and answers in the same one; the app stays in English. Each device keeps its own choice. The PC reads answers aloud only if Windows has a voice for the language; the settings offer to add one.
- **Tap the round button and just talk** in your own language, e.g. *"open Edge and search weather in Dhaka"*, *"notepad khulo ar likho ami bhalo achi"*. When you stop speaking, JARVIS does it on the PC while you watch the screen on your phone, then says what it did and listens again. Tap the button again to end; it also stops listening after 15 seconds of silence.
- What you say is done at once, also sending, paying and deleting. If you want to see and allow each step first, switch on **Ask before every click** in the settings of the JARVIS window. STOP always works.
- The **keyboard button** lets you type an instruction instead.
- **Tap the PC screen** (or **Remote control**), then **Take control** to drive the PC yourself, like AnyDesk. The AI pauses while you have control.
  - **Touchpad** under the screen, like a laptop's: drag one finger to move the mouse (an orange dot shows where it is), tap to click, tap with two fingers to right-click, drag two fingers up or down to scroll. The picture refreshes right after each click or scroll.
  - **Left click / Double / Right click** buttons under the pad click where the orange dot is.
  - You can still tap the picture itself to click there, use **Scroll up/down**, type text, Enter, Backspace, arrows, Esc, Tab, and Copy/Paste/Undo/Select all.
  - **⛶ Full screen** shows only the PC screen (turned sideways; **Rotate** to change). While you have control, the whole picture works as the touchpad.
- **STOP** (red) is always on screen. On the PC: the STOP button in the window, or **Ctrl+Alt+Shift+S**. Saying *"stop"* also works, in about 40 languages (*"থামো"*, *"para"*, *"रुको"*…).

### Routines

- When a task is finished, tap **Save as routine** and give it a name, or say *"save this as my morning report"*.
- To run it, say its name or tap it on the home screen. The saved steps run again without asking the AI, so it is fast.
- Say it with a change (*"my tea, but with black tea"*) and the AI does the task with the routine as its guide.
- Passwords are never saved. Where one is needed, the AI takes over and asks you.
- See and delete routines in the phone's **Settings**.

### An AI on your own PC (experimental)

With Ollama, LM Studio, llama.cpp or Jan, pictures of your screen never leave the PC and there are no daily limits. You need a strong graphics card (about 12 GB of video memory for the models below).

1. Install [Ollama](https://ollama.com) or [LM Studio](https://lmstudio.ai) and download a model that can see pictures, for example `gemma3:12b` or `qwen2.5vl:7b`.
2. Set its context length to 16384 or more. With less it forgets half of the question.
3. Start it. In the JARVIS window choose **Talking and AI → An AI on this PC → Set up**, press **Search**, pick the model and press **Use this model**.

Your own AI cannot listen. To talk to JARVIS, add a Gemini key too: it then gets your voice and nothing else.

## Paid AI

1. In the JARVIS window open **Talking and AI** and press **Add key** next to the service.
2. Its page has buttons for the billing page and the key page. A key needs credit on that account; an app subscription such as ChatGPT Plus is billed separately. Set a spending limit there: every step of a task is one request with a picture of your screen.
3. Choose a model, paste the key and press **Save**. JARVIS asks the company whether the key is right, which costs nothing.

JARVIS asks the paid services first and your free keys only when they cannot answer. Gemini, if you have it, always gets the voice. Claude cannot listen, so for talking add a free Gemini key as well. If Claude's safety check stops a request, Anthropic lets another Claude model answer it.

For **Another AI service**, choose or paste its address (its website calls it *base URL*), paste the key, press **Search**, and choose a model that sees pictures. Without pictures JARVIS still works, but it finds less.

To change only the model later, press **Change** and leave the key field empty. **Remove** deletes the key from this PC; to be sure that it is dead, delete it on the company's website too.

## If something goes wrong

| Problem | Fix |
|---|---|
| Phone says *Can't reach your PC* | Is the PC on and awake, and is JARVIS running there? The window's **Settings** say how phones reach it. Both need internet, or the same Wi-Fi. |
| The PC shows no QR code, only *No connection to the service* | The PC has no internet, or a VPN, a firewall or the network of an office blocks it. Another network (a phone's hotspot) is the quickest test. Or press **Use the same Wi-Fi instead** and use the Android app. |
| Setup says it *was opened as administrator* | Close it and double-click the file normally, or open PowerShell without *Run as administrator*. If this comes again, your Windows account runs everything as administrator: use a normal account. |
| *This code comes from an older JARVIS* | Install the newest version on the PC, then scan again. |
| QR code expired | Press **New code** (codes last 2 minutes). |
| Phone went back to the pairing screen | It was removed on the PC, or JARVIS was reinstalled. Pair again. |
| Commands fail with a clock message | Turn on automatic date & time on the phone and the PC. |
| Voice says *Could not upload the recording to the PC (…)* | The text in brackets says why. Check the phone shows **Connected**, then try again; if it keeps happening, send that text to whoever set JARVIS up. |
| *Gemini is overloaded* or *rate limit* | Google's free models are busy. JARVIS already tried its backup models; wait a minute and try again. |
| *Gemini rejected the API key* or *OpenRouter rejected the API key* | In the JARVIS window open **Talking and AI**, press **Change**, copy the whole key again and press **Save key**. |
| *Your … account has no credit left* | The key is right, but the account has no money on it. Add credit on the company's billing page. |
| *… has no model … for this key* | Press **Change** and choose another model. |
| *Your OpenRouter privacy settings block its free models* | Allow free models at https://openrouter.ai/settings/privacy. |
| *Today's free OpenRouter requests are used up* | OpenRouter allows 50 free requests a day (1,000 once you have bought 10 credits). They start again at midnight UTC. Adding a free Gemini key as well gives you more. |
| *I can't see the PC's screen* | The PC is locked or asleep. Unlock it and try again. |
| Something else on the PC doesn't work | Open PowerShell in the JARVIS folder and run `.\jarvis-desktop.exe doctor`: it shows which Windows features work. |
| JARVIS remembers something wrong | Say *"forget my …"*, or run `.\jarvis-desktop.exe memories` and `.\jarvis-desktop.exe memories forget <number>`. |
| A routine does the wrong thing | Delete it in the phone's **Settings**, do the task once more and save it again. |
| *Your own AI* does not answer or forgets things | Is Ollama or LM Studio running? Is its context length at least 16384? A small model may be too weak: try a bigger one, or use Gemini. |
| Lost or old phone | In the JARVIS window open **Devices** and press **Remove** next to it. |
| *This desktop runs on Wayland* (Linux) | Sign out, choose the X11 or Xorg session on the sign-in screen and sign in again. See [On a Linux PC](#on-a-linux-pc). |
| JARVIS sees nothing or does not click (Mac) | Look at **Home** in the JARVIS window: it shows what macOS still wants you to allow. See [On a Mac](#on-a-mac). |
| Uninstall | Windows Settings → Apps → JARVIS → Uninstall. On Linux: `sudo apt remove jarvis-desktop`. On a Mac: drag JARVIS from Applications to the Bin. |

Privacy: while an AI task runs, screenshots and the text of the window in front are sent to the AI services you added a key for: Google Gemini, OpenRouter and the company that runs the chosen model, or the paid service. Free OpenRouter models may be run by companies that store and train on what they receive. On the free tier Google may use them to improve its products. Close anything private before giving JARVIS a task. With an AI on your own PC, the screen goes only to that AI.
