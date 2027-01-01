from collector.metrics.cpu import collect_cpu_metrics


def test_cpu_metrics():
    metrics = collect_cpu_metrics()

    assert 0 <= metrics["cpu_percent"] <= 100
    assert metrics["logical_cores"] >= 1
    assert len(metrics["per_core_percent"]) >= 1
    assert metrics["load_1m"] >= 0