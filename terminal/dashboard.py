#!/usr/bin/env python3
"""checkout-api service health: the Herdr dashboard demo, in a terminal.

A full board (Overview, Latency, Capacity, Reliability, Chart guide) and a small monitor for a narrow pane, drawn
with Unicode text and terminal colors. All data is made up and the screen says SAMPLE DATA. Standard library only;
macOS or Linux, Python 3.8+.

    python3 dashboard.py               the board
    python3 dashboard.py --monitor     the monitor, for a narrow side pane
    python3 dashboard.py --help        every option

Two copies (say the board in one Herdr pane and the monitor in another) share one story and one Acknowledge
through a small state file, the way the desktop mod's board and floating monitor do.
"""

import argparse
import json
import os
import sys
import time

if sys.version_info < (3, 8):
    sys.exit("The dashboard needs Python 3.8 or newer.")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fmt  # noqa: E402
import model as M  # noqa: E402
import pages as P  # noqa: E402
from charts import Pal  # noqa: E402
from tui import Canvas, Colors, Screen, Terminal, detect_truecolor, style  # noqa: E402

STORY_HOURS = 12      # the sample story restarts when its anchor is older than this
LIVE_EVERY = 5.0      # seconds between live updates (the desktop mod's timer)
PULSE = 0.7           # seconds per half blink of an unacknowledged page
TIME_CHARTS = {"overview": ["main"], "latency": ["pct"], "capacity": ["traffic"]}


# ---- the state two copies share


def state_path():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "herdr-dashboard-demo", "state.json")


class SharedState:
    """{anchor, acked} in a JSON file: the minute the story starts from, and whether its page was acknowledged."""

    def __init__(self, path, reset=False):
        self.path = path
        self.anchor = None
        self.acked = False
        self.notice = None
        self._mtime = None
        if not reset:
            self._load()
        now_min = int(time.time() // 60)
        if self.anchor is None or now_min - self.anchor > STORY_HOURS * 60 or self.anchor > now_min:
            self.anchor, self.acked = now_min, False
            self.save()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self._mtime = os.stat(self.path).st_mtime_ns
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            self.notice = f"Started a new sample story: couldn't read {self.path} ({e.__class__.__name__})."
            return
        if isinstance(data, dict) and isinstance(data.get("anchor"), int) and isinstance(data.get("acked"), bool):
            self.anchor, self.acked = data["anchor"], data["acked"]
        else:
            self.notice = f"Started a new sample story: {self.path} didn't hold one."

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = f"{self.path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"anchor": self.anchor, "acked": self.acked}, f)
        os.replace(tmp, self.path)
        self._mtime = os.stat(self.path).st_mtime_ns

    def refresh(self):
        """Pick up a change another copy made (an Acknowledge, or a new story). Returns True if anything changed."""
        try:
            mtime = os.stat(self.path).st_mtime_ns
        except FileNotFoundError:
            self.save()
            return False
        if mtime == self._mtime:
            return False
        before = (self.anchor, self.acked)
        self._load()
        return (self.anchor, self.acked) != before


# ---- the app


class App:
    def __init__(self, args, colors):
        self.pal = Pal(light=args.light)
        self.colors = colors
        self.view = "monitor" if args.monitor else "board"
        self.page = args.page
        self.rng = args.range
        self.region = args.region
        self.cursor = None
        self.sort = "status"
        self.selected = None
        self.expanded = None
        self.names = True
        self.paused = False
        self.compact = False
        self.tables = set()
        self.help = False
        self.scrolls = {}
        self.anchor_request = None
        self.endpoint_order = [e["id"] for e in M.ENDPOINTS]
        self.state = SharedState(state_path(), reset=args.reset)
        self.notice = (self.state.notice, time.monotonic() + 8) if self.state.notice else None
        self.D = M.Data(self.state.anchor)
        self.now_s = time.time()
        self._last_live = time.monotonic()
        self._last_state = time.monotonic()
        self._model = None
        self._page_cache = None
        self.cols = 3
        self.body_h = 10
        self.last_screen = None

    # -- what the pages read

    @property
    def now(self):
        return int(self.now_s // 60)

    @property
    def acked(self):
        return self.state.acked

    def cursor_index(self, n):
        if self.cursor is None:
            return None
        return max(0, min(n - 1, self.cursor))

    def model(self):
        region, rng = ("all", "24h") if self.view == "monitor" else (self.region, self.rng)
        key = (self.state.anchor, self.now, int(self.now_s // LIVE_EVERY), region, rng)
        if self._model is None or self._model[0] != key:
            self._model = (key, M.snapshot(self.D, self.now, self.now_s, region, rng))
        return self._model[1]

    # -- time

    def tick(self):
        """Move the clock every few seconds (unless paused) and pick up the other copy's changes."""
        t = time.monotonic()
        if not self.paused and t - self._last_live >= LIVE_EVERY:
            self.now_s = time.time()
            self._last_live = t
        if t - self._last_state >= 1.0:
            self._last_state = t
            if self.state.refresh() and self.state.anchor != self.D.S.anchor:
                self.D = M.Data(self.state.anchor)
        if self.notice and t > self.notice[1]:
            self.notice = None

    def pulsing(self):
        return not self.acked and self.model()["page"] is not None

    # -- drawing

    def compose(self, W, H):
        if self.view == "monitor":
            if W < 30 or H < 4:
                return self.too_small(W, H, 30, 4)
            key = ("monitor", W, H, self._live_key(), self.acked, self.compact, self.paused)
            cv = self._cached_page(key, lambda: P.monitor(self, W, H))
            screen = Canvas(W, H)
            screen.blit(cv, 0, 0)
        else:
            if W < 60 or H < 12:
                return self.too_small(W, H, 60, 12)
            screen = self.board(W, H)
        if self.help:
            self.draw_help(screen, W, H)
        self.apply_pulse(screen)
        return screen

    def _live_key(self):
        return (self.state.anchor, self.now, int(self.now_s // LIVE_EVERY))

    def _cached_page(self, key, make):
        if self._page_cache is None or self._page_cache[0] != key:
            self._page_cache = (key, make())
        return self._page_cache[1]

    def too_small(self, W, H, w, h):
        cv = Canvas(W, H)
        cv.text(0, 0, fmt.fit(f"Make this pane at least {w}×{h} (it is {W}×{H}).", W), self.pal.SUB)
        if H > 1:
            cv.text(0, 1, fmt.fit("q quits · m switches board/monitor", W), self.pal.FAINT)
        return cv

    def board(self, W, H):
        pal = self.pal
        bw = W - 2
        self.cols = 3 if bw >= 165 else 2 if bw >= 108 else 1
        key = ("board", self.page, bw, self._live_key(), self.rng, self.region, self.cursor, self.sort,
               self.selected, self.expanded, self.names, frozenset(self.tables), self.acked, self.cols)
        page = self._cached_page(key, lambda: P.RENDER[self.page](self, bw))
        cv = Canvas(W, H)

        # header
        x = cv.text(1, 0, "checkout-api", pal.B)
        x = cv.text(x + 2, 0, "Service health", pal.SUB)
        x = cv.text(x + 2, 0, " SAMPLE DATA ", style(pal.status["warning"], None, True))
        if x + 30 < W:
            cv.text(x + 1, 0, "On call: payments primary", pal.FAINT)
        t = f"{'Paused at' if self.paused else 'Updated'} {fmt.clock(self.now_s, True)}"
        cv.text(W - 1 - len(t), 0, t, style(pal.status["warning"]) if self.paused else pal.FAINT)
        x = 1
        for i, (pid, label) in enumerate(P.PAGES):
            on = pid == self.page
            text = f" {i + 1} {label} "
            cv.text(x, 1, text, style(None, None, True, True) if on else pal.SUB)
            cv.hit(x, 1, len(text), 1, ("page", pid))
            x += len(text) + 1
        hint = "? keys"
        cv.text(W - 1 - len(hint), 1, hint, pal.FAINT)
        cv.hit(W - 1 - len(hint), 1, len(hint), 1, ("help",))
        cv.fill(0, 2, W, 1, "─", pal.BORDER)

        # body, scrolled
        top = 3
        self.body_h = body_h = H - top - 1
        max_scroll = max(0, page.h - body_h)
        if self.anchor_request:
            name, mode = self.anchor_request
            self.anchor_request = None
            y = page.marks.get(name)
            if y is not None:
                cur = self.scrolls.get(self.page, 0)
                if mode == "top":
                    self.scrolls[self.page] = y - 1
                elif y < cur + 1:
                    self.scrolls[self.page] = y - 2
                elif y > cur + body_h - 3:
                    self.scrolls[self.page] = y - body_h + 3
        scroll = max(0, min(max_scroll, self.scrolls.get(self.page, 0)))
        self.scrolls[self.page] = scroll
        cv.blit(page.view(scroll, body_h), 1, top)

        # footer
        fy = H - 1
        if self.notice:
            cv.text(1, fy, fmt.fit(self.notice[0], W - 2), style(pal.status["warning"]))
        else:
            parts = ["t range", "r region", "←/→ read values", "↑↓ scroll", "p pause", "a acknowledge", "m monitor",
                     "? keys", "q quit"]
            if self.page == "overview":
                parts.insert(4, "j/k rows")
            line = " · ".join(parts)
            right = ""
            if max_scroll:
                pct = round(scroll / max_scroll * 100)
                right = "top ↓" if scroll == 0 else "end ↑" if scroll >= max_scroll else f"{pct}% ↕"
            while parts and len(line) + len(right) + 4 > W:
                parts.pop(-3 if len(parts) > 3 else -1)
                line = " · ".join(parts)
            cv.text(1, fy, line, pal.FAINT)
            if right:
                cv.text(W - 1 - len(right), fy, right, pal.SUB)
        return cv

    HELP = [
        ("1–5, Tab", "pages: Overview, Latency, Capacity, Reliability, Chart guide"),
        ("t / T", "time range: 1 h, 6 h, 24 h, 7 d"),
        ("r / R", "region: All, us-east, eu-west, ap-south"),
        ("← / →", "move the time cursor; every time chart reads that time"),
        ("Esc", "clear the cursor, close an open row, close this help"),
        ("↑ ↓ PgUp PgDn", "scroll (also Space, Home, End and the mouse wheel)"),
        ("j / k, Enter", "pick an endpoint row and open it (Overview)"),
        ("s", "sort the endpoints table by the next column"),
        ("v", "table view: the numbers behind the time charts"),
        ("c", "chart names on or off (in the monitor: compact)"),
        ("a", "acknowledge the page: stops the blinking in every copy"),
        ("p", "pause the numbers while you look; again to resume"),
        ("m / b", "monitor view / board view"),
        ("q", "quit"),
        ("Mouse", "click tabs, filters, headers, rows and charts; wheel scrolls"),
    ]

    def draw_help(self, cv, W, H):
        pal = self.pal
        kw = max(len(k) for k, _ in self.HELP) + 2
        w = min(W - 2, kw + max(len(v) for _, v in self.HELP) + 4)
        h = min(H - 2, len(self.HELP) + 4)
        x0, y0 = (W - w) // 2, (H - h) // 2
        bg = pal.select
        cv.fill(x0, y0, w, h, " ", style(None, bg))
        cv.text(x0 + 2, y0 + 1, "Keys", style(None, bg, True))
        cv.text(x0 + w - 13, y0 + 1, "Esc closes", style(pal.sub, bg))
        for i, (k, v) in enumerate(self.HELP[: h - 4]):
            cv.text(x0 + 2, y0 + 3 + i, k, style(None, bg, True))
            cv.text(x0 + 2 + kw, y0 + 3 + i, fmt.fit(v, w - kw - 4), style(pal.sub, bg))
        cv.hits.append((0, 0, W, H, ("help",)))

    def apply_pulse(self, cv):
        """An unacknowledged page chip blinks: every other half period it is drawn faint."""
        if not cv.pulses or self.acked or int(time.monotonic() / PULSE) % 2 == 0:
            return
        crit = self.pal.status["critical"]
        dim = self.pal.tint["critical"]
        for x, y, w in cv.pulses:
            for xx in range(max(0, x), min(cv.w, x + w)):
                if 0 <= y < cv.h:
                    cv.st[y][xx] = (crit, dim, True, False)

    # -- input

    def scroll_by(self, n):
        self.scrolls[self.page] = max(0, self.scrolls.get(self.page, 0) + n)

    def n_buckets(self):
        rng = "24h" if self.view == "monitor" else self.rng
        return round(M.RANGES[rng]["mins"] / M.RANGES[rng]["step"])

    def set_range(self, r):
        if r != self.rng:
            self.rng = r
            self.cursor = None

    def act(self, action, mx=None):
        kind = action[0]
        if kind == "page":
            self.page = action[1]
        elif kind == "range":
            self.set_range(action[1])
        elif kind == "region":
            self.region = action[1]
        elif kind == "sort":
            self.sort = action[1]
        elif kind == "row":
            rid = action[1]
            self.selected = rid
            self.expanded = None if self.expanded == rid else rid
        elif kind == "cursor":
            _, n, x0, w = action
            if mx is not None:
                self.cursor = max(0, min(n - 1, round((mx - x0) / max(1, w - 1) * (n - 1))))
        elif kind == "table":
            self.tables ^= {action[1]}
        elif kind == "guide":
            self.page = "guide"
            self.anchor_request = (f"form:{action[1]}", "top")
        elif kind == "ack":
            self.acknowledge()
        elif kind == "go":
            self.page = action[1]
            if action[2]:
                self.region = action[2]
        elif kind == "help":
            self.help = not self.help

    def acknowledge(self):
        if not self.state.acked:
            self.state.acked = True
            self.state.save()

    def move_row(self, step):
        order = self.endpoint_order
        if self.selected not in order:
            self.selected = order[0] if step > 0 else order[-1]
        else:
            self.selected = order[max(0, min(len(order) - 1, order.index(self.selected) + step))]
        self.anchor_request = (f"row:{self.selected}", "visible")

    def key(self, k):
        """Handle a key; returns False to quit."""
        if k in ("q", "Q"):
            return False
        if self.help:
            if k in ("esc", "?", "enter"):
                self.help = False
            return True
        page_ids = [p for p, _ in P.PAGES]
        if k == "?":
            self.help = True
        elif k == "a":
            self.acknowledge()
        elif k == "p":
            self.paused = not self.paused
            self.now_s = time.time()
            self._last_live = time.monotonic()
        elif k == "m":
            self.view = "board" if self.view == "monitor" else "monitor"
        elif k == "b":
            self.view = "board"
        elif k == "c":
            if self.view == "monitor":
                self.compact = not self.compact
            else:
                self.names = not self.names
        elif self.view == "monitor":
            return True
        elif k in "12345" and len(k) == 1:
            self.page = page_ids[int(k) - 1]
        elif k in ("tab", "shift-tab"):
            i = page_ids.index(self.page)
            self.page = page_ids[(i + (1 if k == "tab" else -1)) % len(page_ids)]
        elif k in ("t", "T"):
            i = M.RANGE_ORDER.index(self.rng)
            self.set_range(M.RANGE_ORDER[(i + (1 if k == "t" else -1)) % len(M.RANGE_ORDER)])
        elif k in ("r", "R"):
            order = ["all"] + M.REGIONS
            i = order.index(self.region)
            self.region = order[(i + (1 if k == "r" else -1)) % len(order)]
        elif k in ("left", "right", "shift-left", "shift-right"):
            n = self.n_buckets()
            step = 10 if k.startswith("shift") else 1
            if self.cursor is None:
                self.cursor = n - 1
            else:
                self.cursor = max(0, min(n - 1, self.cursor + (-step if k.endswith("left") else step)))
        elif k == "esc":
            if self.cursor is not None:
                self.cursor = None
            elif self.expanded:
                self.expanded = None
        elif k in ("up", "down"):
            self.scroll_by(-2 if k == "up" else 2)
        elif k in ("pgup", "pgdn", " "):
            self.scroll_by((-1 if k == "pgup" else 1) * max(1, self.body_h - 2))
        elif k == "home":
            self.scrolls[self.page] = 0
        elif k == "end":
            self.scrolls[self.page] = 10 ** 6
        elif k in ("j", "k"):
            if self.page == "overview":
                self.move_row(1 if k == "j" else -1)
            else:
                self.scroll_by(2 if k == "j" else -2)
        elif k == "enter" and self.page == "overview":
            if self.selected is None:
                self.selected = self.endpoint_order[0]
            self.expanded = None if self.expanded == self.selected else self.selected
            self.anchor_request = (f"row:{self.selected}", "visible")
        elif k in ("s", "S"):
            i = P.SORTS.index(self.sort)
            self.sort = P.SORTS[(i + (1 if k == "s" else -1)) % len(P.SORTS)]
        elif k == "v":
            ids = TIME_CHARTS.get(self.page, [])
            if ids and all(i in self.tables for i in ids):
                self.tables -= set(ids)
            else:
                self.tables |= set(ids)
        return True

    def mouse(self, kind, x, y):
        if kind in ("wheelup", "wheeldown"):
            if self.view == "board" and not self.help:
                self.scroll_by(-3 if kind == "wheelup" else 3)
            return
        if kind != "press" or self.last_screen is None:
            return
        for hx, hy, hw, hh, action in reversed(self.last_screen.hits):
            if hx <= x < hx + hw and hy <= y < hy + hh:
                self.act(action, mx=x)
                return

    # -- the loop

    def run(self, term):
        screen = Screen(term.fd_out, self.colors)
        while True:
            if term.resized or term.resumed:
                term.resized = term.resumed = False
                screen.invalidate()
            self.tick()
            W, H = term.size()
            cv = self.compose(W, H)
            self.last_screen = cv
            screen.frame(cv)
            if cv.pulses and not self.acked:
                p = PULSE - (time.monotonic() % PULSE) + 0.01
            else:
                p = 1.0
            for ev in term.read(min(p, 1.0)):
                if ev[0] == "key":
                    if not self.key(ev[1]):
                        return
                else:
                    self.mouse(ev[1], ev[2], ev[3])


# ---- entry


def parse_args(argv):
    page_ids = [p for p, _ in P.PAGES]
    ap = argparse.ArgumentParser(
        prog="dashboard.py",
        description="checkout-api service health, a terminal dashboard with sample data (the Herdr dashboard demo).",
        epilog="Keys: 1-5 pages, t range, r region, arrows read values, a acknowledge, p pause, m monitor, ? help, "
               "q quit.")
    ap.add_argument("--monitor", action="store_true", help="start in the small monitor view (for a narrow pane)")
    ap.add_argument("--page", choices=page_ids, default="overview", help="the board page to start on")
    ap.add_argument("--range", choices=M.RANGE_ORDER, default="24h", help="the time range to start with")
    ap.add_argument("--region", choices=["all"] + M.REGIONS, default="all", help="the region to start with")
    ap.add_argument("--light", action="store_true", help="colors for a light terminal background")
    ap.add_argument("--colors", choices=["auto", "truecolor", "256"], default="auto",
                    help="24-bit color or the 256-color palette (auto: 24-bit when COLORTERM says so)")
    ap.add_argument("--no-mouse", action="store_true", help="don't ask the terminal for mouse clicks")
    ap.add_argument("--reset", action="store_true", help="start a new sample story (the deploy happened 2 h ago)")
    ap.add_argument("--snapshot", action="store_true",
                    help="print one frame with colors and exit, instead of running (for screenshots)")
    ap.add_argument("--size", metavar="COLSxROWS", help="frame size for --snapshot (default: this terminal's)")
    ap.add_argument("--full", action="store_true", help="with --snapshot: the whole page, however tall")
    return ap.parse_args(argv)


def parse_size(text):
    try:
        w, h = text.lower().split("x")
        w, h = int(w), int(h)
    except ValueError:
        raise SystemExit(f"--size wants COLSxROWS, like 160x50 (got {text!r})")
    if w < 20 or h < 4:
        raise SystemExit("--size is too small (at least 20x4)")
    return w, h


def snapshot(app, args):
    if args.size:
        W, H = parse_size(args.size)
    else:
        try:
            sz = os.get_terminal_size(sys.stdout.fileno())
            W, H = sz.columns, sz.lines
        except OSError:
            W, H = 160, 50
    if args.full and app.view == "board":
        app.cols = 3 if W - 2 >= 165 else 2 if W - 2 >= 108 else 1
        page = P.RENDER[app.page](app, W - 2)
        H = page.h + 4
    cv = app.compose(W, H)
    sys.stdout.write(Screen.dump(cv, app.colors) + "\n")


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    truecolor = detect_truecolor() if args.colors == "auto" else args.colors == "truecolor"
    app = App(args, Colors(truecolor))
    if args.snapshot:
        snapshot(app, args)
        return 0
    try:
        term = Terminal(mouse=not args.no_mouse)
    except RuntimeError as e:
        print(f"dashboard: {e}", file=sys.stderr)
        return 1
    try:
        with term:
            app.run(term)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
