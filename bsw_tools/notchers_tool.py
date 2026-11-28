"""``tubefab_notchers``: the notcher profiles, read-only."""

from __future__ import annotations

from pathlib import Path

from bsw_contract import CallContext, JsonObject, Tool

from ..models.notcher import Notcher, Swing
from ..models.units import UnitConfig
from ..storage.notchers import read_notchers
from .units import UNITS_SCHEMA, from_cm, unit_config

DESCRIPTION = (
    "List the notcher profiles from TubeFabrication's notchers.json: each notcher by brand and "
    "model with its measured geometry (dial convention: 0 = saw parallel to the tube or square; "
    "swing travel and the smallest dial reading that still cuts all the way through, per side; "
    "offset range and centered reading; the pivot's sideways miss; pivot to jaws; tube range; "
    "holesaws owned), in the requested units. Sides are seen from above, standing behind where "
    "the tube feeds in. Read-only. Use a notcher's id or name with the cope tools' notcher option."
)

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {'units': UNITS_SCHEMA},
    'additionalProperties': False,
}


def _swing(swing: Swing) -> JsonObject:
    return {
        'travel': swing.travel,
        'min_cut_through': swing.min_cut_through,
        'measured_with': swing.measured_with,
    }


def notcher_summary(notcher: Notcher, units: UnitConfig) -> JsonObject:
    """One profile, lengths in the caller's units.

    Args:
        notcher: The profile.
        units: The caller's units.

    Returns:
        The profile as a tool result.
    """
    miss = notcher.lateral_miss
    return {
        'id': notcher.id,
        'name': notcher.name,
        'kind': notcher.kind,
        'dial_zero': notcher.dial_zero,
        'dial_step': notcher.dial_step,
        'left': _swing(notcher.left),
        'right': _swing(notcher.right),
        'offset_max': from_cm(notcher.offset_max, units),
        'offset_step': from_cm(notcher.offset_step, units),
        'offset_center_reading': from_cm(notcher.offset_center_reading, units),
        'lateral_miss': None if miss is None else {
            'intercept': from_cm(miss.intercept, units),
            'slope': miss.slope,
            'meaning': 'pivot right of the tube centerline by intercept - slope x tube radius',
        },
        'pivot_to_far_jaw': from_cm(notcher.pivot_to_far_jaw, units),
        'pivot_to_near_jaw': from_cm(notcher.pivot_to_near_jaw, units),
        'tube_od_min': from_cm(notcher.tube_od_min, units),
        'tube_od_max': from_cm(notcher.tube_od_max, units),
        'clamp_on_bend': notcher.clamp_on_bend,
        'holesaws': [
            {'id': s.id, 'diameter': from_cm(s.diameter, units), 'depth': from_cm(s.depth, units),
             'depth_measured': s.depth_measured, 'notes': s.notes}
            for s in notcher.holesaws
        ],
        'notes': notcher.notes,
    }


def make_notchers_tool(notchers_path: Path) -> Tool:
    """Build the tool, reading profiles from ``notchers_path``.

    Args:
        notchers_path: The notchers.json file (injected so tests never read the real one)

    Returns:
        The tool
    """

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        units = unit_config(args)
        notchers, skipped = read_notchers(notchers_path)
        for message in skipped:
            ctx.log(message)
        return {
            'units': units.unit_name,
            'notchers': [notcher_summary(n, units) for n in notchers],
            'skipped': skipped,
        }

    return Tool(name='notchers', description=DESCRIPTION, input_schema=INPUT_SCHEMA, handler=handler)
