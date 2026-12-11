"""Terminal plumbing for the dashboard: raw mode, the alternate screen, input decoding, a cell canvas, and output
that rewrites only the rows that changed. Standard library only; needs a Unix terminal (macOS or Linux)."""

import codecs
import os
import re
import select
import signal
import sys

# ---- styles: (fg, bg, bold, underline); colors are "#rrggbb" or None for the terminal's default

PLAIN = (None, None, False, False)


def style(fg=None, bg=None, bold=False, underline=False):
    return (fg, bg, bold, underline)


def with_bg(st, bg):
    return (st[0], bg, st[2], st[3])


_RGB = {}


def rgb(color):
    v = _RGB.get(color)
    if v is None:
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            raise ValueError(f"not a #rrggbb color: {color!r}")
        v = _RGB[color] = (int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16))
    return v


def mix(a, b, t):
    """Blend two #rrggbb colors: t = 0 gives a, 1 gives b."""
    ra, ga, ba = rgb(a)
    rb, gb, bb = rgb(b)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


_CUBE = [0, 95, 135, 175, 215, 255]


def _xterm256(color):
    """The nearest xterm-256 color: the 6x6x6 cube or the gray ramp, whichever is closer."""
    r, g, b = rgb(color)

    def nearest(v):
        return min(range(6), key=lambda i: abs(_CUBE[i] - v))
    ci = (nearest(r), nearest(g), nearest(b))
    cube = (_CUBE[ci[0]], _CUBE[ci[1]], _CUBE[ci[2]])
    gray_i = max(0, min(23, round((((r + g + b) / 3) - 8) / 10)))
    gv = 8 + gray_i * 10

    def dist(c):
        return (c[0] - r) ** 2 + (c[1] - g) ** 2 + (c[2] - b) ** 2
    if dist((gv, gv, gv)) < dist(cube):
        return 232 + gray_i
    return 16 + 36 * ci[0] + 6 * ci[1] + ci[2]


class Colors:
    """Turns styles into SGR escape sequences, in 24-bit color or the xterm 256-color palette."""

    def __init__(self, truecolor):
        self.truecolor = truecolor
        self._sgr = {}

    def _part(self, color, base):
        if self.truecolor:
            r, g, b = rgb(color)
            return f";{base + 8};2;{r};{g};{b}"
        return f";{base + 8};5;{_xterm256(color)}"

    def sgr(self, st):
        s = self._sgr.get(st)
        if s is None:
            fg, bg, bold, ul = st
            s = "\x1b[0" + (";1" if bold else "") + (";4" if ul else "")
            if fg:
                s += self._part(fg, 30)
            if bg:
                s += self._part(bg, 40)
            s += "m"
            self._sgr[st] = s
        return s


def detect_truecolor(env=None):
    env = os.environ if env is None else env
    return env.get("COLORTERM", "").lower() in ("truecolor", "24bit")


# ---- the canvas


class Canvas:
    """A grid of single-width cells: a character and a style each. Drawing clips at the edges. A style with no
    background keeps the cell's background (so text can sit on a highlighted row or a tinted alert). A canvas also
    collects click targets (`hits`), cells that pulse (`pulses`) and named rows (`marks`); blit() carries them
    along, moved by the offset."""

    def __init__(self, w, h, st=PLAIN):
        self.w = max(0, w)
        self.h = max(0, h)
        self.ch = [[" "] * self.w for _ in range(self.h)]
        self.st = [[st] * self.w for _ in range(self.h)]
        self.hits = []    # (x, y, w, h, action)
        self.pulses = []  # (x, y, w)
        self.marks = {}   # name -> y

    def text(self, x, y, s, st=PLAIN, maxw=None):
        """Write s at (x, y); returns the x after it. maxw cuts it (with an ellipsis)."""
        s = str(s)
        if maxw is not None and len(s) > maxw:
            s = s[: max(0, maxw - 1)] + "…" if maxw > 0 else ""
        end = x + len(s)
        if not (0 <= y < self.h) or end <= 0 or x >= self.w:
            return end
        a = max(0, x)
        b = min(self.w, end)
        self.ch[y][a:b] = list(s[a - x: b - x])
        self._style(y, a, b, st)
        return end

    def _style(self, y, a, b, st):
        row = self.st[y]
        if st[1] is not None:
            row[a:b] = [st] * (b - a)
        else:
            fg, _, bold, ul = st
            for i in range(a, b):
                row[i] = (fg, row[i][1], bold, ul)

    def cell(self, x, y, c, st):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.ch[y][x] = c
            self.st[y][x] = st if st[1] is not None else (st[0], self.st[y][x][1], st[2], st[3])

    def fill(self, x, y, w, h, c=" ", st=PLAIN):
        x0, x1 = max(0, x), min(self.w, x + w)
        if x1 <= x0:
            return
        for yy in range(max(0, y), min(self.h, y + h)):
            self.ch[yy][x0:x1] = [c] * (x1 - x0)
            self._style(yy, x0, x1, st)

    def paint_bg(self, x, y, w, h, bg):
        """Set the background of cells, keeping their characters and foreground."""
        x0, x1 = max(0, x), min(self.w, x + w)
        for yy in range(max(0, y), min(self.h, y + h)):
            row = self.st[yy]
            for xx in range(x0, x1):
                row[xx] = with_bg(row[xx], bg)

    def hit(self, x, y, w, h, action):
        self.hits.append((x, y, w, h, action))

    def pulse(self, x, y, w):
        self.pulses.append((x, y, w))

    def mark(self, name, y):
        self.marks[name] = y

    def blit(self, src, ox, oy):
        """Copy another canvas onto this one at (ox, oy), with its hits, pulses and marks."""
        x0 = max(0, ox)
        x1 = min(self.w, ox + src.w)
        if x1 > x0:
            for sy in range(src.h):
                dy = oy + sy
                if 0 <= dy < self.h:
                    self.ch[dy][x0:x1] = src.ch[sy][x0 - ox: x1 - ox]
                    self.st[dy][x0:x1] = src.st[sy][x0 - ox: x1 - ox]
        self.hits.extend((x + ox, y + oy, w, h, a) for (x, y, w, h, a) in src.hits)
        self.pulses.extend((x + ox, y + oy, w) for (x, y, w) in src.pulses)
        for k, v in src.marks.items():
            self.marks[k] = v + oy

    def view(self, y0, h):
        """Rows y0..y0+h as a new canvas (for scrolling); hits and pulses are moved and clipped to it."""
        out = Canvas(self.w, h)
        for i in range(h):
            sy = y0 + i
            if 0 <= sy < self.h:
                out.ch[i] = self.ch[sy][:]
                out.st[i] = self.st[sy][:]
        out.hits = [(x, y - y0, w, hh, a) for (x, y, w, hh, a) in self.hits if y - y0 + hh > 0 and y - y0 < h]
        out.pulses = [(x, y - y0, w) for (x, y, w) in self.pulses if 0 <= y - y0 < h]
        out.marks = {k: v - y0 for k, v in self.marks.items()}
        return out


# ---- output


class Screen:
    """Writes canvases to the terminal, rewriting only rows that changed since the last frame."""

    def __init__(self, fd, colors):
        self.fd = fd
        self.colors = colors
        self.prev = None

    def invalidate(self):
        self.prev = None

    def row(self, chars, styles):
        out = []
        n = len(chars)
        i = 0
        sgr = self.colors.sgr
        while i < n:
            st = styles[i]
            j = i + 1
            while j < n and styles[j] == st:
                j += 1
            out.append(sgr(st))
            out.append("".join(chars[i:j]))
            i = j
        out.append("\x1b[0m")
        return "".join(out)

    def frame(self, cv):
        rows = [self.row(cv.ch[y], cv.st[y]) for y in range(cv.h)]
        buf = []
        if self.prev is None or len(self.prev) != len(rows):
            buf.append("\x1b[0m\x1b[2J")
            changed = range(len(rows))
        else:
            changed = [y for y in range(len(rows)) if rows[y] != self.prev[y]]
        for y in changed:
            buf.append(f"\x1b[{y + 1};1H")
            buf.append(rows[y])
        self.prev = rows
        if buf:
            write_all(self.fd, "".join(buf).encode("utf-8"))

    @staticmethod
    def dump(cv, colors):
        """The whole canvas as text with color codes, one line per row (for --snapshot)."""
        s = Screen(None, colors)
        return "\n".join(s.row(cv.ch[y], cv.st[y]) for y in range(cv.h))


def write_all(fd, data):
    view = memoryview(data)
    while view:
        try:
            n = os.write(fd, view)
        except InterruptedError:
            continue
        except BlockingIOError:
            select.select([], [fd], [])
            continue
        view = view[n:]


# ---- input

_CSI_KEYS = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "Z": "shift-tab"}
_TILDE_KEYS = {"1": "home", "7": "home", "4": "end", "8": "end", "5": "pgup", "6": "pgdn", "3": "delete", "2": "insert"}
_MODS = {"2": "shift-", "3": "alt-", "5": "ctrl-", "6": "ctrl-shift-"}
_CSI = re.compile(r"\x1b\[([0-9;<?]*)([\x40-\x7e])")
_SS3 = re.compile(r"\x1bO([A-DHF])")


def decode(text):
    """Split decoded input into events: ("key", name) and ("mouse", kind, x, y), x and y 0-based. Returns the events
    and any unfinished escape sequence left at the end, to be completed by the next read."""
    events = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\x1b":
            if i + 1 >= n:
                return events, text[i:]
            nxt = text[i + 1]
            if nxt == "[":
                m = _CSI.match(text, i)
                if not m:
                    if re.fullmatch(r"\x1b\[[0-9;<?]*", text[i:]):
                        return events, text[i:]
                    events.append(("key", "esc"))
                    i += 1
                    continue
                params, final = m.group(1), m.group(2)
                i = m.end()
                if params.startswith("<") and final in "Mm":
                    parts = params[1:].split(";")
                    if len(parts) == 3 and all(p.isdigit() for p in parts):
                        b, x, y = int(parts[0]), int(parts[1]) - 1, int(parts[2]) - 1
                        if b & 64:
                            events.append(("mouse", "wheelup" if (b & 3) == 0 else "wheeldown", x, y))
                        elif b & 32:
                            events.append(("mouse", "drag", x, y))
                        elif (b & 3) == 0:
                            events.append(("mouse", "press" if final == "M" else "release", x, y))
                    continue
                mod = ""
                if ";" in params:
                    head, _, m2 = params.partition(";")
                    mod = _MODS.get(m2, "")
                    params = head
                if final == "~":
                    name = _TILDE_KEYS.get(params)
                else:
                    name = _CSI_KEYS.get(final)
                if name:
                    events.append(("key", mod + name))
                continue
            if nxt == "O":
                m = _SS3.match(text, i)
                if m:
                    events.append(("key", _CSI_KEYS[m.group(1)]))
                    i = m.end()
                    continue
                if i + 2 >= n:
                    return events, text[i:]
            events.append(("key", "esc"))
            i += 1
            continue
        if c in "\r\n":
            events.append(("key", "enter"))
        elif c == "\t":
            events.append(("key", "tab"))
        elif c in "\x7f\x08":
            events.append(("key", "backspace"))
        elif c >= " ":
            events.append(("key", c))
        i += 1
    return events, ""


class Terminal:
    """Owns the terminal while the dashboard runs: raw input, the alternate screen, mouse reports, and putting
    everything back on exit, on Ctrl+Z (and again on resume), and on SIGTERM or SIGHUP."""

    ENTER = "\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[?1000h\x1b[?1006h"
    LEAVE = "\x1b[?1006l\x1b[?1000l\x1b[?7h\x1b[?25h\x1b[0m\x1b[?1049l"

    def __init__(self, mouse=True):
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise RuntimeError("the dashboard needs a terminal (stdin and stdout must be a TTY); try --snapshot")
        import termios
        self._termios = termios
        self.fd_in = sys.stdin.fileno()
        self.fd_out = sys.stdout.fileno()
        self.mouse = mouse
        self._saved = None
        self._active = False
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._pending = ""
        self.resized = False
        self.resumed = False
        self._wake_r = self._wake_w = None
        self._old_handlers = {}
        self._old_wakeup = None

    # -- modes

    def _raw(self):
        t = self._termios
        attrs = t.tcgetattr(self.fd_in)
        attrs[0] &= ~(t.IXON | t.ICRNL | t.INLCR | t.IGNCR)
        attrs[3] &= ~(t.ECHO | t.ICANON | t.IEXTEN)
        attrs[6][t.VMIN] = 1
        attrs[6][t.VTIME] = 0
        t.tcsetattr(self.fd_in, t.TCSADRAIN, attrs)

    def _enter(self):
        self._raw()
        seq = self.ENTER if self.mouse else self.ENTER.replace("\x1b[?1000h\x1b[?1006h", "")
        write_all(self.fd_out, seq.encode())
        self._active = True

    def _leave(self):
        if not self._active:
            return
        self._active = False
        try:
            write_all(self.fd_out, self.LEAVE.encode())
        finally:
            self._termios.tcsetattr(self.fd_in, self._termios.TCSADRAIN, self._saved)

    def __enter__(self):
        self._saved = self._termios.tcgetattr(self.fd_in)
        self._wake_r, self._wake_w = os.pipe()
        os.set_blocking(self._wake_r, False)
        os.set_blocking(self._wake_w, False)
        self._old_wakeup = signal.set_wakeup_fd(self._wake_w)
        for sig, fn in ((signal.SIGWINCH, self._on_winch), (signal.SIGTSTP, self._on_tstp),
                        (signal.SIGTERM, self._on_term), (signal.SIGHUP, self._on_term)):
            self._old_handlers[sig] = signal.signal(sig, fn)
        self._enter()
        return self

    def __exit__(self, *exc):
        try:
            self._leave()
        finally:
            for sig, old in self._old_handlers.items():
                signal.signal(sig, old)
            signal.set_wakeup_fd(self._old_wakeup if self._old_wakeup is not None else -1)
            for fd in (self._wake_r, self._wake_w):
                if fd is not None:
                    os.close(fd)
        return False

    # -- signals

    def _on_winch(self, signum, frame):
        self.resized = True

    def _on_term(self, signum, frame):
        raise SystemExit(128 + signum)

    def _on_tstp(self, signum, frame):
        # Give the shell its screen back, stop, and take the terminal again when resumed (fg).
        self._leave()
        signal.signal(signal.SIGTSTP, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTSTP)
        signal.signal(signal.SIGTSTP, self._on_tstp)
        self._enter()
        self.resumed = True

    # -- size and input

    def size(self):
        sz = os.get_terminal_size(self.fd_out)
        return sz.columns, sz.lines

    def write(self, s):
        write_all(self.fd_out, s.encode("utf-8"))

    def read(self, timeout):
        """Wait up to `timeout` seconds for input; returns a list of events (empty on timeout or a signal)."""
        try:
            ready, _, _ = select.select([self.fd_in, self._wake_r], [], [], timeout)
        except InterruptedError:
            return []
        if self._wake_r in ready:
            try:
                while os.read(self._wake_r, 512):
                    pass
            except BlockingIOError:
                pass
        if self.fd_in not in ready:
            return []
        data = os.read(self.fd_in, 4096)
        if not data:
            raise EOFError("the terminal closed")
        text = self._pending + self._decoder.decode(data)
        events, self._pending = decode(text)
        if self._pending:
            # An escape sequence was cut between reads, or Esc was pressed on its own: wait briefly for the rest.
            more, _, _ = select.select([self.fd_in], [], [], 0.03)
            if more:
                data = os.read(self.fd_in, 4096)
                text = self._pending + self._decoder.decode(data)
                ev2, self._pending = decode(text)
                events += ev2
            if self._pending:
                events.append(("key", "esc"))
                rest = self._pending[1:]
                self._pending = ""
                if rest:
                    ev3, self._pending = decode(rest)
                    events += ev3
        return events
