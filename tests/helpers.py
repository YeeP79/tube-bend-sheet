"""
Shared test helpers for TubeFabrication tests.

This module contains mock classes and utilities used across multiple test files.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.view_cube import ViewCube
from models.types import ElementType, Point3D

Y_UP = ViewCube.from_views(top=(0.0, 1.0, 0.0), front=(0.0, 0.0, 1.0), right=(1.0, 0.0, 0.0))
"""Fusion's default Y-up ViewCube, as read live from a design's TOP/FRONT/RIGHT views."""


@dataclass
class MockPathElement:
    """Mock PathElement for testing without Fusion API.

    Satisfies PathElementLike Protocol from core.geometry_extraction.
    """

    element_type: ElementType
    endpoints: tuple[Point3D, Point3D]
    entity: None = None  # Not needed for tests
