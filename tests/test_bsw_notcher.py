"""Tests for the notcher parts of the bridge tools: tubefab_notchers and the cope tools' notcher option."""
from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from bsw_contract.testing import StubContext

from TubeFabrication.bsw_tools.cope_selection_tool import (
    _available_straight,
    _strip_name,
    make_cope_selection_tool,
)
from TubeFabrication.bsw_tools.cope_tool import make_cope_tool
from TubeFabrication.bsw_tools.notchers_tool import make_notchers_tool
from TubeFabrication.tests.test_bsw_selection import tee_world

NOTCHERS = Path(__file__).resolve().parent.parent / 'resources' / 'notchers.json'


def _ctx(tmp_path: Path) -> StubContext:
    return StubContext(files_dir=tmp_path / 'files')


def _cope_args(between_deg: float = 60.0, receiver_od: float = 1.75, **kw: object) -> dict[str, Any]:
    """A 1.75 tube meeting a receiver along X at an angle between them, crossing."""
    a = math.radians(between_deg)
    args: dict[str, Any] = {
        'tube_od': 1.75,
        'tube_direction': [math.cos(a), 0.0, math.sin(a)],
        'reference': [0.0, 1.0, 0.0],
        'tube_point': [-3 * math.cos(a), 0.0, -3 * math.sin(a)],
        'receivers': [{'od': receiver_od, 'axis': [1, 0, 0], 'origin': [0, 0, 0], 'name': 'Rail'}],
        'tube_name': 'Brace',
        'notcher': 'rogue fabrication versanotcher',
    }
    args.update(kw)
    return args


def _cope(tmp_path: Path, **kw: object) -> Any:
    return make_cope_tool(NOTCHERS).handler(_cope_args(**kw), _ctx(tmp_path))  # type: ignore[arg-type]


class TestNotchersTool:
    def test_lists_the_versanotcher_in_inches(self, tmp_path: Path) -> None:
        result: Any = make_notchers_tool(NOTCHERS).handler({}, _ctx(tmp_path))
        (versa,) = result['notchers']
        assert versa['name'] == 'Rogue Fabrication VersaNotcher'
        assert (versa['pivot_to_far_jaw'], versa['pivot_to_near_jaw']) == (5.375, 2.375)
        assert versa['left'] == {'travel': 125.0, 'min_cut_through': 32.5,
                                 'measured_with': versa['left']['measured_with']}
        assert versa['lateral_miss']['intercept'] == 1.489
        assert [s['depth'] for s in versa['holesaws']] == [2.0, 3.0, 4.0]
        assert result['skipped'] == []

    def test_mm(self, tmp_path: Path) -> None:
        result: Any = make_notchers_tool(NOTCHERS).handler({'units': 'mm'}, _ctx(tmp_path))
        assert result['notchers'][0]['pivot_to_far_jaw'] == pytest.approx(136.525)


class TestCopeTemplateNotcher:
    def test_dial_60_is_cut_right(self, tmp_path: Path) -> None:
        notcher = _cope(tmp_path)['notcher']
        assert notcher['name'] == 'Rogue Fabrication VersaNotcher' and notcher['ok']
        (p,) = notcher['passes']
        assert p['recommended_setup'] == 4
        assert p['saw'] == {'id': 'hs175x3', 'diameter': 1.75, 'depth': 3.0, 'depth_measured': False}
        setup4 = next(s for s in p['setups'] if s['setup'] == 4)
        assert (setup4['saw_side'], setup4['dial'], setup4['usable']) == ('right', 60.0, True)
        assert setup4['straight_needed']['value'] > 5.0
        assert p['card'][2] == '3. Swing the saw right and set the dial to 60.'
        assert p['strip_svg_file'] is None and notcher['straight_length_checked']

    def test_by_id_and_strip_file(self, tmp_path: Path) -> None:
        result = _cope(tmp_path, notcher='c4e1a7d2', strip_svg_file='brace-strip.svg')
        path = Path(result['notcher']['passes'][0]['strip_svg_file'])
        assert path == tmp_path / 'files' / 'brace-strip.svg'
        assert 'FACE SAW' in path.read_text(encoding='utf-8')

    def test_mm_card(self, tmp_path: Path) -> None:
        a = math.radians(60.0)
        args = _cope_args()
        args.update({'units': 'mm', 'tube_od': 44.45,
                     'receivers': [{'od': 44.45, 'axis': [1, 0, 0], 'origin': [0, 0, 0], 'name': 'Rail'}],
                     'tube_point': [-76.2 * math.cos(a), 0.0, -76.2 * math.sin(a)]})
        p = make_cope_tool(NOTCHERS).handler(args, _ctx(tmp_path))['notcher']['passes'][0]  # type: ignore[index]
        assert p['saw']['diameter'] == pytest.approx(44.45)
        assert p['card'][0] == '1. Saw: 44.5mm holesaw, 76.2mm deep.'

    def test_axle_needs_a_saw_he_does_not_own(self, tmp_path: Path) -> None:
        notcher = _cope(tmp_path, receiver_od=3.5)['notcher']
        (p,) = notcher['passes']
        assert not notcher['ok'] and p['recommended_setup'] is None
        assert 'no holesaw the size of the receiver (3.5)' in p['problems']
        assert p['card'][-1] == 'Use the full wrap template.'

    def test_short_straight(self, tmp_path: Path) -> None:
        notcher = _cope(tmp_path, available_straight=3.0)['notcher']
        assert not notcher['ok']
        assert any('of straight tube behind the cut' in problem
                   for s in notcher['passes'][0]['setups'] for problem in s['problems'])

    def test_part_of_the_name(self, tmp_path: Path) -> None:
        assert _cope(tmp_path, notcher='versanotcher')['notcher']['ok']

    def test_part_matching_two_profiles(self, tmp_path: Path) -> None:
        import json
        data = json.loads(NOTCHERS.read_text(encoding='utf-8'))
        twin = dict(data['notchers'][0], id='twin', name='Rogue Fabrication VersaNotcher XL')
        data['notchers'].append(twin)
        path = tmp_path / 'notchers.json'
        path.write_text(json.dumps(data), encoding='utf-8')
        with pytest.raises(ValueError, match='matches more than one'):
            make_cope_tool(path).handler(_cope_args(notcher='versanotcher'), _ctx(tmp_path))
        assert make_cope_tool(path).handler(  # the whole name still picks one
            _cope_args(notcher='Rogue Fabrication VersaNotcher'), _ctx(tmp_path))['notcher']['ok']

    def test_unknown_notcher(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="no notcher profile 'Baileigh'.*VersaNotcher"):
            _cope(tmp_path, notcher='Baileigh')

    def test_strip_without_notcher(self, tmp_path: Path) -> None:
        args = _cope_args(strip_svg_file='x.svg')
        del args['notcher']
        with pytest.raises(ValueError, match='needs a notcher'):
            make_cope_tool(NOTCHERS).handler(args, _ctx(tmp_path))

    def test_no_profiles_here(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match='no notcher profiles'):
            make_cope_tool().handler(_cope_args(), _ctx(tmp_path))

    def test_without_notcher_nothing_changes(self, tmp_path: Path) -> None:
        args = _cope_args()
        del args['notcher']
        assert 'notcher' not in make_cope_tool(NOTCHERS).handler(args, _ctx(tmp_path))


class TestCopeFromSelectionNotcher:
    def test_each_end_gets_a_report_and_a_strip(self, tmp_path: Path) -> None:
        world = tee_world(receiver_od=1.75)
        tool = make_cope_selection_tool(world.access(), NOTCHERS)
        result: Any = tool.handler({'notcher': 'Rogue Fabrication VersaNotcher',
                                    'strip_svg_file': 'brace.svg'}, _ctx(tmp_path))
        (end,) = result['ends']
        notcher = end['notcher']
        assert notcher['name'] == 'Rogue Fabrication VersaNotcher'
        (p,) = notcher['passes']
        assert p['receiver'] == 'Rail' and p['saw']['id'] == 'hs175x2'  # square T: 1.75 of cut
        assert p['strip_svg_file'] == str(tmp_path / 'files' / 'brace-B.svg')

    def test_strip_without_notcher(self, tmp_path: Path) -> None:
        tool = make_cope_selection_tool(tee_world(receiver_od=1.75).access(), NOTCHERS)
        with pytest.raises(ValueError, match='needs a notcher'):
            tool.handler({'strip_svg_file': 'x.svg'}, _ctx(tmp_path))


class TestAvailableStraight:
    def _page(self, end: str, adjustment: float | None = 0.0) -> Any:
        return SimpleNamespace(path_end=end, length_adjustment=adjustment)

    def _analysis(self, bends: int = 1, starts: bool = False, ends: bool = False) -> Any:
        return SimpleNamespace(
            bends=[object()] * bends, starts_with_bend=starts, ends_with_bend=ends,
            straights=[SimpleNamespace(length=9.5), SimpleNamespace(length=4.0)],
        )

    def test_straight_tube_is_unlimited(self) -> None:
        assert _available_straight(self._analysis(bends=0), self._page('start')) is None

    def test_end_in_a_bend_has_none(self) -> None:
        assert _available_straight(self._analysis(starts=True), self._page('start')) == 0.0
        assert _available_straight(self._analysis(ends=True), self._page('end')) == 0.0

    def test_terminal_straight_plus_long_point_change(self) -> None:
        assert _available_straight(self._analysis(), self._page('start', 0.25)) == pytest.approx(9.75)
        assert _available_straight(self._analysis(), self._page('end', None)) == pytest.approx(4.0)
        assert _available_straight(self._analysis(), self._page('end', -5.0)) == 0.0

    def test_strip_name(self) -> None:
        assert _strip_name('out/brace.svg', 'A') == 'out/brace-A.svg'


class TestCommandAttachesSheets:
    """The Tube Fabrication command's step: a sheet per cope page, from the same pipeline."""

    def test_sheet_per_page(self) -> None:
        from TubeFabrication.commands.tubeFabrication.body_analyzer import build_cope_pages
        from TubeFabrication.commands.tubeFabrication.fabrication import attach_notcher_sheets
        from TubeFabrication.models.units import UnitConfig
        from TubeFabrication.storage.notchers import read_notchers

        world = tee_world(receiver_od=1.75)
        inches = UnitConfig.from_unit_name('in')
        body = world.entities[0]
        analysis = world.analyze(body, inches, object())
        pages = build_cope_pages(analysis, inches)
        (notcher,), _ = read_notchers(NOTCHERS)
        assert attach_notcher_sheets(pages, analysis, notcher, inches, 16) == 1
        (page,) = pages
        (sheet,) = page.notcher_sheets
        assert 'Brace - End B' in sheet and 'FACE SAW' in sheet

    def test_no_receiver_size_no_sheet(self) -> None:
        from TubeFabrication.commands.tubeFabrication.body_analyzer import build_cope_pages
        from TubeFabrication.commands.tubeFabrication.fabrication import attach_notcher_sheets
        from TubeFabrication.models.units import UnitConfig
        from TubeFabrication.storage.notchers import read_notchers

        world = tee_world(receiver_od=1.75)
        inches = UnitConfig.from_unit_name('in')
        analysis = world.analyze(world.entities[0], inches, object())
        pages = build_cope_pages(analysis, inches)
        pages[0].receiving = []
        (notcher,), _ = read_notchers(NOTCHERS)
        assert attach_notcher_sheets(pages, analysis, notcher, inches, 16) == 0


class TestMetricDesignCopes:
    """The command analyzes in the design's units; copes must still be inches (1:1 template)."""

    def _pages(self, unit: str):  # type: ignore[no-untyped-def]
        from TubeFabrication.commands.tubeFabrication.body_analyzer import build_cope_pages
        from TubeFabrication.models.units import UnitConfig

        world = tee_world(receiver_od=1.75)
        units = UnitConfig.from_unit_name(unit)
        analysis = world.analyze(world.entities[0], units, object())
        return analysis, build_cope_pages(analysis, units)

    def test_mm_design_gives_the_inch_cope(self) -> None:
        _, (inch,) = self._pages('in')
        _, (mm,) = self._pages('mm')
        assert mm.od1 == pytest.approx(inch.od1) == pytest.approx(1.75)
        assert mm.cope_result.z_profile == pytest.approx(inch.cope_result.z_profile, abs=1e-9)
        assert mm.cope_result.warnings == inch.cope_result.warnings
        assert [r.od for r in mm.receiving] == pytest.approx([1.75])
        assert mm.length_adjustment == pytest.approx(inch.length_adjustment * 25.4, abs=1e-6)

    def test_mm_design_template_is_true_size(self) -> None:
        import re

        from TubeFabrication.core.combined_output import cope_page_svg

        _, (page,) = self._pages('mm')
        widths = [float(w) for w in re.findall(r'<rect[^>]*? width="([0-9.]+)"', cope_page_svg(page))]
        assert widths[0] == pytest.approx(math.pi * 1.75)  # the wrap is the circumference in inches

    def test_mm_design_notcher_sheet(self) -> None:
        from TubeFabrication.commands.tubeFabrication.fabrication import attach_notcher_sheets
        from TubeFabrication.models.units import UnitConfig
        from TubeFabrication.storage.notchers import read_notchers

        analysis, pages = self._pages('mm')
        (notcher,), _ = read_notchers(NOTCHERS)
        assert attach_notcher_sheets(pages, analysis, notcher, UnitConfig.from_unit_name('mm'), 1) == 1
        assert '44.5mm holesaw' in pages[0].notcher_sheets[0]


from TubeFabrication.bsw_tools.bend_sheet_selection_tool import (  # noqa: E402
    make_bend_sheet_selection_tool,
)
from TubeFabrication.tests.test_bsw_selection import (  # noqa: E402
    JD2,
    V31_OPTIONS,
    World,
    v31_sketch,
)


@pytest.fixture
def benders(tmp_path: Path) -> Path:
    """A benders.json with the JD2 1.75 die the v31 options name."""
    import json

    path = tmp_path / 'benders.json'
    path.write_text(json.dumps({'version': '1.0', 'benders': [JD2]}), encoding='utf-8')
    return path


class TestBendSheetNotcher:
    """tubefab_bend_sheet_from_selection: notcher sheets in the printable page, or not."""

    def _sheet(self, benders: Path, tmp_path: Path, world: World | None = None, **kw: object) -> Any:
        world = world or tee_world(receiver_od=1.75)
        tool = make_bend_sheet_selection_tool(benders, world.access(), NOTCHERS)
        return tool.handler({**V31_OPTIONS, 'html_file': 'brace.html', **kw}, _ctx(tmp_path))

    def test_with_notcher_each_template_is_followed_by_its_sheet(self, benders: Path, tmp_path: Path) -> None:
        result = self._sheet(benders, tmp_path, notcher='VersaNotcher')
        (end,) = result['cope_ends']
        assert end['notcher']['ok'] and end['notcher']['passes'][0]['saw']['id'] == 'hs175x2'
        html = Path(result['html_file']).read_text(encoding='utf-8')
        template, sheet = html.index('Cope Template'), html.index('Notcher setup: Rogue Fabrication VersaNotcher')
        assert template < sheet
        assert html.count('class="cope-page notcher-page"') == 1

    def test_without_notcher_wrap_templates_only(self, benders: Path, tmp_path: Path) -> None:
        result = self._sheet(benders, tmp_path)
        assert 'notcher' not in result['cope_ends'][0]
        assert 'Notcher setup' not in Path(result['html_file']).read_text(encoding='utf-8')

    def test_sketch_path_has_no_copes_for_a_notcher(self, benders: Path, tmp_path: Path) -> None:
        world = World()
        world.select(*v31_sketch())
        with pytest.raises(ValueError, match='needs a tube body'):
            self._sheet(benders, tmp_path, world=world, notcher='VersaNotcher')

    def test_unknown_notcher(self, benders: Path, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match='no notcher profile'):
            self._sheet(benders, tmp_path, notcher='Baileigh')

    def test_no_profiles_here(self, benders: Path, tmp_path: Path) -> None:
        tool = make_bend_sheet_selection_tool(benders, tee_world(receiver_od=1.75).access())
        with pytest.raises(ValueError, match='no notcher profiles'):
            tool.handler({**V31_OPTIONS, 'notcher': 'VersaNotcher'}, _ctx(tmp_path))
