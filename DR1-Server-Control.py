"""Desktop controller; packaged EXE uses the existing project and Python installation."""

import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
import urllib.request
import uuid
import webbrowser

URL = "http://127.0.0.1:8765"


def locations():
    base = (
        Path(sys.executable).resolve().parent
        if getattr(sys, "frozen", False)
        else Path(__file__).resolve().parent
    )
    config = base / "DR1-Server-Control.json"
    data = json.loads(config.read_text()) if config.exists() else {}
    root = Path(data.get("project", str(base)))
    python = data.get("python") or (
        sys.executable if not getattr(sys, "frozen", False) else shutil.which("python")
    )
    if not (root / "Start-DR1Server.py").is_file() or not python or not Path(python).is_file():
        raise RuntimeError(
            "Project/Python not found. Rebuild the controller or update DR1-Server-Control.json beside the EXE."
        )
    return root, python


def health():
    try:
        with urllib.request.urlopen(URL + "/health", timeout=1) as response:
            data = json.load(response)
        return data.get("service") == "dr1-persistent" and data.get("ready") is True
    except (OSError, ValueError):
        return False


class Control:
    def __init__(self, window, root, python, smoke=False):
        self.window = window
        self.root = root
        self.python = python
        self.process = None
        self.game = None
        self.log = None
        self.stop_path = None
        self.stopping = False
        self.quitting = False
        self.smoke = smoke
        self.messages = queue.Queue()
        self.checking = False
        self.online = False
        self.initial_check = True
        self.runtime = root / "outputs/dirtforever/runtime/controller"
        self.runtime.mkdir(parents=True, exist_ok=True)
        window.title("DiRT Preservation Server")
        window.geometry("490x310")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self.minimize)
        frame = ttk.Frame(window, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="DiRT Preservation", font=("Segoe UI", 19, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Persistent local server", font=("Segoe UI", 11)).pack(
            anchor="w", pady=(0, 16)
        )
        self.status = tk.StringVar(value="Checking server…")
        ttk.Label(frame, textvariable=self.status, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.detail = tk.StringVar(value="The server stays running when you close the game.")
        ttk.Label(frame, textvariable=self.detail, wraplength=440).pack(anchor="w", pady=(7, 15))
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
        ttk.Button(bottom, text="Open logs", command=lambda: os.startfile(self.runtime)).pack(
            side="left"
        )
        ttk.Button(bottom, text="Quit", command=self.quit).pack(side="right")
        ttk.Label(
            frame,
            text="Close (×) minimizes. Quit stops a server started here.",
            font=("Segoe UI", 9),
        ).pack(anchor="w")
        window.after(50, self.poll)

    def minimize(self):
        self.window.iconify()

    def start(self):
        if self.process or self.online:
            return
        self.stop_path = self.runtime / ("stop-" + uuid.uuid4().hex)
        self.log = (self.runtime / ("server-" + time.strftime("%Y%m%d-%H%M%S") + ".log")).open(
            "a", encoding="utf-8"
        )
        env = os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        try:
            self.process = subprocess.Popen(
                [
                    self.python,
                    str(self.root / "Start-DR1Server.py"),
                    "--stop-file",
                    str(self.stop_path),
                ],
                cwd=self.root,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=self.log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            self.status.set("Starting…")
            self.detail.set("Preparing the event queue and game connection.")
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
        with path.open("a", encoding="utf-8") as log:
            self.game = subprocess.Popen(
                [self.python, str(self.root / "Start-DR1.py"), "--persistent-server"],
                cwd=self.root,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        self.detail.set("Launching through Steam. If it fails, check the game log.")

    def poll(self):
        if self.process and self.process.poll() is not None:
            code = self.process.returncode
            self.process = None
            self.log.close()
            self.log = None
            self.stop_path.unlink(missing_ok=True)
            self.detail.set(
                "Server stopped."
                if self.stopping
                else f"Server exited (code {code}). Open logs for details."
            )
            self.stopping = False
            if self.quitting:
                self.window.destroy()
                return
        try:
            self.online = self.messages.get_nowait()
            self.checking = False
            if self.initial_check:
                self.initial_check = False
                if not self.online and not self.smoke:
                    self.start()
            if self.stopping:
                self.status.set("Stopping…")
            elif self.online:
                self.status.set("Running")
                if not self.process:
                    self.detail.set("An existing server is running. This window will not stop it.")
            elif self.process:
                self.status.set("Starting…")
            else:
                self.status.set("Stopped")
        except queue.Empty:
            pass
        self.start_button.configure(state="disabled" if self.process or self.online else "normal")
        self.stop_button.configure(
            state="normal" if self.process and not self.stopping else "disabled"
        )
        self.game_button.configure(
            state=(
                "normal"
                if self.online
                and not self.stopping
                and not (self.game and self.game.poll() is None)
                else "disabled"
            )
        )
        if not self.checking:
            self.checking = True
            threading.Thread(target=lambda: self.messages.put(health()), daemon=True).start()
        self.window.after(500, self.poll)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", type=Path)
    args = parser.parse_args()
    window = tk.Tk()
    try:
        root, python = locations()
        app = Control(window, root, python, bool(args.smoke_test))
    except Exception as exc:
        messagebox.showerror("DiRT server controller", str(exc))
        window.destroy()
        return
    if args.smoke_test:

        def done():
            args.smoke_test.write_text(
                json.dumps({"ui": "created", "status": app.status.get(), "project": str(root)})
            )
            window.destroy()

        window.after(1800, done)
    window.mainloop()


if __name__ == "__main__":
    main()
