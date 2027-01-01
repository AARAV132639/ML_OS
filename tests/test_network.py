import psutil

from collector.metrics.network import collect_network_metrics


def test_network_metrics():
    metrics = collect_network_metrics()

    assert metrics["network_bytes_sent"] >= 0
    assert metrics["network_bytes_recv"] >= 0
    assert metrics["network_packets_sent"] >= 0
    assert metrics["network_packets_recv"] >= 0
    assert "network_errors_in" in metrics
    assert "network_errors_out" in metrics
    assert "network_drops_in" in metrics
    assert "network_drops_out" in metrics


def test_network_metrics_handles_none_counters(monkeypatch):
    monkeypatch.setattr(psutil, "net_io_counters", lambda pernic=False: None)

    metrics = collect_network_metrics()

    for value in metrics.values():
        assert value is None


def test_network_metrics_handles_os_error(monkeypatch):
    def _raise_os_error(pernic=False):
        raise OSError("net counters unavailable")

    monkeypatch.setattr(psutil, "net_io_counters", _raise_os_error)

    metrics = collect_network_metrics()

    for value in metrics.values():
        assert value is None
