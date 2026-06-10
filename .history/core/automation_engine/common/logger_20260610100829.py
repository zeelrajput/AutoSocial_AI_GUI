import logging
import sys
from pathlib import Path
from logging.handlers import TimedRotatingFileHandler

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


def get_platform_logger(platform):
    """
    Creates a logger that:
    - Rotates every day
    - Keeps only 2 days of backups
    - Works with EXE and Python mode
    """
    platform = platform.lower().strip()

    log_dir = get_log_dir(platform)
    log_dir.mkdir(parents=True, exist_ok=True)

    log_path = log_dir / f"{platform}.log"

    logger = logging.getLogger(f"autosocial.{platform}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Remove old handlers
    if logger.handlers:
        for handler in logger.handlers[:]:
            handler.close()
            logger.removeHandler(handler)

    file_handler = TimedRotatingFileHandler(
        filename=str(log_path),
        when="midnight",      # rotate daily
        interval=1,
        backupCount=2,        # keep last 2 log files
        encoding="utf-8"
    )

    file_handler.suffix = "%Y-%m-%d"

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s"
    )

    file_handler.setFormatter(formatter)

    logger.addHandler(file_handler)

    return logger