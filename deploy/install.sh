#!/usr/bin/env bash
#
# Installs or updates Market Monitor as a systemd service (Ubuntu / Debian).
#
#   sudo bash deploy/install.sh
#
# Deploys the last commit of the current branch: uncommitted changes are ignored.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

SERVICE="market-monitor"
TARGET="/opt/market-monitor"
SETTINGS="/etc/market-monitor.env"

if [[ "$EUID" -ne 0 ]]; then
    echo "Error: run this script with sudo" >&2
    exit 1
fi

# 1. Dedicated account without login: the dashboard never runs as root.
if ! id "$SERVICE" >/dev/null 2>&1; then
    useradd --system --home-dir "$TARGET" --shell /usr/sbin/nologin "$SERVICE"
fi

# 2. Copy the committed files only (no .git, no cache, no local file).
#    The old code is removed first, so deleted files do not stay on the server.
mkdir -p "$TARGET"
rm -rf "$TARGET/market_monitor" "$TARGET/scripts"
git archive HEAD | tar -x -C "$TARGET"
chown -R "$SERVICE:$SERVICE" "$TARGET"

# 3. Virtual environment and dependencies, as the service account.
sudo -H -u "$SERVICE" bash "$TARGET/scripts/run.sh" --install

# 4. Settings: an existing file is kept.
if [[ ! -f "$SETTINGS" ]]; then
    install -m 644 deploy/market-monitor.env.example "$SETTINGS"
fi

# 5. Start now and at every boot.
install -m 644 deploy/market-monitor.service "/etc/systemd/system/$SERVICE.service"
systemctl daemon-reload
systemctl enable "$SERVICE"
systemctl restart "$SERVICE"

echo "Deployed $(git rev-parse --short HEAD). Check it with:"
echo "  systemctl status $SERVICE"
echo "  python3 $TARGET/scripts/smoke_test.py"
