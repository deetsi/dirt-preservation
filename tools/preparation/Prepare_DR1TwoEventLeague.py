"""Prepare two scheduled one-stage league events for Subaru delta calibration."""

import argparse, copy, importlib.util, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location(
    "league_prepare", ROOT / "tools/preparation/Prepare_DR1LeagueTest.py"
)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
g = p.g


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minutes", type=int, default=12, help="Real minutes per event, default12")
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    if not 5 <= args.minutes <= 1440:
        parser.error("--minutes must be5..1440")
    now = int(time.time())
    duration = args.minutes * 60
    source = json.loads((g.SERVER / "runtime/generated/rotation-534/manifest.json").read_text())
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        folder = g.SERVER / "runtime/generated" / f"league-season-{first}"
        folder.mkdir(parents=True)
        template = json.loads(
            (g.SERVER / "runtime/generated/league-entry-581/event.json").read_text()
        )
        files = []
        tests = []
        opponents = {}
        for index, (name, track, country, light, weather, times) in enumerate(
            [
                ("Pant Mawr", 439, 2, 3, 2, [160000, 170000, 176000, 190000, 210000]),
                ("Flugzeugring", 497, 9, 2, 1, [165000, 180000, 195000, 210000, 240000]),
            ]
        ):
            eid = first + index
            e = copy.deepcopy(template)
            e["EventMeta"].update(
                EventId=eid,
                Name=f"League {index+1}: {name}",
                ExpiryTime=now + (index + 1) * duration,
            )
            e["StageData"]["CountryDBID"] = country
            stage = e["StageData"]["Stages"][0]
            stage.update(TrackModelId=track, TimeOfDayId=light, WeatherId=weather)
            file = folder / f"event-{eid}.json"
            file.write_text(json.dumps(e, indent=2) + "\n", encoding="utf-8")
            issued[str(eid)] = g.load_event(file)[0]
            files.append(str(file))
            opponents[str(eid)] = times
            tests.append(
                {
                    "event_id": eid,
                    "stage": name,
                    "track_model_id": track,
                    "vehicle_id": 490,
                    "starts_at": now + index * duration,
                    "ends_at": now + (index + 1) * duration,
                }
            )
    league = folder / "league.json"
    league.write_text(
        json.dumps(
            {
                "version": 1,
                "league_id": first,
                "name": "Subaru Two Event Season",
                "owner": 1,
                "members": [1],
                "created_at": now,
                "season": {"id": first, "starts_at": now, "ends_at": now + 2 * duration},
                "event_files": files,
                "offline_standings": {
                    "enabled": True,
                    "points": p.DEFAULT_POINTS,
                    "event_times_ms": opponents,
                },
                "calibration": tests,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    source["league_file"] = str(league)
    if not source.get("leaderboard_store"):
        source["leaderboard_store"] = str(folder / "leaderboard.json")
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps(source, indent=2) + "\n", encoding="utf-8")
    p.LeagueFixture(league)
    print(
        f"Two-event season: Pant Mawr now; Flugzeugring after {args.minutes} minutes; season ends after {args.minutes*2} minutes."
    )
    print(
        "Subaru Impreza2001. Report penalties/mistakes/setup/assists for each run. No live delta overlay configured."
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)], check=True
        )


if __name__ == "__main__":
    main()
