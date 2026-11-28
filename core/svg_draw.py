"""SVG drawing primitives for 1:1 printed shop sheets (wrap templates, notcher strips).

Coordinates are inches; the root's width and height carry the "in" unit so a page prints at
true size. Zero Fusion dependencies.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

FONT_FAMILY = "Arial, Helvetica, sans-serif"
FONT_SIZE_SMALL = 0.09
"""Small text (inches)."""
SCALE_BAR_LENGTH = 1.0
"""The 1-inch scale bar printed for print verification."""


def create_svg_root(width: float, height: float) -> ET.Element:
    """Create the SVG root element with proper dimensions for 1:1 printing."""
    svg = ET.Element("svg")
    svg.set("xmlns", "http://www.w3.org/2000/svg")
    svg.set("width", f"{width}in")
    svg.set("height", f"{height}in")
    svg.set("viewBox", f"0 0 {width} {height}")
    return svg


def add_template_background(
    svg: ET.Element, x: float, y: float, w: float, h: float,
) -> None:
    """Draw the template area background and border."""
    rect = ET.SubElement(svg, "rect")
    rect.set("x", f"{x}")
    rect.set("y", f"{y}")
    rect.set("width", f"{w}")
    rect.set("height", f"{h}")
    rect.set("fill", "white")
    rect.set("stroke", "#333333")
    rect.set("stroke-width", "0.01")


def add_scale_bar(svg: ET.Element, x: float, y: float) -> None:
    """Add a 1-inch scale bar for print verification."""
    bar_y = y
    add_line(svg, x, bar_y, x + SCALE_BAR_LENGTH, bar_y, "#000000", 0.015)
    # End ticks
    add_line(svg, x, bar_y - 0.05, x, bar_y + 0.05, "#000000", 0.01)
    add_line(svg, x + SCALE_BAR_LENGTH, bar_y - 0.05, x + SCALE_BAR_LENGTH, bar_y + 0.05, "#000000", 0.01)
    add_text(svg, x + SCALE_BAR_LENGTH / 2, bar_y + 0.12, '1" scale bar — verify before cutting',
              FONT_SIZE_SMALL, "#000000", "middle")


def add_line(
    svg: ET.Element, x1: float, y1: float, x2: float, y2: float,
    color: str, width: float,
) -> None:
    """Add a solid line to the SVG."""
    line = ET.SubElement(svg, "line")
    line.set("x1", f"{x1}")
    line.set("y1", f"{y1}")
    line.set("x2", f"{x2}")
    line.set("y2", f"{y2}")
    line.set("stroke", color)
    line.set("stroke-width", f"{width}")


def add_dashed_line(
    svg: ET.Element, x1: float, y1: float, x2: float, y2: float,
    color: str, width: float,
) -> None:
    """Add a dashed line to the SVG."""
    line = ET.SubElement(svg, "line")
    line.set("x1", f"{x1}")
    line.set("y1", f"{y1}")
    line.set("x2", f"{x2}")
    line.set("y2", f"{y2}")
    line.set("stroke", color)
    line.set("stroke-width", f"{width}")
    line.set("stroke-dasharray", "0.05,0.03")


def add_text(
    svg: ET.Element, x: float, y: float, text: str,
    font_size: float, color: str, anchor: str,
) -> None:
    """Add text to the SVG."""
    elem = ET.SubElement(svg, "text")
    elem.set("x", f"{x}")
    elem.set("y", f"{y}")
    elem.set("font-family", FONT_FAMILY)
    elem.set("font-size", f"{font_size}")
    elem.set("fill", color)
    elem.set("text-anchor", anchor)
    elem.text = text


def add_vertical_text(
    svg: ET.Element, x: float, y: float, text: str,
    font_size: float, color: str,
) -> None:
    """Add vertically rotated text (reads bottom-to-top)."""
    elem = ET.SubElement(svg, "text")
    elem.set("x", f"{x}")
    elem.set("y", f"{y}")
    elem.set("font-family", FONT_FAMILY)
    elem.set("font-size", f"{font_size}")
    elem.set("fill", color)
    elem.set("text-anchor", "start")
    elem.set("transform", f"rotate(-90,{x},{y})")
    elem.text = text
