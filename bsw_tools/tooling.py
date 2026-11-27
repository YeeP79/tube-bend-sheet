"""Which bender and die a tool works with: a profile from benders.json, or values given inline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..models.units import UnitConfig
from ..storage.profiles import read_profiles
from .values import number

TOOLING_SCHEMA_PROPERTIES = {
    'die_id': {
        'type': 'string',
        'minLength': 1,
        'description': 'A die id from tubefab_benders; its bender supplies min grip.',
    },
    'die': {
        'type': 'object',
        'description': 'Tooling given inline (lengths in `units`), instead of die_id.',
        'properties': {
            'tube_od': {'type': 'number', 'exclusiveMinimum': 0},
            'clr': {'type': 'number', 'exclusiveMinimum': 0},
            'offset': {'type': 'number', 'minimum': 0},
            'min_grip': {'type': 'number', 'minimum': 0},
            'min_tail': {'type': 'number', 'minimum': 0, 'default': 0},
        },
        'required': ['tube_od', 'clr', 'offset', 'min_grip'],
        'additionalProperties': False,
    },
}
"""Schema properties shared by tools that need tooling; pair with TOOLING_ONE_OF."""

TOOLING_ONE_OF = [{'required': ['die_id']}, {'required': ['die']}]


@dataclass(frozen=True)
class Tooling:
    """Bender and die values in display units."""

    bender_name: str
    die_name: str
    bender_id: str
    die_id: str
    tube_od: float
    clr: float
    die_offset: float
    min_grip: float
    min_tail: float
    bender_notes: str = ''
    die_notes: str = ''


def resolve_tooling(args: dict[str, object], units: UnitConfig, profiles_path: Path) -> Tooling:
    """Return the tooling named by ``die_id`` (looked up read-only) or given as ``die``.

    Args:
        args: Tool arguments (validated: exactly one of die_id / die)
        units: Display units
        profiles_path: benders.json, read only when die_id is given

    Returns:
        The tooling, in display units

    Raises:
        ValueError: If die_id matches no die
    """
    inline = args.get('die')
    if isinstance(inline, dict):
        return Tooling(
            bender_name='', die_name='Inline die', bender_id='', die_id='',
            tube_od=number(inline.get('tube_od'), 'die.tube_od'),
            clr=number(inline.get('clr'), 'die.clr'),
            die_offset=number(inline.get('offset'), 'die.offset'),
            min_grip=number(inline.get('min_grip'), 'die.min_grip'),
            min_tail=number(inline.get('min_tail', 0.0), 'die.min_tail'),
        )
    die_id = str(args['die_id'])
    benders, _ = read_profiles(profiles_path)
    to_unit = units.cm_to_unit
    for bender in benders:
        for die in bender.dies:
            if die.id == die_id:
                return Tooling(
                    bender_name=bender.name, die_name=die.name,
                    bender_id=bender.id, die_id=die.id,
                    tube_od=die.tube_od * to_unit, clr=die.clr * to_unit,
                    die_offset=die.offset * to_unit, min_grip=bender.min_grip * to_unit,
                    min_tail=die.min_tail * to_unit,
                    bender_notes=bender.notes, die_notes=die.notes,
                )
    known = ', '.join(f'{die.id} ({die.name})' for bender in benders for die in bender.dies)
    raise ValueError(f"no die with id {die_id!r}; known dies: {known or 'none'}")
