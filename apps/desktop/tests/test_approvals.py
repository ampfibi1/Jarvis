"""Unit: how long a question to the user stays open."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from jarvis_desktop.note import time_left
from jarvis_desktop.orchestration import approvals
from jarvis_desktop.orchestration.approvals import Answer, ApprovalManager
from jarvis_desktop.tools.registry import ToolError


def ask(manager: ApprovalManager) -> asyncio.Task[Answer]:
    return asyncio.create_task(manager.request("t", "s", "Click Send", "mouse_click", {}, "why"))


def test_the_clock_of_the_pc_may_change_while_a_question_is_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows sets its clock right, or the user changes it: the OK still counts."""

    class Later(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return datetime.now(tz) + timedelta(hours=1)

    async def main() -> Answer:
        manager = ApprovalManager(lambda *_a: None, timeout_s=60)
        waiting = ask(manager)
        await asyncio.sleep(0)
        [open_] = manager.pending()
        monkeypatch.setattr(approvals, "datetime", Later)
        manager.respond(open_["approval_id"], "approve", open_["step_hash"], "phone")
        return await waiting

    assert asyncio.run(main()).approved


def test_the_time_shown_follows_a_changed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now

    class Later(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> Any:
            return now(tz) + timedelta(hours=1)

    async def main() -> None:
        manager = ApprovalManager(lambda *_a: None, timeout_s=60)
        waiting = ask(manager)
        await asyncio.sleep(0)
        [first], [second] = manager.pending(), manager.pending()
        assert first == second  # else the window would be drawn again all the time
        monkeypatch.setattr(approvals, "datetime", Later)
        [later] = manager.pending()
        assert time_left(later, Later.now(UTC)) in ("0:59", "1:00")
        manager.cancel_for_task("t")
        await waiting

    asyncio.run(main())


def test_a_late_ok_does_not_count() -> None:
    """Also when the PC was busy and has not closed the question yet."""

    async def main() -> Answer:
        manager = ApprovalManager(lambda *_a: None, timeout_s=0.01)
        waiting = ask(manager)
        await asyncio.sleep(0)
        [open_] = manager.pending()
        loop = asyncio.get_running_loop()
        end = loop.time() + 0.05
        while loop.time() < end:  # nothing else can run now
            pass
        with pytest.raises(ToolError, match="expired"):
            manager.respond(open_["approval_id"], "approve", open_["step_hash"], "phone")
        return await waiting

    assert not asyncio.run(main()).approved
