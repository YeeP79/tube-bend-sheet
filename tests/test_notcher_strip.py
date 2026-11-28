"""Tests for core.notcher_strip: the notcher setup strip and card."""
from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path

import pytest

from TubeFabrication.core.cope_math import calculate_cope
from TubeFabrication.core.notcher_setup import check_pass
from TubeFabrication.core.notcher_strip import (
    MARGIN,
    label_rows,
    notcher_card,
    notcher_sheet_svg,
    seam_angle,
    strip_marks,
)
from TubeFabrication.models.cope_data import CopePass, ReceivingTube
from TubeFabrication.models.units import UnitConfig
from TubeFabrication.storage.notchers import notchers_path, read_notchers

INCHES = UnitConfig.from_unit_name("in")
(VERSA,), _ = read_notchers(notchers_path(str(Path(__file__).resolve().parent.parent)))
NS = "{http://www.w3.org/2000/svg}"


def _joint(between_deg: float, offset: float = 0.0):  # type: ignore[no-untyped-def]
    """1.75 into 1.75 at an angle between the tubes, optionally offset; returns (pass, z, check)."""
    a = math.radians(between_deg)
    v1 = (math.cos(a), 0.0, math.sin(a))
    n = (0.0, 1.0, 0.0)  # square to both the tube and the receiver (X axis)
    result = calculate_cope(
        v1, 1.75, [ReceivingTube((1.0, 0.0, 0.0), 1.75, "R", (0.0, offset * n[1], 0.0))],
        (0.0, 1.0, 0.0), tube_point=(-3.0 * v1[0], 0.0, -3.0 * v1[2]),
    )
    (cope_pass,) = result.passes
    check = check_pass(cope_pass, VERSA, units=INCHES, tube_od=1.75, receiver_od=1.75,
                       z_profile=result.z_profile)
    return cope_pass, check


def _card(cope_pass: CopePass, check, **kw: object) -> list[str]:  # type: ignore[no-untyped-def]
    return notcher_card(cope_pass, check, VERSA, units=INCHES, precision=16, **kw)  # type: ignore[arg-type]


class TestCard:
    def test_dial_60_recommends_saw_right(self) -> None:
        cope_pass, check = _joint(60.0)
        card = _card(cope_pass, check)
        assert check.recommended is not None and check.recommended.setup.number == 4
        assert card[0] == '1. Saw: 1 3/4" holesaw, 3" deep.'
        assert card[2] == "3. Swing the saw right and set the dial to 60."
        assert card[4].startswith("5. Offset: centered (scale at 0")
        assert card[5].startswith("6. Needs ") and "of straight tube" in card[5]
        assert card[6] == "7. Push the saw all the way through."
        assert card[-1] == "Also possible: setup 1, saw left at 60."

    def test_explicit_setup(self) -> None:
        cope_pass, check = _joint(60.0)
        left = next(s for s in check.setups if s.setup.number == 1)
        assert _card(cope_pass, check, setup=left)[2] == "3. Swing the saw left and set the dial to 60."

    def test_unusable_setup_is_refused(self) -> None:
        cope_pass, check = _joint(60.0)
        unusable = next(s for s in check.setups if not s.usable)
        with pytest.raises(ValueError, match="usable"):
            _card(cope_pass, check, setup=unusable)

    def test_between_marks(self) -> None:
        cope_pass, check = _joint(41.3)
        left = next(s for s in check.setups if s.setup.number == 1)
        assert _card(cope_pass, check, setup=left)[2].endswith(
            "41.3: between 40 and 42.5, closer to 42.5."
        )

    def test_offset_says_which_way(self) -> None:
        cope_pass, check = _joint(60.0, offset=0.5)
        assert cope_pass.axis_offset_direction is not None
        card = _card(cope_pass, check)
        assert check.recommended is not None
        assert card[4] == (f"5. Offset: move the saw {check.recommended.offset_way} 1/2\" from "
                           "center, toward the OFFSET line on the strip.")

    def test_plunge(self) -> None:
        cope_pass, check = _joint(60.0)
        plunge = replace(cope_pass, is_pass_through=False, plunge_depth=1.25)
        check = check_pass(plunge, VERSA, units=INCHES, tube_od=1.75, receiver_od=1.75)
        assert '. Plunge to 1 1/4" and stop.' in "\n".join(_card(plunge, check))

    def test_cannot_cut(self) -> None:
        cope_pass, check = _joint(25.0)  # dial 25: below both cut-through limits
        card = _card(cope_pass, check)
        assert card[0] == "The Rogue Fabrication VersaNotcher can't make this cut:"
        assert any("below 32.5" in line for line in card)
        assert card[-1] == "Use the full wrap template."


class TestStrip:
    def test_marks(self) -> None:
        cope_pass, check = _joint(60.0)
        marks = strip_marks(cope_pass, check)
        assert [m.label for m in marks] == ["REF", "FACE SAW: setup 1 (left), 4 (right)"]
        assert marks[1].angle == pytest.approx(cope_pass.rotation_mark)

    def test_offset_mark(self) -> None:
        cope_pass, check = _joint(60.0, offset=0.5)
        offset = strip_marks(cope_pass, check)[-1]
        assert offset.label.startswith("OFFSET") and offset.dashed
        assert offset.angle == cope_pass.axis_offset_direction

    @pytest.mark.parametrize(("angles", "seam"), [([0.0, 90.0], 225.0), ([0.0], 180.0), ([], 180.0),
                                                   ([0.0, 180.0, 270.0], 90.0)])
    def test_seam_in_the_widest_gap(self, angles: list[float], seam: float) -> None:
        assert seam_angle(angles) == pytest.approx(seam)


class TestSheet:
    def _lines(self, svg: str) -> dict[str, float]:
        root = ET.fromstring(svg)
        texts = {t.text: float(t.get("x", "0")) for t in root.iter(f"{NS}text")}
        return texts

    def test_strip_is_1_to_1_and_runs_clockwise(self) -> None:
        cope_pass, check = _joint(60.0, offset=0.5)
        svg = notcher_sheet_svg(cope_pass, check, VERSA, tube_od_in=1.75, title="T - End A",
                                units=INCHES, precision=16)
        root = ET.fromstring(svg)
        assert root.get("width", "").endswith("in")
        (strip,) = list(root.iter(f"{NS}rect"))
        width = math.pi * 1.75
        assert float(strip.get("width", "0")) == pytest.approx(width)
        marks = strip_marks(cope_pass, check)
        seam = seam_angle([m.angle for m in marks])
        texts = self._lines(svg)
        for mark in marks:
            expected = MARGIN + ((mark.angle - seam) % 360.0) / 360.0 * width + 0.04
            assert texts[mark.label] == pytest.approx(expected), mark.label
        # REF and OFFSET are on the same line in this joint: their labels must not share a row
        ys = {t.text: float(t.get("y", "0")) for t in root.iter(f"{NS}text")}
        assert ys["REF"] != ys["OFFSET: saw center this way"]

    def test_card_is_on_the_sheet_and_wrapped(self) -> None:
        cope_pass, check = _joint(60.0, offset=0.5)
        svg = notcher_sheet_svg(cope_pass, check, VERSA, tube_od_in=1.75, title="T",
                                units=INCHES, precision=16)
        assert "Notcher setup: Rogue Fabrication VersaNotcher" in svg
        assert "3. Swing the saw" in svg

    def test_cannot_cut_sheet_has_no_face_saw_line(self) -> None:
        cope_pass, check = _joint(25.0)
        svg = notcher_sheet_svg(cope_pass, check, VERSA, tube_od_in=1.75, title="T",
                                units=INCHES, precision=16)
        assert "FACE SAW" not in svg
        assert "can't make this cut" in svg

    @pytest.mark.parametrize("bad", [0.0, -1.0, math.nan])
    def test_bad_od(self, bad: float) -> None:
        cope_pass, check = _joint(60.0)
        with pytest.raises(ValueError):
            notcher_sheet_svg(cope_pass, check, VERSA, tube_od_in=bad, title="T", units=INCHES,
                              precision=16)


def test_label_rows() -> None:
    assert label_rows([(0.0, "REF"), (3.0, "FACE SAW")]) == [0, 0]
    assert label_rows([(1.0, "OFFSET: saw center this way"), (1.1, "REF")]) == [0, 1]
    assert label_rows([(2.0, "A" * 40), (2.1, "B" * 40), (2.2, "C" * 40), (2.3, "D")]) == [0, 1, 2, 2]
    assert label_rows([]) == []
