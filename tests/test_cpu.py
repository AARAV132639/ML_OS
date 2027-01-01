import psutil

from collector.metrics.cpu import collect_cpu_metrics


def test_cpu_metrics():
    metrics = collect_cpu_metrics()

    assert 0 <= metrics["cpu_percent"] <= 100
    assert metrics["logical_cores"] >= 1
    assert "physical_cores" in metrics
    assert len(metrics["per_core_percent"]) >= 1
    if metrics["load_1m"] is not None:
        assert metrics["load_1m"] >= 0


def test_cpu_metrics_handles_unavailable_freq_and_load(monkeypatch):
    monkeypatch.setattr(psutil, "cpu_freq", lambda: None)

    def _raise_os_error():
        raise OSError("loadavg unavailable")

    monkeypatch.setattr(psutil, "getloadavg", _raise_os_error)

    metrics = collect_cpu_metrics()

    assert metrics["cpu_frequency_mhz"] is None
    assert metrics["load_1m"] is None
    assert metrics["load_5m"] is None
    assert metrics["load_15m"] is None
