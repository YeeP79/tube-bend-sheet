"""Tests for core.body_path — convert body face segments to bend sheet data."""

from __future__ import annotations

import math

import pytest

from core.body_path import (
    body_path_to_straights_and_bends,
    detect_path_direction,
    _get_straight_vector,
    _scale_point,
)
from core.view_cube import ViewCube
from helpers import Y_UP
from models.body_path_data import BodyFaceSegment, BodyPathResult
from models.units import UnitConfig


# ── Helpers ──


def _inches_unit() -> UnitConfig:
    """Create a UnitConfig for inches."""
    return UnitConfig(
        is_metric=False,
        unit_name="in",
        unit_symbol='"',
        cm_to_unit=1.0 / 2.54,
        default_tube_od="1.75",
        default_precision=16,
        valid_precisions=(0, 4, 8, 16, 32),
    )


def _mm_unit() -> UnitConfig:
    """Create a UnitConfig for millimetres."""
    return UnitConfig(
        is_metric=True,
        unit_name="mm",
        unit_symbol="mm",
        cm_to_unit=10.0,
        default_tube_od="44.45",
        default_precision=1,
        valid_precisions=(0, 1, 2, 5, 10),
    )


def _straight_seg(
    axis: tuple[float, float, float] = (1.0, 0.0, 0.0),
    origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    length: float = 10.0,
    start_center: tuple[float, float, float] | None = None,
    end_center: tuple[float, float, float] | None = None,
    non_circle_edges: int = 0,
) -> BodyFaceSegment:
    return BodyFaceSegment(
        face_type="straight",
        axis=axis,
        origin=origin,
        length=length,
        start_center=start_center,
        end_center=end_center,
        non_circle_edges=non_circle_edges,
    )


def _bend_seg(
    bend_angle: float = 90.0,
    clr: float = 5.0,
    torus_axis: tuple[float, float, float] = (0.0, 0.0, 1.0),
    torus_origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> BodyFaceSegment:
    return BodyFaceSegment(
        face_type="bend",
        bend_angle=bend_angle,
        clr=clr,
        torus_axis=torus_axis,
        torus_origin=torus_origin,
    )


def _make_path(
    segments: list[BodyFaceSegment],
    od_radius: float = 1.905,
    clr_values: list[float] | None = None,
    start_point: tuple[float, float, float] = (0.0, 0.0, 0.0),
    end_point: tuple[float, float, float] = (10.0, 0.0, 0.0),
    start_is_coped: bool = False,
    end_is_coped: bool = False,
) -> BodyPathResult:
    if clr_values is None:
        clr_values = [seg.clr for seg in segments if seg.face_type == "bend"]
    return BodyPathResult(
        segments=segments,
        od_radius=od_radius,
        clr_values=clr_values,
        start_point=start_point,
        end_point=end_point,
        start_is_coped=start_is_coped,
        end_is_coped=end_is_coped,
    )


# ── body_path_to_straights_and_bends ──


class TestSingleStraight:
    """Path with just one straight section (no bends)."""

    def test_single_straight_counts(self) -> None:
        path = _make_path([_straight_seg(length=25.4)])
        straights, bends, clr = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(straights) == 1
        assert len(bends) == 0
        assert clr == 0.0

    def test_single_straight_length_inches(self) -> None:
        path = _make_path([_straight_seg(length=25.4)])  # 10 inches in cm
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert abs(straights[0].length - 10.0) < 0.001

    def test_single_straight_length_mm(self) -> None:
        path = _make_path([_straight_seg(length=5.0)])  # 5 cm = 50 mm
        straights, _, _ = body_path_to_straights_and_bends(path, _mm_unit())
        assert abs(straights[0].length - 50.0) < 0.001

    def test_single_straight_numbering(self) -> None:
        path = _make_path([_straight_seg()])
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert straights[0].number == 1


class TestSingleBend:
    """Path with straight-bend-straight (simplest bend path)."""

    def test_one_bend_counts(self) -> None:
        segs = [
            _straight_seg(
                axis=(1.0, 0.0, 0.0), length=10.0,
                start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0),
            ),
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(
                axis=(0.0, 1.0, 0.0), length=10.0,
                start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0),
            ),
        ]
        path = _make_path(segs)
        straights, bends, clr = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(straights) == 2
        assert len(bends) == 1
        assert bends[0].number == 1
        assert bends[0].rotation is None  # First bend has no rotation

    def test_one_bend_angle(self) -> None:
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=45.0, clr=5.0),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
        ]
        path = _make_path(segs)
        _, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert abs(bends[0].angle - 45.0) < 0.001

    def test_arc_length_calculation(self) -> None:
        clr_cm = 5.0
        angle_deg = 90.0
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=angle_deg, clr=clr_cm),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
        ]
        path = _make_path(segs)
        units = _inches_unit()
        _, bends, _ = body_path_to_straights_and_bends(path, units)
        expected_arc_cm = clr_cm * math.radians(angle_deg)
        expected_arc_in = expected_arc_cm * units.cm_to_unit
        assert abs(bends[0].arc_length - expected_arc_in) < 0.001

    def test_clr_display_units(self) -> None:
        clr_cm = 13.97  # ~5.5 inches
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=90.0, clr=clr_cm),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
        ]
        path = _make_path(segs, clr_values=[clr_cm])
        units = _inches_unit()
        _, _, clr = body_path_to_straights_and_bends(path, units)
        assert abs(clr - 5.5) < 0.01


class TestMultiBend:
    """Multi-bend paths with rotation calculations."""

    def _make_two_bend_path(self) -> BodyPathResult:
        """Two 90-degree bends in the XY plane (same bend plane → rotation=0)."""
        segs = [
            _straight_seg(
                axis=(1.0, 0.0, 0.0), length=10.0,
                start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0),
            ),
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(
                axis=(0.0, 1.0, 0.0), length=10.0,
                start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0),
            ),
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(
                axis=(-1.0, 0.0, 0.0), length=10.0,
                start_center=(10.0, 10.0, 0.0), end_center=(0.0, 10.0, 0.0),
            ),
        ]
        return _make_path(segs, clr_values=[5.0, 5.0])

    def test_two_bends_coplanar_rotation_zero(self) -> None:
        path = self._make_two_bend_path()
        _, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(bends) == 2
        assert bends[0].rotation is None  # First bend
        assert bends[1].rotation is not None
        assert abs(bends[1].rotation) < 0.5  # Coplanar → ~0° rotation

    def test_two_bends_perpendicular_rotation_90(self) -> None:
        """Two bends in perpendicular planes → 90° rotation."""
        segs = [
            _straight_seg(
                axis=(1.0, 0.0, 0.0), length=10.0,
                start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0),
            ),
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(
                axis=(0.0, 1.0, 0.0), length=10.0,
                start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0),
            ),
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(
                axis=(0.0, 0.0, 1.0), length=10.0,
                start_center=(10.0, 10.0, 0.0), end_center=(10.0, 10.0, 10.0),
            ),
        ]
        path = _make_path(segs, clr_values=[5.0, 5.0])
        _, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(bends) == 2
        assert bends[1].rotation is not None
        assert abs(bends[1].rotation - 90.0) < 0.5

    def test_three_bends_numbering(self) -> None:
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=45.0, clr=5.0),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
            _bend_seg(bend_angle=60.0, clr=5.0),
            _straight_seg(length=10.0, start_center=(10.0, 10.0, 0.0), end_center=(0.0, 10.0, 0.0)),
            _bend_seg(bend_angle=30.0, clr=5.0),
            _straight_seg(length=10.0, start_center=(0.0, 10.0, 0.0), end_center=(0.0, 10.0, 10.0)),
        ]
        path = _make_path(segs, clr_values=[5.0, 5.0, 5.0])
        straights, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(straights) == 4
        assert len(bends) == 3
        assert [s.number for s in straights] == [1, 2, 3, 4]
        assert [b.number for b in bends] == [1, 2, 3]

    def test_straight_vectors_preserved_for_rotation(self) -> None:
        """Vectors stored in StraightSection should be in internal (cm) units."""
        segs = [
            _straight_seg(
                axis=(1.0, 0.0, 0.0), length=10.0,
                start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0),
            ),
        ]
        path = _make_path(segs)
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        # Vector should be (10, 0, 0) in cm (not converted to inches)
        assert abs(straights[0].vector[0] - 10.0) < 0.001
        assert abs(straights[0].vector[1]) < 0.001
        assert abs(straights[0].vector[2]) < 0.001


class TestEdgeCases:
    """Edge cases: empty path, no bends, starts/ends with bend."""

    def test_empty_path(self) -> None:
        path = _make_path([])
        straights, bends, clr = body_path_to_straights_and_bends(path, _inches_unit())
        assert straights == []
        assert bends == []
        assert clr == 0.0

    def test_no_clr_values(self) -> None:
        """Path with no bends should return clr=0."""
        path = _make_path([_straight_seg()], clr_values=[])
        _, _, clr = body_path_to_straights_and_bends(path, _inches_unit())
        assert clr == 0.0

    def test_starts_with_bend(self) -> None:
        """Bend at the start of the path (no incoming straight for first bend)."""
        segs = [
            _bend_seg(bend_angle=90.0, clr=5.0),
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
        ]
        path = _make_path(segs, clr_values=[5.0])
        straights, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(straights) == 1
        assert len(bends) == 1
        assert bends[0].rotation is None

    def test_ends_with_bend(self) -> None:
        """Bend at the end of the path (no outgoing straight for last bend)."""
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=90.0, clr=5.0),
        ]
        path = _make_path(segs, clr_values=[5.0])
        straights, bends, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert len(straights) == 1
        assert len(bends) == 1

    def test_single_straight_without_circle_centers_runs_start_to_end(self) -> None:
        """Both ends coped: the path's own end points (its axial extremes) give the direction.

        The cylinder axis has an arbitrary sign in Fusion, so it is not trusted for direction.
        """
        seg = _straight_seg(
            axis=(0.0, 0.0, -1.0),
            length=20.0,
            start_center=None,
            end_center=None,
        )
        path = _make_path([seg], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 0.0, 20.0))
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert straights[0].vector == pytest.approx((0.0, 0.0, 20.0))

    def test_zero_length_straight(self) -> None:
        """Zero-length straight should produce zero-length vector."""
        seg = _straight_seg(length=0.0, start_center=None, end_center=None, axis=(1.0, 0.0, 0.0))
        path = _make_path([seg])
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert abs(straights[0].length) < 0.001


class TestUnitConversion:
    """Verify unit conversion for different UnitConfigs."""

    def test_cm_to_inches(self) -> None:
        length_cm = 2.54  # 1 inch
        path = _make_path([_straight_seg(length=length_cm)])
        straights, _, _ = body_path_to_straights_and_bends(path, _inches_unit())
        assert abs(straights[0].length - 1.0) < 0.0001

    def test_cm_to_mm(self) -> None:
        length_cm = 1.0  # 10 mm
        path = _make_path([_straight_seg(length=length_cm)])
        straights, _, _ = body_path_to_straights_and_bends(path, _mm_unit())
        assert abs(straights[0].length - 10.0) < 0.0001

    def test_clr_conversion(self) -> None:
        """CLR should be converted to display units."""
        clr_cm = 2.54  # 1 inch
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=90.0, clr=clr_cm),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
        ]
        path = _make_path(segs, clr_values=[clr_cm])
        _, _, clr = body_path_to_straights_and_bends(path, _inches_unit())
        assert abs(clr - 1.0) < 0.0001

    def test_arc_length_conversion(self) -> None:
        """Arc length should be in display units."""
        clr_cm = 2.54  # 1 inch
        angle = 180.0
        segs = [
            _straight_seg(length=10.0, start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
            _bend_seg(bend_angle=angle, clr=clr_cm),
            _straight_seg(length=10.0, start_center=(10.0, 0.0, 0.0), end_center=(10.0, 10.0, 0.0)),
        ]
        path = _make_path(segs, clr_values=[clr_cm])
        units = _inches_unit()
        _, bends, _ = body_path_to_straights_and_bends(path, units)
        expected = math.pi * clr_cm * units.cm_to_unit  # pi * 1 inch
        assert abs(bends[0].arc_length - expected) < 0.001


# ── detect_path_direction ──


class TestDetectPathDirection:
    """Direction detection from path endpoints."""

    def test_positive_x(self) -> None:
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(100.0, 1.0, 0.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        assert axis == "X"
        assert current == "Right"
        assert opposite == "Left"

    def test_negative_x(self) -> None:
        path = _make_path([], start_point=(100.0, 0.0, 0.0), end_point=(0.0, 0.0, 0.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        assert axis == "X"
        assert current == "Left"
        assert opposite == "Right"

    def test_positive_y(self) -> None:
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 100.0, 0.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        assert axis == "Y"
        assert current == "Top"
        assert opposite == "Bottom"

    def test_negative_z(self) -> None:
        """Y up: the FRONT view looks from +Z, so -Z is Back."""
        path = _make_path([], start_point=(0.0, 0.0, 100.0), end_point=(0.0, 0.0, 0.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        assert axis == "Z"
        assert current == "Back"
        assert opposite == "Front"

    def test_positive_z(self) -> None:
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 0.0, 100.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        assert axis == "Z"
        assert current == "Front"
        assert opposite == "Back"

    def test_z_up_cube(self) -> None:
        """Z up: +Z is Top and +Y is Back (the FRONT view looks from -Y)."""
        z_up = ViewCube.from_views(top=(0.0, 0.0, 1.0), front=(0.0, -1.0, 0.0), right=(1.0, 0.0, 0.0))
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 0.0, 100.0))
        assert detect_path_direction(path, z_up)[1:] == ("Top", "Bottom")
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 100.0, 0.0))
        assert detect_path_direction(path, z_up)[1:] == ("Back", "Front")

    def test_no_cube_uses_axis_names(self) -> None:
        path = _make_path([], start_point=(100.0, 0.0, 0.0), end_point=(0.0, 0.0, 0.0))
        assert detect_path_direction(path, None) == ("X", "-X", "+X")

    def test_diagonal_path_picks_dominant_axis(self) -> None:
        """When displacement has components in multiple axes, largest wins."""
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(5.0, 10.0, 3.0))
        axis, _, _ = detect_path_direction(path, Y_UP)
        assert axis == "Y"

    def test_zero_displacement(self) -> None:
        """When start == end, should still return valid axis (Z by default)."""
        path = _make_path([], start_point=(0.0, 0.0, 0.0), end_point=(0.0, 0.0, 0.0))
        axis, current, opposite = detect_path_direction(path, Y_UP)
        # All zero → max picks first tie, which goes to Z
        assert axis in ("X", "Y", "Z")


# ── _get_straight_vector (private helper) ──


class TestGetStraightVector:
    """Tests for the private vector computation helper."""

    def test_circle_centers_preferred(self) -> None:
        seg = _straight_seg(
            start_center=(0.0, 0.0, 0.0),
            end_center=(5.0, 3.0, 0.0),
            axis=(1.0, 0.0, 0.0),  # Different from center-based direction
            length=10.0,
        )
        vec = _get_straight_vector(seg)
        assert abs(vec[0] - 5.0) < 0.001
        assert abs(vec[1] - 3.0) < 0.001

    def test_axis_fallback(self) -> None:
        seg = _straight_seg(
            start_center=None,
            end_center=None,
            axis=(0.0, 1.0, 0.0),
            length=7.5,
        )
        vec = _get_straight_vector(seg)
        assert abs(vec[1] - 7.5) < 0.001

    def test_no_data_returns_zero(self) -> None:
        seg = BodyFaceSegment(face_type="straight")
        vec = _get_straight_vector(seg)
        assert vec == (0.0, 0.0, 0.0)


# ── _scale_point ──


class TestScalePoint:
    def test_scale_by_factor(self) -> None:
        assert _scale_point((1.0, 2.0, 3.0), 2.54) == (2.54, 5.08, 7.62)

    def test_scale_by_zero(self) -> None:
        assert _scale_point((5.0, 10.0, 15.0), 0.0) == (0.0, 0.0, 0.0)


# ── _find_next_straight_vector ──


class TestStraightOrientation:
    """Straights point along the path whatever order their circle centers were found in.

    Live finding (v31 trapezoid): the top straight's centers came back end-first, so its
    vector pointed backwards and the cope REF landed on the inside of the bend.
    """

    @staticmethod
    def _trapezoid(reverse_top: bool) -> BodyPathResult:
        # legs at 60 deg in the XY plane, coped ends (one circle center each)
        top = ((0.0, 10.0, 0.0), (20.0, 10.0, 0.0))
        if reverse_top:
            top = (top[1], top[0])
        h = 10.0 / math.tan(math.radians(60.0))
        return _make_path(
            [
                _straight_seg(axis=(-0.5, -0.866, 0.0), length=11.547,
                              end_center=(0.0, 10.0, 0.0), non_circle_edges=2),
                _bend_seg(bend_angle=60.0, clr=5.0),
                _straight_seg(axis=(1.0, 0.0, 0.0), length=20.0, start_center=top[0], end_center=top[1]),
                _bend_seg(bend_angle=60.0, clr=5.0),
                _straight_seg(axis=(0.5, 0.866, 0.0), length=11.547, start_center=(20.0, 10.0, 0.0),
                              non_circle_edges=2),
            ],
            start_point=(-h, 0.0, 0.0), end_point=(20.0 + h, 0.0, 0.0),
            start_is_coped=True, end_is_coped=True,
        )

    @pytest.mark.parametrize("reverse_top", [False, True])
    def test_vectors_follow_the_path(self, reverse_top: bool) -> None:
        straights, _, _ = body_path_to_straights_and_bends(self._trapezoid(reverse_top), _inches_unit())
        assert straights[0].vector[1] > 0  # up the first leg
        assert straights[1].vector[0] > 0  # along the top toward the end
        assert straights[2].vector[1] < 0  # down the last leg
        assert straights[1].start == pytest.approx(_scale_point((0.0, 10.0, 0.0), 1 / 2.54))

    @pytest.mark.parametrize("reverse_top", [False, True])
    def test_cope_reference_is_the_back_of_the_bend(self, reverse_top: bool) -> None:
        from core.cope_path import compute_end_reference

        straights, bends, _ = body_path_to_straights_and_bends(self._trapezoid(reverse_top), _inches_unit())
        end = compute_end_reference(straights, bends, "end")
        start = compute_end_reference(straights, bends, "start")
        assert end.extrados_direction is not None and start.extrados_direction is not None
        # the outside of each top corner points up (+Y) and outward
        assert end.extrados_direction[1] > 0 and end.extrados_direction[0] > 0
        assert start.extrados_direction[1] > 0 and start.extrados_direction[0] < 0

    def test_rotation_does_not_depend_on_center_order(self) -> None:
        def path(flip: bool) -> BodyPathResult:
            b = ((10.0, 0.0, 0.0), (10.0, 10.0, 0.0))
            c = ((10.0, 10.0, 0.0), (10.0, 10.0, 10.0))
            return _make_path([
                _straight_seg(start_center=(0.0, 0.0, 0.0), end_center=(10.0, 0.0, 0.0)),
                _bend_seg(),
                _straight_seg(start_center=b[1] if flip else b[0], end_center=b[0] if flip else b[1]),
                _bend_seg(),
                _straight_seg(start_center=c[1] if flip else c[0], end_center=c[0] if flip else c[1]),
            ], end_point=(10.0, 10.0, 10.0))

        _, plain, _ = body_path_to_straights_and_bends(path(False), _inches_unit())
        _, flipped, _ = body_path_to_straights_and_bends(path(True), _inches_unit())
        assert plain[1].rotation == pytest.approx(90.0)
        assert flipped[1].rotation == pytest.approx(plain[1].rotation)

    def test_unknown_ends_fall_back_to_the_axis(self) -> None:
        seg = _straight_seg(axis=(0.0, 1.0, 0.0), length=4.0)
        middle = _make_path([_straight_seg(start_center=(0.0, 0.0, 0.0), end_center=(1.0, 0.0, 0.0)),
                             _bend_seg(), seg, _bend_seg(),
                             _straight_seg(start_center=(2.0, 0.0, 0.0), end_center=(3.0, 0.0, 0.0))])
        straights, _, _ = body_path_to_straights_and_bends(middle, _inches_unit())
        assert straights[1].vector == pytest.approx((0.0, 4.0, 0.0))


class TestAxisExtremes:
    """axis_extremes: a coped straight's true extent from points on its boundary."""

    def test_slanted_tube_extent_is_its_length(self):
        from core.body_path import axis_extremes

        a = (0.5, -0.6723, -0.5459)
        n = math.sqrt(sum(x * x for x in a))
        axis = (a[0] / n, a[1] / n, a[2] / n)
        # points on a 1.75" tube's surface, 0 to 9.518 along the axis (the v31 leg)
        side = _perpendicular(axis)
        points = [
            tuple(t * axis[i] + 0.875 * side[i] for i in range(3)) for t in (0.0, 4.0, 9.518)
        ] + [tuple(t * axis[i] - 0.875 * side[i] for i in range(3)) for t in (0.0, 7.124)]
        low, high = axis_extremes(points, (0.0, 0.0, 0.0), axis)
        assert math.dist(low, high) == pytest.approx(9.518, abs=1e-9)
        assert low == pytest.approx((0.0, 0.0, 0.0), abs=1e-12)
        assert high == pytest.approx(tuple(9.518 * c for c in axis), abs=1e-9)

    def test_no_points(self):
        from core.body_path import axis_extremes

        assert axis_extremes([], (0.0, 0.0, 0.0), (1.0, 0.0, 0.0)) is None


def _perpendicular(axis: tuple[float, float, float]) -> tuple[float, float, float]:
    c = (axis[1] * 0 - axis[2] * 1, axis[2] * 0 - axis[0] * 0, axis[0] * 1 - axis[1] * 0)  # axis x Y
    n = math.sqrt(sum(x * x for x in c))
    return (c[0] / n, c[1] / n, c[2] / n)
