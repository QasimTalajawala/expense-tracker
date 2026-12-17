"""Sidebar: statement upload and what is stored."""

import pandas as pd
import streamlit as st

from . import state


def render(session: state.Session):
    with st.sidebar:
        state.show_flash()
        st.header("Statements")

        # A fresh key after each import empties the uploader, so a file is
        # imported exactly once.
        gen = st.session_state.setdefault("uploader_gen", 0)
        files = st.file_uploader(
            "Upload XLS/XLSX", type=["xls", "xlsx"], accept_multiple_files=True,
            key=f"uploader_{gen}",
            help="Bank Muscat card portal → My Transactions → Export to Excel. "
                 "Overlapping statements are fine: nothing is stored twice.",
        )
        if files:
            with st.spinner("Importing…"):
                state.import_files(session, files)
            st.session_state["uploader_gen"] = gen + 1
            st.rerun()

        if session.public:
            st.caption("Public demo: statements you upload stay in this browser tab "
                       "only. They are not saved and not sent anywhere.")

        store = session.view
        if not store.has_transactions():
            return
        st.divider()
        txns = store.transactions()
        st.caption(f"{len(txns):,} transactions stored · "
                   f"{txns['date'].min():%d %b %Y} – {txns['date'].max():%d %b %Y}")
        imports = store.imports()
        if session.demo:
            return
        if not imports.empty:
            last = pd.Timestamp(imports["imported_at"].iloc[-1])
            st.caption(f"Last import {last:%d %b %Y}: {imports['file_name'].iloc[-1]}")

        with st.popover("Delete all transactions"):
            st.write("This removes every stored transaction. Your merchant categories "
                     "and fixed commitments are kept.")
            if st.button("Delete them", type="primary"):
                store.clear_transactions()
                state.flash("success", "All transactions deleted.")
                state.bump_editors()
                st.rerun()
