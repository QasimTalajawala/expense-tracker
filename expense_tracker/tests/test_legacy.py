import json

import pandas as pd

from tracker import legacy
from tracker.store import Store

COLS = ["Transaction Date", "Description", "City", "Country", "TXN Currency",
        "TXN Amount", "OMR Amount"]


def _csv(path, rows):
    pd.DataFrame(rows, columns=COLS).to_csv(path, index=False)
    return path


def _demo(tmp_path, n=40):
    rows = [(f"2025-09-{(i % 27) + 1:02d}", f"DEMO SHOP {i}", "Muscat", "OMN", "OMR",
             -float(i + 1), -float(i + 1)) for i in range(n)]
    return _csv(tmp_path / "demo.csv", rows), rows


def test_imports_everything_once(tmp_path):
    demo, _ = _demo(tmp_path)
    data = _csv(tmp_path / "expense_data.csv", [
        ("2026-01-05", "LULU HYPERMARKET", "Muscat", "OMN", "OMR", -40, -40),
        ("2026-01-06", "PAYMENT RECEIVED", "", "", "OMR", 500, 500),
    ])
    ovr = tmp_path / "category_overrides.json"
    ovr.write_text(json.dumps({"LULU HYPERMARKET": "Groceries",
                               "PAYMENT RECEIVED": "Payment"}))    # Payment is not a category now
    com = tmp_path / "commitments.json"
    com.write_text(json.dumps([{"name": "Rent", "amount": 450, "period": "month"},
                               {"name": "", "amount": 10}]))

    store = Store.memory()
    s = legacy.migrate(store, data, ovr, com, demo)
    assert (s.transactions, s.decisions, s.commitments, s.demo_rows_removed) == (2, 1, 1, 0)
    assert store.get_meta(legacy.NOTICE_KEY)

    again = legacy.migrate(store, data, ovr, com, demo)
    assert not again and len(store.transactions()) == 2


def test_strips_demo_rows_the_old_version_mixed_in(tmp_path):
    demo, demo_rows = _demo(tmp_path)
    real = [("2026-01-05", "LULU HYPERMARKET", "Muscat", "OMN", "OMR", -40, -40)]
    data = _csv(tmp_path / "expense_data.csv", demo_rows + real)
    store = Store.memory()
    s = legacy.migrate(store, data, tmp_path / "none.json", tmp_path / "none.json", demo)
    assert s.demo_rows_removed == len(demo_rows)
    assert store.transactions()["description"].tolist() == ["LULU HYPERMARKET"]
    assert "sample transactions" in store.get_meta(legacy.NOTICE_KEY)


def test_a_few_coincidental_matches_are_not_treated_as_demo(tmp_path):
    demo, demo_rows = _demo(tmp_path)
    data = _csv(tmp_path / "expense_data.csv", demo_rows[:3])
    store = Store.memory()
    s = legacy.migrate(store, data, tmp_path / "x.json", tmp_path / "x.json", demo)
    assert s.demo_rows_removed == 0 and s.transactions == 3


def test_nothing_to_migrate(tmp_path):
    store = Store.memory()
    s = legacy.migrate(store, tmp_path / "a.csv", tmp_path / "b.json", tmp_path / "c.json",
                       tmp_path / "d.csv")
    assert not s and store.get_meta(legacy.MIGRATED_KEY)
    assert store.get_meta(legacy.NOTICE_KEY) is None
