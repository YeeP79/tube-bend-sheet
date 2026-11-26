"""
Tests for HTML generator module - runs without Fusion.

Run with: pytest tests/ -v
"""
import re

import pytest

from core.html_generator import _escape_html, generate_html_bend_sheet
from models import (
    BendData,
    BendSheetData,
    GeometrySpecs,
    MarkPosition,
    MaterialInfo,
    PathData,
    PathSegment,
    SheetWarnings,
    StraightSection,
    ToolingInfo,
)
from models.units import UnitConfig


# Test fixtures for unit configurations
@pytest.fixture
def imperial_units() -> UnitConfig:
    """Create imperial (inch) unit configuration."""
    return UnitConfig(
        is_metric=False,
        unit_name='in',
        unit_symbol='"',
        cm_to_unit=1.0 / 2.54,
        default_tube_od='1.75',
        default_precision=16,
        valid_precisions=(0, 4, 8, 16, 32),
    )


@pytest.fixture
def metric_units() -> UnitConfig:
    """Create metric (mm) unit configuration."""
    return UnitConfig(
        is_metric=True,
        unit_name='mm',
        unit_symbol='mm',
        cm_to_unit=10.0,
        default_tube_od='44.45',
        default_precision=1,
        valid_precisions=(0, 1, 2, 5, 10),
    )


@pytest.fixture
def minimal_bend_sheet_data(imperial_units: UnitConfig) -> BendSheetData:
    """Create minimal BendSheetData for testing."""
    return BendSheetData.from_groups(
        tooling=ToolingInfo(component_name="Test Component"),
        geometry=GeometrySpecs(
            tube_od=1.5, clr=4.5, die_offset=0.5,
            precision=16, units=imperial_units, clr_values=[4.5],
        ),
        path=PathData(
            straights=[
                StraightSection(1, 10.0, (0, 0, 0), (10, 0, 0), (10, 0, 0)),
                StraightSection(2, 8.0, (10, 0, 0), (18, 0, 0), (8, 0, 0)),
            ],
            bends=[BendData(number=1, angle=45.0, rotation=None, arc_length=3.14)],
            segments=[
                PathSegment('straight', 'Straight 1', 10.0, 0.0, 10.0, None, None),
                PathSegment('bend', 'BEND 1', 3.14, 10.0, 13.14, 45.0, None),
                PathSegment('straight', 'Straight 2', 8.0, 13.14, 21.14, None, None),
            ],
            mark_positions=[MarkPosition(1, 9.5, 45.0, None)],
            total_centerline=21.14,
            total_cut_length=21.14,
            travel_direction="Left to Right",
        ),
        material=MaterialInfo(min_grip=6.0, extra_material=0.0),
        warnings=SheetWarnings(),
    )


@pytest.fixture
def multi_bend_data(imperial_units: UnitConfig) -> BendSheetData:
    """Create BendSheetData with multiple bends for testing."""
    return BendSheetData.from_groups(
        tooling=ToolingInfo(
            component_name="Multi-Bend Tube",
            bender_name="Rogue RB-2",
            die_name='1.75" x 5.25"',
        ),
        geometry=GeometrySpecs(
            tube_od=1.75, clr=5.25, die_offset=0.75,
            precision=16, units=imperial_units, clr_values=[5.25, 5.25],
        ),
        path=PathData(
            straights=[
                StraightSection(1, 12.0, (0, 0, 0), (12, 0, 0), (12, 0, 0)),
                StraightSection(2, 8.0, (12, 0, 0), (20, 0, 0), (8, 0, 0)),
                StraightSection(3, 10.0, (20, 0, 0), (30, 0, 0), (10, 0, 0)),
            ],
            bends=[
                BendData(number=1, angle=45.0, rotation=None, arc_length=4.0),
                BendData(number=2, angle=90.0, rotation=30.0, arc_length=6.0),
            ],
            segments=[
                PathSegment('straight', 'Straight 1', 12.0, 2.0, 14.0, None, None),
                PathSegment('bend', 'BEND 1', 4.0, 14.0, 18.0, 45.0, None),
                PathSegment('straight', 'Straight 2', 8.0, 18.0, 26.0, None, 30.0),
                PathSegment('bend', 'BEND 2', 6.0, 26.0, 32.0, 90.0, None),
                PathSegment('straight', 'Straight 3', 10.0, 32.0, 42.0, None, None),
            ],
            mark_positions=[
                MarkPosition(1, 13.25, 45.0, None),
                MarkPosition(2, 25.25, 90.0, 30.0),
            ],
            total_centerline=40.0,
            total_cut_length=42.0,
            travel_direction="Top to Bottom",
        ),
        material=MaterialInfo(min_grip=8.0, extra_material=2.0),
        warnings=SheetWarnings(),
    )


class TestEscapeHtml:
    """Test the _escape_html helper function."""

    def test_escape_script_tag(self) -> None:
        result = _escape_html("<script>alert('xss')</script>")
        assert "<script>" not in result
        assert "&lt;script&gt;" in result

    def test_escape_angle_brackets(self) -> None:
        result = _escape_html("<div>content</div>")
        assert "&lt;" in result
        assert "&gt;" in result

    def test_escape_ampersand(self) -> None:
        result = _escape_html("A & B")
        assert "&amp;" in result

    def test_escape_quotes(self) -> None:
        result = _escape_html('He said "hello"')
        assert "&quot;" in result

    def test_none_returns_empty(self) -> None:
        result = _escape_html(None)
        assert result == ""

    def test_normal_text_unchanged(self) -> None:
        text = "Normal component name 123"
        result = _escape_html(text)
        assert result == text

    def test_unicode_preserved(self) -> None:
        text = "Tube 45° bend"
        result = _escape_html(text)
        assert result == text


class TestXssPrevention:
    """Test XSS prevention patterns."""

    def test_script_injection_blocked(self) -> None:
        """Test that script tags are escaped in component names."""
        malicious = "<script>alert('xss')</script>"
        escaped = _escape_html(malicious)
        assert "<script>" not in escaped
        assert "&lt;script&gt;" in escaped

    def test_event_handler_injection_blocked(self) -> None:
        """Test that img tags with event handlers are escaped."""
        malicious = "<img src=x onerror=alert('xss')>"
        escaped = _escape_html(malicious)
        assert "<img" not in escaped
        assert "&lt;img" in escaped

    def test_href_injection_blocked(self) -> None:
        """Test that anchor tags with javascript URLs are escaped."""
        malicious = '<a href="javascript:alert(1)">click</a>'
        escaped = _escape_html(malicious)
        assert "<a" not in escaped
        assert "&lt;a" in escaped

    def test_html_tags_escaped(self) -> None:
        """Test that HTML tags are fully escaped."""
        malicious = "<b>bold</b>"
        escaped = _escape_html(malicious)
        assert "&lt;b&gt;" in escaped

    def test_special_chars_all_escaped(self) -> None:
        """Test all HTML special characters."""
        malicious = '<script>alert("test & \'quote\'")</script>'
        escaped = _escape_html(malicious)
        assert "<" not in escaped
        assert ">" not in escaped
        assert '"' not in escaped or "&quot;" in escaped
        assert "&" not in escaped or "&amp;" in escaped or "&lt;" in escaped


class TestGenerateHtmlBendSheet:
    """Test generate_html_bend_sheet() function."""

    # Happy path tests
    def test_generates_valid_html(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Generated output is valid HTML."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert html.startswith("<!DOCTYPE html>")
        assert "</html>" in html

    def test_html_contains_component_name(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Component name appears in output."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Test Component" in html

    def test_html_contains_all_segments(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """All segments appear in the bend data table."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Straight 1" in html
        assert "BEND 1" in html
        assert "Straight 2" in html

    def test_html_contains_mark_positions(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Mark positions appear in the bender setup table."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "45.0°" in html  # Bend angle

    def test_html_contains_cut_length(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Cut length appears in header."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Cut Length:" in html

    def test_html_contains_clr(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """CLR appears in header and specs."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "CLR:" in html

    # Multi-bend tests
    def test_multi_bend_shows_rotation(
        self, multi_bend_data: BendSheetData
    ) -> None:
        """Multi-bend path shows rotation values."""
        html = generate_html_bend_sheet(multi_bend_data)
        assert "30.0°" in html  # Rotation before bend 2
        assert "BEND 2" in html

    def test_multi_bend_shows_bender_info(
        self, multi_bend_data: BendSheetData
    ) -> None:
        """Bender and die names appear in output."""
        html = generate_html_bend_sheet(multi_bend_data)
        assert "Rogue RB-2" in html
        assert "1.75" in html  # Part of die name

    def test_multi_bend_shows_extra_material(
        self, multi_bend_data: BendSheetData
    ) -> None:
        """Extra material section appears when set."""
        html = generate_html_bend_sheet(multi_bend_data)
        assert "Extra Grip Material" in html
        assert "cut off after bending" in html

    # Defensive: Edge cases
    def test_escapes_special_chars_in_component_name(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Component name with special chars is escaped."""
        minimal_bend_sheet_data.component_name = "<script>alert('xss')</script>"
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "<script>" not in html
        assert "&lt;script&gt;" in html

    def test_clr_mismatch_warning_shown(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """CLR mismatch warning is displayed."""
        minimal_bend_sheet_data.clr_mismatch = True
        minimal_bend_sheet_data.clr_values = [4.5, 4.7]
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "CLR Mismatch" in html
        assert "⚠️" in html

    def test_continuity_errors_displayed(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Continuity errors are displayed."""
        minimal_bend_sheet_data.continuity_errors = ["Gap at bend 1"]
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Continuity Errors" in html
        assert "Gap at bend 1" in html

    def test_empty_bender_name_handled(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Empty bender name doesn't break output."""
        minimal_bend_sheet_data.bender_name = ""
        minimal_bend_sheet_data.die_name = ""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        # Should not have bender info div
        assert "Bender:" not in html

    def test_zero_die_offset_handled(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Zero die offset shows appropriate message."""
        minimal_bend_sheet_data.die_offset = 0.0
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Not specified" in html

    def test_starts_with_arc_noted(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Starting with arc is noted in specs."""
        minimal_bend_sheet_data.starts_with_arc = True
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Starts With" in html
        assert ">Bend<" in html

    def test_ends_with_arc_noted(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Ending with arc is noted in specs."""
        minimal_bend_sheet_data.ends_with_arc = True
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Ends With" in html
        assert ">Bend<" in html

    # Metric unit test
    def test_metric_units_displayed(
        self, metric_units: UnitConfig
    ) -> None:
        """Metric units are displayed correctly."""
        data = BendSheetData.from_groups(
            tooling=ToolingInfo(component_name="Metric Tube"),
            geometry=GeometrySpecs(
                tube_od=38.1, clr=114.3, die_offset=12.7,
                precision=1, units=metric_units, clr_values=[114.3],
            ),
            path=PathData(
                straights=[
                    StraightSection(1, 254.0, (0, 0, 0), (254, 0, 0), (254, 0, 0)),
                    StraightSection(2, 203.2, (254, 0, 0), (457.2, 0, 0), (203.2, 0, 0)),
                ],
                bends=[BendData(number=1, angle=90.0, rotation=None, arc_length=179.5)],
                segments=[
                    PathSegment('straight', 'Straight 1', 254.0, 0.0, 254.0, None, None),
                    PathSegment('bend', 'BEND 1', 179.5, 254.0, 433.5, 90.0, None),
                    PathSegment('straight', 'Straight 2', 203.2, 433.5, 636.7, None, None),
                ],
                mark_positions=[MarkPosition(1, 241.3, 90.0, None)],
                total_centerline=636.7,
                total_cut_length=636.7,
                travel_direction="Left to Right",
            ),
            material=MaterialInfo(min_grip=152.4, extra_material=0.0),
            warnings=SheetWarnings(),
        )
        html = generate_html_bend_sheet(data)
        assert "mm" in html  # Unit symbol appears
        assert "Metric Tube" in html


class TestProcedureCutInstructions:
    """Test procedure generation for cut instructions with allowance."""

    def test_allowance_only_shows_cut_instructions(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Start/end allowance without grip material shows cut instructions."""
        minimal_bend_sheet_data.extra_material = 0.0
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.end_allowance = 0.5
        # When there's no grip extension, effective allowances apply
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        minimal_bend_sheet_data.effective_end_allowance = 0.5
        minimal_bend_sheet_data.total_cut_length = 22.14  # Added 1" (0.5 each end)

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Should have start cut for allowance
        assert "from start of tube" in html
        # Should have end cut for allowance
        assert "from end of tube" in html

    def test_grip_plus_allowance_combined_in_start_cut(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Grip material + allowance are combined in start cut instruction."""
        minimal_bend_sheet_data.extra_material = 1.5  # Grip
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.end_allowance = 0.5
        # User opted in to add allowance even with grip extension
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        minimal_bend_sheet_data.effective_end_allowance = 0.5
        minimal_bend_sheet_data.total_cut_length = 23.14

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Should show combined amount and breakdown
        assert "grip" in html.lower()
        assert "allowance" in html.lower()
        # Should show cut from start
        assert "from start of tube" in html
        # Should show cut from end (just allowance)
        assert "from end of tube" in html

    def test_synthetic_tail_plus_allowance_combined_in_end_cut(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Synthetic tail + allowance are combined in end cut instruction."""
        minimal_bend_sheet_data.extra_material = 0.0
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.end_allowance = 0.5
        # Synthetic tail doesn't affect effective allowances
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        minimal_bend_sheet_data.effective_end_allowance = 0.5
        minimal_bend_sheet_data.has_synthetic_tail = True
        minimal_bend_sheet_data.tail_cut_position = 20.0
        minimal_bend_sheet_data.total_cut_length = 23.0  # 20 + 2.5 tail + 0.5 allowance

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Should show end cut with breakdown
        assert "from end of tube" in html
        assert "tail" in html.lower()
        assert "allowance" in html.lower()

    def test_all_materials_combined_correctly(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """All material types (grip, allowance, tail) handled correctly."""
        minimal_bend_sheet_data.extra_material = 2.0  # Grip
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.end_allowance = 0.5
        # User opted in to add allowance even with grip extension
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        minimal_bend_sheet_data.effective_end_allowance = 0.5
        minimal_bend_sheet_data.has_synthetic_tail = True
        minimal_bend_sheet_data.tail_cut_position = 22.0
        minimal_bend_sheet_data.total_cut_length = 26.0

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Start cut should include grip + allowance
        assert "from start of tube" in html
        # End cut should include tail + allowance
        assert "from end of tube" in html

    def test_no_extra_material_no_cut_instructions(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """No extra material means no cut instructions in procedure."""
        minimal_bend_sheet_data.extra_material = 0.0
        minimal_bend_sheet_data.start_allowance = 0.0
        minimal_bend_sheet_data.end_allowance = 0.0
        minimal_bend_sheet_data.has_synthetic_tail = False

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Should not have cut instructions
        assert "from start of tube" not in html
        assert "from end of tube" not in html

    def test_only_grip_material_no_end_cut(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Only grip material (no allowance) shows only start cut."""
        minimal_bend_sheet_data.extra_material = 2.0
        minimal_bend_sheet_data.start_allowance = 0.0
        minimal_bend_sheet_data.end_allowance = 0.0
        minimal_bend_sheet_data.has_synthetic_tail = False

        html = generate_html_bend_sheet(minimal_bend_sheet_data)

        # Should have start cut
        assert "from start of tube" in html
        # Should NOT have end cut
        assert "from end of tube" not in html


class TestCopeReferenceMarks:
    """Test cope reference mark instruction in procedure section."""

    def test_cope_reference_marks_present(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Reference mark instruction appears when bends exist."""
        html = generate_html_bend_sheet(minimal_bend_sheet_data)
        assert "Before Bend #1" in html
        assert "reference lines" in html
        assert "extrados" in html

    def test_cope_reference_marks_absent_no_bends(
        self, imperial_units: UnitConfig
    ) -> None:
        """Reference mark instruction absent when no bends."""
        data = BendSheetData.from_groups(
            tooling=ToolingInfo(component_name="Straight Tube"),
            geometry=GeometrySpecs(
                tube_od=1.5, clr=4.5, die_offset=0.5,
                precision=16, units=imperial_units, clr_values=[4.5],
            ),
            path=PathData(
                straights=[
                    StraightSection(1, 10.0, (0, 0, 0), (10, 0, 0), (10, 0, 0)),
                ],
                bends=[],
                segments=[
                    PathSegment('straight', 'Straight 1', 10.0, 0.0, 10.0, None, None),
                ],
                mark_positions=[],
                total_centerline=10.0,
                total_cut_length=10.0,
                travel_direction="Left to Right",
            ),
            material=MaterialInfo(min_grip=6.0, extra_material=0.0),
            warnings=SheetWarnings(),
        )
        html = generate_html_bend_sheet(data)
        assert "Before Bend #1" not in html
        assert "reference lines" not in html


class TestPathGeometryStartOffset:
    """Path Geometry table shows pure geometry starting at 0.

    Segment positions are measured on the physical tube, which carries the
    grip extension and the effective start allowance ahead of the path. The
    table must subtract both so Straight 1 always starts at 0.
    """

    @staticmethod
    def _shift(data: BendSheetData, offset: float) -> None:
        data.segments = [
            PathSegment(
                s.segment_type, s.name, s.length,
                s.starts_at + offset, s.ends_at + offset,
                s.bend_angle, s.rotation,
            )
            for s in data.segments
        ]

    @staticmethod
    def _geometry_table(html: str) -> str:
        start = html.index("<h3>Path Geometry</h3>")
        return html[start:html.index("</table>", start)]

    def test_start_allowance_subtracted_from_geometry(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Allowance-only offset: table still starts at 0 and ends at 21 1/8."""
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        self._shift(minimal_bend_sheet_data, 0.5)

        table = self._geometry_table(generate_html_bend_sheet(minimal_bend_sheet_data))

        assert "<td class='right'>0\"</td><td class='right'>10\"</td>" in table
        assert "1/2\"</td><td class='right'>10 1/2\"" not in table

    def test_grip_plus_allowance_subtracted_from_geometry(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Grip + opted-in allowance are both subtracted."""
        minimal_bend_sheet_data.extra_material = 1.5
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        self._shift(minimal_bend_sheet_data, 2.0)

        table = self._geometry_table(generate_html_bend_sheet(minimal_bend_sheet_data))

        assert "<td class='right'>0\"</td><td class='right'>10\"</td>" in table

    def test_skipped_allowance_not_subtracted(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        """Allowance skipped (effective 0) with grip: only grip subtracted."""
        minimal_bend_sheet_data.extra_material = 1.5
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.effective_start_allowance = 0.0
        self._shift(minimal_bend_sheet_data, 1.5)

        table = self._geometry_table(generate_html_bend_sheet(minimal_bend_sheet_data))

        assert "<td class='right'>0\"</td><td class='right'>10\"</td>" in table


class TestBendSheetDataStartOffset:
    """BendSheetData.start_offset = grip extension + effective start allowance."""

    def test_start_offset_sums_grip_and_effective_allowance(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        minimal_bend_sheet_data.extra_material = 1.5
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.effective_start_allowance = 0.5
        assert minimal_bend_sheet_data.start_offset == 2.0

    def test_start_offset_uses_effective_not_requested_allowance(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        minimal_bend_sheet_data.extra_material = 1.5
        minimal_bend_sheet_data.start_allowance = 0.5
        minimal_bend_sheet_data.effective_start_allowance = 0.0
        assert minimal_bend_sheet_data.start_offset == 1.5

    def test_start_offset_ignores_end_allowance(
        self, minimal_bend_sheet_data: BendSheetData
    ) -> None:
        minimal_bend_sheet_data.effective_end_allowance = 0.75
        assert minimal_bend_sheet_data.start_offset == 0.0


# ---------------------------------------------------------------------------
# Cut amount consistency
# ---------------------------------------------------------------------------

_LENGTH = r'((?:\d+ )?\d+(?:/\d+)?)"'


def _parse_inches(text: str) -> float:
    """Parse an imperial format_length string like '4 1/2' into inches."""
    total = 0.0
    for part in text.split():
        if "/" in part:
            num, den = part.split("/")
            total += int(num) / int(den)
        else:
            total += int(part)
    return total


def _build_sheet_from_core(
    imperial_units: UnitConfig,
    first: float,
    last: float,
    starts_with_arc: bool,
    ends_with_arc: bool,
    start_allowance: float,
    end_allowance: float,
    opt_grip: bool,
    opt_tail: bool,
    no_straights: bool = False,
) -> BendSheetData:
    """Build sheet data the way the generator does, using core functions only."""
    from core.calculations import build_segments_and_marks
    from core.grip_tail import calculate_cut_totals, calculate_material_requirements

    if no_straights:
        straights: list[StraightSection] = []
        bends = [BendData(number=1, angle=90.0, rotation=None, arc_length=7.0)]
    else:
        straights = [
            StraightSection(1, first, (0, 0, 0), (first, 0, 0), (first, 0, 0)),
            StraightSection(2, last, (0, 0, 0), (last, 0, 0), (last, 0, 0)),
        ]
        bends = [BendData(number=1, angle=45.0, rotation=None, arc_length=3.0)]
    material = calculate_material_requirements(
        straights=straights, min_grip=6.0, min_tail=4.0, die_offset=0.5,
        starts_with_arc=starts_with_arc, ends_with_arc=ends_with_arc,
        start_allowance=start_allowance, end_allowance=end_allowance,
        add_allowance_with_grip_extension=opt_grip,
        add_allowance_with_tail_extension=opt_tail,
    )
    segments, marks = build_segments_and_marks(
        straights, bends, material.start_offset, 0.5
    )
    centerline = sum(s.length for s in straights) + sum(b.arc_length for b in bends)
    total_cut, tail_cut = calculate_cut_totals(centerline, material)
    return BendSheetData.from_groups(
        tooling=ToolingInfo(component_name="Invariant"),
        geometry=GeometrySpecs(
            tube_od=1.5, clr=4.5, die_offset=0.5,
            precision=16, units=imperial_units, clr_values=[4.5],
        ),
        path=PathData(
            straights=straights, bends=bends, segments=segments,
            mark_positions=marks, total_centerline=centerline,
            total_cut_length=total_cut, travel_direction="Left to Right",
            starts_with_arc=starts_with_arc, ends_with_arc=ends_with_arc,
        ),
        material=MaterialInfo(
            min_grip=6.0, extra_material=material.extra_material, min_tail=4.0,
            has_synthetic_grip=material.has_synthetic_grip,
            has_synthetic_tail=material.has_synthetic_tail,
            grip_cut_position=material.grip_cut_position,
            tail_cut_position=tail_cut,
            start_allowance=start_allowance, end_allowance=end_allowance,
            extra_tail_material=material.extra_tail_material,
            synthetic_tail_material=material.synthetic_tail_material,
            has_tail_extension=material.has_tail_extension,
            effective_start_allowance=material.effective_start_allowance,
            effective_end_allowance=material.effective_end_allowance,
        ),
        warnings=SheetWarnings(),
    )


# (first, last, starts_with_arc, ends_with_arc, start_allow, end_allow,
#  opt_grip, opt_tail, no_straights)
_CUT_CASES = {
    "no_extra": (10.0, 8.0, False, False, 0.0, 0.0, False, False, False),
    "start_allowance": (10.0, 8.0, False, False, 0.5, 0.0, False, False, False),
    "end_allowance": (10.0, 8.0, False, False, 0.0, 0.5, False, False, False),
    "both_allowances": (10.0, 8.0, False, False, 0.5, 0.25, False, False, False),
    "grip_ext_allow_skipped": (4.0, 8.0, False, False, 0.5, 0.0, False, False, False),
    "grip_ext_allow_opted": (4.0, 8.0, False, False, 0.5, 0.0, True, False, False),
    "tail_ext_allow_skipped": (10.0, 2.0, False, False, 0.0, 0.5, False, False, False),
    "tail_ext_allow_opted": (10.0, 2.0, False, False, 0.0, 0.5, False, True, False),
    "synthetic_grip": (8.0, 8.0, True, False, 0.0, 0.0, False, False, False),
    "synthetic_grip_allow_opted": (8.0, 8.0, True, False, 0.5, 0.0, True, False, False),
    "synthetic_grip_allow_skipped": (8.0, 8.0, True, False, 0.5, 0.0, False, False, False),
    "synthetic_tail": (10.0, 8.0, False, True, 0.0, 0.0, False, False, False),
    "synthetic_tail_end_allow": (10.0, 8.0, False, True, 0.0, 0.5, False, False, False),
    "synthetic_both_all_allow": (8.0, 8.0, True, True, 0.5, 0.25, True, True, False),
    "grip_ext_and_tail_ext_opted": (4.0, 2.0, False, False, 0.5, 0.25, True, True, False),
    "single_arc_no_straights": (0.0, 0.0, True, True, 0.5, 0.25, False, False, True),
}


class TestCutAmountsInvariant:
    """start cut + path centerline + end cut == total cut length.

    The green Cut Instructions box and the procedure must give the same
    numbers, and the parts named in each breakdown must sum to the amount.
    """

    @staticmethod
    def _amounts(html: str) -> dict[str, list[float]]:
        found: dict[str, list[float]] = {}
        patterns = {
            "cut_to": r"Cut tube to " + _LENGTH,
            "proc_start": r"Cut off " + _LENGTH + r" from start of tube",
            "proc_end": r"Cut off " + _LENGTH + r" from end of tube",
            "box_start": r"Cut <b>" + _LENGTH + r"</b> from <b>START</b>",
            "box_end": r"Cut <b>" + _LENGTH + r"</b> from <b>END</b>",
        }
        for key, pat in patterns.items():
            found[key] = [_parse_inches(m) for m in re.findall(pat, html)]
        return found

    @pytest.mark.parametrize("case", list(_CUT_CASES), ids=list(_CUT_CASES))
    def test_cut_amounts_sum_to_total(
        self, imperial_units: UnitConfig, case: str
    ) -> None:
        data = _build_sheet_from_core(imperial_units, *_CUT_CASES[case])
        html = generate_html_bend_sheet(data)
        found = self._amounts(html)

        assert found["cut_to"] == [pytest.approx(data.total_cut_length)]
        start = found["proc_start"][0] if found["proc_start"] else 0.0
        end = found["proc_end"][0] if found["proc_end"] else 0.0
        assert start + data.total_centerline + end == pytest.approx(
            data.total_cut_length
        )
        assert start == pytest.approx(data.start_offset)
        assert end == pytest.approx(data.end_offset)
        # Cut box (when shown) agrees with the procedure exactly
        for box in found["box_start"]:
            assert box == pytest.approx(start)
        for box in found["box_end"]:
            assert box == pytest.approx(end)
        assert bool(found["box_start"]) == data.has_synthetic_grip
        assert bool(found["box_end"]) == data.has_synthetic_tail
        # The tail cut position marks the same boundary as the end cut
        if data.tail_cut_position is not None:
            assert data.total_cut_length - data.tail_cut_position == pytest.approx(end)

    @pytest.mark.parametrize("case", list(_CUT_CASES), ids=list(_CUT_CASES))
    def test_breakdown_parts_sum_to_amount(
        self, imperial_units: UnitConfig, case: str
    ) -> None:
        data = _build_sheet_from_core(imperial_units, *_CUT_CASES[case])
        html = generate_html_bend_sheet(data)
        for line in re.findall(r"<li[^>]*>.*?</li>", html):
            plain = re.sub(r"<[^>]+>", "", line)
            m = re.search(r"\(([^)]*\+[^)]*)\)", plain)
            if not m or not re.search(r"(from (start|end|START|END)|First )", plain):
                continue
            amount = _parse_inches(re.search(_LENGTH, plain).group(1))  # type: ignore[union-attr]
            parts = [_parse_inches(p) for p in re.findall(_LENGTH, m.group(1))]
            assert sum(parts) == pytest.approx(amount), plain


class TestEndCutBreakdown:
    """End cut names each part once and never double-counts the allowance."""

    def test_synthetic_tail_with_end_allowance(
        self, imperial_units: UnitConfig
    ) -> None:
        data = _build_sheet_from_core(
            imperial_units, *_CUT_CASES["synthetic_tail_end_allow"]
        )
        html = generate_html_bend_sheet(data)
        assert data.total_cut_length == pytest.approx(25.5)  # 21 + 4 + 0.5
        assert 'Cut off 4 1/2" from end of tube (4" synthetic tail + 1/2" allowance)' in html
        assert 'Cut <b>4 1/2"</b> from <b>END</b>' in html
        assert 'Cut off 5" from end of tube' not in html

    def test_synthetic_tail_without_allowance(
        self, imperial_units: UnitConfig
    ) -> None:
        data = _build_sheet_from_core(imperial_units, *_CUT_CASES["synthetic_tail"])
        html = generate_html_bend_sheet(data)
        assert 'Cut off 4" from end of tube</li>' in html
        assert 'Cut <b>4"</b> from <b>END</b>' in html

    def test_tail_extension_with_opted_allowance(
        self, imperial_units: UnitConfig
    ) -> None:
        data = _build_sheet_from_core(
            imperial_units, *_CUT_CASES["tail_ext_allow_opted"]
        )
        html = generate_html_bend_sheet(data)
        assert 'Cut off 2 1/2" from end of tube (2" tail extension + 1/2" allowance)' in html


class TestStartCutBreakdown:
    """Start cut in the box and procedure both equal start_offset."""

    def test_synthetic_grip_with_opted_allowance(
        self, imperial_units: UnitConfig
    ) -> None:
        data = _build_sheet_from_core(
            imperial_units, *_CUT_CASES["synthetic_grip_allow_opted"]
        )
        html = generate_html_bend_sheet(data)
        assert 'Cut <b>6 1/2"</b> from <b>START</b>' in html
        assert 'Cut <b>6"</b> from <b>START</b>' not in html
        assert 'Cut off 6 1/2" from start of tube' in html
