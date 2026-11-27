"""Bend sheet generation from a Fusion selection.

Extracts straights and bends from the ordered sketch path, then hands them to the Fusion-free
BendSheetPipeline (core/bend_sheet_pipeline.py), which the BuildsheetWorksBridge tool also uses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import adsk.fusion

from ...core import (
    validate_clr_consistency,
    calculate_straights_and_bends,
)
from ...core.bend_sheet_pipeline import BendSheetPipeline, GenerationResult

if TYPE_CHECKING:
    from ...core import PathElement
    from ...models.bend_sheet_params import BendSheetParams

__all__ = ['BendSheetGenerator', 'GenerationResult']


class BendSheetGenerator(BendSheetPipeline):
    """Generates bend sheet data from a Fusion sketch path and parameters.

    Adds geometry extraction (CLR consistency, straights and bends from
    sketch entities) in front of the shared BendSheetPipeline.
    """

    def generate(
        self,
        ordered_path: list["PathElement"],
        start_point: tuple[float, float, float],
        params: "BendSheetParams",
        component_name: str,
        travel_direction: str,
        opposite_direction: str,
        starts_with_arc: bool,
        ends_with_arc: bool,
    ) -> GenerationResult:
        """
        Generate complete bend sheet data.

        Args:
            ordered_path: Ordered list of path elements (lines and arcs)
            start_point: Starting point of the path
            params: Parsed input parameters
            component_name: Name of the component
            travel_direction: Direction of travel along path (e.g., "Back to Front")
            opposite_direction: Opposite direction label (e.g., "Front to Back")
            starts_with_arc: Whether path starts with an arc
            ends_with_arc: Whether path ends with an arc

        Returns:
            GenerationResult with success status and data or error
        """
        # Extract line endpoints and arcs from ordered path
        line_endpoints = [
            e.endpoints
            for e in ordered_path if e.element_type == "line"
        ]
        arcs: list[adsk.fusion.SketchArc] = [
            cast(adsk.fusion.SketchArc, e.entity)
            for e in ordered_path if e.element_type == "arc"
        ]

        # Validate CLR consistency
        clr, clr_mismatch, clr_values = validate_clr_consistency(arcs, self._units)

        # Validate CLR is usable for calculations (avoid NaN in arc length)
        if clr <= 0 and arcs:
            return GenerationResult(
                success=False,
                error="Invalid CLR detected (zero or negative). Check that arcs have valid radii.",
            )

        # Calculate straights and bends
        try:
            straights, bends = calculate_straights_and_bends(
                line_endpoints, arcs, start_point, clr, self._units,
                starts_with_arc=starts_with_arc,
                ends_with_arc=ends_with_arc,
            )
        except ValueError as e:
            return GenerationResult(
                success=False,
                error=f"Path geometry error: {e}",
            )

        return self.generate_from_data(
            straights, bends, clr, clr_mismatch, clr_values, params,
            component_name, travel_direction, opposite_direction,
            starts_with_arc, ends_with_arc,
        )
