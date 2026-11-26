"""Grip and tail material calculation for bend sheets.

This module calculates the extra material needed at the start (grip) and
end (tail) of a tube for bending operations. It handles:
- Paths starting/ending with arcs (synthetic grip/tail material)
- First straight section shorter than min_grip
- Grip/tail violation detection
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..models import StraightSection


@dataclass(slots=True)
class MaterialCalculation:
    """Result of grip/tail material calculations.

    Attributes:
        extra_material: Total extra material to add at the start (grip extension)
        synthetic_grip_material: Material added for paths starting with arc
        synthetic_tail_material: Material added for paths ending with arc
        has_synthetic_grip: Whether synthetic grip material was added
        has_synthetic_tail: Whether synthetic tail material was added
        grip_cut_position: Amount to cut from the start (if synthetic grip);
            always equal to ``start_offset`` (grip + effective start allowance)
        grip_violations: List of straight section numbers shorter than min_grip
        tail_violation: Whether last straight is shorter than min_tail
        extra_tail_material: Extra material to add at the end (tail extension)
        has_tail_extension: Whether tail extension material was added
        tail_cut_position: Position to cut tail material from end (if extended)
        effective_start_allowance: Allowance at start (0 if grip extended, unless opted in)
        effective_end_allowance: Allowance at end (0 if tail extended, unless opted in)
    """

    extra_material: float
    synthetic_grip_material: float
    synthetic_tail_material: float
    has_synthetic_grip: bool
    has_synthetic_tail: bool
    grip_cut_position: float | None
    grip_violations: list[int] = field(default_factory=list)
    tail_violation: bool = False
    extra_tail_material: float = 0.0
    has_tail_extension: bool = False
    tail_cut_position: float | None = None
    effective_start_allowance: float = 0.0
    effective_end_allowance: float = 0.0

    @property
    def start_offset(self) -> float:
        """Material on the tube ahead of the path geometry while bending.

        Grip extension plus the effective start allowance. Both are left on
        the tube during bending and cut off afterwards, so every position
        measured from the physical start of the tube (segments, marks, tail
        cut) is offset by this amount. End allowance never contributes.
        """
        return self.extra_material + self.effective_start_allowance

    @property
    def end_offset(self) -> float:
        """Material on the tube past the end of the path geometry.

        Synthetic tail (path ends with an arc) plus tail extension (last
        straight shorter than min tail) plus the effective end allowance,
        each counted once. Cut off from the end after bending.
        """
        return (
            self.synthetic_tail_material
            + self.extra_tail_material
            + self.effective_end_allowance
        )


def calculate_cut_totals(
    total_centerline: float,
    material: MaterialCalculation,
) -> tuple[float, float | None]:
    """Calculate the total cut length and the tail cut position.

    The physical tube is laid out as start_offset + path centerline +
    end_offset, so every cut amount on the sheet is derived from the same
    three numbers and they always sum to the cut length.

    Args:
        total_centerline: Path centerline length (straights + arcs)
        material: Material calculation results

    Returns:
        Tuple of (total_cut_length, tail_cut_position). tail_cut_position is
        the position from the physical start of the tube where the path ends,
        or None when there is no tail material (synthetic or extension).
    """
    path_end: float = material.start_offset + total_centerline
    total_cut_length: float = path_end + material.end_offset
    tail_cut_position: float | None = None
    if material.has_synthetic_tail or material.has_tail_extension:
        tail_cut_position = path_end
    return total_cut_length, tail_cut_position


def calculate_material_requirements(
    straights: list["StraightSection"],
    min_grip: float,
    min_tail: float,
    die_offset: float,
    starts_with_arc: bool,
    ends_with_arc: bool,
    start_allowance: float = 0.0,
    end_allowance: float = 0.0,
    add_allowance_with_grip_extension: bool = False,
    add_allowance_with_tail_extension: bool = False,
) -> MaterialCalculation:
    """Calculate grip and tail material requirements.

    Determines how much extra material is needed at the start and end of
    a tube for proper bender operation, and detects any grip/tail violations.

    Args:
        straights: List of straight sections in the path
        min_grip: Minimum grip length required by the bender
        min_tail: Minimum tail length required after last bend
        die_offset: Die offset value (distance from die center to bend point)
        starts_with_arc: Whether path starts with an arc (needs synthetic grip)
        ends_with_arc: Whether path ends with an arc (needs synthetic tail)
        start_allowance: Extra material added at start (grip end) for alignment
        end_allowance: Extra material added at end (tail end) for spring back
        add_allowance_with_grip_extension: If True, add allowance even when grip
            is extended (default: skip allowance since there's already extra material)
        add_allowance_with_tail_extension: If True, add allowance even when tail
            is extended (default: skip allowance since there's already extra material)

    Returns:
        MaterialCalculation with all grip/tail values and violation flags
    """
    # Track synthetic grip/tail additions
    has_synthetic_grip = False
    has_synthetic_tail = False
    grip_cut_position: float | None = None

    # Handle path starting with bend - add synthetic grip material
    synthetic_grip_material: float = 0.0
    if starts_with_arc and min_grip > 0:
        synthetic_grip_material = min_grip
        has_synthetic_grip = True

    # Handle path ending with bend - add synthetic tail material
    synthetic_tail_material: float = 0.0
    if ends_with_arc and min_tail > 0:
        synthetic_tail_material = min_tail
        has_synthetic_tail = True

    # Handle single-arc paths (no straights) - use synthetic grip/tail only
    if not straights:
        # No straights means no extensions needed, allowances apply normally
        if has_synthetic_grip:
            grip_cut_position = synthetic_grip_material + start_allowance
        return MaterialCalculation(
            extra_material=synthetic_grip_material,
            synthetic_grip_material=synthetic_grip_material,
            synthetic_tail_material=synthetic_tail_material,
            has_synthetic_grip=has_synthetic_grip,
            has_synthetic_tail=has_synthetic_tail,
            grip_cut_position=grip_cut_position,
            grip_violations=[],
            tail_violation=False,
            extra_tail_material=0.0,
            has_tail_extension=False,
            tail_cut_position=None,
            effective_start_allowance=start_allowance,
            effective_end_allowance=end_allowance,
        )

    first_feed: float = straights[0].length - die_offset
    extra_grip_material: float = (
        max(0.0, min_grip - first_feed) if min_grip > 0 else 0.0
    )

    # Total extra material at start = max of synthetic grip or regular grip material
    extra_material: float = max(extra_grip_material, synthetic_grip_material)
    if has_synthetic_grip:
        extra_material = synthetic_grip_material

    # Validate straight sections against min_grip (all except last)
    # First straight gets start_allowance added to its effective length
    grip_violations: list[int] = []
    if min_grip > 0 and len(straights) > 1:
        sections_to_check = straights[:-1]  # All except the last one
        for straight in sections_to_check:
            effective_length = straight.length
            # First straight benefits from start allowance
            if straight.number == 1:
                effective_length += start_allowance
            if effective_length < min_grip:
                grip_violations.append(straight.number)

    # Validate last straight section against min_tail
    # Last straight gets end_allowance added to its effective length
    tail_violation: bool = False
    if min_tail > 0 and len(straights) > 0:
        last_straight = straights[-1]
        effective_tail_length = last_straight.length + end_allowance
        if effective_tail_length < min_tail:
            tail_violation = True

    # Calculate extra tail material (when path ends with straight, not arc)
    # This is material that will be cut off after bending
    extra_tail_material: float = 0.0
    has_tail_extension: bool = False
    tail_cut_position: float | None = None
    if not ends_with_arc and min_tail > 0 and len(straights) > 0:
        last_straight = straights[-1]
        if last_straight.length < min_tail:
            extra_tail_material = min_tail - last_straight.length
            has_tail_extension = True
            # Calculate where to cut: at the end of the original centerline
            # (before the extra tail material was added).
            # Note: This sums only straight sections, not arc lengths.
            # The tail_cut_position is recalculated in bend_sheet_generator.py
            # to include grip material and allowances for the final bend sheet.
            total_centerline = sum(s.length for s in straights)
            tail_cut_position = total_centerline

    # Calculate effective allowances based on extensions
    # By default, skip allowance when extension material is added
    # (since there's already extra material to cut off)
    effective_start_allowance: float = start_allowance
    effective_end_allowance: float = end_allowance

    # If grip was extended, skip start allowance unless opted in
    if extra_material > 0 and not add_allowance_with_grip_extension:
        effective_start_allowance = 0.0

    # If tail was extended (not synthetic), skip end allowance unless opted in
    if extra_tail_material > 0 and not add_allowance_with_tail_extension:
        effective_end_allowance = 0.0

    # Cut from start = everything ahead of the path (same as start_offset)
    if has_synthetic_grip:
        grip_cut_position = extra_material + effective_start_allowance

    return MaterialCalculation(
        extra_material=extra_material,
        synthetic_grip_material=synthetic_grip_material,
        synthetic_tail_material=synthetic_tail_material,
        has_synthetic_grip=has_synthetic_grip,
        has_synthetic_tail=has_synthetic_tail,
        grip_cut_position=grip_cut_position,
        grip_violations=grip_violations,
        tail_violation=tail_violation,
        extra_tail_material=extra_tail_material,
        has_tail_extension=has_tail_extension,
        tail_cut_position=tail_cut_position,
        effective_start_allowance=effective_start_allowance,
        effective_end_allowance=effective_end_allowance,
    )
