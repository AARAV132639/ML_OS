import argparse
import fcntl
import json
import logging
from logging.handlers import RotatingFileHandler
import signal
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from collector.metrics.cpu import collect_cpu_metrics
from collector.metrics.disk import collect_disk_metrics
from collector.metrics.memory import collect_memory_metrics
from collector.metrics.network import collect_network_metrics
from collector.metrics.process import collect_process_snapshot
from collector.metrics.thermal import collect_thermal_metrics
from collector.storage.database import TelemetryDatabase

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config/collector.json")
SYSTEM_INTERVAL = 2.0
PROCESS_INTERVAL = 5.0
THERMAL_INTERVAL = 10.0
BATCH_SIZE = 10
DEFAULT_DB_PATH = "data/telemetry.db"
DEFAULT_LOG_FILE = "data/collector.log"
DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_LOG_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
DEFAULT_LOG_BACKUP_COUNT = 5
VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})


def _validate_int(value: Any, name: str, minimum: int) -> int:
    """Validate that a configuration value is an integer (not bool) >= minimum."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Configuration '{name}' must be an integer, got {value!r}")
    if value < minimum:
        raise ValueError(f"Configuration '{name}' must be >= {minimum}, got {value}")
    return value


class CollectorAlreadyRunningError(RuntimeError):
    """Raised when another collector instance holds the database lock."""


def load_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load and validate collector configuration with safe defaults."""
    config: dict[str, Any] = {
        "system_interval": SYSTEM_INTERVAL,
        "process_interval": PROCESS_INTERVAL,
        "thermal_interval": THERMAL_INTERVAL,
        "database_path": DEFAULT_DB_PATH,
        "batch_size": BATCH_SIZE,
        "log_level": DEFAULT_LOG_LEVEL,
        "log_file": DEFAULT_LOG_FILE,
        "log_max_bytes": DEFAULT_LOG_MAX_BYTES,
        "log_backup_count": DEFAULT_LOG_BACKUP_COUNT,
    }

    path = Path(config_path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as file:
            raw = json.load(file)

        collection = raw.get("collection", {})
        storage = raw.get("storage", {})
        log_cfg = raw.get("logging", {})

        config["system_interval"] = float(
            collection.get("system_interval_seconds", SYSTEM_INTERVAL)
        )
        config["process_interval"] = float(
            collection.get("process_interval_seconds", PROCESS_INTERVAL)
        )
        config["thermal_interval"] = float(
            collection.get("thermal_interval_seconds", THERMAL_INTERVAL)
        )
        config["database_path"] = str(
            storage.get("database_path", DEFAULT_DB_PATH)
        )
        config["batch_size"] = _validate_int(
            storage.get("batch_size", BATCH_SIZE),
            "batch_size",
            minimum=1,
        )
        config["log_level"] = str(log_cfg.get("level", DEFAULT_LOG_LEVEL)).upper()
        log_file_raw = log_cfg.get("file", DEFAULT_LOG_FILE)
        if not isinstance(log_file_raw, str) or not log_file_raw.strip():
            raise ValueError(
                f"Configuration 'logging.file' must be a non-empty string, got {log_file_raw!r}"
            )
        config["log_file"] = log_file_raw
        config["log_max_bytes"] = _validate_int(
            log_cfg.get("max_bytes", DEFAULT_LOG_MAX_BYTES),
            "logging.max_bytes",
            minimum=1,
        )
        config["log_backup_count"] = _validate_int(
            log_cfg.get("backup_count", DEFAULT_LOG_BACKUP_COUNT),
            "logging.backup_count",
            minimum=0,
        )

    for key in ("system_interval", "process_interval", "thermal_interval"):
        if config[key] <= 0:
            raise ValueError(f"Configuration '{key}' must be > 0, got {config[key]}")

    if config["log_level"] not in VALID_LOG_LEVELS:
        raise ValueError(
            f"Configuration 'logging.level' must be one of "
            f"{sorted(VALID_LOG_LEVELS)}, got {config['log_level']!r}"
        )

    return config


def configure_logging(
    log_file: str | Path = DEFAULT_LOG_FILE,
    level: str = DEFAULT_LOG_LEVEL,
    max_bytes: int = DEFAULT_LOG_MAX_BYTES,
    backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
) -> None:
    """Configure structured root logging with bounded file rotation and stderr.

    Avoids duplicating handlers when called repeatedly.
    """
    level_upper = str(level).upper()
    if level_upper not in VALID_LOG_LEVELS:
        raise ValueError(
            f"Log level must be one of {sorted(VALID_LOG_LEVELS)}, got {level!r}"
        )
    max_bytes = _validate_int(max_bytes, "max_bytes", minimum=1)
    backup_count = _validate_int(backup_count, "backup_count", minimum=0)

    log_file_str = str(log_file)
    if not log_file_str.strip():
        raise ValueError("log_file must be a non-empty path")

    root = logging.getLogger()
    numeric_level = getattr(logging, level_upper)
    root.setLevel(numeric_level)

    if root.handlers:
        return

    log_path = Path(log_file_str)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    root.addHandler(stream_handler)
    root.addHandler(file_handler)


def advance_schedule(next_run: float, interval: float, now: float) -> float:
    """Advance a periodic schedule using monotonic time without drift.

    If collection overruns the interval, missed slots are skipped while keeping
    phase alignment so the loop neither drifts nor bursts to catch up.
    """
    if interval <= 0:
        raise ValueError(f"Interval must be > 0, got {interval}")

    candidate = next_run + interval
    if candidate <= now:
        skipped_periods = int((now - candidate) // interval) + 1
        candidate += skipped_periods * interval
    return candidate


@contextmanager
def acquire_collector_lock(database_path: str | Path) -> Iterator[Path]:
    """Acquire an exclusive non-blocking lock file alongside the database.

    Guarantees only one collector process runs against a database at a time so
    startup recovery never marks an active session as interrupted.
    """
    db_path = Path(database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = db_path.with_suffix(db_path.suffix + ".lock")

    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CollectorAlreadyRunningError(
                f"Another collector process already holds lock {lock_path}"
            ) from exc

        try:
            yield lock_path
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _extract_thermal_json(thermal_snapshot: dict[str, Any] | None) -> str | None:
    """Serialize thermal sensor readings to JSON, or None if unavailable."""
    if not thermal_snapshot or not thermal_snapshot.get("sensors_available"):
        return None
    temperatures = thermal_snapshot.get("temperatures")
    if not temperatures:
        return None
    return json.dumps(temperatures)


def collect_system_snapshot(
    thermal_snapshot: dict[str, Any] | None = None,
    process_count: int | None = None,
) -> dict[str, Any]:
    """Combine CPU, memory, disk, and network collectors into one system record.

    Thermal collection is intentionally excluded from this function so it runs
    on its own independent schedule.
    """
    cpu = collect_cpu_metrics()
    memory = collect_memory_metrics()
    disk = collect_disk_metrics()
    network = collect_network_metrics()

    per_core = cpu.get("per_core_percent")

    metrics: dict[str, Any] = {
        **cpu,
        **memory,
        **disk,
        **network,
        "cpu_load_1m": cpu.get("load_1m"),
        "cpu_load_5m": cpu.get("load_5m"),
        "cpu_load_15m": cpu.get("load_15m"),
        "cpu_per_core_json": json.dumps(per_core) if per_core is not None else None,
        "thermal_json": _extract_thermal_json(thermal_snapshot),
        "process_count": process_count,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "monotonic_ns": time.monotonic_ns(),
    }

    return metrics


def run_collector(
    database_path: str | Path = DEFAULT_DB_PATH,
    system_interval: float = SYSTEM_INTERVAL,
    process_interval: float = PROCESS_INTERVAL,
    thermal_interval: float = THERMAL_INTERVAL,
    batch_size: int = BATCH_SIZE,
    stop_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Run the telemetry collector loop until stop_event is set.

    Returns a summary dictionary with session_id, final status, and counters.
    """
    if stop_event is None:
        stop_event = threading.Event()

    session_id: int | None = None
    status = "stopped"
    system_sample_count = 0
    process_snapshot_count = 0
    pending_writes = 0

    with acquire_collector_lock(database_path):
        db = TelemetryDatabase(database_path)
        try:
            interrupted = db.mark_interrupted_sessions()
            if interrupted:
                logger.warning(
                    "event=abandoned_sessions_recovered count=%d",
                    interrupted,
                )

            # Prime non-blocking CPU delta counters before the first sample.
            collect_cpu_metrics()

            started_at = datetime.now(timezone.utc).isoformat()
            session_config = json.dumps({
                "system_interval": system_interval,
                "process_interval": process_interval,
                "thermal_interval": thermal_interval,
                "batch_size": batch_size,
            })

            session_id = db.create_session(started_at, session_config)
            logger.info(
                "event=session_started session_id=%d db=%s "
                "system_interval=%s process_interval=%s thermal_interval=%s batch_size=%d",
                session_id,
                database_path,
                system_interval,
                process_interval,
                thermal_interval,
                batch_size,
            )

            start_mono = time.monotonic()
            next_system = start_mono
            next_process = start_mono
            next_thermal = start_mono

            last_thermal: dict[str, Any] | None = None
            last_process_count: int | None = None

            while not stop_event.is_set():
                now = time.monotonic()

                if now >= next_thermal and not stop_event.is_set():
                    last_thermal = collect_thermal_metrics()
                    after_thermal = time.monotonic()
                    next_thermal = advance_schedule(
                        next_thermal, thermal_interval, after_thermal
                    )
                    logger.debug(
                        "event=thermal_collected session_id=%d sensors_available=%s",
                        session_id,
                        last_thermal.get("sensors_available"),
                    )

                now = time.monotonic()
                if now >= next_process and not stop_event.is_set():
                    proc_snapshot = collect_process_snapshot()
                    last_process_count = proc_snapshot["process_count"]
                    db.insert_process_snapshot(
                        session_id=session_id,
                        timestamp_utc=proc_snapshot["timestamp_utc"],
                        monotonic_ns=proc_snapshot["monotonic_ns"],
                        processes=proc_snapshot["processes"],
                    )
                    process_snapshot_count += 1
                    pending_writes += 1

                    after_process = time.monotonic()
                    next_process = advance_schedule(
                        next_process, process_interval, after_process
                    )
                    logger.debug(
                        "event=process_snapshot_stored session_id=%d "
                        "snapshots=%d process_count=%d",
                        session_id,
                        process_snapshot_count,
                        last_process_count,
                    )

                now = time.monotonic()
                if now >= next_system and not stop_event.is_set():
                    metrics = collect_system_snapshot(
                        thermal_snapshot=last_thermal,
                        process_count=last_process_count,
                    )
                    db.insert_system_sample(session_id, metrics)
                    system_sample_count += 1
                    pending_writes += 1

                    after_system = time.monotonic()
                    next_system = advance_schedule(
                        next_system, system_interval, after_system
                    )

                if pending_writes >= batch_size:
                    db.commit()
                    pending_writes = 0
                    logger.info(
                        "event=batch_committed session_id=%d system_samples=%d "
                        "process_snapshots=%d last_process_count=%s",
                        session_id,
                        system_sample_count,
                        process_snapshot_count,
                        last_process_count,
                    )

                remaining = max(
                    0.0,
                    min(next_system, next_process, next_thermal) - time.monotonic(),
                )
                stop_event.wait(timeout=min(remaining, 0.5))

            status = "stopped"

        except KeyboardInterrupt:
            status = "stopped"
            logger.info("event=keyboard_interrupt session_id=%s", session_id)

        except Exception:
            status = "failed"
            logger.exception(
                "event=collector_failed session_id=%s",
                session_id,
            )
            try:
                db.rollback()
            except Exception:
                logger.exception("event=rollback_failed session_id=%s", session_id)
            raise

        finally:
            if session_id is not None:
                try:
                    if status == "stopped":
                        db.commit()
                    ended_at = datetime.now(timezone.utc).isoformat()
                    db.close_session(session_id, ended_at, status)
                    logger.info(
                        "event=session_closed session_id=%d status=%s "
                        "system_samples=%d process_snapshots=%d",
                        session_id,
                        status,
                        system_sample_count,
                        process_snapshot_count,
                    )
                except Exception:
                    logger.exception(
                        "event=session_close_failed session_id=%s target_status=%s",
                        session_id,
                        status,
                    )

            try:
                db.close()
            except Exception:
                logger.exception("event=database_close_failed")

            logger.info("event=collector_shutdown status=%s", status)

    return {
        "session_id": session_id,
        "status": status,
        "system_samples": system_sample_count,
        "process_snapshots": process_snapshot_count,
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ML-OS Linux telemetry collector")
    parser.add_argument(
        "--config",
        default=str(DEFAULT_CONFIG_PATH),
        help="Path to JSON configuration file (default: config/collector.json)",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="Override SQLite database path from configuration",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="Override log file path from configuration",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    config = load_config(args.config)

    db_path = args.db_path or config["database_path"]
    log_file = args.log_file or config["log_file"]

    configure_logging(
        log_file=log_file,
        level=config["log_level"],
        max_bytes=config["log_max_bytes"],
        backup_count=config["log_backup_count"],
    )

    stop_event = threading.Event()

    def _handle_shutdown_signal(signum: int, _frame: Any) -> None:
        logger.info("event=shutdown_signal_received signal=%d", signum)
        stop_event.set()

    prev_sigint = signal.signal(signal.SIGINT, _handle_shutdown_signal)
    prev_sigterm = signal.signal(signal.SIGTERM, _handle_shutdown_signal)

    try:
        run_collector(
            database_path=db_path,
            system_interval=config["system_interval"],
            process_interval=config["process_interval"],
            thermal_interval=config["thermal_interval"],
            batch_size=config["batch_size"],
            stop_event=stop_event,
        )
        return 0
    except CollectorAlreadyRunningError as exc:
        logger.error("event=collector_locked error=%s", exc)
        return 1
    finally:
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGTERM, prev_sigterm)


if __name__ == "__main__":
    raise SystemExit(main())
