# Days, as people type them and as Eclipse says them: when a Constellation's due, and what a Countdown Moon counts to.

import datetime
import re


def date_of(iso) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(iso)
    except (TypeError, ValueError):
        return None


MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")  # (Python's own follow the Mac's language)


def day_in(typed, today=None) -> str:
    """The day that's typed ("Jan 15", "15 January 2027", "1/15", "2027-01-15"), as 2027-01-15, or "". With no year, it's the
    next one there is."""
    today = today or datetime.date.today()
    said = " ".join(re.sub(r"(?<=\d)(st|nd|rd|th)\b|[,.]", " ", typed.lower()).split())
    year = ""
    if found := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", said):
        year, month, day = found.groups()
    elif found := re.fullmatch(r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}|\d{2}))?", said):
        month, day, year = found.groups("")
    elif found := re.fullmatch(r"([a-z]{3,9}) (\d{1,2})(?: (\d{4}))?", said) or re.fullmatch(r"(\d{1,2}) ([a-z]{3,9})(?: (\d{4}))?", said):
        month, day, year = found.groups("")
        if month.isdecimal():
            month, day = day, month
        whole = next((n for n in range(12) if MONTHS[n].lower().startswith(month) or month == "sept" and n == 8), None)
        if whole is None:
            return ""
        month = whole + 1
    else:
        return ""
    year = int(year) + (2000 if len(year) == 2 else 0) if year else 0
    for y in (year,) if year else range(today.year, today.year + 9):  # (Feb 29: the next there is)
        try:
            when = datetime.date(y, int(month), int(day))
        except ValueError:
            continue
        if year or when >= today:
            return when.isoformat()
    return ""


def day_words(iso, today=None) -> str:
    """"Jan 15", with its year if that isn't this one or the next half year's."""
    when, today = date_of(iso), today or datetime.date.today()
    if when is None:
        return ""
    return f"{MONTHS[when.month - 1][:3]} {when.day}" + ("" if 0 <= (when - today).days < 180 else f", {when.year}")


def day_and_name(typed, today=None) -> tuple[str, str]:
    """"Biology paper Jan 15", or "Jan 15, biology paper": (the day, what it's for), or ("", "") if there's no day in it."""
    words = typed.split()
    for n in range(min(len(words), 4), 0, -1):
        for day, rest in ((words[-n:], words[:-n]), (words[:n], words[n:])):
            if found := day_in(" ".join(day), today):
                name = re.sub(r"^(?:for|to|until|till)\s+|[\s,:;–-]+(?:on|is|by|due|due on|is due|is on)$", "", " ".join(rest).strip(" ,:;–-"), flags=re.IGNORECASE)
                return found, name.strip(" ,:;–-")[:80]
    return "", ""
