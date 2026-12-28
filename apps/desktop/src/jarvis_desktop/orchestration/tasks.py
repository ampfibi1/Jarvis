"""Task manager: the observe -> decide -> approve -> act -> observe loop.

Gemini only *proposes* one action at a time. Each proposal is validated against
the tool registry, checked by the policy engine (plus extra rules for
AI-originated clicks), sent for user approval when required, and executed
through the same Executor as every other call. Nothing is retried blindly: a
failed step is reported back to the model together with a fresh observation.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
import time
import uuid
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from jarvis_desktop.ai.models import AgentDecision, ProposedAction
from jarvis_desktop.ai.prompts import build_step_prompt
from jarvis_desktop.ai.provider import AgentProvider, ProviderError
from jarvis_desktop.languages import english_name
from jarvis_desktop.orchestration.approvals import ApprovalManager
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.orchestration.instant import Instant, done_word, match, names
from jarvis_desktop.orchestration.routines import (
    ASK_AI,
    in_window,
    named_in,
    ready_args,
    record,
)
from jarvis_desktop.orchestration.words import REMEMBER_RE, RISKY_CLICK_RE, SAVE_AS_RE
from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.security.apps import BROWSER_PROCESSES
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.security.scope import Scope, guards_the_pc, place_of, scope_of
from jarvis_desktop.security.spoken import cannot_undo
from jarvis_desktop.storage.audit import redact_args, truncate_title
from jarvis_desktop.storage.database import Database
from jarvis_desktop.storage.routines import MAX_NAME, RoutineError, RoutineStore
from jarvis_desktop.tools.desktop import UiElement, WindowInfo
from jarvis_desktop.tools.registry import TOOLS, ToolError, seen_element

log = logging.getLogger(__name__)

TERMINAL = frozenset({"completed", "failed", "cancelled"})
WAITING = frozenset({"paused", "needs_user_input", "connection_lost"})

# Earlier requests shown to the model so follow-ups make sense.
RECENT_REQUESTS = 3
RECENT_MINUTES = 30
# How often "done" may fail the proof check before JARVIS admits it is not sure.
MAX_UNPROVEN = 3
# The same step on the same screen: from the second time the model is told that it
# changes nothing, and at this many JARVIS stops. (Idea: browser-use's loop detection.)
MAX_SAME_STEP = 4
# A text the model has read is shortened in later prompts; its notes keep what matters.
OLD_TEXT = 400
UNFINISHED = frozenset({"pending", "awaiting_approval", "running"})
ROUTINE_WAIT_S = 8.0
ROUTINES_SHOWN = 20

# Clicking and typing: needs the user's OK for the app or website in front.
WORKS_IN_APP = frozenset(
    {
        "click_element",
        "click_sequence",
        "type_into",
        "keyboard_type",
        "keyboard_press",
        "keyboard_hotkey",
    }
)

# Opening something: these tools have seen that it worked, so they can end a task.
OPENS = frozenset({"open_website", "open_url", "open_application", "focus_window", "switch_window"})

Publish = Callable[[str, dict[str, Any], str | None], None]


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TaskCancelledError(Exception):
    pass


class SomethingSaidError(Exception):
    """The user talked while the model was thinking: what it answers is out of date."""


@dataclass
class Step:
    step_id: str
    index: int
    description: str
    tool: str
    args_preview: dict[str, Any]
    state: str = "pending"
    error_code: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass
class Task:
    task_id: str
    instruction: str
    source: str
    language: str | None
    origin_device: str | None
    origin_name: str
    state: str = "created"
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    steps: list[Step] = field(default_factory=list)
    message: str | None = None
    question: str | None = None
    answers: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)  # by the user, while it was running
    history: list[dict[str, Any]] = field(default_factory=list)
    notes: str = ""  # what the model wrote down for its own later steps
    recording: list[dict[str, Any]] = field(default_factory=list)
    routine: dict[str, Any] | None = None  # the saved steps this task repeats
    # Apps and websites the user allowed for this task -> the phone the OK came from.
    allowed: dict[Scope, str | None] = field(default_factory=dict)
    # The text box or button used last, as the program names it, and its window. Forgotten
    # when the cursor may have moved on.
    box: tuple[int, str] | None = None
    english: str = ""  # the instruction, if it was spoken in another language
    # control flags
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_requested: bool = False
    pause_requested: str | None = None  # target waiting state

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "instruction": self.instruction,
            "source": self.source,
            "language": self.language,
            "state": self.state,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "steps": [s.to_dict() for s in self.steps],
            "message": self.message,
            "question": self.question,
            "origin_device": self.origin_name,
            "can_save": self.can_save,
        }

    @property
    def by_person(self) -> bool:
        """Spoken, or from a connected phone. Other AI programs send text from this PC
        (mcp.py)."""
        return self.source == "voice" or self.origin_device is not None

    @property
    def can_save(self) -> bool:
        """Finished well, with steps that can be repeated as a routine."""
        return self.state == "completed" and any(s["tool"] != ASK_AI for s in self.recording)


class TaskManager:
    def __init__(
        self,
        executor: Executor,
        approvals: ApprovalManager,
        db: Database,
        publish: Publish,
        provider_factory: Callable[[], AgentProvider | None],
        *,
        max_steps: int = 25,
        send_screenshot: bool = True,
        click_approval: str = "app",
        url_allowlist: tuple[str, ...] = (),
        own_pages: frozenset[str] = frozenset(),
        settle_s: float = 0.4,
        verify_done: bool = True,
        routine_wait_s: float = ROUTINE_WAIT_S,
    ) -> None:
        self.executor = executor
        self.approvals = approvals
        self.db = db
        self._publish = publish
        self._provider_factory = provider_factory
        self.verify_done = verify_done
        # What was said last, and the same in English (from the service that wrote it down).
        self._in_english: dict[str, str] = {}
        self._approved_apps: set[str] = set()  # Start-menu apps allowed since start-up
        self.max_steps = max_steps
        self.send_screenshot = send_screenshot
        executor.ctx.may_read_screen = send_screenshot
        self.routine_wait_s = routine_wait_s
        self.click_approval = click_approval
        self.own_pages = own_pages
        self.url_allowlist = frozenset(h.lower() for h in url_allowlist)
        self.settle_s = settle_s
        self.tasks: dict[str, Task] = {}
        self.active: Task | None = None
        self._runner: asyncio.Task[None] | None = None
        self._mark_interrupted_tasks()

    # --- persistence / events -------------------------------------------------
    def _mark_interrupted_tasks(self) -> None:
        for t in self.db.recent_tasks(50):
            if t.get("state") not in TERMINAL:
                t["state"] = "failed"
                t["message"] = (
                    "The agent restarted while this task was running; it was not resumed."
                )
                t["updated_at"] = _now()
                for step in t.get("steps") or []:
                    if step.get("state") in UNFINISHED:
                        step.update(state="skipped", finished_at=_now())
                self.db.save_task(t)

    def _update(self, task: Task, state: str | None = None, message: str | None = None) -> None:
        if state is not None:
            task.state = state
        if message is not None:
            task.message = message
        if task.state in TERMINAL:
            for step in task.steps:
                if step.state in UNFINISHED:  # cut off by a cancel, STOP or an error
                    step.state, step.finished_at = "skipped", _now()
        task.updated_at = _now()
        self.db.save_task(task.to_dict())
        self._publish("task_updated", {"task": task.to_dict()}, task.task_id)
        self._indicator()

    def _step_event(self, task: Task, step: Step) -> None:
        self.db.save_task(task.to_dict())
        self._publish(
            "step_updated", {"task_id": task.task_id, "step": step.to_dict()}, task.task_id
        )

    def _indicator(self) -> None:
        owner = self.executor.control.owner
        active = self.active is not None and self.active.state not in TERMINAL | WAITING
        text = (
            "manual control (remote)"
            if owner == "human"
            else ("AI is controlling" if active else None)
        )
        with contextlib.suppress(Exception):
            self.executor.ctx.adapter.set_indicator(text)

    def get(self, task_id: str) -> Task:
        task = self.tasks.get(task_id)
        if task is None:
            raise ToolError(ErrorCode.TASK_NOT_FOUND, "no such task")
        return task

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        # The steps to repeat are kept in memory only, until someone saves them.
        return [
            {**t, "can_save": (live := self.tasks.get(t["task_id"])) is not None and live.can_save}
            for t in self.db.recent_tasks(limit)
        ]

    # --- routines ---------------------------------------------------------------
    @property
    def routines(self) -> RoutineStore:
        store = self.executor.ctx.routines
        if store is None:
            store = self.executor.ctx.routines = RoutineStore(self.db)
        return store

    def save_routine(self, task_id: str, name: str) -> int:
        task = self.get(task_id)
        if not task.can_save:
            raise ToolError(ErrorCode.INVALID_ARGS, "this task cannot be saved as a routine")
        try:
            return self.routines.save(name, task.instruction, task.recording)
        except RoutineError as e:
            raise ToolError(ErrorCode.INVALID_ARGS, str(e)) from None

    async def run_routine(
        self, routine_id: int, origin_device: str | None, origin_name: str
    ) -> Task:
        routine = self.routines.get(routine_id)
        if routine is None:
            raise ToolError(ErrorCode.INVALID_ARGS, "there is no routine with this number")
        return await self.submit(
            routine["request"], "text", None, origin_device, origin_name, routine
        )

    def _routine_named(self, instruction: str) -> dict[str, Any] | None:
        store = self.routines
        name = named_in(instruction, [r["name"] for r in store.all()])
        return store.find(name) if name else None

    # --- commands ---------------------------------------------------------------
    def _check_free(self) -> None:
        if self.active is not None and self.active.state not in TERMINAL:
            raise ToolError(ErrorCode.BUSY, "another task is in progress; cancel it first")
        if self.executor.kill.tripped:
            raise ToolError(ErrorCode.AGENT_STOPPED, "emergency stop is active; resume first")

    def understood(self, text: str, english: str) -> None:
        """What somebody just said, and the same in English. It counts only while the words
        stay as they are: who corrects them on the phone means something else."""
        self._in_english.pop(text.strip(), None)
        if english.strip():
            self._in_english[text.strip()] = english.strip()
            while len(self._in_english) > 20:
                self._in_english.pop(next(iter(self._in_english)))

    async def submit(
        self,
        instruction: str,
        source: str,
        language: str | None,
        origin_device: str | None,
        origin_name: str,
        routine: dict[str, Any] | None = None,
    ) -> Task:
        self._check_free()
        english = self._in_english.get(instruction.strip(), "")
        routine = routine or self._routine_named(instruction)
        instant = None if routine else await asyncio.to_thread(self._instant, instruction)
        if instant is None and english and not routine:
            instant = await asyncio.to_thread(self._instant, english)
        self._check_free()  # another request or STOP may have come meanwhile
        if routine is None and instant is None and self._provider_factory() is None:
            raise ToolError(
                ErrorCode.PLANNER_UNAVAILABLE,
                "no AI key is set up; add one in the JARVIS window",
            )
        task = Task(
            task_id=str(uuid.uuid4()),
            # The words it was made from: the model needs them if it has to take over.
            instruction=routine["request"] if routine else instruction.strip(),
            source=source,
            language=language,
            origin_device=origin_device,
            origin_name=origin_name,
            routine=routine,
            english=english,
        )
        self.tasks[task.task_id] = task
        self.active = task
        self.executor.audit.write(
            "task_submitted",
            task_id=task.task_id,
            source=source,
            actor=origin_name,
            instruction_len=len(task.instruction),
        )
        self.db.save_task(task.to_dict())
        self._publish("task_created", {"task": task.to_dict()}, task.task_id)
        self._runner = asyncio.create_task(self._run(task, instant))
        return task

    def cancel(self, task_id: str, reason: str = "Cancelled by user.") -> Task:
        task = self.get(task_id)
        if task.state in TERMINAL:
            return task
        task.cancel_requested = True
        task.message = reason
        self.approvals.cancel_for_task(task_id)
        task.wake.set()
        return task

    def pause(self, task_id: str, state: str = "paused", message: str | None = None) -> Task:
        task = self.get(task_id)
        if task.state in TERMINAL:
            return task
        task.pause_requested = state
        if message:
            task.message = message
        if task.state in ("needs_user_input",):
            return task
        # Takes effect at the next checkpoint (an action in flight completes).
        self._update(task, message=task.message)
        return task

    def resume(self, task_id: str) -> Task:
        task = self.get(task_id)
        if task.state in TERMINAL:
            raise ToolError(ErrorCode.TASK_NOT_FOUND, "task already finished")
        if self.executor.control.owner == "human":
            raise ToolError(ErrorCode.CONTROL_HELD_BY_HUMAN, "give control back first")
        if task.state == "needs_user_input":
            raise ToolError(ErrorCode.INVALID_ARGS, "the task is waiting for your answer")
        task.pause_requested = None
        task.wake.set()
        return task

    def answer(self, task_id: str, answer: str, device_id: str | None = None) -> Task:
        task = self.get(task_id)
        if task.state != "needs_user_input":
            raise ToolError(ErrorCode.INVALID_ARGS, "the task is not waiting for an answer")
        task.answers.append(answer.strip())
        task.question = None
        if task.pause_requested == "connection_lost" and device_id == task.origin_device:
            # The phone dropped off while the question was open and is back now:
            # its answer means "carry on". Other pauses stay until resumed.
            task.pause_requested = None
        task.wake.set()
        return task

    def say(self, task_id: str, text: str, device_id: str | None = None) -> Task:
        """The user talked to JARVIS in the middle of a task: a correction, one more wish or
        a question. The task goes on with it; nothing planned or approved before it runs."""
        task = self.get(task_id)
        if task.state in TERMINAL or task.cancel_requested:
            raise ToolError(ErrorCode.TASK_NOT_FOUND, "task already finished")
        if self.executor.control.owner == "human":
            raise ToolError(ErrorCode.CONTROL_HELD_BY_HUMAN, "give control back first")
        if task.state == "needs_user_input":
            return self.answer(task_id, text, device_id)
        if self._provider_factory() is None:
            raise ToolError(
                ErrorCode.PLANNER_UNAVAILABLE, "no AI key is set up; add one in the JARVIS window"
            )
        task.said.append(text.strip())
        task.history.append({"user_said": text.strip()})
        task.pause_requested = None
        self.approvals.cancel_for_task(task_id)
        task.wake.set()
        return task

    # --- hooks from other components ----------------------------------------------
    def on_emergency_stop(self) -> None:
        if self.active is not None and self.active.state not in TERMINAL:
            self.cancel(self.active.task_id, "Stopped by emergency stop.")

    def on_control_taken(self, by: str) -> None:
        if self.active is not None and self.active.state not in TERMINAL:
            self.active.allowed.clear()
            self.pause(self.active.task_id, "paused", f"Paused: {by} took manual control.")
        self._indicator()

    def on_control_released(self) -> None:
        self._indicator()

    def on_device_disconnected(self, device_id: str) -> None:
        task = self.active
        if task is not None:
            for scope in [s for s, phone in task.allowed.items() if phone == device_id]:
                del task.allowed[scope]
        if task is not None and task.origin_device == device_id and task.state not in TERMINAL:
            self.pause(
                task.task_id,
                "connection_lost",
                "Paused: the phone that started this task disconnected.",
            )

    # --- the loop -----------------------------------------------------------------
    async def _checkpoint(self, task: Task) -> bool:
        """Block while paused / under manual control. Returns True if it waited."""
        waited = False
        while True:
            if task.cancel_requested:
                raise TaskCancelledError
            if self.executor.kill.tripped:
                task.message = "Stopped by emergency stop."
                raise TaskCancelledError
            if task.pause_requested is None and self.executor.control.owner != "human":
                return waited
            waited = True
            target = task.pause_requested or "paused"
            if task.state != target:
                self._update(task, target)
            task.wake.clear()
            await task.wake.wait()
            if not task.cancel_requested and task.pause_requested is None:
                self._update(task, "executing", "Resumed.")

    def _openable(self) -> tuple[set[str], tuple[str, ...], dict[str, Any], dict[str, str]]:
        """The apps of this PC, its browsers, and what people call them."""
        ctx = self.executor.ctx
        return (
            {*ctx.apps.installed_ids(), *ctx.catalog},
            tuple(ctx.apps.browsers()),
            ctx.app_names,
            {app_id: app.name for app_id, app in ctx.catalog.items()},
        )

    def simple_names(self) -> list[str]:
        """Every name that can be opened without the AI."""
        return list(names(*self._openable()))

    def _instant(self, instruction: str) -> Instant | None:
        """The fixed phrase this request is, if it needs no AI."""
        ctx = self.executor.ctx
        found = match(instruction, *self._openable())
        if found is None or found.tool in ("open_application", "open_website"):
            return found
        window = ctx.adapter.active_window()
        if window is None or (found.browser_only and window.process_name not in BROWSER_PROCESSES):
            return None
        if found.tool == "mouse_scroll":
            r = window.rect
            middle = {"x": (r.left + r.right) // 2, "y": (r.top + r.bottom) // 2}
            return replace(found, args={**found.args, **middle})
        return found

    async def _run_instant(self, task: Task, found: Instant) -> bool:
        """True when the task is finished; False leaves it to the model."""
        # Twice: an approval is void if the screen changed while the user looked at it.
        for n in range(2):
            await self._checkpoint(task)
            if task.said:
                return False
            step = Step(str(uuid.uuid4()), n, found.description, found.tool, {})
            ok, code = await self._execute_step(task, step, found.tool, found.args, actor="instant")
            if step.state != "skipped":
                break
        if code in ("APPROVAL_REJECTED", "APPROVAL_EXPIRED"):
            task.message = "You did not approve it, so I stopped."
            raise TaskCancelledError
        if task.said:
            return False
        if ok and step.state == "succeeded":
            # With English words from the service, the task's language is what was spoken.
            spoken = task.english or english_name(task.language)
            chosen = task.language if spoken else found.language
            self._update(task, "completed", done_word(chosen))
            return True
        if self._provider_factory() is None:
            self._update(task, "failed", f"I could not do this (error: {code or step.error_code}).")
            return True
        return False

    async def _run_routine(self, task: Task, routine: dict[str, Any]) -> bool:
        """Repeat saved steps without the model, by the same rules and approvals.

        True when the task is finished; False when the model has to go on from here.
        """
        self._update(task, "executing", f"Running “{routine['name']}”…")
        for n, saved in enumerate(routine["steps"]):
            if not await self._repeat_step(task, n, saved):
                if self._provider_factory() is None:
                    self._update(
                        task,
                        "failed",
                        f"I stopped at “{saved.get('say') or saved['description']}”: the screen "
                        "is not as it was, and there is no AI key to work out the rest.",
                    )
                    return True
                why = (
                    "The user said something before this one"
                    if task.said
                    else "It could not do this one"
                )
                task.history.append(
                    {
                        "note": f"A saved routine did the steps above. {why}: "
                        f"{saved['description']}. Look at the screen and finish the TASK."
                    }
                )
                return False
            await asyncio.sleep(self.settle_s)
        self._update(task, "completed", f"Done: {routine['name']}.")
        return True

    async def _repeat_step(self, task: Task, index: int, saved: dict[str, Any]) -> bool:
        if saved["tool"] == ASK_AI:
            return False
        # Twice: an approval is void if the screen changed while the user looked at it.
        for _ in range(2):
            deadline = time.monotonic() + self.routine_wait_s
            args = None
            while args is None:
                await self._checkpoint(task)
                if task.said:
                    return False
                args = await asyncio.to_thread(ready_args, self.executor.ctx, saved)
                if args is None:
                    if time.monotonic() >= deadline:
                        return False
                    await asyncio.sleep(0.25)
            text = saved.get("say") or saved["description"]
            step = Step(str(uuid.uuid4()), index, text, saved["tool"], {})
            ok, code = await self._execute_step(
                task, step, saved["tool"], args, saved["description"], actor="routine"
            )
            self._stop_if_refused(task, code)
            if not ok or step.state == "succeeded":
                return ok
        return False

    @staticmethod
    def _stop_if_refused(task: Task, code: str | None) -> None:
        if code == "APPROVAL_REJECTED":
            task.message = "You rejected the step, so I stopped."
            raise TaskCancelledError
        if code == "APPROVAL_EXPIRED":
            task.message = "Nobody approved the step in time, so I stopped."
            raise TaskCancelledError

    async def _run(self, task: Task, instant: Instant | None = None) -> None:
        try:
            if task.routine is not None and await self._run_routine(task, task.routine):
                return
            if instant is None or not await self._run_instant(task, instant):
                await self._loop(task)
        except TaskCancelledError:
            self._update(task, "cancelled", task.message or "Cancelled.")
        except Exception:
            log.exception("task crashed", extra={"fields": {"task_id": task.task_id}})
            self._update(task, "failed", "Internal error; the task was stopped safely.")
        finally:
            self.executor.audit.write(
                "task_finished", task_id=task.task_id, state=task.state, steps=len(task.steps)
            )
            self._indicator()

    async def _loop(self, task: Task) -> None:
        provider = self._provider_factory()
        if provider is None:
            self._update(task, "failed", "No AI key is set up on the PC.")
            return
        consecutive_failures = 0
        last_failed: tuple[str, str] | None = None
        claim: str | None = None  # "done" said once, still to be proven
        unproven = 0
        same: Counter[int] = Counter()
        first_seen = ""  # the words on the screen before anything was done
        self._update(task, "planning", "Looking at the screen…")
        for index in range(self.max_steps):
            await self._checkpoint(task)
            said = len(task.said)
            self._update(task, "planning")
            try:
                observation, screenshot, closeup = await self._observe()
            except Exception:
                # Windows refuses screen capture on the lock screen and UAC prompts.
                log.exception("could not observe the screen")
                self._update(
                    task,
                    "failed",
                    "I can't see the PC's screen. Is it locked, or showing a permission prompt?",
                )
                return
            prompt = build_step_prompt(
                task.instruction,
                [_tool_card(name) for name in TOOLS if self._offered(name)],
                observation,
                task.history,
                task.answers,
                memories=self._memories(),
                recent=self._recent_requests(task),
                claim=claim,
                notes=task.notes,
                savable=self.executor.ctx.finished[0] if self.executor.ctx.finished else None,
                routines=self._known_routines(),
                language=task.language,
                said=task.said,
                full_access=self.executor.full_access,
                english=task.english,
            )
            first_seen = first_seen or _seen(observation)
            try:
                decision = await self._cancellable(
                    task, provider.decide(prompt, screenshot, closeup)
                )
            except SomethingSaidError:
                claim = None
                continue
            except ProviderError as e:
                self._update(task, "failed", f"Planner error: {e}")
                return
            await self._checkpoint(task)
            if len(task.said) != said:
                claim = None
                continue
            if decision.summary:
                task.message = decision.summary
            task.notes = decision.notes or task.notes

            if decision.status in ("answer", "done") and (fact := self._unsaved_fact(task)):
                # The model said "I'll remember that" without saving anything.
                decision = AgentDecision(
                    status="continue",
                    summary=decision.summary,
                    action=ProposedAction(
                        tool="remember",
                        args_json=json.dumps({"fact": fact}),
                        description=f"Remember: {fact}",
                    ),
                )
            if decision.status in ("answer", "done") and (
                name := self._unsaved_routine(task, decision.save_as)
            ):
                decision = AgentDecision(
                    status="continue",
                    action=ProposedAction(
                        tool="save_routine",
                        args_json=json.dumps({"name": name}),
                        description=f"Save the last request as the routine {name}",
                    ),
                )
            if decision.status == "answer":
                # Nothing was done, so there is nothing to prove.
                if all(s.state == "skipped" for s in task.steps):
                    self._update(task, "completed", decision.summary or "Done.")
                    return
                decision = decision.model_copy(update={"status": "done"})
            proven = any(s.state == "succeeded" for s in task.steps) and _is_new(
                decision.evidence, observation, first_seen
            )
            if decision.status == "done" and claim is None and self.verify_done and not proven:
                # Models like to report success for things they never did. Look at
                # the screen again and ask for proof before telling the user.
                claim = decision.summary or "Done."
                self._update(task, "planning", "Checking the result…")
                await asyncio.sleep(self.settle_s)
                continue
            if decision.status == "done" and claim is not None and unproven < MAX_UNPROVEN:
                problem = _proof_problem(decision.evidence, observation, task)
                if problem is not None:
                    unproven += 1
                    claim = None
                    if self.executor.ctx.finished and not task.steps:
                        problem += "; if the TASK is to save the last request, nothing is saved "
                        problem += "until you call save_routine: do it now"
                    task.history.append({"error": "NOT_PROVEN", "detail": problem})
                    continue
            if decision.status == "done":
                if unproven >= MAX_UNPROVEN:
                    note = f"I could not confirm this on the screen: {decision.summary}"
                    self._update(task, "failed", note)
                    return
                self._update(task, "completed", decision.summary or "Done.")
                if task.can_save:
                    self.executor.ctx.finished = (task.instruction, task.recording)
                return
            if decision.status == "cannot_do":
                self._update(task, "failed", decision.summary or "I could not do this.")
                return
            if decision.status == "need_user_input" or decision.action is None:
                task.question = decision.question or decision.summary or "Can you clarify?"
                await self._ask_user(task)
                continue

            claim = None
            action = decision.action
            step = Step(
                step_id=str(uuid.uuid4()),
                index=index,
                description=action.say or action.description,
                tool=action.tool,
                args_preview={},
            )
            window = await asyncio.to_thread(self.executor.ctx.adapter.active_window)
            ok, code = await self._execute_step(
                task, step, action.tool, action.args, action.description
            )
            if ok:
                consecutive_failures = 0
                last_failed = None
                if step.state == "succeeded":
                    unproven = 0  # something new happened, so there is something new to prove
                    self._record(task, action, window)
                    if decision.last and action.tool in OPENS:
                        # The tool itself has seen that it is open: nothing is left to look at.
                        self._update(task, "completed", done_word(task.language))
                        if task.can_save:
                            self.executor.ctx.finished = (task.instruction, task.recording)
                        return
                    place = hash((action.tool, action.args_json, _look(observation, screenshot)))
                    same[place] += 1
                    if same[place] >= MAX_SAME_STEP:
                        self._update(
                            task, "failed", "Stopped: I kept doing the same and nothing changed."
                        )
                        return
                    if same[place] > 1:
                        task.history[-1]["warning"] = (
                            "you already did exactly this on exactly this screen and it changed "
                            "nothing; try something else"
                        )
            else:
                consecutive_failures += 1
                signature = (action.tool, action.args_json)
                self._stop_if_refused(task, code)
                if consecutive_failures >= 3 or signature == last_failed:
                    self._update(
                        task, "failed", f"Stopped after repeated failures (last error: {code})."
                    )
                    return
                last_failed = signature
            await asyncio.sleep(self.settle_s)
        self._update(task, "failed", f"Stopped: reached the {self.max_steps}-step limit.")

    async def _ask_user(self, task: Task) -> None:
        self._update(task, "needs_user_input")
        task.wake.clear()
        answers_before = len(task.answers)
        while len(task.answers) == answers_before:
            if task.cancel_requested:
                raise TaskCancelledError
            await task.wake.wait()
            task.wake.clear()
        task.history.append({"user_answer": task.answers[-1]})
        self._update(task, "executing")

    async def _cancellable(self, task: Task, coro: Any) -> Any:
        """Await a model call, abandoning it if the task is cancelled or talked into."""
        said = len(task.said)
        work = asyncio.ensure_future(coro)
        while not work.done():
            waiter = asyncio.ensure_future(task.wake.wait())
            await asyncio.wait({work, waiter}, return_when=asyncio.FIRST_COMPLETED)
            waiter.cancel()
            if task.cancel_requested or self.executor.kill.tripped:
                work.cancel()
                raise TaskCancelledError
            if len(task.said) != said:
                work.cancel()
                raise SomethingSaidError
            task.wake.clear()
        return work.result()

    async def _execute_step(
        self,
        task: Task,
        step: Step,
        tool: str,
        raw_args: dict[str, Any],
        english: str = "",
        actor: str = "gemini",
    ) -> tuple[bool, str | None]:
        said = len(task.said)
        task.steps.append(step)
        spec = TOOLS.get(tool)
        if spec is None:
            return self._fail_step(task, step, "UNKNOWN_TOOL", "tool is not registered")
        try:
            args = spec.args_model.model_validate(raw_args)
        except ValidationError:
            return self._fail_step(task, step, "INVALID_ARGS", "arguments were invalid")
        clean = args.model_dump(exclude_none=True)
        step.args_preview = redact_args(tool, clean)

        decision = decide(tool, args, full_access=self.executor.full_access)
        if decision.verdict is Verdict.DENY:
            return self._fail_step(task, step, "POLICY_DENIED", decision.reason)
        needs_approval = decision.verdict is Verdict.REQUIRE_APPROVAL
        reason = decision.reason
        words = f"{english} {step.description}"
        by_person = task.by_person and self.click_approval != "always"
        extra = None if by_person else self._ai_extra_approval(tool, clean, words)
        approved_by: str | None = None
        if by_person:
            if needs_approval:
                needs_approval, approved_by = False, "own_words"
            extra = await asyncio.to_thread(self._person_asked, task, tool, clean, words, actor)
            if extra is not None:
                approved_by = None
        if extra is not None:
            needs_approval, reason = True, extra
        scope: Scope | None = None
        offer: dict[str, Any] | None = None  # what one OK could cover until the task ends
        if tool == "open_application" and extra is not None and self.click_approval == "app":
            opened = self.executor.ctx.app_from_catalog(str(clean["app"]))
            if opened is not None:
                offer = {"kind": "app", "name": opened.name, "opens": True}
        # A fixed phrase is the user's own words for exactly this action.
        elif not (needs_approval or by_person) and tool in WORKS_IN_APP and actor != "instant":
            if self.click_approval != "risky":
                scope = await asyncio.to_thread(self._scope_in_front)
                needs_approval = scope is None or scope not in task.allowed
            if needs_approval and scope is None:
                reason = "JARVIS asks before every step in this window"
            elif needs_approval and scope is not None:
                offer = {"kind": scope.kind, "name": scope.name, "opens": False}
                where = "on" if scope.kind == "website" else "in"
                reason = f"JARVIS has not worked {where} {scope.name} in this task yet"

        if needs_approval and self.executor.full_access:
            # JARVIS's own window and page hold its switches: there it still asks.
            own = spec.is_input and await asyncio.to_thread(self._own_in_front)
            if not own:
                needs_approval, approved_by = False, "full_access"
        opener: str | None = None  # the phone that also allowed the app being opened
        opens = False
        if needs_approval:
            context = await asyncio.to_thread(self._approval_context, tool, clean)
            while await self._checkpoint(task):  # stopped or paused during the picture
                context = await asyncio.to_thread(self._approval_context, tool, clean)
            # Nothing is awaited from here until the approval exists, so nobody sees
            # a task that waits for an approval that is not there yet.
            step.state = "awaiting_approval"
            self._step_event(task, step)
            self._update(task, "awaiting_approval")
            fg_before = context.get("target_window")
            answer = await self.approvals.request(
                task.task_id, step.step_id, step.description, tool, clean, reason, context, offer
            )
            approved_by = answer.decided_by
            if task.cancel_requested:
                raise TaskCancelledError
            if len(task.said) != said:
                return self._skip_stale(task, step, "the user said something meanwhile")
            if not answer.approved:
                step.state = "rejected"
                step.finished_at = _now()
                self._step_event(task, step)
                task.history.append({"step": step.description, "result": "rejected by user"})
                # Only a person's answer sets approved_by; a timeout leaves it empty.
                return False, "APPROVAL_REJECTED" if approved_by else "APPROVAL_EXPIRED"
            waited = await self._checkpoint(task)
            if answer.for_task and not waited:
                if scope is not None:
                    self._allow(task, scope, answer.device_id)
                    approved_by = None  # it runs because the app is allowed
                else:
                    opens, opener = True, answer.device_id
            fg_now = (await asyncio.to_thread(self._approval_context, "", {})).get("target_window")
            if waited or fg_now != fg_before:
                return self._skip_stale(task, step, "the screen changed after approval")

        # A cancel or a pause may have come while the screen was looked at.
        if await self._checkpoint(task):
            return self._skip_stale(task, step, "the task was paused just before it")
        if len(task.said) != said:
            return self._skip_stale(task, step, "the user said something meanwhile")
        if needs_approval and tool == "open_application":
            self._approved_apps.add(str(clean["app"]))

        step.state = "running"
        step.started_at = _now()
        self._step_event(task, step)
        self._update(task, "executing")
        seen = self.executor.ctx.seen
        target = seen_element(self.executor.ctx, int(clean.get("element", 0)))
        used = (seen[0], target.name) if seen is not None and target is not None else None
        try:
            result = await self.executor.invoke(
                tool,
                clean,
                origin="ai",
                approved_by=approved_by,
                actor=actor,
                task_id=task.task_id,
                within=scope,
            )
        except ToolError as e:
            if e.code in (ErrorCode.AGENT_STOPPED,):
                raise TaskCancelledError from None
            if e.code is ErrorCode.CONTROL_HELD_BY_HUMAN:
                step.state = "skipped"
                step.finished_at = _now()
                self._step_event(task, step)
                return True, None
            return self._fail_step(task, step, e.code.value, e.message)
        if tool in ("click_element", "type_into"):
            task.box = used
        elif tool != "keyboard_type" and spec.is_input:
            task.box = None
        if opens and offer is not None:
            await self._allow_opened(task, str(offer["name"]), result, opener)
        step.state = "succeeded"
        step.finished_at = _now()
        self._step_event(task, step)
        for earlier in task.history if tool == "read_window" else ():
            old = earlier.get("result")  # words instead of a dict for a step that did not run
            text = old.get("text") if isinstance(old, dict) else None
            if isinstance(old, dict) and isinstance(text, str) and len(text) > OLD_TEXT:
                old["text"] = text[:OLD_TEXT] + "… (shortened)"
        summary = result if tool == "read_window" else _summarize_result(result)
        task.history.append({"step": step.description, "tool": tool, "result": summary})
        return True, None

    def _skip_stale(self, task: Task, step: Step, why: str) -> tuple[bool, None]:
        """The screen may have changed since somebody looked: never run a stale step.
        Re-observe and re-plan instead."""
        step.state = "skipped"
        step.error_code = "APPROVAL_STALE"
        step.finished_at = _now()
        self._step_event(task, step)
        task.history.append(
            {"step": step.description, "result": f"not run: {why}; re-check and propose it again"}
        )
        return True, None

    def _own_in_front(self, certain: bool = False) -> bool:
        """``certain``: not only because the browser does not say which page it shows."""
        adapter = self.executor.ctx.adapter
        win = adapter.active_window()
        if win is None or win.pid == os.getpid():
            return True
        if win.process_name.lower() not in BROWSER_PROCESSES:
            return False
        scope = scope_of(adapter, win)  # None: the browser does not say which page it is
        if scope is None and certain:
            return "jarvis" in win.title.lower()
        return scope is None or scope.key[-1] in self.own_pages

    def _scope_in_front(self) -> Scope | None:
        adapter = self.executor.ctx.adapter
        scope = scope_of(adapter, adapter.active_window())
        return None if scope is not None and scope.key[-1] in self.own_pages else scope

    def _allow(self, task: Task, scope: Scope, device_id: str | None) -> None:
        """Nothing lasts when somebody took control or the phone was lost meanwhile."""
        if task.pause_requested is None and self.executor.control.owner != "human":
            task.allowed[scope] = device_id

    async def _allow_opened(
        self, task: Task, name: str, result: dict[str, Any], device_id: str | None
    ) -> None:
        """The OK to open an app covers the work in it, if it really is the one in front."""
        window = await asyncio.to_thread(self.executor.ctx.adapter.active_window)
        scope = await asyncio.to_thread(scope_of, self.executor.ctx.adapter, window)
        focused = result.get("focused") or {}
        if scope is None or window is None or focused.get("hwnd") != window.hwnd:
            return
        wanted, found = name.casefold(), scope.name.casefold()
        if scope.kind == "app" and (wanted in found or (len(found) > 3 and found in wanted)):
            self._allow(task, scope, device_id)

    def _record(self, task: Task, action: ProposedAction, window: WindowInfo | None) -> None:
        """Keep a step that worked, in case the user wants this task as a routine."""
        if task.routine is not None:
            return
        args = (
            TOOLS[action.tool].args_model.model_validate(action.args).model_dump(exclude_none=True)
        )
        kept = record(self.executor.ctx, action.tool, args, action.description, action.say)
        if kept is not None:
            tied = TOOLS[action.tool].is_input
            task.recording.append(in_window(kept, window) if tied else kept)

    def _offered(self, tool: str) -> bool:
        """Whether the model gets to see this tool now."""
        if tool in ("read_window", "look_closer"):
            return self.send_screenshot
        return tool != "save_routine" or self.executor.ctx.finished is not None

    def _known_routines(self) -> list[dict[str, Any]]:
        return [
            {"name": r["name"], "request": r["request"], "steps": r["steps"]}
            for r in self.routines.public()[:ROUTINES_SHOWN]
        ]

    def _ai_extra_approval(self, tool: str, args: dict[str, Any], description: str) -> str | None:
        """Approval rules that apply only to AI-proposed actions. They depend on
        the action itself, not on how the model chose to describe it (except
        the optional "risky" click mode)."""
        if tool == "mouse_click":
            if self.click_approval == "always":
                return "AI clicks need your approval (JARVIS_AI_CLICK_APPROVAL=always)"
            if self.click_approval == "app":
                return "clicks by place always need your approval: only the AI says what is there"
            if RISKY_CLICK_RE.search(description):
                return "this click may send, submit, buy or delete something"
        if tool == "type_into" and self.click_approval == "always":
            box = seen_element(self.executor.ctx, int(args["element"]))
            how = "replace the text in" if args.get("replace") else "type into"
            return f"JARVIS wants to {how} {box.label()}" if box is not None else None
        if tool in ("click_element", "click_sequence"):
            # The names come from the program itself, not from the model.
            refs = args["elements"] if tool == "click_sequence" else [args["element"]]
            targets = [seen_element(self.executor.ctx, int(r)) for r in refs]
            names = ", ".join(e.label() for e in targets if e is not None)
            if None in targets:
                return None  # the executor refuses it
            if self.click_approval == "always":
                return f"JARVIS wants to click {names}"
            if RISKY_CLICK_RE.search(f"{names} {description}") or any(
                e is not None and not e.name for e in targets
            ):
                return f"clicking {names} may send, submit, buy or delete something"
        if tool == "remember":
            return "JARVIS will keep this fact on the PC and use it in later tasks"
        if tool == "save_routine" and self.executor.ctx.finished is not None:
            request, steps = self.executor.ctx.finished
            listed = "; ".join(s.get("say") or s["description"] for s in steps)
            return f'"{args["name"]}" will repeat "{request[:80]}": {listed}'[:600]
        if tool == "forget":
            facts = {m["memory_id"]: m["fact"] for m in self._memories()}
            return f'JARVIS will forget: "{facts.get(args["memory_id"], "(unknown)")}"'
        if tool == "open_application":
            app = self.executor.ctx.app_from_catalog(str(args["app"]))
            if app is not None and app.app_id not in self._approved_apps:
                return f'first time opening "{app.name}" since JARVIS started'
        if tool == "keyboard_press" and args.get("key") in ("enter", "space"):
            return "this key can press the focused button or submit"
        if tool == "keyboard_press" and args.get("key") == "delete":
            return "this key can delete what is selected"
        if tool == "keyboard_type" and len(str(args.get("text", "")).strip()) == 1:
            return "a single character is a command in some programs, for example to delete"
        if tool == "open_url":
            host = (urlsplit(str(args.get("url", ""))).hostname or "").lower()
            if host not in self.url_allowlist:
                return f"opening {host or 'this site'} (not on the trusted list) can share data"
        return None

    def _person_asked(
        self, task: Task, tool: str, args: dict[str, Any], words: str, actor: str
    ) -> str | None:
        """Why a person's own task still needs an OK for this step (security/spoken.py)."""
        ctx = self.executor.ctx
        place = box = ""
        if TOOLS[tool].is_input and actor != "instant":
            window = ctx.adapter.active_window()
            if self._own_in_front(certain=True):
                return "JARVIS asks before every step in its own window"
            if window is not None and guards_the_pc(ctx.adapter, window):
                return "JARVIS asks before every step in a window that protects this PC"
            if window is not None and args.get("key") == "enter":
                place = place_of(ctx.adapter, window)
            if window is not None and task.box is not None and task.box[0] == window.hwnd:
                box = task.box[1]
        refs = args["elements"] if tool == "click_sequence" else [args.get("element")]
        targets = [e for r in refs if r is not None and (e := seen_element(ctx, int(r)))]
        said = " | ".join([task.instruction, task.english, *task.said, *task.answers])
        return cannot_undo(
            tool, args, words, said, targets, box, place, frozenset(self.url_allowlist)
        )

    def _approval_context(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        """Facts captured by the agent (not written by the model) shown with an
        approval: the target window and, for clicks, a crop around the point."""
        adapter = self.executor.ctx.adapter
        ctx: dict[str, Any] = {}
        win = adapter.active_window()
        ctx["target_window"] = (
            {"hwnd": win.hwnd, "process": win.process_name, "title": truncate_title(win.title)}
            if win
            else None
        )
        if tool in ("click_element", "type_into"):
            element = seen_element(self.executor.ctx, int(args["element"]))
            if element is not None:
                x, y = element.center
                args = {"x": x, "y": y}
        if tool in ("mouse_click", "click_element", "type_into") and "x" in args and "y" in args:
            vs = adapter.virtual_screen()
            w, h = 360, 220
            left = max(vs.left, min(int(args["x"]) - w // 2, vs.right - w))
            top = max(vs.top, min(int(args["y"]) - h // 2, vs.bottom - h))
            try:
                crop = adapter.capture_region(left, top, w, h)
                ctx["preview"] = {
                    "mime": crop.mime,
                    "image_base64": base64.b64encode(crop.data).decode("ascii"),
                    "width": crop.width,
                    "height": crop.height,
                    "point_x": int(args["x"]) - left,
                    "point_y": int(args["y"]) - top,
                }
            except Exception:
                ctx["preview"] = None
        return ctx

    def _fail_step(self, task: Task, step: Step, code: str, message: str) -> tuple[bool, str]:
        step.state = "failed"
        step.error_code = code
        step.finished_at = _now()
        self._step_event(task, step)
        task.history.append(
            {"step": step.description, "tool": step.tool, "error": code, "detail": message}
        )
        return False, code

    @staticmethod
    def _unsaved_fact(task: Task) -> str | None:
        """What the user asked to remember, if no step has saved anything yet."""
        if any(s.tool == "remember" for s in task.steps):
            return None
        match = REMEMBER_RE.search(task.instruction)
        if match is None:
            return None
        fact = REMEMBER_RE.sub("", task.instruction, count=1).strip(" ,:.-।")
        return fact[:300] if len(fact) >= 3 else None

    def _unsaved_routine(self, task: Task, save_as: str) -> str | None:
        """The name to save the last request under, if the model only said it did.
        Saving still needs the user's OK, so a wrong guess saves nothing."""
        if self.executor.ctx.finished is None or task.steps:
            return None
        match = SAVE_AS_RE.fullmatch(" ".join(task.instruction.split()))
        name = " ".join((match[1] if match else save_as).split()).strip(" .!?\"'“”")
        return name if 2 <= len(name) <= MAX_NAME else None

    def _memories(self) -> list[dict[str, Any]]:
        store = self.executor.ctx.memory
        return [{"memory_id": m["id"], "fact": m["fact"]} for m in store.all()] if store else []

    def _recent_requests(self, current: Task) -> list[dict[str, Any]]:
        """The last few finished tasks, so "do that again" can be understood."""
        now = datetime.now(UTC)
        out = []
        for t in reversed(self.tasks.values()):
            age_min = (now - datetime.fromisoformat(t.updated_at)).total_seconds() / 60
            if t is current or t.state not in TERMINAL or age_min > RECENT_MINUTES:
                continue
            out.append(
                {
                    "minutes_ago": max(0, round(age_min)),
                    "request": t.instruction[:300],
                    "outcome": t.state,
                    "result": (t.message or "")[:300],
                }
            )
            if len(out) == RECENT_REQUESTS:
                break
        return out[::-1]

    async def _observe(self) -> tuple[dict[str, Any], bytes | None, bytes | None]:
        ctx = self.executor.ctx
        adapter = ctx.adapter

        def collect() -> tuple[dict[str, Any], bytes | None, bytes | None]:
            installed = ctx.apps.installed_ids()
            active = adapter.active_window()
            windows = adapter.list_windows()[:25]
            vs = adapter.virtual_screen()
            obs: dict[str, Any] = {
                "active_window": (
                    {"title": truncate_title(active.title), "process": active.process_name}
                    if active
                    else None
                ),
                "open_windows": [
                    {"title": (w.title or "")[:80], "process": w.process_name} for w in windows
                ],
                "virtual_screen": {
                    "left": vs.left,
                    "top": vs.top,
                    "right": vs.right,
                    "bottom": vs.bottom,
                },
                "allowed_apps": [
                    {"app": a, "browser": self.executor.ctx.apps.entry(a).accepts_url}
                    for a in installed
                ],
                "other_installed_apps": sorted(set(ctx.catalog) - set(installed)),
            }
            shot: bytes | None = None
            close: bytes | None = None
            wanted, ctx.closeup = ctx.closeup, None
            if self.send_screenshot:
                s = adapter.capture(0, 1280, "jpeg")
                shot = s.data
                # Text on the screen is as private as the picture: same setting.
                elements = adapter.ui_elements(active.hwnd) if active else []
                ctx.seen = (active.hwnd, elements) if active else None
                obs["ui_elements"] = [describe_element(e) for e in elements]
                obs["screenshot"] = {
                    "width": s.width,
                    "height": s.height,
                    "origin_x": s.origin_x,
                    "origin_y": s.origin_y,
                    "scale": s.scale,
                }
                if wanted is not None:
                    # Taken now, so that it never shows an older screen than the rest.
                    c = adapter.capture_region(
                        wanted.left, wanted.top, wanted.width, wanted.height, enlarge=2
                    )
                    close = c.data
                    obs["closeup"] = {
                        "picture": "the second one",
                        "origin_x": c.origin_x,
                        "origin_y": c.origin_y,
                        "scale": c.scale,
                    }
            else:
                ctx.seen = None
                obs["screenshot"] = "not provided (disabled in settings)"
            return obs, shot, close

        obs, shot, close = await asyncio.to_thread(collect)
        self.executor.audit.write("observation", screenshot=shot is not None)
        return obs, shot, close


def _tool_card(name: str) -> dict[str, Any]:
    spec = TOOLS[name]
    schema = spec.args_model.model_json_schema()
    return {
        "name": name,
        "description": spec.description,
        "args": schema.get("properties", {}),
        "required": schema.get("required", []),
    }


def _look(observation: dict[str, Any], screenshot: bytes | None) -> str:
    """What the screen looked like, to notice that a step changed nothing."""
    parts = [observation.get(k) for k in ("active_window", "open_windows", "ui_elements")]
    picture = hashlib.sha256(screenshot or b"").hexdigest()
    return json.dumps([parts, picture], ensure_ascii=False)


def _words(text: str) -> str:
    return " " + " ".join(re.sub(r"[\W_]+", " ", text).casefold().split()) + " "


def _strings(value: Any) -> Iterator[str]:
    """Every text inside, as it is: JSON would turn a line break into the letter n."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield str(key)
            yield from _strings(inner)
    elif isinstance(value, list | tuple):
        for inner in value:
            yield from _strings(inner)
    elif value is not None:
        yield str(value)


def _seen(observation: dict[str, Any]) -> str:
    """The words on the screen. The numbers in front of ui_elements are ours."""
    lines = [re.sub(r"^\d+ ", "", line) for line in observation.get("ui_elements", [])]
    return _words(" ".join(_strings([{**observation, "ui_elements": lines}])))


def _is_new(evidence: str, observation: dict[str, Any], before: str) -> bool:
    """The proof is on the screen now and was not there when the task began."""
    quote = _words(evidence)
    return len(quote.strip()) >= 3 and quote in _seen(observation) and quote not in before


def _proof_problem(evidence: str, observation: dict[str, Any], task: Task) -> str | None:
    """Why the model's proof does not hold, or None if it does.

    A small model happily repeats a wrong claim, so its proof is not judged by a
    model: the quoted text must really be on the screen or in a step's result.
    """
    done = [s.tool for s in task.steps if s.state == "succeeded"]
    if done and done[-1] in ("remember", "forget", "save_routine"):
        return None  # saved by the agent itself; nothing on the screen shows it
    acted = bool(done)
    quote = _words(evidence)
    if quote.strip() in ("", "question"):
        if acted or quote.strip() == "question":
            return None  # e.g. a picture, or something with no text to quote
        return (
            "you have not done anything for this TASK yet; do it, or if it is only a "
            'question set evidence to "question"'
        )
    # The numbers in front of ui_elements are ours, not text on the screen.
    lines = [re.sub(r"^\d+ ", "", line) for line in observation.get("ui_elements", [])]
    results = [h.get("result") for h in task.history]
    seen = _words(" ".join(_strings([{**observation, "ui_elements": lines}, results])))
    if quote in seen:
        return None
    # Several lines may be quoted at once; then every one of them must be there.
    parts = [re.sub(r"^\s*\d+ (?=[a-z]+ \")", "", p) for p in re.split(r",\s+|[;|\n]", evidence)]
    if all(_words(p) in seen for p in parts if _words(p).strip()):
        return None
    hint = "" if acted else ' (if the TASK is only a question, set evidence to "question")'
    return f'"{evidence}" is not on the screen, so this is not finished; do what is missing{hint}'


def describe_element(e: UiElement) -> str:
    """One compact line per control, e.g. ``12 edit "Search" = "cats"``."""
    line = f'{e.ref} {e.role} "{e.name}"'
    if e.value:
        line += f' = "{e.value}"'
    if e.state:
        line += f" [{e.state}]"
    return line if e.enabled else line + " [greyed out]"


def _summarize_result(result: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in result.items() if k != "image_base64"}
    text = str(out)
    return out if len(text) < 800 else {"note": "result truncated"}


def screenshot_payload(shot: Any) -> dict[str, Any]:
    return {
        "mime": shot.mime,
        "image_base64": base64.b64encode(shot.data).decode("ascii"),
        "width": shot.width,
        "height": shot.height,
        "origin_x": shot.origin_x,
        "origin_y": shot.origin_y,
        "scale": shot.scale,
        "monitor": shot.monitor,
    }
