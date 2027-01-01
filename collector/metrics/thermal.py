import logging
from typing import Any

import psutil

logger = logging.getLogger(__name__)


def collect_thermal_metrics() -> dict[str, Any]:
    """Collect available hardware temperature readings.

    Returns sensors_available=False and an empty temperatures dict when no
    thermal sensors are present or the platform does not expose them.
    """
    sensors_fn = getattr(psutil, "sensors_temperatures", None)
    if sensors_fn is None:
        logger.debug("event=thermal_api_unavailable")
        return {"sensors_available": False, "temperatures": {}}

    try:
        sensors = sensors_fn()
    except (AttributeError, OSError, NotImplementedError, RuntimeError) as exc:
        logger.warning("event=thermal_read_failed error=%s", exc)
        return {"sensors_available": False, "temperatures": {}}

    if not sensors:
        return {"sensors_available": False, "temperatures": {}}

    temperatures: dict[str, list[dict[str, Any]]] = {}

    for sensor_name, entries in sensors.items():
        if not entries:
            continue

        sensor_readings: list[dict[str, Any]] = []
        for entry in entries:
            sensor_readings.append({
                "label": entry.label or "unknown",
                "current_celsius": entry.current,
                "high_celsius": entry.high,
                "critical_celsius": entry.critical,
            })

        if sensor_readings:
            temperatures[sensor_name] = sensor_readings

    return {
        "sensors_available": bool(temperatures),
        "temperatures": temperatures,
    }
