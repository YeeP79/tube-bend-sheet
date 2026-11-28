"""A bend sheet from a validated sketch path, in either travel direction.

Shared by the Create Bend Sheet command and the BuildsheetWorksBridge selection tool: both
validate the selection with SelectionValidator, then call generate_sketch_sheet, so the
direction handling and the numbers are the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .bend_sheet_generator import BendSheetGenerator, GenerationResult

if TYPE_CHECKING:
    from ...models.bend_sheet_params import BendSheetParams
    from .selection_validator import SelectionResult


@dataclass(slots=True)
class SketchSheet:
    """The generated sheet and the travel labels it was generated with.

    Attributes:
        result: The generation result (data, or the error and a suggestion)
        travel_direction: e.g. "Back to Front"
        opposite_direction: e.g. "Front to Back"
    """

    result: GenerationResult
    travel_direction: str
    opposite_direction: str


def travel_labels(current: str, opposite: str, reversed_: bool) -> tuple[str, str]:
    """Return the (travel, opposite) direction labels for a path.

    Args:
        current: The label of the end the path runs toward (e.g. "Front")
        opposite: The label of the end it starts from (e.g. "Back")
        reversed_: Whether the user reversed the travel direction

    Returns:
        ("Back to Front", "Front to Back") normally; swapped when reversed
    """
    forward = f"{opposite} to {current}"
    backward = f"{current} to {opposite}"
    return (backward, forward) if reversed_ else (forward, backward)


def generate_sketch_sheet(
    selection: SelectionResult,
    params: BendSheetParams,
    generator: BendSheetGenerator,
) -> SketchSheet:
    """Generate the bend sheet for a validated sketch path.

    Args:
        selection: A valid SelectionResult (start and end points set)
        params: Tooling and options; ``travel_reversed`` flips the path
        generator: Runs the shared pipeline (with or without compensation)

    Returns:
        The sheet and its direction labels

    Raises:
        ValueError: If the selection is invalid or has no start/end point
    """
    if not selection.is_valid:
        raise ValueError(selection.error_message or "Invalid selection")
    if selection.start_point is None or selection.end_point is None:
        raise ValueError("Invalid path: could not determine start/end points")

    ordered_path = selection.ordered_path
    start_point = selection.start_point
    starts_with_arc = selection.starts_with_arc
    ends_with_arc = selection.ends_with_arc
    if params.travel_reversed:
        ordered_path = ordered_path[::-1]
        start_point = selection.end_point
        starts_with_arc, ends_with_arc = ends_with_arc, starts_with_arc
    travel, opposite = travel_labels(
        selection.travel_direction, selection.opposite_direction, params.travel_reversed,
    )

    result = generator.generate(
        ordered_path=ordered_path,
        start_point=start_point,
        params=params,
        component_name=selection.component_name,
        travel_direction=travel,
        opposite_direction=opposite,
        starts_with_arc=starts_with_arc,
        ends_with_arc=ends_with_arc,
    )
    return SketchSheet(result, travel, opposite)
