# Dashboard demo, terminal version

The same `checkout-api` service-health board as the Herdr desktop mod in [`../mods/dash-demo`](../mods/dash-demo), drawn as text, so it runs in any terminal pane: Herdr's terminal app, tmux, or a plain terminal. All of the data is made up, and the screen says SAMPLE DATA.

![The Overview page](screenshots/overview.png)

## Run it

You need Python 3.8 or newer, which macOS and most Linux systems already have. Nothing else gets installed.

```sh
git clone https://github.com/listeningGlass/herdr-dashboard-demo
cd herdr-dashboard-demo/terminal
python3 dashboard.py             # the full board
python3 dashboard.py --monitor   # the small monitor, for a narrow pane
```

**In Herdr:** run the board in one pane. Then split off a narrow pane beside it and run the monitor there. The two copies share one sample story and one Acknowledge: acknowledging the page in either one stops the blinking in both, just as the desktop board and its floating monitor do.

It works on macOS and Linux. Windows isn't supported, because the program needs a Unix terminal.

## Keys

| Key | What it does |
|---|---|
| `1` to `5`, `Tab` | Switch pages: Overview, Latency, Capacity, Reliability, Chart guide |
| `t` / `T` | Change the time range: 1 h, 6 h, 24 h, 7 d |
| `r` / `R` | Change the region: All, us-east, eu-west, ap-south |
| `←` / `→` | Move the time cursor. Every time chart on the page reads out that moment (`Shift` moves 10 steps) |
| `Esc` | Clear the cursor, close an open row, close the help |
| `↑` `↓` `PgUp` `PgDn` `Space` `Home` `End` | Scroll (the mouse wheel scrolls too) |
| `j` / `k`, `Enter` | Pick an endpoint row on the Overview and open it, showing its chart and a request trace |
| `s` / `S` | Sort the endpoints table by the next column |
| `v` | Table view: the numbers behind the time charts |
| `c` | Turn the chart names on or off (in the monitor: compact mode) |
| `a` | Acknowledge the page. This stops the blinking in every copy |
| `p` | Pause the numbers while you look; press again to resume |
| `m` / `b` | Switch to the monitor view / the board view |
| `?` | Show all the keys |
| `q` | Quit |

The mouse works wherever the terminal passes clicks through. You can click tabs, filters, column headers, rows, the "table" label on a card, a chart (to put the cursor there), and "Show latency ›" on an alert. Every click also has a key.

## What's on it

It tells the same story as the desktop version:

- **2 hours ago:** a deploy reached eu-west. It added a slow database query and pushed errors high enough to page someone. This is still going on.
- **About 5 hours ago:** the payment provider was degraded for 38 minutes.
- **Earlier:** a planned database maintenance window and a short email outage.

| Page | What it shows |
|---|---|
| Overview | Alerts, worst first, with Acknowledge. Error budget left, as a big figure, a bullet and daily columns. The four golden signals as tiles, each with a sparkline over its normal band. p99 by region, with deploy markers. A budget burn-down. A sortable endpoints table with inline sparklines, bullets and diverging bars; open a row to see its chart and a trace. |
| Latency | A latency heatmap (the slow band appears right after the deploy marker). A histogram against last week. Percentile bands. A before-and-after slope graph. A trace waterfall. A segmented bar of response classes. Small multiples. |
| Capacity | Bullet graphs per resource. A horizon chart of CPU on 12 hosts. A CPU-against-p99 scatter plot. A quota meter list. This week's traffic against last week's. |
| Reliability | A burn-rate alert matrix. A process behavior chart (is today a real change or noise?). A dependency state timeline. A waffle chart of the last 100 deploys. A calendar heatmap. A dot plot of time to restore. |
| Chart guide | The rules the board follows and where they come from. All 27 chart forms, with when to use each one. The sources. |

The monitor shows the live page alert, the four signals with sparklines and their change from last week, the error budget left, and the likely cause. In a short pane it shrinks to a single line.

<img src="screenshots/monitor.png" alt="The monitor" width="300">

The board follows the same rules as the desktop version, listed in the [main README](../README.md#what-makes-a-dashboard-useful) and on the Chart guide page:
- Normal values are gray, and color is kept for what's abnormal.
- There are two alert levels, each with a shape and a word: ◆ Page and ▲ Watch.
- Every number comes with a comparison.
- Every deploy is marked on the time charts.

## Options

| Option | What it does |
|---|---|
| `--monitor` | Start in the monitor view |
| `--page NAME` | Start on `overview`, `latency`, `capacity`, `reliability` or `guide` |
| `--range R`, `--region R` | Start with this time range (`1h`, `6h`, `24h`, `7d`) or region |
| `--light` | Use colors for a light terminal background |
| `--colors truecolor\|256` | Force 24-bit color or the 256-color palette. By default it uses 24-bit color when `COLORTERM` says the terminal supports it |
| `--no-mouse` | Don't ask the terminal for mouse clicks |
| `--reset` | Start a new sample story |
| `--snapshot [--size 160x50] [--full]` | Print one frame with colors and exit. `--full` prints the whole page |

The shared story lives in `~/.local/state/herdr-dashboard-demo/state.json` (or under `$XDG_STATE_HOME`). It holds the minute the story starts from and whether the page was acknowledged. A story older than 12 hours starts over.

## How it's built

| File | What it does |
|---|---|
| `dashboard.py` | The program: options, keys, mouse, scrolling, header and footer, the shared state file |
| `tui.py` | Terminal handling (raw input, the alternate screen, mouse reports, suspend and resume), a cell canvas, and output that rewrites only the rows that changed |
| `charts.py` | Palette, braille line charts, sparklines, bullets, meters, bars, status chips, card frames and the grid |
| `pages.py` | The five pages and the monitor |
| `model.py` | The made-up model, ported from the desktop mod's `data.js`. It uses the same integer hash, so both versions draw the same story |
| `fmt.py` | Number and time formatting |
| `guide.py` | The chart forms and sources, copied from the desktop mod |

How the drawing works:
- Lines are braille characters, with 2 × 4 dots per cell.
- Bars use the eighth blocks `▁▂▃▄▅▆▇█`.
- Bands, heatmap cells and ranges are cell background colors.

Only rows that changed are rewritten, so a live screen costs little. When a page alert blinks, only the chip's colors change between frames.

**Using real data:** replace `model.py`'s functions with reads from your own source: a command, an API, or a file read on a timer. Keep the slow work out of the drawing code.

## What was tested

Tested with Python 3.9.6 and 3.15.2 on macOS:
- **A pseudo-terminal test** covering keys, mouse clicks, resizing, the too-small notice, Acknowledge shared between two copies, pausing, Ctrl+Z, SIGTERM and quitting. Each exit restores the terminal.
- **Every page at widths from 60 to 240 columns,** in both color modes and both themes.
- **A run inside herdr-core's terminal emulator.**

It hasn't yet been run in Herdr's terminal app itself, or on Linux.

The screenshots are rendered from the program's own output.
