"""Trends: the overall shape, and what drives the swings."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ..analysis import Ledger, detect_trips
from ..config import CURRENCY as CUR
from ..cycles import cycle_label
from .theme import (BAND_FILL, CHART_CFG, INK_2, SERIES_1, SERIES_2, esc, stat_tile,
                    styled)


def render(led: Ledger):
    if len(led.complete) < 3:
        st.warning("Need at least three complete billing cycles.")
        return
    spend = led.spend

    st.subheader("Everyday base vs episodic spend")
    kd = (spend[spend["Month"].isin(led.complete)]
          .pivot_table(index="Month", columns="Kind", values="Amount", aggfunc="sum")
          .reindex(led.complete).fillna(0))
    klab = [cycle_label(m) for m in led.complete]

    # Volatility is measured from the loaded data rather than asserted.
    cv = {k: (kd[k].std() / kd[k].mean()) if k in kd and kd[k].mean() else 0
          for k in ("Everyday", "Episodic")}
    ratio = (cv["Episodic"] / cv["Everyday"]) if cv["Everyday"] else 0
    st.caption("Everyday is food, groceries, fuel and bills; episodic is travel and "
               "large one-off purchases."
               + (f" Across your {len(led.complete)} complete cycles the episodic half "
                  f"swings **{ratio:.1f}× more** than the everyday base, so most of the "
                  f"movement in your monthly total is the orange band."
                  if ratio > 1.1 else ""))

    fig_k = go.Figure()
    for name, colr in (("Everyday", SERIES_1), ("Episodic", SERIES_2)):
        if name in kd:
            fig_k.add_trace(go.Bar(
                x=klab, y=kd[name], name=name,
                marker=dict(color=colr, line=dict(color="#ffffff", width=2)),
                hovertemplate=f"<b>{name}</b><br>%{{x}}<br>{CUR} %{{y:,.0f}}<extra></extra>",
            ))
    styled(fig_k, height=330, legend=True)
    fig_k.update_layout(barmode="stack", bargap=0.3)
    fig_k.update_yaxes(tickformat=",d", title=CUR)
    st.plotly_chart(fig_k, width="stretch", config=CHART_CFG)

    s1, s2 = st.columns(2)
    for col, kind in ((s1, "Everyday"), (s2, "Episodic")):
        if kind in kd:
            v = kd[kind]
            with col:
                stat_tile(f"{kind} · typical cycle", f"{CUR} {v.median():,.0f}",
                          f"swings between {CUR} {v.min():,.0f} and {v.max():,.0f}")

    st.divider()

    st.subheader("Total with 3-cycle average")
    # Complete cycles only: a partial bar adds nothing to a trend view.
    d = led.cycle_totals[led.complete].reset_index()
    d.columns = ["Month", "Amount"]
    d["Label"] = d["Month"].apply(cycle_label)
    d["R3"] = d["Amount"].rolling(3, min_periods=1).mean()

    fig_r = go.Figure()
    fig_r.add_hrect(y0=led.band_lo, y1=led.band_hi, fillcolor=BAND_FILL, opacity=1,
                    line_width=0, layer="below")
    fig_r.add_trace(go.Bar(
        x=d["Label"], y=d["Amount"], name="Cycle total",
        marker=dict(color=SERIES_1, cornerradius=4),
        hovertemplate=f"<b>%{{x}}</b><br>{CUR} %{{y:,.0f}}<extra></extra>"))
    fig_r.add_trace(go.Scatter(
        x=d["Label"], y=d["R3"], name="3-cycle average", mode="lines",
        line=dict(color=SERIES_2, width=2),
        hovertemplate=f"3-cycle avg: {CUR} %{{y:,.0f}}<extra></extra>"))
    styled(fig_r, height=330, legend=True)
    fig_r.update_yaxes(tickformat=",d", title=CUR)
    st.plotly_chart(fig_r, width="stretch", config=CHART_CFG)
    st.caption("The shaded band is your normal range. Partial cycles are excluded.")

    st.divider()

    # ── Trips: the usual explanation for an episodic spike ────────────────────
    st.subheader("Trips")
    st.caption("Detected from clusters of spend at merchants abroad, on at least two "
               "separate days, including a flight, hotel or taxi. Online orders and "
               "subscriptions billed from overseas are ignored. Cost counts everything "
               "charged during the window, not just the Travel category.")
    trips = detect_trips(spend)
    if not trips:
        st.info("No trips detected.")
    else:
        td = pd.DataFrame(trips)
        td["When"] = (td["Start"].dt.strftime("%d %b %Y") + " – "
                      + td["End"].dt.strftime("%d %b %Y"))
        st.dataframe(
            td[["Trip", "When", "Days", "Total", "PerDay", "Txns"]].rename(
                columns={"Total": f"Total {CUR}", "PerDay": f"{CUR} / day"}),
            hide_index=True, width="stretch", height=38 + len(td) * 35,
            column_config={
                f"Total {CUR}": st.column_config.NumberColumn(format="%.0f"),
                f"{CUR} / day": st.column_config.NumberColumn(format="%.0f"),
            })
        st.caption(f"{len(td)} trip(s) · **{CUR} {td['Total'].sum():,.0f}** total · "
                   f"{td['Total'].sum() / spend['Amount'].sum() * 100:.0f}% of all spend")

    st.divider()

    # ── Recurring, started, stopped ───────────────────────────────────────────
    st.subheader("Merchants you keep paying")
    recent_done = led.complete[-6:]
    rd = spend[spend["Month"].isin(recent_done) & (spend["Type"] == "Recurring")]
    if rd.empty:
        st.info("Needs about six complete cycles.")
    else:
        pc = rd.groupby(["Merchant", "Month"])["Amount"].sum()
        agg = pc.groupby("Merchant").agg(Cycles="count", _m="mean", _s="std").fillna(0)
        agg[f"{CUR} / cycle"] = (pc.groupby("Merchant").sum() / len(recent_done)).round(1)
        agg["Amount"] = (agg["_s"] / agg["_m"]).apply(
            lambda c: "steady" if c <= 0.40 else "varies")
        agg = (agg[[f"{CUR} / cycle", "Cycles", "Amount"]]
               .sort_values(f"{CUR} / cycle", ascending=False).reset_index())
        agg["Cycles"] = agg["Cycles"].astype(int).astype(str) + f"/{len(recent_done)}"
        st.dataframe(agg, hide_index=True, width="stretch", height=38 + len(agg) * 35)
        st.caption(f"Seen in at least 4 of the last {len(recent_done)} cycles. Most are "
                   "**varies** — groceries and fuel: predictable that you'll spend, not "
                   "how much. Only the *steady* rows behave like fixed bills.")

    if len(led.complete) >= 4:
        recent_w, prior_w = led.complete[-3:], led.complete[:-3]
        src = led.charges[led.charges["Month"].isin(led.complete)]
        rm = set(src[src["Month"].isin(recent_w)]["Merchant"])
        pm = set(src[src["Month"].isin(prior_w)]["Merchant"])
        started = (src[src["Merchant"].isin(rm - pm) & src["Month"].isin(recent_w)]
                   .groupby("Merchant")["Amount"].sum()
                   .sort_values(ascending=False).head(6))
        est = src[src["Month"].isin(prior_w)].groupby("Merchant")["Month"].nunique()
        lap = [m for m in (pm - rm) if est.get(m, 0) >= max(3, len(prior_w) // 3)]
        lapsed = (src[src["Merchant"].isin(lap)].groupby("Merchant")["Amount"].sum()
                  .sort_values(ascending=False).head(6))

        g1, g2 = st.columns(2)
        with g1:
            st.markdown("**Started** — new in the last 3 cycles")
            if started.empty:
                st.caption("Nothing new.")
            for m, v in started.items():
                st.markdown(f"<div style='color:{INK_2};font-size:.85rem;padding:2px 0'>"
                            f"{esc(m)} · {CUR} {v:,.0f}</div>", unsafe_allow_html=True)
        with g2:
            st.markdown("**Stopped** — was a habit, now gone")
            if lapsed.empty:
                st.caption("Nothing stopped.")
            for m, v in lapsed.items():
                last = src[src["Merchant"] == m]["Month"].max()
                st.markdown(f"<div style='color:{INK_2};font-size:.85rem;padding:2px 0'>"
                            f"{esc(m)} · was {CUR} {v:,.0f}, last seen "
                            f"{cycle_label(last)}</div>", unsafe_allow_html=True)
