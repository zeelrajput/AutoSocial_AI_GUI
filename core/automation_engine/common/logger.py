import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path

DEBUG = False


def clean_log(message):
    """
    User-visible clean terminal log.
    Always visible, even when automation output is hidden.
    """
    sys.__stdout__.write(str(message) + "\n")
    sys.__stdout__.flush()


def debug_log(message):
    """
    Developer/debug log.
    Only visible when DEBUG = True.
    """
    if DEBUG:
        sys.__stdout__.write(str(message) + "\n")
        sys.__stdout__.flush()


def get_base_dir():
    """
    Support both:
    - python local_gui.py
    - local_gui.exe (PyInstaller)
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    return Path(__file__).resolve().parents[3]


BASE_DIR = get_base_dir()


def get_log_dir(platform):
    platform = platform.lower().strip()

    return (
        BASE_DIR
        / "core"
        / "automation_engine"
        / "platforms"
        / platform
        / "logs"
    )


def cleanup_old_logs(log_dir, days=2):
    """
    Delete log files older than X days.
    """
    cutoff = datetime.now() - timedelta(days=days)

    for log_file in log_dir.glob("*.log"):
        try:
            modified_time = datetime.fromtimestamp(
                log_file.stat().st_mtime
            )

            if modified_time < cutoff:
                log_file.unlink()
                clean_log(f"Deleted old log: {log_file.name}")

        except Exception as e:
            clean_log(f"Log cleanup failed: {e}")



def get_platform_logger(platform):
    platform = platform.lower().strip()

    log_dir = get_log_dir(platform)
    log_dir.mkdir(parents=True, exist_ok=True)

    # Remove logs older than 2 days
    cleanup_old_logs(log_dir, days=2)

    log_path = log_dir / f"{platform}.log"

    logger = logging.getLogger(f"autosocial.{platform}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Remove old handlers
    for handler in logger.handlers[:]:
        handler.close()
        logger.removeHandler(handler)

    file_handler = logging.FileHandler(
        log_path,
        mode="a",
        encoding="utf-8"
    )

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )

    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)

    return logger