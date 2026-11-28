"""Tests for the selection tools (tubefab_bend_sheet_from_selection, tubefab_cope_from_selection)
and the command helpers they share with the add-in (selection_sheet, fabrication, body_selection).

Fusion is faked: the fake adsk (tests/fake_adsk.py) for the add-in's isinstance/cast checks, the
contract's FakeApp for the application and selection, sketch entities with world geometry, and a
stand-in body analysis built from an extracted path by the add-in's own analysis_from_path.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import adsk.fusion
import pytest
from bsw_contract.fusion import DESIGN_TYPE
from bsw_contract.testing import FakeApp, StubContext

from TubeFabrication.bsw_tools.bend_sheet_selection_tool import make_bend_sheet_selection_tool
from TubeFabrication.bsw_tools.bend_sheet_tool import make_bend_sheet_tool
from TubeFabrication.bsw_tools.cope_selection_tool import make_cope_selection_tool
from TubeFabrication.bsw_tools.cope_tool import make_cope_tool
from TubeFabrication.bsw_tools.selection import FusionAccess, analyze_tube_body, tooling_warnings
from TubeFabrication.bsw_tools.tooling import Tooling
from TubeFabrication.commands.createBendSheet.bend_sheet_generator import BendSheetGenerator
from TubeFabrication.commands.createBendSheet.selection_sheet import (
    generate_sketch_sheet,
    travel_labels,
)
from TubeFabrication.commands.createBendSheet.selection_validator import (
    SelectionResult,
    SelectionValidator,
)
from TubeFabrication.commands.shared.body_selection import body_from_entity
from TubeFabrication.commands.tubeFabrication.body_analyzer import analysis_from_path
from TubeFabrication.core.cope_template import cope_depth, printed_profile
from TubeFabrication.core.view_cube import ViewCube
from TubeFabrication.tests.helpers import Y_UP
from TubeFabrication.models.body_path_data import BodyFaceSegment, BodyPathResult
from TubeFabrication.models.cope_data import ReceivingTube
from TubeFabrication.models.units import UnitConfig

CM = 2.54
INCHES = UnitConfig.from_unit_name('in')

# Moon Patrol trapezoid tube v31, as in test_bsw_bend_sheet: legs from the long point to the
# bend, top tangent to tangent, two 60 degree bends on a 5.5" CLR, 1.75" tube.
V31_LEG = 9.5021
V31_TOP = 23.2056
V31_CLR = 5.5
V31_OD = 1.75
DIE_175 = {
    'id': 'd175', 'name': '1.75 x 5.5', 'tube_od': 4.445, 'clr': 13.97,
    'offset': 1.80086, 'min_tail': 16.51, 'notes': '',
}
JD2 = {'id': 'jd2', 'name': 'JD2 Model 3', 'min_grip': 9.525, 'dies': [DIE_175], 'notes': ''}
V31_OPTIONS = {'die_id': 'd175', 'start_allowance': 0.5, 'end_allowance': 0.5}


# -- A fake Fusion: geometry --------------------------------------------------------------


def point(xyz: tuple[float, float, float]) -> SimpleNamespace:
    """A sketch point at xyz inches (Fusion works in cm)."""
    x, y, z = (value * CM for value in xyz)
    return SimpleNamespace(worldGeometry=SimpleNamespace(x=x, y=y, z=z))


SKETCH = SimpleNamespace(parentComponent=SimpleNamespace(name='Trapezoid'))


class Line(adsk.fusion.SketchLine):  # type: ignore[misc, name-defined]  # the fake adsk
    def __init__(self, start: tuple[float, float, float], end: tuple[float, float, float]):
        self.startSketchPoint = point(start)
        self.endSketchPoint = point(end)
        self.parentSketch = SKETCH
        self.entityToken = f'line-{start}'


class Arc(adsk.fusion.SketchArc):  # type: ignore[misc, name-defined]  # the fake adsk
    def __init__(
        self, center: tuple[float, float, float], start: tuple[float, float, float],
        end: tuple[float, float, float], radius: float,
    ):
        self.centerSketchPoint = point(center)
        self.startSketchPoint = point(start)
        self.endSketchPoint = point(end)
        self.radius = radius * CM
        self.parentSketch = SKETCH
        self.entityToken = f'arc-{center}'


class Body(adsk.fusion.BRepBody):  # type: ignore[misc, name-defined]  # the fake adsk
    def __init__(self, name: str, token: str):
        self.name = name
        self.entityToken = token
        self.objectType = 'adsk::fusion::BRepBody'


class Face(adsk.fusion.BRepFace):  # type: ignore[misc, name-defined]  # the fake adsk
    def __init__(self, body: Body):
        self.body = body
        self.entityToken = f'face-of-{body.entityToken}'


class Occurrence(adsk.fusion.Occurrence):  # type: ignore[misc, name-defined]  # the fake adsk
    def __init__(self, bodies: list[Body]):
        self.bRepBodies = SimpleNamespace(count=len(bodies), item=bodies.__getitem__)
        self.entityToken = 'occ'


def add(a: tuple[float, ...], b: tuple[float, ...], k: float = 1.0) -> tuple[float, float, float]:
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def right(u: tuple[float, float, float]) -> tuple[float, float, float]:
    """The in-plane normal to the right of travel (a clockwise bend turns toward it)."""
    return (u[1], -u[0], 0.0)


@dataclass
class Trapezoid:
    """The v31 path in inches: tangent points, arc centers and directions."""

    points: list[tuple[float, float, float]] = field(default_factory=list)
    centers: list[tuple[float, float, float]] = field(default_factory=list)
    directions: list[tuple[float, float, float]] = field(default_factory=list)


def trapezoid(leg: float = V31_LEG) -> Trapezoid:
    half = math.radians(60)
    u0 = (math.cos(half), math.sin(half), 0.0)
    u1 = (1.0, 0.0, 0.0)
    u2 = (math.cos(half), -math.sin(half), 0.0)
    p0 = (0.0, 0.0, 0.0)
    t1 = add(p0, u0, leg)
    c1 = add(t1, right(u0), V31_CLR)
    t2 = add(c1, right(u1), -V31_CLR)
    t3 = add(t2, u1, V31_TOP)
    c2 = add(t3, right(u1), V31_CLR)
    t4 = add(c2, right(u2), -V31_CLR)
    p5 = add(t4, u2, leg)
    return Trapezoid([p0, t1, t2, t3, t4, p5], [c1, c2], [u0, u1, u2])


def v31_sketch() -> list[object]:
    """The v31 path as sketch entities, in a scrambled selection order (arcs CCW, as Fusion)."""
    t = trapezoid()
    p = t.points
    lines = [Line(p[0], p[1]), Line(p[2], p[3]), Line(p[4], p[5])]
    arcs = [Arc(t.centers[0], p[2], p[1], V31_CLR), Arc(t.centers[1], p[4], p[3], V31_CLR)]
    return [lines[1], arcs[1], lines[0], lines[2], arcs[0]]


def v31_path(leg: float = V31_LEG) -> BodyPathResult:
    """The v31 tube as the body extractor reports it (cm)."""
    t = trapezoid(leg)
    p = [tuple(c * CM for c in xyz) for xyz in t.points]
    lengths = [leg, V31_TOP, leg]
    segments: list[BodyFaceSegment] = []
    for index, direction in enumerate(t.directions):
        segments.append(BodyFaceSegment(
            face_type='straight', axis=direction, origin=p[2 * index],
            length=lengths[index] * CM, start_center=p[2 * index], end_center=p[2 * index + 1],
        ))
        if index < len(t.centers):
            segments.append(BodyFaceSegment(
                face_type='bend', bend_angle=60.0, clr=V31_CLR * CM, torus_axis=(0.0, 0.0, 1.0),
                torus_origin=tuple(c * CM for c in t.centers[index]),
            ))
    return BodyPathResult(
        segments=segments, od_radius=V31_OD / 2 * CM, id_radius=(V31_OD / 2 - 0.12) * CM,
        clr_values=[V31_CLR * CM] * 2, start_point=p[0], end_point=p[-1],
    )


def straight_path(length: float, od: float = V31_OD) -> BodyPathResult:
    """A straight tube along +X from the origin (inches in, cm out)."""
    end = (length * CM, 0.0, 0.0)
    return BodyPathResult(
        segments=[BodyFaceSegment(
            face_type='straight', axis=(1.0, 0.0, 0.0), origin=(0.0, 0.0, 0.0),
            length=length * CM, start_center=(0.0, 0.0, 0.0), end_center=end,
        )],
        od_radius=od / 2 * CM, start_point=(0.0, 0.0, 0.0), end_point=end,
    )


# -- A fake Fusion: the application and the analysis ----------------------------------------


@dataclass(eq=False)
class FakeDesign:
    entities: list[Any] = field(default_factory=list)
    objectType: str = DESIGN_TYPE  # noqa: N815 - Fusion's name

    def findEntityByToken(self, token: str) -> list[object]:  # noqa: N802 - Fusion's name
        return [e for e in self.entities if getattr(e, 'entityToken', None) == token]


@dataclass
class World:
    """One fake Fusion session: what is in the design, what is selected, how bodies analyse."""

    entities: list[Any] = field(default_factory=list)
    paths: dict[str, BodyPathResult] = field(default_factory=dict)
    receivers: dict[str, tuple[list[Any], list[Any]]] = field(default_factory=dict)
    analyzed: list[tuple[str, str, bool]] = field(default_factory=list)
    view_cube: ViewCube | None = None
    design_caption: str = ''
    app: FakeApp = field(init=False)

    def __post_init__(self) -> None:
        self.app = FakeApp(FakeDesign(self.entities))

    def select(self, *entities: object) -> None:
        for entity in entities:
            self.app.userInterface.activeSelections.add(entity)

    def analyze(self, body: Any, units: UnitConfig, design: object | None) -> Any:
        self.analyzed.append((body.name, units.unit_name, design is not None))
        path = self.paths.get(body.entityToken)
        if path is None:
            return None
        start, end = self.receivers.get(body.entityToken, ([], [])) if design else ([], [])
        return analysis_from_path(
            path, units, body.name, None, start, end,
            view_cube=self.view_cube, design_caption=self.design_caption,
        )

    def access(self) -> FusionAccess:
        return FusionAccess(app=lambda: self.app, analyze=self.analyze)  # type: ignore[arg-type, return-value]  # fakes


def receiver(name: str, axis: tuple[float, float, float], od: float,
             origin_in: tuple[float, float, float]) -> tuple[Any, ...]:
    """A receiving tube as the extractor reports it: (body, axis, OD radius cm, origin cm)."""
    return (Body(name, f'tok-{name}'), axis, od / 2 * CM, tuple(c * CM for c in origin_in))


@pytest.fixture
def profiles(tmp_path: Path) -> Path:
    path = tmp_path / 'benders.json'
    path.write_text(json.dumps({'version': '1.0', 'benders': [JD2]}), encoding='utf-8')
    return path


@pytest.fixture
def ctx(tmp_path: Path) -> StubContext:
    return StubContext(files_dir=tmp_path / 'files')


def data_sheet(profiles: Path, ctx: StubContext, **overrides: Any) -> Any:
    args = {
        'straights': [V31_LEG, V31_TOP, V31_LEG],
        'bends': [{'angle': 60}, {'angle': 60, 'rotation': 0}], **V31_OPTIONS, **overrides,
    }
    return make_bend_sheet_tool(profiles).handler(args, ctx)


def numbers(summary: Any) -> Any:
    """What must match between the data tool and a selection tool."""
    return {
        key: summary[key]
        for key in ('cut_length', 'centerline', 'start_offset', 'end_offset', 'marks', 'tooling')
    }


# -- tubefab_bend_sheet_from_selection: a sketch path ---------------------------------------


class TestSketchPath:
    def test_selected_sketch_matches_the_data_tool(self, profiles: Path, ctx: StubContext):
        world = World()
        world.select(*v31_sketch())
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        result: Any = tool.handler(dict(V31_OPTIONS), ctx)
        assert numbers(result) == numbers(data_sheet(profiles, ctx))
        assert result['cut_length']['display'] == '54 3/4"'
        assert [m['from_start']['display'] for m in result['marks']] == ['9 5/16"', '38 1/4"']
        assert result['source'] == {'kind': 'sketch_path', 'component': 'Trapezoid',
                                    'lines': 3, 'arcs': 2}
        assert result['cope_ends'] == []
        assert result['warnings'] == []
        assert world.analyzed == []

    def test_sketch_by_tokens_leaves_the_selection_alone(self, profiles: Path, ctx: StubContext):
        sketch = v31_sketch()
        world = World(entities=sketch)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        tokens = [e.entityToken for e in sketch]  # type: ignore[attr-defined]  # fakes
        result: Any = tool.handler({**V31_OPTIONS, 'tokens': tokens}, ctx)
        assert result['cut_length']['display'] == '54 3/4"'
        assert world.app.userInterface.activeSelections.count == 0

    def test_reverse_swaps_the_travel_labels(self, profiles: Path, ctx: StubContext):
        world = World()
        world.select(*v31_sketch())
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        forward: Any = tool.handler(dict(V31_OPTIONS), ctx)
        backward: Any = tool.handler({**V31_OPTIONS, 'reverse': True}, ctx)
        a, b = forward['travel_direction'].split(' to ')
        assert backward['travel_direction'] == f'{b} to {a}'
        assert backward['cut_length'] == forward['cut_length']  # symmetric tube

    def test_a_broken_path_names_the_problem(self, profiles: Path, ctx: StubContext):
        world = World()
        sketch = v31_sketch()
        world.select(*[e for e in sketch if isinstance(e, Line)])
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        with pytest.raises(ValueError, match='neither a tube body nor a sketch path'):
            tool.handler(dict(V31_OPTIONS), ctx)

    def test_a_die_that_does_not_match_the_model_is_flagged(
        self, profiles: Path, ctx: StubContext
    ):
        world = World()
        world.select(*v31_sketch())
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        die = {'tube_od': 1.75, 'clr': 4.5, 'offset': 0.709, 'min_grip': 3.75}
        result: Any = tool.handler({'die': die, 'start_allowance': 0.5, 'end_allowance': 0.5}, ctx)
        assert "does not match the model's bends" in result['warnings'][0]

    def test_html_file(self, profiles: Path, ctx: StubContext):
        world = World()
        world.select(*v31_sketch())
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        result: Any = tool.handler({**V31_OPTIONS, 'html_file': 'v31-sketch.html'}, ctx)
        path = Path(result['html_file'])
        assert path == ctx.files_dir / 'v31-sketch.html'
        assert '54 3/4' in path.read_text(encoding='utf-8')


# -- tubefab_bend_sheet_from_selection: a body ----------------------------------------------


class TestBody:
    def world(self, *, select: bool = True) -> tuple[World, Body]:
        body = Body('Trapezoid tube', 'tok-trap')
        world = World(entities=[body], paths={'tok-trap': v31_path()})
        if select:
            world.select(body)
        return world, body

    def test_selected_body_matches_the_data_tool(self, profiles: Path, ctx: StubContext):
        world, _ = self.world()
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        result: Any = tool.handler(dict(V31_OPTIONS), ctx)
        assert numbers(result) == numbers(data_sheet(profiles, ctx))
        assert result['source'] == {
            'kind': 'body', 'token': 'tok-trap', 'type': 'adsk::fusion::BRepBody',
            'name': 'Trapezoid tube', 'tube_od': 1.75, 'wall': 0.12, 'clr': 5.5,
            'design': '', 'sides_from': 'model_axes',
        }
        assert result['cope_ends'] == []
        assert result['warnings'] == []
        assert world.analyzed == [('Trapezoid tube', 'in', True)]

    def test_a_face_of_the_body_stands_for_it(self, profiles: Path, ctx: StubContext):
        world, body = self.world(select=False)
        world.select(Face(body))
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        assert tool.handler(dict(V31_OPTIONS), ctx)['cut_length']['display'] == '54 3/4"'  # type: ignore[index]  # JSON

    def test_without_cope_adjustment_receivers_are_not_searched(
        self, profiles: Path, ctx: StubContext
    ):
        world, _ = self.world()
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        tool.handler({**V31_OPTIONS, 'adjust_for_copes': False}, ctx)
        assert world.analyzed == [('Trapezoid tube', 'in', False)]

    def test_coped_end_runs_to_the_long_point(self, profiles: Path, ctx: StubContext):
        """A straight tube ending on the axis of a bigger tube is trimmed to the long point."""
        body = Body('Brace', 'tok-brace')
        world = World(
            entities=[body], paths={'tok-brace': straight_path(30.0)},
            receivers={'tok-brace': ([], [receiver('Rail', (0.0, 1.0, 0.0), 2.5, (30.0, 0.0, 0.0))])},
        )
        world.select(body)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.709, 'min_grip': 3.75}
        result: Any = tool.handler({'die': die}, ctx)
        trim = math.sqrt(1.25**2 - 0.875**2)
        (end,) = result['cope_ends']
        assert end['path_end'] == 'end'
        assert end['length_adjustment']['value'] == pytest.approx(-trim, abs=1e-3)
        assert result['cut_length']['value'] == pytest.approx(30.0 - trim, abs=1e-3)
        unadjusted: Any = tool.handler({'die': die, 'adjust_for_copes': False}, ctx)
        assert unadjusted['cut_length']['value'] == pytest.approx(30.0, abs=1e-3)
        assert unadjusted['cope_ends'] == []

    def test_offset_joint_runs_to_the_exact_long_point(self, profiles: Path, ctx: StubContext):
        """Centerlines 0.6 apart: the tube is cut where its surface first meets the rail."""
        body = Body('Brace', 'tok-brace')
        rail = receiver('Rail', (0.0, 1.0, 0.0), 2.5, (30.0, 0.0, 0.6))
        world = World(entities=[body], paths={'tok-brace': straight_path(30.0)},
                      receivers={'tok-brace': ([], [rail])})
        world.select(body)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.709, 'min_grip': 3.75}
        result: Any = tool.handler({'die': die}, ctx)
        # Brute force over the brace's wall (radius 0.875, line heights h = 0.875 sin(a)): a line
        # touches the rail (axis along Y at height 0.6, radius 1.25) when |h - 0.6| <= 1.25, first
        # at x = 30 - sqrt(1.25^2 - (h - 0.6)^2). The tube must reach the farthest contact: the
        # line that just grazes the rail's underside (h = -0.65) touches directly below its axis.
        heights = [0.875 * math.sin(math.radians(k / 100)) for k in range(36000)] + [-0.65]
        reach = max(30.0 - math.sqrt(1.25**2 - (h - 0.6) ** 2) for h in heights if abs(h - 0.6) <= 1.25)
        assert reach == pytest.approx(30.0)
        assert result['cut_length']['value'] == pytest.approx(reach, abs=1e-3)
        (end,) = result['cope_ends']
        assert end['length_adjustment']['value'] == pytest.approx(reach - 30.0, abs=1e-3)

    def test_a_model_coped_in_the_wrong_place_is_flagged(self, profiles: Path, ctx: StubContext):
        body = Body('Brace', 'tok-brace')
        path = straight_path(30.0)
        path.end_is_coped = True  # coped in the model, but running to the rail's centerline
        world = World(
            entities=[body], paths={'tok-brace': path},
            receivers={'tok-brace': ([], [receiver('Rail', (0.0, 1.0, 0.0), 2.5, (30.0, 0.0, 0.0))])},
        )
        world.select(body)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.709, 'min_grip': 3.75}
        (end,) = tool.handler({'die': die}, ctx)['cope_ends']  # type: ignore[index]  # JSON
        assert any("the model's cope does not fit this joint" in note for note in end['notes'])

    def test_wrong_tube_od_is_flagged(self, profiles: Path, ctx: StubContext):
        body = Body('Big tube', 'tok-big')
        world = World(entities=[body], paths={'tok-big': straight_path(30.0, od=2.0)})
        world.select(body)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        result: Any = tool.handler({'die_id': 'd175'}, ctx)
        assert any('1.750" tube' in w and '2.000"' in w for w in result['warnings'])

    def test_not_a_tube(self, profiles: Path, ctx: StubContext):
        body = Body('Bracket', 'tok-bracket')
        world = World(entities=[body])
        world.select(body)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        with pytest.raises(ValueError, match="could not extract a tube path from 'Bracket'"):
            tool.handler(dict(V31_OPTIONS), ctx)

    def test_a_body_with_other_entities_is_refused(self, profiles: Path, ctx: StubContext):
        world, _ = self.world()
        world.select(Line((0, 0, 0), (1, 0, 0)))
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        with pytest.raises(ValueError, match='pick one tube body'):
            tool.handler(dict(V31_OPTIONS), ctx)

    def test_nothing_selected(self, profiles: Path, ctx: StubContext):
        world, _ = self.world(select=False)
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        with pytest.raises(ValueError, match='nothing is selected'):
            tool.handler(dict(V31_OPTIONS), ctx)

    def test_pipeline_errors_surface(self, profiles: Path, ctx: StubContext):
        world, _ = self.world()
        tool = make_bend_sheet_selection_tool(profiles, world.access())
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.709, 'min_grip': 30.0}
        with pytest.raises(ValueError, match='(?i)grip'):
            tool.handler({'die': die}, ctx)


# -- tubefab_cope_from_selection ------------------------------------------------------------


def tee_world(receiver_od: float = 2.5) -> World:
    body = Body('Brace', 'tok-brace')
    world = World(
        entities=[body], paths={'tok-brace': straight_path(30.0)},
        receivers={'tok-brace': (
            [], [receiver('Rail', (0.0, 1.0, 0.0), receiver_od, (30.0, 0.0, 0.0))],
        )},
    )
    world.select(body)
    return world


class TestCope:
    def test_matches_the_data_tool(self, ctx: StubContext):
        world = tee_world()
        result: Any = make_cope_selection_tool(world.access()).handler({}, ctx)
        data: Any = make_cope_tool().handler({
            'tube_od': 1.75, 'tube_direction': [1, 0, 0],
            'receivers': [{'od': 2.5, 'axis': [0, 1, 0], 'name': 'Rail'}],
        }, ctx)
        (end,) = result['ends']
        for key in ('method', 'passes', 'cope_depth', 'apex_deg_from_ref', 'warnings'):
            assert end[key] == data[key], key
        assert end['path_end'] == 'end'
        assert end['length_adjustment']['value'] == pytest.approx(
            -math.sqrt(1.25**2 - 0.875**2), abs=1e-3
        )
        assert result['units'] == 'in'
        assert result['source']['tube_od'] == 1.75
        assert world.analyzed == [('Brace', 'in', True)]

    def test_analysed_in_inches_reported_in_mm(self, ctx: StubContext):
        world = tee_world()
        inches: Any = make_cope_selection_tool(world.access()).handler({}, ctx)
        mm: Any = make_cope_selection_tool(world.access()).handler({'units': 'mm'}, ctx)
        assert world.analyzed[-1] == ('Brace', 'in', True)
        assert mm['ends'][0]['cope_depth']['value'] == pytest.approx(
            inches['ends'][0]['cope_depth']['value'] * 25.4, abs=1e-3
        )
        assert mm['source']['tube_od'] == pytest.approx(44.45)

    def test_profile_is_the_printed_profile(self, ctx: StubContext):
        world = tee_world()
        result: Any = make_cope_selection_tool(world.access()).handler(
            {'include_profile': True}, ctx
        )
        profile = result['ends'][0]['profile']
        assert len(profile) == 360
        assert min(profile) == 0.0
        assert max(profile) == pytest.approx(result['ends'][0]['cope_depth']['value'], abs=1e-4)

    def test_svg_per_end(self, ctx: StubContext):
        world = tee_world()
        result: Any = make_cope_selection_tool(world.access()).handler(
            {'svg_file': 'brace.svg', 'waste_side': 'bottom'}, ctx
        )
        assert result['svg_files'] == [str(ctx.files_dir / 'brace-B.svg')]
        assert '<svg' in Path(result['svg_files'][0]).read_text(encoding='utf-8')

    def test_end_is_lettered_and_sided_by_model_axis_without_a_view_cube(self, ctx: StubContext):
        result: Any = make_cope_selection_tool(tee_world().access()).handler({}, ctx)
        (end,) = result['ends']
        assert (end['letter'], end['side'], end['end']) == ('B', '+X', 'End B — +X end')
        assert result['source']['sides_from'] == 'model_axes'
        assert any('model axes' in note for note in end['notes'])

    def test_end_side_comes_from_the_view_cube(self, ctx: StubContext):
        world = tee_world()
        world.view_cube = Y_UP
        world.design_caption = 'Buggy / Brace test'
        result: Any = make_cope_selection_tool(world.access()).handler({}, ctx)
        (end,) = result['ends']
        assert (end['letter'], end['side'], end['end']) == ('B', 'Right', 'End B — Right end')
        assert result['source']['design'] == 'Buggy / Brace test'
        assert result['source']['sides_from'] == 'view_cube'
        assert end['notes'][-1] == (
            "End A is the bend sheet's START end: write A on it before bending. "
            'Sides are from the ViewCube of Buggy / Brace test.'
        )

    def test_reverse_makes_the_path_end_end_a(self, ctx: StubContext):
        world = tee_world()
        world.view_cube = Y_UP
        result: Any = make_cope_selection_tool(world.access()).handler(
            {'reverse': True, 'svg_file': 'brace.svg'}, ctx
        )
        (end,) = result['ends']
        assert (end['letter'], end['side'], end['path_end']) == ('A', 'Right', 'end')
        assert result['svg_files'] == [str(ctx.files_dir / 'brace-A.svg')]

    def test_bend_sheet_and_cope_agree_on_the_letters(self, profiles: Path, ctx: StubContext):
        for reverse in (False, True):
            world = tee_world()
            sheet: Any = make_bend_sheet_selection_tool(profiles, world.access()).handler(
                {**V31_OPTIONS, 'reverse': reverse}, ctx
            )
            cope: Any = make_cope_selection_tool(world.access()).handler({'reverse': reverse}, ctx)
            assert [e['letter'] for e in sheet['cope_ends']] == [
                e['letter'] for e in cope['ends']
            ] == ['A' if reverse else 'B']

    def test_no_receivers(self, ctx: StubContext):
        body = Body('Loose tube', 'tok-loose')
        world = World(entities=[body], paths={'tok-loose': straight_path(10.0)})
        world.select(body)
        result: Any = make_cope_selection_tool(world.access()).handler({}, ctx)
        assert result['ends'] == []
        assert 'no receiving tube' in result['notes'][0]

    def test_a_sketch_path_has_no_cope(self, ctx: StubContext):
        world = World()
        world.select(*v31_sketch())
        with pytest.raises(ValueError, match='pick a tube body'):
            make_cope_selection_tool(world.access()).handler({}, ctx)


# -- The shared command helpers -------------------------------------------------------------


def test_travel_labels():
    assert travel_labels('Front', 'Back', False) == ('Back to Front', 'Front to Back')
    assert travel_labels('Front', 'Back', True) == ('Front to Back', 'Back to Front')


def test_sketch_sheet_refuses_an_invalid_selection():
    with pytest.raises(ValueError, match='bad pick'):
        generate_sketch_sheet(SelectionResult(is_valid=False, error_message='bad pick'),
                              None, BendSheetGenerator(INCHES))  # type: ignore[arg-type]  # unused
    with pytest.raises(ValueError, match='start/end'):
        generate_sketch_sheet(SelectionResult(is_valid=True), None, BendSheetGenerator(INCHES))  # type: ignore[arg-type]  # unused


def test_validator_on_the_active_selection_matches_entities():
    world = World()
    world.select(*v31_sketch())
    validator = SelectionValidator(INCHES)
    from_selection = validator.validate(world.app.userInterface.activeSelections)  # type: ignore[arg-type]  # fake
    assert from_selection.is_valid
    assert from_selection.detected_clr == pytest.approx(V31_CLR)
    assert not validator.validate_entities([]).is_valid


def test_body_from_entity():
    body = Body('Tube', 'tok')
    assert body_from_entity(body) is body
    assert body_from_entity(Face(body)) is body
    assert body_from_entity(Occurrence([body])) is body
    assert body_from_entity(Occurrence([])) is None
    assert body_from_entity(object()) is None


def test_printed_profile_is_reflected_and_measured_from_the_long_point():
    result = SimpleNamespace(z_profile=[float(d) + 2.0 for d in range(360)])
    profile = printed_profile(result)  # type: ignore[arg-type]  # only z_profile is read
    assert profile[0] == 0.0  # REF is fixed by the reflection
    assert profile[1] == 359.0  # d -> (360 - d) % 360
    assert profile[180] == 180.0
    assert max(profile) == cope_depth(result.z_profile)
    assert printed_profile(SimpleNamespace(z_profile=[])) == []  # type: ignore[arg-type]


def test_tooling_warnings_fit():
    die = Tooling('JD2', '1.75 x 5.5', 'jd2', 'd175', 1.75, 5.5, 0.709, 3.75, 6.5)
    assert tooling_warnings(die, INCHES, 5.5, 1.75) == []
    assert tooling_warnings(die, INCHES, 0.0, None) == []  # no bends, no OD (sketch)


def test_default_analyzer_uses_the_addins_analysis(monkeypatch: pytest.MonkeyPatch):
    from TubeFabrication.commands.tubeFabrication import body_analyzer

    seen: list[object] = []
    monkeypatch.setattr(
        body_analyzer, 'analyze_body',
        lambda body, units, design=None: seen.append((body, design)) or 'analysis',
    )
    assert analyze_tube_body('body', INCHES, 'design') == 'analysis'
    assert seen == [('body', 'design')]


def test_receiving_tube_model_is_unchanged():
    """The selection tools pass receivers through the add-in's own ReceivingTube."""
    assert ReceivingTube((0.0, 1.0, 0.0), 2.5, 'Rail').od == 2.5


def test_the_module_imports_without_fusion():
    """The bridge server imports bsw_module outside Fusion to list the tools."""
    root = Path(__file__).resolve().parents[1]
    code = (
        f"import sys; sys.modules['adsk'] = None; sys.path.insert(0, {str(root.parent)!r}); "
        "import TubeFabrication.bsw_module as m; "
        "print(sorted(t['name'] for t in m.describe()['tools'] if t['needs_fusion']))"
    )
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "['bend_sheet_from_selection', 'cope_from_selection']"
