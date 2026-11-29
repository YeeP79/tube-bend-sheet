"""TubeFabrication's BuildsheetWorksBridge tools.

Only tubefab's own logic lives here; the module machinery (Tool, Module, dispatch, the call
context, the Fusion helpers) comes from the bridge's contract package, bsw_contract. The data
tools are Fusion-free (core/, models/ and storage/profiles.py only), so the bridge server runs
them with Fusion closed. The *_from_selection tools run inside Fusion (needs_fusion), through the
bridge's agent; they import the add-in's command helpers (which import adsk) only when called.
"""

from __future__ import annotations

from pathlib import Path

from bsw_contract import Tool

from .bend_sheet_selection_tool import make_bend_sheet_selection_tool
from .bend_sheet_tool import make_bend_sheet_tool
from .benders_tool import make_benders_tool
from .cope_selection_tool import make_cope_selection_tool
from .cope_tool import make_cope_tool
from .notchers_tool import make_notchers_tool


def build_tools(addin_root: Path) -> list[Tool]:
    """Build every tubefab tool for an add-in checkout.

    Args:
        addin_root: The TubeFabrication folder (holds resources/benders.json and notchers.json)

    Returns:
        The tools, in the order the manifest lists them
    """
    resources = addin_root / 'resources'
    return [
        make_benders_tool(resources / 'benders.json'),
        make_notchers_tool(resources / 'notchers.json'),
        make_bend_sheet_tool(resources / 'benders.json'),
        make_cope_tool(resources / 'notchers.json'),
        make_bend_sheet_selection_tool(
            resources / 'benders.json', notchers_path=resources / 'notchers.json',
        ),
        make_cope_selection_tool(notchers_path=resources / 'notchers.json'),
    ]


__all__ = ['build_tools']
