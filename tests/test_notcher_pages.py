"""Tests for core.notcher_pages: a cope's passes checked on a notcher, in any units."""
from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from TubeFabrication.core.cope_math import calculate_cope
from TubeFabrication.core.cope_path import straight_behind_cope
from TubeFabrication.core.notcher_pages import check_cope_on_notcher, notcher_sheets
from TubeFabrication.models.cope_data import ReceivingTube
from TubeFabrication.models.units import UnitConfig
from TubeFabrication.storage.notchers import notchers_path, read_notchers

IN = UnitConfig.from_unit_name("in")
MM = UnitConfig.from_unit_name("mm")
(VERSA,), _ = read_notchers(notchers_path(str(Path(__file__).resolve().parent.parent)))


def _cope(scale: float = 1.0):  # type: ignore[no-untyped-def]
    """1.75 into 1.75 at 60 between the tubes, crossing; lengths times ``scale``."""
    a = math.radians(60.0)
    v1 = (math.cos(a), 0.0, math.sin(a))
    return calculate_cope(v1, 1.75 * scale, [ReceivingTube((1.0, 0.0, 0.0), 1.75 * scale, "Rail", (0, 0, 0))],
                          (0.0, 1.0, 0.0), tube_point=(-3 * scale * v1[0], 0.0, -3 * scale * v1[2]))


class TestCheckCopeOnNotcher:
    def test_inches(self) -> None:
        (item,) = check_cope_on_notcher(_cope(), VERSA, result_units=IN, units=IN, tube_od=1.75,
                                        receiver_ods={"Rail": 1.75}, available_straight=8.0)
        assert item.check is not None and item.check.ok and item.problem == ""

    def test_a_mm_cope_checks_the_same_as_an_inch_one(self) -> None:
        """The command's cope is in the design's units: a mm design must give the same answers."""
        inch = check_cope_on_notcher(_cope(), VERSA, result_units=IN, units=IN, tube_od=1.75,
                                     receiver_ods={"Rail": 1.75}, available_straight=8.0)[0]
        mm = check_cope_on_notcher(_cope(25.4), VERSA, result_units=MM, units=IN, tube_od=44.45,
                                   receiver_ods={"Rail": 44.45}, available_straight=203.2)[0]
        assert inch.check is not None and mm.check is not None
        for a, b in zip(inch.check.setups, mm.check.setups, strict=True):
            assert a.problems == b.problems
            assert b.straight_needed == pytest.approx(a.straight_needed, abs=1e-6)
        # the cope rounds depths to 0.001 in its own units
        assert mm.cope_pass.holesaw_depth_required == pytest.approx(
            inch.cope_pass.holesaw_depth_required, abs=1e-3)

    def test_unknown_receiver(self) -> None:
        (item,) = check_cope_on_notcher(_cope(), VERSA, result_units=IN, units=IN, tube_od=1.75,
                                        receiver_ods={}, available_straight=None)
        assert item.check is None and item.problem == "receiver size unknown for this pass"


class TestNotcherSheets:
    def test_one_sheet_per_pass(self) -> None:
        sheets = notcher_sheets(_cope(), VERSA, result_units=IN, units=IN, precision=16,
                                tube_od=1.75, receiver_ods={"Rail": 1.75}, available_straight=8.0,
                                title="Brace - End A")
        assert len(sheets) == 1 and "Brace - End A" in sheets[0] and "FACE SAW" in sheets[0]

    def test_mm_cope_draws_the_strip_1_to_1(self) -> None:
        (sheet,) = notcher_sheets(_cope(25.4), VERSA, result_units=MM, units=MM, precision=1,
                                  tube_od=44.45, receiver_ods={"Rail": 44.45},
                                  available_straight=None, title="T")
        widths = [float(w) for w in re.findall(r'<rect[^>]*? width="([0-9.]+)"', sheet)]
        assert widths == [pytest.approx(math.pi * 1.75)]  # the tube's circumference, in inches

    def test_unchecked_pass_has_no_sheet(self) -> None:
        assert notcher_sheets(_cope(), VERSA, result_units=IN, units=IN, precision=16, tube_od=1.75,
                              receiver_ods={}, available_straight=None, title="T") == []


class TestStraightBehindCope:
    def test_cases(self) -> None:
        assert straight_behind_cope([9.5, 4.0], False, False, "start", 0.0) is None
        assert straight_behind_cope([9.5, 4.0], True, True, "start", 0.0) == 0.0
        assert straight_behind_cope([], True, False, "end", 0.0) == 0.0
        assert straight_behind_cope([9.5, 4.0], True, False, "start", 0.25) == pytest.approx(9.75)
        assert straight_behind_cope([9.5, 4.0], True, False, "end", None) == pytest.approx(4.0)
        assert straight_behind_cope([9.5, 4.0], True, False, "end", -5.0) == 0.0
