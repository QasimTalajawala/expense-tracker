"""Billing cycles: which cycle a date belongs to, and which cycles are complete.

A cycle is keyed 'YYYY-MM' by the month it starts in. With CYCLE_START_DAY = 3
the 'Jan 2026' cycle runs 3 Jan – 2 Feb 2026.
"""

import pandas as pd

from .config import CYCLE_START_DAY


def cycle_of(date, start_day: int = CYCLE_START_DAY) -> str:
    """The cycle a transaction date falls in."""
    if pd.isna(date):
        return ""
    if date.day >= start_day:
        return date.strftime("%Y-%m")
    return (date - pd.DateOffset(months=1)).strftime("%Y-%m")


def cycle_start(ym: str, start_day: int = CYCLE_START_DAY) -> pd.Timestamp:
    return pd.Timestamp(int(ym[:4]), int(ym[5:7]), start_day)


def cycle_end(ym: str, start_day: int = CYCLE_START_DAY) -> pd.Timestamp:
    """The last day of the cycle."""
    return cycle_start(ym, start_day) + pd.DateOffset(months=1) - pd.Timedelta(days=1)


def cycle_label(ym: str) -> str:
    """'2026-01' → 'Jan 2026'."""
    return pd.Timestamp(int(ym[:4]), int(ym[5:7]), 1).strftime("%b %Y")


def cycle_dates(ym: str, start_day: int = CYCLE_START_DAY) -> str:
    """'2026-01' → '3 Jan – 2 Feb 2026'."""
    s, e = cycle_start(ym, start_day), cycle_end(ym, start_day)
    return f"{s.day} {s.strftime('%b')} – {e.day} {e.strftime('%b %Y')}"


def split_cycles(all_cycles, data_start, today=None):
    """Separate cycles into (complete, partial).

    A cycle is only comparable if it is fully covered on both sides: it has
    already ended, and the data reaches back to its start. Without this the
    in-progress cycle looks like a spending collapse and the first stub cycle
    drags every average down.
    """
    today = today or pd.Timestamp.today().normalize()
    complete, partial = [], []
    for ym in sorted(all_cycles):
        incomplete = cycle_start(ym) < data_start or cycle_end(ym) > today
        (partial if incomplete else complete).append(ym)
    return complete, partial


def cycle_progress(ym: str, today=None) -> tuple[int, int]:
    """(days elapsed, days in cycle) for an in-progress cycle."""
    today = today or pd.Timestamp.today().normalize()
    start, end = cycle_start(ym), cycle_end(ym)
    total   = (end - start).days + 1
    elapsed = min(max((today - start).days + 1, 1), total)
    return elapsed, total
