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
import json
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from jarvis_desktop.ai.models import AgentDecision, ProposedAction
from jarvis_desktop.ai.prompts import build_step_prompt
from jarvis_desktop.ai.provider import AgentProvider, ProviderError
from jarvis_desktop.orchestration.approvals import ApprovalManager
from jarvis_desktop.orchestration.executor import Executor
from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.storage.audit import redact_args, truncate_title
from jarvis_desktop.storage.database import Database
from jarvis_desktop.tools.desktop import UiElement
from jarvis_desktop.tools.registry import TOOLS, ToolError, seen_element

log = logging.getLogger(__name__)

TERMINAL = frozenset({"completed", "failed", "cancelled"})
WAITING = frozenset({"paused", "needs_user_input", "connection_lost"})

# Words in an AI click's own description that suggest an irreversible or
# outward-facing effect (English, Bangla, Banglish). The model could omit them,
# so set JARVIS_AI_CLICK_APPROVAL=always for maximum safety.
RISKY_CLICK_RE = re.compile(
    r"\b(send|submit|post|publish|reply|tweet|share|pay|payment|buy|purchase|order|checkout|"
    r"delete|remove|erase|discard|confirm|transfer|install|uninstall|accept|agree|sign|"
    r"pathao|pathai|muche|kino|kinbo)\b"
    r"|পাঠা|জমা|মুছ|ডিলিট|কিন|কেন|পেমেন্ট|শেয়ার|নিশ্চিত",
    re.IGNORECASE,
)

# A request to save a fact (English, Bangla, Banglish), not "do you remember ...?".
REMEMBER_RE = re.compile(
    r"^\W*(please\s+)?(remember|memori[sz]e|keep in mind|don'?t forget|mone rakho|mone rekho)\b"
    r"(\s+that\b|\s+je\b)?|মনে রাখ\S*|মনে রেখ\S*",
    re.IGNORECASE,
)

# Earlier requests shown to the model so follow-ups make sense.
RECENT_REQUESTS = 3
RECENT_MINUTES = 30
# How often "done" may fail the proof check before JARVIS admits it is not sure.
MAX_UNPROVEN = 3

Publish = Callable[[str, dict[str, Any], str | None], None]


def _now() -> str:
    return datetime.now(UTC).isoformat()


class TaskCancelledError(Exception):
    pass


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
    history: list[dict[str, Any]] = field(default_factory=list)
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
        }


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
        click_approval: str = "always",
        url_allowlist: tuple[str, ...] = (),
        settle_s: float = 0.4,
        verify_done: bool = True,
    ) -> None:
        self.executor = executor
        self.approvals = approvals
        self.db = db
        self._publish = publish
        self._provider_factory = provider_factory
        self.verify_done = verify_done
        self._approved_apps: set[str] = set()  # Start-menu apps allowed since start-up
        self.max_steps = max_steps
        self.send_screenshot = send_screenshot
        self.click_approval = click_approval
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
                self.db.save_task(t)

    def _update(self, task: Task, state: str | None = None, message: str | None = None) -> None:
        if state is not None:
            task.state = state
        if message is not None:
            task.message = message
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
        return self.db.recent_tasks(limit)

    # --- commands ---------------------------------------------------------------
    async def submit(
        self,
        instruction: str,
        source: str,
        language: str | None,
        origin_device: str | None,
        origin_name: str,
    ) -> Task:
        if self.active is not None and self.active.state not in TERMINAL:
            raise ToolError(ErrorCode.BUSY, "another task is in progress; cancel it first")
        if self.executor.kill.tripped:
            raise ToolError(ErrorCode.AGENT_STOPPED, "emergency stop is active; resume first")
        if self._provider_factory() is None:
            raise ToolError(
                ErrorCode.PLANNER_UNAVAILABLE,
                "Gemini is not configured (set GEMINI_API_KEY or run 'jarvis-desktop set-api-key')",
            )
        task = Task(
            task_id=str(uuid.uuid4()),
            instruction=instruction.strip(),
            source=source,
            language=language,
            origin_device=origin_device,
            origin_name=origin_name,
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
        self._runner = asyncio.create_task(self._run(task))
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

    # --- hooks from other components ----------------------------------------------
    def on_emergency_stop(self) -> None:
        if self.active is not None and self.active.state not in TERMINAL:
            self.cancel(self.active.task_id, "Stopped by emergency stop.")

    def on_control_taken(self, by: str) -> None:
        if self.active is not None and self.active.state not in TERMINAL:
            self.pause(self.active.task_id, "paused", f"Paused: {by} took manual control.")
        self._indicator()

    def on_control_released(self) -> None:
        self._indicator()

    def on_device_disconnected(self, device_id: str) -> None:
        task = self.active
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

    async def _run(self, task: Task) -> None:
        try:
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
            self._update(task, "failed", "Gemini is not configured.")
            return
        consecutive_failures = 0
        last_failed: tuple[str, str] | None = None
        claim: str | None = None  # "done" said once, still to be proven
        unproven = 0
        self._update(task, "planning", "Looking at the screen…")
        for index in range(self.max_steps):
            await self._checkpoint(task)
            self._update(task, "planning")
            try:
                observation, screenshot = await self._observe()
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
                [_tool_card(name) for name in TOOLS],
                observation,
                task.history,
                task.answers,
                memories=self._memories(),
                recent=self._recent_requests(task),
                claim=claim,
            )
            try:
                decision = await self._cancellable(task, provider.decide(prompt, screenshot))
            except ProviderError as e:
                self._update(task, "failed", f"Planner error: {e}")
                return
            await self._checkpoint(task)
            if decision.summary:
                task.message = decision.summary

            if decision.status == "done" and (fact := self._unsaved_fact(task)):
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
            if decision.status == "done" and claim is None and self.verify_done:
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
                    task.history.append({"error": "NOT_PROVEN", "detail": problem})
                    continue
            if decision.status == "done":
                if unproven >= MAX_UNPROVEN:
                    note = f"I could not confirm this on the screen: {decision.summary}"
                    self._update(task, "failed", note)
                    return
                self._update(task, "completed", decision.summary or "Done.")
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
                description=action.description,
                tool=action.tool,
                args_preview={},
            )
            ok, code = await self._execute_step(task, step, action.tool, action.args)
            if ok:
                consecutive_failures = 0
                last_failed = None
            else:
                consecutive_failures += 1
                signature = (action.tool, action.args_json)
                if code in ("APPROVAL_REJECTED",):
                    task.message = "You rejected the step, so I stopped."
                    raise TaskCancelledError
                if code == "APPROVAL_EXPIRED":
                    task.message = "Nobody approved the step in time, so I stopped."
                    raise TaskCancelledError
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
        """Await a model call, abandoning it if the task is cancelled meanwhile."""
        work = asyncio.ensure_future(coro)
        while not work.done():
            waiter = asyncio.ensure_future(task.wake.wait())
            await asyncio.wait({work, waiter}, return_when=asyncio.FIRST_COMPLETED)
            waiter.cancel()
            if task.cancel_requested or self.executor.kill.tripped:
                work.cancel()
                raise TaskCancelledError
            task.wake.clear()
        return work.result()

    async def _execute_step(
        self, task: Task, step: Step, tool: str, raw_args: dict[str, Any]
    ) -> tuple[bool, str | None]:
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

        decision = decide(tool, args)
        if decision.verdict is Verdict.DENY:
            return self._fail_step(task, step, "POLICY_DENIED", decision.reason)
        needs_approval = decision.verdict is Verdict.REQUIRE_APPROVAL
        reason = decision.reason
        extra = self._ai_extra_approval(tool, clean, step.description)
        if extra is not None:
            needs_approval, reason = True, extra

        approved_by: str | None = None
        if needs_approval:
            step.state = "awaiting_approval"
            self._step_event(task, step)
            self._update(task, "awaiting_approval")
            context = await asyncio.to_thread(self._approval_context, tool, clean)
            fg_before = context.get("target_window")
            approved, approved_by = await self.approvals.request(
                task.task_id, step.step_id, step.description, tool, clean, reason, context
            )
            if task.cancel_requested:
                raise TaskCancelledError
            if not approved:
                step.state = "rejected"
                step.finished_at = _now()
                self._step_event(task, step)
                task.history.append({"step": step.description, "result": "rejected by user"})
                # Only a person's answer sets approved_by; a timeout leaves it empty.
                return False, "APPROVAL_REJECTED" if approved_by else "APPROVAL_EXPIRED"
            waited = await self._checkpoint(task)
            fg_now = (await asyncio.to_thread(self._approval_context, "", {})).get("target_window")
            if waited or fg_now != fg_before:
                # The screen may have changed since the user looked: never run
                # a stale approval. Re-observe and re-plan instead.
                step.state = "skipped"
                step.error_code = "APPROVAL_STALE"
                step.finished_at = _now()
                self._step_event(task, step)
                task.history.append(
                    {
                        "step": step.description,
                        "result": "not run: the screen changed after approval; "
                        "re-check and propose it again",
                    }
                )
                return True, None

            if tool == "open_application":
                self._approved_apps.add(str(clean["app"]))

        step.state = "running"
        step.started_at = _now()
        self._step_event(task, step)
        self._update(task, "executing")
        try:
            result = await self.executor.invoke(
                tool,
                clean,
                origin="ai",
                approved_by=approved_by,
                actor="gemini",
                task_id=task.task_id,
            )
        except ToolError as e:
            if e.code in (ErrorCode.AGENT_STOPPED,):
                raise TaskCancelledError from None
            if e.code is ErrorCode.CONTROL_HELD_BY_HUMAN:
                step.state = "skipped"
                self._step_event(task, step)
                return True, None
            return self._fail_step(task, step, e.code.value, e.message)
        step.state = "succeeded"
        step.finished_at = _now()
        self._step_event(task, step)
        task.history.append(
            {"step": step.description, "tool": tool, "result": _summarize_result(result)}
        )
        return True, None

    def _ai_extra_approval(self, tool: str, args: dict[str, Any], description: str) -> str | None:
        """Approval rules that apply only to AI-proposed actions. They depend on
        the action itself, not on how the model chose to describe it (except
        the optional "risky" click mode)."""
        if tool == "mouse_click":
            if self.click_approval == "always":
                return "AI clicks need your approval (JARVIS_AI_CLICK_APPROVAL=always)"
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
        if tool == "forget":
            facts = {m["memory_id"]: m["fact"] for m in self._memories()}
            return f'JARVIS will forget: "{facts.get(args["memory_id"], "(unknown)")}"'
        if tool == "open_application":
            app = self.executor.ctx.app_from_catalog(str(args["app"]))
            if app is not None and app.app_id not in self._approved_apps:
                return f'first time opening "{app.name}" since JARVIS started'
        if tool == "keyboard_press" and args.get("key") in ("enter", "space"):
            return "this key can press the focused button or submit"
        if tool == "open_url":
            host = (urlsplit(str(args.get("url", ""))).hostname or "").lower()
            if host not in self.url_allowlist:
                return f"opening {host or 'this site'} (not on the trusted list) can share data"
        return None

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
                    "minutes_ago": round(age_min),
                    "request": t.instruction[:300],
                    "outcome": t.state,
                    "result": (t.message or "")[:300],
                }
            )
            if len(out) == RECENT_REQUESTS:
                break
        return out[::-1]

    async def _observe(self) -> tuple[dict[str, Any], bytes | None]:
        ctx = self.executor.ctx
        adapter = ctx.adapter

        def collect() -> tuple[dict[str, Any], bytes | None]:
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
            else:
                ctx.seen = None
                obs["screenshot"] = "not provided (disabled in settings)"
            return obs, shot

        obs, shot = await asyncio.to_thread(collect)
        self.executor.audit.write("observation", screenshot=shot is not None)
        return obs, shot


def _tool_card(name: str) -> dict[str, Any]:
    spec = TOOLS[name]
    schema = spec.args_model.model_json_schema()
    return {
        "name": name,
        "description": spec.description,
        "args": schema.get("properties", {}),
        "required": schema.get("required", []),
    }


def _words(text: str) -> str:
    return " " + " ".join(re.sub(r"[\W_]+", " ", text).casefold().split()) + " "


def _proof_problem(evidence: str, observation: dict[str, Any], task: Task) -> str | None:
    """Why the model's proof does not hold, or None if it does.

    A small model happily repeats a wrong claim, so its proof is not judged by a
    model: the quoted text must really be on the screen or in a step's result.
    """
    done = [s.tool for s in task.steps if s.state == "succeeded"]
    if done and done[-1] in ("remember", "forget"):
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
    seen = _words(json.dumps([{**observation, "ui_elements": lines}, results], ensure_ascii=False))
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
