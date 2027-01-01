import psutil

from collector.metrics.memory import collect_memory_metrics


def test_memory_metrics():
    metrics = collect_memory_metrics()

    assert metrics["memory_total"] > 0
    assert metrics["memory_available"] >= 0
    assert metrics["memory_used"] >= 0
    assert 0 <= metrics["memory_percent"] <= 100
    assert "memory_cached" in metrics
    assert "memory_buffers" in metrics

    assert metrics["swap_total"] >= 0
    assert metrics["swap_used"] >= 0
    assert metrics["swap_free"] >= 0
    assert 0 <= metrics["swap_percent"] <= 100


def test_memory_metrics_handles_swap_failure(monkeypatch):
    def _raise_os_error():
        raise OSError("swap unavailable")

    monkeypatch.setattr(psutil, "swap_memory", _raise_os_error)

    metrics = collect_memory_metrics()

    assert metrics["memory_total"] > 0
    assert metrics["swap_total"] is None
    assert metrics["swap_used"] is None
    assert metrics["swap_free"] is None
    assert metrics["swap_percent"] is None
