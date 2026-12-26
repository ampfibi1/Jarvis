"""Reads answers aloud with the voices that are installed in Windows; for Linux see
`speech_dispatcher`, for a Mac `mac_say`.

Windows has no voice for some languages, Bangla for one. Then nothing is read, because
another voice would only make noise of it, and the words on the screen have to do.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Iterable
from typing import Any

from jarvis_desktop.voice import phrases

log = logging.getLogger(__name__)

# The newer voices, which the old speech functions do not list by themselves.
_NEW_VOICES = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"
_ASYNC, _PURGE, _NOT_XML = 1, 2, 16  # not XML: the words may come from a web page


def best(wanted: int, voices: Iterable[tuple[str, Any]]) -> Any:
    """The voice for this Windows language number: the same country first, then the same
    language. ``voices`` are ("409;9", voice)."""
    near = None
    for languages, voice in voices:
        for code in languages.split(";"):
            try:
                number = int(code, 16)
            except ValueError:
                continue
            if number == wanted:
                return voice
            if near is None and number & 0x3FF == wanted & 0x3FF:
                near = voice
    return near


def _number(tag: str) -> int:
    if sys.platform != "win32":
        return 0
    return int(ctypes.WinDLL("kernel32").LocaleNameToLCID(tag, 0)) & 0xFFFF


def _installed(speech: Any, create: Any) -> list[tuple[str, Any]]:
    found = []
    category = create("SAPI.SpObjectTokenCategory", dynamic=True)
    lists = []
    try:
        category.SetId(_NEW_VOICES, False)
        lists.append(category.EnumerateTokens())
    except Exception:  # not on this Windows
        log.debug("no newer voices")
    lists.append(speech.GetVoices())
    for tokens in lists:
        for i in range(tokens.Count):
            token = tokens.Item(i)
            found.append((str(token.GetAttribute("Language")), token))
    return found


def has_voice(tag: str) -> bool:
    """Whether this PC can read this language aloud, or has the words only."""
    if sys.platform == "linux":
        from jarvis_desktop.voice import speech_dispatcher

        return speech_dispatcher.has_voice(phrases.voice_for("", tag))
    if sys.platform == "darwin":
        from jarvis_desktop.voice import mac_say

        return mac_say.has_voice(phrases.voice_for("", tag))
    number = _number(phrases.voice_for("", tag))
    if not number or sys.platform != "win32":
        return False
    import comtypes
    import comtypes.client

    com: Any = comtypes
    com.CoInitialize()
    speech = None
    try:
        speech = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
        return best(number, _installed(speech, comtypes.client.CreateObject)) is not None
    except Exception:  # then nothing can be read at all
        log.warning("could not ask Windows for its voices", exc_info=True)
        return False
    finally:
        del speech
        com.CoUninitialize()


def say(text: str, language: str | None, ended: threading.Event) -> None:
    """Returns when it is said, or as soon as ``ended`` is set."""
    if sys.platform == "linux":
        from jarvis_desktop.voice import speech_dispatcher

        speech_dispatcher.say(text, phrases.voice_for(text, language), ended)
        return
    if sys.platform == "darwin":
        from jarvis_desktop.voice import mac_say

        mac_say.say(text, phrases.voice_for(text, language), ended)
        return
    number = _number(phrases.voice_for(text, language))
    if not number or sys.platform != "win32":
        return
    import comtypes
    import comtypes.client

    com: Any = comtypes
    com.CoInitialize()
    speech = voice = None
    try:
        speech = comtypes.client.CreateObject("SAPI.SpVoice", dynamic=True)
        voice = best(number, _installed(speech, comtypes.client.CreateObject))
        if voice is None:
            log.info("no voice for this language", extra={"fields": {"language": number}})
            return
        speech.Voice = voice
        speech.Rate = 1
        speech.Speak(text, _ASYNC | _NOT_XML)
        while not speech.WaitUntilDone(50):
            if ended.is_set():
                speech.Speak("", _ASYNC | _PURGE)
                return
    except Exception:  # no loudspeaker, for example: the words are on the screen
        log.warning("could not read the answer aloud", exc_info=True)
    finally:
        del speech, voice
        com.CoUninitialize()
