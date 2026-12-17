"""Sample data for trying the app without a statement of your own.

The demo always lives in an in-memory store, so nothing done to it (deleting a
row, recategorising a merchant) ever reaches the real database, and the demo
transactions can never end up mixed into real ones.
"""

from pathlib import Path

import pandas as pd

from .legacy import _legacy_frame
from .store import Store

DEMO_KEY = "demo"


def demo_store(demo_csv: Path, merchants_csv: Path) -> Store:
    store = Store.memory()
    if demo_csv.exists():
        store.add_statement(_legacy_frame(demo_csv), "Sample data")
    if merchants_csv.exists():
        m = pd.read_csv(merchants_csv, keep_default_na=False)
        store.save_claude_decisions([
            {"description": r.description, "merchant": r.merchant, "category": r.category,
             "remote": bool(int(r.remote)), "confidence": r.confidence, "reason": r.reason}
            for r in m.itertuples(index=False)])
    store.set_meta(DEMO_KEY, "1")
    return store


def is_demo(store: Store) -> bool:
    return store.get_meta(DEMO_KEY) == "1"


def clear_demo(store: Store):
    """Empty a demo store so a visitor's own statement starts from nothing."""
    store.clear_transactions()
    with store.conn:
        store.conn.execute("DELETE FROM merchant_decisions")
    store.set_meta(DEMO_KEY, None)
