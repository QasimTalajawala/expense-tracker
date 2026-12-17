"""Overview: where things stand, and what changed since last time."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ..analysis import Ledger, category_movers
from ..config import CURRENCY as CUR
from ..cycles import cycle_dates, cycle_label, cycle_progress
from ..store import monthly_cost
from .theme import (CHART_CFG, INK_2, MUTED, SERIES_1, DOWN, UP, band_chart, esc,
                    stat_tile, styled)


def render(led: Ledger, commitments: list, review_count: int, review_spend: float):
    if review_count:
        st.info(f"**{review_count} merchant{'s' if review_count != 1 else ''} "
                f"need{'s' if review_count == 1 else ''} a look** "
                f"({CUR} {review_spend:,.0f} of spending). Review them in **⚙️ Setup**.")

    if not led.complete:
        st.warning("Need at least one complete billing cycle.")
        return

    latest      = led.complete[-1]
    latest_tot  = float(led.cycle_totals[latest])
    last6       = led.complete[-6:]
    verdict     = ("above normal" if latest_tot > led.band_hi else
                   "below normal" if latest_tot < led.band_lo else "within normal")

    if led.inprogress:
        el, tot_d = cycle_progress(led.inprogress)
        st.caption(f"{cycle_label(led.inprogress)} is still open (day {el} of {tot_d}) and is "
                   f"excluded everywhere except the transaction list.")

    # Commitments are shown alongside the card, never folded into it: every
    # chart here is built from card statements, so mixing in a flat monthly
    # figure would corrupt the history.
    commit_mo = sum(monthly_cost(c) for c in commitments)

    cols = st.columns(4 if commit_mo else 3)
    with cols[0]:
        # Spell out the date range: a cycle is not the calendar month.
        stat_tile(f"Card · {cycle_label(latest)}", f"{CUR} {latest_tot:,.0f}",
                  f"{cycle_dates(latest)} · {verdict}")
    with cols[1]:
        stat_tile("Typical cycle · card", f"{CUR} {led.typical:,.0f}",
                  f"normal range {led.band_lo:,.0f}–{led.band_hi:,.0f}",
                  tip="Median and the middle half (25th–75th percentile) of your "
                      "complete cycles. Spending is a steady base plus occasional "
                      "travel, so a single average is a poor reference.")
    if commit_mo:
        with cols[2]:
            stat_tile("Fixed commitments", f"{CUR} {commit_mo:,.0f}",
                      ", ".join(c["name"] for c in commitments[:3])
                      + (" …" if len(commitments) > 3 else ""),
                      tip="Paid outside the card; set in Setup. Not included in any "
                          "category, chart or trend below.")
        with cols[3]:
            stat_tile("Typical month, all in", f"{CUR} {led.typical + commit_mo:,.0f}",
                      f"card {led.typical:,.0f} + fixed {commit_mo:,.0f}")
    else:
        with cols[2]:
            stat_tile(f"Last {len(last6)} cycles",
                      f"{CUR} {led.cycle_totals[last6].sum():,.0f}",
                      f"{CUR} {led.cycle_totals[last6].mean():,.0f} per cycle")

    st.divider()

    if commit_mo:
        with st.expander(f"What's in the {CUR} {commit_mo:,.0f} of fixed commitments"):
            cdf = pd.DataFrame([
                {"Commitment": c["name"], "Amount": c["amount"], "Billed": c["period"],
                 "Per month": round(monthly_cost(c), 2)}
                for c in sorted(commitments, key=monthly_cost, reverse=True)])
            st.dataframe(cdf, hide_index=True, width="stretch",
                         height=38 + len(cdf) * 35,
                         column_config={
                             "Amount": st.column_config.NumberColumn(format="%.0f"),
                             "Per month": st.column_config.NumberColumn(format="%.2f"),
                         })
            st.caption("Edit these in **⚙️ Setup**. They are added to the all-in total "
                       "above and kept out of the charts below, which come from card "
                       "statements only.")

    st.subheader("Spend per cycle")
    st.plotly_chart(band_chart(led, led.cycle_totals, height=320),
                    width="stretch", config=CHART_CFG)
    st.caption(f"Shaded band is your normal range, {CUR} "
               f"{led.band_lo:,.0f}–{led.band_hi:,.0f}. Refunds are netted off."
               + (" Pale bars are partial cycles, excluded from the band."
                  if led.partial else ""))

    st.divider()

    left, right = st.columns([3, 2])
    spend = led.spend

    with left:
        st.subheader(f"Where the money goes · last {len(last6)} cycles")
        cat6 = (spend[spend["Month"].isin(last6)]
                .groupby("Category")["Amount"].sum().sort_values() / len(last6))
        share = cat6 / cat6.sum() * 100
        fig_cat = go.Figure(go.Bar(
            x=cat6.values, y=cat6.index, orientation="h",
            marker=dict(color=SERIES_1, cornerradius=4),
            text=[f"{CUR} {v:,.0f}  ·  {s:.0f}%" for v, s in zip(cat6.values, share.values)],
            textposition="outside", textfont=dict(color=INK_2, size=11),
            hovertemplate=f"<b>%{{y}}</b><br>{CUR} %{{x:,.0f}} per cycle<extra></extra>",
        ))
        styled(fig_cat, height=max(340, len(cat6) * 30), grid_y=False)
        fig_cat.update_xaxes(showticklabels=False, showline=False,
                             range=[min(0, cat6.min() * 1.5), max(cat6.max() * 1.5, 1)])
        st.plotly_chart(fig_cat, width="stretch", config=CHART_CFG)
        st.caption(f"{CUR} per cycle, averaged over the period.")

    with right:
        st.subheader("What changed")
        movers = category_movers(spend, led.complete[-3:], led.complete[-6:-3], top_n=5)
        if movers.empty:
            st.info("Needs at least 6 complete cycles.")
        else:
            st.caption(f"Last 3 cycles vs the 3 before, {CUR} per cycle")
            for _, r in movers.iterrows():
                arrow = "▲" if r["Change"] > 0 else "▼"
                colr = UP if r["Change"] > 0 else DOWN
                st.markdown(
                    f"<div style='padding:9px 0;border-bottom:1px solid rgba(11,11,11,.06)'>"
                    f"<span style='font-weight:600'>{esc(r['Category'])}</span><br>"
                    f"<span style='color:{colr};font-weight:600'>{arrow} "
                    f"{r['Change']:+,.0f}</span> "
                    f"<span style='color:{MUTED}'>· now {r['Now']:,.0f} "
                    f"vs {r['Usual']:,.0f}</span>"
                    + (f"<br><span style='color:{MUTED};font-size:.85em'>"
                       f"↳ {esc(r['Driver'])} ({r['DriverChange']:+,.0f})</span>"
                       if r["Driver"] != "—" else "")
                    + "</div>", unsafe_allow_html=True)
