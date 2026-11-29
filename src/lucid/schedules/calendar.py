"""Five-field civil-time cron. Run first folds once and omit nonexistent minutes."""

import re
from datetime import UTC, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import CroniterError, croniter


@lru_cache(maxsize=256)
def spec(expression: str):
    fields = expression.lower().split()
    if len(fields) != 5 or len(expression) > 120:
        raise ValueError("Use a five-field cron expression.")
    names = {
        "jan",
        "feb",
        "mar",
        "apr",
        "may",
        "jun",
        "jul",
        "aug",
        "sep",
        "oct",
        "nov",
        "dec",
        "sun",
        "mon",
        "tue",
        "wed",
        "thu",
        "fri",
        "sat",
    }
    if any(not re.fullmatch(r"[a-z0-9*,/\-]+", field) for field in fields) or any(
        name not in names for name in re.findall("[a-z]+", " ".join(fields))
    ):
        raise ValueError("Use standard five-field cron ranges, lists and steps.")
    try:
        parsed = croniter(" ".join(fields), datetime(2024, 1, 1), max_years_between_matches=8)
        parsed.get_next(datetime)  # Reject impossible schedules.
    except (CroniterError, ValueError, OverflowError) as exc:
        raise ValueError("Cron expression has no valid occurrence.") from exc
    minutes, hours = parsed.expanded[:2]
    minutes = range(60) if minutes == ["*"] else minutes
    hours = range(24) if hours == ["*"] else hours
    return "0 0 " + " ".join(fields[2:]), tuple((h, m) for h in hours for m in minutes)


def zone(value):
    try:
        return ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError("Choose a named IANA time zone.") from exc


def dates(expression, start):
    day_rule, _ = spec(expression)
    iterator = croniter(
        day_rule,
        datetime.combine(start, time.min) - timedelta(seconds=1),
        max_years_between_matches=8,
    )
    while True:
        yield iterator.get_next(datetime).date()


def slots(day, times, tz):
    for hour, minute in times:
        wall = datetime.combine(day, time(hour, minute))
        instant = wall.replace(tzinfo=tz, fold=0).astimezone(UTC)
        if instant.astimezone(tz).replace(tzinfo=None) == wall:
            yield instant


def upcoming(expression, timezone, after, count=1):
    tz = zone(timezone)
    _, times = spec(expression)
    result = []
    for day in dates(expression, after.astimezone(tz).date()):
        for candidate in slots(day, times, tz):
            if candidate > after:
                result.append(candidate)
                if len(result) == count:
                    return result


def due_range(expression, timezone, first, through):
    """Count inclusive elapsed slots by whole days, expanding only edge/transition days."""
    tz = zone(timezone)
    _, times = spec(expression)
    start, end = first.astimezone(tz).date(), through.astimezone(tz).date()
    count, latest, penultimate = 0, None, None
    for day in dates(expression, start):
        if day > end:
            break
        midnight = datetime.combine(day, time.min, tz)
        tomorrow = datetime.combine(day + timedelta(days=1), time.min, tz)
        if start < day < end and midnight.utcoffset() == tomorrow.utcoffset():
            tail = list(slots(day, times[-2:], tz))
            if tail:
                penultimate, latest = (tail[-2] if len(tail) > 1 else latest), tail[-1]
                count += len(times)
        else:
            for slot in slots(day, times, tz):
                if first <= slot <= through:
                    penultimate, latest = latest, slot
                    count += 1
    return count, latest, penultimate


def bounds(when: datetime, timezone: str, window: str):
    tz = zone(timezone)
    day = when.astimezone(tz).date()
    if window == "previous_week":
        end = day - timedelta(days=day.weekday())
        start = end - timedelta(days=7)
    else:
        end, start = day, day - timedelta(days=1)
    return tuple(datetime.combine(d, time.min, tz).astimezone(UTC) for d in (start, end))
