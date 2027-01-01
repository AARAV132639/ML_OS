
import psutil
from typing import Any


def collect_process_metrics() -> list[dict[str, Any]]:
    """Collect resource utilization for running processes."""

    processes = []

    for proc in psutil.process_iter(
        [
            "pid",
            "name",
            "memory_info",
            "num_threads",
            "status",
            "create_time",
        ]
    ):
        try:
            info = proc.info
            memory = info.get("memory_info")

            processes.append({
                "pid": info["pid"],
                "name": info.get("name"),
                "start_time": info.get("create_time"),
                "cpu_percent": proc.cpu_percent(interval=None),
                "memory_rss": memory.rss if memory else None,
                "memory_vms": memory.vms if memory else None,
                "num_threads": info.get("num_threads"),
                "status": info.get("status"),
            })

        except (
            psutil.NoSuchProcess,
            psutil.AccessDenied,
            psutil.ZombieProcess,
        ):
            continue

    return processes
