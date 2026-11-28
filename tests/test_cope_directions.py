"""Directions on the cope output, proved against joints built in world coordinates.

Every angle given to the fabricator (the printed template's left-to-right index, a pass's
rotation mark, the APEX) is clockwise from REF for someone looking at the tube end. Here that is
defined by an explicit viewer, not by the cope code's own frames: the viewer stands past the
tube end looking back along the tube, with REF at 12 o'clock; clockwise goes from 12 toward
3 o'clock, which is the direction ``REF x v1`` (v1 points out of the end, toward the viewer).

The joints are lopsided (tilted receiver axis, offset centerlines, unequal sizes), so a mirror
image of the cope differs from the cope everywhere but REF and 180.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import pytest

from core.cope_math import calculate_cope
from core.cope_path import compute_end_reference
from core.cope_template import apex_from_ref, printed_profile
from core.geometry import cross_product, dot_product, normalize
from models.bend_data import BendData, StraightSection
from models.cope_data import CopeResult, ReceivingTube
from models.types import Point3D, Vector3D

Vec = tuple[float, float, float]


@dataclass(frozen=True)
class Joint:
    """A tube end and one receiver, in world coordinates."""

    v1: Vec  # out of the tube end
    ref: Vec  # REF, perpendicular to v1
    end: Point3D  # the tube's modelled end on its centerline
    r1: float
    axis: Vec  # receiver axis (unit)
    origin: Point3D  # a point on the receiver axis
    radius: float


def _unit(v: Vec) -> Vec:
    n = math.sqrt(sum(c * c for c in v))
    return (v[0] / n, v[1] / n, v[2] / n)


def _clockwise_direction(joint: Joint, theta_deg: float) -> Vec:
    """Seen from the tube end with REF at 12 o'clock, theta degrees clockwise."""
    right = cross_product(joint.ref, joint.v1)  # 3 o'clock
    t = math.radians(theta_deg)
    return tuple(math.cos(t) * joint.ref[i] + math.sin(t) * right[i] for i in range(3))  # type: ignore[return-value]


def _world_first_contact(joint: Joint, theta_deg: float) -> float | None:
    """How far out along v1 the surface line at theta first meets the receiver (None: misses)."""
    radial = _clockwise_direction(joint, theta_deg)
    p0 = tuple(joint.end[i] + joint.r1 * radial[i] for i in range(3))
    d = tuple(p0[i] - joint.origin[i] for i in range(3))
    dw = sum(d[i] * joint.axis[i] for i in range(3))
    vw = sum(joint.v1[i] * joint.axis[i] for i in range(3))
    a = 1.0 - vw * vw
    b = 2.0 * (sum(d[i] * joint.v1[i] for i in range(3)) - dw * vw)
    c = sum(x * x for x in d) - dw * dw - joint.radius * joint.radius
    disc = b * b - 4.0 * a * c
    if disc < 0.0:
        return None
    return (-b - math.sqrt(disc)) / (2.0 * a)


def _cope(joint: Joint) -> CopeResult:
    return calculate_cope(
        joint.v1, 2 * joint.r1,
        [ReceivingTube(joint.axis, 2 * joint.radius, "R", joint.origin)],
        joint.ref, tube_point=joint.end,
    )


def _joints() -> list[Joint]:
    """Lopsided joints, the tube pointing several ways in the world."""
    joints = []
    for v1, ref in (
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
        ((0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
        (_unit((1.0, 2.0, -0.5)), _unit((2.0, -1.0, 0.0))),
    ):
        right = cross_product(ref, v1)
        # receiver axis: mostly across the tube, tilted toward 3 o'clock and along the tube
        axis = _unit(tuple(0.8 * ref[i] + 0.35 * right[i] + 0.3 * v1[i] for i in range(3)))  # type: ignore[arg-type]
        # offset the receiver toward 3 o'clock, 1.2 past the end
        origin = tuple(0.3 * right[i] + 1.2 * v1[i] for i in range(3))
        joints.append(Joint(v1, ref, (0.0, 0.0, 0.0), 0.875, axis, origin, 1.0))  # type: ignore[arg-type]
    return joints


JOINTS = _joints()


@pytest.mark.parametrize("joint", JOINTS)
def test_printed_profile_runs_clockwise_looking_at_the_tube_end(joint: Joint) -> None:
    printed = printed_profile(_cope(joint))
    world = {t: _world_first_contact(joint, t) for t in range(360)}
    hits = {t: s for t, s in world.items() if s is not None}
    assert 0 < len(hits) < 360  # lopsided: some lines run past the receiver
    # depth from the long point: the long point sits between whole degrees, so the
    # difference is one constant; the shape must match exactly
    diffs = [printed[t] - (max(hits.values()) - s) for t, s in hits.items()]
    assert max(diffs) - min(diffs) < 1e-9
    mirrored = [printed[(360 - t) % 360] - (max(hits.values()) - s) for t, s in hits.items()]
    assert max(mirrored) - min(mirrored) > 0.1  # the mirror image is really different


@pytest.mark.parametrize("joint", JOINTS)
def test_rotation_mark_is_clockwise_looking_at_the_tube_end(joint: Joint) -> None:
    """The mark is the receiver axis's direction around the tube."""
    (cope_pass,) = _cope(joint).passes
    right = cross_product(joint.ref, joint.v1)
    true_cw = math.degrees(math.atan2(dot_product(joint.axis, right), dot_product(joint.axis, joint.ref))) % 360
    assert true_cw not in (0.0, 180.0)
    assert cope_pass.rotation_mark == pytest.approx(true_cw, abs=0.051)


@pytest.mark.parametrize("joint", JOINTS)
def test_apex_is_clockwise_looking_at_the_tube_end(joint: Joint) -> None:
    world = {t: _world_first_contact(joint, t) for t in range(360)}
    deepest = min((s, t) for t, s in world.items() if s is not None)[1]
    assert apex_from_ref(_cope(joint)) == deepest


@pytest.mark.parametrize("end", ["start", "end"])
def test_both_path_ends_point_out_of_the_tube(end: str) -> None:
    """compute_end_reference gives v1 out of the coped end at both ends of a path."""
    straights = [
        StraightSection(number=1, length=10.0, start=(0.0, 0.0, 0.0), end=(10.0, 0.0, 0.0), vector=(10.0, 0.0, 0.0)),
        StraightSection(number=2, length=10.0, start=(12.0, 2.0, 0.0), end=(12.0, 12.0, 0.0), vector=(0.0, 10.0, 0.0)),
    ]
    bends = [BendData(number=1, angle=90.0, rotation=None)]
    ref = compute_end_reference(straights, bends, end)  # type: ignore[arg-type]
    outward: Vector3D = (-1.0, 0.0, 0.0) if end == "start" else (0.0, 1.0, 0.0)
    assert normalize(ref.tube_direction) == pytest.approx(outward)


def _common_perpendicular(joint: Joint) -> Vec:
    """From the tube's centerline to the receiver's, at their closest points."""
    w0 = tuple(joint.end[i] - joint.origin[i] for i in range(3))
    a, b, c = 1.0, dot_product(joint.v1, joint.axis), 1.0
    d, e = dot_product(joint.v1, w0), dot_product(joint.axis, w0)  # type: ignore[arg-type]
    denom = a * c - b * b
    s, t = (b * e - c * d) / denom, (a * e - b * d) / denom
    p = tuple(joint.end[i] + s * joint.v1[i] for i in range(3))
    q = tuple(joint.origin[i] + t * joint.axis[i] for i in range(3))
    return (q[0] - p[0], q[1] - p[1], q[2] - p[2])


def _clockwise_angle(joint: Joint, v: Vec) -> float:
    right = cross_product(joint.ref, joint.v1)
    return math.degrees(math.atan2(dot_product(v, right), dot_product(v, joint.ref))) % 360


@pytest.mark.parametrize("joint", JOINTS)
def test_offset_direction_is_clockwise_looking_at_the_tube_end(joint: Joint) -> None:
    """The saw's centerline sits on this side of the tube's: the notcher's above/below."""
    (cope_pass,) = _cope(joint).passes
    offset = _common_perpendicular(joint)
    assert cope_pass.axis_offset == pytest.approx(math.sqrt(dot_product(offset, offset)), abs=1e-4)
    assert cope_pass.axis_offset_direction == pytest.approx(_clockwise_angle(joint, offset), abs=0.051)


@pytest.mark.parametrize("joint", JOINTS)
def test_mirrored_joint_mirrors_rotation_and_offset(joint: Joint) -> None:
    """Mirror the receiver through the plane of the tube axis and REF: every angle d becomes 360 - d."""
    right = cross_product(joint.ref, joint.v1)

    def mirror(v: Vec) -> Vec:
        k = dot_product(v, right)
        return (v[0] - 2 * k * right[0], v[1] - 2 * k * right[1], v[2] - 2 * k * right[2])

    mirrored = Joint(joint.v1, joint.ref, joint.end, joint.r1, mirror(joint.axis), mirror(joint.origin), joint.radius)
    (a,) = _cope(joint).passes
    (b,) = _cope(mirrored).passes
    assert b.rotation_mark == pytest.approx((360 - a.rotation_mark) % 360, abs=0.11)
    assert a.axis_offset_direction is not None and b.axis_offset_direction is not None
    assert b.axis_offset_direction == pytest.approx((360 - a.axis_offset_direction) % 360, abs=0.11)
    assert b.axis_offset == pytest.approx(a.axis_offset, abs=1e-9)
    assert printed_profile(_cope(mirrored)) == pytest.approx(
        [printed_profile(_cope(joint))[(360 - d) % 360] for d in range(360)], abs=1e-9,
    )


def test_crossing_centerlines_have_no_offset_direction() -> None:
    joint = JOINTS[0]
    crossing = Joint(joint.v1, joint.ref, joint.end, joint.r1, joint.axis,
                     tuple(1.2 * joint.v1[i] for i in range(3)), joint.radius)  # type: ignore[arg-type]
    (cope_pass,) = _cope(crossing).passes
    assert cope_pass.axis_offset == pytest.approx(0.0, abs=1e-9)
    assert cope_pass.axis_offset_direction is None


def test_notcher_setting_names_both_dials() -> None:
    """v31: 30 from square is 60 on a dial that reads 0 with the saw parallel (VersaNotcher)."""
    from core.cope_template import notcher_setting
    assert notcher_setting(30.0) == "30.0° from square (60.0° between saw and tube)"
    assert notcher_setting(0.0) == "0.0° from square (90.0° between saw and tube)"
