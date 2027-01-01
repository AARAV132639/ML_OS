
import psutil
from typing import Any


def collect_network_metrics() -> dict[str, Any]:
    """Collect cumulative network interface statistics."""

    stats = psutil.net_io_counters(pernic=False)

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
