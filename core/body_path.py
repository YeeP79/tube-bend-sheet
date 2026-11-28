"""Convert body face topology to bend sheet data.

Pure Python module. Takes a BodyPathResult (extracted from a BRepBody's
face adjacency graph) and produces the same StraightSection[] + BendData[]
that calculate_straights_and_bends() produces from sketch geometry.

Zero Fusion 360 dependencies. Fully unit-testable.
"""

from __future__ import annotations

import math

from ..models.types import Vector3D, Point3D
from ..models.body_path_data import BodyFaceSegment, BodyPathResult
from ..models.bend_data import StraightSection, BendData
from ..models.units import UnitConfig
from .geometry import (
    add_vectors,
    cross_product,
    magnitude,
    normalize,
    subtract_vectors,
    calculate_rotation,
)
from .tolerances import ZERO_MAGNITUDE


def body_path_to_straights_and_bends(
    path: BodyPathResult,
    units: UnitConfig,
) -> tuple[list[StraightSection], list[BendData], float]:
    """Convert body path segments to bend sheet input data.

    Walks the ordered segments, numbers straights and bends, converts
    units, computes bend angles, rotations, and arc lengths.

    Args:
        path: Extraction result from body face topology.
        units: Unit configuration for display conversion.

    Returns:
        Tuple of (straights, bends, clr_display) where:
        - straights: Straight sections with lengths in display units.
        - bends: Bend data with angles, rotations, arc lengths.
        - clr_display: Primary CLR in display units.
    """
    straights: list[StraightSection] = []
    bends: list[BendData] = []
    oriented = _orient_straights(path)
    vectors = [vector for vector, _, _ in oriented]

    straight_num = 0
    bend_num = 0

    for seg in path.segments:
        if seg.face_type == "straight":
            vector, start_cm, end_cm = oriented[straight_num]
            straight_num += 1
            straights.append(StraightSection(
                number=straight_num,
                length=seg.length * units.cm_to_unit,
                start=_scale_point(start_cm, units.cm_to_unit),
                end=_scale_point(end_cm, units.cm_to_unit),
                vector=vector,  # Internal units (cm), pointing along the path
            ))

        elif seg.face_type == "bend":
            bend_num += 1
            bend_angle = seg.bend_angle
            clr_cm = seg.clr
            arc_length_display = (clr_cm * math.radians(bend_angle)) * units.cm_to_unit
            bends.append(BendData(
                number=bend_num,
                angle=bend_angle,
                rotation=_compute_bend_rotation(bend_num, vectors),
                arc_length=arc_length_display,
            ))

    # Primary CLR in display units
    clr_display = path.clr_values[0] * units.cm_to_unit if path.clr_values else 0.0

    return straights, bends, clr_display


def detect_path_direction(
    path: BodyPathResult,
) -> tuple[str, str, str]:
    """Detect primary travel axis and direction labels from path endpoints.

    Args:
        path: Body path result with start/end points.

    Returns:
        Tuple of (primary_axis, travel_direction, opposite_direction).
        Uses Fusion 360 coordinate system names:
        - X axis: Left (-X) / Right (+X)
        - Y axis: Bottom (-Y) / Top (+Y)
        - Z axis: Front (-Z) / Back (+Z)
    """
    start = path.start_point
    end = path.end_point

    displacement = (
        end[0] - start[0],
        end[1] - start[1],
        end[2] - start[2],
    )
    abs_disp = (abs(displacement[0]), abs(displacement[1]), abs(displacement[2]))
    max_disp = max(abs_disp)

    direction_names: dict[str, tuple[str, str]] = {
        "X": ("Left", "Right"),
        "Y": ("Bottom", "Top"),
        "Z": ("Front", "Back"),
    }

    if abs_disp[0] == max_disp:
        axis, idx = "X", 0
    elif abs_disp[1] == max_disp:
        axis, idx = "Y", 1
    else:
        axis, idx = "Z", 2

    neg_name, pos_name = direction_names[axis]
    if displacement[idx] > 0:
        current = pos_name
        opposite = neg_name
    else:
        current = neg_name
        opposite = pos_name

    return axis, current, opposite


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _get_straight_vector(seg: BodyFaceSegment) -> Vector3D:
    """Compute direction vector for a straight segment.

    Prefers using circle edge centers (start_center → end_center) for
    accurate direction. Falls back to the cylinder axis direction
    scaled by length.

    Args:
        seg: A straight-type BodyFaceSegment.

    Returns:
        Direction vector in cm (not normalised).
    """
    if seg.start_center is not None and seg.end_center is not None:
        return subtract_vectors(seg.end_center, seg.start_center)

    # Fallback: use axis * length
    if seg.axis is not None:
        mag = magnitude(seg.axis)
        if mag > ZERO_MAGNITUDE:
            unit_axis = normalize(seg.axis)
            return (
                unit_axis[0] * seg.length,
                unit_axis[1] * seg.length,
                unit_axis[2] * seg.length,
            )

    return (0.0, 0.0, 0.0)


def _scale_point(point: Point3D, factor: float) -> Point3D:
    """Scale a point by a conversion factor."""
    return (point[0] * factor, point[1] * factor, point[2] * factor)


def _orient_straights(path: BodyPathResult) -> list[tuple[Vector3D, Point3D, Point3D]]:
    """Each straight's direction, start and end (cm), pointing along the path.

    The extractor finds a straight's two circle centers in no particular
    order, so its raw vector can point backwards. Everything downstream
    assumes travel order: the cope REF (_compute_extrados walks toward the
    cope end) and the bend rotations. Walking from the path start, each
    straight runs from its end nearer the walk to its far end. A coped end
    has no circle center; the path's own start or end point stands in.

    Args:
        path: The extracted path

    Returns:
        (vector, start, end) per straight, in path order
    """
    segs = [seg for seg in path.segments if seg.face_type == "straight"]
    cursor = path.start_point
    out: list[tuple[Vector3D, Point3D, Point3D]] = []
    for index, seg in enumerate(segs):
        ends = _straight_ends(seg, path, index == 0, index == len(segs) - 1)
        if ends is None:
            raw = _get_straight_vector(seg)
            base = seg.origin or cursor
            out.append((raw, base, add_vectors(base, raw)))
            continue
        a, b = ends
        if _dist_sq(a, cursor) > _dist_sq(b, cursor):
            a, b = b, a
        out.append((subtract_vectors(b, a), a, b))
        cursor = b
    return out


def _dist_sq(a: Point3D, b: Point3D) -> float:
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2


def _straight_ends(
    seg: BodyFaceSegment, path: BodyPathResult, first: bool, last: bool,
) -> tuple[Point3D, Point3D] | None:
    """The straight's two end points, unordered, or None when they are not known."""
    if seg.start_center is not None and seg.end_center is not None:
        return seg.start_center, seg.end_center
    if first and last:
        return path.start_point, path.end_point
    known = seg.start_center or seg.end_center
    if known is None:
        return None
    if first:
        return path.start_point, known
    if last:
        return known, path.end_point
    return None


def _compute_bend_rotation(bend_num: int, vectors: list[Vector3D]) -> float | None:
    """Compute rotation angle for a bend from adjacent straight vectors.

    Uses the cross-product method: the bend plane normal is the cross
    product of the incoming and outgoing straight vectors. Rotation is
    the angle between consecutive bend plane normals.

    Args:
        bend_num: 1-based bend number.
        vectors: Every straight's vector, in path order, pointing along it.

    Returns:
        Rotation angle in degrees, or None for the first bend (or when a
        neighbouring straight is missing or degenerate).
    """
    if bend_num <= 1 or bend_num >= len(vectors):
        return None
    prev_normal = cross_product(vectors[bend_num - 2], vectors[bend_num - 1])
    curr_normal = cross_product(vectors[bend_num - 1], vectors[bend_num])
    if magnitude(prev_normal) < ZERO_MAGNITUDE or magnitude(curr_normal) < ZERO_MAGNITUDE:
        return None
    return calculate_rotation(prev_normal, curr_normal)


def axis_extremes(
    points: list[Point3D], origin: Point3D, axis: Vector3D,
) -> tuple[Point3D, Point3D] | None:
    """The centerline points level with the lowest and highest of ``points`` along ``axis``.

    Args:
        points: Points on a tube's surface (its face boundaries)
        origin: A point on the tube's centerline
        axis: The centerline direction (unit)

    Returns:
        (point at the minimum, point at the maximum) on the centerline, or
        None when there are no points
    """
    if not points:
        return None
    projections = [
        (p[0] - origin[0]) * axis[0] + (p[1] - origin[1]) * axis[1] + (p[2] - origin[2]) * axis[2]
        for p in points
    ]

    def at(t: float) -> Point3D:
        return (origin[0] + t * axis[0], origin[1] + t * axis[1], origin[2] + t * axis[2])

    return at(min(projections)), at(max(projections))
