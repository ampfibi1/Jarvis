# Getting rid of the warnings

Why people see warnings, and what the owner of the project can do. Rules checked in December 2026.

| Device | Without a warning | Needed from the owner |
|---|---|---|
| Windows 10 and 11 | Microsoft Store | A free developer account |
| Android | The browser version: scan the code, then **Install** | Nothing |
| Android, as an app file | Google Play | 25 US dollars once, an identity check, and a test phase |
| iPhone, iPad | The browser version, on the Home Screen | Nothing |
| Mac, Linux, Chromebook, other PCs (as the remote) | The browser version | Nothing |

An installer downloaded with a browser keeps its warning, also with most bought certificates, until enough people have downloaded it. [Microsoft says](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options) that only a package from its Store has none from the first day, and signs it for free.

## Microsoft Store

The build makes the package by itself (**JARVIS-Microsoft-Store** in the build's artifacts) and tests on a fresh Windows that it installs, opens and works.

Once (done in December 2026: the name "JARVIS Voice PC Control" is reserved, and the build uses its values):

1. Open [storedeveloper.microsoft.com](https://storedeveloper.microsoft.com), choose **Individual** and create the account. It is free. Microsoft checks an identity card and a selfie.
2. In Partner Center choose **New product → MSIX or PWA app** and reserve a name. "JARVIS" alone is probably taken, and it is a known name from films, so prepare another, for example "JARVIS Voice PC Control".
3. Open **Product identity**. In this repository, under **Settings → Secrets and variables → Actions → Variables**, add its values:

   | Variable | Value from Partner Center |
   |---|---|
   | `STORE_IDENTITY` | Package/Identity/Name |
   | `STORE_PUBLISHER` | Package/Identity/Publisher |
   | `STORE_PUBLISHER_NAME` | Package/Properties/PublisherDisplayName |
   | `STORE_NAME` | the reserved name |

For each version:

1. Take `JARVIS.msix` from the build of `main` and upload it. The reserved name is lost when nothing is submitted within three months.
2. Privacy policy: `https://github.com/ampfibi1/Jarvis/blob/main/docs/PRIVACY.md`
3. When asked why it needs **runFullTrust**: *"JARVIS is a desktop assistant. It reads the buttons of other windows through UI Automation and clicks and types to do what the user said or sent from a paired phone. The user can stop it at any time, or let it ask before every click. This needs a full-trust desktop app."*
4. Notes for the testers (**Additional Testing Information**): *"No account is needed. Without an AI key: scan the QR code with a phone; it opens a web page that shows the PC. Type 'open notepad' there. With a free Google Gemini key: press 'Use this PC', open 'Talking and AI' and follow the steps, then press 'Talk'. Emergency stop: Ctrl+Alt+Shift+S. Do not run JARVIS as administrator."*
5. Say that the app uses **live generative AI** where the form asks for it. The [Store's rules](https://learn.microsoft.com/en-us/windows/apps/publish/store-policies) (11.16) also want this in the description, and a way to report bad answers: **Settings → Report a bad answer** in JARVIS. Read these reports and act on them.
6. Pictures: PNG, [at least 1366 x 768](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/screenshots-and-images), with invented data only.

Description (the first paragraph has to say what the app depends on, rule 10.2.4):

> JARVIS needs an internet connection and an AI key of your own for spoken and longer tasks. A free key from Google Gemini or OpenRouter is enough; keys for Claude, OpenAI or Grok work too. Simple commands typed on your phone, such as "open Notepad", work without a key.
>
> Say or type what you want, and JARVIS does it on your PC: it opens apps, presses the right buttons, fills in forms and checks that it worked. Use the microphone of the PC, or your phone as a remote from anywhere. The phone needs no app: it scans a code and opens a web page.
>
> You stay in control. The microphone is on only after you press Talk, and Ctrl+Alt+Shift+S stops everything. JARVIS does what you say at once, also when it sends, pays or deletes something. If you want to allow each step first, switch on "Ask before every click".
>
> JARVIS uses live generative AI. Its answers can be wrong, so check important results. While a task runs, pictures of your screen are sent to the AI service you chose. Report a bad answer under Settings.
>
> Free and open source. No account, no advertising, no tracking.

Microsoft can refuse an app. The reason decides what comes next; [SignPath](https://signpath.org) signs open-source installers for free after an application, but their warning goes away only with time.

When it is in the Store, put its link first in the README, `docs/INSTALL.md` and `site/index.html`.

## Android

The APK needs a key of its own; see [Signing the Android app](DEVELOPMENT.md#signing-the-android-app). With that key the build of `main` also makes **JARVIS-Google-Play**, the file Google Play takes. From 2027 on, Android will ask for a verified developer in more and more countries, also for files outside Google Play. The browser version is not affected.
