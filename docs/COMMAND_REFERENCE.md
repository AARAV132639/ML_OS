# ML-OS — Terminal Command Reference

Operational handbook for running, inspecting, testing, backing up, troubleshooting, and maintaining **ML-OS** from the Linux terminal.

All shell commands assume the repository root (`~/Desktop/ML_OS`) unless noted otherwise. Commands inside `sql` blocks are executed inside the `sqlite3` interactive shell (or passed via `sqlite3 ... "QUERY"`).

> **Documentation split:**
> - `README.md` — What ML-OS is and where to begin.
> - `docs/PROJECT_CONTEXT.md` — Why it exists, architecture, schema design, status, and roadmap.
> - `docs/COMMAND_REFERENCE.md` *(this file)* — How to operate, inspect, test, troubleshoot, and maintain it.

---

## Section 1 — Project Navigation

Run from any terminal to enter the repository, inspect its layout, and activate the project virtual environment:

```bash
cd ~/Desktop/ML_OS
pwd
ls -la
```

Inspect the repository layout (excluding `.git`, `.venv`, and caches):

```bash
find . -maxdepth 3 \
    -not -path './.git*' \
    -not -path './.venv*' \
    -not -path '*__pycache__*' \
    -not -path './.pytest_cache*' | sort
```

Activate the virtual environment and verify Python, `pip`, and installed packages:

```bash
source .venv/bin/activate
python --version
pip --version
pip list
```

You can also invoke `.venv/bin/python` directly without activating the shell (useful in scripts and automated checks):

```bash
.venv/bin/python --version
```

---

## Section 2 — Git Operations

Inspect current branch, working tree status, and recent commit history:

```bash
git branch -a
git status
git status -s
git log -n 10 --oneline
```

Inspect changed files and diffs before committing:

```bash
git diff --stat
git diff
git diff --staged
```

Inspect tracked, untracked, and ignored files:

```bash
git ls-files
git ls-files --others --exclude-standard
git status --ignored -s
git check-ignore -v data/telemetry.db data/collector.log .venv/
```

Stage and commit reviewed changes:

```bash
git add <path1> <path2>
git diff --staged
git commit -m "Describe the change"
```

> **Safety — NEVER commit:**
> - `.venv/`
> - Telemetry databases (`data/telemetry.db`)
> - Database backups (`data/backups/*`)
> - Log files (`data/collector.log`, `data/collector.log.*`)
> - SQLite WAL/SHM files (`data/telemetry.db-wal`, `data/telemetry.db-shm`)
> - Runtime lock files (`data/telemetry.db.lock`)
> - Secrets, tokens, credentials, or `.env` files
>
> `.gitignore` excludes `data/*` (except `data/.gitkeep`), `.venv/`, caches, and `.env`. Always review `git status` before committing.

---

## Section 3 — Collector Operations

The collector entry point is `python -m collector.main`. Verified CLI flags (from `collector/main.py`):

```bash
.venv/bin/python -m collector.main --help
```

| Flag | Default | Purpose |
|---|---|---|
| `--config CONFIG` | `config/collector.json` | Path to JSON configuration file |
| `--db-path DB_PATH` | From config (`data/telemetry.db`) | Override SQLite database path |
| `--log-file LOG_FILE` | From config (`data/collector.log`) | Override rotating log file path |

> **Warning — Exclusive lock:** Do **not** run `python -m collector.main` against `data/telemetry.db` while `ml-os-collector.service` is active. The collector holds an exclusive `fcntl.flock` lock on `data/telemetry.db.lock`; a second instance will log `event=collector_locked` and exit with code `1`.

Run manually in an **isolated development environment** (safe while the systemd service is running):

```bash
.venv/bin/python -m collector.main \
    --db-path /tmp/ml_os_dev.db \
    --log-file /tmp/ml_os_dev.log
```

Run with a custom config file (and isolated DB/log if the service is active):

```bash
.venv/bin/python -m collector.main \
    --config /tmp/custom_collector.json \
    --db-path /tmp/ml_os_dev.db \
    --log-file /tmp/ml_os_dev.log
```

Run against the production database **only after stopping** `ml-os-collector.service`:

```bash
systemctl --user stop ml-os-collector.service
.venv/bin/python -m collector.main
# Press Ctrl+C (SIGINT) to stop gracefully, then restart the service:
systemctl --user start ml-os-collector.service
```

Check running collector process(es) and lock file:

```bash
pgrep -af "collector.main"
ls -la data/telemetry.db.lock
```

Expected: when the service is active, exactly one `python -u -m collector.main` process is listed (matching `MainPID` from systemd). Do **not** delete `data/telemetry.db.lock` while a collector is running.

---

## Section 4 — systemd Service Management

The collector runs as the user unit `ml-os-collector.service`, installed at `~/.config/systemd/user/ml-os-collector.service`.

Core lifecycle commands:

```bash
# Check status, recent logs, and uptime
systemctl --user status ml-os-collector.service

# Start the service manually (e.g., after a manual stop)
systemctl --user start ml-os-collector.service

# Stop gracefully via SIGTERM (commits pending writes, marks session 'stopped')
systemctl --user stop ml-os-collector.service

# Restart gracefully (stops active session cleanly, then starts a new session)
systemctl --user restart ml-os-collector.service

# Enable automatic start with default.target (boot with lingering)
systemctl --user enable ml-os-collector.service

# Disable automatic start
systemctl --user disable ml-os-collector.service
```

Diagnostics and unit inspection:

```bash
# Check active state only ('active', 'inactive', 'failed')
systemctl --user is-active ml-os-collector.service

# Inspect active state, PID, restart count, and exit status
systemctl --user show ml-os-collector.service \
    -p Id,ActiveState,SubState,UnitFileState,MainPID,NRestarts,ExecMainStatus \
    --no-pager

# Print the effective unit configuration
systemctl --user cat ml-os-collector.service

# Validate unit syntax
systemd-analyze --user verify ~/.config/systemd/user/ml-os-collector.service

# Reload systemd after editing a unit file
systemctl --user daemon-reload

# Clear a 'failed' state after fixing a crash loop (before starting again)
systemctl --user reset-failed ml-os-collector.service

# Inspect unit dependencies
systemctl --user list-dependencies ml-os-collector.service

# Check startup failures from the current boot
journalctl --user -u ml-os-collector.service -b -p err..emerg --no-pager

# Check user lingering (required for startup at boot without GUI login)
loginctl show-user "$USER" -p Linger
```

Expected lingering output: `Linger=yes`.

Installation and uninstallation helper scripts:

```bash
# Install, back up DB if needed, enable lingering, enable and start service
./scripts/install_service.sh

# Stop, disable, and remove the unit file (preserves code, DB, backups, logs)
./scripts/uninstall_service.sh
```

> **When a service restart is required:** After changing Python code under `collector/`, modifying `config/collector.json`, or editing the unit file (preceded by `systemctl --user daemon-reload`).

---

## Section 5 — Logs and Log Rotation

The collector logs simultaneously to:
1. **Application log file:** `data/collector.log` via Python's `logging.handlers.RotatingFileHandler` (`UTF-8`).
2. **systemd journal:** via `stderr` (`StandardError=journal`, `SyslogIdentifier=ml-os-collector`).

Current rotation settings in `config/collector.json`:
- `logging.file`: `data/collector.log` (active file)
- `logging.max_bytes`: `10485760` (10 MB)
- `logging.backup_count`: `5` (keeps `collector.log.1` through `collector.log.5`)
- `logging.level`: `INFO`

View and follow the application log file:

```bash
tail -n 100 data/collector.log
tail -f data/collector.log
```

Check rotated log files and sizes:

```bash
ls -lh data/collector.log*
du -ch data/collector.log*
```

View and follow systemd journal entries:

```bash
# Last 100 entries
journalctl --user -u ml-os-collector.service -n 100 --no-pager

# Follow live
journalctl --user -u ml-os-collector.service -f

# Current boot only
journalctl --user -u ml-os-collector.service -b --no-pager

# Errors and above only
journalctl --user -u ml-os-collector.service -b -p err..emerg --no-pager

# Entries since a relative time
journalctl --user -u ml-os-collector.service --since "1 hour ago" --no-pager
```

---

## Section 6 — Test Suite

All tests use temporary databases and directories; they do **not** modify `data/telemetry.db` or `data/collector.log`.

```bash
# Run the full test suite
.venv/bin/python -m pytest -v

# Run a single test module
.venv/bin/python -m pytest tests/test_storage.py -v
.venv/bin/python -m pytest tests/test_collector.py -v
.venv/bin/python -m pytest tests/test_logging.py -v

# Run a single test by name
.venv/bin/python -m pytest tests/test_storage.py -k test_schema_migration_from_v1_to_v2 -v

# Run with short tracebacks
.venv/bin/python -m pytest --tb=short

# Discover tests without executing them
.venv/bin/python -m pytest --collect-only -q
```

Test module coverage:

| Test file | What it verifies |
|---|---|
| `tests/test_cpu.py` | CPU metrics, core counts, unavailable frequency/loadavg handling |
| `tests/test_memory.py` | RAM/swap metrics, `memory_cached`/`memory_buffers`, swap failure handling |
| `tests/test_disk.py` | Disk usage/free/I/O/time counters, unavailable counters and usage errors |
| `tests/test_network.py` | Network byte/packet/error/drop counters, `None`/`OSError` handling |
| `tests/test_process.py` | Process scan, snapshot structure, disappearance, `AccessDenied`, PID reuse dedup |
| `tests/test_thermal.py` | Thermal readings, empty sensors, missing API, read errors |
| `tests/test_storage.py` | Schema v2 init, WAL/FK pragmas, 38-field round-trip & NULLs, dedup, FK cascade, `v0→v1→v2` and `v1→v2` migrations, rollback atomicity, session lifecycle |
| `tests/test_collector.py` | Snapshot integration, non-drifting scheduler, independent intervals, graceful stop, failure status, exclusive lock, verifier defect detection |
| `tests/test_logging.py` | `RotatingFileHandler`, backup creation & count enforcement, stderr output, handler deduplication, config defaults & invalid config rejection |

> **Latest verified baseline:** `46 passed in 1.05s` (Phase 1.11). This reflects the last verified run, not a guarantee after future edits.

---

## Section 7 — SQLite Database Inspection

Open the database safely in **read-only** mode when inspecting while the service is running:

```bash
sqlite3 -readonly data/telemetry.db
```

Standard interactive open (avoid running write statements while the collector service is active):

```bash
sqlite3 data/telemetry.db
```

Inside the `sqlite3` prompt, all queries below match **schema v2** (`session_id`, `sample_id`, `snapshot_id`, `observation_id`, `process_sample_id`):

**Optional formatting for readability:**

```sql
.headers on
.mode column
```

**Schema version (expected: `2`):**

```sql
PRAGMA user_version;
```

**Database integrity (expected: `ok`):**

```sql
PRAGMA integrity_check;
```

**Foreign-key integrity (expected: no rows returned):**

```sql
PRAGMA foreign_key_check;
```

**List tables:**

```sql
.tables
```

**Inspect table schemas:**

```sql
.schema collector_sessions
.schema system_samples
.schema process_snapshots
.schema process_observations
.schema process_samples
```

**Session history:**

```sql
SELECT session_id, started_at, ended_at, status
FROM collector_sessions
ORDER BY session_id DESC;
```

**Row counts:**

```sql
SELECT COUNT(*) AS system_samples FROM system_samples;
SELECT COUNT(*) AS process_snapshots FROM process_snapshots;
SELECT COUNT(*) AS process_observations FROM process_observations;
SELECT COUNT(*) AS legacy_process_samples FROM process_samples;
```

**Recent system samples:**

```sql
SELECT sample_id, session_id, timestamp_utc, cpu_percent, memory_percent, disk_percent, process_count
FROM system_samples
ORDER BY sample_id DESC
LIMIT 10;
```

**Recent system samples — all 12 schema v2 fields:**

```sql
SELECT
    sample_id,
    session_id,
    logical_cores,
    physical_cores,
    memory_cached,
    memory_buffers,
    swap_free,
    disk_free,
    disk_read_time_ms,
    disk_write_time_ms,
    network_errors_in,
    network_errors_out,
    network_drops_in,
    network_drops_out
FROM system_samples
ORDER BY sample_id DESC
LIMIT 10;
```

**Recent process snapshots:**

```sql
SELECT snapshot_id, session_id, timestamp_utc, monotonic_ns, process_count, legacy_sample_id
FROM process_snapshots
ORDER BY snapshot_id DESC
LIMIT 10;
```

**Recent process observations:**

```sql
SELECT observation_id, snapshot_id, pid, process_name, process_start_time, cpu_percent, memory_rss, num_threads, status
FROM process_observations
ORDER BY observation_id DESC
LIMIT 20;
```

**Legacy vs. new independent process snapshots:**

```sql
SELECT
    CASE
        WHEN legacy_sample_id IS NULL THEN 'new'
        ELSE 'legacy_migrated'
    END AS snapshot_type,
    COUNT(*) AS count
FROM process_snapshots
GROUP BY snapshot_type;
```

**NULL counts in the 12 newly persisted schema v2 fields:**

```sql
SELECT
    SUM(CASE WHEN logical_cores IS NULL THEN 1 ELSE 0 END) AS null_logical_cores,
    SUM(CASE WHEN physical_cores IS NULL THEN 1 ELSE 0 END) AS null_physical_cores,
    SUM(CASE WHEN memory_cached IS NULL THEN 1 ELSE 0 END) AS null_memory_cached,
    SUM(CASE WHEN memory_buffers IS NULL THEN 1 ELSE 0 END) AS null_memory_buffers,
    SUM(CASE WHEN swap_free IS NULL THEN 1 ELSE 0 END) AS null_swap_free,
    SUM(CASE WHEN disk_free IS NULL THEN 1 ELSE 0 END) AS null_disk_free,
    SUM(CASE WHEN disk_read_time_ms IS NULL THEN 1 ELSE 0 END) AS null_disk_read_time_ms,
    SUM(CASE WHEN disk_write_time_ms IS NULL THEN 1 ELSE 0 END) AS null_disk_write_time_ms,
    SUM(CASE WHEN network_errors_in IS NULL THEN 1 ELSE 0 END) AS null_network_errors_in,
    SUM(CASE WHEN network_errors_out IS NULL THEN 1 ELSE 0 END) AS null_network_errors_out,
    SUM(CASE WHEN network_drops_in IS NULL THEN 1 ELSE 0 END) AS null_network_drops_in,
    SUM(CASE WHEN network_drops_out IS NULL THEN 1 ELSE 0 END) AS null_network_drops_out
FROM system_samples;
```

*(Note: historical rows recorded before Phase 1.11 intentionally contain `NULL` for these 12 columns; Session 11+ rows should have `0` NULLs on Linux.)*

**Exit SQLite:**

```sql
.quit
```

---

## Section 8 — Telemetry Verification

The read-only verification utility (`scripts/verify_telemetry.py`) opens the database with `mode=ro` and `PRAGMA query_only = ON`.

```bash
# Human-readable verification report
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db

# JSON output (for scripts/automation)
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db --json

# Strict mode (also exits non-zero if any session is in 'running' state)
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db --strict
```

What it checks:
- `PRAGMA user_version` and table list.
- Session counts and status breakdown (`running`, `stopped`, `interrupted`, `failed`).
- Total system samples, process snapshots (new independent vs. legacy migrated), process observations, and legacy `process_samples` rows.
- Per-session system sample and process snapshot counts.
- NULL counts for every metric column in `system_samples`.
- Duplicate process observations within a snapshot (checking `(snapshot_id, pid, COALESCE(process_start_time, -1.0))` and legacy `process_samples` equivalently).
- Foreign-key integrity violations (`PRAGMA foreign_key_check`).

Exit codes:
- `0`: No FK violations or duplicate observations (and no `running` session when `--strict` is set).
- `1`: Integrity violation found (duplicates or FK errors), or `running` session found with `--strict`.
- `2`: Database file missing or unreadable SQLite error.

*(When the systemd service is active, 1 session in `'running'` state is expected — use `--strict` only after stopping the service.)*

---

## Section 9 — Database Backup and Recovery

ML-OS uses SQLite **WAL mode**, so **do not** copy a live `data/telemetry.db` with `cp`. Use Python's online SQLite backup API (the same mechanism used in `scripts/install_service.sh`), which produces a consistent snapshot even while the collector is running.

Create a timestamped online backup and verify it:

```bash
mkdir -p data/backups
.venv/bin/python -c '
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

src_path = Path("data/telemetry.db").resolve()
ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
dst_path = Path("data/backups") / f"telemetry-manual-{ts}.db"

src = sqlite3.connect(f"file:{quote(str(src_path))}?mode=ro", uri=True)
dst = sqlite3.connect(dst_path)
try:
    src.backup(dst)
    check = dst.execute("PRAGMA integrity_check").fetchall()
    print(f"Backup created: {dst_path}")
    print(f"integrity_check: {check}")
    assert check == [("ok",)]
finally:
    dst.close()
    src.close()
'
```

List existing backups:

```bash
ls -lh data/backups/
```

Verify an existing backup file read-only:

```bash
sqlite3 -readonly data/backups/<BACKUP_FILE>.db "PRAGMA integrity_check;"
.venv/bin/python -m scripts.verify_telemetry --db data/backups/<BACKUP_FILE>.db
```

**When to create backups:**
- Before any schema migration or database code change.
- Before manual restoration or experimental exports.
- Periodically during long-running data collection.

**Safe manual restore procedure (disruptive — stop service first):**

> **Warning:** Restoring replaces the active database. Never delete existing backups, and always save the current DB aside first so you can revert.

1. Stop the service gracefully and confirm no collector is running:
   ```bash
   systemctl --user stop ml-os-collector.service
   pgrep -af "collector.main"
   ```
2. Verify the backup you plan to restore:
   ```bash
   sqlite3 -readonly data/backups/<BACKUP_FILE>.db "PRAGMA integrity_check;"
   ```
3. Move (do **not** delete) the current database files into a timestamped folder under `data/backups/`:
   ```bash
   RESTORE_SAVE="data/backups/pre-restore-$(date -u +%Y%m%dT%H%M%SZ)"
   mkdir -p "$RESTORE_SAVE"
   mv data/telemetry.db "$RESTORE_SAVE/"
   [ -e data/telemetry.db-wal ] && mv data/telemetry.db-wal "$RESTORE_SAVE/"
   [ -e data/telemetry.db-shm ] && mv data/telemetry.db-shm "$RESTORE_SAVE/"
   ```
4. Copy the verified backup into place (keeping the original backup untouched):
   ```bash
   cp data/backups/<BACKUP_FILE>.db data/telemetry.db
   ```
5. Start the service and verify:
   ```bash
   systemctl --user start ml-os-collector.service
   .venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db
   ```

Backups are never deleted automatically by ML-OS scripts.

---

## Section 10 — Database Migration Inspection

Schema versioning is tracked by SQLite `PRAGMA user_version` in `collector/storage/database.py`:

| Version | Description |
|---|---|
| `0` | Initial legacy schema (`collector_sessions`, `system_samples`, `process_samples`) |
| `1` | Added `process_snapshots` and `process_observations`; migrated legacy `process_samples` without deletion |
| `2` *(current)* | Added 12 previously unpersisted columns to `system_samples` via transactional `ALTER TABLE ADD COLUMN` |

Migrations run automatically on `TelemetryDatabase` initialization (when the collector starts). **Never manually edit `PRAGMA user_version`.**

Inspect current version and columns:

```bash
sqlite3 -readonly data/telemetry.db "PRAGMA user_version;"
sqlite3 -readonly data/telemetry.db "PRAGMA table_info(system_samples);"
```

Inspect migration log entries in the journal or application log:

```bash
journalctl --user -u ml-os-collector.service | grep schema_migration
grep schema_migration data/collector.log
```

Test a migration safely against a **temporary copy** before restarting the live service:

```bash
.venv/bin/python -c '
import shutil, tempfile
from pathlib import Path
from collector.storage.database import TelemetryDatabase

with tempfile.TemporaryDirectory() as tmp:
    copy_db = Path(tmp) / "telemetry.db"
    shutil.copy2("data/backups/<BACKUP_FILE>.db", copy_db)
    with TelemetryDatabase(copy_db) as db:
        print("Migrated version:", db.get_schema_version())
        print("integrity_check:", db.connection.execute("PRAGMA integrity_check").fetchall())
        print("foreign_key_check:", db.connection.execute("PRAGMA foreign_key_check").fetchall())
'
```

---

## Section 11 — Python Environment and Dependencies

Activate the existing virtual environment:

```bash
cd ~/Desktop/ML_OS
source .venv/bin/activate
```

Install or sync dependencies from the repository's requirements file (note singular filename `requirement.txt`):

```bash
.venv/bin/pip install -r requirement.txt
```

Check installed versions:

```bash
.venv/bin/python -c "
import psutil, pandas, numpy, pytest, sqlite3
print('psutil:', psutil.__version__)
print('pandas:', pandas.__version__)
print('numpy:', numpy.__version__)
print('pytest:', pytest.__version__)
print('sqlite3:', sqlite3.sqlite_version)
"
```

Verify core project imports:

```bash
.venv/bin/python -c "import collector.main, collector.storage.database, scripts.verify_telemetry; print('imports ok')"
```

> Recreating `.venv/` should only be done as a **last resort** (for example, after a broken OS Python upgrade). Do not delete `.venv/` as a routine troubleshooting step.

---

## Section 12 — Troubleshooting

| Problem | Diagnostic command | Possible action |
|---|---|---|
| Collector not running | `systemctl --user status ml-os-collector.service` | Check `ActiveState` and logs; start with `systemctl --user start ml-os-collector.service` or inspect failure reason. |
| Service repeatedly restarting / paused after crash loop | `journalctl --user -u ml-os-collector.service -n 50 --no-pager` | Fix underlying error (unit limits restarts to 5 in 300 s), then run `systemctl --user reset-failed ml-os-collector.service && systemctl --user start ml-os-collector.service`. |
| Another collector already running | `pgrep -af "collector.main"` and `ls -la data/telemetry.db.lock` | Stop the duplicate manual process. Do **not** delete the lock file while a collector is active. |
| Database locked error | `pgrep -af "collector.main"` | Ensure only one collector writes to `data/telemetry.db`; use `sqlite3 -readonly` for manual queries. |
| Missing telemetry values (`NULL`) | `.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db` | Historical pre-v2 rows intentionally have `NULL` for newly added columns (and Session 5 for `cpu_load_*` / `process_count`). If *new* rows are `NULL`, inspect sensor availability and `journalctl` warnings. |
| No application log updates | `systemctl --user status ml-os-collector.service && ls -lh data/collector.log*` | Verify service is active, `data/` is writable by `$USER`, and `config/collector.json` has valid `logging` settings. |
| Database migration failure | `journalctl --user -u ml-os-collector.service \| grep schema_migration` | Confirm backup in `data/backups/` is intact; do not edit `PRAGMA user_version` manually. Diagnose before retrying. |
| Service not starting at boot | `loginctl show-user "$USER" -p Linger && systemctl --user is-enabled ml-os-collector.service` | Ensure `Linger=yes` (`sudo loginctl enable-linger "$USER"`) and `enabled` (`systemctl --user enable ml-os-collector.service`). |
| Invalid `config/collector.json` | `.venv/bin/python -c "from collector.main import load_config; print(load_config())"` | Fix invalid JSON, negative/zero intervals, or invalid `logging.max_bytes` / `logging.backup_count` / `logging.level`. |
| `pytest` fails with `ModuleNotFoundError: No module named 'collector'` | Verify invocation | Always run `.venv/bin/python -m pytest -v` from `~/Desktop/ML_OS` rather than bare `pytest`. |

---

## Section 13 — Complete Operational Workflows

### A. Normal daily inspection

```bash
cd ~/Desktop/ML_OS
systemctl --user status ml-os-collector.service --no-pager
journalctl --user -u ml-os-collector.service -n 20 --no-pager
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db
ls -lh data/collector.log* data/telemetry.db*
```

### B. Restarting the collector safely

```bash
cd ~/Desktop/ML_OS
systemctl --user restart ml-os-collector.service
sleep 3
systemctl --user show ml-os-collector.service -p ActiveState,SubState,MainPID,NRestarts,ExecMainStatus --no-pager
journalctl --user -u ml-os-collector.service -n 15 --no-pager
```

Confirm the previous session logged `event=session_closed ... status=stopped` and a new session logged `event=session_started`.

### C. Running tests before committing

```bash
cd ~/Desktop/ML_OS
.venv/bin/python -m pytest -v
git status
git diff --stat
```

Verify no files under `data/` (other than `data/.gitkeep`), `.venv/`, or secrets appear in `git status`.

### D. Investigating a failed collector

```bash
cd ~/Desktop/ML_OS
systemctl --user status ml-os-collector.service --no-pager
journalctl --user -u ml-os-collector.service -n 100 --no-pager
tail -n 100 data/collector.log
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db
sqlite3 -readonly data/telemetry.db "SELECT session_id, status, started_at, ended_at FROM collector_sessions ORDER BY session_id DESC LIMIT 10;"
sqlite3 -readonly data/telemetry.db "PRAGMA integrity_check;"
```

### E. Preparing for a schema change

1. Create a verified online backup (Section 9).
2. Implement the versioned migration in `collector/storage/database.py` and `collector/storage/schema.sql`.
3. Test the migration on a temporary copy of the backup (Section 10).
4. Run `.venv/bin/python -m pytest -v`.
5. Stop `ml-os-collector.service` gracefully (`systemctl --user stop ml-os-collector.service`).
6. Start `ml-os-collector.service` so the startup migration runs automatically (`systemctl --user start ml-os-collector.service`).
7. Inspect `journalctl` for `event=schema_migration_complete` and verify with `scripts.verify_telemetry`.

### F. Verifying newly persisted telemetry fields

```bash
sqlite3 -readonly data/telemetry.db -header -column "
SELECT
    sample_id, session_id, logical_cores, physical_cores,
    memory_cached, memory_buffers, swap_free,
    disk_free, disk_read_time_ms, disk_write_time_ms,
    network_errors_in, network_errors_out,
    network_drops_in, network_drops_out
FROM system_samples
ORDER BY sample_id DESC
LIMIT 5;
"
```

Confirm new rows populate actual values (and cumulative disk/network counters advance cleanly over time).
