#!/usr/bin/env bash
set -euo pipefail

UNIT_NAME="ml-os-collector.service"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_PATH="$UNIT_DIR/$UNIT_NAME"
CURRENT_USER="$(id -un)"

echo "ML-OS systemd user service uninstaller"
echo "  Unit: $UNIT_PATH"
echo

if command -v systemctl >/dev/null 2>&1; then
    if systemctl --user list-unit-files "$UNIT_NAME" --no-legend 2>/dev/null | grep -q "$UNIT_NAME"; then
        echo "Stopping $UNIT_NAME..."
        systemctl --user stop "$UNIT_NAME" || true

        echo "Disabling $UNIT_NAME..."
        systemctl --user disable "$UNIT_NAME" || true
    else
        echo "Service unit $UNIT_NAME is not currently loaded."
    fi
fi

if [[ -f "$UNIT_PATH" ]]; then
    rm -f "$UNIT_PATH"
    echo "Removed unit file: $UNIT_PATH"
else
    echo "Unit file already absent: $UNIT_PATH"
fi

if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload
    systemctl --user reset-failed "$UNIT_NAME" 2>/dev/null || true
fi

echo
echo "Uninstall complete."
echo "Preserved (NOT deleted):"
echo "  - Project source code and virtual environment"
echo "  - SQLite database (data/telemetry.db) and backups"
echo "  - Collector logs (data/collector.log) and research data"
echo
echo "Note: systemd user lingering for '$CURRENT_USER' was left unchanged."
echo "To disable it manually (only if no other user services need boot persistence):"
echo "  sudo loginctl disable-linger $CURRENT_USER"
