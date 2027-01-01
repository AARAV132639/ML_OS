
from collector.metrics.network import collect_network_metrics


def test_network_metrics():
    metrics = collect_network_metrics()

    assert metrics["network_bytes_sent"] >= 0
    assert metrics["network_bytes_recv"] >= 0
    assert metrics["network_packets_sent"] >= 0
    assert metrics["network_packets_recv"] >= 0
