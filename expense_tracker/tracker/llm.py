"""Merchant categorisation with Claude.

What leaves the machine: each merchant's raw statement description and the
merchant country the bank recorded. No amounts, dates or card details are sent.

Claude does the judgement (what is this business, which category); all
arithmetic stays in pandas.
"""

import json
from dataclasses import dataclass

from .categories import CATEGORIES
from .config import CLAUDE_MODEL, CURRENCY, HOME_COUNTRY_NAME, claude_switched_off, is_public

BATCH_SIZE = 60
MAX_EXAMPLES = 150


class ClaudeError(Exception):
    """A request to Claude failed; the message is written for the user."""


@dataclass
class Suggestion:
    description: str
    merchant: str
    category: str
    remote: bool
    confidence: str
    reason: str

    def as_row(self) -> dict:
        return {"description": self.description, "merchant": self.merchant,
                "category": self.category, "remote": self.remote,
                "confidence": self.confidence, "reason": self.reason}


def make_client():
    """An Anthropic client if credentials can be found, else None.

    The SDK resolves ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN, or a profile
    saved by `ant auth login`. Public mode never gets a client: visitors' data
    must not be sent anywhere, nor billed to the owner's account.
    """
    if is_public() or claude_switched_off():
        return None
    try:
        import anthropic
    except ImportError:
        return None
    try:
        client = anthropic.Anthropic()
    except Exception:
        return None
    if not (client.api_key or client.auth_token or getattr(client, "credentials", None)):
        return None
    return client


SYSTEM = f"""You sort card-statement lines into spending categories for one person's expense tracker. The card is billed in {CURRENCY} and its holder lives in {HOME_COUNTRY_NAME}, so most merchants are local or elsewhere in the Gulf, with occasional travel and online purchases abroad.

Each line gives an id, the raw description from the bank statement and the merchant's country as the bank recorded it. For every id, return:
- merchant: a short, readable name for the business, identical for every line from that business. Drop branch and site numbers, payment-gateway prefixes (TAP*, SQ*, PAYPAL*), order references, legal suffixes (LLC, SAOC, TRADING) and a trailing city when it only names the branch. If the business appears in the known merchant names, use that exact name.
- category: one of the categories below.
- billed_remotely: true when the merchant charges from abroad while the cardholder is at home (online shops, booking sites, subscriptions, visa services), so a foreign country on the line says nothing about where they were. False for anywhere you have to be in person: hotels, restaurants, taxis, shops.
- confidence: high when you know the business or the description says plainly what it is; medium when you are inferring from part of the name; low when you are guessing. The person checks every medium and low line, so mark them honestly rather than defaulting to high.
- reason: a few words on what the business is, for example "petrol station chain" or "name suggests a café; not certain".

Categories, with the house rules for each:
- Groceries: supermarkets, hypermarkets, grocers, butchers, fruit and vegetable shops, date and grain shops.
- Food & Dining: restaurants, cafés, coffee shops, bakeries, fast food, sweet shops, including outlets inside airports and malls.
- Food Delivery: delivery apps and their subscriptions.
- Fuel: petrol stations.
- Telecom: mobile, internet and phone operators.
- Utilities & Government: electricity, water, government fees and fines, visas, municipality; also laundry and dry cleaning.
- Insurance: any insurance or takaful premium, whatever it insures.
- Subscriptions: recurring digital services and software (streaming, cloud storage, AI tools) and memberships, gyms included.
- Healthcare: pharmacies, hospitals, clinics, dentists, opticians, supplements.
- Shopping & Retail: clothes, electronics, homeware, online marketplaces, department stores, duty free, watches.
- Gold & Jewellery: jewellers, gold and bullion. These are asset purchases, kept apart from retail. Watches are not jewellery.
- Automotive: car servicing, tyres, car wash, spare parts.
- Travel & Transport: flights, hotels and other lodging, booking sites, taxis and ride-hailing, car rental, airport lounges, public transport, parking.
- Entertainment: cinemas, attractions, museums, events, sports venues.
- Charity & Donations: charities and donations.
- Education: schools, universities, courses, exams.
- Others: only when a line cannot be identified at all, such as a wallet top-up or a bare reference number. A best guess marked low is more useful than Others.

Where the person has already decided on a similar line (listed below), follow their choice."""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id":              {"type": "integer"},
                    "merchant":        {"type": "string"},
                    "category":        {"type": "string", "enum": CATEGORIES},
                    "billed_remotely": {"type": "boolean"},
                    "confidence":      {"type": "string", "enum": ["high", "medium", "low"]},
                    "reason":          {"type": "string"},
                },
                "required": ["id", "merchant", "category", "billed_remotely",
                             "confidence", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["results"],
    "additionalProperties": False,
}


def _context(examples, known_merchants) -> str:
    lines = ["The person's own decisions:"]
    lines += [f"- {e['description']} → {e['merchant']} | {e['category']}"
              for e in examples[:MAX_EXAMPLES]] or ["- none yet"]
    lines.append("")
    lines.append("Known merchant names: " + (", ".join(sorted(set(known_merchants))) or "none yet"))
    return "\n".join(lines)


def _request(client, system_blocks, batch):
    import anthropic
    payload = "\n".join(json.dumps({"id": i, "description": d, "country": c or ""},
                                   ensure_ascii=False)
                        for i, (d, c) in enumerate(batch))
    try:
        return client.beta.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=16000,
            # Classification needs little deliberation, and Opus's default effort
            # is medium; low keeps it quick and cheap.
            output_config={"effort": "low",
                           "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            # If a line trips a safety classifier, retry on the server-defined
            # fallback model instead of failing the whole batch.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=system_blocks,
            messages=[{"role": "user", "content":
                       "Categorise these statement lines, one result per id:\n" + payload}],
        )
    except anthropic.AuthenticationError:
        raise ClaudeError("Claude rejected the credentials. Check your API key, or run "
                          "`ant auth login` again.")
    except anthropic.PermissionDeniedError:
        raise ClaudeError("Your Anthropic account doesn't have access to this model.")
    except anthropic.RateLimitError:
        raise ClaudeError("Claude is rate-limiting requests. Try again in a minute.")
    except anthropic.APIStatusError as e:
        raise ClaudeError(f"Claude returned an error ({e.status_code}). Try again later.")
    except anthropic.APIConnectionError:
        raise ClaudeError("Couldn't reach Claude. Check your internet connection.")


def _parse(resp, batch) -> list[Suggestion]:
    if resp.stop_reason == "refusal":
        raise ClaudeError("Claude declined to categorise one batch of merchants.")
    if resp.stop_reason == "max_tokens":
        raise ClaudeError("Claude's answer was cut off. Try again with fewer merchants.")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if text is None:
        raise ClaudeError("Claude's answer had no content.")
    try:
        results = json.loads(text)["results"]
    except (json.JSONDecodeError, KeyError, TypeError):
        raise ClaudeError("Claude's answer wasn't in the expected format.")

    out = []
    for r in results:
        i = r.get("id")
        if not isinstance(i, int) or not 0 <= i < len(batch):
            continue
        if r.get("category") not in CATEGORIES:
            continue
        name = str(r.get("merchant") or "").strip() or batch[i][0]
        out.append(Suggestion(description=batch[i][0], merchant=name,
                              category=r["category"], remote=bool(r.get("billed_remotely")),
                              confidence=r.get("confidence") if r.get("confidence")
                              in ("high", "medium", "low") else "low",
                              reason=str(r.get("reason") or "").strip()))
    return out


def classify(client, items, examples=(), known_merchants=(), batch_size=BATCH_SIZE):
    """Categorise statement lines in batches, yielding (done, total, suggestions).

    `items` is a list of (description, country) pairs. Yielding per batch lets
    the caller save each batch as it arrives, so a failure part-way through
    keeps the work already done.
    """
    # One entry per description (the first country seen), sorted so that
    # variants of the same name end up in the same batch.
    first_country = {}
    for desc, country in items:
        blank = country is None or country != country          # None or NaN
        first_country.setdefault(str(desc), "" if blank else str(country))
    items = sorted(first_country.items())
    system_blocks = [
        {"type": "text", "text": SYSTEM},
        # The person's decisions and known names are the same for every batch
        # in a run, so they are cached along with the instructions.
        {"type": "text", "text": _context(list(examples), known_merchants),
         "cache_control": {"type": "ephemeral"}},
    ]
    total = len(items)
    for start in range(0, total, batch_size):
        batch = items[start:start + batch_size]
        resp = _request(client, system_blocks, batch)
        yield min(start + batch_size, total), total, _parse(resp, batch)


def categorise(store, client, descriptions, on_progress=None):
    """Ask Claude about `descriptions` and save its suggestions to `store`.

    Returns (suggestions saved, error message or None). The user's own
    decisions are passed as examples and are never overwritten.
    """
    from .categories import is_payment
    from .merchants import ALIASES

    decided = store.decisions()
    user_ids = set(decided.loc[decided["source"] == "user", "description"])
    todo = [d for d in dict.fromkeys(descriptions) if d not in user_ids and not is_payment(d)]
    if not todo:
        return [], None

    txns = store.transactions()
    country = txns.drop_duplicates("description").set_index("description")["country"]
    items = [(d, country.get(d)) for d in todo]

    users = decided[decided["source"] == "user"].sort_values("decided_at", ascending=False)
    examples = users[["description", "merchant", "category"]].to_dict("records")
    known = list(decided["merchant"]) + [canon for canon, _ in ALIASES]

    saved, error = [], None
    try:
        for done, total, suggestions in classify(client, items, examples, known):
            store.save_claude_decisions([s.as_row() for s in suggestions])
            saved += suggestions
            if on_progress:
                on_progress(done, total)
    except ClaudeError as e:
        error = str(e)
    return saved, error
