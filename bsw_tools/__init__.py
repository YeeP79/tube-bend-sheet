"""TubeFabrication's BuildsheetWorksBridge tools.

Only tubefab's own logic lives here; the module machinery (Tool, Module, dispatch, the call
context) comes from the bridge's contract package, bsw_contract. The tools are Fusion-free
(core/, models/ and storage/profiles.py only), so the bridge server runs them with Fusion closed.
"""

from __future__ import annotations

from pathlib import Path

from bsw_contract import Tool

from .bend_sheet_tool import make_bend_sheet_tool
from .benders_tool import make_benders_tool
from .cope_tool import make_cope_tool


def build_tools(addin_root: Path) -> list[Tool]:
    """Build every tubefab tool for an add-in checkout.

    Args:
        addin_root: The TubeFabrication folder (holds resources/benders.json)

    Returns:
        The tools, in the order the manifest lists them
    """
    resources = addin_root / 'resources'
    return [
        make_benders_tool(resources / 'benders.json'),
        make_bend_sheet_tool(resources / 'benders.json'),
        make_cope_tool(),
    ]


__all__ = ['build_tools']
