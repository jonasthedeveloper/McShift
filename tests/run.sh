#!/bin/sh
# Run all McShift tests on any machine with Python 3.9+.
# Set PYTHON=/path/to/python to choose the interpreter yourself.
set -e
cd "$(dirname "$0")/.."

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for candidate in python3 python py; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; then
      PY="$candidate"
      break
    fi
  done
fi
if [ -z "$PY" ]; then
  echo "Python 3.9+ was not found. Install Python or set PYTHON=/path/to/python." >&2
  exit 1
fi

exec "$PY" -m unittest discover -s tests -t . -v
