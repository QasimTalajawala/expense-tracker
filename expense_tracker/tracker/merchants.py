"""Turn a raw bank description into a readable merchant name.

Bank descriptions fragment one merchant across many strings: petrol stations
carry site numbers, online merchants carry order references, gateways add
prefixes. This is the fallback used when neither Claude nor the user has named
a merchant; the raw description itself is never changed.
"""

import re

_GATEWAY    = re.compile(r"^(TAP\*|SQ ?\*|PAYPAL ?\*|PP\*|SP ?\*|WWW\.|HTTPS?://)", re.I)
_STATION    = re.compile(r"^\d{3,5}\s+")            # "5399 OMAN OIL RUWI VALLEY"
_LONGDIGIT  = re.compile(r"\s*[*#]?\d{6,}\s*$")     # "ETIHAD AIRW 6072412242702"
_REFSUFFIX  = re.compile(r"\*[A-Za-z0-9]{5,}$")     # "Amazon.ca*NA6RE42O2"
_MIDGATEWAY = re.compile(r"^([A-Z0-9 .&'-]{3,})\*\s*", re.I)  # "NAME* NAME.ORG"
_CORPSUFFIX = re.compile(
    r"\s+(L\.?L\.?C\.?|LTD\.?|LIMITED|CO\.?|INC\.?|EST\.?|TRAD(?:ING)?"
    r"|ENTERPRISES?|COMPANY|GROUP|FZCO|FZE|W\.?L\.?L\.?|S\.?A\.?O\.?C\.?)$",
    re.I,
)

# Checked against the raw description before any cleanup; first match wins.
ALIASES = [
    ("Lulu Hypermarket", ["LULU HYPERMARKET", "LULU MUSCAT HYPERMARKET"]),
    ("Lulu Webstore",    ["LULU WEBSTORE"]),
    ("Lulu Pharmacy",    ["LULU PHARMACY"]),
    ("Oman Oil",         ["OMAN OIL"]),
    ("Shell",            ["SHELL OMAN", "SHELL "]),
    ("Al Maha",          ["AL MAHA"]),
    ("Talabat",          ["TALABAT"]),
    ("Amazon",           ["AMAZON", "AMZN"]),
    ("Spar",             ["SPAR SUPERMARKET", "SPAR "]),
    ("Carrefour",        ["CARREFOUR"]),
    ("MakeMyTrip",       ["MAKEMYTRIP"]),
    ("Booking.com",      ["BOOKING.COM"]),
    ("Airbnb",           ["AIRBNB"]),
    ("Etihad Airways",   ["ETIHAD"]),
    ("Oman Air",         ["OMANAIR", "OMAN AIR"]),
    ("SalamAir",         ["SALAMAIR"]),
    ("Careem",           ["CAREEM"]),
    ("Uber",             ["UBER"]),
    ("Otaxi",            ["OTAXI"]),
    ("Omantel",          ["OMANTEL"]),
    ("Ooredoo",          ["OOREDOO"]),
    ("Anthropic",        ["ANTHROPIC", "CLAUDE.AI"]),
    ("McDonald's",       ["MCDONALD"]),
    ("KFC",              ["KFC"]),
    ("Starbucks",        ["STARBUCKS"]),
    ("IKEA",             ["IKEA"]),
    ("Temu",             ["TEMU"]),
    ("Namshi",           ["NAMSHI"]),
    ("Centrepoint",      ["CENTREPOINT"]),
]


def normalise(desc: str) -> str:
    """Collapse a raw bank description to a canonical, readable merchant name."""
    raw = str(desc).strip()
    raw_u = raw.upper()
    for canon, keywords in ALIASES:
        if any(kw in raw_u for kw in keywords):
            return canon

    s = _GATEWAY.sub("", raw)
    s = _STATION.sub("", s)
    s = _LONGDIGIT.sub("", s)
    s = _REFSUFFIX.sub("", s).strip()
    m = _MIDGATEWAY.match(s)               # "NAME* NAME.ORG" is one merchant
    if m:
        s = m.group(1).strip()

    prev = None
    while prev != s:                      # strip stacked suffixes: "X TRADING LLC"
        prev = s
        s = _CORPSUFFIX.sub("", s).strip()

    s = s or raw
    return s.title() if s.isupper() else s
