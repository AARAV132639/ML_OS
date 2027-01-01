import logging
from typing import Any

import psutil

logger = logging.getLogger(__name__)


def collect_network_metrics() -> dict[str, Any]:
    """Collect cumulative network interface statistics."""
    stats = None
    try:
        stats = psutil.net_io_counters(pernic=False)
    except (OSError, RuntimeError) as exc:
        logger.warning("event=network_io_unavailable error=%s", exc)

    if stats is None:
        logger.debug("event=network_io_counters_empty")
        return {
            "network_bytes_sent": None,
            "network_bytes_recv": None,
            "network_packets_sent": None,
            "network_packets_recv": None,
            "network_errors_in": None,
            "network_errors_out": None,
            "network_drops_in": None,
            "network_drops_out": None,
        }

    return {
        "network_bytes_sent": stats.bytes_sent,
        "network_bytes_recv": stats.bytes_recv,
        "network_packets_sent": stats.packets_sent,
        "network_packets_recv": stats.packets_recv,
        "network_errors_in": stats.errin,
        "network_errors_out": stats.errout,
        "network_drops_in": stats.dropin,
        "network_drops_out": stats.dropout,
    }
