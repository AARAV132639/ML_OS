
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

    memory_total INTEGER,
    memory_available INTEGER,
    memory_used INTEGER,
    memory_percent REAL,
    swap_total INTEGER,
    swap_used INTEGER,
    swap_percent REAL,

    cpu_per_core_json TEXT,
    thermal_json TEXT,

    disk_total INTEGER,
    disk_used INTEGER,
    disk_percent REAL,
    disk_read_bytes INTEGER,
    disk_write_bytes INTEGER,
    disk_read_count INTEGER,
    disk_write_count INTEGER,

    network_bytes_sent INTEGER,
    network_bytes_recv INTEGER,
    network_packets_sent INTEGER,
    network_packets_recv INTEGER,

    process_count INTEGER,

    FOREIGN KEY (session_id)
        REFERENCES collector_sessions(session_id)
);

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

CREATE INDEX IF NOT EXISTS idx_system_timestamp
ON system_samples(timestamp_utc);

CREATE INDEX IF NOT EXISTS idx_system_session
ON system_samples(session_id);

CREATE INDEX IF NOT EXISTS idx_process_sample
ON process_samples(sample_id);

CREATE INDEX IF NOT EXISTS idx_process_identity
ON process_samples(pid, process_start_time);
