"""Categories: is each one rising, falling, or just noisy?"""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from ..analysis import Ledger
from ..config import CURRENCY as CUR
from ..cycles import cycle_label
from .theme import (BASELINE, CHART_CFG, FONT, INK, INK_2, MUTED, SERIES_1, styled,
                    y_range)

PERIODS = {"Last 3 cycles": 3, "Last 6 cycles": 6, "Last 12 cycles": 12, "All": None}


def period_pick(led: Ledger, key: str):
    """One time control, rendered the same way everywhere it appears."""
    label = st.radio("Period", list(PERIODS), index=1, horizontal=True,
                     label_visibility="collapsed", key=key)
    n = min(PERIODS[label] or len(led.complete), len(led.complete))
    return led.complete[-n:]


def render(led: Ledger):
    if len(led.complete) < 2:
        st.warning("Need at least two complete billing cycles.")
        return

    spend = led.spend
    period = period_pick(led, "cat_period")
    pdata = spend[spend["Month"].isin(period)]
    st.caption(f"{cycle_label(period[0])} – {cycle_label(period[-1])} · "
               f"{len(period)} complete cycle(s) · {CUR} {pdata['Amount'].sum():,.0f}")

    grid = (pdata.pivot_table(index="Month", columns="Category", values="Amount",
                              aggfunc="sum")
            .reindex(period).fillna(0))
    order = grid.mean().sort_values(ascending=False)

    # ── Rising / falling ──────────────────────────────────────────────────────
    # A category only counts as moving if the change clears its own volatility
    # AND is materially large: in a category that swings by hundreds between
    # cycles, a 50 rise is noise; in Fuel it would be real.
    st.subheader("Rising and falling")
    # Split at the midpoint so every cycle counts on one side or the other.
    mid = max(1, len(period) // 2)
    n_late, n_early = len(period) - mid, mid
    rows = []
    for c in order.index:
        s = grid[c]
        now, before = s.iloc[mid:].mean(), s.iloc[:mid].mean()
        noise, chg = s.std(), now - before
        if noise and abs(chg) >= max(15, noise * 0.75):
            trend = "▲ rising" if chg > 0 else "▼ falling"
        else:
            trend = "— steady"
        rows.append({
            "Category": c, f"{CUR} / cycle": round(float(order[c]), 1),
            "Recent": round(now, 1), "Was": round(before, 1),
            "Change": round(chg, 1), "Trend": trend,
            "Share": float(order[c] / order.sum() * 100) if order.sum() else 0.0,
        })
    tbl = pd.DataFrame(rows)
    st.dataframe(
        tbl, hide_index=True, width="stretch", height=38 + len(tbl) * 35,
        column_config={
            f"{CUR} / cycle": st.column_config.NumberColumn(format="%.0f"),
            "Recent": st.column_config.NumberColumn(
                f"Last {n_late}", format="%.0f",
                help=f"Average over the last {n_late} cycle(s) of the period"),
            "Was": st.column_config.NumberColumn(f"First {n_early}", format="%.0f"),
            "Change": st.column_config.NumberColumn(format="%+.0f"),
            "Share": st.column_config.ProgressColumn(
                "Share of spend", format="%.0f%%", min_value=0,
                max_value=max(float(tbl["Share"].max()), 1.0)),
        },
    )
    st.caption(f"“Steady” means the change is inside the category's own cycle-to-cycle "
               f"swing — not that nothing moved. Comparing the last {n_late} cycle(s) "
               f"against the first {n_early}.")

    st.divider()

    # ── Small multiples ───────────────────────────────────────────────────────
    # One panel per category on its own y-scale: the question is the shape of
    # each category, not how they compare in size.
    st.subheader("Category trends")
    st.caption("Each panel has its own vertical scale, so shapes are comparable but "
               f"heights are not. The figure beside each name is {CUR} per cycle.")

    cols_n = 4
    cats = list(order.index)
    rows_n = -(-len(cats) // cols_n)
    fig_sm = make_subplots(
        rows=rows_n, cols=cols_n, shared_xaxes=False,
        subplot_titles=[f"{c}  ·  {order[c]:,.0f}" for c in cats],
        vertical_spacing=0.13, horizontal_spacing=0.06,
    )
    labels = [cycle_label(m) for m in period]
    for i, c in enumerate(cats):
        r, cc = i // cols_n + 1, i % cols_n + 1
        fig_sm.add_trace(go.Bar(
            x=labels, y=grid[c].values,
            marker=dict(color=SERIES_1, cornerradius=2),
            hovertemplate=f"<b>{c}</b><br>%{{x}}<br>{CUR} %{{y:,.0f}}<extra></extra>",
        ), row=r, col=cc)
    fig_sm.update_layout(
        font=dict(family=FONT, size=11, color=INK_2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False, bargap=0.3,
        height=165 * rows_n, margin=dict(t=30, b=10, l=0, r=8),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=BASELINE,
                        font=dict(family=FONT, size=12, color=INK)),
    )
    fig_sm.update_xaxes(showticklabels=False, showgrid=False, zeroline=False,
                        showline=True, linecolor=BASELINE, linewidth=1)
    fig_sm.update_yaxes(showticklabels=False, showgrid=False, zeroline=False,
                        showline=False)
    for a in fig_sm.layout.annotations:
        a.font.size, a.font.color, a.xanchor, a.x = 11, INK_2, "left", a.x - 0.045
    st.plotly_chart(fig_sm, width="stretch", config=CHART_CFG)

    st.divider()

    # ── One category in detail ────────────────────────────────────────────────
    # Deliberately ignores the period selector: the question here is how a
    # category has moved over the whole history.
    st.subheader("One category in detail")
    sel = st.selectbox("Category", list(order.index), label_visibility="collapsed")
    sdata = spend[(spend["Category"] == sel) & spend["Month"].isin(led.complete)]
    st.caption(f"All {len(led.complete)} complete cycles — {cycle_label(led.complete[0])} "
               f"to {cycle_label(led.complete[-1])} — not the period selected above.")

    d1, d2 = st.columns([3, 2])
    with d1:
        s = sdata.groupby("Month")["Amount"].sum().reindex(led.complete).fillna(0)
        avg = s.mean()
        fig_one = go.Figure(go.Bar(
            x=[cycle_label(m) for m in led.complete], y=s.values,
            marker=dict(color=SERIES_1, cornerradius=4),
            hovertemplate=f"<b>%{{x}}</b><br>{CUR} %{{y:,.0f}}<extra></extra>",
        ))
        if len(s) <= 14:     # value labels only while there is room for them
            fig_one.update_traces(text=[f"{v:,.0f}" for v in s.values],
                                  textposition="outside",
                                  textfont=dict(color=INK_2, size=10))
        fig_one.add_hline(y=avg, line_color=MUTED, line_width=1,
                          annotation_text=f"avg {avg:,.0f}", annotation_position="right",
                          annotation_font=dict(color=MUTED, size=10))
        styled(fig_one, height=320)
        # The average label sits outside the plot on the right; leave room for it.
        fig_one.update_layout(margin=dict(t=8, b=0, l=0, r=58))
        fig_one.update_yaxes(tickformat=",d", title=CUR,
                             range=y_range(list(s.values) + [avg], 1.22))
        if len(s) > 24:      # long history: open on the last two years, scroll back
            fig_one.update_xaxes(rangeslider=dict(visible=True, thickness=0.08),
                                 range=[len(s) - 24.5, len(s) - 0.5])
        st.plotly_chart(fig_one, width="stretch", config=CHART_CFG)

    with d2:
        mr = (sdata.groupby("Merchant")["Amount"].sum()
              .sort_values(ascending=False).head(8).sort_values())
        fig_mr = go.Figure(go.Bar(
            x=mr.values, y=[m[:24] for m in mr.index], orientation="h",
            marker=dict(color=SERIES_1, cornerradius=3),
            text=[f"{v:,.0f}" for v in mr.values], textposition="outside",
            textfont=dict(color=INK_2, size=10),
            hovertemplate=f"<b>%{{y}}</b><br>{CUR} %{{x:,.0f}}<extra></extra>",
        ))
        styled(fig_mr, height=290, grid_y=False)
        fig_mr.update_xaxes(showticklabels=False, showline=False,
                            range=y_range(mr.values, 1.4))
        st.plotly_chart(fig_mr, width="stretch", config=CHART_CFG)
        st.caption(f"Top merchants · {sdata['Merchant'].nunique()} in total")

    # Merchant against cycle: read a row to see what drove a cycle, read a
    # column to see how one merchant has trended.
    st.markdown("**Merchant by cycle**")
    top_n = 8
    piv = (sdata.pivot_table(index="Month", columns="Merchant", values="Amount",
                             aggfunc="sum")
           .reindex(led.complete).fillna(0))
    if piv.empty or not len(piv.columns):
        st.info("No transactions in this category.")
    else:
        ranked = piv.sum().sort_values(ascending=False)
        keep = list(ranked.head(top_n).index)
        table = piv[keep].copy()
        if len(ranked) > top_n:
            table[f"Other ({len(ranked) - top_n})"] = piv[
                [c for c in piv.columns if c not in keep]].sum(axis=1)
        table.insert(0, "Total", piv.sum(axis=1))
        table.insert(0, "Cycle", [cycle_label(m) for m in table.index])
        table = table.iloc[::-1].reset_index(drop=True)          # newest first

        # Blank out zeros: an empty cell reads as "nothing here" far faster
        # than a field of 0s. Formatted to text because st.dataframe renders a
        # numeric blank as the word "None".
        for c in table.columns.drop("Cycle"):
            table[c] = [f"{v:,.0f}" if round(v) else "" for v in table[c]]
        st.dataframe(table, hide_index=True, width="stretch",
                     height=min(38 + len(table) * 35, 430))
        st.caption(f"{CUR} per cycle · top {min(top_n, len(ranked))} of {len(ranked)} "
                   f"merchants shown"
                   + (", the rest grouped as Other" if len(ranked) > top_n else "")
                   + ". Blank means no spend that cycle.")

    with st.expander(f"Every {sel} transaction "
                     f"({len(sdata)} · {CUR} {sdata['Amount'].sum():,.0f})"):
        det = pd.DataFrame({
            "Date":     sdata["Date"].dt.strftime("%d %b %Y"),
            "Cycle":    sdata["Month"].apply(cycle_label),
            "Merchant": sdata["Merchant"],
            CUR:        sdata["Amount"].round(0).astype(int),
        })
        st.dataframe(det.sort_values(CUR, ascending=False),
                     hide_index=True, width="stretch", height=340)
