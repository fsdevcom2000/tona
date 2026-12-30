"""Repeating recordings: the same local time on chosen weekdays (Monday is 0)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def zone(name: str) -> ZoneInfo | None:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def occurrence(days: str, at: str, timezone: str, not_before: int) -> int:
    """First unix time >= not_before that is on one of the days at the local time "HH:MM".

    Computed in the listener's time zone, so daylight saving time does not shift the hour.
    """
    tz = zone(timezone)
    hour, minute = map(int, at.split(":"))
    day = datetime.fromtimestamp(not_before, tz).date()
    for offset in range(9):
        date = day + timedelta(days=offset)
        if str(date.weekday()) in days:
            start = int(datetime(date.year, date.month, date.day, hour, minute, tzinfo=tz).timestamp())
            if start >= not_before:
                return start
    raise ValueError("no weekdays chosen")


def intervals(row: dict, until: int) -> list[tuple[int, int]]:
    """Planned (start, end) pairs of a recording up to a moment, repeats included."""
    start, found = row["start_at"], []
    while start <= until:
        found.append((start, start + row["duration"]))
        if not row["repeat_days"]:
            break
        start = occurrence(row["repeat_days"], row["repeat_time"], row["timezone"], start + 60)
    return found
