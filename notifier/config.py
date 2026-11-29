"""Configuration: the config file, overridden by environment variables."""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass, fields
from pathlib import Path

DEFAULT_SERVER = "https://ntfy.sh"

_ENV = {
    "server": "NTFY_SERVER",
    "topic": "NTFY_TOPIC",
    "token": "NTFY_TOKEN",
    "username": "NTFY_USER",
    "password": "NTFY_PASSWORD",
}


def config_path() -> Path:
    """Location of the config file (``NOTIFIER_CONFIG`` overrides it)."""
    if override := os.environ.get("NOTIFIER_CONFIG"):
        return Path(override)
    base = os.environ.get("APPDATA" if os.name == "nt" else "XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "notifier" / "config.json"


def generate_topic() -> str:
    """A random, hard-to-guess topic name. Anyone who knows a topic can read it."""
    return f"notifier-{secrets.token_urlsafe(12)}"


@dataclass
class Config:
    server: str = DEFAULT_SERVER
    topic: str | None = None
    token: str | None = None
    username: str | None = None
    password: str | None = None

    @classmethod
    def load(cls, *, with_env: bool = True) -> Config:
        path = config_path()
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        known = {f.name for f in fields(cls)}
        config = cls(**{k: v for k, v in data.items() if k in known})
        if with_env:
            for name, var in _ENV.items():
                if value := os.environ.get(var):
                    setattr(config, name, value)
        return config

    def save(self) -> Path:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {k: v for k, v in asdict(self).items() if v}
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        if os.name != "nt" and (self.token or self.password):
            path.chmod(0o600)
        return path
