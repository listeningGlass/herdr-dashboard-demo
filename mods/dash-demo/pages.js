// The board's pages. Overview is Level 1 (is anything wrong, and where?); Latency, Capacity and Reliability are the
// drill-downs; Chart guide explains every form used. Filters (time range, region) scope everything below them.

import { div, Background } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import * as D from "./data.js";
import { kids, txt, anchor, polyline, bandPath, areaPath, hline, vline, rectPath, dot, xOf, yOf, niceTicks, yAxis, gridLines, clamp, tint, fmtMs, fmtNum, fmtPct,
  sparkline, bullet, meter, divergingBar, segmentedBar, statusChip, statusMark, STATUS_ICON, STATUS_WORD, timeLabel, xAxis, fmtDate } from "./charts.js";
import { card, grid, btn, segmented, timeChart, tableToggle, formChip } from "./ui.js";
import { GUIDE, SOURCES } from "./guide.js";

const DAYMS = 86400000;
const hm = (m) => { const d = new Date(m * 60000); return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
const ago = (mins) => (mins < 60 ? `${mins} min` : `${Math.floor(mins / 60)} h ${mins % 60} min`);
const mono = (el) => el.font_family("Geist Mono");

// ---------------------------------------------------------------- the model every view reads

export function model(ui) {
  const { S, now, nowMs, s } = ui;
  const monitor = ui.view.view === "monitor";
  const region = monitor ? "all" : s.region;
  const range = monitor ? "24h" : s.range;
    const burn = (r, mins) => D.burnRate(S, now, r, mins);
  const kpi = (metric, label, short, fmt, up) => {
    const series = D.sparkSeries(S, now, metric, region, range);
    const band = D.normalBand(S, now, metric, region, range);
    const nowV = D.liveValue(S, metric, region, nowMs);
    const lastWeek = D.metricAt(S, metric, region, now - 7 * D.DAY);
    const delta = ((nowV - lastWeek) / lastWeek) * 100;
    const lo = band.lo[band.lo.length - 1], hi = band.hi[band.hi.length - 1];
    return { metric, label, short, fmt, series, band, now: nowV, lastWeek, delta, lo, hi,
      deltaText: delta >= 200 ? `▲ ${(nowV / lastWeek).toFixed(nowV / lastWeek < 10 ? 1 : 0)}×` : `${delta >= 0 ? "▲" : "▼"} ${Math.abs(delta).toFixed(Math.abs(delta) < 10 ? 1 : 0)}%`,
      deltaBad: up === "bad" ? delta > 15 : up === "good" ? delta < -15 : Math.abs(delta) > 25 };
  };
  const p99 = kpi("p99", "p99 latency", "p99", fmtMs, "bad");
  const rps = kpi("rps", "Traffic", "req/s", (v) => `${fmtNum(v)}/s`, "neutral");
  const err = kpi("err", "Errors", "errors", (v) => fmtPct(v, 2), "bad");
  const pool = kpi("pool", "DB pool used", "pool", (v) => fmtPct(v, 0), "bad");

  const regions = region === "all" ? D.REGIONS : [region];
  const paging = (r) => (burn(r, 60) >= 14.4 && burn(r, 5) >= 14.4) || (burn(r, 360) >= 6 && burn(r, 30) >= 6);
  p99.level = p99.now > D.SLO.latencyP99 ? "warning" : null;
  err.level = regions.some(paging) && region !== "all" ? "critical" : burn(region, 60) >= 3 ? "warning" : null;
  rps.level = rps.now > rps.hi * 1.25 || rps.now < rps.lo * 0.75 ? "warning" : null;
  pool.level = pool.now >= 80 ? "warning" : null;

  // Alerts are global (not filtered): the attention list sits above the filters.
  const alerts = [];
  for (const r of D.REGIONS) {
    if (!paging(r)) continue;
    const onset = D.once(S, `onset|${r}|${now}`, () => { let o = now; while (o > now - 720 && D.errPct(S, r, o - 1) > 0.4) o--; return o; });
    const b1 = burn(r, 60), b5 = burn(r, 5);
    const dep = S.deploys.find((d) => d.m <= onset + 2 && onset - d.m < 30 && (d.region === r || d.region === "all"));
    alerts.push({ level: "critical", key: `page-${r}`, region: r,
      title: `${r} is burning its error budget ${b1.toFixed(1)}× too fast`,
      detail: `1 h burn ${b1.toFixed(1)}×, 5 min burn ${b5.toFixed(1)}× (pages at 14.4× on both). At this rate the month's budget lasts ${Math.max(1, Math.round(720 / b1))} hours.`,
      since: `Since ${hm(onset)} (${ago(now - onset)})${dep ? `, ${onset - dep.m} min after ${dep.version} shipped to ${dep.region}` : ""}`,
      age: ago(now - onset), go: { page: "latency", region: r } });
  }
  for (const r of D.REGIONS) {
    const p = D.poolPct(S, r, now);
    if (p >= 80) alerts.push({ level: "warning", key: `pool-${r}`, title: `${r} database connection pool at ${Math.round(p)}%`, detail: "Warning at 80%; requests queue at 100%. Rising since the last deploy.", since: "", age: "", go: { page: "capacity", region: r } });
  }
  for (const q of D.QUOTAS) if (q.used >= 90) alerts.push({ level: "warning", key: `quota-${q.name}`, title: `${q.name} at ${q.used}% of its hourly quota`, detail: `Limit ${q.limit}. Lookups fail open above it.`, since: "", age: "", go: { page: "capacity" } });
  const db = D.depRuns(S, now, D.DEPENDENCIES[1], "1h");
  if (db.length && db[db.length - 1].state === "degraded") alerts.push({ level: "warning", key: "dep-db", title: "inventory-db slower than normal", detail: "Query time up since the deploy; the slow trace shows 23 queries per checkout.", since: "", age: "", go: { page: "latency", region: "eu-west" } });
  const resolved = [];
  if (now >= S.gateway[1]) resolved.push({ title: `card-gateway degraded for ${S.gateway[1] - S.gateway[0]} min (down for ${S.gatewayDown[1] - S.gatewayDown[0]})`, when: `${hm(S.gateway[0])}–${hm(S.gateway[1])}, ${ago(now - S.gateway[1])} ago` });
  if (now >= S.email[1]) resolved.push({ title: "email-relay down for 12 min (not on the checkout path)", when: `${hm(S.email[0])}–${hm(S.email[1])}` });

  const page = alerts.find((a) => a.level === "critical");
  const bad = S.deploys.find((d) => d.bad && d.m <= now);
  const cause = page && bad ? `${bad.version} → ${bad.region} at ${hm(bad.m)} (${ago(now - bad.m)} ago)` : null;
  return { region, range, kpis: [p99, rps, err, pool], alerts, resolved, budget: D.budgetMonth(nowMs), cause, paging, burn };
}

// ---------------------------------------------------------------- shared pieces

function filters(ui, note) {
  const { c, s } = ui;
  const pick = (key) => (v, cx) => { s[key] = v; s.hover = {}; cx.notify(); };
  return h_flex().gap(14).items_center().flex_wrap()
    .child(h_flex().gap(6).items_center().child(txt("Time range", c.sub, 12)).child(segmented("range", [["1h", "1 h"], ["6h", "6 h"], ["24h", "24 h"], ["7d", "7 d"]], s.range, pick("range"), c)))
    .child(h_flex().gap(6).items_center().child(txt("Region", c.sub, 12)).child(segmented("region", [["all", "All"], ...D.REGIONS.map((r) => [r, r])], s.region, pick("region"), c)))
    .child(txt(note ?? "These filters apply to everything below them.", c.faint, 11.5));
}

function sectionTitle(text, c) { return txt(text, c.sub, 11.5).font_semibold(); }

function legendItem(color, label, c, { line = false, icon } = {}) {
  return h_flex().gap(5).items_center()
    .child(icon ? txt(icon, color, 10) : line ? div().w(12).h(2).bg(color) : div().size(9).rounded(2).bg(color))
    .child(txt(label, c.sub, 11));
}

// ---------------------------------------------------------------- Overview

export function overview(ui) {
  const { c, s, S, now, cols } = ui;
  const m = model(ui);
  return v_flex().gap(12)
    .child(grid(cols, [
      { span: cols >= 3 ? 2 : cols, el: attention(ui, m) },
      { span: 1, el: hero(ui, m) },
    ]))
    .child(filters(ui))
    .child(kpiRow(ui, m))
    .child(grid(cols, [
      { span: cols >= 3 ? 2 : cols, el: mainChart(ui, m) },
      { span: 1, el: burnDown(ui, m) },
    ]))
    .child(endpointTable(ui, m));
}

function attention(ui, m) {
  const { c, s } = ui;
  const go = (g) => (e, cx) => { Object.assign(s, { page: g.page, hover: {} }, g.region ? { region: g.region } : {}); cx.notify(); };
  const narrow = ui.width < 900;
  const rows = m.alerts.map((a) => {
    const chip = div().w(70).flex_none().child(statusChip(a.level, c).when(a.level === "critical" && !ui.acked, (el) => el.loop("opacity", { from: 0.45, to: 1, period: 1400 })));
    const text = v_flex().flex_1().min_w(0).gap(2)
      .child(txt(a.title, c.text, 13).font_semibold())
      .child(txt(a.detail, c.sub, 11.5))
      .when(a.since, (el) => el.child(txt(a.since, c.sub, 11.5)));
    const actions = h_flex().gap(6).flex_none()
      .when(a.level === "critical" && !ui.acked, (el) => el.child(btn(`ack-${a.key}`, "Acknowledge", (e, cx) => ui.view.ack(), c, { tip: "Stop the pulsing; the alert stays until it clears" })))
      .child(btn(`go-${a.key}`, `Show ${a.go.page}`, go(a.go), c));
    const box = narrow ? v_flex().gap(8).child(h_flex().gap(10).items_start().child(chip).child(text)).child(h_flex().pl(80).child(actions))
      : h_flex().gap(12).items_start().child(chip).child(text).child(actions);
    return box.py(9).px(10).rounded(7).bg(tint(c.status[a.level], a.level === "critical" ? "1f" : "12"));
  });
  const quiet = m.alerts.length === 0
    ? h_flex().gap(8).py(6).child(txt("✓", c.sub, 13)).child(txt("Nothing needs you. Every signal is inside its normal range.", c.sub, 12.5))
    : null;
  const resolved = m.resolved.length
    ? v_flex().gap(4).pt(4).child(sectionTitle("Recently resolved", c)).children(m.resolved.map((r) => h_flex().gap(8).child(txt("✓", c.faint, 11)).child(txt(r.title, c.sub, 11.5)).child(txt(r.when, c.faint, 11.5))))
    : null;
  return card(ui, { id: "attention", title: "Needs attention", question: "What needs a person now, worst first. Not filtered: it sits above the filters.", form: "Alert list",
    body: v_flex().gap(6).children(kids([rows, quiet, resolved])) });
}

function hero(ui, m) {
  const { c } = ui;
  const b = m.budget;
  const left = b.remaining[b.remaining.length - 1];
  const even = 100 - (b.today / b.daysInMonth) * 100;
  const runs = b.runsOut;
  const sameMonth = runs.getMonth() === new Date(ui.nowMs).getMonth();
  return card(ui, { id: "hero", title: "Error budget left", question: `${b.monthName}: ${D.SLO.availability}% of checkouts must succeed`, form: "Hero figure",
    body: v_flex().gap(8)
      .child(h_flex().items_end().gap(10)
        .child(txt(`${Math.round(left)}%`, left < even ? c.text : c.text, 52).font_semibold().line_height(1))
        .when(left < even, (el) => el.child(v_flex().pb(6).child(statusMark("warning", c, 12)))))
      .child(txt(`An even pace would leave ${Math.round(even)}% today (day ${b.today} of ${b.daysInMonth}).`, c.sub, 12))
      .child(txt(sameMonth ? `At the last 3 days' pace it runs out on ${fmtDate(runs, { weekday: true })}.` : "At the last 3 days' pace it lasts the month.", left < even ? c.text : c.sub, 12))
      .child(div().pt(4).child(bullet(left, { max: 100, ranges: [25, 50, 100], target: even, c, h: 18, status: left < even ? "warning" : null, better: "high" })))
      .child(h_flex().gap(12).child(legendItem(c.text, "left now", c, { line: true })).child(legendItem(c.text, "tick = even pace", c, { icon: "|" })))
      .child(dailyUse(ui, b)) });
}

/** Budget used each day so far, as columns on one baseline; days over twice the even pace are marked. */
function dailyUse(ui, b) {
  const { c, s } = ui;
  const pace = 100 / b.daysInMonth;
  const max = Math.max(pace * 2.5, ...b.used) * 1.1;
  const H = 74;
  return v_flex().gap(4).pt(10)
    .child(h_flex().gap(6).items_center().child(txt("Budget used each day", c.sub, 11.5)).when(s.names, (el) => el.child(formChip("Column chart", c))))
    .child(div().relative().h(H).w_full().children(kids([
      h_flex().absolute().left(0).top(0).size_full().gap(3).items_end().children(b.used.map((u, i) => {
        const high = u > pace * 2;
        const today = i === b.used.length - 1;
        return div().id(`day-${i}`).flex_1().max_w(22).h(`${(u / max) * 100}%`).rounded_t(3).bg(high ? c.status.warning : c.context)
          .tooltip(`Day ${i + 1}${today ? " (today, so far)" : ""}: ${u.toFixed(1)}% of the month's budget${high ? ", more than twice the even pace" : ""}`);
      })),
      hline(yOf(pace, 0, max), c.sub, 1.5, [6, 4]),
      anchor(100, yOf(pace, 0, max), txt(`even pace ${pace.toFixed(1)}%/day`, c.sub, 10.5), { align: "right", dy: -15, w: 160 }),
    ])))
    .child(h_flex().justify_between().child(txt("day 1", c.faint, 10.5)).child(txt(`today (day ${b.today})`, c.faint, 10.5)));
}

function kpiRow(ui, m) {
  const { c, s, cols } = ui;
  const tiles = m.kpis.map((k) => v_flex().id(`kpi-${k.metric}`).flex_1().min_w(0).flex_basis(0).rounded(10).bg(c.card).border_1()
    .border_color(k.level ? c.status[k.level] : c.t.border).p(14).gap(6)
    .child(h_flex().justify_between().items_center()
      .child(txt(k.label, c.sub, 12))
      .child(h_flex().gap(6).items_center().children(kids([k.level && statusChip(k.level, c), s.names && k.metric === "p99" && formChip("Stat tile", c)]))))
    .child(h_flex().items_end().gap(8)
      .child(txt(k.fmt(k.now), c.text, 26).font_semibold().line_height(1))
      .child(txt(`${k.deltaText} vs same time last week`, k.deltaBad ? c.text : c.sub, 11.5).pb(2)))
    .child(sparkline(k.series, c, { band: k.band, h: 34, emphasis: !!k.level }))
    .child(h_flex().justify_between()
      .child(txt(`Normal now: ${k.fmt(k.lo)} – ${k.fmt(k.hi)}`, c.faint, 11))
      .child(txt(D.RANGES[m.range].label, c.faint, 11))));
  if (ui.width < 880) return v_flex().gap(12).child(h_flex().gap(12).children(tiles.slice(0, 2))).child(h_flex().gap(12).children(tiles.slice(2)));
  return v_flex().gap(4).child(h_flex().gap(12).children(tiles))
    .when(s.names, (el) => el.child(h_flex().gap(6).child(txt("Each tile: value, change vs last week, sparkline; the shaded band is the normal range for this time of week (min–max of the last four weeks).", c.faint, 11)).child(formChip("Sparkline", c))));
}

function markersFor(ui, times) {
  const { S } = ui;
  const step = times.length > 1 ? times[1] - times[0] : 1;
  return S.deploys.filter((d) => d.m >= times[0] && d.m <= times[times.length - 1] + step)
    .map((d) => ({ i: clamp(Math.round((d.m - times[0]) / step), 0, times.length - 1), label: `${d.version} → ${d.region}`, bad: d.bad,
      tip: `${d.version} shipped to ${d.region === "all" ? "all regions" : d.region} at ${hm(d.m)}${d.bad ? ". Errors rose 6 minutes later." : ". No change in the signals."}` }));
}

function mainChart(ui, m) {
  const { c, s, S, now } = ui;
  const times = D.buckets(now, m.range);
  const all = m.region === "all";
  const series = all
    ? D.REGIONS.map((r) => ({ name: r, color: c.region[r], values: D.series(S, now, "p99", r, m.range), width: r === "eu-west" ? 2.5 : 2 }))
    : [["p99", "p99"], ["p95", "p95"], ["p50", "p50"]].map(([k, name]) => ({ name, color: c.pct[k], values: D.series(S, now, k, m.region, m.range) }));
  return card(ui, { id: "main", span: 2, title: all ? "p99 latency by region" : `Latency percentiles, ${m.region}`,
    question: all ? "Which region is slow, and did it start with a deploy? Hover to read every region at once." : "Did the typical request slow down, or only the slowest ones?",
    form: all ? "Line chart" : "Percentile bands", actions: [tableToggle(ui, "main")],
    body: timeChart(ui, { id: "main", times, series, range: m.range, fmt: fmtMs, tick: (v) => (v === 0 ? "0" : `${v / 1000}s`), h: 220,
      refs: [{ v: D.SLO.latencyP99, label: `Target: p99 under ${D.SLO.latencyP99} ms` }], markers: markersFor(ui, times),
      band: all ? null : { lo: series[2].values, hi: series[0].values } }) });
}

function burnDown(ui, m) {
  const { c } = ui;
  const b = m.budget;
  const N = b.daysInMonth;
  const xs = [0, ...b.remaining.map((_, i) => i + 1)].map((d) => (d / N) * 100);
  const ys = [100, ...b.remaining].map((v) => yOf(clamp(v, 0, 100), 0, 100));
  const left = b.remaining[b.remaining.length - 1];
  const endDay = Math.min(N, b.today + b.daysLeft);
  const worst = b.used.indexOf(Math.max(...b.used.slice(0, -1)));
  const h = 170;
  const plot = div().relative().flex_1().h_full().children(kids([
    gridLines([0, 25, 50, 75, 100], 0, 100, c),
    polyline([0, 100], [0, 100], c.sub, 1.5, [6, 4]),
    anchor(62, 58, txt("even pace", c.sub, 10.5), { align: "left" }),
    polyline([xs[xs.length - 1], (endDay / N) * 100], [yOf(left, 0, 100), yOf(Math.max(0, left - b.pace * (endDay - b.today)), 0, 100)], c.faint, 1.5, [2, 3]),
    polyline(xs, ys, c.text, 2),
    dot(xs[xs.length - 1], ys[ys.length - 1], c.text, c.card, 8),
    worst >= 0 && b.used[worst] > 8 && anchor(((worst + 1) / N) * 100, yOf(b.remaining[worst], 0, 100), txt(`incident −${b.used[worst].toFixed(0)}%`, c.sub, 10.5), { align: "left", dy: 9 }).ml(4),
    endDay < N && anchor((endDay / N) * 100, 100, txt(`out ~day ${Math.ceil(endDay)}`, c.text, 10.5), { align: "center", dy: -18 }),
  ]));
  return card(ui, { id: "burndown", title: "Error budget burn-down", question: "Are we spending this month's allowance faster than an even pace?", form: "Burn-down",
    body: v_flex().gap(4)
      .child(h_flex().h(h).child(yAxis([0, 25, 50, 75, 100], 0, 100, (v) => `${v}%`, c)).child(plot))
      .child(h_flex().child(div().w(38)).child(div().relative().flex_1().h(16).children([1, 8, 15, 22, N].map((d) => anchor((d / N) * 100, 0, txt(`${d}`, c.sub, 10.5), { dy: 2, w: 30 })))))
      .child(h_flex().gap(12).child(legendItem(c.text, "left", c, { line: true })).child(legendItem(c.sub, "even pace", c, { line: true })).child(legendItem(c.faint, "projection", c, { line: true }))) });
}

function endpointTable(ui, m) {
  const { c, s, S, now, nowMs } = ui;
  const rows = D.ENDPOINTS.map((ep) => {
    const cur = D.endpointAt(S, ep, m.region, now);
    const last = D.endpointAt(S, ep, m.region, now - 7 * D.DAY);
    const delta = ((cur.p99 - last.p99) / last.p99) * 100;
    const level = cur.err >= 1 ? "critical" : cur.p99 > ep.slo ? "warning" : null;
    return { ep, cur, delta, level, spark: D.endpointSeries(S, now, ep, m.region, m.range, "rps") };
  });
  const rank = { critical: 0, warning: 1 };
  const sorters = {
    status: (a, b) => (rank[a.level] ?? 2) - (rank[b.level] ?? 2) || b.cur.err - a.cur.err,
    rps: (a, b) => b.cur.rps - a.cur.rps, err: (a, b) => b.cur.err - a.cur.err,
    p99: (a, b) => b.cur.p99 / b.ep.slo - a.cur.p99 / a.ep.slo, delta: (a, b) => b.delta - a.delta, name: (a, b) => a.ep.path.localeCompare(b.ep.path),
  };
  rows.sort(sorters[s.sort] || sorters.status);
  const col = (el, w) => (w ? el.flex_grow(w / 100).flex_basis(0).min_w(w) : el.w(300).flex_none().min_w(0));
  const head = (key, label, w, right) => col(h_flex().id(`th-${key}`), w).cursor_pointer()
    .when(right, (el) => el.justify_end())
    .on_click((e, cx) => { s.sort = key; cx.notify(); })
    .child(txt(`${label}${s.sort === key ? " ↓" : ""}`, s.sort === key ? c.text : c.sub, 11.5).font_medium());
  const maxAbs = Math.max(20, ...rows.map((r) => Math.abs(r.delta)));
  const W = { rps: 170, err: 80, p99: 200, delta: 150, st: 76 };
  const table = v_flex().w_full()
    .child(h_flex().gap(12).px(8).py(6).border_b(1).border_color(c.t.border)
      .child(head("name", "Endpoint")).child(head("rps", "Requests/s", W.rps)).child(head("err", "Errors", W.err, true))
      .child(head("p99", "p99 vs its target", W.p99)).child(head("delta", "p99 vs last week", W.delta)).child(head("status", "Status", W.st)))
    .children(rows.map((r) => {
      const open = s.expanded === r.ep.id;
      const row = h_flex().id(`row-${r.ep.id}`).gap(12).px(8).py(7).items_center().cursor_pointer().rounded(6)
        .when(open, (el) => el.bg(c.t.selected)).hover((st) => st.bg(c.t.hover))
        .on_click((e, cx) => { s.expanded = open ? null : r.ep.id; cx.notify(); })
        .child(col(h_flex(), 0).gap(6).child(txt(open ? "▾" : "▸", c.faint, 10)).child(mono(txt(r.ep.path, c.text, 12)).truncate()))
        .child(col(h_flex(), W.rps).gap(8).items_center().child(div().flex_1().child(sparkline(r.spark, c, { h: 20 }))).child(mono(txt(fmtNum(r.cur.rps), c.sub, 11.5)).w(44).text_right()))
        .child(col(h_flex(), W.err).justify_end().child(mono(txt(fmtPct(r.cur.err, 2), r.cur.err >= 1 ? c.text : c.sub, 11.5))))
        .child(col(h_flex(), W.p99).gap(8).items_center()
          .child(div().flex_1().child(bullet(r.cur.p99, { max: Math.max(r.ep.slo * 1.6, r.cur.p99 * 1.05), ranges: [r.ep.slo, r.ep.slo * 1.3, Math.max(r.ep.slo * 1.6, r.cur.p99 * 1.05)], target: r.ep.slo, c, h: 14, status: r.level })))
          .child(mono(txt(fmtMs(r.cur.p99), r.cur.p99 > r.ep.slo ? c.text : c.sub, 11.5)).w(56).text_right()))
        .child(col(h_flex(), W.delta).gap(8).items_center()
          .child(div().flex_1().child(divergingBar(r.delta, maxAbs, c)))
          .child(mono(txt(`${r.delta > 0 ? "+" : ""}${r.delta.toFixed(0)}%`, Math.abs(r.delta) > 25 ? c.text : c.sub, 11.5)).w(44).text_right()))
        .child(col(h_flex(), W.st).child(r.level ? statusChip(r.level, c) : txt("OK", c.faint, 11.5)));
      return v_flex().child(row).when(open, (el) => el.child(endpointDetail(ui, m, r)));
    }));
  return card(ui, { id: "endpoints", span: 3, title: "Endpoints", question: "Which endpoints are hurting, sorted worst first. Click a column to sort, a row for detail.", form: "Table with inline charts",
    actions: [s.names && formChip("Bullet graph", c), s.names && formChip("Diverging bar", c)],
    body: v_flex().gap(6).child(table).child(h_flex().gap(14).pt(4)
      .child(legendItem(c.better, "faster than last week", c)).child(legendItem(c.worse, "slower than last week", c))
      .child(txt("Bullet: bar = p99 now, tick = its target, gray bands = OK / slow / bad.", c.faint, 11))) });
}

function endpointDetail(ui, m, r) {
  const { c, S, now } = ui;
  const times = D.buckets(now, m.range);
  const p99 = D.endpointSeries(S, now, r.ep, m.region, m.range, "p99");
  const showTrace = r.ep.id === "checkout" || r.ep.id === "reserve";
  return v_flex().gap(12).px(26).py(12).bg(c.t.selected).rounded_b(6)
    .child(timeChart(ui, { id: `ep-${r.ep.id}`, times, series: [{ name: "p99", color: r.level ? c.text : c.context, values: p99 }], range: m.range, fmt: fmtMs, h: 140, labelW: 90,
      refs: [{ v: r.ep.slo, label: `Target ${fmtMs(r.ep.slo)}` }], markers: markersFor(ui, times) }))
    .child(showTrace ? v_flex().gap(6).child(sectionTitle("Slowest recent request (sample trace)", c)).child(waterfall(ui)) : txt("No slow traces for this endpoint in this range.", c.sub, 12));
}

// ---------------------------------------------------------------- Latency

export function latency(ui) {
  const { c, s, S, now, cols } = ui;
  const m = model(ui);
  return v_flex().gap(12)
    .child(filters(ui))
    .child(grid(cols, [
      { span: cols >= 3 ? 2 : cols, el: heatmapCard(ui, m) },
      { span: 1, el: histogramCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: percentileCard(ui, m) },
      { span: 1, el: slopeCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: card(ui, { id: "trace", title: "Where one slow checkout spent its time", question: "A sample trace from eu-west: which step is slow?", form: "Trace waterfall", body: waterfall(ui) }) },
      { span: 1, el: classesCard(ui, m) },
    ]))
    .child(multiplesCard(ui, m));
}

function heatmapCard(ui, m) {
  const { c, s, S, now } = ui;
  let cols = D.heatmap(S, now, m.region, m.range);
  let times = D.buckets(now, m.range);
  if (cols.length > 96) { cols = cols.filter((_, i) => i % 2 === 0).map((col, k) => col.map((v, j) => v + (cols[2 * k + 1]?.[j] || 0))); times = times.filter((_, i) => i % 2 === 0); }
  const nb = D.HEAT_BINS.length - 1;
  const max = Math.max(...cols.flat());
  const shade = (v) => (v < max * 0.0015 ? c.card : c.seq[clamp(Math.round(Math.pow(v / max, 0.4) * (c.seq.length - 1)), 0, c.seq.length - 1)]);
  const rowH = 17, H = nb * (rowH + 1);
  const hv = s.hover.heat;
  const binLabel = (j) => { const a = D.HEAT_BINS[j], b = D.HEAT_BINS[j + 1]; const f = (v) => (v >= 1000 ? `${v / 1000}s` : `${v}`); return j === nb - 1 ? `${f(a)}+` : `${f(a)}–${f(b)}`; };
  const grid2 = div().id("heat").relative().flex_1().h(H)
    .on_mouse_move((e, cx) => {
      const w = e.bounds?.width || 1;
      const i = clamp(Math.floor((e.local_position.x / w) * cols.length), 0, cols.length - 1);
      const j = clamp(nb - 1 - Math.floor(e.local_position.y / (rowH + 1)), 0, nb - 1);
      const key = `${i}:${j}`;
      if (s.hover.heat?.key !== key) { s.hover.heat = { i, j, key }; cx.notify(); }
    })
    .on_hover((on, cx) => { if (!on && s.hover.heat) { s.hover.heat = null; cx.notify(); } })
    .child(v_flex().gap(1).size_full().children(Array.from({ length: nb }, (_, r) => nb - 1 - r).map((j) =>
      h_flex().h(rowH).w_full().children(cols.map((col) => div().flex_1().h_full().bg(shade(col[j])))))))
    .children(kids([
      hv && div().absolute().left(`${(hv.i / cols.length) * 100}%`).w(`${100 / cols.length}%`).top((nb - 1 - hv.j) * (rowH + 1)).h(rowH).border_1().border_color(c.text),
      hv && anchor(clamp(((hv.i + 0.5) / cols.length) * 100, 12, 88), 0, v_flex().p(7).rounded(6).bg(c.t.popover).border_1().border_color(c.t.border).shadow_md()
        .child(txt(`${timeLabel(times[hv.i], m.range)} · ${binLabel(hv.j)} ms`, c.sub, 10.5))
        .child(txt(`${fmtNum(cols[hv.i][hv.j])} requests`, c.text, 12).font_semibold()), { dy: -46, w: 170 }),
    ]));
  const labels = v_flex().w(54).flex_none().gap(1).children(Array.from({ length: nb }, (_, r) => nb - 1 - r).map((j) => h_flex().h(rowH).justify_end().pr(6).child(txt(binLabel(j), c.sub, 10))));
  return card(ui, { id: "heatmap", span: 2, title: "Every request, by how long it took", question: "A second, slow band of requests appears after the deploy: something a p99 line shows only as a jump.", form: "Latency heatmap",
    body: v_flex().gap(4)
      .child(h_flex().child(labels).child(grid2))
      .child(xAxis(times, m.range, c, 6, 54))
      .child(h_flex().gap(8).items_center().pt(2).child(txt("fewer", c.sub, 11))
        .child(h_flex().w(160).h(8).children(c.seq.map((col) => div().flex_1().h_full().bg(col))))
        .child(txt("more requests · empty = almost none", c.sub, 11))) });
}

function histogramCard(ui, m) {
  const { c, S, now } = ui;
  const cur = D.histogram(S, now, m.region);
  const last = D.histogram(S, now, m.region, 7 * D.DAY);
  const nB = cur.length;
  const max = Math.max(...cur, ...last) * 1.1;
  const mix = D.mixAt(S, m.region, now);
  const xMs = (v) => clamp((v / 60 / nB) * 100, 0, 100);
  const pcts = [["p50", 0.5], ["p95", 0.95], ["p99", 0.99]].map(([k, q]) => ({ k, v: D.quantile(mix, q) }));
  const stepXs = [], stepYs = [];
  last.forEach((v, i) => { stepXs.push((i / nB) * 100, ((i + 1) / nB) * 100); stepYs.push(yOf(v, 0, max), yOf(v, 0, max)); });
  const h = 170;
  return card(ui, { id: "hist", title: "Latency distribution, last hour", question: `${m.region === "all" ? "All regions" : m.region}: bars now, outline the same hour last week.`, form: "Histogram",
    body: v_flex().gap(4)
      .child(div().relative().h(h).w_full().children(kids([
        hline(100, c.axis, 1),
        h_flex().absolute().left(0).top(0).size_full().gap(2).items_end().children(cur.map((v, i) => div().id(`hb-${i}`).flex_1().h(`${(v / max) * 100}%`).rounded_t(3).bg(c.seq[c.dark ? 7 : 6])
          .tooltip(`${i === nB - 1 ? `${D.HIST_EDGES[i]}+` : `${D.HIST_EDGES[i]}–${D.HIST_EDGES[i + 1]}`} ms: ${v.toFixed(1)}% now, ${last[i].toFixed(1)}% last week`))),
        polyline(stepXs, stepYs, c.sub, 1.5),
        vline(xMs(D.SLO.latencyP99), c.sub, 1.5, [6, 4]),
        anchor(xMs(D.SLO.latencyP99), 0, txt("target", c.sub, 10.5), { align: "left", dy: -2, w: 60 }).ml(4),
        pcts.map((p, k) => [vline(xMs(p.v), c.pct[p.k], 1.5), anchor(xMs(p.v), 10 + k * 9, txt(`${p.k} ${fmtMs(p.v)}`, c.text, 10.5), { align: xMs(p.v) > 60 ? "right" : "left", w: 110 }).ml(xMs(p.v) > 60 ? -4 : 4)]),
      ])))
      .child(div().relative().h(16).w_full().children([0, 250, 500, 750, 1000, 1250].map((v) => anchor(xMs(v), 0, txt(v >= 1000 ? `${v / 1000}s` : `${v}`, c.sub, 10.5), { dy: 2, w: 40 }))))
      .child(h_flex().gap(12).child(legendItem(c.seq[c.dark ? 7 : 6], "now", c)).child(legendItem(c.sub, "last week", c, { line: true })).child(txt("last bar = 1.44 s and slower", c.faint, 11))) });
}

function percentileCard(ui, m) {
  const { c, S, now } = ui;
  const times = D.buckets(now, m.range);
  const series = [["p99", "p99"], ["p95", "p95"], ["p50", "p50"]].map(([k, name]) => ({ name, color: c.pct[k], values: D.series(S, now, k, m.region, m.range) }));
  return card(ui, { id: "pct", span: 2, title: `p50, p95 and p99 together${m.region === "all" ? "" : `, ${m.region}`}`, question: "The typical request (p50) barely moved; only the slowest few did. The shaded band runs from p50 to p99.", form: "Percentile bands", actions: [tableToggle(ui, "pct")],
    body: timeChart(ui, { id: "pct", times, series, range: m.range, fmt: fmtMs, tick: (v) => (v === 0 ? "0" : `${v / 1000}s`), h: 190, labelW: 100, refs: [{ v: D.SLO.latencyP99, label: "Target p99" }], markers: markersFor(ui, times), band: { lo: series[2].values, hi: series[0].values } }) });
}

function slopeCard(ui, m) {
  const { c, S, now } = ui;
  const before = S.deploy - 60;
  const pts = D.REGIONS.map((r) => ({ r, a: D.metricAt(S, "p99", r, before), b: D.metricAt(S, "p99", r, now) }));
  const lo = 0, hi = Math.max(...pts.flatMap((p) => [p.a, p.b])) * 1.1;
  const steep = pts.reduce((a, p) => (Math.abs(p.b - p.a) > Math.abs(a.b - a.a) ? p : a), pts[0]);
  const X0 = 24, X1 = 76, h = 190;
  const place = (vals) => { const px = vals.map((v) => (yOf(v, lo, hi) / 100) * h); const order = px.map((y, i) => [y, i]).sort((a, b) => a[0] - b[0]); for (let k = 1; k < order.length; k++) if (order[k][0] - order[k - 1][0] < 15) order[k][0] = order[k - 1][0] + 15; const out = []; order.forEach(([y, i]) => { out[i] = (y / h) * 100; }); return out; };
  const la = place(pts.map((p) => p.a)), lb = place(pts.map((p) => p.b));
  return card(ui, { id: "slope", title: "p99 by region: before and after v4.18.0", question: `${hm(before)} (an hour before) vs now. Thin gray lines; the one that changed is in color.`, form: "Slope graph",
    body: v_flex().gap(4)
      .child(h_flex().justify_between().px(4).child(txt(`before · ${hm(before)}`, c.sub, 11)).child(txt("now", c.sub, 11)))
      .child(div().relative().h(h).w_full().children(kids([
        vline(X0, c.grid, 1), vline(X1, c.grid, 1),
        pts.map((p, i) => [
          polyline([X0, X1], [yOf(p.a, lo, hi), yOf(p.b, lo, hi)], p === steep ? c.region[p.r] : c.context, p === steep ? 2.5 : 1.5),
          dot(X0, yOf(p.a, lo, hi), p === steep ? c.region[p.r] : c.context, c.card, 7), dot(X1, yOf(p.b, lo, hi), p === steep ? c.region[p.r] : c.context, c.card, 7),
          anchor(X0 - 3, la[i], h_flex().gap(4).child(txt(p.r, c.sub, 11)).child(txt(fmtMs(p.a), c.text, 11).font_medium()), { align: "right", w: 140 }),
          anchor(X1 + 3, lb[i], h_flex().gap(4).child(txt(fmtMs(p.b), c.text, 11).font_medium()).child(txt(p.r, c.sub, 11)), { align: "left", w: 140 }),
        ]),
      ]))) });
}

export function waterfall(ui) {
  const { c } = ui;
  const T = D.TRACE;
  const total = T[0].end;
  const max = Math.ceil(total / 250) * 250;
  const ticks = []; for (let v = 0; v <= max; v += 250) ticks.push(v);
  const x = (v) => (v / max) * 100;
  return v_flex().gap(2).w_full()
    .children(T.map((sp, i) => {
      const color = sp.culprit ? c.status.critical : sp.slow ? c.status.warning : sp.depth === 0 ? c.sub : c.context;
      return h_flex().id(`span-${i}`).h(24).items_center().tooltip(`${sp.name} (${sp.svc}): ${sp.end - sp.start} ms, from ${sp.start} to ${sp.end} ms${sp.note ? `. ${sp.note}` : ""}`)
        .child(h_flex().w(190).flex_none().pl(sp.depth * 14).gap(5).items_center()
          .when(sp.culprit, (el) => el.child(statusMark("critical", c, 10))).when(sp.slow && !sp.culprit, (el) => el.child(statusMark("warning", c, 10)))
          .child(mono(txt(sp.name, sp.culprit || sp.slow ? c.text : c.sub, 11.5)).truncate()))
        .child(div().relative().flex_1().h_full().children(kids([
          ticks.map((t) => vline(x(t), c.grid, 1)),
          div().absolute().top(6).h(12).rounded(3).left(`${x(sp.start)}%`).w(`${Math.max(0.4, x(sp.end - sp.start))}%`).bg(color),
          anchor(x(sp.end), 50, txt(`${sp.end - sp.start} ms`, sp.culprit ? c.text : c.sub, 10.5), { align: "left", w: 70 }).ml(5),
        ])));
    }))
    .child(h_flex().child(div().w(190)).child(div().relative().flex_1().h(16).children(ticks.map((t) => anchor(x(t), 0, txt(t >= 1000 ? `${t / 1000}s` : `${t}`, c.sub, 10.5), { dy: 2, w: 40 })))))
    .child(h_flex().gap(6).pt(4).child(statusMark("critical", c, 10)).child(txt("SELECT stock ran 23 times, once per cart line (an N+1 query): 732 of the 1,288 ms.", c.text, 11.5)));
}

function classesCard(ui, m) {
  const { c, S, now } = ui;
  const e = D.metricAt(S, "err", m.region, now);
  const parts = [
    { name: "2xx success", value: 100 - e - 2.1 - 1.0, color: c.dark ? "#4a4e57" : "#c9ccd2", ink: c.text },
    { name: "3xx redirect", value: 1.0, color: c.dark ? "#3a3d44" : "#dfe1e5", ink: c.text },
    { name: "4xx client error", value: 2.1, color: c.dark ? "#5c606a" : "#b5b9c1", ink: c.text },
    { name: "5xx server error", value: e, color: e >= 0.5 ? c.status.critical : c.dark ? "#6b6f78" : "#a3a6ad", ink: "#ffffff" },
  ];
  return card(ui, { id: "classes", title: "Responses by class, now", question: "One whole split into four parts; color only on the part that is abnormal.", form: "Segmented bar",
    body: v_flex().gap(10).child(segmentedBar(parts, c, 28))
      .child(v_flex().gap(4).children(parts.map((p) => h_flex().justify_between()
        .child(h_flex().gap(6).items_center().child(div().size(9).rounded(2).bg(p.color)).when(p.color === c.status.critical, (el) => el.child(statusMark("critical", c, 10))).child(txt(p.name, c.sub, 11.5)))
        .child(mono(txt(fmtPct(p.value, p.value < 1 ? 2 : 1), c.text, 11.5)))))) });
}

function multiplesCard(ui, m) {
  const { c, S, now, cols } = ui;
  const per = ui.width >= 1380 ? 7 : ui.width >= 880 ? 4 : 2;
  const all = D.ENDPOINTS.map((ep) => ({ ep, v: D.endpointSeries(S, now, ep, m.region, m.range, "p99") }));
  const hi = niceTicks(0, Math.max(...all.flatMap((a) => a.v), ...D.ENDPOINTS.map((e) => e.slo)), 3).hi;
  const minis = all.map(({ ep, v }) => {
    const nowV = v[v.length - 1], over = nowV > ep.slo;
    const n = v.length, xs = v.map((_, i) => xOf(i, n));
    return v_flex().flex_1().flex_basis(0).min_w(0).gap(4).p(8).rounded(8).bg(over ? tint(c.status.warning, "10") : "#00000000")
      .child(h_flex().gap(5).items_center().child(mono(txt(ep.path.replace(/^(GET|POST) /, ""), c.sub, 11)).truncate()).when(over, (el) => el.child(statusMark("warning", c, 10))))
      .child(txt(fmtMs(nowV), over ? c.text : c.sub, 13).font_semibold())
      .child(div().relative().h(60).w_full().children(kids([
        hline(100, c.axis, 1),
        hline(yOf(ep.slo, 0, hi), c.sub, 1, [4, 3]),
        polyline(xs, v.map((x) => yOf(x, 0, hi)), over ? c.text : c.context, 1.5, null, 48),
      ])))
      .child(txt(`target ${fmtMs(ep.slo)}`, c.faint, 10.5));
  });
  const rows = [];
  for (let i = 0; i < minis.length; i += per) rows.push(h_flex().gap(8).children([...minis.slice(i, i + per), ...Array.from({ length: Math.max(0, per - minis.slice(i, i + per).length) }, () => div().flex_1().flex_basis(0))]));
  return card(ui, { id: "multiples", title: "p99 per endpoint", question: `Same scale on every chart (0 to ${fmtMs(hi)}), so heights compare. Dashed line = that endpoint's target.`, form: "Small multiples",
    body: v_flex().gap(8).children(rows) });
}

// ---------------------------------------------------------------- Capacity

export function capacity(ui) {
  const { cols } = ui;
  const m = model(ui);
  return v_flex().gap(12).child(filters(ui))
    .child(grid(cols, [
      { span: 1, el: resourcesCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: horizonCard(ui, m) },
      { span: 1, el: scatterCard(ui, m) },
      { span: 1, el: quotasCard(ui, m) },
      { span: 1, el: trafficCard(ui, m) },
    ]));
}

function resourcesCard(ui, m) {
  const { c, S, now } = ui;
  const regions = m.region === "all" ? D.REGIONS : [m.region];
  const hosts = D.HOSTS.filter((h) => regions.includes(h.region));
  const L = regions.reduce((a, r) => a + D.rps(S, r, now), 0) / regions.reduce((a, r) => a + D.rps(S, r, now - 7 * D.DAY) / 0.9, 0);
  const cpu = hosts.reduce((a, h) => a + D.hostCpu(S, h, now), 0) / hosts.length;
  const pool = D.metricAt(S, "pool", m.region, now);
  const eu = regions.includes("eu-west") && now >= S.deploy;
  const res = [
    { name: "CPU, fleet average", unit: "%", v: cpu, max: 100, ranges: [60, 80, 100], target: 70, warn: 80 },
    { name: "Memory", unit: "%", v: 52 + 12 * clamp(L, 0, 1.4), max: 100, ranges: [70, 85, 100], target: 80, warn: 85 },
    { name: "DB connection pool", unit: "%", v: pool, max: 100, ranges: [70, 80, 100], target: 80, warn: 80 },
    { name: "Queue depth", unit: " msgs", v: 420 + 900 * clamp(L, 0, 1.4) + (eu ? 640 : 0), max: 5000, ranges: [2000, 3500, 5000], target: 2000, warn: 3500 },
    { name: "Disk", unit: "%", v: 64.2, max: 100, ranges: [75, 90, 100], target: 80, warn: 90 },
    { name: "Network out", unit: " Gb/s", v: 1.1 + 1.5 * clamp(L, 0, 1.4), max: 5, ranges: [3, 4, 5], target: 3.5, warn: 4, digits: 1 },
  ];
  return card(ui, { id: "resources", title: "Resources against their limits", question: "Utilization, per resource. Bar = now; tick = planned maximum; gray bands = OK / busy / overloaded.", form: "Bullet graph",
    body: v_flex().gap(10).children(res.map((r) => {
      const level = r.v >= r.warn ? "warning" : null;
      return h_flex().gap(10).items_center()
        .child(v_flex().w(124).flex_none().child(h_flex().gap(4).items_center().when(level, (el) => el.child(statusMark("warning", c, 10))).child(txt(r.name, level ? c.text : c.sub, 11.5))))
        .child(div().flex_1().child(bullet(r.v, { max: r.max, ranges: r.ranges, target: r.target, c, h: 18, status: level })))
        .child(mono(txt(`${fmtNum(r.v, r.digits || 0)}${r.unit}`, level ? c.text : c.sub, 11.5)).w(76).text_right());
    })) });
}

function horizonCard(ui, m) {
  const { c, s, S, now } = ui;
  const regions = m.region === "all" ? D.REGIONS : [m.region];
  const hosts = D.HOSTS.filter((h) => regions.includes(h.region));
  const times = D.buckets(now, m.range);
  const n = times.length, xs = times.map((_, i) => xOf(i, n));
  const hv = s.hover.horizon;
  const bands = c.dark ? [c.seq[2], c.seq[6], c.seq[10]] : [c.seq[3], c.seq[7], c.seq[11]];
  const rows = hosts.map((h) => {
    const v = D.hostSeries(S, now, h, m.range);
    const shown = hv != null ? v[hv] : v[n - 1];
    const level = shown >= 85 ? "warning" : null;
    const B = 100 / 3;
    const layer = (k) => areaPath(xs, v.map((x) => 100 - (clamp(x - B * k, 0, B) / B) * 100), bands[k], 72);
    return h_flex().h(18).gap(8).items_center()
      .child(h_flex().w(86).flex_none().gap(4).items_center().when(level, (el) => el.child(statusMark("warning", c, 9))).child(mono(txt(h.id, level ? c.text : c.sub, 11))))
      .child(div().id(`hz-${h.id}`).relative().flex_1().h_full().bg(c.dark ? "#ffffff06" : "#00000006")
        .on_mouse_move((e, cx) => { const w = e.bounds?.width || 1; const i = clamp(Math.round((e.local_position.x / w) * (n - 1)), 0, n - 1); if (s.hover.horizon !== i) { s.hover.horizon = i; cx.notify(); } })
        .on_hover((on, cx) => { if (!on && s.hover.horizon != null) { s.hover.horizon = null; cx.notify(); } })
        .children(kids([layer(0), layer(1), layer(2), hv != null && vline(xOf(hv, n), c.text, 1)])))
      .child(mono(txt(`${Math.round(shown)}%`, level ? c.text : c.sub, 11)).w(40).text_right());
  });
  return card(ui, { id: "horizon", span: 2, title: "CPU per host", question: hv != null ? `At ${timeLabel(times[hv], m.range)}: the numbers on the right follow the pointer.` : "Each row is 18 px tall. Values fold into three bands, each a third of 0–100% CPU, brighter = higher; the hot host shows the brightest band.", form: "Horizon chart",
    body: v_flex().gap(3).children(rows).child(h_flex().pl(94).pr(48).child(div().flex_1().child(xAxis(times, m.range, c, 6, 0))))
      .child(h_flex().gap(12).pt(2).child(legendItem(bands[0], "0–33% CPU", c)).child(legendItem(bands[1], "33–67%", c)).child(legendItem(bands[2], "67–100%", c))) });
}

function scatterCard(ui, m) {
  const { c, S, now } = ui;
  const regions = m.region === "all" ? D.REGIONS : [m.region];
  const pts = D.HOSTS.filter((h) => regions.includes(h.region)).map((h) => ({ h, x: D.hostCpu(S, h, now), y: D.hostP99(S, h, now) }));
  const yT = niceTicks(0, Math.max(700, ...pts.map((p) => p.y)) * 1.05, 4);
  const X = (v) => v, Y = (v) => yOf(v, yT.lo, yT.hi);
  const out = pts.reduce((a, p) => (p.y > a.y ? p : a), pts[0]);
  return card(ui, { id: "scatter", title: "CPU vs p99, per host", question: "Do busy hosts answer slowly? One host sits alone in the slow corner.", form: "Scatter plot",
    body: v_flex().gap(4)
      .child(h_flex().h(200).child(yAxis(yT.ticks, yT.lo, yT.hi, (v) => `${v}`, c)).child(div().relative().flex_1().h_full().children(kids([
        gridLines(yT.ticks, yT.lo, yT.hi, c), vline(0, c.axis, 1),
        vline(80, c.sub, 1.5, [6, 4]), hline(Y(D.SLO.latencyP99), c.sub, 1.5, [6, 4]),
        anchor(81, 100, txt("CPU 80%", c.sub, 10.5), { align: "left", dy: -16 }),
        anchor(1, Y(D.SLO.latencyP99), txt("target 500 ms", c.sub, 10.5), { align: "left", dy: -15 }),
        pts.map((p) => div().absolute().left(`${X(p.x)}%`).top(`${Y(p.y)}%`).w(0).h(0)
          .child(div().id(`pt-${p.h.id}`).absolute().left(-12).top(-12).size(24).flex().items_center().justify_center()
            .tooltip(`${p.h.id}: CPU ${Math.round(p.x)}%, p99 ${fmtMs(p.y)}`)
            .child(div().size(12).rounded_full().bg(c.card).flex().items_center().justify_center().child(div().size(8).rounded_full().bg(c.region[p.h.region]))))),
        out && anchor(X(out.x), Y(out.y), txt(out.h.id, c.text, 11).font_medium(), { align: X(out.x) > 70 ? "right" : "left", dy: -20 }),
      ]))))
      .child(h_flex().child(div().w(38)).child(div().relative().flex_1().h(16).children([0, 20, 40, 60, 80, 100].map((v) => anchor(v, 0, txt(`${v}%`, c.sub, 10.5), { dy: 2, w: 40 })))))
      .child(h_flex().gap(12).children(regions.map((r) => legendItem(c.region[r], r, c)))) });
}

function quotasCard(ui, m) {
  const { c } = ui;
  return card(ui, { id: "quotas", title: "Third-party quotas, this hour", question: "How close each provider is to cutting us off.", form: "Meter list",
    body: v_flex().gap(12).children(D.QUOTAS.map((q) => {
      const level = q.used >= 90 ? "warning" : null;
      return v_flex().gap(5)
        .child(h_flex().justify_between().child(h_flex().gap(4).items_center().when(level, (el) => el.child(statusMark("warning", c, 10))).child(txt(q.name, level ? c.text : c.sub, 11.5)))
          .child(mono(txt(`${q.used}% of ${q.limit}`, level ? c.text : c.sub, 11.5))))
        .child(meter(q.used, c, { status: level }));
    })) });
}

function trafficCard(ui, m) {
  const { c, S, now } = ui;
  const times = D.buckets(now, m.range);
  const series = [
    { name: "this week", color: c.text, values: D.series(S, now, "rps", m.region, m.range) },
    { name: "last week", color: c.context, values: D.series(S, now, "rps", m.region, m.range, 7 * D.DAY), width: 1.5 },
  ];
  return card(ui, { id: "traffic", title: "Traffic against last week", question: "Same hours, one week apart, on one axis. A gap would mean an outage or a surge.", form: "Comparison line", actions: [tableToggle(ui, "traffic")],
    body: timeChart(ui, { id: "traffic", times, series, range: m.range, fmt: (v) => `${fmtNum(v)}/s`, tick: (v) => fmtNum(v), h: 170, labelW: 112 }) });
}

// ---------------------------------------------------------------- Reliability (fixed windows)

export function reliability(ui) {
  const { cols } = ui;
  const m = model(ui);
  return v_flex().gap(12)
    .child(txt("Fixed windows on this page (the time and region filters don't apply): alert rules use their own windows; the rest covers days to weeks.", ui.c.faint, 11.5))
    .child(grid(cols, [
      { span: 1, el: matrixCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: xmrCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: timelineCard(ui, m) },
      { span: 1, el: waffleCard(ui, m) },
      { span: cols >= 3 ? 2 : cols, el: calendarCard(ui, m) },
      { span: 1, el: restoreCard(ui, m) },
    ]));
}

function matrixCard(ui, m) {
  const { c } = ui;
  const rules = [
    { label: "Page", sub: "1 h and 5 min ≥ 14.4×", long: 60, short: 5, rate: 14.4, level: "critical" },
    { label: "Page", sub: "6 h and 30 min ≥ 6×", long: 360, short: 30, rate: 6, level: "critical" },
    { label: "Ticket", sub: "3 days and 6 h ≥ 1×", long: 4320, short: 360, rate: 1, level: "warning" },
  ];
  const cell = (r, rule) => {
    const a = m.burn(r, rule.long), b = m.burn(r, rule.short);
    const fire = a >= rule.rate && b >= rule.rate;
    return v_flex().id(`mx-${r}-${rule.long}`).flex_1().min_w(0).p(6).rounded(6).gap(1)
      .bg(fire ? tint(c.status[rule.level], "2a") : "#00000000")
      .tooltip(`${r}: ${a.toFixed(2)}× over the long window, ${b.toFixed(2)}× over the short one. Fires when both reach ${rule.rate}×.`)
      .child(h_flex().gap(4).items_center().when(fire, (el) => el.child(statusMark(rule.level, c, 10))).child(mono(txt(`${a.toFixed(1)}×`, fire ? c.text : c.sub, 12).font_semibold())))
      .child(mono(txt(`${b.toFixed(1)}× short`, c.faint, 10.5)));
  };
  return card(ui, { id: "matrix", title: "Burn-rate alert rules", question: "How fast each region spends its error budget (1× = exactly on budget), per rule. Both windows must cross.", form: "Alert matrix",
    body: v_flex().gap(4)
      .child(h_flex().gap(6).child(div().w(124).flex_none()).children(D.REGIONS.map((r) => div().flex_1().min_w(0).child(txt(r, c.sub, 11.5)))))
      .children(rules.map((rule) => h_flex().gap(6).items_center().py(2).border_t(1).border_color(c.t.border)
        .child(v_flex().w(124).flex_none().child(txt(rule.label, c.text, 12).font_medium()).child(txt(rule.sub, c.faint, 10.5)))
        .children(D.REGIONS.map((r) => cell(r, rule)))))
      .child(txt("Rules from the Google SRE Workbook, table 5-8 (for a 99.9% target). The long window says it matters; the short one says it is still happening.", c.faint, 11).pt(4)) });
}

function xmrCard(ui, m) {
  const { c, nowMs } = ui;
  const vals = D.dailyFailures(nowMs);
  const base = D.xmr(vals.slice(0, -1));
  const mrs = vals.map((v, i) => (i === 0 ? null : Math.abs(v - vals[i - 1])));
  const n = vals.length;
  const beyond = vals.map((v) => v > base.unpl || v < base.lnpl);
  const run = vals.map(() => false);
  for (let i = 0; i + 8 <= n; i++) { const side = Math.sign(vals[i] - base.mean); if (side && vals.slice(i, i + 8).every((v) => Math.sign(v - base.mean) === side)) for (let k = i; k < i + 8; k++) run[k] = true; }
  const yT = niceTicks(0, Math.max(...vals, base.unpl) * 1.08, 4);
  const xs = vals.map((_, i) => xOf(i, n));
  const day = (i) => fmtDate(new Date(nowMs - (n - 1 - i) * DAYMS));
  const runStart = run.indexOf(true);
  const X = div().relative().flex_1().h_full().children(kids([
    gridLines(yT.ticks, yT.lo, yT.hi, c),
    hline(yOf(base.mean, yT.lo, yT.hi), c.sub, 1),
    hline(yOf(base.unpl, yT.lo, yT.hi), c.sub, 1.5, [6, 4]), hline(yOf(base.lnpl, yT.lo, yT.hi), c.sub, 1.5, [6, 4]),
    anchor(0.5, yOf(base.unpl, yT.lo, yT.hi), txt(`upper limit ${base.unpl.toFixed(1)}`, c.sub, 10.5), { align: "left", dy: -15 }),
    anchor(0.5, yOf(base.mean, yT.lo, yT.hi), txt(`average ${base.mean.toFixed(1)}`, c.sub, 10.5), { align: "left", dy: -15 }),
    anchor(0.5, yOf(base.lnpl, yT.lo, yT.hi), txt(`lower limit ${base.lnpl.toFixed(1)}`, c.sub, 10.5), { align: "left", dy: 2 }),
    polyline(xs, vals.map((v) => yOf(v, yT.lo, yT.hi)), c.context, 1),
    vals.map((v, i) => div().absolute().left(`${xs[i]}%`).top(`${yOf(v, yT.lo, yT.hi)}%`).w(0).h(0)
      .child(div().id(`x-${i}`).absolute().left(-10).top(-10).size(20).flex().items_center().justify_center()
        .tooltip(`${day(i)}: ${v} per 10,000${beyond[i] ? " · outside the limits: a signal" : run[i] ? " · part of a run of 8 above average: a shift" : " · routine variation"}`)
        .child(div().size(beyond[i] ? 10 : 8).rounded_full().bg(beyond[i] ? c.status.critical : run[i] ? c.status.warning : c.sub)))),
    beyond[n - 1] && anchor(xs[n - 1], yOf(vals[n - 1], yT.lo, yT.hi), txt(`today ${vals[n - 1]}: a signal`, c.text, 11).font_medium(), { align: "right", dy: -4 }).ml(-12),
    runStart >= 0 && anchor(xs[runStart], yOf(Math.max(...vals.slice(runStart, runStart + 8)), yT.lo, yT.hi), txt("8 days above average: a shift", c.text, 11), { align: "left", dy: -24 }),
  ]));
  const mT = niceTicks(0, Math.max(base.url, ...mrs.filter((v) => v != null)) * 1.1, 2);
  const MR = div().relative().flex_1().h_full().children(kids([
    gridLines(mT.ticks, mT.lo, mT.hi, c),
    hline(yOf(base.url, mT.lo, mT.hi), c.sub, 1.5, [6, 4]),
    anchor(0.5, yOf(base.url, mT.lo, mT.hi), txt(`upper range limit ${base.url.toFixed(1)}`, c.sub, 10.5), { align: "left", dy: -15 }),
    polyline(xs.slice(1), mrs.slice(1).map((v) => yOf(v, mT.lo, mT.hi)), c.context, 1),
    mrs.map((v, i) => v != null && dot(xs[i], yOf(v, mT.lo, mT.hi), v > base.url ? c.status.critical : c.sub, c.card, 6)),
  ]));
  return card(ui, { id: "xmr", span: 2, title: "Failed checkouts per 10,000, daily", question: "Is today a real change or everyday noise? Points inside the limits are noise; don't react to them.", form: "Process behavior chart",
    body: v_flex().gap(4)
      .child(h_flex().h(180).child(yAxis(yT.ticks, yT.lo, yT.hi, (v) => `${v}`, c)).child(X))
      .child(txt("Day-to-day change (moving range)", c.sub, 11).pl(38).pt(10))
      .child(h_flex().h(64).child(yAxis(mT.ticks, mT.lo, mT.hi, (v) => `${v}`, c)).child(MR))
      .child(h_flex().child(div().w(38)).child(div().relative().flex_1().h(16).children([0, 7, 14, 21, 29].map((i) => anchor(xs[i], 0, txt(i === 29 ? "today" : day(i), c.sub, 10.5), { dy: 2, w: 60 })))))
      .child(txt(`Limits from the previous 29 days: average ± 2.66 × average moving range (${base.mrBar.toFixed(2)}). Lower chart: day-to-day change.`, c.faint, 11)) });
}

function timelineCard(ui, m) {
  const { c, S, now } = ui;
  const range = "24h", mins = 1440, start = now - mins;
  const fill = { ok: c.dark ? "#ffffff14" : "#0000000f", degraded: c.status.warning, down: c.status.critical };
  const word = { ok: "OK", degraded: "Degraded", down: "Down", maintenance: "Planned maintenance" };
  const rows = D.DEPENDENCIES.map((dep) => h_flex().h(22).gap(8).items_center()
    .child(h_flex().w(170).flex_none().gap(4).child(mono(txt(dep.label, c.sub, 11)).truncate()).when(!dep.critical, (el) => el.child(txt("· optional", c.faint, 10.5))))
    .child(div().relative().flex_1().h(16).children(D.depRuns(S, now, dep, range).map((r, k) => {
      const x0 = ((r.from - start) / mins) * 100, w = ((r.to - r.from) / mins) * 100;
      const seg = div().id(`st-${dep.id}-${k}`).absolute().top(0).h_full().left(`${x0}%`).w(`${Math.max(w, 0.25)}%`).rounded(2)
        .tooltip(`${dep.label}: ${word[r.state]}, ${hm(r.from)}–${hm(r.to)} (${ago(r.to - r.from)})`);
      if (r.state === "maintenance") return seg.overflow_hidden().child(globalThis.window.paint_path(rectPathBuild(), Background.pattern_slash(c.sub, 1.5, 5)).absolute().top(0).left(0).size_full());
      return seg.bg(fill[r.state]);
    }))));
  const times = D.buckets(now, "24h");
  return card(ui, { id: "timeline", span: 2, title: "Dependencies, last 24 hours", question: "When each service we call was degraded or down, on one clock. Gray means fine.", form: "State timeline",
    body: v_flex().gap(4).children(rows)
      .child(h_flex().child(div().w(178)).child(div().flex_1().child(xAxis(times, "24h", c, 6, 0))))
      .child(h_flex().gap(14).pt(2).child(legendItem(fill.ok, "OK", c)).child(legendItem(c.status.warning, "Degraded", c, { icon: "▲" })).child(legendItem(c.status.critical, "Down", c, { icon: "◆" })).child(legendItem(c.sub, "Planned maintenance (striped)", c, { icon: "▨" }))) });
}
function rectPathBuild() {
  return globalThis.__dashRect || (globalThis.__dashRect = null) || makeRect();
}
import { PathBuilder } from "gpui-kit";
function makeRect() { return PathBuilder.fill().move_to("0%", "0%").line_to("100%", "0%").line_to("100%", "100%").line_to("0%", "100%").close().build(); }

function waffleCard(ui, m) {
  const { c } = ui;
  const deps = D.lastDeploys();
  const color = { ok: c.dark ? "#ffffff24" : "#00000020", rolled: c.status.warning, incident: c.status.critical };
  const count = (k) => deps.filter((d) => d === k).length;
  const failRate = ((count("rolled") + count("incident")) / deps.length) * 100;
  return card(ui, { id: "waffle", title: "The last 100 deploys", question: "One square per deploy, oldest top left. Countable, unlike a pie.", form: "Waffle chart",
    body: v_flex().gap(10)
      .child(h_flex().items_end().gap(8).child(txt(`${failRate.toFixed(0)}%`, c.text, 26).font_semibold().line_height(1)).child(txt("change failure rate", c.sub, 12).pb(2)))
      .child(v_flex().gap(3).children(Array.from({ length: 10 }, (_, r) => h_flex().gap(3).children(deps.slice(r * 10, r * 10 + 10).map((d, k) =>
        div().id(`wf-${r * 10 + k}`).size(14).rounded(3).bg(color[d]).tooltip(`Deploy ${r * 10 + k + 1} of 100: ${d === "ok" ? "fine" : d === "rolled" ? "rolled back, no incident" : "caused an incident"}`))))))
      .child(v_flex().gap(3)
        .child(legendItem(color.ok, `${count("ok")} fine`, c))
        .child(legendItem(c.status.warning, `${count("rolled")} rolled back before customers noticed`, c, { icon: "▲" }))
        .child(legendItem(c.status.critical, `${count("incident")} caused an incident (the last one is today's)`, c, { icon: "◆" }))) });
}

function calendarCard(ui, m) {
  const { c, nowMs } = ui;
  const days = D.deployCalendar(nowMs);
  const max = Math.max(...days.map((d) => d.n || 0));
  const shade = (n) => (n == null ? "#00000000" : n === 0 ? (c.dark ? "#ffffff0a" : "#0000000a") : c.seq[clamp(Math.round(2 + (n / max) * 9), 0, 12)]);
  const weeks = Array.from({ length: 12 }, (_, w) => days.slice(w * 7, w * 7 + 7));
  const total = days.reduce((a, d) => a + (d.n || 0), 0);
  const failed = days.filter((d) => d.failed).length;
  const cell = 18;
  return card(ui, { id: "calendar", span: 2, title: "Deploys per day, last 12 weeks", question: `${total} deploys; weekday rhythm, quiet weekends. Red dot = a deploy that caused an incident (${failed} ${failed === 1 ? "day" : "days"}).`, form: "Calendar heatmap",
    body: v_flex().gap(6)
      .child(h_flex().gap(3)
        .child(v_flex().gap(3).w(30).children(["Mon", "", "Wed", "", "Fri", "", "Sun"].map((d) => h_flex().h(cell).items_center().child(txt(d, c.sub, 10)))))
        .children(weeks.map((wk, w) => v_flex().gap(3).children(wk.map((d, k) => div().id(`cal-${w}-${k}`).size(cell).rounded(3).bg(shade(d.n)).relative()
          .when(d.today, (el) => el.border_1().border_color(c.text))
          .when(d.n != null, (el) => el.tooltip(`${fmtDate(d.date, { weekday: true })}: ${d.n} deploy${d.n === 1 ? "" : "s"}${d.failed ? ", one caused an incident" : ""}`))
          .when(d.failed, (el) => el.child(div().absolute().left(cell / 2 - 3).top(cell / 2 - 3).size(6).rounded_full().bg(c.status.critical)))))))
        .child(v_flex().pl(14).gap(4).justify_end()
          .child(txt("fewer", c.sub, 10.5)).child(v_flex().gap(2).children([0, 2, 4, 6, 8].map((n) => div().size(10).rounded(2).bg(shade(n))))).child(txt("more", c.sub, 10.5))))
      .child(div().relative().h(14).ml(33).w(12 * (cell + 3)).children(weeks.map((wk, w) => w % 4 === 0 && anchor(`${(w / 12) * 100}%`, 0, txt(fmtDate(wk[0].date), c.sub, 10), { align: "left", dy: 0, w: 80 })).filter(Boolean))) });
}

function restoreCard(ui, m) {
  const { c } = ui;
  const v = D.RESTORE_MINUTES;
  const sorted = [...v].sort((a, b) => a - b);
  const median = (sorted[5] + sorted[6]) / 2;
  const max = 140;
  const X = (x) => (x / max) * 100;
  // stack close values so every dot stays visible
  const placed = [];
  const ys = sorted.map((x) => { let lane = 0; while (placed.some((p) => p.lane === lane && Math.abs(X(p.x) - X(x)) < 4)) lane++; placed.push({ x, lane }); return lane; });
  return card(ui, { id: "restore", title: "Time to restore, last 12 incidents", question: "Every incident on one line: most are fixed within half an hour; one took two hours.", form: "Dot plot",
    body: v_flex().gap(4)
      .child(div().relative().h(84).w_full().children(kids([
        hline(70, c.axis, 1),
        vline(X(median), c.sub, 1.5, [6, 4]),
        anchor(X(median), 0, txt(`median ${median} min`, c.sub, 10.5), { align: "left", dy: -2 }).ml(4),
        sorted.map((x, i) => div().absolute().left(`${X(x)}%`).top(`${58 - ys[i] * 16}%`).w(0).h(0)
          .child(div().id(`rs-${i}`).absolute().left(-11).top(-11).size(22).flex().items_center().justify_center().tooltip(`${x} minutes to restore`)
            .child(div().size(10).rounded_full().bg(x > 90 ? c.text : c.sub)))),
        anchor(X(128), 58, txt("128 min", c.text, 10.5), { align: "right", dy: 4 }).ml(-8),
      ])))
      .child(div().relative().h(16).w_full().children([0, 30, 60, 90, 120].map((t) => anchor(X(t), 0, txt(`${t}`, c.sub, 10.5), { dy: 0, w: 30 }))))
      .child(txt("minutes", c.faint, 10.5)) });
}

// ---------------------------------------------------------------- Chart guide

export function guidePage(ui) {
  const { c, s } = ui;
  const go = (page) => (e, cx) => { s.page = page; s.hover = {}; cx.notify(); };
  const pageName = { overview: "Overview", latency: "Latency", capacity: "Capacity", reliability: "Reliability" };
  const principles = [
    ["One screen answers “is anything wrong?”", "The Overview fits on one screen; diagnosis is one click deeper.", "Few, Dashboard Confusion (2004)"],
    ["No number without a comparison", "Every value shows last week, its target or its normal range.", "Few, Common Pitfalls in Dashboard Design (2006)"],
    ["Color only for what is abnormal", "Normal is gray. Color is saved for problems, so a problem stands out at a glance.", "Hollifield, High Performance HMI (ISA, 2012); Few (2007)"],
    ["Two alert levels, never color alone", "Page (◆ red) and Watch (▲ amber): shape, color and a word, so color-blind readers get it too.", "Few, Real-Time Situation Awareness (2007); Hollifield"],
    ["The four golden signals", "Latency, traffic, errors, saturation, in that order on every service.", "Google SRE book, ch. 6; Wilkie, The RED Method (2017)"],
    ["Alert on budget burn, two windows", "Page when the error budget burns 14.4× too fast over 1 h and 5 min.", "Google SRE Workbook, Alerting on SLOs"],
    ["Mark every deploy", "Vertical lines on the time charts; hover one to see what shipped.", "Etsy, Tracking Every Release (2010)"],
    ["Overview first, then detail", "Overview → Latency / Capacity / Reliability → a table row → one trace.", "Shneiderman, The Eyes Have It (1996)"],
    ["Let people stop the motion", "Pause freezes the numbers while you look; Acknowledge stops the pulsing.", "Few, Real-Time Situation Awareness (2007)"],
    ["Every chart has a table", "The Table button shows the numbers behind a chart, so nothing depends on hovering.", "Common accessibility practice"],
  ];
  const forms = GUIDE.map((g) => h_flex().gap(12).py(8).items_start().border_t(1).border_color(c.t.border)
    .child(v_flex().w(170).flex_none().gap(2).child(txt(g.form, c.text, 12.5).font_semibold()))
    .child(v_flex().flex_1().min_w(0).gap(2).child(txt(g.use, c.text, 12)).child(txt(g.source, c.faint, 11)))
    .child(btn(`see-${g.form}`, `See it: ${pageName[g.page]}`, go(g.page), c, { quiet: true })));
  return v_flex().gap(12).max_w(1280)
    .child(card(ui, { id: "principles", title: "What makes this board useful", question: "The rules it follows, and where they come from.", span: 3,
      body: v_flex().children(principles.map(([a, b, src]) => h_flex().gap(12).py(7).items_start().border_t(1).border_color(c.t.border)
        .child(txt(a, c.text, 12.5).font_semibold().w(280).flex_none())
        .child(v_flex().flex_1().min_w(0).gap(2).child(txt(b, c.sub, 12)).child(txt(src, c.faint, 11))))) }))
    .child(card(ui, { id: "forms", title: `${GUIDE.length} ways this board shows data`, question: "Each chart form, when to use it, and where it is on the board. Every card also names its form in its corner.", span: 3,
      body: v_flex().children(forms) }))
    .child(card(ui, { id: "how", title: "How it's built", question: "For anyone making their own Herdr dashboard.", span: 3,
      body: v_flex().gap(6)
        .child(txt("A Herdr mod is JavaScript that describes native elements (no HTML, no CSS, no web view). Charts here are drawn with PathBuilder lines and shapes in percentages of their box, so they stretch with the panel; bars, cells and labels are ordinary boxes.", c.sub, 12))
        .child(txt("Hover readouts come from on_mouse_move; tooltips from .tooltip(); the pulse from .loop(\"opacity\"); the striped maintenance segment from Background.pattern_slash. The floating monitor is the same mod opened with openOverlay({kind: \"window\"}).", c.sub, 12))
        .child(txt("Real data would come from exec() (run any command, such as a CLI or a script), fetch() (call an API), or readTextFile(); a timer refreshes it. This demo uses a made-up model instead, so it runs anywhere.", c.sub, 12)) }))
    .child(card(ui, { id: "sources", title: "Sources", question: "Read on 11 Dec 2026 while building this demo.", span: 3,
      body: v_flex().gap(3).children(SOURCES.map((src) => txt(src, c.sub, 11.5))) }));
}
