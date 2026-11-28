"""``tubefab_bend_sheet``: cut length, bend marks and rotations from straights and bends.

Runs the same BendSheetPipeline as the add-in's Create Bend Sheet command, so the numbers and the
printable sheet match what the add-in produces for the same path and tooling.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from bsw_contract import CallContext, JsonObject, Tool

from ..core.bend_sheet_pipeline import BendSheetPipeline, GenerationResult
from ..core.formatting import format_cut_length, format_length
from ..core.html_generator import generate_html_bend_sheet
from ..models.bend_data import BendData, BendSheetData, StraightSection
from ..models.bend_sheet_params import BendSheetParams
from ..models.types import CUT_ROUNDING_MODES, CutRounding
from .output_files import output_path
from .tooling import TOOLING_ONE_OF, TOOLING_SCHEMA_PROPERTIES, Tooling, resolve_tooling
from .values import number
from .units import RESULT_DECIMALS, UNITS_SCHEMA, display_length, precision_arg, unit_config

TRAVEL_DIRECTION = 'Start to End'
OPPOSITE_DIRECTION = 'End to Start'
MAX_BEND_ANGLE = 180.0
FULL_TURN = 360.0
_NO_VECTOR = (0.0, 0.0, 0.0)  # straights given as lengths have no geometry; the pipeline uses lengths

DESCRIPTION = (
    "Bend sheet for a tube given as straights and bends: cut length, mark positions from the "
    "START end, bend angles and rotations, grip/tail warnings; optionally the printable HTML "
    "sheet. Same pipeline as the add-in's Create Bend Sheet command. Path: straight 1, bend 1, "
    "straight 2, ... (one more straight than bends); straight lengths are tangent to tangent "
    "(a coped end runs to its long point). Rotation is omitted on bend 1. Tooling: die_id from "
    "tubefab_benders, or `die` inline."
)

SHEET_OPTION_PROPERTIES: JsonObject = {
    'units': UNITS_SCHEMA,
    'precision': {
        'type': 'integer',
        'description': 'Display precision: 0/4/8/16/32 (fraction denominator) for inches, '
        '0/1/2/5/10 for mm and cm. Defaults to 1/16" or 0.1 mm.',
    },
    **TOOLING_SCHEMA_PROPERTIES,
    'start_allowance': {
        'type': 'number', 'minimum': 0, 'default': 0,
        'description': 'Extra material at the START end (walked down or trimmed after).',
    },
    'end_allowance': {'type': 'number', 'minimum': 0, 'default': 0},
    'cut_rounding': {
        'type': 'string',
        'enum': list(CUT_ROUNDING_MODES),
        'default': 'nearest',
        'description': 'How the cut length is rounded to the precision: nearest, up (never '
        'short: trim after) or down. Marks are always to the nearest.',
    },
    'add_allowance_with_grip_extension': {'type': 'boolean', 'default': False},
    'add_allowance_with_tail_extension': {'type': 'boolean', 'default': False},
    'html_file': {
        'type': 'string',
        'description': 'Write the printable sheet here (.html). A relative name goes in the '
        "bridge's files directory.",
    },
}
"""Options every bend sheet tool takes (data or selection); pair with TOOLING_ONE_OF."""

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {
        **SHEET_OPTION_PROPERTIES,
        'straights': {
            'type': 'array',
            'minItems': 2,
            'items': {'type': 'number', 'minimum': 0},
            'description': 'Straight lengths in path order, tangent to tangent.',
        },
        'bends': {
            'type': 'array',
            'minItems': 1,
            'items': {
                'type': 'object',
                'properties': {
                    'angle': {'type': 'number', 'exclusiveMinimum': 0, 'maximum': MAX_BEND_ANGLE},
                    'rotation': {
                        'type': ['number', 'null'],
                        'minimum': -FULL_TURN,
                        'maximum': FULL_TURN,
                        'description': 'Degrees to rotate the tube before this bend; omit on bend 1.',
                    },
                },
                'required': ['angle'],
                'additionalProperties': False,
            },
        },
        'component_name': {'type': 'string', 'default': 'Tube'},
    },
    'required': ['straights', 'bends'],
    'oneOf': TOOLING_ONE_OF,
    'additionalProperties': False,
}


def build_path(
    straights: object, bends: object, clr: float
) -> tuple[list[StraightSection], list[BendData]]:
    """Turn the tool's path input into the pipeline's straights and bends.

    Args:
        straights: Straight lengths, display units
        bends: Bend objects with ``angle`` and (after bend 1) ``rotation``
        clr: Die centerline radius, display units (arc length = CLR x angle)

    Returns:
        (straights, bends) as the add-in builds them from a sketch

    Raises:
        ValueError: If the counts do not alternate, bend 1 has a rotation, or a later bend has none
    """
    if not isinstance(straights, list) or not isinstance(bends, list):
        raise ValueError('straights and bends must be lists')
    if len(straights) != len(bends) + 1:
        raise ValueError(
            f"a path is straight, bend, straight, ...: {len(bends)} bend(s) need "
            f"{len(bends) + 1} straights, got {len(straights)}"
        )
    sections = [
        StraightSection(
            index + 1, number(length, f'straight {index + 1}'), _NO_VECTOR, _NO_VECTOR, _NO_VECTOR
        )
        for index, length in enumerate(straights)
    ]
    bend_data: list[BendData] = []
    for index, bend in enumerate(bends):
        if not isinstance(bend, dict):
            raise ValueError(f'bend {index + 1} must be an object')
        angle = number(bend.get('angle'), f'bend {index + 1} angle')
        rotation = bend.get('rotation')
        if index == 0 and rotation is not None:
            raise ValueError('bend 1 has no rotation (it sets the bend plane); omit it')
        if index > 0 and rotation is None:
            raise ValueError(f'bend {index + 1} needs a rotation (0 when it is in the same plane)')
        bend_data.append(BendData(
            number=index + 1,
            angle=angle,
            rotation=None if rotation is None else number(rotation, f'bend {index + 1} rotation'),
            arc_length=clr * math.radians(angle),
        ))
    return sections, bend_data


def cut_rounding_arg(args: JsonObject) -> CutRounding:
    """The ``cut_rounding`` argument (nearest when absent).

    Args:
        args: Tool arguments

    Returns:
        The rounding mode

    Raises:
        ValueError: If it is not one of CUT_ROUNDING_MODES
    """
    value = args.get('cut_rounding', 'nearest')
    for mode in CUT_ROUNDING_MODES:
        if value == mode:
            return mode
    raise ValueError(f"cut_rounding must be one of {', '.join(CUT_ROUNDING_MODES)}, got {value!r}")


def sheet_params(
    args: JsonObject, tooling: Tooling, precision: int, travel_reversed: bool = False
) -> BendSheetParams:
    """The pipeline parameters from a bend sheet tool's options.

    Args:
        args: Tool arguments (allowances and the allowance flags)
        tooling: The resolved bender and die
        precision: Display precision
        travel_reversed: Run the path from its other end (selection tools)

    Returns:
        The parameters
    """
    return BendSheetParams(
        bender_name=tooling.bender_name,
        die_name=tooling.die_name,
        bender_id=tooling.bender_id,
        die_id=tooling.die_id,
        tube_od=tooling.tube_od,
        die_offset=tooling.die_offset,
        min_grip=tooling.min_grip,
        min_tail=tooling.min_tail,
        start_allowance=number(args.get('start_allowance', 0.0), 'start_allowance'),
        end_allowance=number(args.get('end_allowance', 0.0), 'end_allowance'),
        precision=precision,
        travel_reversed=travel_reversed,
        bender_notes=tooling.bender_notes,
        die_notes=tooling.die_notes,
        add_allowance_with_grip_extension=bool(args.get('add_allowance_with_grip_extension')),
        add_allowance_with_tail_extension=bool(args.get('add_allowance_with_tail_extension')),
        cut_rounding=cut_rounding_arg(args),
    )


def sheet_warnings(data: BendSheetData) -> list[str]:
    """Plain-language warnings a fabricator must see, from the sheet data.

    Args:
        data: The generated sheet data

    Returns:
        The warnings, empty when there are none
    """
    units = data.units
    def fmt(value: float) -> str:
        return format_length(value, data.precision, units)

    warnings: list[str] = []
    if data.grip_violations:
        numbers = ', '.join(str(n) for n in data.grip_violations)
        warnings.append(f'Straight(s) {numbers} shorter than the min grip {fmt(data.min_grip)}.')
    if data.extra_material > 0:
        warnings.append(
            f'Grip extended by {fmt(data.extra_material)}: cut it off the START after bending.'
        )
    if data.has_tail_extension:
        warnings.append(
            f'Tail extended by {fmt(data.extra_tail_material)}: cut it off the END after bending.'
        )
    if data.tail_violation:
        warnings.append(f'Last straight is shorter than the min tail {fmt(data.min_tail)}.')
    if data.spring_back_warning:
        warnings.append('Tail extended with no end allowance: check spring back on the last bend.')
    warnings.extend(data.compensation_warnings)
    return warnings


def summarize(data: BendSheetData) -> JsonObject:
    """The tool result: what a fabricator needs, rounded, with display strings.

    Args:
        data: The generated sheet data

    Returns:
        Cut length, offsets, marks and warnings
    """
    units = data.units

    def length(value: float) -> JsonObject:
        return display_length(value, data.precision, units)

    return {
        'units': units.unit_name,
        'precision': data.precision,
        'tooling': {
            'bender': data.bender_name,
            'die': data.die_name,
            'tube_od': round(data.tube_od, RESULT_DECIMALS),
            'clr': round(data.clr, RESULT_DECIMALS),
            'die_offset': round(data.die_offset, RESULT_DECIMALS),
        },
        'cut_length': {
            **length(data.total_cut_length),
            'display': format_cut_length(
                data.total_cut_length, data.precision, units, data.cut_rounding
            ),
            'rounding': data.cut_rounding,
        },
        'centerline': length(data.total_centerline),
        'start_offset': length(data.start_offset),
        'end_offset': length(data.end_offset),
        'marks': [
            {
                'bend': mark.bend_num,
                'from_start': length(mark.mark_position),
                'angle': round(mark.bend_angle, 2),
                'rotation': None if mark.rotation is None else round(mark.rotation, 2),
            }
            for mark in data.mark_positions
        ],
        'warnings': sheet_warnings(data),
    }


def sheet_data(result: GenerationResult) -> BendSheetData:
    """The sheet data of a successful generation.

    Args:
        result: The pipeline's result

    Returns:
        The sheet data

    Raises:
        ValueError: With the pipeline's error and suggestion, when generation failed
    """
    if not result.success or result.data is None:
        hint = f' {result.suggestion}' if result.suggestion else ''
        raise ValueError(f'{result.error}{hint}')
    return result.data


def write_html(
    args: JsonObject, ctx: CallContext, render: Callable[[], str], what: str
) -> str | None:
    """Write the printable page when ``html_file`` is given.

    Args:
        args: Tool arguments (``html_file``, optional)
        ctx: The call context (its files directory takes a relative name)
        render: Builds the HTML; called only when a file is wanted
        what: What the page is, for the log line

    Returns:
        The path written, or None when no file was asked for
    """
    requested = args.get('html_file')
    if not isinstance(requested, str):
        return None
    path = output_path(requested, ctx.files_dir, '.html')
    path.write_text(render(), encoding='utf-8')
    ctx.log(f'{what} written to {path}')
    return str(path)


def make_bend_sheet_tool(profiles_path: Path) -> Tool:
    """Build the tool.

    Args:
        profiles_path: benders.json, read only when a die_id is given

    Returns:
        The tool
    """

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        units = unit_config(args)
        precision = precision_arg(args, units)
        tooling = resolve_tooling(args, units, profiles_path)
        straights, bends = build_path(args.get('straights'), args.get('bends'), tooling.clr)
        result = BendSheetPipeline(units).generate_from_data(
            straights, bends, tooling.clr, False, [tooling.clr],
            sheet_params(args, tooling, precision),
            str(args.get('component_name', 'Tube')),
            TRAVEL_DIRECTION, OPPOSITE_DIRECTION, False, False,
        )
        data = sheet_data(result)
        summary = summarize(data)
        summary['html_file'] = write_html(
            args, ctx, lambda: generate_html_bend_sheet(data), 'bend sheet'
        )
        return summary

    return Tool(
        name='bend_sheet',
        description=DESCRIPTION,
        input_schema=INPUT_SCHEMA,
        handler=handler,
    )
