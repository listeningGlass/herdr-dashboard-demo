"""The board's pages and the monitor. Overview answers "is anything wrong, and where?"; Latency, Capacity and
Reliability are the drill-downs; Chart guide explains every form used. The time range and region filters scope
everything below them."""

import math

import fmt
import model as M
from charts import (Card, Plot, EIGHTHS_UP, band_cells, big_text, bullet, chip, diverging, grid, grid_rows, hbar,
                    legend_swatch, mark, marker_labels, meter, place_labels, segmented, sparkline, stack, text_block, time_chart,
                    time_table, vrule, wrapped, x_axis)
from fmt import clamp
from guide import GUIDE, SOURCES
from tui import Canvas, style

PAGES = [("overview", "Overview"), ("latency", "Latency"), ("capacity", "Capacity"), ("reliability", "Reliability"),
         ("guide", "Chart guide")]


def crop(cv, h):
    return cv.view(0, max(0, h))


def scratch(w, h=200):
    return Canvas(w, h)


def markers_for(ui, times):
    S = ui.D.S
    if not times:
        return []
    step = times[1] - times[0] if len(times) > 1 else 1
    out = []
    for d in S.deploys:
        if times[0] <= d["m"] <= times[-1] + step:
            out.append({"i": clamp(round((d["m"] - times[0]) / step), 0, len(times) - 1),
                        "label": f"{d['version']} → {d['region']}", "bad": d["bad"]})
    return out


def filters(ui, w, note="These filters apply to everything below them."):
    pal = ui.pal
    segs = [("Time range ", pal.SUB)]
    for r, label in (("1h", "1 h"), ("6h", "6 h"), ("24h", "24 h"), ("7d", "7 d")):
        on = ui.rng == r
        segs.append((f" {label} ", style(None, pal.select, True) if on else pal.SUB, ("range", r)))
    segs.append(("   Region ", pal.SUB))
    for r in ["all"] + M.REGIONS:
        on = ui.region == r
        segs.append((f" {'All' if r == 'all' else r} ", style(None, pal.select, True) if on else pal.SUB, ("region", r)))
    used = sum(len(s[0]) for s in segs)
    tail = f"   t / r change them · {note}"
    if used + len(tail) <= w:
        segs.append((tail, pal.FAINT))
    return text_block(w, [segs])


def table_or_chart(ui, cv, x, y, w, h, cid, times, series, rng, fmtv, **kw):
    if cid in ui.tables:
        return time_table(cv, x, y, w, h, ui, times, series, rng, fmtv)
    return time_chart(cv, x, y, w, h, ui, cid, times, series, rng, fmtv, **kw)


# ---------------------------------------------------------------- Overview


def overview(ui, W):
    m = ui.model()
    blocks = grid(ui, W, [(2, attention(ui, m)), (1, hero(ui, m))])
    blocks.append(filters(ui, W))
    blocks += kpi_row(ui, W, m)
    blocks += grid(ui, W, [(2, main_chart(ui, m)), (1, burn_down(ui, m))])
    blocks += grid(ui, W, [(3, endpoints(ui, m))])
    return stack(W, blocks)


def attention(ui, m):
    pal = ui.pal

    def body(w):
        cv = scratch(w)
        y = 0
        for a in m["alerts"]:
            top = y
            crit = a["level"] == "critical"
            chip(cv, 0, y, a["level"], pal, pulse=crit and not ui.acked)
            indent = 10
            tw = w - indent - 1
            y += wrapped(cv, indent, y, tw, a["title"], pal.B)
            y += wrapped(cv, indent, y, tw, a["detail"], pal.SUB)
            if a["since"]:
                y += wrapped(cv, indent, y, tw, a["since"], pal.SUB)
            x = indent
            if crit and not ui.acked:
                x = cv.text(x, y, "Acknowledge (a)", style(None, None, True, True))
                cv.hit(indent, y, 15, 1, ("ack",))
                x += 3
            g = a["go"]
            label = f"Show {g['page']} ›"
            cv.text(x, y, label, style(pal.sub, None, False, True))
            cv.hit(x, y, len(label), 1, ("go", g["page"], g.get("region")))
            y += 1
            cv.paint_bg(0, top, w, y - top, pal.tint[a["level"]])
            chip(cv, 0, top, a["level"], pal)  # again, over the tint
            y += 1
        if not m["alerts"]:
            cv.text(0, y, "✓ Nothing needs you. Every signal is inside its normal range.", pal.SUB)
            y += 2
        if m["resolved"]:
            cv.text(0, y, "Recently resolved", style(pal.sub, None, True))
            y += 1
            for r in m["resolved"]:
                x = cv.text(0, y, "✓ ", pal.FAINT)
                x = cv.text(x, y, r["title"], pal.SUB, maxw=w - 2)
                if x + 2 + len(r["when"]) <= w:
                    cv.text(x + 2, y, r["when"], pal.FAINT)
                else:
                    y += 1
                    cv.text(2, y, r["when"], pal.FAINT)
                y += 1
        return crop(cv, y)

    return Card("attention", "Needs attention", body, form="Alert list",
                question="What needs a person now, worst first. Not filtered: it sits above the filters.")


def hero(ui, m):
    pal = ui.pal
    b = m["budget"]
    left = b["remaining"][-1]
    even = 100 - b["today"] / b["days_in_month"] * 100
    low = left < even

    def body(w):
        cv = scratch(w)
        x = big_text(cv, 0, 0, str(round(left)), style(None, None, True))
        x = cv.text(x, 2, "%", style(None, None, True))
        if low:
            mark(cv, x + 2, 2, "warning", pal)
        y = 4
        y += wrapped(cv, 0, y, w, f"An even pace would leave {round(even)}% today (day {b['today']} of "
                                  f"{b['days_in_month']}).", pal.SUB)
        out = (f"At the last 3 days' pace it runs out on {fmt.date(b['runs_out'], weekday=True)}."
               if b["same_month"] else "At the last 3 days' pace it lasts the month.")
        y += wrapped(cv, 0, y, w, out, pal.T if low else pal.SUB)
        y += 1
        bullet(cv, 0, y, w, left, 100, [25, 50, 100], even, pal, status="warning" if low else None, better="high")
        y += 1
        x = legend_swatch(cv, 0, y, None, "left now", pal, "line")
        legend_swatch(cv, x, y, None, "even pace", pal, "┃")
        y += 2
        x = cv.text(0, y, "Budget used each day", pal.SUB)
        if ui.names:
            cv.text(x + 2, y, "Column chart", pal.FAINT)
            cv.hit(x + 2, y, 12, 1, ("guide", "Column chart"))
        y += 1
        used = b["used"]
        pace = 100 / b["days_in_month"]
        top = max(pace * 2.5, max(used)) * 1.1
        H = 4
        step = 2 if len(used) * 2 <= w else 1
        pace_units = round(pace / top * H * 8)
        for i, u in enumerate(used):
            cx = i * step
            units = round(u / top * H * 8)
            color = pal.status["warning"] if u > pace * 2 else pal.context
            for r in range(H):
                k = clamp(units - (H - 1 - r) * 8, 0, 8)
                if k:
                    cv.cell(cx, y + r, EIGHTHS_UP[k], style(color))
        pr = y + H - 1 - (pace_units - 1) // 8
        for cx in range(min(w, len(used) * step)):
            if cv.ch[pr][cx] == " ":
                cv.cell(cx, pr, "╌", style(pal.sub))
        y += H
        right = f"today (day {b['today']})"
        cv.text(0, y, "day 1", pal.FAINT)
        cv.text(max(6, min(w, len(used) * step) - len(right)), y, right, pal.FAINT)
        y += 1
        x = legend_swatch(cv, 0, y, pal.sub, f"even pace {pace:.1f}%/day", pal, "╌")
        legend_swatch(cv, x, y, pal.status["warning"], "over twice the pace", pal)
        return crop(cv, y + 1)

    return Card("hero", "Error budget left", body, form="Hero figure",
                question=f"{b['month_name']}: {M.SLO['availability']}% of checkouts must succeed")


def kpi_row(ui, W, m):
    pal = ui.pal
    cards = []
    for k in m["kpis"]:
        def body(w, k=k):
            cv = Canvas(w, 5)
            x = cv.text(0, 0, k["fmt"](k["now"]), pal.B)
            x = cv.text(x + 2, 0, k["delta_text"], pal.T if k["delta_bad"] else pal.SUB)
            if x + 8 <= w - (9 if k["level"] else 0):
                cv.text(x + 1, 0, "vs last week", pal.FAINT)
            if k["level"]:
                chip(cv, w - (8 if k["level"] == "critical" else 9), 0, k["level"], pal)
            sparkline(cv, 0, 1, w, 3, k["series"], pal, band=k["band"], emphasis=bool(k["level"]))
            rng_label = M.RANGES[m["range"]]["label"]
            cv.text(0, 4, f"Normal now: {k['fmt'](k['lo'])} – {k['fmt'](k['hi'])}", pal.FAINT, maxw=w - len(rng_label) - 1)
            cv.text(w - len(rng_label), 4, rng_label, pal.FAINT)
            return cv
        cards.append(Card(f"kpi-{k['metric']}", k["label"], body, level=k["level"],
                          form="Stat tile" if k["metric"] == "p99" else None))
    cols = 4 if W >= 4 * 32 + 3 else 2 if W >= 2 * 32 + 1 else 1
    blocks = grid(ui, W, [(1, c) for c in cards], cols=cols)
    if ui.names:
        note = ("Each tile: value, change vs last week, sparkline; the shaded band is the normal range for this time "
                "of week (min–max of the last four weeks).")
        cv = Canvas(W, len(fmt.wrap(note, W - 11)))
        wrapped(cv, 0, 0, W - 11, note, pal.FAINT)
        cv.text(W - 9, 0, "Sparkline", pal.FAINT)
        cv.hit(W - 9, 0, 9, 1, ("guide", "Sparkline"))
        blocks.append(cv)
    return [stack(W, blocks, gap=0)]


def main_chart(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    times = D.buckets(now, m["range"])
    allr = m["region"] == "all"
    if allr:
        order = ["us-east", "ap-south", "eu-west"]  # the changed region drawn last, so it stays on top
        series = [{"name": r, "color": pal.region[r], "values": D.series(now, "p99", r, m["range"])} for r in order]
        band = None
    else:
        series = [{"name": k, "color": pal.pct[k], "values": D.series(now, k, m["region"], m["range"])}
                  for k in ("p50", "p95", "p99")]
        band = {"lo": series[0]["values"], "hi": series[2]["values"]}
    refs = [{"v": M.SLO["latency_p99"], "label": f"target: p99 under {M.SLO['latency_p99']} ms"}]

    def body(w):
        cv = Canvas(w, 15)
        table_or_chart(ui, cv, 0, 0, w, 15, "main", times, series, m["range"], fmt.ms, tick=fmt.seconds_tick,
                       refs=refs, markers=markers_for(ui, times), band=band)
        return cv

    return Card("main", "p99 latency by region" if allr else f"Latency percentiles, {m['region']}", body,
                form="Line chart" if allr else "Percentile bands", toggle=True,
                question=("Which region is slow, and did it start with a deploy? ←/→ reads every region at once."
                          if allr else "Did the typical request slow down, or only the slowest ones?"))


def burn_down(ui, m):
    pal = ui.pal
    b = m["budget"]
    N = b["days_in_month"]
    left = b["remaining"][-1]
    end_day = min(N, b["today"] + b["days_left"])
    used = b["used"]
    worst = used.index(max(used[:-1])) if len(used) > 1 else -1

    def body(w):
        H = 11
        cv = Canvas(w, H + 3)
        gw = 5
        pw = w - gw
        p = Plot(pw, H, 0, N, 0, 100)
        grid_rows(cv, gw, 0, pw, sorted({p.row_of(t) for t in (0, 25, 50, 75, 100)}), pal)
        for t in (0, 25, 50, 75, 100):
            lab = f"{t}%"
            cv.text(gw - 1 - len(lab), p.row_of(t), lab, pal.FAINT)
        p.line([0, N], [100, 0], pal.sub, (3, 2))
        proj_end = max(0, left - b["pace"] * (end_day - b["today"]))
        p.line([b["today"], end_day], [left, proj_end], pal.faint, (1, 2))
        xs = [0] + list(range(1, len(b["remaining"]) + 1))
        ys = [100] + [clamp(v, 0, 100) for v in b["remaining"]]
        p.line(xs, ys, None)
        p.big_dot(xs[-1], ys[-1], None)
        p.flush(cv, gw, 0)

        def label(day, val, text, st):
            """Put a label near a point, in the first spot (below, above, then further right) that hides no
            data."""
            base_r, base_c = p.row_of(val), gw + p.col_of(day)
            for dr, dc in ((1, 1), (-1, 1), (1, 4), (-1, 4), (2, 1), (-2, 1), (0, 2)):
                r = clamp(base_r + dr, 0, H - 1)
                c = clamp(base_c + dc, gw, w - len(text))
                if all(cv.ch[r][c + i] in (" ", "┈") for i in range(len(text))):
                    cv.text(c, r, text, st)
                    return
        mid = N * 0.62
        label(mid, 100 - mid / N * 100, "even pace", pal.SUB)
        if worst >= 0 and used[worst] > 8:
            label(worst + 1, b["remaining"][worst], f"incident −{used[worst]:.0f}%", pal.SUB)
        if end_day < N:
            label(end_day, 0, f"out ~day {math.ceil(end_day)}", pal.B)
        for d in (1, 8, 15, 22, N):
            t = str(d)
            c = gw + p.col_of(d)
            cv.text(clamp(c - len(t) // 2, gw, w - len(t)), H, t, pal.FAINT)
        x = legend_swatch(cv, 0, H + 1, None, "left", pal, "line")
        x = legend_swatch(cv, x, H + 1, pal.sub, "even pace", pal, "dash")
        legend_swatch(cv, x, H + 1, pal.faint, "projection", pal, "┈")
        return crop(cv, H + 2)

    return Card("burndown", "Error budget burn-down", body, form="Burn-down",
                question="Are we spending this month's allowance faster than an even pace?")


SORTS = ["status", "rps", "err", "p99", "delta", "name"]


def endpoint_rows(ui, m):
    D, now = ui.D, ui.now
    rows = []
    for ep in M.ENDPOINTS:
        cur = D.endpoint_at(ep, m["region"], now)
        last = D.endpoint_at(ep, m["region"], now - 7 * M.DAY)
        delta = (cur["p99"] - last["p99"]) / last["p99"] * 100
        level = "critical" if cur["err"] >= 1 else "warning" if cur["p99"] > ep["slo"] else None
        rows.append({"ep": ep, "cur": cur, "delta": delta, "level": level,
                     "spark": D.endpoint_series(now, ep, m["region"], m["range"], "rps")})
    rank = {"critical": 0, "warning": 1}
    keys = {
        "status": lambda r: (rank.get(r["level"], 2), -r["cur"]["err"]),
        "rps": lambda r: -r["cur"]["rps"], "err": lambda r: -r["cur"]["err"],
        "p99": lambda r: -r["cur"]["p99"] / r["ep"]["slo"], "delta": lambda r: -r["delta"],
        "name": lambda r: r["ep"]["path"],
    }
    rows.sort(key=keys.get(ui.sort, keys["status"]))
    return rows


def endpoints(ui, m):
    pal = ui.pal
    rows = endpoint_rows(ui, m)
    ui.endpoint_order = [r["ep"]["id"] for r in rows]

    def body(w):
        cv = scratch(w, 400)
        # Column widths: drop the inline charts, narrowest first, when the card is narrow.
        spark, bul, div = 10, 12, 11
        base = 24 + 7 + 7 + 8 + 6 + 9 + 2 * 5
        extra = w - base - spark - bul - div - 3
        if extra < 0:
            spark = 0
            extra = w - base - bul - div - 2
        if extra < 0:
            div = 0
            extra = w - base - bul - 1
        if extra < 0:
            bul = 0
            extra = w - base
        name_w = 24 + min(8, max(0, extra))
        extra = max(0, extra - (name_w - 24))
        grow = [c for c in ("spark", "bul", "div") if {"spark": spark, "bul": bul, "div": div}[c]]
        share = min(10, extra // len(grow)) if grow else 0
        spark += share if spark else 0
        bul += share if bul else 0
        div += share if div else 0
        cols = [("name", "Endpoint", name_w), ("rps", "Requests/s", (spark + 1 if spark else 0) + 7),
                ("err", "Errors", 7), ("p99", "p99 vs its target", (bul + 1 if bul else 0) + 8),
                ("delta", "p99 vs last week", (div + 1 if div else 0) + 6), ("status", "Status", 9)]
        xs, x = {}, 0
        for key, _, cw in cols:
            xs[key] = x
            x += cw + 2
        for key, label, cw in cols:
            on = ui.sort == key
            text = fmt.fit(label + (" ↓" if on else ""), cw)
            right = key in ("err",)
            cx = xs[key] + (cw - len(text) if right else 0)
            cv.text(cx, 0, text, style(None, None, True) if on else pal.SUB)
            cv.hit(xs[key], 0, cw, 1, ("sort", key))
        cv.fill(0, 1, w, 1, "─", style(pal.border))
        y = 2
        max_abs = max([20] + [abs(r["delta"]) for r in rows])
        for r in rows:
            ep, cur = r["ep"], r["cur"]
            open_ = ui.expanded == ep["id"]
            sel = ui.selected == ep["id"]
            cv.mark(f"row:{ep['id']}", y)
            if sel:
                cv.paint_bg(0, y, w, 1, pal.select)  # first, so the chips and bullet keep their own colors
            cv.text(0, y, ("▾ " if open_ else "▸ ") + fmt.fit(ep["path"], name_w - 2), pal.T)
            x = xs["rps"]
            if spark:
                sparkline(cv, x, y, spark, 1, r["spark"], pal)
                x += spark + 1
            v = fmt.num(cur["rps"])
            cv.text(x + 7 - len(v), y, v, pal.SUB)
            v = fmt.pct(cur["err"], 2)
            cv.text(xs["err"] + 7 - len(v), y, v, pal.T if cur["err"] >= 1 else pal.SUB)
            x = xs["p99"]
            if bul:
                top = max(ep["slo"] * 1.6, cur["p99"] * 1.05)
                bullet(cv, x, y, bul, cur["p99"], top, [ep["slo"], ep["slo"] * 1.3, top], ep["slo"], pal,
                       status=r["level"])
                x += bul + 1
            v = fmt.ms(cur["p99"])
            cv.text(x + 8 - len(v), y, v, pal.T if cur["p99"] > ep["slo"] else pal.SUB)
            x = xs["delta"]
            if div:
                diverging(cv, x, y, div, r["delta"], max_abs, pal)
                x += div + 1
            v = f"{'+' if r['delta'] > 0 else ''}{r['delta']:.0f}%"
            cv.text(x + 6 - len(v), y, v, pal.T if abs(r["delta"]) > 25 else pal.SUB)
            if r["level"]:
                chip(cv, xs["status"], y, r["level"], pal)
            else:
                cv.text(xs["status"], y, "OK", pal.FAINT)
            cv.hit(0, y, w, 1, ("row", ep["id"]))
            y += 1
            if open_:
                y = endpoint_detail(ui, m, r, cv, y, w)
        y += 1
        x = legend_swatch(cv, 0, y, pal.better, "faster than last week", pal)
        x = legend_swatch(cv, x, y, pal.worse, "slower than last week", pal)
        note = "Bullet: bar = p99 now, tick = its target, gray bands = OK / slow / bad."
        if x + len(note) <= w:
            cv.text(x, y, note, pal.FAINT)
        else:
            y += 1
            cv.text(0, y, note, pal.FAINT, maxw=w)
        y += 1
        cv.text(0, y, "j / k select a row · Enter opens it · s sorts (or click a column)", pal.FAINT)
        return crop(cv, y + 1)

    return Card("endpoints", "Endpoints", body, form="Table with inline charts",
                question="Which endpoints are hurting, sorted worst first. Pick a row for its chart and a trace.")


def endpoint_detail(ui, m, r, cv, y, w):
    pal = ui.pal
    D, now = ui.D, ui.now
    times = D.buckets(now, m["range"])
    vals = D.endpoint_series(now, r["ep"], m["region"], m["range"], "p99")
    top = y
    y += 1
    series = [{"name": "p99", "color": pal.text if r["level"] else pal.context, "values": vals}]
    time_chart(cv, 2, y, w - 4, 10, ui, f"ep-{r['ep']['id']}", times, series, m["range"], fmt.ms,
               tick=fmt.seconds_tick, refs=[{"v": r["ep"]["slo"], "label": f"target {fmt.ms(r['ep']['slo'])}"}],
               markers=markers_for(ui, times), end_labels=False)
    y += 11
    if r["ep"]["id"] in ("checkout", "reserve"):
        cv.text(2, y, "Slowest recent request (sample trace)", style(pal.sub, None, True))
        y = waterfall(ui, cv, 2, y + 1, w - 4)
    else:
        cv.text(2, y, "No slow traces for this endpoint in this range.", pal.SUB)
        y += 1
    y += 1
    cv.fill(0, top, 1, y - top, "▏", style(pal.border))
    return y


def waterfall(ui, cv, x, y, w):
    """Where the time went inside one request: each span as a bar on a shared clock. Returns the next row."""
    pal = ui.pal
    T = M.TRACE
    total = T[0]["end"]
    top = math.ceil(total / 250) * 250
    nw = min(26, max(16, w // 3))
    bw = max(10, w - nw - 9)
    bx = x + nw + 1
    for t in range(0, top + 1, 250):
        c = bx + round(t / top * (bw - 1))
        for yy in range(y, y + len(T)):
            cv.cell(c, yy, "┊", style(pal.grid))
    for i, sp in enumerate(T):
        yy = y + i
        color = (pal.status["critical"] if sp.get("culprit") else pal.status["warning"] if sp.get("slow")
                 else pal.sub if sp["depth"] == 0 else pal.context)
        nx = x + sp["depth"] * 2
        if sp.get("culprit"):
            nx = mark(cv, nx, yy, "critical", pal) + 1
        elif sp.get("slow"):
            nx = mark(cv, nx, yy, "warning", pal) + 1
        cv.text(nx, yy, sp["name"], pal.T if sp.get("culprit") or sp.get("slow") else pal.SUB, maxw=x + nw - nx)
        a = sp["start"] / top * bw
        b = sp["end"] / top * bw
        c0 = int(a)
        c1 = max(c0 + 1, round(b))
        for c in range(c0, c1):
            cv.cell(bx + c, yy, "█", style(color))
        label = f"{sp['end'] - sp['start']} ms"
        lx = bx + c1 + 1
        if lx + len(label) > x + w:
            lx = bx + c0 - len(label) - 1
        cv.text(lx, yy, label, pal.T if sp.get("culprit") else pal.SUB)
    y += len(T)
    for t in range(0, top + 1, 250):
        lab = "0" if t == 0 else (f"{t / 1000:g}s" if t >= 1000 else str(t))
        c = bx + round(t / top * (bw - 1))
        cv.text(clamp(c - len(lab) // 2, bx, x + w - len(lab)), y, lab, pal.FAINT)
    y += 1
    nx = mark(cv, x, y, "critical", pal) + 1
    y += wrapped(cv, nx, y, w - 2, "SELECT stock ran 23 times, once per cart line (an N+1 query): 732 of the "
                                   "1,288 ms.", pal.T)
    return y


# ---------------------------------------------------------------- Latency


def latency(ui, W):
    m = ui.model()
    blocks = [filters(ui, W)]
    blocks += grid(ui, W, [(2, heatmap(ui, m)), (1, histogram(ui, m)), (2, percentiles(ui, m)), (1, slope(ui, m)),
                           (2, Card("trace", "Where one slow checkout spent its time",
                                    lambda w: trace_body(ui, w), form="Trace waterfall",
                                    question="A sample trace from eu-west: which step is slow?")),
                           (1, classes(ui, m))])
    blocks += grid(ui, W, [(3, multiples(ui, m))])
    return stack(W, blocks)


def trace_body(ui, w):
    cv = scratch(w, 40)
    y = waterfall(ui, cv, 0, 0, w)
    return crop(cv, y)


def heat_label(j):
    a, b = M.HEAT_BINS[j], M.HEAT_BINS[j + 1]

    def f(v):
        return f"{v / 1000:g}s" if v >= 1000 else str(v)
    return f"{f(a)}+" if j == len(M.HEAT_BINS) - 2 else f"{f(a)}–{f(b)}"


def heatmap(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    cols = D.heatmap(now, m["region"], m["range"])
    times = D.buckets(now, m["range"])
    nb = len(M.HEAT_BINS) - 1

    def body(w):
        lw = 10
        pw = max(10, w - lw)
        n = len(cols)
        cv = Canvas(w, nb + 4)
        # Each cell column sums the buckets it covers (or repeats one when there are fewer buckets than cells).
        cells = []
        for c in range(pw):
            i0 = int(c / pw * n)
            i1 = max(i0 + 1, int((c + 1) / pw * n))
            cells.append([sum(cols[i][j] for i in range(i0, min(n, i1))) / (min(n, i1) - i0) for j in range(nb)])
        top = max(max(col) for col in cells) or 1
        seq = pal.seq
        for c, col in enumerate(cells):
            for j in range(nb):
                v = col[j]
                if v >= top * 0.0015:
                    k = clamp(round((v / top) ** 0.4 * (len(seq) - 1)), 0, len(seq) - 1)
                    cv.cell(lw + c, 1 + nb - 1 - j, " ", style(None, seq[k]))
        for j in range(nb):
            lab = heat_label(j)
            cv.text(lw - 1 - len(lab), 1 + nb - 1 - j, lab, pal.FAINT)
        marker_labels(cv, 0, lw, w, [(lw + int(mk["i"] / max(1, n - 1) * (pw - 1)), mk)
                                     for mk in markers_for(ui, times)], pal)
        cur = ui.cursor_index(n)
        if cur is not None:
            c = lw + int(cur / max(1, n - 1) * (pw - 1))
            cv.cell(c, 0, "▼", style(None, None, True))
            cv.cell(c, nb + 1, "▲", style(None, None, True))
        cv.hit(lw, 1, pw, nb, ("cursor", n, lw, pw))
        x_axis(cv, lw, nb + 1, pw, times, m["range"], pal)
        y = nb + 2
        if cur is not None:
            col = cols[cur]
            j = max(range(nb), key=lambda k: col[k])
            slow = sum(col[k] for k in range(nb) if M.HEAT_BINS[k] >= 750)
            when = fmt.hm(times[cur])
            x = cv.text(0, y, f"▸ {when}", pal.B)
            x = cv.text(x + 2, y, f"most at {heat_label(j)} ms ({fmt.num(col[j])})", pal.T)
            cv.text(x + 2, y, f"750 ms and slower: {fmt.num(slow)} requests", pal.T)
        else:
            x = cv.text(0, y, "fewer ", pal.SUB)
            for k, color in enumerate(seq):
                cv.cell(x + k, y, " ", style(None, color))
            cv.text(x + len(seq) + 1, y, "more requests · empty = almost none · ←/→ read a column", pal.SUB)
        return crop(cv, y + 1)

    return Card("heatmap", "Every request, by how long it took", body, form="Latency heatmap",
                question="A second, slow band of requests appears after the deploy: something a p99 line shows "
                         "only as a jump.")


def histogram(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    cur = D.histogram(now, m["region"])
    last = D.histogram(now, m["region"], 7 * M.DAY)
    mix = D.mix_at(m["region"], now)
    pcts = [(k, M.quantile(mix, q)) for k, q in (("p50", 0.5), ("p95", 0.95), ("p99", 0.99))]
    nB = len(cur)

    def body(w):
        H = 9
        cv = Canvas(w, H + 3)
        k = max(1, w // nB)
        bw = k * nB
        top = max(cur + last) * 1.1
        bar = pal.seq[7] if not pal.light else pal.seq[6]
        partial = {}
        for i, v in enumerate(cur):
            units = round(v / top * H * 8)
            for r in range(H):
                u = clamp(units - (H - 1 - r) * 8, 0, 8)
                for c in range(k - 1 if k > 1 else 1):
                    x = i * k + c
                    if u == 8:
                        cv.cell(x, r, " ", style(None, bar))
                    elif u:
                        cv.cell(x, r, EIGHTHS_UP[u], style(bar))
                        partial[(x, r)] = u
        p = Plot(bw, H, 0, bw, 0, top)
        xs, ys = [], []
        for i, v in enumerate(last):
            xs += [i * k, (i + 1) * k - 0.01]
            ys += [v, v]
        p.line(xs, ys, pal.text)
        p.flush(cv, 0, 0)
        for (x, r), u in partial.items():
            if cv.ch[r][x] not in EIGHTHS_UP:
                cv.st[r][x] = (cv.st[r][x][0], bar if u >= 4 else None, False, False)

        def xpos(v):
            return clamp(round(v / 60 * k), 0, bw - 1)
        tx = xpos(M.SLO["latency_p99"])
        vrule(cv, tx, 0, H, pal.sub)
        for key, v in pcts:
            vrule(cv, xpos(v), 0, H, pal.pct[key], "│")
        for n_, (key, v) in enumerate(pcts):
            x = xpos(v)
            label = f"{key} {fmt.ms(v)}"
            lx = x + 1 if x < bw * 0.6 else x - len(label)
            cv.text(lx, n_, label, style(pal.pct[key], None, True))
        cv.text(tx + 1 if tx < bw * 0.6 else tx - 6, 3, "target", pal.SUB)
        for v in (0, 250, 500, 750, 1000, 1250):
            lab = f"{v / 1000:g}s" if v >= 1000 else str(v)
            x = xpos(v)
            cv.text(clamp(x - len(lab) // 2, 0, w - len(lab)), H, lab, pal.FAINT)
        x = legend_swatch(cv, 0, H + 1, bar, "now", pal)
        x = legend_swatch(cv, x, H + 1, None, "last week", pal, "⠒")
        cv.text(x, H + 1, "last bar = 1.44 s+", pal.FAINT, maxw=w - x)
        return crop(cv, H + 2)

    who = "All regions" if m["region"] == "all" else m["region"]
    return Card("hist", "Latency distribution, last hour", body, form="Histogram",
                question=f"{who}: bars now, dotted outline the same hour last week.")


def percentiles(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    times = D.buckets(now, m["range"])
    series = [{"name": k, "color": pal.pct[k], "values": D.series(now, k, m["region"], m["range"])}
              for k in ("p50", "p95", "p99")]
    band = {"lo": series[0]["values"], "hi": series[2]["values"]}

    def body(w):
        cv = Canvas(w, 14)
        table_or_chart(ui, cv, 0, 0, w, 14, "pct", times, series, m["range"], fmt.ms, tick=fmt.seconds_tick,
                       refs=[{"v": M.SLO["latency_p99"], "label": "target p99"}], markers=markers_for(ui, times),
                       band=band)
        return cv

    where = "" if m["region"] == "all" else f", {m['region']}"
    return Card("pct", f"p50, p95 and p99 together{where}", body, form="Percentile bands", toggle=True,
                question="The typical request (p50) barely moved; only the slowest few did. The shaded band runs "
                         "from p50 to p99.")


def slope(ui, m):
    pal = ui.pal
    D, now, S = ui.D, ui.now, ui.D.S
    before = S.deploy - 60
    pts = [{"r": r, "a": D.metric_at("p99", r, before), "b": D.metric_at("p99", r, now)} for r in M.REGIONS]
    hi = max(max(p["a"], p["b"]) for p in pts) * 1.1
    steep = max(pts, key=lambda p: abs(p["b"] - p["a"]))

    def body(w):
        H = 11
        cv = Canvas(w, H + 1)
        lw = max(len(f"{p['r']} {fmt.ms(max(p['a'], p['b']))}") for p in pts) + 1
        pw = max(6, w - 2 * lw)
        p = Plot(pw, H, 0, 1, 0, hi)
        for q in sorted(pts, key=lambda q: q is steep):
            color = pal.region[q["r"]] if q is steep else pal.context
            p.line([0, 1], [q["a"], q["b"]], color)
            p.big_dot(0, q["a"], color)
            p.big_dot(1, q["b"], color)
        p.flush(cv, lw, 1)
        cv.text(0, 0, f"before · {fmt.hm(before)}", pal.SUB)
        cv.text(w - 3, 0, "now", pal.SUB)
        la = place_labels([p.row_of(q["a"]) for q in pts], 0, H - 1)
        lb = place_labels([p.row_of(q["b"]) for q in pts], 0, H - 1)
        for q, ra, rb in zip(pts, la, lb):
            hot = q is steep
            name_st = style(pal.region[q["r"]], None, True) if hot else pal.SUB
            left = f"{q['r']} {fmt.ms(q['a'])}"
            x = cv.text(lw - 1 - len(left), 1 + ra, q["r"], name_st)
            cv.text(x + 1, 1 + ra, fmt.ms(q["a"]), pal.B if hot else pal.T)
            x = cv.text(lw + pw + 1, 1 + rb, fmt.ms(q["b"]), pal.B if hot else pal.T)
            cv.text(x + 1, 1 + rb, q["r"], name_st)
        return cv

    return Card("slope", "p99 by region: before and after v4.18.0", body, form="Slope graph",
                question=f"{fmt.hm(before)} (an hour before) vs now. Gray lines; the one that changed is in color.")


def classes(ui, m):
    pal = ui.pal
    e = ui.D.metric_at("err", m["region"], ui.now)
    dark = not pal.light
    parts = [
        {"name": "2xx success", "value": 100 - e - 2.1 - 1.0, "color": "#4a4e57" if dark else "#c9ccd2", "ink": None},
        {"name": "3xx redirect", "value": 1.0, "color": "#3a3d44" if dark else "#dfe1e5", "ink": None},
        {"name": "4xx client error", "value": 2.1, "color": "#5c606a" if dark else "#b5b9c1", "ink": None},
        {"name": "5xx server error", "value": e,
         "color": pal.status["critical"] if e >= 0.5 else ("#6b6f78" if dark else "#a3a6ad"), "ink": "#ffffff"},
    ]

    def body(w):
        cv = Canvas(w, 3 + len(parts))
        segmented(cv, 0, 0, w, 2, parts, pal)
        for i, p in enumerate(parts):
            y = 3 + i
            x = cv.text(0, y, "■", style(p["color"]))
            if p["color"] == pal.status["critical"]:
                x = mark(cv, x + 1, y, "critical", pal)
            cv.text(x + 1, y, p["name"], pal.SUB)
            v = fmt.pct(p["value"], 2 if p["value"] < 1 else 1)
            cv.text(w - len(v), y, v, pal.T)
        return cv

    return Card("classes", "Responses by class, now", body, form="Segmented bar",
                question="One whole split into four parts; color only on the part that is abnormal.")


def multiples(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    data = [(ep, D.endpoint_series(now, ep, m["region"], m["range"], "p99")) for ep in M.ENDPOINTS]
    _, hi, _ = fmt.nice_ticks(0, max([max(v) for _, v in data] + [ep["slo"] for ep in M.ENDPOINTS]), 3)

    def body(w):
        per = 7 if w >= 7 * 18 else 4 if w >= 4 * 18 else 2 if w >= 2 * 18 else 1
        gap = 2
        mw = (w - gap * (per - 1)) // per
        rows = math.ceil(len(data) / per)
        bh = 8
        cv = Canvas(w, rows * (bh + 1))
        for i, (ep, v) in enumerate(data):
            x = (i % per) * (mw + gap)
            y = (i // per) * (bh + 1)
            now_v = v[-1]
            over = now_v > ep["slo"]
            name = ep["path"].split(" ", 1)[1]
            nx = cv.text(x, y, fmt.fit(name, mw - 2), pal.SUB)
            if over:
                mark(cv, nx + 1, y, "warning", pal)
            cv.text(x, y + 1, fmt.ms(now_v), pal.B if over else pal.SUB)
            p = Plot(mw, 4, 0, len(v) - 1, 0, hi)
            p.hline(ep["slo"], pal.sub, (2, 2))
            p.line(range(len(v)), v, pal.text if over else pal.context)
            p.flush(cv, x, y + 2)
            cv.fill(x, y + 6, mw, 1, "─", style(pal.border))
            cv.text(x, y + 7, f"target {fmt.ms(ep['slo'])}", pal.FAINT, maxw=mw)
            if over:
                cv.paint_bg(x, y, mw, bh, pal.tint["warning"])
        return cv

    return Card("multiples", "p99 per endpoint", body, form="Small multiples",
                question=f"Same scale on every chart (0 to {fmt.ms(hi)}), so heights compare. Dashed line = that "
                         "endpoint's target.")


# ---------------------------------------------------------------- Capacity


def capacity(ui, W):
    m = ui.model()
    blocks = [filters(ui, W)]
    blocks += grid(ui, W, [(1, resources(ui, m)), (2, horizon(ui, m)), (1, scatter(ui, m)), (1, quotas(ui, m)),
                           (1, traffic(ui, m))])
    return stack(W, blocks)


def resources(ui, m):
    pal = ui.pal
    D, now, S = ui.D, ui.now, ui.D.S
    regions = M.regions_of(m["region"])
    hosts = [h for h in M.HOSTS if h["region"] in regions]
    L = (sum(M.rps(S, r, now) for r in regions) / sum(M.rps(S, r, now - 7 * M.DAY) / 0.9 for r in regions))
    cpu = sum(D.host_cpu(h, now) for h in hosts) / len(hosts)
    pool = D.metric_at("pool", m["region"], now)
    eu = "eu-west" in regions and now >= S.deploy
    res = [
        {"name": "CPU, fleet average", "unit": "%", "v": cpu, "max": 100, "ranges": [60, 80, 100], "target": 70, "warn": 80},
        {"name": "Memory", "unit": "%", "v": 52 + 12 * clamp(L, 0, 1.4), "max": 100, "ranges": [70, 85, 100], "target": 80, "warn": 85},
        {"name": "DB connection pool", "unit": "%", "v": pool, "max": 100, "ranges": [70, 80, 100], "target": 80, "warn": 80},
        {"name": "Queue depth", "unit": " msgs", "v": 420 + 900 * clamp(L, 0, 1.4) + (640 if eu else 0), "max": 5000,
         "ranges": [2000, 3500, 5000], "target": 2000, "warn": 3500},
        {"name": "Disk", "unit": "%", "v": 64.2, "max": 100, "ranges": [75, 90, 100], "target": 80, "warn": 90},
        {"name": "Network out", "unit": " Gb/s", "v": 1.1 + 1.5 * clamp(L, 0, 1.4), "max": 5, "ranges": [3, 4, 5],
         "target": 3.5, "warn": 4, "digits": 1},
    ]

    def body(w):
        cv = Canvas(w, len(res) * 2 - 1)
        nw, vw = 20, 10
        for i, r in enumerate(res):
            y = i * 2
            level = "warning" if r["v"] >= r["warn"] else None
            x = 0
            if level:
                x = mark(cv, 0, y, "warning", pal) + 1
            cv.text(x, y, r["name"], pal.T if level else pal.SUB, maxw=nw - x)
            bullet(cv, nw, y, max(6, w - nw - vw - 1), r["v"], r["max"], r["ranges"], r["target"], pal, status=level)
            v = f"{fmt.num(r['v'], r.get('digits', 0))}{r['unit']}"
            cv.text(w - len(v), y, v, pal.T if level else pal.SUB)
        return cv

    return Card("resources", "Resources against their limits", body, form="Bullet graph",
                question="Utilization per resource. Bar = now; tick = planned maximum; gray bands = OK / busy / "
                         "overloaded.")


def horizon(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    regions = M.regions_of(m["region"])
    hosts = [h for h in M.HOSTS if h["region"] in regions]
    times = D.buckets(now, m["range"])
    n = len(times)
    seq = pal.seq
    bands = [seq[3], seq[7], seq[11]] if pal.light else [seq[2], seq[6], seq[10]]
    cur = ui.cursor_index(n)

    def body(w):
        lw, vw = 12, 5
        pw = max(10, w - lw - vw - 1)
        cv = Canvas(w, len(hosts) + 4)
        cv.text(lw, 0, "", pal.T)
        for k, h in enumerate(hosts):
            y = 1 + k
            v = D.host_series(now, h, m["range"])
            shown = v[cur] if cur is not None else v[-1]
            level = "warning" if shown >= 85 else None
            x = 0
            if level:
                x = mark(cv, 0, y, "warning", pal) + 1
            cv.text(x, y, h["id"], pal.T if level else pal.SUB)
            for c in range(pw):
                i0 = int(c / pw * n)
                i1 = max(i0 + 1, int((c + 1) / pw * n))
                val = sum(v[i0:i1]) / (i1 - i0)
                band = min(2, int(val / (100 / 3)))
                frac = (val - band * 100 / 3) / (100 / 3)
                u = clamp(round(frac * 8), 0, 8)
                below = bands[band - 1] if band > 0 else pal.track
                cv.cell(lw + c, y, EIGHTHS_UP[u] if u else " ", style(bands[band], below))
            s = f"{round(shown)}%"
            cv.text(w - len(s), y, s, pal.T if level else pal.SUB)
        if cur is not None:
            c = lw + int(cur / max(1, n - 1) * (pw - 1))
            cv.cell(c, 0, "▼", style(None, None, True))
            cv.cell(c, len(hosts) + 1, "▲", style(None, None, True))
        cv.hit(lw, 1, pw, len(hosts), ("cursor", n, lw, pw))
        x_axis(cv, lw, len(hosts) + 1, pw, times, m["range"], pal)
        y = len(hosts) + 2
        if cur is not None:
            cv.text(0, y, f"▸ {fmt.hm(times[cur])}: the numbers on the right are for this time.", pal.T)
        else:
            x = legend_swatch(cv, 0, y, bands[0], "0–33% CPU", pal)
            x = legend_swatch(cv, x, y, bands[1], "33–67%", pal)
            x = legend_swatch(cv, x, y, bands[2], "67–100%", pal)
            cv.text(x, y, "←/→ move the time", pal.FAINT)
        return crop(cv, y + 1)

    return Card("horizon", "CPU per host", body, form="Horizon chart",
                question="One row per host. Values fold into three bands, each a third of 0–100% CPU; brighter = "
                         "higher. The hot host shows the brightest band.")


def scatter(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    regions = M.regions_of(m["region"])
    pts = [{"h": h, "x": D.host_cpu(h, now), "y": D.host_p99(h, now)} for h in M.HOSTS if h["region"] in regions]
    lo, hi, ticks = fmt.nice_ticks(0, max([700] + [p["y"] for p in pts]) * 1.05, 4)
    out = max(pts, key=lambda p: p["y"])

    def body(w):
        H = 11
        gw = 6
        pw = w - gw
        cv = Canvas(w, H + 3)
        p = Plot(pw, H, 0, 100, lo, hi)
        grid_rows(cv, gw, 0, pw, sorted({p.row_of(t) for t in ticks}), pal)
        for t in ticks:
            lab = str(int(t))
            cv.text(gw - 1 - len(lab), p.row_of(t), lab, pal.FAINT)
        tr = p.row_of(M.SLO["latency_p99"])
        cv.fill(gw, tr, pw, 1, "╌", style(pal.sub))
        vrule(cv, gw + p.col_of(80), 0, H, pal.sub)
        for q in pts:
            cv.cell(gw + p.col_of(q["x"]), p.row_of(q["y"]), "●", style(pal.region[q["h"]["region"]], None, True))
        ox, oy = gw + p.col_of(out["x"]), p.row_of(out["y"])
        label = out["h"]["id"]
        cv.text(ox - len(label) - 1 if ox + len(label) + 2 > w else ox + 2, oy, label, pal.B)
        cv.text(gw + 1, max(0, tr - 1), "target 500 ms", pal.SUB)
        cv.text(min(w - 7, gw + p.col_of(80) + 1), H - 1, "CPU 80%", pal.SUB)
        for v in (0, 20, 40, 60, 80, 100):
            lab = f"{v}%"
            c = gw + p.col_of(v)
            cv.text(clamp(c - len(lab) // 2, gw, w - len(lab)), H, lab, pal.FAINT)
        x = 0
        for r in regions:
            x = legend_swatch(cv, x, H + 1, pal.region[r], r, pal, "dot")
        cv.text(x, H + 1, "y = p99 ms", pal.FAINT)
        return crop(cv, H + 2)

    return Card("scatter", "CPU vs p99, per host", body, form="Scatter plot",
                question="Do busy hosts answer slowly? One host sits alone in the slow corner.")


def quotas(ui, m):
    pal = ui.pal

    def body(w):
        cv = Canvas(w, len(M.QUOTAS) * 3 - 1)
        for i, q in enumerate(M.QUOTAS):
            y = i * 3
            level = "warning" if q["used"] >= 90 else None
            x = 0
            if level:
                x = mark(cv, 0, y, "warning", pal) + 1
            cv.text(x, y, q["name"], pal.T if level else pal.SUB)
            v = f"{q['used']}% of {q['limit']}"
            cv.text(w - len(v), y, v, pal.T if level else pal.SUB)
            meter(cv, 0, y + 1, w, q["used"], pal, status=level)
        return cv

    return Card("quotas", "Third-party quotas, this hour", body, form="Meter list",
                question="How close each provider is to cutting us off.")


def traffic(ui, m):
    pal = ui.pal
    D, now = ui.D, ui.now
    times = D.buckets(now, m["range"])
    series = [{"name": "last week", "color": pal.context, "values": D.series(now, "rps", m["region"], m["range"], 7 * M.DAY)},
              {"name": "this week", "color": pal.text, "values": D.series(now, "rps", m["region"], m["range"])}]

    def body(w):
        cv = Canvas(w, 13)
        table_or_chart(ui, cv, 0, 0, w, 13, "traffic", times, series, m["range"], lambda v: f"{fmt.num(v)}/s",
                       tick=lambda v: fmt.num(v))
        return cv

    return Card("traffic", "Traffic against last week", body, form="Comparison line", toggle=True,
                question="Same hours, one week apart, on one axis. A gap would mean an outage or a surge.")


# ---------------------------------------------------------------- Reliability (fixed windows)


def reliability(ui, W):
    m = ui.model()
    note = Canvas(W, 1)
    note.text(0, 0, "Fixed windows on this page (the time and region filters don't apply): alert rules use their own "
                    "windows; the rest covers days to weeks.", ui.pal.FAINT, maxw=W)
    blocks = [note]
    # Paired by height (in three columns): rules with the calendar, the process chart with the waffle, the
    # timeline with the dot plot.
    blocks += grid(ui, W, [(1, matrix(ui, m)), (2, calendar_card(ui)), (2, xmr_card(ui)), (1, waffle(ui)),
                           (2, timeline(ui)), (1, restore(ui))])
    return stack(W, blocks)


RULES = [
    {"label": "Page", "sub": "1 h and 5 min ≥ 14.4×", "long": 60, "short": 5, "rate": 14.4, "level": "critical"},
    {"label": "Page", "sub": "6 h and 30 min ≥ 6×", "long": 360, "short": 30, "rate": 6, "level": "critical"},
    {"label": "Ticket", "sub": "3 days and 6 h ≥ 1×", "long": 4320, "short": 360, "rate": 1, "level": "warning"},
]


def matrix(ui, m):
    pal = ui.pal

    def body(w):
        lw = 22
        cw = max(9, (w - lw) // 3)
        cv = scratch(w, 20)
        for k, r in enumerate(M.REGIONS):
            cv.text(lw + k * cw, 0, r, pal.SUB)
        y = 1
        for rule in RULES:
            cv.fill(0, y, w, 1, "─", style(pal.border))
            y += 1
            cv.text(0, y, rule["label"], style(None, None, True))
            cv.text(0, y + 1, rule["sub"], pal.FAINT, maxw=lw - 1)
            for k, r in enumerate(M.REGIONS):
                a, b = m["burn"](r, rule["long"]), m["burn"](r, rule["short"])
                fire = a >= rule["rate"] and b >= rule["rate"]
                x = lw + k * cw
                if fire:
                    cv.paint_bg(x - 1, y, cw - 1, 2, pal.tint[rule["level"]])
                    x = mark(cv, x, y, rule["level"], pal) + 1
                cv.text(x, y, f"{a:.1f}×", pal.B if fire else pal.SUB)
                cv.text(lw + k * cw, y + 1, f"{b:.1f}× short", pal.FAINT)
            y += 2
        y += 1
        y += wrapped(cv, 0, y, w, "Rules from the Google SRE Workbook, table 5-8 (for a 99.9% target). The long "
                                  "window says it matters; the short one says it is still happening.", pal.FAINT)
        return crop(cv, y)

    return Card("matrix", "Burn-rate alert rules", body, form="Alert matrix",
                question="How fast each region spends its error budget (1× = exactly on budget), per rule. Both "
                         "windows must cross.")


def xmr_card(ui):
    pal = ui.pal
    vals = M.daily_failures(ui.now_s)
    base = M.xmr(vals[:-1])
    n = len(vals)
    mrs = [None] + [abs(v - vals[i]) for i, v in enumerate(vals[1:])]
    beyond = [v > base["unpl"] or v < base["lnpl"] for v in vals]
    run = [False] * n
    for i in range(n - 7):
        side = (vals[i] > base["mean"]) - (vals[i] < base["mean"])
        if side and all(((v > base["mean"]) - (v < base["mean"])) == side for v in vals[i: i + 8]):
            for k in range(i, i + 8):
                run[k] = True

    def body(w):
        H, H2 = 10, 4
        gw, rw = 5, 15
        pw = max(10, w - gw - rw)
        cv = scratch(w, 40)
        lo, hi, ticks = fmt.nice_ticks(0, max(vals + [base["unpl"]]) * 1.08, 4)
        p = Plot(pw, H, 0, n - 1, lo, hi)
        grid_rows(cv, gw, 0, pw, sorted({p.row_of(t) for t in ticks}), pal)
        for t in ticks:
            lab = f"{t:g}"
            cv.text(gw - 1 - len(lab), p.row_of(t), lab, pal.FAINT)
        p.hline(base["mean"], pal.sub, (1, 0))
        p.hline(base["unpl"], pal.sub, (2, 2))
        p.hline(base["lnpl"], pal.sub, (2, 2))
        p.line(range(n), vals, pal.context)
        p.flush(cv, gw, 0)
        for i, v in enumerate(vals):
            color = pal.status["critical"] if beyond[i] else pal.status["warning"] if run[i] else pal.sub
            cv.cell(gw + p.col_of(i), p.row_of(v), "●", style(color, None, True))
        labels = [("upper " + f"{base['unpl']:.1f}", base["unpl"]), ("average " + f"{base['mean']:.1f}", base["mean"]),
                  ("lower " + f"{base['lnpl']:.1f}", base["lnpl"])]
        rows = place_labels([p.row_of(v) for _, v in labels], 0, H - 1)
        for (text, _), r in zip(labels, rows):
            cv.text(gw + pw + 1, r, text, pal.SUB)
        y = H
        idx = [0, 7, 14, 21, n - 1]
        for i in idx:
            d = fmt.local(ui.now - (n - 1 - i) * M.DAY)
            lab = "today" if i == n - 1 else fmt.date(d)
            c = gw + p.col_of(i)
            cv.text(clamp(c - len(lab) // 2, gw, gw + pw - len(lab)), y, lab, pal.FAINT)
        y += 1
        x = legend_swatch(cv, 0, y, pal.status["critical"], f"today {vals[-1]}: a signal (outside the limits)", pal, "dot")
        if x + 34 > w:
            y += 1
            x = 0
        legend_swatch(cv, x, y, pal.status["warning"], "8 days above average: a shift", pal, "dot")
        y += 2
        cv.text(0, y, "Day-to-day change (moving range)", pal.SUB)
        y += 1
        mlo, mhi, mticks = fmt.nice_ticks(0, max([base["url"]] + [v for v in mrs if v is not None]) * 1.1, 2)
        q = Plot(pw, H2, 0, n - 1, mlo, mhi)
        for t in mticks:
            lab = f"{t:g}"
            cv.text(gw - 1 - len(lab), y + q.row_of(t), lab, pal.FAINT)
        q.hline(base["url"], pal.sub, (2, 2))
        q.line(range(1, n), mrs[1:], pal.context)
        q.flush(cv, gw, y)
        for i, v in enumerate(mrs):
            if v is not None:
                color = pal.status["critical"] if v > base["url"] else pal.sub
                cv.cell(gw + q.col_of(i), y + q.row_of(v), "●", style(color, None, True))
        cv.text(gw + pw + 1, y + q.row_of(base["url"]), f"upper {base['url']:.1f}", pal.SUB)
        y += H2
        y += wrapped(cv, 0, y, w, f"Limits from the previous 29 days: average ± 2.66 × average moving range "
                                  f"({base['mr_bar']:.2f}).", pal.FAINT)
        return crop(cv, y)

    return Card("xmr", "Failed checkouts per 10,000, daily", body, form="Process behavior chart",
                question="Is today a real change or everyday noise? Points inside the limits are noise; don't react "
                         "to them.")


SEVERITY = {"ok": 0, "maintenance": 1, "degraded": 2, "down": 3}


def timeline(ui):
    pal = ui.pal
    D, now = ui.D, ui.now
    mins = 1440
    start = now - mins

    def body(w):
        lw = 26
        pw = max(10, w - lw)
        cv = Canvas(w, len(M.DEPENDENCIES) + 3)
        for k, dep in enumerate(M.DEPENDENCIES):
            y = k
            x = cv.text(0, y, dep["label"], pal.SUB, maxw=lw - 1)
            if not dep["critical"]:
                cv.text(x + 1, y, "· optional", pal.FAINT, maxw=lw - x - 2)
            runs = D.dep_runs(now, dep, "24h")
            for c in range(pw):
                t0 = start + c / pw * mins
                t1 = start + (c + 1) / pw * mins
                worst = "ok"
                for r in runs:
                    if r["to"] > t0 and r["from"] < t1 and SEVERITY[r["state"]] > SEVERITY[worst]:
                        worst = r["state"]
                # A three-quarter block leaves a gap above each row, so the rows read as separate strips.
                if worst == "ok":
                    cv.cell(lw + c, y, "▆", style(pal.ok_cell))
                elif worst == "maintenance":
                    cv.cell(lw + c, y, "╱", style(pal.sub))
                else:
                    cv.cell(lw + c, y, "▆", style(pal.status["warning" if worst == "degraded" else "critical"]))
        y = len(M.DEPENDENCIES)
        x_axis(cv, lw, y, pw, D.buckets(now, "24h"), "24h", pal)
        y += 1
        x = legend_swatch(cv, 0, y, pal.ok_cell, "OK", pal, "▆")
        x = legend_swatch(cv, x, y, pal.status["warning"], "▲ Degraded", pal, "▆")
        x = legend_swatch(cv, x, y, pal.status["critical"], "◆ Down", pal, "▆")
        legend_swatch(cv, x, y, pal.sub, "Planned maintenance", pal, "╱")
        return crop(cv, y + 1)

    return Card("timeline", "Dependencies, last 24 hours", body, form="State timeline",
                question="When each service we call was degraded or down, on one clock. Gray means fine.")


def waffle(ui):
    pal = ui.pal
    deps = M.last_deploys()
    colors = {"ok": pal.ok_cell, "rolled": pal.status["warning"], "incident": pal.status["critical"]}

    def count(k):
        return sum(1 for d in deps if d == k)
    rate = (count("rolled") + count("incident")) / len(deps) * 100

    def body(w):
        cv = Canvas(w, 16)
        x = cv.text(0, 0, f"{rate:.0f}%", pal.B)
        cv.text(x + 1, 0, "change failure rate", pal.SUB)
        for r in range(10):
            for k in range(10):
                d = deps[r * 10 + k]
                cv.text(k * 2, 2 + r, "■", style(colors[d]))
        y = 13
        legend_swatch(cv, 0, y, colors["ok"], f"{count('ok')} fine", pal)
        legend_swatch(cv, 0, y + 1, colors["rolled"], f"▲ {count('rolled')} rolled back before customers noticed", pal)
        legend_swatch(cv, 0, y + 2, colors["incident"], f"◆ {count('incident')} caused an incident (the last is today's)",
                      pal)
        return cv

    return Card("waffle", "The last 100 deploys", body, form="Waffle chart",
                question="One square per deploy, oldest top left. Countable, unlike a pie.")


def calendar_card(ui):
    pal = ui.pal
    days = M.deploy_calendar(ui.now_s)
    top = max(d["n"] or 0 for d in days)
    seq = pal.seq
    total = sum(d["n"] or 0 for d in days)
    failed = sum(1 for d in days if d["failed"])

    def shade(n):
        if n is None:
            return None
        if n == 0:
            return pal.track
        return seq[clamp(round(2 + n / top * 9), 0, len(seq) - 1)]

    def body(w):
        cv = Canvas(w, 10)
        lw = 4
        for r, label in enumerate(["Mon", "", "Wed", "", "Fri", "", "Sun"]):
            cv.text(0, r, label, pal.FAINT)
        for wk in range(12):
            for r in range(7):
                d = days[wk * 7 + r]
                x = lw + wk * 3
                color = shade(d["n"])
                if color is None:
                    continue
                cv.cell(x, r, "■", style(color))
                if d["failed"]:
                    cv.cell(x + 1, r, "•", style(pal.status["critical"], None, True))
                if d["today"]:
                    cv.cell(x + 1, r, "◂", style(None, None, True))
            if wk % 4 == 0:
                cv.text(lw + wk * 3, 7, fmt.date(days[wk * 7]["date"]), pal.FAINT)
        lx = lw + 12 * 3 + 2
        if lx + 18 <= w:
            cv.text(lx, 0, "fewer", pal.SUB)
            for i, n in enumerate((0, 2, 4, 6, 8)):
                cv.text(lx, 1 + i, "■", style(shade(n)))
            cv.text(lx, 6, "more", pal.SUB)
        y = 8
        x = legend_swatch(cv, 0, y, pal.status["critical"], "a deploy caused an incident", pal, "•")
        legend_swatch(cv, x, y, pal.text, "today", pal, "◂")
        return crop(cv, y + 1)

    return Card("calendar", "Deploys per day, last 12 weeks", body, form="Calendar heatmap",
                question=f"{total} deploys; weekday rhythm, quiet weekends. Red dot = a deploy that caused an incident "
                         f"({failed} {'day' if failed == 1 else 'days'}).")


def restore(ui):
    pal = ui.pal
    v = sorted(M.RESTORE_MINUTES)
    median = (v[5] + v[6]) / 2
    top = 140

    def body(w):
        cv = Canvas(w, 8)
        base = 5

        def X(x):
            return clamp(round(x / top * (w - 1)), 0, w - 1)
        lanes = {}
        for x in v:
            c = X(x)
            lane = 0
            while (c, lane) in lanes or (c - 1, lane) in lanes or (c + 1, lane) in lanes:
                lane += 1
            lanes[(c, lane)] = x
            cv.cell(c, base - lane, "●", style(None if x > 90 else pal.sub, None, True))
        vrule(cv, X(median), 1, base, pal.sub)
        cv.text(X(median) + 1, 0, f"median {median:g} min", pal.SUB)
        cv.text(X(128) - 8, base - 1, "128 min", pal.B)
        cv.fill(0, base + 1, w, 1, "─", style(pal.border))
        for t in (0, 30, 60, 90, 120):
            lab = str(t)
            cv.text(clamp(X(t) - len(lab) // 2, 0, w - len(lab)), base + 2, lab, pal.FAINT)
        cv.text(w - 7, base + 2, "minutes", pal.FAINT)
        return crop(cv, base + 3)

    return Card("restore", "Time to restore, last 12 incidents", body, form="Dot plot",
                question="Every incident on one line: most are fixed within half an hour; one took two hours.")


# ---------------------------------------------------------------- Chart guide

PRINCIPLES = [
    ("One screen answers “is anything wrong?”", "The Overview's first screen says it; diagnosis is one key deeper.",
     "Few, Dashboard Confusion (2004)"),
    ("No number without a comparison", "Every value shows last week, its target or its normal range.",
     "Few, Common Pitfalls in Dashboard Design (2006)"),
    ("Color only for what is abnormal", "Normal is gray. Color is saved for problems, so a problem stands out at a "
                                        "glance.", "Hollifield, High Performance HMI (ISA, 2012); Few (2007)"),
    ("Two alert levels, never color alone", "Page (◆ red) and Watch (▲ amber): shape, color and a word, so "
                                            "color-blind readers get it too.",
     "Few, Real-Time Situation Awareness (2007); Hollifield"),
    ("The four golden signals", "Latency, traffic, errors, saturation, in that order on every service.",
     "Google SRE book, ch. 6; Wilkie, The RED Method (2017)"),
    ("Alert on budget burn, two windows", "Page when the error budget burns 14.4× too fast over 1 h and 5 min.",
     "Google SRE Workbook, Alerting on SLOs"),
    ("Mark every deploy", "Dashed markers on the time charts, labelled with what shipped.",
     "Etsy, Tracking Every Release (2010)"),
    ("Overview first, then detail", "Overview → Latency / Capacity / Reliability → a table row → one trace.",
     "Shneiderman, The Eyes Have It (1996)"),
    ("Let people stop the motion", "p pauses the numbers while you look; a acknowledges and stops the blinking.",
     "Few, Real-Time Situation Awareness (2007)"),
    ("Every chart has a table", "v (or the table label on a card) shows the numbers behind a time chart, and ←/→ "
                                "reads any point, so nothing depends on a mouse.", "Common accessibility practice"),
]

HOW = [
    "One Python program using only the standard library: it runs in any terminal pane (Herdr, tmux, a plain "
    "terminal) with nothing to install.",
    "Lines and dots are braille characters, 2 × 4 dots per cell; bars use the eighth blocks ▁▂▃▄▅▆▇█; bands, "
    "heatmaps and ranges are cell background colors. Colors are 24-bit when the terminal says it supports them "
    "(COLORTERM=truecolor), else the 256-color palette.",
    "The screen is redrawn only where it changed, so the live view costs little. The mouse works where the terminal "
    "passes it through; every action also has a key.",
    "Real data would come from a command, an API or a file read on a timer in place of model.py's made-up model. "
    "The desktop version of the same board is a Herdr mod in ../mods/dash-demo.",
]

PAGE_NAME = dict(PAGES)


def guide_page(ui, W):
    pal = ui.pal

    def principles(w):
        cv = scratch(w, 120)
        y = 0
        aw = min(40, w // 3)
        for a, b, src in PRINCIPLES:
            cv.fill(0, y, w, 1, "─", style(pal.grid))
            y += 1
            cv.text(0, y, a, pal.B, maxw=aw - 1)
            used = wrapped(cv, aw, y, w - aw, b, pal.SUB)
            used += wrapped(cv, aw, y + used, w - aw, src, pal.FAINT)
            y += max(1, used)
        return crop(cv, y)

    def forms(w):
        cv = scratch(w, 200)
        y = 0
        fw = 26
        bw = 15
        for g in GUIDE:
            cv.fill(0, y, w, 1, "─", style(pal.grid))
            y += 1
            cv.mark(f"form:{g['form']}", y)
            cv.text(0, y, g["form"], pal.B, maxw=fw - 1)
            go = f"See it: {PAGE_NAME[g['page']]}"
            cv.text(w - len(go), y, go, style(pal.sub, None, False, True))
            cv.hit(w - len(go), y, len(go), 1, ("page", g["page"]))
            used = wrapped(cv, fw, y, w - fw - bw - 1, g["use"], pal.T)
            used += wrapped(cv, fw, y + used, w - fw - bw - 1, g["source"], pal.FAINT)
            y += max(1, used)
        return crop(cv, y)

    def how(w):
        cv = scratch(w, 40)
        y = 0
        for para in HOW:
            y += wrapped(cv, 0, y, w, para, pal.SUB) + 1
        return crop(cv, y - 1)

    def sources(w):
        cv = scratch(w, 60)
        y = 0
        for s in SOURCES:
            y += wrapped(cv, 0, y, w, s, pal.SUB)
        return crop(cv, y)

    cards = [
        Card("principles", "What makes this board useful", principles,
             question="The rules it follows, and where they come from."),
        Card("forms", f"{len(GUIDE)} ways this board shows data", forms,
             question="Each chart form, when to use it, and where it is on the board. Every card names its form in "
                      "its top-right corner (c hides the names)."),
        Card("how", "How the terminal version is built", how, question="For anyone making their own dashboard."),
        Card("sources", "Sources", sources, question="Read on 11 Dec 2026 while building the desktop demo."),
    ]
    return stack(W, grid(ui, W, [(3, c) for c in cards], cols=1))


# ---------------------------------------------------------------- monitor


def monitor(ui, W, H):
    """The small always-on view for a narrow pane: the live alert, the four golden signals, budget, likely cause."""
    pal = ui.pal
    m = ui.model()
    cv = Canvas(W, H)
    x = cv.text(1, 0, "checkout-api", pal.B)
    x = cv.text(x + 2, 0, "SAMPLE", style(pal.status["warning"], None, True))
    t = ("Paused " if ui.paused else "") + fmt.clock(ui.now_s)
    if x + 2 + len(t) < W:
        cv.text(W - 1 - len(t), 0, t, pal.FAINT)
    if H < 10 or ui.compact:
        y = 1
        x = 1
        page = m["page"]
        if page:
            x = chip(cv, x, y, "critical", pal, pulse=not ui.acked) + 1
        for k in m["kpis"]:
            seg = f"{k['short']} {k['fmt'](k['now'])}"
            need = len(seg) + (2 if k["level"] else 0) + 3
            if x + need > W:
                y += 1
                x = 1
                if y >= H - 1:
                    break
            if k["level"]:
                x = mark(cv, x, y, k["level"], pal) + 1
            x = cv.text(x, y, k["short"], pal.SUB)
            x = cv.text(x + 1, y, k["fmt"](k["now"]), pal.B if k["level"] else pal.T) + 3
        cv.text(1, H - 1, "c full view · a acknowledge · q quit", pal.FAINT, maxw=W - 2)
        return cv
    y = 2
    page = m["page"]
    if page:
        top = y
        chip(cv, 1, y, "critical", pal, pulse=not ui.acked)
        y += wrapped(cv, 10, y, W - 11, page["title"], pal.B)
        y += wrapped(cv, 10, y, W - 11, page["since"], pal.SUB)
        if not ui.acked:
            cv.text(10, y, "Acknowledge (a)", style(None, None, True, True))
            cv.hit(10, y, 15, 1, ("ack",))
            y += 1
        cv.paint_bg(0, top, W, y - top, pal.tint["critical"])
        chip(cv, 1, top, "critical", pal)  # again, over the tint
    else:
        cv.text(1, y, "✓ Nothing needs you. All signals inside their normal range.", pal.SUB, maxw=W - 2)
        y += 1
    y += 1
    lw, rw = 14, 9
    sw = max(6, W - lw - rw - 4)
    for k in m["kpis"]:
        if y + 2 > H - 4:
            break
        if k["level"]:
            cv.paint_bg(0, y, W, 2, pal.tint[k["level"]])
            mark(cv, 1, y, k["level"], pal)
        cv.text(3, y, k["label"], pal.SUB, maxw=lw - 2)
        cv.text(3, y + 1, k["fmt"](k["now"]), pal.B if k["level"] else pal.T)
        sparkline(cv, lw + 2, y, sw, 2, k["series"], pal, band=k["band"], emphasis=bool(k["level"]))
        cv.text(W - 1 - len(k["delta_text"]), y, k["delta_text"], pal.T if k["delta_bad"] else pal.SUB)
        cv.text(W - 11, y + 1, "vs last wk", pal.FAINT)
        y += 3
    b = m["budget"]
    left = b["remaining"][-1]
    even = 100 - b["today"] / b["days_in_month"] * 100
    if y + 2 <= H - 1:
        cv.text(1, y, "Error budget left this month", pal.SUB)
        s = f"{round(left)}%"
        cv.text(W - 1 - len(s), y, s, pal.B)
        bullet(cv, 1, y + 1, W - 2, left, 100, [25, 50, 100], even, pal,
               status="warning" if left < even else None, better="high")
        y += 3
    if m["cause"] and y < H - 2:
        x = cv.text(1, y, "Likely cause:", pal.SUB)
        y += wrapped(cv, x + 1, y, W - x - 2, m["cause"], pal.T)
        y += 1
    if y < H - 1:
        cv.text(1, y, "Last 24 hours, all regions · band = normal for this time of week", pal.FAINT, maxw=W - 2)
    cv.text(1, H - 1, "c compact · a acknowledge · b board · q quit", pal.FAINT, maxw=W - 2)
    return cv


RENDER = {"overview": overview, "latency": latency, "capacity": capacity, "reliability": reliability,
          "guide": guide_page}
