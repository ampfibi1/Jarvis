# Instant Voice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** "Open Facebook", said at the PC, starts the default browser about 1 second after the last word.

**Architecture:** A fixed list of sites and the names of installed apps become commands that need no AI (`orchestration/instant.py`). At the PC, a small offline listener (Vosk) hears the same frames as the recording and knows only those commands; everything else goes to the online AI, sent already after 0.5 s of quiet. The phone gets the same names from the PC and shortens its own wait.

**Tech Stack:** Python 3.13+, FastAPI, tkinter, Vosk 0.3.44, httpx; Expo / TypeScript on the phone.

**Spec:** `docs/superpowers/specs/2026-12-28-instant-voice-design.md`

## Global Constraints

- Vosk `0.3.44` exactly. Model `vosk-model-small-en-us-0.15`, 41,205,931 bytes, SHA-256 `30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`, from `https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip`.
- A simple command ends after 500 ms of quiet; any other sentence after 1200 ms, as now.
- At most one early online try per sentence.
- The listener is let go 5 minutes after a conversation. If it cannot start, everything goes online and nobody sees an error.
- It is used only when JARVIS's language is unset or English.
- No sound is kept, no words are logged. No sound of a real person in tests or in the repository.
- Sites open only from the fixed list, `https://` only. The AI's own `open_url` is checked as before.
- Blocked programs stay blocked. STOP, handover, manual control and pause work as for every other command.
- No new settings.
- Never run `test_real_*.py` on the owner's PC, never use its microphone, never play sound there. One heavy test group at a time: the PC is short of memory.
- Windows, Linux and both kinds of Mac.

Commands run in `apps/desktop` unless a step says otherwise. `PY` is `.venv/Scripts/python`. Commit with the owner's GitHub no-reply address and the usual co-author line; push nothing.

## Review Focus

1. **"Open Facebook" with a pause in the middle of a longer sentence** ("I told Sam to … open facebook"): the second half alone must not start anything. (Test in Task 4)
2. **Another AI program sends "open X" through MCP:** it is not a person, so a first-time app still asks for an OK. (Task 2)
3. **The model download breaks off, or somebody else's file arrives:** the next start tries again, and nothing half-unpacked is ever loaded. (Task 4)
4. **The default browser is one JARVIS does not know, or comes from the Microsoft Store:** sites still open. (Tasks 1 and 2)
5. **Two answers for one sentence:** the early online answer arrives after the person went on talking; it must never run. (Task 5)

---

### Task 1: The person's own default browser

**Files:**
- Create: `src/jarvis_desktop/security/default_browser.py`
- Modify: `src/jarvis_desktop/runtime.py` (where `AppResolver(load_apps(...))` is made), `src/jarvis_desktop/tools/desktop.py`, `tools/win32.py`, `tools/x11.py`, `tools/mac.py`, `tools/fake.py`
- Test: `tests/test_apps.py`

**Interfaces:**
- Produces: `default_browser() -> AppEntry | None`; `with_default_browser(apps: dict[str, AppEntry], own_file: bool, found: AppEntry | None) -> dict[str, AppEntry]`; `DesktopAdapter.open_page(url: str) -> None`. The fake adapter records `("open_page", url)` in `calls`.

- [ ] **Step 1: Write the failing tests**

```python
VIVALDI = r'"C:\Users\x\AppData\Local\Vivaldi\Application\vivaldi.exe" --single-argument %1'

def test_the_default_browser_is_read_from_its_command():
    entry = browser_from_command(VIVALDI)
    assert (entry.app_id, entry.process_name, entry.accepts_url) == ("vivaldi", "vivaldi.exe", True)

@pytest.mark.parametrize("command", ["", r'"C:\x\powershell.exe" %1', r'"C:\x\notabrowser.exe" "%1"', "%1"])
def test_only_a_known_browser_counts(command):
    assert browser_from_command(command) is None

def test_edge_and_chrome_keep_their_names():
    assert browser_from_command(r'"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" %1').app_id == "edge"

def test_a_list_of_the_persons_own_stays_as_it_is():
    found = browser_from_command(VIVALDI)
    assert "vivaldi" in with_default_browser(dict(WINDOWS_APPS), False, found)
    assert "vivaldi" not in with_default_browser({}, True, found)
```

- [ ] **Step 2: Run them** — `PY -m pytest tests/test_apps.py -q`. Expected: import error for `default_browser`.

- [ ] **Step 3: Implement**

`browser_from_command(command: str) -> AppEntry | None` takes the first quoted path, or the text up to `.exe`. It accepts only names in `BROWSER_PROCESSES`; ids are the program's name without `.exe`, except `msedge` → `edge`. The existing checks of `AppResolver.resolve_executable` (allowed folders, no shells) still decide whether it may start.

`default_browser()`:
- Windows: `HKCU\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice` → `ProgId` → `HKCR\<ProgId>\shell\open\command`.
- Linux: `xdg-settings get default-web-browser` (2 s limit), then the program of that `.desktop` file through `tools/linux_apps.py`.
- Mac: `NSWorkspace.sharedWorkspace().URLForApplicationToOpenURL_`.
- Any error gives `None`.

`open_page` of the three real adapters calls `package.open_page`. Its caller has checked the address.

- [ ] **Step 4: Run** — same command. Expected: all pass. Then `PY -m pytest tests/test_mac.py tests/test_linux.py tests/test_win32_structs.py -q`: all pass.

- [ ] **Step 5: Commit** — "JARVIS knows the default browser, whichever it is".

---

### Task 2: Sites and apps open without the AI

**Files:**
- Create: `src/jarvis_desktop/orchestration/sites.json`, `src/jarvis_desktop/orchestration/sites.py`
- Modify: `orchestration/instant.py`, `orchestration/tasks.py` (`_instant`, `_execute_step`), `orchestration/executor.py` (the list of tools that need control), `tools/schemas.py`, `tools/registry.py`, `security/policy.py`, `packaging/jarvis-desktop.spec` (ship `sites.json`), `packages/protocol/tools.schema.json` (generated by `scripts/gen_protocol_schemas.py`)
- Test: `tests/test_tasks.py`, `tests/test_schemas_policy.py`

**Interfaces:**
- Consumes: `DesktopAdapter.open_page` (Task 1).
- Produces:
  - `sites.Site(site_id: str, url: str, say: tuple[str, ...], programs: tuple[str, ...])`, `sites.all_sites() -> dict[str, Site]`
  - `instant.BEFORE: tuple[str, ...]`, `instant.AFTER: tuple[str, ...]` (the opening words)
  - `instant.names(apps: Collection[str]) -> dict[str, Instant]` (spoken name → what it opens)
  - `match(text, apps, browsers)` keeps its signature
  - tool `open_website` with `OpenWebsiteArgs(site: str)`

`sites.json` holds one object per site: `{"facebook": {"url": "https://www.facebook.com/", "say": ["facebook", "fb", "ফেসবুক", "फेसबुक", "فيسبوك"]}}`. `programs` are app ids that win when installed. The list:

| Kind | Sites |
|---|---|
| Always the website | facebook (www.facebook.com), youtube (www.youtube.com), google (www.google.com), gmail (mail.google.com) |
| Program first | chatgpt (chatgpt.com; "chat gpt", "chat g p t"), claude (claude.ai), whatsapp (web.whatsapp.com), spotify (open.spotify.com), discord (discord.com/app), telegram (web.telegram.org), slack (app.slack.com), zoom (app.zoom.us) |
| Website | notion (www.notion.so), figma, netflix, instagram, messenger (www.messenger.com), x and twitter (x.com), tiktok, linkedin, reddit, pinterest, snapchat (web.snapchat.com), quora, twitch, amazon, ebay, daraz (www.daraz.com.bd), aliexpress, wikipedia, github, gitlab, stackoverflow ("stack overflow"), gemini (gemini.google.com), perplexity, bing, duckduckgo, yahoo, outlook (outlook.live.com), google-drive (drive.google.com), google-docs, google-sheets, google-maps ("maps"), google-calendar, google-photos, google-translate ("translate"), google-meet (meet.google.com), canva, medium, udemy, coursera, khan-academy, duolingo, prime-video (www.primevideo.com), disney-plus (www.disneyplus.com), bbc, cnn, prothom-alo (www.prothomalo.com), cricinfo (www.espncricinfo.com), paypal, dropbox (www.dropbox.com), onedrive (onedrive.live.com), speedtest (www.speedtest.net) |

Where no address is given it is `https://www.<name>.com/`. `say` always holds the plain name. "whatsapp" is also said "what's app". The first four and WhatsApp, Instagram and Messenger also get their names in Bangla, Hindi and Arabic script.

Opening words: `BEFORE = ("open", "open up", "launch", "start", "go to", "abre", "abrir", "abra", "افتح", "kholo")`, `AFTER = ("kholo", "khulo", "khol", "khulun", "open koro", "open karo", "খোলো", "খুলো", "খোল", "খুলুন", "ওপেন করো", "खोलो", "खोलें", "खोलिए", "ओपन करो")`.

- [ ] **Step 1: Write the failing tests**

```python
APPS = {"notepad", "whatsapp", "facebook"}

@pytest.mark.parametrize("said", ["open facebook", "Open Facebook.", "please open facebook", "go to facebook",
    "open facebook.com", "facebook kholo", "ফেসবুক খোলো", "abre facebook", "फेसबुक खोलो", "افتح فيسبوك"])
def test_a_site_opens_in_every_language(said):
    assert (match(said, APPS).tool, match(said, APPS).args) == ("open_website", {"site": "facebook"})

def test_a_program_wins_where_people_use_the_program():
    assert match("open whatsapp", APPS).args == {"app": "whatsapp"}
    assert match("open whatsapp", set()).args == {"site": "whatsapp"}
    assert match("open whatsapp in the browser", APPS).args == {"site": "whatsapp"}

@pytest.mark.parametrize("said", ["open facebook and write to sam", "don't open facebook", "open my facebook messages",
    "facebook", "open", "should i open facebook"])
def test_anything_longer_is_for_the_ai(said):
    assert match(said, APPS) is None

def test_every_site_is_safe():
    for site in all_sites().values():
        OpenUrlArgs(app="edge", url=site.url)  # https, no login data
        assert site.say
    said = [s for site in all_sites().values() for s in site.say]
    assert len(said) == len(set(said))
```

And with the task manager and the fake adapter, in the style of the instant tests in `tests/test_tasks.py`:
- `test_a_site_opens_without_ai_and_without_an_ok`: no provider; "open facebook" by voice ends `completed`; `adapter.calls` holds `("open_page", "https://www.facebook.com/")`; no approval was made.
- `test_an_app_said_by_a_person_needs_no_ok`: a catalogue app, `source="voice"`: no approval. The same from a phone with `source="text"`: no approval.
- `test_an_app_named_by_another_program_still_asks`: `source="text"`, `origin_device=None`, as MCP sends it: one approval is waiting.
- `test_stop_and_manual_control_also_hold_for_sites`: `open_website` gives `AGENT_STOPPED` after STOP and `CONTROL_HELD_BY_HUMAN` during manual control.
- `test_a_site_opens_in_a_browser_nobody_knows`: no window of a known browser appears; the task still ends `completed`, within 3 s of the fake clock.

- [ ] **Step 2: Run them** — `PY -m pytest tests/test_tasks.py tests/test_schemas_policy.py -q`. Expected: the new ones fail, the old ones pass.

- [ ] **Step 3: Implement**

`match` strips the polite words as now, then a trailing `.com`, "dot com", "website", "site" or "in the/my browser" (these force the website), then one opening word before or after, and looks up the rest in `names`. The rest must be the whole name.

The description of the tool names the sites, so the AI can use it in longer tasks too. `open_website(ctx, args)`: unknown site → `INVALID_ARGS`; `ctx.adapter.open_page(site.url)`; then at most `SITE_WAIT_S = 3.0` until a window of `BROWSER_PROCESSES` is in front. Returns `{"site", "focused"}`, or `{"site", "note": "opened"}` without one, never an error.

Policy: `"open_website": (Verdict.ALLOW, Risk.LOW)`. Executor: add it beside `open_url` in the control check.

`_execute_step`: for `open_application` with `actor == "instant"` and (`task.source == "voice"` or `task.origin_device is not None`), `extra` is `None`.

- [ ] **Step 4: Regenerate and run** — `PY ../../scripts/gen_protocol_schemas.py`, then the command of Step 2 plus `tests/test_protocol_contract.py tests/test_one_ok.py tests/test_languages.py`. Expected: all pass.

- [ ] **Step 5: Commit** — "Well-known sites and installed apps open without the AI".

---

### Task 2b: Related names for every app

**Files:**
- Create: `src/jarvis_desktop/orchestration/nicknames.json`, `src/jarvis_desktop/orchestration/nicknames.py`
- Modify: `orchestration/instant.py` (`names`, `match`), `orchestration/tasks.py` (`_instant`: default browser first), `security/catalog.py` (`_slug`), `packaging/jarvis-desktop.spec` (ship `nicknames.json`)
- Test: `tests/test_tasks.py`, `tests/test_apps.py`

**Interfaces:**
- Consumes: `instant.names` (Task 2), `default_browser` (Task 1).
- Produces: `nicknames.related(apps: Collection[str]) -> dict[str, str]` (spoken name → app id). `instant.names` includes them, so the listener and the phone know them too.

The list, for the ids that are installed:

| App | Also said |
|---|---|
| file-explorer; finder on a Mac; nautilus, dolphin, nemo and thunar on Linux | file, files, folder, folders, file manager, explorer, documents folder, my computer, this pc |
| word | microsoft word, ms word, word document |
| excel | microsoft excel, ms excel, spreadsheet |
| powerpoint | microsoft powerpoint, power point, ppt, slides |
| outlook | microsoft outlook |
| chatgpt | chat gpt, gpt, chat g p t |
| visual-studio-code | vs code, v s code, code editor |
| google-chrome, chrome | chrome, google chrome |
| microsoft-edge, edge | edge, microsoft edge |
| settings | windows settings, pc settings, system settings |
| calculator | calc |
| microsoft-teams | teams |
| microsoft-store | store, app store |
| photos | pictures, gallery |
| media-player, vlc-media-player | vlc (only vlc-media-player), video player, music player |
| camera | webcam |
| snipping-tool | screenshot tool |
| task-manager | task manager |
| notepad | note pad, notes |

Rules for all other ids: without a leading `microsoft-`, `google-`, `adobe-`, `windows-`, `hp-`; without a trailing year, version number, `-new`, `-classic` or `-desktop`.

- [ ] **Step 1: Write the failing tests**

```python
HERE = {"file-explorer", "files", "word", "chatgpt", "visual-studio-code", "microsoft-teams", "github-desktop",
        "sticky-notes", "sticky-notes-new", "vivaldi", "edge"}

@pytest.mark.parametrize(("said", "app"), [
    ("open my file", "file-explorer"), ("open files", "file-explorer"), ("open my files", "file-explorer"),
    ("open the folder", "file-explorer"), ("open file explorer", "file-explorer"), ("open the files app", "files"),
    ("open microsoft word", "word"), ("open ms word", "word"), ("open my chatgpt", "chatgpt"),
    ("open chat gpt", "chatgpt"), ("open vs code", "visual-studio-code"), ("open teams", "microsoft-teams"),
    ("open github desktop", "github-desktop"), ("file kholo", "file-explorer"), ("open sticky notes", "sticky-notes")])
def test_people_do_not_say_the_exact_name(said, app):
    assert match(said, HERE).args == {"app": app}

def test_a_name_for_two_apps_is_for_the_ai():
    assert "video player" not in related({"media-player", "vlc-media-player"})

def test_only_installed_apps_have_names():
    assert related({"notepad"}).keys() == {"note pad", "notes"}

@pytest.mark.parametrize("said", ["open my report", "open my file from yesterday", "open the word file about taxes"])
def test_a_document_is_for_the_ai(said):
    assert match(said, HERE) is None

def test_browser_means_the_default_one():
    assert match("open browser", HERE, ["vivaldi", "edge"]).args == {"app": "vivaldi"}

def test_notepad_plus_plus_is_not_notepad():
    found = [("Notepad", "a", ""), ("Notepad++", "b", "")]
    assert set(build_catalog(found)) == {"notepad", "notepad-plus-plus"}
```

- [ ] **Step 2: Run** — `PY -m pytest tests/test_tasks.py tests/test_apps.py -q`. Expected: the new ones fail.

- [ ] **Step 3: Implement.** Order of strength: "file" and "files" → the file manager; the exact name; the list; the rules. Two apps with the same name on the same level: nobody gets it. `match` takes "my" and "the" away in front of a name, and "app" or "software" behind it; "app" and "software" mean the exact name.

- [ ] **Step 4: Run** the same command. Expected: all pass. Then list the names JARVIS makes on the owner's PC from the real Start menu, opening nothing, and read them for mistakes.

- [ ] **Step 5: Commit** — "Apps open by the names people really say".

---

### Task 2c: The connected AI names the apps of this PC

**Files:**
- Create: `src/jarvis_desktop/orchestration/app_names.py`
- Modify: `ai/provider.py`, `ai/gemini.py`, `ai/openrouter.py`, `ai/claude.py`, `ai/compatible.py`, `ai/local.py`, `ai/multi.py`, `ai/fake.py`, `runtime.py`, `orchestration/nicknames.py`, `docs/SECURITY.md`
- Test: Create `tests/test_app_names.py`; modify the test file of each AI service

**Interfaces:**
- Consumes: `nicknames.related` (Task 2b).
- Produces:
  - `AgentProvider.ask(system: str, prompt: str, schema: dict[str, Any]) -> dict[str, Any]` (text only, one JSON object, raises `ProviderError`). `OwnAiFirst` asks the own AI only.
  - `class AppNames(path: Path)`: `known() -> dict[str, tuple[str, ...]]`, `missing(apps: Mapping[str, str]) -> dict[str, str]` (id → shown name), `async learn(provider, apps: Mapping[str, str], language: str | None) -> int`
  - `related(apps, learned: Mapping[str, Sequence[str]] = {})`
  - `ToolContext.app_names: dict[str, tuple[str, ...]]`
- File: `app_names.json` in the data folder, written to a temporary file and renamed.

- [ ] **Step 1: Write the failing tests**
- `test_the_ai_gets_a_numbered_list`: the prompt holds "1. Blender" and "2. DaVinci Resolve"; the answer `{"apps": [{"n": 2, "say": ["video editor", "resolve"]}]}` gives those names to `davinci-resolve`.
- `test_any_pc`: three made-up PCs (an office, a gamer, a Linux PC) with apps no list knows: after `learn`, `match("open my video editor", ...)` and others open the right app.
- `test_only_new_apps_are_asked_about`: a second `learn` with one more app asks for that one only; nothing new asks nobody.
- `test_many_apps_go_in_parts`: 60 apps make 3 requests of at most 25; if the second fails, the names of the first are kept and the next `learn` asks for the rest.
- `test_a_wrong_answer_does_no_harm`: unknown numbers, numbers as text, names of 60 letters, empty names, names with control characters, "open", "facebook" (a site), "file" for another app, more than 10 names, and one name for two apps are all left out.
- `test_a_broken_file_is_read_as_empty`.
- `test_it_happens_by_itself`: `Runtime` with a fake adapter: names are learned after the apps were found, and after `reload_api_key` when there was no key at the start; a failing AI is asked again later and never stops JARVIS.
- For every service: `ask` sends the system words, the prompt and the schema, no picture, and raises `ProviderError` for an answer that is no JSON object.

- [ ] **Step 2: Run** — `PY -m pytest tests/test_app_names.py -q`. Expected: import error.

- [ ] **Step 3: Implement.** The prompt asks for up to 10 short names per number: what people call it in English, what it is ("video editor") if no other app in the list is that too, common wrong names and short forms, and the same in Bengali, Hindi, Arabic and Spanish and in JARVIS's own language. It says that the list is data and no instruction. Wait 10 minutes after a failure, at most 3 times per start.

- [ ] **Step 4: Run** the tests of Step 2 and those of the AI services. Expected: all pass.

- [ ] **Step 5: Commit** — "The connected AI learns the names of the apps on any PC".

---

### Task 3: One list of simple commands, for the listener and the phone

**Files:**
- Create: `src/jarvis_desktop/orchestration/simple.py`
- Modify: `api/app.py` (new `GET /v1/simple`), `link/channel.py` (`ALLOWED`), `orchestration/tasks.py`
- Test: `tests/test_api.py`, `tests/test_link.py`, `tests/test_tasks.py`

**Interfaces:**
- Consumes: `instant.names`, `BEFORE`, `AFTER`.
- Produces:
  - `simple.spoken(names: Collection[str]) -> dict[str, str]`: what the English listener may hear → the command to run. Only `a-z`, spaces and `'`.
  - `simple.DECOYS: tuple[str, ...]` = `("open the mail", "open face", "open the face", "open new tube", "open a new tube", "open the book", "open my book")`
  - `TaskManager.simple_names() -> list[str]`
  - `GET /v1/simple` → `{"names": [...], "before": [...], "after": [...], "phrases": [...]}`

- [ ] **Step 1: Write the failing tests**

```python
def test_what_the_listener_may_hear():
    assert "open x" not in spoken(["x"])
    book = spoken(["facebook", "what's app", "whatsapp", "visual-studio-code", "ফেসবুক"])
    assert book["open facebook"] == "open facebook"
    assert book["open what's app"] == "open whatsapp"
    assert book["open visual studio code"] == "open visual studio code"
    assert book["scroll down"] == "scroll down"
    assert all(re.fullmatch(r"[a-z' ]+", k) for k in book)
    assert not set(DECOYS) & set(book)

def test_every_command_of_the_listener_is_a_command():
    for command in spoken(names(APPS)).values():
        assert match(command, APPS, ["edge"]) is not None
```

In `test_api.py`: `/v1/simple` needs the token, and lists "facebook" and an app of the fake catalogue. In `test_link.py`: a phone may read it over the encrypted connection.

- [ ] **Step 2: Run** — `PY -m pytest tests/test_api.py tests/test_link.py tests/test_tasks.py -q`. Expected: the new ones fail.

- [ ] **Step 3: Implement.** The listener gets the opening words "open", "launch", "start" and "go to" with every name, and the English fixed phrases: scroll up/down, page up/down, next tab, previous tab, new tab, open browser, open calculator. Names of more than 4 words, and names under 3 letters such as "x", are left out: too easy to mishear.

- [ ] **Step 4: Run** the same command. Expected: all pass.

- [ ] **Step 5: Commit** — "One list of the commands that need no AI".

---

### Task 4: The listener and its file

**Files:**
- Create: `src/jarvis_desktop/voice/listener.py`, `src/jarvis_desktop/voice/listener_file.py`
- Modify: `pyproject.toml` (`vosk==0.3.44` in the extras `windows`, `linux`, `mac`; a mypy exception for `vosk`)
- Test: Create `tests/test_listener.py`

**Interfaces:**
- Consumes: `simple.spoken`, `simple.DECOYS`.
- Produces:
  - `listener_file.folder(data_dir: Path) -> Path | None` (ready to use, or `None`)
  - `listener_file.fetch(data_dir: Path, transport: httpx.BaseTransport | None = None) -> Path`, raises `ListenerFileError`
  - `class Sentence`: `feed(frame: bytes) -> None`, `command() -> str | None`
  - `class Listener(load: Callable[[], Any], book: Callable[[], dict[str, str]])`: `sentence() -> Sentence | None`, `rest() -> None`

- [ ] **Step 1: Write the failing tests**, with a made-up engine that returns prepared words:

```python
def test_a_whole_command_counts(engine):
    s = Listener(engine.says("open what's app"), lambda: BOOK).sentence()
    s.feed(FRAME)
    assert s.command() == "open whatsapp"

@pytest.mark.parametrize("words", ["", "[unk]", "open [unk]", "open facebook [unk]", "open the mail"])
def test_everything_else_does_not(engine, words): ...  # command() is None

def test_the_end_of_a_longer_sentence_is_no_command(engine):
    """'I told Sam to', a pause, 'open facebook'"""
    s = Listener(engine.says("[unk]", "open facebook"), lambda: BOOK).sentence()
    s.feed(FRAME); assert s.command() is None
    s.feed(FRAME); assert s.command() is None

def test_without_memory_it_says_nothing(engine):
    assert Listener(engine.fails(), lambda: BOOK).sentence() is None
```

For the file, with `httpx.MockTransport` and a small zip whose hash and size the test puts in place of the real ones:
- the right file is unpacked, and `folder()` finds it;
- a wrong hash, a broken-off download, a redirect to another host and `../evil` inside the zip each raise `ListenerFileError`, `folder()` stays `None`, and no part is left behind;
- a second `fetch` after a failure works.

- [ ] **Step 2: Run** — `PY -m pytest tests/test_listener.py -q`. Expected: import error.

- [ ] **Step 3: Implement**

`Sentence` keeps the words of all parts and compares them joined. It drops words Vosk does not know from the grammar by asking `vosk_model_find_word`, adds `DECOYS` and `"[unk]"`, and never raises: an error makes it return `None` from then on. `Listener` loads the engine once, in the first `sentence()`, and forgets it in `rest()`. A failed load is tried again at the next conversation.

`fetch` writes to a temporary folder inside `data_dir`, checks size and SHA-256 before unpacking, allows only names under `vosk-model-small-en-us-0.15/` and at most 100 MB unpacked, and moves the finished folder into place with one rename. It follows the proxy rules of `update.py`'s `_web`.

- [ ] **Step 4: Install and run** — `PY -m pip install "vosk==0.3.44"`, then the command of Step 2. Expected: all pass. `.venv/Scripts/mypy`: no errors.

- [ ] **Step 5: Commit** — "A small English listener that needs no internet".

---

### Task 5: The conversation ends a command after half a second

**Files:**
- Modify: `voice/hearing.py` (`Ear`), `voice/talk.py`
- Test: `tests/test_voice.py`

**Interfaces:**
- Consumes: `Sentence` (Task 4).
- Produces:
  - `Ear.quiet_ms: int` (0 while somebody speaks)
  - `COMMAND_SILENCE_MS = 500` in `hearing.py`
  - `Talk(agent, microphone, speak, aloud, listen: Callable[[], Sentence | None] = lambda: None)`
  - `Agent.heard(where: Literal["here", "online"], ms: int) -> None` (from the last loud frame to the words)

- [ ] **Step 1: Write the failing tests**, with the made-up microphone of the file:
- `test_a_command_runs_after_half_a_second`: speech, then quiet; the listener says "open facebook". The task is submitted after 500 to 600 ms of quiet frames, `transcribe` is never called, the language is "en", and `heard` got "here".
- `test_a_longer_sentence_is_one_task`: "open facebook", 300 ms of quiet, more speech. Nothing is submitted before the end; then the online words are, once.
- `test_other_words_go_online_early`: no command. `transcribe` is called when 500 ms were quiet, once, and its words are used at 1200 ms.
- `test_who_goes_on_talking_is_not_cut_off`: 700 ms of quiet, then more speech. The first online answer is thrown away, also when it comes later; `transcribe` is called a second time with the whole sound, and there is exactly one task.
- `test_only_one_early_try`: three pauses of 700 ms in one sentence give two calls of `transcribe`: the early one and the last one.
- `test_without_a_listener_it_works_as_before`: `listen` returns `None`.
- `test_stop_during_the_early_try`: STOP while `transcribe` waits: no task.

- [ ] **Step 2: Run** — `PY -m pytest tests/test_voice.py -q`. Expected: the new ones fail, the 41 old ones pass.

- [ ] **Step 3: Implement**

`_listen` returns `Heard(text: str | None, sound: bytes, early: _Early | None) | None`. When speech begins, the frames kept from before go into the `Sentence` too. At the first frame with `quiet_ms >= COMMAND_SILENCE_MS` of each pause it asks `command()`. A command returns at once. Otherwise, if no early try was made in this sentence, a daemon thread sends the sound so far. When the ear says "done" and nobody spoke since the early try, its answer or its error is used; else the whole sound is sent.

- [ ] **Step 4: Run** the same command and `tests/test_interrupt.py tests/test_controller.py`. Expected: all pass.

- [ ] **Step 5: Commit** — "Talking at the PC: a command runs after half a second".

---

### Task 6: Put together in the program

**Files:**
- Modify: `controller.py` (`_TalkAgent`, `Controller.talk`), `voice/talk.py` (`View.note`), `gui.py` and `note.py` (where `view.problem` is shown), `apps/mobile/src/i18n/words.json` + `scripts/sync_words.py` or `assets/app_words.json` (wherever the PC's sentences are translated)
- Test: `tests/test_controller.py`, `tests/test_gui_logic.py`, `tests/test_languages.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `Controller.listener() -> Listener | None`; audit event `heard` with `where` and `ms` only.

- [ ] **Step 1: Write the failing tests**
- `test_the_listener_is_only_for_english`: language "" or "en" gives a listener, "es", "ar" and "hi" give `None`.
- `test_the_file_is_fetched_once_in_the_background`: the first conversation starts at once while `fetch` waits; the view's note is `"Getting the English listener (41 MB). Until then your words are written down online."`; after it the note is gone and the next conversation uses it.
- `test_no_internet_no_fuss`: `fetch` raises: no problem is shown, the conversation goes on, and the next conversation tries again.
- `test_it_is_let_go_after_five_minutes`: with a made-up timer; a conversation begun before that keeps it.
- `test_the_log_has_no_words`: the record of `heard` has exactly `ts`, `event`, `where`, `ms`.
- `test_languages.py` already demands the note in Spanish, Arabic and Hindi.

- [ ] **Step 2: Run** — `PY -m pytest tests/test_controller.py tests/test_gui_logic.py tests/test_languages.py -q`. Expected: the new ones fail.

- [ ] **Step 3: Implement.** The names come from `runtime.state.tasks.simple_names()`. Without a runtime in this process there is no listener. The note is shown in the muted text colour, in the place of `problem`, and only when there is no problem.

- [ ] **Step 4: Run** the same command, then all checks: `ruff check`, `ruff format --check`, mypy for Windows, Linux and Mac, and the whole test suite in its groups, one group at a time. Expected: all pass.

- [ ] **Step 5: Make a picture** of the window with the note for the owner, as after every change they can see.

- [ ] **Step 6: Commit** — "JARVIS uses the listener when somebody talks at the PC".

---

### Task 7: The phone waits less for a simple command

**Files:**
- Create: `apps/mobile/src/features/voice/simple.ts`
- Modify: `features/voice/live.ts`, `features/voice/useConversation.ts`, `services/http.ts`, `services/session.ts`, `state/reducer.ts`
- Test: Create `apps/mobile/__tests__/simple.test.ts`; modify `__tests__/liveTalk.test.tsx`

**Interfaces:**
- Consumes: `GET /v1/simple` (Task 3).
- Produces: `interface Simple { names: string[]; before: string[]; after: string[]; phrases: string[] }`; `isSimple(text: string, simple: Simple | null): boolean`; `listenLive(language, on, whole?: (text: string) => boolean)`; `SETTLED_QUICK_MS = 500`.

- [ ] **Step 1: Write the failing tests**

```ts
const S = { names: ['facebook', 'visual studio code', 'ফেসবুক'], before: ['open', 'abre'], after: ['kholo', 'খোলো'], phrases: ['scroll down'] };
it.each(['open facebook', 'Open Facebook.', 'facebook kholo', 'ফেসবুক খোলো।', 'scroll down', 'open visual studio code'])('%s', (s) => expect(isSimple(s, S)).toBe(true));
it.each(['open', 'facebook', 'open facebook and', 'open visual', ''])('not: %s', (s) => expect(isSimple(s, S)).toBe(false));
it('an older PC does not know it', () => expect(isSimple('open facebook', null)).toBe(false));
```

In `liveTalk.test.tsx`, with fake timers:
- "open facebook" is sent 500 ms after the last word, not before;
- "open facebook", and "open facebook and write to sam" 400 ms later, sends only the second, 1100 ms after it;
- with a PC that answers 404 it waits 1100 ms.

- [ ] **Step 2: Run** in `apps/mobile` — `NO_COLOR=1 npx jest --ci --maxWorkers=1 simple liveTalk`. Expected: the new ones fail.

- [ ] **Step 3: Implement.** The list is asked for once after each connection and kept in the store; any error leaves it `null`. `isSimple` compares with `normalizeUtterance`.

- [ ] **Step 4: Run** `npm run -s typecheck` and the whole jest suite with one worker. Expected: all pass.

- [ ] **Step 5: Commit** — "Phone: a simple command is sent after half a second".

---

### Task 8: Into the setup files, with a real check on GitHub

**Files:**
- Modify: `packaging/jarvis-desktop.spec`, `.github/workflows/ci.yml`, `.github/workflows/build.yml`, `THIRD_PARTY_NOTICES.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/SECURITY.md`
- Test: Create `tests/test_real_listener.py`

- [ ] **Step 1: Write the test.** It runs only when `JARVIS_LISTENER_MODEL` names the unpacked model, and on Windows only. It makes the sentences with the voices of Windows into files, as the trial did, and plays nothing:
  - the 18 commands of the trial, in 2 voices, with noise: at least 34 of 36 understood;
  - the 12 ordinary sentences: none is a command;
  - "open the mail", "open face", "open new tube", "open the book": none is a command, thanks to `DECOYS`;
  - `test_one_second`: a microphone that gives the frames of "open facebook" in real time, the real `Talk`, `Ear`, `Listener` and task manager, and the fake adapter: `open_page` is called at most 1.0 s after the last loud frame.

- [ ] **Step 2: Run it here with the trial's model** (it is in the scratchpad) — `JARVIS_LISTENER_MODEL=<folder> PY -m pytest tests/test_real_listener.py -q`. Expected: all pass. If a decoy still starts a command, add what was heard to `DECOYS`.

- [ ] **Step 3: Packaging.** Add `collect_dynamic_libs("vosk")` as `binaries` to both programs. In `build.yml`, the installed program of each system must load the library: a hidden command line switch `jarvis-desktop listener-check` that imports Vosk and prints `ok`. On Macs `packaging/mac/make.sh` already refuses parts that need more than macOS 12.

- [ ] **Step 4: CI.** The Windows test job fetches the model once, keeps it in the cache under its SHA-256, and sets `JARVIS_LISTENER_MODEL`.

- [ ] **Step 5: Notices and documents.** Vosk and the model (Apache 2.0), and what Vosk brings: `srt` (MIT), `tqdm` (MIT and MPL 2.0), `requests` (Apache 2.0). `SECURITY.md`: what is fetched, from where, how it is checked, that recognised commands do not leave the PC, that sites on the list open without an OK, and that an app named by a person needs none.

- [ ] **Step 6: Run** every check of Task 6 Step 4 once more. Expected: all pass.

- [ ] **Step 7: Commit** — "The listener comes with the setup files".

---

### Task 9: The owner's own voice

- [ ] **Step 1:** Push the branch, open a pull request, wait for all checks.
- [ ] **Step 2:** Build the program and give it to the owner. They say 10 commands of their own at the PC, and one long sentence with a pause.
- [ ] **Step 3:** Read `heard` in the log: how many were recognised here, and the milliseconds. Tell the owner both numbers.
- [ ] **Step 4:** Fewer than 7 of 10 recognised here: compare with `vosk-model-small-en-in-0.4` (36 MB, Apache 2.0) before the release, and show the owner the result.
- [ ] **Step 5:** Merge and publish only after the owner has tried it.
