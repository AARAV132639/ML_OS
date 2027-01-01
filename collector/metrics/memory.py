import logging
from typing import Any

import psutil

logger = logging.getLogger(__name__)


def collect_memory_metrics() -> dict[str, Any]:
    """Collect RAM and swap utilization metrics."""
    memory = None
    try:
        memory = psutil.virtual_memory()
    except (OSError, RuntimeError) as exc:
        logger.warning("event=virtual_memory_unavailable error=%s", exc)

    swap = None
    try:
        swap = psutil.swap_memory()
    except (OSError, RuntimeError) as exc:
        logger.warning("event=swap_memory_unavailable error=%s", exc)

    return {
        "memory_total": memory.total if memory is not None else None,
        "memory_available": memory.available if memory is not None else None,
        "memory_used": memory.used if memory is not None else None,
        "memory_percent": memory.percent if memory is not None else None,
        "memory_cached": getattr(memory, "cached", None) if memory is not None else None,
        "memory_buffers": getattr(memory, "buffers", None) if memory is not None else None,
        "swap_total": swap.total if swap is not None else None,
        "swap_used": swap.used if swap is not None else None,
        "swap_free": swap.free if swap is not None else None,
        "swap_percent": swap.percent if swap is not None else None,
    }
