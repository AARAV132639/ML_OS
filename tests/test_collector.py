import json
import sqlite3
import threading
import time

import pytest

from collector import main as collector_main
from collector.storage.database import TelemetryDatabase
from scripts.verify_telemetry import inspect_database


def test_collect_system_snapshot_excludes_thermal_and_maps_fields(monkeypatch):
    def _fail_if_called():
        raise AssertionError("collect_thermal_metrics must not be called inside collect_system_snapshot")

    monkeypatch.setattr(collector_main, "collect_thermal_metrics", _fail_if_called)
    monkeypatch.setattr(
        collector_main,
        "collect_cpu_metrics",
        lambda: {
            "cpu_percent": 15.0,
            "per_core_percent": [10.0, 20.0],
            "cpu_frequency_mhz": 2400.0,
            "load_1m": 0.4,
            "load_5m": 0.3,
            "load_15m": 0.2,
            "logical_cores": 2,
            "physical_cores": 2,
        },
    )

    metrics = collector_main.collect_system_snapshot(
        thermal_snapshot={"sensors_available": False, "temperatures": {}},
        process_count=123,
    )

    assert metrics["cpu_load_1m"] == 0.4
    assert metrics["cpu_load_5m"] == 0.3
    assert metrics["cpu_load_15m"] == 0.2
    assert json.loads(metrics["cpu_per_core_json"]) == [10.0, 20.0]
    assert metrics["thermal_json"] is None
    assert metrics["process_count"] == 123
    assert isinstance(metrics["timestamp_utc"], str)
    assert isinstance(metrics["monotonic_ns"], int)

    metrics_with_thermal = collector_main.collect_system_snapshot(
        thermal_snapshot={
            "sensors_available": True,
            "temperatures": {"cpu": [{"label": "pkg", "current_celsius": 50.0}]},
        },
        process_count=124,
    )
    assert json.loads(metrics_with_thermal["thermal_json"]) == {
        "cpu": [{"label": "pkg", "current_celsius": 50.0}]
    }


def test_advance_schedule_no_drift_and_skips_missed_slots():
    # Normal slightly-late tick keeps original grid alignment.
    assert collector_main.advance_schedule(10.0, 2.0, 10.03) == pytest.approx(12.0)

    # Slow collection skips missed slots without burst catch-up.
    assert collector_main.advance_schedule(10.0, 2.0, 12.7) == pytest.approx(14.0)
    assert collector_main.advance_schedule(10.0, 2.0, 17.0) == pytest.approx(18.0)
    assert collector_main.advance_schedule(10.0, 2.0, 12.0) == pytest.approx(14.0)


def test_run_collector_independent_schedules_and_graceful_shutdown(tmp_path, monkeypatch):
    db_path = tmp_path / "telemetry.db"
    thermal_calls = []
    process_calls = []

    monkeypatch.setattr(
        collector_main,
        "collect_thermal_metrics",
        lambda: (thermal_calls.append(1) or {"sensors_available": False, "temperatures": {}}),
    )
    monkeypatch.setattr(
        collector_main,
        "collect_process_snapshot",
        lambda: (
            process_calls.append(1)
            or {
                "timestamp_utc": "2027-01-01T12:00:00+00:00",
                "monotonic_ns": time.monotonic_ns(),
                "process_count": 1,
                "processes": [
                    {
                        "pid": 1,
                        "name": "init",
                        "start_time": 100.0,
                        "cpu_percent": 0.0,
                        "memory_rss": 1024,
                        "memory_vms": 2048,
                        "num_threads": 1,
                        "status": "sleeping",
                    }
                ],
            }
        ),
    )

    stop_event = threading.Event()
    timer = threading.Timer(0.28, stop_event.set)
    timer.start()
    try:
        result = collector_main.run_collector(
            database_path=db_path,
            system_interval=0.05,
            process_interval=0.14,
            thermal_interval=0.50,
            batch_size=10,
            stop_event=stop_event,
        )
    finally:
        timer.cancel()

    assert result["status"] == "stopped"
    assert result["system_samples"] >= 3
    assert result["process_snapshots"] < result["system_samples"]
    assert len(thermal_calls) == 1
    assert len(process_calls) == result["process_snapshots"]

    report = inspect_database(db_path)
    assert report["schema_version"] == 2
    assert report["sessions_count"] == 1
    assert report["sessions_by_status"] == {"stopped": 1}
    assert report["running_sessions"] == []
    assert report["foreign_key_violations"] == []
    assert report["duplicate_process_observations"] == 0
    assert report["system_samples_count"] == result["system_samples"]
    assert report["process_snapshots_count"] == result["process_snapshots"]
    assert report["process_observations_count"] == result["process_snapshots"]

    # Confirm all 12 newly persisted fields are stored from real collectors.
    with TelemetryDatabase(db_path) as db:
        row = db.connection.execute(
            """
            SELECT logical_cores, physical_cores,
                   memory_cached, memory_buffers, swap_free,
                   disk_free, disk_read_time_ms, disk_write_time_ms,
                   network_errors_in, network_errors_out,
                   network_drops_in, network_drops_out
            FROM system_samples
            ORDER BY sample_id DESC
            LIMIT 1
            """
        ).fetchone()
        assert row[0] >= 1  # logical_cores
        assert row[5] >= 0  # disk_free
        assert row[8] >= 0  # network_errors_in
        assert row[9] >= 0  # network_errors_out
        assert row[10] >= 0  # network_drops_in
        assert row[11] >= 0  # network_drops_out


def test_run_collector_marks_failed_on_exception(tmp_path, monkeypatch):
    db_path = tmp_path / "fail.db"

    def _boom(**_kwargs):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(collector_main, "collect_system_snapshot", _boom)

    with pytest.raises(RuntimeError, match="simulated crash"):
        collector_main.run_collector(
            database_path=db_path,
            system_interval=0.1,
            process_interval=0.5,
            thermal_interval=1.0,
        )

    with TelemetryDatabase(db_path) as db:
        status = db.connection.execute(
            "SELECT status, ended_at FROM collector_sessions"
        ).fetchone()
        assert status[0] == "failed"
        assert status[1] is not None


def test_collector_lock_prevents_concurrent_run(tmp_path):
    db_path = tmp_path / "locked.db"

    with collector_main.acquire_collector_lock(db_path):
        with pytest.raises(collector_main.CollectorAlreadyRunningError):
            collector_main.run_collector(database_path=db_path)


def test_verify_telemetry_detects_duplicates_and_fk_violations(tmp_path):
    db_path = tmp_path / "bad.db"
    with TelemetryDatabase(db_path) as db:
        sid = db.create_session("2027-01-01T12:00:00+00:00", "{}")
        snap_id = db.insert_process_snapshot(
            sid,
            "2027-01-01T12:00:05+00:00",
            5_000_000_000,
            [{"pid": 10, "name": "a", "start_time": None, "cpu_percent": 0.0}],
        )
        # Insert a duplicate NULL start_time observation to test verification check.
        db.connection.execute(
            """
            INSERT INTO process_observations (snapshot_id, pid, process_name, process_start_time)
            VALUES (?, 10, 'a', NULL)
            """,
            (snap_id,),
        )
        # Temporarily disable FKs to inject a violation for test.
        db.connection.commit()
        db.connection.execute("PRAGMA foreign_keys = OFF")
        db.connection.execute(
            """
            INSERT INTO system_samples (session_id, timestamp_utc, monotonic_ns)
            VALUES (9999, '2027-01-01T12:00:06+00:00', 6000)
            """
        )
        db.connection.commit()

    report = inspect_database(db_path)
    assert report["duplicate_process_observations"] == 1
    assert len(report["foreign_key_violations"]) == 1
