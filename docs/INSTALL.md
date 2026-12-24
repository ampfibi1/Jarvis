# Install JARVIS

You need a Windows 10/11 PC, an Android phone, and a Google account. It takes about 10 minutes. After that, the phone controls the PC from anywhere (home Wi-Fi, mobile data, a different city). Only phones you pair can control it.

> These are personal, unsigned builds. Windows and Android will warn you before installing; that is expected. Please report anything that goes wrong.

Downloads: **https://github.com/ampfibi1/Jarvis/releases/latest**

## On the PC

1. Download **JARVIS-Setup.exe** and double-click it.
   - If Windows says *"Windows protected your PC"*: click **More info → Run anyway**.
   - It installs for your user only (no admin needed) and opens JARVIS when done. JARVIS also starts by itself when you sign in to Windows.
2. The JARVIS window walks you through three steps (the bar at the top shows where you are):
   - **AI key**: choose **Google Gemini** (best for voice and Bangla) or **OpenRouter** (free models from many companies). The next page shows how to get that key, with buttons for the right websites. Paste it and press **Save key**; JARVIS checks it first. You can add the other one later under **AI keys**, and then one takes over when the other is busy.
   - **Connect**: press **Connect**.
     - If Tailscale is not installed, JARVIS downloads it (only if it is signed by Tailscale) and starts the installer: click **Yes** when Windows asks.
     - A browser page opens: sign in to Tailscale (Google is fine). Use the **same account on the phone** later.
     - If a page asks you to enable HTTPS or Serve, click to approve, then press **Connect** again.
     - JARVIS moves on only when your phone can really reach the PC.
   - **Phone**: a QR code appears (it works for 2 minutes; **New code** makes another).
3. After pairing, the window becomes a dashboard: status, **STOP / Resume**, your phones (**Remove**, **+ Add another phone**) and settings.

When you close the window, JARVIS asks whether to keep running in the background (choose **Yes** so your phone keeps working). It also starts by itself when you sign in to Windows.

## On the phone

1. Download **JARVIS-Android.apk** from the releases page and open it. Allow *Install unknown apps* if asked; if Play Protect warns, tap **More details → Install anyway**.
2. Open JARVIS. It walks you through two steps:
   - **Step 1, Tailscale:** tap **Install or open Tailscale**, install it, sign in with the **same account** as the PC, and turn it on until it says Connected. Come back and tap **Done**.
   - **Step 2:** tap **Scan QR code**, point at the QR code on the PC, check it says **✓ PC found**, and tap **Pair**.

Done. The phone shows **Online**. If it says it can't reach the PC, it shows a button to open Tailscale and a **Check again** button.

## Using it

- **Tap the round button and just talk** (English, Bangla or Banglish), e.g. *"open Edge and search weather in Dhaka"*, *"notepad khulo ar likho ami bhalo achi"*. When you stop speaking, JARVIS does it on the PC while you watch the screen on your phone, then says what it did and listens again. Tap the button again to end; it also stops listening after 15 seconds of silence.
- JARVIS says *"I need your OK"* and shows an **Approve** card before it sends, submits, deletes or opens a website. Nothing like that happens without your tap.
- **⌨️** lets you type an instruction instead.
- **Tap the PC screen** (or **Remote control**), then **Take control** to drive the PC yourself, like AnyDesk. The AI pauses while you have control.
  - **Touchpad** under the screen, like a laptop's: drag one finger to move the mouse (an orange dot shows where it is), tap to click, tap with two fingers to right-click, drag two fingers up or down to scroll. The picture refreshes right after each click or scroll.
  - **Left click / Double / Right click** buttons under the pad click where the orange dot is.
  - You can still tap the picture itself to click there, use **Scroll up/down**, type text, Enter, Backspace, arrows, Esc, Tab, and Copy/Paste/Undo/Select all.
  - **⛶ Full screen** shows only the PC screen (turned sideways; **Rotate** to change). While you have control, the whole picture works as the touchpad.
- **STOP** (red) is always on screen. On the PC: the STOP button in the window, or **Ctrl+Alt+Shift+S**. Saying *"stop"* or *"থামো"* also works.

## If something goes wrong

| Problem | Fix |
|---|---|
| Phone says *Can't reach your PC* | Open Tailscale on the phone: Connected, same account as the PC? Is JARVIS running on the PC, and does its window show the dashboard (not the Connect step)? |
| PC window is back on the **Connect** step | Phone access was turned off in Tailscale. Press **Connect**. |
| QR code expired | Press **New code** (codes last 2 minutes). |
| Phone went back to the pairing screen | It was removed on the PC, or JARVIS was reinstalled. Pair again. |
| Commands fail with a clock message | Turn on automatic date & time on the phone and the PC. |
| Voice says *Could not upload the recording to the PC (…)* | The text in brackets says why. Check the phone shows **Connected**, then try again; if it keeps happening, send that text to whoever set JARVIS up. |
| *Gemini is overloaded* or *rate limit* | Google's free models are busy. JARVIS already tried its backup models; wait a minute and try again. |
| *Gemini rejected the API key* or *OpenRouter rejected the API key* | In the JARVIS window press **AI keys → Change key**, copy the whole key again and press **Save key**. |
| *Your OpenRouter privacy settings block its free models* | Allow free models at https://openrouter.ai/settings/privacy. |
| *Today's free OpenRouter requests are used up* | OpenRouter allows 50 free requests a day (1,000 once you have bought 10 credits). They start again at midnight UTC. Adding a free Gemini key as well gives you more. |
| *I can't see the PC's screen* | The PC is locked or asleep. Unlock it and try again. |
| Something else on the PC doesn't work | Open PowerShell in the JARVIS folder and run `.\jarvis-desktop.exe doctor`: it shows which Windows features work. |
| JARVIS remembers something wrong | Say *"forget my …"*, or run `.\jarvis-desktop.exe memories` and `.\jarvis-desktop.exe memories forget <number>`. |
| Lost or old phone | In the JARVIS window, press **Remove** next to it. |
| Uninstall | Windows Settings → Apps → JARVIS → Uninstall. |

Privacy: while an AI task runs, screenshots and the text of the window in front are sent to the AI services you added a key for: Google Gemini, or OpenRouter and the company that runs the chosen model. Free OpenRouter models may be run by companies that store and train on what they receive. On the free tier Google may use them to improve its products. Close anything private before giving JARVIS a task.
