"""Wait for drt.exe, attach observation hooks, and save game-only EgoNet traffic."""

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import signal
import ssl
import sys
import threading
import time

if hasattr(signal, "SIGBREAK"):
    signal.signal(signal.SIGBREAK, signal.default_int_handler)

FROZEN = bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))
ROOT = (Path(sys._MEIPASS) / "outputs") if FROZEN else Path(__file__).resolve().parent
if not FROZEN:
    sys.path.insert(0, str(ROOT.parent / "work" / "python-libs"))

EXPECTED = "0B0650F67045E360053FBE61F2F9619C48D7D81F19BB7358AE46438BB7624ED8"


def _installed_dirtforever_matches(ca_der: bytes) -> bool:
    installed = Path.home() / "AppData/Roaming/DirtForever/certs/dr2server-cert.pem"
    if not installed.is_file():
        return False
    try:
        return ca_der == ssl.PEM_cert_to_DER_cert(installed.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False


def main(argv=None):
    import frida

    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--observe-restrictions",
        action="store_true",
        help="Read class/vehicle pairs from the natural Online Event car filter",
    )
    parser.add_argument(
        "--single-event-delta",
        action="store_true",
        help="Experimental: expose the existing Single Event Community Delta results option; may allow normal stage achievements",
    )
    parser.add_argument(
        "--certificate-dir",
        type=Path,
        default=ROOT / "dr1-certs",
        help="Existing local certificate directory (default: beside this script)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory where capture-<timestamp> folders are written (default: beside this script)",
    )
    parser.add_argument(
        "--observe-delta-state",
        action="store_true",
        help="Read naturally executed delta target lookups and game mode; does not block achievements",
    )
    parser.add_argument(
        "--observe-stage-ids",
        action="store_true",
        help="Observe DR1 track database lookups and track file names without modifying them",
    )
    parser.add_argument(
        "--redirect-port",
        type=int,
        choices=[8443],
        help="Redirect DR1 EgoNet connections to the local version probe",
    )
    parser.add_argument(
        "--dr1-certificate",
        action="store_true",
        help="Add the prepared public CA to the verified DR1 private memory store at startup; requires redirect",
    )
    parser.add_argument(
        "--game",
        type=Path,
        default=Path(r"C:\Program Files (x86)\Steam\steamapps\common\DiRT Rally\drt.exe"),
        help="Path to DiRT Rally folder or drt.exe",
    )
    args = parser.parse_args(argv)
    if args.single_event_delta and not (args.redirect_port and args.observe_delta_state):
        parser.error("--single-event-delta requires --redirect-port 8443 and --observe-delta-state")
    if args.dr1_certificate and not args.redirect_port:
        parser.error("--dr1-certificate requires --redirect-port 8443")

    ca = None
    allow_local_ca = False
    if args.dr1_certificate:
        ca = (args.certificate_dir / "issuer.der").read_bytes()
        # If DirtForever's Windows-trusted CA matches issuer.der, WinHTTP validates natively.
        # Otherwise use standalone local CA mode (leaf cert is still pinned by dr1-certificate-store.js).
        allow_local_ca = not _installed_dirtforever_matches(ca)

    exe = args.game / "drt.exe" if args.game.is_dir() else args.game
    if hashlib.sha256(exe.read_bytes()).hexdigest().upper() != EXPECTED:
        raise SystemExit("Executable hash differs from analyzed version.")
    device = frida.get_local_device()
    if args.dr1_certificate and any(
        p.name.lower() == "drt.exe" for p in device.enumerate_processes()
    ):
        raise SystemExit(
            "Close DR1 before starting certificate compatibility capture; its startup store must be observed."
        )
    if args.check:
        mode = "standalone local CA" if allow_local_ca else "DirtForever CA"
        print(
            "Hash verified; Frida",
            frida.__version__,
            "; cert mode:",
            mode,
            "; local processes:",
            len(device.enumerate_processes()),
        )
        return 0

    out_base = args.output_dir or ROOT
    out_base.mkdir(parents=True, exist_ok=True)
    out = out_base / ("capture-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    out.mkdir()
    stop = threading.Event()
    session = None
    deadline = time.monotonic() + args.seconds
    print(
        "Waiting for drt.exe. Start it through Steam, then wait for READY before testing RaceNet / Leagues.",
        flush=True,
    )
    try:
        while time.monotonic() < deadline:
            matches = [p for p in device.enumerate_processes() if p.name.lower() == "drt.exe"]
            if matches:
                session = device.attach(matches[0].pid)
                break
            time.sleep(0.25)
        if session is None:
            raise SystemExit("No drt.exe found before timeout.")
        session.on("detached", lambda *unused: stop.set())
        sequence = [0]

        def message(msg, data):
            sequence[0] += 1
            record = dict(msg)
            record["utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            if data is not None:
                filename = f"{sequence[0]:06d}.bin"
                (out / filename).write_bytes(data)
                record["binary_file"] = filename
            with (out / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            payload = msg.get("payload", {})
            if msg.get("type") == "error":
                print("CAPTURE SCRIPT ERROR:", msg.get("description", "Unknown error"), flush=True)
                stop.set()
                return
            if payload.get("kind") == "ready":
                print("READY: game-only hooks installed. Capture folder:", out, flush=True)
            elif payload.get("kind") in (
                "achievement-progress-ready",
                "achievement-progress-request",
                "achievement-progress-error",
                "achievement-map-ready",
                "achievement-map-observation",
                "achievement-map-error",
                "delta-service-ready",
                "delta-service-observation",
                "delta-service-error",
                "delta-observer-ready",
                "delta-target-observation",
                "delta-observer-error",
                "event-observer-ready",
                "event-state-observation",
                "event-observer-error",
            ):
                print(json.dumps(payload), flush=True)
            elif str(payload.get("kind", "")).startswith(("single-event-delta-", "restriction-")):
                print(json.dumps(payload), flush=True)
            elif payload.get("kind") in ("compat-ca-hook-ready", "compat-ca-added"):
                print(
                    payload["kind"],
                    "success",
                    payload.get("success"),
                    "error",
                    payload.get("lastError"),
                    flush=True,
                )
            elif payload.get("kind") in (
                "stage-observer-ready",
                "stage-observer-error",
                "stage-db-value",
                "stage-condition-id",
                "stage-region-id",
                "stage-country-id",
                "stage-object-conditions",
            ):
                print(json.dumps(payload), flush=True)
            elif payload.get("kind") in ("receive-return", "read-return", "async-error"):
                print(
                    payload["kind"],
                    "request",
                    payload.get("request"),
                    "success",
                    payload.get("success"),
                    "error",
                    payload.get("lastError", payload.get("error")),
                    flush=True,
                )
            elif payload.get("kind") in ("open", "send", "capture-error") or msg.get("type") == "error":
                print(
                    payload.get("kind", msg.get("type")),
                    payload.get("method", ""),
                    payload.get("path", ""),
                    payload.get("error", ""),
                    flush=True,
                )

        prefix = "globalThis.DR1_REDIRECT_PORT=" + str(args.redirect_port or 0) + ";\n"
        prefix += "globalThis.DR1_ALLOW_LOCAL_CA=" + ("true" if allow_local_ca else "false") + ";\n"
        if args.observe_stage_ids and args.observe_restrictions:
            # Both observers attach cbbb70. Verify its original bytes before either
            # Interceptor modifies the prologue; never compare a patched prologue.
            prefix += "globalThis.DR1_DB_GETTER_ORIGINAL=Array.from(new Uint8Array(Process.mainModule.base.add(0xcbbb70-0x400000).readByteArray(11)));\n"
        if args.observe_delta_state:
            prefix += (ROOT / "dr1-achievement-progress-observer.js").read_text() + "\n"
            prefix += (ROOT / "dr1-achievement-map-observer.js").read_text() + "\n"
            prefix += (ROOT / "dr1-delta-service-observer.js").read_text() + "\n"
            prefix += (ROOT / "dr1-delta-observer.js").read_text() + "\n"
            prefix += (ROOT / "dr1-event-observer.js").read_text() + "\n"
        if args.observe_stage_ids:
            prefix += (ROOT / "dr1-stage-observer.js").read_text() + "\n"
        if args.single_event_delta:
            prefix += (ROOT / "dr1-single-event-delta.js").read_text() + "\n"
        if args.observe_restrictions:
            prefix += (ROOT / "dr1-restriction-observer.js").read_text() + "\n"
        if ca is not None:
            prefix += "globalThis.DR1_CA_DER=" + json.dumps(list(ca)) + ";\n"
            leaf_der = ssl.PEM_cert_to_DER_cert(
                (args.certificate_dir / "server-cert.pem").read_text(encoding="utf-8")
            )
            prefix += "globalThis.DR1_LEAF_DER=" + json.dumps(list(leaf_der)) + ";\n"
            prefix += (ROOT / "dr1-certificate-store.js").read_text() + "\n"
        script = session.create_script(prefix + (ROOT / "capture-egonet.js").read_text())
        script.on("message", message)
        script.load()
        while time.monotonic() < deadline and not stop.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    except frida.TransportError as error:
        print("ATTACH FAILED:", error, flush=True)
        print("Run this script from your own PowerShell session before starting the game.", flush=True)
        raise SystemExit(1)
    finally:
        if session is not None:
            try:
                session.detach()
            except frida.InvalidOperationError:
                pass
        print("Capture stopped. Files:", out, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
