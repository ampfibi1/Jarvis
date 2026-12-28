"""Tool executor: validate -> policy -> guards -> run (bounded) -> audit.

This is the single path by which any action reaches the desktop adapter.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Literal

from pydantic import ValidationError

from jarvis_desktop.orchestration.killswitch import KillSwitch
from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.security.policy import Verdict, decide
from jarvis_desktop.security.ratelimit import TokenBucket
from jarvis_desktop.security.scope import Scope
from jarvis_desktop.storage.audit import AuditLog, redact_args, truncate_title
from jarvis_desktop.tools.desktop import ActionAbortedError, DesktopError
from jarvis_desktop.tools.registry import TOOLS, ToolContext, ToolError

log = logging.getLogger(__name__)

# Who asked for an action:
#   local  - the CLI on the PC (Phase 1 behaviour; approvals unavailable)
#   ai     - a Gemini-planned task step (blocked while a human has control)
#   human  - a remote person using manual control from the phone
Origin = Literal["local", "ai", "human"]


class ControlState:
    """Who currently owns mouse/keyboard input: the AI or a human (takeover)."""

    def __init__(self) -> None:
        self.owner: Literal["ai", "human"] = "ai"
        self.by: str | None = None
        self.device_id: str | None = None  # paired phone holding control, if any
        self.lost = False  # that phone was connected and is gone now

    def take(self, by: str, device_id: str | None) -> None:
        self.owner, self.by, self.device_id, self.lost = "human", by, device_id, False

    def release(self) -> None:
        self.owner, self.by, self.device_id, self.lost = "ai", None, None, False


def _validation_summary(exc: ValidationError) -> str:
    # Field locations and error types only: never echo the submitted values.
    parts = []
    for err in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(p) for p in err.get("loc", ())) or "(root)"
        parts.append(f"{loc}: {err.get('type')}")
    return "; ".join(parts[:10])


class Executor:
    def __init__(
        self,
        ctx: ToolContext,
        audit: AuditLog,
        timeout_s: float = 30.0,
        actions_per_s: float = 10.0,
        screenshots_per_s: float = 4.0,
        chars_per_min: float = 5000.0,
    ) -> None:
        self.ctx = ctx
        self.kill: KillSwitch = ctx.kill
        self.audit = audit
        self.timeout_s = timeout_s
        self._lock = asyncio.Lock()
        self._actions = TokenBucket(actions_per_s, actions_per_s * 2)
        self._shots = TokenBucket(screenshots_per_s, screenshots_per_s * 2)
        self._chars = TokenBucket(chars_per_min / 60.0, chars_per_min)
        self.control = ControlState()
        # The user lets the AI act without asking. Only the window on the PC sets this.
        self.full_access = False
        # Told when a hanging action stopped JARVIS, which nobody asked for.
        self.on_timeout: Callable[[], None] | None = None
        # Worker threads cannot be killed. Track how many are still alive so a
        # timed-out action can never overlap a new one or be "resumed" into.
        self._active_workers = 0
        self._workers_lock = threading.Lock()

    @property
    def busy(self) -> bool:
        return self._lock.locked() or self.active_workers > 0

    @property
    def active_workers(self) -> int:
        with self._workers_lock:
            return self._active_workers

    def _run_worker(self, handler: Any, args: Any) -> dict[str, Any]:
        with self._workers_lock:
            self._active_workers += 1
        try:
            result: dict[str, Any] = handler(self.ctx, args)
            return result
        finally:
            with self._workers_lock:
                self._active_workers -= 1

    async def invoke(
        self,
        tool: str,
        raw_args: dict[str, Any],
        request_id: str | None = None,
        *,
        origin: Origin = "local",
        approved_by: str | None = None,
        actor: str | None = None,
        task_id: str | None = None,
        within: Scope | None = None,
    ) -> dict[str, Any]:
        """Run one tool call. ``approved_by`` is set only by the approval manager
        after a user approved this exact call; it never bypasses a DENY.

        ``within``: the app or website this call is meant for. It is looked up again
        right before every click and key, so an OK never acts somewhere else."""
        started = time.monotonic()
        audit_fields: dict[str, Any] = {
            "request_id": request_id,
            "tool": tool,
            "origin": origin,
            "actor": actor,
            "task_id": task_id,
        }
        if within is not None and approved_by is None:
            audit_fields["allowed"] = f"{within.name} for this task"
        try:
            result = await self._invoke(tool, raw_args, audit_fields, origin, approved_by, within)
        except ToolError as e:
            self.audit.write(
                "tool_call",
                **audit_fields,
                outcome="error",
                error_code=e.code.value,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            raise
        self.audit.write(
            "tool_call",
            **audit_fields,
            outcome="ok",
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        return result

    async def _invoke(
        self,
        tool: str,
        raw_args: dict[str, Any],
        audit_fields: dict[str, Any],
        origin: Origin,
        approved_by: str | None,
        within: Scope | None,
    ) -> dict[str, Any]:
        spec = TOOLS.get(tool)
        if spec is None:
            audit_fields["decision"] = "deny"
            raise ToolError(ErrorCode.UNKNOWN_TOOL, "tool is not registered")
        try:
            args = spec.args_model.model_validate(raw_args)
        except ValidationError as e:
            # Unvalidated input is never written to the audit log: keys only.
            audit_fields["arg_keys"] = sorted(str(k) for k in raw_args)[:20]
            raise ToolError(ErrorCode.INVALID_ARGS, _validation_summary(e)) from None
        audit_fields["args"] = redact_args(tool, args.model_dump(), self.audit.verbose)

        decision = decide(
            tool,
            args,
            by_hand=origin == "human",
            full_access=origin == "ai" and self.full_access,
        )
        audit_fields.update(
            decision=decision.verdict.value, rule_id=decision.rule_id, risk=decision.risk.value
        )
        if decision.verdict is Verdict.DENY:
            raise ToolError(ErrorCode.POLICY_DENIED, decision.reason)
        if decision.verdict is Verdict.REQUIRE_APPROVAL:
            if approved_by is not None:
                audit_fields["approval"] = f"approved_by:{approved_by}"
            elif origin == "human" and spec.is_input:
                # A person pressing the key/button themselves in manual control
                # is the approval.
                audit_fields["approval"] = "manual_control"
            else:
                audit_fields["approval"] = "required"
                raise ToolError(ErrorCode.APPROVAL_REQUIRED, decision.reason)

        if spec.is_input or tool in (
            "open_application",
            "focus_window",
            "switch_window",
            "open_url",
            "open_website",
        ):
            if origin == "ai" and self.control.owner == "human":
                raise ToolError(
                    ErrorCode.CONTROL_HELD_BY_HUMAN, "a person has manual control; AI is paused"
                )
            if origin == "human" and self.control.owner != "human":
                raise ToolError(ErrorCode.NOT_IN_CONTROL, "take control before sending input")

        if self.kill.tripped:
            raise ToolError(ErrorCode.AGENT_STOPPED, "emergency stop is active; resume first")

        if not self._actions.try_take():
            raise ToolError(ErrorCode.RATE_LIMITED, "too many actions")
        if tool == "capture_screenshot" and not self._shots.try_take():
            raise ToolError(ErrorCode.RATE_LIMITED, "too many screenshots")
        text = raw_args.get("text")
        if isinstance(text, str) and not self._chars.try_take(len(text)):
            raise ToolError(ErrorCode.RATE_LIMITED, "typing rate limit reached")

        if self.busy:
            raise ToolError(ErrorCode.BUSY, "another action is running")
        async with self._lock:
            fg = self.ctx.adapter.active_window()
            audit_fields["fg_process"] = fg.process_name if fg else None
            audit_fields["fg_title"] = truncate_title(fg.title) if fg else None
            self.ctx.within = within
            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(self._run_worker, spec.handler, args), timeout=self.timeout_s
                )
            except TimeoutError:
                # The worker thread cannot be killed; latch the stop so it
                # aborts at its next checkpoint and nothing else starts.
                self.trip("tool_timeout")
                if self.on_timeout is not None:
                    self.on_timeout()
                raise ToolError(ErrorCode.TOOL_TIMEOUT, "action timed out; agent stopped") from None
            except ActionAbortedError:
                raise ToolError(
                    ErrorCode.AGENT_STOPPED, "action aborted by emergency stop"
                ) from None
            except ToolError:
                raise
            except (DesktopError, OSError) as e:
                log.warning(
                    "tool failed", extra={"fields": {"tool": tool, "error": type(e).__name__}}
                )
                raise ToolError(ErrorCode.TOOL_FAILED, "desktop action failed") from None
            except Exception:
                log.exception("unexpected tool error", extra={"fields": {"tool": tool}})
                raise ToolError(ErrorCode.INTERNAL, "internal error") from None

    def trip(self, reason: str) -> bool:
        changed = self.kill.trip(reason)
        try:
            self.ctx.adapter.release_all()
        except Exception:
            log.exception("release_all failed during stop")
        if changed:
            self.audit.write("emergency_stop", reason=reason)
        return changed

    def resume(self) -> bool:
        if self.active_workers > 0:
            # An aborted/timed-out worker is still winding down; resuming now
            # would let it continue typing/clicking.
            raise ToolError(ErrorCode.BUSY, "an aborted action is still running; retry shortly")
        changed = self.kill.reset()
        if changed:
            self.audit.write("resume")
        return changed
