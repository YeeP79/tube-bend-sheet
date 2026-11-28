"""Tube notcher profiles: one specific notcher (brand and model) with its measured geometry.

Lengths are centimeters, like the bender profiles. Notchers of the same kind differ in their
dials, travel and geometry, so every number here is the notcher's own, measured on it.

Sides ("left", "right") are as seen from above, standing behind where the tube feeds in.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, TypedDict, cast

NotcherKind = Literal["holesaw"]
DialZero = Literal["parallel", "square"]
SwingSide = Literal["left", "right"]

SQUARE_DEG = 90.0
MAX_DIAL_TRAVEL_DEG = 180.0

_KINDS: tuple[NotcherKind, ...] = ("holesaw",)
_DIAL_ZEROS: tuple[DialZero, ...] = ("parallel", "square")


class HolesawDict(TypedDict):
    """Serialized Holesaw."""

    id: str
    diameter: float
    depth: float
    depth_measured: bool
    notes: str


class SwingDict(TypedDict):
    """Serialized Swing."""

    travel: float
    min_cut_through: float | None
    measured_with: str


class LateralMissDict(TypedDict):
    """Serialized LateralMiss."""

    intercept: float
    slope: float


class NotcherDict(TypedDict):
    """Serialized Notcher."""

    id: str
    name: str
    kind: str
    dial_zero: str
    dial_step: float
    left: SwingDict
    right: SwingDict
    offset_max: float
    offset_step: float
    offset_center_reading: float
    lateral_miss: LateralMissDict | None
    pivot_to_far_jaw: float
    pivot_to_near_jaw: float
    tube_od_min: float
    tube_od_max: float
    clamp_on_bend: bool
    holesaws: list[HolesawDict]
    notes: str


def _finite(name: str, value: float) -> float:
    """The value as a float, or ValueError when it is not a finite number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def _positive(name: str, value: float) -> float:
    number = _finite(name, value)
    if number <= 0:
        raise ValueError(f"{name} must be positive, got {value}")
    return number


def _non_negative(name: str, value: float) -> float:
    number = _finite(name, value)
    if number < 0:
        raise ValueError(f"{name} cannot be negative, got {value}")
    return number


@dataclass(frozen=True, slots=True)
class Holesaw:
    """A holesaw the fabricator owns for this notcher.

    Attributes:
        id: Unique identifier.
        diameter: Cutting diameter (cm).
        depth: Cutting depth (cm): nominal until measured.
        depth_measured: Whether ``depth`` was measured (teeth to what stops the cut).
        notes: Free text.
    """

    id: str
    diameter: float
    depth: float
    depth_measured: bool = False
    notes: str = ""

    def __post_init__(self) -> None:
        """Validate the sizes."""
        _positive("holesaw diameter", self.diameter)
        _positive("holesaw depth", self.depth)

    def to_dict(self) -> HolesawDict:
        """For JSON."""
        return HolesawDict(
            id=self.id, diameter=self.diameter, depth=self.depth,
            depth_measured=self.depth_measured, notes=self.notes,
        )

    @classmethod
    def from_dict(cls, data: HolesawDict) -> Holesaw:
        """From JSON.

        Raises:
            KeyError, TypeError, ValueError: Missing or invalid fields.
        """
        return cls(
            id=str(data["id"]),
            diameter=_finite("holesaw diameter", data["diameter"]),
            depth=_finite("holesaw depth", data["depth"]),
            depth_measured=bool(data.get("depth_measured", False)),
            notes=str(data.get("notes", "")),
        )


@dataclass(frozen=True, slots=True)
class Swing:
    """How far the saw swings to one side, and where it still cuts all the way through.

    Attributes:
        travel: The largest dial reading this side reaches (degrees).
        min_cut_through: The smallest dial reading at which the saw still cuts all the way
            through the tube (it hits the jaws first below it), measured; None if unmeasured.
        measured_with: The tube and saw ``min_cut_through`` was measured with.
    """

    travel: float
    min_cut_through: float | None = None
    measured_with: str = ""

    def __post_init__(self) -> None:
        """Validate the angles."""
        travel = _positive("swing travel", self.travel)
        if travel > MAX_DIAL_TRAVEL_DEG:
            raise ValueError(f"swing travel cannot exceed {MAX_DIAL_TRAVEL_DEG}, got {travel}")
        if self.min_cut_through is not None:
            limit = _non_negative("min_cut_through", self.min_cut_through)
            if limit > travel:
                raise ValueError(f"min_cut_through {limit} is past the swing travel {travel}")

    def to_dict(self) -> SwingDict:
        """For JSON."""
        return SwingDict(
            travel=self.travel, min_cut_through=self.min_cut_through,
            measured_with=self.measured_with,
        )

    @classmethod
    def from_dict(cls, data: SwingDict) -> Swing:
        """From JSON.

        Raises:
            KeyError, TypeError, ValueError: Missing or invalid fields.
        """
        limit = data.get("min_cut_through")
        return cls(
            travel=_finite("swing travel", data["travel"]),
            min_cut_through=None if limit is None else _finite("min_cut_through", limit),
            measured_with=str(data.get("measured_with", "")),
        )


@dataclass(frozen=True, slots=True)
class LateralMiss:
    """How far the pivot axis sits to the side of the clamped tube's centerline.

    A V-jaw holds bigger tubes farther out of the V, so the miss is a straight line in the tube
    radius: ``intercept - slope * radius``. Positive: the pivot axis is to the right of the tube's
    centerline. The cut center moves along the tube by ``miss / tan(dial angle)`` from the pivot.

    Attributes:
        intercept: cm.
        slope: Dimensionless (1 / sin of the V's half angle).
    """

    intercept: float
    slope: float

    def __post_init__(self) -> None:
        """Validate the coefficients."""
        _finite("lateral miss intercept", self.intercept)
        _finite("lateral miss slope", self.slope)

    def at(self, tube_od: float) -> float:
        """The miss for one tube size.

        Args:
            tube_od: Tube outside diameter (cm).

        Returns:
            The miss (cm), positive to the right.

        Raises:
            ValueError: The diameter is not a positive number.
        """
        return self.intercept - self.slope * _positive("tube_od", tube_od) / 2.0

    def to_dict(self) -> LateralMissDict:
        """For JSON."""
        return LateralMissDict(intercept=self.intercept, slope=self.slope)

    @classmethod
    def from_dict(cls, data: LateralMissDict) -> LateralMiss:
        """From JSON.

        Raises:
            KeyError, TypeError, ValueError: Missing or invalid fields.
        """
        return cls(
            intercept=_finite("lateral miss intercept", data["intercept"]),
            slope=_finite("lateral miss slope", data["slope"]),
        )


@dataclass(frozen=True, slots=True)
class Notcher:
    """One notcher, named by brand and model.

    Attributes:
        id: Unique identifier.
        name: Brand and model, e.g. "Rogue Fabrication VersaNotcher".
        kind: Which checks apply ("holesaw").
        dial_zero: Where the angle dial reads 0: "parallel" (saw parallel to the tube, so the
            dial reads the angle between saw and tube) or "square".
        dial_step: Smallest dial mark (degrees).
        left: The swing to the left.
        right: The swing to the right.
        offset_max: Largest offset above or below center (cm).
        offset_step: Smallest offset mark (cm).
        offset_center_reading: Offset scale reading that centers the saw on the tube (cm).
        lateral_miss: Sideways miss between the pivot axis and the tube, or None if unmeasured.
        pivot_to_far_jaw: Along the tube, pivot to the jaws' far edge (cm).
        pivot_to_near_jaw: Along the tube, pivot to the jaws' edge nearest the cut (cm).
        tube_od_min: Smallest tube it clamps (cm).
        tube_od_max: Largest tube it clamps (cm).
        clamp_on_bend: Whether a bend may sit in the jaws (off: the tube may not sit square).
        holesaws: The saws owned for it.
        notes: Free text.
    """

    id: str
    name: str
    kind: NotcherKind
    dial_zero: DialZero
    dial_step: float
    left: Swing
    right: Swing
    offset_max: float
    offset_step: float
    offset_center_reading: float
    lateral_miss: LateralMiss | None
    pivot_to_far_jaw: float
    pivot_to_near_jaw: float
    tube_od_min: float
    tube_od_max: float
    clamp_on_bend: bool = False
    holesaws: tuple[Holesaw, ...] = field(default_factory=tuple)
    notes: str = ""

    def __post_init__(self) -> None:
        """Validate the profile as a whole."""
        if not self.name.strip():
            raise ValueError("notcher name cannot be empty")
        if self.kind not in _KINDS:
            raise ValueError(f"unknown notcher kind {self.kind!r}")
        if self.dial_zero not in _DIAL_ZEROS:
            raise ValueError(f"dial_zero must be 'parallel' or 'square', got {self.dial_zero!r}")
        _positive("dial_step", self.dial_step)
        _non_negative("offset_max", self.offset_max)
        _positive("offset_step", self.offset_step)
        _finite("offset_center_reading", self.offset_center_reading)
        near = _non_negative("pivot_to_near_jaw", self.pivot_to_near_jaw)
        far = _positive("pivot_to_far_jaw", self.pivot_to_far_jaw)
        if near >= far:
            raise ValueError(
                f"pivot_to_near_jaw ({near}) must be less than pivot_to_far_jaw ({far})"
            )
        low = _positive("tube_od_min", self.tube_od_min)
        if _positive("tube_od_max", self.tube_od_max) < low:
            raise ValueError("tube_od_max is smaller than tube_od_min")
        ids = [saw.id for saw in self.holesaws]
        if len(ids) != len(set(ids)):
            raise ValueError("holesaw ids must be unique")

    def swing(self, side: SwingSide) -> Swing:
        """The swing to one side."""
        return self.left if side == "left" else self.right

    def dial_reading(self, angle_from_square: float) -> float:
        """What the dial reads for a cut given in degrees from square (CopePass.notcher_angle).

        Args:
            angle_from_square: 0 = square (T-joint).

        Returns:
            The dial reading: ``90 - angle`` on a dial that reads 0 parallel, else the angle.
        """
        angle = _finite("angle_from_square", angle_from_square)
        return SQUARE_DEG - angle if self.dial_zero == "parallel" else angle

    def to_dict(self) -> NotcherDict:
        """For JSON."""
        return NotcherDict(
            id=self.id, name=self.name, kind=self.kind, dial_zero=self.dial_zero,
            dial_step=self.dial_step, left=self.left.to_dict(), right=self.right.to_dict(),
            offset_max=self.offset_max, offset_step=self.offset_step,
            offset_center_reading=self.offset_center_reading,
            lateral_miss=None if self.lateral_miss is None else self.lateral_miss.to_dict(),
            pivot_to_far_jaw=self.pivot_to_far_jaw, pivot_to_near_jaw=self.pivot_to_near_jaw,
            tube_od_min=self.tube_od_min, tube_od_max=self.tube_od_max,
            clamp_on_bend=self.clamp_on_bend,
            holesaws=[saw.to_dict() for saw in self.holesaws], notes=self.notes,
        )

    @classmethod
    def from_dict(cls, data: NotcherDict) -> Notcher:
        """From JSON.

        Raises:
            KeyError, TypeError, ValueError: Missing or invalid fields.
        """
        kind = str(data["kind"])
        dial_zero = str(data["dial_zero"])
        if kind not in _KINDS:
            raise ValueError(f"unknown notcher kind {kind!r}")
        if dial_zero not in _DIAL_ZEROS:
            raise ValueError(f"dial_zero must be 'parallel' or 'square', got {dial_zero!r}")
        miss = data.get("lateral_miss")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            kind=cast(NotcherKind, kind),
            dial_zero=cast(DialZero, dial_zero),
            dial_step=_finite("dial_step", data["dial_step"]),
            left=Swing.from_dict(data["left"]),
            right=Swing.from_dict(data["right"]),
            offset_max=_finite("offset_max", data["offset_max"]),
            offset_step=_finite("offset_step", data["offset_step"]),
            offset_center_reading=_finite(
                "offset_center_reading", data.get("offset_center_reading", 0.0)
            ),
            lateral_miss=None if miss is None else LateralMiss.from_dict(miss),
            pivot_to_far_jaw=_finite("pivot_to_far_jaw", data["pivot_to_far_jaw"]),
            pivot_to_near_jaw=_finite("pivot_to_near_jaw", data["pivot_to_near_jaw"]),
            tube_od_min=_finite("tube_od_min", data["tube_od_min"]),
            tube_od_max=_finite("tube_od_max", data["tube_od_max"]),
            clamp_on_bend=bool(data.get("clamp_on_bend", False)),
            holesaws=tuple(Holesaw.from_dict(saw) for saw in data.get("holesaws", [])),
            notes=str(data.get("notes", "")),
        )
