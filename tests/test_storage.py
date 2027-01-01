
import sqlite3

from collector.storage.database import TelemetryDatabase


def test_database_initialization(tmp_path):
    db_path = tmp_path / "test.db"

    db = TelemetryDatabase(str(db_path))

    tables = db.connection.execute(
        """
        SELECT name FROM sqlite_master
        WHERE type = 'table'
        """
    ).fetchall()

    table_names = {table[0] for table in tables}

    assert "collector_sessions" in table_names
    assert "system_samples" in table_names
    assert "process_samples" in table_names

    db.close()


def test_session_creation(tmp_path):
    db = TelemetryDatabase(str(tmp_path / "test.db"))

    session_id = db.create_session(
        "2027-01-01T12:00:00Z",
        '{"system_interval_seconds": 2}'
    )

    assert session_id > 0

    session = db.connection.execute(
        "SELECT status FROM collector_sessions WHERE session_id = ?",
        (session_id,)
    ).fetchone()

    assert session[0] == "running"

    db.close()
