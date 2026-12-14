"""Approval requests: the user must approve one exact tool call.

An approval is bound to a hash of (task, step, tool, validated args). The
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
from typing import Any

from jarvis_desktop.protocol.envelopes import ErrorCode
from jarvis_desktop.tools.registry import ToolError

Publish = Callable[[str, dict[str, Any], str | None], None]


def step_hash(task_id: str, step_id: str, tool: str, args: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"task_id": task_id, "step_id": step_id, "tool": tool, "args": args},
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
    expires_at: datetime
    context: dict[str, Any]
    future: asyncio.Future[str] = field(repr=False)
    decided_by: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "task_id": self.task_id,
            "step_id": self.step_id,
            "description": self.description,
            "tool": self.tool,
            "args": self.args,
            "step_hash": self.step_hash,
            "reason": self.reason,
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
    ) -> tuple[bool, str | None]:
        """Wait for a decision. Returns (approved, decided_by)."""
        loop = asyncio.get_running_loop()
        approval = Approval(
            approval_id=str(uuid.uuid4()),
            task_id=task_id,
            step_id=step_id,
            description=description,
            tool=tool,
            args=args,
            step_hash=step_hash(task_id, step_id, tool, args),
            reason=reason,
            expires_at=datetime.now(UTC) + timedelta(seconds=self.timeout_s),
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
            {"approval_id": approval.approval_id, "decision": decision},
            task_id,
        )
        return decision == "approved", approval.decided_by

    def respond(self, approval_id: str, decision: str, presented_hash: str, actor: str) -> None:
        approval = self._pending.get(approval_id)
        if approval is None or approval.future.done():
            raise ToolError(ErrorCode.APPROVAL_NOT_FOUND, "no pending approval with this id")
        if presented_hash != approval.step_hash:
            raise ToolError(ErrorCode.APPROVAL_MISMATCH, "approval does not match this step")
        if datetime.now(UTC) > approval.expires_at:
            raise ToolError(ErrorCode.APPROVAL_MISMATCH, "approval expired")
        approval.decided_by = actor
        approval.future.set_result("approved" if decision == "approve" else "rejected")

    def cancel_for_task(self, task_id: str) -> None:
        for approval in list(self._pending.values()):
            if approval.task_id == task_id and not approval.future.done():
                approval.future.set_result("rejected")
