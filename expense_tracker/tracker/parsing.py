"""Read card statements into a standard table.

Every parser returns the columns in STATEMENT_COLUMNS, with `amount` in the
card's currency and signed as on the statement: negative for a charge,
positive for a payment or refund.
"""

import pandas as pd

STATEMENT_COLUMNS = ["date", "description", "city", "country",
                     "txn_currency", "txn_amount", "amount"]


def parse_bank_muscat(file) -> pd.DataFrame:
    """Bank Muscat card portal → My Transactions → Export to Excel."""
    try:
        raw = pd.read_excel(file, header=None, engine="xlrd")
    except Exception:
        if hasattr(file, "seek"):
            file.seek(0)
        raw = pd.read_excel(file, header=None)

    header_row = next(
        (i for i, row in raw.iterrows()
         if any("Transaction Date" in str(v) for v in row.values)),
        None,
    )
    if header_row is None:
        return pd.DataFrame(columns=STATEMENT_COLUMNS)

    c = {}
    for idx, val in raw.iloc[header_row].items():
        s = str(val).strip()
        if "Transaction Date" in s:       c["date"]    = idx
        elif "Description" in s:          c["desc"]    = idx
        elif "Merchant Location" in s:    c["city"]    = idx
        elif "Merchant Country" in s:     c["country"] = idx
        elif "Transaction Currency" in s: c["ccy"]     = idx
        elif "Transaction Amount" in s:   c["amt"]     = idx
        elif "Amount in Card" in s:       c["card"]    = idx

    if not {"date", "desc", "card"}.issubset(c):
        return pd.DataFrame(columns=STATEMENT_COLUMNS)

    d = raw.iloc[header_row + 1:]

    def col(key):
        return d[c[key]].values if key in c else None

    df = pd.DataFrame({
        "date":         pd.to_datetime(d[c["date"]], dayfirst=True, errors="coerce").dt.normalize(),
        "description":  d[c["desc"]].astype(str).str.strip().str.rstrip(">").str.strip(),
        "city":         col("city"),
        "country":      col("country"),
        "txn_currency": col("ccy"),
        "txn_amount":   pd.to_numeric(pd.Series(col("amt"), index=d.index), errors="coerce")
                        if "amt" in c else None,
        "amount":       pd.to_numeric(d[c["card"]], errors="coerce"),
    })

    df = df[
        df["description"].notna()
        & ~df["description"].isin(["nan", ""])
        & df["date"].notna()
        & df["amount"].notna()
    ].reset_index(drop=True)
    for k in ("city", "country", "txn_currency"):
        df[k] = df[k].where(df[k].notna(), None)
    return df[STATEMENT_COLUMNS]


PARSERS = [parse_bank_muscat]


def parse_statement(file) -> pd.DataFrame:
    """Try each known statement format in turn; an empty frame means none fitted."""
    for parser in PARSERS:
        if hasattr(file, "seek"):
            file.seek(0)
        df = parser(file)
        if not df.empty:
            return df
    return pd.DataFrame(columns=STATEMENT_COLUMNS)
