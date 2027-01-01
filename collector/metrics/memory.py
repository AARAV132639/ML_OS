import psutil
from typing import Any


def collect_memory_metrics() -> dict[str, Any]:
    """Collect RAM and swap utilization metrics."""

    memory = psutil.virtual_memory()
    swap = psutil.swap_memory()

    return {
        "memory_total": memory.total,
        "memory_available": memory.available,
        "memory_used": memory.used,
        "memory_percent": memory.percent,
        "memory_cached": getattr(memory, "cached", None),
        "memory_buffers": getattr(memory, "buffers", None),

        "swap_total": swap.total,
        "swap_used": swap.used,
        "swap_free": swap.free,
        "swap_percent": swap.percent
    }