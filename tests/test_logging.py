import json
import logging
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler

import pytest

from collector import main as collector_main


@contextmanager
def _isolated_root_logger():
    """Temporarily clear and restore root logger handlers and level."""
    root = logging.getLogger()
    orig_handlers = list(root.handlers)
    orig_level = root.level
    root.handlers.clear()
    try:
        yield root
    finally:
        for handler in list(root.handlers):
            root.removeHandler(handler)
            if handler not in orig_handlers:
                handler.close()
        for handler in orig_handlers:
            root.addHandler(handler)
        root.setLevel(orig_level)


def test_load_config_defaults_and_backward_compatibility(tmp_path):
    missing = tmp_path / "does_not_exist.json"
    cfg_default = collector_main.load_config(missing)
    assert cfg_default["log_file"] == "data/collector.log"
    assert cfg_default["log_level"] == "INFO"
    assert cfg_default["log_max_bytes"] == 10 * 1024 * 1024
    assert cfg_default["log_backup_count"] == 5

    # Older config without max_bytes / backup_count must still load.
    legacy_cfg = tmp_path / "legacy.json"
    legacy_cfg.write_text(
        json.dumps(
            {
                "collection": {
                    "system_interval_seconds": 2,
                    "process_interval_seconds": 5,
                    "thermal_interval_seconds": 10,
                },
                "storage": {"database_path": "data/telemetry.db", "batch_size": 10},
                "logging": {"level": "DEBUG", "file": "logs/app.log"},
            }
        ),
        encoding="utf-8",
    )
    cfg = collector_main.load_config(legacy_cfg)
    assert cfg["log_level"] == "DEBUG"
    assert cfg["log_file"] == "logs/app.log"
    assert cfg["log_max_bytes"] == 10 * 1024 * 1024
    assert cfg["log_backup_count"] == 5


@pytest.mark.parametrize(
    "logging_section",
    [
        {"max_bytes": 0},
        {"max_bytes": -100},
        {"max_bytes": "10MB"},
        {"max_bytes": True},
        {"max_bytes": 1024.5},
        {"backup_count": -1},
        {"backup_count": "5"},
        {"backup_count": False},
        {"level": "VERBOSE"},
        {"file": ""},
        {"file": "   "},
    ],
)
def test_load_config_rejects_invalid_logging_settings(tmp_path, logging_section):
    cfg_path = tmp_path / "bad.json"
    cfg_path.write_text(json.dumps({"logging": logging_section}), encoding="utf-8")

    with pytest.raises(ValueError):
        collector_main.load_config(cfg_path)


def test_configure_logging_writes_file_and_stderr_without_duplicates(capsys, tmp_path):
    log_path = tmp_path / "nested" / "collector.log"

    with _isolated_root_logger() as root:
        collector_main.configure_logging(
            log_file=log_path,
            level="INFO",
            max_bytes=4096,
            backup_count=3,
        )
        assert len(root.handlers) == 2
        assert any(isinstance(h, RotatingFileHandler) for h in root.handlers)
        assert any(type(h) is logging.StreamHandler for h in root.handlers)

        # Repeated calls must not add duplicate handlers.
        collector_main.configure_logging(
            log_file=log_path,
            level="INFO",
            max_bytes=4096,
            backup_count=3,
        )
        assert len(root.handlers) == 2

        logging.getLogger("test.logger").info("event=hello status=ok")
        for handler in root.handlers:
            handler.flush()

    assert log_path.exists()
    content = log_path.read_text(encoding="utf-8")
    assert "INFO | test.logger | event=hello status=ok" in content

    captured = capsys.readouterr()
    assert "event=hello status=ok" in captured.err


def test_log_rotation_creates_backups_and_enforces_backup_count(tmp_path):
    log_path = tmp_path / "collector.log"

    with _isolated_root_logger() as root:
        collector_main.configure_logging(
            log_file=log_path,
            level="INFO",
            max_bytes=250,
            backup_count=3,
        )

        test_logger = logging.getLogger("test.rotation")
        for i in range(40):
            test_logger.info("event=sample seq=%02d payload=%s", i, "x" * 60)

        for handler in root.handlers:
            handler.flush()

    assert log_path.exists()
    assert (tmp_path / "collector.log.1").exists()
    assert (tmp_path / "collector.log.2").exists()
    assert (tmp_path / "collector.log.3").exists()
    assert not (tmp_path / "collector.log.4").exists()

    # Active log and every rotated backup remain bounded.
    assert log_path.stat().st_size <= 250
    for idx in (1, 2, 3):
        backup = tmp_path / f"collector.log.{idx}"
        assert backup.stat().st_size <= 250


def test_configure_logging_rejects_invalid_arguments(tmp_path):
    log_path = tmp_path / "collector.log"

    with _isolated_root_logger():
        with pytest.raises(ValueError):
            collector_main.configure_logging(log_file=log_path, max_bytes=0)
        with pytest.raises(ValueError):
            collector_main.configure_logging(log_file=log_path, backup_count=-1)
        with pytest.raises(ValueError):
            collector_main.configure_logging(log_file=log_path, level="INVALID")
        with pytest.raises(ValueError):
            collector_main.configure_logging(log_file="  ")
