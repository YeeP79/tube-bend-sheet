"""What the selection tools run on: one tube body, or a sketch path, picked in Fusion.

The tools run inside Fusion (``needs_fusion``), but the bridge server imports this module outside
it to list the tools, so everything under commands/ (which imports adsk) is imported inside the
functions that run on a call.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from bsw_contract import JsonObject
from bsw_contract.fusion import (
    TOKENS_SCHEMA,
    AppProvider,
    active_design,
    application,
    entities_from_args,
    entity_summary,
)

from ..core.tolerances import CLR_MATCH_DISPLAY, TUBE_OD_MATCH_CM

if TYPE_CHECKING:
    from ..commands.tubeFabrication.body_analyzer import BodyAnalysisResult
    from ..models.units import UnitConfig
    from .tooling import Tooling

Analyzer = Callable[[object, 'UnitConfig', 'object | None'], 'BodyAnalysisResult | None']
"""Analyse a tube body: (body, units, design or None to skip the receiver search)."""

SOURCE_SCHEMA_PROPERTIES: JsonObject = {
    'tokens': {
        **TOKENS_SCHEMA,
        'description': 'What to run on: one tube body (or a face, edge or occurrence of it), or '
        "a sketch path's lines and arcs, as entity tokens from fusion_bodies or fusion_select. "
        'Omit to use the active selection (which is read, never changed).',
    },
}
"""The tools' ``tokens`` argument."""


def analyze_tube_body(
    body: object, units: UnitConfig, design: object | None
) -> BodyAnalysisResult | None:
    """The add-in's body analysis (the default Analyzer). Runs only inside Fusion.

    Args:
        body: The tube body
        units: Display units for the analysis
        design: The active design, to find receiving tubes; None skips the search

    Returns:
        The analysis, or None when no tube path could be extracted
    """
    from ..commands.tubeFabrication.body_analyzer import analyze_body

    return analyze_body(body, units, design=design)  # type: ignore[arg-type]  # a BRepBody


@dataclass(frozen=True)
class FusionAccess:
    """How a selection tool reaches Fusion: the application and the body analysis.

    Attributes:
        app: Returns the Fusion application (a fake in tests)
        analyze: Analyses a tube body (a stand-in in tests)
    """

    app: AppProvider = application
    analyze: Analyzer = analyze_tube_body


@dataclass(frozen=True)
class Picked:
    """What the caller picked: the entities and, when they stand for one, the tube body.

    Attributes:
        design: The active design
        entities: The entities, in token or selection order
        body: The tube body they stand for, or None for a sketch path
    """

    design: object
    entities: list[object]
    body: object | None


def pick(access: FusionAccess, args: JsonObject) -> Picked:
    """Resolve the ``tokens`` argument (or the active selection) to a body or a sketch path.

    Args:
        access: How to reach Fusion
        args: Tool arguments

    Returns:
        The design, the entities and the body (None when they are not a body)

    Raises:
        ValueError: Nothing picked, or a body picked together with other entities
    """
    from ..commands.shared.body_selection import body_from_entity

    app = access.app()
    design = active_design(app)
    entities = entities_from_args(app, args)
    bodies = [body for body in map(body_from_entity, entities) if body is not None]
    if bodies and len(entities) > 1:
        raise ValueError(
            f'pick one tube body (or one face, edge or occurrence of it), got {len(entities)} '
            'entities'
        )
    return Picked(design, entities, bodies[0] if bodies else None)


def require_analysis(analysis: BodyAnalysisResult | None, body: object) -> BodyAnalysisResult:
    """The analysis of a body, or a plain error when it is not a tube.

    Args:
        analysis: What the analyzer returned
        body: The body, for the message

    Returns:
        The analysis

    Raises:
        ValueError: When no tube path could be extracted
    """
    if analysis is None:
        name = getattr(body, 'name', 'the body')
        raise ValueError(
            f'could not extract a tube path from {name!r}: a tube body has cylindrical '
            '(straight) and/or torus (bend) faces'
        )
    return analysis


def body_source(body: object, analysis: BodyAnalysisResult) -> JsonObject:
    """Describe the picked body for the result.

    Args:
        body: The tube body
        analysis: Its analysis (display units)

    Returns:
        Kind, token, name, OD, wall and the model's bend CLR (display units), the design
        ("Project / Design") and whether its ViewCube named the sides
    """
    return {
        'kind': 'body',
        **entity_summary(body),
        'tube_od': round(analysis.od, 4),
        'wall': None if analysis.wall_thickness is None else round(analysis.wall_thickness, 4),
        'clr': round(analysis.clr, 4),
        'design': analysis.design_caption,
        'sides_from': 'view_cube' if analysis.view_cube is not None else 'model_axes',
    }


def tooling_warnings(
    tooling: Tooling, units: UnitConfig, model_clr: float, model_od: float | None
) -> list[str]:
    """Warnings when the chosen die does not fit the model's tube.

    Args:
        tooling: The die (display units)
        units: Display units
        model_clr: The model's bend CLR (display units); 0 when it has no bends
        model_od: The model's tube OD (display units), or None for a sketch path

    Returns:
        The warnings, empty when the die fits
    """
    symbol = units.unit_symbol
    warnings: list[str] = []
    if model_clr > 0 and abs(tooling.clr - model_clr) > CLR_MATCH_DISPLAY:
        warnings.append(
            f"The die's CLR ({tooling.clr:.3f}{symbol}) does not match the model's bends "
            f'({model_clr:.3f}{symbol}): marks use the model, so bend it on a die that matches.'
        )
    od_tolerance = TUBE_OD_MATCH_CM * units.cm_to_unit
    if model_od is not None and abs(tooling.tube_od - model_od) > od_tolerance:
        warnings.append(
            f"The die is for {tooling.tube_od:.3f}{symbol} tube; the model's tube is "
            f'{model_od:.3f}{symbol}.'
        )
    return warnings
