"""A fake ``adsk`` package, so tests can import and run the add-in's command helpers.

Any class the code names (``adsk.fusion.BRepBody``, ``adsk.fusion.SketchLine`` ...) is made on
first use; a test builds entities by subclassing it (``class Line(adsk.fusion.SketchLine)``), so
``isinstance`` and ``cast`` behave as in Fusion. ``adsk.core.Application.get()`` returns an
application whose ``log`` records lines in ``LOG``.

Installed once, from conftest.py, when the real adsk is not importable (always, outside Fusion).
"""

from __future__ import annotations

import sys
import types
from typing import Any

LOG: list[str] = []


class FakeAdskType:
    """Base of every fake adsk class."""

    @classmethod
    def cast(cls, obj: object) -> Any:
        return obj if isinstance(obj, cls) else None


class _FakeModule(types.ModuleType):
    def __getattr__(self, name: str) -> type:
        if name.startswith('__'):
            raise AttributeError(name)
        made = type(name, (FakeAdskType,), {})
        setattr(self, name, made)
        return made


class _Levels:
    InfoLogLevel = 0
    WarningLogLevel = 1
    ErrorLogLevel = 2


class _LogTypes:
    ConsoleLogType = 0
    FileLogType = 1


class _Application:
    userInterface = types.SimpleNamespace(messageBox=None)

    def log(self, message: str, *args: object) -> None:
        LOG.append(message)


def install() -> None:
    """Put the fake in sys.modules (a no-op when an adsk is already there)."""
    if 'adsk' in sys.modules:
        return
    adsk = _FakeModule('adsk')
    core = _FakeModule('adsk.core')
    fusion = _FakeModule('adsk.fusion')
    application = _Application()
    core.Application = types.SimpleNamespace(get=lambda: application)  # type: ignore[attr-defined]
    core.LogLevels = _Levels  # type: ignore[attr-defined]
    core.LogTypes = _LogTypes  # type: ignore[attr-defined]
    adsk.core = core  # type: ignore[attr-defined]
    adsk.fusion = fusion  # type: ignore[attr-defined]
    sys.modules.update({'adsk': adsk, 'adsk.core': core, 'adsk.fusion': fusion})
