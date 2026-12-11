"""UTC cron matching for explicit ticks; no background scheduler is installed."""

from datetime import datetime, timezone
import re


DESCRIPTORS = {
    "@annually": "0 0 1 1 *",
    "@yearly": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}
MONTHS = {
    name: index + 1
    for index, name in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())
}
DAYS = {name: index for index, name in enumerate("SUN MON TUE WED THU FRI SAT".split())}


def _field(expression, low, high, aliases=None):
    aliases = aliases or {}

    def integer(token):
        value = aliases.get(token.upper())
        if value is None:
            if not re.fullmatch(r"[0-9]+", token):
                raise ValueError("Invalid cron field")
            value = int(token)
        if not low <= value <= high:
            raise ValueError("Cron field is out of range")
        return value

    result = set()
    for term in expression.split(","):
        pieces = term.split("/")
        if len(pieces) > 2:
            raise ValueError("Invalid cron step")
        step = 1
        if len(pieces) == 2:
            if not re.fullmatch(r"[0-9]+", pieces[1]) or int(pieces[1]) <= 0:
                raise ValueError("Cron step must be a positive integer")
            step = int(pieces[1])
        bounds = pieces[0]
        if bounds == "*":
            start, end = low, high
        elif "-" in bounds:
            pair = bounds.split("-")
            if len(pair) != 2:
                raise ValueError("Invalid cron range")
            start, end = map(integer, pair)
        else:
            start = integer(bounds)
            end = high if len(pieces) == 2 else start
        if start > end:
            raise ValueError("Cron ranges must be increasing")
        result.update(range(start, end + 1, step))
    return result


def slot(expression, timestamp):
    expression = expression.strip()
    if expression.startswith("@every "):
        duration = expression[7:].strip()
        pieces = re.findall(r"([0-9]+(?:\.[0-9]+)?)(ms|us|ns|s|m|h)", duration)
        if not pieces or "".join(number + unit for number, unit in pieces) != duration:
            raise ValueError("Unsupported @every duration")
        seconds = sum(
            float(number)
            * {"h": 3600, "m": 60, "s": 1, "ms": 0.001, "us": 0.000001, "ns": 0.000000001}[unit]
            for number, unit in pieces
        )
        if not 1 <= seconds <= 31_536_000:
            raise ValueError("Local schedule durations must be between one second and one year")
        return str(int(timestamp // seconds))
    expression = DESCRIPTORS.get(expression, expression)
    parts = expression.split()
    if len(parts) != 5:
        raise ValueError("Schedules require five UTC cron fields")
    minutes = _field(parts[0], 0, 59)
    hours = _field(parts[1], 0, 23)
    dates = _field(parts[2], 1, 31)
    months = _field(parts[3], 1, 12, MONTHS)
    weekdays = {day % 7 for day in _field(parts[4], 0, 7, DAYS)}
    current = datetime.fromtimestamp(timestamp, timezone.utc)
    day_match, weekday_match = current.day in dates, (current.weekday() + 1) % 7 in weekdays
    calendar_match = (
        day_match and weekday_match
        if parts[2].startswith("*") or parts[4].startswith("*")
        else day_match or weekday_match
    )
    if (
        current.minute in minutes
        and current.hour in hours
        and current.month in months
        and calendar_match
    ):
        return current.strftime("%Y-%m-%dT%H:%MZ")
    return None
