#!/usr/bin/env bash
# Launcher: ./run.sh <command> [options]   (try: ./run.sh --help)
cd "$(dirname "$0")" || exit 1
exec python3 -m usb_toolkit "$@"
