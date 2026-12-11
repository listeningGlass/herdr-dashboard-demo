# Dashboard demo

A dashboard mod for Herdr, built with sample data for a fictional web service called `checkout-api`. It has two parts:

- **The board, a tab.** Five pages show 27 ways to display data, and each card names its chart type.
- **The monitor, a floating window.** It shows the live alert, the four golden signals with sparklines, error budget left and the likely cause.

Normal values are gray. Color appears only when something is abnormal.

![Dashboard demo](preview.png)

## What you see

**Board header** (chrome background, hairline border below):
- The title `checkout-api` (17 px semibold) and "Service health".
- An amber-outlined `SAMPLE DATA` chip and "On call: payments primary".
- On the right: "Updated HH:MM:SS" in Geist Mono, then Pause, "Chart names: on/off" and "Pop out monitor".
- A tab row: Overview, Latency, Capacity, Reliability, Chart guide. The active tab is underlined in the theme accent.

**Overview:**
- **Needs attention** (2 columns wide). Alerts ranked worst first. Each one has:
  - a chip: ◆ Page on red `#dc3c3d`, or ▲ Watch on amber `#fbb315`;
  - a title, a detail line and a "since" line;
  - "Acknowledge" and "Show <page>" buttons.
  - Below the alerts, "Recently resolved".
- **Error budget left** (1 column):
  - a 52 px hero percentage;
  - the even-pace and run-out sentences;
  - a bullet bar;
  - "Budget used each day" columns, with days over twice the even pace in amber.
- **The filter row:** Time range (1 h, 6 h, 24 h, 7 d) and Region (All, us-east, eu-west, ap-south).
- **Four stat tiles:** p99 latency, Traffic, Errors, DB pool used. Each shows:
  - the value (26 px);
  - the change from the same time last week (large changes as "18×");
  - a 34 px sparkline over a shaded normal band (min to max of the same times on the previous four weeks);
  - "Normal now: a – b".

  An abnormal tile gets a colored border and chip.
- **p99 latency by region** (2 columns):
  - one line per region in its own color;
  - direct labels at the line ends;
  - a dashed 500 ms target line;
  - dashed deploy markers with labels; the bad deploy's marker is red.
- **Error budget burn-down** (1 column): the actual line, an even-pace dashed diagonal, a dotted projection, the incident label, and "out ~day N".
- **Endpoints table.** Columns:
  - Requests/s: a sparkline and a figure;
  - Errors;
  - p99 against its target: a bullet graph;
  - p99 against last week: a diverging bar, blue for faster and red for slower;
  - Status.

**Latency:**
- A heatmap: time against 10 latency bins from 0 to 2.5 s+, in a one-hue blue ramp. Near-empty cells stay blank.
- A histogram of the last hour (60 ms bins). It has an outline for last week, percentile lines and a target line.
- Percentile lines: p50, p95 and p99 in a one-hue ordinal ramp, with a band between p50 and p99.
- A slope graph of p99 by region, before against after the deploy. The lines are gray; the one that changed is in its region color.
- A trace waterfall of one slow request, with the slow span amber and the N+1 query span red.
- A tall segmented bar of response classes.
- Small multiples: p99 for each of 7 endpoints on one shared scale, with dashed targets.

**Capacity:**
- Bullet graphs for 6 resources.
- A horizon chart: 12 host rows 18 px tall, three bands, brighter meaning higher.
- A scatter plot of CPU against p99 per host. It has 24 px hit areas and the outlier is labeled.
- A meter list of third-party quotas.
- This week against last week, on one axis.

**Reliability.** The filters don't apply here.
- A burn-rate alert matrix: rules against regions, with firing cells tinted.
- An XmR process behavior chart:
  - the X chart: average, upper and lower limits, the signal point red, the run of 8 amber;
  - the moving-range chart below it.
- A dependency state timeline over 24 h. OK is faint gray, degraded amber, down red, and maintenance striped.
- A 10×10 waffle chart of the last 100 deploys.
- A 12-week calendar heatmap of deploys per day, with a red dot on incident days.
- A dot plot of time to restore, with a median line.

**Chart guide:** the rules the board follows, all 27 forms (use it when, source, a "See it" button), how it's built, and the sources.

**Monitor** (window, 384 px wide):
- **Header:** title, SAMPLE chip, Compact, Board, ✕.
- **Alert banner:** a red tint, a pulsing Page chip, the alert text and Acknowledge.
- **Four signal rows:** label, value, sparkline with normal band, and the change from last week. Abnormal rows get an amber tint.
- **Error budget left,** as a bullet.
- **Likely cause.**
- **Footer note.**

Compact mode shows one line of values instead.

## How it behaves

- **Alerts.** Herdr's agent statuses are not used; alerts come from the model:
  - **Page:** a region's burn rate is at least 14.4× over both 1 h and 5 min, or at least 6× over both 6 h and 30 min.
  - **Watch:** a pool at 80% or more, a quota at 90% or more, or a degraded dependency.
- **Acknowledge** stops the pulsing everywhere: the board and the monitor share `shared("dash-demo").acked`.
- **Hover:**
  - Line charts show a crosshair, with a readout of every series at that time.
  - The heatmap outlines the cell under the pointer and shows its count.
  - On the horizon chart, a line follows the pointer and the values on the right switch to that time.
  - Bars, points, segments and cells have tooltips.
- **Clicks:**
  - Table headers sort the table.
  - A table row expands to show that endpoint's p99 chart, plus the trace for checkout and reserve.
  - "Show <page>" buttons switch page and set the region.
  - "Table" swaps a time chart for its numbers.
- **Updates:**
  - The timer re-renders every 5 s, so the current values move a little.
  - Pause stops it.
  - It also stops while Herdr's window is hidden.
- **Width:** 3 columns at 1,380 px or wider, 2 columns at 880 px or wider, 1 column below that.
- **Loading:**
  - On first open a page shows "Preparing sample data…" until its numbers are computed.
  - After a filter change, the previous view stays up at 55% opacity until the new one is ready.

## Built from

- **The mod folder** `mods/dash-demo/`. `mod.json` holds:
  - `place: none`;
  - an `overlay` of kind window, key `dash-demo-monitor`, width 384;
  - two palette entries: `tab.new` with `props.view: "board"`, and `mod.open`.
- **The view (`main.js`):**
  - `props().view` (or an overlay with no view) chooses board or monitor; `props().page` sets the starting page.
  - "Pop out monitor" calls `openOverlay({ mod, kind: "window", key, props: { view: "monitor" } })`.
  - The monitor's Board button calls `run("tab.new", { mod, props: { view: "board" } })`.
- **Drawing:**
  - Charts use `PathBuilder.stroke` and `fill` with `add_polygon` in `%` coordinates, painted with `globalThis.window.paint_path`.
  - Everything else is `div`, `h_flex` and `v_flex`, positioned with `%` lengths. Labels hang from zero-size anchors.
  - The maintenance stripes use `Background.pattern_slash`; the pulse uses `.loop("opacity")`.
- **Herdr functions used:** `theme`, `settings().dark`, `props`, `shared`/`setShared`, `openOverlay`/`closeOverlay`, `run`, `window()?.visible`.
- **Data (`data.js`):**
  - Seeded noise drives everything.
  - Latency per region is a mixture of lognormal distributions. Percentiles are solved from the mixture (an exact formula for one component, safeguarded Newton steps otherwise). The heatmap and histogram integrate the same mixture.
  - The story's times are fixed relative to an anchor minute kept in `shared("dash-demo").anchor`, which resets after 12 hours.
- **Colors:**
  - Chrome and text come from `theme()`.
  - Regions use `#338ced`, `#e76624` and `#00a888` in dark (`#257de0`, `#f47230`, `#00b894` in light). These three pass all-pairs color-vision checks.
  - The sequential ramp is one hue, blue.
  - Status uses red `#dc3c3d` and amber `#fbb315` only.

## Watch out

- **Render time.** A render over about 30 to 60 ms is interrupted. Measured on Herdr 0.1.21: a `paint_path` costs about 0.2 ms, and each path point about 6 to 9 µs. So:
  - draw rules as boxes;
  - cap data lines at about 100 points;
  - compute data in budgeted slices: `frame(ms)` and the `INCOMPLETE` exception, with values cached per minute.
- **Start the budget clock at the first missing value,** not at the start of the frame. Otherwise drawing the cards can use up the budget, and a page stops on the same value every frame forever.
- **Formatting.** `toLocaleString` and `toLocaleDateString` options are ignored, so format by hand.
- **`mod.open` and props.** The `p` passed to `init(p)` may lack `overlay` when the mod is opened with `mod.open`. Read `props()` too.
- **Dashed vertical lines** need a box with non-zero width carrying the dashed left border.
- **`herdr-app check` renders only the first frame,** which here is "Preparing…". Test pages in the app, or with a stand-in toolkit.

## Done when

- `herdr-app check mods/dash-demo` passes.
- "Dashboard demo: service board" opens a tab:
  - Overview shows one Page alert for eu-west.
  - Changing the time range redraws every chart below the filters.
- On the Latency page with Region eu-west, the heatmap shows a new band at 750 ms to 1.5 s starting at the v4.18.0 marker.
- Hovering the region chart shows a readout listing all three regions.
- Clicking the POST /checkout row shows its chart and a trace whose red span is "SELECT stock … ×23".
- "Pop out monitor" opens a draggable window. Acknowledge stops the pulse in both views.
- No page shows "Preparing sample data…" for more than a second or two.
