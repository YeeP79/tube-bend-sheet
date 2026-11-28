"""Which tube body a selected entity stands for.

Shared by the Tube Fabrication command (the active selection) and the BuildsheetWorksBridge
selection tools (an entity token or the selection), so both resolve a pick the same way.
"""

from __future__ import annotations

import adsk.fusion


def body_from_entity(entity: object) -> adsk.fusion.BRepBody | None:
    """Return the body an entity stands for.

    A body is itself; a face or edge stands for its body; an occurrence for its component's
    first body (in the occurrence's context, so its geometry is in assembly coordinates).

    Args:
        entity: A selected (or token-resolved) Fusion entity

    Returns:
        The body, or None when the entity is not one of those
    """
    if isinstance(entity, adsk.fusion.BRepBody):
        return entity
    if isinstance(entity, (adsk.fusion.BRepFace, adsk.fusion.BRepEdge)):
        return entity.body
    if isinstance(entity, adsk.fusion.Occurrence):
        if entity.bRepBodies.count > 0:
            return entity.bRepBodies.item(0)
    return None
