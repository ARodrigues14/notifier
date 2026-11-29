"""Minimal ntfy publisher built on the standard library.

Messages are published as JSON to the server root, which keeps titles and
bodies UTF-8 safe (HTTP headers are not).
"""

from __future__ import annotations

import base64
import dataclasses
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from . import __version__

PRIORITIES = {"min": 1, "low": 2, "default": 3, "high": 4, "max": 5, "urgent": 5}


class NtfyError(RuntimeError):
    """Raised when a notification cannot be delivered."""


def parse_priority(value: int | str | None) -> int | None:
    """Accept 1-5 or a name such as ``"high"``."""
    if value is None or value == "":
        return None
    if isinstance(value, int) or str(value).isdigit():
        level = int(value)
        if 1 <= level <= 5:
            return level
        raise ValueError(f"priority must be between 1 and 5, got {level}")
    try:
        return PRIORITIES[str(value).lower()]
    except KeyError:
        raise ValueError(f"unknown priority {value!r} (use 1-5 or {', '.join(PRIORITIES)})") from None


@dataclass
class Notification:
    message: str
    title: str | None = None
    priority: int | None = None
    tags: list[str] = field(default_factory=list)  # emoji shortcodes, e.g. "warning"
    click: str | None = None
    attach: str | None = None
    icon: str | None = None
    markdown: bool = False
    delay: str | None = None  # server-side delivery delay: "30m" or a unix timestamp

    def replace(self, **changes: Any) -> Notification:
        return dataclasses.replace(self, **changes)

    def to_payload(self, topic: str) -> dict[str, Any]:
        optional = {
            "title": self.title,
            "priority": self.priority,
            "tags": self.tags,
            "click": self.click,
            "attach": self.attach,
            "icon": self.icon,
            "markdown": self.markdown,
            "delay": self.delay,
        }
        return {"topic": topic, "message": self.message} | {k: v for k, v in optional.items() if v}


class NtfyClient:
    def __init__(
        self,
        server: str,
        topic: str | None,
        *,
        token: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout: float = 15.0,
        retries: int = 3,
        dry_run: bool = False,
    ) -> None:
        if not topic:
            raise NtfyError("no topic configured: run `notifier init` or pass --topic")
        self.server = server.rstrip("/")
        self.topic = topic
        self.timeout = timeout
        self.retries = retries
        self.dry_run = dry_run
        self._headers = {"Content-Type": "application/json", "User-Agent": f"notifier/{__version__}"}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        elif username and password:
            credentials = base64.b64encode(f"{username}:{password}".encode()).decode()
            self._headers["Authorization"] = f"Basic {credentials}"

    @property
    def subscribe_url(self) -> str:
        return f"{self.server}/{self.topic}"

    def publish(self, notification: Notification) -> dict[str, Any]:
        """Send a notification, retrying transient failures with backoff."""
        payload = notification.to_payload(self.topic)
        if self.dry_run:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return payload

        body = json.dumps(payload).encode()
        error = "unknown error"
        for attempt in range(1, self.retries + 1):
            request = urllib.request.Request(self.server, data=body, headers=self._headers, method="POST")
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    return json.loads(response.read() or b"{}")
            except urllib.error.HTTPError as exc:
                detail = _error_detail(exc)
                if exc.code < 500 and exc.code != 429:
                    raise NtfyError(f"ntfy rejected the message (HTTP {exc.code}): {detail}") from None
                error = f"HTTP {exc.code}: {detail}"
            except (urllib.error.URLError, OSError) as exc:
                error = str(getattr(exc, "reason", exc))
            if attempt < self.retries:
                time.sleep(2 ** (attempt - 1))
        raise NtfyError(f"could not reach {self.server} after {self.retries} attempts: {error}")


def _error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        return json.loads(exc.read()).get("error", exc.reason)
    except (ValueError, AttributeError, OSError):
        return str(exc.reason)
    finally:
        exc.close()
