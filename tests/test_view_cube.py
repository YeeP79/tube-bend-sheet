"""Tests for core.view_cube and the Fusion reader commands/shared/view_cube_reader."""
from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from core.view_cube import (
    END_LETTERS,
    ViewCube,
    axis_direction_names,
    axis_name,
    end_label,
    end_letter,
    end_side,
    orientation_note,
)
from helpers import Y_UP
from TubeFabrication.commands.shared.view_cube_reader import (
    design_caption,
    design_of,
    read_view_cube,
    view_direction,
)

Z_UP = ViewCube.from_views(top=(0.0, 0.0, 1.0), front=(0.0, -1.0, 0.0), right=(1.0, 0.0, 0.0))
"""Fusion's Z-up ViewCube: Top +Z, Front looks from -Y, Right +X."""


class TestFromViews:
    def test_normalizes_the_directions(self) -> None:
        cube = ViewCube.from_views(top=(0.0, 25.0, 0.0), front=(0.0, 0.0, 3.0), right=(7.0, 0.0, 0.0))
        assert cube == Y_UP

    @pytest.mark.parametrize("zero", ["top", "front", "right"])
    def test_zero_direction_is_refused(self, zero: str) -> None:
        views = {"top": (0.0, 1.0, 0.0), "front": (0.0, 0.0, 1.0), "right": (1.0, 0.0, 0.0)}
        views[zero] = (0.0, 0.0, 0.0)
        with pytest.raises(ValueError, match=f"{zero} direction is zero"):
            ViewCube.from_views(**views)

    def test_skewed_views_are_refused(self) -> None:
        with pytest.raises(ValueError, match="top and front are not perpendicular"):
            ViewCube.from_views(top=(0.0, 1.0, 0.0), front=(0.0, 0.1, 1.0), right=(1.0, 0.0, 0.0))

    def test_mirrored_cube_is_refused(self) -> None:
        """Right = -(Top x Front) would swap Left and Right on every label."""
        with pytest.raises(ValueError, match="mirrored"):
            ViewCube.from_views(top=(0.0, 1.0, 0.0), front=(0.0, 0.0, 1.0), right=(-1.0, 0.0, 0.0))

    def test_a_rotated_cube_is_accepted(self) -> None:
        s = math.sqrt(0.5)
        cube = ViewCube.from_views(top=(0.0, 0.0, 1.0), front=(s, -s, 0.0), right=(s, s, 0.0))
        assert cube.face_toward((1.0, 1.0, 0.0)) == "Right"
        assert cube.face_toward((-1.0, 1.0, 0.0)) == "Back"


class TestFaces:
    def test_six_opposite_pairs(self) -> None:
        faces = dict(Y_UP.faces())
        assert faces["Top"] == (0.0, 1.0, 0.0) and faces["Bottom"] == (-0.0, -1.0, -0.0)
        assert faces["Front"] == (0.0, 0.0, 1.0) and faces["Back"] == (-0.0, -0.0, -1.0)
        assert faces["Right"] == (1.0, 0.0, 0.0) and faces["Left"] == (-1.0, -0.0, -0.0)

    @pytest.mark.parametrize(("direction", "y_up", "z_up"), [
        ((1.0, 0.0, 0.0), "Right", "Right"),
        ((-1.0, 0.0, 0.0), "Left", "Left"),
        ((0.0, 1.0, 0.0), "Top", "Back"),
        ((0.0, -1.0, 0.0), "Bottom", "Front"),
        ((0.0, 0.0, 1.0), "Front", "Top"),
        ((0.0, 0.0, -1.0), "Back", "Bottom"),
    ])
    def test_face_toward_each_axis(self, direction: tuple[float, float, float], y_up: str, z_up: str) -> None:
        assert Y_UP.face_toward(direction) == y_up
        assert Z_UP.face_toward(direction) == z_up

    def test_zero_direction_has_no_face(self) -> None:
        assert Y_UP.face_toward((0.0, 0.0, 0.0)) is None
        assert Y_UP.side_of((0.0, 0.0, 0.0)) is None

    def test_tiny_but_real_direction_still_has_a_face(self) -> None:
        assert Y_UP.face_toward((1e-6, 0.0, 0.0)) == "Right"


class TestSideOf:
    def test_mostly_one_face(self) -> None:
        assert Y_UP.side_of((10.0, 1.0, 0.0)) == "Right"

    def test_just_under_the_second_face_ratio(self) -> None:
        assert Y_UP.side_of((1.0, 0.49, 0.0)) == "Right"

    def test_at_the_second_face_ratio(self) -> None:
        assert Y_UP.side_of((1.0, 0.5, 0.0)) == "Top Right"

    def test_word_order_is_vertical_then_depth_then_lateral(self) -> None:
        assert Y_UP.side_of((0.0, -1.0, 1.0)) == "Bottom Front"
        assert Y_UP.side_of((-1.0, 0.0, -1.0)) == "Back Left"
        assert Z_UP.side_of((1.0, 0.0, 1.0)) == "Top Right"

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_non_finite_direction_has_no_side(self, bad: float) -> None:
        assert Y_UP.side_of((bad, 0.0, 0.0)) is None
        assert Y_UP.face_toward((1.0, bad, 0.0)) is None
        assert axis_name((0.0, 0.0, bad)) is None
        assert end_side((bad, 0.0, 0.0), (0.0, 0.0, 0.0), None) is None


class TestAxisNames:
    @pytest.mark.parametrize(("direction", "name"), [
        ((5.0, 1.0, -2.0), "+X"), ((0.0, -3.0, 1.0), "-Y"), ((0.1, 0.2, -0.3), "-Z"),
    ])
    def test_axis_name(self, direction: tuple[float, float, float], name: str) -> None:
        assert axis_name(direction) == name

    def test_axis_name_of_zero(self) -> None:
        assert axis_name((0.0, 0.0, 0.0)) is None

    def test_axis_direction_names_with_and_without_a_cube(self) -> None:
        assert axis_direction_names(0, Y_UP) == ("Left", "Right")
        assert axis_direction_names(1, Y_UP) == ("Bottom", "Top")
        assert axis_direction_names(2, Y_UP) == ("Back", "Front")
        assert axis_direction_names(1, Z_UP) == ("Front", "Back")
        assert axis_direction_names(2, None) == ("-Z", "+Z")

    @pytest.mark.parametrize("bad", [-1, 3])
    def test_bad_axis_index(self, bad: int) -> None:
        with pytest.raises(ValueError, match="axis index"):
            axis_direction_names(bad, Y_UP)


class TestEnds:
    def test_end_side_is_seen_from_the_other_end(self) -> None:
        a, b = (-10.0, 0.0, 0.0), (10.0, 0.0, 0.0)
        assert end_side(a, b, Y_UP) == "Left"
        assert end_side(b, a, Y_UP) == "Right"

    def test_end_side_without_a_cube_is_the_model_axis(self) -> None:
        assert end_side((0.0, 0.0, 5.0), (0.0, 0.0, -5.0), None) == "+Z"

    def test_coincident_ends_have_no_side(self) -> None:
        assert end_side((1.0, 2.0, 3.0), (1.0, 2.0, 3.0), Y_UP) is None
        assert end_side((1.0, 2.0, 3.0), (1.0, 2.0, 3.0), None) is None

    def test_trapezoid_ends_only_differ_in_x(self) -> None:
        """v31: both feet sit on the axle at the same height and fore-aft."""
        passenger, driver = (34.1, 2.2, -1.0), (-34.1, 2.2, -1.0)
        assert end_side(passenger, driver, Z_UP) == "Right"
        assert end_side(driver, passenger, Z_UP) == "Left"

    def test_letters(self) -> None:
        assert END_LETTERS == {"start": "A", "end": "B"}
        assert (end_letter("start", False), end_letter("end", False)) == ("A", "B")
        assert (end_letter("start", True), end_letter("end", True)) == ("B", "A")

    def test_labels(self) -> None:
        assert end_label("A", "Right") == "End A — Right end"
        assert end_label("B", "Top Front") == "End B — Top Front end"
        assert end_label("A", None) == "End A"
        assert end_label("B", "") == "End B"

    def test_orientation_note(self) -> None:
        assert orientation_note(Y_UP, "Buggy / Axle") == (
            "End A is the bend sheet's START end: write A on it before bending. "
            "Sides are from the ViewCube of Buggy / Axle."
        )
        assert orientation_note(None, "").endswith(
            "Sides are model axes (the ViewCube could not be read)."
        )


def _view(eye: tuple[float, float, float], target: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> SimpleNamespace:
    point = lambda p: SimpleNamespace(x=p[0], y=p[1], z=p[2])  # noqa: E731
    return SimpleNamespace(camera=SimpleNamespace(eye=point(eye), target=point(target)))


def _design(top: SimpleNamespace, front: SimpleNamespace, right: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(namedViews=SimpleNamespace(
        topNamedView=top, frontNamedView=front, rightNamedView=right,
    ))


class TestReader:
    def test_view_direction_is_eye_minus_target(self) -> None:
        assert view_direction(_view((5.0, 7.0, 9.0), (1.0, 2.0, 3.0))) == (4.0, 5.0, 6.0)

    def test_reads_the_live_y_up_views(self) -> None:
        """Values read live from a Y-up design's TOP/FRONT/RIGHT named views."""
        design = _design(_view((0.0, 1.0, 0.0)), _view((0.0, 0.0, 1.0)), _view((1.0, 0.0, 0.0)))
        assert read_view_cube(design) == Y_UP  # type: ignore[arg-type]  # a fake design

    def test_target_off_the_origin(self) -> None:
        t = (3.0, 4.0, 5.0)
        design = _design(_view((3.0, 4.0, 9.0), t), _view((3.0, 0.0, 5.0), t), _view((9.0, 4.0, 5.0), t))
        assert read_view_cube(design) == Z_UP  # type: ignore[arg-type]  # a fake design

    def test_views_that_are_not_a_cube_give_none(self) -> None:
        same = _view((0.0, 1.0, 0.0))
        assert read_view_cube(_design(same, same, same)) is None  # type: ignore[arg-type]  # a fake design

    def test_missing_named_views_give_none(self) -> None:
        assert read_view_cube(SimpleNamespace()) is None  # type: ignore[arg-type]  # a fake design

    def test_design_of_a_body_and_a_sketch_curve(self) -> None:
        design = object()
        component = SimpleNamespace(parentDesign=design)
        assert design_of(SimpleNamespace(parentComponent=component)) is design
        sketch = SimpleNamespace(parentComponent=component)
        assert design_of(SimpleNamespace(parentSketch=sketch)) is design
        assert design_of(None) is None
        assert design_of(SimpleNamespace()) is None

    def test_design_caption(self) -> None:
        saved = SimpleNamespace(parentDocument=SimpleNamespace(
            name="Ram Mounts v2",
            dataFile=SimpleNamespace(name="Ram Mounts", parentProject=SimpleNamespace(name="Buggy")),
        ))
        assert design_caption(saved) == "Buggy / Ram Mounts"
        unsaved = SimpleNamespace(parentDocument=SimpleNamespace(name="Untitled", dataFile=None))
        assert design_caption(unsaved) == "Untitled"
        assert design_caption(SimpleNamespace(parentDocument=None)) == ""
        assert design_caption(SimpleNamespace()) == ""

    def test_design_caption_survives_an_api_error(self) -> None:
        class Broken:
            @property
            def parentDocument(self) -> object:
                raise RuntimeError("offline")
        assert design_caption(Broken()) == ""
