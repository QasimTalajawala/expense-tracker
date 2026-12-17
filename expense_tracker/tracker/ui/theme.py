"""Shared visual system: palette, chart chrome, stat tiles and page CSS.

Categorical hues are assigned in fixed order and never cycled. With 17
categories that is well past an 8-slot limit, so category identity is carried
by axis labels and small multiples rather than by hue: ranked bars use one
colour, and only genuine two-series charts spend a second.
"""

import html

import plotly.graph_objects as go
import streamlit as st

from ..config import CURRENCY as CUR
from ..cycles import cycle_label

SERIES_1  = "#2a78d6"   # blue   — default single series
SERIES_2  = "#eb6834"   # orange — second series only
INK       = "#0b0b0b"
INK_2     = "#52514e"
MUTED     = "#898781"
GRID      = "#e1e0d9"
BASELINE  = "#c3c2b7"
BAND_FILL = "#e8e7e1"
UP, DOWN  = "#d03b3b", "#0ca30c"   # polarity, always paired with an arrow + word
FONT      = "system-ui, -apple-system, 'Segoe UI', sans-serif"

# The Plotly toolbar overlays the top-right of every plot on hover, covering
# labels. Nothing here needs pan or zoom, so it is switched off.
CHART_CFG = {"displayModeBar": False, "displaylogo": False}


def esc(s) -> str:
    """Escape text going into hand-written HTML (merchant names come from statements)."""
    return html.escape(str(s))


def stat_tile(label, value, sub="", tip=""):
    """A stat tile with its sub-line inside the card.

    st.metric can't do this: its only sub-line slot is `delta`, which always
    stamps an arrow, and these sub-lines are descriptions rather than changes.
    """
    t = f' title="{esc(tip)}"' if tip else ""
    st.markdown(
        f'<div{t} style="background:#fcfcfb;border:1px solid rgba(11,11,11,.08);'
        f'border-radius:10px;padding:14px 16px 12px;height:100%">'
        f'<div style="color:{MUTED};font-size:.71rem;text-transform:uppercase;'
        f'letter-spacing:.05em;font-weight:600">{esc(label)}</div>'
        f'<div style="color:{INK};font-size:1.5rem;font-weight:600;'
        f'line-height:1.45;margin:3px 0 1px">{esc(value)}</div>'
        f'<div style="color:{MUTED};font-size:.79rem">{esc(sub)}</div>'
        f'</div>', unsafe_allow_html=True)


def styled(fig, height=280, grid_y=True, legend=False):
    """Shared chart chrome: hairline axes, recessive grid, no frame."""
    fig.update_layout(
        font=dict(family=FONT, size=12, color=INK_2),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        height=height,
        margin=dict(t=8, b=0, l=0, r=8),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02,
                    xanchor="left", x=0, title="",
                    font=dict(size=11, color=INK_2)),
        hoverlabel=dict(bgcolor="#ffffff", bordercolor=BASELINE,
                        font=dict(family=FONT, size=12, color=INK)),
        bargap=0.28,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, showline=True,
                     linecolor=BASELINE, linewidth=1,
                     tickfont=dict(color=MUTED, size=11), title="")
    fig.update_yaxes(showgrid=grid_y, gridcolor=GRID, gridwidth=1,
                     zeroline=False, showline=False,
                     tickfont=dict(color=MUTED, size=11))
    return fig


def y_range(values, headroom=1.18):
    """Axis range that leaves room for outside labels and still shows a
    negative bar (a cycle where refunds outweighed spending)."""
    lo, hi = float(min(values, default=0)), float(max(values, default=0))
    return [min(0.0, lo * headroom), max(hi * headroom, 1.0)]


def band_chart(ledger, totals, height=300):
    """Cycle totals as one-colour bars against the shaded normal range.

    The band does the interpretation, so the bars stay a single hue.
    """
    d = totals.reset_index()
    d.columns = ["Month", "Amount"]
    d["Label"] = d["Month"].apply(cycle_label)
    d["Done"] = d["Month"].isin(ledger.complete)

    # Direct-label selectively: the extremes and the latest, from complete
    # cycles only — a partial cycle is always the minimum.
    dc = d[d["Done"]]
    keep = ({dc["Amount"].idxmax(), dc["Amount"].idxmin(), dc.index[-1]}
            if not dc.empty else set())
    d["Tag"] = [f"{v:,.0f}" if i in keep else "" for i, v in d["Amount"].items()]

    fig = go.Figure()
    if ledger.band_hi:
        fig.add_hrect(y0=ledger.band_lo, y1=ledger.band_hi, fillcolor=BAND_FILL,
                      opacity=1, line_width=0, layer="below")
    fig.add_trace(go.Bar(
        x=d["Label"], y=d["Amount"],
        marker=dict(color=[SERIES_1 if k else BAND_FILL for k in d["Done"]],
                    cornerradius=4),
        text=d["Tag"], textposition="outside",
        textfont=dict(color=INK_2, size=11),
        customdata=d["Done"].map({True: "complete", False: "partial cycle"}),
        hovertemplate=f"<b>%{{x}}</b><br>{CUR} %{{y:,.0f}}<br>%{{customdata}}<extra></extra>",
    ))
    styled(fig, height=height)
    fig.update_yaxes(tickformat=",d", title=CUR, range=y_range(d["Amount"]))
    return fig


PAGE_CSS = f"""<style>
  .block-container {{padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1350px;}}
  h1 {{font-size: 1.65rem !important; font-weight: 650 !important;
       letter-spacing: -.02em; margin-bottom: .2rem;}}
  h2 {{font-size: 1.15rem !important; font-weight: 620 !important;
       letter-spacing: -.01em; margin-top: .4rem;}}
  h3 {{font-size: .98rem !important; font-weight: 600 !important;}}
  [data-testid="stMetric"] {{
      background: #fcfcfb; border: 1px solid rgba(11,11,11,.08);
      border-radius: 10px; padding: 14px 16px 12px;
  }}
  [data-testid="stMetricLabel"] p {{
      color: {MUTED} !important; font-size: .72rem !important;
      text-transform: uppercase; letter-spacing: .05em; font-weight: 600;
  }}
  [data-testid="stMetricValue"] {{
      font-size: 1.45rem !important; font-weight: 600 !important; color: {INK};
  }}
  [data-testid="stMetricDelta"] {{font-size: .78rem !important;}}
  button[role="tab"] {{font-weight: 560 !important; font-size: .95rem !important;}}
  [data-testid="stCaptionContainer"] p {{color: {MUTED}; font-size: .8rem;}}
  hr {{margin: 1.6rem 0 1.2rem; border-color: rgba(11,11,11,.07);}}
  [data-testid="stSidebar"] {{border-right: 1px solid rgba(11,11,11,.07);}}
</style>"""
