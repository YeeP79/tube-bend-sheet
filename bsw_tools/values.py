"""Reading values out of tool arguments."""

from __future__ import annotations


def number(value: object, what: str) -> float:
    """Return a JSON number as a float.

    The bridge validates arguments against the schema first; this guards direct calls and
    values the schema leaves open.

    Args:
        value: The argument value
        what: The argument's name, for the error

    Returns:
        The value as a float

    Raises:
        ValueError: If the value is not a number (booleans are not numbers)
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f'{what} must be a number, got {value!r}')
    return float(value)
