"""Tests for tubefab_cope_template."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from bsw_contract.testing import StubContext

import TubeFabrication.bsw_module as bsw_module
from TubeFabrication.bsw_tools.cope_tool import make_cope_tool, vector
from TubeFabrication.bsw_tools.units import precision_arg
from TubeFabrication.core.cope_math import calculate_cope
from TubeFabrication.core.cope_template import cope_depth
from TubeFabrication.models.cope_data import ReceivingTube
from TubeFabrication.models.units import UnitConfig


def receiver_at(angle_deg: float, od: float, name: str = 'R') -> dict[str, object]:
    """A receiver whose axis makes `angle_deg` with the tube (tube runs along +z)."""
    angle = math.radians(angle_deg)
    return {'od': od, 'axis': [math.sin(angle), 0.0, math.cos(angle)], 'name': name}


@pytest.fixture
def cope(tmp_path: Path):
    tool = make_cope_tool()

    def call(tube_od: float = 1.75, receivers: list[dict[str, object]] | None = None,
             **args: object) -> dict[str, object]:
        base: dict[str, object] = {
            'tube_od': tube_od,
            'tube_direction': [0, 0, 1],
            'receivers': receivers if receivers is not None else [receiver_at(90, 1.75)],
        }
        base.update(args)
        return tool.handler(base, StubContext(files_dir=tmp_path / 'files'))

    return call


# -- Closed-form cases --------------------------------------------------------------------


class TestKnownCopes:
    def test_same_od_t_joint(self, cope):
        result = cope()
        assert result['method'] == 'A'
        assert result['passes'][0]['notcher_angle'] == 0.0
        assert result['cope_depth'] == {'value': 0.875, 'display': '7/8"'}  # depth = R

    def test_same_od_at_60_degrees(self, cope):
        result = cope(receivers=[receiver_at(60, 1.75)])
        assert result['passes'][0]['notcher_angle'] == 30.0  # 90 - included angle
        radius = 0.875
        expected = radius * (1 + math.cos(math.radians(60))) / math.sin(math.radians(60))
        assert result['cope_depth']['value'] == pytest.approx(expected, abs=1e-4)

    def test_small_into_large_t_joint(self, cope):
        result = cope(receivers=[receiver_at(90, 3.5)])
        expected = 1.75 - math.sqrt(1.75**2 - 0.875**2)  # R2 - sqrt(R2^2 - r1^2)
        assert result['cope_depth']['value'] == pytest.approx(expected, abs=1e-4)

    def test_axis_sign_does_not_matter(self, cope):
        forward = cope(receivers=[receiver_at(60, 1.75)])
        flipped_axis = [-x for x in receiver_at(60, 1.75)['axis']]  # type: ignore[union-attr]
        backward = cope(receivers=[{'od': 1.75, 'axis': flipped_axis}])
        assert backward['cope_depth'] == forward['cope_depth']
        assert backward['passes'][0]['notcher_angle'] == forward['passes'][0]['notcher_angle']


class TestMatchesTheCore:
    def test_same_numbers_as_calculate_cope(self, cope):
        receivers = [receiver_at(70, 1.75, 'A'), receiver_at(110, 1.5, 'B')]
        result = cope(receivers=receivers, reference=[1, 0, 0])
        core = calculate_cope(
            (0.0, 0.0, 1.0), 1.75,
            [ReceivingTube(vector(r['axis'], 'axis'), float(r['od']), str(r['name']))  # type: ignore[arg-type]
             for r in receivers],
            reference_vector=(1.0, 0.0, 0.0),
        )
        assert result['method'] == core.method
        assert result['cope_depth']['value'] == round(cope_depth(core.z_profile), 4)
        assert [p['notcher_angle'] for p in result['passes']] == [
            round(p.notcher_angle, 2) for p in core.passes
        ]
        assert [p['receiver'] for p in result['passes']] == [p.receiver_name for p in core.passes]
        assert result['has_bend_reference'] is True

    def test_metric_is_the_same_cope(self, cope):
        inches = cope()
        mm = cope(tube_od=44.45, receivers=[receiver_at(90, 44.45)], units='mm')
        assert mm['units'] == 'mm'
        assert mm['cope_depth']['value'] == pytest.approx(inches['cope_depth']['value'] * 25.4)
        assert mm['passes'][0]['notcher_angle'] == inches['passes'][0]['notcher_angle']

    def test_unnamed_receivers_get_names(self, cope):
        result = cope(receivers=[{'od': 1.75, 'axis': [1, 0, 0]}])
        assert result['passes'][0]['receiver'] == 'Receiver 1'


# -- Template file -------------------------------------------------------------------------


class TestTemplateFile:
    def test_svg_written_at_one_to_one(self, cope, tmp_path: Path):
        result = cope(svg_file='copes/end-a.svg', tube_name='Leg', node_label='A')
        path = tmp_path / 'files' / 'copes' / 'end-a.svg'
        assert result['svg_file'] == str(path)
        svg = path.read_text(encoding='utf-8')
        width = math.pi * 1.75
        assert 'in"' in svg
        assert f'{width:.3f}'[:4] in svg  # template width is the circumference

    def test_bottom_waste_side(self, cope, tmp_path: Path):
        top = cope(svg_file='top.svg')
        bottom = cope(svg_file='bottom.svg', waste_side='bottom')
        assert Path(top['svg_file']).read_text(encoding='utf-8') != Path(
            bottom['svg_file']
        ).read_text(encoding='utf-8')

    def test_no_file_unless_asked(self, cope, tmp_path: Path):
        assert cope()['svg_file'] is None
        assert not (tmp_path / 'files').exists()

    def test_wrong_suffix(self, cope):
        with pytest.raises(ValueError, match=r'must end in \.svg'):
            cope(svg_file='end.html')


# -- Bad input -----------------------------------------------------------------------------


class TestBadInput:
    def test_receiver_parallel_to_the_tube(self, cope):
        with pytest.raises(ValueError, match='parallel'):
            cope(receivers=[{'od': 1.75, 'axis': [0, 0, 1]}])

    def test_zero_tube_direction(self, cope):
        with pytest.raises(ValueError):
            cope(tube_direction=[0, 0, 0])

    @pytest.mark.parametrize('value', [[1, 2], [1, 2, 3, 4], 'x', None, [1, 'a', 2], [True, 0, 0]])
    def test_vector_must_be_three_numbers(self, value: object):
        with pytest.raises(ValueError, match='tube_direction'):
            vector(value, 'tube_direction')

    @pytest.mark.parametrize(
        ('receivers', 'fragment'),
        [
            ('x', 'non-empty list'),
            (['x'], 'receiver 1 must be an object'),
            ([{'od': 'big', 'axis': [1, 0, 0]}], 'receiver 1 od'),
            ([{'od': 1.75, 'axis': [1, 0]}], 'receiver 1 axis'),
        ],
    )
    def test_bad_receivers(self, cope, receivers: object, fragment: str):
        with pytest.raises(ValueError, match=fragment):
            cope(receivers=receivers)

    def test_empty_receiver_list(self, cope):
        with pytest.raises(ValueError, match='non-empty list'):
            cope(receivers=[])

    def test_bad_precision(self, cope):
        with pytest.raises(ValueError, match='precision for in'):
            cope(precision=5)


class TestPrecisionArg:
    @pytest.mark.parametrize(('unit', 'expected'), [('in', 16), ('mm', 1)])
    def test_defaults(self, unit: str, expected: int):
        assert precision_arg({}, UnitConfig.from_unit_name(unit)) == expected

    def test_bool_is_not_a_precision(self):
        with pytest.raises(ValueError, match='precision for'):
            precision_arg({'precision': True}, UnitConfig.from_unit_name('in'))


def test_registered_in_the_module(tmp_path: Path):
    result = bsw_module.call(
        'cope_template',
        {'tube_od': 1.75, 'tube_direction': [0, 0, 1], 'receivers': [receiver_at(90, 1.75)]},
        StubContext(files_dir=tmp_path),
    )
    assert result['cope_depth']['display'] == '7/8"'
