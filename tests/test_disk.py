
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
