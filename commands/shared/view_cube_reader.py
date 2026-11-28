"""Read a design's ViewCube and its project name from Fusion.

The ViewCube comes from the design's standard TOP, FRONT and RIGHT named views: each view's
camera sits on that side of the model, so ``eye - target`` points toward that face. Reading a
named view's camera does not move the user's view or modify the document.
"""

from __future__ import annotations

from typing import Protocol

from ...core.view_cube import ViewCube
from ...lib import fusionAddInUtils as futil
from ...models.types import Vector3D


class _Point(Protocol):
    @property
    def x(self) -> float: ...
    @property
    def y(self) -> float: ...
    @property
    def z(self) -> float: ...


class _Camera(Protocol):
    @property
    def eye(self) -> _Point: ...
    @property
    def target(self) -> _Point: ...


class _NamedView(Protocol):
    @property
    def camera(self) -> _Camera: ...


class _NamedViews(Protocol):
    @property
    def topNamedView(self) -> _NamedView: ...
    @property
    def frontNamedView(self) -> _NamedView: ...
    @property
    def rightNamedView(self) -> _NamedView: ...


class _ViewedDesign(Protocol):
    @property
    def namedViews(self) -> _NamedViews: ...


def view_direction(view: _NamedView) -> Vector3D:
    """From the model toward a named view's camera.

    Args:
        view: A Fusion NamedView.

    Returns:
        ``eye - target`` of its camera (not normalized).
    """
    camera = view.camera
    eye, target = camera.eye, camera.target
    return (eye.x - target.x, eye.y - target.y, eye.z - target.z)


def read_view_cube(design: _ViewedDesign) -> ViewCube | None:
    """The design's ViewCube, from its TOP, FRONT and RIGHT named views.

    Args:
        design: A Fusion Design.

    Returns:
        The ViewCube, or None (logged) when the views cannot be read or do not form a cube.
    """
    try:
        views = design.namedViews
        return ViewCube.from_views(
            top=view_direction(views.topNamedView),
            front=view_direction(views.frontNamedView),
            right=view_direction(views.rightNamedView),
        )
    except Exception as exc:  # Fusion API errors, or views that are not a cube
        futil.log(f"read_view_cube: ViewCube not read ({type(exc).__name__}: {exc})")
        return None


def design_of(entity: object) -> object | None:
    """The design a body or sketch entity belongs to.

    Args:
        entity: A BRepBody (``parentComponent``) or a sketch curve (``parentSketch``).

    Returns:
        Its Design, or None when it cannot be found.
    """
    try:
        sketch = getattr(entity, "parentSketch", None)
        component = (
            getattr(sketch, "parentComponent", None) if sketch is not None
            else getattr(entity, "parentComponent", None)
        )
        return getattr(component, "parentDesign", None)
    except Exception as exc:  # Fusion API errors on a deleted entity
        futil.log(f"design_of: no design ({type(exc).__name__}: {exc})")
        return None


def design_caption(design: object) -> str:
    """"Project / Design" for a saved design, the document name for an unsaved one.

    Args:
        design: A Fusion Design.

    Returns:
        The caption, or "" when nothing can be read.
    """
    try:
        document = getattr(design, "parentDocument", None)
        if document is None:
            return ""
        data_file = getattr(document, "dataFile", None)
        if data_file is None:
            return str(getattr(document, "name", "") or "")
        project = getattr(getattr(data_file, "parentProject", None), "name", "") or ""
        name = getattr(data_file, "name", "") or ""
        return " / ".join(part for part in (str(project), str(name)) if part)
    except Exception as exc:  # Fusion API errors (offline data file)
        futil.log(f"design_caption: not read ({type(exc).__name__}: {exc})")
        return ""
