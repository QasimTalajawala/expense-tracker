"""Paths, run mode and the few facts about the card that the analysis depends on."""

import os
from pathlib import Path

APP_DIR  = Path(__file__).resolve().parent.parent          # expense_tracker/
DATA_DIR = Path(os.environ.get("EXPENSE_TRACKER_DATA", APP_DIR / "data"))
DB_FILE  = DATA_DIR / "ledger.db"

DEMO_FILE           = APP_DIR / "demo_data.csv"
DEMO_MERCHANTS_FILE = APP_DIR / "demo_merchants.csv"

# Files written by the earlier single-file version. They are imported into the
# database once, on the first run, and then left alone.
LEGACY_DATA        = APP_DIR / "expense_data.csv"
LEGACY_OVERRIDES   = APP_DIR / "category_overrides.json"
LEGACY_COMMITMENTS = APP_DIR / "commitments.json"

# ── The card ──────────────────────────────────────────────────────────────────
CURRENCY = "OMR"

# Billing cycles run from this day of the month to the day before it next month.
CYCLE_START_DAY = 3

# Values the Country column takes for spending at home. Bank Muscat writes the
# full name, some statements use ISO codes; without the codes every domestic
# transaction reads as foreign and the whole history becomes one long trip.
HOME_COUNTRY_NAME = "Oman"
HOME_COUNTRIES    = {"OMAN", "OMN", "OM", "SULTANATE OF OMAN"}
BLANK_COUNTRIES   = {"-NIL-", "NAN", "NONE", ""}

# ── Run mode ──────────────────────────────────────────────────────────────────
_TRUE = {"1", "true", "yes", "on"}


def is_public() -> bool:
    """True when the app is served to strangers rather than run by its owner.

    In public mode each browser session gets its own in-memory copy of the data,
    nothing is written to disk, and Claude is never called. Without this, every
    visitor to a hosted copy shares one data file: anything one person uploads
    is visible to, and deletable by, the next.

    Set EXPENSE_TRACKER_PUBLIC=1 to force it. It is also switched on
    automatically on Streamlit Community Cloud, which checks apps out under
    /mount/src/.
    """
    if os.environ.get("EXPENSE_TRACKER_PUBLIC", "").strip().lower() in _TRUE:
        return True
    return str(APP_DIR).startswith("/mount/src/")


# ── Claude ────────────────────────────────────────────────────────────────────
CLAUDE_MODEL = os.environ.get("EXPENSE_TRACKER_MODEL", "claude-opus-5-5")


def claude_switched_off() -> bool:
    """EXPENSE_TRACKER_CLAUDE=off keeps the app on keyword rules only."""
    return os.environ.get("EXPENSE_TRACKER_CLAUDE", "").strip().lower() in {"0", "off", "false", "no"}
