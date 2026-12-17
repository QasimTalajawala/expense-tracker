import pytest

from tracker.categories import is_payment, rule_category, rule_remote
from tracker.cycles import cycle_dates, cycle_end, cycle_of, split_cycles
from tracker.merchants import normalise

import pandas as pd


@pytest.mark.parametrize("desc, cat", [
    ("MCDONALDS -DXB AIRPORT", "Food & Dining"),     # chain beats the airport keyword
    ("LULU HYPERMARKET", "Groceries"),
    ("5399 OMAN OIL RUWI VALLEY", "Fuel"),
    ("SHELL OMAN 22", "Fuel"),
    ("KALYAN JEWELLERS", "Gold & Jewellery"),
    ("TALABAT PRO", "Food Delivery"),
    ("BOOKING.COM HOTEL", "Travel & Transport"),
    ("HILLTOP F.S", "Fuel"),
    ("CITY FITNESS CLUB", "Subscriptions"),
    # whole-word matching: none of these should be caught by a shorter keyword
    ("SPARE PARTS CENTER", "Automotive"),
    ("SHELLY NAIL SPA", "Others"),
    ("BOSNIAN GRILL", "Food & Dining"),
    ("DAVIS TAILORING", "Others"),
    ("KALDI COFFEE", "Food & Dining"),
    ("GYMBOREE PLAY", "Others"),
])
def test_rule_category(desc, cat):
    assert rule_category(desc) == cat


def test_payment_and_remote():
    assert is_payment("PAYMENT RECEIVED - THANK YOU")
    assert not is_payment("AMAZON.AE REFUND")
    assert rule_remote("AMZN MKTP AE") and rule_remote("NETFLIX.COM")
    assert not rule_remote("MARRIOTT HOTEL DUBAI")


@pytest.mark.parametrize("desc, name", [
    ("5399 OMAN OIL RUWI VALLEY", "Oman Oil"),
    ("ETIHAD AIRW 6072412242702", "Etihad Airways"),
    ("TAP*SOME CAFE", "Some Cafe"),
    ("CHARITY X* CHARITYX.ORG", "Charity X"),
    ("AL NOOR TRADING LLC", "Al Noor"),
    ("Amazon.ca*NA6RE42O2", "Amazon"),
])
def test_normalise(desc, name):
    assert normalise(desc) == name


def test_cycles():
    assert cycle_of(pd.Timestamp("2026-01-02")) == "2025-12"
    assert cycle_of(pd.Timestamp("2026-01-03")) == "2026-01"
    assert cycle_end("2025-12") == pd.Timestamp("2026-01-02")
    assert cycle_dates("2025-12") == "3 Dec – 2 Jan 2026"
    complete, partial = split_cycles(["2026-01", "2026-02", "2026-03"],
                                     data_start=pd.Timestamp("2026-01-10"),
                                     today=pd.Timestamp("2026-03-20"))
    assert complete == ["2026-02"] and partial == ["2026-01", "2026-03"]
