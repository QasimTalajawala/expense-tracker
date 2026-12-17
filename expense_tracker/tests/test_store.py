import pytest

from conftest import statement
from tracker.parsing import parse_statement
from tracker.store import Store, file_digest
from conftest import write_xlsx


def test_genuine_same_day_repeats_are_both_kept(store):
    res = store.add_statement(statement(("2026-09-14", "STARBUCKS", -2.1),
                                        ("2026-09-14", "STARBUCKS", -2.1)), "a.xlsx")
    assert res.added == 2
    assert len(store.transactions()) == 2


def test_overlapping_statements_do_not_double_count(store):
    a = statement(("2026-09-01", "LULU", -40), ("2026-09-14", "STARBUCKS", -2.1),
                  ("2026-09-14", "STARBUCKS", -2.1))
    b = statement(("2026-09-14", "STARBUCKS", -2.1), ("2026-09-14", "STARBUCKS", -2.1),
                  ("2026-09-20", "SHELL OMAN", -25))
    store.add_statement(a, "a.xlsx")
    res = store.add_statement(b, "b.xlsx")
    assert res.added == 1 and res.duplicates == 2
    assert len(store.transactions()) == 4


def test_a_later_statement_restores_a_repeat_the_first_lacked(store):
    store.add_statement(statement(("2026-09-14", "STARBUCKS", -2.1)), "old.csv")
    res = store.add_statement(statement(("2026-09-14", "STARBUCKS", -2.1),
                                        ("2026-09-14", "STARBUCKS", -2.1)), "full.xlsx")
    assert res.added == 1
    assert len(store.transactions()) == 2


def test_same_file_twice_is_recognised(store):
    df = statement(("2026-09-01", "LULU", -40))
    store.add_statement(df, "a.xlsx", digest="abc")
    res = store.add_statement(df, "a.xlsx", digest="abc")
    assert res.already_imported and res.added == 0


def test_new_descriptions_are_reported(store):
    store.add_statement(statement(("2026-09-01", "LULU", -40)), "a")
    res = store.add_statement(statement(("2026-09-02", "LULU", -10),
                                        ("2026-09-02", "NEW SHOP", -5)), "b")
    assert res.new_descriptions == ["NEW SHOP"]


def test_unreadable_statement(store):
    res = store.add_statement(statement(), "empty.xlsx")
    assert res.unreadable and res.added == 0


def test_deleting_one_of_two_identical_rows_keeps_the_other(store):
    store.add_statement(statement(("2026-09-14", "STARBUCKS", -2.1),
                                  ("2026-09-14", "STARBUCKS", -2.1)), "a")
    first = int(store.transactions()["id"].iloc[0])
    store.delete_transactions([first])
    assert len(store.transactions()) == 1


def test_clear_keeps_decisions_and_commitments(store):
    store.add_statement(statement(("2026-09-01", "LULU", -40)), "a")
    store.save_user_decisions([{"description": "LULU", "merchant": "Lulu",
                                "category": "Groceries"}])
    store.save_commitments([{"name": "Rent", "amount": 500, "period": "month"}])
    store.clear_transactions()
    assert not store.has_transactions()
    assert len(store.decisions()) == 1 and len(store.commitments()) == 1


def test_amounts_round_trip_to_three_decimals(store):
    store.add_statement(statement(("2026-09-01", "LULU", -63.375)), "a")
    assert store.transactions()["amount"].iloc[0] == pytest.approx(-63.375)


def test_claude_never_overwrites_the_user(store):
    store.save_user_decisions([{"description": "GYM X", "merchant": "Gym X",
                                "category": "Subscriptions"}])
    store.save_claude_decisions([{"description": "GYM X", "merchant": "Gym X",
                                  "category": "Healthcare", "remote": False,
                                  "confidence": "high", "reason": "gym"}])
    row = store.decisions().set_index("description").loc["GYM X"]
    assert row["category"] == "Subscriptions" and row["source"] == "user"


def test_user_overrides_claude(store):
    store.save_claude_decisions([{"description": "X", "merchant": "X", "category": "Others",
                                  "remote": True, "confidence": "low", "reason": "?"}])
    store.save_user_decisions([{"description": "X", "merchant": "X Shop",
                                "category": "Shopping & Retail"}])
    row = store.decisions().set_index("description").loc["X"]
    assert (row["source"], row["category"], row["merchant"]) == ("user", "Shopping & Retail",
                                                                "X Shop")
    assert row["remote"] == 1           # Claude's remote flag survives a user correction


def test_unknown_category_is_rejected(store):
    with pytest.raises(ValueError):
        store.save_user_decisions([{"description": "X", "merchant": "X",
                                    "category": "Payment"}])


def test_file_database_persists(tmp_path):
    db = tmp_path / "sub" / "ledger.db"
    s = Store.open(db)
    s.add_statement(statement(("2026-09-01", "LULU", -40)), "a")
    s.close()
    assert len(Store.open(db).transactions()) == 1


def test_bank_muscat_export_end_to_end(tmp_path, store):
    path = write_xlsx(tmp_path / "s.xlsx", [
        ("05/11/2026", "STARBUCKS MUSCAT>", "Muscat", "OMAN", "OMR", -2.1, -2.1),
        ("12/11/2026", "AMAZON.AE REFUND", "Dubai", "UAE", "AED", 480, 50.0),
        ("", "", "", "", "", "", ""),
    ])
    data = path.read_bytes()
    df = parse_statement(path)
    res = store.add_statement(df, "s.xlsx", file_digest(data))
    assert res.added == 2
    t = store.transactions()
    assert t["description"].tolist() == ["STARBUCKS MUSCAT", "AMAZON.AE REFUND"]
    assert t["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-11-05", "2026-11-12"]
