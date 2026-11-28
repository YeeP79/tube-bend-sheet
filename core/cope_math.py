"""Pure math module for tube cope calculations.

Zero Fusion 360 dependencies. Takes plain Python vectors and numbers,
returns CopeResult. Fully unit-testable without Fusion.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Literal

from ..models.cope_data import CopePass, CopeResult, ReceivingTube
from ..models.types import Point3D, Vector3D
from .geometry import (
    cross_product,
    dot_product,
    magnitude,
    normalize,
    project_onto_plane,
)
from .conventions import (
    ROTATION_ZERO_DESCRIPTION,
    ROTATION_ZERO_STRAIGHT_DESCRIPTION,
)
from .tolerances import (
    AXIS_OFFSET_REPORT_RATIO,
    HOLESAW_CLEARANCE,
    HOLESAW_DEEP_THRESHOLD,
    HOLESAW_EXTRA_DEEP_THRESHOLD,
    LOBE_COLLAPSE_DEGREES,
    MAX_HOLESAW_DEPTH,
    MAX_NOTCHER_ANGLE,
    MIN_COPE_INCLINATION_DEG,
    TANGENT_RELATIVE_TOLERANCE,
    VALLEY_DEPTH_OD_RATIO,
)


@dataclass(slots=True)
class _Lobe:
    """A peak region in the z-profile."""
    apex_azimuth: int      # Degree index (0-359) of the peak
    apex_z: float          # Z value at the peak
    start_azimuth: int     # Start of lobe region
    end_azimuth: int       # End of lobe region


def calculate_cope(
    v1: Vector3D,
    od1: float,
    receiving_tubes: list[ReceivingTube],
    reference_vector: Vector3D | None = None,
    unit_label: str = '"',
    tube_point: Point3D | None = None,
) -> CopeResult:
    """
    Calculate cope settings for a tube at a multi-tube node.

    The profile is the exact intersection of the incoming tube's OD with
    each receiving tube's OD: every line along the incoming tube's surface
    is intersected with the receiving cylinder. When the centerlines cross
    this is the classic saddle formula; when they are offset (a tangent or
    near-tangent joint) the offset is part of the intersection, and lines
    that run past the side of every receiver are reported as overhang.

    Args:
        v1: Incoming tube centerline unit vector
        od1: Incoming tube outer diameter (display units, e.g. inches)
        receiving_tubes: Receiving tubes at the node
        reference_vector: Back-of-bend direction for rotation reference.
            None for straight tubes (uses arbitrary reference).
        unit_label: Unit suffix for warning messages (default: '"' for inches)
        tube_point: A point on the incoming tube's centerline (its modelled
            end). With it and every receiver's ``origin``, offsets between
            centerlines are taken into account and the result carries the
            long point's position. Without them every centerline is assumed
            to cross the incoming one at a single node.

    Returns:
        CopeResult with pass settings, method recommendation, and z-profile

    Raises:
        geometry.ZeroVectorError: If any tube vector has zero length
        ValueError: If tubes are parallel/anti-parallel or no receiving tubes
    """
    if not receiving_tubes:
        raise ValueError("At least one receiving tube is required")

    if od1 <= 0.0:
        raise ValueError(f"Incoming tube OD must be positive, got {od1}")
    for i, rt in enumerate(receiving_tubes):
        if rt.od <= 0.0:
            name = rt.name or f"tube {i + 1}"
            raise ValueError(f"Receiving tube OD must be positive for {name}, got {rt.od}")

    v1_norm = normalize(v1)

    # Filter out parallel/anti-parallel receivers. These are often the
    # incoming tube's own body occurrences detected as receivers. Instead
    # of raising an error that kills the entire calculation, filter them
    # with a warning so the valid receivers can still be processed.
    parallel_warnings: list[str] = []
    non_parallel_tubes: list[ReceivingTube] = []
    for i, rt in enumerate(receiving_tubes):
        rt_norm = normalize(rt.vector)
        dot = abs(dot_product(v1_norm, rt_norm))
        if dot > 1.0 - 1e-8:
            name = rt.name or f"tube {i + 1}"
            parallel_warnings.append(
                f"Receiver '{name}' skipped: parallel/anti-parallel to incoming tube."
            )
        elif dot_product(v1_norm, rt_norm) < 0.0:
            # A tube axis has no inherent direction (Fusion reports cylinder
            # axes with arbitrary sign). The saddle formula's azimuth origin
            # assumes dot(v1, v2) >= 0; an opposed axis rotates the whole
            # profile 180°. Orient every receiver the same way.
            v = rt.vector
            non_parallel_tubes.append(
                replace(rt, vector=(-v[0], -v[1], -v[2]))
            )
        else:
            non_parallel_tubes.append(rt)

    if not non_parallel_tubes:
        raise ValueError(
            "All receiving tubes are parallel/anti-parallel to the incoming tube. "
            "A saddle cope is not meaningful for parallel tubes."
        )

    # Compute inclination angle and azimuth for each non-parallel receiver
    inclination_angles: list[float] = []
    azimuths: list[float] = []
    for rt in non_parallel_tubes:
        inclination_angles.append(_compute_inclination_angle(v1_norm, normalize(rt.vector)))
        azimuths.append(
            _compute_rotation_mark(v1_norm, normalize(rt.vector), reference_vector)
        )

    # Replace receiving_tubes with filtered list for all downstream processing
    receiving_tubes = non_parallel_tubes

    # Separate receivers into above-threshold (get passes) and
    # below-threshold (excluded from z-profile and passes).
    # At very small angles sin(α) → 0 and the saddle formula produces
    # impractically tall z-profiles (z ∝ 1/sin(α)). The infinite-cylinder
    # formula cannot accurately model shallow receivers because their
    # physical tube length limits the real intersection extent. Excluding
    # them yields a profile that closely matches actual body geometry.
    shallow_warnings: list[str] = []
    valid_indices: list[int] = []
    for i, angle in enumerate(inclination_angles):
        if angle < MIN_COPE_INCLINATION_DEG:
            name = receiving_tubes[i].name or f"tube {i + 1}"
            shallow_warnings.append(
                f"Receiver '{name}': inclination {angle:.1f}° is below "
                f"{MIN_COPE_INCLINATION_DEG}° threshold — excluded from "
                f"profile. Check fit against this tube after cutting."
            )
        else:
            valid_indices.append(i)

    if not valid_indices:
        raise ValueError(
            f"All receiving tubes are below the {MIN_COPE_INCLINATION_DEG}° "
            f"minimum inclination threshold. No valid cope can be computed. "
            f"Check that the correct receiving tubes were detected."
        )

    # Build filtered lists for downstream computation (passes, method)
    filtered_tubes = [receiving_tubes[i] for i in valid_indices]
    filtered_inclinations = [inclination_angles[i] for i in valid_indices]
    filtered_azimuths = [azimuths[i] for i in valid_indices]

    # Compute combined z-profile from above-threshold receivers
    geometry, datum = _receiver_geometry(v1_norm, filtered_tubes, tube_point)
    profile = _compute_z_profile(
        v1_norm, _reference_direction(v1_norm, reference_vector), od1 / 2.0, geometry,
    )
    z_profile, z_owner = profile.z, profile.owner

    # Detect lobes and build passes
    lobes = _detect_lobes(z_profile, od1)
    passes = _build_passes(
        lobes, filtered_inclinations, filtered_azimuths, filtered_tubes, od1, unit_label,
        z_owner, profile.peaks,
    )
    offsets = [magnitude(g.offset) for g in geometry]
    ref_dir = _reference_direction(v1_norm, reference_vector)
    directions = [
        _offset_direction(g.offset, v1_norm, ref_dir)
        if offsets[i] > AXIS_OFFSET_REPORT_RATIO * od1 else None
        for i, g in enumerate(geometry)
    ]
    by_name = {rt.name: i for i, rt in enumerate(filtered_tubes)}
    for p in passes:
        index = by_name.get(p.receiver_name)
        if index is not None:
            p.axis_offset = round(offsets[index], 4)
            p.axis_offset_direction = directions[index]

    # Classify method — check ALL receivers' angles, not just those with passes
    method, method_desc = _classify_method(passes, lobes, filtered_inclinations)

    # Determine reference info
    has_bend_ref = reference_vector is not None
    if has_bend_ref:
        ref_desc = ROTATION_ZERO_DESCRIPTION
    else:
        ref_desc = ROTATION_ZERO_STRAIGHT_DESCRIPTION

    # Collect warnings
    warnings: list[str] = list(parallel_warnings) + list(shallow_warnings)
    for p in passes:
        if p.holesaw_warning:
            warnings.append(p.holesaw_warning)
    for i, rt in enumerate(filtered_tubes):
        if offsets[i] > AXIS_OFFSET_REPORT_RATIO * od1:
            name = rt.name or f"tube {i + 1}"
            warnings.append(
                f"Receiver '{name}': its centerline is offset {offsets[i]:.3f}{unit_label} "
                f"from this tube's (they do not cross). The template includes the offset; "
                f"a notcher must be set off-center by the same amount."
            )
    if profile.overhang:
        warnings.append(
            f"The tube runs past the side of the receiving tube over "
            f"{len(profile.overhang)} degrees: nothing to cope there. Trim it square at "
            f"the long point and weld the edge."
        )

    # Collect all receiver names (including those merged into a single pass)
    all_receiver_names = [rt.name for rt in filtered_tubes if rt.name]

    return CopeResult(
        passes=passes,
        is_multi_pass=len(passes) > 1,
        method=method,
        method_description=method_desc,
        z_profile=z_profile,
        has_bend_reference=has_bend_ref,
        reference_description=ref_desc,
        warnings=warnings,
        all_receiver_names=all_receiver_names,
        long_point=None if datum is None else datum - min(z_profile),
        overhang_degrees=profile.overhang,
    )


def _compute_inclination_angle(v1: Vector3D, v2: Vector3D) -> float:
    """
    Compute the inclination angle between two tube centerlines.

    The inclination angle (a.k.a. included angle) is the geometric angle
    between the tube axis vectors (0-90 range). It is used internally for
    saddle math (sin(alpha) in the z-profile and holesaw depth formulas).
    CopePass.notcher_angle is the *complement*, degrees from square:
    90 - inclination_angle. Dials differ: one that reads 0 with the saw
    parallel to the tube (the VersaNotcher) reads the inclination itself.

    Args:
        v1: Incoming tube unit vector
        v2: Receiving tube unit vector

    Returns:
        Inclination angle in degrees (0-90)
    """
    cos_theta = abs(dot_product(v1, v2))
    cos_theta = max(0.0, min(1.0, cos_theta))
    return math.degrees(math.acos(cos_theta))


def _compute_rotation_mark(
    v1: Vector3D,
    v2: Vector3D,
    reference_vector: Vector3D | None,
) -> float:
    """
    The receiver's direction around the tube, in the z-profile's own frame.

    The receiver axis projected onto the tube's cross-section, measured from
    the reference. Convention: 0 degrees = reference mark (back-of-bend or
    user scribe); positive about v1, which points out of the coped end, so
    angles increase COUNTERCLOCKWISE seen from the coped end, like the
    z-profile index. The fabricator's rotation mark is the clockwise reading
    (:func:`_clockwise_from_end`), like the printed template.

    Args:
        v1: Incoming tube unit vector (points out of the coped end, into the joint)
        v2: Receiving tube unit vector
        reference_vector: Back-of-bend direction projected into cross-section,
            or None to use an arbitrary reference (first perpendicular axis).

    Returns:
        Rotation in degrees [0, 360)
    """
    # The cope apex direction is the projection of v2 onto the cross-section
    # plane of v1 (the plane perpendicular to v1 at the tube end).
    apex_dir = project_onto_plane(v2, v1)
    apex_mag = magnitude(apex_dir)
    if apex_mag < 1e-10:
        return 0.0
    apex_dir = normalize(apex_dir)

    # Establish reference direction in the cross-section plane
    if reference_vector is not None:
        ref_dir = project_onto_plane(reference_vector, v1)
        ref_mag = magnitude(ref_dir)
        if ref_mag < 1e-10:
            ref_dir = _arbitrary_perpendicular(v1)
        else:
            ref_dir = normalize(ref_dir)
    else:
        ref_dir = _arbitrary_perpendicular(v1)

    # Signed angle from ref_dir to apex_dir, positive about v1
    cos_a = max(-1.0, min(1.0, dot_product(ref_dir, apex_dir)))
    angle = math.degrees(math.acos(cos_a))

    # Positive about v1 when ref x apex points along v1
    cross = cross_product(ref_dir, apex_dir)
    sign = dot_product(cross, v1)
    if sign < 0:
        angle = 360.0 - angle

    return angle % 360.0


def _offset_direction(offset: Vector3D, v1: Vector3D, ref_dir: Vector3D) -> float:
    """Which way the receiver's centerline lies from the tube's, around the tube.

    Args:
        offset: From the tube's centerline to the receiver's, square to both.
        v1: Tube direction, out of the coped end.
        ref_dir: REF, unit, in the cross-section.

    Returns:
        Degrees clockwise from REF looking at the tube end, [0, 360).
    """
    ccw = math.degrees(math.atan2(
        dot_product(offset, cross_product(v1, ref_dir)), dot_product(offset, ref_dir),
    ))
    return _clockwise_from_end(ccw % 360.0)


def _clockwise_from_end(azimuth: float) -> float:
    """A z-profile-frame angle (CCW seen from the coped end) read clockwise.

    The printed template runs left to right clockwise seen from the coped
    end (TUBE END at the bottom of the sheet, printed side out), so every
    angle given to the fabricator is clockwise.

    Args:
        azimuth: Degrees, counterclockwise seen from the coped end.

    Returns:
        The same direction in degrees clockwise from REF, [0, 360), 0.1 resolution.
    """
    return round((360.0 - azimuth) % 360.0, 1) % 360.0


def _arbitrary_perpendicular(v: Vector3D) -> Vector3D:
    """Find an arbitrary unit vector perpendicular to v."""
    # Choose the axis least aligned with v to avoid numerical issues
    ax, ay, az = abs(v[0]), abs(v[1]), abs(v[2])
    if ax <= ay and ax <= az:
        candidate = (1.0, 0.0, 0.0)
    elif ay <= az:
        candidate = (0.0, 1.0, 0.0)
    else:
        candidate = (0.0, 0.0, 1.0)
    perp = project_onto_plane(candidate, v)
    return normalize(perp)


@dataclass(frozen=True, slots=True)
class _ReceiverGeometry:
    """One receiver placed relative to the incoming tube.

    Attributes:
        axis: Unit centerline direction, oriented so dot(v1, axis) >= 0
        radius: OD / 2
        offset: From the incoming centerline to the receiver's, along their
            common perpendicular (zero when the centerlines cross)
        datum_shift: Added to this receiver's depths so every receiver is
            measured back from the same datum on the incoming centerline
    """
    axis: Vector3D
    radius: float
    offset: Vector3D
    datum_shift: float


@dataclass(slots=True)
class _Profile:
    """The enveloped cope profile.

    Attributes:
        z: Depth back from the datum at each degree (360 values)
        owner: Receiver index giving z at each degree (-1 for overhang)
        peaks: Deepest depth of each receiver's own profile, from the datum
        overhang: Degrees where the tube misses every receiver
    """
    z: list[float]
    owner: list[int]
    peaks: list[float]
    overhang: list[int]


def _reference_direction(v1: Vector3D, reference_vector: Vector3D | None) -> Vector3D:
    """The unit direction of degree 0 (REF) in the tube's cross-section.

    The same direction _compute_rotation_mark measures from.
    """
    if reference_vector is not None:
        ref_dir = project_onto_plane(reference_vector, v1)
        if magnitude(ref_dir) >= 1e-10:
            return normalize(ref_dir)
    return _arbitrary_perpendicular(v1)


def _receiver_geometry(
    v1: Vector3D,
    receiving_tubes: list[ReceivingTube],
    tube_point: Point3D | None,
) -> tuple[list[_ReceiverGeometry], float | None]:
    """Place each receiver relative to the incoming centerline.

    Args:
        v1: Incoming tube unit vector (into the joint)
        receiving_tubes: Receivers, axes already oriented with dot(v1, axis) >= 0
        tube_point: A point on the incoming centerline, or None

    Returns:
        The geometry per receiver, and the datum's position along v1 from
        tube_point (the mean of the receivers' closest-approach points), or
        None when positions are not known (every centerline crosses at the
        datum).
    """
    positioned = tube_point is not None and all(rt.origin is not None for rt in receiving_tubes)
    if not positioned or tube_point is None:
        return [
            _ReceiverGeometry(normalize(rt.vector), rt.od / 2.0, (0.0, 0.0, 0.0), 0.0)
            for rt in receiving_tubes
        ], None

    closest: list[tuple[float, Vector3D]] = []
    for rt in receiving_tubes:
        w = normalize(rt.vector)
        origin = rt.origin if rt.origin is not None else tube_point
        d0: Vector3D = (
            tube_point[0] - origin[0], tube_point[1] - origin[1], tube_point[2] - origin[2],
        )
        c = dot_product(v1, w)
        denom = 1.0 - c * c  # > 0: parallel receivers were filtered out
        a, b = dot_product(v1, d0), dot_product(w, d0)
        q = (c * b - a) / denom  # tube_point + q*v1 is closest to the receiver axis
        u = (b - c * a) / denom  # origin + u*w is closest to the incoming axis
        offset: Vector3D = (
            origin[0] + u * w[0] - (tube_point[0] + q * v1[0]),
            origin[1] + u * w[1] - (tube_point[1] + q * v1[1]),
            origin[2] + u * w[2] - (tube_point[2] + q * v1[2]),
        )
        closest.append((q, offset))

    datum = sum(q for q, _ in closest) / len(closest)
    return [
        _ReceiverGeometry(normalize(rt.vector), rt.od / 2.0, offset, datum - q)
        for rt, (q, offset) in zip(receiving_tubes, closest, strict=True)
    ], datum


def _receiver_depth(
    phi: float, v1: Vector3D, e1: Vector3D, e2: Vector3D, r1: float, g: _ReceiverGeometry,
) -> float | None:
    """Exact cut depth of one surface line of the incoming tube (None where it misses).

    The line at angle ``phi`` (radians) is
    ``r1*(cos(phi)*e1 + sin(phi)*e2) + t*v1`` (from the receiver's closest
    point on the incoming centerline). It enters the receiving cylinder at
    the smaller root of ``|p - offset|^2 - ((p - offset).w)^2 = R^2``; the
    depth is -t, plus the datum shift.
    """
    w = g.axis
    c = dot_product(v1, w)
    quad_a = 1.0 - c * c
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    rel: Vector3D = (
        r1 * (cos_p * e1[0] + sin_p * e2[0]) - g.offset[0],
        r1 * (cos_p * e1[1] + sin_p * e2[1]) - g.offset[1],
        r1 * (cos_p * e1[2] + sin_p * e2[2]) - g.offset[2],
    )
    rel_w = dot_product(rel, w)
    quad_b = 2.0 * (dot_product(rel, v1) - rel_w * c)
    quad_c = dot_product(rel, rel) - rel_w * rel_w - g.radius * g.radius
    discriminant = quad_b * quad_b - 4.0 * quad_a * quad_c
    # quad_c cancels |rel|^2 against R^2 near tangency: the noise scales with those terms
    scale = quad_b * quad_b + 4.0 * quad_a * (dot_product(rel, rel) + g.radius * g.radius)
    noise = TANGENT_RELATIVE_TOLERANCE * scale
    if discriminant < -noise:
        return None
    if discriminant <= noise:
        discriminant = 0.0  # tangent: the line touches the receiver at one point
    entry = (-quad_b - math.sqrt(discriminant)) / (2.0 * quad_a)
    return g.datum_shift - entry


def _envelope_depth(
    phi: float, v1: Vector3D, e1: Vector3D, e2: Vector3D, r1: float,
    geometry: list[_ReceiverGeometry],
) -> tuple[float | None, int]:
    """The deepest cut any receiver makes on one surface line, and which receiver."""
    best: float | None = None
    owner = -1
    for index, g in enumerate(geometry):
        depth = _receiver_depth(phi, v1, e1, e2, r1, g)
        if depth is not None and (best is None or depth > best):
            best, owner = depth, index
    return best, owner


_TANGENCY_ITERATIONS = 50
"""Bisection steps to the exact angle where the tube stops touching (2^-50 of a degree)."""


def _contact_edge_depth(
    hit_deg: int, miss_deg: int, v1: Vector3D, e1: Vector3D, e2: Vector3D, r1: float,
    geometry: list[_ReceiverGeometry],
) -> float:
    """The depth where the tube's contact with the receivers ends, between two sampled degrees.

    Between a degree that touches and one that misses there is a line that
    just grazes a receiver. Its depth can be the shallowest of all (the
    long point), and 1-degree sampling would otherwise miss it.
    """
    lo, hi = math.radians(hit_deg), math.radians(miss_deg)
    depth, _ = _envelope_depth(lo, v1, e1, e2, r1, geometry)
    assert depth is not None
    for _ in range(_TANGENCY_ITERATIONS):
        mid = (lo + hi) / 2.0
        at_mid, _ = _envelope_depth(mid, v1, e1, e2, r1, geometry)
        if at_mid is None:
            hi = mid
        else:
            lo, depth = mid, at_mid
    return depth


def _compute_z_profile(
    v1: Vector3D,
    reference: Vector3D,
    r1: float,
    geometry: list[_ReceiverGeometry],
) -> _Profile:
    """
    Compute the cope profile at 1-degree increments around the tube.

    Degree phi is measured from the reference direction, positive about v1
    (clockwise viewed from the coped end), as rotation marks are. Each
    receiver's depth is the exact surface intersection (_receiver_depth);
    when the centerlines cross it equals the saddle formula

        z(phi) = [sqrt(R2^2 - R1^2 sin^2(phi')) - R1 cos(alpha) cos(phi')] / sin(alpha)

    The profile is the envelope (max) across receivers. Where the tube
    misses every receiver nothing is cut: the depth there is the long
    point's (the minimum), so the template trims it square.

    Args:
        v1: Incoming tube unit vector (into the joint)
        reference: Unit REF direction, perpendicular to v1
        r1: Incoming tube radius (display units)
        geometry: The receivers, placed (_receiver_geometry)

    Returns:
        The profile, its owners, each receiver's peak depth and the overhang

    Raises:
        ValueError: If the tube touches no receiver at any degree
    """
    e2 = cross_product(v1, reference)
    z: list[float | None] = [None] * 360
    owner: list[int] = [-1] * 360
    for phi in range(360):
        z[phi], owner[phi] = _envelope_depth(math.radians(phi), v1, reference, e2, r1, geometry)
    peaks: list[float] = []
    for g in geometry:
        own = [_receiver_depth(math.radians(phi), v1, reference, e2, r1, g) for phi in range(360)]
        hits = [d for d in own if d is not None]
        peaks.append(max(hits) if hits else 0.0)

    touched = [d for d in z if d is not None]
    if not touched:
        raise ValueError(
            "The tube does not touch any receiving tube: their centerlines are "
            "farther apart than the two radii."
        )
    # Where contact ends between two samples, the grazing line can be the
    # long point: find it exactly.
    edges = [
        _contact_edge_depth(phi, step, v1, reference, e2, r1, geometry)
        for phi in range(360)
        for step in (phi - 1, phi + 1)
        if z[phi] is not None and z[step % 360] is None
    ]
    long_point = min(touched + edges)
    overhang = [phi for phi in range(360) if z[phi] is None]
    filled = [long_point if d is None else d for d in z]
    return _Profile(filled, owner, peaks, overhang)


def _detect_lobes(z_profile: list[float], od: float) -> list[_Lobe]:
    """
    Detect distinct lobes (peaks) in the z-profile.

    A lobe is a contiguous region of non-zero z values. Two lobes are
    considered distinct if separated by a valley where z drops below
    VALLEY_DEPTH_OD_RATIO * od.

    Args:
        z_profile: 360 z-values
        od: Incoming tube OD for valley threshold

    Returns:
        List of detected lobes, sorted by apex z descending (dominant first)
    """
    valley_threshold = VALLEY_DEPTH_OD_RATIO * od

    # Find all non-zero regions
    # We work on a circular buffer, so we need to handle wrap-around
    regions: list[tuple[int, int]] = []
    in_region = False
    region_start = 0

    # Find first zero-crossing to establish a clean starting point
    start_idx = -1
    for i in range(360):
        if z_profile[i] <= valley_threshold:
            start_idx = i
            break

    if start_idx == -1:
        # Entire profile is above threshold - single lobe
        apex_azimuth = max(range(360), key=lambda d: z_profile[d])
        return [_Lobe(
            apex_azimuth=apex_azimuth,
            apex_z=z_profile[apex_azimuth],
            start_azimuth=0,
            end_azimuth=359,
        )]

    for offset in range(360):
        i = (start_idx + offset) % 360
        z = z_profile[i]

        if z > valley_threshold and not in_region:
            in_region = True
            region_start = i
        elif z <= valley_threshold and in_region:
            in_region = False
            regions.append((region_start, (i - 1) % 360))

    # Close any open region
    if in_region:
        regions.append((region_start, (start_idx - 1) % 360))

    if not regions:
        # No significant lobes found - create a single lobe at the max
        apex_azimuth = max(range(360), key=lambda d: z_profile[d])
        if z_profile[apex_azimuth] > 0:
            return [_Lobe(
                apex_azimuth=apex_azimuth,
                apex_z=z_profile[apex_azimuth],
                start_azimuth=apex_azimuth,
                end_azimuth=apex_azimuth,
            )]
        return []

    # Build lobes from regions
    lobes: list[_Lobe] = []
    for start, end in regions:
        # Find apex within region
        if start <= end:
            indices = range(start, end + 1)
        else:
            # Wraps around 360
            indices = list(range(start, 360)) + list(range(0, end + 1))

        apex_azimuth = max(indices, key=lambda d: z_profile[d])
        apex_z = z_profile[apex_azimuth]

        lobes.append(_Lobe(
            apex_azimuth=apex_azimuth,
            apex_z=apex_z,
            start_azimuth=start,
            end_azimuth=end,
        ))

    # Sort by apex z descending (dominant first)
    lobes.sort(key=lambda lobe: lobe.apex_z, reverse=True)

    return lobes


def _build_passes(
    lobes: list[_Lobe],
    inclination_angles: list[float],
    azimuths: list[float],
    receiving_tubes: list[ReceivingTube],
    od1: float,
    unit_label: str = '"',
    z_owner: list[int] | None = None,
    peak_depths: list[float] | None = None,
) -> list[CopePass]:
    """
    Build CopePass entries from detected lobes.

    Orchestrates: classify → assign → create passes → sort & mark dominant.

    Args:
        lobes: Detected lobes, sorted by apex z descending
        inclination_angles: Inclination angle per receiver (degrees, 0-90)
        azimuths: Azimuth offset per receiver (degrees, 0-360)
        receiving_tubes: Receiving tube specs (for OD lookup)
        od1: Incoming tube OD
        unit_label: Unit suffix for warning messages
        z_owner: Per-degree receiver index that contributes the max z.
            Used for accurate lobe-to-receiver assignment. If None, falls
            back to azimuth-proximity matching.
        peak_depths: Each receiver's deepest exact depth, for receivers
            merged into another's lobe. If None, the saddle formula's peak.

    Returns:
        List of CopePass entries
    """
    if not lobes:
        return []

    front_lobes, back_lobes = _classify_lobes_front_back(lobes, azimuths)
    unique_lobes, merged_receivers = _assign_lobes_to_receivers(
        front_lobes, back_lobes, azimuths, inclination_angles, z_owner,
    )

    total_passes = len(unique_lobes) + len(merged_receivers)
    single_pass = total_passes == 1

    passes: list[CopePass] = []
    for lobe, recv_idx in unique_lobes:
        plunge_depth = lobe.apex_z + HOLESAW_CLEARANCE
        span = _lobe_span(lobe)
        passes.append(_create_cope_pass(
            inclination_angles[recv_idx], azimuths[recv_idx],
            plunge_depth, receiving_tubes[recv_idx].name,
            od1, single_pass, span, unit_label,
        ))

    for recv_idx in merged_receivers:
        if peak_depths is not None:
            peak_depth = peak_depths[recv_idx]
        else:
            peak_depth = _compute_receiver_peak_depth(
                inclination_angles[recv_idx], od1 / 2.0, receiving_tubes[recv_idx].od / 2.0,
            )
        plunge_depth = peak_depth + HOLESAW_CLEARANCE
        passes.append(_create_cope_pass(
            inclination_angles[recv_idx], azimuths[recv_idx],
            plunge_depth, receiving_tubes[recv_idx].name,
            od1, False, 180.0, unit_label,
        ))

    return _sort_and_mark_dominant(passes)


def _classify_lobes_front_back(
    lobes: list[_Lobe],
    azimuths: list[float],
) -> tuple[list[_Lobe], list[_Lobe]]:
    """Separate lobes into front (within 90° of any receiver) and back."""
    front: list[_Lobe] = []
    back: list[_Lobe] = []
    for lobe in lobes:
        is_front = any(
            _azimuth_dist(lobe.apex_azimuth, az) <= 90 for az in azimuths
        )
        if is_front:
            front.append(lobe)
        else:
            back.append(lobe)
    return front, back


def _assign_lobes_to_receivers(
    front_lobes: list[_Lobe],
    back_lobes: list[_Lobe],
    azimuths: list[float],
    inclination_angles: list[float],
    z_owner: list[int] | None = None,
) -> tuple[list[tuple[_Lobe, int]], list[int]]:
    """
    Assign front lobes to receivers; detect merged receivers needing separate passes.

    When z_owner is provided (per-degree receiver contribution tracking),
    lobes are assigned to the receiver that contributes the maximum z at
    the lobe's apex degree. This is much more accurate than azimuth-proximity
    matching, which can misassign lobes in multi-receiver scenarios where
    the back-of-saddle peak of one receiver is near another receiver's azimuth.

    Returns:
        unique_lobes: List of (lobe, receiver_index) tuples, sorted by apex_z descending.
        merged_receivers: Receiver indices whose saddles merged into another lobe
            but whose notcher angles differ enough to warrant separate passes.
    """
    def _match_lobe(lobe: _Lobe) -> int:
        """Match a lobe to its contributing receiver."""
        if z_owner is not None:
            owner = z_owner[lobe.apex_azimuth]
            if owner >= 0:
                return owner
        return _match_lobe_to_receiver(lobe, azimuths)

    # Assign front lobes to receivers (one per receiver, highest apex first).
    seen_receivers: set[int] = set()
    unique_lobes: list[tuple[_Lobe, int]] = []
    for lobe in front_lobes:
        receiver_idx = _match_lobe(lobe)
        if receiver_idx in seen_receivers:
            # z_owner matched to an already-claimed receiver (e.g., symmetric
            # case where two receivers produce identical z-profiles and ties
            # always break to the same one). Fall back to the closest
            # unclaimed receiver by azimuth proximity.
            best_idx = -1
            best_dist = 360.0
            for j, az in enumerate(azimuths):
                if j in seen_receivers:
                    continue
                d = _azimuth_dist(lobe.apex_azimuth, az)
                if d < best_dist:
                    best_dist = d
                    best_idx = j
            if best_idx >= 0:
                receiver_idx = best_idx
        if receiver_idx not in seen_receivers:
            seen_receivers.add(receiver_idx)
            unique_lobes.append((lobe, receiver_idx))

    # For receivers with no front lobe, check merged or back lobes.
    merged_receivers: list[int] = []
    if len(seen_receivers) < len(azimuths):
        for recv_idx in range(len(azimuths)):
            if recv_idx in seen_receivers:
                continue
            is_merged = any(
                _azimuth_dist(lobe.apex_azimuth, azimuths[recv_idx]) <= 90
                for lobe, _ in unique_lobes
            )
            if is_merged:
                nearest_lobe = (
                    unique_lobes[0][0] if len(unique_lobes) == 1
                    else min(
                        (lb for lb, _ in unique_lobes),
                        key=lambda lb: _azimuth_dist(lb.apex_azimuth, azimuths[recv_idx]),
                    )
                )
                owner_idx = _match_lobe(nearest_lobe)
                owner_notcher = 90.0 - inclination_angles[owner_idx]
                recv_notcher = 90.0 - inclination_angles[recv_idx]
                if abs(owner_notcher - recv_notcher) > LOBE_COLLAPSE_DEGREES:
                    merged_receivers.append(recv_idx)
            else:
                for lobe in back_lobes:
                    bl_recv = _match_lobe(lobe)
                    if bl_recv == recv_idx:
                        unique_lobes.append((lobe, recv_idx))
                        seen_receivers.add(recv_idx)
                        break

    # Re-sort by apex_z descending (dominant first) after possible insertions.
    unique_lobes.sort(key=lambda pair: pair[0].apex_z, reverse=True)
    return unique_lobes, merged_receivers


def _lobe_span(lobe: _Lobe) -> float:
    """Compute the angular span of a lobe in degrees."""
    if lobe.start_azimuth <= lobe.end_azimuth:
        return float(lobe.end_azimuth - lobe.start_azimuth)
    return float((360 - lobe.start_azimuth) + lobe.end_azimuth)


def _create_cope_pass(
    inclination_angle: float,
    azimuth: float,
    plunge_depth: float,
    receiver_name: str,
    od1: float,
    is_pass_through: bool,
    lobe_span_degrees: float,
    unit_label: str,
) -> CopePass:
    """Build a single CopePass from receiver parameters."""
    notcher_angle = 90.0 - inclination_angle
    holesaw_depth, holesaw_warning = _compute_holesaw_depth(
        od1, inclination_angle, is_pass_through, plunge_depth, unit_label,
    )
    return CopePass(
        notcher_angle=round(notcher_angle, 1),
        rotation_mark=_clockwise_from_end(azimuth),
        plunge_depth=round(plunge_depth, 3),
        is_pass_through=is_pass_through,
        lobe_span_degrees=round(lobe_span_degrees, 1),
        dominant=False,
        holesaw_depth_required=round(holesaw_depth, 3),
        holesaw_warning=holesaw_warning,
        receiver_name=receiver_name,
    )


def _sort_and_mark_dominant(passes: list[CopePass]) -> list[CopePass]:
    """Sort passes by plunge depth descending; mark deepest as dominant."""
    passes.sort(key=lambda p: p.plunge_depth, reverse=True)
    if passes:
        for p in passes:
            p.dominant = False
        passes[0].dominant = True
    return passes


def _match_lobe_to_receiver(lobe: _Lobe, azimuths: list[float]) -> int:
    """Find which receiver's azimuth is closest to the lobe apex azimuth."""
    best_idx = 0
    best_dist = 360.0
    for i, az in enumerate(azimuths):
        dist = _azimuth_dist(lobe.apex_azimuth, az)
        if dist < best_dist:
            best_dist = dist
            best_idx = i
    return best_idx


def _azimuth_dist(a: float, b: float) -> float:
    """Shortest angular distance between two azimuths (0-180)."""
    d = abs(a - b)
    return d if d <= 180 else 360 - d


def _compute_receiver_peak_depth(
    inclination_angle: float,
    r1: float,
    r2: float,
) -> float:
    """
    Compute the maximum saddle depth for a single receiver.

    The maximum occurs at the back of the saddle (phi=180° from the
    receiver azimuth), where sin(phi) = 0 and cos(phi) = -1:

        z_max = [R2 + R1·cos(alpha)] / sin(alpha)

    This is the deepest point the holesaw must reach for a plunge cut
    to fully clear the receiving tube.

    Args:
        inclination_angle: Inclination angle between tube axes (degrees, 0-90)
        r1: Incoming tube radius
        r2: Receiving tube radius

    Returns:
        Maximum saddle z depth (always >= 0)
    """
    alpha_rad = math.radians(inclination_angle)
    sin_alpha = math.sin(alpha_rad)
    if sin_alpha < 1e-10:
        return 0.0
    cos_alpha = math.cos(alpha_rad)
    z_max = (r2 + r1 * cos_alpha) / sin_alpha
    return max(0.0, z_max)


def _compute_holesaw_depth(
    od1: float,
    inclination_angle: float,
    is_pass_through: bool,
    plunge_depth: float,
    unit_label: str = '"',
) -> tuple[float, str | None]:
    """
    Compute minimum holesaw cutting depth required.

    For pass-through: depth = OD1 / sin(inclination_angle)
    For plunge-only: depth = plunge_depth

    Args:
        od1: Incoming tube OD
        inclination_angle: Inclination angle (a.k.a. included angle) between
            tube centerlines (degrees, 0-90)
        is_pass_through: Whether this is a full pass-through
        plunge_depth: Plunge depth for non-pass-through cuts
        unit_label: Unit suffix for warning messages (default: '"' for inches)

    Returns:
        Tuple of (depth_required, warning_message_or_None)
    """
    if is_pass_through:
        alpha_rad = math.radians(inclination_angle)
        sin_alpha = math.sin(alpha_rad)
        if sin_alpha < 1e-10:
            depth = od1 * 100  # Effectively infinite
        else:
            depth = od1 / sin_alpha
    else:
        depth = plunge_depth

    warning: str | None = None
    if depth > MAX_HOLESAW_DEPTH:
        warning = (
            f"Holesaw depth exceeds {MAX_HOLESAW_DEPTH}{unit_label}. A standard notcher "
            f"setup cannot complete this pass. Use Method C (wrap template + grinder)."
        )
    elif depth > HOLESAW_EXTRA_DEEP_THRESHOLD:
        warning = (
            f"Requires extra-deep holesaw ({depth:.1f}{unit_label} cutting depth). "
            f"These are specialty items — confirm you have the right tool. "
            f"Consider Method C (grinder) instead."
        )
    elif depth > HOLESAW_DEEP_THRESHOLD:
        warning = (
            f"Requires deep holesaw ({depth:.1f}{unit_label} cutting depth). "
            f"Verify your holesaw before starting."
        )

    return depth, warning


def _classify_method(
    passes: list[CopePass],
    lobes: list[_Lobe],
    inclination_angles: list[float] | None = None,
) -> tuple[Literal["A", "B", "C"], str]:
    """
    Classify the recommended fabrication method.

    Method A: Single-pass push-through (notcher)
    Method B: Multi-pass controlled plunge (notcher)
    Method C: Wrap template + grinder

    Args:
        passes: Generated CopePass entries.
        lobes: Detected lobes from z-profile.
        inclination_angles: Inclination angle for ALL receivers (not just
            those with passes). Used to catch shallow-angle receivers whose
            notcher setting exceeds MAX_NOTCHER_ANGLE even if they didn't
            get their own pass.

    Returns:
        Tuple of (method letter, human description)
    """
    # Check for Method C triggers from passes
    for p in passes:
        if p.notcher_angle > MAX_NOTCHER_ANGLE:
            return ("C", "Wrap template + grinder — angle too acute for reliable notcher work")
        if p.holesaw_depth_required > MAX_HOLESAW_DEPTH:
            return ("C", "Wrap template + grinder — holesaw depth exceeds notcher capacity")

    # Check ALL receivers' inclination angles — a receiver that didn't get
    # its own pass can still make the overall junction too complex for a notcher.
    if inclination_angles:
        for incl in inclination_angles:
            notcher = 90.0 - incl
            if notcher > MAX_NOTCHER_ANGLE:
                return ("C", "Wrap template + grinder — receiver angle too acute for notcher")

    if len(lobes) >= 3:
        return ("C", "Wrap template + grinder — three or more lobes detected")

    # Check for close lobes that can't collapse to single pass
    if len(lobes) == 2:
        sep = abs(lobes[0].apex_azimuth - lobes[1].apex_azimuth)
        if sep > 180:
            sep = 360 - sep
        if sep < LOBE_COLLAPSE_DEGREES:
            # Lobes are close — could potentially be single pass
            return ("A", "Notcher, single pass — lobes are close enough to merge")

    if len(passes) == 1:
        return ("A", "Notcher, single pass — straightforward push-through")

    return ("B", "Notcher, multi-pass — read pass sequence carefully before cutting")
