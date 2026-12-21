"""Local DR1 compatibility probe. Unknown RPCs are captured, never faked as success."""

import argparse
import ssl
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer

from dr2server.egonet import UInt64
from dr2server.httpd import App, RequestHandler
from .events import load_event, catalogue
from .issued import remember
from .result_store import ResultStore
from .rotation import Rotation
from .rewards import RewardProbe
from .leagues import LeagueFixture
from .delta import load_delta, load_registry

from .constants import RPC_PATH as DR1_PATH, PROTOCOL_VERSION as DR1_VERSION
from .dispatcher import RpcDispatcher
import time


class CaptureApp(App):
    """DR1 state using upstream HTTP capture and EgoNet infrastructure.

    Issued history includes expired events: the game can request their results
    after a catalogue change or process restart. Active slots are only a view
    of that history, never its replacement.
    """

    @staticmethod
    def _json_default(obj):
        if isinstance(obj, UInt64):
            return obj.value
        return App._json_default(obj)

    def __init__(
        self,
        root,
        event_file=None,
        enable_delta=False,
        delta_registry=None,
        extra_event_files=None,
        leaderboard_store=None,
        rotation_file=None,
        reward_probe=None,
        league_file=None,
        delta_resolver=None,
    ):
        self.league = LeagueFixture(league_file) if league_file else None
        self.rotation_path = Path(rotation_file) if rotation_file else None
        self.rotation_lock = threading.RLock()
        self.rotation = Rotation(rotation_file) if rotation_file else None
        if self.rotation and enable_delta:
            raise ValueError("Rotation requires generated events without the static delta override")
        self.results = ResultStore(leaderboard_store) if leaderboard_store else None
        if self.league:
            from .league_standings import seed_opponents

            if self.results is None:
                self.results = ResultStore(self.league.path.parent / "leaderboard.json")
            seed_opponents(self.league, self.results)
        self.player_name = "Local Driver"
        self.capture_root = Path(root)
        self.capture_root.mkdir(parents=True, exist_ok=True)
        paths = ([event_file] if event_file else []) + list(extra_event_files or [])
        pairs = [load_event(p) for p in paths]
        self.events = [raw for raw, wire in pairs]
        # Default capture directory shares this durable registry with generation.
        history_path = self.capture_root / "issued-events.json"
        if self.capture_root.name == "dr1-captures":
            history_path = self.capture_root.parent / "issued-events.json"
        legacy = []
        for name in (
            "test-event",
            "second-daily",
            "weekly-test",
            "monthly-test",
            "special-test",
            "service-test",
        ):
            path = Path(__file__).resolve().parents[1] / "data/dr1" / (name + ".json")
            if path.exists():
                legacy.append(load_event(path)[0])
        # Remember issued definitions before synchronizing derived delta targets.
        by_id = {e["EventMeta"]["EventId"]: e for e in legacy}
        by_id.update({e["EventMeta"]["EventId"]: e for e in self.events})
        if self.rotation:
            by_id.update({e["EventMeta"]["EventId"]: e for e in self.rotation.events})
        if self.league:
            by_id.update({e["EventMeta"]["EventId"]: e for e in self.league.events})
        self.history_path = history_path
        self.issued_events = remember(history_path, list(by_id.values()))
        self.reward_probe = (
            RewardProbe(reward_probe, self.issued_events, self.results) if reward_probe else None
        )
        if self.rotation and self.reward_probe and self.reward_probe.expiry_overrides:
            raise ValueError("Test expiry overrides require a non-rotating fixture")
        if self.rotation:
            self.rotating_catalogue(int(time.time()))
        daily_pairs = [
            (p, e) for p, e in zip(paths, self.events) if e["EventMeta"]["EventType"] in (0, 4)
        ]
        daily_deltas = [load_delta(p, enable_delta) for p, e in daily_pairs] if enable_delta else []
        self.delta = load_registry(delta_registry, daily_deltas, enable_delta)
        if delta_resolver is not None:
            if self.delta is None:
                self.delta = {"entries": {}, "resolver": delta_resolver}
            else:
                self.delta["resolver"] = delta_resolver
        for (_, raw), delta in zip(daily_pairs, daily_deltas):
            stage = raw["StageData"]["Stages"][0]
            stage["TargetTime"] = {k: v.value for k, v in delta["data"].items()}
            stage["StageBest"] = delta["data"]["OverallTime"].value
        self.catalogue_raw, self.catalogue_wire = catalogue(self.events)
        self.events_by_id = {e["EventMeta"]["EventId"]: e for e in self.events}
        # The native client includes empty-slot IDs in its follow-up reads.
        self.catalogue_ids = {e["EventMeta"]["EventId"] for e in self.catalogue_raw}
        # Preserve first-event aliases for existing callers.
        self.event_raw = self.events[0] if self.events else None
        self.event_wire = next(
            (
                w
                for w in self.catalogue_wire
                if self.event_raw
                and w["EventMeta"]["EventId"] == self.event_raw["EventMeta"]["EventId"]
            ),
            None,
        )

    def rotating_catalogue(self, now):
        from .replenish import ensure_horizon

        with self.rotation_lock:
            try:
                ensure_horizon(self.rotation_path, now, self.history_path)
                rotation = Rotation(self.rotation_path)
                self.issued_events.update({e["EventMeta"]["EventId"]: e for e in rotation.events})
                self.rotation = rotation
            except (OSError, ValueError, RuntimeError, KeyError) as exc:
                print(
                    "[DR1] Queue maintenance failed; retaining published schedule:", exc, flush=True
                )
            return self.rotation.snapshot(now)


class DR1Handler(RequestHandler):
    """Serve DR1 RPC names without inheriting DR2 account routes or fallbacks.

    Wire dictionaries and explicit integer wrappers are intentional: similarly
    named DR2 models differ in nesting and signedness. Unknown RPCs remain 501
    so protocol gaps are visible during preservation work.
    """

    server_version = "DR1VersionProbe/0.1"

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        # Keep the inherited account/API routes inaccessible in this probe.
        if self.path != DR1_PATH or not self.headers.get("X-EgoNet-Function"):
            self.send_error(404)
            return
        super().do_POST()

    def _handle_egonet_rpc(self, method, payload, capture_path):
        print("[DR1]", method, flush=True)
        response = RpcDispatcher(self.app).dispatch(method, payload)
        if response.error_reason is not None:
            self.send_error(response.status, response.error_reason)
        else:
            self._send_bytes(
                response.body,
                status=response.status,
                content_type=response.content_type,
                extra_headers=response.headers,
            )
        if response.capture is not None:
            self.app.capture_response(capture_path, response.capture)


def create_probe(
    host,
    port,
    root,
    context=None,
    event_file=None,
    enable_delta=False,
    delta_registry=None,
    extra_event_files=None,
    leaderboard_store=None,
    rotation_file=None,
    reward_probe=None,
    league_file=None,
    delta_resolver=None,
):
    app = CaptureApp(
        root,
        event_file,
        enable_delta,
        delta_registry,
        extra_event_files,
        leaderboard_store,
        rotation_file,
        reward_probe,
        league_file,
        delta_resolver=delta_resolver,
    )
    server = ThreadingHTTPServer((host, port), DR1Handler)
    server.app = app
    if context is not None:
        server.socket = context.wrap_socket(server.socket, server_side=True)
    return server


def main():
    import signal

    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--league-file", type=Path, help="Opt-in persistent league fixture pilot")
    parser.add_argument(
        "--reward-probe", type=Path, help="Opt-in at-most-once reward response experiment"
    )
    parser.add_argument("--rotation-file", type=Path, help="Immutable per-slot UTC schedule")
    parser.add_argument(
        "--leaderboard-store", type=Path, help="Opt-in local stage result JSON store"
    )
    parser.add_argument("--captures", type=Path, default=Path("runtime/dr1-captures"))
    parser.add_argument(
        "--event-file", type=Path, help="Opt in to an experimental single-event catalogue"
    )
    parser.add_argument(
        "--enable-delta",
        action="store_true",
        help="Serve explicit Delta fixture for its exact tuple in ANY calling game mode",
    )
    parser.add_argument(
        "--delta-registry",
        type=Path,
        help="Additional exact-tuple delta configurations; requires --enable-delta",
    )
    parser.add_argument(
        "--extra-event-file",
        type=Path,
        action="append",
        default=[],
        help="Additional Daily event; unique ID and slot required",
    )
    parser.add_argument(
        "--stop-with-game",
        type=Path,
        metavar="EXE",
        help="Wait for this Windows game process, then stop the server when it exits",
    )
    args = parser.parse_args()
    if args.delta_registry and not args.enable_delta:
        parser.error("--delta-registry requires --enable-delta")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(args.cert, args.key)
    server = create_probe(
        "127.0.0.1",
        args.port,
        args.captures,
        context,
        args.event_file,
        args.enable_delta,
        args.delta_registry,
        args.extra_event_file,
        args.leaderboard_store,
        args.rotation_file,
        args.reward_probe,
        args.league_file,
    )
    portal = None
    if server.app.league and server.app.league.portal_enabled:
        from .league_portal import Portal

        portal = Portal(server.app)
        server.app.portal = portal
        portal.start()
        print("Local league page: " + portal.url, flush=True)
    print(f"DR1 version probe ready on https://127.0.0.1:{args.port}", flush=True)
    monitor = None
    if args.stop_with_game:
        from .lifecycle import start_monitor

        monitor = start_monitor(args.stop_with_game, server.shutdown)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if portal:
            portal.close()
        if monitor:
            monitor[0].set()
            monitor[1].join(timeout=2)
        server.server_close()


if __name__ == "__main__":
    main()
