"""Parse strings like '90s', '1h30m', '1.5h' into seconds."""
import re

UNITS = {
    "s": 1,
    "m": 60,
    "h": 3600,
    "d": 86400,
}

TOKEN = re.compile(r"(\d+(?:\.\d+)?)([smhd])")


def parse_duration(text):
    """Return the total number of seconds in a duration string."""
    if text is None:
        raise ValueError("duration must be a string")
    cleaned = text.strip().lower().replace(" ", "")
    if not cleaned:
        raise ValueError("empty duration")

    total = 0.0
    matched = ""
    for value, unit in TOKEN.findall(cleaned):
        total += float(value) * UNITS[unit]
        matched += value + unit

    if matched != cleaned:
        raise ValueError("could not parse %r" % text)
    return int(total) if total == int(total) else total
