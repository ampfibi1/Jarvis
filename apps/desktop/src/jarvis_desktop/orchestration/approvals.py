"""Approval requests: the user must approve one exact tool call.

An approval is bound to a hash of (task, step, tool, validated args). Some also offer
to allow one app or website until the task ends; that offer is part of the hash. The
phone must echo that hash, so an approval can never be applied to a different
action, and it expires after a timeout (treated as a rejection).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.tools.registry import ToolError

Publish = Callable[[str, dict[str, Any], str | None], None]


class Answer(NamedTuple):
    approved: bool
    decided_by: str | None  # empty after a timeout
    for_task: bool = False  # the offered app or website, until the task ends
    device_id: str | None = None


def step_hash(
    task_id: str,
    step_id: str,
    tool: str,
    args: dict[str, Any],
    scope: dict[str, Any] | None = None,
) -> str:
    canonical = json.dumps(
        {"task_id": task_id, "step_id": step_id, "tool": tool, "args": args}
        | ({"scope": scope} if scope else {}),
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass
class Approval:
    approval_id: str
    task_id: str
    step_id: str
    description: str
    tool: str
    args: dict[str, Any]
    step_hash: str
    reason: str
    expires_at: datetime  # to show
    deadline: float  # on the clock of the event loop, which nobody sets
    context: dict[str, Any]
    future: asyncio.Future[str] = field(repr=False)
    # {"kind", "name", "opens"}: what the user may allow for the whole task, if anything.
    scope: dict[str, Any] | None = None
    decided_by: str | None = None
    device_id: str | None = None

    def _follow_clock(self) -> None:
        """The clock of the PC may have been changed since: then the time to show, too."""
        left = self.deadline - self.future.get_loop().time()
        ends = datetime.now(UTC) + timedelta(seconds=left)
        if abs(ends - self.expires_at) > timedelta(seconds=1):
            self.expires_at = ends

    def to_dict(self) -> dict[str, Any]:
        self._follow_clock()
        return {
            "approval_id": self.approval_id,
            "task_id": self.task_id,
            "step_id": self.step_id,
            "description": self.description,
            "tool": self.tool,
            "args": self.args,
            "step_hash": self.step_hash,
            "reason": self.reason,
            "scope": self.scope,
            "expires_at": self.expires_at.isoformat(),
            # Captured by the agent, not the model: the window that will
            # receive the action and (for clicks) a crop around the point.
            "target_window": self.context.get("target_window"),
            "preview": self.context.get("preview"),
        }


class ApprovalManager:
    def __init__(self, publish: Publish, timeout_s: float = 120) -> None:
        self._publish = publish
        self.timeout_s = timeout_s
        self._pending: dict[str, Approval] = {}

    def pending(self) -> list[dict[str, Any]]:
        return [a.to_dict() for a in self._pending.values()]

    async def request(
        self,
        task_id: str,
        step_id: str,
        description: str,
        tool: str,
        args: dict[str, Any],
        reason: str,
        context: dict[str, Any] | None = None,
        scope: dict[str, Any] | None = None,
    ) -> Answer:
        """Wait for a decision."""
        loop = asyncio.get_running_loop()
        approval = Approval(
            approval_id=str(uuid.uuid4()),
            task_id=task_id,
            step_id=step_id,
            description=description,
            tool=tool,
            args=args,
            step_hash=step_hash(task_id, step_id, tool, args, scope),
            scope=scope,
            reason=reason,
            expires_at=datetime.now(UTC) + timedelta(seconds=self.timeout_s),
            deadline=loop.time() + self.timeout_s,
            context=context or {},
            future=loop.create_future(),
        )
        self._pending[approval.approval_id] = approval
        self._publish("approval_requested", {"approval": approval.to_dict()}, task_id)
        try:
            decision = await asyncio.wait_for(asyncio.shield(approval.future), self.timeout_s)
        except TimeoutError:
            decision = "expired"
        finally:
            self._pending.pop(approval.approval_id, None)
        self._publish(
            "approval_resolved",
            {
                "approval_id": approval.approval_id,
                "decision": "approved" if decision == "approved_task" else decision,
            },
            task_id,
        )
        return Answer(
            decision in ("approved", "approved_task"),
            approval.decided_by,
            decision == "approved_task",
            approval.device_id,
        )

    def respond(
        self,
        approval_id: str,
        decision: str,
        presented_hash: str,
        actor: str,
        device_id: str | None = None,
    ) -> Approval:
        approval = self._pending.get(approval_id)
        if approval is None or approval.future.done():
            raise ToolError(ErrorCode.APPROVAL_NOT_FOUND, "no pending approval with this id")
        if presented_hash != approval.step_hash:
            raise ToolError(ErrorCode.APPROVAL_MISMATCH, "approval does not match this step")
        if approval.future.get_loop().time() > approval.deadline:
            raise ToolError(ErrorCode.APPROVAL_MISMATCH, "approval expired")
        if decision == "approve_task" and approval.scope is None:
            raise ToolError(ErrorCode.APPROVAL_MISMATCH, "only this one step can be approved")
        approval.decided_by, approval.device_id = actor, device_id
        outcome = {"approve": "approved", "approve_task": "approved_task"}
        approval.future.set_result(outcome.get(decision, "rejected"))
        return approval

    def cancel_for_task(self, task_id: str) -> None:
        for approval in list(self._pending.values()):
            if approval.task_id == task_id and not approval.future.done():
                approval.future.set_result("rejected")
