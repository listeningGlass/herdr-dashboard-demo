# Herdr dashboard demo

A service-health dashboard for [Herdr](https://herdr.dev), in two versions that tell the same story:

- **Desktop app:** a native mod (`mods/dash-demo`) with no HTML involved. The board opens as a tab, and a small monitor opens in a floating window.
- **Terminal:** a Python program (`terminal/`) for any terminal pane, including Herdr's terminal app. The board fills the pane, and a small monitor fits in a narrow pane beside it.

All of the data is made up. It describes a fictional `checkout-api` service, and the screen says SAMPLE DATA.

![The board's Overview page](preview.png)

## Install

### Desktop app

1. Copy the `mods/dash-demo` folder into your Herdr folder's `mods` folder: `~/.config/herdr-app/mods/dash-demo`.
2. Herdr loads it right away, with no restart. Open the command palette and run either of these:
   - **Dashboard demo: service board** opens the board in a new tab.
   - **Dashboard demo: floating monitor** opens the small window. You can drag it anywhere.
3. Optional: run `herdr-app check ~/.config/herdr-app/mods/dash-demo` to confirm it loads.

It was built and tested on Herdr 0.1.21 on macOS with the dark theme. The light theme has its own colors but hasn't been checked on screen.

### Terminal

You need Python 3.8 or newer. Nothing else gets installed. It runs on macOS and Linux.

```sh
git clone https://github.com/listeningGlass/herdr-dashboard-demo
cd herdr-dashboard-demo/terminal
python3 dashboard.py             # the full board
python3 dashboard.py --monitor   # the small monitor, for a narrow pane
```

Press `?` for the keys and `q` to quit. The board and the monitor share one Acknowledge, so you can run them side by side in two panes. The [terminal README](terminal/README.md) covers the keys, the options and how it's drawn.

![The terminal version's Overview page](terminal/screenshots/overview.png)

## What's in it

The sample data tells one story, so every chart has something to show:

- **2 hours ago:** a deploy reached one region (eu-west). It added a slow database query, made the slowest requests much slower, and pushed errors high enough to page someone. It's still going on.
- **About 5 hours ago:** the payment provider was degraded for 38 minutes.
- **Earlier:**
  - a planned database maintenance window;
  - a short email outage.

The board has the same five pages in both versions:

| Page | What it shows |
|---|---|
| Overview | Alerts ranked worst first, error budget left (hero figure and daily columns), the four golden signals as stat tiles with sparklines, p99 latency by region with deploy markers and a crosshair, a budget burn-down, and a sortable endpoints table with inline sparklines, bullet graphs and diverging bars. Click a row for its chart and a request trace. |
| Latency | A latency heatmap (the slow band after the deploy shows up clearly), a histogram against last week, percentile bands, a slope graph, a trace waterfall, a segmented bar and small multiples |
| Capacity | Bullet graphs per resource, a horizon chart of CPU on 12 hosts, a scatter plot, a quota meter list, and this week against last week |
| Reliability | A burn-rate alert matrix, a process behavior chart (is today a real change or noise?), a dependency state timeline, a waffle chart of the last 100 deploys, a calendar heatmap and a dot plot |
| Chart guide | Every chart form used, when to use it and where it comes from, plus the rules below and the sources |

Each card names its chart type in its corner. In the desktop app, hover the name to see when to use it, and "Chart names: off" hides these labels. In the terminal, the arrow keys read values where the desktop uses hover, and `c` hides the names.

The floating monitor carries:
- the current alert, with an Acknowledge button;
- the four golden signals with sparklines and the change from last week;
- error budget left;
- the likely cause.

"Compact" shrinks it to one line.

## What makes a dashboard useful

The board follows these rules, taken from the sources listed on its Chart guide page:

1. **One screen answers "is anything wrong?"** Diagnosis is one click deeper. (Few, *Dashboard Confusion*, 2004)
2. **No number without a comparison:** last week, a target, or the normal range for this time of week. The normal range is the shaded band behind each sparkline. (Few, *Common Pitfalls in Dashboard Design*, 2006)
3. **Gray for normal, color only for what's abnormal.** (Hollifield, *High Performance HMI*, ISA, 2012)
4. **Two alert levels, each with a shape, a color and a word:** ◆ Page and ▲ Watch. That way color-blind readers get it too. (Few, *Dashboard Design for Real-Time Situation Awareness*, 2007)
5. **Let people stop the motion.** Pause freezes the numbers. Acknowledge stops the pulsing. Nothing pulses unless it's urgent. (Few, 2007)
6. **The four golden signals:** latency, traffic, errors, saturation. (Google SRE book, ch. 6; Wilkie, *The RED Method*, 2017)
7. **Alert on how fast the error budget burns, over two windows.** (Google SRE Workbook, *Alerting on SLOs*, table 5-8)
8. **Mark every deploy on the time charts.** (Etsy, *Tracking Every Release*, 2010)
9. **Overview first, then detail.** (Shneiderman, *The Eyes Have It*, 1996)
10. **A table view for the time charts,** so no value depends on hovering.

## How it's built

- **No HTML.** A Herdr mod is JavaScript that describes native elements (gpui-kit): no HTML, no CSS, no web view.
  - Lines and areas are drawn with `PathBuilder` in percentages of their box, so charts stretch with the panel.
  - Bars, heatmap cells, labels and gridlines are ordinary boxes.
- **Interaction:**
  - Hover readouts use `on_mouse_move`.
  - Tooltips use `.tooltip()`.
  - The alert pulse is a native `.loop("opacity")`.
  - The striped maintenance segment uses `Background.pattern_slash`.
- **The floating monitor** is the same mod, opened with `openOverlay({ kind: "window" })` or through `mod.json`'s `overlay`.
- **Speed limit:** Herdr stops a render that runs longer than about 30 to 60 ms. Measured on 0.1.21:
  - a drawn path costs about 0.2 ms;
  - each path point costs another 6 to 9 µs;
  - 1,500 plain boxes cost about 6 ms.

  So this mod:
  - draws gridlines and reference lines as 1-pixel boxes;
  - caps data lines at about 100 points;
  - computes its data a few milliseconds per frame (`frame()` and `INCOMPLETE` in `data.js`).

  On first open you see "Preparing sample data…" for a moment. After a filter change, the previous view stays up, dimmed, until the new numbers are ready.
- **Formatting:** Herdr's script engine ignores `toLocaleString` options, so numbers and dates are formatted by hand.

### Using real data

Replace `data.js` with your own source. A mod can:
- run any command with `exec()`;
- call an API with `fetch()`;
- read a file with `readTextFile()`.

Refresh on a timer with `cx.timer.every()`. Keep slow work out of `render`.

## Files

| File | What it does |
|---|---|
| `mods/dash-demo/mod.json` | Palette entries and the floating-window settings |
| `mods/dash-demo/main.js` | The view: board or monitor, header, live timer, the per-frame compute budget |
| `mods/dash-demo/pages.js` | The five pages and their cards |
| `mods/dash-demo/ui.js` | Cards, buttons, the time chart with crosshair and its table view |
| `mods/dash-demo/charts.js` | Palette, number and date formatting, and chart pieces: sparkline, bullet, meter, diverging and segmented bars |
| `mods/dash-demo/data.js` | The made-up model and its cache |
| `mods/dash-demo/guide.js` | The chart forms, when to use each, and the sources |
| `RECIPE.md` | A brief for rebuilding it from scratch |
| `terminal/dashboard.py` | The terminal version: run it with `python3` (the other `.py` files beside it are its parts) |
| `terminal/README.md` | The terminal version's keys, options and how it's built |

## Screenshots

### Desktop app

![Latency page](screenshots/latency.png)
![Capacity page](screenshots/capacity.png)
![Reliability page](screenshots/reliability.png)
![Endpoints table](screenshots/endpoints-table.png)
![Calendar heatmap and dot plot](screenshots/calendar-and-dot-plot.png)

<img src="screenshots/monitor.png" alt="The floating monitor" width="300">

### Terminal

These are rendered from the program's own output.

![Terminal: Latency page](terminal/screenshots/latency.png)
![Terminal: Reliability page](terminal/screenshots/reliability.png)

<img src="terminal/screenshots/monitor.png" alt="The terminal monitor" width="300">
