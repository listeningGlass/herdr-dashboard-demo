// Chart building blocks for the dashboard demo, drawn with Herdr's native toolkit (no HTML).
// Geometry uses percentages of the chart box (PathBuilder coordinates and left/top lengths both accept "37.5%"),
// so every chart stretches with its card; strokes and text stay in pixels.
// Colors: chrome and text come from the Herdr theme; data colors come from a palette checked for color-vision
// deficiency (the three region colors stay apart under protanopia and deuteranopia simulation, in dark and light;
// the percentile ramp is one hue with steady lightness steps).

import { div, PathBuilder, Background } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { theme, settings } from "herdr";

// ---- palette

const DARK = {
  region: { "us-east": "#338ced", "eu-west": "#e76624", "ap-south": "#00a888" },
  pct: { p50: "#1b64be", p95: "#338ced", p99: "#84b9f3" },
  seq: ["#0e3d7e", "#0f4a96", "#1757ac", "#1b64be", "#2370cd", "#257de0", "#338ced", "#519ced", "#6aabf1", "#84b9f3", "#9dc8f7", "#b6d5f8", "#cce3fd"],
  better: "#338ced", worse: "#eb6263", mid: "#383838",
};
const LIGHT = {
  region: { "us-east": "#257de0", "eu-west": "#f47230", "ap-south": "#00b894" },
  pct: { p50: "#84b9f3", p95: "#2370cd", p99: "#0e3d7e" },
  seq: ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0", "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"],
  better: "#257de0", worse: "#ec4647", mid: "#efefef",
};
// Status is fixed and reserved. Only two alert levels, after Few's real-time dashboard paper: page and warning.
const STATUS = { critical: "#dc3c3d", warning: "#fbb315" };

export function pal() {
  const t = theme();
  const dark = settings()?.dark !== false;
  const d = dark ? DARK : LIGHT;
  return {
    t, dark, ...d, status: STATUS,
    grid: t.border, axis: t.input, text: t.foreground, sub: t.muted, faint: t.dim,
    context: dark ? "#6b6f78" : "#a3a6ad", // de-emphasised series
    wash: dark ? "#ffffff1c" : "#00000014", // normal band, area fills
    card: t.surface, page: t.canvas,
    onStatus: { critical: "#ffffff", warning: "#0b0b0b" },
  };
}
export const tint = (color, alpha) => color.slice(0, 7) + alpha;
export const STATUS_ICON = { critical: "◆", warning: "▲" };
export const STATUS_WORD = { critical: "Page", warning: "Watch" };

// ---- numbers

export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export function fmtNum(v, digits = 0) {
  if (v == null || !isFinite(v)) return "–";
  const a = Math.abs(v);
  if (a >= 1e6) return `${(v / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M`;
  if (a >= 1e4) return `${(v / 1e3).toFixed(a >= 1e5 ? 0 : 1)}K`;
  return withCommas(v, digits);
}
/** Herdr's script engine ignores toLocaleString options, so numbers and dates are formatted by hand. */
export function withCommas(v, digits = 0) {
  const [i, f] = Math.abs(v).toFixed(digits).split(".");
  return `${v < 0 ? "-" : ""}${i.replace(/\B(?=(\d{3})+(?!\d))/g, ",")}${f ? `.${f}` : ""}`;
}
export const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
/** "Fri", "Dec 11", "Fri, Dec 11" */
export function fmtDate(d, { weekday = false, day = true } = {}) {
  const md = `${MONTHS[d.getMonth()].slice(0, 3)} ${d.getDate()}`;
  return weekday && day ? `${WEEKDAYS[d.getDay()]}, ${md}` : weekday ? WEEKDAYS[d.getDay()] : md;
}
export const two = (n) => String(n).padStart(2, "0");
export const fmtClock = (ms, seconds = false) => { const d = new Date(ms); return `${two(d.getHours())}:${two(d.getMinutes())}${seconds ? `:${two(d.getSeconds())}` : ""}`; };
export const fmtMs = (v) => (v >= 1000 ? `${(v / 1000).toFixed(v >= 10000 ? 0 : 2)} s` : `${Math.round(v)} ms`);
export const fmtPct = (v, d = 1) => `${v.toFixed(d)}%`;
export function niceTicks(min, max, count = 4) {
  const span = max - min || 1;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => s >= raw) || 10 * mag;
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const out = [];
  for (let v = lo; v <= hi + step / 2; v += step) out.push(Math.round(v * 1e6) / 1e6);
  return { lo, hi, ticks: out };
}

// ---- geometry

const P = (v) => `${clamp(isFinite(v) ? v : 0, -20, 120).toFixed(2)}%`;
const paint = (path, color) => globalThis.window.paint_path(path, color).absolute().top(0).left(0).size_full();
export const kids = (list) => list.flat(Infinity).filter(Boolean);

/** Keep at most `max` points (every k-th, always the last): a path costs about 6 µs per point to build in Herdr. */
function thin(xs, ys, max) {
  if (xs.length <= max) return [xs, ys];
  const k = Math.ceil(xs.length / max);
  const keep = xs.map((_, i) => i).filter((i) => i % k === 0 || i === xs.length - 1);
  return [keep.map((i) => xs[i]), keep.map((i) => ys[i])];
}
const finite = (v) => (isFinite(v) ? v : 0);
/** A data line; xs and ys in percent of the box. */
export function polyline(xs, ys, color, width = 2, dash, max = 100) {
  if (xs.length < 2) return null;
  const [X, Y] = thin(xs, ys.map(finite), max);
  let b = PathBuilder.stroke(width);
  if (dash) b = b.dash_array(dash);
  return paint(b.add_polygon(X.map((x, i) => [P(x), P(Y[i])]), false).build(), color);
}
/** A filled band between two lines (percent). */
export function bandPath(xs, top, bottom, color, max = 100) {
  if (xs.length < 2) return null;
  const [X, T] = thin(xs, top.map(finite), max);
  const [, B] = thin(xs, bottom.map(finite), max);
  const pts = [...X.map((x, i) => [P(x), P(T[i])]), ...X.map((x, i) => [P(x), P(B[i])]).reverse()];
  return paint(PathBuilder.fill().add_polygon(pts, true).build(), color);
}
/** A filled area from a line down to the bottom edge. */
export function areaPath(xs, top, color, max = 100) {
  if (xs.length < 2) return null;
  const [X, T] = thin(xs, top.map(finite), max);
  const pts = [...X.map((x, i) => [P(x), P(T[i])]), [P(X[X.length - 1]), "100%"], [P(X[0]), "100%"]];
  return paint(PathBuilder.fill().add_polygon(pts, true).build(), color);
}
export function rectPath(x0, y0, x1, y1, bg) {
  const b = PathBuilder.fill().move_to(P(x0), P(y0)).line_to(P(x1), P(y0)).line_to(P(x1), P(y1)).line_to(P(x0), P(y1)).close().build();
  return paint(b, bg);
}
// Straight rules are plain boxes, not paths: a box costs a few µs, a path about 0.2 ms.
export function hline(y, color, width = 1, dash) {
  const el = div().absolute().left(0).w_full().top(P(finite(y))).mt(-width / 2);
  return dash ? el.h(width).border_t(width).border_dashed().border_color(color) : el.h(width).bg(color);
}
export function vline(x, color, width = 1, dash) {
  const el = div().absolute().top(0).h_full().left(P(finite(x))).ml(-width / 2);
  return dash ? el.w(width).border_l(width).border_dashed().border_color(color) : el.w(width).bg(color);
}
export const xOf = (i, n) => (n <= 1 ? 50 : (i / (n - 1)) * 100);
export const yOf = (v, lo, hi) => (1 - (v - lo) / (hi - lo || 1)) * 100;

/** A label anchored at (x%, y) without knowing its width: a zero-size anchor with the text hung off it. */
export function anchor(x, y, el, { align = "center", w = 120, dy = -7 } = {}) {
  const inner = el.absolute().w(w).top(dy).whitespace_nowrap();
  const hung = align === "center" ? inner.left(-w / 2).flex().justify_center() : align === "right" ? inner.right(0).flex().justify_end() : inner.left(0);
  return div().absolute().left(typeof x === "number" ? P(x) : x).top(typeof y === "number" ? P(y) : y).w(0).h(0).child(hung);
}
export const txt = (s, color, size = 11) => div().text_size(size).text_color(color).child(String(s));
export function dot(x, y, color, ring, size = 8) {
  return div().absolute().left(P(x)).top(P(y)).w(0).h(0)
    .child(div().absolute().left(-size / 2 - 2).top(-size / 2 - 2).size(size + 4).rounded_full().bg(ring)
      .child(div().absolute().left(2).top(2).size(size).rounded_full().bg(color)));
}

// ---- axes

/** Y labels in a gutter; ticks as values. */
export function yAxis(ticks, lo, hi, fmt, c, w = 38) {
  return div().relative().w(w).h_full().flex_none().children(ticks.map((v) => anchor("100%", yOf(v, lo, hi), txt(fmt(v), c.sub, 10.5), { align: "right", w: w - 4 }).ml(-4)));
}
export function gridLines(ticks, lo, hi, c) { return ticks.map((v) => hline(yOf(v, lo, hi), c.grid, 1)); }
export function timeLabel(m, range) {
  const d = new Date(m * 60000);
  if (range === "7d") return WEEKDAYS[d.getDay()];
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}
/** X time labels: roughly `count` evenly spaced, on whole steps. */
export function xAxis(times, range, c, count = 5, gutter = 38) {
  const n = times.length;
  const idx = [];
  if (range === "7d") times.forEach((m, i) => { if (new Date(m * 60000).getHours() === 0 && i > 0) idx.push(i); });
  else { const every = Math.max(1, Math.round(n / count)); for (let i = n - 1; i >= 0; i -= every) idx.push(i); }
  return h_flex().h(16).flex_none().child(div().w(gutter).flex_none())
    .child(div().relative().flex_1().h_full().children(idx.map((i) => anchor(xOf(i, n), 0, txt(timeLabel(times[i], range), c.sub, 10.5), { dy: 2, w: 60 }))));
}

// ---- small forms

/** Tufte sparkline: the normal band (shaded), the line, and the last point. */
export function sparkline(values, c, { band, color, h = 28, lo, hi, emphasis = false } = {}) {
  const all = [...values, ...(band ? [...band.lo, ...band.hi] : [])];
  const min = lo ?? Math.min(...all), max = hi ?? Math.max(...all);
  const pad = (max - min) * 0.08 || 1;
  const L = min - pad, H = max + pad;
  const n = values.length, xs = values.map((_, i) => xOf(i, n));
  const line = color ?? (emphasis ? c.text : c.context);
  return div().relative().h(h).w_full().children(kids([
    band && bandPath(band.hi.map((_, i) => xOf(i, band.hi.length)), band.hi.map((v) => yOf(v, L, H)), band.lo.map((v) => yOf(v, L, H)), c.wash, 48),
    polyline(xs, values.map((v) => yOf(v, L, H)), line, 1.5, null, 48),
    dot(100, yOf(values[n - 1], L, H), color ?? (emphasis ? c.text : c.sub), c.card, 6),
  ]));
}

/** Few's bullet graph: qualitative ranges (darker = worse), the comparative marker behind the measure bar (1/3 of
 *  the height). `better: "high"` flips the shading for measures where more is good. */
export function bullet(value, { max, ranges, target, c, h = 20, status, better = "low" }) {
  const steps = c.dark ? ["#ffffff0f", "#ffffff1c", "#ffffff2e"] : ["#0000000d", "#0000001c", "#00000030"];
  const shades = better === "high" ? steps.slice(0, ranges.length).reverse() : steps;
  let from = 0;
  const bands = ranges.map((to, i) => { const el = div().absolute().top(0).h_full().left(P((from / max) * 100)).w(P(((to - from) / max) * 100)).bg(shades[i]); from = to; return el; });
  const bar = status ? c.status[status] : c.text;
  const bh = Math.max(4, Math.round(h / 3));
  return div().relative().h(h).w_full().rounded(2).overflow_hidden().children(kids([
    bands,
    target != null && div().absolute().left(P((target / max) * 100)).ml(-1).top(Math.round(h * 0.18)).h(h - 2 * Math.round(h * 0.18)).w(2).bg(c.sub),
    div().absolute().left(0).top(Math.round((h - bh) / 2)).h(bh).w(P((clamp(value, 0, max) / max) * 100)).bg(bar),
  ]));
}

/** A meter: a same-ramp track with a filled share. */
export function meter(share, c, { status, h = 6 } = {}) {
  const fill = status ? c.status[status] : c.seq[c.dark ? 8 : 8];
  return div().relative().h(h).w_full().rounded(h / 2).bg(tint(fill, "33"))
    .child(div().absolute().left(0).top(0).h_full().w(P(clamp(share, 0, 100))).rounded(h / 2).bg(fill));
}

/** Diverging bar around a gray midline: negative = better (blue), positive = worse (red). */
export function divergingBar(v, maxAbs, c, h = 10) {
  const w = (clamp(Math.abs(v), 0, maxAbs) / maxAbs) * 50;
  const color = v > 0 ? c.worse : c.better;
  return div().relative().h(h).w_full().children([
    div().absolute().left("50%").top(-2).h(h + 4).w(1).bg(c.axis),
    div().absolute().top(0).h_full().rounded(2).bg(color).left(P(v > 0 ? 50 : 50 - w)).w(P(w)),
  ]);
}

/** A tall segmented bar: one whole split into parts, each labelled where it fits. */
export function segmentedBar(parts, c, h = 28) {
  const total = parts.reduce((a, p) => a + p.value, 0);
  return h_flex().h(h).w_full().gap(2).children(parts.filter((p) => p.value > 0).map((p) => {
    const share = (p.value / total) * 100;
    const fits = share >= 9;
    return h_flex().id(`seg-${p.name}`).h_full().flex_basis(P(share)).flex_grow(0).flex_shrink(1).min_w(2).rounded(4).bg(p.color).items_center().px(6)
      .tooltip(`${p.name}: ${share.toFixed(1)}%`)
      .when(fits, (el) => el.child(txt(`${share.toFixed(share < 10 ? 1 : 0)}%`, p.ink ?? "#ffffff", 11).font_medium()));
  }));
}

// ---- status chip and chart-name chip

export function statusChip(level, c, text) {
  const color = c.status[level];
  return h_flex().gap(5).items_center().px(7).h(20).rounded(10).bg(color).flex_none()
    .child(txt(STATUS_ICON[level], c.onStatus[level], 10))
    .child(txt(text ?? STATUS_WORD[level], c.onStatus[level], 11).font_semibold());
}
export function statusMark(level, c, size = 12) {
  return txt(STATUS_ICON[level], c.status[level], size).flex_none();
}
