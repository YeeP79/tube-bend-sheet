"""Where a tool writes an output file the caller asked for."""

from __future__ import annotations

from pathlib import Path


def output_path(requested: str, files_dir: Path, suffix: str) -> Path:
    """Resolve a requested output file: absolute as given, else under the host's files_dir.

    Args:
        requested: File name or path from the caller
        files_dir: The host's output directory (ctx.files_dir)
        suffix: Required extension, e.g. '.html'

    Returns:
        The path to write (its directory exists)

    Raises:
        ValueError: If the extension is wrong or an absolute path's directory does not exist
    """
    path = Path(requested).expanduser()
    if path.suffix.lower() != suffix:
        raise ValueError(f"output file must end in {suffix}: {requested!r}")
    if not path.is_absolute():
        path = files_dir / path
        path.parent.mkdir(parents=True, exist_ok=True)
    elif not path.parent.is_dir():
        raise ValueError(f"directory does not exist: {path.parent}")
    return path
