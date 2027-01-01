
import psutil
from typing import Any


def collect_thermal_metrics() -> dict[str, Any]:
    """Collect available hardware temperature readings."""

    sensors = psutil.sensors_temperatures()

    temperatures = {}

    for sensor_name, entries in sensors.items():
        temperatures[sensor_name] = []

        for entry in entries:
            temperatures[sensor_name].append({
                "label": entry.label or "unknown",
                "current_celsius": entry.current,
                "high_celsius": entry.high,
                "critical_celsius": entry.critical,
            })

    return {
        "sensors_available": bool(temperatures),
        "temperatures": temperatures,
    }
