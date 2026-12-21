"""Create a local league/season entry pilot while retaining the six-slot event queue."""

import argparse, importlib.util, json, sys, time, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("generator", ROOT / "Generate-DR1Events.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
from dr1server.leagues import LeagueFixture
from dr1server.league_standings import DEFAULT_POINTS, DEFAULT_TIMES

OFFLINE_STANDINGS = {"enabled": True, "points": DEFAULT_POINTS, "seed_times_ms": DEFAULT_TIMES}


def prepare_portal(source, steam_id, duration_minutes=1440):
    now = int(time.time())
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        folder = g.SERVER / "runtime/generated" / f"league-portal-{first}"
        folder.mkdir(parents=True)
        rows = []
        for offset in range(2):
            eid = first + offset
            events, _ = g.build(
                eid,
                eid,
                ROOT / "outputs/catalog-discovery/runtime",
                special_type="owners",
                owners_car="impreza",
            )
            event = events[-1]
            event["EventMeta"].update(
                EventId=eid,
                EventType=0,
                Name="Local League - Bidno",
                GameOptions=3,
                ExpiryTime=now + duration_minutes * 60,
            )
            path = folder / f"event-{eid}.json"
            path.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
            issued[str(eid)] = g.load_event(path)[0]
            rows.append(
                {
                    "league_id": eid,
                    "name": "My Local League" if offset == 0 else "[SIM] Community Test League",
                    "owner": 1 if offset == 0 else 2,
                    "members": [] if offset == 0 else [2],
                    "created": offset == 1,
                    "published": offset == 1,
                    "creator_name": "" if offset == 0 else "[SIM] League Organizer",
                    "season": {"starts_at": now, "ends_at": now + duration_minutes * 60},
                    "event_file": str(path),
                }
            )
    league = folder / "league.json"
    league.write_text(
        json.dumps(
            {
                "version": 2,
                "offline_standings": OFFLINE_STANDINGS,
                "steam_id": steam_id,
                "leagues": rows,
                "actions": [],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    LeagueFixture(league)
    source["league_file"] = str(league)
    if not source.get("leaderboard_store"):
        source["leaderboard_store"] = str(folder / "leaderboard.json")
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
    print(
        "Prepared local league portal. Create/publish your league and join the simulated league through the game website button."
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "outputs/dirtforever/runtime/generated/rotation-534/manifest.json",
    )
    p.add_argument("--launch", action="store_true")
    p.add_argument(
        "--duration-minutes",
        type=int,
        default=1440,
        help="Real season duration from preparation (default: 1440)",
    )
    p.add_argument("--portal", action="store_true")
    p.add_argument("--steam-id", type=int, help="Your Steam64 ID for native creator validation")
    a = p.parse_args()
    if not 1 <= a.duration_minutes <= 43200:
        p.error("--duration-minutes must be between 1 and 43200")
    source = json.loads(a.manifest.read_text(encoding="utf-8"))
    if a.portal:
        if not a.steam_id or not 0 < a.steam_id < 2**64:
            p.error("--portal requires --steam-id with your Steam64 ID")
        manifest = prepare_portal(source, a.steam_id, a.duration_minutes)
        if a.launch:
            subprocess.run(
                [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)],
                check=True,
            )
        return
    now = int(time.time())
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        eid = max([99] + [int(k) for k in issued]) + 1
        events, _ = g.build(
            eid,
            eid,
            ROOT / "outputs/catalog-discovery/runtime",
            special_type="owners",
            owners_car="impreza",
        )
        event = events[-1]
        event["EventMeta"].update(
            EventId=eid,
            EventType=0,
            Name="League Pilot - Bidno",
            GameOptions=3,
            ExpiryTime=now + a.duration_minutes * 60,
        )
        folder = g.SERVER / "runtime/generated" / f"league-entry-{eid}"
        folder.mkdir(parents=True)
        file = folder / "event.json"
        file.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
        issued[str(eid)] = g.load_event(file)[0]
    league = folder / "league.json"
    league.write_text(
        json.dumps(
            {
                "version": 1,
                "offline_standings": OFFLINE_STANDINGS,
                "league_id": eid,
                "name": "DR1 Local Test League",
                "owner": 1,
                "members": [1],
                "created_at": now,
                "season": {
                    "id": eid,
                    "starts_at": now,
                    "ends_at": now + a.duration_minutes * 60,
                    "status": "active",
                },
                "actions": [
                    {"action": "create_league", "actor": 1, "at": now},
                    {"action": "join_league", "actor": 1, "at": now},
                    {"action": "create_season", "actor": 1, "at": now},
                ],
                "event_file": str(file),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    LeagueFixture(league)
    source["league_file"] = str(league)
    if not source.get("leaderboard_store"):
        source["leaderboard_store"] = str(folder / "leaderboard.json")
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
    print(
        "Created local league",
        eid,
        f": Bidno / Subaru2001, {a.duration_minutes} real minutes from now. Finish before expiry, then leave/re-enter Leagues after expiry to test GG.",
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    if a.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)], check=True
        )


if __name__ == "__main__":
    main()
