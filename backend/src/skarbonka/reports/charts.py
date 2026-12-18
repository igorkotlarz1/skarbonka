"""Report charts as plain SVG strings, so WeasyPrint can draw them without JavaScript.

Floats here are geometry only (angles, pixel widths). Amounts stay Decimal and are
formatted as text; nothing computed here is ever summed as money.
"""

import math
from collections.abc import Sequence
from decimal import Decimal
from html import escape

from skarbonka.reports.model import ReportCategory, pln

# Distinct, print-safe colours; categories beyond the palette reuse it in order.
PALETTE = (
    "#2f6db5", "#e0803b", "#3c9a5f", "#c4473f", "#8a63b8",
    "#8c6d52", "#d670ad", "#7f7f7f", "#b7b23c", "#3fb0c4",
)  # fmt: skip
PREVIOUS = "#c8ccd2"


def colour(index: int) -> str:
    return PALETTE[index % len(PALETTE)]


def _point(cx: float, cy: float, r: float, angle: float) -> tuple[float, float]:
    # Angle 0 is 12 o'clock, clockwise, like a printed pie chart.
    return cx + r * math.sin(angle), cy - r * math.cos(angle)


def pie_svg(categories: Sequence[ReportCategory], size: int = 200) -> str:
    """Share of each category in the total; categories at or below zero are left out."""
    slices = [(i, c.total) for i, c in enumerate(categories) if c.total > 0]
    whole = sum((total for _, total in slices), Decimal(0))
    r = cx = cy = size / 2
    parts: list[str] = []
    if whole > 0 and len(slices) == 1:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{colour(slices[0][0])}"/>')
    elif whole > 0:
        start = 0.0
        for index, total in slices:
            sweep = float(total / whole) * 2 * math.pi
            x1, y1 = _point(cx, cy, r, start)
            x2, y2 = _point(cx, cy, r, start + sweep)
            large = 1 if sweep > math.pi else 0
            parts.append(
                f'<path d="M{cx},{cy} L{x1:.2f},{y1:.2f} '
                f'A{r},{r} 0 {large} 1 {x2:.2f},{y2:.2f} Z" '
                f'fill="{colour(index)}" stroke="#fff" stroke-width="1"/>'
            )
            start += sweep
    else:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{PREVIOUS}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" '
        f'width="{size}" height="{size}">{"".join(parts)}</svg>'
    )


def bars_svg(categories: Sequence[ReportCategory], with_previous: bool, width: int = 480) -> str:
    """Horizontal bars per category; a grey bar below each for the previous settlement."""
    row = 34 if with_previous else 22
    label, gap = 150, 8
    track = width - label - 90
    biggest = max(
        [Decimal(1)] + [abs(c.total) for c in categories]
        + ([abs(c.previous_total) for c in categories] if with_previous else []),
    )  # fmt: skip
    parts: list[str] = []
    for i, c in enumerate(categories):
        y = i * row + 4
        name = escape(c.name.split("/")[-1])
        parts.append(f'<text x="0" y="{y + 11}" font-size="10">{name}</text>')
        bars = [(c.total, colour(i), y)]
        if with_previous:
            bars.append((c.previous_total, PREVIOUS, y + 14))
        for amount, fill, top in bars:
            length = float(abs(amount) / biggest) * track
            parts.append(
                f'<rect x="{label}" y="{top}" width="{max(length, 0.5):.1f}" height="12" '
                f'fill="{fill}"/>'
                f'<text x="{label + length + gap:.1f}" y="{top + 10}" font-size="9">'
                f"{escape(pln(amount))}</text>"
            )
    height = max(len(categories) * row + 4, 10)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">{"".join(parts)}</svg>'
    )
