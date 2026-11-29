"""Parsing and formatting of human-friendly durations, clock times and weekdays."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta

_UNITS = {
    **dict.fromkeys(("s", "sec", "secs", "second", "seconds"), 1),
    **dict.fromkeys(("m", "min", "mins", "minute", "minutes"), 60),
    **dict.fromkeys(("h", "hr", "hrs", "hour", "hours"), 3600),
    **dict.fromkeys(("d", "day", "days"), 86400),
    **dict.fromkeys(("w", "week", "weeks"), 604800),
}
_NUMBER = r"\d+(?:\.\d+)?"
_UNIT_PART = re.compile(rf"({_NUMBER})\s*([a-z]+)")
_UNIT_FORM = re.compile(rf"(?:{_NUMBER}\s*[a-z]+\s*)+")
_COLON_FORM = re.compile(r"\d+(?::\d{1,2}){1,2}")
_CLOCK = re.compile(r"(\d{1,2})(?:[:h](\d{2}))?(?::(\d{2}))?\s*(am|pm)?")

_DAY_NAMES = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY_GROUPS = {
    "daily": range(7),
    "everyday": range(7),
    "weekdays": range(5),
    "weekends": (5, 6),
    "weekend": (5, 6),
}
ALL_DAYS = frozenset(range(7))


def parse_duration(text: str) -> float:
    """Parse ``"90s"``, ``"25m"``, ``"1h30m"``, ``"25:00"`` or ``"10"`` into seconds.

    A bare number means minutes; ``[h:]mm:ss`` reads like a stopwatch.
    """
    s = text.strip().lower()
    if re.fullmatch(_NUMBER, s):
        seconds = float(s) * 60
    elif _COLON_FORM.fullmatch(s):
        seconds = 0.0
        for part in s.split(":"):
            seconds = seconds * 60 + int(part)
    elif _UNIT_FORM.fullmatch(s):
        seconds = 0.0
        for value, unit in _UNIT_PART.findall(s):
            if unit not in _UNITS:
                raise ValueError(f"unknown time unit {unit!r} in {text!r}")
            seconds += float(value) * _UNITS[unit]
    else:
        raise ValueError(f"cannot understand duration {text!r} (try 90s, 25m, 1h30m or 25:00)")
    if seconds <= 0:
        raise ValueError(f"duration must be positive: {text!r}")
    return seconds


def format_duration(seconds: float) -> str:
    """``3725`` -> ``"1h 2m 5s"``."""
    rest = round(seconds)
    parts = []
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60), ("s", 1)):
        value, rest = divmod(rest, size)
        if value:
            parts.append(f"{value}{unit}")
    return " ".join(parts) or "0s"


def format_clock(seconds: float) -> str:
    """Countdown style: ``"4:59"`` or ``"1:04:59"``."""
    minutes, secs = divmod(max(0, math.ceil(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def parse_time_of_day(text: str) -> time:
    """Parse ``"14:30"``, ``"14h30"``, ``"9:05:30"``, ``"2:30pm"`` or ``"7am"``."""
    match = _CLOCK.fullmatch(text.strip().lower())
    if not match or (match[2] is None and match[4] is None):
        raise ValueError(f"cannot understand time of day {text!r} (try 14:30 or 2:30pm)")
    hour, minute, second = int(match[1]), int(match[2] or 0), int(match[3] or 0)
    if match[4]:
        if not 1 <= hour <= 12:
            raise ValueError(f"invalid 12-hour time {text!r}")
        hour = hour % 12 + (12 if match[4] == "pm" else 0)
    return time(hour, minute, second)


def parse_when(text: str, now: datetime | None = None) -> datetime:
    """Parse an absolute moment: ``"14:30"``, ``"tomorrow 9am"`` or ``"2026-11-03 15:00"``.

    A bare time of day means its next occurrence (today, or tomorrow if it has passed).
    """
    now = now or datetime.now()
    s = text.strip().lower()
    tomorrow = s.startswith("tomorrow")
    if tomorrow:
        s = s.removeprefix("tomorrow").strip()
    try:
        moment = datetime.combine(now.date(), parse_time_of_day(s))
    except ValueError:
        if tomorrow:
            raise
        try:
            moment = datetime.fromisoformat(text.strip())
        except ValueError:
            raise ValueError(
                f"cannot understand {text!r} (try 14:30, 2:30pm, 'tomorrow 9:00' or '2026-11-03 15:00')"
            ) from None
        if moment.tzinfo:
            moment = moment.astimezone().replace(tzinfo=None)
        return moment
    if tomorrow or moment <= now:
        moment += timedelta(days=1)
    return moment


def parse_days(value: str | list[str]) -> frozenset[int]:
    """Parse ``"mon,wed,fri"``, ``"weekdays"`` or a list of names into weekday numbers (Mon=0)."""
    items = value.replace(",", " ").split() if isinstance(value, str) else value
    days: set[int] = set()
    for item in items:
        key = str(item).strip().lower()
        if key in _DAY_GROUPS:
            days.update(_DAY_GROUPS[key])
            continue
        matches = [i for i, name in enumerate(_DAY_NAMES) if len(key) >= 3 and name.startswith(key)]
        if not matches:
            raise ValueError(f"unknown day {item!r} (use mon..sun, weekdays, weekends or daily)")
        days.update(matches)
    if not days:
        raise ValueError("no days given")
    return frozenset(days)


@dataclass(frozen=True)
class Window:
    """Daily active hours, e.g. 09:00-21:00. May wrap past midnight (22:00-06:00)."""

    start: time
    end: time

    def contains(self, moment: time) -> bool:
        if self.start <= self.end:
            return self.start <= moment < self.end
        return moment >= self.start or moment < self.end

    def next_open(self, after: datetime) -> datetime:
        """The next moment at or after ``after`` when the window opens."""
        opening = datetime.combine(after.date(), self.start)
        return opening if opening >= after else opening + timedelta(days=1)


def parse_window(value: str | list[str]) -> Window:
    """Parse ``"09:00-21:00"`` or ``["09:00", "21:00"]``."""
    parts = value.split("-") if isinstance(value, str) else list(value)
    if len(parts) != 2:
        raise ValueError(f"expected a range like 09:00-21:00, got {value!r}")
    window = Window(parse_time_of_day(str(parts[0])), parse_time_of_day(str(parts[1])))
    if window.start == window.end:
        raise ValueError("the window's start and end must differ")
    return window
