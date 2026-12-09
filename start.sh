#!/usr/bin/env bash
# Start The People's Charts on macOS or Linux. The first run sets everything up.
set -e
cd "$(dirname "$0")"

VPY=.venv/bin/python

if ! "$VPY" -m pip --version >/dev/null 2>&1; then
    PY=""
    for candidate in python3 python; do
        if "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1; then
            PY="$candidate"
            break
        fi
    done
    if [ -z "$PY" ]; then
        echo "Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/"
        exit 1
    fi
    echo "Setting up, this takes a minute the first time..."
    if ! "$PY" -m venv --clear .venv; then
        echo "Could not create the virtual environment. On Debian or Ubuntu run: sudo apt install python3-venv"
        exit 1
    fi
fi

"$VPY" -m pip install --quiet --disable-pip-version-check -r requirements.txt
exec "$VPY" run.py "$@"
