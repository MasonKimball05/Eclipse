# Instant answers in the command bar, worked out on this Mac (no search, no Claude):
#
#   23 * 4 + 7          → 99            sqrt(2) / 2, 2^10, 15% of 80, (3+4)*2
#   5 km in miles       → 3.107 mi      lengths, weights, volumes, temperatures, speeds, data, time
#   6'2" in cm          → 188 cm        and 1 1/2 cups in ml
#   time in tokyo       → 4:12 AM Sat   any city in the time-zone database, or "tokyo time"
#   3pm est in london   → 8:00 PM       a time there, here ("5pm in tokyo": yours, there)
#   #7c5cff             → a color swatch, with its RGB and HSL
#
# Return copies the answer, instead of searching: so only what can't be meant as a search is answered ("12 x 12", but
# not "1920x1080").

import ast
import datetime
import math
import operator
import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo, available_timezones
from .timefmt import portable


@dataclass
class Answer:
    text: str      # what's copied, and shown big
    detail: str    # what it answers ("23 × 4 + 7"), shown smaller
    kind: str      # "math", "unit", "time" or "color"
    color: str = ""  # for "color": the color itself


# --- Math --------------------------------------------------------------------------------------

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10,
          "ln": math.log, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "exp": math.exp}
_NAMES = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and (abs(right) > 1000 or abs(left) > 1e6):
            raise ValueError("too big")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    if isinstance(node, ast.Name) and node.id in _NAMES:
        return _NAMES[node.id]
    raise ValueError("not arithmetic")


def _number(value) -> str:
    if isinstance(value, complex):
        raise ValueError("no real answer")  # ((-8)^(1/3): not "(1.0000000000000002+1.73…j)")
    if isinstance(value, float):
        if math.isinf(value) or math.isnan(value):
            raise ValueError("no answer")
        if value.is_integer() and abs(value) < 1e15:
            return f"{int(value):,}"
        if abs(value) >= 1e15 or (0 < abs(value) < 1e-6):
            return f"{value:.6g}"
        return f"{value:,.10f}".rstrip("0").rstrip(".")
    return f"{value:,}"


def calculate(text: str) -> Answer | None:
    q = text.strip().lower().replace("×", "*").replace("÷", "/").replace("^", "**")
    # (thousands' commas only: all of them taken out, "round(3.14159,2)" was round(3.141592), 3)
    q = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", q)
    q = re.sub(r"^\s*=\s*|\s*=\s*$", "", q)  # ("2 + 2 =", as on a calculator)
    q = re.sub(r"(?<=[\d)])\s+x\s+(?=[\d(.-])", " * ", q)
    m = re.fullmatch(r"(\d*\.?\d+)\s*%\s*(of|off)\s*(\$?)\s*(\d*\.?\d+)", q)  # "15% of 80", "20% off $50"
    if m:
        percent, what, dollars, whole = m.groups()
        part = float(percent) / 100
        value = round(float(whole) * (part if what == "of" else 1 - part), 10)
        said = _number(value) if not dollars else f"-${-value:,.2f}" if value < 0 else f"${value:,.2f}"
        return Answer(said, f"{percent}% {what} {dollars}{whole}", "math")
    if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}|(?:\d{3}-)?\d{3}-\d{4}|1-\d{3}-\d{3}-\d{4}|\d{5}-\d{4}|"
                    r"\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}-\d{1,2}-\d{2,4}|24/7|10\.\d{4,9}/\d+", q):
        # a date (2024-10-26, 10/26/2024), a phone number (555-1234), a ZIP+4, "24/7" or a paper's DOI (10.1000/182): not a sum. ("1/3" is a sum)
        return None
    # "200 + 10%" is 220, as everywhere else (and "100 - 20%" 80): taken for 10/100, it was 200.1. Only that alone,
    # where it's plain what the percent is of; mixed into more ("10 - 5 + 10%"), no answer rather than a wrong one
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([+-])\s*(\d+(?:\.\d+)?)\s*%", q)
    if m:
        q = f"{m.group(1)}*(1{m.group(2)}{m.group(3)}/100)"
    elif re.search(r"[\d)]\s*[+-]\s*\d+(?:\.\d+)?\s*%(?!\s*[\d(])", q):
        return None
    q = re.sub(r"(\d+(?:\.\d+)?)\s*%(?!\s*[\d(])", r"(\1/100)", q)  # "20% * 50" (but "10 % 3" is a remainder)
    # Worth answering only if there's arithmetic in it: "2024" or "pi" alone isn't a question
    if not re.search(r"\d", q) or not re.search(r"[-+*/%(]|\b(?:" + "|".join(_FUNCS) + r")\b", q):
        return None
    if re.search(r"[a-z]", re.sub(r"\b(?:" + "|".join(list(_FUNCS) + list(_NAMES)) + r")\b", "", q)):
        return None  # other words: a search, not a sum
    try:
        value = _eval(ast.parse(q, mode="eval"))
    except (SyntaxError, ValueError, TypeError, ZeroDivisionError, OverflowError, RecursionError):
        return None
    pretty = re.sub(r"^\s*=\s*|\s*=\s*$", "", text).strip().replace("**", "^").replace("*", "×").replace("/", "÷")
    pretty = re.sub(r"(?<=[\d)])\s+[xX]\s+(?=[\d(.-])", " × ", pretty)
    try:
        return Answer(_number(value), pretty, "math")
    except ValueError:
        return None


# --- Units ---------------------------------------------------------------------------------------

# unit → (dimension, factor to the base unit). Temperatures are handled on their own.
_UNITS = {}
for names, dim, factor in [
    (("mm", "millimeter", "millimeters", "millimetre", "millimetres"), "length", 0.001),
    (("cm", "centimeter", "centimeters", "centimetre", "centimetres"), "length", 0.01),
    (("m", "meter", "meters", "metre", "metres"), "length", 1.0),
    (("km", "kilometer", "kilometers", "kilometre", "kilometres"), "length", 1000.0),
    (("in", "inch", "inches", '"'), "length", 0.0254),
    (("ft", "foot", "feet", "'"), "length", 0.3048),
    (("yd", "yard", "yards"), "length", 0.9144),
    (("mi", "mile", "miles"), "length", 1609.344),
    (("nmi", "nautical mile", "nautical miles"), "length", 1852.0),
    (("mg", "milligram", "milligrams"), "mass", 1e-6),
    (("g", "gram", "grams"), "mass", 0.001),
    (("kg", "kilo", "kilos", "kilogram", "kilograms"), "mass", 1.0),
    (("t", "tonne", "tonnes", "metric ton"), "mass", 1000.0),
    (("oz", "ounce", "ounces"), "mass", 0.028349523125),
    (("lb", "lbs", "pound", "pounds"), "mass", 0.45359237),
    (("st", "stone", "stones"), "mass", 6.35029318),
    (("ml", "milliliter", "milliliters", "millilitre", "millilitres"), "volume", 0.001),
    (("l", "liter", "liters", "litre", "litres"), "volume", 1.0),
    (("tsp", "teaspoon", "teaspoons"), "volume", 0.00492892159375),
    (("tbsp", "tablespoon", "tablespoons"), "volume", 0.01478676478125),
    (("floz", "fl oz", "fluid ounce", "fluid ounces"), "volume", 0.0295735295625),
    (("cup", "cups"), "volume", 0.2365882365),
    (("pt", "pint", "pints"), "volume", 0.473176473),
    (("qt", "quart", "quarts"), "volume", 0.946352946),
    (("gal", "gallon", "gallons"), "volume", 3.785411784),
    (("sq m", "m2", "m²", "square meter", "square meters", "square metre", "square metres"), "area", 1.0),
    (("sq km", "km2", "km²", "square kilometer", "square kilometers", "square kilometre", "square kilometres"),
     "area", 1e6),
    (("sq in", "in2", "in²", "square inch", "square inches"), "area", 0.0254 ** 2),
    (("sq ft", "sqft", "ft2", "ft²", "square foot", "square feet"), "area", 0.3048 ** 2),
    (("sq mi", "mi2", "mi²", "square mile", "square miles"), "area", 1609.344 ** 2),
    (("acre", "acres"), "area", 4046.8564224),
    (("ha", "hectare", "hectares"), "area", 1e4),
    (("pa", "pascal", "pascals"), "pressure", 1.0),
    (("kpa", "kilopascal", "kilopascals"), "pressure", 1e3),
    (("bar", "bars"), "pressure", 1e5),
    (("atm", "atmosphere", "atmospheres"), "pressure", 101325.0),
    (("psi",), "pressure", 6894.757293168),
    (("mmhg",), "pressure", 133.322387415),
    (("torr",), "pressure", 101325 / 760),
    (("j", "joule", "joules"), "energy", 1.0),
    (("kj", "kilojoule", "kilojoules"), "energy", 1e3),
    (("cal",), "energy", 4.184),
    (("kcal", "calorie", "calories", "kilocalorie", "kilocalories"), "energy", 4184.0),  # (a food's Calories)
    (("wh", "watt hour", "watt hours"), "energy", 3600.0),
    (("kwh", "kilowatt hour", "kilowatt hours"), "energy", 3.6e6),
    (("m/s", "mps"), "speed", 1.0),
    (("km/h", "kmh", "kph"), "speed", 1 / 3.6),
    (("mph",), "speed", 0.44704),
    (("knot", "knots", "kn"), "speed", 0.514444),
    (("b", "byte", "bytes"), "data", 1.0),
    (("kb", "kilobyte", "kilobytes"), "data", 1e3),
    (("mb", "megabyte", "megabytes"), "data", 1e6),
    (("gb", "gigabyte", "gigabytes"), "data", 1e9),
    (("tb", "terabyte", "terabytes"), "data", 1e12),
    (("kib",), "data", 1024.0), (("mib",), "data", 1024.0 ** 2), (("gib",), "data", 1024.0 ** 3),
    (("ms", "millisecond", "milliseconds"), "time", 0.001),
    (("s", "sec", "secs", "second", "seconds"), "time", 1.0),
    (("min", "mins", "minute", "minutes"), "time", 60.0),
    (("h", "hr", "hrs", "hour", "hours"), "time", 3600.0),
    (("day", "days"), "time", 86400.0),
    (("week", "weeks", "wk"), "time", 604800.0),
    (("year", "years", "yr", "yrs"), "time", 31557600.0),
]:
    for name in names:
        _UNITS[name] = (dim, factor, names[0])

# How each unit is written in an answer (the first name in the table above, unless it's here)
_DISPLAY = {"b": "B", "kb": "KB", "mb": "MB", "gb": "GB", "tb": "TB", "kib": "KiB", "mib": "MiB", "gib": "GiB",
            "cup": "cups", "floz": "fl oz", "knot": "knots", "day": "days", "week": "weeks", "year": "years",
            "l": "L", "ml": "mL", "acre": "acres", "pa": "Pa", "kpa": "kPa", "mmhg": "mmHg", "torr": "Torr", "j": "J",
            "kj": "kJ", "wh": "Wh", "kwh": "kWh"}
_ONE = {"cups": "cup", "knots": "knot", "days": "day", "weeks": "week", "years": "year", "acres": "acre"}

_TEMPS = {"c": "°C", "°c": "°C", "celsius": "°C", "f": "°F", "°f": "°F", "fahrenheit": "°F",
          "k": "K", "kelvin": "K"}


def _to_celsius(value, unit):
    return {"°C": value, "°F": (value - 32) * 5 / 9, "K": value - 273.15}[unit]


def _from_celsius(value, unit):
    return {"°C": value, "°F": value * 9 / 5 + 32, "K": value + 273.15}[unit]


def _short(value: float) -> str:
    if value == 0:
        return "0"
    digits = max(0, 4 - int(math.floor(math.log10(abs(value)))) - 1)
    if digits > 6:
        return f"{value:.4g}"  # (a tiny amount, 1 mg in tonnes: 1e-09, not "0")
    text = f"{value:,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _amount(value: float, unit: str) -> str:
    """"1 cup", "2 cups"."""
    said = _short(value)
    return f"{said} {_ONE.get(unit, unit) if said == '1' else unit}"


def _feet_and_inches(q: str) -> Answer | None:
    """A height as people say one: 6'2" in cm, 5 foot 10 to meters."""
    m = re.fullmatch(r"(\d+)\s*(?:'|ft|foot|feet)\s*(\d+(?:\.\d+)?)\s*(?:\"|''|in|inch|inches)?\s+(?:in|to|as|into|=)\s+"
                     r"([a-z]+)", q)
    if not m or float(m.group(2)) >= 12 or _UNITS.get(m.group(3), ("",))[0] != "length":
        return None
    feet, inches = int(m.group(1)), float(m.group(2))
    _dim, factor, unit = _UNITS[m.group(3)]
    return Answer(_amount((feet * 12 + inches) * 0.0254 / factor, _DISPLAY.get(unit, unit)), f"{feet}′ {inches:g}″", "unit")


def convert(text: str) -> Answer | None:
    q = text.lower().strip().replace("’", "'").replace("′", "'").replace("”", '"').replace("″", '"')
    tall = _feet_and_inches(q)
    if tall is not None:
        return tall
    m = re.fullmatch(r"(?:(\d+)\s+)?(?:(\d+)/(\d+)|(-?[\d.,]+))\s*([a-z°/'\" ²]+?|[a-z]+2)\s+(?:in|to|as|into|=)\s+"
                     r"([a-z°/'\" ²]+?|[a-z]+2)", q)
    if not m or (m.group(1) and not m.group(2)):
        return None
    try:
        if m.group(2):  # (a recipe's: 1/2, or 1 1/2)
            value = int(m.group(1) or 0) + int(m.group(2)) / int(m.group(3))
        else:
            value = float(m.group(4).replace(",", ""))
    except (ValueError, ZeroDivisionError):
        return None
    src, dst = (re.sub(r"^(?:°|degrees?|deg)\s*(?=[a-z])", "", u.strip()) for u in m.group(5, 6))
    if src in _TEMPS and dst in _TEMPS:
        a, b = _TEMPS[src], _TEMPS[dst]
        result = _from_celsius(_to_celsius(value, a), b)
        return Answer(f"{_short(result)} {b}", f"{_short(value)} {a}", "unit")
    if src in _UNITS and dst in _UNITS and _UNITS[src][0] == _UNITS[dst][0]:
        (_dim, f1, s1), (_dim2, f2, s2) = _UNITS[src], _UNITS[dst]
        s1, s2 = _DISPLAY.get(s1, s1), _DISPLAY.get(s2, s2)
        return Answer(_amount(value * f1 / f2, s2), _amount(value, s1), "unit")
    return None


# --- Time zones ----------------------------------------------------------------------------------

_ALIASES = {"nyc": "America/New_York", "new york": "America/New_York", "sf": "America/Los_Angeles",
            "san francisco": "America/Los_Angeles", "la": "America/Los_Angeles", "seattle": "America/Los_Angeles",
            "london": "Europe/London", "uk": "Europe/London", "paris": "Europe/Paris", "berlin": "Europe/Berlin",
            "madrid": "Europe/Madrid", "rome": "Europe/Rome", "beijing": "Asia/Shanghai", "china": "Asia/Shanghai",
            "india": "Asia/Kolkata", "delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata", "bangalore": "Asia/Kolkata",
            "japan": "Asia/Tokyo", "sydney": "Australia/Sydney", "dallas": "America/Chicago",
            "houston": "America/Chicago", "austin": "America/Chicago", "boston": "America/New_York",
            "miami": "America/New_York", "atlanta": "America/New_York", "dc": "America/New_York",
            "washington": "America/New_York", "toronto": "America/Toronto", "vancouver": "America/Vancouver",
            "mexico city": "America/Mexico_City", "dubai": "Asia/Dubai", "singapore": "Asia/Singapore",
            "hong kong": "Asia/Hong_Kong", "seoul": "Asia/Seoul", "korea": "Asia/Seoul", "denver": "America/Denver",
            "phoenix": "America/Phoenix", "hawaii": "Pacific/Honolulu", "honolulu": "Pacific/Honolulu",
            "utc": "UTC", "gmt": "UTC", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles",
            "est": "America/New_York", "edt": "America/New_York", "cst": "America/Chicago", "cdt": "America/Chicago",
            "mst": "America/Denver", "cet": "Europe/Paris"}
_zones = None


def find_zone(place: str) -> str | None:
    global _zones
    place = place.strip().lower()
    if place in _ALIASES:
        return _ALIASES[place]
    if _zones is None:
        # (not Etc/GMT+5 and the like: those count backwards, so "gmt+5" would be five hours behind)
        _zones = {z.rsplit("/", 1)[-1].replace("_", " ").lower(): z for z in available_timezones()
                  if "/" in z and not z.startswith("Etc/")}
    return _zones.get(place)


def fixed_zone(place: str) -> datetime.timezone | None:
    """"utc+5", "gmt-3:30": a fixed offset from UTC, the way people write it."""
    m = re.fullmatch(r"(?:utc|gmt)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?", place.strip().lower())
    if not m:
        return None
    minutes = int(m.group(2)) * 60 + int(m.group(3) or 0)
    if minutes > 14 * 60:
        return None
    return datetime.timezone(datetime.timedelta(minutes=minutes if m.group(1) == "+" else -minutes))


def world_time(text: str, now: datetime.datetime | None = None) -> Answer | None:
    m = (re.fullmatch(r"\s*(?:what\s+)?(?:time\s+(?:is\s+it\s+)?in|time\s+at)\s+(.+?)\s*\??", text.lower())
         or re.fullmatch(r"\s*(.+?)\s+time\s*\??", text.lower()))
    if not m:
        return None
    zone = fixed_zone(m.group(1)) or find_zone(m.group(1))
    if zone is None:
        return None
    now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(
        zone if isinstance(zone, datetime.timezone) else ZoneInfo(zone))
    local = datetime.datetime.now().astimezone()
    offset = (now.utcoffset() - local.utcoffset()).total_seconds() / 3600
    diff = "same as here" if offset == 0 else f"{abs(offset):g} hour{'s' if abs(offset) != 1 else ''} " \
                                              f"{'ahead' if offset > 0 else 'behind'}"
    place = m.group(1).strip()
    place = place.upper() if len(place) <= 3 or isinstance(zone, datetime.timezone) else place.title()
    return Answer(now.strftime(portable("%-I:%M %p · %a %b %-d")), f"Time in {place} ({diff})", "time")


def time_between(text: str, now: datetime.datetime | None = None) -> Answer | None:
    """A time in one place, in another: "3pm est in london", or "5pm in tokyo" (5 PM where you are)."""
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?:\s+(.+?))?\s+(?:in|to)\s+(.+?)\s*\??", text.lower())
    if not m or not (m.group(2) or m.group(3)):  # ("5 est to pst": five what?)
        return None
    hour, minute, half, start, end = int(m.group(1)), int(m.group(2) or 0), m.group(3), m.group(4), m.group(5)
    if minute > 59 or (not 1 <= hour <= 12 if half else hour > 23):
        return None
    if half:
        hour = hour % 12 + (12 if half[0] == "p" else 0)
    zones = [fixed_zone(p) or find_zone(p) if p else None for p in (start, end)]
    if zones[1] is None or (start and zones[0] is None):
        return None
    zones = [ZoneInfo(z) if isinstance(z, str) else z for z in zones]
    now = (now or datetime.datetime.now(datetime.timezone.utc)).astimezone(zones[0])  # (None: here)
    at = datetime.datetime(now.year, now.month, now.day, hour, minute, tzinfo=zones[0])
    at = at.astimezone() if zones[0] is None else at

    def called(place):
        return place.upper() if len(place) <= 3 or fixed_zone(place) else place.title()
    there = at.astimezone(zones[1])
    return Answer(there.strftime(portable("%-I:%M %p · %a %b %-d")),
                  f"{at.strftime(portable('%-I:%M %p'))} {called(start) if start else 'here'}, in {called(end)}", "time")


# --- Colors ---------------------------------------------------------------------------------------

def color(text: str) -> Answer | None:
    q = text.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{6}|[0-9a-f]{3})", q)  # the # is required: "facade" is a word, not a color
    if m:
        hexa = m.group(1)
        if len(hexa) == 3:
            hexa = "".join(c * 2 for c in hexa)
        r, g, b = (int(hexa[i:i + 2], 16) for i in (0, 2, 4))
    else:
        m = re.fullmatch(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*[\d.]+)?\s*\)", q)
        if not m:
            return None
        r, g, b = (min(int(x), 255) for x in m.groups())
    hexa = f"#{r:02x}{g:02x}{b:02x}"
    mx, mn = max(r, g, b) / 255, min(r, g, b) / 255
    light = (mx + mn) / 2
    sat = 0 if mx == mn else (mx - mn) / (1 - abs(2 * light - 1))
    if mx == mn:
        hue = 0
    elif mx == r / 255:
        hue = 60 * (((g - b) / 255 / (mx - mn)) % 6)
    elif mx == g / 255:
        hue = 60 * ((b - r) / 255 / (mx - mn) + 2)
    else:
        hue = 60 * ((r - g) / 255 / (mx - mn) + 4)
    return Answer(hexa, f"rgb({r}, {g}, {b}) · hsl({round(hue)}, {round(sat * 100)}%, {round(light * 100)}%)",
                  "color", hexa)


def answer(text: str) -> Answer | None:
    """The instant answer to what's typed, if there is one."""
    if not text or len(text) > 200:
        return None
    for solver in (color, convert, world_time, time_between, calculate):
        found = solver(text)
        if found is not None:
            return found
    return None
