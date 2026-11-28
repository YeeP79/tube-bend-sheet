"""Extract cope geometry from bend-sheet path data.

Pure functions that derive tube direction and extrados reference from
StraightSection and BendData lists. Zero Fusion dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from ..models.bend_data import BendData, StraightSection
from ..models.types import Vector3D
from .geometry import dot_product, magnitude, normalize, vectors_are_collinear
from .tolerances import ZERO_MAGNITUDE


@dataclass(slots=True)
class EndReference:
    """Tube direction and extrados reference at one end of the path.

    Attributes:
        tube_direction: Unit vector pointing outward from the cope end.
        extrados_direction: Unit vector toward the back-of-bend (extrados)
            relative to the last bend. None when no bends exist.
        straight_length: Length of the terminal straight section
            (display units, matching StraightSection.length).
    """
    tube_direction: Vector3D
    extrados_direction: Vector3D | None
    straight_length: float


def compute_end_reference(
    straights: list[StraightSection],
    bends: list[BendData],
    end: Literal["start", "end"],
) -> EndReference:
    """Derive tube direction and extrados reference for a cope end.

    Args:
        straights: Ordered straight sections from the bend sheet.
        bends: Ordered bends from the bend sheet.
        end: Which end of the tube path to compute for.

    Returns:
        EndReference with tube direction, extrados (if bends exist),
        and terminal straight length.

    Raises:
        ValueError: If straights is empty.
    """
    if not straights:
        raise ValueError("Cannot compute end reference from empty straights list")

    if end == "end":
        return _end_reference(straights, bends)
    return _start_reference(straights, bends)


def _end_reference(
    straights: list[StraightSection],
    bends: list[BendData],
) -> EndReference:
    """Compute reference at the end of the path."""
    terminal = straights[-1]
    tube_dir = normalize(terminal.vector)

    extrados: Vector3D | None = None
    if len(straights) >= 2 and bends:
        v_in = straights[-2].vector
        v_out = terminal.vector
        extrados = _compute_extrados(v_in, v_out)

    return EndReference(
        tube_direction=tube_dir,
        extrados_direction=extrados,
        straight_length=terminal.length,
    )


def _start_reference(
    straights: list[StraightSection],
    bends: list[BendData],
) -> EndReference:
    """Compute reference at the start of the path."""
    terminal = straights[0]
    v = terminal.vector
    tube_dir = normalize((-v[0], -v[1], -v[2]))

    extrados: Vector3D | None = None
    if len(straights) >= 2 and bends:
        # Walk the path toward the start end: reverse both vectors so
        # v_in/v_out follow the direction of travel into the cope end.
        s1 = straights[1].vector
        v_in = (-s1[0], -s1[1], -s1[2])
        v_out = (-v[0], -v[1], -v[2])
        extrados = _compute_extrados(v_in, v_out)

    return EndReference(
        tube_direction=tube_dir,
        extrados_direction=extrados,
        straight_length=terminal.length,
    )


def _compute_extrados(v_in: Vector3D, v_out: Vector3D) -> Vector3D | None:
    """Compute extrados direction from the vectors on either side of a bend.

    The extrados (back-of-bend) is the direction that points away from
    the bend center. Given the straight *before* the bend (v_in) and the
    straight *after* the bend (v_out), both oriented in the direction of
    travel toward the cope end, the extrados on the v_out straight is:

        extrados = normalize(v_in - dot(v_in, v_out_hat) * v_out_hat)

    where v_out_hat = normalize(v_out). The path turns toward the bend
    center, so v_in's component perpendicular to v_out points away from it.

    Returns None if the vectors are collinear (no bend) or if either
    vector has zero length.
    """
    mag_in = magnitude(v_in)
    mag_out = magnitude(v_out)
    if mag_in < ZERO_MAGNITUDE or mag_out < ZERO_MAGNITUDE:
        return None

    if vectors_are_collinear(v_in, v_out):
        return None

    v_out_hat = normalize(v_out)
    proj = dot_product(v_in, v_out_hat)
    # Component of v_in perpendicular to v_out
    perp = (
        v_in[0] - proj * v_out_hat[0],
        v_in[1] - proj * v_out_hat[1],
        v_in[2] - proj * v_out_hat[2],
    )

    perp_mag = magnitude(perp)
    if perp_mag < ZERO_MAGNITUDE:
        return None

    # v_in's perpendicular component already points away from bend center
    return (
        perp[0] / perp_mag,
        perp[1] / perp_mag,
        perp[2] / perp_mag,
    )


def apply_end_length_adjustments(
    straights: list[StraightSection],
    start_adjustment: float | None,
    end_adjustment: float | None,
) -> list[StraightSection]:
    """Lengthen/trim the end straights so coped ends finish at their long point.

    Args:
        straights: Straights in path order (display units).
        start_adjustment: Length to add to the first straight, or None.
        end_adjustment: Length to add to the last straight, or None.

    Returns:
        A new list; the input sections are not modified. Lengths never go
        below zero. With a single straight both adjustments apply to it.
    """
    adjusted = list(straights)
    if not adjusted:
        return adjusted
    for idx, delta in ((0, start_adjustment), (len(adjusted) - 1, end_adjustment)):
        if delta is None:
            continue
        section = adjusted[idx]
        adjusted[idx] = replace(section, length=max(0.0, section.length + delta))
    return adjusted


def straight_behind_cope(
    straight_lengths: list[float],
    has_bends: bool,
    end_in_bend: bool,
    path_end: Literal["start", "end"],
    long_point_adjustment: float | None,
) -> float | None:
    """Straight tube from a coped end's long point back to the first bend's tangent.

    What a notcher's jaws have to grip on behind the cut.

    Args:
        straight_lengths: The path's straight lengths, in path order (display units).
        has_bends: Whether the tube has any bend.
        end_in_bend: Whether this end finishes in a bend (no straight there).
        path_end: Which end of the path.
        long_point_adjustment: What the cope adds (+) or trims (-) at this end so the tube ends
            at the long point; None when not determined.

    Returns:
        The length (never negative); None for a tube with no bends (the whole tube is straight).
    """
    if not has_bends:
        return None
    if end_in_bend or not straight_lengths:
        return 0.0
    straight = straight_lengths[0 if path_end == "start" else -1]
    return max(0.0, straight + (long_point_adjustment or 0.0))
