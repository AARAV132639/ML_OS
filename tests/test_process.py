from types import SimpleNamespace

import psutil

from collector.metrics.process import (
    collect_process_metrics,
    collect_process_snapshot,
)


class _FakeProcess:
    def __init__(self, info, cpu_percent=0.0, exc=None):
        self.info = info
        self._cpu_percent = cpu_percent
        self._exc = exc

    def cpu_percent(self, interval=None):
        if self._exc is not None:
            raise self._exc
        return self._cpu_percent


def test_process_metrics():
    processes = collect_process_metrics()

    assert isinstance(processes, list)
    assert len(processes) > 0

    for process in processes:
        assert process["pid"] > 0

        if process["memory_rss"] is not None:
            assert process["memory_rss"] >= 0

        if process["num_threads"] is not None:
            assert process["num_threads"] >= 1


def test_process_snapshot_structure():
    snapshot = collect_process_snapshot()

    assert isinstance(snapshot["timestamp_utc"], str)
    assert isinstance(snapshot["monotonic_ns"], int)
    assert snapshot["process_count"] == len(snapshot["processes"])
    assert snapshot["process_count"] > 0


def test_process_metrics_handles_disappearance_access_denied_and_pid_reuse(monkeypatch):
    mem = SimpleNamespace(rss=1024, vms=2048)

    fake_procs = [
        _FakeProcess(
            {
                "pid": 100,
                "name": "worker-old",
                "create_time": 1000.0,
                "memory_info": mem,
                "num_threads": 2,
                "status": "running",
            },
            cpu_percent=1.5,
        ),
        # Duplicate exact identity should be deduplicated.
        _FakeProcess(
            {
                "pid": 100,
                "name": "worker-old",
                "create_time": 1000.0,
                "memory_info": mem,
                "num_threads": 2,
                "status": "running",
            },
            cpu_percent=2.0,
        ),
        # Same PID with different start_time represents PID reuse and must be kept.
        _FakeProcess(
            {
                "pid": 100,
                "name": "worker-new",
                "create_time": 2000.0,
                "memory_info": mem,
                "num_threads": 1,
                "status": "sleeping",
            },
            cpu_percent=0.0,
        ),
        _FakeProcess(
            {"pid": 200, "name": "gone", "create_time": 1001.0},
            exc=psutil.NoSuchProcess(200),
        ),
        _FakeProcess(
            {"pid": 201, "name": "denied", "create_time": 1002.0},
            exc=psutil.AccessDenied(201),
        ),
        _FakeProcess(
            {"pid": 202, "name": "zombie", "create_time": 1003.0},
            exc=psutil.ZombieProcess(202),
        ),
    ]

    monkeypatch.setattr(psutil, "process_iter", lambda _attrs: iter(fake_procs))

    result = collect_process_metrics()

    assert len(result) == 2
    assert {(p["pid"], p["start_time"], p["name"]) for p in result} == {
        (100, 1000.0, "worker-old"),
        (100, 2000.0, "worker-new"),
    }
