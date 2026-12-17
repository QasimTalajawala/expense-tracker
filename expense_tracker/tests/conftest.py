import pandas as pd
import pytest
from openpyxl import Workbook

from tracker.parsing import STATEMENT_COLUMNS
from tracker.store import Store

HEADER = ["Transaction Date", "Description", "Merchant Location", "Merchant Country",
          "Transaction Currency", "Transaction Amount", "Amount in Card Currency"]


def statement(*rows) -> pd.DataFrame:
    """Build a parsed statement from (date, description, amount[, country]) tuples."""
    out = []
    for r in rows:
        date, desc, amt = r[:3]
        country = r[3] if len(r) > 3 else "OMN"
        out.append({"date": pd.Timestamp(date), "description": desc, "city": "Muscat",
                    "country": country, "txn_currency": "OMR", "txn_amount": amt,
                    "amount": amt})
    return pd.DataFrame(out, columns=STATEMENT_COLUMNS)


def write_xlsx(path, rows, preamble=2):
    """A file shaped like the Bank Muscat export: title rows, then the header."""
    wb = Workbook()
    ws = wb.active
    ws.append(["Credit Card Transactions"])
    for _ in range(preamble - 1):
        ws.append([])
    ws.append(HEADER)
    for r in rows:
        ws.append(list(r))
    wb.save(path)
    return path


@pytest.fixture
def store():
    s = Store.memory()
    yield s
    s.close()
