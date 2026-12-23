# What counts, for a Moon that tells you when it changes (moon_alerts.py): any change, or a rule of yours:
#
#   {"when": "says" or "stops", "words": "In Stock"}
#   {"when": "below" or "above", "than": 200.0, "unit": "$", "near": ["", ""], "nth": 0, "but": [],
#    "aside": []}
#
# and `met`, whether it was when last looked at (None: not known yet). You're told as it goes from not met to met. That's
# kept, so what happened while Eclipse was closed is told too. What the Moon said isn't, but for the word or two beside a
# number that say which it is.
#
# Which number, of all there are in a piece? A price is any in that currency, as a sale puts another beside the first
# ("$250 $199"); but not what's saved, a month's share or the shipping, nor those that were already past it when you made
# the rule: the same amounts (`but`), or with the same words beside them (`aside`: "4 payments of $62.50 with" goes down as
# the price does). Any other number is the one with the same words beside it (`near`), or else in the same place (`nth`).

import re
from typing import NamedTuple

from .page_watch import NOISE

WHENS = ("says", "stops", "below", "above")
MONEY = "$€£¥₹₩₽₺₫₪฿"
CODES = "USD|EUR|GBP|CAD|AUD|JPY|INR|CHF"
NUMBER = re.compile(
    rf"(?P<minus>(?<![\w.,])[-−](?=[{MONEY}\d]))?(?:(?P<sign>[{MONEY}]|\b(?:{CODES})\b)\s{{0,2}}|(?<![\w.,]))"
    rf"(?P<digits>\d(?:[\d.,'’\u00a0\u202f]*\d)?)(?P<big>[KMBk]\b)?(?:\s?(?P<tail>[€₽₺₫%°]|(?:{CODES})\b))?")
NOT_THE_PRICE = (re.compile(r"(?:\b(?:save|saving|savings)\b[^\d\n]{0,14}\s*|\b(?:shipping|delivery|coupon|deposit|fees?|payments?|installments?)\b[^\d\n]{0,8})$",
                            re.IGNORECASE),
                 re.compile(r"^\s{0,2}(?:\([^)\n]{0,12}\)\s?)?(?:off\b|/|per\b|a month\b|monthly\b|shipping\b|delivery\b|cash ?back\b|coupon\b)",
                            re.IGNORECASE))
BIG = {"K": 1e3, "k": 1e3, "M": 1e6, "B": 1e9}
MOST_WORDS, MOST_BUT = 100, 20


class Number(NamedTuple):
    value: float
    unit: str    # "$", "%", or "" for a plain one
    text: str    # as it's written
    near: tuple  # the word before it on its line, and the one after
    price: bool  # (not what's saved, or the shipping)


def _value(digits, unit) -> float:
    digits = re.sub(r"['’\u00a0\u202f]", "", digits)
    dot, comma = digits.count("."), digits.count(",")
    if dot and comma:  # (the last is the decimal one)
        point = "." if digits.rfind(".") > digits.rfind(",") else ","
        digits = digits.replace("," if point == "." else ".", "")
    else:
        point = "." if dot else ","
        ends = len(digits) - digits.rfind(point) - 1
        # (1,299 and 1.299 € are thousands; 3.999 and 4.125% aren't)
        thousands = ends == 3 and not digits.startswith("0") and (point == "," or unit in ("€", "EUR", "₫", "₺"))
        if digits.count(point) > 1 or (dot or comma) and thousands:
            digits = digits.replace(point, "")
    try:
        return float(digits.replace(point, "."))
    except ValueError:
        return float(re.match(r"\d+", digits)[0])


def numbers(text) -> list[Number]:
    """Every number in it, but for dates, times and "3 minutes ago"."""
    text = text or ""
    for pattern in NOISE[:-1]:
        text = pattern.sub(lambda m: "\n" * m[0].count("\n") or " ", text)
    found = []
    for m in NUMBER.finditer(text):
        unit = m["sign"] or m["tail"] or ""
        value = _value(m["digits"], unit) * BIG.get(m["big"], 1) * (-1 if m["minus"] else 1)
        before, after = text[:m.start()], text[m.end():]
        words = (re.search(r"([^\W\d_]+)[^\w\n]*$", before), re.match(r"[^\w\n]*([^\W\d_]+)", after))
        found.append(Number(value, unit, " ".join(m[0].split()), tuple(w[1][:24] if w else "" for w in words),
                            not (NOT_THE_PRICE[0].search(before[-40:]) or NOT_THE_PRICE[1].match(after[:30]))))
    return found


def is_money(unit) -> bool:
    return bool(unit) and unit not in "%°"


def says(text, words) -> bool:
    """The words are in it, whole, in any case."""
    text, words = (" ".join(t.split()).casefold() for t in (text, words))
    return re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text) is not None


def _past(rule, value) -> bool:
    return value < rule["than"] if rule["when"] == "below" else value > rule["than"]


def _ones(rule, text) -> list[Number]:
    """The numbers it's about."""
    found = [n for n in numbers(text) if n.unit == rule["unit"]]
    if is_money(rule["unit"]):
        found = [n for n in found if n.price] or found
        return [n for n in found if n.value not in rule["but"] and list(n.near) not in rule["aside"]]
    if not found:
        return []
    alike = lambda i: (sum(bool(a) and a == b for a, b in zip(found[i].near, rule["near"])), -abs(i - rule["nth"]))
    best = max(range(len(found)), key=alike)
    if not alike(best)[0] and (any(rule["near"]) or best != rule["nth"]):
        return []  # (it's not there now: another isn't taken for it)
    return [found[best]]


def look(rule, text) -> tuple[bool | None, str]:
    """(whether it's met: None if there's nothing to say so by; how to put it, if it is)"""
    if not text.strip():
        return None, ""
    if rule["when"] in ("says", "stops"):
        there = says(text, rule["words"])
        return (there, f"It says “{rule['words']}”") if rule["when"] == "says" else \
            (not there, f"It no longer says “{rule['words']}”")
    ones = _ones(rule, text)
    if not ones:
        return None, ""
    past = [n for n in ones if _past(rule, n.value)]
    if not past:
        return False, ""
    best = (min if rule["when"] == "below" else max)(past, key=lambda n: n.value)
    return True, f"Now {best.text}, {rule['when']} {limit(rule)}"


def limit(rule) -> str:
    than, unit = rule["than"], rule["unit"]
    number = f"{abs(than):,.2f}".removesuffix(".00") if is_money(unit) else f"{abs(than):,.6f}".rstrip("0").rstrip(".")
    sign = "-" if than < 0 else ""
    return sign + (f"{number}{unit}" if unit in ("%", "°") else f"{unit}{' ' if unit.isalpha() else ''}{number}")


def about(rule) -> str:
    """(After "You'll be told when Luna".)"""
    if rule is None:
        return "changes"
    if rule["when"] in ("says", "stops"):
        return f"{'says' if rule['when'] == 'says' else 'stops saying'} “{rule['words']}”"
    return f"goes {rule['when']} {limit(rule)}"


def worded(when, words, text) -> dict | None:
    """The rule for these words, as things are now (`text`: what the Moon says, "" if that's not known)."""
    words = " ".join(words.split())[:MOST_WORDS]
    if not words:
        return None
    rule = {"when": when, "words": words, "met": None}
    rule["met"] = look(rule, text)[0]
    return rule


def choices(when, typed, text) -> tuple[Number | None, list[Number]]:
    """What was typed as a number, and which of the Moon's it could be about, likeliest first (money is one choice, as
    any price of it counts)."""
    wanted = next(iter(numbers(typed)), None)
    if wanted is None:
        return None, []
    rule = {"when": when, "than": wanted.value}
    found = [n for n in numbers(text) if not wanted.unit or n.unit == wanted.unit]
    found.sort(key=lambda n: (_past(rule, n.value), not n.price, abs(n.value - wanted.value)))
    seen, kept = set(), []
    for n in found:
        if not (is_money(n.unit) and n.unit in seen):
            kept.append(n)
        seen.add(n.unit)
    return wanted, kept


def numbered(when, wanted, one, text) -> dict:
    """The rule for the number `one` of those in `text`."""
    alike = [n for n in numbers(text) if n.unit == one.unit]
    rule = {"when": when, "than": wanted.value, "unit": one.unit, "near": list(one.near), "nth": alike.index(one),
            "but": [], "aside": [], "met": None}
    if is_money(one.unit):
        prices = [n for n in alike if n.price] or alike
        past = {n.value for n in prices if _past(rule, n.value)}
        if any(n.value not in past for n in prices):
            rule["but"] = sorted(past)[:MOST_BUT]
            others = {n.near for n in prices if n.value not in past}
            rule["aside"] = [list(near) for near in dict.fromkeys(n.near for n in prices if n.value in past)
                             if any(near) and near not in others][:MOST_BUT]
    rule["met"] = look(rule, text)[0]
    return rule


def clean(rule) -> dict | None:
    """As kept in a Moon's record, or None if it isn't one."""
    if not isinstance(rule, dict) or rule.get("when") not in WHENS:
        return None
    met = rule["met"] if isinstance(rule.get("met"), bool) else None
    if rule["when"] in ("says", "stops"):
        words = " ".join(rule["words"].split())[:MOST_WORDS] if isinstance(rule.get("words"), str) else ""
        return {"when": rule["when"], "words": words, "met": met} if words else None
    number = lambda n: isinstance(n, (int, float)) and not isinstance(n, bool) and abs(n) < 1e15
    near, nth, but, aside = (rule.get(key) for key in ("near", "nth", "but", "aside"))
    beside = lambda pair: isinstance(pair, list) and len(pair) == 2 and all(isinstance(w, str) for w in pair)
    if not number(rule.get("than")):
        return None
    return {"when": rule["when"], "than": float(rule["than"]),
            "unit": rule["unit"][:3] if isinstance(rule.get("unit"), str) else "",
            "near": [w[:24] for w in near] if beside(near) else ["", ""],
            "nth": min(max(nth, 0), 999) if isinstance(nth, int) and not isinstance(nth, bool) else 0,
            "but": [float(n) for n in but if number(n)][:MOST_BUT] if isinstance(but, list) else [],
            "aside": [[w[:24] for w in pair] for pair in aside if beside(pair) and any(pair)][:MOST_BUT]
            if isinstance(aside, list) else [], "met": met}
