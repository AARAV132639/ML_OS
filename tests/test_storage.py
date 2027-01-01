import json
import sqlite3

import pytest

from collector.storage import database as db_module
from collector.storage.database import (
    CURRENT_SCHEMA_VERSION,
    V2_SYSTEM_SAMPLE_COLUMNS,
    TelemetryDatabase,
)


def _sample_metrics(**overrides):
    data = {
        "timestamp_utc": "2027-01-01T12:00:00+00:00",
        "monotonic_ns": 1_000_000_000,
        "cpu_percent": 25.5,
        "cpu_frequency_mhz": 3200.0,
        "cpu_load_1m": 1.1,
        "cpu_load_5m": 0.9,
        "cpu_load_15m": 0.7,
        "logical_cores": 12,
        "physical_cores": 6,
        "memory_total": 8_000_000_000,
        "memory_available": 4_000_000_000,
        "memory_used": 4_000_000_000,
        "memory_percent": 50.0,
        "memory_cached": 1_200_000_000,
        "memory_buffers": 300_000_000,
        "swap_total": 2_000_000_000,
        "swap_used": 100_000_000,
        "swap_free": 1_900_000_000,
        "swap_percent": 5.0,
        "cpu_per_core_json": [10.0, 41.0],
        "thermal_json": None,
        "disk_total": 100_000_000_000,
        "disk_used": 50_000_000_000,
        "disk_free": 50_000_000_000,
        "disk_percent": 50.0,
        "disk_read_bytes": 1000,
        "disk_write_bytes": 2000,
        "disk_read_count": 10,
        "disk_write_count": 20,
        "disk_read_time_ms": 123,
        "disk_write_time_ms": 456,
        "network_bytes_sent": 500,
        "network_bytes_recv": 1500,
        "network_packets_sent": 5,
        "network_packets_recv": 15,
        "network_errors_in": 1,
        "network_errors_out": 2,
        "network_drops_in": 3,
        "network_drops_out": 4,
        "process_count": 2,
    }
    data.update(overrides)
    return data


def test_database_initialization(tmp_path):
    db_path = tmp_path / "test.db"

    with TelemetryDatabase(db_path) as db:
        tables = {
            row[0]
            for row in db.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

        assert "collector_sessions" in tables
        assert "system_samples" in tables
        assert "process_samples" in tables
        assert "process_snapshots" in tables
        assert "process_observations" in tables

        assert db.get_schema_version() == CURRENT_SCHEMA_VERSION == 2
        assert db.connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"

        cols = {
            row[1]
            for row in db.connection.execute("PRAGMA table_info(system_samples)").fetchall()
        }
        for col_name, _ in V2_SYSTEM_SAMPLE_COLUMNS:
            assert col_name in cols


def test_session_lifecycle_and_interrupted_recovery(tmp_path):
    with TelemetryDatabase(tmp_path / "test.db") as db:
        s1 = db.create_session("2027-01-01T12:00:00+00:00", "{}")
        s2 = db.create_session("2027-01-01T12:01:00+00:00", "{}")
        s3 = db.create_session("2027-01-01T12:02:00+00:00", "{}")

        db.close_session(s1, "2027-01-01T12:00:10+00:00", "stopped")

        # Exclude s3 as if it were an active session.
        marked = db.mark_interrupted_sessions(exclude_session_ids={s3})
        assert marked == 1

        statuses = dict(
            db.connection.execute(
                "SELECT session_id, status FROM collector_sessions"
            ).fetchall()
        )
        assert statuses == {s1: "stopped", s2: "interrupted", s3: "running"}

        db.close_session(s3, "2027-01-01T12:03:00+00:00", "failed")
        with pytest.raises(ValueError):
            db.close_session(s3, "2027-01-01T12:03:00+00:00", "unknown")


def test_system_sample_insertion_and_json_serialization(tmp_path):
    with TelemetryDatabase(tmp_path / "test.db") as db:
        sid = db.create_session("2027-01-01T12:00:00+00:00", "{}")
        sample_id = db.insert_system_sample(
            sid,
            _sample_metrics(thermal_json={"k10temp": [{"label": "Tctl", "current_celsius": 45.0}]}),
        )
        # Verify fallback mapping for raw load_* keys and pre-serialized JSON string.
        sample_id_2 = db.insert_system_sample(
            sid,
            {
                "timestamp_utc": "2027-01-01T12:00:02+00:00",
                "monotonic_ns": 3_000_000_000,
                "cpu_percent": 10.0,
                "load_1m": 0.5,
                "load_5m": 0.4,
                "load_15m": 0.3,
                "per_core_percent": [10.0],
                "thermal_json": json.dumps({"nvme": []}),
                "process_count": 5,
            },
        )
        db.commit()

        row1 = db.connection.execute(
            """
            SELECT cpu_load_1m, cpu_load_5m, cpu_load_15m,
                   cpu_per_core_json, thermal_json, process_count,
                   logical_cores, physical_cores,
                   memory_cached, memory_buffers, swap_free,
                   disk_free, disk_read_time_ms, disk_write_time_ms,
                   network_errors_in, network_errors_out,
                   network_drops_in, network_drops_out
            FROM system_samples WHERE sample_id = ?
            """,
            (sample_id,),
        ).fetchone()
        assert row1[0:3] == (1.1, 0.9, 0.7)
        assert json.loads(row1[3]) == [10.0, 41.0]
        assert json.loads(row1[4]) == {"k10temp": [{"label": "Tctl", "current_celsius": 45.0}]}
        assert row1[5] == 2
        assert row1[6:] == (
            12,
            6,
            1_200_000_000,
            300_000_000,
            1_900_000_000,
            50_000_000_000,
            123,
            456,
            1,
            2,
            3,
            4,
        )

        # Missing optional values remain SQL NULL (never zero).
        row2 = db.connection.execute(
            """
            SELECT cpu_load_1m, cpu_per_core_json, thermal_json, process_count,
                   logical_cores, physical_cores,
                   memory_cached, memory_buffers, swap_free,
                   disk_free, disk_read_time_ms, disk_write_time_ms,
                   network_errors_in, network_errors_out,
                   network_drops_in, network_drops_out
            FROM system_samples WHERE sample_id = ?
            """,
            (sample_id_2,),
        ).fetchone()
        assert row2[0] == 0.5
        assert json.loads(row2[1]) == [10.0]
        assert json.loads(row2[2]) == {"nvme": []}
        assert row2[3] == 5
        assert all(value is None for value in row2[4:])


def test_process_snapshot_insertion_dedup_and_fk_cascade(tmp_path):
    with TelemetryDatabase(tmp_path / "test.db") as db:
        sid = db.create_session("2027-01-01T12:00:00+00:00", "{}")

        snap_id = db.insert_process_snapshot(
            session_id=sid,
            timestamp_utc="2027-01-01T12:00:05+00:00",
            monotonic_ns=5_000_000_000,
            processes=[
                {
                    "pid": 42,
                    "name": "proc-a",
                    "start_time": 100.0,
                    "cpu_percent": 1.0,
                    "memory_rss": 1024,
                    "memory_vms": 2048,
                    "num_threads": 2,
                    "status": "sleeping",
                },
                # Duplicate identity within same snapshot -> deduplicated.
                {
                    "pid": 42,
                    "name": "proc-a",
                    "start_time": 100.0,
                    "cpu_percent": 2.0,
                    "memory_rss": 1024,
                    "memory_vms": 2048,
                    "num_threads": 2,
                    "status": "sleeping",
                },
                # PID reuse with distinct start_time -> retained.
                {
                    "pid": 42,
                    "name": "proc-b",
                    "start_time": 200.0,
                    "cpu_percent": 0.0,
                    "memory_rss": 512,
                    "memory_vms": 1024,
                    "num_threads": 1,
                    "status": "running",
                },
            ],
        )
        db.commit()

        snap = db.connection.execute(
            "SELECT session_id, process_count, legacy_sample_id FROM process_snapshots WHERE snapshot_id = ?",
            (snap_id,),
        ).fetchone()
        assert snap == (sid, 2, None)

        obs_count = db.connection.execute(
            "SELECT COUNT(*) FROM process_observations WHERE snapshot_id = ?",
            (snap_id,),
        ).fetchone()[0]
        assert obs_count == 2

        # Foreign-key integrity rejects invalid session_id.
        with pytest.raises(sqlite3.IntegrityError):
            db.insert_system_sample(9999, _sample_metrics())

        # Deleting snapshot cascades to process_observations.
        db.connection.execute(
            "DELETE FROM process_snapshots WHERE snapshot_id = ?",
            (snap_id,),
        )
        db.commit()
        assert (
            db.connection.execute(
                "SELECT COUNT(*) FROM process_observations WHERE snapshot_id = ?",
                (snap_id,),
            ).fetchone()[0]
            == 0
        )


def test_schema_migration_from_v0_preserves_historical_data(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE collector_sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            status TEXT NOT NULL,
            configuration TEXT
        );
        CREATE TABLE system_samples (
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
            FOREIGN KEY (session_id) REFERENCES collector_sessions(session_id)
        );
        CREATE TABLE process_samples (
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
            FOREIGN KEY (sample_id) REFERENCES system_samples(sample_id) ON DELETE CASCADE
        );
        INSERT INTO collector_sessions (session_id, started_at, ended_at, status, configuration)
        VALUES (5, '2027-01-01T12:00:00+00:00', '2027-01-01T12:05:00+00:00', 'stopped', '{}');
        INSERT INTO system_samples (sample_id, session_id, timestamp_utc, monotonic_ns, cpu_percent)
        VALUES (1, 5, '2027-01-01T12:00:02+00:00', 1000, 12.5);
        INSERT INTO process_samples (sample_id, pid, process_name, process_start_time, cpu_percent, memory_rss, memory_vms, num_threads, status)
        VALUES (1, 1, 'systemd', 10.0, 0.0, 1000, 2000, 1, 'sleeping'),
               (1, 2, 'kthreadd', 10.0, 0.0, 0, 0, 1, 'sleeping');
        """
    )
    conn.commit()
    conn.close()

    with TelemetryDatabase(db_path) as db:
        assert db.get_schema_version() == 2
        assert db.connection.execute("SELECT COUNT(*) FROM collector_sessions").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM system_samples").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM process_samples").fetchone()[0] == 2
        assert db.connection.execute("SELECT COUNT(*) FROM process_snapshots").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM process_observations").fetchone()[0] == 2
        assert db.connection.execute("PRAGMA foreign_key_check").fetchall() == []

        # Historical rows retain NULL for newly added v2 columns.
        v2_cols = ", ".join(name for name, _ in V2_SYSTEM_SAMPLE_COLUMNS)
        hist_row = db.connection.execute(
            f"SELECT {v2_cols} FROM system_samples WHERE sample_id = 1"
        ).fetchone()
        assert all(val is None for val in hist_row)

    # Re-opening must be idempotent.
    with TelemetryDatabase(db_path) as db:
        assert db.get_schema_version() == 2
        assert db.connection.execute("SELECT COUNT(*) FROM process_snapshots").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM process_observations").fetchone()[0] == 2


def test_schema_migration_from_v1_to_v2_preserves_historical_data(tmp_path):
    db_path = tmp_path / "v1.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE collector_sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            status TEXT NOT NULL,
            configuration TEXT
        );
        CREATE TABLE system_samples (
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
            FOREIGN KEY (session_id) REFERENCES collector_sessions(session_id)
        );
        CREATE TABLE process_samples (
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
            FOREIGN KEY (sample_id) REFERENCES system_samples(sample_id) ON DELETE CASCADE
        );
        CREATE TABLE process_snapshots (
            snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            timestamp_utc TEXT NOT NULL,
            monotonic_ns INTEGER NOT NULL,
            process_count INTEGER NOT NULL,
            legacy_sample_id INTEGER UNIQUE,
            FOREIGN KEY (session_id) REFERENCES collector_sessions(session_id),
            FOREIGN KEY (legacy_sample_id) REFERENCES system_samples(sample_id)
        );
        CREATE TABLE process_observations (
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
            FOREIGN KEY (snapshot_id) REFERENCES process_snapshots(snapshot_id) ON DELETE CASCADE
        );
        INSERT INTO collector_sessions (session_id, started_at, ended_at, status, configuration)
        VALUES (6, '2027-01-01T13:00:00+00:00', '2027-01-01T13:05:00+00:00', 'stopped', '{}');
        INSERT INTO system_samples (sample_id, session_id, timestamp_utc, monotonic_ns, cpu_percent, cpu_load_1m, process_count)
        VALUES (10, 6, '2027-01-01T13:00:02+00:00', 2000, 18.0, 0.75, 1);
        INSERT INTO process_snapshots (snapshot_id, session_id, timestamp_utc, monotonic_ns, process_count, legacy_sample_id)
        VALUES (1, 6, '2027-01-01T13:00:02+00:00', 2000, 1, NULL);
        INSERT INTO process_observations (snapshot_id, pid, process_name, process_start_time, cpu_percent, memory_rss, memory_vms, num_threads, status)
        VALUES (1, 100, 'python', 50.0, 1.5, 4096, 8192, 2, 'running');
        PRAGMA user_version = 1;
        """
    )
    conn.commit()
    conn.close()

    with TelemetryDatabase(db_path) as db:
        assert db.get_schema_version() == 2
        assert db.connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.connection.execute("SELECT COUNT(*) FROM collector_sessions").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM system_samples").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM process_snapshots").fetchone()[0] == 1
        assert db.connection.execute("SELECT COUNT(*) FROM process_observations").fetchone()[0] == 1

        v2_cols = ", ".join(name for name, _ in V2_SYSTEM_SAMPLE_COLUMNS)
        old_vals = db.connection.execute(
            f"SELECT {v2_cols} FROM system_samples WHERE sample_id = 10"
        ).fetchone()
        assert all(val is None for val in old_vals)

        # New insert populates all 12 new columns alongside existing data.
        new_sid = db.create_session("2027-01-01T14:00:00+00:00", "{}")
        new_id = db.insert_system_sample(new_sid, _sample_metrics())
        db.commit()
        new_vals = db.connection.execute(
            f"SELECT {v2_cols} FROM system_samples WHERE sample_id = ?",
            (new_id,),
        ).fetchone()
        assert all(val is not None for val in new_vals)


def test_failed_v1_to_v2_migration_rolls_back_atomically(tmp_path, monkeypatch):
    db_path = tmp_path / "v1_fail.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE collector_sessions (
            session_id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT NOT NULL,
            ended_at TEXT,
            status TEXT NOT NULL,
            configuration TEXT
        );
        CREATE TABLE system_samples (
            sample_id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            timestamp_utc TEXT NOT NULL,
            monotonic_ns INTEGER NOT NULL,
            cpu_percent REAL,
            FOREIGN KEY (session_id) REFERENCES collector_sessions(session_id)
        );
        PRAGMA user_version = 1;
        """
    )
    conn.commit()
    conn.close()

    # Inject invalid SQL after a valid column to force mid-migration failure.
    monkeypatch.setattr(
        db_module,
        "V2_SYSTEM_SAMPLE_COLUMNS",
        (("logical_cores", "INTEGER"), ("bad col; --", "INVALID SQL SYNTAX ((")),
    )

    with pytest.raises(sqlite3.OperationalError):
        TelemetryDatabase(db_path)

    # Confirm schema version stayed at 1 and logical_cores was rolled back.
    conn = sqlite3.connect(db_path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        cols = {row[1] for row in conn.execute("PRAGMA table_info(system_samples)").fetchall()}
        assert version == 1
        assert "logical_cores" not in cols
    finally:
        conn.close()


def test_newer_schema_version_rejected(tmp_path):
    db_path = tmp_path / "future.db"
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA user_version = 99")
    conn.commit()
    conn.close()

    with pytest.raises(RuntimeError, match="newer than supported"):
        TelemetryDatabase(db_path)
