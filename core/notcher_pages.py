"""Every pass of a cope checked on a notcher: what the cope tools and the Tube Fabrication
command both report and print.

The cope may be computed in any units (the bridge uses inches, the command the design's);
each pass is shown, checked and described in the caller's units. Zero Fusion dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..models.cope_data import CopePass, CopeResult
from ..models.notcher import Notcher
from ..models.units import UnitConfig
from .notcher_setup import PassCheck, check_pass
from .notcher_strip import notcher_sheet_svg

CM_PER_INCH = 2.54


@dataclass(frozen=True, slots=True)
class PassOnNotcher:
    """One pass of a cope on a notcher.

    Attributes:
        cope_pass: The pass, lengths in the caller's units.
        check: Its check, or None when it could not be checked.
        problem: Why it could not be checked ("" when it was).
    """

    cope_pass: CopePass
    check: PassCheck | None
    problem: str = ""


def _scaled(cope_pass: CopePass, factor: float) -> CopePass:
    return replace(
        cope_pass,
        plunge_depth=cope_pass.plunge_depth * factor,
        holesaw_depth_required=cope_pass.holesaw_depth_required * factor,
        axis_offset=cope_pass.axis_offset * factor,
    )


def check_cope_on_notcher(
    result: CopeResult,
    notcher: Notcher,
    *,
    result_units: UnitConfig,
    units: UnitConfig,
    tube_od: float,
    receiver_ods: dict[str, float],
    available_straight: float | None,
) -> list[PassOnNotcher]:
    """Check each pass of a cope on a notcher.

    The straight-length check needs the cope's z-profile, which is only one pass's for a
    single-pass cope; multi-pass copes are checked without it.

    Args:
        result: The cope, in ``result_units``.
        notcher: The notcher profile.
        result_units: The units the cope and the lengths given here are in.
        units: The units to show and check in.
        tube_od: The coped tube's OD.
        receiver_ods: Each receiver's OD by the name its pass carries.
        available_straight: Straight tube from the long point to the first bend; None when
            unknown or unlimited.

    Returns:
        One entry per pass, in order.
    """
    factor = units.cm_to_unit / result_units.cm_to_unit
    single = len(result.passes) == 1
    checked: list[PassOnNotcher] = []
    for cope_pass in result.passes:
        shown = _scaled(cope_pass, factor)
        receiver_od = receiver_ods.get(cope_pass.receiver_name)
        if receiver_od is None:
            checked.append(PassOnNotcher(shown, None, "receiver size unknown for this pass"))
            continue
        checked.append(PassOnNotcher(shown, check_pass(
            shown, notcher, units=units, tube_od=tube_od * factor,
            receiver_od=receiver_od * factor,
            z_profile=[z * factor for z in result.z_profile] if single else None,
            available_straight=None if available_straight is None
            else available_straight * factor,
        )))
    return checked


def notcher_sheets(
    result: CopeResult,
    notcher: Notcher,
    *,
    result_units: UnitConfig,
    units: UnitConfig,
    precision: int,
    tube_od: float,
    receiver_ods: dict[str, float],
    available_straight: float | None,
    title: str,
) -> list[str]:
    """The printable notcher setup sheet (SVG) of each pass that could be checked.

    A pass the notcher can't cut still gets a sheet: it says why and to use the template.

    Args:
        result: The cope, in ``result_units``.
        notcher: The notcher profile.
        result_units: The units the cope and the lengths given here are in.
        units: The units the cards are written in.
        precision: Display precision for the cards.
        tube_od: The coped tube's OD.
        receiver_ods: Each receiver's OD by the name its pass carries.
        available_straight: Straight tube behind the cut; None when unknown or unlimited.
        title: The sheets' subtitle; passes after the first add "pass N".

    Returns:
        One SVG per checked pass.
    """
    checked = check_cope_on_notcher(
        result, notcher, result_units=result_units, units=units, tube_od=tube_od,
        receiver_ods=receiver_ods, available_straight=available_straight,
    )
    tube_od_in = tube_od / (CM_PER_INCH * result_units.cm_to_unit)
    sheets: list[str] = []
    for index, item in enumerate(checked):
        if item.check is None:
            continue
        sheets.append(notcher_sheet_svg(
            item.cope_pass, item.check, notcher, tube_od_in=tube_od_in,
            title=title if len(checked) == 1 else f"{title} - pass {index + 1}",
            units=units, precision=precision,
        ))
    return sheets
