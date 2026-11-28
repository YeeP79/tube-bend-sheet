"""Directions named after the design's ViewCube: Top, Bottom, Front, Back, Left, Right.

Fusion's ViewCube is set per design (Y up or Z up, and the user can redefine Front or Top), so
the side a direction points to cannot be read from the model axes alone. The Fusion layer reads
the design's standard TOP, FRONT and RIGHT named views into a :class:`ViewCube`; everything here
is pure geometry. Without a ViewCube, directions are named by the model axis (``+X``, ``-Y``),
never by a guessed orientation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from ..models.types import Point3D, Vector3D
from .geometry import cross_product, dot_product, magnitude, normalize, subtract_vectors
from .tolerances import ZERO_MAGNITUDE

ViewFace = Literal["Top", "Bottom", "Front", "Back", "Left", "Right"]
PathEnd = Literal["start", "end"]

ORTHOGONAL_TOLERANCE = 1e-3
"""Largest |cos| between two ViewCube directions that still counts as perpendicular."""

SECONDARY_FACE_RATIO = 0.5
"""A second face is named when its share is at least this fraction of the main face's
(the direction is more than about 26.6 degrees off the main face)."""

END_LETTERS: dict[PathEnd, str] = {"start": "A", "end": "B"}
"""End A is the bend sheet's START end, End B its other end."""

_AXIS_NAMES = ("X", "Y", "Z")
_NAME_ORDER: tuple[tuple[ViewFace, ViewFace], ...] = (
    ("Top", "Bottom"),
    ("Front", "Back"),
    ("Left", "Right"),
)
"""Order of the words in a two-face name: "Top Front", "Front Right", "Top Left"."""


@dataclass(frozen=True, slots=True)
class ViewCube:
    """A design's ViewCube as unit directions in model coordinates.

    Each direction points from the model toward that face of the cube: ``top`` is where the
    TOP view's camera sits. Build it with :meth:`from_views`.

    Attributes:
        top: Unit direction toward the Top face.
        front: Unit direction toward the Front face.
        right: Unit direction toward the Right face.
    """

    top: Vector3D
    front: Vector3D
    right: Vector3D

    @classmethod
    def from_views(cls, top: Vector3D, front: Vector3D, right: Vector3D) -> ViewCube:
        """Build a ViewCube from the TOP, FRONT and RIGHT view directions.

        Args:
            top: From the model toward the TOP view's camera (any length).
            front: From the model toward the FRONT view's camera.
            right: From the model toward the RIGHT view's camera.

        Returns:
            The ViewCube with unit directions.

        Raises:
            ValueError: A direction is zero, two are not perpendicular, or Right is not
                Top x Front (a mirrored cube, which would swap Left and Right).
        """
        for name, vector in (("top", top), ("front", front), ("right", right)):
            if magnitude(vector) < ZERO_MAGNITUDE:
                raise ValueError(f"ViewCube {name} direction is zero")
        t, f, r = normalize(top), normalize(front), normalize(right)
        for (name_a, a), (name_b, b) in (
            (("top", t), ("front", f)),
            (("top", t), ("right", r)),
            (("front", f), ("right", r)),
        ):
            if abs(dot_product(a, b)) > ORTHOGONAL_TOLERANCE:
                raise ValueError(f"ViewCube {name_a} and {name_b} are not perpendicular")
        if dot_product(cross_product(t, f), r) < 0:
            raise ValueError("ViewCube is mirrored: Right is not Top x Front")
        return cls(top=t, front=f, right=r)

    def faces(self) -> tuple[tuple[ViewFace, Vector3D], ...]:
        """The six faces and their unit directions."""
        t, f, r = self.top, self.front, self.right
        return (
            ("Top", t),
            ("Bottom", (-t[0], -t[1], -t[2])),
            ("Front", f),
            ("Back", (-f[0], -f[1], -f[2])),
            ("Right", r),
            ("Left", (-r[0], -r[1], -r[2])),
        )

    def face_toward(self, direction: Vector3D) -> ViewFace | None:
        """The one face a direction points to most.

        Args:
            direction: Any direction in model coordinates.

        Returns:
            The face, or None for a zero or non-finite direction.
        """
        ranked = self._ranked(direction)
        return None if ranked is None else ranked[0][0]

    def side_of(self, direction: Vector3D) -> str | None:
        """Name the side a direction points to: one face, or two when it runs between them.

        Args:
            direction: Any direction in model coordinates.

        Returns:
            "Right", or "Top Right" when the second face's share is at least
            :data:`SECONDARY_FACE_RATIO` of the first's; None for a zero or non-finite
            direction.
        """
        ranked = self._ranked(direction)
        if ranked is None:
            return None
        (first, first_share), (second, second_share) = ranked[0], ranked[1]
        if second_share < SECONDARY_FACE_RATIO * first_share:
            return first
        return " ".join(
            face for pair in _NAME_ORDER for face in pair if face in (first, second)
        )

    def _ranked(self, direction: Vector3D) -> list[tuple[ViewFace, float]] | None:
        """Faces by how far the direction points toward them, best first."""
        if not _is_real_direction(direction):
            return None
        unit = normalize(direction)
        shares: list[tuple[ViewFace, float]] = [
            (face, dot_product(unit, vector)) for face, vector in self.faces()
        ]
        return sorted(shares, key=lambda item: item[1], reverse=True)


def _is_real_direction(direction: Vector3D) -> bool:
    """Finite and not zero: a direction that can be named."""
    return all(math.isfinite(c) for c in direction) and magnitude(direction) >= ZERO_MAGNITUDE


def axis_name(direction: Vector3D) -> str | None:
    """Name a direction by its largest model-axis component: "+X", "-Z".

    Args:
        direction: Any direction in model coordinates.

    Returns:
        The signed axis name, or None for a zero or non-finite direction.
    """
    if not _is_real_direction(direction):
        return None
    index = max(range(3), key=lambda i: abs(direction[i]))
    sign = "+" if direction[index] > 0 else "-"
    return f"{sign}{_AXIS_NAMES[index]}"


def axis_direction_names(axis_index: int, cube: ViewCube | None) -> tuple[str, str]:
    """Names of the negative and positive directions of one model axis.

    Args:
        axis_index: 0, 1 or 2 for X, Y, Z.
        cube: The design's ViewCube, or None to use the axis names.

    Returns:
        (negative name, positive name), e.g. ("Left", "Right") or ("-X", "+X").

    Raises:
        ValueError: The axis index is not 0, 1 or 2.
    """
    if axis_index not in (0, 1, 2):
        raise ValueError(f"axis index must be 0, 1 or 2, got {axis_index}")
    neg_axis, pos_axis = f"-{_AXIS_NAMES[axis_index]}", f"+{_AXIS_NAMES[axis_index]}"
    if cube is None:
        return neg_axis, pos_axis
    pos: Vector3D = (
        1.0 if axis_index == 0 else 0.0,
        1.0 if axis_index == 1 else 0.0,
        1.0 if axis_index == 2 else 0.0,
    )
    neg: Vector3D = (-pos[0], -pos[1], -pos[2])
    return cube.face_toward(neg) or neg_axis, cube.face_toward(pos) or pos_axis


def end_side(end_point: Point3D, other_end: Point3D, cube: ViewCube | None) -> str | None:
    """The side one tube end lies on, seen from the tube's other end.

    Args:
        end_point: The end to name.
        other_end: The tube's other end.
        cube: The design's ViewCube, or None to name the side by model axis.

    Returns:
        "Right", "Top Front", "+X", or None when the two ends coincide.
    """
    direction = subtract_vectors(end_point, other_end)
    if cube is None:
        return axis_name(direction)
    return cube.side_of(direction)


def end_letter(path_end: PathEnd, reversed_: bool) -> str:
    """The letter of a path end on the sheet: A for START, B for the other end.

    Args:
        path_end: The end of the analysed path.
        reversed_: Whether the bend sheet runs the path from its other end.

    Returns:
        "A" or "B".
    """
    if reversed_:
        path_end = "end" if path_end == "start" else "start"
    return END_LETTERS[path_end]


def end_label(letter: str, side: str | None) -> str:
    """The heading for a tube end: "End A — Right end", or "End A" without a side.

    Args:
        letter: "A" or "B".
        side: The end's side, from :func:`end_side`.

    Returns:
        The heading.
    """
    return f"End {letter} — {side} end" if side else f"End {letter}"


def orientation_note(cube: ViewCube | None, design_caption: str) -> str:
    """The template line that says where End A is and whose ViewCube names the sides.

    Args:
        cube: The design's ViewCube, or None when it could not be read.
        design_caption: "Project / Design" (may be empty).

    Returns:
        The note.
    """
    where = f" of {design_caption}" if design_caption else ""
    if cube is None:
        sides = f"Sides are model axes{where} (the ViewCube could not be read)."
    else:
        sides = f"Sides are from the ViewCube{where}."
    return f"End A is the bend sheet's START end: write A on it before bending. {sides}"
