# notifier

Send notifications from your computer to your phone through [ntfy](https://ntfy.sh): timers,
reminders, repeating schedules, pomodoro, "my command finished" alerts and website monitoring.

Pure Python standard library, no dependencies. Python 3.11+.

## Setup

New to this? See **[RUNNING.md](RUNNING.md)** for a step-by-step guide, including running it in the background
and troubleshooting.

```sh
pip install -e .          # installs the `notifier` command (or use `python -m notifier`)
notifier init             # saves a config with a random private topic and shows how to subscribe
```

Install the ntfy app on your phone ([Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy),
[F-Droid](https://f-droid.org/packages/io.heckel.ntfy/), [iOS](https://apps.apple.com/app/ntfy/id1625396347)),
tap **+** and subscribe to the topic that `init` printed. Then:

```sh
notifier send "Hello from my computer"
```

> Anyone who knows a topic name on ntfy.sh can read and post to it, so keep the topic unguessable.
> `notifier init` generates one for you; `notifier init --new-topic` rotates it.

## Commands

| Command | What it does |
|---|---|
| `send` | Send now, or later with `--delay 30m` / `--at 14:30` (held by the server) |
| `timer` | Count down and notify when time is up |
| `at` | Notify at a clock time |
| `every` | Repeat a reminder at an interval, optionally only during certain hours or days |
| `pomodoro` | Focus/break cycles with a notification at each switch |
| `run` | Run a command, then notify with its result, duration and last output lines |
| `monitor` | Check a URL and notify when it goes down and when it recovers |
| `daemon` | Run many reminders from a TOML schedule file |
| `init` / `config` | Create / show the configuration |

`notifier <command> --help` lists every option.

### Examples

```sh
# Timers and reminders
notifier timer 25m Tea is ready
notifier timer 1h30m "Laundry" --warn 10m       # extra heads-up 10 minutes before
notifier timer 2h "Parking expires" --remote    # the server holds it: you can shut the laptop
notifier at 14:30 Call the dentist
notifier at "tomorrow 9:00" Submit the report --warn 15m
notifier send --at "2026-11-03 15:00" "Exam in 1 hour" -p high

# Repeating
notifier every 1h "Drink water" --between 09:00-21:00
notifier every 50m Stretch --days weekdays --between 09:00-18:00
notifier every 10m "Check the oven" --count 3 --now

# Focus
notifier pomodoro                               # 4 x 25m with 5m breaks
notifier pomodoro --work 50m --short-break 10m --sessions 3 --sets 2

# Long-running jobs (put notifier's options before the command)
notifier run -- python train.py --epochs 50
notifier run --tail 5 "make && make test"       # a single quoted string runs through the shell
notifier run --only-failure -- backup.bat

# Uptime
notifier monitor https://example.com --every 2m

# Pipes
echo "Build finished" | notifier send -t tada
```

### Notification options

Available on every command that sends something:

| Option | |
|---|---|
| `-T, --title` | Title |
| `-p, --priority` | `1`-`5` or `min`, `low`, `default`, `high`, `max` (higher is more insistent: longer vibration, pop-over) |
| `-t, --tags` | Comma-separated tags; [emoji shortcodes](https://docs.ntfy.sh/emojis/) such as `warning,tada` show as icons |
| `--click URL` | Open this URL when the notification is tapped |
| `--attach URL` / `--icon URL` | Attach a file / set an icon by URL |
| `--markdown` | Render the message as Markdown (on clients that support it) |
| `--topic`, `--server` | Override the config for this one command |
| `--dry-run` | Print the JSON instead of sending it |

### Time formats

- **Durations:** `90s`, `25m`, `1h30m`, `1 hour 5 minutes`, `2.5m`, `25:00`, `1:00:30`. A bare number means minutes.
- **Clock times:** `14:30`, `14h30`, `2:30pm`, `7am`, `"tomorrow 9:00"`, `"2026-11-03 15:00"`.
  A bare time means its next occurrence (tomorrow if it has already passed today).
- **Days:** `mon,wed,fri`, `weekdays`, `weekends`, `daily`.

### Local vs `--remote`

By default `timer` and `at` wait on your computer and show a live countdown; closing the window
cancels them. With `--remote`, the message goes to ntfy right away with a delivery time and the
server sends it, so the computer can be off. ntfy needs at least 10 seconds of delay and ntfy.sh allows
up to 3 days. Remote messages can't be cancelled from here.

## Schedule file (`daemon`)

Copy [schedule.example.toml](schedule.example.toml) to `schedule.toml` and edit it:

```toml
[defaults]
priority = "default"

[[job]]
name = "Drink water"
every = "1h"
between = "09:00-21:00"
message = "Time for a glass of water."
tags = ["droplet"]

[[job]]
name = "Weekly review"
daily = 17:30
days = ["fri"]
priority = "high"
```

Each job needs one trigger (`every`, `daily` or `at`) and can use `days`, `between`, `count`,
`enabled` and any notification field (`message`, `title`, `priority`, `tags`, `click`, `attach`,
`icon`, `markdown`).

```sh
notifier daemon schedule.toml --check   # validate and show the next run times
notifier daemon schedule.toml           # run; edits to the file are picked up automatically
```

To start it with Windows, create a Task Scheduler task "At log on" that runs
`pythonw -m notifier daemon C:\path\to\schedule.toml`. On Linux use a systemd user service or
`@reboot` in crontab.

## Configuration

`notifier init` writes `%APPDATA%\notifier\config.json` on Windows and `~/.config/notifier/config.json`
elsewhere. Set `NOTIFIER_CONFIG` to use another file. These environment variables override the file:
`NTFY_SERVER`, `NTFY_TOPIC`, `NTFY_TOKEN`, `NTFY_USER`, `NTFY_PASSWORD`.

For a self-hosted server or protected topics:

```sh
notifier init --server https://ntfy.example.com --topic alerts --token tk_xxxxxxxx
```

## Development

```sh
python -m unittest discover -s tests -t .
```

The tests use a local fake ntfy server and never send real notifications.
