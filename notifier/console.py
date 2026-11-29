"""Terminal output: timestamped log lines and a live countdown."""

from __future__ import annotations

import sys
import time
from datetime import datetime

from .timeparse import format_clock


def log(message: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {message}", flush=True)


def format_moment(epoch: float) -> str:
    moment = datetime.fromtimestamp(epoch)
    return f"{moment:%H:%M:%S}" if moment.date() == datetime.now().date() else f"{moment:%a %d %b %H:%M}"


def wait_until(deadline: float, label: str, *, display_end: float | None = None, quiet: bool = False) -> None:
    """Sleep until the epoch ``deadline``, drawing a one-line countdown when on a terminal.

    Uses wall-clock time so that waits survive the computer sleeping.
    """
    display_end = display_end or deadline
    live = not quiet and sys.stdout.isatty()
    width = 0
    try:
        while (remaining := deadline - time.time()) > 0:
            if live:
                line = f"\r{label}: {format_clock(display_end - time.time())} left "
                width = max(width, len(line))
                print(line, end="", flush=True)
            time.sleep(min(1.0, remaining))
    finally:
        if live and width:
            print("\r" + " " * width + "\r", end="", flush=True)
