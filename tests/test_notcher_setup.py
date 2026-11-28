"""Tests for core.notcher_setup: the four setups make the same cut.

The proof models the notcher's own frame, independent of how the setups were derived:
X along the clamped tube, out of its end; Y toward the saw's side of the notcher; Z the pivot
axis. The saw's centerline passes through the pivot, and the head at rotation phi sends the saw
in along (sin phi, -cos phi, 0): square to the tube at 0. A tube angle t (clockwise from REF
looking at the tube end) clamped with angle ``toward_saw`` facing +Y points along
cos(d) Y - sin(d) Z, d = t - toward_saw (looking at the end from +X, Y up, -Z is to the right).

From each setup this rebuilds the saw's line in the tube's own terms and compares it with what
the cope pass says: the line along w = cos(a) v1 + sin(a) M (a = 90 - notcher angle, M the
rotation mark's direction), through the offset, entering from the mark's side for setup 1.
"""
from __future__ import annotations

import math

import pytest

from core.cope_math import calculate_cope
from core.notcher_setup import notcher_setups, usable_setups
from models.cope_data import CopePass, ReceivingTube


def _pass(rotation: float, angle: float, offset: float = 0.0, offset_dir: float | None = None,
          through: bool = True) -> CopePass:
    return CopePass(
        notcher_angle=angle, rotation_mark=rotation, plunge_depth=1.0, is_pass_through=through,
        lobe_span_degrees=180.0, dominant=True, holesaw_depth_required=2.0,
        axis_offset=offset, axis_offset_direction=offset_dir,
    )


def _tube_dir(t: float, toward_saw: float) -> tuple[float, float]:
    """(Y, Z) of tube angle t in the notcher frame."""
    d = math.radians(t - toward_saw)
    return math.cos(d), -math.sin(d)


def _tube_angle(y: float, z: float, toward_saw: float) -> float:
    """Tube angle of a notcher-frame cross-section direction (Y, Z)."""
    return (toward_saw + math.degrees(math.atan2(-z, y))) % 360.0


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


PASSES = [
    _pass(0.0, 30.0, 0.875, 90.0),  # v31-like: mark on REF, offset square to it
    _pass(347.7, 41.3, 0.3, 77.7),  # lopsided
    _pass(123.4, 12.5),  # crossing
    _pass(200.0, 55.0, 0.5, 290.0, through=False),  # a plunge
]


@pytest.mark.parametrize("cope_pass", PASSES)
def test_every_setup_cuts_the_same_line(cope_pass: CopePass) -> None:
    alpha = math.radians(90.0 - cope_pass.notcher_angle)
    for setup in notcher_setups(cope_pass):
        phi = math.radians(setup.head_rotation)
        approach = (math.sin(phi), -math.cos(phi), 0.0)  # notcher frame
        # along the tube, and around it, in the tube's terms
        along = approach[0]
        around = _tube_angle(approach[1], approach[2], setup.toward_saw)
        # the line is w = cos(a) v1 + sin(a) M; setup 1 enters along -w
        assert abs(along) == pytest.approx(math.cos(alpha), abs=1e-9), setup
        sign = -1.0 if setup.plunge_ok else 1.0
        assert along == pytest.approx(sign * math.cos(alpha), abs=1e-9), setup
        mark_side = (cope_pass.rotation_mark + (180.0 if sign < 0 else 0.0)) % 360.0
        assert _angle_diff(around, mark_side) < 1e-6, setup
        assert _angle_diff(setup.saw_enters_from, (around + 180.0) % 360.0) < 0.051, setup


@pytest.mark.parametrize("cope_pass", [p for p in PASSES if p.axis_offset_direction is not None])
def test_offset_lies_along_the_pivot_and_flips_with_the_tube(cope_pass: CopePass) -> None:
    """Above/below center moves the tube along the pivot axis: the offset has no Y part."""
    assert cope_pass.axis_offset_direction is not None
    sides = {}
    for setup in notcher_setups(cope_pass):
        y, z = _tube_dir(cope_pass.axis_offset_direction, setup.toward_saw)
        assert y == pytest.approx(0.0, abs=1e-9), setup
        sides[setup.number] = (z > 0, setup.offset_side)
    assert sides[1][0] == sides[2][0] != sides[3][0] == sides[4][0]
    assert [sides[n][1] for n in (1, 2, 3, 4)] == ["as_planned", "as_planned", "opposite", "opposite"]


def test_setup_numbers_and_flips() -> None:
    setups = notcher_setups(_pass(10.0, 30.0))
    assert [(s.number, s.tube_turned, s.head_swung) for s in setups] == [
        (1, False, False), (2, False, True), (3, True, False), (4, True, True),
    ]
    assert [s.head_rotation for s in setups] == [-30.0, 150.0, 30.0, -150.0]
    assert [s.toward_saw for s in setups] == [10.0, 10.0, 190.0, 190.0]
    assert [s.plunge_ok for s in setups] == [True, False, False, True]


def test_square_cut_rotations() -> None:
    setups = notcher_setups(_pass(0.0, 0.0))
    assert [s.head_rotation for s in setups] == [0.0, 180.0, 0.0, 180.0]


def test_crossing_has_no_offset_side() -> None:
    assert all(s.offset_side is None for s in notcher_setups(_pass(45.0, 20.0)))


def test_usable_setups() -> None:
    assert [s.number for s in usable_setups(_pass(0.0, 30.0))] == [1, 2, 3, 4]
    assert [s.number for s in usable_setups(_pass(0.0, 30.0, through=False))] == [1, 4]


def test_angles_wrap() -> None:
    setups = notcher_setups(_pass(359.95, 89.9))
    assert all(0.0 <= s.toward_saw < 360.0 and 0.0 <= s.saw_enters_from < 360.0 for s in setups)
    assert all(-180.0 < s.head_rotation <= 180.0 for s in setups)


def test_a_real_offset_pass_has_its_offset_along_the_pivot() -> None:
    """From calculate_cope: the offset is square to the plane of the cut's angle."""
    a = math.radians(50.0)
    v1 = (0.0, math.cos(a), math.sin(a))
    n = (0.0, -v1[2], v1[1])
    result = calculate_cope(v1, 1.75, [ReceivingTube((1.0, 0.0, 0.0), 1.75, "rail",
                                                     (2.0, 0.4 * n[1], 0.4 * n[2]))],
                            (1.0, 0.0, 0.0), tube_point=(0.0, -3.0 * v1[1], -3.0 * v1[2]))
    (cope_pass,) = result.passes
    assert cope_pass.axis_offset_direction is not None
    assert _angle_diff(cope_pass.axis_offset_direction, cope_pass.rotation_mark) == pytest.approx(90.0, abs=0.11)
    test_offset_lies_along_the_pivot_and_flips_with_the_tube(cope_pass)
