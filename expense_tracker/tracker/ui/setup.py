"""Setup: merchants to review, every merchant's category, and fixed commitments."""

import pandas as pd
import streamlit as st

from .. import llm
from ..analysis import Ledger
from ..categories import CATEGORIES
from ..classify import SOURCE_LABEL, merchant_table
from ..config import CURRENCY as CUR
from ..store import monthly_cost
from . import state


def _decision_rows(merchants: pd.DataFrame, edited: pd.DataFrame) -> list[dict]:
    """One user decision per raw description behind each edited merchant row."""
    rows = []
    for i, r in edited.iterrows():
        name = str(r["Merchant"] or "").strip() or merchants.loc[i, "Merchant"]
        for desc in merchants.loc[i, "Descriptions"]:
            rows.append({"description": desc, "merchant": name, "category": r["Category"]})
    return rows


def render(led: Ledger, session: state.Session):
    store = session.view
    merchants = merchant_table(led.spend)
    gen = state.editor_generation()

    if session.demo:
        st.caption("You're looking at sample data: changes here last until you close the "
                   "tab and never touch your own data.")

    # ── Merchants to review ───────────────────────────────────────────────────
    st.subheader("Merchants to review")
    _claude_controls(led, session)

    review = merchants[merchants["NeedsReview"]].reset_index(drop=True)
    if review.empty:
        st.success("✅ Nothing to review: every merchant has a confident category.")
    else:
        st.caption("Claude wasn't sure about these, no rule matched them, or their "
                   "statement descriptions disagree. Fix the category if needed and "
                   "confirm; untick any you want to leave for later. Renaming a "
                   "merchant to an existing name merges the two.")
        rv = review[["Merchant", "Category", "Spend", "Txns", "Why"]].copy()
        rv.insert(0, "Confirm", True)
        edited = st.data_editor(
            rv, hide_index=True, width="stretch", key=f"review_{gen}",
            disabled=["Spend", "Txns", "Why"],
            column_config={
                "Confirm":  st.column_config.CheckboxColumn("✓", width="small"),
                "Merchant": st.column_config.TextColumn(width="medium"),
                "Category": st.column_config.SelectboxColumn(options=CATEGORIES,
                                                             required=True),
                "Spend":    st.column_config.NumberColumn(CUR, format="%.0f"),
                "Txns":     st.column_config.NumberColumn(format="%d"),
                "Why":      st.column_config.TextColumn("Why it's here", width="large"),
            },
        )
        chosen = edited[edited["Confirm"]]
        if st.button(f"Confirm {len(chosen)} merchant{'s' if len(chosen) != 1 else ''}",
                     type="primary", disabled=chosen.empty):
            store.save_user_decisions(_decision_rows(review, chosen))
            state.flash("success", f"Saved {len(chosen)} merchant(s).")
            state.bump_editors()
            st.rerun()

    st.divider()

    # ── All merchants ─────────────────────────────────────────────────────────
    st.subheader("All merchants")
    st.caption("Change any merchant's category or name. Your choices apply to all its "
               "past and future transactions and are never overwritten by Claude.")
    q = st.text_input("Find a merchant", placeholder="Search by name or statement text",
                      label_visibility="collapsed")
    allm = merchants.sort_values("Spend", ascending=False).reset_index(drop=True)
    if q:
        ql = q.lower()
        allm = allm[allm["Merchant"].str.lower().str.contains(ql, regex=False)
                    | allm["Descriptions"].apply(
                        lambda ds: any(ql in d.lower() for d in ds))].reset_index(drop=True)
    view = allm[["Merchant", "Category", "Spend", "Txns"]].copy()
    view["Decided by"] = allm["Source"].map(SOURCE_LABEL)
    edited_all = st.data_editor(
        view, hide_index=True, width="stretch", height=min(38 + len(view) * 35, 460),
        key=f"all_merchants_{gen}_{q}", disabled=["Spend", "Txns", "Decided by"],
        column_config={
            "Category": st.column_config.SelectboxColumn(options=CATEGORIES, required=True),
            "Spend":    st.column_config.NumberColumn(CUR, format="%.0f"),
            "Txns":     st.column_config.NumberColumn(format="%d"),
        },
    )
    changed = edited_all[(edited_all["Category"] != view["Category"])
                         | (edited_all["Merchant"].fillna("").str.strip()
                            != view["Merchant"])]
    c1, c2 = st.columns([2, 5])
    with c1:
        if st.button(f"Save {len(changed)} change{'s' if len(changed) != 1 else ''}",
                     type="primary", disabled=changed.empty, key="save_all"):
            store.save_user_decisions(_decision_rows(allm, changed))
            state.flash("success", f"Saved {len(changed)} merchant change(s).")
            state.bump_editors()
            st.rerun()
    with c2:
        n_user = int((store.decisions()["source"] == "user").sum())
        if n_user:
            with st.popover("Forget my corrections"):
                st.write(f"This removes your {n_user} category decision(s). Those "
                         "descriptions go back to Claude's suggestion or the keyword rules.")
                if st.button("Forget them", type="primary"):
                    store.forget_user_decisions()
                    state.flash("success", "Your corrections were removed.")
                    state.bump_editors()
                    st.rerun()

    st.divider()
    _commitments(store, gen)


def _claude_controls(led: Ledger, session: state.Session):
    if session.public:
        return
    if session.demo:
        st.caption("In the demo, Claude's suggestions were made in advance.")
        return
    if session.claude is None:
        st.caption("Claude isn't set up, so new merchants are categorised by keyword rules "
                   "only. To switch it on, run `ant auth login` or set ANTHROPIC_API_KEY, "
                   "then restart the app.")
        return

    pending = sorted(led.spend.loc[led.spend["Source"].isin(["rule", "none"]),
                                   "Description"].unique())
    if not pending:
        return
    st.caption(f"{len(pending)} statement description(s) have only been matched by keyword "
               "rules. Claude can categorise them; it is sent each description and the "
               "merchant's country, never amounts or dates.")
    if st.button(f"Categorise {len(pending)} with Claude", key="claude_backfill"):
        bar = st.progress(0.0, text="Asking Claude…")
        saved, error = llm.categorise(
            session.view, session.claude, pending,
            on_progress=lambda done, total: bar.progress(done / total,
                                                         text=f"{done} of {total}…"))
        if saved:
            unsure = sum(s.confidence != "high" for s in saved)
            state.flash("success", f"Claude categorised {len(saved)} description(s)"
                                   + (f"; {unsure} need a look below." if unsure else "."))
        if error:
            state.flash("warning", error + (" What finished before the error is saved."
                                            if saved else ""))
        state.bump_editors()
        st.rerun()


def _commitments(store, gen):
    st.subheader("Fixed commitments")
    st.caption("Regular outgoings paid outside the credit card: rent, cleaners, donations. "
               "Add or edit rows directly; a yearly amount is spread across twelve months. "
               "These feed the all-in total on Overview and are kept out of the categories "
               "and trends, which come from card statements only.")
    current = store.commitments()
    c_df = pd.DataFrame(current or [{"name": "", "amount": 0.0, "period": "month"}])
    c_df = c_df.rename(columns={"name": "Commitment", "amount": "Amount", "period": "Billed"})
    edited = st.data_editor(
        c_df[["Commitment", "Amount", "Billed"]], num_rows="dynamic", hide_index=True,
        width="stretch", key=f"commit_editor_{gen}",
        column_config={
            "Commitment": st.column_config.TextColumn(required=False),
            "Amount": st.column_config.NumberColumn(format="%.2f", min_value=0.0),
            "Billed": st.column_config.SelectboxColumn(options=["month", "year"],
                                                       default="month"),
        },
    )
    rows = [
        {"name": str(r["Commitment"]).strip(), "amount": float(r["Amount"] or 0),
         "period": r["Billed"] if r["Billed"] in ("month", "year") else "month"}
        for _, r in edited.iterrows()
        if str(r.get("Commitment") or "").strip() and float(r.get("Amount") or 0) > 0
    ]
    total = sum(monthly_cost(c) for c in rows)
    cc1, cc2 = st.columns([2, 5])
    with cc1:
        if st.button("Save commitments", type="primary", disabled=(rows == current)):
            store.save_commitments(rows)
            state.flash("success", f"Saved {len(rows)} commitment(s).")
            state.bump_editors()
            st.rerun()
    with cc2:
        st.caption(f"Monthly total: **{CUR} {total:,.2f}**"
                   + ("  ·  unsaved changes" if rows != current else ""))
