"""The notcher part of the cope tools' results: each pass checked on a notcher profile.

Shared by ``tubefab_cope_template`` and ``tubefab_cope_from_selection`` so both report the same
shape. The cope is computed in inches (its template is drawn 1:1 in inches); the check and card
are made in the caller's units.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from bsw_contract import CallContext, JsonObject

from ..core.notcher_setup import PassCheck, SetupCheck, check_pass
from ..core.notcher_strip import notcher_card, notcher_sheet_svg
from ..models.cope_data import CopePass, CopeResult
from ..models.notcher import Notcher
from ..models.units import UnitConfig
from ..storage.notchers import read_notchers
from .output_files import output_path
from .units import display_length, from_cm

CM_PER_INCH = 2.54

NOTCHER_PROPERTIES: JsonObject = {
    'notcher': {
        'type': 'string',
        'description': "A notcher profile, by id or name (tubefab_notchers). Adds 'notcher': each "
        'pass checked on it (holesaw, dial reading and swing side per setup, cut-through '
        'limits, offset up or down, straight tube needed, why a setup or the whole notcher '
        "can't make the cut), the recommended setup and the setup card's text.",
    },
    'strip_svg_file': {
        'type': 'string',
        'description': "With notcher: write each pass's 1:1 setup strip and card (.svg). A "
        "relative name goes in the bridge's files directory.",
    },
}


def find_notcher(path: Path, key: str, ctx: CallContext) -> Notcher:
    """The notcher profile with this id or name (names match without regard to case).

    Args:
        path: The notchers.json file.
        key: Id or name.
        ctx: For logging profiles that were skipped as invalid.

    Returns:
        The profile.

    Raises:
        ValueError: No profile matches; the message lists the ones there are.
    """
    notchers, skipped = read_notchers(path)
    for message in skipped:
        ctx.log(message)
    wanted = key.strip().casefold()
    for notcher in notchers:
        if notcher.id == key or notcher.name.casefold() == wanted:
            return notcher
    known = ', '.join(f'{n.name} ({n.id})' for n in notchers) or 'none'
    raise ValueError(f'no notcher profile {key!r}; profiles: {known}')


def _scaled_pass(cope_pass: CopePass, factor: float) -> CopePass:
    return replace(
        cope_pass,
        plunge_depth=cope_pass.plunge_depth * factor,
        holesaw_depth_required=cope_pass.holesaw_depth_required * factor,
        axis_offset=cope_pass.axis_offset * factor,
    )


def _setup_json(setup: SetupCheck, units: UnitConfig, precision: int) -> JsonObject:
    def length(value: float | None) -> JsonObject | None:
        return None if value is None else display_length(value, precision, units)

    return {
        'setup': setup.setup.number,
        'saw_side': setup.side,
        'dial': setup.dial,
        'dial_marks': list(setup.dial_marks),
        'mark_faces': setup.setup.mark_faces,
        'tube_turned': setup.setup.tube_turned,
        'head_swung': setup.setup.head_swung,
        'reachable': setup.reachable,
        'cuts_through': setup.cuts_through,
        'cut_shift': length(setup.cut_shift),
        'straight_needed': length(setup.straight_needed),
        'offset_way': setup.offset_way,
        'usable': setup.usable,
        'problems': list(setup.problems),
    }


def _check_json(check: PassCheck, units: UnitConfig, precision: int) -> JsonObject:
    saw = check.saw.saw
    return {
        'ok': check.ok,
        'saw': None if saw is None else {
            'id': saw.id,
            'diameter': from_cm(saw.diameter, units),
            'depth': from_cm(saw.depth, units),
            'depth_measured': saw.depth_measured,
        },
        'problems': list(check.problems),
        'recommended_setup': None if check.recommended is None else check.recommended.setup.number,
        'setups': [_setup_json(s, units, precision) for s in check.setups],
    }


def notcher_report(
    result: CopeResult,
    notcher: Notcher,
    *,
    units: UnitConfig,
    precision: int,
    tube_od_in: float,
    receiver_ods_in: dict[str, float],
    available_straight_in: float | None,
    title: str,
    strip_file: str | None,
    ctx: CallContext,
) -> JsonObject:
    """Each pass of a cope checked on a notcher, with its card and optional strip.

    Args:
        result: The cope, in inches.
        notcher: The notcher profile.
        units: The caller's units.
        precision: Display precision.
        tube_od_in: The coped tube's OD (inches).
        receiver_ods_in: Each receiver's OD (inches) by its name, as the passes name them.
        available_straight_in: Straight tube from the long point to the first bend (inches);
            None when unknown or unlimited.
        title: The strip sheet's subtitle.
        strip_file: Where to write the strip sheet (.svg); passes after the first get "-p2"...
        ctx: The call context.

    Returns:
        The notcher's name, whether every pass can be cut, and per pass the check and card.
    """
    factor = CM_PER_INCH * units.cm_to_unit  # inches -> display units
    single = len(result.passes) == 1
    base = None if strip_file is None else output_path(strip_file, ctx.files_dir, '.svg')
    passes: list[JsonObject] = []
    for index, cope_pass in enumerate(result.passes):
        receiver_od = receiver_ods_in.get(cope_pass.receiver_name)
        entry: JsonObject = {'receiver': cope_pass.receiver_name}
        if receiver_od is None:
            entry.update({'ok': False, 'problems': ['receiver size unknown for this pass'],
                          'card': [], 'strip_svg_file': None})
            passes.append(entry)
            continue
        shown = _scaled_pass(cope_pass, factor)
        check = check_pass(
            shown, notcher, units=units, tube_od=tube_od_in * factor,
            receiver_od=receiver_od * factor,
            z_profile=[z * factor for z in result.z_profile] if single else None,
            available_straight=None if available_straight_in is None
            else available_straight_in * factor,
        )
        entry.update(_check_json(check, units, precision))
        entry['card'] = notcher_card(shown, check, notcher, units=units, precision=precision)
        entry['strip_svg_file'] = None
        if base is not None:
            path = base if index == 0 else base.with_name(f'{base.stem}-p{index + 1}.svg')
            path.write_text(notcher_sheet_svg(
                shown, check, notcher, tube_od_in=tube_od_in, title=title, units=units,
                precision=precision,
            ), encoding='utf-8')
            ctx.log(f'notcher setup strip written to {path}')
            entry['strip_svg_file'] = str(path)
        passes.append(entry)
    return {
        'name': notcher.name,
        'ok': bool(passes) and all(p.get('ok') for p in passes),
        'passes': passes,
        'straight_length_checked': single,
    }
