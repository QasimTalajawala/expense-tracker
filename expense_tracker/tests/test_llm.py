"""Claude categorisation against a stand-in client: request shape, parsing, saving."""

import json
from types import SimpleNamespace

import pytest

from conftest import statement
from tracker import llm


class FakeMessages:
    def __init__(self, answer):
        self.answer = answer          # function(batch_lines) -> dict, or an exception
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.answer, Exception):
            raise self.answer
        lines = [json.loads(x) for x in kw["messages"][0]["content"].splitlines()[1:]]
        body = self.answer(lines)
        if isinstance(body, SimpleNamespace):
            return body
        return SimpleNamespace(stop_reason="end_turn", content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=json.dumps(body)),
        ])


def fake_client(answer):
    msgs = FakeMessages(answer)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def everything_is(category, confidence="high"):
    return lambda lines: {"results": [
        {"id": x["id"], "merchant": x["description"].title(), "category": category,
         "billed_remotely": False, "confidence": confidence, "reason": "test"}
        for x in lines]}


def test_request_shape_and_privacy(store):
    store.add_statement(statement(("2026-10-01", "SECRET SHOP", -123.456, "OMN")), "s")
    client, msgs = fake_client(everything_is("Groceries"))
    saved, error = llm.categorise(store, client, ["SECRET SHOP"])
    assert error is None and len(saved) == 1

    kw = msgs.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["fallbacks"] == "default"
    assert kw["betas"] == ["server-side-fallback-2026-07-01"]
    assert kw["system"][-1]["cache_control"] == {"type": "ephemeral"}
    sent = kw["messages"][0]["content"]
    assert "SECRET SHOP" in sent and "OMN" in sent
    assert "123" not in sent and "2026" not in sent          # no amounts, no dates


def test_batches_and_saves_each_batch(store):
    descs = [f"SHOP {i:03d}" for i in range(130)]
    store.add_statement(statement(*[("2026-10-01", d, -1) for d in descs]), "s")
    client, msgs = fake_client(everything_is("Shopping & Retail", "medium"))
    progress = []
    saved, error = llm.categorise(store, client, descs,
                                  on_progress=lambda d, t: progress.append((d, t)))
    assert len(msgs.calls) == 3 and progress[-1] == (130, 130)
    dec = store.decisions()
    assert len(dec) == 130 and set(dec["confidence"]) == {"medium"}


def test_user_decisions_are_skipped_and_sent_as_examples(store):
    store.add_statement(statement(("2026-10-01", "MY GYM", -20), ("2026-10-01", "NEW", -1)), "s")
    store.save_user_decisions([{"description": "MY GYM", "merchant": "My Gym",
                                "category": "Subscriptions"}])
    client, msgs = fake_client(everything_is("Others", "low"))
    llm.categorise(store, client, ["MY GYM", "NEW", "PAYMENT RECEIVED"])
    sent = msgs.calls[0]["messages"][0]["content"]
    assert "NEW" in sent and "MY GYM" not in sent and "PAYMENT" not in sent
    assert "MY GYM → My Gym | Subscriptions" in msgs.calls[0]["system"][-1]["text"]
    assert store.decisions().set_index("description").loc["MY GYM", "category"] == \
        "Subscriptions"


def test_bad_rows_are_dropped(store):
    store.add_statement(statement(("2026-10-01", "A", -1), ("2026-10-01", "B", -1)), "s")
    client, _ = fake_client(lambda lines: {"results": [
        {"id": 0, "merchant": "A", "category": "Not a category", "billed_remotely": False,
         "confidence": "high", "reason": ""},
        {"id": 99, "merchant": "?", "category": "Fuel", "billed_remotely": False,
         "confidence": "high", "reason": ""},
        {"id": 1, "merchant": "", "category": "Fuel", "billed_remotely": True,
         "confidence": "certain", "reason": "x"},
    ]})
    saved, error = llm.categorise(store, client, ["A", "B"])
    assert [(s.description, s.merchant, s.confidence) for s in saved] == [("B", "B", "low")]


def test_refusal_is_reported_not_raised(store):
    store.add_statement(statement(("2026-10-01", "A", -1)), "s")
    client, _ = fake_client(lambda lines: SimpleNamespace(stop_reason="refusal", content=[]))
    saved, error = llm.categorise(store, client, ["A"])
    assert saved == [] and "declined" in error
    assert store.decisions().empty


def test_api_errors_become_messages(store):
    anthropic = pytest.importorskip("anthropic")
    store.add_statement(statement(("2026-10-01", "A", -1)), "s")
    import httpx2
    err = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://x"))
    client, _ = fake_client(err)
    saved, error = llm.categorise(store, client, ["A"])
    assert saved == [] and "internet" in error


def test_public_mode_never_makes_a_client(monkeypatch):
    monkeypatch.setenv("EXPENSE_TRACKER_PUBLIC", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert llm.make_client() is None


def test_switched_off(monkeypatch):
    monkeypatch.delenv("EXPENSE_TRACKER_PUBLIC", raising=False)
    monkeypatch.setenv("EXPENSE_TRACKER_CLAUDE", "off")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert llm.make_client() is None


def test_client_only_with_credentials(monkeypatch, tmp_path):
    monkeypatch.delenv("EXPENSE_TRACKER_PUBLIC", raising=False)
    monkeypatch.delenv("EXPENSE_TRACKER_CLAUDE", raising=False)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))     # no saved profile
    assert llm.make_client() is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert llm.make_client() is not None
