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
from ...core.cope_path import apply_end_length_adjustments, straight_behind_cope
from ...core.notcher_pages import notcher_sheets
from ..createBendSheet.selection_sheet import travel_labels
from ...models.units import UnitConfig
from .body_analyzer import COPE_UNITS, BodyAnalysisResult, build_cope_pages

if TYPE_CHECKING:
    from ...core.combined_output import CopePageData
    from ...models.bend_sheet_params import BendSheetParams
    from ...models.notcher import Notcher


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


def available_straight_inches(
    page: CopePageData, analysis: BodyAnalysisResult, units: UnitConfig,
) -> float | None:
    """Straight tube from a coped end's long point back to the first bend, in inches.

    Args:
        page: The end's cope page (its length change is in ``units``).
        analysis: The body analysis, in ``units``.
        units: The analysis's units.

    Returns:
        The length in inches; None for a tube with no bends (all straight).
    """
    at_start = page.path_end == "start"
    straight = straight_behind_cope(
        [section.length for section in analysis.straights],
        has_bends=bool(analysis.bends),
        end_in_bend=analysis.starts_with_bend if at_start else analysis.ends_with_bend,
        path_end=page.path_end,
        long_point_adjustment=page.length_adjustment,
    )
    if straight is None:
        return None
    return straight * UnitConfig.from_unit_name(COPE_UNITS).cm_to_unit / units.cm_to_unit


def attach_notcher_sheets(
    cope_pages: list[CopePageData],
    analysis: BodyAnalysisResult,
    notcher: Notcher,
    units: UnitConfig,
    precision: int,
) -> int:
    """Give each cope page its notcher setup sheets (one per pass), printed after it.

    Args:
        cope_pages: The pages (copes in inches, length changes in ``units``).
        analysis: The body analysis the pages came from (for the straight behind each cut).
        notcher: The notcher profile.
        units: The units of the analysis and the cards.
        precision: Display precision for the cards.

    Returns:
        How many sheets were attached.
    """
    count = 0
    inches = UnitConfig.from_unit_name(COPE_UNITS)
    for page in cope_pages:
        page.notcher_sheets = notcher_sheets(
            page.cope_result, notcher, result_units=inches, units=units, precision=precision,
            tube_od=page.od1,
            receiver_ods={tube.name: tube.od for tube in page.receiving},
            available_straight=available_straight_inches(page, analysis, units),
            title=f"{page.tube_name} - {page.end_label}",
        )
        count += len(page.notcher_sheets)
    return count
