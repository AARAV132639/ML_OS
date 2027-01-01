import logging
import time
from datetime import datetime, timezone
from typing import Any

import psutil

logger = logging.getLogger(__name__)

_PROCESS_ATTRS = [
    "pid",
    "name",
    "memory_info",
    "num_threads",
    "status",
    "create_time",
]


def collect_process_metrics() -> list[dict[str, Any]]:
    """Collect resource utilization for running processes.

    Process identity is tracked using (pid, start_time) to handle PID reuse
    and deduplicate within a single scan. Transient process disappearance,
    access denial, and zombie entries are skipped gracefully.
    """
    processes: list[dict[str, Any]] = []
    seen_identities: set[tuple[int, float | None]] = set()

    skipped_gone = 0
    skipped_denied = 0
    skipped_duplicates = 0

    for proc in psutil.process_iter(_PROCESS_ATTRS):
        try:
            info = proc.info or {}
            pid = info.get("pid")
            if pid is None:
                continue

            start_time = info.get("create_time")
            identity = (pid, start_time)
            if identity in seen_identities:
                skipped_duplicates += 1
                continue

            memory = info.get("memory_info")
            cpu_percent = proc.cpu_percent(interval=None)

            seen_identities.add(identity)
            processes.append({
                "pid": pid,
                "name": info.get("name"),
                "start_time": start_time,
                "cpu_percent": cpu_percent,
                "memory_rss": memory.rss if memory is not None else None,
                "memory_vms": memory.vms if memory is not None else None,
                "num_threads": info.get("num_threads"),
                "status": info.get("status"),
            })
        except (psutil.NoSuchProcess, psutil.ZombieProcess):
            skipped_gone += 1
            continue
        except psutil.AccessDenied:
            skipped_denied += 1
            continue

    if skipped_gone or skipped_denied or skipped_duplicates:
        logger.debug(
            "event=process_scan_skipped gone=%d access_denied=%d duplicates=%d",
            skipped_gone,
            skipped_denied,
            skipped_duplicates,
        )

    return processes


def collect_process_snapshot() -> dict[str, Any]:
    """Collect a timestamped independent snapshot of running processes."""
    timestamp_utc = datetime.now(timezone.utc).isoformat()
    monotonic_ns = time.monotonic_ns()
    processes = collect_process_metrics()

    return {
        "timestamp_utc": timestamp_utc,
        "monotonic_ns": monotonic_ns,
        "process_count": len(processes),
        "processes": processes,
    }
