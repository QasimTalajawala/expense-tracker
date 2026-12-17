"""Transactions: search, delete, export, and bill verification."""

import plotly.graph_objects as go
import streamlit as st

from ..analysis import Ledger, settle_payments
from ..config import CURRENCY as CUR
from ..cycles import cycle_label
from ..store import Store
from . import state
from .theme import CHART_CFG, INK_2, SERIES_1, styled, y_range


def render(led: Ledger, store: Store):
    spend = led.spend
    q = st.text_input("Search", placeholder="e.g. lulu spar — space or comma separates terms",
                      label_visibility="collapsed")
    found = spend
    if q:
        terms = [t.strip().upper() for t in q.replace(",", " ").split() if t.strip()]
        hay = spend["Description"].str.upper() + " " + spend["Merchant"].str.upper()
        found = spend[hay.apply(lambda d: any(t in d for t in terms))]

        if not found.empty:
            fm = found.groupby("Month")["Amount"].sum()
            fig_q = go.Figure(go.Bar(
                x=[cycle_label(m) for m in fm.index], y=fm.values,
                marker=dict(color=SERIES_1, cornerradius=4),
                text=[f"{v:,.0f}" for v in fm.values], textposition="outside",
                textfont=dict(color=INK_2, size=10),
                hovertemplate=f"<b>%{{x}}</b><br>{CUR} %{{y:,.0f}}<extra></extra>"))
            styled(fig_q, height=270)
            fig_q.update_yaxes(tickformat=",d", title=CUR, range=y_range(fm.values, 1.2))
            st.plotly_chart(fig_q, width="stretch", config=CHART_CFG)
            st.caption(f"Spend per cycle matching “{' / '.join(terms)}” · "
                       f"{CUR} {found['Amount'].sum():,.0f} total")

    show = found.sort_values(["Date", "id"], ascending=False).reset_index(drop=True)
    table = show[["Date", "Merchant", "Description", "City", "Currency", "TxnAmount",
                  "Amount", "Category", "Flow"]].copy()
    table["Date"] = table["Date"].dt.strftime("%d %b %Y")
    table["Amount"] = table["Amount"].round(0).astype(int)
    table["Flow"] = table["Flow"].map({"charge": "", "refund": "refund"})
    table = table.rename(columns={"Amount": CUR, "Currency": "Txn ccy",
                                  "TxnAmount": "Txn amount", "Flow": "Note"})
    table.insert(0, "Delete", False)

    edited = st.data_editor(
        table,
        column_config={"Delete": st.column_config.CheckboxColumn(
            "🗑️", help="Tick rows to delete, then click Delete")},
        disabled=[c for c in table.columns if c != "Delete"],
        hide_index=True, width="stretch", height=420,
        key=f"txn_editor_{state.editor_generation()}",
    )
    n_refunds = int((show["Flow"] == "refund").sum())
    st.caption(f"{len(show)} transaction(s)"
               + (f", including {n_refunds} refund(s) shown as negative amounts"
                  if n_refunds else ""))

    n_sel = int(edited["Delete"].sum())
    b1, b2 = st.columns([2, 5])
    with b1:
        if st.button(f"Delete {n_sel} transaction{'s' if n_sel != 1 else ''}",
                     type="primary", disabled=(n_sel == 0)):
            store.delete_transactions(show.loc[edited["Delete"].values, "id"].tolist())
            state.flash("success", f"Deleted {n_sel} transaction(s).")
            state.bump_editors()
            st.rerun()
    with b2:
        st.download_button("Export CSV", table.drop(columns=["Delete"]).to_csv(index=False),
                           "expenses.csv", "text/csv")

    st.divider()

    st.subheader("Bill verification")
    st.caption("Each cycle's spending, net of refunds, against the payment that settled "
               "it. Payments post in the following cycle.")
    if led.payments.empty:
        st.info("No payment transactions found yet.")
        return
    recon = settle_payments(spend, led.payments)
    recon["Period"] = recon["Cycle"].apply(cycle_label)
    for c in ("Expenses", "Payment", "Difference"):
        recon[c] = recon[c].round(0).astype(int)
    st.dataframe(
        recon[["Period", "Expenses", "Payment", "Difference"]].rename(
            columns={"Expenses": f"Expenses ({CUR})", "Payment": f"Payment ({CUR})"}),
        hide_index=True, width="stretch", height=300,
        column_config={"Difference": st.column_config.NumberColumn(
            format="%+d", help="Payment − Expenses. Negative is an underpayment, "
                               "positive a credit.")})
