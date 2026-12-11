// Dashboard demo: a service-health board (a pane) and a floating monitor (a window), both drawn with Herdr's native
// toolkit to show what a dashboard mod can do. All data is sample data from ./data.js and says so on screen.
//
//   Board:   tab.new {mod: "dash-demo", props: {view: "board"}}   (palette: "Dashboard demo: service board")
//   Monitor: mod.open {name: "dash-demo"} or the board's "Pop out monitor" button (a window you can drag anywhere)

import { View, div } from "gpui-kit";
import { h_flex, v_flex } from "gpui-base";
import { props, shared, setShared, openOverlay, closeOverlay, run, window as herdrWindow } from "herdr";
import * as D from "./data.js";
import { pal, kids, txt, fmtMs, fmtNum, fmtPct, fmtClock, tint, statusChip, statusMark, sparkline, STATUS_ICON } from "./charts.js";
import { btn, segmented } from "./ui.js";
import { overview, latency, capacity, reliability, guidePage, model } from "./pages.js";

const KEY = "dash-demo";
const PAGES = [["overview", "Overview"], ["latency", "Latency"], ["capacity", "Capacity"], ["reliability", "Reliability"], ["guide", "Chart guide"]];

export default class DashDemo extends View {
  init(p, cx) {
    const pr = { ...(props() || {}), ...(p || {}) };
    this.view = pr.view === "board" ? "board" : pr.view === "monitor" || pr.overlay ? "monitor" : "board";
    const startPage = ["overview", "latency", "capacity", "reliability", "guide"].includes(pr.page) ? pr.page : "overview";
    this.s = { page: startPage, range: "24h", region: "all", hover: {}, tables: {}, sort: "status", expanded: null, names: true, paused: false, compact: false };
    this.width = 1200;
    this.nowMs = Date.now();
    // One story for every copy: the board and the monitor agree on when the bad deploy happened.
    const nowMin = Math.floor(this.nowMs / D.MIN);
    const st = shared(KEY);
    if (!st || typeof st.anchor !== "number" || nowMin - st.anchor > 720 || st.anchor > nowMin) setShared(KEY, { anchor: nowMin, acked: false });
    cx.timer.every(5000, (cx) => {
      if (this.s.paused || herdrWindow()?.visible === false) return;
      this.nowMs = Date.now();
      cx.notify();
    });
  }

  /** Acknowledge the page: the pulsing stops everywhere (board and monitor); the alert stays until it clears. */
  ack() { setShared(KEY, { ...(shared(KEY) || {}), acked: true }); }

  story() {
    const st = shared(KEY);
    const anchor = st && typeof st.anchor === "number" ? st.anchor : Math.floor(this.nowMs / D.MIN);
    if (!this._story || this._story.anchor !== anchor) this._story = D.makeStory(anchor);
    return this._story;
  }

  ui(cx) {
    const c = pal();
    const S = this.story();
    const now = Math.floor(this.nowMs / D.MIN);
    const acked = !!shared(KEY)?.acked;
    return { c, S, now, nowMs: this.nowMs, s: this.s, acked, width: this.width, view: this };
  }

  render(cx) {
    const ui = this.ui(cx);
    const attempt = () => {
      D.frame(5);
      try { return this.view === "monitor" ? this.monitor(ui) : this.board(ui); }
      catch (e) { if (e === D.INCOMPLETE) return null; throw e; }
      finally { D.frameDone(); }
    };
    const t0 = Date.now();
    const el = attempt();
    if (el) { this.good = { page: this.s.page, range: this.s.range, region: this.s.region, nowMs: this.nowMs }; return el; }
    // Not everything is computed yet: render again in a moment (each pass fills more of the store), and meanwhile
    // show the last complete view, dimmed, so the page never flashes empty ("refetch keeps the frame").
    cx.timer.after(1, (cx) => cx.notify());
    if (this.good && this.view === "board" && Date.now() - t0 < 16) {
      const now = { page: this.s.page, range: this.s.range, region: this.s.region, nowMs: this.nowMs };
      Object.assign(this.s, { page: this.good.page, range: this.good.range, region: this.good.region });
      this.nowMs = this.good.nowMs;
      const old = attempt();
      Object.assign(this.s, { page: now.page, range: now.range, region: now.region });
      this.nowMs = now.nowMs;
      if (old) return old.opacity(0.55);
    }
    return this.loading(ui);
  }

  loading(ui) {
    const { c } = ui;
    const note = txt("Preparing sample data…", c.sub, 12).loop("opacity", { from: 0.4, to: 1, period: 1200 });
    if (this.view === "monitor") return v_flex().id("mon").w(384).h(120).bg(c.card).items_center().justify_center().child(note);
    return v_flex().id("root").size_full().bg(c.page).items_center().justify_center().child(note);
  }

  // ---------------------------------------------------------------- board

  board(ui) {
    const { c, s } = ui;
    const cols = this.width >= 1380 ? 3 : this.width >= 880 ? 2 : 1;
    ui.cols = cols;
    const page = { overview, latency, capacity, reliability, guide: guidePage }[s.page](ui);
    return v_flex().id("root").size_full().bg(c.page)
      .on_size_change((size, cx) => { if (Math.abs(size.width - this.width) > 4) { this.width = size.width; cx.notify(); } })
      .child(this.header(ui))
      .child(v_flex().id("scroll").flex_1().min_h(0).overflow_y_scrollbar().child(v_flex().p(16).pt(12).gap(12).child(page)));
  }

  header(ui) {
    const { c, s } = ui;
    const set = (patch) => (e, cx) => { Object.assign(s, patch); cx.notify(); };
    const time = fmtClock(ui.nowMs, true);
    const pop = (e, cx) => openOverlay({ mod: KEY, kind: "window", key: "dash-demo-monitor", width: 384, props: { view: "monitor" } });
    return v_flex().flex_none().bg(c.t.chrome).border_b(1).border_color(c.t.border).px(16).pt(12).gap(10)
      .child(h_flex().gap(10).items_center().justify_between()
        .child(h_flex().gap(10).items_center().min_w(0)
          .child(txt("checkout-api", c.text, 17).font_semibold())
          .child(txt("Service health", c.sub, 13))
          .child(h_flex().h(20).px(7).items_center().rounded(4).border_1().border_color(c.status.warning).child(txt("SAMPLE DATA", c.status.warning, 10.5).font_semibold()))
          .child(txt("On call: payments primary", c.faint, 11.5)))
        .child(h_flex().gap(6).items_center().flex_none()
          .child(txt(s.paused ? `Paused at ${time}` : `Updated ${time}`, c.faint, 11.5).font_family("Geist Mono"))
          .child(btn("pause", s.paused ? "Resume" : "Pause", (e, cx) => { s.paused = !s.paused; this.nowMs = Date.now(); cx.notify(); }, c, { tip: "Stop the numbers moving while you look closely" }))
          .child(btn("names", s.names ? "Chart names: on" : "Chart names: off", set({ names: !s.names }), c, { tip: "Show which kind of chart each card uses" }))
          .child(btn("pop", "Pop out monitor", pop, c, { tip: "Open the small always-on monitor as a floating window" }))))
      .child(h_flex().gap(2).children(PAGES.map(([id, label]) =>
        h_flex().id(`page-${id}`).h(32).px(12).items_center().text_size(13).cursor_pointer()
          .border_b(2).border_color(s.page === id ? c.t.accent : "#00000000")
          .text_color(s.page === id ? c.text : c.sub).hover((st) => st.text_color(c.text))
          .on_click(set({ page: id, hover: {} })).child(label))));
  }

  // ---------------------------------------------------------------- monitor (floating window)

  monitor(ui) {
    const { c, S, now, s } = ui;
    const m = model(ui);
    const close = (e, cx) => { const id = props()?.overlay; if (id) closeOverlay(id); };
    const ack = () => this.ack();
    const page = m.alerts.find((a) => a.level === "critical");
    const head = h_flex().gap(8).items_center().justify_between().px(12).py(9).border_b(1).border_color(c.t.border)
      .child(h_flex().gap(8).items_center().min_w(0)
        .child(txt("checkout-api", c.text, 13).font_semibold())
        .child(h_flex().h(17).px(5).items_center().rounded(3).border_1().border_color(c.status.warning).child(txt("SAMPLE", c.status.warning, 9.5).font_semibold())))
      .child(h_flex().gap(4).items_center()
        .child(btn("compact", s.compact ? "Expand" : "Compact", (e, cx) => { s.compact = !s.compact; cx.notify(); }, c, { quiet: true, stopPress: true }))
        .child(btn("open-board", "Board", () => run("tab.new", { mod: KEY, name: "Dashboard demo", props: { view: "board" } }), c, { quiet: true, stopPress: true, tip: "Open the full board in a new tab" }))
        .child(btn("close", "✕", close, c, { quiet: true, stopPress: true, tip: "Close" })));

    const signals = m.kpis;
    if (s.compact) {
      return v_flex().id("mon").w(384).bg(c.card).child(head)
        .child(h_flex().px(12).py(8).gap(12).flex_wrap().children(signals.map((k) =>
          h_flex().gap(4).items_center()
            .when(k.level, (el) => el.child(statusMark(k.level, c, 10)))
            .child(txt(k.short, c.sub, 11))
            .child(txt(k.fmt(k.now), k.level ? c.text : c.sub, 12).font_semibold()))));
    }
    const banner = page
      ? h_flex().id("banner").gap(10).items_center().px(12).py(9).bg(tint(c.status.critical, "26")).border_b(1).border_color(c.t.border)
        .child(statusChip("critical", c).when(!ui.acked, (el) => el.loop("opacity", { from: 0.45, to: 1, period: 1400 })))
        .child(v_flex().flex_1().min_w(0).gap(1)
          .child(txt(page.title, c.text, 12).font_semibold())
          .child(txt(page.since, c.sub, 11)))
        .when(!ui.acked, (el) => el.child(btn("ack", "Acknowledge", ack, c, { stopPress: true, tip: "Stop the pulsing; the alert stays until it clears" })))
      : h_flex().px(12).py(9).gap(8).items_center().border_b(1).border_color(c.t.border).child(txt("✓", c.sub, 12)).child(txt("Nothing needs you. All signals inside their normal range.", c.sub, 12));

    const rows = signals.map((k) => h_flex().gap(10).items_center().px(12).py(7)
      .when(k.level, (el) => el.bg(tint(c.status[k.level], "12")))
      .child(v_flex().w(92).flex_none().gap(1)
        .child(h_flex().gap(4).items_center().when(k.level, (el) => el.child(statusMark(k.level, c, 10))).child(txt(k.label, c.sub, 11.5)))
        .child(txt(k.fmt(k.now), k.level ? c.text : c.sub, 16).font_semibold()))
      .child(div().flex_1().min_w(0).child(sparkline(k.series, c, { band: k.band, h: 30, emphasis: !!k.level })))
      .child(v_flex().w(64).flex_none().items_end().gap(1)
        .child(txt(k.deltaText, k.deltaBad ? c.text : c.sub, 11).font_medium())
        .child(txt("vs last wk", c.faint, 10))));

    const cause = m.cause;
    return v_flex().id("mon").w(384).bg(c.card).child(head).child(banner)
      .child(v_flex().py(4).children(rows))
      .child(v_flex().px(12).py(10).gap(6).border_t(1).border_color(c.t.border)
        .child(h_flex().justify_between().child(txt("Error budget left this month", c.sub, 11.5)).child(txt(`${Math.round(m.budget.remaining[m.budget.remaining.length - 1])}%`, c.text, 12).font_semibold()))
        .child(sparklineBudget(m.budget, c)))
      .when(cause, (el) => el.child(h_flex().px(12).py(9).gap(6).border_t(1).border_color(c.t.border).child(txt("Likely cause:", c.sub, 11.5)).child(txt(cause, c.text, 11.5))))
      .child(h_flex().px(12).pb(9).child(txt("Last 24 hours, all regions · shaded band = normal for this time of week", c.faint, 10.5)));
  }
}

/** A tiny bullet: budget remaining (bar) against the even pace (tick). */
function sparklineBudget(b, c) {
  const left = b.remaining[b.remaining.length - 1];
  const even = 100 - (b.today / b.daysInMonth) * 100;
  return div().relative().h(10).w_full().rounded(2).bg(c.dark ? "#ffffff12" : "#00000010")
    .child(div().absolute().left(0).top(2).h(6).rounded(2).w(`${Math.max(0, left)}%`).bg(left < even ? c.status.warning : c.text))
    .child(div().absolute().left(`${even}%`).ml(-1).top(0).h_full().w(2).bg(c.text).tooltip(`Even pace would leave ${Math.round(even)}% today`));
}
