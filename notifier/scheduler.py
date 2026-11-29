"""Recurring and one-off jobs, loaded from a TOML schedule file or built by the CLI."""

from __future__ import annotations

import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import time as Time
from pathlib import Path
from typing import Any

from .client import Notification, NtfyClient, NtfyError, parse_priority
from .console import log
from .timeparse import ALL_DAYS, Window, parse_days, parse_duration, parse_time_of_day, parse_when, parse_window


class ScheduleError(ValueError):
    """The schedule file is malformed."""


@dataclass
class Job:
    name: str
    notification: Notification
    every: float | None = None  # seconds between runs
    daily: Time | None = None  # time of day
    at: datetime | None = None  # single run
    days: frozenset[int] = ALL_DAYS
    window: Window | None = None
    max_runs: int | None = None
    runs: int = 0
    next_run: datetime | None = None

    def start(self, now: datetime, *, immediately: bool = False) -> None:
        self.next_run = self._allowed(now) if immediately and self.every else self.next_after(now)

    def next_after(self, after: datetime) -> datetime | None:
        """The first run strictly after ``after``, or ``None`` when the job is finished."""
        if self.max_runs is not None and self.runs >= self.max_runs:
            return None
        if self.at:
            return self.at if self.at > after else None
        if self.every:
            return self._allowed(after + timedelta(seconds=self.every))
        for offset in range(8):
            candidate = datetime.combine(after.date() + timedelta(days=offset), self.daily)
            if candidate > after and candidate.weekday() in self.days:
                return candidate
        return None

    def _allowed(self, candidate: datetime) -> datetime:
        """Push an interval run forward until it lands on an allowed day and inside the window."""
        for _ in range(16):
            if self.window and not self.window.contains(candidate.time()):
                candidate = self.window.next_open(candidate)
            elif candidate.weekday() not in self.days:
                candidate = datetime.combine(candidate.date() + timedelta(days=1), Time())
            else:
                return candidate
        return candidate


def run_jobs(jobs: list[Job], client: NtfyClient, *, schedule_path: Path | None = None,
             immediately: bool = False, poll: float = 30.0) -> None:
    """Fire jobs as they come due until none are left (or forever, for recurring ones).

    When ``schedule_path`` is given, the file is reloaded whenever it changes.
    """
    mtime = schedule_path.stat().st_mtime if schedule_path else None
    _start(jobs, immediately)
    while True:
        if schedule_path and (current := schedule_path.stat().st_mtime) != mtime:
            mtime = current
            try:
                jobs = load_schedule(schedule_path)
            except (ScheduleError, OSError, tomllib.TOMLDecodeError) as exc:
                log(f"Not reloading {schedule_path.name}: {exc}")
            else:
                log(f"Reloaded {schedule_path.name}")
                _start(jobs, immediately=False)

        pending = [job for job in jobs if job.next_run]
        if not pending:
            log("Nothing left to schedule.")
            return
        job = min(pending, key=lambda j: j.next_run)
        wait = (job.next_run - datetime.now()).total_seconds()
        if wait > 0:
            time.sleep(min(wait, poll))
            continue

        try:
            client.publish(job.notification)
            log(f"Sent: {job.name}")
        except NtfyError as exc:
            log(f"Failed to send {job.name}: {exc}")
        job.runs += 1
        now = datetime.now()
        upcoming = job.next_after(job.next_run)
        if upcoming and upcoming <= now:  # we fell behind (e.g. the computer slept): don't burst
            upcoming = job.next_after(now)
        job.next_run = upcoming
        if upcoming:
            log(f"Next {job.name}: {upcoming:%a %d %b %H:%M:%S}")


def _start(jobs: list[Job], immediately: bool) -> None:
    now = datetime.now()
    for job in jobs:
        job.start(now, immediately=immediately)
        if job.next_run:
            log(f"Scheduled {job.name}: {job.next_run:%a %d %b %H:%M:%S}")
        else:
            log(f"Skipping {job.name}: its time has passed")


_NOTIFICATION_KEYS = {"message", "title", "priority", "tags", "click", "attach", "icon", "markdown"}
_JOB_KEYS = {"name", "every", "daily", "at", "days", "between", "count", "enabled"}


def load_schedule(path: Path) -> list[Job]:
    """Read ``[defaults]`` and ``[[job]]`` tables from a TOML file."""
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    defaults = data.get("defaults", {})
    raw_jobs = data.get("job", [])
    if not raw_jobs:
        raise ScheduleError(f"{path}: no [[job]] entries found")
    jobs = [_parse_job(defaults | raw, index) for index, raw in enumerate(raw_jobs, 1)]
    return [job for job in jobs if job is not None]


def _parse_job(raw: dict[str, Any], index: int) -> Job | None:
    name = str(raw.get("name") or f"job #{index}")
    try:
        if unknown := set(raw) - _NOTIFICATION_KEYS - _JOB_KEYS:
            raise ValueError(f"unknown keys: {', '.join(sorted(unknown))}")
        triggers = [key for key in ("every", "daily", "at") if key in raw]
        if len(triggers) != 1:
            raise ValueError("needs exactly one of 'every', 'daily' or 'at'")
        if not raw.get("enabled", True):
            return None

        tags = raw.get("tags", [])
        notification = Notification(
            message=str(raw.get("message", name)),
            title=raw.get("title", name),
            priority=parse_priority(raw.get("priority")),
            tags=tags.replace(",", " ").split() if isinstance(tags, str) else list(tags),
            click=raw.get("click"),
            attach=raw.get("attach"),
            icon=raw.get("icon"),
            markdown=bool(raw.get("markdown", False)),
        )
        job = Job(name=name, notification=notification, max_runs=raw.get("count"))
        if "every" in raw:
            job.every = parse_duration(str(raw["every"]))
        elif "daily" in raw:
            daily = raw["daily"]
            job.daily = daily if isinstance(daily, Time) else parse_time_of_day(str(daily))
        else:
            at = raw["at"]
            if not isinstance(at, datetime):
                at = parse_when(str(at))
            job.at = at.astimezone().replace(tzinfo=None) if at.tzinfo else at
        if "days" in raw:
            job.days = parse_days(raw["days"])
        if "between" in raw:
            job.window = parse_window(raw["between"])
    except ValueError as exc:
        raise ScheduleError(f"{name}: {exc}") from None
    return job
