"""Read-only data integrity verification script for ML-OS telemetry SQLite DB."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

DEFAULT_DB_PATH = Path("data/telemetry.db")


def _open_readonly(database_path: Path) -> sqlite3.Connection:
    if not database_path.exists():
        raise FileNotFoundError(f"Database file not found: {database_path}")

    resolved = database_path.resolve()
    uri = f"file:{quote(str(resolved))}?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.execute("PRAGMA query_only = ON")
    return connection


def _get_tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {row[0] for row in rows}


def _get_columns(connection: sqlite3.Connection, table_name: str) -> list[str]:
    # table_name is always taken from a trusted internal allowlist.
    rows = connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    return [row[1] for row in rows]


def inspect_database(database_path: str | Path) -> dict[str, Any]:
    """Inspect a telemetry SQLite database read-only and return a report dict."""
    db_path = Path(database_path)
    connection = _open_readonly(db_path)

    try:
        tables = _get_tables(connection)
        schema_version = int(
            connection.execute("PRAGMA user_version").fetchone()[0]
        )

        sessions_count = 0
        sessions_by_status: dict[str, int] = {}
        running_sessions: list[dict[str, Any]] = []
        system_samples_count = 0
        process_snapshots_count = 0
        legacy_migrated_snapshots = 0
        independent_snapshots = 0
        process_observations_count = 0
        legacy_process_samples_count: int | None = None
        samples_per_session: list[dict[str, Any]] = []
        missing_metrics: dict[str, int] = {}
        duplicate_process_observations = 0
        legacy_duplicate_process_samples: int | None = None

        if "collector_sessions" in tables:
            sessions_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM collector_sessions"
                ).fetchone()[0]
            )
            for status, count in connection.execute(
                """
                SELECT status, COUNT(*)
                FROM collector_sessions
                GROUP BY status
                ORDER BY status
                """
            ).fetchall():
                sessions_by_status[status] = int(count)

            for session_id, started_at in connection.execute(
                """
                SELECT session_id, started_at
                FROM collector_sessions
                WHERE status = 'running'
                ORDER BY session_id
                """
            ).fetchall():
                running_sessions.append({
                    "session_id": int(session_id),
                    "started_at": started_at,
                })

        if "system_samples" in tables:
            system_samples_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM system_samples"
                ).fetchone()[0]
            )
            for col in _get_columns(connection, "system_samples"):
                if col in ("sample_id", "session_id", "timestamp_utc", "monotonic_ns"):
                    continue
                null_count = int(
                    connection.execute(
                        f'SELECT COUNT(*) FROM system_samples WHERE "{col}" IS NULL'
                    ).fetchone()[0]
                )
                if null_count > 0:
                    missing_metrics[col] = null_count

        if "process_snapshots" in tables:
            process_snapshots_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM process_snapshots"
                ).fetchone()[0]
            )
            legacy_migrated_snapshots = int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM process_snapshots
                    WHERE legacy_sample_id IS NOT NULL
                    """
                ).fetchone()[0]
            )
            independent_snapshots = process_snapshots_count - legacy_migrated_snapshots

        if "process_observations" in tables:
            process_observations_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM process_observations"
                ).fetchone()[0]
            )
            duplicate_process_observations = int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT snapshot_id, pid, COALESCE(process_start_time, -1.0)
                        FROM process_observations
                        GROUP BY snapshot_id, pid, COALESCE(process_start_time, -1.0)
                        HAVING COUNT(*) > 1
                    )
                    """
                ).fetchone()[0]
            )

        if "process_samples" in tables:
            legacy_process_samples_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM process_samples"
                ).fetchone()[0]
            )
            legacy_duplicate_process_samples = int(
                connection.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT sample_id, pid, COALESCE(process_start_time, -1.0)
                        FROM process_samples
                        GROUP BY sample_id, pid, COALESCE(process_start_time, -1.0)
                        HAVING COUNT(*) > 1
                    )
                    """
                ).fetchone()[0]
            )

        if "collector_sessions" in tables:
            sys_counts: dict[int, int] = {}
            if "system_samples" in tables:
                sys_counts = {
                    int(sid): int(cnt)
                    for sid, cnt in connection.execute(
                        """
                        SELECT session_id, COUNT(*)
                        FROM system_samples
                        GROUP BY session_id
                        """
                    ).fetchall()
                }

            snap_counts: dict[int, int] = {}
            if "process_snapshots" in tables:
                snap_counts = {
                    int(sid): int(cnt)
                    for sid, cnt in connection.execute(
                        """
                        SELECT session_id, COUNT(*)
                        FROM process_snapshots
                        GROUP BY session_id
                        """
                    ).fetchall()
                }

            for session_id, status in connection.execute(
                """
                SELECT session_id, status
                FROM collector_sessions
                ORDER BY session_id
                """
            ).fetchall():
                sid = int(session_id)
                samples_per_session.append({
                    "session_id": sid,
                    "status": status,
                    "system_samples": sys_counts.get(sid, 0),
                    "process_snapshots": snap_counts.get(sid, 0),
                })

        fk_violations = [
            {
                "table": row[0],
                "rowid": row[1],
                "parent": row[2],
                "fkid": row[3],
            }
            for row in connection.execute("PRAGMA foreign_key_check").fetchall()
        ]

        return {
            "database_path": str(db_path),
            "schema_version": schema_version,
            "tables": sorted(tables),
            "sessions_count": sessions_count,
            "sessions_by_status": sessions_by_status,
            "running_sessions": running_sessions,
            "system_samples_count": system_samples_count,
            "process_snapshots_count": process_snapshots_count,
            "legacy_migrated_snapshots": legacy_migrated_snapshots,
            "independent_snapshots": independent_snapshots,
            "process_observations_count": process_observations_count,
            "legacy_process_samples_count": legacy_process_samples_count,
            "samples_per_session": samples_per_session,
            "missing_metrics": missing_metrics,
            "duplicate_process_observations": duplicate_process_observations,
            "legacy_duplicate_process_samples": legacy_duplicate_process_samples,
            "foreign_key_violations": fk_violations,
        }
    finally:
        connection.close()


def format_report(report: dict[str, Any]) -> str:
    """Format a verification report for terminal output."""
    lines = [
        f"ML-OS Telemetry Verification Report (read-only)",
        f"Database: {report['database_path']}",
        f"Schema version (PRAGMA user_version): {report['schema_version']}",
        "",
        "Counts:",
        f"  Collection sessions: {report['sessions_count']}",
        f"  Sessions by status: {report['sessions_by_status']}",
        f"  System samples: {report['system_samples_count']}",
        f"  Process snapshots: {report['process_snapshots_count']} "
        f"(independent: {report['independent_snapshots']}, "
        f"legacy migrated: {report['legacy_migrated_snapshots']})",
        f"  Process observations: {report['process_observations_count']}",
    ]

    if report["legacy_process_samples_count"] is not None:
        lines.append(
            f"  Legacy process_samples rows: {report['legacy_process_samples_count']}"
        )

    lines.append("")
    lines.append("Samples per session:")
    if report["samples_per_session"]:
        for entry in report["samples_per_session"]:
            lines.append(
                f"  Session {entry['session_id']} ({entry['status']}): "
                f"system_samples={entry['system_samples']}, "
                f"process_snapshots={entry['process_snapshots']}"
            )
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("Missing (NULL) metric counts in system_samples:")
    if report["missing_metrics"]:
        for metric, count in sorted(report["missing_metrics"].items()):
            lines.append(f"  {metric}: {count}")
    else:
        lines.append("  (none)")

    lines.append("")
    lines.append("Integrity checks:")
    lines.append(
        f"  Duplicate process observations within a snapshot: "
        f"{report['duplicate_process_observations']}"
    )
    if report["legacy_duplicate_process_samples"] is not None:
        lines.append(
            f"  Duplicate legacy process_samples within a sample: "
            f"{report['legacy_duplicate_process_samples']}"
        )
    lines.append(
        f"  Foreign-key integrity violations: {len(report['foreign_key_violations'])}"
    )
    for violation in report["foreign_key_violations"]:
        lines.append(f"    - {violation}")

    lines.append(
        f"  Sessions left in 'running' state: {len(report['running_sessions'])}"
    )
    for session in report["running_sessions"]:
        lines.append(
            f"    - Session {session['session_id']} started_at={session['started_at']}"
        )

    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only verification of ML-OS telemetry SQLite database"
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help="Path to SQLite database file (default: data/telemetry.db)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output report as JSON",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if any session is left in 'running' state",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    try:
        report = inspect_database(args.db)
    except (FileNotFoundError, sqlite3.Error) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_report(report))

    has_integrity_error = (
        bool(report["foreign_key_violations"])
        or report["duplicate_process_observations"] > 0
        or (
            report["legacy_duplicate_process_samples"] is not None
            and report["legacy_duplicate_process_samples"] > 0
        )
    )
    has_running_warning = args.strict and bool(report["running_sessions"])

    if has_integrity_error or has_running_warning:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
