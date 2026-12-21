"""Prepare fresh leaderboard tests with five explicitly fictional competitors."""

import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
SERVER = ROOT / "outputs/dirtforever"
sys.path.insert(0, str(SERVER))
from dr1server.issued import transaction
from dr1server.events import load_event
from dr1server.result_store import ResultStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--two-stage", action="store_true", help="Cumulative Weekly leaderboard experiment"
    )
    modes.add_argument(
        "--cross-location", action="store_true", help="Two-stage Monthly across Wales and Greece"
    )
    args = parser.parse_args()
    with transaction(SERVER / "runtime/issued-events.json") as issued:
        eid = max([99] + [int(k) for k in issued]) + 1
        e = json.loads((SERVER / "data/dr1/service-test.json").read_text(encoding="utf-8"))
        e["EventMeta"].update(
            EventId=eid, EventType=0, Name="Local Leaderboard Test", GameOptions=3
        )
        # Pant Mawr, known cloudy configuration, Subaru490, no delta target.
        stage = e["StageData"]["Stages"][1]
        stage["StageId"] = 1
        e["StageData"].update(Stages=[stage], TotalStages=1, AvailableStages=1)
        if args.two_stage or args.cross_location:
            e = json.loads((SERVER / "data/dr1/service-test.json").read_text(encoding="utf-8"))
            e["EventMeta"].update(
                EventId=eid, EventType=1, Name="Cumulative Leaderboard Test", GameOptions=3
            )
        if args.cross_location:
            e["EventMeta"].update(EventType=2, Name="Cross Rally Leaderboard Test")
            e["StageData"]["CountryDBID"] = 9
            e["StageData"]["Stages"][1].update(TrackModelId=463, WeatherId=1, TimeOfDayId=2)
        e["notes"] = (
            "Local leaderboard pilot with fictional SIM rows; inspect standings after each stage."
        )
        e["intendedStage"] = (
            "Bidno Moorland then Pant Mawr" if args.two_stage else "Pant Mawr"
        ) + " / Midday Cloudy / Subaru Impreza2001"
        if args.cross_location:
            e["intendedStage"] = (
                "Bidno Moorland, Wales / Midday Cloudy; Koryfi Dafni, Greece / Midday Sunny; Subaru Impreza2001"
            )
        e["testPolicy"] = "One recorded local attempt; retries of identical upload deduplicate."
        folder = SERVER / "runtime" / f"leaderboard-test-{eid}"
        folder.mkdir(parents=True, exist_ok=False)
        event = folder / "event.json"
        event.write_text(json.dumps(e, indent=2) + "\n")
        issued[str(eid)] = load_event(event)[0]
        store = folder / "leaderboard.json"
        ResultStore(store).seed_demo(eid)
        if args.two_stage or args.cross_location:
            ResultStore(store).seed_demo(eid, stage=2)
        manifest = folder / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "profile": "leaderboard-test",
                    "event_files": [str(event.resolve())],
                    "leaderboard_store": str(store.resolve()),
                },
                indent=2,
            )
            + "\n"
        )
    print("Scores:", store)
    print('Launch: python "' + str(ROOT / "Start-DR1.py") + '" --generated "' + str(manifest) + '"')


if __name__ == "__main__":
    main()
