# ML-OS — Project Context and Engineering Reference

This document is the single authoritative handover and context-recovery reference for **ML-OS**. It distinguishes **verified, implemented functionality** from **planned future research**.

> **Documentation index:**
> - `README.md` — Concise overview and entry point.
> - `docs/PROJECT_CONTEXT.md` *(this file)* — Architecture, schema, research context, status, and roadmap.
> - `docs/COMMAND_REFERENCE.md` — Complete terminal command handbook for operations, SQLite queries, backups, testing, and troubleshooting.

Last updated after **Phase 1.11** (complete telemetry persistence, schema v2 migration, and Telemetry Persistence Matrix).

---

## 1. Project Identity

| Property | Value |
|---|---|
| **Short name** | ML-OS |
| **Full name** | Intelligent Operating System Optimization |
| **Category** | Linux systems engineering, telemetry engineering, applied machine learning, and systems research |
| **Primary language** | Python 3 |
| **Target environment** | Linux (laptop, systemd user service) |
| **Hardware constraints** | 8 GB RAM class laptop (~7.1 GiB usable, 4.0 GiB swap, 12 logical CPUs), no dedicated GPU |
| **Repository root** | `~/Desktop/ML_OS` (Git branch `main`, remote `origin/main`) |
| **Current development environment (verified)** | Ubuntu 24.04.4 LTS, kernel `Linux 7.0.0-56-generic`, Python `3.12.3`, SQLite `3.45.1`, systemd `255.4-1ubuntu8.18` |
| **Virtual environment dependencies (verified)** | `psutil 7.2.2`, `pandas 3.1.2`, `numpy 2.6.0`, `pytest 9.2.0` (`requirement.txt` lists `psutil`, `pandas`, `numpy`, `pytest`) |

> Note: `pandas` and `numpy` are installed in `.venv` for future Phase 2+ analysis and ML work. The collector itself depends only on Python standard library modules and `psutil`.

---

## 2. Aim and Research Motivation

ML-OS aims to continuously observe the behaviour of a real Linux operating system, understand its resource utilisation patterns, identify bottlenecks, and eventually recommend optimizations using machine learning.

The project is intended to evolve from a reliable telemetry collection platform into an intelligent, evidence-driven system optimization research platform.

**Core research question:**

> *Can machine learning models learn from real operating-system telemetry to identify resource bottlenecks and recommend meaningful system optimizations that measurably improve overall system performance?*

ML-OS is **more than a CPU-usage prediction project**. Forecasting scalar CPU usage alone does not improve a running computer. The ultimate objective is measurable improvement across:

- CPU efficiency and load behaviour.
- Memory utilisation and swap pressure.
- Disk I/O behaviour.
- Network behaviour where relevant.
- Process-level resource utilisation.
- Overall system responsiveness and performance.

---

## 3. Research Principles and Constraints

- **Start with reliable real-world telemetry:** Build trustworthy collection and storage before training models.
- **Collect data during normal laptop usage:** Real workloads matter more than synthetic-only benchmarks.
- **Preserve raw measurements:** Do not overwrite or discard raw historical observations.
- **Do not fabricate missing readings:** Missing or unavailable metrics remain SQL `NULL` (Python `None`), not zero.
- **Distinguish cumulative counters from rates:** Disk and network I/O counters are cumulative totals since boot; rates must be derived in analysis/feature engineering using monotonic deltas.
- **Use UTC and monotonic timestamps appropriately:** Store UTC ISO-8601 (`timestamp_utc`) for human/wall-clock alignment and `monotonic_ns` for reliable interval and rate calculations unaffected by NTP/clock jumps.
- **Preserve process identity:** Track processes using `(pid, process_start_time)` rather than PID alone to handle PID reuse.
- **Separate natural workloads from controlled experiments:** Keep background laptop usage data distinct from reproducible stress/validation experiments.
- **Establish simple baselines first:** Compute statistical baselines before introducing complex models.
- **Compare ML models against baselines:** Added complexity must be justified by measurable gains.
- **Evaluate actual system performance:** Predictive accuracy alone is insufficient.
- **Recommendations only initially:** Do not enable autonomous OS modifications.
- **No unnecessary root privileges:** Run under the normal unprivileged user account.
- **No GPU dependency:** Design collection, analysis, and classical ML for CPU-only hardware with ~8 GB RAM.
- **No external paid or cloud telemetry services:** Keep the initial platform fully local.

---

## 4. Architecture

```mermaid
flowchart TD
    L1["Layer 1: Linux OS & Workloads (Implemented)"]
    L2["Layer 2: Telemetry Collection — psutil /proc /sys (Implemented)"]
    L3["Layer 3: SQLite Storage — WAL, Sessions, Snapshots (Implemented)"]
    L4["Layer 4: Data Quality & Analysis (Planned — Phase 2)"]
    L5["Layer 5: Classical ML & Bottleneck Models (Planned — Phases 3-4)"]
    L6["Layer 6: Explainable Recommendation Engine (Planned — Phase 5)"]
    L7["Layer 7: Controlled Research Evaluation (Planned — Phase 6)"]

    L1 --> L2 --> L3
    L3 --> L4 --> L5 --> L6 --> L7
```

| Layer | Status | Responsibility |
|---|---|---|
| **Layer 1 — Linux operating system** | Implemented | Real Linux laptop workloads and kernel interfaces (`/proc`, `/sys`, hardware thermal sensors). |
| **Layer 2 — Telemetry collection** | Implemented | Independent Python collectors using `psutil`: CPU (`cpu.py`), memory/swap (`memory.py`), disk (`disk.py`), network (`network.py`), processes (`process.py`), and thermal (`thermal.py`), orchestrated by `collector/main.py` and run via systemd user service. |
| **Layer 3 — Data storage** | Implemented | Local SQLite database (`data/telemetry.db`) with WAL mode, foreign-key enforcement, versioned migrations (`PRAGMA user_version = 2`), session lifecycle tracking, complete 38-field system samples, and independent process snapshots/observations. |
| **Layer 4 — Data analysis** | Planned | Data validation, EDA, missing-value analysis, outlier inspection, rate derivation, statistical baselines, and workload segmentation. |
| **Layer 5 — Machine learning** | Planned | Predictive modelling, anomaly detection, and bottleneck identification using simple baselines and classical ML first. |
| **Layer 6 — Recommendation engine** | Planned | Explainable, human-reviewed optimization recommendations with confidence and supporting telemetry evidence (no autonomous OS mutation). |
| **Layer 7 — Research evaluation** | Planned | Controlled workloads, baseline comparisons, before/after measurements, and reproducible experiments. |

---

## 5. Complete Repository Structure

```plaintext
ML_OS/
├── collector/
│   ├── __init__.py                 # Package marker
│   ├── main.py                     # CLI entrypoint, config validation, rotating logging, locking, scheduler, session lifecycle
│   ├── metrics/
│   │   ├── __init__.py             # Package marker
│   │   ├── cpu.py                  # CPU %, per-core %, frequency, load averages, core counts
│   │   ├── memory.py               # RAM and swap capacity/utilisation metrics
│   │   ├── disk.py                 # Filesystem usage and cumulative disk I/O counters
│   │   ├── network.py              # Cumulative network I/O counters
│   │   ├── process.py              # Process scan and timestamped process snapshots
│   │   └── thermal.py              # Hardware temperature sensor readings
│   ├── storage/
│   │   ├── __init__.py             # Package marker
│   │   ├── database.py             # TelemetryDatabase wrapper, v0->v1 migration, session/sample/snapshot persistence
│   │   └── schema.sql              # SQLite schema definition (tables and indexes)
│   └── utils/
│       └── __init__.py             # Reserved package marker (currently empty)
├── config/
│   └── collector.json              # Collection intervals, DB path, batch size, logging & rotation settings
├── data/                           # Local runtime data (ignored by Git except .gitkeep)
│   ├── .gitkeep                    # Preserves empty directory in Git
│   ├── backups/                    # Online SQLite backups created before migrations/service install
│   ├── collector.log               # Active rotating application log (plus .1 .. .5 once rotated)
│   ├── telemetry.db                # Active SQLite database (plus -wal and -shm in WAL mode)
│   └── telemetry.db.lock           # Exclusive fcntl.flock lock file preventing duplicate collectors
├── docs/
│   └── PROJECT_CONTEXT.md          # This document
├── research/                       # Reserved empty directory for future notebooks/experiments
├── scripts/
│   ├── install_service.sh          # Validates env/perms, backs up DB, installs/enables systemd user service & lingering
│   ├── uninstall_service.sh        # Stops/disables/removes systemd unit (preserves code, DB, backups, logs)
│   └── verify_telemetry.py         # Strictly read-only SQLite integrity and summary reporter
├── tests/
│   ├── test_collector.py           # Snapshot integration, non-drifting scheduler, lifecycle, locking, verifier checks
│   ├── test_cpu.py                 # CPU collector and unavailable freq/loadavg handling
│   ├── test_disk.py                # Disk collector and unavailable I/O/usage handling
│   ├── test_logging.py             # RotatingFileHandler, backup count enforcement, config validation, stderr, dedup
│   ├── test_memory.py              # Memory/swap collector and swap failure handling
│   ├── test_network.py             # Network collector and None/OSError counter handling
│   ├── test_process.py             # Process scan, snapshots, disappearance, AccessDenied, PID reuse dedup
│   ├── test_storage.py             # Schema init, v0->v1 migration, idempotency, FK cascade, session lifecycle
│   └── test_thermal.py             # Thermal collector and missing/empty/error sensor handling
├── .gitignore                      # Excludes .venv/, caches, data/* (except .gitkeep), .env, checkpoints
├── .venv/                          # Local Python virtual environment (ignored by Git)
├── README.md                       # Concise project overview and documentation index
└── requirement.txt                 # Python package list (note singular filename)
```

### Key Script Purposes

| Script | When and Why to Use |
|---|---|
| `scripts/install_service.sh` | Set up or update `~/.config/systemd/user/ml-os-collector.service` with validation, initial online SQLite backup, lingering enablement, and startup verification. |
| `scripts/uninstall_service.sh` | Stop, disable, and remove the systemd user service while keeping all code, telemetry data, backups, and logs intact. |
| `scripts/verify_telemetry.py` | Inspect `data/telemetry.db` strictly read-only (`mode=ro`, `PRAGMA query_only = ON`) to check schema version, session counts, missing metrics, duplicates, FK violations, and active/abandoned running sessions. Supports `--json` and `--strict`. |

---

## 6. Telemetry Collection Specifications

### Implemented Intervals (from `config/collector.json`)

| Telemetry | Interval | Storage Target |
|---|---|---|
| System samples (CPU, memory, disk, network + latest thermal JSON & `process_count`) | **2 seconds** | `system_samples` |
| Process snapshots | **5 seconds** | `process_snapshots` + `process_observations` |
| Thermal samples | **10 seconds** | Cached in memory and attached as `thermal_json` on subsequent system samples |

On aligned ticks (for example, `t = 0s`, `10s`, `20s`), the loop executes in order: **thermal → process → system**, so aligned system samples carry fresh `thermal_json` and `process_count` values. `collect_system_snapshot()` does **not** call `collect_thermal_metrics()`.

### Timestamps

- `timestamp_utc`: UTC ISO-8601 string (`datetime.now(timezone.utc).isoformat()`).
- `monotonic_ns`: Integer nanoseconds from `time.monotonic_ns()`.
- Both `system_samples` and `process_snapshots` record their own independent `timestamp_utc` and `monotonic_ns`.

### Implemented Metric Collectors

| Collector | Function(s) | Fields Persisted in SQLite | Notes / Unavailability Handling |
|---|---|---|---|
| `cpu.py` | `collect_cpu_metrics()` | `cpu_percent`, `cpu_frequency_mhz`, `cpu_load_1m`, `cpu_load_5m`, `cpu_load_15m`, `logical_cores`, `physical_cores`, `cpu_per_core_json` | Non-blocking `psutil.cpu_percent(interval=None)` is primed once at startup. `logical_cores` and `physical_cores` are static hardware properties sampled with each record. Frequency/loadavg errors yield `None`. |
| `memory.py` | `collect_memory_metrics()` | `memory_total`, `memory_available`, `memory_used`, `memory_percent`, `memory_cached`, `memory_buffers`, `swap_total`, `swap_used`, `swap_free`, `swap_percent` | All RAM and swap fields are persisted. Errors yield `None` (SQL `NULL`). |
| `disk.py` | `collect_disk_metrics(path="/")` | `disk_total`, `disk_used`, `disk_free`, `disk_percent`, `disk_read_bytes`, `disk_write_bytes`, `disk_read_count`, `disk_write_count`, `disk_read_time_ms`, `disk_write_time_ms` | I/O counters and read/write times are **cumulative totals since boot**, not rates. Missing counters or usage errors yield `None`. |
| `network.py` | `collect_network_metrics()` | `network_bytes_sent`, `network_bytes_recv`, `network_packets_sent`, `network_packets_recv`, `network_errors_in`, `network_errors_out`, `network_drops_in`, `network_drops_out` | All counters are **cumulative totals** (`pernic=False`), not rates. `None`/errors yield `None`. |
| `process.py` | `collect_process_metrics()`, `collect_process_snapshot()` | `process_snapshots` (`timestamp_utc`, `monotonic_ns`, `process_count`) + `process_observations` (`pid`, `process_name`, `process_start_time`, `cpu_percent`, `memory_rss`, `memory_vms`, `num_threads`, `status`) | Identity is `(pid, start_time)`. Deduplicates within a single scan to protect against PID reuse races. Skips `NoSuchProcess`, `ZombieProcess`, and `AccessDenied` (logged at `DEBUG` count). |
| `thermal.py` | `collect_thermal_metrics()` | `thermal_json` (JSON object mapping sensor name → list of `{label, current_celsius, high_celsius, critical_celsius}`) | `sensors_available` is encoded losslessly by `thermal_json IS NOT NULL` (`False` → SQL `NULL`). On this laptop, observed sensors include `nvme`, `k10temp`, `mt7921_phy0`, and `amdgpu`. |

### Telemetry Persistence Matrix

Every field returned by the six metric collectors is accounted for below (distinguishing raw collected values, persisted SQLite destinations, and planned derived features that are **not** computed during collection):

| Collector | Metric | Unit | Type | Sampling interval | Database destination |
|---|---|---|---|---|---|
| `cpu.py` | `cpu_percent` | `%` | Instantaneous | 2 s | `system_samples.cpu_percent` |
| `cpu.py` | `per_core_percent` | `%` (JSON array) | Instantaneous | 2 s | `system_samples.cpu_per_core_json` |
| `cpu.py` | `cpu_frequency_mhz` | MHz | Instantaneous | 2 s | `system_samples.cpu_frequency_mhz` |
| `cpu.py` | `load_1m` | load average | Smoothed | 2 s | `system_samples.cpu_load_1m` |
| `cpu.py` | `load_5m` | load average | Smoothed | 2 s | `system_samples.cpu_load_5m` |
| `cpu.py` | `load_15m` | load average | Smoothed | 2 s | `system_samples.cpu_load_15m` |
| `cpu.py` | `logical_cores` | count | Static (sampled) | 2 s | `system_samples.logical_cores` |
| `cpu.py` | `physical_cores` | count | Static (sampled) | 2 s | `system_samples.physical_cores` |
| `memory.py` | `memory_total` | bytes | Static (capacity) | 2 s | `system_samples.memory_total` |
| `memory.py` | `memory_available` | bytes | Instantaneous | 2 s | `system_samples.memory_available` |
| `memory.py` | `memory_used` | bytes | Instantaneous | 2 s | `system_samples.memory_used` |
| `memory.py` | `memory_percent` | `%` | Instantaneous | 2 s | `system_samples.memory_percent` |
| `memory.py` | `memory_cached` | bytes | Instantaneous | 2 s | `system_samples.memory_cached` |
| `memory.py` | `memory_buffers` | bytes | Instantaneous | 2 s | `system_samples.memory_buffers` |
| `memory.py` | `swap_total` | bytes | Static (capacity) | 2 s | `system_samples.swap_total` |
| `memory.py` | `swap_used` | bytes | Instantaneous | 2 s | `system_samples.swap_used` |
| `memory.py` | `swap_free` | bytes | Instantaneous | 2 s | `system_samples.swap_free` |
| `memory.py` | `swap_percent` | `%` | Instantaneous | 2 s | `system_samples.swap_percent` |
| `disk.py` | `disk_total` | bytes | Static (capacity) | 2 s | `system_samples.disk_total` |
| `disk.py` | `disk_used` | bytes | Instantaneous | 2 s | `system_samples.disk_used` |
| `disk.py` | `disk_free` | bytes | Instantaneous | 2 s | `system_samples.disk_free` |
| `disk.py` | `disk_percent` | `%` | Instantaneous | 2 s | `system_samples.disk_percent` |
| `disk.py` | `disk_read_bytes` | bytes | Cumulative | 2 s | `system_samples.disk_read_bytes` |
| `disk.py` | `disk_write_bytes` | bytes | Cumulative | 2 s | `system_samples.disk_write_bytes` |
| `disk.py` | `disk_read_count` | operations | Cumulative | 2 s | `system_samples.disk_read_count` |
| `disk.py` | `disk_write_count` | operations | Cumulative | 2 s | `system_samples.disk_write_count` |
| `disk.py` | `disk_read_time_ms` | ms | Cumulative | 2 s | `system_samples.disk_read_time_ms` |
| `disk.py` | `disk_write_time_ms` | ms | Cumulative | 2 s | `system_samples.disk_write_time_ms` |
| `network.py` | `network_bytes_sent` | bytes | Cumulative | 2 s | `system_samples.network_bytes_sent` |
| `network.py` | `network_bytes_recv` | bytes | Cumulative | 2 s | `system_samples.network_bytes_recv` |
| `network.py` | `network_packets_sent` | packets | Cumulative | 2 s | `system_samples.network_packets_sent` |
| `network.py` | `network_packets_recv` | packets | Cumulative | 2 s | `system_samples.network_packets_recv` |
| `network.py` | `network_errors_in` | errors | Cumulative | 2 s | `system_samples.network_errors_in` |
| `network.py` | `network_errors_out` | errors | Cumulative | 2 s | `system_samples.network_errors_out` |
| `network.py` | `network_drops_in` | packets | Cumulative | 2 s | `system_samples.network_drops_in` |
| `network.py` | `network_drops_out` | packets | Cumulative | 2 s | `system_samples.network_drops_out` |
| `thermal.py` | `sensors_available` | bool | Instantaneous | 10 s | Implicit: `system_samples.thermal_json IS NOT NULL` |
| `thermal.py` | `temperatures` | °C (JSON object) | Instantaneous (`high`/`critical` static) | 10 s | `system_samples.thermal_json` |
| `process.py` | `timestamp_utc` | ISO-8601 UTC | Instantaneous | 5 s | `process_snapshots.timestamp_utc` |
| `process.py` | `monotonic_ns` | ns | Monotonic | 5 s | `process_snapshots.monotonic_ns` |
| `process.py` | `process_count` | count | Instantaneous | 5 s | `process_snapshots.process_count` (+ latest cached in `system_samples.process_count`) |
| `process.py` | `pid` | ID | Categorical / ID | 5 s | `process_observations.pid` |
| `process.py` | `name` | string | Categorical | 5 s | `process_observations.process_name` |
| `process.py` | `start_time` | epoch s | Static per process | 5 s | `process_observations.process_start_time` |
| `process.py` | `cpu_percent` | `%` | Instantaneous (delta) | 5 s | `process_observations.cpu_percent` |
| `process.py` | `memory_rss` | bytes | Instantaneous | 5 s | `process_observations.memory_rss` |
| `process.py` | `memory_vms` | bytes | Instantaneous | 5 s | `process_observations.memory_vms` |
| `process.py` | `num_threads` | count | Instantaneous | 5 s | `process_observations.num_threads` |
| `process.py` | `status` | string | Categorical | 5 s | `process_observations.status` |

**Derived values planned for Phase 3 (not persisted by collector):** disk read/write bytes/s, disk IOPS, average disk latency (ms/op), network throughput (bytes/s, packets/s), error/drop rates, memory pressure ratios, rolling-window statistics, and process churn/delta features.

### Planned Metrics (Not Yet Collected)

- Battery/power state, context switches, interrupts, per-interface network counters, and pressure stall information (`/proc/pressure/*`).

---

## 7. Database Documentation

The SQLite database path is configured in `config/collector.json` (default: `data/telemetry.db`). Schema definitions live in `collector/storage/schema.sql`, and all writes/migrations go through `TelemetryDatabase` in `collector/storage/database.py`.

### Tables and Relationships

1. **`collector_sessions`**
   - Tracks each collector execution.
   - Columns: `session_id` (PK, AUTOINCREMENT), `started_at` (TEXT NOT NULL), `ended_at` (TEXT), `status` (TEXT NOT NULL), `configuration` (TEXT JSON).
   - Status values: `running`, `stopped`, `interrupted`, `failed`.

2. **`system_samples`**
   - One row per 2-second system sample (38 metric columns plus `sample_id`, `session_id`, `timestamp_utc`, `monotonic_ns` = 42 columns total).
   - PK: `sample_id` (AUTOINCREMENT). FK: `session_id → collector_sessions(session_id)`.
   - CPU: `cpu_percent`, `cpu_frequency_mhz`, `cpu_load_1m/5m/15m`, `logical_cores`, `physical_cores`, `cpu_per_core_json`.
   - Memory/swap: `memory_total`, `memory_available`, `memory_used`, `memory_percent`, `memory_cached`, `memory_buffers`, `swap_total`, `swap_used`, `swap_free`, `swap_percent`.
   - Thermal: `thermal_json`.
   - Disk: `disk_total`, `disk_used`, `disk_free`, `disk_percent`, `disk_read_bytes`, `disk_write_bytes`, `disk_read_count`, `disk_write_count`, `disk_read_time_ms`, `disk_write_time_ms`.
   - Network: `network_bytes_sent`, `network_bytes_recv`, `network_packets_sent`, `network_packets_recv`, `network_errors_in`, `network_errors_out`, `network_drops_in`, `network_drops_out`.
   - Process summary: `process_count`.
   - Indexes: `idx_system_timestamp(timestamp_utc)`, `idx_system_session(session_id)`.

3. **`process_samples` (legacy archive table)**
   - Retained exclusively for zero-loss preservation of pre-v1 records. **New collector runs do not write to this table.**
   - PK: `process_sample_id` (AUTOINCREMENT). FK: `sample_id → system_samples(sample_id) ON DELETE CASCADE`.
   - Columns: `pid`, `process_name`, `process_start_time`, `cpu_percent`, `memory_rss`, `memory_vms`, `num_threads`, `status`.
   - Indexes: `idx_process_sample(sample_id)`, `idx_process_identity(pid, process_start_time)`.

4. **`process_snapshots` (schema v1)**
   - One row per independent 5-second process scan (or per migrated legacy `sample_id`).
   - PK: `snapshot_id` (AUTOINCREMENT).
   - FKs: `session_id → collector_sessions(session_id)`, `legacy_sample_id → system_samples(sample_id)` (`UNIQUE`, nullable).
   - Columns: `timestamp_utc`, `monotonic_ns`, `process_count`, `legacy_sample_id`.
   - Indexes: `idx_process_snapshot_session(session_id)`, `idx_process_snapshot_timestamp(timestamp_utc)`.

5. **`process_observations` (schema v1)**
   - One row per observed process within a snapshot.
   - PK: `observation_id` (AUTOINCREMENT). FK: `snapshot_id → process_snapshots(snapshot_id) ON DELETE CASCADE`.
   - Unique constraint: `UNIQUE (snapshot_id, pid, process_start_time)`.
   - Columns: `pid`, `process_name`, `process_start_time`, `cpu_percent`, `memory_rss`, `memory_vms`, `num_threads`, `status`.
   - Indexes: `idx_process_obs_snapshot(snapshot_id)`, `idx_process_obs_identity(pid, process_start_time)`.

### Schema Versioning and Migration History

- Managed via SQLite `PRAGMA user_version` (`CURRENT_SCHEMA_VERSION = 2`).
- If `user_version > 2`, `TelemetryDatabase` raises `RuntimeError` instead of altering a newer schema.
- All migrations run sequentially inside explicit transactions (`BEGIN` … `COMMIT`, with `ROLLBACK` on error) and never drop or recreate existing tables.
- **`v0 → v1` (`_migrate_v0_to_v1()`):**
  - Creates one `process_snapshots` row for each distinct `sample_id` in legacy `process_samples`, copying timestamps and `session_id` from `system_samples` and recording `legacy_sample_id`.
  - Copies all legacy rows into `process_observations` using `INSERT OR IGNORE`.
  - Leaves `collector_sessions`, `system_samples`, and `process_samples` untouched.
  - Sets `PRAGMA user_version = 1`.
- **`v1 → v2` (`_migrate_v1_to_v2()`):**
  - Inspects `PRAGMA table_info(system_samples)` and adds the 12 previously unpersisted columns via `ALTER TABLE system_samples ADD COLUMN`:
    `logical_cores`, `physical_cores`, `memory_cached`, `memory_buffers`, `swap_free`, `disk_free`, `disk_read_time_ms`, `disk_write_time_ms`, `network_errors_in`, `network_errors_out`, `network_drops_in`, `network_drops_out`.
  - Existing historical rows retain SQL `NULL` for these columns (never reconstructed or zero-filled).
  - Preserves all existing PKs, FKs, indexes, and records.
  - Sets `PRAGMA user_version = 2`.
- All database insertion logic stays centralized in `TelemetryDatabase.insert_system_sample()` (driven by the single `SYSTEM_SAMPLE_FIELDS` tuple so column names and SQL placeholders stay locked together) and `TelemetryDatabase.insert_process_snapshot()` (savepoint-protected). JSON fields (`cpu_per_core_json`, `thermal_json`) are serialized exactly once and validated rather than double-encoded.
- Migrated legacy snapshots carry `legacy_sample_id IS NOT NULL`, whereas new independent 5-second snapshots have `legacy_sample_id IS NULL`.

To query only new-format independent process snapshots:

```sql
SELECT *
FROM process_snapshots
WHERE legacy_sample_id IS NULL;
```

### Backup and Integrity Verification

- `scripts/install_service.sh` creates WAL-safe online SQLite backups via `sqlite3.Connection.backup()` in `data/backups/telemetry-<UTC-timestamp>.db` and validates them with `PRAGMA quick_check`.
- Existing backups in `data/backups/` include `telemetry-20270101T134531Z.db` (Phase 1.9) and `telemetry-pre-v2-20270101T135739Z.db` (verified with `PRAGMA integrity_check = ok` prior to the Phase 1.11 `v1 → v2` migration).
- Run read-only verification at any time with `.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db`.
- **Never commit** `data/telemetry.db`, `-wal`, `-shm`, `.lock`, backups, or logs to Git (excluded by `.gitignore` via `data/*`).

---

## 8. Scheduler and Reliability

- **Monotonic non-drifting scheduler:** Uses `time.monotonic()` and `advance_schedule(next_run, interval, now)`. Normal slightly late ticks remain anchored to the original interval grid rather than drifting by `now + interval`.
- **Missed-slot skipping / no burst catch-up:** If a collection step overruns its interval, `advance_schedule()` jumps forward to the next aligned future slot instead of queuing burst catch-up samples.
- **No busy-waiting:** Sleeps via `stop_event.wait(timeout=min(remaining, 0.5))`, waking immediately on shutdown signals.
- **Graceful SIGINT/SIGTERM handling:** Signal handlers set `stop_event`; the loop exits promptly, commits pending buffered rows, closes the session with status `stopped`, releases the lock, and exits `0`.
- **SQLite reliability:** `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, and `PRAGMA busy_timeout = 5000` (plus `timeout=10.0`). Writes are batched (`batch_size = 10` total system sample + process snapshot inserts) with rollback on exception and savepoint rollback around each `insert_process_snapshot()`.
- **Exclusive process lock:** Acquires a non-blocking exclusive `fcntl.flock` lock on `data/telemetry.db.lock`. A second collector raises `CollectorAlreadyRunningError` and exits with code `1` without touching the database or active session.
- **Session recovery and lifecycle:**
  - `running`: Currently active session (or crashed prior to next startup).
  - `stopped`: Clean shutdown via `SIGINT`/`SIGTERM`.
  - `failed`: Unexpected exception caught during collection (after rollback and traceback logging).
  - `interrupted`: Previously abandoned `running` session recovered on next startup after the exclusive lock is acquired (`ended_at` stays `NULL` because the exact crash time is unknown).

---

## 9. Native Linux Service Integration

The collector runs as a **systemd user service** (`~/.config/systemd/user/ml-os-collector.service`) rather than a root system service because all required telemetry (`psutil`, `/proc`, `/sys`), the repository, `.venv`, and SQLite database belong to the normal user account.

- **Boot persistence:** Enabled under `default.target.wants/` with systemd user lingering (`loginctl enable-linger "$USER"`). Lingering starts `user@<uid>.service` at boot without a GUI login and keeps enabled user services running after logout.
- **Restart policy:** `Restart=on-failure`, `RestartSec=10`, with crash-loop protection in `[Unit]` (`StartLimitIntervalSec=300`, `StartLimitBurst=5`).
- **Graceful shutdown:** `KillSignal=SIGTERM`, `TimeoutStopSec=30`.
- **Dual logging:**
  - **journald:** `StandardOutput=journal`, `StandardError=journal`, `SyslogIdentifier=ml-os-collector` (unbuffered via `-u` and `PYTHONUNBUFFERED=1`).
  - **Rotating file log:** `logging.handlers.RotatingFileHandler` (UTF-8, default `max_bytes = 10485760` / 10 MB, `backup_count = 5`), producing `data/collector.log` and rotated backups `collector.log.1` through `collector.log.5`. Format: `%(asctime)s | %(levelname)s | %(name)s | %(message)s`.
- **Configuration validation:** `load_config()` and `configure_logging()` validate intervals (`> 0`), `batch_size` (`>= 1`), log level, non-empty log path, `max_bytes` (`>= 1`, non-bool int), and `backup_count` (`>= 0`, non-bool int). Older configs omitting `max_bytes` / `backup_count` fall back cleanly to `10485760` and `5`.

### Service Management Commands

```bash
systemctl --user status ml-os-collector.service
systemctl --user start ml-os-collector.service
systemctl --user stop ml-os-collector.service
systemctl --user restart ml-os-collector.service

journalctl --user -u ml-os-collector.service -n 100 --no-pager
journalctl --user -u ml-os-collector.service -f

loginctl show-user "$USER" -p Linger
```

Install / uninstall scripts:

```bash
./scripts/install_service.sh
./scripts/uninstall_service.sh
```

### Verified vs. Unverified Service Behaviour

- **Verified:** Manual start, `Linger=yes`, `systemd-analyze --user verify`, single-process enforcement and lock rejection (`exit 1`), automatic restart after `SIGKILL` (`RestartSec=10`, `NRestarts=1`, crashed session recovered as `interrupted`), graceful `SIGTERM` stop (`ExecMainStatus=0`, session closed as `stopped`), journald + file logging, and bounded log rotation in tests.
- **Not yet verified:** Actual startup after laptop **reboot**, continuation after full graphical **logout**, and resume after laptop **suspend/resume**. Do not assume these three scenarios are verified until tested manually on the host.

---

## 10. Development and Operational Commands

### Project setup

```bash
cd ~/Desktop/ML_OS
source .venv/bin/activate
```

### Run collector manually (development only)

```bash
python -m collector.main
```

> Do **not** run `python -m collector.main` against `data/telemetry.db` while `ml-os-collector.service` is active; the `fcntl.flock` lock will reject it with exit code `1`. For isolated development runs, pass `--db-path /tmp/dev.db --log-file /tmp/dev.log`.

### Run tests

```bash
.venv/bin/python -m pytest -v
```

### Verify telemetry database (read-only)

```bash
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db --json
.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db --strict
```

### Check Git status

```bash
git status
```

### Quick read-only SQLite inspection

```bash
.venv/bin/python -c '
import sqlite3
conn = sqlite3.connect("file:data/telemetry.db?mode=ro", uri=True)
print("schema:", conn.execute("PRAGMA user_version").fetchone()[0])
print("sessions:", conn.execute("SELECT session_id, status, started_at, ended_at FROM collector_sessions ORDER BY session_id DESC LIMIT 10").fetchall())
print("new_snapshots:", conn.execute("SELECT COUNT(*) FROM process_snapshots WHERE legacy_sample_id IS NULL").fetchone()[0])
conn.close()
'
```

### Troubleshooting

- **Service stuck in failed state after crash loop:** Inspect `journalctl --user -u ml-os-collector.service -n 50 --no-pager`, resolve the issue, then run `systemctl --user reset-failed ml-os-collector.service && systemctl --user start ml-os-collector.service`.
- **Database locked error:** Confirm only one collector process is running (`pgrep -af collector.main`). Read-only queries should use `?mode=ro` URI and `PRAGMA query_only = ON`.
- **Log rotation troubleshooting:** Check `logging.max_bytes` and `logging.backup_count` in `config/collector.json` and confirm `ls -lh data/collector.log*`.

---

## 11. Git and Data Management

- **Committed to Git:** Source code (`collector/`), configuration (`config/collector.json`), scripts (`scripts/`), tests (`tests/`), docs (`README.md`, `docs/PROJECT_CONTEXT.md`), `requirement.txt`, `.gitignore`, and `data/.gitkeep`.
- **Excluded from Git (via `.gitignore`):** `.venv/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `data/*` (except `data/.gitkeep`), `.ipynb_checkpoints/`, `.env`.
- **Why local data stays out of Git:** Telemetry databases grow continuously and are binary SQLite files; logs, backups, and virtual environments are machine-specific and bloat repository history.
- **Repository state (verified during Phase 1.10):** Branch `main` tracking `origin/main`; latest commit before Phase 1.9/1.10 changes was `c0eea1c ("finishing up")`.
- **Recommended commit practice:** Review `git status` and `git diff` before every commit; never stage databases, backups, logs, or secrets/tokens.
- **Safe backups:** Use Python's `sqlite3.Connection.backup()` (as in `scripts/install_service.sh`) so WAL-mode databases are backed up consistently without stopping the collector.

---

## 12. Current Implementation Status

### Completed

- Phase 1 telemetry collector and all 6 metric modules (`cpu`, `memory`, `disk`, `network`, `process`, `thermal`).
- SQLite storage with WAL mode, foreign-key enforcement, batch commits, and savepoint-protected snapshot inserts.
- Schema versioning (`PRAGMA user_version = 2`), lossless `v0 → v1` migration preserving legacy `process_samples`, and transactional `v1 → v2` migration persisting all 12 previously unstored system telemetry fields (38 metric columns in `system_samples`).
- Independent 5-second `process_snapshots` / `process_observations` architecture with `(pid, process_start_time)` identity.
- Non-drifting `time.monotonic()` scheduler, exclusive `fcntl.flock` locking, abandoned session recovery, and graceful `SIGINT`/`SIGTERM` shutdown.
- Read-only verification utility (`scripts/verify_telemetry.py`).
- Native systemd user service (`ml-os-collector.service`) with `install_service.sh`, `uninstall_service.sh`, lingering enabled, verified `SIGKILL` crash recovery, and graceful stop.
- Bounded rotating file logging (`RotatingFileHandler`, 10 MB × 5 backups, configurable and validated via `config/collector.json`) alongside journald logging.
- Automated test suite: **46 passed in 1.05s** (`.venv/bin/python -m pytest -v` covering all 6 collectors, storage, `v0→v1→v2` and `v1→v2` migrations, rollback atomicity, idempotency, FK cascade, scheduler/lifecycle/locking, verifier, and log rotation/config validation).
- Project documentation (`docs/PROJECT_CONTEXT.md` and concise `README.md`).

### Pending

- Manual verification of service startup after **reboot**, continuation after **logout**, and resume after **suspend/resume**.
- Extended real-world natural workload collection (e.g., 7-day initial baseline dataset).
- Phase 2 data quality audit and statistical baseline analysis.
- Phases 3–6 (feature engineering, classical ML, recommendation engine, controlled evaluation).

---

## 13. Future Roadmap (Planned — Not Yet Implemented)

- **Phase 2 — Telemetry Data Quality and Baseline Analysis:** Dataset inspection, missing-value analysis, duplicate detection, sampling consistency checks, outlier analysis, workload segmentation, statistical baselines, correlation analysis, and an initial 7-day natural workload collection period.
- **Phase 3 — Feature Engineering:** CPU utilisation features, memory pressure features, derived disk I/O rates, derived network rates, process-level aggregates/churn features, temporal and rolling-window features, and workload classification.
- **Phase 4 — Classical ML:** Linear Regression / Ridge, Random Forest, Gradient Boosting / XGBoost, Isolation Forest, and statistical forecasting baselines. Introduce more complex models only when justified by baseline comparisons.
- **Phase 5 — Recommendation Engine:** Bottleneck detection, recommendation generation, human-readable explanations, confidence estimation, and recommendation history (recommendations only; no autonomous changes).
- **Phase 6 — Controlled Evaluation:** Controlled repeatable workloads, baseline comparisons, before/after measurements, performance metrics, and reproducible experiment records.
- **Future Research Directions:** Time-series models, deep learning where justified, reinforcement learning only if problem structure and safety requirements warrant it, deeper Linux integration, and potential C components for low-level performance-sensitive collection.

---

## 14. Known Limitations and Risks

- **Unprivileged process visibility:** Running as a normal user rather than `root` causes kernel-restricted or other-user process metadata to raise `AccessDenied` and be skipped.
- **Transient process races:** Short-lived processes disappearing mid-scan raise `NoSuchProcess` / `ZombieProcess` and are skipped (counted at `DEBUG` level).
- **First-sample process `cpu_percent`:** `psutil.Process.cpu_percent(interval=None)` reports `0.0` on a newly observed process's first sample because two observations are required to compute CPU delta.
- **Historical NULLs from pre-v2 sessions:** All 147 historical `system_samples` from Session 5 have `NULL` for `cpu_load_1m/5m/15m` and `process_count`, and its migrated `process_snapshots` (`legacy_sample_id IS NOT NULL`) reflect the pre-v1 2-second duplication behaviour. All 623 pre-v2 `system_samples` (Sessions 5–10) have `NULL` for the 12 columns added in schema v2; historical values were not reconstructed.
- **Static hardware fields repeated per sample:** `logical_cores` and `physical_cores` are static hardware properties stored on each `system_samples` row for simplicity and self-contained sample rows.
- **`sensors_available` encoded implicitly:** `thermal.py` returns `sensors_available`, which is represented losslessly by `system_samples.thermal_json IS NOT NULL` rather than a redundant boolean column.
- **Missing thermal sensors:** Systems/VMs without exposed thermal sysfs sensors record `NULL` in `thermal_json`.
- **SQLite `UNIQUE` with `NULL` `process_start_time`:** SQLite treats `NULL != NULL` in table `UNIQUE` constraints; Python-side deduplication prevents duplicate inserts and `verify_telemetry.py` checks with `COALESCE(process_start_time, -1.0)`.
- **Legacy archive footprint:** Retaining `process_samples` alongside migrated `process_observations` duplicates the 53,065 legacy rows once (~4–5 MB).
- **Unbounded log history before Phase 1.10:** Prior to Phase 1.10, `data/collector.log` used a plain `FileHandler`; Phase 1.10 replaces it with `RotatingFileHandler` (10 MB × 5 backups).
- **Unverified host power/session transitions:** Reboot, logout, and suspend/resume behaviour are configured but have not yet been empirically tested.
- **Single-collector SQLite scaling:** SQLite in WAL mode is well suited for the current single-laptop collector, but multi-host aggregation or very high-frequency ingestion would eventually warrant a time-series or analytical store (e.g., DuckDB/Parquet exports for analysis).

---

## 15. How to Resume ML-OS Development

When returning to ML-OS in a future session (human developer or AI assistant), follow this order:

1. Read `docs/PROJECT_CONTEXT.md` (this file).
2. Read `README.md`.
3. Inspect `config/collector.json`.
4. Inspect `collector/main.py`.
5. Inspect `collector/storage/schema.sql`.
6. Inspect the metric modules in `collector/metrics/`.
7. Inspect `git status` (and recent `git log -n 5 --oneline`).
8. Check systemd service status: `systemctl --user status ml-os-collector.service`.
9. Run the test suite: `.venv/bin/python -m pytest -v`.
10. Verify telemetry database state: `.venv/bin/python -m scripts.verify_telemetry --db data/telemetry.db`.

### Explicit Safety Warnings

- **Do not reset, drop, or recreate `data/telemetry.db`.**
- **Do not run a second collector** against `data/telemetry.db` while the systemd service is active.
- **Do not train ML models** before completing Phase 2 data quality assessment and statistical baselines.
- **Do not modify Linux resource policies or system settings automatically.**
- **Do not assume planned roadmap functionality is already implemented.**
- **Preserve all existing telemetry, backups, logs, and research data.**
