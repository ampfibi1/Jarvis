# Simple spoken commands run at once

Date: 2026-12-28. Status: approved by the owner on 2026-12-28.

**(D)** = decided by the owner. **(C)** = a call made while writing this, open to correction.

## Why

"Open Facebook" should open Facebook in the default browser at once (D). Today it does not:

| Step | Time in the log of the owner's PC |
|---|---|
| Waiting for silence | 1.2 s, fixed |
| Writing the words down online | 2.0 s in the middle, 1 in 5 took 3.7 s or more |
| The AI looks at the screen and decides | often 3 to 10 s, sometimes over 30 s |

All 6 tries to open a website also failed: the default browser there is Vivaldi, and on Windows
JARVIS hands an address only to Chrome or Edge.

## Goals

1. A simple command starts within about 1 second after the last word. The page then loads as fast
   as it loads. (C, from "instantly")
2. A pause of about half a second ends a simple command. Whoever goes on talking gives one longer
   task: "open Facebook and write to Sam" does not open Facebook first. (D)
3. Websites open in the person's own default browser, whichever it is. (D)
4. Everything that is not a simple command works as before. (C)

## Not goals

- Faster long tasks. The AI still looks at the screen for each step.
- A listener on the PC for other languages than English. They go online, but save the AI step.
- New settings.

## Approaches

1. **A small listener inside JARVIS, with the online AI behind it.** Chosen (D). About 1 s, and it
   does not depend on Google. Costs a download of 41 MB and 121 MB of memory while in use.
2. **Only send the recording online sooner.** All languages and no download, but 2.5 to 3 s, and
   slow whenever Google is. It stays as the way for everything the listener does not know.
3. **Send the microphone online while the person speaks.** Fast in many languages, but the sound
   leaves the PC all the time, and the free limits are unclear.

## What the test on the owner's PC showed

Vosk with its small English model, on sentences spoken by the voices of Windows:

| | Result |
|---|---|
| Simple commands understood, with background noise | 71 of 72 |
| Ordinary sentences wrongly taken for a command | 0 of 48 |
| Sentences made to sound nearly the same | 9 of 48: "open face", "open the book" (once), "open new tube", "open the mail" |
| Time to the result after the pause | 5 to 14 ms |
| Starting it | 0.4 s |

Not tested: real voices, accents, and real rooms. A command that is not recognised goes online, so
an accent costs time, not function. The owner tries it with their own voice before it is released.

## How it works

**Listening at the PC**

- While somebody talks, the listener hears the same sound as the recording. It knows only the
  simple commands: the opening words with the names of the sites and of the installed apps, and the
  English fixed phrases JARVIS has already. Everything else is "unknown".
- After 0.5 s of quiet: if the whole sentence is one simple command, it runs. If not, the recording
  goes online at once, while JARVIS goes on listening until the usual 1.2 s. If the person
  continues, that answer is thrown away. At most one such early try per sentence, to spare the free
  limits. (C)
- The listener starts with the conversation and is let go 5 minutes after it. (C)
- If it cannot start, for example because the memory is full, everything goes online. (C)

**The command**

- It takes the same way as every other one: rules, STOP, handover, log. It only skips the AI.
- Sites come from a fixed list of well-known names with fixed https addresses. They open without an
  OK: the address is not made by the AI, so nothing can leak through it. The AI's own choice of an
  address is still checked as before. (C)
- "Open WhatsApp", "open Spotify" and a few more that people mostly use as a program (Discord,
  Telegram, Slack, Zoom) open the program if it is installed, else the website. Facebook,
  YouTube, Google and Gmail are always the website. (C)
- Opening an installed app by its exact name needs no OK any more when the person said or typed
  exactly that. Other AI programs can also give JARVIS tasks (MCP), and look like text typed at
  the PC. So this holds for what is said, and for what comes from a phone. Blocked programs stay
  blocked. (C)
- The page opens first; "Done" is said afterwards.

**Related names**

- JARVIS finds the installed apps by itself at every start (149 usable ones in 1.5 s on the owner's
  PC) and makes the commands to open them. Each app also gets the names people really say, so
  nobody has to know the exact one: "file", "my files" and "folder" open File Explorer, "Microsoft
  Word" and "MS Word" open Word, "my ChatGPT" opens ChatGPT. (D)
- This has to work on anybody's computer, with whatever is installed there. Nothing may be made for
  the owner's PC. (D)
- As soon as an AI is connected, JARVIS gives it the numbered list of the apps on this PC ("1. File
  Explorer, 2. Word, ...") in the background. The AI answers with the names people say for each
  number. JARVIS checks them and keeps them on the PC, so opening an app never waits for the AI. (D)
- Only apps without names yet are asked about: once for all, then only for newly installed ones. The
  user's own AI on the computer is asked if there is one, and then nothing goes online. The AI
  services already see these app names in every task. (C)
- Without an AI, or until it has answered, a short built-in list for common apps and rules for all
  others are used: without the maker ("Microsoft", "Google"), without the year or version. (C)
- Order: the app's exact name, the built-in list, the AI's names, the rules. So the AI, or an app
  with a misleading name, can never take a name away from another app. (C)
- If a name fits two apps, the exact name wins; if none is exact, the AI decides as today. Only
  "file" and "files" always mean File Explorer, also where an app called "Files" is installed. (C)
- "Open browser" opens the default browser. Today it opens Edge. (C)
- ChatGPT and Claude open the program if it is installed, else the website. (C)

**The default browser**

- JARVIS asks the system which browser is the default one and may hand it an https address, on
  Windows, Linux and Mac. This also repairs the AI's own website steps in Vivaldi and others.

**The phone**

- It writes the words down while they are spoken, and then waits 1.1 s. If the words so far are a
  simple command, it waits 0.5 s.

**Other languages**

- After the words come back from the online AI, "facebook kholo", "ফেসবুক খোলো", "abre facebook" and
  the like in the languages JARVIS offers also skip the AI that looks at the screen: about 2.5 to
  3 s in all. (C)

## Added by the owner on 2026-12-28

- The focus is speed, on the PC and on the phone, not more languages. (D)
- Whatever language is spoken, the task is done in English: the online service that writes the
  words down also gives them in English, in the same answer, so nothing waits for a translation. (D)
- What a person says needs no OK, also to send, pay or delete: "he just gives the instruction, and
  JARVIS will do that". (D) The AI may not use JARVIS's own window or a terminal. It asks only before it
  keeps a fact or a routine that nobody asked it to keep. (C)
- "Search cats on YouTube" and the like open the results without the AI. (C)
- When the AI only has to open something, it is asked once and not three times; and a task whose
  proof is new on the screen is not looked at again. (C)

## Constraints

- Vosk 0.3.44, because it is the last with ready-made files for Windows, Linux and both kinds of
  Mac. Vosk and the model are under Apache 2.0 and go into `THIRD_PARTY_NOTICES.md`.
- Vosk itself comes with the setup file, which grows by about 12 MB on Windows. The English model is
  fetched once, when somebody first talks at the PC, and checked against a fixed SHA-256. Until it
  is there, and without internet, JARVIS works as today. (C)
- The listener keeps no sound and writes no words into the log, only whether a command was
  recognised here or online, and how long it took.
- No sound from a real person in the tests or in the repository.

## How we know that it works

- A test with sound files measures the time from the last word to the start of the browser: 1 s or
  less on the owner's PC.
- The sentences above are repeated as tests; no ordinary sentence may start a command.
- The owner says 10 commands of their own.

## Left to the builder

How the listener is fed, where the site list lives, how the phone knows the simple commands, and
the wording of the one line that tells about the download.
