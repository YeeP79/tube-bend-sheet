"""``tubefab_benders``: the bender and die profiles, read-only."""

from __future__ import annotations

from pathlib import Path

from bsw_contract import CallContext, JsonObject, Tool

from ..models.bender import Bender, Die
from ..models.units import UnitConfig
from ..storage.profiles import read_profiles
from .units import UNITS_SCHEMA, from_cm, unit_config

DESCRIPTION = (
    "List the bender profiles and their dies from TubeFabrication's benders.json "
    "(the same profiles the add-in's Manage Benders dialog edits): bender min grip, and per "
    "die the tube OD, CLR, die offset and min tail, in the requested units. Read-only. Use "
    "the die ids with tubefab_bend_sheet."
)

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {'units': UNITS_SCHEMA},
    'additionalProperties': False,
}


def _die_summary(die: Die, units: UnitConfig) -> JsonObject:
    return {
        'id': die.id,
        'name': die.name,
        'tube_od': from_cm(die.tube_od, units),
        'clr': from_cm(die.clr, units),
        'offset': from_cm(die.offset, units),
        'min_tail': from_cm(die.min_tail, units),
        'notes': die.notes,
    }


def _bender_summary(bender: Bender, units: UnitConfig) -> JsonObject:
    return {
        'id': bender.id,
        'name': bender.name,
        'min_grip': from_cm(bender.min_grip, units),
        'notes': bender.notes,
        'dies': [_die_summary(die, units) for die in bender.dies],
    }


def make_benders_tool(profiles_path: Path) -> Tool:
    """Build the tool, reading profiles from ``profiles_path``.

    Args:
        profiles_path: The benders.json file (injected so tests never read the real one)

    Returns:
        The tool
    """

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        units = unit_config(args)
        benders, skipped = read_profiles(profiles_path)
        for message in skipped:
            ctx.log(message)
        return {
            'units': units.unit_name,
            'benders': [_bender_summary(bender, units) for bender in benders],
            'skipped': skipped,
        }

    return Tool(
        name='benders',
        description=DESCRIPTION,
        input_schema=INPUT_SCHEMA,
        handler=handler,
    )
