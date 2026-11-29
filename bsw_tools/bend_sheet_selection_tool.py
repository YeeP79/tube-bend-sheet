"""``tubefab_bend_sheet_from_selection``: the bend sheet for a tube body or sketch path in Fusion.

A body runs the Tube Fabrication command's path (body analysis, cope pages, each coped end run to
its cope's long point); a sketch path runs the Create Bend Sheet command's (SelectionValidator,
BendSheetGenerator). Both end in the shared BendSheetPipeline and summarize like
``tubefab_bend_sheet``, so the numbers match the add-in and the data tool.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from bsw_contract import CallContext, JsonObject, Tool

from ..core.bend_sheet_pipeline import BendSheetPipeline, GenerationResult
from ..core.combined_output import CopePageData, generate_combined_document
from ..models.bend_sheet_params import BendSheetParams
from ..models.notcher import Notcher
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
from .notcher_report import find_notcher, notcher_report
from .tooling import TOOLING_ONE_OF, resolve_tooling
from .units import display_length, precision_arg, unit_config

if TYPE_CHECKING:
    from ..commands.tubeFabrication.body_analyzer import BodyAnalysisResult

DESCRIPTION = (
    "Bend sheet for a tube in the open Fusion design: pick one tube body (or a sketch path's "
    "lines and arcs) by token from fusion_bodies, or use the active selection. Same pipelines "
    "as the add-in's Tube Fabrication / Create Bend Sheet commands, same result as "
    "tubefab_bend_sheet. For a body, each coped end's straight runs to its cope's long point "
    "(receiving tubes must be visible); cope_ends reports each change. With notcher, each cope "
    "template in html_file is followed by its notcher setup sheet and each cope end carries its "
    "notcher check; without it, wrap templates only. Read-only: never changes the design or the "
    "selection."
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
        'notcher': {
            'type': 'string',
            'description': 'Body only: a notcher profile, by id or name (tubefab_notchers). Adds '
            "each cope's notcher setup sheet after its wrap template in html_file, and each "
            "cope end's notcher check (as tubefab_cope_from_selection). Omit for wrap templates "
            'only.',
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


@dataclass(frozen=True, slots=True)
class _BodySheet:
    result: GenerationResult
    travel: str
    pages: list[CopePageData]
    source: JsonObject
    clr: float
    od: float
    analysis: BodyAnalysisResult


def _body_sheet(
    picked: Picked, access: FusionAccess, units: UnitConfig, params: BendSheetParams,
    adjust: bool,
) -> _BodySheet:
    from ..commands.tubeFabrication.fabrication import generate_tube_fabrication

    body = picked.body
    analysis = require_analysis(
        access.analyze(body, units, picked.design if adjust else None), body
    )
    fabrication = generate_tube_fabrication(
        analysis, units, params, BendSheetPipeline(units), adjust_for_copes=adjust,
    )
    return _BodySheet(
        fabrication.result, fabrication.travel_direction, fabrication.cope_pages,
        body_source(body, analysis), analysis.clr, analysis.od, analysis,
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


def _attach_notcher(
    sheet: _BodySheet, notcher: Notcher, units: UnitConfig, precision: int,
    ends: list[JsonObject], ctx: CallContext,
) -> None:
    """Each cope page's notcher sheets (for the HTML) and each end's notcher check."""
    from ..commands.tubeFabrication.fabrication import (
        attach_notcher_sheets,
        available_straight_inches,
    )

    attach_notcher_sheets(sheet.pages, sheet.analysis, notcher, units, precision)
    for page, end in zip(sheet.pages, ends, strict=True):
        end['notcher'] = notcher_report(
            page.cope_result, notcher, units=units, precision=precision, tube_od_in=page.od1,
            receiver_ods_in={tube.name: tube.od for tube in page.receiving},
            available_straight_in=available_straight_inches(page, sheet.analysis, units),
            title=f'{page.tube_name} - {page.end_label}', strip_file=None, ctx=ctx,
        )


def make_bend_sheet_selection_tool(
    profiles_path: Path, access: FusionAccess | None = None, notchers_path: Path | None = None,
) -> Tool:
    """Build the tool.

    Args:
        profiles_path: benders.json, read only when a die_id is given
        access: How to reach Fusion (the real application and analysis by default)
        notchers_path: The notchers.json file, for the notcher option (None: not offered)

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
        notcher_key = args.get('notcher')
        notcher: Notcher | None = None
        if isinstance(notcher_key, str):
            if notchers_path is None:
                raise ValueError('no notcher profiles are available here')
            if picked.body is None:
                raise ValueError('notcher needs a tube body: a sketch path has no copes')
            notcher = find_notcher(notchers_path, notcher_key, ctx)
        pages: list[CopePageData] = []
        model_od: float | None = None
        body_sheet: _BodySheet | None = None
        if picked.body is not None:
            adjust = args.get('adjust_for_copes', True) is not False
            body_sheet = _body_sheet(picked, fusion, units, params, adjust)
            result, travel, pages = body_sheet.result, body_sheet.travel, body_sheet.pages
            source, model_clr, model_od = body_sheet.source, body_sheet.clr, body_sheet.od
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
        ends = [_cope_end(page, precision, units) for page in pages]
        if notcher is not None and body_sheet is not None:
            _attach_notcher(body_sheet, notcher, units, precision, ends, ctx)
        summary['cope_ends'] = ends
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
