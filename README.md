# ML-OS (Intelligent Operating System Optimization)

ML-OS is a Linux telemetry and applied machine-learning research project. It continuously collects real-time CPU, memory, disk, network, process, and thermal telemetry from a Linux laptop into SQLite to support bottleneck analysis and future evidence-driven optimization recommendations.

**Core research question:** *Can machine learning models learn from real operating-system telemetry to identify resource bottlenecks and recommend meaningful system optimizations that measurably improve overall system performance?*

## Current Status

- **Implemented:** Phase 1 telemetry collectors, SQLite storage (WAL, schema v2 with lossless `v0 → v1 → v2` migrations persisting all collected CPU, memory, disk, network, process, and thermal metrics), independent 2s / 5s / 10s monotonic scheduling, exclusive process locking, session lifecycle recovery, read-only verification script, native systemd user service with lingering, bounded rotating file logging (10 MB × 5 backups) + journald, and 46 passing unit/integration tests.
- **Pending:** Manual verification of reboot, logout, and suspend/resume behaviour; extended natural workload collection; Phase 2+ data quality analysis, feature engineering, classical ML, recommendation engine, and controlled evaluation.

## Architecture Overview

1. **Linux OS & Workloads** (`/proc`, `/sys`, hardware sensors)
2. **Telemetry Collection** (`collector/main.py` + `collector/metrics/*` via `psutil`, managed by `ml-os-collector.service`)
3. **SQLite Storage** (`data/telemetry.db` — `collector_sessions`, `system_samples`, `process_snapshots`, `process_observations`, legacy `process_samples`)
4. **Future Research Layers** (analysis, ML, explainable recommendations, controlled evaluation — planned, not yet implemented)

## Quick Start

```bash
cd ~/Desktop/ML_OS
source .venv/bin/activate

# Install and start the background systemd user service
./scripts/install_service.sh

# Uninstall the service (preserves code, DB, backups, and logs)
./scripts/uninstall_service.sh
```

> Do not run `python -m collector.main` manually against `data/telemetry.db` while `ml-os-collector.service` is running; an exclusive lock on `data/telemetry.db.lock` prevents duplicate instances.

## Service Management

```bash
systemctl --user status ml-os-collector.service
systemctl --user start ml-os-collector.service
systemctl --user stop ml-os-collector.service
systemctl --user restart ml-os-collector.service

journalctl --user -u ml-os-collector.service -n 100 --no-pager
journalctl --user -u ml-os-collector.service -f

loginctl show-user "$USER" -p Linger
```

## Tests and Verification

```bash
# Run the test suite
.venv/bin/python -m pytest -v

# Read-only SQLite integrity and session report
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db
```

## Documentation Index

- **[docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md)** — Complete technical reference, research principles, architecture, repository map, database schema & migration history, Telemetry Persistence Matrix, scheduler/reliability design, systemd & logging details, current status, roadmap, limitations, and context-recovery guide.
- **[docs/COMMAND_REFERENCE.md](docs/COMMAND_REFERENCE.md)** — Terminal command handbook for daily operations, Git, collector CLI, systemd management, logs/rotation, testing, SQLite queries, verification, backups/recovery, migrations, and troubleshooting.
- **[config/collector.json](config/collector.json)** — Collection intervals, database path, batch size, and rotating log settings.
- **[collector/storage/schema.sql](collector/storage/schema.sql)** — Authoritative SQLite schema definition.
