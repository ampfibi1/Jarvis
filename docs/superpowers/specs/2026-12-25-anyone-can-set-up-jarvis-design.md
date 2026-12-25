# Anyone can set up JARVIS alone

Date: 2026-12-25. Status: approved by the owner on 2026-12-25, together with putting the relay online.

**(D)** = decided by the owner. **(C)** = a call made while writing this, open to correction.

## Why

JARVIS is for the owner and for anyone else (D). Today somebody in the owner's family would need the owner's help to set it up (D). As long as that is true, few people will use it, whatever it can do.

Three things stand in the way:

1. **The AI key comes first.** The window shows the QR code only after a key from Google or OpenRouter was saved, although seeing and controlling the PC from the phone needs no AI.
2. **Too many questions.** JARVIS asks before every AI click and every text box it fills in.
3. **Warnings.** Windows warns about the installer because it is not signed.

## What success looks like

- A person who is not technical goes from the download to controlling their PC without help. The test: somebody from the owner's family or friends does it while the owner only watches. (C)
- From the end of the installation to the live PC screen on the phone: under 2 minutes. (C)
- "Work out 15 percent of 2,340" asks for one OK, not one for each button. (C)

## Goals

1. Install, scan, control. AI is turned on later, when it is first needed. (D)
2. JARVIS asks once per app in a task, and always before risky steps. (D)
3. Windows users install JARVIS from the Microsoft Store without a warning. (D)
4. The phone needs no installation: the browser version is the main way, the Android app is an extra. (C)

## Not goals

- New abilities (wake word, schedules, macOS and so on). First the ones that exist have to be easy to reach.
- An AI that the owner pays for. It could cost a lot, strangers could misuse it, and pictures of other people's screens would go through the owner's account.
- A new look. The design confirmed on 2026-12-25 stays.

## What would make this a failure even if it works

- Fewer questions that let a web page or a document make JARVIS do harm.
- A key, a password or a picture of the screen that reaches the owner or the relay in readable form.
- A setup that is only easy when somebody explains it.

## Approaches

**Setup**

| | Trade-off |
|---|---|
| **AI later (chosen, D)** | Everybody gets a working remote control at once. Talking still needs one more step |
| AI included | No step at all, but the owner pays, and it can be abused |
| Better instructions only | Little work, but the hardest step stays first |

**How often JARVIS asks**

| | Trade-off |
|---|---|
| Every click (today) | Safest, but slow |
| **Once per app (chosen, D)** | One OK for each app in a task. Something bad on the screen cannot send JARVIS to another app |
| Only risky steps | Fastest, but a bad web page could use harmless-looking clicks |

**Warnings on Windows**

| | Trade-off |
|---|---|
| **Microsoft Store (chosen, D)** | Free for one person, Microsoft signs it. It can be refused |
| SignPath | Free for open source, but by application, and no independent proof was found that the warning goes away |
| A bought certificate | About 150 to 300 US dollars a year, and the warning may stay for some time |

## 1. Install, scan, control

**On the PC**

- After the installation the window shows one thing: "Scan this with your phone's camera", with the QR code. The two numbered steps are gone.
- No other question appears on the way. The direct connection on the home Wi-Fi, which makes Windows ask about its firewall, stays off until the person switches it on, as today.
- When a phone is paired, the window closes and the water ball stays, as today.
- AI keys move to the dashboard as "Talking and AI: off / on". Nobody with a saved key sees a change.

**On the phone**

- After pairing: the live screen, Take control, the keyboard and STOP. All of this works without AI.
- Without AI the talk button is still there. Tapping it opens one card: "To talk to JARVIS, turn on free AI. It takes about 2 minutes on your PC." with **Turn on** and **Not now**. A typed request that needs AI opens the same card. Typed requests that need no AI ("open Notepad") just run. (C)
- **Turn on** opens the right page of the JARVIS window on the PC. The key is never typed on or sent to a phone. (C)
- When AI is on, the card closes by itself and the phone says "You can talk now".

**Turning on AI**

- Google Gemini stays the first choice, because voice works best there. (C)
- Before building, a small throwaway test answers: can a person sign in to OpenRouter and press one button, instead of copying a key, with a free account? And does voice work well enough there?
  - Both yes: this becomes the first choice.
  - Sign-in yes, voice no: it is offered as "typing only".
  - Sign-in no: the pages of today stay.
- What goes to the AI company is said on this page before the key is saved, as today.

## 2. One OK per app

- The first time JARVIS wants to click or type in an app during a task, the phone shows: "Let JARVIS work in Calculator for this task?" with the picture as today, and **OK**, **Only this step** and **No**.
- If the app has to be opened first and that needs an OK, the same card covers both: opening it and working in it. (C)
- After OK, JARVIS presses named buttons and fills in boxes in that app without asking, until the task ends. The OK also ends with STOP, when somebody takes control, or when the phone that gave it is lost. (C)
- **It always asks before:** (C)
  - a button whose own name says send, pay, buy, delete, install, accept and so on (the existing list), or that has no name;
  - a click by position, because only the AI says what is there;
  - Enter and Space, unknown websites, saving a fact or a routine;
  - every click in Windows Settings, Windows Security and installers.
- **In a browser** the OK is for one website, not the whole browser. JARVIS reads the address from the browser itself. If it changes, or cannot be read, JARVIS asks again. (C)
- The program is recognised by the checks that exist today (name and, for built-in apps, folder), never by what the AI says.
- A switch in the settings on the PC: "Ask before every click". New and existing users start with once per app. (C)
- Routines, and tasks from other AI tools, follow the same rule. The audit log records each OK and what was done under it.
- The guides say plainly that the list of risky words can miss an unusual button.

## 3. Online and on a real phone

The browser version on the phone comes from the relay, so parts 1 and 4 need it to be online.

- Put the relay on the owner's Cloudflare account and build its address into JARVIS. **Needs the owner's yes at that moment.**
- The owner tests on their own phone: pair, see, control, turn on AI, talk, STOP, away from home over mobile data.
- An own signing key for the Android app. **Needs the owner's yes.**
- New recordings with the new look, then merge and release 0.9.0. **Needs the owner's yes.**
- Then the test with somebody who is not technical.

## 4. Microsoft Store

- First, on the developer's PC and without an account: pack JARVIS in the Store's format (MSIX) and check that everything works. Known differences: starting with Windows, where data is kept, updates come from the Store, and a copy installed the old way must not run at the same time.
- An existing installation keeps its paired phones and keys when the person changes to the Store version. If Windows does not allow that, the window says so and shows the QR code again. (C)
- If this works, the owner creates the free developer account themselves. JARVIS never sees that login.
- The Store needs a privacy page. It goes on the website and says what is sent to which AI company and what the relay can and cannot see.
- The listing says honestly that JARVIS controls other programs and asks first. If Microsoft refuses, the reason decides the next step; SignPath is the second choice.
- The one-line install and the installer stay for people who prefer them.

## Order

1. Setup without AI, and the OpenRouter test
2. One OK per app
3. Online, the owner's phone, release 0.9.0
4. Microsoft Store
5. Only then: posts and the video

1 and 2 are independent of each other. (C)

## Limits that stay

- Everything stays end-to-end encrypted, keys stay on the PC, the AI has no command line, and STOP works everywhere.
- Whoever runs the relay could change the page of the browser version. The app does not have this weakness. `docs/SECURITY.md` says so.
- An outside security review has not been done. It is not part of this plan, and JARVIS must not claim it.

## Left to the builder

Names, layout inside the existing design, how the address is read from each browser, how the OK is stored, and the tests. Every rule in part 2 needs a test that fails without it.
