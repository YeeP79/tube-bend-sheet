"""The four ways to set up one cope pass on a holesaw notcher.

A notcher's head turns about a pivot axis; the tube is clamped across the head's square
position. One cut (the saw's centerline, fixed relative to the tube by the cope) can be set up
four ways, combining two independent flips:

- **head swung 180°** about the pivot, the tube left as it is;
- **tube turned 180°** about its own axis in the vise, which mirrors the head angle to the other
  side of square and moves the offset to the other side of center.

The saw cuts along the same line in all four, but it enters the tube from the mark's side
(setups 1 and 4) or from the opposite side (2 and 3). A push-through cut doesn't care; a plunge
(a multi-pass cut stopped at a depth) removes material only on the side the saw enters, so it
needs setup 1 or 4.

Frame (the notcher's, dial-agnostic): head rotation is degrees about the pivot from square, with
setup 1 at ``-notcher_angle``. How the dial reads each rotation comes from the notcher profile.
Tube angles are degrees clockwise from REF looking at the tube end, as everywhere on the cope.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..models.cope_data import CopePass
from ..models.notcher import SQUARE_DEG, Holesaw, Notcher, SwingSide
from ..models.units import UnitConfig

HALF_TURN = 180.0
_CM_PER_INCH = 2.54

SetupNumber = Literal[1, 2, 3, 4]
OffsetSide = Literal["as_planned", "opposite"]

_FLIPS: tuple[tuple[SetupNumber, bool, bool], ...] = (
    (1, False, False),
    (2, False, True),
    (3, True, False),
    (4, True, True),
)
"""(setup, tube turned, head swung)."""


@dataclass(frozen=True, slots=True)
class NotcherSetup:
    """One way to set up a cope pass.

    Attributes:
        number: 1 as planned, 2 head swung, 3 tube turned, 4 both.
        tube_turned: The tube is turned 180° in the vise from setup 1.
        head_swung: The head is swung 180° about the pivot from setup 1.
        facing_left: The tube angle that faces left when clamped (clockwise from REF looking at
            the tube end). Left is the saw's side in setup 1.
        mark_faces: Which side the rotation mark faces when clamped (the saw's side in
            setups 1 and 4).
        head_rotation: Degrees about the pivot from square, (-180, 180]; setup 1 is
            ``-notcher_angle``.
        offset_side: Which side of center the saw goes, relative to setup 1; None when the
            centerlines cross.
        saw_enters_from: The tube angle the saw enters from (relative to the tube).
        plunge_ok: The saw enters from the mark's side, so a plunge cut comes out right.
    """

    number: SetupNumber
    tube_turned: bool
    head_swung: bool
    facing_left: float
    mark_faces: SwingSide
    head_rotation: float
    offset_side: OffsetSide | None
    saw_enters_from: float
    plunge_ok: bool


def _angle(value: float) -> float:
    """Degrees in [0, 360)."""
    return round(value % 360.0, 1) % 360.0


def _signed(value: float) -> float:
    """Degrees in (-180, 180]."""
    wrapped = value % 360.0
    return round(wrapped - 360.0 if wrapped > HALF_TURN else wrapped, 1)


def notcher_setups(cope_pass: CopePass) -> list[NotcherSetup]:
    """The four setups of one pass, setup 1 first.

    Args:
        cope_pass: The pass (its rotation mark, notcher angle and offset).

    Returns:
        Setups 1 to 4. Reachability on a given notcher (its head travel) is not checked here.
    """
    mark = cope_pass.rotation_mark
    lean = cope_pass.notcher_angle
    offset = cope_pass.axis_offset_direction is not None
    setups: list[NotcherSetup] = []
    for number, turned, swung in _FLIPS:
        # turning the tube mirrors the head angle; swinging the head adds half a turn
        rotation = (lean if turned else -lean) + (HALF_TURN if swung else 0.0)
        enters_from_mark_side = turned == swung
        setups.append(NotcherSetup(
            number=number,
            tube_turned=turned,
            head_swung=swung,
            facing_left=_angle(mark + (HALF_TURN if turned else 0.0)),
            mark_faces="right" if turned else "left",
            head_rotation=_signed(rotation),
            offset_side=None if not offset else ("opposite" if turned else "as_planned"),
            saw_enters_from=_angle(mark if enters_from_mark_side else mark + HALF_TURN),
            plunge_ok=enters_from_mark_side,
        ))
    return setups


def usable_setups(cope_pass: CopePass) -> list[NotcherSetup]:
    """The setups that make this pass's cut: all four for a push-through, 1 and 4 for a plunge.

    Args:
        cope_pass: The pass.

    Returns:
        The usable setups, setup 1 first.
    """
    return [s for s in notcher_setups(cope_pass) if cope_pass.is_pass_through or s.plunge_ok]


# ---------------------------------------------------------------------------
# Checks against a notcher profile
# ---------------------------------------------------------------------------

SAW_DIAMETER_MATCH_IN = 1.0 / 32.0
"""A saw within this of the receiver's OD cuts it (inches; holesaws come in 1/16 steps)."""

_SIDE_OF_SETUP: dict[SetupNumber, SwingSide] = {1: "left", 2: "right", 3: "left", 4: "right"}
"""Setup 1 is defined with the saw swung left (its mark faces left); 4 is its mirror on the
right; 2 and 3 put the saw past square, on the jaw side (dial 180 - a)."""


@dataclass(frozen=True, slots=True)
class SawChoice:
    """A holesaw for this pass.

    Attributes:
        saw: The saw, or None when none fits.
        problem: Why no saw fits, or "" when one does.
    """

    saw: Holesaw | None
    problem: str = ""


@dataclass(frozen=True, slots=True)
class SetupCheck:
    """One setup of a pass, checked on a notcher.

    Lengths are display units. Positive ``cut_shift`` moves the cut toward the tube end.

    Attributes:
        setup: The setup.
        side: Which way the saw is swung.
        dial: The exact dial reading.
        dial_marks: The dial marks either side of it (equal when on a mark).
        reachable: The dial reading is within this side's travel.
        cuts_through: The saw cuts all the way through here (measured limit); None when
            this range was never measured on the notcher.
        cut_shift: How far the cut center moves along the tube from the pivot, from the
            sideways miss between pivot and tube.
        straight_needed: Straight tube needed from the tube end (long point) back to the
            first bend's tangent, so the jaws grip straight tube; None when not computed.
        offset_way: Which way to move the saw off center ("up" or "down"); None when the
            centerlines cross.
        problems: Why this setup cannot make the cut ([] when it can).
    """

    setup: NotcherSetup
    side: SwingSide
    dial: float
    dial_marks: tuple[float, float]
    reachable: bool
    cuts_through: bool | None
    cut_shift: float
    straight_needed: float | None
    offset_way: Literal["up", "down"] | None
    problems: tuple[str, ...]

    @property
    def usable(self) -> bool:
        """Nothing stops this setup from making the cut."""
        return not self.problems


@dataclass(frozen=True, slots=True)
class PassCheck:
    """A cope pass checked on a notcher.

    Attributes:
        notcher: The notcher's name.
        saw: The holesaw choice.
        problems: Problems that stop every setup (tube size, offset, saw).
        setups: Every setup, checked.
        recommended: The usable setup to use, or None when none is.
    """

    notcher: str
    saw: SawChoice
    problems: tuple[str, ...]
    setups: tuple[SetupCheck, ...]
    recommended: SetupCheck | None

    @property
    def ok(self) -> bool:
        """The notcher can make this cut."""
        return self.recommended is not None


def _marks(dial: float, step: float) -> tuple[float, float]:
    """The dial marks below and above a reading (equal when it is on a mark)."""
    below = math.floor(dial / step + 1e-9) * step
    above = below if abs(dial - below) < 1e-6 else below + step
    return round(below, 3), round(above, 3)


def _choose_saw(
    cope_pass: CopePass, notcher: Notcher, receiver_od: float, to_cm: float,
) -> SawChoice:
    """The shortest saw of the receiver's size that cuts deep enough."""
    tolerance_cm = SAW_DIAMETER_MATCH_IN * _CM_PER_INCH
    sized = [
        saw for saw in notcher.holesaws
        if abs(saw.diameter - receiver_od * to_cm) <= tolerance_cm
    ]
    if not sized:
        return SawChoice(None, f"no holesaw the size of the receiver ({receiver_od:g})")
    needed_cm = cope_pass.holesaw_depth_required * to_cm
    deep_enough = sorted((s for s in sized if s.depth >= needed_cm), key=lambda s: s.depth)
    if not deep_enough:
        deepest = max(sized, key=lambda s: s.depth)
        return SawChoice(
            None,
            f"needs {cope_pass.holesaw_depth_required:.3f} of cutting depth; the deepest "
            f"saw of that size cuts {deepest.depth / to_cm:.3f}",
        )
    return SawChoice(deep_enough[0])


def _offset_way(cope_pass: CopePass, setup: NotcherSetup) -> Literal["up", "down"] | None:
    """Which way the saw moves off center for this setup.

    Clamped, tube angle ``facing_left`` points left, and the offset lies along the vertical
    pivot axis, 90 degrees around the tube from it. With X along the tube toward its end and
    Y to the left, up is X x Y; going clockwise (looking at the tube end) from the left-facing
    angle, 90 degrees points down and 270 points up.
    """
    direction = cope_pass.axis_offset_direction
    if direction is None:
        return None
    turn = (direction - setup.facing_left) % 360.0
    return "down" if abs(turn - 90.0) < abs(turn - 270.0) else "up"


def check_pass(
    cope_pass: CopePass,
    notcher: Notcher,
    *,
    units: UnitConfig,
    tube_od: float,
    receiver_od: float,
    z_profile: list[float] | None = None,
    available_straight: float | None = None,
) -> PassCheck:
    """Check one cope pass on a notcher: saw, offset, and each setup's dial, cut-through
    limit, cut shift and straight tube needed.

    Args:
        cope_pass: The pass.
        notcher: The notcher profile.
        units: The display units the cope and the lengths here are in.
        tube_od: The coped tube's OD.
        receiver_od: This pass's receiver OD (the saw's size).
        z_profile: The cope's raw z-profile, for a single-pass cope (depth behind the point
            where the saw's centerline crosses the tube); None skips the straight-length check.
        available_straight: Straight tube between the tube end (long point) and the first
            bend's tangent; None when unknown (a straight tube, say).

    Returns:
        The check, with a recommended setup when one can make the cut.

    Raises:
        ValueError: A size is not a positive number.
    """
    for name, value in (("tube_od", tube_od), ("receiver_od", receiver_od)):
        if not (math.isfinite(value) and value > 0):
            raise ValueError(f"{name} must be a positive number, got {value}")
    to_cm = 1.0 / units.cm_to_unit
    from_cm = units.cm_to_unit
    problems: list[str] = []
    if not notcher.tube_od_min <= tube_od * to_cm <= notcher.tube_od_max:
        problems.append(
            f"tube OD {tube_od:g} is outside what the notcher clamps "
            f"({notcher.tube_od_min * from_cm:g} to {notcher.tube_od_max * from_cm:g})"
        )
    if cope_pass.axis_offset * to_cm > notcher.offset_max + 1e-9:
        problems.append(
            f"offset {cope_pass.axis_offset:.3f} is more than the notcher's "
            f"{notcher.offset_max * from_cm:.3f}"
        )
    saw = _choose_saw(cope_pass, notcher, receiver_od, to_cm)
    if saw.saw is None:
        problems.append(saw.problem)

    a = SQUARE_DEG - cope_pass.notcher_angle  # angle between saw and tube
    miss = notcher.lateral_miss.at(tube_od * to_cm) * from_cm if notcher.lateral_miss else 0.0
    jaw_far = (notcher.pivot_to_near_jaw if notcher.clamp_on_bend else notcher.pivot_to_far_jaw)
    jaw_far *= from_cm
    jaw_near = notcher.pivot_to_near_jaw * from_cm

    checks: list[SetupCheck] = []
    for setup in notcher_setups(cope_pass):
        side = _SIDE_OF_SETUP[setup.number]
        swing = notcher.swing(side)
        dial = a if setup.number in (1, 4) else HALF_TURN - a
        reachable = dial <= swing.travel + 1e-9
        cuts_through: bool | None = None
        if dial <= SQUARE_DEG and swing.min_cut_through is not None:
            cuts_through = dial >= swing.min_cut_through - 1e-9
        # The saw's centerline crosses the tube's this far along it from the pivot
        tangent = math.tan(math.radians(dial))
        shift = 0.0 if abs(tangent) > 1e12 else miss / tangent * (1.0 if side == "left" else -1.0)

        setup_problems: list[str] = []
        if not reachable:
            setup_problems.append(f"dial {dial:.1f} is past the {side} swing ({swing.travel:g})")
        if cuts_through is False:
            setup_problems.append(
                f"below {swing.min_cut_through:g} swung {side} the saw does not cut all the "
                "way through"
            )
        elif cuts_through is None and reachable:
            setup_problems.append(f"not measured on this notcher at {dial:.1f} swung {side}")
        if not cope_pass.is_pass_through and not setup.plunge_ok:
            setup_problems.append("a plunge cut needs the saw on the mark's side")

        needed: float | None = None
        if z_profile:
            nearest, deepest = min(z_profile), max(z_profile)
            needed = shift - nearest + jaw_far
            if shift - deepest < -jaw_near - 1e-9:
                setup_problems.append("the cut reaches back into the jaws")
            if available_straight is not None and needed > available_straight + 1e-9:
                setup_problems.append(
                    f"needs {needed:.3f} of straight tube behind the cut; this end has "
                    f"{available_straight:.3f}"
                )
        checks.append(SetupCheck(
            setup=setup, side=side, dial=round(dial, 3), dial_marks=_marks(dial, notcher.dial_step),
            reachable=reachable, cuts_through=cuts_through, cut_shift=round(shift, 4),
            straight_needed=None if needed is None else round(needed, 4),
            offset_way=_offset_way(cope_pass, setup), problems=tuple(setup_problems),
        ))

    usable = [c for c in checks if c.usable] if not problems else []
    recommended = min(
        usable,
        key=lambda c: (c.straight_needed if c.straight_needed is not None else 0.0, c.setup.number),
        default=None,
    )
    return PassCheck(
        notcher=notcher.name, saw=saw, problems=tuple(problems), setups=tuple(checks),
        recommended=recommended,
    )
