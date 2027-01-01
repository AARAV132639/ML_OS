
import sqlite3
import json
from pathlib import Path


class TelemetryDatabase:

    def __init__(self, database_path: str):
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self.connection = sqlite3.connect(
            self.database_path
        )

        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = NORMAL")

        self._initialize_schema()

    def _initialize_schema(self):
        schema_path = (
            Path(__file__).parent / "schema.sql"
        )

        with open(schema_path, "r", encoding="utf-8") as file:
            self.connection.executescript(file.read())

        self.connection.commit()

    def create_session(self, started_at: str, configuration: str):
        cursor = self.connection.execute(
            """
            INSERT INTO collector_sessions
            (started_at, status, configuration)
            VALUES (?, ?, ?)
            """,
            (started_at, "running", configuration)
        )

        self.connection.commit()
        return cursor.lastrowid

    def close_session(self, session_id: int, ended_at: str, status: str):
        self.connection.execute(
            """
            UPDATE collector_sessions
            SET ended_at = ?, status = ?
            WHERE session_id = ?
            """,
            (ended_at, status, session_id)
        )

        self.connection.commit()

    
    def insert_system_sample(self, session_id: int, metrics: dict):
        fields = [
            "cpu_percent",
            "cpu_frequency_mhz",
            "cpu_load_1m",
            "cpu_load_5m",
            "cpu_load_15m",
            "memory_total",
            "memory_available",
            "memory_used",
            "memory_percent",
            "swap_total",
            "swap_used",
            "swap_percent",
            "cpu_per_core_json",
            "thermal_json",
            "disk_total",
            "disk_used",
            "disk_percent",
            "disk_read_bytes",
            "disk_write_bytes",
            "disk_read_count",
            "disk_write_count",
            "network_bytes_sent",
            "network_bytes_recv",
            "network_packets_sent",
            "network_packets_recv",
            "process_count"
        ]
    
        columns = [
            "session_id",
            "timestamp_utc",
            "monotonic_ns"
        ] + fields
    
        values = [
            session_id,
            metrics["timestamp_utc"],
            metrics["monotonic_ns"]
        ]
    
        for field in fields:
            value = metrics.get(field)
    
            if field in ("cpu_per_core_json", "thermal_json"):
                value = json.dumps(value) if value is not None else None
    
            values.append(value)  # Correct indentation
    
        placeholders = ", ".join("?" for _ in columns)
    
        query = f"""
            INSERT INTO system_samples
            ({", ".join(columns)})
            VALUES ({placeholders})
        """
    
        cursor = self.connection.execute(query, values)
    
        return cursor.lastrowid


    def insert_process_samples(self, sample_id: int, processes: list[dict]):
        records = []

        for process in processes:
            records.append((
                sample_id,
                process.get("pid"),
                process.get("name"),
                process.get("start_time"),
                process.get("cpu_percent"),
                process.get("memory_rss"),
                process.get("memory_vms"),
                process.get("num_threads"),
                process.get("status")
            ))

        self.connection.executemany(
            """
            INSERT INTO process_samples (
                sample_id,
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
            records
        )

    def commit(self):
        self.connection.commit()

    def close(self):
        self.connection.close()
