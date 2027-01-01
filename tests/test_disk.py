import psutil

from collector.metrics.disk import collect_disk_metrics


def test_disk_metrics():
    metrics = collect_disk_metrics()

    assert metrics["disk_total"] > 0
    assert metrics["disk_used"] >= 0
    assert metrics["disk_free"] >= 0
    assert 0 <= metrics["disk_percent"] <= 100

    if metrics["disk_read_bytes"] is not None:
        assert metrics["disk_read_bytes"] >= 0

    if metrics["disk_write_bytes"] is not None:
        assert metrics["disk_write_bytes"] >= 0

    assert "disk_read_time_ms" in metrics
    assert "disk_write_time_ms" in metrics


def test_disk_metrics_handles_unavailable_counters(monkeypatch):
    monkeypatch.setattr(psutil, "disk_io_counters", lambda: None)

    metrics = collect_disk_metrics()

    assert metrics["disk_read_bytes"] is None
    assert metrics["disk_write_bytes"] is None
    assert metrics["disk_read_count"] is None
    assert metrics["disk_write_count"] is None
    assert metrics["disk_read_time_ms"] is None
    assert metrics["disk_write_time_ms"] is None


def test_disk_metrics_handles_usage_error(monkeypatch):
    def _raise_os_error(_path):
        raise OSError("mount unavailable")

    monkeypatch.setattr(psutil, "disk_usage", _raise_os_error)

    metrics = collect_disk_metrics("/nonexistent")

    assert metrics["disk_total"] is None
    assert metrics["disk_used"] is None
    assert metrics["disk_free"] is None
    assert metrics["disk_percent"] is None
