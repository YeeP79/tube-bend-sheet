"""Notcher profile storage: reading resources/notchers.json.

Read-only for now: profiles are edited in the file until the command dialog can edit them.
A missing or invalid file is an error, never a reason to write defaults.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..models.notcher import Notcher

FILENAME = "notchers.json"
SUPPORTED_NOTCHER_VERSIONS = frozenset({"1.0"})


class NotcherLoadError(IOError):
    """The notcher profiles cannot be read: missing, unreadable, or invalid structure."""


def notchers_path(addin_path: str) -> Path:
    """Where the add-in keeps its notcher profiles.

    Args:
        addin_path: The add-in root directory.

    Returns:
        resources/notchers.json under it.
    """
    return Path(addin_path) / "resources" / FILENAME


def parse_notcher_data(data: object) -> tuple[list[Notcher], list[str]]:
    """Parse the contents of a notchers.json file.

    Args:
        data: The decoded JSON.

    Returns:
        (notchers, skipped): the valid profiles, and one message per invalid profile skipped.

    Raises:
        NotcherLoadError: The structure or schema version is invalid.
    """
    if not isinstance(data, dict):
        raise NotcherLoadError("Invalid notcher profiles: expected a JSON object at the root")
    version = data.get("version")
    if version not in SUPPORTED_NOTCHER_VERSIONS:
        raise NotcherLoadError(
            f"Unsupported notcher profile version: {version!r}. "
            f"Supported: {', '.join(sorted(SUPPORTED_NOTCHER_VERSIONS))}"
        )
    entries = data.get("notchers")
    if not isinstance(entries, list):
        raise NotcherLoadError("Invalid notcher profiles: 'notchers' must be a list")
    notchers: list[Notcher] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries):
        try:
            if not isinstance(entry, dict):
                raise TypeError("expected an object")
            notcher = Notcher.from_dict(entry)  # type: ignore[arg-type]  # validated by from_dict
        except (KeyError, TypeError, ValueError) as e:
            skipped.append(f"Skipping invalid notcher at index {index}: {e}")
            continue
        if notcher.id in seen:
            skipped.append(f"Skipping notcher at index {index}: duplicate id {notcher.id!r}")
            continue
        seen.add(notcher.id)
        notchers.append(notcher)
    return notchers, skipped


def read_notchers(path: Path) -> tuple[list[Notcher], list[str]]:
    """Read notcher profiles without ever writing.

    Args:
        path: The notchers.json file.

    Returns:
        (notchers, skipped) as parse_notcher_data returns them.

    Raises:
        NotcherLoadError: The file is missing, unreadable, not JSON, or invalid.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise NotcherLoadError(f"Failed to read notcher profiles: {e}") from e
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise NotcherLoadError(f"Notcher profiles are not valid JSON: {e}") from e
    return parse_notcher_data(data)
