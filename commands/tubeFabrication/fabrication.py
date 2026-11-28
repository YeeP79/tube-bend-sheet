"""A tube body's bend sheet and cope pages, from its analysis.

Shared by the Tube Fabrication command and the BuildsheetWorksBridge selection tools: the
cope pages are built first, each coped end's straight is lengthened or trimmed so the tube ends
at the cope's long point, the path is reversed when asked, and the shared BendSheetPipeline
makes the sheet. One function, so the command and the tools give the same numbers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from ...core.bend_sheet_pipeline import BendSheetPipeline, GenerationResult
from ...core.cope_path import apply_end_length_adjustments
from ..createBendSheet.selection_sheet import travel_labels
from .body_analyzer import BodyAnalysisResult, build_cope_pages

if TYPE_CHECKING:
    from ...core.combined_output import CopePageData
    from ...models.bend_sheet_params import BendSheetParams
    from ...models.units import UnitConfig


@dataclass(slots=True)
class TubeFabrication:
    """The sheet, the cope pages in sheet order, and the travel labels.

    Attributes:
        result: The bend sheet generation result
        cope_pages: One page per coped end, in the sheet's travel order
        travel_direction: e.g. "Back to Front"
        opposite_direction: e.g. "Front to Back"
    """

    result: GenerationResult
    travel_direction: str
    opposite_direction: str
    cope_pages: list[CopePageData] = field(default_factory=list)


def generate_tube_fabrication(
    analysis: BodyAnalysisResult,
    units: UnitConfig,
    params: BendSheetParams,
    pipeline: BendSheetPipeline,
    waste_side: Literal["top", "bottom"] = "top",
    adjust_for_copes: bool = True,
) -> TubeFabrication:
    """Generate the bend sheet and cope pages for an analysed tube body.

    Args:
        analysis: The body analysis (in ``units``)
        units: Display units of the analysis and the sheet
        params: Tooling and options; ``travel_reversed`` flips the path
        pipeline: The shared pipeline (with or without compensation)
        waste_side: Cope template layout: "top" flush, "bottom" setback
        adjust_for_copes: Run each coped end's straight to the cope's long point

    Returns:
        The sheet, the cope pages and the direction labels
    """
    cope_pages = build_cope_pages(
        analysis, units, waste_side=waste_side, travel_reversed=params.travel_reversed,
    )
    straights = analysis.straights
    if adjust_for_copes:
        straights = apply_end_length_adjustments(
            straights,
            start_adjustment=next(
                (p.length_adjustment for p in cope_pages if p.path_end == "start"), None,
            ),
            end_adjustment=next(
                (p.length_adjustment for p in cope_pages if p.path_end == "end"), None,
            ),
        )
    bends = analysis.bends
    starts_with_arc = analysis.starts_with_bend
    ends_with_arc = analysis.ends_with_bend
    if params.travel_reversed:
        straights = straights[::-1]
        bends = bends[::-1]
        starts_with_arc, ends_with_arc = ends_with_arc, starts_with_arc
        cope_pages = cope_pages[::-1]
    travel, opposite = travel_labels(
        analysis.travel_direction, analysis.opposite_direction, params.travel_reversed,
    )

    result = pipeline.generate_from_data(
        straights=straights,
        bends=bends,
        clr=analysis.clr,
        clr_mismatch=analysis.clr_mismatch,
        clr_values=analysis.clr_values_display,
        params=params,
        component_name=analysis.body_name,
        travel_direction=travel,
        opposite_direction=opposite,
        starts_with_arc=starts_with_arc,
        ends_with_arc=ends_with_arc,
    )
    return TubeFabrication(result, travel, opposite, cope_pages)
