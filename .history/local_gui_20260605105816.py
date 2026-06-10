import os
import sys
from pathlib import Path
from dotenv import load_dotenv


def get_app_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_DIR = get_app_dir()
load_dotenv(APP_DIR / ".env")

from main_gui import run_app


if __name__ == "__main__":
    run_app(mode="local")