import psutil
from typing import Any


def collect_cpu_metrics() -> dict[str, Any]:
    """Collect CPU utilization and frequency metrics."""

    frequency = psutil.cpu_freq()

    load_1m, load_5m, load_15m = psutil.getloadavg()

    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "per_core_percent": psutil.cpu_percent(
            interval=None,
            percpu=True
        ),
        "cpu_frequency_mhz": (
            frequency.current if frequency else None
        ),
        "load_1m": load_1m,
        "load_5m": load_5m,
        "load_15m": load_15m,
        "logical_cores": psutil.cpu_count(logical=True),
        "physical_cores": psutil.cpu_count(logical=False)
    }