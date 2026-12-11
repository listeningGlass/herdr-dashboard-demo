// Shared UI pieces for the dashboard demo: cards, buttons, the time chart with crosshair, tables.

import { div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { kids, txt, anchor, polyline, bandPath, hline, vline, dot, xOf, yOf, niceTicks, yAxis, xAxis, gridLines, clamp, timeLabel, tint, WEEKDAYS } from "./charts.js";
import { GUIDE } from "./guide.js";

export const stop = (_e, cx) => cx.stop_propagation();

export function btn(id, label, onClick, c, { active = false, quiet = false, stopPress = false, tip } = {}) {
  return h_flex().id(id).h(24).px(9).items_center().justify_center().rounded(6).text_size(12).flex_none().cursor_pointer()
    .bg(active ? c.t.selected : quiet ? "#00000000" : c.t.raised).text_color(active ? c.text : c.sub)
    .hover((s) => s.bg(c.t.hover).text_color(c.text))
    .when(stopPress, (el) => el.on_mouse_down("left", stop))
    .when(tip, (el) => el.tooltip(tip))
    .on_click(onClick).child(label);
}

/** A row of mutually exclusive choices. */
export function segmented(id, options, value, onPick, c) {
  return h_flex().h(28).p(2).gap(2).rounded(8).bg(c.t.raised).flex_none().children(options.map(([v, label]) =>
    h_flex().id(`${id}-${v}`).h_full().px(10).items_center().rounded(6).text_size(12).cursor_pointer()
      .bg(v === value ? c.t.surface : "#00000000").text_color(v === value ? c.text : c.sub)
      .hover((s) => s.text_color(c.text))
      .on_click((e, cx) => onPick(v, cx)).child(label)));
}

/** The small chip naming a chart form; its tooltip says when to use it. Shown while "Chart names" is on. */
export function formChip(form, c) {
  const g = GUIDE.find((x) => x.form === form);
  return h_flex().id(`chip-${form}`).h(18).px(6).items_center().rounded(4).border_1().border_color(c.t.border).flex_none()
    .text_size(10.5).text_color(c.faint).tooltip(g ? `${g.form}: ${g.use}` : form).child(form);
}

/**
 * A card: title, the question it answers, an optional chart-name chip and actions, then the body.
 * span is how many grid columns it takes.
 */
export function card(ui, { id, title, question, form, actions = [], body, span = 1, pad = 14 }) {
  const c = ui.c;
  return v_flex().id(`card-${id}`).flex_grow(span).flex_basis(0).min_w(0).rounded(10).bg(c.card).border_1().border_color(c.t.border).p(pad).gap(10)
    .child(h_flex().gap(8).items_start().justify_between()
      .child(v_flex().min_w(0).gap(2)
        .child(txt(title, c.text, 13).font_semibold())
        .when(question, (el) => el.child(txt(question, c.sub, 11.5))))
      .child(h_flex().gap(6).items_center().flex_none().children(kids([ui.s.names && form && formChip(form, c), ...actions]))))
    .child(body);
}

/** Rows of cards; spans fill `cols` columns. Items: {el, span}. */
export function grid(cols, items) {
  const rows = [];
  let row = [], used = 0;
  for (const it of items) {
    const span = Math.min(it.span || 1, cols);
    if (used + span > cols) { rows.push(row); row = []; used = 0; }
    row.push(it.el); used += span;
  }
  if (row.length) rows.push(row);
  return v_flex().gap(12).children(rows.map((r) => h_flex().gap(12).items_stretch().children(r)));
}

/** De-overlap end labels: positions in px, at least `gap` apart, kept inside [0, h]. */
function spread(ys, h, gap) {
  const order = ys.map((y, i) => [y, i]).sort((a, b) => a[0] - b[0]);
  for (let k = 1; k < order.length; k++) if (order[k][0] - order[k - 1][0] < gap) order[k][0] = order[k - 1][0] + gap;
  const over = order.length ? order[order.length - 1][0] - h : 0;
  if (over > 0) for (let k = order.length - 1; k >= 0; k--) { order[k][0] -= over; if (k > 0 && order[k][0] - order[k - 1][0] >= gap) break; }
  const out = [];
  order.forEach(([y, i]) => { out[i] = clamp(y, 0, h); });
  return out;
}

/**
 * A time chart with gridlines, an optional normal band, reference lines, deploy markers, direct labels at the
 * line ends and a crosshair that reads every series at the pointer.
 */
export function timeChart(ui, o) {
  const { c, s } = ui;
  const { id, times, series, range, fmt, h = 190, refs = [], markers = [], band, min, max: maxIn, labelW = 104, floor0 = true } = o;
  const n = times.length;
  const values = series.flatMap((x) => x.values).concat(refs.map((r) => r.v), band ? band.hi : []);
  const { lo, hi, ticks } = niceTicks(floor0 ? Math.min(0, ...values) : (min ?? Math.min(...values)), maxIn ?? Math.max(...values) * 1.05, 4);
  const xs = times.map((_, i) => xOf(i, n));
  const hv = s.hover[id];

  if (s.tables[id]) return chartTable(ui, o);

  const ends = spread(series.map((x) => (yOf(x.values[n - 1], lo, hi) / 100) * h), h, 15);
  const plot = div().id(`plot-${id}`).relative().flex_1().h_full()
    .on_mouse_move((e, cx) => {
      const w = e.bounds?.width || 1;
      const i = clamp(Math.round((e.local_position.x / w) * (n - 1)), 0, n - 1);
      if (s.hover[id] !== i) { s.hover[id] = i; cx.notify(); }
    })
    .on_hover((on, cx) => { if (!on && s.hover[id] != null) { s.hover[id] = null; cx.notify(); } })
    .children(kids([
      gridLines(ticks, lo, hi, c),
      hline(100, c.axis, 1),
      band && bandPath(xs, band.hi.map((v) => yOf(v, lo, hi)), band.lo.map((v) => yOf(v, lo, hi)), c.wash),
      refs.map((r) => [hline(yOf(r.v, lo, hi), c.sub, 1.5, [6, 4]), anchor(1, yOf(r.v, lo, hi), txt(r.label, c.sub, 10.5), { align: "left", dy: -15, w: 220 })]),
      markers.map((m) => {
        const x = xOf(m.i, n);
        return [vline(x, m.bad ? c.status.critical : c.sub, 1.5, [4, 4]),
          div().id(`mk-${id}-${m.i}`).absolute().left(`${x}%`).ml(-5).top(0).w(10).h_full().tooltip(m.tip || m.label),
          anchor(x, 0, txt(m.label, m.bad ? c.text : c.sub, 10.5), { align: x > 70 ? "right" : "left", dy: 2, w: 200 }).ml(4)];
      }),
      series.map((x) => polyline(xs, x.values.map((v) => yOf(v, lo, hi)), x.color, x.width || 2)),
      series.map((x) => dot(100, yOf(x.values[n - 1], lo, hi), x.color, c.card, 7)),
      hv != null && crosshair(ui, id, hv, n, series, lo, hi, times, range, fmt),
    ]));
  const labels = div().relative().w(labelW).h_full().flex_none().children(series.map((x, k) =>
    div().absolute().left(8).top(ends[k] - 8).h(16).flex().items_center().gap(5).whitespace_nowrap()
      .child(div().w(8).h(2).bg(x.color))
      .child(txt(fmt(x.values[n - 1]), c.text, 11).font_medium())
      .child(txt(x.name, c.sub, 11))));
  return v_flex().gap(4).w_full()
    .child(h_flex().h(h).w_full().child(yAxis(ticks, lo, hi, (v) => o.tick ? o.tick(v) : fmt(v), c)).child(plot).child(labels))
    .child(h_flex().child(div().flex_1().child(xAxis(times, range, c))).child(div().w(labelW).flex_none()));
}

function crosshair(ui, id, i, n, series, lo, hi, times, range, fmt) {
  const c = ui.c;
  const x = xOf(i, n);
  const right = x > 62;
  const box = v_flex().gap(3).p(8).rounded(6).bg(c.t.popover).border_1().border_color(c.t.border).shadow_md()
    .child(txt(timeLabel(times[i], range === "7d" ? "24h" : range) + (range === "7d" ? ` ${WEEKDAYS[new Date(times[i] * 60000).getDay()]}` : ""), c.sub, 10.5))
    .children(series.map((sr) => h_flex().gap(6).items_center()
      .child(div().w(10).h(2).bg(sr.color))
      .child(txt(fmt(sr.values[i]), c.text, 12).font_semibold())
      .child(txt(sr.name, c.sub, 11))));
  return [
    vline(x, c.sub, 1),
    series.map((sr) => dot(x, yOf(sr.values[i], lo, hi), sr.color, c.card, 7)),
    div().absolute().top(6).left(`${x}%`).w(0).h(0)
      .child(div().absolute().top(0).w(180).when(right, (el) => el.right(10).flex().justify_end()).when(!right, (el) => el.left(10)).child(box)),
  ];
}

/** The table twin of a time chart: every value reachable without hovering. */
function chartTable(ui, o) {
  const { c } = ui;
  const { times, series, range, fmt } = o;
  const n = times.length;
  const every = Math.max(1, Math.ceil(n / 12));
  const rows = [];
  for (let i = n - 1; i >= 0; i -= every) rows.push(i);
  const cell = (t, w, color = c.text, bold = false) => div().w(w).flex_none().text_size(11.5).text_color(color).font_family("Geist Mono").when(bold, (el) => el.font_semibold()).child(t);
  return v_flex().w_full().gap(0)
    .child(h_flex().py(5).border_b(1).border_color(c.t.border).child(cell("Time", 90, c.sub)).children(series.map((sr) => cell(sr.name, 110, c.sub))))
    .children(rows.map((i) => h_flex().py(4).border_b(1).border_color(c.t.border)
      .child(cell(timeLabel(times[i], range) + (range === "7d" ? ` ${String(new Date(times[i] * 60000).getHours()).padStart(2, "0")}:00` : ""), 90, c.sub))
      .children(series.map((sr) => cell(fmt(sr.values[i]), 110)))));
}

/** The "Table" toggle for a chart card. */
export function tableToggle(ui, id) {
  const on = !!ui.s.tables[id];
  return btn(`tbl-${id}`, on ? "Chart" : "Table", (e, cx) => { ui.s.tables[id] = !on; cx.notify(); }, ui.c, { quiet: true, tip: on ? "Back to the chart" : "Show the numbers as a table" });
}
