
import psutil
from typing import Any


def collect_disk_metrics(path: str = "/") -> dict[str, Any]:
    """Collect disk capacity and cumulative I/O statistics."""

    usage = psutil.disk_usage(path)
    io = psutil.disk_io_counters()

    return {
        "disk_total": usage.total,
        "disk_used": usage.used,
        "disk_free": usage.free,
        "disk_percent": usage.percent,

        "disk_read_bytes": io.read_bytes if io else None,
        "disk_write_bytes": io.write_bytes if io else None,
        "disk_read_count": io.read_count if io else None,
        "disk_write_count": io.write_count if io else None,
        "disk_read_time_ms": io.read_time if io else None,
        "disk_write_time_ms": io.write_time if io else None,
    }
