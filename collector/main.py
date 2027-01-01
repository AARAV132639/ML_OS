
import json
import logging
import signal
import time

from datetime import datetime, timezone

from collector.metrics.cpu import collect_cpu_metrics
from collector.metrics.memory import collect_memory_metrics
from collector.metrics.disk import collect_disk_metrics
from collector.metrics.network import collect_network_metrics
from collector.metrics.process import collect_process_metrics
from collector.metrics.thermal import collect_thermal_metrics

from collector.storage.database import TelemetryDatabase


RUNNING = True

SYSTEM_INTERVAL = 2.0
PROCESS_INTERVAL = 5.0
THERMAL_INTERVAL = 10.0
BATCH_SIZE = 10


def stop_collector(signum, frame):
    global RUNNING
    RUNNING = False


def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(
                "data/collector.log",
                encoding="utf-8"
            )
        ]
    )


def collect_system_snapshot():
    """Combine individual system collectors into one record."""

    cpu = collect_cpu_metrics()
    memory = collect_memory_metrics()
    disk = collect_disk_metrics()
    network = collect_network_metrics()
    thermal = collect_thermal_metrics()

    metrics = {
        **cpu,
        **memory,
        **disk,
        **network,
    }

    metrics["cpu_per_core_json"] = cpu["per_core_percent"]
    metrics["thermal_json"] = thermal["temperatures"]

    metrics["timestamp_utc"] = (
        datetime.now(timezone.utc).isoformat()
    )

    metrics["monotonic_ns"] = time.monotonic_ns()

    return metrics


def main():
    global RUNNING

    configure_logging()

    signal.signal(signal.SIGINT, stop_collector)
    signal.signal(signal.SIGTERM, stop_collector)

    db = TelemetryDatabase("data/telemetry.db")

    session_id = None
    status = "stopped"

    try:
        # Initialize non-blocking CPU counters.
        collect_cpu_metrics()

        started_at = datetime.now(timezone.utc).isoformat()

        session_id = db.create_session(
            started_at,
            json.dumps({
                "system_interval": SYSTEM_INTERVAL,
                "process_interval": PROCESS_INTERVAL,
                "thermal_interval": THERMAL_INTERVAL,
                "batch_size": BATCH_SIZE
            })
        )

        logging.info(
            "Telemetry collector started. Session ID: %s",
            session_id
        )

        next_system = time.monotonic()
        next_process = next_system
        next_thermal = next_system

        last_processes = []
        last_thermal = {}

        sample_count = 0

        while RUNNING:
            now = time.monotonic()

            if now >= next_process:
                last_processes = collect_process_metrics()
                next_process = now + PROCESS_INTERVAL

            if now >= next_thermal:
                last_thermal = collect_thermal_metrics()
                next_thermal = now + THERMAL_INTERVAL

            if now >= next_system:
                metrics = collect_system_snapshot()

                # Use the separately scheduled process and
                # thermal snapshots for their respective intervals.
                metrics["thermal_json"] = last_thermal.get(
                    "temperatures", {}
                )

                sample_id = db.insert_system_sample(
                    session_id,
                    metrics
                )

                metrics["process_count"] = len(last_processes)

                db.insert_process_samples(
                    sample_id,
                    last_processes
                )

                sample_count += 1

                if sample_count % BATCH_SIZE == 0:
                    db.commit()

                    logging.info(
                        "Samples stored: %s | Processes: %s",
                        sample_count,
                        len(last_processes)
                    )

                next_system = now + SYSTEM_INTERVAL

            remaining = max(
                0.0,
                min(
                    next_system,
                    next_process,
                    next_thermal
                ) - time.monotonic()
            )

            time.sleep(min(remaining, 0.5))

        status = "stopped"

    except Exception:
        status = "failed"
        logging.exception("Telemetry collector failed")
        raise

    finally:
        if session_id is not None:
            db.commit()

            db.close_session(
                session_id,
                datetime.now(timezone.utc).isoformat(),
                status
            )

            db.commit()

        db.close()

        logging.info("Telemetry collector shut down.")


if __name__ == "__main__":
    main()
