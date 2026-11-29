#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1      # run from the project folder
python.exe -m notifier send "Hello from my script"

