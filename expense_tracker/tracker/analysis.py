"""Turn stored transactions into the tables the screens are drawn from.

Sign conventions
----------------
Statements sign amounts from the bank's side: a charge is negative, money in is
positive. Money in is either a card payment (settling the bill) or a refund.
In the spend frame built here, `Amount` is what the transaction did to your
spending: a charge adds, a refund subtracts. Payments are kept apart and only
feed bill verification. Treating every credit as a payment, as the earlier
version did, counted a returned order as spending and as part of the bill
payment at the same time.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .categories import is_payment, spend_kind
from .classify import resolve
from .config import BLANK_COUNTRIES, HOME_COUNTRIES
from .cycles import cycle_end, cycle_of, split_cycles


@dataclass
class Ledger:
    spend: pd.DataFrame                 # charges (+) and refunds (−)
    payments: pd.DataFrame              # card payments, Amount positive
    complete: list = field(default_factory=list)
    partial: list = field(default_factory=list)
    all_cycles: list = field(default_factory=list)
    inprogress: str | None = None
    cycle_totals: pd.Series = None
    band_lo: float = 0.0
    band_hi: float = 0.0
    typical: float = 0.0

    @property
    def charges(self) -> pd.DataFrame:
        return self.spend[self.spend["Flow"] == "charge"]


def typical_band(totals: pd.Series) -> tuple[float, float]:
    """The 25th–75th percentile range of cycle totals.

    A single mean is a poor reference: spending is a steady base plus
    occasional travel, so few cycles land anywhere near the average.
    """
    return float(totals.quantile(0.25)), float(totals.quantile(0.75))


def recurring_merchants(charges, cycles, window=6, min_hits=4) -> set:
    """Merchants charged in at least `min_hits` of the last `window` complete cycles.

    Scoped to recent cycles so lapsed commitments drop out and newly started
    ones are picked up quickly.
    """
    recent = cycles[-window:]
    if len(recent) < min_hits:
        return set()
    hits = charges[charges["Month"].isin(recent)].groupby("Merchant")["Month"].nunique()
    return set(hits[hits >= min_hits].index)


def build_ledger(txns: pd.DataFrame, decisions: pd.DataFrame, today=None) -> Ledger:
    """`txns` comes from `Store.transactions()`, `decisions` from `Store.decisions()`."""
    df = pd.DataFrame({
        "id":          txns["id"],
        "Date":        txns["date"],
        "Description": txns["description"],
        "City":        txns["city"],
        "Country":     txns["country"],
        "Currency":    txns["txn_currency"],
        "TxnAmount":   txns["txn_amount"],
        "Signed":      txns["amount"],
    })
    df["Flow"] = np.where(df["Signed"] <= 0, "charge",
                          np.where(df["Description"].map(is_payment), "payment", "refund"))

    payments = df[df["Flow"] == "payment"].copy()
    payments["Amount"] = payments["Signed"]

    spend = df[df["Flow"] != "payment"].copy()
    spend["Amount"] = -spend["Signed"]
    resolved = resolve(spend["Description"], decisions)
    spend = spend.join(resolved, on="Description")
    spend["Month"] = spend["Date"].apply(cycle_of)
    spend["Year"] = spend["Month"].str[:4]
    spend["Kind"] = spend["Category"].apply(spend_kind)

    led = Ledger(spend=spend, payments=payments)
    charges = led.charges
    if charges.empty:
        spend["Type"] = "One-off"
        led.cycle_totals = pd.Series(dtype=float)
        return led

    data_start = charges["Date"].min()
    led.all_cycles = sorted(spend["Month"].unique())
    led.complete, led.partial = split_cycles(led.all_cycles, data_start, today)
    led.inprogress = (led.all_cycles[-1]
                      if led.all_cycles and led.all_cycles[-1] in led.partial else None)

    recurring = recurring_merchants(charges, led.complete)
    spend["Type"] = np.where(spend["Merchant"].isin(recurring), "Recurring", "One-off")

    led.cycle_totals = spend.groupby("Month")["Amount"].sum()
    done = led.cycle_totals.reindex(led.complete).dropna() if led.complete else led.cycle_totals
    if len(done):
        led.band_lo, led.band_hi = typical_band(done)
        led.typical = float(done.median())
    return led


def detect_trips(spend: pd.DataFrame, gap_days=5, min_days=2) -> list:
    """Group spending at merchants abroad into trips.

    A trip is the natural unit for episodic spend and cuts across categories:
    meals and shopping abroad belong to the trip, not to Food & Dining.

    Detection uses the merchant's country, ignoring merchants that bill from
    abroad while you are at home (`Remote`). Requiring a foreign currency
    instead loses real trips: a hotel abroad may bill in its own currency while
    a café two days later bills in the card's.
    """
    charges = spend[spend["Flow"] == "charge"]
    country = charges["Country"].fillna("").astype(str).str.strip().str.upper()
    f = charges[~country.isin(HOME_COUNTRIES | BLANK_COUNTRIES)
                & ~charges["Remote"].astype(bool)].sort_values("Date")
    if f.empty:
        return []

    trips, cur = [], None
    for _, r in f.iterrows():
        if cur and (r["Date"] - cur["end"]).days <= gap_days:
            cur["end"] = r["Date"]
            cur["rows"].append(r)
        else:
            if cur:
                trips.append(cur)
            cur = {"start": r["Date"], "end": r["Date"], "rows": [r]}
    if cur:
        trips.append(cur)

    out = []
    for t in trips:
        rows = pd.DataFrame(t["rows"])

        # Being somewhere produces spending on more than one day; booking a
        # hotel or flight from home produces a single day's charges.
        if rows["Date"].dt.date.nunique() < min_days:
            continue

        # Full cost = everything charged in the window, whatever its category.
        window = spend[(spend["Date"] >= t["start"] - pd.Timedelta(days=1))
                       & (spend["Date"] <= t["end"] + pd.Timedelta(days=1))]

        # A real trip involves getting somewhere. Without a flight, hotel or
        # taxi this is a run of foreign-billed online purchases.
        if not (window["Category"] == "Travel & Transport").any():
            continue

        # Name only countries actually spent time in: one online order placed
        # mid-trip should not make its country a destination.
        by_c = rows.groupby("Country").agg(n=("Amount", "size"), amt=("Amount", "sum"))
        real = by_c[by_c["n"] >= 2].sort_values("amt", ascending=False)
        if real.empty:
            real = by_c.sort_values("amt", ascending=False).head(1)
        label = " · ".join(str(c).title() for c in real.index[:3])
        if len(real) > 3:
            label += f" +{len(real) - 3}"

        days = (t["end"] - t["start"]).days + 1
        total = float(window["Amount"].sum())
        out.append({"Trip": label, "Start": t["start"], "End": t["end"], "Days": days,
                    "Total": total, "PerDay": total / days, "Txns": len(window)})
    return sorted(out, key=lambda x: x["Start"], reverse=True)


def category_movers(spend, cur_cycles, base_cycles, top_n=3) -> pd.DataFrame:
    """Categories that moved most against the average of `base_cycles`, each with
    the single merchant that drove the change."""
    cur_cycles = [cur_cycles] if isinstance(cur_cycles, str) else list(cur_cycles)
    if not base_cycles or not cur_cycles:
        return pd.DataFrame()

    n_cur, n_base = len(cur_cycles), len(base_cycles)
    cur  = spend[spend["Month"].isin(cur_cycles)].groupby("Category")["Amount"].sum() / n_cur
    base = spend[spend["Month"].isin(base_cycles)].groupby("Category")["Amount"].sum() / n_base

    mv = pd.DataFrame({"Now": cur, "Usual": base}).fillna(0)
    mv["Change"] = mv["Now"] - mv["Usual"]
    mv = mv.reindex(mv["Change"].abs().sort_values(ascending=False).index).head(top_n)

    drivers = []
    for cat in mv.index:
        c = (spend[spend["Month"].isin(cur_cycles) & (spend["Category"] == cat)]
             .groupby("Merchant")["Amount"].sum() / n_cur)
        b = (spend[spend["Month"].isin(base_cycles) & (spend["Category"] == cat)]
             .groupby("Merchant")["Amount"].sum() / n_base)
        idx = c.index.union(b.index)
        d = c.reindex(idx).fillna(0) - b.reindex(idx).fillna(0)
        if d.empty:
            drivers.append(("—", 0.0))
        else:
            top = d.reindex(d.abs().sort_values(ascending=False).index).head(1)
            drivers.append((top.index[0], float(top.iloc[0])))

    mv["Driver"] = [d[0] for d in drivers]
    mv["DriverChange"] = [d[1] for d in drivers]
    return mv.reset_index().rename(columns={"index": "Category"})


def settle_payments(spend: pd.DataFrame, payments: pd.DataFrame) -> pd.DataFrame:
    """Each cycle's net spend against the payment that settled it.

    A payment is attributed to the latest cycle that had ended by the time it
    was made: payments post in the cycle after the one they settle.
    """
    ct = (spend.groupby("Month")["Amount"].sum().reset_index()
          .rename(columns={"Month": "Cycle", "Amount": "Expenses"})
          .sort_values("Cycle", ascending=False))
    if payments.empty:
        ct["Payment"] = 0.0
    else:
        cycles = sorted(ct["Cycle"], reverse=True)

        def settles(pay_date):
            return next((ym for ym in cycles if pay_date >= cycle_end(ym)), None)

        ps = payments[["Date", "Amount"]].copy()
        ps["Cycle"] = ps["Date"].apply(settles)
        pb = ps.groupby("Cycle")["Amount"].sum().rename("Payment")
        ct = ct.merge(pb, left_on="Cycle", right_index=True, how="left")
        ct["Payment"] = ct["Payment"].fillna(0.0)
    ct["Difference"] = ct["Payment"] - ct["Expenses"]
    return ct.reset_index(drop=True)
