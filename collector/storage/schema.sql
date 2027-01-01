PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS collector_sessions (
    session_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    status TEXT NOT NULL,
    configuration TEXT
);

CREATE TABLE IF NOT EXISTS system_samples (
    sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    timestamp_utc TEXT NOT NULL,
    monotonic_ns INTEGER NOT NULL,

    cpu_percent REAL,
    cpu_frequency_mhz REAL,
    cpu_load_1m REAL,
    cpu_load_5m REAL,
    cpu_load_15m REAL,
    logical_cores INTEGER,
    physical_cores INTEGER,

    memory_total INTEGER,
    memory_available INTEGER,
    memory_used INTEGER,
    memory_percent REAL,
    memory_cached INTEGER,
    memory_buffers INTEGER,
    swap_total INTEGER,
    swap_used INTEGER,
    swap_free INTEGER,
    swap_percent REAL,

    cpu_per_core_json TEXT,
    thermal_json TEXT,

    disk_total INTEGER,
    disk_used INTEGER,
    disk_free INTEGER,
    disk_percent REAL,
    disk_read_bytes INTEGER,
    disk_write_bytes INTEGER,
    disk_read_count INTEGER,
    disk_write_count INTEGER,
    disk_read_time_ms INTEGER,
    disk_write_time_ms INTEGER,

    network_bytes_sent INTEGER,
    network_bytes_recv INTEGER,
    network_packets_sent INTEGER,
    network_packets_recv INTEGER,
    network_errors_in INTEGER,
    network_errors_out INTEGER,
    network_drops_in INTEGER,
    network_drops_out INTEGER,

    process_count INTEGER,

    FOREIGN KEY (session_id)
        REFERENCES collector_sessions(session_id)
);

-- Legacy table retained for zero-loss preservation of pre-v1 historical records.
-- New process observations are stored independently in process_snapshots and
-- process_observations.
CREATE TABLE IF NOT EXISTS process_samples (
    process_sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER NOT NULL,

    pid INTEGER NOT NULL,
    process_name TEXT,
    process_start_time REAL,

    cpu_percent REAL,
    memory_rss INTEGER,
    memory_vms INTEGER,
    num_threads INTEGER,
    status TEXT,

    FOREIGN KEY (sample_id)
        REFERENCES system_samples(sample_id)
        ON DELETE CASCADE
);

-- Schema v1: independent process snapshots associated with a session.
CREATE TABLE IF NOT EXISTS process_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    timestamp_utc TEXT NOT NULL,
    monotonic_ns INTEGER NOT NULL,
    process_count INTEGER NOT NULL,
    legacy_sample_id INTEGER UNIQUE,

    FOREIGN KEY (session_id)
        REFERENCES collector_sessions(session_id),
    FOREIGN KEY (legacy_sample_id)
        REFERENCES system_samples(sample_id)
);

CREATE TABLE IF NOT EXISTS process_observations (
    observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id INTEGER NOT NULL,

    pid INTEGER NOT NULL,
    process_name TEXT,
    process_start_time REAL,

    cpu_percent REAL,
    memory_rss INTEGER,
    memory_vms INTEGER,
    num_threads INTEGER,
    status TEXT,

    UNIQUE (snapshot_id, pid, process_start_time),

    FOREIGN KEY (snapshot_id)
        REFERENCES process_snapshots(snapshot_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_system_timestamp
ON system_samples(timestamp_utc);

CREATE INDEX IF NOT EXISTS idx_system_session
ON system_samples(session_id);

CREATE INDEX IF NOT EXISTS idx_process_sample
ON process_samples(sample_id);

CREATE INDEX IF NOT EXISTS idx_process_identity
ON process_samples(pid, process_start_time);

CREATE INDEX IF NOT EXISTS idx_process_snapshot_session
ON process_snapshots(session_id);

CREATE INDEX IF NOT EXISTS idx_process_snapshot_timestamp
ON process_snapshots(timestamp_utc);

CREATE INDEX IF NOT EXISTS idx_process_obs_snapshot
ON process_observations(snapshot_id);

CREATE INDEX IF NOT EXISTS idx_process_obs_identity
ON process_observations(pid, process_start_time);
