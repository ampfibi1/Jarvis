"""Fewer waits: searches without the AI, tasks in English, and no look too many."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from test_one_ok import finished
from test_smarter import button
from test_spoken import page, press, say
from test_tasks import (  # noqa: F401  (fixtures)
    act,
    ai,
    ai_state,
    cmd,
    done,
    provider,
    submit,
    task_state,
    wait_until,
)

from jarvis_desktop.ai.models import Transcript
from jarvis_desktop.orchestration.instant import match
from jarvis_desktop.orchestration.sites import all_sites

# ruff: noqa: F811

APPS = {"notepad", "chrome", "edge", "spotify"}

# --- searching ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "site", "words"),
    [
        ("search cats on youtube", "youtube", "cats"),
        ("Search for cute cats on YouTube.", "youtube", "cute cats"),
        ("search youtube for cats", "youtube", "cats"),
        ("find lo-fi music on youtube", "youtube", "lo-fi music"),
        ("open youtube and search for cats", "youtube", "cats"),
        ("go to youtube and search cats please", "youtube", "cats"),
        ("hey jarvis, search for the weather in dhaka", "google", "the weather in dhaka"),
        ("google the weather in dhaka", "google", "the weather in dhaka"),
        ("search romeo and juliet", "google", "romeo and juliet"),
        ("open browser and search for flights", "google", "flights"),
        ("open google and search for flights to london", "google", "flights to london"),
        ("look up marie curie on wikipedia", "wikipedia", "marie curie"),
        ("search wireless mouse in amazon", "amazon", "wireless mouse"),
        ("search on google for c++ & rust", "google", "c++ & rust"),
        ("search cats in the browser", "google", "cats"),
    ],
)
def test_a_search_needs_no_ai(said: str, site: str, words: str) -> None:
    found = match(said, APPS, ["edge"])
    assert found is not None, said
    assert (found.tool, found.args) == ("open_website", {"site": site, "search": words})


@pytest.mark.parametrize(
    "said",
    [
        "search",
        "search for",
        "search google",
        "search it",
        "search for my report on my computer",
        "search for the invoice in downloads",
        "search this folder for photos",
        "search cats on youtube and play the first one",
        "open youtube and search cats then play it",
        "search for cats and open the first result",
        "search sam in my contacts",
        "search hello on whatsapp",
        "open notepad and search for cats",
        "google chrome",
        "google maps",
        "find my keys",
        "search " + "a" * 300,
        "search for budget in excel",
        "look up john in teams",
        "search for the error in visual studio code",
        "search report.docx",
        "search for shoes on amazon and sort by price",
        "search for cats on youtube and like the first one",
        "search for the weather in dhaka and type it in word",
        "search for a recipe and print it",
        "open youtube and search for cats and turn on subtitles",
        "search cats on youtube then full screen",
    ],
)
def test_other_wishes_go_to_the_ai(said: str) -> None:
    found = match(said, APPS, ["edge"])
    assert found is None or "search" not in found.args, said


def test_the_address_of_a_search(ai, adapter) -> None:
    adapter.browser = "msedge.exe"
    say(ai, "search c++ & rust on youtube")
    finished(ai)
    (url,) = [a for name, a in adapter.calls if name == "open_page"]
    assert urlsplit(url).hostname == "www.youtube.com"
    assert parse_qs(urlsplit(url).query) == {"search_query": ["c++ & rust"]}


def test_every_search_address_is_on_its_own_site() -> None:
    for site in all_sites().values():
        if site.search:
            assert site.search.startswith("https://") and site.search.count("{}") == 1
            url = site.search.format("x")
            home = (urlsplit(site.url).hostname or "").removeprefix("www.").split(".", 1)[-1]
            assert (urlsplit(url).hostname or "").endswith(home), site.site_id


def test_what_was_searched_is_not_in_the_log(ai, adapter, ai_state, caplog) -> None:
    adapter.browser = "msedge.exe"
    with caplog.at_level("INFO"):
        say(ai, "search zebracorn on youtube")
        finished(ai)
    assert "tool_call" in caplog.text and "zebracorn" not in caplog.text


# --- in English ---------------------------------------------------------------------


def hear(ai: Any, provider: Any, text: str, english: str, language: str = "bn") -> None:
    provider.transcript = Transcript(text=text, language=language, english=english)
    r = ai.post("/v1/transcribe", content=b"RIFF", headers={"Content-Type": "audio/wav"})
    assert r.status_code == 200 and r.json()["text"] == text


def test_any_language_becomes_an_english_command(ai, provider, adapter) -> None:
    adapter.browser = "msedge.exe"
    text = "ইউটিউবে বিড়ালের ভিডিও খোঁজো"
    hear(ai, provider, text, "Search cat videos on YouTube")
    r = cmd(ai, "task.submit", {"instruction": text, "source": "voice", "language": "bn"})
    assert r.status_code == 200
    task = finished(ai)
    assert not provider.prompts  # no AI after the words were understood
    assert task["message"] == "হয়েছে"  # and the answer is in the person's language
    assert "search_query=cat+videos" in str(adapter.calls)


def test_the_ai_gets_the_task_in_english_too(ai, provider, adapter) -> None:
    text = "আমার চিঠিটা লেখো"
    hear(ai, provider, text, "Write my letter")
    provider.decisions = [done()]
    cmd(ai, "task.submit", {"instruction": text, "source": "voice", "language": "bn"})
    wait_until(ai, lambda s: bool(provider.prompts))
    assert text in provider.prompts[0] and "Write my letter" in provider.prompts[0]


def test_the_english_words_are_only_for_the_same_sentence(ai, provider, adapter) -> None:
    hear(ai, provider, "ইউটিউব দেখি", "Open YouTube")
    provider.decisions = [done()]
    say(ai, "ইউটিউব দেখি না")  # corrected by hand on the phone
    wait_until(ai, lambda s: bool(provider.prompts))
    assert "Open YouTube" not in provider.prompts[0]


# --- as few calls of the AI as possible ---------------------------------------------


def last(tool: str, args: dict[str, Any]) -> Any:
    step = act(tool, json.dumps(args), "Open it")
    return step.model_copy(update={"last": True, "summary": "Opening it"})


def test_opening_something_takes_one_call(ai, provider, adapter) -> None:
    adapter.browser = "msedge.exe"
    provider.decisions = [last("open_website", {"site": "youtube", "search": "cats"})]
    say(ai, "I would like to see some cats")
    task = finished(ai)
    assert len(provider.prompts) == 1
    assert task["message"] == "Done"


def test_a_click_is_still_looked_at(ai, provider, adapter) -> None:
    page(adapter, "https://a.example/", "Name", "Next")
    provider.decisions = [press(2).model_copy(update={"last": True}), done(), done()]
    say(ai)
    finished(ai)
    assert len(provider.prompts) >= 2


def test_an_opening_that_failed_is_not_the_end(ai, provider, adapter) -> None:
    provider.decisions = [last("open_application", {"app": "nothing-here"}), done(), done()]
    say(ai)
    wait_until(ai, lambda s: len(provider.prompts) >= 2)


def test_new_proof_on_the_screen_needs_no_second_look(ai, provider, adapter) -> None:
    window = page(adapter, "https://a.example/", "Name", "Next")
    real = provider.decide

    async def decide(prompt: str, *pictures: Any) -> Any:
        decision = await real(prompt, *pictures)
        if len(provider.prompts) == 1:  # after the first look, before the click
            adapter.elements[window].append(button(3, "Welcome, Sam", 300))
        return decision

    provider.decide = decide
    proof = done().model_copy(update={"evidence": "Welcome, Sam"})
    provider.decisions = [press(2), proof]
    provider.confirm_done = False
    say(ai)
    finished(ai)
    assert len(provider.prompts) == 2


def test_proof_that_was_there_before_is_no_proof(ai, provider, adapter) -> None:
    page(adapter, "https://a.example/", "Name", "Next")
    proof = done().model_copy(update={"evidence": "Next"})
    provider.decisions = [press(2), proof, proof]
    provider.confirm_done = False
    say(ai)
    finished(ai)
    assert len(provider.prompts) == 3
