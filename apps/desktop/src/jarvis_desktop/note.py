"""The note under the water ball, for whoever talks to JARVIS at the PC itself.

It has the words that are otherwise on the phone: what JARVIS heard, what it says, what it
asks, and the buttons for an OK. This file decides what it says; note_window.py shows it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from jarvis_desktop.languages import chosen, said, tr
from jarvis_desktop.voice.talk import View

Action = Literal[
    "talk",
    "end",
    "ai",
    "resume",
    "microphone",
    "take_back",
    "continue",
    "approve",
    "approve_task",
    "reject",
]
Button = tuple[str, Action, str]  # words, what it does, look

THIS_PC = "this PC"
LONGEST = 600
WORKING_SECONDS, PROBLEM_SECONDS = 2.5, 15.0

_HELP: dict[str, Button] = {
    "ai": ("Get a free key", "ai", "Primary"),
    "resume": ("Resume", "resume", "Primary"),
    "microphone": ("Microphone settings", "microphone", "Primary"),
    "take_back": ("Take back", "take_back", "Primary"),
}
_END: Button = ("End", "end", "Ghost")


@dataclass(frozen=True)
class Note:
    title: str
    text: str = ""
    heard: str = ""  # the user's own words
    small: tuple[str, ...] = ()
    exact: str = ""  # the tool and all of its arguments, never cut off
    buttons: tuple[Button, ...] = ()
    seconds: float | None = None  # then it goes away by itself
    asks: bool = False
    approval: str | None = None


def from_here(task: dict[str, Any] | None) -> bool:
    """The task was given at this PC, so it is answered here too. (The phone still can.)"""
    return bool(task) and (task or {}).get("origin_device") == THIS_PC


def pending(status: dict[str, Any] | None) -> dict[str, Any] | None:
    """The OK that a task from this PC waits for."""
    task = (status or {}).get("active_task")
    if status is None or task is None or not from_here(task):
        return None
    for approval in status.get("pending_approvals") or ():
        if approval.get("task_id") == task["task_id"]:
            return dict(approval)
    return None


def _in_our_words(button: Button) -> Button:
    return (tr(button[0]), *button[1:])


def note_for(view: View, status: dict[str, Any] | None) -> Note | None:
    approval = pending(status)
    if approval is not None:
        return _question(approval)
    heard = view.heard or ""
    end = _in_our_words(_END)
    task = (status or {}).get("active_task") or {}
    if view.phase in ("off", "working") and from_here(task) and task.get("state") == "paused":
        return _paused(status or {})
    if view.phase in ("listening", "hearing"):
        first = tr("Say what to do.") if chosen() else tr("Say what to do, in any language.")
        text = view.problem or view.reply or first
        small = (view.note,) if view.note and not view.problem else ()
        return Note(tr("Listening"), _short(text), small=small, buttons=(end,))
    if view.phase == "thinking":
        return Note(tr("One moment"), buttons=(end,))
    if view.phase == "speaking":
        return Note("JARVIS", _short(view.reply or ""), heard, buttons=(end,))
    if view.phase in ("working", "approval"):
        return Note(tr("Working"), heard=heard, seconds=WORKING_SECONDS)
    if from_here(task) and task.get("state") == "needs_user_input" and task.get("question"):
        answer: Button = (tr("Answer"), "talk", "Primary")
        small = (view.problem,) if view.problem else ()
        question = _short(said(str(task["question"])))
        return Note(tr("JARVIS asks"), question, small=small, buttons=(answer,), asks=True)
    if view.problem:
        button = _in_our_words(_HELP.get(view.help or "", ("Try again", "talk", "Primary")))
        return Note("JARVIS", view.problem, buttons=(button,), seconds=PROBLEM_SECONDS)
    return None


def _paused(status: dict[str, Any]) -> Note:
    """Somebody took control from a phone. The task waits until that is over."""
    if status.get("control_owner") == "human":
        who = status.get("control_by") or tr("Somebody")
        text = tr("{name} is controlling this PC. The task waits.", name=who)
        return Note(tr("Paused"), text, asks=True)
    go_on: Button = (tr("Continue"), "continue", "Primary")
    return Note(tr("Paused"), tr("The task waits for you."), buttons=(go_on,), asks=True)


def _question(a: dict[str, Any]) -> Note:
    """The same words as on the phone (ApprovalCard.tsx)."""
    description, scope = said(str(a.get("description") or "")), a.get("scope")
    if scope:
        name = scope["name"]
        if scope.get("opens"):
            question = tr("Let JARVIS open {name} and work in it for this task?", name=name)
        elif scope["kind"] == "website":
            question = tr("Let JARVIS work on {name} for this task?", name=name)
        else:
            question = tr("Let JARVIS work in {name} for this task?", name=name)
        return Note(
            tr("Approval needed"),
            question,
            small=(
                tr("First: {step}", step=description),
                tr("It still asks before it sends, deletes or pays for something."),
            ),
            buttons=(
                (tr("No"), "reject", ""),
                (tr("Only this step"), "approve", ""),
                (tr("OK"), "approve_task", "Primary"),
            ),
            asks=True,
            approval=str(a["approval_id"]),
        )
    reason = re.sub(r"\s*\(JARVIS_\w+=\w+\)", "", str(a.get("reason") or ""))
    reason = said(reason)
    small = [reason[:1].upper() + reason[1:]] if reason else []
    if window := a.get("target_window"):
        title = f"{window.get('title') or tr('(untitled)')} ({window.get('process')})"
        small.append(tr("Window: {title}", title=title))
    return Note(
        tr("Approval needed"),
        description,
        small=tuple(small),
        exact=f"{a.get('tool')} {json.dumps(a.get('args') or {}, ensure_ascii=False)}",
        buttons=((tr("Reject"), "reject", "Danger"), (tr("Approve"), "approve", "Primary")),
        asks=True,
        approval=str(a["approval_id"]),
    )


def time_left(approval: dict[str, Any], now: datetime | None = None) -> str:
    try:
        ends = datetime.fromisoformat(str(approval["expires_at"]))
    except (KeyError, ValueError):
        return ""
    left = max(0, int((ends - (now or datetime.now(UTC))).total_seconds()))
    return f"{left // 60}:{left % 60:02d}"


def _short(text: str) -> str:
    text = text.strip()
    return text if len(text) <= LONGEST else f"{text[:LONGEST].rsplit(' ', 1)[0]}…"
