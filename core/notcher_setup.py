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

from dataclasses import dataclass
from typing import Literal

from ..models.cope_data import CopePass

HALF_TURN = 180.0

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
        toward_saw: The tube angle that faces the saw's side of the notcher when clamped
            (clockwise from REF looking at the tube end).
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
    toward_saw: float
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
            toward_saw=_angle(mark + (HALF_TURN if turned else 0.0)),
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
