"""Display units for tool inputs and results."""

from __future__ import annotations

from ..core.formatting import format_length
from ..models.units import UnitConfig

UNIT_NAMES = ('in', 'mm', 'cm')
"""Units a caller may ask for. Tool results state the unit they are in."""

UNITS_SCHEMA = {
    'type': 'string',
    'enum': list(UNIT_NAMES),
    'default': 'in',
    'description': 'Length unit for every input and output length.',
}

RESULT_DECIMALS = 4
"""Decimal places kept in numeric results: 0.0001" is far below shop tolerance."""


def unit_config(args: dict[str, object]) -> UnitConfig:
    """Return the UnitConfig for the ``units`` argument (inches when absent).

    Args:
        args: Tool arguments

    Returns:
        The unit configuration

    Raises:
        ValueError: If the unit is not one of UNIT_NAMES
    """
    name = args.get('units', 'in')
    if name not in UNIT_NAMES:
        raise ValueError(f"units must be one of {', '.join(UNIT_NAMES)}, got {name!r}")
    return UnitConfig.from_unit_name(str(name))


def from_cm(value_cm: float, units: UnitConfig) -> float:
    """Convert an internal (cm) length to display units, rounded for results.

    Args:
        value_cm: Length in centimeters
        units: Target units

    Returns:
        The length in display units, rounded to RESULT_DECIMALS
    """
    return round(value_cm * units.cm_to_unit, RESULT_DECIMALS)


def precision_arg(args: dict[str, object], units: UnitConfig) -> int:
    """Return the ``precision`` argument, defaulting to the unit's default (1/16" or 0.1 mm).

    Args:
        args: Tool arguments
        units: The caller's units

    Returns:
        The display precision

    Raises:
        ValueError: If it is not one of the unit's valid precisions
    """
    value = args.get('precision', units.default_precision)
    if isinstance(value, bool) or not isinstance(value, int) or value not in units.valid_precisions:
        allowed = ', '.join(str(p) for p in units.valid_precisions)
        raise ValueError(f'precision for {units.unit_name} must be one of {allowed}, got {value!r}')
    return value


def display_length(value: float, precision: int, units: UnitConfig) -> dict[str, object]:
    """A length as tool results give it: the rounded number and the shop display string.

    Args:
        value: The length, in ``units``
        precision: Display precision
        units: The caller's units

    Returns:
        ``{"value", "display"}``
    """
    return {
        'value': round(value, RESULT_DECIMALS),
        'display': format_length(value, precision, units),
    }
