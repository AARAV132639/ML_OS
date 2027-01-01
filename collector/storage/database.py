import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Iterable

logger = logging.getLogger(__name__)

CURRENT_SCHEMA_VERSION = 2

VALID_CLOSED_STATUSES = frozenset({"stopped", "failed", "interrupted"})

V2_SYSTEM_SAMPLE_COLUMNS = (
    ("logical_cores", "INTEGER"),
    ("physical_cores", "INTEGER"),
    ("memory_cached", "INTEGER"),
    ("memory_buffers", "INTEGER"),
    ("swap_free", "INTEGER"),
    ("disk_free", "INTEGER"),
    ("disk_read_time_ms", "INTEGER"),
    ("disk_write_time_ms", "INTEGER"),
    ("network_errors_in", "INTEGER"),
    ("network_errors_out", "INTEGER"),
    ("network_drops_in", "INTEGER"),
    ("network_drops_out", "INTEGER"),
)

SYSTEM_SAMPLE_FIELDS = (
    "cpu_percent",
    "cpu_frequency_mhz",
    "cpu_load_1m",
    "cpu_load_5m",
    "cpu_load_15m",
    "logical_cores",
    "physical_cores",
    "memory_total",
    "memory_available",
    "memory_used",
    "memory_percent",
    "memory_cached",
    "memory_buffers",
    "swap_total",
    "swap_used",
    "swap_free",
    "swap_percent",
    "cpu_per_core_json",
    "thermal_json",
    "disk_total",
    "disk_used",
    "disk_free",
    "disk_percent",
    "disk_read_bytes",
    "disk_write_bytes",
    "disk_read_count",
    "disk_write_count",
    "disk_read_time_ms",
    "disk_write_time_ms",
    "network_bytes_sent",
    "network_bytes_recv",
    "network_packets_sent",
    "network_packets_recv",
    "network_errors_in",
    "network_errors_out",
    "network_drops_in",
    "network_drops_out",
    "process_count",
)

_FIELD_FALLBACKS = {
    "cpu_load_1m": "load_1m",
    "cpu_load_5m": "load_5m",
    "cpu_load_15m": "load_15m",
    "cpu_per_core_json": "per_core_percent",
}


def _serialize_json_field(field_name: str, value: Any) -> str | None:
    """Serialize a metric value as JSON string, or None for SQL NULL."""
    if value is None:
        return None
    if isinstance(value, str):
        # Validate rather than double-encoding pre-serialized JSON.
        json.loads(value)
        return value
    try:
        return json.dumps(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Field '{field_name}' is not JSON-serializable: {exc}"
        ) from exc


class TelemetryDatabase:
    """SQLite storage layer with versioned, non-destructive migrations."""

    def __init__(self, database_path: str | Path, timeout: float = 10.0):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._closed = False

        self.connection = sqlite3.connect(
            self.database_path,
            timeout=timeout,
        )

        try:
            self.connection.execute("PRAGMA busy_timeout = 5000")
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.execute("PRAGMA journal_mode = WAL")
            self.connection.execute("PRAGMA synchronous = NORMAL")

            self._initialize_and_migrate()
        except Exception:
            self.close()
            raise

    def __enter__(self) -> "TelemetryDatabase":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def get_schema_version(self) -> int:
        row = self.connection.execute("PRAGMA user_version").fetchone()
        return int(row[0]) if row else 0

    def _initialize_and_migrate(self) -> None:
        version = self.get_schema_version()

        if version > CURRENT_SCHEMA_VERSION:
            raise RuntimeError(
                f"Database schema version {version} is newer than supported "
                f"version {CURRENT_SCHEMA_VERSION}."
            )

        schema_path = Path(__file__).parent / "schema.sql"
        with open(schema_path, "r", encoding="utf-8") as file:
            schema_sql = file.read()

        # CREATE IF NOT EXISTS preserves existing tables and historical rows.
        self.connection.executescript(schema_sql)
        # Re-assert foreign_keys pragma after executescript.
        self.connection.execute("PRAGMA foreign_keys = ON")

        if version < 1:
            self._migrate_v0_to_v1()

        if version < 2:
            self._migrate_v1_to_v2()

    def _migrate_v0_to_v1(self) -> None:
        """Migrate legacy process_samples into process_snapshots/observations.

        Existing collector_sessions, system_samples, and process_samples rows
        are never dropped, recreated, or deleted.
        """
        logger.info(
            "event=schema_migration_start from_version=0 to_version=1 db=%s",
            self.database_path,
        )

        try:
            self.connection.execute("BEGIN")

            legacy_count = self.connection.execute(
                "SELECT COUNT(*) FROM process_samples"
            ).fetchone()[0]

            migrated_snapshots = 0
            migrated_observations = 0

            if legacy_count > 0:
                cursor = self.connection.execute(
                    """
                    INSERT OR IGNORE INTO process_snapshots (
                        session_id,
                        timestamp_utc,
                        monotonic_ns,
                        process_count,
                        legacy_sample_id
                    )
                    SELECT
                        ss.session_id,
                        ss.timestamp_utc,
                        ss.monotonic_ns,
                        COUNT(ps.process_sample_id),
                        ps.sample_id
                    FROM process_samples AS ps
                    INNER JOIN system_samples AS ss
                        ON ss.sample_id = ps.sample_id
                    GROUP BY ps.sample_id, ss.session_id, ss.timestamp_utc, ss.monotonic_ns
                    ORDER BY ps.sample_id
                    """
                )
                migrated_snapshots = cursor.rowcount

                cursor = self.connection.execute(
                    """
                    INSERT OR IGNORE INTO process_observations (
                        snapshot_id,
                        pid,
                        process_name,
                        process_start_time,
                        cpu_percent,
                        memory_rss,
                        memory_vms,
                        num_threads,
                        status
                    )
                    SELECT
                        snap.snapshot_id,
                        ps.pid,
                        ps.process_name,
                        ps.process_start_time,
                        ps.cpu_percent,
                        ps.memory_rss,
                        ps.memory_vms,
                        ps.num_threads,
                        ps.status
                    FROM process_samples AS ps
                    INNER JOIN process_snapshots AS snap
                        ON snap.legacy_sample_id = ps.sample_id
                    ORDER BY ps.process_sample_id
                    """
                )
                migrated_observations = cursor.rowcount

            self.connection.execute("PRAGMA user_version = 1")
            self.connection.commit()

            logger.info(
                "event=schema_migration_complete from_version=0 to_version=1 "
                "legacy_rows=%d migrated_snapshots=%d migrated_observations=%d",
                legacy_count,
                migrated_snapshots,
                migrated_observations,
            )
        except Exception:
            self.connection.rollback()
            logger.exception("event=schema_migration_failed from_version=0 to_version=1")
            raise

    def _migrate_v1_to_v2(self) -> None:
        """Add missing system_samples columns without altering historical rows.

        Uses ALTER TABLE ADD COLUMN inside a single transaction so existing
        tables, keys, indexes, and historical NULLs are preserved untouched.
        """
        logger.info(
            "event=schema_migration_start from_version=1 to_version=2 db=%s",
            self.database_path,
        )

        try:
            self.connection.execute("BEGIN")

            existing_columns = {
                row[1]
                for row in self.connection.execute(
                    "PRAGMA table_info(system_samples)"
                ).fetchall()
            }

            added_columns: list[str] = []
            for column_name, column_type in V2_SYSTEM_SAMPLE_COLUMNS:
                if column_name not in existing_columns:
                    self.connection.execute(
                        f'ALTER TABLE system_samples ADD COLUMN "{column_name}" {column_type}'
                    )
                    added_columns.append(column_name)

            self.connection.execute("PRAGMA user_version = 2")
            self.connection.commit()

            logger.info(
                "event=schema_migration_complete from_version=1 to_version=2 "
                "added_columns=%d columns=%s",
                len(added_columns),
                added_columns,
            )
        except Exception:
            self.connection.rollback()
            logger.exception("event=schema_migration_failed from_version=1 to_version=2")
            raise

    def create_session(self, started_at: str, configuration: str) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO collector_sessions
            (started_at, status, configuration)
            VALUES (?, ?, ?)
            """,
            (started_at, "running", configuration),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def close_session(self, session_id: int, ended_at: str, status: str) -> None:
        if status not in VALID_CLOSED_STATUSES:
            raise ValueError(
                f"Invalid closed session status '{status}'. "
                f"Expected one of {sorted(VALID_CLOSED_STATUSES)}."
            )

        self.connection.execute(
            """
            UPDATE collector_sessions
            SET ended_at = ?, status = ?
            WHERE session_id = ?
            """,
            (ended_at, status, session_id),
        )
        self.connection.commit()

    def mark_interrupted_sessions(
        self,
        exclude_session_ids: Iterable[int] | None = None,
    ) -> int:
        """Mark abandoned 'running' sessions as 'interrupted'.

        Never modifies sessions listed in exclude_session_ids. Leaves ended_at
        unchanged (NULL) because the actual crash timestamp is unknown.
        """
        excluded = [int(sid) for sid in (exclude_session_ids or ())]

        if excluded:
            placeholders = ", ".join("?" for _ in excluded)
            query = f"""
                UPDATE collector_sessions
                SET status = 'interrupted'
                WHERE status = 'running'
                  AND session_id NOT IN ({placeholders})
            """
            cursor = self.connection.execute(query, excluded)
        else:
            cursor = self.connection.execute(
                """
                UPDATE collector_sessions
                SET status = 'interrupted'
                WHERE status = 'running'
                """
            )

        self.connection.commit()
        count = cursor.rowcount
        if count > 0:
            logger.warning(
                "event=interrupted_sessions_marked count=%d excluded=%s",
                count,
                excluded,
            )
        return count

    def insert_system_sample(self, session_id: int, metrics: dict[str, Any]) -> int:
        """Insert one system telemetry sample (does not auto-commit)."""
        columns = [
            "session_id",
            "timestamp_utc",
            "monotonic_ns",
            *SYSTEM_SAMPLE_FIELDS,
        ]

        values: list[Any] = [
            session_id,
            metrics["timestamp_utc"],
            metrics["monotonic_ns"],
        ]

        for field in SYSTEM_SAMPLE_FIELDS:
            if field in metrics:
                value = metrics[field]
            elif field in _FIELD_FALLBACKS:
                value = metrics.get(_FIELD_FALLBACKS[field])
            else:
                value = None

            if field in ("cpu_per_core_json", "thermal_json"):
                value = _serialize_json_field(field, value)

            values.append(value)

        placeholders = ", ".join("?" for _ in columns)
        query = f"""
            INSERT INTO system_samples
            ({", ".join(columns)})
            VALUES ({placeholders})
        """

        try:
            cursor = self.connection.execute(query, values)
            return int(cursor.lastrowid)
        except sqlite3.Error:
            logger.exception(
                "event=insert_system_sample_failed session_id=%s timestamp_utc=%s",
                session_id,
                metrics.get("timestamp_utc"),
            )
            raise

    def insert_process_snapshot(
        self,
        session_id: int,
        timestamp_utc: str,
        monotonic_ns: int,
        processes: list[dict[str, Any]],
    ) -> int:
        """Insert one independent process snapshot and its observations.

        Deduplicates observations within the snapshot by (pid, start_time) to
        guard against PID reuse races during sampling. Uses a savepoint so a
        failed insert leaves no orphaned snapshot row. Does not auto-commit.
        """
        seen_identities: set[tuple[Any, Any]] = set()
        unique_processes: list[dict[str, Any]] = []
        duplicate_count = 0

        for process in processes:
            pid = process.get("pid")
            if pid is None:
                continue
            start_time = process.get("start_time")
            identity = (pid, start_time)
            if identity in seen_identities:
                duplicate_count += 1
                continue
            seen_identities.add(identity)
            unique_processes.append(process)

        if duplicate_count > 0:
            logger.warning(
                "event=duplicate_process_observations_dropped session_id=%s "
                "dropped=%d timestamp_utc=%s",
                session_id,
                duplicate_count,
                timestamp_utc,
            )

        savepoint = "sp_insert_process_snapshot"
        self.connection.execute(f"SAVEPOINT {savepoint}")
        try:
            cursor = self.connection.execute(
                """
                INSERT INTO process_snapshots (
                    session_id,
                    timestamp_utc,
                    monotonic_ns,
                    process_count,
                    legacy_sample_id
                )
                VALUES (?, ?, ?, ?, NULL)
                """,
                (session_id, timestamp_utc, monotonic_ns, len(unique_processes)),
            )
            snapshot_id = int(cursor.lastrowid)

            if unique_processes:
                records = [
                    (
                        snapshot_id,
                        proc["pid"],
                        proc.get("name"),
                        proc.get("start_time"),
                        proc.get("cpu_percent"),
                        proc.get("memory_rss"),
                        proc.get("memory_vms"),
                        proc.get("num_threads"),
                        proc.get("status"),
                    )
                    for proc in unique_processes
                ]
                self.connection.executemany(
                    """
                    INSERT INTO process_observations (
                        snapshot_id,
                        pid,
                        process_name,
                        process_start_time,
                        cpu_percent,
                        memory_rss,
                        memory_vms,
                        num_threads,
                        status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    records,
                )

            self.connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            return snapshot_id
        except sqlite3.Error:
            self.connection.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            self.connection.execute(f"RELEASE SAVEPOINT {savepoint}")
            logger.exception(
                "event=insert_process_snapshot_failed session_id=%s "
                "timestamp_utc=%s process_count=%d",
                session_id,
                timestamp_utc,
                len(unique_processes),
            )
            raise

    def commit(self) -> None:
        self.connection.commit()

    def rollback(self) -> None:
        if not self._closed:
            self.connection.rollback()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self.connection.close()
