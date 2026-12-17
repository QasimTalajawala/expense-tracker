"""Decide each description's merchant and category, and what needs a human look.

Order of authority, per raw description:
  1. the user's own decision            (source 'user')
  2. Claude's suggestion                (source 'claude')
  3. the keyword rules                  (source 'rule', or 'none' if nothing matched)
"""

import pandas as pd

from .categories import rule_category, rule_remote
from .merchants import normalise

UNSURE = {"medium", "low"}

SOURCE_LABEL = {"user": "You", "claude": "Claude", "rule": "Keyword rule", "none": "—"}


def resolve(descriptions, decisions: pd.DataFrame) -> pd.DataFrame:
    """One row per unique description: Merchant, Category, Remote, Source, Confidence, Reason."""
    dec = decisions.set_index("description") if not decisions.empty else pd.DataFrame()
    rows = []
    for desc in pd.unique(pd.Series(list(descriptions), dtype=object)):
        if desc in dec.index:
            d = dec.loc[desc]
            remote = d["remote"]
            rows.append({
                "Description": desc,
                "Merchant":    d["merchant"] or normalise(desc),
                "Category":    d["category"],
                "Remote":      rule_remote(desc) if pd.isna(remote) else bool(remote),
                "Source":      d["source"],
                "Confidence":  d["confidence"] if isinstance(d["confidence"], str) else None,
                "Reason":      d["reason"] if isinstance(d["reason"], str) else None,
            })
        else:
            cat = rule_category(desc)
            rows.append({
                "Description": desc,
                "Merchant":    normalise(desc),
                "Category":    cat,
                "Remote":      rule_remote(desc),
                "Source":      "rule" if cat != "Others" else "none",
                "Confidence":  None,
                "Reason":      None,
            })
    cols = ["Description", "Merchant", "Category", "Remote", "Source", "Confidence", "Reason"]
    return pd.DataFrame(rows, columns=cols).set_index("Description")


def pending_for_claude(resolved: pd.DataFrame) -> list[str]:
    """Descriptions nobody has decided on yet: only the keyword rules have seen them."""
    return sorted(resolved.index[resolved["Source"].isin(["rule", "none"])])


def merchant_table(spend: pd.DataFrame) -> pd.DataFrame:
    """One row per merchant across all its raw descriptions, with what needs review.

    `spend` is the ledger's spend frame (charges positive, refunds negative).
    """
    if spend.empty:
        return pd.DataFrame(columns=["Merchant", "Category", "Spend", "Txns", "Mixed",
                                     "Categories", "Descriptions", "Source", "Confidence",
                                     "Reason", "NeedsReview", "Why"])

    per_desc = (spend.groupby("Description")
                .agg(Merchant=("Merchant", "first"), Category=("Category", "first"),
                     Source=("Source", "first"), Confidence=("Confidence", "first"),
                     Reason=("Reason", "first"), Spend=("Amount", "sum"),
                     Txns=("Flow", lambda f: int((f == "charge").sum())))
                .reset_index())

    rows = []
    for merch, g in per_desc.groupby("Merchant", sort=False):
        by_cat = g.groupby("Category")["Txns"].sum().sort_values(ascending=False)
        cats = list(by_cat.index)
        mixed = len(cats) > 1
        sources = set(g["Source"])
        unsure = g[(g["Source"] == "claude") & g["Confidence"].isin(UNSURE)]

        why = []
        if "none" in sources:
            why.append("no rule matched")
        if not unsure.empty:
            r = unsure.sort_values("Spend", ascending=False).iloc[0]
            why.append(f"Claude unsure ({r['Confidence']})"
                       + (f": {r['Reason']}" if r["Reason"] else ""))
        if mixed and sources != {"user"}:
            why.append("its descriptions disagree: " + " / ".join(cats))

        # Confidence shown is the weakest among the merchant's descriptions.
        conf = None
        for level in ("low", "medium", "high"):
            if (g["Confidence"] == level).any():
                conf = level
                break
        reason = next((x for x in g.sort_values("Spend", ascending=False)["Reason"]
                       if isinstance(x, str) and x), None)

        rows.append({
            "Merchant": merch, "Category": cats[0], "Spend": float(g["Spend"].sum()),
            "Txns": int(g["Txns"].sum()), "Mixed": mixed, "Categories": cats,
            "Descriptions": sorted(g["Description"]),
            "Source": "user" if sources == {"user"} else
                      "claude" if "claude" in sources else
                      "rule" if "rule" in sources else "none",
            "Confidence": conf, "Reason": reason,
            "NeedsReview": bool(why), "Why": "; ".join(why),
        })
    return (pd.DataFrame(rows)
            .sort_values(["NeedsReview", "Spend"], ascending=[False, False])
            .reset_index(drop=True))
