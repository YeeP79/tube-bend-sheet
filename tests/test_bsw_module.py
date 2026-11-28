"""Tests for the BuildsheetWorksBridge module (bsw_module.py and bsw_tools/)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from bsw_contract import check_module
from bsw_contract.testing import StubContext

import TubeFabrication.bsw_module as bsw_module
from TubeFabrication.bsw_tools import build_tools
from TubeFabrication.bsw_tools.benders_tool import make_benders_tool
from TubeFabrication.bsw_tools.units import from_cm, unit_config
from TubeFabrication.models.units import UnitConfig
from TubeFabrication.storage.profiles import (
    ProfileLoadError,
    parse_profile_data,
    read_profiles,
)

ADDIN_ROOT = Path(bsw_module.__file__).parent


def ctx(tmp_path: Path | None = None) -> StubContext:
    return StubContext(files_dir=tmp_path or Path('/nonexistent'))


def write_profiles(path: Path, benders: list[dict[str, object]]) -> Path:
    path.write_text(json.dumps({'version': '1.0', 'benders': benders}), encoding='utf-8')
    return path


DIE_175 = {
    'id': 'd1', 'name': '1.75 x 5.5', 'tube_od': 4.445, 'clr': 13.97,
    'offset': 1.80086, 'min_tail': 16.51, 'notes': '',
}
JD2 = {'id': 'b1', 'name': 'JD2', 'min_grip': 9.525, 'dies': [DIE_175], 'notes': 'shop'}


# -- The contract ---------------------------------------------------------------


class TestContract:
    def test_module_meets_the_contract(self):
        manifest = check_module(bsw_module)
        assert manifest.module == 'tubefab'
        assert [tool.name for tool in manifest.tools] == [
            'benders', 'notchers', 'bend_sheet', 'cope_template',
            'bend_sheet_from_selection', 'cope_from_selection',
        ]

    def test_only_the_selection_tools_need_fusion(self):
        manifest = check_module(bsw_module)
        assert {tool.name for tool in manifest.tools if tool.needs_fusion} == {
            'bend_sheet_from_selection', 'cope_from_selection',
        }

    def test_the_addin_itself_never_needs_the_contract(self):
        """Fusion loads TubeFabrication without bsw_contract; only a bridge host imports bsw_module."""
        code = (
            "import sys; sys.modules['bsw_contract'] = None; "
            f"sys.path.insert(0, {str(ADDIN_ROOT.parent)!r}); "
            "import TubeFabrication, TubeFabrication.core, TubeFabrication.storage; "
            "print('bsw_module' in sys.modules or 'TubeFabrication.bsw_module' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, '-c', code], capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == 'False'

    def test_version_comes_from_the_addin_manifest(self):
        manifest = json.loads((ADDIN_ROOT / 'TubeFabrication.manifest').read_text(encoding='utf-8'))
        assert bsw_module.describe()['version'] == manifest['version']

    def test_unknown_tool_is_a_value_error(self):
        with pytest.raises(ValueError, match="no tool named 'nope'"):
            bsw_module.call('nope', {}, ctx())

    def test_build_tools_reads_from_the_given_root(self, tmp_path: Path):
        (tmp_path / 'resources').mkdir()
        write_profiles(tmp_path / 'resources' / 'benders.json', [JD2])
        tools = {tool.name: tool for tool in build_tools(tmp_path)}
        result = tools['benders'].handler({}, ctx())
        assert [bender['name'] for bender in result['benders']] == ['JD2']


class TestBendersTool:
    def test_converts_to_inches_by_default(self, tmp_path: Path):
        tool = make_benders_tool(write_profiles(tmp_path / 'benders.json', [JD2]))
        result = tool.handler({}, ctx())
        assert result['units'] == 'in'
        bender = result['benders'][0]
        assert bender['min_grip'] == 3.75
        assert bender['notes'] == 'shop'
        die = bender['dies'][0]
        assert (die['tube_od'], die['clr'], die['min_tail']) == (1.75, 5.5, 6.5)
        assert die['offset'] == 0.709  # 1.80086 cm, the JD2 1.75 die
        assert result['skipped'] == []

    def test_metric_units(self, tmp_path: Path):
        tool = make_benders_tool(write_profiles(tmp_path / 'benders.json', [JD2]))
        die = tool.handler({'units': 'mm'}, ctx())['benders'][0]['dies'][0]
        assert (die['tube_od'], die['clr'], die['offset']) == (44.45, 139.7, 18.0086)

    def test_invalid_bender_is_skipped_and_logged(self, tmp_path: Path):
        broken = {'id': 'b2', 'name': 'Broken'}  # no min_grip
        tool = make_benders_tool(write_profiles(tmp_path / 'benders.json', [JD2, broken]))
        context = ctx()
        result = tool.handler({}, context)
        assert [bender['name'] for bender in result['benders']] == ['JD2']
        assert len(result['skipped']) == 1
        assert 'index 1' in result['skipped'][0]
        assert context.messages == result['skipped']

    def test_bender_without_dies(self, tmp_path: Path):
        bare = {'id': 'b3', 'name': 'Bare', 'min_grip': 15.24}
        tool = make_benders_tool(write_profiles(tmp_path / 'benders.json', [bare]))
        assert tool.handler({}, ctx())['benders'][0]['dies'] == []

    def test_missing_file_is_an_error_and_writes_nothing(self, tmp_path: Path):
        path = tmp_path / 'benders.json'
        tool = make_benders_tool(path)
        with pytest.raises(ProfileLoadError, match='Failed to read'):
            tool.handler({}, ctx())
        assert not path.exists()

    def test_corrupt_file_is_an_error_and_is_not_overwritten(self, tmp_path: Path):
        path = tmp_path / 'benders.json'
        path.write_text('{corrupt', encoding='utf-8')
        with pytest.raises(ProfileLoadError, match='not valid JSON'):
            make_benders_tool(path).handler({}, ctx())
        assert path.read_text(encoding='utf-8') == '{corrupt'

    def test_bad_units(self, tmp_path: Path):
        tool = make_benders_tool(write_profiles(tmp_path / 'benders.json', [JD2]))
        with pytest.raises(ValueError, match='units must be one of'):
            tool.handler({'units': 'ft'}, ctx())

    def test_schema_rejects_unknown_arguments(self):
        tool = make_benders_tool(Path('unused'))
        assert tool.input_schema['additionalProperties'] is False
        assert tool.read_only is True

    def test_real_profiles_load(self):
        """The shipped benders.json parses (guards against a bad edit to it)."""
        result = bsw_module.call('benders', {}, ctx())
        assert result['benders'], 'resources/benders.json has no benders'
        assert result['skipped'] == []


# -- Units -------------------------------------------------------------------------


class TestUnits:
    def test_default_is_inches(self):
        assert unit_config({}).unit_name == 'in'

    @pytest.mark.parametrize('name', ['in', 'mm', 'cm'])
    def test_supported(self, name: str):
        assert unit_config({'units': name}).unit_name == name

    @pytest.mark.parametrize('name', ['ft', 'm', '', 'IN', None, 2.54])
    def test_unsupported(self, name: object):
        with pytest.raises(ValueError, match='units must be one of'):
            unit_config({'units': name})

    def test_from_cm_rounds(self):
        inches = UnitConfig.from_unit_name('in')
        assert from_cm(2.54, inches) == 1.0
        assert from_cm(1.0, inches) == 0.3937
        assert from_cm(0.0, inches) == 0.0


class TestUnitConfigFromName:
    @pytest.mark.parametrize(
        ('name', 'factor', 'metric'),
        [('in', 1 / 2.54, False), ('ft', 1 / 30.48, False), ('mm', 10.0, True),
         ('cm', 1.0, True), ('m', 0.01, True)],
    )
    def test_known_units(self, name: str, factor: float, metric: bool):
        config = UnitConfig.from_unit_name(name)
        assert config.unit_name == name
        assert config.cm_to_unit == pytest.approx(factor)
        assert config.is_metric is metric

    @pytest.mark.parametrize('name', ['', 'inch', 'yd', 'MM'])
    def test_unknown_unit(self, name: str):
        with pytest.raises(ValueError, match='Unsupported unit system'):
            UnitConfig.from_unit_name(name)


# -- Read-only profile parsing --------------------------------------------------------


class TestReadProfiles:
    @pytest.mark.parametrize(
        ('data', 'fragment'),
        [
            ([], 'expected JSON object'),
            ({}, "missing 'benders'"),
            ({'version': '9.9', 'benders': []}, 'Unsupported profile schema version'),
            ({'benders': {}}, "'benders' must be a list"),
        ],
    )
    def test_bad_structure(self, data: object, fragment: str):
        with pytest.raises(ProfileLoadError, match=fragment):
            parse_profile_data(data)

    def test_legacy_file_without_version(self):
        benders, skipped = parse_profile_data({'benders': [JD2]})
        assert [bender.name for bender in benders] == ['JD2']
        assert skipped == []

    def test_empty_benders(self):
        assert parse_profile_data({'version': '1.0', 'benders': []}) == ([], [])

    def test_read_profiles_roundtrip(self, tmp_path: Path):
        benders, _ = read_profiles(write_profiles(tmp_path / 'b.json', [JD2]))
        assert benders[0].dies[0].clr == 13.97

    def test_read_profiles_directory_is_an_error(self, tmp_path: Path):
        with pytest.raises(ProfileLoadError, match='Failed to read'):
            read_profiles(tmp_path)
