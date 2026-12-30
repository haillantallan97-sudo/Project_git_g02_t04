#!/usr/bin/env bash
#
# Installs and starts Market Monitor on a clean Linux machine.
#
#   bash scripts/run.sh              production server (gunicorn)
#   bash scripts/run.sh --dev        Dash development server
#   bash scripts/run.sh --install    install only, do not start
#   bash scripts/run.sh --test       install, then run the tests
#
# Settings: MM_HOST, MM_PORT, MM_PROVIDER, MM_THREADS, PYTHON (see docs/DEPLOYMENT.md).

# Stop at the first error, on an undefined variable, or if a command of a pipe fails.
set -euo pipefail

# Always work from the project root, wherever the script is called from.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

MODE="${1:-start}"
PYTHON="${PYTHON:-python3}"
VENV=".venv"
# Exported because the --dev server reads them directly.
export MM_HOST="${MM_HOST:-127.0.0.1}"
export MM_PORT="${MM_PORT:-8050}"
MM_THREADS="${MM_THREADS:-4}"

fail() {
    echo "Error: $*" >&2
    exit 1
}

# --- 1. checks -------------------------------------------------------------- #
case "$MODE" in
    start | --dev | --install | --test) ;;
    -h | --help) sed -n '3,10p' scripts/run.sh | cut -c3-; exit 0 ;;
    *) fail "unknown option '$MODE' (use --dev, --install, --test or --help)" ;;
esac

if ! [[ "$MM_PORT" =~ ^[0-9]{1,5}$ ]] || ((10#$MM_PORT < 1 || 10#$MM_PORT > 65535)); then
    fail "MM_PORT must be a number between 1 and 65535, got '$MM_PORT'"
fi

command -v "$PYTHON" >/dev/null || fail "$PYTHON not found. On Ubuntu: sudo apt install python3 python3-venv"
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
    || fail "Python 3.11 or later is required, found $("$PYTHON" --version)"

# --- 2. virtual environment and dependencies --------------------------------- #
if [[ ! -x "$VENV/bin/python" ]]; then
    echo "Creating the virtual environment in $VENV"
    "$PYTHON" -m venv "$VENV" \
        || fail "cannot create $VENV. On Ubuntu: sudo apt install python3-venv, then delete $VENV"
fi

# The checksum of the dependency files is kept in the environment: they are
# installed again only when one of the two files has changed.
CHECKSUM="$(cat requirements.txt constraints.txt | sha256sum | cut -d' ' -f1)"
if [[ "$(cat "$VENV/.installed" 2>/dev/null || true)" != "$CHECKSUM" ]]; then
    echo "Installing the dependencies"
    "$VENV/bin/python" -m pip install --quiet --disable-pip-version-check \
        -r requirements.txt -c constraints.txt
    echo "$CHECKSUM" > "$VENV/.installed"
fi

# --- 3. run ------------------------------------------------------------------ #
# exec replaces this script by the server, which then receives Ctrl+C and the
# stop signal of systemd directly.
case "$MODE" in
    --install)
        echo "Installation complete"
        ;;
    --test)
        exec "$VENV/bin/python" -m pytest -q
        ;;
    --dev)
        exec "$VENV/bin/python" -m market_monitor.app
        ;;
    start)
        echo "Market Monitor: http://$MM_HOST:$MM_PORT (Ctrl+C to stop)"
        # One worker: the download lock of app.py only works inside one process.
        # Threads keep the page responsive while a download is running, and 120 s
        # leaves enough time for a slow provider.
        exec "$VENV/bin/python" -m gunicorn market_monitor.app:server \
            --bind "$MM_HOST:$MM_PORT" --workers 1 --threads "$MM_THREADS" \
            --timeout 120 --access-logfile -
        ;;
esac
