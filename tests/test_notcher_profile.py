"""Tests for models.notcher and storage.notchers, and the shipped VersaNotcher profile."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest

from TubeFabrication.models.notcher import Holesaw, LateralMiss, Notcher, Swing
from TubeFabrication.storage.notchers import (
    NotcherLoadError,
    notchers_path,
    parse_notcher_data,
    read_notchers,
)

IN = 2.54
ADDIN = Path(__file__).resolve().parent.parent


def _versanotcher() -> Notcher:
    (notcher,), skipped = read_notchers(notchers_path(str(ADDIN)))
    assert skipped == []
    return notcher


def _valid() -> dict[str, Any]:
    return copy.deepcopy(_versanotcher().to_dict())  # type: ignore[arg-type]


class TestShippedVersaNotcher:
    def test_identity_and_dial(self) -> None:
        notcher = _versanotcher()
        assert notcher.name == "Rogue Fabrication VersaNotcher"
        assert notcher.kind == "holesaw"
        assert notcher.dial_zero == "parallel"
        assert notcher.dial_step == 2.5

    def test_v31_reads_60_on_the_dial(self) -> None:
        """v31's 30 degrees from square is 60 on a dial that reads 0 parallel."""
        assert _versanotcher().dial_reading(30.0) == pytest.approx(60.0)
        assert _versanotcher().dial_reading(0.0) == pytest.approx(90.0)

    def test_swings(self) -> None:
        notcher = _versanotcher()
        assert (notcher.left.travel, notcher.left.min_cut_through) == (125.0, 32.5)
        assert (notcher.right.travel, notcher.right.min_cut_through) == (100.0, 45.0)
        assert notcher.swing("left") is notcher.left and notcher.swing("right") is notcher.right
        assert "2 deep" in notcher.left.measured_with

    def test_measured_lengths_in_inches(self) -> None:
        notcher = _versanotcher()
        assert notcher.pivot_to_far_jaw / IN == pytest.approx(5.375)
        assert notcher.pivot_to_near_jaw / IN == pytest.approx(2.375)
        assert notcher.offset_max / IN == pytest.approx(1.4375)
        assert notcher.offset_step / IN == pytest.approx(0.125)
        assert notcher.offset_center_reading == 0.0
        assert not notcher.clamp_on_bend

    @pytest.mark.parametrize(("od_in", "measured_in"), [(1.75, 0.3385), (1.5, 0.526), (1.0, 0.8325)])
    def test_lateral_miss_fits_the_measurements(self, od_in: float, measured_in: float) -> None:
        """Measured 2026-11-28 against the 1 inch arbor, both sides averaged."""
        miss = _versanotcher().lateral_miss
        assert miss is not None
        assert miss.at(od_in * IN) / IN == pytest.approx(measured_in, abs=0.016)

    def test_holesaws(self) -> None:
        saws = _versanotcher().holesaws
        assert [s.diameter / IN for s in saws] == pytest.approx([1.75, 1.75, 1.75])
        assert [s.depth / IN for s in saws] == pytest.approx([2.0, 3.0, 4.0])
        assert not any(s.depth_measured for s in saws)


class TestRoundTrip:
    def test_to_dict_from_dict(self) -> None:
        notcher = _versanotcher()
        assert Notcher.from_dict(notcher.to_dict()) == notcher

    def test_json_round_trip(self) -> None:
        notcher = _versanotcher()
        assert Notcher.from_dict(json.loads(json.dumps(notcher.to_dict()))) == notcher

    def test_optional_fields_default(self) -> None:
        data = _valid()
        for key in ("clamp_on_bend", "holesaws", "notes", "offset_center_reading"):
            del data[key]
        data["lateral_miss"] = None
        notcher = Notcher.from_dict(data)  # type: ignore[arg-type]
        assert notcher.holesaws == () and notcher.lateral_miss is None
        assert notcher.offset_center_reading == 0.0 and not notcher.clamp_on_bend

    def test_square_dial(self) -> None:
        data = _valid()
        data["dial_zero"] = "square"
        assert Notcher.from_dict(data).dial_reading(30.0) == 30.0  # type: ignore[arg-type]


class TestValidation:
    @pytest.mark.parametrize(("key", "value", "message"), [
        ("name", "  ", "name cannot be empty"),
        ("kind", "belt", "unknown notcher kind"),
        ("dial_zero", "vertical", "dial_zero"),
        ("dial_step", 0.0, "dial_step must be positive"),
        ("dial_step", math.nan, "finite"),
        ("offset_max", -1.0, "offset_max cannot be negative"),
        ("offset_step", 0.0, "offset_step must be positive"),
        ("pivot_to_far_jaw", 0.0, "pivot_to_far_jaw must be positive"),
        ("pivot_to_near_jaw", -0.1, "pivot_to_near_jaw cannot be negative"),
        ("pivot_to_near_jaw", 20.0, "must be less than pivot_to_far_jaw"),
        ("tube_od_min", 0.0, "tube_od_min must be positive"),
        ("tube_od_max", 1.0, "tube_od_max is smaller"),
        ("dial_step", "2.5", "finite number"),
        ("dial_step", True, "finite number"),
        ("offset_center_reading", math.inf, "finite"),
    ])
    def test_bad_field(self, key: str, value: object, message: str) -> None:
        data = _valid()
        data[key] = value
        with pytest.raises(ValueError, match=message):
            Notcher.from_dict(data)  # type: ignore[arg-type]

    @pytest.mark.parametrize("key", ["id", "name", "kind", "left", "pivot_to_far_jaw", "tube_od_max"])
    def test_missing_required(self, key: str) -> None:
        data = _valid()
        del data[key]
        with pytest.raises(KeyError):
            Notcher.from_dict(data)  # type: ignore[arg-type]

    def test_duplicate_holesaw_ids(self) -> None:
        data = _valid()
        data["holesaws"][1]["id"] = data["holesaws"][0]["id"]
        with pytest.raises(ValueError, match="holesaw ids must be unique"):
            Notcher.from_dict(data)  # type: ignore[arg-type]

    @pytest.mark.parametrize(("swing", "message"), [
        ({"travel": 0.0}, "travel must be positive"),
        ({"travel": 181.0}, "cannot exceed 180"),
        ({"travel": 100.0, "min_cut_through": 120.0}, "past the swing travel"),
        ({"travel": 100.0, "min_cut_through": -1.0}, "cannot be negative"),
        ({"travel": math.nan}, "finite"),
    ])
    def test_bad_swing(self, swing: dict[str, float], message: str) -> None:
        with pytest.raises(ValueError, match=message):
            Swing.from_dict(swing)  # type: ignore[arg-type]

    def test_swing_without_limit(self) -> None:
        swing = Swing.from_dict({"travel": 90.0})  # type: ignore[typeddict-item]
        assert swing.min_cut_through is None and swing.measured_with == ""

    @pytest.mark.parametrize(("diameter", "depth"), [(0.0, 5.0), (4.0, 0.0), (-1.0, 5.0), (math.nan, 5.0)])
    def test_bad_holesaw(self, diameter: float, depth: float) -> None:
        with pytest.raises(ValueError):
            Holesaw("x", diameter, depth)

    def test_lateral_miss_rejects_bad_tube(self) -> None:
        miss = LateralMiss(3.78, 1.304)
        for bad in (0.0, -1.0, math.nan):
            with pytest.raises(ValueError):
                miss.at(bad)
        with pytest.raises(ValueError):
            LateralMiss(math.nan, 1.0)

    def test_dial_reading_rejects_nan(self) -> None:
        with pytest.raises(ValueError):
            _versanotcher().dial_reading(math.nan)


class TestParse:
    def test_skips_invalid_and_duplicate_profiles(self) -> None:
        good = _valid()
        bad = _valid()
        bad["id"] = "other"
        bad["dial_step"] = -1
        data = {"version": "1.0", "notchers": [good, bad, "not an object", copy.deepcopy(good)]}
        notchers, skipped = parse_notcher_data(data)
        assert [n.id for n in notchers] == [good["id"]]
        assert len(skipped) == 3
        assert "index 1" in skipped[0] and "index 2" in skipped[1] and "duplicate id" in skipped[2]

    @pytest.mark.parametrize(("data", "message"), [
        ([], "JSON object"),
        ({"notchers": []}, "Unsupported"),
        ({"version": "2.0", "notchers": []}, "Unsupported"),
        ({"version": "1.0"}, "must be a list"),
        ({"version": "1.0", "notchers": {}}, "must be a list"),
    ])
    def test_bad_structure(self, data: object, message: str) -> None:
        with pytest.raises(NotcherLoadError, match=message):
            parse_notcher_data(data)

    def test_empty_list(self) -> None:
        assert parse_notcher_data({"version": "1.0", "notchers": []}) == ([], [])

    def test_missing_file(self, tmp_path: Path) -> None:
        with pytest.raises(NotcherLoadError, match="Failed to read"):
            read_notchers(tmp_path / "nope.json")

    def test_not_json(self, tmp_path: Path) -> None:
        path = tmp_path / "notchers.json"
        path.write_text("{", encoding="utf-8")
        with pytest.raises(NotcherLoadError, match="not valid JSON"):
            read_notchers(path)

    def test_never_writes(self, tmp_path: Path) -> None:
        path = tmp_path / "notchers.json"
        path.write_text(json.dumps({"version": "1.0", "notchers": [_valid()]}), encoding="utf-8")
        before = path.read_bytes()
        read_notchers(path)
        assert path.read_bytes() == before
