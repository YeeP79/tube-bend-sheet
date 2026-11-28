"""The add-in's toolbar commands.

Fusion calls start() and stop() through TubeFabrication.py. The command modules are imported
only there, so importing a helper under commands/ (as the BuildsheetWorksBridge selection tools
do) does not load every command's entry point.

To add a command, duplicate an existing directory and add its entry module to _commands().
"""

from __future__ import annotations

from types import ModuleType


def _commands() -> list[ModuleType]:
    """Return the command entry modules, in toolbar order."""
    # createBendSheet is hidden: replaced by tubeFabrication.
    from .manageBenders import entry as manage_benders
    from .manageTubes import entry as manage_tubes
    from .tubeFabrication import entry as tube_fabrication

    return [manage_benders, manage_tubes, tube_fabrication]


def start() -> None:
    """Run each command's start(), when the add-in starts."""
    for command in _commands():
        command.start()


def stop() -> None:
    """Run each command's stop(), when the add-in stops."""
    for command in _commands():
        command.stop()
