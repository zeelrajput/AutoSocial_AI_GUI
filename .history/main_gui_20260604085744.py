import builtins
import contextlib
import getpass
import importlib
import asyncio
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
AGENT_CONFIG_PATH = APP_DATA_DIR / "agent_config.json"
CHROME_PROFILE_DIR_NAMES = {"Default", "Guest Profile"}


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
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(settings):
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def split_chrome_profile_path(path):
    profile_path = Path(path).expanduser()

    if profile_path.name in CHROME_PROFILE_DIR_NAMES or profile_path.name.startswith("Profile "):
        return str(profile_path.parent), profile_path.name

    return str(profile_path), "Default"


def save_agent_profile_config(path):
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    user_data_dir, profile_directory = split_chrome_profile_path(path)
    AGENT_CONFIG_PATH.write_text(
        json.dumps(
            {
                "user_data_dir": user_data_dir,
                "profile_directory": profile_directory,
            },
            indent=4,
        ),
        encoding="utf-8",
    )


def resolve_agent_runner(mode, base_url):
    try:
        from core.agent.agent import main as agent_main

        return lambda: asyncio.run(agent_main(base_url))
    except Exception:
        pass

    candidates = []

    if mode == "local":
        candidates = [
            ("core.agent.local_agent", ["start_local_agent", "main", "run"]),
            ("core.agent.agent_local", ["start_local_agent", "main", "run"]),
        ]
    else:
        candidates = [
            ("core.agent.live_agent", ["start_live_agent", "main", "run"]),
            ("core.agent.agent_live", ["start_live_agent", "main", "run"]),
        ]

    for module_name, function_names in candidates:
        try:
            module = importlib.import_module(module_name)

            for function_name in function_names:
                func = getattr(module, function_name, None)
                if callable(func):
                    return lambda: func()

            return lambda name=module_name: runpy.run_module(name, run_name="__main__")

        except ModuleNotFoundError:
            continue

    fallback_module = "core.agent.agent_local" if mode == "local" else "core.agent.agent_live"
    return lambda: runpy.run_module(fallback_module, run_name="__main__")


class AutoSocialGUI(ctk.CTk):
    def __init__(self, mode="local"):
        super().__init__()

        self.mode = mode
        self.mode_label = "Local" if mode == "local" else "Live"
        self.base_url = LOCAL_BASE_URL if mode == "local" else LIVE_BASE_URL
        self.settings = load_settings()
        self.log_queue = queue.Queue()
        self.agent_thread = None
        self.stop_requested = False
        self.timeline_step_index = 0
        self.timeline_state = "idle"
        self.timeline_step_index = 0
        self.timeline_state = "idle"

        self.email_var = ctk.StringVar(value=self.settings.get("email", ""))
        self.password_var = ctk.StringVar(value="")
        self.base_url_var = ctk.StringVar(value=self.settings.get(f"{mode}_base_url", self.base_url))
        self.profile_path_var = ctk.StringVar(
            value=self.settings.get("chrome_profile_path", str(DEFAULT_PROFILE_PATH))
        )
        self.profile_choice_var = ctk.StringVar(value="1")

        self.title(f"AutoSocial AI Agent - {self.mode_label}")
        self.geometry("1280x780")
        self.minsize(1120, 700)
        self.configure(fg_color="#eef3f8")

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.build_ui()
        self.show_login_page()
        self.after(150, self.drain_log_queue)

    def build_ui(self):
        self.container = ctk.CTkFrame(self, fg_color="#ffffff", corner_radius=18)
        self.container.pack(padx=40, pady=30, fill="both", expand=True)

        self.header = ctk.CTkFrame(self.container, fg_color="#ffffff", height=76, corner_radius=18)
        self.header.pack(fill="x")
        self.header.pack_propagate(False)

        title = ctk.CTkLabel(
            self.header,
            text="â— AutoSocial AI Agent",
            text_color="#111827",
            font=("Segoe UI", 24, "bold"),
        )
        title.pack(side="left", padx=24)

        self.header_stop_btn = ctk.CTkButton(
            self.header,
            text="Stop",
            fg_color="#fee2e2",
            hover_color="#fecaca",
            text_color="#991b1b",
            width=82,
            height=36,
            corner_radius=8,
            command=self.stop_agent,
        )
        self.header_stop_btn.pack(side="right", padx=(8, 30))

        self.connection_badge = ctk.CTkLabel(
            self.header,
            text="â— Not connected",
            text_color="#92400e",
            fg_color="#fef3c7",
            width=128,
            height=36,
            corner_radius=8,
            font=("Segoe UI", 13),
        )
        self.connection_badge.pack(side="right", padx=8)

        self.mode_badge = ctk.CTkLabel(
            self.header,
            text=f"Mode: {self.mode_label}",
            text_color="#1e40af",
            fg_color="#dbeafe",
            width=104,
            height=36,
            corner_radius=8,
            font=("Segoe UI", 13, "bold"),
        )
        self.mode_badge.pack(side="right", padx=8)

        body = ctk.CTkFrame(self.container, fg_color="#ffffff", corner_radius=0)
        body.pack(fill="both", expand=True)

        self.sidebar = ctk.CTkFrame(body, fg_color="#f8fafc", width=250, corner_radius=0)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        self.main = ctk.CTkFrame(body, fg_color="#ffffff", corner_radius=0)
        self.main.pack(side="left", fill="both", expand=True)

        self.build_sidebar()

    def build_sidebar(self):
        ctk.CTkLabel(
            self.sidebar,
            text="Workspace",
            text_color="#111827",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w", padx=32, pady=(30, 20))

        items = [
            ("Login", self.show_login_page),
            ("Chrome Profile", self.show_profile_page),
            ("Dashboard", self.show_dashboard_page),
            ("Instagram", lambda: self.show_platform_page("Instagram")),
            ("Facebook", lambda: self.show_platform_page("Facebook")),
            ("LinkedIn", lambda: self.show_platform_page("LinkedIn")),
            ("X / Twitter", lambda: self.show_platform_page("X / Twitter")),
            ("Settings", self.show_settings_page),
        ]

        for text, command in items:
            ctk.CTkButton(
                self.sidebar,
                text=text,
                fg_color="transparent",
                hover_color="#dbeafe",
                text_color="#334155",
                height=42,
                corner_radius=8,
                anchor="w",
                command=command,
            ).pack(fill="x", padx=28, pady=3)

        spacer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        spacer.pack(fill="both", expand=True)

        self.profile_card = ctk.CTkFrame(
            self.sidebar,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
        )
        self.profile_card.pack(fill="x", padx=28, pady=(0, 30))

        ctk.CTkLabel(
            self.profile_card,
            text="Chrome Profile",
            text_color="#111827",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 4))

        self.profile_status_label = ctk.CTkLabel(
            self.profile_card,
            text="Saved profile ready",
            text_color="#64748b",
            font=("Segoe UI", 12),
        )
        self.profile_status_label.pack(anchor="w", padx=18)

        self.profile_path_label = ctk.CTkLabel(
            self.profile_card,
            text=self.short_path(self.profile_path_var.get()),
            text_color="#64748b",
            font=("Segoe UI", 12),
        )
        self.profile_path_label.pack(anchor="w", padx=18, pady=(0, 14))

    def clear_main(self):
        for child in self.main.winfo_children():
            child.destroy()

    def page_title(self, title, subtitle):
        ctk.CTkLabel(
            self.main,
            text=title,
            text_color="#111827",
            font=("Segoe UI", 24, "bold"),
        ).pack(anchor="w", padx=40, pady=(26, 4))

        ctk.CTkLabel(
            self.main,
            text=subtitle,
            text_color="#64748b",
            font=("Segoe UI", 13),
        ).pack(anchor="w", padx=40)

    def show_login_page(self):
        self.clear_main()
        self.page_title("Login", "Enter server login details before starting the agent.")

        form = ctk.CTkFrame(
            self.main,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
        )
        form.pack(fill="x", padx=40, pady=30)

        self.add_labeled_entry(form, "Base URL", self.base_url_var)
        self.add_labeled_entry(form, "Email", self.email_var)
        self.add_labeled_entry(form, "Password", self.password_var, show="*")

        btn_row = ctk.CTkFrame(form, fg_color="transparent")
        btn_row.pack(fill="x", padx=24, pady=(8, 24))

        ctk.CTkButton(
            btn_row,
            text="Login",
            width=160,
            height=42,
            command=self.gui_login,
        ).pack(side="left")

        ctk.CTkButton(
            btn_row,
            text="Next: Chrome Profile",
            width=190,
            height=42,
            fg_color="#f1f5f9",
            hover_color="#dbeafe",
            text_color="#334155",
            command=self.show_profile_page,
        ).pack(side="left", padx=12)

        self.build_live_output(self.main, compact=False)

    def add_labeled_entry(self, parent, label, variable, show=None):
        ctk.CTkLabel(
            parent,
            text=label.upper(),
            text_color="#64748b",
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=24, pady=(18, 4))

        ctk.CTkEntry(
            parent,
            textvariable=variable,
            show=show,
            height=38,
            corner_radius=8,
            border_color="#dbe3ec",
        ).pack(fill="x", padx=24)

    def gui_login(self):
        if not self.email_var.get().strip():
            messagebox.showwarning("Login", "Please enter email.")
            return

        if not self.password_var.get().strip():
            messagebox.showwarning("Login", "Please enter password.")
            return

        self.settings["email"] = self.email_var.get().strip()
        self.settings[f"{self.mode}_base_url"] = self.base_url_var.get().strip()
        save_settings(self.settings)

        self.write_log("Login details saved for this GUI session.")
        self.write_log("Next step: choose Chrome profile.")
        self.timeline_step_index = 1
        self.timeline_state = "active"
        self.show_profile_page()

    def show_profile_page(self):
        self.clear_main()
        self.page_title("Chrome Profile", "Choose saved profile or select a new Chrome profile folder.")

        card = ctk.CTkFrame(
            self.main,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
        )
        card.pack(fill="x", padx=40, pady=30)

        ctk.CTkLabel(
            card,
            text="Saved profile path",
            text_color="#111827",
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w", padx=24, pady=(24, 8))

        ctk.CTkEntry(
            card,
            textvariable=self.profile_path_var,
            height=38,
            corner_radius=8,
            border_color="#dbe3ec",
        ).pack(fill="x", padx=24)

        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=24)

        ctk.CTkButton(
            row,
            text="Use Saved Profile",
            width=170,
            height=42,
            command=self.use_saved_profile,
        ).pack(side="left")

        ctk.CTkButton(
            row,
            text="Change / Select New Profile",
            width=220,
            height=42,
            fg_color="#f1f5f9",
            hover_color="#dbeafe",
            text_color="#334155",
            command=self.select_profile_folder,
        ).pack(side="left", padx=12)

        ctk.CTkButton(
            row,
            text="Connect",
            width=160,
            height=42,
            fg_color="#f1f5f9",
            hover_color="#dbeafe",
            text_color="#334155",
            command=self.use_saved_profile,
        ).pack(side="left")

        self.build_live_output(self.main, compact=False)

    def use_saved_profile(self):
        self.profile_choice_var.set("1")
        self.settings["chrome_profile_path"] = self.profile_path_var.get().strip()
        save_agent_profile_config(self.profile_path_var.get().strip())
        save_settings(self.settings)
        self.refresh_profile_card()
        self.write_log("Using saved Chrome profile.")
        self.timeline_step_index = 2
        self.timeline_state = "active"
        self.show_dashboard_page()
        self.start_agent()

    def select_profile_folder(self):
        folder = filedialog.askdirectory(title="Select Chrome Profile Folder")

        if not folder:
            return

        self.profile_choice_var.set("1")
        self.profile_path_var.set(folder)
        self.settings["chrome_profile_path"] = folder
        save_agent_profile_config(folder)
        save_settings(self.settings)
        self.refresh_profile_card()
        self.write_log(f"New Chrome profile selected: {folder}")
        self.timeline_step_index = 2
        self.timeline_state = "active"
        self.show_dashboard_page()
        self.start_agent()

    def show_dashboard_page(self):
        self.clear_main()
        self.page_title("Agent Control Panel", "Start the agent and monitor platform automation from here.")

        row = ctk.CTkFrame(self.main, fg_color="transparent")
        row.pack(fill="x", padx=40, pady=(28, 28))

        self.server_card_value = self.create_card(row, "SERVER", "Not connected")
        self.agent_card_value = self.create_card(row, "AGENT", "Stopped")
        self.task_card_value = self.create_card(row, "CURRENT TASK", "Waiting")
        self.status_card_value = self.create_card(row, "LAST STATUS", "Ready")

        middle = ctk.CTkFrame(self.main, fg_color="transparent")
        middle.pack(fill="x", padx=40)

        self.build_timeline(middle)
        self.build_quick_actions(middle)
        self.build_live_output(self.main, compact=False)
        self.update_timeline()

    def create_card(self, parent, label, value):
        card = ctk.CTkFrame(
            parent,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
            height=112,
        )
        card.pack(side="left", fill="x", expand=True, padx=(0, 20))
        card.pack_propagate(False)

        ctk.CTkLabel(
            card,
            text=label,
            text_color="#64748b",
            font=("Segoe UI", 12),
        ).pack(anchor="w", padx=24, pady=(24, 6))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            text_color="#111827",
            font=("Segoe UI", 16, "bold"),
        )
        value_label.pack(anchor="w", padx=24)

        return value_label

    def build_timeline(self, parent):
        timeline = ctk.CTkFrame(
            parent,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
            height=220,
        )
        timeline.pack(side="left", fill="both", expand=True, padx=(0, 22))
        timeline.pack_propagate(False)

        ctk.CTkLabel(
            timeline,
            text="Task Timeline",
            text_color="#111827",
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w", padx=24, pady=(22, 12))

        self.timeline_rows = []
        interactive_steps = [
            ("Login ready", self.show_login_page),
            ("Chrome profile selected", self.show_profile_page),
            ("Agent connected", self.start_agent),
            ("Waiting for task", self.show_dashboard_page),
        ]

        for index, (step, command) in enumerate(interactive_steps):
            line = ctk.CTkFrame(timeline, fg_color="transparent", height=34)
            line.pack(fill="x", padx=24, pady=3)
            line.pack_propagate(False)

            step_btn = ctk.CTkButton(
                line,
                text=f"{index + 1}.  {step}",
                anchor="w",
                height=32,
                corner_radius=8,
                fg_color="#f8fafc",
                hover_color="#dbeafe",
                text_color="#334155",
                font=("Segoe UI", 13),
                command=command,
            )
            step_btn.pack(side="left", fill="x", expand=True)

            status_label = ctk.CTkLabel(
                line,
                text="Pending",
                width=78,
                height=28,
                corner_radius=8,
                fg_color="#f1f5f9",
                text_color="#64748b",
                font=("Segoe UI", 11, "bold"),
            )
            status_label.pack(side="right", padx=(10, 0))

            self.timeline_rows.append((step_btn, status_label))

        self.update_timeline()
        return

        self.timeline_labels = []
        steps = [
            "Login ready",
            "Chrome profile selected",
            "Agent connected",
            "Waiting for task",
        ]

        for step in steps:
            line = ctk.CTkFrame(timeline, fg_color="transparent")
            line.pack(anchor="w", padx=30, pady=4)

            dot = ctk.CTkLabel(line, text="â—", text_color="#94a3b8", font=("Segoe UI", 20, "bold"), width=24)
            dot.pack(side="left")

            label = ctk.CTkLabel(line, text=step, text_color="#334155", font=("Segoe UI", 13))
            label.pack(side="left", padx=10)

            self.timeline_labels.append((dot, label))

    def update_timeline(self):
        if not hasattr(self, "timeline_rows"):
            return

        for index, (button, status_label) in enumerate(self.timeline_rows):
            if self.timeline_state == "error" and index == self.timeline_step_index:
                button.configure(fg_color="#fee2e2", text_color="#991b1b")
                status_label.configure(text="Error", fg_color="#fee2e2", text_color="#991b1b")
            elif index < self.timeline_step_index:
                button.configure(fg_color="#ecfdf5", text_color="#166534")
                status_label.configure(text="Done", fg_color="#dcfce7", text_color="#166534")
            elif index == self.timeline_step_index:
                button.configure(fg_color="#dbeafe", text_color="#1e40af")
                status_label.configure(text="Active", fg_color="#bfdbfe", text_color="#1e40af")
            else:
                button.configure(fg_color="#f8fafc", text_color="#334155")
                status_label.configure(text="Pending", fg_color="#f1f5f9", text_color="#64748b")

    def build_quick_actions(self, parent):
        actions = ctk.CTkFrame(
            parent,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
            width=382,
            height=220,
        )
        actions.pack(side="right", fill="y")
        actions.pack_propagate(False)

        ctk.CTkLabel(
            actions,
            text="Quick Actions",
            text_color="#111827",
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w", padx=24, pady=(22, 18))

        grid = ctk.CTkFrame(actions, fg_color="transparent")
        grid.pack(fill="x", padx=24)

        buttons = [
            ("Start Agent", self.start_agent, "#2563eb", "#ffffff"),
            ("Stop Agent", self.stop_agent, "#f1f5f9", "#334155"),
            ("Open Logs", self.open_logs, "#f1f5f9", "#334155"),
            ("Profile Setup", self.show_profile_page, "#f1f5f9", "#334155"),
            ("Clear Logs", self.clear_logs, "#f1f5f9", "#334155"),
            ("Exit", self.destroy, "#fee2e2", "#991b1b"),
        ]

        for index, (text, command, color, text_color) in enumerate(buttons):
            ctk.CTkButton(
                grid,
                text=text,
                command=command,
                fg_color=color,
                hover_color="#dbeafe",
                text_color=text_color,
                height=40,
                corner_radius=8,
            ).grid(row=index // 2, column=index % 2, padx=8, pady=8, sticky="ew")

        grid.grid_columnconfigure(0, weight=1)
        grid.grid_columnconfigure(1, weight=1)

    def build_live_output(self, parent, compact=False):
        frame = ctk.CTkFrame(parent, fg_color="#0f172a", corner_radius=10, height=190 if not compact else 120)
        frame.pack(fill="x", padx=40, pady=(28, 30))
        frame.pack_propagate(False)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.pack(fill="x", padx=24, pady=(16, 6))

        ctk.CTkLabel(
            top,
            text="Live Output",
            text_color="#ffffff",
            font=("Segoe UI", 17, "bold"),
        ).pack(side="left")

        ctk.CTkButton(
            top,
            text="Open Full Error Log",
            fg_color="#1e293b",
            hover_color="#334155",
            text_color="#f8fafc",
            width=170,
            height=34,
            corner_radius=8,
            command=self.open_logs,
        ).pack(side="right")

        self.logs_box = ctk.CTkTextbox(
            frame,
            fg_color="#0f172a",
            text_color="#dbeafe",
            border_width=0,
            font=("Consolas", 12),
        )
        self.logs_box.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        self.logs_box.configure(state="disabled")

    def show_platform_page(self, platform):
        self.clear_main()
        self.page_title(platform, f"Status and logs for {platform} automation.")
        self.build_live_output(self.main, compact=False)

    def show_settings_page(self):
        self.clear_main()
        self.page_title("Settings", "Configure base URL and Chrome profile path.")

        form = ctk.CTkFrame(
            self.main,
            fg_color="#ffffff",
            border_color="#e2e8f0",
            border_width=1,
            corner_radius=10,
        )
        form.pack(fill="x", padx=40, pady=30)

        self.add_labeled_entry(form, "Base URL", self.base_url_var)
        self.add_labeled_entry(form, "Chrome Profile Path", self.profile_path_var)

        ctk.CTkButton(
            form,
            text="Save Settings",
            width=160,
            height=42,
            command=self.save_gui_settings,
        ).pack(anchor="w", padx=24, pady=24)

    def save_gui_settings(self):
        self.settings["email"] = self.email_var.get().strip()
        self.settings[f"{self.mode}_base_url"] = self.base_url_var.get().strip()
        self.settings["chrome_profile_path"] = self.profile_path_var.get().strip()
        save_settings(self.settings)
        self.refresh_profile_card()
        self.write_log("Settings saved.")

    def start_agent(self):
        if self.agent_thread and self.agent_thread.is_alive():
            self.write_log("Agent is already running.")
            return

        if not self.email_var.get().strip() or not self.password_var.get().strip():
            messagebox.showwarning("Start Agent", "Please enter email and password first.")
            self.show_login_page()
            return

        self.save_gui_settings()
        self.stop_requested = False
        self.write_log(f"Starting {self.mode_label} agent...")
        self.set_status("Connecting", "Starting", "Waiting", "Starting")

        self.agent_thread = threading.Thread(target=self.run_agent_thread, daemon=True)
        self.agent_thread.start()

    def run_agent_thread(self):
        profile_choice = self.profile_choice_var.get() or "1"
        base_url = self.base_url_var.get().strip() or self.base_url
        runner = resolve_agent_runner(self.mode, base_url)

        try:
            with redirected_output(self.log_queue):
                with patched_terminal_inputs(
                    email=self.email_var.get().strip(),
                    password=self.password_var.get(),
                    profile_choice=profile_choice,
                ):
                    runner()

            self.log_queue.put("Agent finished.")
            self.after(0, lambda: self.set_status("Disconnected", "Stopped", "None", "Finished"))

        except Exception as exc:
            error_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
            self.log_queue.put("Agent failed:")
            self.log_queue.put(error_text)
            self.after(0, lambda: self.set_status("Error", "Stopped", "None", "Failed"))

    def stop_agent(self):
        self.stop_requested = True
        self.write_log("Stop requested. If the agent has a loop, connect this button to its stop flag.")
        self.set_status("Disconnected", "Stopping", "None", "Stop requested")

    def open_logs(self):
        log_dir = Path.cwd() / "core" / "automation_engine" / "platforms"
        messagebox.showinfo("Logs", f"Open this folder manually:\n{log_dir}")

    def clear_logs(self):
        if hasattr(self, "logs_box"):
            self.logs_box.configure(state="normal")
            self.logs_box.delete("1.0", "end")
            self.logs_box.configure(state="disabled")

    def write_log(self, message):
        if not hasattr(self, "logs_box"):
            return

        self.logs_box.configure(state="normal")
        self.logs_box.insert("end", str(message) + "\n")
        self.logs_box.see("end")
        self.logs_box.configure(state="disabled")

    def drain_log_queue(self):
        while True:
            try:
                line = self.log_queue.get_nowait()
            except queue.Empty:
                break

            self.write_log(line)
            self.update_status_from_log(line)

        self.after(150, self.drain_log_queue)

    def update_status_from_log(self, line):
        lower = str(line).lower()

        if "agent connected" in lower:
            self.set_status("Connected", "Running", "Waiting", "Connected")

        elif "task received" in lower:
            self.set_status("Connected", "Running", "Task received", "Running")

        elif "platform:" in lower:
            platform = line.split(":", 1)[-1].strip()
            self.set_status("Connected", "Running", platform, "Running")

        elif "automation completed" in lower or "reply task completed" in lower:
            self.set_status("Connected", "Running", "Waiting", "Success")

        elif "connection closed" in lower or "failed" in lower or "error" in lower:
            self.set_status("Error", "Running", "Check logs", "Error")

    def set_status(self, server, agent, task, status):
        if server == "Connected":
            self.timeline_step_index = 3
            self.timeline_state = "active"
        elif server == "Connecting":
            self.timeline_step_index = 2
            self.timeline_state = "active"
        elif server == "Error":
            self.timeline_step_index = min(self.timeline_step_index, 2)
            self.timeline_state = "error"
        elif agent in ("Stopped", "Stopping"):
            self.timeline_state = "idle"

        if hasattr(self, "server_card_value"):
            self.server_card_value.configure(text=server)
            self.agent_card_value.configure(text=agent)
            self.task_card_value.configure(text=task)
            self.status_card_value.configure(text=status)

        if server == "Connected":
            self.connection_badge.configure(text="â— Connected", text_color="#166534", fg_color="#dcfce7")
        elif server == "Error":
            self.connection_badge.configure(text="â— Error", text_color="#991b1b", fg_color="#fee2e2")
        else:
            self.connection_badge.configure(text="â— Not connected", text_color="#92400e", fg_color="#fef3c7")

        self.update_timeline()

    def refresh_profile_card(self):
        self.profile_path_label.configure(text=self.short_path(self.profile_path_var.get()))

    def short_path(self, path):
        path = str(path or "")
        if len(path) <= 28:
            return path
        return path[:25] + "..."


def run_app(mode="local"):
    app = AutoSocialGUI(mode=mode)
    app.mainloop()
