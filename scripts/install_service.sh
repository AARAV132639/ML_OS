#!/usr/bin/env bash
set -euo pipefail

UNIT_NAME="ml-os-collector.service"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd -P)"
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"
CONFIG_PATH="$PROJECT_DIR/config/collector.json"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
UNIT_PATH="$UNIT_DIR/$UNIT_NAME"
CURRENT_USER="$(id -un)"
CURRENT_UID="$(id -u)"

quote_systemd_arg() {
    local arg="$1"
    if [[ "$arg" =~ [[:space:]] ]]; then
        printf '"%s"' "$arg"
    else
        printf '%s' "$arg"
    fi
}

echo "ML-OS systemd user service installer"
echo "  User:    $CURRENT_USER"
echo "  Project: $PROJECT_DIR"
echo "  Unit:    $UNIT_PATH"
echo

# 1. Validate project paths
if [[ ! -f "$PROJECT_DIR/collector/main.py" ]]; then
    echo "ERROR: collector/main.py not found under $PROJECT_DIR" >&2
    exit 1
fi

if [[ ! -f "$CONFIG_PATH" ]]; then
    echo "ERROR: Configuration file not found: $CONFIG_PATH" >&2
    exit 1
fi

# 2. Validate Python virtual environment
if [[ ! -x "$VENV_PYTHON" ]]; then
    echo "ERROR: Virtual environment Python not found or not executable: $VENV_PYTHON" >&2
    exit 1
fi

"$VENV_PYTHON" -c "import psutil, sqlite3" >/dev/null 2>&1 || {
    echo "ERROR: $VENV_PYTHON is missing required dependencies (psutil/sqlite3)." >&2
    exit 1
}

(
    cd "$PROJECT_DIR"
    "$VENV_PYTHON" -c "import collector.main" >/dev/null
) || {
    echo "ERROR: Failed to import collector.main using $VENV_PYTHON." >&2
    exit 1
}

# 3. Resolve and validate database and log paths from config/collector.json
DB_REL="$("$VENV_PYTHON" -c '
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as f:
    cfg = json.load(f)
print(cfg.get("storage", {}).get("database_path", "data/telemetry.db"))
' "$CONFIG_PATH")"

LOG_REL="$("$VENV_PYTHON" -c '
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as f:
    cfg = json.load(f)
print(cfg.get("logging", {}).get("file", "data/collector.log"))
' "$CONFIG_PATH")"

if [[ "$DB_REL" = /* ]]; then
    DB_PATH="$DB_REL"
else
    DB_PATH="$PROJECT_DIR/$DB_REL"
fi

if [[ "$LOG_REL" = /* ]]; then
    LOG_PATH="$LOG_REL"
else
    LOG_PATH="$PROJECT_DIR/$LOG_REL"
fi

DB_DIR="$(dirname -- "$DB_PATH")"
LOG_DIR="$(dirname -- "$LOG_PATH")"

mkdir -p "$DB_DIR" "$LOG_DIR"

if [[ ! -w "$DB_DIR" ]]; then
    echo "ERROR: Database directory is not writable by $CURRENT_USER: $DB_DIR" >&2
    exit 1
fi

if [[ ! -w "$LOG_DIR" ]]; then
    echo "ERROR: Log directory is not writable by $CURRENT_USER: $LOG_DIR" >&2
    exit 1
fi

if [[ -e "$DB_PATH" ]]; then
    DB_OWNER_UID="$(stat -c '%u' "$DB_PATH")"
    if [[ "$DB_OWNER_UID" != "$CURRENT_UID" ]]; then
        echo "ERROR: Database $DB_PATH is owned by UID $DB_OWNER_UID, expected $CURRENT_UID ($CURRENT_USER)." >&2
        exit 1
    fi
    if [[ ! -r "$DB_PATH" || ! -w "$DB_PATH" ]]; then
        echo "ERROR: Database is not readable/writable by $CURRENT_USER: $DB_PATH" >&2
        exit 1
    fi
fi

# 4. Safe online SQLite backup before first migration or initial service install
if [[ -f "$DB_PATH" ]]; then
    BACKUP_DIR="$DB_DIR/backups"
    SCHEMA_VERSION="$("$VENV_PYTHON" -c '
import sqlite3, sys
from urllib.parse import quote
from pathlib import Path
p = Path(sys.argv[1]).resolve()
conn = sqlite3.connect(f"file:{quote(str(p))}?mode=ro", uri=True)
print(conn.execute("PRAGMA user_version").fetchone()[0])
conn.close()
' "$DB_PATH")"

    EXISTING_BACKUP_COUNT=0
    if [[ -d "$BACKUP_DIR" ]]; then
        EXISTING_BACKUP_COUNT="$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'telemetry-*.db' | wc -l)"
    fi

    if [[ "$SCHEMA_VERSION" -lt 1 || "$EXISTING_BACKUP_COUNT" -eq 0 ]]; then
        mkdir -p "$BACKUP_DIR"
        TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
        BACKUP_PATH="$BACKUP_DIR/telemetry-${TIMESTAMP}.db"
        echo "Creating SQLite backup (schema version $SCHEMA_VERSION): $BACKUP_PATH"
        "$VENV_PYTHON" -c '
import sqlite3, sys
src_path, dst_path = sys.argv[1], sys.argv[2]
src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
dst = sqlite3.connect(dst_path)
try:
    src.backup(dst)
    check = dst.execute("PRAGMA quick_check").fetchone()[0]
    if check != "ok":
        raise RuntimeError(f"Backup quick_check failed: {check}")
finally:
    dst.close()
    src.close()
' "$DB_PATH" "$BACKUP_PATH"
        echo "Backup verified (PRAGMA quick_check = ok)."
    else
        echo "Existing backup(s) found and schema version is $SCHEMA_VERSION; skipping duplicate backup."
    fi
fi

# 5. Refuse to run if user systemd manager is unavailable
if ! command -v systemctl >/dev/null 2>&1; then
    echo "ERROR: systemctl not found on PATH." >&2
    exit 1
fi

# 6. Write systemd user service unit
mkdir -p "$UNIT_DIR"

EXEC_PYTHON="$(quote_systemd_arg "$VENV_PYTHON")"
EXEC_CONFIG="$(quote_systemd_arg "$CONFIG_PATH")"

cat >"$UNIT_PATH" <<EOF
[Unit]
Description=ML-OS Linux Telemetry Collector
Documentation=file://$PROJECT_DIR/README.md
After=local-fs.target
StartLimitIntervalSec=300
StartLimitBurst=5

[Service]
Type=simple
WorkingDirectory=$PROJECT_DIR
ExecStart=$EXEC_PYTHON -u -m collector.main --config $EXEC_CONFIG
Environment=PYTHONUNBUFFERED=1
Restart=on-failure
RestartSec=10
KillSignal=SIGTERM
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal
SyslogIdentifier=ml-os-collector

[Install]
WantedBy=default.target
EOF

echo "Wrote systemd user unit: $UNIT_PATH"

if command -v systemd-analyze >/dev/null 2>&1; then
    if systemd-analyze --user verify "$UNIT_PATH" >/dev/null 2>&1; then
        echo "Unit file verified with systemd-analyze --user verify."
    else
        echo "WARNING: systemd-analyze --user verify reported an issue:" >&2
        systemd-analyze --user verify "$UNIT_PATH" >&2 || true
    fi
fi

# 7. Enable systemd user lingering so the service starts at boot without GUI login
if command -v loginctl >/dev/null 2>&1; then
    LINGER_STATE="$(loginctl show-user "$CURRENT_USER" -p Linger --value 2>/dev/null || echo "unknown")"
    if [[ "$LINGER_STATE" == "yes" ]]; then
        echo "User lingering already enabled for $CURRENT_USER."
    else
        echo "Enabling systemd user lingering for $CURRENT_USER..."
        if loginctl enable-linger "$CURRENT_USER" 2>/dev/null; then
            echo "Enabled user lingering for $CURRENT_USER."
        else
            echo "WARNING: Could not enable lingering automatically (authorization may be required)." >&2
            echo "Run manually to enable boot startup without login:" >&2
            echo "  sudo loginctl enable-linger $CURRENT_USER" >&2
        fi
    fi
fi

# 8. Reload, enable, and start the service
systemctl --user daemon-reload
systemctl --user enable --now "$UNIT_NAME"

# 9. Verify startup
ACTIVE="inactive"
for _ in 1 2 3 4 5; do
    ACTIVE="$(systemctl --user is-active "$UNIT_NAME" 2>/dev/null || true)"
    if [[ "$ACTIVE" == "active" ]]; then
        break
    fi
    sleep 1
done

if [[ "$ACTIVE" != "active" ]]; then
    echo "ERROR: $UNIT_NAME failed to stay active (state: $ACTIVE)." >&2
    systemctl --user status "$UNIT_NAME" --no-pager >&2 || true
    journalctl --user -u "$UNIT_NAME" -n 20 --no-pager >&2 || true
    exit 1
fi

echo
echo "SUCCESS: $UNIT_NAME is active and enabled."
systemctl --user show "$UNIT_NAME" -p Id,ActiveState,SubState,UnitFileState,MainPID,NRestarts --no-pager
echo
echo "Inspect logs with:"
echo "  journalctl --user -u $UNIT_NAME -f"
