import psutil

from collector.metrics.thermal import collect_thermal_metrics


def test_thermal_metrics():
    metrics = collect_thermal_metrics()

    assert isinstance(metrics, dict)
    assert "sensors_available" in metrics
    assert "temperatures" in metrics
    assert isinstance(metrics["temperatures"], dict)

    for sensor_entries in metrics["temperatures"].values():
        for entry in sensor_entries:
            assert isinstance(entry["current_celsius"], (int, float))


def test_thermal_metrics_handles_empty_sensors(monkeypatch):
    monkeypatch.setattr(psutil, "sensors_temperatures", lambda: {})

    metrics = collect_thermal_metrics()

    assert metrics == {"sensors_available": False, "temperatures": {}}


def test_thermal_metrics_handles_missing_api(monkeypatch):
    monkeypatch.delattr(psutil, "sensors_temperatures", raising=False)

    metrics = collect_thermal_metrics()

    assert metrics == {"sensors_available": False, "temperatures": {}}


def test_thermal_metrics_handles_os_error(monkeypatch):
    def _raise_os_error():
        raise OSError("no thermal sysfs")

    monkeypatch.setattr(psutil, "sensors_temperatures", _raise_os_error)

    metrics = collect_thermal_metrics()

    assert metrics == {"sensors_available": False, "temperatures": {}}
