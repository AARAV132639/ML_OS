import logging
from typing import Any

import psutil

logger = logging.getLogger(__name__)


def collect_cpu_metrics() -> dict[str, Any]:
    """Collect CPU utilization, frequency, and load average metrics."""
    frequency_mhz = None
    try:
        frequency = psutil.cpu_freq()
        if frequency is not None:
            frequency_mhz = frequency.current
    except (OSError, NotImplementedError, RuntimeError) as exc:
        logger.warning("event=cpu_freq_unavailable error=%s", exc)

    load_1m = None
    load_5m = None
    load_15m = None
    try:
        load_1m, load_5m, load_15m = psutil.getloadavg()
    except (AttributeError, OSError, NotImplementedError) as exc:
        logger.warning("event=cpu_loadavg_unavailable error=%s", exc)

    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "per_core_percent": psutil.cpu_percent(interval=None, percpu=True),
        "cpu_frequency_mhz": frequency_mhz,
        "load_1m": load_1m,
        "load_5m": load_5m,
        "load_15m": load_15m,
        "logical_cores": psutil.cpu_count(logical=True),
        "physical_cores": psutil.cpu_count(logical=False),
    }
