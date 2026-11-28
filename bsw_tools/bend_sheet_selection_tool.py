"""``tubefab_bend_sheet_from_selection``: the bend sheet for a tube body or sketch path in Fusion.

A body runs the Tube Fabrication command's path (body analysis, cope pages, each coped end run to
its cope's long point); a sketch path runs the Create Bend Sheet command's (SelectionValidator,
BendSheetGenerator). Both end in the shared BendSheetPipeline and summarize like
``tubefab_bend_sheet``, so the numbers match the add-in and the data tool.
"""

from __future__ import annotations

from pathlib import Path

from bsw_contract import CallContext, JsonObject, Tool

from ..core.bend_sheet_pipeline import BendSheetPipeline, GenerationResult
from ..core.combined_output import CopePageData, generate_combined_document
from ..models.bend_sheet_params import BendSheetParams
from ..models.units import UnitConfig
from .bend_sheet_tool import (
    SHEET_OPTION_PROPERTIES,
    sheet_data,
    sheet_params,
    summarize,
    write_html,
)
from .selection import (
    SOURCE_SCHEMA_PROPERTIES,
    FusionAccess,
    Picked,
    body_source,
    pick,
    require_analysis,
    tooling_warnings,
)
from .tooling import TOOLING_ONE_OF, resolve_tooling
from .units import display_length, precision_arg, unit_config

DESCRIPTION = (
    "Bend sheet for a tube in the open Fusion design: pick one tube body (or a sketch path's "
    "lines and arcs) by token from fusion_bodies, or use the active selection. Same pipelines "
    "as the add-in's Tube Fabrication / Create Bend Sheet commands, same result as "
    "tubefab_bend_sheet. For a body, each coped end's straight runs to its cope's long point "
    "(receiving tubes must be visible); cope_ends reports each change. Read-only: never changes "
    "the design or the selection."
)

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {
        **SOURCE_SCHEMA_PROPERTIES,
        **SHEET_OPTION_PROPERTIES,
        'reverse': {
            'type': 'boolean',
            'default': False,
            'description': 'Run the sheet from the other end (travel_direction says which way).',
        },
        'adjust_for_copes': {
            'type': 'boolean',
            'default': True,
            'description': "Body only: run each coped end's straight to its cope's long point, "
            'as the Tube Fabrication command does. False: tangent lengths as modeled.',
        },
    },
    'oneOf': TOOLING_ONE_OF,
    'additionalProperties': False,
}


def _body_sheet(
    picked: Picked, access: FusionAccess, units: UnitConfig, params: BendSheetParams,
    adjust: bool,
) -> tuple[GenerationResult, str, list[CopePageData], JsonObject, float, float | None]:
    from ..commands.tubeFabrication.fabrication import generate_tube_fabrication

    body = picked.body
    analysis = require_analysis(
        access.analyze(body, units, picked.design if adjust else None), body
    )
    fabrication = generate_tube_fabrication(
        analysis, units, params, BendSheetPipeline(units), adjust_for_copes=adjust,
    )
    return (
        fabrication.result, fabrication.travel_direction, fabrication.cope_pages,
        body_source(body, analysis), analysis.clr, analysis.od,
    )


def _sketch_sheet(
    picked: Picked, units: UnitConfig, params: BendSheetParams
) -> tuple[GenerationResult, str, JsonObject, float]:
    from ..commands.createBendSheet.bend_sheet_generator import BendSheetGenerator
    from ..commands.createBendSheet.selection_sheet import generate_sketch_sheet
    from ..commands.createBendSheet.selection_validator import SelectionValidator

    selection = SelectionValidator(units).validate_entities(picked.entities)
    if not selection.is_valid:
        raise ValueError(
            'the picked entities are neither a tube body nor a sketch path: '
            f'{selection.error_message}'
        )
    sheet = generate_sketch_sheet(selection, params, BendSheetGenerator(units))
    source: JsonObject = {
        'kind': 'sketch_path',
        'component': selection.component_name,
        'lines': len(selection.lines),
        'arcs': len(selection.arcs),
    }
    return sheet.result, sheet.travel_direction, source, selection.detected_clr


def _cope_end(page: CopePageData, precision: int, units: UnitConfig) -> JsonObject:
    adjustment = page.length_adjustment
    return {
        'end': page.end_label,
        'letter': page.end_letter,
        'side': page.end_side,
        'path_end': page.path_end,
        'length_adjustment': (
            None if adjustment is None else display_length(adjustment, precision, units)
        ),
        'notes': list(page.notes),
    }


def make_bend_sheet_selection_tool(
    profiles_path: Path, access: FusionAccess | None = None
) -> Tool:
    """Build the tool.

    Args:
        profiles_path: benders.json, read only when a die_id is given
        access: How to reach Fusion (the real application and analysis by default)

    Returns:
        The tool
    """
    fusion = access or FusionAccess()

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        units = unit_config(args)
        precision = precision_arg(args, units)
        tooling = resolve_tooling(args, units, profiles_path)
        params = sheet_params(args, tooling, precision, travel_reversed=args.get('reverse') is True)
        picked = pick(fusion, args)
        pages: list[CopePageData] = []
        model_od: float | None = None
        if picked.body is not None:
            adjust = args.get('adjust_for_copes', True) is not False
            result, travel, pages, source, model_clr, model_od = _body_sheet(
                picked, fusion, units, params, adjust,
            )
        else:
            result, travel, source, model_clr = _sketch_sheet(picked, units, params)
        data = sheet_data(result)
        summary = summarize(data)
        summary['warnings'] = [
            *tooling_warnings(tooling, units, model_clr, model_od),
            *summary['warnings'],  # type: ignore[misc]  # summarize returns a list here
        ]
        summary['source'] = source
        summary['travel_direction'] = travel
        summary['cope_ends'] = [_cope_end(page, precision, units) for page in pages]
        summary['html_file'] = write_html(
            args, ctx, lambda: generate_combined_document(data, pages), 'bend sheet'
        )
        return summary

    return Tool(
        name='bend_sheet_from_selection',
        description=DESCRIPTION,
        input_schema=INPUT_SCHEMA,
        handler=handler,
        needs_fusion=True,
    )
