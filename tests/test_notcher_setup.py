"""Tests for core.notcher_setup: the four setups make the same cut.

The proof models the notcher's own frame, independent of how the setups were derived:
X along the clamped tube, out of its end; Y toward the saw's side of the notcher; Z the pivot
axis. The saw's centerline passes through the pivot, and the head at rotation phi sends the saw
in along (sin phi, -cos phi, 0): square to the tube at 0. A tube angle t (clockwise from REF
looking at the tube end) clamped with angle ``facing_left`` facing +Y points along
cos(d) Y - sin(d) Z, d = t - facing_left (looking at the end from +X, Y up, -Z is to the right).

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


def _tube_dir(t: float, facing_left: float) -> tuple[float, float]:
    """(Y, Z) of tube angle t in the notcher frame."""
    d = math.radians(t - facing_left)
    return math.cos(d), -math.sin(d)


def _tube_angle(y: float, z: float, facing_left: float) -> float:
    """Tube angle of a notcher-frame cross-section direction (Y, Z)."""
    return (facing_left + math.degrees(math.atan2(-z, y))) % 360.0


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
        around = _tube_angle(approach[1], approach[2], setup.facing_left)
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
        y, z = _tube_dir(cope_pass.axis_offset_direction, setup.facing_left)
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
    assert [s.facing_left for s in setups] == [10.0, 10.0, 190.0, 190.0]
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
    assert all(0.0 <= s.facing_left < 360.0 and 0.0 <= s.saw_enters_from < 360.0 for s in setups)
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


# -- check_pass on the measured VersaNotcher -------------------------------------------------

from dataclasses import replace  # noqa: E402
from pathlib import Path  # noqa: E402

from core.notcher_setup import check_pass  # noqa: E402
from models.units import UnitConfig  # noqa: E402
from TubeFabrication.storage.notchers import notchers_path, read_notchers  # noqa: E402

INCHES = UnitConfig.from_unit_name("in")
MM = UnitConfig.from_unit_name("mm")
(VERSA,), _ = read_notchers(notchers_path(str(Path(__file__).resolve().parent.parent)))
MISS_175 = 1.489 - 1.304 * 0.875  # sideways miss for 1.75 tube, inches


def _check(cope_pass: CopePass, **kw: object):  # type: ignore[no-untyped-def]
    args: dict[str, object] = {"units": INCHES, "tube_od": 1.75, "receiver_od": 1.75}
    args.update(kw)
    return check_pass(cope_pass, VERSA, **args)  # type: ignore[arg-type]


def _by_number(check, number: int):  # type: ignore[no-untyped-def]
    return next(s for s in check.setups if s.setup.number == number)


def _depth_pass(angle: float, **kw: object) -> CopePass:
    """A 1.75-on-1.75 pass with the saw depth it really needs (OD / sin of saw-to-tube angle)."""
    p = _pass(0.0, angle, **kw)  # type: ignore[arg-type]
    return replace(p, holesaw_depth_required=1.75 / math.sin(math.radians(90.0 - angle)))


class TestCheckPass:
    def test_v31_angle_both_sides_work(self) -> None:
        """30 from square = dial 60: through on both sides (limits 32.5 left, 45 right)."""
        check = _check(_depth_pass(30.0))
        assert check.ok and check.problems == ()
        s1, s2, s3, s4 = (_by_number(check, n) for n in (1, 2, 3, 4))
        assert (s1.side, s1.dial, s1.usable) == ("left", 60.0, True)
        assert (s4.side, s4.dial, s4.usable) == ("right", 60.0, True)
        assert (s3.side, s3.dial, s3.reachable, s3.cuts_through) == ("left", 120.0, True, None)
        assert any("not measured" in p for p in s3.problems)
        assert (s2.side, s2.reachable) == ("right", False)
        assert any("past the right swing" in p for p in s2.problems)
        assert check.recommended is not None and check.recommended.setup.number in (1, 4)

    def test_saw_is_the_shortest_deep_enough(self) -> None:
        """2.02 of cut at dial 60: the 2 deep saw is short, the 3 deep one is picked."""
        saw = _check(_depth_pass(30.0)).saw.saw
        assert saw is not None and saw.depth / 2.54 == pytest.approx(3.0)
        saw = _check(_depth_pass(0.0)).saw.saw  # square: 1.75 of cut
        assert saw is not None and saw.depth / 2.54 == pytest.approx(2.0)

    def test_dial_40_only_left(self) -> None:
        check = _check(_depth_pass(50.0))
        assert _by_number(check, 1).usable and _by_number(check, 1).dial == 40.0
        right = _by_number(check, 4)
        assert right.cuts_through is False and not right.usable
        assert any("below 45" in p for p in right.problems)
        assert check.recommended is not None and check.recommended.setup.number == 1

    def test_dial_30_cannot_be_cut(self) -> None:
        check = _check(_depth_pass(60.0))
        assert not check.ok and check.recommended is None
        assert _by_number(check, 1).cuts_through is False

    def test_v31_axle_has_no_saw(self) -> None:
        check = _check(_depth_pass(30.0), receiver_od=3.5)
        assert not check.ok and check.saw.saw is None
        assert "no holesaw the size of the receiver (3.5)" in check.problems

    def test_too_deep_for_every_saw(self) -> None:
        p = replace(_pass(0.0, 30.0), holesaw_depth_required=4.5)
        check = _check(p)
        assert check.saw.saw is None and "deepest saw of that size cuts 4.000" in check.saw.problem

    def test_offset_too_big_and_tube_too_big(self) -> None:
        check = _check(replace(_depth_pass(30.0), axis_offset=1.5), tube_od=2.5)
        assert not check.ok
        assert any("offset 1.500" in p for p in check.problems)
        assert any("tube OD 2.5" in p for p in check.problems)

    def test_plunge_rules_out_2_and_3(self) -> None:
        check = _check(replace(_depth_pass(30.0), is_pass_through=False))
        for n in (2, 3):
            assert any("plunge" in p for p in _by_number(check, n).problems)
        assert not any("plunge" in p for p in _by_number(check, 1).problems)

    def test_cut_shift_from_the_sideways_miss(self) -> None:
        """Pivot right of the tube: swung left the cut moves toward the end, right toward the jaws."""
        check = _check(_depth_pass(45.0))  # dial 45
        assert _by_number(check, 1).cut_shift == pytest.approx(MISS_175, abs=1e-3)
        assert _by_number(check, 4).cut_shift == pytest.approx(-MISS_175, abs=1e-3)
        square = _check(_depth_pass(0.0))  # dial 90: no shift
        assert _by_number(square, 1).cut_shift == pytest.approx(0.0, abs=1e-9)

    def test_straight_needed_square_t(self) -> None:
        """Square T, same sizes: the long point sits at the pivot, so the jaws need D = 5 3/8."""
        result = calculate_cope((0.0, 0.0, 1.0), 1.75, [ReceivingTube((1.0, 0.0, 0.0), 1.75)], (0.0, 1.0, 0.0))
        (cope_pass,) = result.passes
        check = _check(cope_pass, z_profile=result.z_profile)
        assert _by_number(check, 1).straight_needed == pytest.approx(5.375, abs=1e-3)
        short = _check(cope_pass, z_profile=result.z_profile, available_straight=4.0)
        assert not short.ok
        assert any("needs 5.375 of straight tube" in p for p in _by_number(short, 1).problems)
        assert _check(cope_pass, z_profile=result.z_profile, available_straight=6.0).ok

    def test_straight_needed_follows_the_shift(self) -> None:
        z = [0.0] * 180 + [0.5] * 180
        check = _check(_depth_pass(45.0), z_profile=z)
        left, right = _by_number(check, 1), _by_number(check, 4)
        assert left.straight_needed == pytest.approx(5.375 + MISS_175, abs=1e-3)
        assert right.straight_needed == pytest.approx(5.375 - MISS_175, abs=1e-3)
        assert check.recommended is right  # least straight first

    def test_cut_reaching_the_jaws(self) -> None:
        z = [0.0] * 359 + [2.5]  # deepest point 2.5 behind the pivot, jaws at 2 3/8
        check = _check(_depth_pass(0.0), z_profile=z)
        assert any("into the jaws" in p for p in _by_number(check, 1).problems)

    def test_clamp_on_bend_uses_the_near_jaw(self) -> None:
        relaxed = replace(VERSA, clamp_on_bend=True)
        check = check_pass(_depth_pass(0.0), relaxed, units=INCHES, tube_od=1.75,
                           receiver_od=1.75, z_profile=[0.0] * 360)
        assert _by_number(check, 1).straight_needed == pytest.approx(2.375, abs=1e-3)

    def test_dial_marks(self) -> None:
        assert _by_number(_check(_depth_pass(30.0)), 1).dial_marks == (60.0, 60.0)
        assert _by_number(_check(_depth_pass(58.3)), 1).dial_marks == (30.0, 32.5)

    def test_metric_gives_the_same_answers(self) -> None:
        z = [0.0] * 180 + [0.5] * 180
        imperial = _check(_depth_pass(45.0), z_profile=z)
        p = _depth_pass(45.0)
        metric_pass = replace(p, holesaw_depth_required=p.holesaw_depth_required * 25.4)
        metric = check_pass(metric_pass, VERSA, units=MM, tube_od=44.45, receiver_od=44.45,
                            z_profile=[v * 25.4 for v in z])
        for a, b in zip(imperial.setups, metric.setups, strict=True):
            assert a.problems == b.problems
            assert b.cut_shift == pytest.approx(a.cut_shift * 25.4, abs=0.01)
            assert b.straight_needed == pytest.approx(a.straight_needed * 25.4, abs=0.01)

    @pytest.mark.parametrize("bad", [0.0, -1.0, math.nan])
    def test_bad_sizes(self, bad: float) -> None:
        with pytest.raises(ValueError):
            _check(_depth_pass(30.0), tube_od=bad)
        with pytest.raises(ValueError):
            _check(_depth_pass(30.0), receiver_od=bad)


def test_offset_way_matches_the_notcher_frame() -> None:
    """Up/down from an explicit world frame: forward (toward the tube end), left, up."""
    forward, left = (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0)
    up = (forward[1] * left[2] - forward[2] * left[1],
          forward[2] * left[0] - forward[0] * left[2],
          forward[0] * left[1] - forward[1] * left[0])
    assert up == (0.0, 0.0, 1.0)
    for direction in (0.0, 77.7, 90.0, 200.0, 290.0):
        p = replace(_depth_pass(30.0), rotation_mark=10.0, axis_offset=0.5,
                    axis_offset_direction=direction)
        for setup in _check(p).setups:
            # tube angle t points along cos(d) left - sin(d) up, d = t - facing_left
            d = math.radians(direction - setup.setup.facing_left)
            vertical = -math.sin(d)
            if abs(vertical) < 1e-9:
                continue  # offset not along the pivot: not a real joint
            assert setup.offset_way == ("up" if vertical > 0 else "down"), (direction, setup)


def test_mark_faces_the_saw_in_setups_1_and_4() -> None:
    for s in notcher_setups(_pass(10.0, 30.0)):
        side = {1: "left", 2: "right", 3: "left", 4: "right"}[s.number]
        assert (s.mark_faces == side) == (s.number in (1, 4))
