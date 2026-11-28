"""Data models for tube cope calculations."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .types import Point3D, Vector3D


@dataclass(slots=True)
class ReceivingTube:
    """A tube at the node that the incoming tube must be coped around.

    Attributes:
        vector: Centerline direction (either sign)
        od: Outer diameter
        name: Display name
        origin: Any point on its centerline, in the frame and units of
            calculate_cope's ``tube_point``. None (with no tube_point) means
            its centerline crosses the incoming tube's at the node.
    """
    vector: Vector3D
    od: float
    name: str = ""
    origin: Point3D | None = None


@dataclass(slots=True)
class CopePass:
    """Settings for a single notcher pass."""
    notcher_angle: float
    rotation_mark: float
    plunge_depth: float
    is_pass_through: bool
    lobe_span_degrees: float
    dominant: bool
    holesaw_depth_required: float
    holesaw_warning: str | None = None
    receiver_name: str = ""
    axis_offset: float = 0.0  # Distance between the centerlines (0 = they cross)
    # Which side of the tube the receiver's (the saw's) centerline is on: degrees
    # clockwise from REF looking at the tube end. None when the centerlines cross.
    axis_offset_direction: float | None = None


@dataclass(slots=True)
class CopeResult:
    """Complete result of a cope calculation."""
    passes: list[CopePass]
    is_multi_pass: bool
    method: Literal["A", "B", "C"]
    method_description: str
    z_profile: list[float]
    has_bend_reference: bool = False
    reference_description: str = ""
    warnings: list[str] = field(default_factory=list)
    all_receiver_names: list[str] = field(default_factory=list)
    # Signed distance along the incoming tube direction from tube_point to the
    # cope's long point (where the tube must end); None without positions.
    long_point: float | None = None
    # Degrees (z_profile index) where the tube runs past every receiver
    # without touching it: no cut there, trim square at the long point.
    overhang_degrees: list[int] = field(default_factory=list)
