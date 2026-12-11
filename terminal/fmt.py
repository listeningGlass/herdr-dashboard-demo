"""Number, time and date formatting shared by the model and the pages."""

import datetime as _dt
import math

WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def local(minute):
    """A minute count since the epoch as a local datetime."""
    return _dt.datetime.fromtimestamp(minute * 60)


def js_weekday(d):
    """Sunday = 0, as JavaScript's getDay() counts (the desktop mod's model uses it)."""
    return (d.weekday() + 1) % 7


def with_commas(v, digits=0):
    return f"{v:,.{digits}f}"


def num(v, digits=0):
    if v is None or not math.isfinite(v):
        return "–"
    a = abs(v)
    if a >= 1e6:
        return f"{v / 1e6:.{0 if a >= 1e7 else 1}f}M"
    if a >= 1e4:
        return f"{v / 1e3:.{0 if a >= 1e5 else 1}f}K"
    return with_commas(v, digits)


def ms(v):
    if v >= 1000:
        return f"{v / 1000:.{0 if v >= 10000 else 2}f} s"
    return f"{round(v)} ms"


def pct(v, digits=1):
    return f"{v:.{digits}f}%"


def hm(minute):
    d = local(minute)
    return f"{d.hour:02d}:{d.minute:02d}"


def clock(seconds, with_seconds=False):
    d = _dt.datetime.fromtimestamp(seconds)
    return f"{d.hour:02d}:{d.minute:02d}" + (f":{d.second:02d}" if with_seconds else "")


def ago(mins):
    mins = int(mins)
    return f"{mins} min" if mins < 60 else f"{mins // 60} h {mins % 60} min"


def date(d, weekday=False, day=True):
    """'Dec 11', 'Fri', or 'Fri, Dec 11'."""
    md = f"{MONTHS[d.month - 1][:3]} {d.day}"
    if weekday and day:
        return f"{WEEKDAYS[js_weekday(d)]}, {md}"
    return WEEKDAYS[js_weekday(d)] if weekday else md


def time_label(minute, rng):
    """An x-axis label: the weekday on the 7-day range, else HH:MM."""
    d = local(minute)
    if rng == "7d":
        return WEEKDAYS[js_weekday(d)]
    return f"{d.hour:02d}:{d.minute:02d}"


def seconds_tick(v):
    """Axis ticks for latency: 0, 0.25s, 0.5s, 1s."""
    if v == 0:
        return "0"
    s = v / 1000
    return f"{s:g}s"


def nice_ticks(lo, hi, count=4):
    """Round tick values covering lo..hi: (lo, hi, ticks)."""
    span = (hi - lo) or 1
    raw = span / count
    mag = 10 ** math.floor(math.log10(raw))
    step = next((s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw), 10 * mag)
    a = math.floor(lo / step) * step
    b = math.ceil(hi / step) * step
    ticks = []
    v = a
    while v <= b + step / 2:
        ticks.append(round(v, 6))
        v += step
    return a, b, ticks


def wrap(text, width):
    """Greedy word wrap to lines of at most `width` characters (long words are cut)."""
    if width <= 0:
        return []
    out = []
    for para in str(text).split("\n"):
        line = ""
        for word in para.split(" "):
            while len(word) > width:
                if line:
                    out.append(line)
                    line = ""
                out.append(word[:width])
                word = word[width:]
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= width:
                line += " " + word
            else:
                out.append(line)
                line = word
        out.append(line)
    return out


def fit(text, width):
    """Cut text to width with an ellipsis."""
    text = str(text)
    if width <= 0:
        return ""
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"
