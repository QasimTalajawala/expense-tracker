import pandas as pd
import pytest

from conftest import statement
from tracker.analysis import build_ledger, detect_trips, settle_payments
from tracker.classify import merchant_table, resolve

TODAY = pd.Timestamp("2026-12-17")


def _ledger(store, *rows):
    store.add_statement(statement(*rows), "s")
    return build_ledger(store.transactions(), store.decisions(), today=TODAY)


def test_refunds_net_off_and_are_not_payments(store):
    led = _ledger(store,
                  ("2026-11-05", "STARBUCKS MUSCAT", -2.1),
                  ("2026-11-05", "STARBUCKS MUSCAT", -2.1),
                  ("2026-11-06", "AMAZON.AE ORDER", -50.0, "ARE"),
                  ("2026-11-12", "AMAZON.AE REFUND", 50.0, "ARE"),
                  ("2026-11-15", "LULU HYPERMARKET", -40.0),
                  ("2026-11-20", "PAYMENT RECEIVED", 500.0))
    assert led.spend["Amount"].sum() == pytest.approx(44.2)
    assert led.payments["Description"].tolist() == ["PAYMENT RECEIVED"]
    refund = led.spend[led.spend["Flow"] == "refund"].iloc[0]
    assert (refund["Merchant"], refund["Category"], refund["Amount"]) == \
        ("Amazon", "Shopping & Retail", -50.0)


def test_complete_cycles_and_band(store):
    # Starting on the 3rd (the cycle start day) makes the first cycle complete too.
    rows = [(f"2026-{m:02d}-03", "LULU HYPERMARKET", -100.0 * m) for m in range(3, 12)]
    led = _ledger(store, *rows)
    assert led.complete == [f"2026-{m:02d}" for m in range(3, 12)]
    assert led.typical == pytest.approx(700)
    assert (led.band_lo, led.band_hi) == pytest.approx((500, 900))


def test_settle_payments(store):
    led = _ledger(store,
                  ("2026-10-05", "LULU HYPERMARKET", -100.0),
                  ("2026-10-08", "AMAZON.AE REFUND", 10.0),
                  ("2026-11-10", "PAYMENT RECEIVED", 90.0))
    recon = settle_payments(led.spend, led.payments).set_index("Cycle")
    assert recon.loc["2026-10", "Expenses"] == pytest.approx(90)
    assert recon.loc["2026-10", "Payment"] == pytest.approx(90)
    assert recon.loc["2026-10", "Difference"] == pytest.approx(0)


def test_trip_needs_presence_and_travel(store):
    led = _ledger(store,
                  ("2026-10-18", "GRAND HOTEL LISBON", -120.0, "PRT"),
                  ("2026-10-20", "RIVERSIDE CAFE LISBON", -6.0, "PRT"),
                  # a foreign online order is not a trip
                  ("2026-09-01", "AMZN MKTP US", -30.0, "USA"),
                  ("2026-09-03", "AMZN MKTP US", -12.0, "USA"))
    trips = detect_trips(led.spend)
    assert [t["Trip"] for t in trips] == ["Prt"]
    assert trips[0]["Days"] == 3


def test_resolution_order(store):
    store.add_statement(statement(("2026-10-01", "MYSTERY 1", -1), ("2026-10-01", "LULU", -1),
                                  ("2026-10-01", "SHELL OMAN", -1), ("2026-10-01", "ODD", -1)),
                        "s")
    store.save_claude_decisions([
        {"description": "MYSTERY 1", "merchant": "Mystery", "category": "Healthcare",
         "remote": None, "confidence": "low", "reason": "guess"},
        {"description": "SHELL OMAN", "merchant": "Shell", "category": "Fuel",
         "remote": False, "confidence": "high", "reason": "petrol"},
    ])
    store.save_user_decisions([{"description": "SHELL OMAN", "merchant": "Shell",
                                "category": "Automotive"}])
    r = resolve(store.transactions()["description"], store.decisions())
    assert r.loc["MYSTERY 1", "Source"] == "claude"
    assert r.loc["SHELL OMAN", ["Source", "Category"]].tolist() == ["user", "Automotive"]
    assert r.loc["LULU", ["Source", "Category"]].tolist() == ["rule", "Groceries"]
    assert r.loc["ODD", ["Source", "Category"]].tolist() == ["none", "Others"]


def test_review_list(store):
    store.add_statement(statement(("2026-10-01", "MYSTERY 1", -5), ("2026-10-02", "ODD", -3),
                                  ("2026-10-03", "LULU", -9), ("2026-10-04", "SURE THING", -4),
                                  ("2026-10-05", "OMAN OIL 1", -10),
                                  ("2026-10-06", "OMAN OIL 2", -10)), "s")
    store.save_claude_decisions([
        {"description": "MYSTERY 1", "merchant": "Mystery", "category": "Healthcare",
         "remote": None, "confidence": "low", "reason": "a guess"},
        {"description": "SURE THING", "merchant": "Sure", "category": "Groceries",
         "remote": None, "confidence": "high", "reason": "grocer"},
        # two descriptions of one merchant that disagree
        {"description": "OMAN OIL 2", "merchant": "Oman Oil", "category": "Automotive",
         "remote": None, "confidence": "high", "reason": "car wash at station"},
    ])
    led = build_ledger(store.transactions(), store.decisions(), today=TODAY)
    mt = merchant_table(led.spend).set_index("Merchant")
    review = set(mt.index[mt["NeedsReview"]])
    assert review == {"Mystery", "Odd", "Oman Oil"}
    assert "a guess" in mt.loc["Mystery", "Why"]
    assert "disagree" in mt.loc["Oman Oil", "Why"]
    assert mt.loc["Oman Oil", "Descriptions"] == ["OMAN OIL 1", "OMAN OIL 2"]
