"""``tubefab_cope_template``: notcher settings and the 1:1 wrap template for a coped tube end.

Calls the add-in's cope core (calculate_cope, generate_cope_svg) unchanged, so its conventions
hold: the saddle formula is the source of truth, the printed profile is reflected for wrapping
outside-surface-out, depth is measured from the long point, and the seam falls in the widest gap.
"""

from __future__ import annotations

from pathlib import Path

from bsw_contract import CallContext, JsonObject, Tool

from ..core.cope_math import calculate_cope
from ..core.cope_template import apex_from_ref, cope_depth, generate_cope_svg
from ..models.cope_data import CopePass, CopeResult, ReceivingTube
from ..models.types import Vector3D
from ..models.units import UnitConfig
from .notcher_report import NOTCHER_PROPERTIES, find_notcher, notcher_report
from .output_files import output_path
from .units import UNITS_SCHEMA, display_length, precision_arg, unit_config
from .values import number

CM_PER_INCH = 2.54
TEMPLATE_UNIT = '"'
"""The template is drawn 1:1 in inches, so the cope is computed in inches."""

VECTOR_SCHEMA: JsonObject = {
    'type': 'array',
    'items': {'type': 'number'},
    'minItems': 3,
    'maxItems': 3,
}

DESCRIPTION = (
    "Cope a tube end where it meets one or more receiving tubes: notcher angle (offset from "
    "square, 0 = T-joint; saw_to_tube_angle is the same setting for dials that read 0 with the "
    "saw parallel to the tube, like the VersaNotcher) and rotation mark (clockwise from REF "
    "looking at the tube end) per pass, method (A single pass / B multi-pass "
    "/ C shallow receiver), depth from the long point, warnings, and optionally the printable 1:1 "
    "wrap template (.svg). Geometry as vectors in any frame: tube_direction points along the tube "
    "INTO the joint; each receiver has an OD and its axis; reference is the back-of-bend direction "
    "(the REF line), omitted for a straight tube. Give tube_point (on the coped tube's "
    "centerline, e.g. its modeled end) and each receiver's origin (a point on its centerline) "
    "to place them: offset (non-crossing) joints are then exact and the result has the long "
    "point's position. Without positions every centerline is taken to cross at the joint. "
    "Same calculation as the add-in."
)

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {
        'units': UNITS_SCHEMA,
        'precision': {'type': 'integer', 'description': 'Display precision, as tubefab_bend_sheet.'},
        'tube_od': {'type': 'number', 'exclusiveMinimum': 0},
        'tube_direction': {
            **VECTOR_SCHEMA,
            'description': 'Along the coped tube, pointing into the joint.',
        },
        'reference': {
            **VECTOR_SCHEMA,
            'description': 'Back of the nearest bend (the REF line). Omit for a straight tube.',
        },
        'tube_point': {
            **VECTOR_SCHEMA,
            'description': "A point on the coped tube's centerline (e.g. its modeled end). With "
            "every receiver's origin, places the tubes: exact for offset joints, and long_point "
            'says where the tube must end.',
        },
        'receivers': {
            'type': 'array',
            'minItems': 1,
            'items': {
                'type': 'object',
                'properties': {
                    'od': {'type': 'number', 'exclusiveMinimum': 0},
                    'axis': VECTOR_SCHEMA,
                    'origin': {**VECTOR_SCHEMA, 'description': 'A point on its centerline.'},
                    'name': {'type': 'string'},
                },
                'required': ['od', 'axis'],
                'additionalProperties': False,
            },
        },
        'tube_name': {'type': 'string', 'default': 'Tube'},
        'node_label': {'type': 'string', 'default': ''},
        'location': {'type': 'string', 'default': ''},
        'waste_side': {
            'type': 'string',
            'enum': ['top', 'bottom'],
            'default': 'top',
            'description': 'top: template edge flush with the tube end; bottom: setback (reusable).',
        },
        'svg_file': {
            'type': 'string',
            'description': "Write the 1:1 wrap template here (.svg). A relative name goes in the "
            "bridge's files directory.",
        },
        **NOTCHER_PROPERTIES,
        'available_straight': {
            'type': 'number',
            'minimum': 0,
            'description': "With notcher: straight tube from the cope's long point to the first "
            "bend's tangent, checked against what the notcher's jaws need. Omit for a straight "
            'tube or when unknown.',
        },
    },
    'required': ['tube_od', 'tube_direction', 'receivers'],
    'additionalProperties': False,
}


def vector(value: object, what: str) -> Vector3D:
    """Return a 3-number list as a vector.

    Args:
        value: The argument value
        what: Its name, for the error

    Returns:
        The vector

    Raises:
        ValueError: If it is not three numbers
    """
    if not isinstance(value, list) or len(value) != 3:  # noqa: PLR2004 - x, y, z
        raise ValueError(f'{what} must be three numbers [x, y, z], got {value!r}')
    x, y, z = (number(item, what) for item in value)
    return (x, y, z)


def _inches_per_unit(units: UnitConfig) -> float:
    return 1.0 / (CM_PER_INCH * units.cm_to_unit)


def _scaled(point: Vector3D, factor: float) -> Vector3D:
    return (point[0] * factor, point[1] * factor, point[2] * factor)


def _receivers(raw: object, to_inches: float) -> list[ReceivingTube]:
    if not isinstance(raw, list) or not raw:
        raise ValueError('receivers must be a non-empty list')
    receivers: list[ReceivingTube] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ValueError(f'receiver {index + 1} must be an object')
        name = item.get('name')
        origin = item.get('origin')
        receivers.append(ReceivingTube(
            vector=vector(item.get('axis'), f'receiver {index + 1} axis'),
            od=number(item.get('od'), f'receiver {index + 1} od') * to_inches,
            name=name if isinstance(name, str) and name else f'Receiver {index + 1}',
            origin=None if origin is None else _scaled(
                vector(origin, f'receiver {index + 1} origin'), to_inches
            ),
        ))
    return receivers


def summarize(result: CopeResult, units: UnitConfig, precision: int) -> JsonObject:
    """The tool result: the notcher setup and template facts, in the caller's units.

    Args:
        result: The cope calculation, in inches
        units: The caller's units
        precision: Display precision

    Returns:
        Method, passes, depth, apex and warnings
    """
    from_inches = CM_PER_INCH * units.cm_to_unit

    def length(inches: float) -> JsonObject:
        return display_length(inches * from_inches, precision, units)

    def cope_pass(item: CopePass) -> JsonObject:
        return {
            'receiver': item.receiver_name,
            'notcher_angle': round(item.notcher_angle, 2),
            'saw_to_tube_angle': round(90.0 - item.notcher_angle, 2),
            'rotation_mark': round(item.rotation_mark, 1),
            'plunge_depth': length(item.plunge_depth),
            'holesaw_depth_required': length(item.holesaw_depth_required),
            'holesaw_warning': item.holesaw_warning,
            'pass_through': item.is_pass_through,
            'dominant': item.dominant,
            'axis_offset': length(item.axis_offset),
            'axis_offset_direction': item.axis_offset_direction,
        }

    return {
        'units': units.unit_name,
        'method': result.method,
        'method_description': result.method_description,
        'multi_pass': result.is_multi_pass,
        'passes': [cope_pass(item) for item in result.passes],
        'cope_depth': length(cope_depth(result.z_profile)),
        'long_point': None if result.long_point is None else length(result.long_point),
        'overhang_degrees': len(result.overhang_degrees),
        'apex_deg_from_ref': apex_from_ref(result),
        'has_bend_reference': result.has_bend_reference,
        'reference_description': result.reference_description,
        'warnings': list(result.warnings),
        'warnings_units': 'in',
    }


def make_cope_tool(notchers_path: Path | None = None) -> Tool:
    """Build the tool.

    Args:
        notchers_path: The notchers.json file, for the notcher option (None: not offered)

    Returns:
        The tool
    """

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        units = unit_config(args)
        precision = precision_arg(args, units)
        to_inches = _inches_per_unit(units)
        od_in = number(args.get('tube_od'), 'tube_od') * to_inches
        reference_raw = args.get('reference')
        reference = None if reference_raw is None else vector(reference_raw, 'reference')
        point_raw = args.get('tube_point')
        tube_point = None if point_raw is None else _scaled(vector(point_raw, 'tube_point'), to_inches)
        receivers = _receivers(args.get('receivers'), to_inches)
        result = calculate_cope(
            v1=vector(args.get('tube_direction'), 'tube_direction'),
            od1=od_in,
            receiving_tubes=receivers,
            reference_vector=reference,
            unit_label=TEMPLATE_UNIT,
            tube_point=tube_point,
        )
        summary = summarize(result, units, precision)
        summary['svg_file'] = None
        requested = args.get('svg_file')
        if isinstance(requested, str):
            waste_side = 'bottom' if args.get('waste_side') == 'bottom' else 'top'
            svg = generate_cope_svg(
                result,
                od_in,
                str(args.get('tube_name', 'Tube')),
                str(args.get('node_label', '')),
                has_bends=reference is not None,
                location=str(args.get('location', '')),
                waste_side=waste_side,
            )
            path: Path = output_path(requested, ctx.files_dir, '.svg')
            path.write_text(svg, encoding='utf-8')
            ctx.log(f'cope template written to {path}')
            summary['svg_file'] = str(path)
        notcher_key = args.get('notcher')
        if isinstance(notcher_key, str):
            if notchers_path is None:
                raise ValueError('no notcher profiles are available here')
            straight = args.get('available_straight')
            strip = args.get('strip_svg_file')
            summary['notcher'] = notcher_report(
                result, find_notcher(notchers_path, notcher_key, ctx),
                units=units, precision=precision, tube_od_in=od_in,
                receiver_ods_in={r.name: r.od for r in receivers},
                available_straight_in=None if straight is None
                else number(straight, 'available_straight') * to_inches,
                title=' - '.join(
                    part for part in (str(args.get('tube_name', 'Tube')),
                                      str(args.get('node_label', ''))) if part
                ),
                strip_file=strip if isinstance(strip, str) else None,
                ctx=ctx,
            )
        elif isinstance(args.get('strip_svg_file'), str):
            raise ValueError('strip_svg_file needs a notcher')
        return summary

    return Tool(
        name='cope_template',
        description=DESCRIPTION,
        input_schema=INPUT_SCHEMA,
        handler=handler,
    )
