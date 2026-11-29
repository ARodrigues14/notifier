# How to run notifier

A step-by-step guide from a fresh download to notifications arriving on your phone.
Commands are shown for **Windows (PowerShell)**; see [macOS / Linux](#macos--linux) for the differences.

- [1. Requirements](#1-requirements)
- [2. Get the code](#2-get-the-code)
- [3. Install](#3-install)
- [4. Connect your phone](#4-connect-your-phone)
- [5. Use it](#5-use-it)
- [6. Run reminders in the background](#6-run-reminders-in-the-background)
- [7. Run the tests](#7-run-the-tests)
- [Troubleshooting](#troubleshooting)

---

## 1. Requirements

- **Python 3.11 or newer.** Check with:

  ```powershell
  python --version
  ```

  If the command is missing, install Python from [python.org](https://www.python.org/downloads/) or the
  Microsoft Store, and on Windows tick **"Add python.exe to PATH"** during setup.
- **A phone with the ntfy app**: [Android (Google Play)](https://play.google.com/store/apps/details?id=io.heckel.ntfy),
  [Android (F-Droid)](https://f-droid.org/packages/io.heckel.ntfy/) or [iPhone](https://apps.apple.com/app/ntfy/id1625396347).
- An internet connection on both the computer and the phone.

There are no other dependencies.

## 2. Get the code

Clone the repository, or download it as a ZIP and extract it. Then open a terminal **in the project folder**
(the one containing `pyproject.toml`):

```powershell
cd "C:\path\to\notifier"
```

Keep the quotes if the path contains spaces.

> In VS Code, **Terminal → New Terminal** opens a terminal already in the project folder.

## 3. Install

You have two options.

### Option A: install it (recommended)

This gives you a `notifier` command that works from any folder. Using a virtual environment keeps it
separate from the rest of your Python packages:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Check that it worked:

```powershell
notifier --version
```

The virtual environment is active only in the current terminal; the prompt starts with `(.venv)` while it is.
In a new terminal, run `.venv\Scripts\Activate.ps1` again from the project folder before using `notifier`.

The `-e` ("editable") flag means changes you make to the code take effect right away, with no reinstall.

### Option B: run it without installing

From the project folder, replace `notifier` with `python -m notifier` in every command:

```powershell
python -m notifier --version
python -m notifier timer 25m Tea is ready
```

This only works while the terminal is in the project folder.

## 4. Connect your phone

1. Create your configuration. This picks a random, private topic name (the "channel" your phone listens to):

   ```powershell
   notifier init
   ```

   It prints something like:

   ```text
   Saved configuration to C:\Users\you\AppData\Roaming\notifier\config.json

   Subscribe on your phone:
     1. Install the ntfy app (Google Play, F-Droid or the App Store).
     2. Tap '+' and subscribe to the topic:  notifier-Xq3v9KpL2mWt8RbA
     3. Or open https://ntfy.sh/notifier-Xq3v9KpL2mWt8RbA in a browser.
   ```

2. Open the ntfy app on your phone, tap **+**, type the topic name exactly as printed, and tap **Subscribe**.

3. Send a test:

   ```powershell
   notifier send "Hello from my computer"
   ```

   It should reach your phone within a few seconds.

Run `notifier config` at any time to see your topic again.

> **Keep the topic secret.** Anyone who knows the topic name can read your notifications and send you
> messages. If it leaks, run `notifier init --new-topic` and subscribe to the new one.

## 5. Use it

Some common commands. Run `notifier --help` for the full list and `notifier <command> --help` for every option
of a command.

```powershell
# Timers
notifier timer 25m Tea is ready
notifier timer 1h30m Laundry --warn 10m         # also notify 10 minutes before the end

# Reminders at a time
notifier at 14:30 Call the dentist
notifier at "tomorrow 9:00" Submit the report

# Repeating reminders (Ctrl+C to stop)
notifier every 1h "Drink water" --between 09:00-21:00

# Pomodoro
notifier pomodoro

# Notify when a long command finishes (notifier's own options go before the command)
notifier run -- python train.py
notifier run --tail 5 "pip install -r requirements.txt"

# Watch a website (Ctrl+C to stop)
notifier monitor https://example.com --every 2m
```

### Keep the terminal open, or use `--remote`

`timer`, `at`, `every`, `pomodoro` and `monitor` run **on your computer**: they show a countdown or log in the
terminal, and closing the terminal (or pressing **Ctrl+C**) cancels them. The computer must stay on and awake
until the notification is sent.

For one-off reminders you can instead hand the waiting to the ntfy server with `--remote`. The command returns
immediately and you can close the terminal or shut down the computer:

```powershell
notifier timer 2h "Parking expires" --remote
notifier at 18:00 "Leave for the train" --remote
notifier send --at "tomorrow 8:00" "Bring the passport"   # send --at/--delay always works this way
```

The delay must be at least 10 seconds, ntfy.sh allows up to 3 days, and a scheduled message can't be cancelled.

### Try things without sending

Add `--dry-run` to print the message instead of sending it:

```powershell
notifier timer 5s "Test" --dry-run
```

## 6. Run reminders in the background

For reminders that should always be running (drink water, stretch, weekly review...), put them in a schedule
file and run the `daemon` command.

1. Copy the example and edit it:

   ```powershell
   Copy-Item schedule.example.toml schedule.toml
   ```

   The comments at the top of the file explain every field. See also the
   [Schedule file section of the README](README.md#schedule-file-daemon).

2. Check it. This lists each job and when it will next fire, without sending anything:

   ```powershell
   notifier daemon schedule.toml --check
   ```

3. Run it in a terminal (Ctrl+C to stop):

   ```powershell
   notifier daemon schedule.toml
   ```

   While it runs, saving changes to `schedule.toml` reloads it automatically.

### Start it automatically when you log in (Windows)

This uses Task Scheduler and assumes you installed with [Option A](#option-a-install-it-recommended).
`pythonw.exe` runs Python without opening a window.

1. Press **Start**, type **Task Scheduler** and open it.
2. Click **Create Basic Task...**, give it a name such as `notifier daemon`, and click **Next**.
3. Trigger: **When I log on**. Click **Next**.
4. Action: **Start a program**. Click **Next**.
5. Fill in the fields, using your own project path:

   | Field | Value |
   |---|---|
   | Program/script | `C:\path\to\notifier\.venv\Scripts\pythonw.exe` |
   | Add arguments | `-m notifier daemon "C:\path\to\notifier\schedule.toml"` |
   | Start in | `C:\path\to\notifier` |

6. Click **Next**, then **Finish**. To start it now without logging out, right-click the task and choose **Run**.

To stop it, right-click the task and choose **End**. To turn it off for good, choose **Disable** or **Delete**.

> The background daemon has no window, so you won't see its log. Test your schedule in a terminal first
> (step 3) and fix any errors before setting up the task.

## 7. Run the tests

From the project folder:

```powershell
python -m unittest discover -s tests -t .
```

The tests use a fake local ntfy server, so they never send anything to your phone.

---

## macOS / Linux

The steps are the same with these differences:

| Windows | macOS / Linux |
|---|---|
| `python` | `python3` (on most systems) |
| `.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |
| `Copy-Item a b` | `cp a b` |
| Config in `%APPDATA%\notifier\config.json` | Config in `~/.config/notifier/config.json` |

To keep the daemon running after you close the terminal:

```sh
nohup .venv/bin/python -m notifier daemon schedule.toml > notifier.log 2>&1 &
```

To start it at login on Linux, create `~/.config/systemd/user/notifier.service`:

```ini
[Unit]
Description=notifier daemon

[Service]
WorkingDirectory=/path/to/notifier
ExecStart=/path/to/notifier/.venv/bin/python -m notifier daemon schedule.toml
Restart=on-failure

[Install]
WantedBy=default.target
```

Then enable it with `systemctl --user enable --now notifier` and read its log with `journalctl --user -u notifier -f`.

---

## Troubleshooting

**`notifier` is not recognized as a command**
The virtual environment isn't active in this terminal. Run `.venv\Scripts\Activate.ps1` from the project
folder, or use `python -m notifier` from the project folder instead.

**`Activate.ps1 cannot be loaded because running scripts is disabled on this system`**
PowerShell blocks scripts by default. Allow scripts for your user once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**`error: no topic configured`**
Run `notifier init` first, or pass `--topic your-topic` to the command.

**The command says "Sent." but nothing reaches the phone**
- Check that the topic in the app matches the one in `notifier config` exactly (it is case-sensitive).
- Open the subscribe URL that `notifier config` prints in a browser. If the message shows up there, the problem
  is on the phone.
- On Android, make sure ntfy is allowed to show notifications and is excluded from battery optimisation.
- If you use your own server, check that the app subscribed using **Use another server** with the same address.

**`error: could not reach https://ntfy.sh after 3 attempts`**
The computer has no internet access, or a firewall or proxy is blocking it.

**`--remote needs at least 10s of delay`**
ntfy can't schedule messages less than 10 seconds ahead. Run it without `--remote` instead.

**The countdown leaves stray characters in the terminal**
Some older consoles don't redraw the line cleanly. Add `-q` to hide the countdown.
