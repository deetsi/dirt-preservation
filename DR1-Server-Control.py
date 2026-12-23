"""Self-contained desktop controller and frozen worker entrypoint for DiRT Rally Preservation."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import webbrowser

from dr1.setup import (
    ensure_ready,
    find_steam_game,
    is_frozen,
    load_user_settings,
    normalize_game_dir,
    resource_root,
    runtime_paths,
    save_user_settings,
)

URL = "http://127.0.0.1:8765"


def _run_script_main(script_path: Path, module_name: str, argv: list[str]) -> int:
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load worker script: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(argv) or 0)


def dispatch_worker(argv: list[str]) -> int | None:
    """Run headless worker modes when invoked as a subprocess of the standalone EXE."""
    if not argv:
        return None
    mode = argv[0]
    rest = argv[1:]
    root = resource_root()
    if mode == "--worker-server":
        return _run_script_main(root / "Start-DR1Server.py", "dr1_worker_server", rest)
    if mode == "--worker-game":
        return _run_script_main(root / "Start-DR1.py", "dr1_worker_game", rest)
    if mode == "--worker-capture":
        return _run_script_main(root / "outputs/capture-egonet.py", "dr1_worker_capture", rest)
    return None


def health_info() -> dict | None:
    try:
        with urllib.request.urlopen(URL + "/health", timeout=1) as response:
            data = json.load(response)
        if data.get("service") == "dr1-persistent" and data.get("ready") is True:
            return data
        return None
    except (OSError, ValueError):
        return None


def health() -> bool:
    return health_info() is not None


class Control:
    def __init__(self, window, smoke: bool = False):
        import tkinter as tk
        from tkinter import ttk

        self.window = window
        self.root = resource_root()
        self.paths = runtime_paths()
        self.runtime = self.paths["logs"]
        self.runtime.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.paths["user_settings"]
        self.user_settings = load_user_settings(self.settings_path)
        self.game_dir = find_steam_game(self.user_settings.get("game_dir"))
        if self.game_dir and self.user_settings.get("game_dir") != str(self.game_dir):
            self.user_settings["game_dir"] = str(self.game_dir)
            save_user_settings(self.settings_path, self.user_settings)

        self.process = None
        self.game = None
        self.log = None
        self.stop_path = None
        self.stopping = False
        self.preparing = False
        self.quitting = False
        self.smoke = smoke
        self.messages = queue.Queue()
        self.setup_events = queue.Queue()
        self.checking = False
        self.online = False
        self.last_health = None
        self.initial_check = True

        window.title("DiRT Rally Preservation")
        window.geometry("540x360")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.minimize)

        frame = ttk.Frame(window, padding=22)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="DiRT Rally Preservation", font=("Segoe UI", 18, "bold")).pack(
            anchor="w"
        )
        subtitle = (
            "Standalone local server (no Python install required)"
            if is_frozen()
            else "Persistent local server"
        )
        ttk.Label(frame, text=subtitle, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 14))

        self.status = tk.StringVar(value="Checking server…")
        ttk.Label(frame, textvariable=self.status, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.detail = tk.StringVar(
            value="First run automatically prepares the game catalog and local TLS certificate."
        )
        ttk.Label(frame, textvariable=self.detail, wraplength=490).pack(anchor="w", pady=(6, 12))

        game_row = ttk.Frame(frame)
        game_row.pack(fill="x", pady=(0, 14))
        self.game_label = tk.StringVar(value=self._format_game_label())
        ttk.Label(game_row, textvariable=self.game_label, font=("Segoe UI", 9)).pack(
            side="left", fill="x", expand=True
        )
        self.browse_button = ttk.Button(
            game_row, text="Game folder…", command=self.pick_game_folder
        )
        self.browse_button.pack(side="right")

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x")
        self.start_button = ttk.Button(buttons, text="Start server", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(buttons, text="Stop server", command=self.stop)
        self.stop_button.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Open dashboard", command=lambda: webbrowser.open(URL)).pack(
            side="left"
        )

        bottom = ttk.Frame(frame)
        bottom.pack(fill="x", pady=12)
        self.game_button = ttk.Button(bottom, text="Start game", command=self.start_game)
        self.game_button.pack(side="left", padx=(0, 8))
        ttk.Button(bottom, text="Open logs", command=self.open_logs).pack(side="left", padx=(0, 8))
        ttk.Button(bottom, text="Data folder", command=self.open_data_dir).pack(side="left")
        ttk.Button(bottom, text="Quit", command=self.quit).pack(side="right")

        ttk.Label(
            frame,
            text="Close (×) minimizes. Quit stops a server started here.",
            font=("Segoe UI", 9),
        ).pack(anchor="w")

        window.after(50, self.poll)

    def _format_game_label(self) -> str:
        if self.game_dir:
            text = str(self.game_dir)
            if len(text) > 54:
                text = "…" + text[-53:]
            return f"Game: {text}"
        return "Game: Not detected — click Game folder… to select DiRT Rally"

    def open_logs(self):
        self.runtime.mkdir(parents=True, exist_ok=True)
        os.startfile(self.runtime)

    def open_data_dir(self):
        target = self.paths["data"].parent if is_frozen() else self.paths["data"]
        target.mkdir(parents=True, exist_ok=True)
        os.startfile(target)

    def pick_game_folder(self):
        from tkinter import filedialog, messagebox

        initial = (
            str(self.game_dir)
            if self.game_dir
            else r"C:\Program Files (x86)\Steam\steamapps\common"
        )
        chosen = filedialog.askdirectory(
            title="Select DiRT Rally installation folder", initialdir=initial
        )
        if not chosen:
            return
        found = normalize_game_dir(chosen)
        if found is None:
            messagebox.showerror(
                "DiRT Rally not found",
                "That folder does not contain both drt.exe and game.bin.\n"
                "Choose your Steam DiRT Rally folder (e.g. steamapps\\common\\DiRT Rally).",
            )
            return
        self.game_dir = found
        self.user_settings["game_dir"] = str(found)
        save_user_settings(self.settings_path, self.user_settings)
        self.game_label.set(self._format_game_label())
        if not self.online and not self.process and not self.preparing:
            self.detail.set("Game folder saved. Click Start server when ready.")

    def minimize(self):
        self.window.iconify()

    def _server_command(self, stop_path: Path) -> list[str]:
        if is_frozen():
            return [sys.executable, "--worker-server", "--stop-file", str(stop_path)]
        return [
            sys.executable,
            str(self.root / "Start-DR1Server.py"),
            "--stop-file",
            str(stop_path),
        ]

    def _game_command(self) -> list[str]:
        extra = ["--persistent-server"]
        if self.game_dir:
            extra += ["--game", str(self.game_dir)]
        if is_frozen():
            return [sys.executable, "--worker-game"] + extra
        return [sys.executable, str(self.root / "Start-DR1.py")] + extra

    def start(self):
        if self.process or self.online or self.preparing:
            return
        if self.game_dir is None:
            self.game_dir = find_steam_game()
            self.game_label.set(self._format_game_label())
        if self.game_dir is None:
            self.status.set("Game folder needed")
            self.detail.set(
                "Select your DiRT Rally folder (containing drt.exe and game.bin) first."
            )
            return
        self.preparing = True
        self.status.set("Preparing…")
        self.detail.set("Checking game catalog and local TLS certificates…")
        threading.Thread(target=self._prepare_and_launch, daemon=True).start()

    def _prepare_and_launch(self):
        try:
            ensure_ready(
                game_dir=self.game_dir,
                status_cb=lambda msg: self.setup_events.put(("status", msg)),
            )
            self.setup_events.put(("ready", None))
        except Exception as exc:
            self.setup_events.put(("error", str(exc)))

    def _spawn_server_process(self):
        from tkinter import messagebox

        self.stop_path = self.runtime / ("stop-" + uuid.uuid4().hex)
        self.log = (self.runtime / ("server-" + time.strftime("%Y%m%d-%H%M%S") + ".log")).open(
            "a", encoding="utf-8"
        )
        env = os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        try:
            self.process = subprocess.Popen(
                self._server_command(self.stop_path),
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=self.log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.status.set("Starting…")
            self.detail.set("Starting dashboard and local game bridge…")
        except OSError as exc:
            self.log.close()
            self.log = None
            messagebox.showerror("Server start failed", str(exc))

    def stop(self):
        if self.process and not self.stopping:
            self.stop_path.touch()
            self.stopping = True
            self.status.set("Stopping…")
            self.detail.set("Waiting for requests to finish and files to close.")

    def quit(self):
        self.quitting = True
        if self.process:
            self.stop()
        else:
            self.window.destroy()

    def start_game(self):
        if not self.online or (self.game and self.game.poll() is None):
            return
        path = self.runtime / ("game-" + time.strftime("%Y%m%d-%H%M%S") + ".log")
        env = os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        with path.open("a", encoding="utf-8") as log:
            self.game = subprocess.Popen(
                self._game_command(),
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        self.detail.set("Launching through Steam. If it does not open, click Open logs.")

    def _drain_setup_events(self):
        from tkinter import messagebox

        while True:
            try:
                kind, payload = self.setup_events.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                self.detail.set(payload)
            elif kind == "ready":
                self.preparing = False
                if not self.quitting:
                    self._spawn_server_process()
            elif kind == "error":
                self.preparing = False
                self.status.set("Setup failed")
                self.detail.set(payload)
                messagebox.showerror("First-run setup failed", payload)

    def poll(self):
        self._drain_setup_events()
        if self.process and self.process.poll() is not None:
            code = self.process.returncode
            self.process = None
            if self.log:
                self.log.close()
                self.log = None
            if self.stop_path:
                self.stop_path.unlink(missing_ok=True)
            self.detail.set(
                "Server stopped."
                if self.stopping
                else f"Server exited (code {code}). Click Open logs for details."
            )
            self.stopping = False
            if self.quitting:
                self.window.destroy()
                return
        try:
            info = self.messages.get_nowait()
            self.last_health = info
            self.online = info is not None
            self.checking = False
            if self.initial_check:
                self.initial_check = False
                if not self.online and not self.smoke and self.game_dir is not None:
                    self.start()
            if self.stopping:
                self.status.set("Stopping…")
            elif self.preparing:
                self.status.set("Preparing…")
            elif self.online:
                if info.get("delta_enabled"):
                    offset = info.get("delta_wr_offset_percent")
                    tag = f"WR {offset:+.1f}%" if isinstance(offset, (int, float)) else "active"
                    self.status.set(f"Running · Deltas {tag}")
                else:
                    self.status.set("Running")
                if not self.process:
                    self.detail.set("An existing server is running. This window will not stop it.")
                elif self.detail.get().startswith("Starting dashboard"):
                    self.detail.set("Ready. Open dashboard to browse events or click Start game.")
            elif self.process:
                self.status.set("Starting…")
            elif self.game_dir is None:
                self.status.set("Game folder needed")
            else:
                self.status.set("Stopped")
        except queue.Empty:
            pass
        self.start_button.configure(
            state="disabled" if self.process or self.online or self.preparing else "normal"
        )
        self.stop_button.configure(
            state="normal" if self.process and not self.stopping else "disabled"
        )
        self.browse_button.configure(state="disabled" if self.preparing else "normal")
        self.game_button.configure(
            state=(
                "normal"
                if self.online
                and not self.stopping
                and not self.preparing
                and not (self.game and self.game.poll() is None)
                else "disabled"
            )
        )
        if not self.checking:
            self.checking = True
            threading.Thread(target=lambda: self.messages.put(health_info()), daemon=True).start()
        self.window.after(500, self.poll)


def main(argv=None):
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    worker_rc = dispatch_worker(raw_argv)
    if worker_rc is not None:
        return worker_rc

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test", type=Path)
    args = parser.parse_args(raw_argv)

    import tkinter as tk
    from tkinter import messagebox

    window = tk.Tk()
    try:
        app = Control(window, bool(args.smoke_test))
    except Exception as exc:
        messagebox.showerror("DiRT Rally Preservation", str(exc))
        window.destroy()
        return 1
    if args.smoke_test:

        def done():
            args.smoke_test.write_text(
                json.dumps(
                    {
                        "ui": "created",
                        "status": app.status.get(),
                        "project": str(app.root),
                        "frozen": is_frozen(),
                        "data_dir": str(app.paths["data"]),
                        "game_detected": app.game_dir is not None,
                    }
                ),
                encoding="utf-8",
            )
            window.destroy()

        window.after(1800, done)
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
