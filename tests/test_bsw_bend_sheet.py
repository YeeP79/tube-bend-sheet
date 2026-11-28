"""Tests for tubefab_bend_sheet and the shared BendSheetPipeline."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
from bsw_contract.testing import StubContext

import TubeFabrication.bsw_module as bsw_module
from TubeFabrication.bsw_tools.bend_sheet_tool import build_path, make_bend_sheet_tool
from TubeFabrication.bsw_tools.output_files import output_path
from TubeFabrication.bsw_tools.units import unit_config
from TubeFabrication.bsw_tools.values import number
from TubeFabrication.core.bend_sheet_pipeline import BendSheetPipeline
from TubeFabrication.models.bend_data import BendData, StraightSection
from TubeFabrication.models.bend_sheet_params import BendSheetParams
from TubeFabrication.models.compensation import CompensationDataPoint, DieMaterialCompensation
from TubeFabrication.models.units import UnitConfig

INCHES = UnitConfig.from_unit_name('in')

# The JD2 1.75" x 5.5" CLR die, in cm as benders.json stores it.
DIE_175 = {
    'id': 'd175', 'name': '1.75 x 5.5', 'tube_od': 4.445, 'clr': 13.97,
    'offset': 1.80086, 'min_tail': 16.51, 'notes': '',
}
JD2 = {'id': 'jd2', 'name': 'JD2 Model 3', 'min_grip': 9.525, 'dies': [DIE_175], 'notes': ''}

# Moon Patrol trapezoid tube v31 (moon-patrol/shop-sheets/trapezoid-tube-v31): leg from the long
# point to the bend start, top straight tangent to tangent, two 60 degree bends in one plane.
V31_LEG = 9.5021
V31_TOP = 23.2056


@pytest.fixture
def profiles(tmp_path: Path) -> Path:
    path = tmp_path / 'benders.json'
    path.write_text(json.dumps({'version': '1.0', 'benders': [JD2]}), encoding='utf-8')
    return path


@pytest.fixture
def run(profiles: Path, tmp_path: Path):
    tool = make_bend_sheet_tool(profiles)

    def call(**args: object) -> dict[str, object]:
        base: dict[str, object] = {'die_id': 'd175'}
        base.update(args)
        return tool.handler(base, StubContext(files_dir=tmp_path / 'files'))

    return call


def v31_args(**overrides: object) -> dict[str, object]:
    args: dict[str, object] = {
        'straights': [V31_LEG, V31_TOP, V31_LEG],
        'bends': [{'angle': 60}, {'angle': 60, 'rotation': 0}],
        'start_allowance': 0.5,
        'end_allowance': 0.5,
    }
    args.update(overrides)
    return args


# -- Acceptance: the released v31 sheet -----------------------------------------------


class TestTrapezoidV31:
    """The released shop sheet: cut 54 3/4, marks 9 5/16 and 38 1/4 from START, 60 deg, rot 0."""

    def test_cut_length(self, run):
        result = run(**v31_args())
        assert result['cut_length'] == {'value': 54.729, 'display': '54 3/4"', 'rounding': 'nearest'}
        assert result['centerline']['value'] == 53.729

    def test_marks(self, run):
        marks = run(**v31_args())['marks']
        assert [(m['bend'], m['from_start']['display'], m['angle'], m['rotation']) for m in marks] == [
            (1, '9 5/16"', 60.0, None),
            (2, '38 1/4"', 60.0, 0.0),
        ]
        assert marks[0]['from_start']['value'] == pytest.approx(9.2931, abs=1e-4)
        assert marks[1]['from_start']['value'] == pytest.approx(38.2583, abs=1e-4)

    def test_no_warnings_and_offsets(self, run):
        result = run(**v31_args())
        assert result['warnings'] == []
        assert result['start_offset']['value'] == 0.5
        assert result['end_offset']['value'] == 0.5

    def test_through_the_module(self, tmp_path: Path):
        """The real module and the real benders.json give the same sheet."""
        args = v31_args(die_id='dba199f1')
        result = bsw_module.call('bend_sheet', args, StubContext(files_dir=tmp_path))
        assert result['cut_length']['display'] == '54 3/4"'
        assert [m['from_start']['display'] for m in result['marks']] == ['9 5/16"', '38 1/4"']


# -- Inputs ------------------------------------------------------------------------------


class TestPathInput:
    @pytest.mark.parametrize(
        ('straights', 'bends'),
        [([1.0], [{'angle': 90}]), ([1.0, 2.0, 3.0], [{'angle': 90}]), ([1.0, 2.0], [])],
    )
    def test_straights_must_alternate_with_bends(self, straights, bends):
        with pytest.raises(ValueError, match='straight, bend, straight'):
            build_path(straights, bends, 5.5)

    def test_bend_one_has_no_rotation(self):
        with pytest.raises(ValueError, match='bend 1 has no rotation'):
            build_path([1.0, 2.0], [{'angle': 90, 'rotation': 0}], 5.5)

    def test_later_bends_need_a_rotation(self):
        with pytest.raises(ValueError, match='bend 2 needs a rotation'):
            build_path([1.0, 2.0, 3.0], [{'angle': 90}, {'angle': 45}], 5.5)

    @pytest.mark.parametrize(
        ('straights', 'bends', 'fragment'),
        [
            ('12', [{'angle': 90}], 'must be lists'),
            ([1.0, 2.0], 'x', 'must be lists'),
            ([1.0, 2.0], ['90'], 'bend 1 must be an object'),
            ([1.0, 'two'], [{'angle': 90}], 'straight 2 must be a number'),
            ([1.0, 2.0], [{'angle': True}], 'bend 1 angle must be a number'),
            ([1.0, 2.0, 3.0], [{'angle': 9}, {'angle': 9, 'rotation': 'x'}], 'bend 2 rotation'),
        ],
    )
    def test_malformed_values(self, straights, bends, fragment):
        with pytest.raises(ValueError, match=fragment):
            build_path(straights, bends, 5.5)

    def test_arc_length_is_clr_times_angle(self):
        _, bends = build_path([1.0, 2.0], [{'angle': 60}], 5.5)
        assert bends[0].arc_length == pytest.approx(5.5 * math.pi / 3)

    def test_rotation_kept(self):
        _, bends = build_path([1.0, 2.0, 3.0], [{'angle': 30}, {'angle': 45, 'rotation': 90}], 5.5)
        assert [(b.number, b.angle, b.rotation) for b in bends] == [(1, 30.0, None), (2, 45.0, 90.0)]


class TestTooling:
    def test_inline_die(self, profiles: Path, tmp_path: Path):
        tool = make_bend_sheet_tool(profiles)
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.70900, 'min_grip': 3.75, 'min_tail': 6.5}
        result = tool.handler(v31_args(die=die), StubContext(files_dir=tmp_path))
        assert result['tooling']['die'] == 'Inline die'
        assert result['cut_length']['display'] == '54 3/4"'

    def test_inline_die_min_tail_defaults_to_zero(self, profiles: Path, tmp_path: Path):
        tool = make_bend_sheet_tool(profiles)
        die = {'tube_od': 1.75, 'clr': 5.5, 'offset': 0.709, 'min_grip': 3.75}
        result = tool.handler(v31_args(die=die, straights=[10, 20, 1]), StubContext(files_dir=tmp_path))
        assert result['warnings'] == []

    def test_unknown_die_lists_the_known_ones(self, run):
        with pytest.raises(ValueError, match=r"no die with id 'nope'; known dies: d175 \(1.75 x 5.5\)"):
            run(**v31_args(die_id='nope'))

    def test_die_values_in_millimetres(self, run):
        tooling = run(**v31_args(units='mm', straights=[241, 589, 241], start_allowance=12.7,
                                 end_allowance=12.7))['tooling']
        assert (tooling['tube_od'], tooling['clr'], tooling['die_offset']) == (44.45, 139.7, 18.0086)

    def test_bad_inline_die_value(self, profiles: Path, tmp_path: Path):
        die = {'tube_od': '1.75', 'clr': 5.5, 'offset': 0.7, 'min_grip': 3.75}
        with pytest.raises(ValueError, match='die.tube_od must be a number'):
            make_bend_sheet_tool(profiles).handler(v31_args(die=die), StubContext(files_dir=tmp_path))


class TestPrecision:
    def test_default_is_sixteenths(self, run):
        assert run(**v31_args())['precision'] == 16

    def test_eighths(self, run):
        assert run(**v31_args(precision=8))['marks'][0]['from_start']['display'] == '9 1/4"'

    @pytest.mark.parametrize(('units', 'precision'), [('in', 10), ('in', 3), ('mm', 16), ('in', 'x')])
    def test_invalid_for_the_units(self, run, units, precision):
        with pytest.raises(ValueError, match='precision for'):
            run(**v31_args(units=units, precision=precision))


# -- Warnings and failures from the pipeline ------------------------------------------------------


class TestWarnings:
    def test_short_first_straight_extends_grip(self, run):
        result = run(**v31_args(straights=[1.0, V31_TOP, V31_LEG], start_allowance=0))
        assert any('Grip extended' in w for w in result['warnings'])
        assert result['start_offset']['value'] > 0

    def test_short_last_straight_extends_tail(self, run):
        result = run(**v31_args(straights=[V31_LEG, V31_TOP, 2.0], end_allowance=0))
        warnings = result['warnings']
        assert any('Tail extended' in w for w in warnings)
        assert any('spring back' in w for w in warnings)

    def test_short_middle_straight_fails_with_a_suggestion(self, run):
        with pytest.raises(ValueError, match='grip'):
            run(**v31_args(straights=[V31_LEG, 1.0, V31_LEG]))


# -- Output file ---------------------------------------------------------------------


class TestHtmlFile:
    def test_relative_name_goes_in_files_dir(self, run, tmp_path: Path):
        result = run(**v31_args(html_file='sheets/v31.html'))
        path = tmp_path / 'files' / 'sheets' / 'v31.html'
        assert result['html_file'] == str(path)
        assert '54 3/4' in path.read_text(encoding='utf-8')

    def test_absolute_path(self, run, tmp_path: Path):
        target = tmp_path / 'out.html'
        assert run(**v31_args(html_file=str(target)))['html_file'] == str(target)
        assert target.exists()

    def test_no_file_unless_asked(self, run, tmp_path: Path):
        assert run(**v31_args())['html_file'] is None
        assert not (tmp_path / 'files').exists()

    def test_wrong_suffix(self, run):
        with pytest.raises(ValueError, match=r'must end in \.html'):
            run(**v31_args(html_file='sheet.pdf'))

    def test_absolute_path_in_missing_directory(self, tmp_path: Path):
        with pytest.raises(ValueError, match='directory does not exist'):
            output_path(str(tmp_path / 'nope' / 'x.html'), tmp_path, '.html')


class TestNumber:
    @pytest.mark.parametrize('value', [True, False, None, '1', [1]])
    def test_rejects_non_numbers(self, value: object):
        with pytest.raises(ValueError, match='x must be a number'):
            number(value, 'x')

    def test_accepts_int_and_float(self):
        assert (number(2, 'x'), number(2.5, 'x')) == (2.0, 2.5)


# -- The shared pipeline -------------------------------------------------------------------


def pipeline_params(**overrides: object) -> BendSheetParams:
    values: dict[str, object] = {
        'bender_name': 'JD2', 'die_name': '1.75', 'bender_id': 'jd2', 'die_id': 'd175',
        'tube_od': 1.75, 'die_offset': 0.709, 'min_grip': 3.75, 'min_tail': 0.0,
        'start_allowance': 0.0, 'end_allowance': 0.0, 'precision': 16, 'travel_reversed': False,
    }
    values.update(overrides)
    return BendSheetParams(**values)  # type: ignore[arg-type]


def straight_path() -> tuple[list[StraightSection], list[BendData]]:
    zero = (0.0, 0.0, 0.0)
    straights = [StraightSection(1, 10.0, zero, zero, zero), StraightSection(2, 10.0, zero, zero, zero)]
    return straights, [BendData(1, 90.0, None, 5.5 * math.pi / 2)]


class FakeCompensation:
    def __init__(self, data: DieMaterialCompensation | None) -> None:
        self.data = data
        self.asked: list[tuple[str, str]] = []

    def get_compensation(self, die_id: str, material_id: str) -> DieMaterialCompensation | None:
        self.asked.append((die_id, material_id))
        return self.data


class TestPipeline:
    def run(self, source=None, **params: object):
        straights, bends = straight_path()
        return BendSheetPipeline(INCHES, source).generate_from_data(
            straights, bends, 5.5, False, [5.5], pipeline_params(**params),
            'Tube', 'A', 'B', False, False,
        )

    def test_no_geometry(self):
        result = BendSheetPipeline(INCHES).generate_from_data(
            [], [], 5.5, False, [5.5], pipeline_params(), 'Tube', 'A', 'B', False, False
        )
        assert result.success is False
        assert 'No geometry' in result.error

    def test_compensation_applied(self):
        points = [CompensationDataPoint(readout_angle=95.0, measured_angle=90.0),
                  CompensationDataPoint(readout_angle=48.0, measured_angle=45.0)]
        source = FakeCompensation(DieMaterialCompensation('d175', 'dom', points))
        result = self.run(source, apply_compensation=True, tube_id='dom')
        assert source.asked == [('d175', 'dom')]
        assert result.data is not None
        assert result.data.mark_positions[0].compensated_angle == pytest.approx(95.0)

    def test_compensation_skipped_without_a_tube(self):
        source = FakeCompensation(None)
        result = self.run(source, apply_compensation=True)
        assert source.asked == []
        assert result.data is not None
        assert result.data.mark_positions[0].compensated_angle is None

    def test_compensation_with_no_data(self):
        source = FakeCompensation(None)
        result = self.run(source, apply_compensation=True, tube_id='dom')
        assert source.asked == [('d175', 'dom')]
        assert result.data is not None
        assert result.data.compensation_warnings == []



# -- Cut length rounding ------------------------------------------------------------------


class TestCutRounding:
    """The cut length rounds the way the shop wants; marks always to the nearest."""

    def test_up_never_comes_up_short(self, run):
        result = run(**v31_args(cut_rounding='up', start_allowance=0.5161, end_allowance=0.5161))
        # exact 54.7612 -> nearest 54 3/4 (short), up 54 13/16
        assert result['cut_length']['value'] == pytest.approx(54.7612, abs=1e-3)
        assert result['cut_length']['display'] == '54 13/16"'
        assert result['cut_length']['rounding'] == 'up'
        nearest = run(**v31_args(start_allowance=0.5161, end_allowance=0.5161))
        assert nearest['cut_length']['display'] == '54 3/4"'
        assert [m['from_start']['display'] for m in result['marks']] == [
            m['from_start']['display'] for m in nearest['marks']
        ]

    def test_down(self, run):
        assert run(**v31_args(cut_rounding='down'))['cut_length']['display'] == '54 11/16"'

    def test_bad_mode(self, run):
        with pytest.raises(ValueError, match='cut_rounding must be one of nearest, up, down'):
            run(**v31_args(cut_rounding='ceiling'))

    def test_the_printable_sheet_rounds_the_same_way(self, run, tmp_path):
        result = run(**v31_args(cut_rounding='up', start_allowance=0.5161, end_allowance=0.5161,
                                html_file='up.html'))
        text = Path(result['html_file']).read_text(encoding='utf-8')
        assert '54 13/16' in text and 'Cut Length: 54 3/4' not in text


class TestRoundLength:
    def test_imperial_and_metric_steps(self):
        from TubeFabrication.core.formatting import round_length
        inches, mm = unit_config({}), unit_config({'units': 'mm'})
        assert round_length(54.7612, 16, inches, 'up') == pytest.approx(54.8125)
        assert round_length(54.7612, 16, inches, 'down') == pytest.approx(54.75)
        assert round_length(54.7612, 16, inches, 'nearest') == 54.7612
        assert round_length(1390.12, 1, mm, 'up') == pytest.approx(1390.2)
        assert round_length(1390.12, 0, mm, 'up') == 1390.12  # auto precision: exact
        assert round_length(54.75, 16, inches, 'up') == pytest.approx(54.75)
        assert math.isnan(round_length(float('nan'), 16, inches, 'up'))
