"""Command-line interface: ``notifier <command> ...``."""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import __version__
from .client import Notification, NtfyClient, NtfyError, parse_priority
from .config import Config, config_path, generate_topic
from .console import format_moment, log, wait_until
from .scheduler import Job, ScheduleError, load_schedule, run_jobs
from .timeparse import format_duration, parse_days, parse_duration, parse_when, parse_window

MIN_SERVER_DELAY = 10  # seconds; ntfy refuses shorter scheduled deliveries


# --- helpers ---------------------------------------------------------------

def _arg(parse: Callable):
    """Adapt a parser that raises ValueError into an argparse type with a readable error."""
    def convert(text: str):
        try:
            return parse(text)
        except ValueError as exc:
            raise argparse.ArgumentTypeError(str(exc)) from None
    convert.__name__ = parse.__name__
    return convert


def _csv(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


def _client(args: argparse.Namespace) -> NtfyClient:
    config = Config.load()
    return NtfyClient(
        args.server or config.server,
        args.topic or config.topic,
        token=config.token,
        username=config.username,
        password=config.password,
        dry_run=args.dry_run,
    )


def _note(args: argparse.Namespace, message: str, *, title: str | None = None, tags: tuple[str, ...] = (),
          priority: int | None = None, click: str | None = None) -> Notification:
    """Build a notification; options given on the command line win over the command's defaults."""
    return Notification(
        message=message,
        title=args.title or title,
        priority=args.priority or priority,
        tags=args.tags or list(tags),
        click=args.click or click,
        attach=args.attach,
        icon=args.icon,
        markdown=args.markdown,
    )


def _text(words: list[str]) -> str:
    return " ".join(words).strip()


def _deliver(args: argparse.Namespace, client: NtfyClient, events: list[tuple[float, Notification]],
             label: str) -> None:
    """Send ``(seconds_from_now, notification)`` events: wait locally, or let the server hold them."""
    start = time.time()
    events = sorted(events, key=lambda event: event[0])
    end = start + events[-1][0]
    if args.remote:
        if events[0][0] < MIN_SERVER_DELAY:
            raise NtfyError(f"--remote needs at least {MIN_SERVER_DELAY}s of delay per notification")
        for offset, note in events:
            client.publish(note.replace(delay=str(round(start + offset))))
        log(f"{label}: scheduled on {client.server} for {format_moment(end)}. You can close this window.")
        return
    log(f"{label}: ends at {format_moment(end)} (Ctrl+C to cancel)")
    for offset, note in events:
        wait_until(start + offset, label, display_end=end, quiet=args.quiet)
        client.publish(note)
        log(f"Sent: {note.title or note.message}")


def _warnings(args: argparse.Namespace, seconds: float, label: str) -> list[tuple[float, Notification]]:
    leads = sorted({lead for lead in args.warn if 0 < lead < seconds}, reverse=True)
    return [
        (seconds - lead, _note(args, f"{format_duration(lead)} left: {label}", title="Heads up",
                               tags=("hourglass_flowing_sand",)))
        for lead in leads
    ]


# --- commands --------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    config = Config.load(with_env=False)
    for key in ("server", "token", "username", "password"):
        if value := getattr(args, key):
            setattr(config, key, value)
    if args.topic:
        config.topic = args.topic
    elif args.new_topic or not config.topic:
        config.topic = generate_topic()
    path = config.save()
    print(f"Saved configuration to {path}\n")
    _print_subscribe_help(config)
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    config = Config.load()
    path = config_path()
    print(f"config file: {path}{'' if path.exists() else ' (not created yet: run `notifier init`)'}")
    for key in ("server", "topic", "username"):
        print(f"{key + ':':10}{getattr(config, key) or '-'}")
    for key in ("token", "password"):
        secret = getattr(config, key)
        print(f"{key + ':':10}{'*' * 8 + secret[-4:] if secret else '-'}")
    if config.topic:
        print(f"\nsubscribe: {config.server.rstrip('/')}/{config.topic}")
    return 0


def _print_subscribe_help(config: Config) -> None:
    server = config.server.rstrip("/")
    print("Subscribe on your phone:")
    print("  1. Install the ntfy app (Google Play, F-Droid or the App Store).")
    print(f"  2. Tap '+' and subscribe to the topic:  {config.topic}")
    if server != "https://ntfy.sh":
        print(f"     Tick 'Use another server' and enter: {server}")
    print(f"  3. Or open {server}/{config.topic} in a browser.\n")
    print("Topics are public to anyone who knows the name, so keep it secret.")
    print('Test it:  notifier send "Hello from my computer"')


def cmd_send(args: argparse.Namespace) -> int:
    client = _client(args)
    message = _text(args.message)
    if not message and not sys.stdin.isatty():
        message = sys.stdin.read().strip()
    if not message:
        raise NtfyError("nothing to send: give a message or pipe one in")
    note = _note(args, message)
    if args.delay is not None or args.at is not None:
        seconds = args.delay if args.delay is not None else (args.at - datetime.now()).total_seconds()
        if seconds < MIN_SERVER_DELAY:
            raise NtfyError(f"scheduled messages need to be at least {MIN_SERVER_DELAY}s in the future")
        when = time.time() + seconds
        client.publish(note.replace(delay=str(round(when))))
        log(f"Scheduled for {format_moment(when)}")
    else:
        client.publish(note)
        log("Sent.")
    return 0


def cmd_timer(args: argparse.Namespace) -> int:
    client = _client(args)
    seconds = args.duration
    message = _text(args.message)
    label = message or f"{format_duration(seconds)} timer"
    done = _note(args, message or f"Your {format_duration(seconds)} timer is done.", title="Time's up!",
                 tags=("alarm_clock",), priority=4)
    _deliver(args, client, [*_warnings(args, seconds, label), (seconds, done)], label)
    return 0


def cmd_at(args: argparse.Namespace) -> int:
    client = _client(args)
    target: datetime = args.when
    seconds = (target - datetime.now()).total_seconds()
    if seconds <= 0:
        raise NtfyError(f"{target:%Y-%m-%d %H:%M} is in the past")
    message = _text(args.message)
    label = message or f"Reminder at {target:%H:%M}"
    reminder = _note(args, message or f"It's {target:%H:%M}.", title="Reminder", tags=("bell",), priority=4)
    _deliver(args, client, [*_warnings(args, seconds, label), (seconds, reminder)], label)
    return 0


def cmd_every(args: argparse.Namespace) -> int:
    client = _client(args)
    message = _text(args.message) or f"Every {format_duration(args.interval)}"
    job = Job(
        name=message,
        notification=_note(args, message, title="Reminder", tags=("repeat",)),
        every=args.interval,
        window=args.between,
        max_runs=args.count,
    )
    if args.days:
        job.days = args.days
    run_jobs([job], client, immediately=args.now)
    return 0


def cmd_pomodoro(args: argparse.Namespace) -> int:
    client = _client(args)
    total = args.sessions * args.sets

    def wait(seconds: float, label: str) -> None:
        log(f"{label}: {format_duration(seconds)}, ends at {format_moment(time.time() + seconds)}")
        wait_until(time.time() + seconds, label, quiet=args.quiet)

    for session in range(1, total + 1):
        wait(args.work, f"Focus {session}/{total}")
        if session == total:
            client.publish(_note(args, f"Done! {total} sessions, {format_duration(args.work * total)} of focus.",
                                 title="Pomodoro complete", tags=("trophy",), priority=4))
            log("Pomodoro complete.")
            return 0
        long_break = session % args.sessions == 0
        pause = args.long_break if long_break else args.short_break
        kind = "long break" if long_break else "break"
        client.publish(_note(args, f"Session {session}/{total} done. Take a {format_duration(pause)} {kind}.",
                             title="Break time", tags=("coffee",), priority=4))
        wait(pause, kind.capitalize())
        client.publish(_note(args, f"Break's over. Start session {session + 1}/{total}.",
                             title="Back to work", tags=("tomato",), priority=4))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    client = _client(args)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not command:
        raise NtfyError("no command given, e.g.  notifier run -- python train.py")
    shell = args.shell or len(command) == 1
    if shell and len(command) > 1:
        command = [subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)]
    target = command[0] if shell else command
    shown = command[0] if shell else shlex.join(command)

    tail: deque[str] = deque(maxlen=args.tail or 1)
    started = time.time()
    try:
        if args.tail:
            with subprocess.Popen(target, shell=shell, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, errors="replace") as proc:
                for line in proc.stdout:
                    sys.stdout.write(line)
                    tail.append(line.rstrip()[:200])
            code = proc.returncode
        else:
            code = subprocess.call(target, shell=shell)
    except FileNotFoundError:
        raise NtfyError(f"command not found: {command[0]}") from None
    elapsed = time.time() - started

    ok = code == 0
    if ok and args.only_failure:
        return code
    body = f"{shown}\nTook {format_duration(elapsed)}."
    if args.tail and tail:
        body += "\n\n" + "\n".join(tail)
    client.publish(_note(args, body, title="Command finished" if ok else f"Command failed (exit {code})",
                         tags=("white_check_mark",) if ok else ("x",), priority=None if ok else 4))
    log(f"Exit code {code}; notification sent.")
    return code


def _probe(url: str, timeout: float) -> tuple[int | None, str]:
    request = urllib.request.Request(url, headers={"User-Agent": f"notifier/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        return exc.code, f"HTTP {exc.code}"
    except (urllib.error.URLError, OSError) as exc:
        return None, str(getattr(exc, "reason", exc))


def cmd_monitor(args: argparse.Namespace) -> int:
    client = _client(args)
    up: bool | None = None
    down_since = 0.0
    log(f"Checking {args.url} every {format_duration(args.every)} (Ctrl+C to stop)")
    while True:
        status, detail = _probe(args.url, args.timeout)
        ok = status == args.expect if args.expect else status is not None and status < 400
        if ok != up:
            if not ok:
                down_since = time.time()
                client.publish(_note(args, f"{args.url} is down: {detail}", title="Site down",
                                     tags=("rotating_light",), priority=5, click=args.url))
                log(f"DOWN ({detail}); notification sent")
            elif up is False:
                outage = format_duration(time.time() - down_since)
                client.publish(_note(args, f"{args.url} is back up after {outage}.", title="Site recovered",
                                     tags=("white_check_mark",), click=args.url))
                log(f"UP again after {outage}; notification sent")
            else:
                log(f"UP ({detail})")
            up = ok
        time.sleep(args.every)


def cmd_daemon(args: argparse.Namespace) -> int:
    path = Path(args.schedule)
    jobs = load_schedule(path)
    if args.check:
        for job in jobs:
            job.start(datetime.now())
            when = f"{job.next_run:%a %d %b %H:%M}" if job.next_run else "never (time has passed)"
            print(f"{job.name:30} next: {when}")
        return 0
    run_jobs(jobs, _client(args), schedule_path=path)
    return 0


# --- parser ----------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    note = common.add_argument_group("notification options")
    note.add_argument("-T", "--title", help="notification title")
    note.add_argument("-p", "--priority", type=_arg(parse_priority), help="1-5 or min, low, default, high, max")
    note.add_argument("-t", "--tags", type=_csv, help="comma-separated tags; emoji names show as icons (warning,tada)")
    note.add_argument("--click", metavar="URL", help="open this URL when the notification is tapped")
    note.add_argument("--attach", metavar="URL", help="attach a file by URL")
    note.add_argument("--icon", metavar="URL", help="notification icon (JPEG/PNG URL)")
    note.add_argument("--markdown", action="store_true", help="render the message as Markdown")
    conn = common.add_argument_group("connection options")
    conn.add_argument("--topic", help="override the configured topic")
    conn.add_argument("--server", help="override the configured server")
    conn.add_argument("--dry-run", action="store_true", help="print the JSON instead of sending it")

    waiting = argparse.ArgumentParser(add_help=False)
    waiting.add_argument("-q", "--quiet", action="store_true", help="don't draw a live countdown")

    reminder = argparse.ArgumentParser(add_help=False)
    reminder.add_argument("-w", "--warn", type=_arg(parse_duration), action="append", default=[],
                          metavar="DURATION", help="also notify this long before the end (repeatable)")
    reminder.add_argument("-r", "--remote", action="store_true",
                          help="let the ntfy server hold the message, so this computer can be off "
                               "(min 10s; ntfy.sh allows up to 3 days)")

    parser = argparse.ArgumentParser(
        prog="notifier",
        description="Send notifications to your phone through ntfy: timers, reminders, schedules and alerts.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    def add(name: str, func: Callable, summary: str, parents: list = (), **kwargs) -> argparse.ArgumentParser:
        command = sub.add_parser(name, help=summary, description=summary, parents=list(parents), **kwargs)
        command.set_defaults(func=func)
        return command

    p = add("init", cmd_init, "create the config file and pick a private topic")
    p.add_argument("--topic", help="use this topic instead of a random one")
    p.add_argument("--new-topic", action="store_true", help="replace the current topic with a new random one")
    p.add_argument("--server", help="ntfy server URL (default https://ntfy.sh)")
    p.add_argument("--token", help="access token for protected topics")
    p.add_argument("--username", help="username for protected topics")
    p.add_argument("--password", help="password for protected topics (prefer the NTFY_PASSWORD env var)")

    add("config", cmd_config, "show the current configuration")

    p = add("send", cmd_send, "send a notification now (or later, held by the server)", [common])
    p.add_argument("message", nargs="*", help="message text; read from stdin when omitted")
    when = p.add_mutually_exclusive_group()
    when.add_argument("--delay", type=_arg(parse_duration), metavar="DURATION", help="deliver after e.g. 30m")
    when.add_argument("--at", type=_arg(parse_when), metavar="TIME", help="deliver at e.g. 14:30")

    p = add("timer", cmd_timer, "count down and notify when time is up", [common, waiting, reminder])
    p.add_argument("duration", type=_arg(parse_duration), help="e.g. 90s, 25m, 1h30m, 25:00 (bare number = minutes)")
    p.add_argument("message", nargs="*", help="what the timer is for")

    p = add("at", cmd_at, "notify at a clock time", [common, waiting, reminder])
    p.add_argument("when", type=_arg(parse_when), help="e.g. 14:30, 2:30pm, 'tomorrow 9:00', '2026-11-03 15:00'")
    p.add_argument("message", nargs="*", help="reminder text")

    p = add("every", cmd_every, "repeat a reminder at a fixed interval", [common])
    p.add_argument("interval", type=_arg(parse_duration), help="e.g. 45m, 1h, 2h30m")
    p.add_argument("message", nargs="*", help="reminder text")
    p.add_argument("-n", "--count", type=int, help="stop after this many notifications")
    p.add_argument("--between", type=_arg(parse_window), metavar="HH:MM-HH:MM", help="only during these hours")
    p.add_argument("--days", type=_arg(parse_days), help="only on these days, e.g. weekdays or mon,wed,fri")
    p.add_argument("--now", action="store_true", help="send the first one immediately")

    p = add("pomodoro", cmd_pomodoro, "focus/break cycles with a notification at every switch", [common, waiting])
    p.add_argument("--work", type=_arg(parse_duration), default=25 * 60, metavar="DURATION", help="default 25m")
    p.add_argument("--short-break", type=_arg(parse_duration), default=5 * 60, metavar="DURATION", help="default 5m")
    p.add_argument("--long-break", type=_arg(parse_duration), default=15 * 60, metavar="DURATION",
                   help="default 15m")
    p.add_argument("--sessions", type=int, default=4, help="focus sessions before a long break (default 4)")
    p.add_argument("--sets", type=int, default=1, help="how many rounds of sessions (default 1)")

    p = add("run", cmd_run, "run a command and notify when it finishes", [common],
            epilog="examples:  notifier run -- python train.py   |   notifier run \"make && make test\"")
    p.add_argument("--shell", action="store_true", help="run through the shell (automatic for a single quoted string)")
    p.add_argument("--tail", type=int, default=0, metavar="N", help="include the last N output lines")
    p.add_argument("--only-failure", action="store_true", help="notify only if the command fails")
    p.add_argument("command", nargs=argparse.REMAINDER, help="the command, preferably after --")

    p = add("monitor", cmd_monitor, "watch a URL and notify when it goes down or recovers", [common])
    p.add_argument("url")
    p.add_argument("--every", type=_arg(parse_duration), default=5 * 60, metavar="DURATION", help="default 5m")
    p.add_argument("--timeout", type=float, default=10.0, help="seconds per check (default 10)")
    p.add_argument("--expect", type=int, help="required HTTP status (default: anything below 400)")

    p = add("daemon", cmd_daemon, "run the reminders in a TOML schedule file", [common])
    p.add_argument("schedule", help="path to the schedule file (see schedule.example.toml)")
    p.add_argument("--check", action="store_true", help="validate the file and show next run times, then exit")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130
    except (NtfyError, ScheduleError, tomllib.TOMLDecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
