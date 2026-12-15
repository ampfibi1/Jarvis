# Install JARVIS

You need a Windows 10/11 PC, an Android phone, and a Google account. It takes about 10 minutes. After that, the phone controls the PC from anywhere (home Wi-Fi, mobile data, a different city). Only phones you pair can control it.

> These are personal, unsigned builds. Windows and Android will warn you before installing; that is expected. They have not yet been tested on a real PC or phone, so please report anything that goes wrong.

Downloads: **https://github.com/ampfibi1/Jarvis/releases/latest**

## On the PC

1. Download **JARVIS-Setup.exe** and double-click it.
   - If Windows says *"Windows protected your PC"*: click **More info → Run anyway**.
   - It installs for your user only (no admin needed) and opens JARVIS when done. JARVIS also starts by itself when you sign in to Windows.
2. In the JARVIS window:
   - **1. Gemini API key**: click *Get a free key*, sign in with Google, click **Create API key**, copy it, paste it into JARVIS, and press **Save**.
   - **2. Internet connection**: press **Connect**.
     - If Tailscale is not installed, JARVIS downloads it (only if it is signed by Tailscale) and starts the installer: click **Yes** when Windows asks.
     - A browser page opens: sign in to Tailscale (Google is fine). Use the **same account on the phone** later.
     - If a page asks you to enable HTTPS or Serve, click to approve, then press **Connect** again.
     - When it shows **✓ Phone address: https://…ts.net**, the PC is ready.
   - **3. Phone**: press **Pair a phone**. A QR code appears for 2 minutes.

Keep the JARVIS window open (minimizing is fine). Closing it stops JARVIS.

## On the phone

1. Download **JARVIS-Android.apk** from the releases page and open it. Allow *Install unknown apps* if asked; if Play Protect warns, tap **More details → Install anyway**.
2. Open JARVIS. It walks you through two steps:
   - **Step 1, Tailscale:** tap **Install or open Tailscale**, install it, sign in with the **same account** as the PC, and turn it on until it says Connected. Come back and tap **Done**.
   - **Step 2:** tap **Scan QR code**, point at the QR code on the PC, check it says **✓ PC found**, and tap **Pair**.

Done. The phone shows **Online**. If it says it can't reach the PC, it shows a button to open Tailscale and a **Check again** button.

## Using it

- **Hold the mic** and speak in English, Bangla or Banglish (*"open Edge and search weather in Dhaka"*, *"notepad khulo ar likho ami bhalo achi"*). Check the text, tap **Send**.
- JARVIS asks you to **Approve** before it clicks, presses Enter, or opens a website.
- **Screen** shows the PC. **Take control** lets you tap, type and scroll yourself.
- **STOP** (red) is on every screen. On the PC: the STOP button in the window, or **Ctrl+Alt+Shift+S**.

## If something goes wrong

| Problem | Fix |
|---|---|
| Phone says *Can't reach your PC* | Open Tailscale on the phone: Connected, same account as the PC? Is the JARVIS window open on the PC? |
| QR code expired | Press **Pair a phone** again (codes last 2 minutes). |
| AI tasks fail | Paste the Gemini key again and press Save. Free keys have per-minute limits; wait a minute and retry. |
| Lost or old phone | In the JARVIS window, press **Remove** next to it. |
| Uninstall | Windows Settings → Apps → JARVIS → Uninstall. |

Privacy: while an AI task runs, screenshots of the screen are sent to Google Gemini. On the free tier Google may use them to improve its products. Close anything private before giving JARVIS a task.
