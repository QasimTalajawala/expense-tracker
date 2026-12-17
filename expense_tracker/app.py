"""Bank Muscat expense tracker — Streamlit entry point.

Run with:  streamlit run expense_tracker/app.py
The logic lives in the `tracker` package; this file only lays out the page.
"""

import streamlit as st

from tracker import legacy
from tracker.analysis import build_ledger
from tracker.classify import merchant_table
from tracker.ui import (category_view, overview, setup, sidebar, state, theme,
                        transactions, trends)

st.set_page_config(page_title="BM Expense Tracker", page_icon="💳", layout="wide")
st.markdown(theme.PAGE_CSS, unsafe_allow_html=True)
st.title("💳 Bank Muscat Expense Tracker")

session = state.open_session()
sidebar.render(session)

if session.demo:
    if session.public:
        st.info("👋 **Public demo** with sample data. Upload a Bank Muscat statement in "
                "the sidebar to see your own numbers: it stays in this browser tab, is not "
                "saved on the server and is not sent anywhere.", icon="📊")
    else:
        st.info("👋 **Demo mode** with sample data. Upload your own Bank Muscat statement "
                "in the sidebar to start; the sample is never mixed into your data.",
                icon="📊")

notice = session.upload.get_meta(legacy.NOTICE_KEY)
if notice and not session.public:
    n1, n2 = st.columns([8, 1])
    n1.success(notice)
    if n2.button("Got it"):
        session.upload.set_meta(legacy.NOTICE_KEY, None)
        st.rerun()

led = build_ledger(session.view.transactions(), session.view.decisions())
if led.spend.empty:
    st.info("⬆️  Upload a Bank Muscat credit card statement to get started.")
    st.stop()

merchants = merchant_table(led.spend)
to_review = merchants[merchants["NeedsReview"]]

# Navigation is a segmented control driving conditional rendering, not st.tabs:
# st.tabs builds every tab on every rerun, and charts in hidden tabs were laid
# out at zero width and stayed collapsed until the window was resized.
VIEWS = ["Overview", "Categories", "Trends", "Transactions", "⚙️ Setup"]
view = st.segmented_control("View", VIEWS, default=VIEWS[0],
                            label_visibility="collapsed", key="nav") or VIEWS[0]
st.write("")

if view == "Overview":
    overview.render(led, session.view.commitments(), len(to_review),
                    float(to_review["Spend"].sum()))
elif view == "Categories":
    category_view.render(led)
elif view == "Trends":
    trends.render(led)
elif view == "Transactions":
    transactions.render(led, session.view)
else:
    setup.render(led, session)
