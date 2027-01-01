import logging
from typing import Any

import psutil

logger = logging.getLogger(__name__)


def collect_disk_metrics(path: str = "/") -> dict[str, Any]:
    """Collect disk capacity and cumulative I/O statistics."""
    usage = None
    try:
        usage = psutil.disk_usage(path)
    except (OSError, RuntimeError) as exc:
        logger.warning("event=disk_usage_unavailable path=%s error=%s", path, exc)

    io = None
    try:
        io = psutil.disk_io_counters()
    except (OSError, RuntimeError) as exc:
        logger.warning("event=disk_io_unavailable error=%s", exc)

    if io is None:
        logger.debug("event=disk_io_counters_empty")

    return {
        "disk_total": usage.total if usage is not None else None,
        "disk_used": usage.used if usage is not None else None,
        "disk_free": usage.free if usage is not None else None,
        "disk_percent": usage.percent if usage is not None else None,
        "disk_read_bytes": io.read_bytes if io is not None else None,
        "disk_write_bytes": io.write_bytes if io is not None else None,
        "disk_read_count": io.read_count if io is not None else None,
        "disk_write_count": io.write_count if io is not None else None,
        "disk_read_time_ms": io.read_time if io is not None else None,
        "disk_write_time_ms": io.write_time if io is not None else None,
    }
