"""Run from normal PowerShell: python Start-DR1.py. Owns only its two child processes."""

import argparse
import datetime
import json
import os
from pathlib import Path
import queue
import signal
import socket
import subprocess
import sys
import threading
import time

from dr1.setup import find_steam_game, is_frozen, resource_root, runtime_paths

ROOT = resource_root()
SERVER_ROOT = ROOT / "outputs/dirtforever"
GAME = Path(r"C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe")


def resolve_game_exe(game_arg):
    if game_arg is None:
        detected = find_steam_game()
        return (detected / "drt.exe") if detected is not None else GAME
    path = Path(game_arg)
    return path / "drt.exe" if path.is_dir() else path


def commands(
    cert,
    seconds,
    second_daily=True,
    single_event_hook=True,
    weekly=False,
    monthly=False,
    special=False,
    service_test=False,
    game=None,
    capture_output_dir=None,
):
    server = [
        sys.executable,
        "-u",
        "-m",
        "dr1server.server",
        "--cert",
        str(cert / "server-cert.pem"),
        "--key",
        str(cert / "server-key.pem"),
        "--event-file",
        "data/dr1/test-event.json",
        "--enable-delta",
        "--delta-registry",
        "data/dr1/delta-registry.json",
    ]
    if second_daily:
        server += ["--extra-event-file", "data/dr1/second-daily.json"]
    if special:
        server += ["--extra-event-file", "data/dr1/special-test.json"]
    if service_test:
        server += ["--extra-event-file", "data/dr1/service-test.json"]
    elif weekly or monthly:
        server += ["--extra-event-file", "data/dr1/weekly-test.json"]
    if monthly:
        server += ["--extra-event-file", "data/dr1/monthly-test.json"]
    if is_frozen():
        capture = [sys.executable, "--worker-capture"]
    else:
        capture = [sys.executable, "-u", str(ROOT / "outputs/capture-egonet.py")]
    capture += [
        "--seconds",
        str(seconds),
        "--redirect-port",
        "8443",
        "--dr1-certificate",
        "--certificate-dir",
        str(cert),
        "--observe-delta-state",
        "--observe-restrictions",
    ]
    if capture_output_dir is not None:
        capture += ["--output-dir", str(capture_output_dir)]
    if single_event_hook:
        capture += ["--single-event-delta"]
    if monthly:
        capture += ["--observe-stage-ids"]
    if game is not None:
        capture += ["--game", str(game)]
    return server, capture


def unrestricted_copy(source, destination):
    """Diagnostic copy: preserve event identity and all fields except class restriction."""
    document = json.loads(source.read_text(encoding="utf-8"))
    document["Restrictions"]["VehicleClassIDs"] = []
    destination.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return destination


class Child:
    def __init__(self, name, command, cwd, env, logs):
        self.name = name
        self.lines = queue.Queue()
        self.log = (logs / (name + ".log")).open("w", encoding="utf-8")
        try:
            self.process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        except BaseException:
            self.log.close()
            raise
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            for line in self.process.stdout:
                self.log.write(line)
                self.log.flush()
                self.lines.put(line)
                print(f"[{self.name}] {line.rstrip()}", flush=True)
        finally:
            self.process.stdout.close()
            self.log.close()

    def wait_for(self, marker, seconds=60):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                if marker in self.lines.get(timeout=0.2):
                    if self.process.poll() is not None:
                        break
                    return
            except queue.Empty:
                if self.process.poll() is not None:
                    break
        raise RuntimeError(f"{self.name} did not reach {marker!r}; see its output/log.")

    def stop(self):
        if self.process.poll() is None:
            print(f"Stopping owned {self.name} (PID {self.process.pid})...", flush=True)
            try:
                self.process.send_signal(signal.CTRL_BREAK_EVENT)
                self.process.wait(timeout=8)
            except (OSError, subprocess.TimeoutExpired):
                if self.process.poll() is None:
                    # Only our retained Popen handle, never another Python/game process.
                    self.process.terminate()
                    self.process.wait(timeout=5)
        self.reader.join(timeout=2)


def run(args):
    if os.name != "nt":
        raise RuntimeError("This launcher is for Windows.")
    game_exe = resolve_game_exe(getattr(args, "game", None))
    if not game_exe.is_file():
        raise RuntimeError(f"Game executable not found: {game_exe}")
    sys.path.insert(0, str(SERVER_ROOT))
    from dr1server.lifecycle import find_game

    existing = find_game(game_exe)
    if existing:
        existing.close()
        raise RuntimeError("Close DiRT Rally before starting this launcher.")
    persistent = getattr(args, "persistent_server", False)
    persistent_delta = False
    if persistent:
        if args.generated or any(
            getattr(args, k, False)
            for k in (
                "weekly",
                "monthly",
                "special",
                "service_test",
                "single_daily",
                "unrestricted_second_daily",
            )
        ):
            raise RuntimeError(
                "--persistent-server cannot be combined with event-profile overrides"
            )
        import urllib.request

        with urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=3) as response:
            health = json.load(response)
        if health.get("service") != "dr1-persistent" or not health.get("ready"):
            raise RuntimeError("Start Start-DR1Server.py first and wait for readiness")
        persistent_delta = bool(health.get("delta_enabled")) and not args.no_single_event_hook
    else:
        try:
            with socket.create_connection(("127.0.0.1", 8443), timeout=0.75):
                raise RuntimeError(
                    "Port8443 is already in use. Stop the old server first; this launcher will not kill it."
                )
        except (ConnectionRefusedError, socket.timeout):
            pass
    paths = runtime_paths()
    cert = args.certificate_dir or paths["certs"]
    previous_workspace = getattr(args, "previous_workspace", None)
    if (
        args.certificate_dir is None
        and previous_workspace is not None
        and not (cert / "issuer.der").is_file()
    ):
        cert = previous_workspace / "outputs/dr1-certs"
    for name in ["issuer.der", "server-cert.pem", "server-key.pem"]:
        if not (cert / name).is_file():
            raise RuntimeError(f"Missing certificate file: {cert / name}")
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if previous_workspace is not None:
        libraries = previous_workspace / "work/python-libs"
        if libraries.is_dir():
            env["PYTHONPATH"] = str(libraries) + os.pathsep + env.get("PYTHONPATH", "")
    capture_out = paths["captures"] if is_frozen() else None
    server_command, capture_command = commands(
        cert,
        args.seconds,
        not args.single_daily,
        not args.no_single_event_hook,
        getattr(args, "weekly", False),
        getattr(args, "monthly", False),
        getattr(args, "special", False),
        getattr(args, "service_test", False),
        game=game_exe,
        capture_output_dir=capture_out,
    )
    if getattr(args, "generated", None):
        if any(
            getattr(args, k, False)
            for k in (
                "weekly",
                "monthly",
                "special",
                "service_test",
                "single_daily",
                "unrestricted_second_daily",
            )
        ):
            raise RuntimeError("--generated cannot be combined with event-profile overrides")
        manifest = json.loads(args.generated.read_text(encoding="utf-8"))
        files = [Path(p) for p in manifest["event_files"]]
        leaderboard_test = manifest.get("profile") == "leaderboard-test"
        if len(files) != (1 if leaderboard_test else 6) or any(not p.is_file() for p in files):
            raise RuntimeError("Generated manifest must reference six existing event files")
        from dr1server.events import load_event, catalogue

        raw = [load_event(p)[0] for p in files]
        catalogue(raw)
        slots = {e["EventMeta"]["EventType"] for e in raw}
        if (leaderboard_test and slots not in ({0}, {1}, {2})) or (
            not leaderboard_test and slots != set(range(6))
        ):
            raise RuntimeError("Generated lineup must fill all six slots")
        server_command = server_command[: server_command.index("--event-file")] + [
            "--event-file",
            str(files[0]),
        ]
        for path in files[1:]:
            server_command += ["--extra-event-file", str(path)]
        if manifest.get("league_file"):
            server_command += ["--league-file", str(Path(manifest["league_file"]).resolve())]
        if manifest.get("reward_probe"):
            server_command += ["--reward-probe", str(Path(manifest["reward_probe"]).resolve())]
        if manifest.get("rotation_file"):
            server_command += ["--rotation-file", str(Path(manifest["rotation_file"]).resolve())]
        if manifest.get("leaderboard_store"):
            server_command += [
                "--leaderboard-store",
                str(Path(manifest["leaderboard_store"]).resolve()),
            ]
        if "--single-event-delta" in capture_command:
            capture_command.remove("--single-event-delta")
        capture_command += ["--observe-stage-ids"]
    if persistent and not persistent_delta and "--single-event-delta" in capture_command:
        capture_command.remove("--single-event-delta")
    # Verify Frida import, certificate identity and executable hash before starting anything.
    subprocess.run(capture_command + ["--check"], cwd=ROOT, env=env, check=True)
    log_parent = paths["logs"] if is_frozen() else (ROOT / "outputs/dirtforever/runtime")
    logs = log_parent / (
        "launcher-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + str(os.getpid())
    )
    logs.mkdir(parents=True, exist_ok=False)
    if getattr(args, "unrestricted_second_daily", False):
        if args.single_daily:
            raise RuntimeError("--unrestricted-second-daily cannot be combined with --single-daily")
        diagnostic = unrestricted_copy(
            SERVER_ROOT / "data/dr1/second-daily.json", logs / "second-daily-unrestricted.json"
        )
        server_command[server_command.index("--extra-event-file") + 1] = str(diagnostic)
        print(
            "DIAGNOSTIC: second Daily class restriction removed; choose Subaru Impreza 2001.",
            flush=True,
        )
    print(f"Launcher logs: {logs}", flush=True)
    children = []
    game = None
    try:
        server = None
        if not persistent:
            server = Child("server", server_command, SERVER_ROOT, env, logs)
            children.append(server)
            server.wait_for("DR1 version probe ready")
        capture = Child("capture", capture_command, ROOT, env, logs)
        children.append(capture)
        capture.wait_for("Waiting for drt.exe.")
        print(
            "Launching DiRT Rally through Steam. If it does not open, press Play in Steam within two minutes.",
            flush=True,
        )
        os.startfile("steam://rungameid/310560")
        deadline = time.monotonic() + 120
        while game is None and time.monotonic() < deadline:
            if (
                server is not None and server.process.poll() is not None
            ) or capture.process.poll() is not None:
                raise RuntimeError("A helper exited during game startup; see output above.")
            game = find_game(game_exe)
            if game is None:
                time.sleep(0.25)
        if game is None:
            raise RuntimeError("Game did not launch within two minutes.")
        capture.wait_for("READY: game-only hooks installed.", seconds=90)
        print(
            (
                "READY: Career > Online Events, Leagues, or Single Event (Delta). Closing the game stops capture; persistent server stays running."
                if persistent and persistent_delta
                else (
                    "READY: Career > Online Events or Leagues. Closing the game stops capture; persistent server stays running."
                    if persistent
                    else "READY FOR TEST: Career > Online Events. Close the game to stop both helpers."
                )
            ),
            flush=True,
        )
        while not game.exited():
            if (
                server is not None and server.process.poll() is not None
            ) or capture.process.poll() is not None:
                # Allow game termination to settle before reporting capture detachment as failure.
                time.sleep(0.5)
                if game.exited():
                    break
                raise RuntimeError(
                    "A helper stopped while the game is still open. Exit the game before another test."
                )
            time.sleep(0.5)
        print("Game closed. Cleaning up owned helpers.", flush=True)
    finally:
        if game:
            game.close()
        for child in reversed(children):
            try:
                child.stop()
            except Exception as error:
                print(f"Could not stop owned {child.name}: {error}", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--game",
        type=Path,
        default=None,
        help="Path to DiRT Rally install folder or drt.exe (defaults to standard Steam location)",
    )
    parser.add_argument(
        "--previous-workspace",
        type=Path,
        default=None,
        help="Optional fallback workspace containing outputs/dr1-certs or work/python-libs",
    )
    parser.add_argument("--certificate-dir", type=Path)
    parser.add_argument(
        "--seconds", type=int, default=14400, help="Capture limit in seconds; default four hours"
    )
    parser.add_argument(
        "--persistent-server",
        action="store_true",
        help="Use Start-DR1Server.py on localhost; only own the game capture process",
    )
    parser.add_argument("--single-daily", action="store_true")
    parser.add_argument(
        "--generated", type=Path, help="Load six-event manifest from Generate-DR1Events.py"
    )
    parser.add_argument(
        "--service-test",
        action="store_true",
        help="Use fresh two-stage Weekly service-stop experiment",
    )
    parser.add_argument(
        "--special", action="store_true", help="Include experimental Special Events rally pilot"
    )
    parser.add_argument(
        "--weekly", action="store_true", help="Include experimental two-stage Weekly event"
    )
    parser.add_argument(
        "--monthly",
        action="store_true",
        help="Include Weekly and six-stage, three-location Monthly pilot",
    )
    parser.add_argument(
        "--unrestricted-second-daily",
        action="store_true",
        help="Diagnostic copy with only second Daily class restriction removed",
    )
    parser.add_argument("--no-single-event-hook", action="store_true")
    args = parser.parse_args(argv)
    if args.seconds < 180:
        parser.error("--seconds must be at least180")
    try:
        run(args)
    except KeyboardInterrupt:
        print("Launcher stopped. The game was not force-closed.")
        return 130
    except Exception as error:
        print(f"LAUNCH FAILED: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
