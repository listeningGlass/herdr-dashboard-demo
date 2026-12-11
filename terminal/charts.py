"""Chart pieces for the terminal dashboard, drawn with Unicode text: braille dots (2x4 per cell) for lines,
eighth blocks for bars, cell backgrounds for bands, heatmaps and ranges.

Colors follow the desktop mod: gray for normal, color only for what is abnormal; red and amber are reserved for the
two alert levels; regions use three hues that stay apart under color-vision deficiency; sequential data uses one
blue ramp."""

import math

import fmt
from fmt import clamp
from tui import Canvas, PLAIN, style, with_bg

# ---- palette

DARK = {
    "region": {"us-east": "#338ced", "eu-west": "#e76624", "ap-south": "#00a888"},
    "pct": {"p50": "#1b64be", "p95": "#338ced", "p99": "#84b9f3"},
    "seq": ["#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#6aabf1",
            "#84b9f3", "#9dc8f7", "#b6d5f8", "#cce3fd"],
    "better": "#338ced", "worse": "#eb6263",
    "sub": "#9aa1ab", "faint": "#6a707a", "border": "#3a3f47", "grid": "#30343b", "context": "#6b6f78",
    "wash": "#262a31", "track": "#2a2e35", "select": "#253044", "cursor": "#39414f",
    "tint": {"critical": "#3b1d20", "warning": "#3a3119"},
    "bullet": ["#2b2e34", "#383c43", "#4a4f57"],
    "ok_cell": "#33373e",
}
LIGHT = {
    "region": {"us-east": "#257de0", "eu-west": "#f47230", "ap-south": "#00b894"},
    "pct": {"p50": "#84b9f3", "p95": "#2370cd", "p99": "#0e3d7e"},
    "seq": ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd",
            "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"],
    "better": "#257de0", "worse": "#ec4647",
    "sub": "#5b616a", "faint": "#8b919a", "border": "#c5c9d0", "grid": "#e0e3e7", "context": "#a3a6ad",
    "wash": "#e8ebef", "track": "#e3e6ea", "select": "#dbe6f5", "cursor": "#cdd6e4",
    "tint": {"critical": "#fbe1e1", "warning": "#fcefd0"},
    "bullet": ["#eceef1", "#dcdfe4", "#c7cbd2"],
    "ok_cell": "#dfe2e6",
}
STATUS = {"critical": "#dc3c3d", "warning": "#fbb315"}
ON_STATUS = {"critical": "#ffffff", "warning": "#111111"}
STATUS_ICON = {"critical": "◆", "warning": "▲"}
STATUS_WORD = {"critical": "Page", "warning": "Watch"}


class Pal:
    def __init__(self, light=False):
        d = LIGHT if light else DARK
        self.light = light
        for k, v in d.items():
            setattr(self, k, v)
        self.text = None  # the terminal's own foreground
        self.status = STATUS
        self.on_status = ON_STATUS
        self.accent = d["region"]["us-east"]
        self.T = style()                       # body text
        self.B = style(bold=True)              # strong text
        self.SUB = style(self.sub)
        self.FAINT = style(self.faint)
        self.BORDER = style(self.border)


# ---- small helpers


def mark(cv, x, y, level, pal):
    """The status shape alone: ◆ for a page, ▲ for a watch."""
    return cv.text(x, y, STATUS_ICON[level], style(pal.status[level], None, True))


def chip(cv, x, y, level, pal, pulse=False, word=None):
    """A filled status chip, ' ◆ Page '. A pulsing chip blinks until it is acknowledged."""
    label = f" {STATUS_ICON[level]} {word or STATUS_WORD[level]} "
    end = cv.text(x, y, label, style(pal.on_status[level], pal.status[level], True))
    if pulse:
        cv.pulse(x, y, len(label))
    return end


def legend_swatch(cv, x, y, color, label, pal, kind="block"):
    sym = {"block": "■", "line": "━", "dash": "┄", "dot": "●"}.get(kind, kind)
    x = cv.text(x, y, sym, style(color))
    return cv.text(x + 1, y, label, pal.SUB) + 2


EIGHTHS_UP = " ▁▂▃▄▅▆▇█"
EIGHTHS_RIGHT = " ▏▎▍▌▋▊▉█"


def hbar(cv, x, y, w, frac, color, track=None):
    """A left-aligned bar filling `frac` of w cells, in eighths of a cell."""
    frac = clamp(frac, 0, 1)
    units = round(frac * w * 8)
    for i in range(w):
        u = clamp(units - i * 8, 0, 8)
        cv.cell(x + i, y, EIGHTHS_RIGHT[u] if u else " ", style(color, track))


def meter(cv, x, y, w, share, pal, status=None):
    """A ratio against its limit: a filled bar on a track of the same hue."""
    fill = pal.status[status] if status else pal.seq[8]
    hbar(cv, x, y, w, share / 100, fill, pal.track)


def bullet(cv, x, y, w, value, maxv, ranges, target, pal, status=None, better="low"):
    """Few's bullet graph in one row: qualitative ranges as backgrounds (darker = worse when lower is better), the
    measure as a heavy bar, the target as a vertical tick."""
    shades = list(pal.bullet[: len(ranges)])
    if better == "high":
        shades.reverse()
    color = pal.status[status] if status else pal.text
    fill = clamp(value, 0, maxv) / maxv * w
    tcell = None if target is None else clamp(int(target / maxv * w), 0, w - 1)
    for i in range(w):
        mid = (i + 0.5) / w * maxv
        k = next((j for j, r in enumerate(ranges) if mid <= r), len(ranges) - 1)
        bg = shades[min(k, len(shades) - 1)]
        covered = fill - i
        if covered >= 1:
            ch = "━"
        elif covered >= 0.5:
            ch = "╸"
        else:
            ch = " "
        st = style(color, bg)
        if i == tcell:
            ch = "╋" if ch == "━" else "┫" if ch == "╸" else "┃"
            st = style(pal.text if ch == "┃" else color, bg, True)
        cv.cell(x + i, y, ch, st)


def diverging(cv, x, y, w, v, max_abs, pal):
    """Better or worse than a baseline: bars grow from a center line, blue for better (negative), red for worse."""
    half = (w - 1) // 2
    cx = x + half
    cv.cell(cx, y, "│", style(pal.faint))
    n2 = round(clamp(abs(v), 0, max_abs) / max_abs * half * 2)  # in half cells
    color = pal.worse if v > 0 else pal.better
    for i in range(half):
        units = clamp(n2 - i * 2, 0, 2)
        if not units:
            break
        if v > 0:
            cv.cell(cx + 1 + i, y, "█" if units == 2 else "▌", style(color))
        else:
            cv.cell(cx - 1 - i, y, "█" if units == 2 else "▐", style(color))


def segmented(cv, x, y, w, h, parts, pal):
    """One whole split into parts, each at least one cell, labelled where the label fits."""
    total = sum(p["value"] for p in parts) or 1
    widths = [max(1, round(p["value"] / total * w)) for p in parts]
    while sum(widths) > w:
        i = widths.index(max(widths))
        widths[i] -= 1
    widths[widths.index(max(widths))] += w - sum(widths)
    cx = x
    for p, pw in zip(parts, widths):
        for yy in range(h):
            cv.fill(cx, y + yy, pw, 1, " ", style(None, p["color"]))
        share = p["value"] / total * 100
        label = f"{share:.{1 if share < 10 else 0}f}%"
        if pw >= len(label) + 2:
            cv.text(cx + (pw - len(label)) // 2, y + h // 2, label, style(p.get("ink"), p["color"], True))
        cx += pw


BIG = {
    "0": ["█▀█", "█ █", "▀▀▀"], "1": ["▀█ ", " █ ", "▀▀▀"], "2": ["▀▀█", "█▀▀", "▀▀▀"], "3": ["▀▀█", " ▀█", "▀▀▀"],
    "4": ["█ █", "▀▀█", "  ▀"], "5": ["█▀▀", "▀▀█", "▀▀▀"], "6": ["█▀▀", "█▀█", "▀▀▀"], "7": ["▀▀█", "  █", "  ▀"],
    "8": ["█▀█", "█▀█", "▀▀▀"], "9": ["█▀█", "▀▀█", "▀▀▀"], "-": ["   ", "▀▀▀", "   "],
}


def big_text(cv, x, y, s, st):
    """Three-row block digits for a hero figure (digits and minus); returns the width used."""
    cx = x
    for ch in s:
        glyph = BIG.get(ch)
        if not glyph:
            continue
        for r, row in enumerate(glyph):
            cv.text(cx, y + r, row, st)
        cx += len(glyph[0]) + 1
    return cx - x


# ---- braille plotting

_BITS = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))  # [row][col]


class Plot:
    """A braille drawing area of w x h cells (2w x 4h dots), with data scales x: xlo..xhi, y: ylo..yhi."""

    def __init__(self, w, h, xlo, xhi, ylo, yhi):
        self.w, self.h = max(1, w), max(1, h)
        self.xlo, self.xhi, self.ylo, self.yhi = xlo, xhi, ylo, yhi
        self.mask = [[0] * self.w for _ in range(self.h)]
        self.color = [[None] * self.w for _ in range(self.h)]

    def dx(self, x):
        span = (self.xhi - self.xlo) or 1
        return clamp(round((x - self.xlo) / span * (self.w * 2 - 1)), 0, self.w * 2 - 1)

    def dy(self, y):
        span = (self.yhi - self.ylo) or 1
        return clamp(round((1 - (y - self.ylo) / span) * (self.h * 4 - 1)), 0, self.h * 4 - 1)

    def row_of(self, y):
        """The cell row a data value falls in."""
        return self.dy(y) // 4

    def col_of(self, x):
        return self.dx(x) // 2

    def dot(self, px, py, color):
        if 0 <= px < self.w * 2 and 0 <= py < self.h * 4:
            cx, cy = px // 2, py // 4
            self.mask[cy][cx] |= _BITS[py % 4][px % 2]
            self.color[cy][cx] = color

    def seg(self, x0, y0, x1, y1, color, dash=None, phase=0):
        """A line between two dot positions (Bresenham); dash = (on, off) in dots. Returns the dash phase."""
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            if dash is None or phase % (dash[0] + dash[1]) < dash[0]:
                self.dot(x0, y0, color)
            phase += 1
            if x0 == x1 and y0 == y1:
                return phase
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def line(self, xs, ys, color, dash=None):
        pts = [(self.dx(x), self.dy(y)) for x, y in zip(xs, ys) if y is not None and math.isfinite(y)]
        if len(pts) == 1:
            self.dot(pts[0][0], pts[0][1], color)
        phase = 0
        for (a, b), (c, d) in zip(pts, pts[1:]):
            phase = self.seg(a, b, c, d, color, dash, phase)

    def hline(self, y, color, dash=(2, 2)):
        self.seg(0, self.dy(y), self.w * 2 - 1, self.dy(y), color, dash)

    def big_dot(self, x, y, color):
        px, py = self.dx(x), self.dy(y)
        for ox in (0, 1):
            for oy in (-1, 0, 1):
                self.dot(px + ox - (px % 2), py + oy, color)

    def flush(self, cv, ox, oy):
        """Write the dots onto the canvas, keeping each cell's background."""
        for cy in range(self.h):
            row_m, row_c = self.mask[cy], self.color[cy]
            y = oy + cy
            if not (0 <= y < cv.h):
                continue
            for cx in range(self.w):
                m = row_m[cx]
                if m:
                    x = ox + cx
                    if 0 <= x < cv.w:
                        cv.ch[y][x] = chr(0x2800 + m)
                        cv.st[y][x] = (row_c[cx], cv.st[y][x][1], False, False)


def empty(cv, x, y):
    return 0 <= x < cv.w and 0 <= y < cv.h and cv.ch[y][x] in (" ", "┈")


def vrule(cv, x, y, h, color, ch="┆"):
    """A vertical rule through cells that hold no data."""
    for yy in range(y, y + h):
        if empty(cv, x, yy):
            cv.ch[yy][x] = ch
            cv.st[yy][x] = (color, cv.st[yy][x][1], False, False)


def grid_rows(cv, x, y, w, rows, pal):
    """Faint gridlines at the given cell rows."""
    for r in rows:
        cv.fill(x, y + r, w, 1, "┈", style(pal.grid))


def band_cells(cv, x, y, plot, los, his, color):
    """Shade, per cell column, the rows between two series (a normal range, p50 to p99)."""
    n = len(los)
    if n == 0:
        return
    for cx in range(plot.w):
        i0 = int(cx / plot.w * (n - 1))
        i1 = min(n - 1, int(math.ceil((cx + 1) / plot.w * (n - 1))))
        lo = min(los[i0: i1 + 1])
        hi = max(his[i0: i1 + 1])
        r0, r1 = plot.row_of(hi), plot.row_of(lo)
        cv.paint_bg(x + cx, y + r0, 1, r1 - r0 + 1, color)


def sparkline(cv, x, y, w, h, values, pal, band=None, color=None, emphasis=False, lo=None, hi=None):
    """Tufte's sparkline: the normal band shaded behind a braille line, the last point marked."""
    allv = list(values) + ((band["lo"] + band["hi"]) if band else [])
    mn = min(allv) if lo is None else lo
    mx = max(allv) if hi is None else hi
    pad = (mx - mn) * 0.08 or 1
    p = Plot(w, h, 0, len(values) - 1, mn - pad, mx + pad)
    if band:
        band_cells(cv, x, y, p, band["lo"], band["hi"], pal.wash)
    line = color if color else (pal.text if emphasis else pal.context)
    p.line(range(len(values)), values, line)
    p.big_dot(len(values) - 1, values[-1], color if color else (pal.text if emphasis else pal.sub))
    p.flush(cv, x, y)


# ---- time axes and the time chart


def axis_indices(times, rng, count):
    n = len(times)
    if rng == "7d":
        return [i for i, m in enumerate(times) if i > 0 and fmt.local(m).hour == 0]
    every = max(1, round(n / max(1, count)))
    return sorted(range(n - 1, -1, -every))


def x_axis(cv, x, y, w, times, rng, pal, count=None):
    """Time labels under a plot of width w, spaced so they never overlap."""
    n = len(times)
    count = count or max(2, w // 12)
    taken = []
    for i in reversed(axis_indices(times, rng, count)):
        label = fmt.time_label(times[i], rng)
        cx = x + (round(i / (n - 1) * (w - 1)) if n > 1 else w // 2)
        lx = clamp(cx - len(label) // 2, x, x + w - len(label))
        if any(lx < b + 2 and lx + len(label) + 2 > a for a, b in taken):
            continue
        taken.append((lx, lx + len(label)))
        cv.text(lx, y, label, pal.FAINT)


def marker_labels(cv, y, x0, x1, placed, pal):
    """Deploy markers on one row: a ▾ at each marker's column and its label beside it. The bad deploy's label
    always shows (it may cover a nearby ▾; that deploy's dashed line still shows); another label that would cover
    a label or a ▾ is left out."""
    marks = [(mx, mx + 1) for mx, _ in placed]
    labels = []
    for mx, mk in placed:
        cv.cell(mx, y, "▾", style(pal.status["critical"] if mk["bad"] else pal.faint))
    for mx, mk in sorted(placed, key=lambda p: not p[1]["bad"]):
        label = mk["label"]
        lx = mx - len(label) if mx + len(label) + 1 > x1 else mx + 1
        if lx < x0:
            continue
        span = (lx - 1, lx + len(label) + 1)
        blockers = labels + ([] if mk["bad"] else [m for m in marks if m != (mx, mx + 1)])
        if any(a < span[1] and span[0] < b for a, b in blockers):
            continue
        labels.append((lx, lx + len(label)))
        color = pal.status["critical"] if mk["bad"] else pal.faint
        cv.text(lx, y, label, style(color, None, mk["bad"]))


def place_labels(rows, lo, hi):
    """Spread label rows apart so none share a row (keeps order, stays in lo..hi)."""
    order = sorted(range(len(rows)), key=lambda i: rows[i])
    out = list(rows)
    for k in range(1, len(order)):
        if out[order[k]] <= out[order[k - 1]]:
            out[order[k]] = out[order[k - 1]] + 1
    for k in range(len(order) - 1, -1, -1):
        cap = hi if k == len(order) - 1 else out[order[k + 1]] - 1
        out[order[k]] = min(out[order[k]], cap)
    return [clamp(r, lo, hi) for r in out]


def time_chart(cv, x, y, w, h, ui, cid, times, series, rng, fmtv, tick=None, refs=(), markers=(), band=None,
               end_labels=True, hint=True):
    """A line chart over time: gridlines, a shared y scale from 0, reference lines, deploy markers, direct labels at
    the line ends, and a cursor (left/right keys or a click) that reads every series at one time.
    Uses exactly h rows."""
    pal = ui.pal
    tick = tick or (lambda v: fmt.num(v))
    vals = [v for s in series for v in s["values"]] + [r["v"] for r in refs]
    lo, hi, ticks = fmt.nice_ticks(0, max(vals) * 1.05 if vals else 1, 4)
    top = 1 if markers else 0
    ph = max(3, h - top - 2)
    gw = max(len(tick(t)) for t in ticks) + 1
    lw = (max(len(s["name"]) for s in series) + 2) if end_labels else 0
    pw = max(8, w - gw - lw)
    px, py = x + gw, y + top
    n = len(times)
    plot = Plot(pw, ph, 0, max(1, n - 1), lo, hi)

    grid_rows(cv, px, py, pw, sorted({plot.row_of(t) for t in ticks}), pal)
    for t in ticks:
        lab = tick(t)
        cv.text(px - 1 - len(lab), py + plot.row_of(t), lab, pal.FAINT)
    if band:
        band_cells(cv, px, py, plot, band["lo"], band["hi"], pal.wash)
    cur = ui.cursor_index(n)
    if cur is not None:
        cv.paint_bg(px + plot.col_of(cur), py, 1, ph, pal.cursor)
    for r in refs:
        plot.hline(r["v"], pal.sub, (2, 2))
    for s in series:
        plot.line(range(n), s["values"], s["color"])
    plot.flush(cv, px, py)

    for mk in markers:
        vrule(cv, px + plot.col_of(mk["i"]), py, ph, pal.status["critical"] if mk["bad"] else pal.faint)
    marker_labels(cv, y, px, px + pw, [(px + plot.col_of(mk["i"]), mk) for mk in markers], pal)

    if end_labels:
        rows = place_labels([plot.row_of(s["values"][-1]) for s in series], 0, ph - 1)
        for s, r in zip(series, rows):
            cv.text(px + pw + 1, py + r, s["name"], style(s["color"], None, True))

    x_axis(cv, px, py + ph, pw, times, rng, pal)
    cv.hit(px, py, pw, ph, ("cursor", n, px, pw))

    ry = py + ph + 1
    if cur is not None:
        when = fmt.hm(times[cur]) if rng != "7d" else f"{fmt.time_label(times[cur], rng)} {fmt.hm(times[cur])}"
        cx = cv.text(x, ry, f"▸ {when}", pal.B)
        for s in series:
            cx = cv.text(cx + 2, ry, s["name"], style(s["color"]))
            cx = cv.text(cx + 1, ry, fmtv(s["values"][cur]), pal.B)
    else:
        cx = x
        for r in refs:
            cx = legend_swatch(cv, cx, ry, pal.sub, r["label"], pal, "dash")
        if markers:
            cx = legend_swatch(cv, cx, ry, pal.faint, "deploy", pal, "┆")
        if hint:
            cv.text(cx, ry, "←/→ read values", pal.FAINT)
    return h


def time_table(cv, x, y, w, h, ui, times, series, rng, fmtv):
    """The numbers behind a time chart, newest first, as many rows as fit."""
    pal = ui.pal
    colw = max(10, max(len(s["name"]) for s in series) + 2)
    cv.text(x, y, "Time", pal.SUB)
    for k, s in enumerate(series):
        name = s["name"]
        cv.text(x + 12 + k * colw + colw - len(name) - 1, y, name, style(s["color"], None, True))
    rows = h - 2
    n = len(times)
    for r in range(min(rows, n)):
        i = n - 1 - r
        label = fmt.time_label(times[i], rng) + (" " + fmt.hm(times[i]) if rng == "7d" else "")
        cv.text(x, y + 1 + r, label, pal.FAINT)
        for k, s in enumerate(series):
            v = fmtv(s["values"][i])
            cv.text(x + 12 + k * colw + colw - len(v) - 1, y + 1 + r, v, pal.T)
    more = n - rows
    cv.text(x, y + h - 1, f"Newest first{f'; {more} older rows not shown' if more > 0 else ''}. Press v for the chart.",
            pal.FAINT)
    return h


# ---- cards and the grid


class Card:
    """A titled box. body(width) returns a Canvas; the frame is drawn around it at the row's height."""

    def __init__(self, cid, title, body, question=None, form=None, level=None, toggle=False):
        self.cid, self.title, self.body, self.question = cid, title, body, question
        self.form, self.level, self.toggle = form, level, toggle

    def render(self, ui, w):
        inner = max(1, w - 4)
        q = fmt.wrap(self.question, inner) if self.question else []
        body = self.body(inner)
        return q, body

    def height(self, q, body):
        return 2 + len(q) + body.h

    def draw(self, cv, x, y, w, h, ui, q, body):
        pal = ui.pal
        color = pal.status[self.level] if self.level else pal.border
        bst = style(color)
        cv.text(x, y, "╭" + "─" * (w - 2) + "╮", bst)
        for yy in range(y + 1, y + h - 1):
            cv.cell(x, yy, "│", bst)
            cv.cell(x + w - 1, yy, "│", bst)
        cv.text(x, y + h - 1, "╰" + "─" * (w - 2) + "╯", bst)
        right = []
        if self.toggle:
            right.append(("table" if self.cid not in ui.tables else "chart", ("table", self.cid)))
        if self.form and ui.names:
            right.append((self.form, ("guide", self.form)))
        rx = x + w - 2
        for label, action in right:
            lab = f" {label} "
            rx -= len(lab)
            if rx < x + 6:
                break
            cv.text(rx, y, lab, style(pal.faint) if action[0] == "guide" else style(pal.sub, None, False, True))
            cv.hit(rx, y, len(lab), 1, action)
            rx -= 1
        cv.text(x + 2, y, f" {self.title} ", style(None, None, True), maxw=max(0, rx - x - 2))
        for i, line in enumerate(q):
            cv.text(x + 2, y + 1 + i, line, pal.FAINT)
        cv.blit(body, x + 2, y + 1 + len(q))
        cv.mark(f"card:{self.cid}", y)


def grid(ui, width, items, gap=1, cols=None):
    """Lay out (span, card) items in rows of ui.cols (or `cols`) columns; cards in a row share a height."""
    cols = cols or ui.cols
    unit = (width - gap * (cols - 1)) / cols
    rows, row, used = [], [], 0
    for span, card in items:
        span = min(span, cols)
        if used + span > cols:
            rows.append(row)
            row, used = [], 0
        row.append([span, card])
        used += span
    if row:
        rows.append(row)
    blocks = []
    for row in rows:
        total = sum(s for s, _ in row)
        if total < cols:
            row[-1][0] += cols - total
        widths, xs, cx = [], [], 0
        for k, (span, _) in enumerate(row):
            w = round(unit * span + gap * (span - 1)) if k < len(row) - 1 else width - cx
            widths.append(w)
            xs.append(cx)
            cx += w + gap
        rendered = [card.render(ui, w) for (_, card), w in zip(row, widths)]
        h = max(card.height(q, b) for (_, card), (q, b) in zip(row, rendered))
        cv = Canvas(width, h)
        for (_, card), (q, b), w, x in zip(row, rendered, widths, xs):
            card.draw(cv, x, 0, w, h, ui, q, b)
        blocks.append(cv)
    return blocks


def stack(width, blocks, gap=1):
    """Blocks one under another, `gap` empty rows apart."""
    h = sum(b.h for b in blocks) + gap * max(0, len(blocks) - 1)
    cv = Canvas(width, h)
    y = 0
    for b in blocks:
        cv.blit(b, 0, y)
        y += b.h + gap
    return cv


def text_block(width, lines):
    """Rows of (segments) where a segment is (text, style); returns a canvas."""
    cv = Canvas(width, len(lines))
    for y, segs in enumerate(lines):
        x = 0
        for seg in segs:
            if len(seg) == 3:
                text, st, action = seg
                cv.hit(x, y, len(text), 1, action)
            else:
                text, st = seg
            x = cv.text(x, y, text, st)
    return cv


def wrapped(cv, x, y, w, text, st):
    """Write word-wrapped text; returns the number of rows used."""
    lines = fmt.wrap(text, w)
    for i, line in enumerate(lines):
        cv.text(x, y + i, line, st)
    return len(lines)
