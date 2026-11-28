"""``tubefab_cope_from_selection``: the cope at each end of a tube body in Fusion.

Runs the Tube Fabrication command's cope path (body analysis, receiving tubes at each end,
build_cope_pages) and summarizes each end like ``tubefab_cope_template``, so the conventions
hold: the saddle formula is the truth, the printed profile is reflected, depth is measured from
the long point, the seam goes in the widest gap. Computed in inches (the template is 1:1
inches); results are in the caller's units.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from bsw_contract import CallContext, JsonObject, Tool

from ..core.combined_output import CopePageData, cope_page_svg
from ..core.cope_template import printed_profile
from ..models.units import UnitConfig
from .cope_tool import CM_PER_INCH, summarize
from .notcher_report import NOTCHER_PROPERTIES, find_notcher, notcher_report
from .output_files import output_path
from .selection import SOURCE_SCHEMA_PROPERTIES, FusionAccess, body_source, pick, require_analysis
from .units import RESULT_DECIMALS, UNITS_SCHEMA, display_length, precision_arg, unit_config

if TYPE_CHECKING:
    from ..commands.tubeFabrication.body_analyzer import BodyAnalysisResult

TEMPLATE_UNITS = 'in'
"""The template is drawn 1:1 in inches, so the body is analysed in inches."""

DESCRIPTION = (
    "Cope templates for a tube body in the open Fusion design: pick the body by token from "
    "fusion_bodies, or use the active selection. Finds the receiving tubes at each end (they "
    "must be visible) and returns, per coped end, its letter (A = the bend sheet's START end, "
    "with the same reverse), the side it lies on from the design's ViewCube (Right, Top Front; "
    "+X when the ViewCube cannot be read), and what tubefab_cope_template returns (notcher "
    "angle and rotation per pass, method, depth from the long point, apex, warnings) plus the "
    "cut-length change that runs the tube to the long point. Optionally the printed depth "
    "profile and the 1:1 wrap templates (.svg). Read-only: never changes the design or the "
    "selection."
)

INPUT_SCHEMA: JsonObject = {
    'type': 'object',
    'properties': {
        **SOURCE_SCHEMA_PROPERTIES,
        'units': UNITS_SCHEMA,
        'precision': {'type': 'integer', 'description': 'Display precision, as tubefab_bend_sheet.'},
        'waste_side': {
            'type': 'string',
            'enum': ['top', 'bottom'],
            'default': 'top',
            'description': 'top: template edge flush with the tube end; bottom: setback (reusable).',
        },
        'reverse': {
            'type': 'boolean',
            'default': False,
            'description': 'As tubefab_bend_sheet_from_selection: the path\'s other end is '
            'START, so it is End A.',
        },
        'include_profile': {
            'type': 'boolean',
            'default': False,
            'description': 'Add each end\'s printed depth profile: 360 values, index = degrees '
            'from REF left to right on the wrapped template (reflected), depth from the long point.',
        },
        **NOTCHER_PROPERTIES,
        'svg_file': {
            'type': 'string',
            'description': 'Write each end\'s 1:1 wrap template: NAME-A.svg and NAME-B.svg. '
            "A relative name goes in the bridge's files directory.",
        },
    },
    'additionalProperties': False,
}


def _end(
    page: CopePageData, units: UnitConfig, precision: int, include_profile: bool
) -> JsonObject:
    from_inches = CM_PER_INCH * units.cm_to_unit
    adjustment = page.length_adjustment
    end: JsonObject = {
        'end': page.end_label,
        'letter': page.end_letter,
        'side': page.end_side,
        'path_end': page.path_end,
        **summarize(page.cope_result, units, precision),
        'length_adjustment': (
            None if adjustment is None
            else display_length(adjustment * from_inches, precision, units)
        ),
        'notes': list(page.notes),
        'notes_units': TEMPLATE_UNITS,
    }
    del end['units']
    if include_profile:
        end['profile'] = [
            round(depth * from_inches, RESULT_DECIMALS)
            for depth in printed_profile(page.cope_result)
        ]
    return end


def _write_svgs(requested: str, pages: list[CopePageData], ctx: CallContext) -> list[str]:
    base = output_path(requested, ctx.files_dir, '.svg')
    written: list[str] = []
    for page in pages:
        path = base.with_name(f'{base.stem}-{page.end_letter or page.path_end}.svg')
        path.write_text(cope_page_svg(page), encoding='utf-8')
        ctx.log(f'cope template ({page.end_label}) written to {path}')
        written.append(str(path))
    return written


def _available_straight(analysis: BodyAnalysisResult, page: CopePageData) -> float | None:
    """Straight tube from this end's long point to the first bend's tangent (inches).

    None for a tube with no bends (the whole tube is straight); 0 when the end finishes in a bend.
    """
    if not analysis.bends:
        return None
    at_start = page.path_end == 'start'
    if analysis.starts_with_bend if at_start else analysis.ends_with_bend:
        return 0.0
    straight = analysis.straights[0 if at_start else -1].length
    return max(0.0, straight + (page.length_adjustment or 0.0))


def _strip_name(requested: str, letter: str) -> str:
    """NAME.svg -> NAME-A.svg for End A's strip."""
    path = Path(requested)
    return str(path.with_name(f'{path.stem}-{letter}{path.suffix}'))


def make_cope_selection_tool(
    access: FusionAccess | None = None, notchers_path: Path | None = None,
) -> Tool:
    """Build the tool.

    Args:
        access: How to reach Fusion (the real application and analysis by default)
        notchers_path: The notchers.json file, for the notcher option (None: not offered)

    Returns:
        The tool
    """
    fusion = access or FusionAccess()

    def handler(args: JsonObject, ctx: CallContext) -> JsonObject:
        from ..commands.tubeFabrication.body_analyzer import build_cope_pages

        units = unit_config(args)
        precision = precision_arg(args, units)
        picked = pick(fusion, args)
        if picked.body is None:
            raise ValueError(
                'pick a tube body: a cope comes from the body and the tubes it meets '
                '(a sketch path has no receiving tubes)'
            )
        inches = UnitConfig.from_unit_name(TEMPLATE_UNITS)
        analysis = require_analysis(fusion.analyze(picked.body, inches, picked.design), picked.body)
        waste_side = 'bottom' if args.get('waste_side') == 'bottom' else 'top'
        reverse = args.get('reverse') is True
        pages = build_cope_pages(analysis, inches, waste_side=waste_side, travel_reversed=reverse)
        if reverse:
            pages = pages[::-1]
        from_inches = CM_PER_INCH * units.cm_to_unit
        source = body_source(picked.body, analysis)
        for key in ('tube_od', 'wall', 'clr'):
            value = source[key]
            if isinstance(value, float):
                source[key] = round(value * from_inches, RESULT_DECIMALS)
        include_profile = args.get('include_profile') is True
        requested = args.get('svg_file')
        ends = [_end(page, units, precision, include_profile) for page in pages]
        notcher_key = args.get('notcher')
        strip = args.get('strip_svg_file')
        if isinstance(notcher_key, str):
            if notchers_path is None:
                raise ValueError('no notcher profiles are available here')
            notcher = find_notcher(notchers_path, notcher_key, ctx)
            for page, end in zip(pages, ends, strict=True):
                end['notcher'] = notcher_report(
                    page.cope_result, notcher, units=units, precision=precision,
                    tube_od_in=page.od1,
                    receiver_ods_in={r.name: r.od for r in page.receiving},
                    available_straight_in=_available_straight(analysis, page),
                    title=f'{page.tube_name} - {page.end_label}',
                    strip_file=None if not isinstance(strip, str)
                    else _strip_name(strip, page.end_letter or page.path_end),
                    ctx=ctx,
                )
        elif isinstance(strip, str):
            raise ValueError('strip_svg_file needs a notcher')
        return {
            'units': units.unit_name,
            'source': source,
            'ends': ends,
            'notes': [] if pages else [
                'No coped end: no receiving tube found at either end. Connecting tubes must be '
                'visible and meet the tube end.'
            ],
            'svg_files': _write_svgs(requested, pages, ctx) if isinstance(requested, str) else [],
        }

    return Tool(
        name='cope_from_selection',
        description=DESCRIPTION,
        input_schema=INPUT_SCHEMA,
        handler=handler,
        needs_fusion=True,
    )
