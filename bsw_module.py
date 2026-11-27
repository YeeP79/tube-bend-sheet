"""BuildsheetWorksBridge module: TubeFabrication's calculations as MCP tools.

The bridge (the ``buildsheet-works`` MCP server, or its Fusion agent) imports this file as
``TubeFabrication.bsw_module`` and lists its tools as ``tubefab_<tool>``. It is built on the
bridge's contract package (``bsw_contract``), which every bridge host provides. The add-in's own
entry point (TubeFabrication.py) never imports this file, so Fusion loads the add-in without it.
"""

from __future__ import annotations

from pathlib import Path

from bsw_contract import CONTRACT_VERSION, Module, addin_version

from .bsw_tools import build_tools

ADDIN_ROOT = Path(__file__).parent

CONTRACT = CONTRACT_VERSION
MODULE = Module('tubefab', addin_version(ADDIN_ROOT), build_tools(ADDIN_ROOT))
describe = MODULE.describe
call = MODULE.call
