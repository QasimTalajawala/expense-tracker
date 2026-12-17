"""Spending categories and the keyword rules used when Claude is not available.

The rules are deliberately generic: well-known chains and words that describe
a kind of business. Merchants particular to one person belong in that person's
own database (see `store.merchant_decisions`), not in this public file — Claude
categorises them, and any correction the user makes is remembered there.
"""

import re

CATEGORIES = [
    "Groceries",
    "Food & Dining",
    "Food Delivery",
    "Fuel",
    "Telecom",
    "Utilities & Government",
    "Insurance",
    "Subscriptions",
    "Healthcare",
    "Shopping & Retail",
    "Gold & Jewellery",
    "Automotive",
    "Travel & Transport",
    "Entertainment",
    "Charity & Donations",
    "Education",
    "Others",
]

# Categories whose spend comes in occasional large lumps rather than a steady
# monthly flow. Separating them from the everyday base is what makes a spike
# explainable: nearly all cycle-to-cycle variance comes from this side.
EPISODIC_CATS = {
    "Travel & Transport", "Shopping & Retail",
    "Education", "Healthcare", "Charity & Donations",
    "Gold & Jewellery",   # asset purchases: rare, large
    "Insurance",          # annual premiums, so lumpy rather than monthly
}


def spend_kind(category: str) -> str:
    return "Episodic" if category in EPISODIC_CATS else "Everyday"


# ── Keyword matching ──────────────────────────────────────────────────────────
# A keyword matches whole words only, so SPAR no longer catches SPARE PARTS and
# OSN no longer catches BOSNIAN. A trailing * allows a suffix: JEWELLER* covers
# JEWELLERS and JEWELLERY.

def _pattern(keywords) -> re.Pattern:
    parts = []
    for kw in keywords:
        prefix = kw.endswith("*")
        core = re.escape(kw.rstrip("*").upper())
        parts.append(rf"(?<![A-Z0-9]){core}" + ("" if prefix else r"(?![A-Z0-9])"))
    return re.compile("|".join(parts))


# Priority-ordered: the first matching rule wins.
_RULES = [
    # Named food chains first, so an outlet inside an airport is a meal and not
    # travel ("MCDONALDS -DXB AIRPORT" would otherwise hit AIRPORT).
    ("Food & Dining",          ["MCDONALD*", "KFC", "BURGER KING", "SUBWAY", "STARBUCKS",
                                "COSTA COFFEE", "DUNKIN*", "BASKIN*", "PAPPA ROTI",
                                "TIM HORTON*", "PIZZA HUT", "DOMINO*", "HARDEE*",
                                "SHAKE SHACK", "CARIBOU"]),
    # Gold is an asset purchase, not retail spending. Watches are not here:
    # they get used rather than held, so they stay retail.
    ("Gold & Jewellery",       ["JEWELLER*", "JEWELER*", "JEWELRY", "GOLD SOUQ", "BULLION",
                                "MALABAR GOLD", "JOYALUKKAS", "DAMAS", "KALYAN"]),
    ("Subscriptions",          ["ANTHROPIC", "CLAUDE.AI", "OPENAI", "CHATGPT", "NETFLIX*",
                                "SPOTIFY*", "ADOBE*", "MICROSOFT*", "GITHUB*", "DROPBOX*",
                                "ICLOUD", "APPLE.COM", "GOOGLE STORAGE", "GOOGLE ONE",
                                "YOUTUBE PREMIUM", "SHAHID*", "OSN", "DISNEY*", "ANGHAMI",
                                "FITNESS", "GYM", "HEALTH CLUB"]),       # gyms are memberships
    ("Insurance",              ["INSURANCE", "INSURE", "TAKAFUL", "ASSURANCE"]),
    ("Food Delivery",          ["TALABAT*", "NOON FOOD", "HUNGERSTATION", "DELIVEROO",
                                "KEETA", "CAREEM FOOD", "UBER EATS"]),
    ("Fuel",                   ["OMAN OIL", "SHELL", "AL MAHA", "ADNOC", "ENOC", "EPPCO",
                                "PETROL*", "FUEL", "FILLING STATION", "F.S"]),
    ("Telecom",                ["OMANTEL", "OOREDOO", "VODAFONE*", "ETISALAT", "VIRGIN MOBILE"]),
    ("Utilities & Government", ["NAMA WATER", "NAMA ELECTRICITY", "MUNICIPALITY", "KHEDMAH",
                                "ROP", "ROYAL OMAN POLICE", "ETRAFFIC", "MINISTRY*", "MOF",
                                "TAX AUTHORITY", "VFS",
                                "LAUNDRY", "DRY CLEAN*"]),               # household services
    ("Healthcare",             ["PHARMACY", "PHARMA*", "HOSPITAL*", "CLINIC*", "MEDICAL",
                                "HEALTH CENTER", "HEALTH CENTRE", "DENTAL", "DENTIST*",
                                "OPTIC*", "LABORATOR*", "IHERB"]),
    ("Travel & Transport",     ["BOOKING.COM", "AIRBNB", "EXPEDIA", "AGODA", "MAKEMYTRIP",
                                "HOTELS.COM", "TRIP.COM", "OMIO",
                                "AIRLINE*", "AIRWAY*", "AIRPORT", "ETIHAD", "OMANAIR",
                                "OMAN AIR", "SALAMAIR", "QATAR AIRWAYS", "FLYDUBAI",
                                "AIR ARABIA",
                                "UBER", "CAREEM", "OTAXI", "BOLT", "LYFT", "TAXI*",
                                "HOTEL*", "RESORT*", "SUITES", "INN", "HILTON", "MARRIOTT",
                                "SHERATON", "HYATT", "NOVOTEL", "IBIS", "RADISSON",
                                "ANANTARA", "ALILA", "RITZ", "FOUR SEASONS", "FOUR POINTS",
                                "MGALLERY", "MARHABA",                   # airport lounge service
                                "EUROPCAR", "HERTZ", "AVIS", "SIXT",
                                "RAILWAY*", "PARKING"]),
    ("Entertainment",          ["CINEMA*", "VOX", "THEME PARK", "MUSEUM*", "ZOO", "PADEL",
                                "BOWLING", "FESTIVAL", "TICKETMASTER", "PLATINUMLIST",
                                "PLAYSTATION"]),
    ("Charity & Donations",    ["DONATION*", "CHARITY", "CHARITABLE", "ZAKAT", "SADAQA*",
                                "RED CRESCENT", "UNICEF"]),
    ("Education",              ["SCHOOL", "UNIVERSITY", "COLLEGE", "TUITION", "ACADEMY",
                                "TRAINING CENT*", "COURSERA", "UDEMY"]),
    ("Groceries",              ["LULU*", "CARREFOUR", "SPAR", "HYPERMARKET", "SUPERMARKET",
                                "GROCER*", "AL FAIR", "SULTAN CENTER", "NESTO", "SAFEER",
                                "COLD STORE", "LIDL", "ALDI", "EDEKA", "NETTO", "REWE",
                                "TESCO", "WAITROSE"]),
    ("Shopping & Retail",      ["AMAZON*", "AMZN", "NOON", "TEMU", "SHEIN", "ALIEXPRESS",
                                "NAMSHI", "LAAM", "IKEA", "DECATHLON", "H&M", "ZARA", "MANGO",
                                "MARKS & SPENCER", "MARKS AND SPENCER", "CENTREPOINT",
                                "MAX FASHION", "SUN & SAND", "MATALAN", "DANUBE HOME",
                                "HOME CENTRE", "BABYSHOP", "THE BABY SHOP", "ADIDAS", "NIKE",
                                "PUMA", "AMERICAN EAGLE", "DUTY FREE", "EXTRA ELECTRONICS",
                                "EXTRA STORE*", "JUMBO", "SHARAF DG", "JARIR", "TISSOT",
                                "SWATCH"]),
    ("Automotive",             ["CAR WASH", "TYRE*", "TIRE*", "AUTOCARE", "AUTO SERVICE*",
                                "GARAGE", "SPARE PARTS"]),
    # Generic food words last: they are the least specific.
    ("Food & Dining",          ["RESTAURANT*", "CAFE*", "CAFFE", "COFFEE*", "BURGER*",
                                "PIZZA*", "SWEETS", "BAKER*", "PATISSERIE", "KITCHEN",
                                "GRILL*", "BIRYANI", "BISTRO", "SHAWARMA", "KEBAB*", "DONER",
                                "DOENER", "IMBISS", "FOODCOURT", "FOOD COURT", "TRATTORIA",
                                "DINER", "JUICE", "KARAK", "SUSHI", "NOODLE*", "STEAKHOUSE",
                                "BBQ"]),
]
RULES = [(cat, _pattern(kws)) for cat, kws in _RULES]

# Card payments, which settle the bill rather than spend anything.
_PAYMENT = _pattern(["PAYMENT RECEIVED", "PAYMENT - THANK YOU", "PAYMENT THANK YOU",
                     "AUTOPAY*", "DIRECT DEBIT PAYMENT"])

# Merchants that bill from abroad while you sit at home: booking platforms,
# online shops and remote services. A foreign country on one of these says
# nothing about where you were, so they must not start or extend a trip.
_REMOTE = _pattern(["BOOKING.COM", "AIRBNB", "EXPEDIA", "AGODA", "OMIO", "HOTELS.COM",
                    "TRIVAGO", "KAYAK", "SKYSCANNER", "MAKEMYTRIP", "TRIP.COM",
                    "AMAZON*", "AMZN", "TEMU", "IHERB", "NAMSHI", "LAAM", "ALIEXPRESS",
                    "EBAY", "NOON", "SHEIN", "VFS", "ESIM",
                    "ANTHROPIC", "CLAUDE.AI", "OPENAI", "NETFLIX*", "SPOTIFY*", "ADOBE*",
                    "MICROSOFT*", "APPLE.COM", "GOOGLE*", "GITHUB*", "DROPBOX*"])


def rule_category(desc: str) -> str:
    """The first rule whose keywords appear in the description, else 'Others'."""
    u = str(desc).upper()
    for cat, pat in RULES:
        if pat.search(u):
            return cat
    return "Others"


def is_payment(desc: str) -> bool:
    return bool(_PAYMENT.search(str(desc).upper()))


def rule_remote(desc: str) -> bool:
    return bool(_REMOTE.search(str(desc).upper()))
