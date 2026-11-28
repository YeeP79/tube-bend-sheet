"""Parameters for generating a bend sheet (from the dialog, or from a bridge tool)."""

from __future__ import annotations

from dataclasses import dataclass

from .types import CutRounding


@dataclass(slots=True)
class BendSheetParams:
    """Parsed parameters for bend sheet generation."""

    bender_name: str
    die_name: str
    bender_id: str
    die_id: str
    tube_od: float  # In display units
    die_offset: float  # In display units
    min_grip: float  # In display units
    min_tail: float  # In display units
    start_allowance: float  # In display units - extra material at start (grip end)
    end_allowance: float  # In display units - extra material at end (tail end)
    precision: int
    travel_reversed: bool
    bender_notes: str = ""  # Notes from bender profile
    die_notes: str = ""  # Notes from die profile
    # Options for allowance behavior when grip/tail is extended
    add_allowance_with_grip_extension: bool = False
    add_allowance_with_tail_extension: bool = False
    # Compensation fields
    tube_id: str = ""  # Selected tube ID (if any)
    tube_name: str = ""  # Selected tube name (for display)
    wall_thickness: float = 0.0  # Wall thickness from tube profile
    material_type: str = ""  # Material type from tube profile
    apply_compensation: bool = False  # Whether to apply bender compensation
    cut_rounding: CutRounding = "nearest"  # How the cut length is rounded for display
