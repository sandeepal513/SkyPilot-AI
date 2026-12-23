from dataclasses import replace
import pytest

from tools import screen
from tools.targets import Control, Clarify, Region, choose

A = Region("Save", (-170, 10, -100, 30))
B = Region("Save", (230, 120, 300, 140))
NEAR = Region("Saturn account", (50, 120, 190, 140))
LINES = [A, B, NEAR]
BUTTON = Control("Save", "button", (215, 115, 310, 145), (4, (1, 2)), True, "Preferences")


def test_full_scan_uses_negative_origins_and_bounds(monkeypatch):
    box = [(2.1, 1), (18, 1), (18, 10.1), (2.1, 10.1)]
    monkeypatch.setattr(screen, "_engine",
                        lambda image: ([(box, "Save", .99), (box, "Noise", .1)], None))
    lines = list(screen.recognize(None, -100, -20))
    assert lines == [Region("Save", (-98, -19, -82, -9), .99)]
    assert lines[0].point == (-90, -14)


def test_late_match_reaches_bounded_prompt():
    lines = [Region("Later", (0, i, 10, i + 1)) for i in range(80)] + [A]
    prompt = screen.read_screen_text(30, "click Save", lines)
    assert len(prompt) == 30 and prompt[0]["box"] == A.box
    assert lines[-1] == A


@pytest.mark.parametrize("goal", ["click Save", "click Save near missing", "click Save near account2"])
def test_ambiguity_or_absent_context_stops(goal):
    with pytest.raises(Clarify) as exc:
        choose("Save", goal, LINES, {})
    assert "-135, 20" in str(exc.value) and "265, 130" in str(exc.value)


@pytest.mark.parametrize("goal", ["click Save near Saturn", 'click "Save" in the row with Saturn',
                                  "click Save in Preferences", "click the rightmost Save",
                                  "click Save button", "click the lower Save"])
def test_context_is_independent_of_reading_order(goal):
    for lines in (LINES, LINES[::-1]):
        assert choose("save", goal, lines, {B.point: BUTTON}).region == B


@pytest.mark.parametrize("name", ["Save as", "Saved", "Sove", "Click here to Save"])
def test_partial_or_fuzzy_match_is_never_clicked(name):
    with pytest.raises(Clarify):
        choose("Save", "click Save", [replace(A, text=name)], {})


def test_wrong_model_expansion_and_low_confidence():
    with pytest.raises(Clarify):
        choose("Save as", "click Save", [replace(B, text="Save as")], {})
    with pytest.raises(Clarify):
        choose("Save", "click Save", [replace(A, confidence=.60)], {})


@pytest.mark.parametrize("control", [replace(BUTTON, enabled=False), replace(BUTTON, name="Save all")])
def test_accessibility_disagreement(control):
    with pytest.raises(Clarify):
        choose("Save", "click Save", [B], {B.point: control})


def test_target_identity_and_motion():
    target = choose("Save", "click Save", [B], {B.point: BUTTON})
    assert target.stable(target)
    assert not target.stable(replace(target, control=replace(BUTTON, identity=(4, (3, 4)))))
    assert not target.stable(replace(target, region=A))


def test_moderate_reading_requires_accessibility_corroboration():
    line = replace(B, confidence=.76)
    assert choose("Save", "click Save", [line], {B.point: BUTTON}).control == BUTTON
    with pytest.raises(Clarify):
        choose("Save", "click Save", [line], {})
    with pytest.raises(Clarify):
        choose("Save", "click Save", [replace(line, confidence=.55)], {B.point: BUTTON})


def test_truncated_label_and_wrong_mouse_button():
    for command in ("click Save as", 'click "Save as"', "right-click Save"):
        with pytest.raises(Clarify):
            choose("Save", command, [B], {B.point: BUTTON})


def test_fresh_capture_reuses_only_unchanged_displays(monkeypatch):
    import mss
    import numpy as np

    class Shot:
        width = height = 1

        def __init__(self, value):
            self.raw = bytes([value] * 4)

        def __array__(self, dtype=None, copy=None):
            return np.frombuffer(self.raw, dtype=np.uint8).reshape(1, 1, 4)

    class Capture:
        monitors = [{}, {"left": -200, "top": 0}, {"left": 0, "top": 0}]
        values = {-200: 1, 0: 2}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def grab(self, monitor):
            return Shot(self.values[monitor["left"]])

    calls = []
    monkeypatch.setattr(mss, "mss", Capture)
    monkeypatch.setattr(screen, "_previous", {})
    monkeypatch.setattr(screen, "recognize", lambda img, x, y: calls.append(x) or [])
    screen.scan_screen()
    screen.scan_screen()
    assert calls == [-200, 0]
    Capture.values[-200] = 3
    screen.scan_screen()
    assert calls == [-200, 0, -200]
