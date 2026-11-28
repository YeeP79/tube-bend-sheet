"""Shared type definitions for TubeFabrication.

This module provides common type aliases and Literal types used
throughout the codebase to ensure type safety and consistency.
"""

from typing import Literal

# 3D coordinate types
Vector3D = tuple[float, float, float]
Point3D = tuple[float, float, float]

# Path element types - 'line' for straight sections, 'arc' for bends
ElementType = Literal["line", "arc"]

# Segment types in the bend sheet output
SegmentType = Literal["straight", "bend"]

# How the cut length is rounded to the display precision. A shop that would
# rather trim than come up short rounds up.
CutRounding = Literal["nearest", "up", "down"]
CUT_ROUNDING_MODES: tuple[CutRounding, ...] = ("nearest", "up", "down")
