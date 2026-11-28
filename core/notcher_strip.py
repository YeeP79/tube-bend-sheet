"""The notcher setup sheet: a 1:1 wrap strip and a short setup card for one cope pass.

The strip wraps around the tube near its end, TUBE END edge toward the end, printed side out,
like the cope wrap template: left to right on it runs clockwise looking at the tube end, from
REF. It carries the REF line, degree ticks, the line that faces the saw, and, for an offset
joint, the line the saw's center moves toward. The card says how to set the notcher, in the
notcher's own terms (dial reading, swing side, offset up or down), or why this notcher can't
make the cut.

Zero Fusion dependencies.
"""

from __future__ import annotations

import math
import textwrap
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from ..models.cope_data import CopePass
from ..models.notcher import Notcher
from ..models.units import UnitConfig
from .formatting import format_length
from .notcher_setup import HALF_TURN, PassCheck, SetupCheck
from .svg_draw import (
    FONT_SIZE_SMALL,
    add_dashed_line,
    add_line,
    add_scale_bar,
    add_template_background,
    add_text,
    create_svg_root,
)

STRIP_HEIGHT = 1.0
"""Strip height (inches): enough to tape on, short enough to sit near the tube end."""
TICK_EVERY_DEG = 15
LABEL_EVERY_DEG = 45
MARGIN = 0.3
TITLE_SIZE = 0.16
CARD_SIZE = 0.11
CARD_LINE = 0.17
CARD_CHAR_WIDTH = 0.062
"""Conservative average glyph width at CARD_SIZE (inches), for wrapping card lines."""
LABEL_CHAR_WIDTH = 0.052
"""Conservative average glyph width at FONT_SIZE_SMALL (inches), for spacing strip labels."""
LABEL_ROWS_Y = (0.2, 0.36, 0.52)
"""Label baselines below the strip's top edge; a label that would collide drops a row."""
LABEL_GAP = 0.08
CONTINUATION_INDENT = 0.25
SCALE_BAR_INSET = 0.75
"""The scale bar's caption is centered on it and wider than it: keep it inside the margin."""

REF_COLOR = "#228833"
SAW_COLOR = "#CC3333"
OFFSET_COLOR = "#2266AA"
TEXT_COLOR = "#222222"


@dataclass(frozen=True, slots=True)
class StripMark:
    """A labeled line on the strip.

    Attributes:
        angle: Degrees clockwise from REF looking at the tube end.
        label: Printed beside the line.
        color: Line color.
        dashed: Dashed instead of solid.
    """

    angle: float
    label: str
    color: str
    dashed: bool = False


def _length(value: float, units: UnitConfig, precision: int) -> str:
    return format_length(value, precision, units)


def _dial_text(setup: SetupCheck) -> str:
    """The dial reading as the fabricator sets it."""
    below, above = setup.dial_marks
    if below == above:
        return f"{below:g}"
    nearer = below if setup.dial - below <= above - setup.dial else above
    return f"{setup.dial:.1f}: between {below:g} and {above:g}, closer to {nearer:g}"


def _faces_saw(cope_pass: CopePass, setup: SetupCheck) -> float:
    """The tube angle that faces the saw when clamped for this setup."""
    mark = cope_pass.rotation_mark
    return (mark if setup.setup.mark_faces == setup.side else mark + HALF_TURN) % 360.0


def strip_marks(cope_pass: CopePass, check: PassCheck) -> list[StripMark]:
    """The lines printed on the strip.

    Args:
        cope_pass: The pass.
        check: Its check on the notcher.

    Returns:
        REF, a FACE SAW line per angle some usable setup faces the saw with (labeled with
        those setups), and the OFFSET line for an offset joint.
    """
    marks = [StripMark(0.0, "REF", REF_COLOR)]
    by_angle: dict[float, list[SetupCheck]] = {}
    for setup in check.setups:
        if setup.usable:
            by_angle.setdefault(round(_faces_saw(cope_pass, setup), 1), []).append(setup)
    for angle, setups in sorted(by_angle.items()):
        names = ", ".join(f"{s.setup.number} ({s.side})" for s in setups)
        marks.append(StripMark(angle, f"FACE SAW: setup {names}", SAW_COLOR))
    if cope_pass.axis_offset_direction is not None:
        marks.append(StripMark(cope_pass.axis_offset_direction, "OFFSET: saw center this way",
                               OFFSET_COLOR, dashed=True))
    return marks


def seam_angle(angles: list[float]) -> float:
    """Where the strip's ends meet: the middle of the widest gap between its lines.

    Args:
        angles: The lines' angles (degrees).

    Returns:
        The seam angle in [0, 360).
    """
    ordered = sorted({a % 360.0 for a in angles}) or [0.0]
    gaps = [
        ((ordered[(i + 1) % len(ordered)] - a) % 360.0 or 360.0, a)
        for i, a in enumerate(ordered)
    ]
    width, start = max(gaps)
    return (start + width / 2.0) % 360.0


def notcher_card(
    cope_pass: CopePass,
    check: PassCheck,
    notcher: Notcher,
    *,
    units: UnitConfig,
    precision: int,
    setup: SetupCheck | None = None,
) -> list[str]:
    """The setup card's lines.

    Args:
        cope_pass: The pass (lengths in ``units``).
        check: Its check on the notcher.
        notcher: The notcher profile.
        units: Display units of the pass and the check.
        precision: Display precision (as format_length).
        setup: The setup to describe; the recommended one when None.

    Returns:
        Numbered steps, or the reasons the notcher can't make the cut.

    Raises:
        ValueError: ``setup`` is not one of the check's usable setups.
    """
    chosen = setup or check.recommended
    if chosen is None:
        reasons = list(check.problems)
        for s in check.setups:
            reasons.extend(f"setup {s.setup.number} (saw {s.side}): {p}" for p in s.problems)
        return [f"The {notcher.name} can't make this cut:", *(f"- {r}" for r in reasons),
                "Use the full wrap template."]
    if chosen not in check.setups or not chosen.usable:
        raise ValueError("setup must be one of the check's usable setups")
    saw = check.saw.saw
    if saw is None:  # a usable setup implies a saw; guard the invariant
        raise ValueError("a usable setup needs a saw")
    from_cm = units.cm_to_unit
    lines = [
        f"1. Saw: {_length(saw.diameter * from_cm, units, precision)} holesaw, "
        f"{_length(saw.depth * from_cm, units, precision)} deep.",
        "2. Wrap the strip near the tube end, TUBE END edge at the end, REF on the tube's "
        "REF line (back of the bend). Mark the FACE SAW line for this setup.",
        f"3. Swing the saw {chosen.side} and set the dial to {_dial_text(chosen)}.",
        "4. Clamp the tube with the FACE SAW line facing the saw.",
    ]
    if chosen.offset_way is None:
        center = _length(notcher.offset_center_reading * from_cm, units, precision)
        lines.append(f"5. Offset: centered (scale at {center}).")
    else:
        lines.append(
            f"5. Offset: move the saw {chosen.offset_way} "
            f"{_length(cope_pass.axis_offset, units, precision)} from center, toward the "
            "OFFSET line on the strip."
        )
    if chosen.straight_needed is not None:
        lines.append(
            f"6. Needs {_length(chosen.straight_needed, units, precision)} of straight tube "
            "from the tube end to the first bend."
        )
    step = len(lines) + 1
    if cope_pass.is_pass_through:
        lines.append(f"{step}. Push the saw all the way through.")
    else:
        lines.append(
            f"{step}. Plunge to {_length(cope_pass.plunge_depth, units, precision)} and stop."
        )
    lines.append(f"{step + 1}. Check the finished cope against the full wrap template.")
    others = [s for s in check.setups if s.usable and s is not chosen]
    if others:
        lines.append("Also possible: " + "; ".join(
            f"setup {s.setup.number}, saw {s.side} at {_dial_text(s)}" for s in others
        ) + ".")
    return lines


def label_rows(xs_and_labels: list[tuple[float, str]]) -> list[int]:
    """Which label row each mark's label goes on, so no two labels overlap.

    Args:
        xs_and_labels: Each mark's line position (inches) and label.

    Returns:
        A row index per mark, in the given order (rows past the last reuse the last).
    """
    row_ends: list[float] = []
    rows = [0] * len(xs_and_labels)
    for index in sorted(range(len(xs_and_labels)), key=lambda i: xs_and_labels[i][0]):
        x, label = xs_and_labels[index]
        start = x + 0.04
        row = next((r for r, end in enumerate(row_ends) if start > end + LABEL_GAP), len(row_ends))
        if row == len(row_ends):
            row_ends.append(0.0)
        row_ends[row] = start + len(label) * LABEL_CHAR_WIDTH
        rows[index] = min(row, len(LABEL_ROWS_Y) - 1)
    return rows


def _add_mark(svg: ET.Element, x: float, y: float, mark: StripMark, row: int) -> None:
    draw = add_dashed_line if mark.dashed else add_line
    draw(svg, x, y, x, y + STRIP_HEIGHT, mark.color, 0.02)
    add_text(svg, x + 0.04, y + LABEL_ROWS_Y[row], mark.label, FONT_SIZE_SMALL, mark.color,
             "start")


def notcher_sheet_svg(
    cope_pass: CopePass,
    check: PassCheck,
    notcher: Notcher,
    *,
    tube_od_in: float,
    title: str,
    units: UnitConfig,
    precision: int,
    setup: SetupCheck | None = None,
) -> str:
    """The setup sheet: title, 1:1 strip, scale bar and card.

    Args:
        cope_pass: The pass (lengths in ``units``).
        check: Its check on the notcher.
        notcher: The notcher profile.
        tube_od_in: The coped tube's OD in inches (the strip is drawn 1:1).
        title: E.g. "Trapezoid tube - End A - Right end".
        units: Display units for the card.
        precision: Display precision for the card.
        setup: The setup the card describes; the recommended one when None.

    Returns:
        The SVG document.

    Raises:
        ValueError: The tube OD is not a positive number.
    """
    if not (math.isfinite(tube_od_in) and tube_od_in > 0):
        raise ValueError(f"tube_od_in must be a positive number, got {tube_od_in}")
    width = math.pi * tube_od_in
    card = notcher_card(cope_pass, check, notcher, units=units, precision=precision, setup=setup)
    marks = strip_marks(cope_pass, check) if check.ok else [StripMark(0.0, "REF", REF_COLOR)]
    seam = seam_angle([m.angle for m in marks])

    total_w = max(width, 7.5) + 2 * MARGIN
    chars = int((total_w - 2 * MARGIN) / CARD_CHAR_WIDTH)
    rows = [
        (index, number > 0, row)
        for index, line in enumerate(card)
        for number, row in enumerate(textwrap.wrap(line, chars) or [""])
    ]
    strip_y = MARGIN + 0.45
    card_y = strip_y + STRIP_HEIGHT + 0.6
    total_h = card_y + CARD_LINE * (len(rows) + 1) + MARGIN
    svg = create_svg_root(total_w, total_h)
    add_text(svg, MARGIN, MARGIN + 0.1, f"Notcher setup: {notcher.name}", TITLE_SIZE,
             TEXT_COLOR, "start")
    add_text(svg, MARGIN, MARGIN + 0.3, title, CARD_SIZE, TEXT_COLOR, "start")

    def x_of(angle: float) -> float:
        return MARGIN + ((angle - seam) % 360.0) / 360.0 * width

    add_template_background(svg, MARGIN, strip_y, width, STRIP_HEIGHT)
    for degree in range(0, 360, TICK_EVERY_DEG):
        x = x_of(float(degree))
        tall = degree % LABEL_EVERY_DEG == 0
        add_line(svg, x, strip_y + STRIP_HEIGHT, x, strip_y + STRIP_HEIGHT - (0.25 if tall else 0.12),
                 "#666666", 0.01)
        if tall:
            add_text(svg, x, strip_y + STRIP_HEIGHT - 0.3, f"{degree}", FONT_SIZE_SMALL,
                     "#666666", "middle")
    positions = [(x_of(mark.angle), mark.label) for mark in marks]
    for mark, (x, _), row in zip(marks, positions, label_rows(positions), strict=True):
        _add_mark(svg, x, strip_y, mark, row)
    add_text(svg, MARGIN + width / 2, strip_y + STRIP_HEIGHT + 0.14,
             "← TUBE END edge: wrap printed side out, this edge at the tube end →",
             FONT_SIZE_SMALL, "#666666", "middle")
    add_scale_bar(svg, MARGIN + SCALE_BAR_INSET, strip_y + STRIP_HEIGHT + 0.32)
    for row_number, (index, continued, row) in enumerate(rows):
        color = SAW_COLOR if not check.ok and index == 0 else TEXT_COLOR
        x = MARGIN + (CONTINUATION_INDENT if continued else 0.0)
        add_text(svg, x, card_y + row_number * CARD_LINE, row, CARD_SIZE, color, "start")
    return ET.tostring(svg, encoding="unicode")
