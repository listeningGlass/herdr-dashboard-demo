"""Sample data for the terminal dashboard: a port of the desktop mod's data.js. Every number here is made up, on
purpose, and the screen says so. One model feeds every chart, so the charts agree with each other: the latency of
each region is a mixture of lognormal distributions, and the percentiles, the heatmap and the histogram are all read
off that same mixture.

The story (times relative to the anchor, the minute the demo first opened):
  - 2h10m ago  v4.18.0 ships to eu-west. A new N+1 query in POST /inventory/reserve makes about 3.4% of requests
               take ~830 ms. p99 jumps, p50 doesn't move, errors (timeouts) rise: eu-west burns its error budget
               fast enough to page. It is still going on.
  - 5h30m ago  the card-gateway payment provider degrades for 38 minutes (down for 4 of them). Everyone slows.
  - 10h ago    a planned maintenance window on inventory-db (30 minutes).
  - 17h ago    email-relay is down for 12 minutes (not on the checkout path).
"""

import calendar
import datetime as _dt
import math
from functools import lru_cache

import fmt
from fmt import clamp

DAY = 1440  # minutes
REGIONS = ["us-east", "eu-west", "ap-south"]
RANGES = {
    "1h": {"mins": 60, "step": 1, "label": "1 hour"},
    "6h": {"mins": 360, "step": 5, "label": "6 hours"},
    "24h": {"mins": 1440, "step": 15, "label": "24 hours"},
    "7d": {"mins": 10080, "step": 60, "label": "7 days"},
}
RANGE_ORDER = ["1h", "6h", "24h", "7d"]
SLO = {"availability": 99.9, "budget": 0.1, "latency_p99": 500}  # percent, percent, ms

BASE = {
    "us-east": {"rps": 820, "med": 74, "shift": 0, "key": 1},
    "eu-west": {"rps": 610, "med": 80, "shift": 5, "key": 2},
    "ap-south": {"rps": 240, "med": 92, "shift": 10.5, "key": 3},
}

# ---- deterministic noise (the same 32-bit integer hash as the desktop mod, so both draw the same numbers)


def _i32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


def _imul(a, b):
    return _i32((a & 0xFFFFFFFF) * (b & 0xFFFFFFFF))


def rhash(n):
    """A uniform number in [0, 1) from an integer."""
    t = _i32(int(n) + 0x6D2B79F5)
    t = _imul(t ^ ((t & 0xFFFFFFFF) >> 15), t | 1)
    t = _i32(t ^ (t + _imul(t ^ ((t & 0xFFFFFFFF) >> 7), t | 61)))
    return ((t ^ ((t & 0xFFFFFFFF) >> 14)) & 0xFFFFFFFF) / 4294967296


def _smooth(f):
    return f * f * (3 - 2 * f)


def vnoise(key, x):
    """Smooth value noise in [0, 1): `key` picks the stream, `x` is position (minutes / wavelength)."""
    i = math.floor(x)
    f = x - i
    a = rhash(key * 100003 + i)
    b = rhash(key * 100003 + i + 1)
    return a + (b - a) * _smooth(f)


_SQRT2 = math.sqrt(2)


def _phi(z):
    return 0.5 * (1 + math.erf(z / _SQRT2))


# ---- the story


class Story:
    def __init__(self, anchor):
        a = anchor
        self.anchor = a
        self.deploy = a - 130
        self.gateway = (a - 330, a - 292)
        self.gateway_down = (a - 318, a - 314)
        self.maint = (a - 600, a - 570)
        self.email = (a - 1020, a - 1008)
        self.deploys = [
            {"m": a - 1310, "version": "v4.17.2", "region": "all", "bad": False},
            {"m": a - 790, "version": "v4.17.3", "region": "all", "bad": False},
            {"m": a - 130, "version": "v4.18.0", "region": "eu-west", "bad": True},
        ]


def _inside(m, span):
    return span[0] <= m < span[1]


def _ramp(m, start, mins=6):
    return clamp((m - start) / mins, 0, 1)


@lru_cache(maxsize=65536)
def _clock(m):
    """(local hour as a fraction, JavaScript weekday) for a minute."""
    d = fmt.local(m)
    return d.hour + d.minute / 60, fmt.js_weekday(d)


def load(region, m):
    """Load factor 0.25..1 from the region's local time of day, lower at weekends."""
    b = BASE[region]
    hour, day = _clock(m)
    h = (hour + b["shift"] + 24) % 24
    weekend = 0.78 if day in (0, 6) else 1
    curve = (0.32 + 0.6 * math.exp(-((h - 15.5) ** 2) / (2 * 3.8 ** 2))
             + 0.14 * math.exp(-((h - 10) ** 2) / (2 * 1.6 ** 2)))
    return clamp(curve * weekend, 0.25, 1)


def rps(S, region, m):
    b = BASE[region]
    n = 1 + 0.06 * (vnoise(b["key"] * 11, m / 23) - 0.5) + 0.025 * (rhash(b["key"] * 7 + m * 13) - 0.5)
    return b["rps"] * load(region, m) * n


def latency_mix(S, region, m):
    """The latency distribution: weighted lognormal components (w, mu, s), natural log of ms."""
    b = BASE[region]
    L = load(region, m)
    med = b["med"] * (1 + 0.24 * L) * (1 + 0.08 * (vnoise(b["key"] * 3, m / 17) - 0.5))
    s = 0.6 + 0.06 * vnoise(b["key"] * 5, m / 41)
    extra = []
    if region == "eu-west" and m >= S.deploy:
        extra.append((0.034 * _ramp(m, S.deploy) * (0.9 + 0.2 * vnoise(9, m / 9)), math.log(830), 0.22))
    if _inside(m, S.gateway):
        extra.append((0.05 if _inside(m, S.gateway_down) else 0.022, math.log(1650), 0.25))
    rest = 1 - sum(c[0] for c in extra)
    return [(rest, math.log(med), s)] + extra


def cdf(mix, x):
    lx = math.log(max(x, 1e-6))
    return sum(w * _phi((lx - mu) / s) for w, mu, s in mix)


def _pdf_log(mix, lx):
    total = 0.0
    for w, mu, s in mix:
        z = (lx - mu) / s
        total += w * math.exp(-0.5 * z * z) / (s * 2.5066283)
    return total


_Z = {0.5: 0.0, 0.95: 1.6448536, 0.99: 2.3263479}


def quantile(mix, q):
    """The q-quantile of a mixture, in ms: exact for one component, else safeguarded Newton steps in log space."""
    if len(mix) == 1 and q in _Z:
        return math.exp(mix[0][1] + mix[0][2] * _Z[q])
    lo, hi = 0.0, math.log(30000)
    _, mu, s = mix[0]
    x = mu + s * _Z.get(q, 0)
    for _ in range(12):
        F = cdf(mix, math.exp(x)) - q
        if abs(F) < 2e-5:
            break
        if F < 0:
            lo = x
        else:
            hi = x
        f = _pdf_log(mix, x)
        nxt = x - F / f if f > 1e-9 else (lo + hi) / 2
        if not (lo < nxt < hi):
            nxt = (lo + hi) / 2
        x = nxt
    return math.exp(x)


def mass_between(mix, a, b):
    """Share of requests between a and b ms."""
    return cdf(mix, b) - (0 if a <= 0 else cdf(mix, a))


def err_pct(S, region, m):
    """Error rate, percent of requests."""
    b = BASE[region]
    e = 0.032 + 0.03 * vnoise(b["key"] * 7, m / 23)
    if rhash(b["key"] * 131 + m * 7) > 0.988:
        e += 0.12 * rhash(m * 3 + b["key"])
    if region == "eu-west" and m >= S.deploy:
        e += 1.62 * _ramp(m, S.deploy) * (0.85 + 0.3 * vnoise(11, m / 7))
    if _inside(m, S.gateway):
        e += 0.42 * (0.8 + 0.4 * vnoise(12, m / 5))
    if _inside(m, S.gateway_down):
        e += 2.1
    return e


def pool_pct(S, region, m):
    """Database connection pool, percent in use."""
    b = BASE[region]
    p = 34 + 36 * load(region, m) + 5 * (vnoise(b["key"] * 17, m / 13) - 0.5)
    if region == "eu-west" and m >= S.deploy:
        p += 19 * _ramp(m, S.deploy, 15)
    if _inside(m, S.gateway):
        p += 8
    return clamp(p, 0, 100)


def regions_of(region):
    return REGIONS if region == "all" else [region]


# ---- endpoints, hosts, dependencies and the fixed facts

ENDPOINTS = [
    {"id": "cart", "path": "GET /cart", "share": 0.29, "p99": 140, "slo": 300, "err": 0.02, "deploy": 0, "gateway": 0},
    {"id": "cart-items", "path": "POST /cart/items", "share": 0.16, "p99": 190, "slo": 300, "err": 0.03, "deploy": 0, "gateway": 0},
    {"id": "checkout", "path": "POST /checkout", "share": 0.09, "p99": 460, "slo": 800, "err": 0.05, "deploy": 540, "gateway": 420, "deploy_err": 2.6},
    {"id": "reserve", "path": "POST /inventory/reserve", "share": 0.08, "p99": 210, "slo": 400, "err": 0.03, "deploy": 700, "gateway": 0, "deploy_err": 3.4},
    {"id": "authorize", "path": "POST /payment/authorize", "share": 0.08, "p99": 640, "slo": 1200, "err": 0.06, "deploy": 40, "gateway": 900},
    {"id": "orders", "path": "GET /orders/{id}", "share": 0.21, "p99": 120, "slo": 250, "err": 0.02, "deploy": 0, "gateway": 0},
    {"id": "promo", "path": "POST /promo/validate", "share": 0.09, "p99": 265, "slo": 300, "err": 0.04, "deploy": -110, "gateway": 0},
]

HOSTS = [{"id": f"{r}-{i}", "region": r, "i": i} for r in REGIONS for i in (1, 2, 3, 4)]

DEPENDENCIES = [
    {"id": "card-gateway", "label": "card-gateway (payments)", "critical": True},
    {"id": "inventory-db", "label": "inventory-db", "critical": True},
    {"id": "fraud-score", "label": "fraud-score", "critical": True},
    {"id": "search", "label": "search", "critical": False},
    {"id": "email-relay", "label": "email-relay", "critical": False},
]

RESTORE_MINUTES = [22, 9, 41, 14, 18, 128, 31, 12, 26, 58, 17, 35]  # last 12 incidents, oldest first

TRACE = [  # one slow request through the system, for the trace waterfall (ms)
    {"name": "POST /checkout", "svc": "edge", "start": 0, "end": 1288, "depth": 0},
    {"name": "auth.verify", "svc": "auth", "start": 6, "end": 41, "depth": 1},
    {"name": "cart.load", "svc": "cart", "start": 43, "end": 118, "depth": 1},
    {"name": "inventory.reserve", "svc": "inventory", "start": 121, "end": 884, "depth": 1, "slow": True},
    {"name": "SELECT stock … ×23", "svc": "inventory-db", "start": 129, "end": 861, "depth": 2, "culprit": True,
     "note": "23 queries, one per cart line (N+1)"},
    {"name": "payment.authorize", "svc": "payments", "start": 887, "end": 1214, "depth": 1},
    {"name": "card-gateway call", "svc": "card-gateway", "start": 902, "end": 1198, "depth": 2},
    {"name": "order.write", "svc": "orders", "start": 1216, "end": 1270, "depth": 1},
    {"name": "event.publish", "svc": "bus", "start": 1271, "end": 1284, "depth": 1},
]

QUOTAS = [  # third-party quotas used this hour (percent)
    {"name": "card-gateway API", "used": 72, "limit": "40k calls/h"},
    {"name": "geo-ip lookups", "used": 94, "limit": "10k calls/h"},
    {"name": "fraud-score", "used": 48, "limit": "25k calls/h"},
    {"name": "email-relay", "used": 31, "limit": "5k sends/h"},
]

HEAT_BINS = [0, 50, 100, 200, 300, 500, 750, 1000, 1500, 2500, 5000]  # ms edges
HIST_EDGES = [i * 60 for i in range(25)]  # 0..1440 ms by 60; the last bin is 1440 and slower


class Data:
    """Everything the pages read, for one story. Values for a given minute never change, so they are kept; derived
    series are kept for the current minute only."""

    def __init__(self, anchor):
        self.S = Story(anchor)
        self._store = {}
        self._memo = {}
        self._memo_minute = None

    # -- caches

    def _cached(self, key, fn):
        v = self._store.get(key)
        if v is None:
            if len(self._store) > 300000:
                self._store.clear()
            v = fn()
            self._store[key] = v
        return v

    def memo(self, now, key, fn):
        if now != self._memo_minute:
            self._memo.clear()
            self._memo_minute = now
        v = self._memo.get(key)
        if v is None:
            v = fn()
            self._memo[key] = v
        return v

    # -- metrics

    def mix_at(self, region, m):
        rs = regions_of(region)
        if len(rs) == 1:
            return latency_mix(self.S, rs[0], m)
        weights = [rps(self.S, r, m) for r in rs]
        total = sum(weights)
        return [(w * weights[i] / total, mu, s) for i, r in enumerate(rs) for (w, mu, s) in latency_mix(self.S, r, m)]

    def _compute(self, metric, region, m):
        rs = regions_of(region)
        S = self.S
        if metric == "rps":
            return sum(rps(S, r, m) for r in rs)
        if metric in ("err", "pool"):
            f = err_pct if metric == "err" else pool_pct
            w = [rps(S, r, m) for r in rs]
            return sum(f(S, r, m) * w[i] for i, r in enumerate(rs)) / sum(w)
        q = {"p50": 0.5, "p95": 0.95, "p99": 0.99}[metric]
        return quantile(self.mix_at(region, m), q)

    def metric_at(self, metric, region, m):
        return self._cached(("m", metric, region, m), lambda: self._compute(metric, region, m))

    @staticmethod
    def buckets(now, rng):
        """Bucket start minutes for a range ending now (oldest first)."""
        mins, step = RANGES[rng]["mins"], RANGES[rng]["step"]
        n = round(mins / step)
        end = (now // step) * step
        return [end - (n - 1 - i) * step for i in range(n)]

    def series(self, now, metric, region, rng, offset=0):
        """A series over the range; each point samples the middle of its bucket."""
        def go():
            half = RANGES[rng]["step"] // 2
            return [self.metric_at(metric, region, m - offset + half) for m in self.buckets(now, rng)]
        return self.memo(now, ("s", metric, region, rng, offset), go)

    def spark_series(self, now, metric, region, rng, offset=0):
        """The same series with at most ~48 points (for sparklines): every k-th bucket, always the last."""
        def go():
            half = RANGES[rng]["step"] // 2
            allb = self.buckets(now, rng)
            k = max(1, math.ceil(len(allb) / 48))
            keep = [m for i, m in enumerate(allb) if (len(allb) - 1 - i) % k == 0]
            return [self.metric_at(metric, region, m - offset + half) for m in keep]
        return self.memo(now, ("sp", metric, region, rng, offset), go)

    def normal_band(self, now, metric, region, rng):
        """The normal range for each sparkline point: min and max of the same time on the previous four weeks."""
        def go():
            weeks = [self.spark_series(now, metric, region, rng, w * 7 * DAY) for w in (1, 2, 3, 4)]
            n = len(weeks[0])
            return {"lo": [min(s[i] for s in weeks) for i in range(n)], "hi": [max(s[i] for s in weeks) for i in range(n)]}
        return self.memo(now, ("b", metric, region, rng), go)

    def live_value(self, metric, region, now_s):
        """The reading right now, with a little movement every 5 seconds so the live view visibly ticks."""
        m = int(now_s // 60)
        base = self.metric_at(metric, region, m)
        wobble = 1 + 0.03 * (rhash(int(now_s // 5) * 31 + len(metric)) - 0.5)
        if metric == "pool":
            return clamp(base * (1 + (wobble - 1) * 0.3), 0, 100)
        return base * wobble

    def burn_rate(self, now, region, minutes):
        """Mean error rate over a window, as a multiple of the error budget."""
        def go():
            step = 10 if minutes > 720 else 2 if minutes > 60 else 1
            vals = [self.metric_at("err", region, m) for m in range(now - minutes, now, step)]
            return sum(vals) / len(vals) / SLO["budget"]
        return self.memo(now, ("burn", region, minutes), go)

    # -- latency heatmap and histogram

    def heatmap(self, now, region, rng):
        def go():
            step = RANGES[rng]["step"]
            cols = []
            for m in self.buckets(now, rng):
                mid = m + step // 2

                def col(mid=mid):
                    mix = self.mix_at(region, mid)
                    count = self.metric_at("rps", region, mid) * step * 60
                    return [count * mass_between(mix, a, HEAT_BINS[i + 1]) for i, a in enumerate(HEAT_BINS[:-1])]
                cols.append(self._cached(("heat", region, mid, step), col))
            return cols
        return self.memo(now, ("heat", region, rng), go)

    def histogram(self, now, region, offset=0):
        """Percent of requests in each 60 ms bin over the last hour."""
        def go():
            shares = [0.0] * len(HIST_EDGES)
            samples = 0
            for m in range(now - 60, now, 5):
                def col(m=m):
                    mix = self.mix_at(region, m - offset)
                    out = []
                    for i, a in enumerate(HIST_EDGES):
                        if i == len(HIST_EDGES) - 1:
                            out.append(1 - cdf(mix, a))
                        else:
                            out.append(mass_between(mix, a, HIST_EDGES[i + 1]))
                    return out
                for i, v in enumerate(self._cached(("hist", region, m - offset), col)):
                    shares[i] += v
                samples += 1
            return [s / samples * 100 for s in shares]
        return self.memo(now, ("hist", region, offset), go)

    # -- endpoints

    def _eu_share(self, region, m):
        if region == "eu-west":
            return 1
        if region != "all":
            return 0
        return rps(self.S, "eu-west", m) / sum(rps(self.S, r, m) for r in REGIONS)

    def endpoint_at(self, ep, region, m):
        S = self.S
        k = ENDPOINTS.index(ep) + 20
        rs = regions_of(region)
        L = sum(load(r, m) for r in rs) / len(rs)
        eu = self._eu_share(region, m) * (_ramp(m, S.deploy) if m >= S.deploy else 0)
        gw = 1 if _inside(m, S.gateway) else 0
        p99 = ep["p99"] * (1 + 0.2 * L) * (1 + 0.1 * (vnoise(k, m / 19) - 0.5)) + ep["deploy"] * eu + ep["gateway"] * gw
        err = ep["err"] * (0.8 + 0.4 * vnoise(k + 50, m / 29)) + ep.get("deploy_err", 0) * eu + (0.9 if gw and ep["gateway"] else 0)
        return {"rps": self.metric_at("rps", region, m) * ep["share"], "p99": p99, "err": err}

    def endpoint_series(self, now, ep, region, rng, field):
        def go():
            half = RANGES[rng]["step"] // 2
            return [self.endpoint_at(ep, region, m + half)[field] for m in self.buckets(now, rng)]
        return self.memo(now, ("ep", ep["id"], region, rng, field), go)

    # -- hosts

    def host_cpu(self, host, m):
        S = self.S
        k = HOSTS.index(host) + 60
        c = 20 + 46 * load(host["region"], m) + (host["i"] - 2.5) * 4 + 8 * (vnoise(k, m / 11) - 0.5)
        if host["id"] == "eu-west-3" and m >= S.deploy:
            c += 30 * _ramp(m, S.deploy, 10)
        elif host["region"] == "eu-west" and m >= S.deploy:
            c += 6 * _ramp(m, S.deploy, 10)
        return clamp(c, 1, 99)

    def host_series(self, now, host, rng):
        def go():
            half = RANGES[rng]["step"] // 2
            return [self.host_cpu(host, m + half) for m in self.buckets(now, rng)]
        return self.memo(now, ("host", host["id"], rng), go)

    def host_p99(self, host, m):
        """p99 of the host's region, nudged per host; the hot host is slowest."""
        base = self.metric_at("p99", host["region"], m)
        if host["id"] == "eu-west-3" and m >= self.S.deploy:
            return base * 1.35
        return base * (0.9 + 0.2 * rhash(HOSTS.index(host) * 97))

    # -- dependencies

    def dep_state(self, dep, m):
        S = self.S
        if dep["id"] == "card-gateway":
            return "down" if _inside(m, S.gateway_down) else "degraded" if _inside(m, S.gateway) else "ok"
        if dep["id"] == "inventory-db":
            return "maintenance" if _inside(m, S.maint) else "degraded" if m >= S.deploy + 20 else "ok"
        if dep["id"] == "email-relay":
            return "down" if _inside(m, S.email) else "ok"
        if dep["id"] == "fraud-score":
            return "degraded" if rhash((m // 7) * 5 + 3) > 0.997 else "ok"
        return "ok"

    def dep_runs(self, now, dep, rng):
        """Runs of equal state over the range: [{state, from, to}] in minutes."""
        def go():
            runs = []
            for m in range(now - RANGES[rng]["mins"], now):
                st = self.dep_state(dep, m)
                if runs and runs[-1]["state"] == st:
                    runs[-1]["to"] = m + 1
                else:
                    runs.append({"state": st, "from": m, "to": m + 1})
            return runs
        return self.memo(now, ("dep", dep["id"], rng), go)


# ---- longer windows (fixed, not affected by the time filter)


def budget_month(now_s):
    """Error budget burn-down for the calendar month: percent remaining at the end of each day so far."""
    d = _dt.datetime.fromtimestamp(now_s)
    today = d.day
    days_in_month = calendar.monthrange(d.year, d.month)[1]
    pattern = [2.1, 2.6, 1.9, 17.8, 2.4, 1.2, 1.0, 2.9, 3.6, 4.5, 2.2, 1.8, 2.7, 3.1]
    before = [pattern[i % len(pattern)] for i in range(today - 1)]
    total = sum(before) or 1
    scaled = [v / total * min(40, 8 * (today - 1)) for v in before]
    used = scaled + [22]
    remaining = []
    left = 100.0
    for u in used:
        left -= u
        remaining.append(left)
    recent = used[-3:]
    pace = sum(recent) / len(recent)
    days_left = left / pace
    runs_out = _dt.date(d.year, d.month, 1) + _dt.timedelta(days=today - 1 + math.ceil(days_left))
    return {"today": today, "days_in_month": days_in_month, "remaining": remaining, "used": used, "pace": pace,
            "days_left": days_left, "runs_out": runs_out, "month_name": fmt.MONTHS[d.month - 1],
            "same_month": runs_out.month == d.month and runs_out.year == d.year}


def daily_failures(now_s):
    """Failed checkouts per 10,000 attempts, one value per day for the last 30 days (today last)."""
    today = int(now_s // 60 // DAY)
    out = []
    for i in range(30):
        day = today - 29 + i
        v = 11.6 + 5.2 * (rhash(day * 37 + 5) - 0.5) + 2.4 * (rhash(day * 53 + 9) - 0.5)
        if 10 <= i <= 17:
            v += 2.8  # a sustained shift: eight days above the centre line
        if i == 29:
            v = 31.4  # today: the deploy
        out.append(round(v * 10) / 10)
    return out


def xmr(values):
    """XmR (process behavior chart) limits from a baseline (Wheeler: 2.66 and 3.268)."""
    mean = sum(values) / len(values)
    mrs = [abs(v - values[i]) for i, v in enumerate(values[1:])]
    mr_bar = sum(mrs) / len(mrs)
    return {"mean": mean, "mr_bar": mr_bar, "unpl": mean + 2.66 * mr_bar, "lnpl": max(0, mean - 2.66 * mr_bar),
            "url": 3.268 * mr_bar}


def deploy_calendar(now_s):
    """Deploys per day for the last 12 weeks, Monday-aligned columns, oldest first."""
    d0 = _dt.datetime.fromtimestamp(now_s).replace(hour=12, minute=0, second=0, microsecond=0)
    start = d0 - _dt.timedelta(days=d0.weekday() + 7 * 11)
    days = []
    for i in range(84):
        day = start + _dt.timedelta(days=i)
        future = day > d0
        key = int(day.timestamp() // 60 // DAY)
        weekend = day.weekday() >= 5
        n = math.floor(rhash(key * 7) * 2.4) if weekend else 3 + math.floor(rhash(key * 11) * 7)
        if i % 7 == 4 and rhash(key * 3) > 0.6:
            n = max(0, n - 4)  # quieter Fridays
        failed = (not future) and (not weekend) and rhash(key * 19 + 1) > 0.955
        days.append({"date": day, "n": None if future else n, "failed": failed, "today": day.date() == d0.date()})
    return days


def last_deploys():
    """The last 100 deploys: 93 fine, 3 rolled back without an incident, 4 caused an incident (newest last)."""
    out = ["ok"] * 100
    for i in (17, 48, 81):
        out[i] = "rolled"
    for i in (6, 39, 70, 99):
        out[i] = "incident"
    return out


# ---- what every view reads: the signals, the alerts and the likely cause


def _delta_text(now_v, last, delta):
    if delta >= 200:
        r = now_v / last
        return f"▲ {r:.{1 if r < 10 else 0}f}×"
    return f"{'▲' if delta >= 0 else '▼'} {abs(delta):.{1 if abs(delta) < 10 else 0}f}%"


def snapshot(D, now, now_s, region, rng):
    """The board's shared model: four golden-signal KPIs, alerts (global, worst first), recently resolved, the
    error budget and the likely cause."""
    S = D.S

    def burn(r, mins):
        return D.burn_rate(now, r, mins)

    def kpi(metric, label, short, f, up):
        series = D.spark_series(now, metric, region, rng)
        band = D.normal_band(now, metric, region, rng)
        now_v = D.live_value(metric, region, now_s)
        last = D.metric_at(metric, region, now - 7 * DAY)
        delta = (now_v - last) / last * 100
        bad = delta > 15 if up == "bad" else delta < -15 if up == "good" else abs(delta) > 25
        return {"metric": metric, "label": label, "short": short, "fmt": f, "series": series, "band": band,
                "now": now_v, "last": last, "delta": delta, "lo": band["lo"][-1], "hi": band["hi"][-1],
                "delta_text": _delta_text(now_v, last, delta), "delta_bad": bad, "level": None}

    p99 = kpi("p99", "p99 latency", "p99", fmt.ms, "bad")
    traffic = kpi("rps", "Traffic", "req/s", lambda v: f"{fmt.num(v)}/s", "neutral")
    err = kpi("err", "Errors", "errors", lambda v: fmt.pct(v, 2), "bad")
    pool = kpi("pool", "DB pool used", "pool", lambda v: fmt.pct(v, 0), "bad")

    def paging(r):
        return (burn(r, 60) >= 14.4 and burn(r, 5) >= 14.4) or (burn(r, 360) >= 6 and burn(r, 30) >= 6)

    regions = regions_of(region)
    p99["level"] = "warning" if p99["now"] > SLO["latency_p99"] else None
    if region != "all" and any(paging(r) for r in regions):
        err["level"] = "critical"
    elif burn(region, 60) >= 3:
        err["level"] = "warning"
    traffic["level"] = "warning" if traffic["now"] > traffic["hi"] * 1.25 or traffic["now"] < traffic["lo"] * 0.75 else None
    pool["level"] = "warning" if pool["now"] >= 80 else None

    # Alerts are global (not filtered): the attention list sits above the filters.
    alerts = []
    for r in REGIONS:
        if not paging(r):
            continue

        def find_onset(r=r):
            o = now
            while o > now - 720 and err_pct(S, r, o - 1) > 0.4:
                o -= 1
            return o
        onset = D.memo(now, ("onset", r), find_onset)
        b1, b5 = burn(r, 60), burn(r, 5)
        dep = next((d for d in S.deploys if d["m"] <= onset + 2 and onset - d["m"] < 30
                    and d["region"] in (r, "all")), None)
        since = f"Since {fmt.hm(onset)} ({fmt.ago(now - onset)})"
        if dep:
            since += f", {onset - dep['m']} min after {dep['version']} shipped to {dep['region']}"
        alerts.append({
            "level": "critical", "key": f"page-{r}", "region": r,
            "title": f"{r} is burning its error budget {b1:.1f}× too fast",
            "detail": (f"1 h burn {b1:.1f}×, 5 min burn {b5:.1f}× (pages at 14.4× on both). "
                       f"At this rate the month's budget lasts {max(1, round(720 / b1))} hours."),
            "since": since, "go": {"page": "latency", "region": r}})
    for r in REGIONS:
        p = pool_pct(S, r, now)
        if p >= 80:
            alerts.append({"level": "warning", "key": f"pool-{r}", "title": f"{r} database connection pool at {round(p)}%",
                           "detail": "Warning at 80%; requests queue at 100%. Rising since the last deploy.",
                           "since": "", "go": {"page": "capacity", "region": r}})
    for q in QUOTAS:
        if q["used"] >= 90:
            alerts.append({"level": "warning", "key": f"quota-{q['name']}",
                           "title": f"{q['name']} at {q['used']}% of its hourly quota",
                           "detail": f"Limit {q['limit']}. Lookups fail open above it.", "since": "",
                           "go": {"page": "capacity", "region": None}})
    db = D.dep_runs(now, DEPENDENCIES[1], "1h")
    if db and db[-1]["state"] == "degraded":
        alerts.append({"level": "warning", "key": "dep-db", "title": "inventory-db slower than normal",
                       "detail": "Query time up since the deploy; the slow trace shows 23 queries per checkout.",
                       "since": "", "go": {"page": "latency", "region": "eu-west"}})

    resolved = []
    if now >= S.gateway[1]:
        resolved.append({"title": f"card-gateway degraded for {S.gateway[1] - S.gateway[0]} min "
                                  f"(down for {S.gateway_down[1] - S.gateway_down[0]})",
                         "when": f"{fmt.hm(S.gateway[0])}–{fmt.hm(S.gateway[1])}, {fmt.ago(now - S.gateway[1])} ago"})
    if now >= S.email[1]:
        resolved.append({"title": "email-relay down for 12 min (not on the checkout path)",
                         "when": f"{fmt.hm(S.email[0])}–{fmt.hm(S.email[1])}"})

    page = next((a for a in alerts if a["level"] == "critical"), None)
    bad = next((d for d in S.deploys if d["bad"] and d["m"] <= now), None)
    cause = (f"{bad['version']} → {bad['region']} at {fmt.hm(bad['m'])} ({fmt.ago(now - bad['m'])} ago)"
             if page and bad else None)
    return {"region": region, "range": rng, "kpis": [p99, traffic, err, pool], "alerts": alerts, "resolved": resolved,
            "budget": budget_month(now_s), "cause": cause, "burn": burn, "page": page}
