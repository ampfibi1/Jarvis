"""The water bar: what it shows, how it moves and that it can be drawn."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from jarvis_desktop.config import Settings, read_settings_file
from jarvis_desktop.island import (
    LOOKS,
    MAX_OPEN,
    MIN_OPEN,
    RESULT_SECONDS,
    Island,
    Look,
    Spring,
    open_width,
)
from jarvis_desktop.water import DROPS, Scene, Water, draw, lettering, shape_values, stop_drop
from jarvis_desktop.water_gl import SHADER, Painter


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


def test_sizes_stay_in_bounds() -> None:
    assert open_width(10, False) == MIN_OPEN
    assert open_width(5000, True) == MAX_OPEN


BODY = (100.0, 40.0, 80.0, 20.0)


def scene(look: Look, scale: float, words: Any = None) -> Scene:
    size = (200, 90)
    water = Water()
    water.splash(BODY, 0.5, 1.0)
    water.step(0.05, BODY)
    values = {**shape_values(size, BODY, look, 0.3, 1.0), **water.values()}
    return Scene(size, scale, values, words=words, words_at=(60, 40), stop_at=(150, 40))


def check_picture(painter: Painter | None) -> None:
    """The same promises with and without the graphics chip."""
    image = pytest.importorskip("PIL.Image")
    for scale in (1.0, 2.0):
        words = lettering(image.new("L", (round(30 * scale), round(12 * scale)), 255), scale)
        for look in LOOKS.values():
            picture = draw(painter, scene(look, scale, words))
            assert picture.mode == "RGBa"
            assert picture.size == (200 * scale, 90 * scale)

            def at(
                x: float, y: float, picture: Any = picture, scale: float = scale
            ) -> tuple[int, ...]:
                return tuple(picture.getpixel((round(x * scale), round(y * scale))))

            # No box around it: clear in the corners, beside the ends, and far above and below.
            for x, y in ((0, 0), (199, 0), (0, 89), (199, 89), (8, 40), (192, 40), (60, 85)):
                assert at(x, y)[3] == 0
            assert at(110, 46)[3] > 180  # dense where words are
            assert min(at(75, 40)) > 240  # the words themselves
            assert at(150, 40) == (255, 255, 255, 255)  # the sign on the STOP drop


def test_draws_water_without_a_graphics_chip() -> None:
    check_picture(None)


def test_draws_water_with_the_graphics_chip() -> None:
    try:
        painter = Painter()
    except OSError as e:
        pytest.skip(str(e))
    try:
        check_picture(painter)
    finally:
        painter.close()


def test_the_app_draws_the_same_water() -> None:
    copy = Path(__file__).parents[2] / "mobile/src/ui/water/shader.ts"
    # Different? Run: python scripts/sync_water.py
    assert SHADER.read_text(encoding="utf-8") in copy.read_text(encoding="utf-8")


def test_stop_drop_is_red() -> None:
    pytest.importorskip("PIL.Image")
    for flow in (0.0, 0.4, 3.3):
        drop = stop_drop(None, 2.0, flow)
        assert drop.getpixel((0, 0))[3] == 0
        red, green, blue, alpha = drop.getpixel((20, 40))
        assert alpha > 180
        assert red > 1.5 * max(green, blue)


def test_water_sloshes_and_comes_to_rest() -> None:
    water = Water()
    water.splash(BODY, 0.3, 0.9)
    assert water.drops
    peak = 0.0
    for _ in range(12):
        water.step(0.036, BODY)
        peak = max(peak, max(map(abs, water.heights)))
        assert abs(sum(water.heights)) < 0.6  # none is lost or added
    assert 0.02 < peak <= 0.5
    for _ in range(300):
        water.step(0.036, BODY)
    assert water.calm
    assert not water.drops


def test_news_falls_in_and_splashes() -> None:
    water = Water()
    water.pour(BODY)
    assert len(water.drops) == 1
    seen = 0
    for _ in range(20):
        water.step(0.036, BODY)
        seen = max(seen, len(water.drops))
    assert seen > 1


def test_busy_water_never_has_more_drops_than_the_shader_takes() -> None:
    water = Water()
    for i in range(400):
        water.splash(BODY, i % 10 / 10, 1.2)
        water.step(0.036, BODY, wild=1.0)
        assert len(water.drops) <= DROPS
        assert all(-0.5 <= h <= 0.5 for h in water.heights)


def test_settings() -> None:
    assert Settings.from_env({}, settings_file=False).island is True
    assert Settings.from_env({"JARVIS_ISLAND": "false"}, settings_file=False).island is False


def test_a_place_saved_by_an_older_version_does_no_harm(tmp_path: Path) -> None:
    file = tmp_path / "settings.env"
    file.write_text("JARVIS_ISLAND=true\nJARVIS_ISLAND_PLACE=0.200\n", encoding="utf-8")
    assert read_settings_file(file)["JARVIS_ISLAND"] == "true"


def test_listens_along_with_the_phone() -> None:
    island = Island()
    assert island.view({"state": "ready", "voice": "listening"}, 0).mode == "listening"
    assert island.view({"state": "ready", "voice": "thinking"}, 1).mode == "thinking"
    assert island.view({"state": "ready", "voice": None}, 2).mode == "idle"
    # A stop, a question or a running step matters more.
    assert island.view({"state": "stopped", "voice": "listening"}, 3).mode == "stopped"
    asks = {"task_id": "a", "state": "needs_user_input", "question": "Which one?"}
    said = island.view({"state": "ready", "voice": "listening", "active_task": asks}, 4)
    assert said.text == "Which one?"
