"""The water bar: what it shows, how it moves and that it can be drawn."""

from __future__ import annotations

from typing import Any

import pytest

from jarvis_desktop.config import ConfigError, Settings
from jarvis_desktop.island import (
    LOOKS,
    MAX_OPEN,
    MIN_OPEN,
    REST,
    RESULT_SECONDS,
    Island,
    Spring,
    open_width,
)
from jarvis_desktop.water import Pool, draw, stop_drop, wave_height


def status(state: str | None = None, **over: Any) -> dict[str, Any]:
    task = None
    if state is not None:
        task = {"task_id": "t1", "state": state, "instruction": "open notes", "steps": []}
        task.update(over.pop("task", {}))
    return {"state": "ready", "active_task": task, "pending_approvals": [], **over}


def test_rests_without_words_until_the_mouse_is_there() -> None:
    bar = Island()
    assert bar.view(status(), 0).mode == "idle"
    assert bar.view(status(), 0).text == ""
    assert "ready" in bar.view(status(), 0, hover=True).text


def test_says_hello_once() -> None:
    bar = Island("JARVIS is ready")
    assert bar.view(status(), 100).text == "JARVIS is ready"
    assert bar.view(status(), 120).text == ""


def test_shows_the_step_and_then_the_result() -> None:
    bar = Island()
    assert bar.view(status("planning"), 0).text == "open notes"
    steps = [{"state": "succeeded", "description": "a"}, {"state": "running", "description": "b"}]
    view = bar.view(status("executing", task={"steps": steps}), 1)
    assert (view.mode, view.text, view.stop) == ("working", "b", True)
    ended = status("completed", task={"message": "Listo."})
    assert bar.view(ended, 2).text == "Listo."
    assert bar.view(ended, 2 + RESULT_SECONDS + 0.1).mode == "idle"


def test_an_old_result_is_not_shown_at_start() -> None:
    assert Island().view(status("completed", task={"message": "old"}), 0).text == ""


@pytest.mark.parametrize(
    ("given", "mode", "stop"),
    [
        (status("awaiting_approval", pending_approvals=[{}]), "waiting", True),
        (status("needs_user_input", task={"question": "Which one?"}), "waiting", True),
        (status("paused"), "waiting", True),
        (status(control_owner="human"), "control", True),
        (status(state=None) | {"state": "stopped"}, "stopped", False),
        (None, "stopped", False),
    ],
)
def test_other_moments(given: dict[str, Any] | None, mode: str, stop: bool) -> None:
    view = Island().view(given, 0)
    assert (view.mode, view.stop) == (mode, stop)
    assert view.text


def test_failed_task_and_cancelled_task() -> None:
    bar = Island()
    bar.view(status("planning"), 0)
    assert bar.view(status("failed"), 1).mode == "failed"
    bar = Island()
    bar.view(status("planning"), 0)
    assert bar.view(status("cancelled"), 1).mode == "idle"


def test_spring_arrives_and_stays_calm_after_a_late_frame() -> None:
    s = Spring(0)
    s.target = 100
    peak = max(s.step(0.033) for _ in range(90))
    assert s.settled
    assert peak < 112
    s.target = 0
    s.step(5.0)  # the PC was busy
    assert -20 < s.value < 100


def test_sizes_and_waves_stay_in_bounds() -> None:
    assert open_width(10, False) == MIN_OPEN
    assert open_width(5000, True) == MAX_OPEN
    for layer in range(2):
        assert all(-1 <= wave_height(x, t / 7, layer) <= 1 for x in range(400) for t in range(9))


def test_draws_every_look_with_clear_corners() -> None:
    image = pytest.importorskip("PIL.Image")
    words = image.new("L", (90, 40), 255)
    for look in LOOKS.values():
        rest = draw(*REST, 0.3, look)
        assert rest.size == REST
        assert rest.mode == "RGBa"
        grown = draw(300, 40, 0.3, look, scale=1.5, text=words, stop=True)
        assert grown.size == (450, 60)
        assert grown.getpixel((0, 0))[3] < 20
        # Clear glass above the water, much denser under the words and in the water.
        assert rest.getpixel((75, 6))[3] < rest.getpixel((75, 22))[3] - 20
        assert grown.getpixel((330, 12))[3] > 150
        assert rest.getpixel((75, 22))[3] > 150


def test_water_sloshes_and_comes_to_rest() -> None:
    pool = Pool()
    pool.poke(0.3, 1.5)
    peak = 0.0
    for _ in range(12):
        pool.step(0.036)
        peak = max(peak, max(map(abs, pool.heights)))
        assert abs(sum(pool.heights)) < 0.3  # none is lost or added
    assert 0.02 < peak <= 0.22
    for _ in range(300):
        pool.step(0.036)
    assert pool.calm


def test_water_leans_when_the_bar_is_pushed() -> None:
    pool = Pool()
    for _ in range(4):
        pool.step(0.036, push=6)  # speeding up to the right: it piles up on the left
    assert pool.heights[0] > 0 > pool.heights[-1]


def test_stop_drop_is_red_round_and_shows_the_sign() -> None:
    pytest.importorskip("PIL.Image")
    for flow in (0.0, 0.4, 3.3):
        drop = stop_drop(40, flow)
        assert drop.getpixel((0, 0))[3] == 0
        assert drop.getpixel((20, 21)) == (255, 255, 255, 255)
        red, green, blue, alpha = drop.getpixel((9, 22))
        assert alpha == 255
        assert red > 1.8 * max(green, blue)


def test_settings() -> None:
    assert Settings.from_env({}, settings_file=False).island is True
    s = Settings.from_env(
        {"JARVIS_ISLAND": "false", "JARVIS_ISLAND_PLACE": "0.2"}, settings_file=False
    )
    assert (s.island, s.island_place) == (False, 0.2)
    for bad in ("2", "left", "nan"):
        with pytest.raises(ConfigError):
            Settings.from_env({"JARVIS_ISLAND_PLACE": bad}, settings_file=False)
