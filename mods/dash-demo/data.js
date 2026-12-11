// Sample data for the dashboard demo. Every number here is made up, on purpose, and the panel says so on screen.
// One model feeds every chart, so the charts agree with each other: the latency of each region is a mixture of
// lognormal distributions, and the percentiles, the heatmap and the histogram are all read off that same mixture.
//
// The story (times relative to the anchor, the minute the demo first opened):
//   - 2h10m ago  v4.18.0 ships to eu-west. A new N+1 query in POST /inventory/reserve makes about 3.4% of requests
//                take ~830 ms. p99 jumps, p50 doesn't move, errors (timeouts) rise: eu-west burns its error budget
//                fast enough to page. It is still going on.
//   - 5h30m ago  the card-gateway payment provider degrades for 38 minutes (down for 4 of them). Everyone slows.
//   - 10h ago    a planned maintenance window on inventory-db (30 minutes).
//   - 17h ago    email-relay is down for 12 minutes (not on the checkout path).

export const MIN = 60000;
export const DAY = 1440; // minutes
export const REGIONS = ["us-east", "eu-west", "ap-south"];
export const RANGES = {
  "1h": { mins: 60, step: 1, label: "1 hour" },
  "6h": { mins: 360, step: 5, label: "6 hours" },
  "24h": { mins: 1440, step: 15, label: "24 hours" },
  "7d": { mins: 10080, step: 60, label: "7 days" },
};
export const SLO = { availability: 99.9, budget: 0.1, latencyP99: 500 }; // percent, percent, ms

const BASE = {
  "us-east": { rps: 820, med: 74, shift: 0, key: 1 },
  "eu-west": { rps: 610, med: 80, shift: 5, key: 2 },
  "ap-south": { rps: 240, med: 92, shift: 10.5, key: 3 },
};

// ---- deterministic noise

function hash(n) {
  let t = (n + 0x6d2b79f5) | 0;
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
}
const smooth = (f) => f * f * (3 - 2 * f);
/** Smooth value noise in [0,1): `key` picks the stream, `x` is position (minutes / wavelength). */
function vnoise(key, x) {
  const i = Math.floor(x), f = x - i;
  const a = hash(key * 100003 + i), b = hash(key * 100003 + i + 1);
  return a + (b - a) * smooth(f);
}
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

// ---- normal distribution helpers (Abramowitz & Stegun 7.1.26)

function erf(x) {
  const s = Math.sign(x); x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return s * y;
}
const phi = (z) => 0.5 * (1 + erf(z / Math.SQRT2));

// ---- the story

export function makeStory(anchor) {
  const A = anchor;
  return {
    anchor: A,
    deploy: A - 130,
    gateway: [A - 330, A - 292],
    gatewayDown: [A - 318, A - 314],
    maint: [A - 600, A - 570],
    email: [A - 1020, A - 1008],
    deploys: [
      { m: A - 1310, version: "v4.17.2", region: "all" },
      { m: A - 790, version: "v4.17.3", region: "all" },
      { m: A - 130, version: "v4.18.0", region: "eu-west", bad: true },
    ],
  };
}
const inside = (m, [a, b]) => m >= a && m < b;

// ---- per-minute model

function hourOf(m, shift) {
  const d = new Date(m * MIN);
  return (d.getHours() + d.getMinutes() / 60 + shift + 24) % 24;
}
/** Load factor 0.3..1 from the region's local time of day, lower at weekends. */
function load(region, m) {
  const b = BASE[region];
  const h = hourOf(m, b.shift);
  const day = new Date(m * MIN).getDay();
  const weekend = day === 0 || day === 6 ? 0.78 : 1;
  const curve = 0.32 + 0.6 * Math.exp(-((h - 15.5) ** 2) / (2 * 3.8 ** 2)) + 0.14 * Math.exp(-((h - 10) ** 2) / (2 * 1.6 ** 2));
  return clamp(curve * weekend, 0.25, 1);
}
const ramp = (m, start, mins = 6) => clamp((m - start) / mins, 0, 1);

export function rps(S, region, m) {
  const b = BASE[region];
  const n = 1 + 0.06 * (vnoise(b.key * 11, m / 23) - 0.5) + 0.025 * (hash(b.key * 7 + m * 13) - 0.5);
  return b.rps * load(region, m) * n;
}

/** The latency distribution: weighted lognormal components {w, mu, s} (natural log of ms). */
export function latencyMix(S, region, m) {
  const b = BASE[region];
  const L = load(region, m);
  const med = b.med * (1 + 0.24 * L) * (1 + 0.08 * (vnoise(b.key * 3, m / 17) - 0.5));
  const s = 0.6 + 0.06 * vnoise(b.key * 5, m / 41);
  const extra = [];
  if (region === "eu-west" && m >= S.deploy) {
    extra.push({ w: 0.034 * ramp(m, S.deploy) * (0.9 + 0.2 * vnoise(9, m / 9)), mu: Math.log(830), s: 0.22 });
  }
  if (inside(m, S.gateway)) extra.push({ w: inside(m, S.gatewayDown) ? 0.05 : 0.022, mu: Math.log(1650), s: 0.25 });
  const rest = 1 - extra.reduce((a, c) => a + c.w, 0);
  return [{ w: rest, mu: Math.log(med), s }, ...extra];
}
const cdf = (mix, x) => { const lx = Math.log(Math.max(x, 1e-6)); return mix.reduce((a, c) => a + c.w * phi((lx - c.mu) / c.s), 0); };
const Z = { 0.5: 0, 0.95: 1.6448536, 0.99: 2.3263479 };
const pdfLog = (mix, lx) => mix.reduce((a, c) => { const z = (lx - c.mu) / c.s; return a + (c.w * Math.exp(-0.5 * z * z)) / (c.s * 2.5066283); }, 0);
/** The q-quantile of a mixture, in ms: exact for one component, else safeguarded Newton steps in log space. */
export function quantile(mix, q) {
  if (mix.length === 1 && Z[q] != null) return Math.exp(mix[0].mu + mix[0].s * Z[q]);
  let lo = Math.log(1), hi = Math.log(30000);
  const main = mix[0];
  let x = main.mu + main.s * (Z[q] ?? 0);
  for (let i = 0; i < 12; i++) {
    const F = cdf(mix, Math.exp(x)) - q;
    if (Math.abs(F) < 2e-5) break;
    if (F < 0) lo = x; else hi = x;
    const f = pdfLog(mix, x);
    let next = f > 1e-9 ? x - F / f : (lo + hi) / 2;
    if (!(next > lo && next < hi)) next = (lo + hi) / 2;
    x = next;
  }
  return Math.exp(x);
}
/** Share of requests between a and b ms. */
export const massBetween = (mix, a, b) => cdf(mix, b) - (a <= 0 ? 0 : cdf(mix, a));

/** A traffic-weighted mixture of several regions. */
function combinedMix(S, regions, m) {
  const weights = regions.map((r) => rps(S, r, m));
  const total = weights.reduce((a, b) => a + b, 0);
  return regions.flatMap((r, i) => latencyMix(S, r, m).map((c) => ({ ...c, w: (c.w * weights[i]) / total })));
}

/** Error rate in percent of requests. */
export function errPct(S, region, m) {
  const b = BASE[region];
  let e = 0.032 + 0.03 * vnoise(b.key * 7, m / 23);
  if (hash(b.key * 131 + m * 7) > 0.988) e += 0.12 * hash(m * 3 + b.key);
  if (region === "eu-west" && m >= S.deploy) e += 1.62 * ramp(m, S.deploy) * (0.85 + 0.3 * vnoise(11, m / 7));
  if (inside(m, S.gateway)) e += 0.42 * (0.8 + 0.4 * vnoise(12, m / 5));
  if (inside(m, S.gatewayDown)) e += 2.1;
  return e;
}

/** Database connection pool, percent in use. */
export function poolPct(S, region, m) {
  const b = BASE[region];
  let p = 34 + 36 * load(region, m) + 5 * (vnoise(b.key * 17, m / 13) - 0.5);
  if (region === "eu-west" && m >= S.deploy) p += 19 * ramp(m, S.deploy, 15);
  if (inside(m, S.gateway)) p += 8;
  return clamp(p, 0, 100);
}

// ---- the value store and the per-frame compute budget
//
// Herdr stops a render that runs longer than about 30 ms, so a render may only spend a few ms computing. Values are
// kept in `store` (a value for a given story and minute never changes), and a render that runs out of its budget gets
// INCOMPLETE once it has spent its budget; the view then shows the previous frame and renders again a
// moment later, until everything is in the store.

const store = new Map();
let storeAnchor = null;
let budgetMs = Infinity, budgetEnd = Infinity;
/** Thrown when a render has used its compute budget; the view catches it and tries again a moment later. */
export const INCOMPLETE = { incomplete: true };
// The clock starts at the frame's first missing value, not at the start of the frame: drawing the cards before it
// must not use up the budget, or a page could stop on the same missing value every frame and never finish.
export function frame(ms) { budgetMs = ms; budgetEnd = null; }
export function frameDone() { budgetMs = Infinity; budgetEnd = Infinity; }
const overBudget = () => {
  if (budgetEnd === null) { budgetEnd = Date.now() + budgetMs; return false; }
  return Date.now() > budgetEnd;
};
function cached(S, key, fn) {
  if (S.anchor !== storeAnchor) { store.clear(); storeAnchor = S.anchor; }
  const hit = store.get(key);
  if (hit !== undefined) return hit;
  if (overBudget()) throw INCOMPLETE;
  const v = fn();
  if (store.size > 150000) store.clear();
  store.set(key, v);
  return v;
}
/** For expensive loops outside the store: per anchor and minute. */
export const once = (S, key, fn) => cached(S, key, fn);

// ---- region selection

const regionsOf = (region) => (region === "all" ? REGIONS : [region]);
function computeMetric(S, metric, region, m) {
  const rs = regionsOf(region);
  if (metric === "rps") return rs.reduce((a, r) => a + rps(S, r, m), 0);
  if (metric === "err" || metric === "pool") {
    const f = metric === "err" ? errPct : poolPct;
    const w = rs.map((r) => rps(S, r, m)), total = w.reduce((a, b) => a + b, 0);
    return rs.reduce((a, r, i) => a + f(S, r, m) * w[i], 0) / total;
  }
  const q = { p50: 0.5, p95: 0.95, p99: 0.99 }[metric];
  return quantile(rs.length === 1 ? latencyMix(S, rs[0], m) : combinedMix(S, rs, m), q);
}
export function metricAt(S, metric, region, m) {
  return cached(S, `${metric}|${region}|${m}`, () => computeMetric(S, metric, region, m));
}
export const mixAt = (S, region, m) => {
  const rs = regionsOf(region);
  return rs.length === 1 ? latencyMix(S, rs[0], m) : combinedMix(S, rs, m);
};

// ---- caching: everything is recomputed at most once per minute per question

let cacheMinute = -1;
const cache = new Map();
/** Per-minute memo for derived arrays (an aborted computation leaves nothing behind). */
export function memo(now, key, fn) {
  if (now !== cacheMinute) { cache.clear(); cacheMinute = now; }
  if (cache.has(key)) return cache.get(key);
  if (overBudget()) throw INCOMPLETE;
  const v = fn();
  cache.set(key, v);
  return v;
}

/** Bucket start minutes for a range ending now (oldest first). */
export function buckets(now, range) {
  const { mins, step } = RANGES[range];
  const n = Math.round(mins / step);
  const end = Math.floor(now / step) * step;
  return Array.from({ length: n }, (_, i) => end - (n - 1 - i) * step);
}

/** A series over the range; each point samples the middle of its bucket. */
export function series(S, now, metric, region, range, offset = 0) {
  return memo(now, `s|${metric}|${region}|${range}|${offset}`, () => {
    const step = RANGES[range].step;
    return buckets(now, range).map((m) => metricAt(S, metric, region, m - offset + Math.floor(step / 2)));
  });
}

/** The same series at most ~48 points (for sparklines): every k-th bucket. */
export function sparkSeries(S, now, metric, region, range, offset = 0) {
  return memo(now, `sp|${metric}|${region}|${range}|${offset}`, () => {
    const step = RANGES[range].step;
    const all = buckets(now, range);
    const k = Math.max(1, Math.ceil(all.length / 48));
    return all.filter((_, i) => (all.length - 1 - i) % k === 0).map((m) => metricAt(S, metric, region, m - offset + Math.floor(step / 2)));
  });
}

/** The normal range for each sparkline point: min and max of the same time in the previous four weeks (no incidents then). */
export function normalBand(S, now, metric, region, range) {
  return memo(now, `b|${metric}|${region}|${range}`, () => {
    const weeks = [1, 2, 3, 4].map((w) => sparkSeries(S, now, metric, region, range, w * 7 * DAY));
    const n = weeks[0].length;
    return { lo: Array.from({ length: n }, (_, i) => Math.min(...weeks.map((s) => s[i]))), hi: Array.from({ length: n }, (_, i) => Math.max(...weeks.map((s) => s[i]))) };
  });
}

/** The reading right now, with a little second-to-second movement so the live view visibly ticks. */
export function liveValue(S, metric, region, nowMs) {
  const m = Math.floor(nowMs / MIN);
  const base = metricAt(S, metric, region, m);
  const wobble = 1 + 0.03 * (hash(Math.floor(nowMs / 5000) * 31 + metric.length) - 0.5);
  return metric === "pool" ? clamp(base * (1 + (wobble - 1) * 0.3), 0, 100) : base * wobble;
}

/** Mean error rate over a window, as a multiple of the error budget (burn rate). */
export function burnRate(S, now, region, minutes) {
  return memo(now, `burn|${region}|${minutes}`, () => {
    const step = minutes > 720 ? 10 : minutes > 60 ? 2 : 1;
    let total = 0, n = 0;
    for (let m = now - minutes; m < now; m += step) { total += metricAt(S, "err", region, m); n++; }
    return total / n / SLO.budget;
  });
}

// ---- latency heatmap and histogram

export const HEAT_BINS = [0, 50, 100, 200, 300, 500, 750, 1000, 1500, 2500, 5000]; // ms edges
export function heatmap(S, now, region, range) {
  return memo(now, `heat|${region}|${range}`, () => {
    const step = RANGES[range].step;
    return buckets(now, range).map((m) => {
      const mid = m + Math.floor(step / 2);
      return cached(S, `heat|${region}|${mid}|${step}`, () => {
        const mix = mixAt(S, region, mid);
        const count = metricAt(S, "rps", region, mid) * step * 60;
        return HEAT_BINS.slice(0, -1).map((a, i) => count * massBetween(mix, a, HEAT_BINS[i + 1]));
      });
    });
  });
}

export const HIST_EDGES = Array.from({ length: 25 }, (_, i) => i * 60); // 0..1440 ms by 60, last bin is 1440+
export function histogram(S, now, region, offset = 0) {
  return memo(now, `hist|${region}|${offset}`, () => {
    const shares = HIST_EDGES.map(() => 0);
    let samples = 0;
    for (let m = now - 60; m < now; m += 5) {
      const col = cached(S, `hist|${region}|${m - offset}`, () => {
        const mix = mixAt(S, region, m - offset);
        return HIST_EDGES.map((a, i) => (i === HIST_EDGES.length - 1 ? 1 - cdf(mix, a) : massBetween(mix, a, HIST_EDGES[i + 1])));
      });
      col.forEach((v, i) => { shares[i] += v; });
      samples++;
    }
    return shares.map((s) => (s / samples) * 100);
  });
}

// ---- endpoints (a coarser model of their own)

export const ENDPOINTS = [
  { id: "cart", path: "GET /cart", share: 0.29, p99: 140, slo: 300, err: 0.02, deploy: 0, gateway: 0 },
  { id: "cart-items", path: "POST /cart/items", share: 0.16, p99: 190, slo: 300, err: 0.03, deploy: 0, gateway: 0 },
  { id: "checkout", path: "POST /checkout", share: 0.09, p99: 460, slo: 800, err: 0.05, deploy: 540, gateway: 420, deployErr: 2.6 },
  { id: "reserve", path: "POST /inventory/reserve", share: 0.08, p99: 210, slo: 400, err: 0.03, deploy: 700, gateway: 0, deployErr: 3.4 },
  { id: "authorize", path: "POST /payment/authorize", share: 0.08, p99: 640, slo: 1200, err: 0.06, deploy: 40, gateway: 900 },
  { id: "orders", path: "GET /orders/{id}", share: 0.21, p99: 120, slo: 250, err: 0.02, deploy: 0, gateway: 0 },
  { id: "promo", path: "POST /promo/validate", share: 0.09, p99: 265, slo: 300, err: 0.04, deploy: -110, gateway: 0 },
];

function euShare(S, region, m) {
  if (region === "eu-west") return 1;
  if (region !== "all") return 0;
  return rps(S, "eu-west", m) / REGIONS.reduce((a, r) => a + rps(S, r, m), 0);
}
export function endpointAt(S, ep, region, m) {
  const k = ENDPOINTS.indexOf(ep) + 20;
  const rs = regionsOf(region);
  const L = rs.reduce((a, r) => a + load(r, m), 0) / rs.length;
  const eu = euShare(S, region, m) * (m >= S.deploy ? ramp(m, S.deploy) : 0);
  const gw = inside(m, S.gateway) ? 1 : 0;
  const p99 = ep.p99 * (1 + 0.2 * L) * (1 + 0.1 * (vnoise(k, m / 19) - 0.5)) + ep.deploy * eu + ep.gateway * gw;
  const err = ep.err * (0.8 + 0.4 * vnoise(k + 50, m / 29)) + (ep.deployErr || 0) * eu + (gw && ep.gateway ? 0.9 : 0);
  return { rps: metricAt(S, "rps", region, m) * ep.share, p99, err };
}
export function endpointSeries(S, now, ep, region, range, field) {
  return memo(now, `ep|${ep.id}|${region}|${range}|${field}`, () => {
    const step = RANGES[range].step;
    return buckets(now, range).map((m) => endpointAt(S, ep, region, m + Math.floor(step / 2))[field]);
  });
}

// ---- hosts (four per region)

export const HOSTS = REGIONS.flatMap((r) => [1, 2, 3, 4].map((i) => ({ id: `${r}-${i}`, region: r, i })));
export function hostCpu(S, host, m) {
  const k = HOSTS.indexOf(host) + 60;
  let c = 20 + 46 * load(host.region, m) + (host.i - 2.5) * 4 + 8 * (vnoise(k, m / 11) - 0.5);
  if (host.id === "eu-west-3" && m >= S.deploy) c += 30 * ramp(m, S.deploy, 10);
  else if (host.region === "eu-west" && m >= S.deploy) c += 6 * ramp(m, S.deploy, 10);
  return clamp(c, 1, 99);
}
export function hostSeries(S, now, host, range) {
  return memo(now, `host|${host.id}|${range}`, () => {
    const step = RANGES[range].step;
    return buckets(now, range).map((m) => hostCpu(S, host, m + Math.floor(step / 2)));
  });
}
/** p99 of the host's region, nudged per host; the hot host is slowest. */
export function hostP99(S, host, m) {
  const base = metricAt(S, "p99", host.region, m);
  return host.id === "eu-west-3" && m >= S.deploy ? base * 1.35 : base * (0.9 + 0.2 * hash(HOSTS.indexOf(host) * 97));
}

// ---- dependencies (state timeline)

export const DEPENDENCIES = [
  { id: "card-gateway", label: "card-gateway (payments)", critical: true },
  { id: "inventory-db", label: "inventory-db", critical: true },
  { id: "fraud-score", label: "fraud-score", critical: true },
  { id: "search", label: "search", critical: false },
  { id: "email-relay", label: "email-relay", critical: false },
];
export function depState(S, dep, m) {
  if (dep.id === "card-gateway") return inside(m, S.gatewayDown) ? "down" : inside(m, S.gateway) ? "degraded" : "ok";
  if (dep.id === "inventory-db") return inside(m, S.maint) ? "maintenance" : m >= S.deploy + 20 ? "degraded" : "ok";
  if (dep.id === "email-relay") return inside(m, S.email) ? "down" : "ok";
  if (dep.id === "fraud-score") return hash(Math.floor(m / 7) * 5 + 3) > 0.997 ? "degraded" : "ok";
  return "ok";
}
/** Runs of equal state over the range: [{state, from, to}] in minutes. */
export function depRuns(S, now, dep, range) {
  return memo(now, `dep|${dep.id}|${range}`, () => {
    const { mins } = RANGES[range];
    const start = now - mins, runs = [];
    for (let m = start; m < now; m++) {
      const st = depState(S, dep, m);
      const last = runs[runs.length - 1];
      if (last && last.state === st) last.to = m + 1; else runs.push({ state: st, from: m, to: m + 1 });
    }
    return runs;
  });
}

// ---- longer windows (fixed, not affected by the time filter)

/** Error budget burn-down for the calendar month: percent remaining at the end of each day so far. */
export function budgetMonth(nowMs) {
  const d = new Date(nowMs);
  const today = d.getDate();
  const daysInMonth = new Date(d.getFullYear(), d.getMonth() + 1, 0).getDate();
  const pattern = [2.1, 2.6, 1.9, 17.8, 2.4, 1.2, 1.0, 2.9, 3.6, 4.5, 2.2, 1.8, 2.7, 3.1];
  const before = Array.from({ length: today - 1 }, (_, i) => pattern[i % pattern.length]);
  const sum = before.reduce((a, b) => a + b, 0) || 1;
  const scaled = before.map((v) => (v / sum) * Math.min(40, 8 * (today - 1)));
  const todayUse = 22;
  const used = [...scaled, todayUse];
  const remaining = [];
  let left = 100;
  for (const u of used) { left -= u; remaining.push(left); }
  const recent = used.slice(-3);
  const pace = recent.reduce((a, b) => a + b, 0) / recent.length; // percent per day
  const daysLeft = left / pace;
  const runsOut = new Date(d.getFullYear(), d.getMonth(), today + Math.ceil(daysLeft));
  return { today, daysInMonth, remaining, used, pace, daysLeft, runsOut, monthName: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"][d.getMonth()] };
}

/** Failed checkouts per 10,000 attempts, one value per day for the last 30 days (today last). */
export function dailyFailures(nowMs) {
  const today = Math.floor(nowMs / MIN / DAY);
  return Array.from({ length: 30 }, (_, i) => {
    const day = today - 29 + i;
    let v = 11.6 + 5.2 * (hash(day * 37 + 5) - 0.5) + 2.4 * (hash(day * 53 + 9) - 0.5);
    if (i >= 10 && i <= 17) v += 2.8; // a sustained shift: eight days above the centre line
    if (i === 29) v = 31.4; // today: the deploy
    return Math.round(v * 10) / 10;
  });
}

/** XmR (process behavior chart) limits from a baseline (Wheeler: 2.66 and 3.268). */
export function xmr(values) {
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  const mrs = values.slice(1).map((v, i) => Math.abs(v - values[i]));
  const mrBar = mrs.reduce((a, b) => a + b, 0) / mrs.length;
  return { mean, mrBar, unpl: mean + 2.66 * mrBar, lnpl: Math.max(0, mean - 2.66 * mrBar), url: 3.268 * mrBar };
}

/** Deploys per day for the last 12 weeks, oldest first, Monday-aligned columns; failed marks the days with an incident. */
export function deployCalendar(nowMs) {
  const d0 = new Date(nowMs); d0.setHours(12, 0, 0, 0);
  const dow = (d0.getDay() + 6) % 7; // Monday 0
  const start = new Date(d0); start.setDate(d0.getDate() - dow - 7 * 11);
  const days = [];
  for (let i = 0; i < 84; i++) {
    const day = new Date(start); day.setDate(start.getDate() + i);
    const future = day > d0;
    const key = Math.floor(day.getTime() / MIN / DAY);
    const weekend = day.getDay() === 0 || day.getDay() === 6;
    let n = weekend ? Math.floor(hash(key * 7) * 2.4) : 3 + Math.floor(hash(key * 11) * 7);
    if (i % 7 === 4 && hash(key * 3) > 0.6) n = Math.max(0, n - 4); // quieter Fridays
    const failed = !future && !weekend && hash(key * 19 + 1) > 0.955;
    days.push({ date: day, n: future ? null : n, failed, today: day.toDateString() === d0.toDateString() });
  }
  return days;
}

/** The last 100 deploys: 93 fine, 3 rolled back without an incident, 4 caused an incident (newest last). */
export function lastDeploys() {
  const out = Array.from({ length: 100 }, () => "ok");
  [17, 48, 81].forEach((i) => { out[i] = "rolled"; });
  [6, 39, 70, 99].forEach((i) => { out[i] = "incident"; });
  return out;
}

/** Minutes to restore service for the last 12 incidents (oldest first). */
export const RESTORE_MINUTES = [22, 9, 41, 14, 18, 128, 31, 12, 26, 58, 17, 35];

/** One slow request through the system, for the trace waterfall (ms). */
export const TRACE = [
  { name: "POST /checkout", svc: "edge", start: 0, end: 1288, depth: 0 },
  { name: "auth.verify", svc: "auth", start: 6, end: 41, depth: 1 },
  { name: "cart.load", svc: "cart", start: 43, end: 118, depth: 1 },
  { name: "inventory.reserve", svc: "inventory", start: 121, end: 884, depth: 1, slow: true },
  { name: "SELECT stock … ×23", svc: "inventory-db", start: 129, end: 861, depth: 2, culprit: true, note: "23 queries, one per cart line (N+1)" },
  { name: "payment.authorize", svc: "payments", start: 887, end: 1214, depth: 1 },
  { name: "card-gateway call", svc: "card-gateway", start: 902, end: 1198, depth: 2 },
  { name: "order.write", svc: "orders", start: 1216, end: 1270, depth: 1 },
  { name: "event.publish", svc: "bus", start: 1271, end: 1284, depth: 1 },
];

/** Third-party quotas used this hour (percent). */
export const QUOTAS = [
  { name: "card-gateway API", used: 72, limit: "40k calls/h" },
  { name: "geo-ip lookups", used: 94, limit: "10k calls/h" },
  { name: "fraud-score", used: 48, limit: "25k calls/h" },
  { name: "email-relay", used: 31, limit: "5k sends/h" },
];
