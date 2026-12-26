# Privacy

JARVIS is a free, open-source program. It has no accounts, no advertising, no tracking and no usage statistics. The people who make JARVIS receive nothing from your PC or your phone.

## What stays on your PC

- Your AI key, in the password store of the PC: the Windows Credential Manager, GNOME Keyring or KWallet on Linux, or the Keychain of a Mac.
- The devices you paired, your recent tasks, what you asked JARVIS to remember, your routines, your settings, and a log of what JARVIS did. The log holds no pictures, and typed text only as its length.
- On the phone or in its browser: the key of the pairing, an AI key if you added one there, your language and similar settings.

**Remove** in the JARVIS window ends a pairing at once. Settings and history are in `%LOCALAPPDATA%\Jarvis`, on Linux in `~/.local/state/jarvis`, on a Mac in `~/Library/Application Support/Jarvis`; the version from the Microsoft Store keeps them in the app's own folder, which Windows deletes together with the app.

## What leaves your PC, and to whom

- **The AI you chose** (Google Gemini, OpenRouter and the company behind the model, or a paid service whose key you added: Claude, OpenAI, Grok or another one). While a task runs, it gets your instruction, pictures of the screen and text from the windows. When you talk, it gets the recording of what you said. JARVIS sends this with your own key, under that company's terms: [Google](https://ai.google.dev/gemini-api/terms), [OpenRouter](https://openrouter.ai/privacy), [Anthropic](https://www.anthropic.com/legal/commercial-terms), [OpenAI](https://developers.openai.com/api/docs/guides/your-data), [xAI](https://x.ai/legal). With several keys, any of these services may get it: when one cannot answer, the next is asked. The recommended Claude model keeps requests for 30 days. On free plans the company may keep it and train on it, so close private things first. Before you add a key and start a task, nothing is sent. With an AI on your own PC it stays there; speech can still need one of the services above.
- **Your paired devices.** They see the PC's screen and your tasks. What they exchange with the PC is encrypted from end to end.
- **The relay**, a small server that connects the phone with the PC when they are not in the same place. It passes on encrypted messages, cannot read them, and stores neither messages nor logs. It runs at Cloudflare, which like any network company sees the internet addresses of both sides. You can run your own.
- **The speech recognition of your phone or browser.** To show your words while you speak, the phone's own recognition writes them down. Depending on the phone, Apple or Google gets the sound for that. Settings → Talking turns it off.
- **The AI key on your phone,** if you add one: your questions go from the phone straight to that service (Google Gemini or OpenRouter).
- **The voice of your phone or browser.** Answers are read aloud by the device; some browsers send the text to their maker for that.
- **The look for a new version.** The PC program asks GitHub a few times a day which version is the newest, and downloads it there. The Android app asks the server of the relay, and gets small updates from it. Neither says who you are. The update part of the Android app sends a random number with its question; the server neither reads nor keeps it. Both companies, GitHub and Cloudflare, see the internet address, as with any visit.
- **Reports you write.** "Report a bad answer" only opens a page on GitHub in your browser. JARVIS adds nothing to it, and what you send there is public.

## On Linux

To read the names of buttons, JARVIS switches on the accessibility interface of your desktop, as a screen reader does. Other programs of your account can then read it too. The ball and the note of JARVIS are part of the pictures of the screen that the AI gets.

## On a Mac

macOS asks you before JARVIS may see the screen, use the mouse and the keyboard, or listen. You can take each of these back in System Settings → Privacy & Security.

## Microphone and camera

The microphone is on only after you press the talk button or Ctrl+Alt+J (Control+Option+J on a Mac), and off when the conversation ends. The camera is used only to scan the pairing code; its picture is not kept or sent.

## Children

JARVIS controls a PC and is not made for children.

## Questions

[Ask here](https://github.com/ampfibi1/Jarvis/issues). Changes to this page are visible in its [history](https://github.com/ampfibi1/Jarvis/commits/main/docs/PRIVACY.md). The technical details are in [SECURITY.md](SECURITY.md).
