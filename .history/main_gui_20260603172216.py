import builtins
import contextlib
import getpass
import importlib
import json
import queue
import runpy
import sys
import threading
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk


APP_NAME = "AutoSocialAI"
LOCAL_BASE_URL = "http://127.0.0.1:8000"
LIVE_BASE_URL = "https://your-live-server.com"

APP_DATA_DIR = Path.home() / "AppData" / "Local" / APP_NAME
SETTINGS_PATH = APP_DATA_DIR / "gui_settings.json"
DEFAULT_PROFILE_PATH = APP_DATA_DIR / "chrome_profile"


class QueueWriter:
    def __init__(self, log_queue):
        self.log_queue = log_queue

    def write(self, text):
        text = str(text)
        if text.strip():
            self.log_queue.put(text.rstrip())

    def flush(self):
        pass


@contextlib.contextmanager
def patched_terminal_inputs(email, password, profile_choice):
    original_input = builtins.input
    original_getpass = getpass.getpass

    answers = {
        "email": email,
        "password": password,
        "select option": profile_choice,
        "option": profile_choice,
    }

    def gui_input(prompt=""):
        prompt_text = str(prompt).lower()

        if "email" in prompt_text:
            return answers["email"]

        if "password" in prompt_text:
            return answers["password"]

        if "select option" in prompt_text or "option" in prompt_text:
            return answers["select option"]

        return original_input(prompt)

    def gui_getpass(prompt="Password: "):
        return password

    builtins.input = gui_input
    getpass.getpass = gui_getpass

    try:
        yield
    finally:
        builtins.input = original_input
        getpass.getpass = original_getpass


@contextlib.contextmanager
def redirected_output(log_queue):
    original_stdout = sys.stdout
    original_stderr = sys.stderr

    writer = QueueWriter(log_queue)
    sys.stdout = writer
    sys.stderr = writer

    try:
        yield
    finally:
        sys.stdout = original_stdout
        sys.stderr = original_stderr


def load_settings():
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)

    if not SETTINGS_PATH.exists():
        return {}

    try: