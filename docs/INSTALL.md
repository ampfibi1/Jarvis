# Install JARVIS (download and click)

You need: a Windows 10/11 PC, an Android phone, a free Google account (for the Gemini key) and a free Tailscale account. About 15 minutes.

> These are personal, unsigned builds. Windows and Android will warn you before installing; that is expected. Nothing here has been tested on a real PC or phone yet, so please report anything that goes wrong.

## 1. Download both apps

1. Open the latest release: **https://github.com/ampfibi1/Jarvis/releases/latest**
2. Download **JARVIS-Windows.zip** (on the PC) and **JARVIS-Android.apk** (on the phone).

No release yet? Open **https://github.com/ampfibi1/Jarvis/actions/workflows/build.yml**, click the newest green run, and download **JARVIS-Windows** and **JARVIS-Android** under *Artifacts* (you must be signed in to GitHub; each comes as a .zip, so unzip the APK first).

## 2. Get a free Gemini API key

1. Go to **https://aistudio.google.com/app/apikey**, sign in, click **Create API key**, and copy it.
2. Keep it private. You will paste it once into JARVIS on the PC. It never goes to the phone.

## 3. Install Tailscale on both devices (private connection)

1. PC: install from **https://tailscale.com/download/windows** and sign in.
2. Phone: install **Tailscale** from the Play Store and sign in with the **same account**.
3. In the Tailscale admin page (**https://login.tailscale.com/admin/dns**) make sure **MagicDNS** is on and click **Enable HTTPS** if offered.

Only your own devices can reach JARVIS through Tailscale; nothing is opened to the internet.

## 4. Set up the PC

1. Right-click **JARVIS-Windows.zip** → **Extract All…** → pick a folder you keep (e.g. `Documents\JARVIS`).
2. Open the folder and double-click **Start JARVIS.bat**.
   - If Windows shows *"Windows protected your PC"*, click **More info → Run anyway**.
   - Do **not** run it as administrator (it refuses).
3. The first time, it asks:
   - **Gemini API key**: paste it (it stays hidden) and press Enter. It is saved in Windows Credential Manager.
   - **Turn on Tailscale Serve?** type `y` and press Enter.
   - It shows **"Your phone will connect to: https://your-pc.your-tailnet.ts.net"**. Note this address.
4. Leave this black window open: that is JARVIS running. Closing it stops JARVIS.

Optional: double-click **Start at logon.bat** so JARVIS starts by itself whenever you sign in to Windows (run `Start at logon.bat remove` to undo).

## 5. Install the phone app

1. Open **JARVIS-Android.apk** on the phone. Allow *Install unknown apps* for your browser or file manager when asked.
2. If Play Protect warns, tap **More details → Install anyway**.
3. Open Tailscale on the phone and make sure it is **Connected**.

## 6. Pair the phone with the PC

1. On the PC, double-click **Pair phone.bat**. It shows an 8-character code (valid 2 minutes) and the PC address.
2. On the phone, open JARVIS → **Pair**: enter the PC address (`https://…ts.net`), the code, and a name for the phone → **Pair**.
3. The badge at the top should say **Online**.

## 7. Use it

- **Hold the mic**, speak in English, Bangla or Banglish (e.g. *"open Edge and search weather in Dhaka"*, *"notepad khulo ar likho ami bhalo achi"*), release, check the text, tap **Send**.
- Approve or reject the cards JARVIS shows before it clicks, presses Enter or opens a website.
- **Screen** shows your PC; **Take control** lets you tap, type and scroll yourself.
- **STOP** (red) is on every screen. On the PC, press **Ctrl+Alt+Shift+S** or double-click **Stop JARVIS.bat**.

## Fixing problems

| Problem | Fix |
|---|---|
| Phone says Offline | Tailscale connected on both? Black JARVIS window still open? Run **Setup.bat** and answer `y` to Tailscale Serve. If Tailscale prints a link to enable Serve, open it, approve, and run Setup.bat again. |
| "Gemini is not configured" / AI tasks fail | Run **Setup.bat** and paste the key again. Free keys have per-minute limits; wait a minute and retry. |
| Pairing code rejected | Codes last 2 minutes and allow 5 tries. Run **Pair phone.bat** again. |
| Lost phone | On the PC run `jarvis-desktop.exe devices` and `jarvis-desktop.exe devices revoke <id>` in this folder. |
| Want a different Gemini model | Edit `%LOCALAPPDATA%\Jarvis\settings.env` and add `GEMINI_TEXT_MODEL=<model id>`. |

Privacy: while an AI task runs, screenshots of your screen are sent to Google Gemini. On the free tier Google may use them to improve its products. Close anything private before giving JARVIS a task.
