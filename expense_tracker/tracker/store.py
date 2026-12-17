"""SQLite storage: transactions, statement imports, merchant decisions, commitments.

Duplicates
----------
Two identical rows (same date, description and amount) can be genuine — two
coffees at the same price on the same day — so identity cannot rest on those
three fields alone. Within one statement, identical rows are numbered 1, 2, …
(`occurrence`), and a row is a duplicate only if that same numbered row is
already stored. Re-importing a statement, or importing two that overlap, adds
nothing twice; two real coffees stay two coffees.
"""

import hashlib
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .categories import CATEGORIES

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id          INTEGER PRIMARY KEY,
    file_name   TEXT NOT NULL,
    file_hash   TEXT,
    imported_at TEXT NOT NULL,
    rows_read   INTEGER NOT NULL DEFAULT 0,
    rows_added  INTEGER NOT NULL DEFAULT 0,
    first_date  TEXT,
    last_date   TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id           INTEGER PRIMARY KEY,
    txn_date     TEXT NOT NULL,            -- YYYY-MM-DD
    description  TEXT NOT NULL,            -- exactly as on the statement
    city         TEXT,
    country      TEXT,
    txn_currency TEXT,
    txn_amount   REAL,
    amount_milli INTEGER NOT NULL,         -- card currency x 1000, signed as on the statement
    occurrence   INTEGER NOT NULL DEFAULT 1,
    import_id    INTEGER REFERENCES imports(id) ON DELETE SET NULL,
    UNIQUE (txn_date, description, amount_milli, occurrence)
);
-- One row per raw description that Claude or the user has decided on.
-- Descriptions without a row fall back to the keyword rules.
CREATE TABLE IF NOT EXISTS merchant_decisions (
    description TEXT PRIMARY KEY,
    merchant    TEXT NOT NULL,
    category    TEXT NOT NULL,
    remote      INTEGER,                   -- bills from abroad while you are at home
    source      TEXT NOT NULL CHECK (source IN ('claude', 'user')),
    confidence  TEXT,                      -- Claude's: high / medium / low
    reason      TEXT,
    decided_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commitments (
    id     INTEGER PRIMARY KEY,
    name   TEXT NOT NULL,
    amount REAL NOT NULL,
    period TEXT NOT NULL CHECK (period IN ('month', 'year'))
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def file_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _val(v):
    """A value SQLite can store: None for blanks, plain Python numbers."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item"):                # numpy scalar
        v = v.item()
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


@dataclass
class ImportResult:
    file_name: str
    rows_read: int = 0
    added: int = 0
    duplicates: int = 0
    unreadable: bool = False
    already_imported: str | None = None   # when this exact file was imported before
    new_descriptions: list = field(default_factory=list)


class Store:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA)

    @classmethod
    def open(cls, path: Path) -> "Store":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        return cls(sqlite3.connect(str(path), check_same_thread=False))

    @classmethod
    def memory(cls) -> "Store":
        return cls(sqlite3.connect(":memory:", check_same_thread=False))

    def close(self):
        self.conn.close()

    # ── meta ──────────────────────────────────────────────────────────────────
    def get_meta(self, key: str, default=None):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key: str, value):
        with self.conn:
            if value is None:
                self.conn.execute("DELETE FROM meta WHERE key = ?", (key,))
            else:
                self.conn.execute(
                    "INSERT INTO meta (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(value)))

    # ── transactions ──────────────────────────────────────────────────────────
    def has_transactions(self) -> bool:
        return self.conn.execute("SELECT 1 FROM transactions LIMIT 1").fetchone() is not None

    def transactions(self) -> pd.DataFrame:
        df = pd.read_sql_query(
            "SELECT id, txn_date, description, city, country, txn_currency, txn_amount, "
            "amount_milli, import_id FROM transactions ORDER BY txn_date, id",
            self.conn)
        df["date"] = pd.to_datetime(df["txn_date"])
        df["amount"] = df["amount_milli"] / 1000.0
        return df.drop(columns=["txn_date", "amount_milli"])

    def add_statement(self, df: pd.DataFrame, file_name: str,
                      digest: str | None = None) -> ImportResult:
        """Store a parsed statement (see `parsing.STATEMENT_COLUMNS`)."""
        res = ImportResult(file_name=file_name, rows_read=len(df))
        if df.empty:
            res.unreadable = True
            return res
        if digest:
            row = self.conn.execute(
                "SELECT imported_at FROM imports WHERE file_hash = ? "
                "ORDER BY id LIMIT 1", (digest,)).fetchone()
            if row:
                res.already_imported = row[0]
                res.duplicates = len(df)
                return res

        d = df.copy()
        d["date_s"] = pd.to_datetime(d["date"]).dt.strftime("%Y-%m-%d")
        d["milli"] = (d["amount"].astype(float) * 1000).round().astype("int64")
        d["occurrence"] = d.groupby(["date_s", "description", "milli"]).cumcount() + 1

        known = {r[0] for r in self.conn.execute("SELECT DISTINCT description FROM transactions")}

        with self.conn:
            cur = self.conn.execute(
                "INSERT INTO imports (file_name, file_hash, imported_at, rows_read, "
                "first_date, last_date) VALUES (?, ?, ?, ?, ?, ?)",
                (file_name, digest, _now(), len(d), d["date_s"].min(), d["date_s"].max()))
            import_id = cur.lastrowid
            before = self.conn.total_changes
            self.conn.executemany(
                "INSERT OR IGNORE INTO transactions (txn_date, description, city, country, "
                "txn_currency, txn_amount, amount_milli, occurrence, import_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(r.date_s, r.description, _val(r.city), _val(r.country),
                  _val(r.txn_currency), _val(r.txn_amount), int(r.milli),
                  int(r.occurrence), import_id)
                 for r in d.itertuples(index=False)])
            res.added = self.conn.total_changes - before
            self.conn.execute("UPDATE imports SET rows_added = ? WHERE id = ?",
                              (res.added, import_id))

        res.duplicates = len(d) - res.added
        res.new_descriptions = sorted(set(d["description"]) - known)
        return res

    def delete_transactions(self, ids):
        ids = [int(i) for i in ids]
        with self.conn:
            self.conn.executemany("DELETE FROM transactions WHERE id = ?", [(i,) for i in ids])

    def clear_transactions(self):
        """Remove every transaction and import record. Merchant decisions and
        commitments are kept: they are the user's own knowledge, not statement data."""
        with self.conn:
            self.conn.execute("DELETE FROM transactions")
            self.conn.execute("DELETE FROM imports")

    def imports(self) -> pd.DataFrame:
        return pd.read_sql_query("SELECT * FROM imports ORDER BY id", self.conn)

    # ── merchant decisions ────────────────────────────────────────────────────
    def decisions(self) -> pd.DataFrame:
        return pd.read_sql_query("SELECT * FROM merchant_decisions", self.conn)

    @staticmethod
    def _check_category(cat: str):
        if cat not in CATEGORIES:
            raise ValueError(f"Unknown category: {cat!r}")

    def save_claude_decisions(self, rows):
        """Claude's suggestions. Never replaces a decision the user made."""
        now = _now()
        for r in rows:
            self._check_category(r["category"])
        with self.conn:
            self.conn.executemany(
                "INSERT INTO merchant_decisions (description, merchant, category, remote, "
                "source, confidence, reason, decided_at) VALUES (?, ?, ?, ?, 'claude', ?, ?, ?) "
                "ON CONFLICT(description) DO UPDATE SET merchant = excluded.merchant, "
                "category = excluded.category, remote = excluded.remote, source = 'claude', "
                "confidence = excluded.confidence, reason = excluded.reason, "
                "decided_at = excluded.decided_at "
                "WHERE merchant_decisions.source != 'user'",
                [(r["description"], r["merchant"], r["category"],
                  None if r.get("remote") is None else int(bool(r["remote"])),
                  r.get("confidence"), r.get("reason"), now) for r in rows])

    def save_user_decisions(self, rows):
        """The user's own choices. They always win and are never overwritten by Claude."""
        now = _now()
        for r in rows:
            self._check_category(r["category"])
        with self.conn:
            self.conn.executemany(
                "INSERT INTO merchant_decisions (description, merchant, category, source, "
                "decided_at) VALUES (?, ?, ?, 'user', ?) "
                "ON CONFLICT(description) DO UPDATE SET merchant = excluded.merchant, "
                "category = excluded.category, source = 'user', confidence = NULL, "
                "decided_at = excluded.decided_at",
                [(r["description"], r["merchant"], r["category"], now) for r in rows])

    def forget_user_decisions(self):
        with self.conn:
            self.conn.execute("DELETE FROM merchant_decisions WHERE source = 'user'")

    # ── commitments ───────────────────────────────────────────────────────────
    def commitments(self) -> list[dict]:
        return [{"name": n, "amount": a, "period": p} for n, a, p in self.conn.execute(
            "SELECT name, amount, period FROM commitments ORDER BY id")]

    def save_commitments(self, rows):
        with self.conn:
            self.conn.execute("DELETE FROM commitments")
            self.conn.executemany(
                "INSERT INTO commitments (name, amount, period) VALUES (?, ?, ?)",
                [(r["name"], float(r["amount"]),
                  "year" if r.get("period") == "year" else "month") for r in rows])


def monthly_cost(c: dict) -> float:
    return c["amount"] / 12 if c["period"] == "year" else c["amount"]
