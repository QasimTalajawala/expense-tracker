"""One-time import of the files written by the earlier single-file version.

expense_data.csv         → transactions
category_overrides.json  → the user's own merchant decisions
commitments.json         → commitments

The old files are read, never changed or deleted.
"""

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .categories import CATEGORIES
from .merchants import normalise
from .store import Store

MIGRATED_KEY = "legacy_migrated_at"
NOTICE_KEY   = "legacy_notice"

# The old version could write the demo transactions into the real data file
# (the first upload merged into whatever it had loaded, and with no data of its
# own that was the demo). If nearly the whole demo set is present, it got in
# that way, so it is taken out again. A real statement matching 95% of 200
# synthetic rows by date, description and amount does not happen by chance.
DEMO_MATCH_THRESHOLD = 0.95


@dataclass
class MigrationSummary:
    transactions: int = 0
    demo_rows_removed: int = 0
    decisions: int = 0
    commitments: int = 0

    def __bool__(self):
        return bool(self.transactions or self.decisions or self.commitments)

    def describe(self) -> str:
        parts = []
        if self.transactions:
            parts.append(f"{self.transactions:,} transactions")
        if self.decisions:
            parts.append(f"{self.decisions:,} category corrections")
        if self.commitments:
            parts.append(f"{self.commitments:,} fixed commitments")
        msg = "Moved your existing data into the new database: " + ", ".join(parts) + "."
        if self.demo_rows_removed:
            msg += (f" {self.demo_rows_removed:,} sample transactions that the old version "
                    f"had mixed into your data were left out.")
        return msg + " The old files are untouched; delete them once you're happy."


def _legacy_frame(path: Path) -> pd.DataFrame:
    old = pd.read_csv(path)
    return pd.DataFrame({
        "date":         pd.to_datetime(old["Transaction Date"], errors="coerce"),
        "description":  old["Description"].astype(str).str.strip(),
        "city":         old.get("City"),
        "country":      old.get("Country"),
        "txn_currency": old.get("TXN Currency"),
        "txn_amount":   pd.to_numeric(old.get("TXN Amount"), errors="coerce"),
        "amount":       pd.to_numeric(old["OMR Amount"], errors="coerce"),
    }).dropna(subset=["date", "amount"])


def _keys(df: pd.DataFrame) -> pd.Series:
    return (df["date"].dt.strftime("%Y-%m-%d") + "|" + df["description"] + "|"
            + (df["amount"] * 1000).round().astype("int64").astype(str))


def migrate(store: Store, data_csv: Path, overrides_json: Path,
            commitments_json: Path, demo_csv: Path) -> MigrationSummary:
    """Import the legacy files once. Safe to call on every start."""
    summary = MigrationSummary()
    if store.get_meta(MIGRATED_KEY):
        return summary

    if data_csv.exists() and data_csv.stat().st_size > 0 and not store.has_transactions():
        df = _legacy_frame(data_csv)
        if demo_csv.exists() and not df.empty:
            demo_keys = set(_keys(_legacy_frame(demo_csv)))
            present = _keys(df).isin(demo_keys)
            if demo_keys and present.sum() >= DEMO_MATCH_THRESHOLD * len(demo_keys):
                summary.demo_rows_removed = int(present.sum())
                df = df[~present]
        res = store.add_statement(df.reset_index(drop=True),
                                  "expense_data.csv (earlier version)")
        summary.transactions = res.added

    if overrides_json.exists():
        try:
            overrides = json.loads(overrides_json.read_text())
        except (json.JSONDecodeError, OSError):
            overrides = {}
        rows = [{"description": d, "merchant": normalise(d), "category": c}
                for d, c in (overrides.items() if isinstance(overrides, dict) else [])
                if c in CATEGORIES]
        if rows:
            store.save_user_decisions(rows)
            summary.decisions = len(rows)

    if commitments_json.exists() and not store.commitments():
        try:
            raw = json.loads(commitments_json.read_text())
        except (json.JSONDecodeError, OSError):
            raw = []
        rows = []
        for r in raw if isinstance(raw, list) else []:
            try:
                amt = float(r.get("amount", 0))
            except (TypeError, ValueError, AttributeError):
                continue
            name = str(r.get("name", "")).strip()
            if name and amt > 0:
                rows.append({"name": name, "amount": amt,
                             "period": "year" if r.get("period") == "year" else "month"})
        if rows:
            store.save_commitments(rows)
            summary.commitments = len(rows)

    store.set_meta(MIGRATED_KEY, pd.Timestamp.now(tz="UTC").isoformat())
    if summary:
        store.set_meta(NOTICE_KEY, summary.describe())
    return summary
