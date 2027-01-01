
from collector.metrics.thermal import collect_thermal_metrics


def test_thermal_metrics():
    metrics = collect_thermal_metrics()

    assert isinstance(metrics, dict)
    assert "sensors_available" in metrics
    assert "temperatures" in metrics
    assert isinstance(metrics["temperatures"], dict)

    for sensor_entries in metrics["temperatures"].values():
        for entry in sensor_entries:
            assert isinstance(
                entry["current_celsius"],
                (int, float)
            )
