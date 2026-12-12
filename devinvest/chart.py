"""High-resolution Unicode Braille terminal chart renderer."""

from datetime import datetime
from typing import List, Tuple

# Braille dot bit offsets: (col 0..1, row 0..3) -> bit
_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def format_price(value: float, currency: str = "", symbol: str = "") -> str:
    """Format price/points nicely for BRL, USD, or index points."""
    if symbol == "^BVSP" or (not currency and value > 10000):
        return f"{value:,.0f} pts".replace(",", ".")
    if symbol == "USDBRL=X":
        return f"R$ {value:,.4f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if currency == "BRL":
        return f"R$ {value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if currency == "USD":
        return f"$ {value:,.2f}"
    return f"{value:,.2f}"


def _format_axis_val(value: float, symbol: str) -> str:
    if symbol == "^BVSP":
        return f"{value:,.0f}".replace(",", ".")
    if symbol == "USDBRL=X":
        return f"{value:.3f}"
    if abs(value) >= 1000:
        return f"{value:,.0f}"
    return f"{value:.2f}"


def _format_time_label(ts: int, timeframe: str) -> str:
    if ts <= 0:
        return ""
    dt = datetime.fromtimestamp(ts)
    if timeframe == "1D":
        return dt.strftime("%H:%M")
    if timeframe in ("5D", "1M", "6M"):
        return dt.strftime("%d/%m")
    return dt.strftime("%m/%y")


def render_braille_chart(
    values: List[float],
    timestamps: List[int],
    timeframe: str,
    width: int,
    height: int,
    symbol: str = "",
) -> Tuple[List[str], str]:
    """Render a line chart into terminal rows using Unicode Braille.

    Returns (lines, x_axis_line).
    """
    if width < 16 or height < 4:
        return (["Terminal muito pequeno para gráfico."], "")

    if not values:
        pad = [" " * width for _ in range(height)]
        msg = "Sem dados históricos disponíveis"
        mid = height // 2
        pad[mid] = msg.center(width)[:width]
        return (pad, "")

    y_label_w = 10
    plot_cols = max(8, width - y_label_w - 2)
    plot_rows = max(3, height)

    px_w = plot_cols * 2
    px_h = plot_rows * 4

    vmin = min(values)
    vmax = max(values)
    span = vmax - vmin
    if span <= 1e-9:
        vmin -= 1.0
        vmax += 1.0
        span = 2.0

    # Resample values to px_w horizontal pixels
    n = len(values)
    coords: List[Tuple[int, int]] = []
    for x in range(px_w):
        if px_w == 1 or n == 1:
            val = values[0]
        else:
            pos = (x / (px_w - 1)) * (n - 1)
            i0 = int(pos)
            i1 = min(n - 1, i0 + 1)
            frac = pos - i0
            val = values[i0] * (1.0 - frac) + values[i1] * frac
        norm = (val - vmin) / span
        y = int(round((1.0 - norm) * (px_h - 1)))
        y = max(0, min(px_h - 1, y))
        coords.append((x, y))

    # Draw continuous line into pixel grid
    grid = [[0] * plot_cols for _ in range(plot_rows)]

    def set_pixel(px: int, py: int) -> None:
        if 0 <= px < px_w and 0 <= py < px_h:
            cx, rx = divmod(px, 2)
            cy, ry = divmod(py, 4)
            grid[cy][cx] |= _BRAILLE_BITS[ry][rx]

    for i in range(len(coords)):
        x0, y0 = coords[i]
        set_pixel(x0, y0)
        if i + 1 < len(coords):
            x1, y1 = coords[i + 1]
            # Vertical interpolation for smooth lines
            step = 1 if y1 >= y0 else -1
            for yy in range(y0, y1 + step, step):
                set_pixel(x0, yy)

    # Assemble lines with Y-axis labels
    lines: List[str] = []
    mid_row = plot_rows // 2
    vmid = (vmax + vmin) / 2.0
    for r in range(plot_rows):
        if r == 0:
            lbl = _format_axis_val(vmax, symbol).rjust(y_label_w)
        elif r == mid_row:
            lbl = _format_axis_val(vmid, symbol).rjust(y_label_w)
        elif r == plot_rows - 1:
            lbl = _format_axis_val(vmin, symbol).rjust(y_label_w)
        else:
            lbl = " " * y_label_w

        braille_row = "".join(chr(0x2800 + cell) for cell in grid[r])
        lines.append(f"{lbl} │{braille_row}")

    # X-axis labels
    left_lbl = _format_time_label(timestamps[0], timeframe) if timestamps else ""
    mid_lbl = (
        _format_time_label(timestamps[len(timestamps) // 2], timeframe)
        if timestamps
        else ""
    )
    right_lbl = _format_time_label(timestamps[-1], timeframe) if timestamps else ""

    axis_prefix = " " * y_label_w + " └"
    bar_w = plot_cols
    x_chars = [" "] * bar_w
    for idx, ch in enumerate(left_lbl):
        if idx < bar_w:
            x_chars[idx] = ch
    mid_start = max(len(left_lbl) + 2, (bar_w - len(mid_lbl)) // 2)
    if mid_start + len(mid_lbl) < bar_w - len(right_lbl) - 1:
        for idx, ch in enumerate(mid_lbl):
            x_chars[mid_start + idx] = ch
    right_start = max(0, bar_w - len(right_lbl))
    for idx, ch in enumerate(right_lbl):
        if right_start + idx < bar_w:
            x_chars[right_start + idx] = ch

    x_axis = axis_prefix + "".join(x_chars)
    return lines, x_axis
