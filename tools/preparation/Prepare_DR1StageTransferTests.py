"""Prepare the four remaining 2000s stage-transfer calibration runs."""

import argparse
import copy
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
SERVER = ROOT / "outputs/dirtforever"
RUNTIME = SERVER / "runtime"
sys.path.insert(0, str(SERVER))

from dr1server.events import catalogue, load_event
from dr1server.issued import transaction

TESTS = (
    dict(
        order=3,
        name="Koryfi Dafni",
        track=463,
        target=201400,
        splits=[54267, 46834, 46854, 53445, 0, 0, 0, 0, 0, 0],
        time_of_day=2,
        weather=1,
        match_weather=0,
        match_lighting=0,
        role="fit",
    ),
    dict(
        order=4,
        name="Östra Hinnsjön",
        track=527,
        target=175405,
        splits=[44213, 44132, 43988, 43072, 0, 0, 0, 0, 0, 0],
        time_of_day=2,
        weather=1,
        match_weather=0,
        match_lighting=0,
        role="fit",
    ),
    dict(
        order=5,
        name="Iso Oksjärvi",
        track=513,
        target=263821,
        splits=[69966, 63778, 64024, 66053, 0, 0, 0, 0, 0, 0],
        time_of_day=2,
        weather=1,
        match_weather=0,
        match_lighting=0,
        role="holdout",
    ),
    dict(
        order=6,
        name="Kakaristo",
        track=511,
        target=530375,
        splits=[71518, 65051, 65076, 65041, 65257, 64884, 65207, 68341, 0, 0],
        time_of_day=2,
        weather=1,
        match_weather=0,
        match_lighting=0,
        role="holdout",
    ),
)


def target_time(spec):
    return {
        "OverallTime": spec["target"],
        **{f"Split{i + 1}": value for i, value in enumerate(spec["splits"])},
    }


def configure_stage(stage, stage_id, spec, service=True):
    stage.update(
        StageId=stage_id,
        TrackModelId=spec["track"],
        TimeOfDayId=spec["time_of_day"],
        WeatherId=spec["weather"],
        HasServiceArea=service,
        StageBest=spec["target"],
        GameOptions=3,
    )
    stage["TargetTime"] = target_time(spec)
    return stage


def configure_event(event, event_id, slot, name):
    event["EventMeta"].update(
        EventId=event_id,
        EventType=slot,
        Name=name,
        ExpiryTime=1893456000,
        EventRestart=True,
        StageRestart=True,
        GameOptions=3,
    )
    event["Restrictions"].update(
        VehicleIDs=[490],
        VehicleClassIDs=[],
        MftrCountryIDs=[],
        DriveTrainIDs=[],
        ManufacturerIDs=[],
        MaxBHP=0,
    )
    return event


def daily_event(template, event_id, slot, spec):
    event = configure_event(copy.deepcopy(template), event_id, slot, f"Delta Test: {spec['name']}")
    stage = configure_stage(event["StageData"]["Stages"][0], 1, spec)
    event["StageData"].update(CountryDBID=9, TotalStages=1, AvailableStages=1, Stages=[stage])
    event["Delta"] = {
        "Match": {
            "TrackId": spec["track"],
            "VehicleClassId": 77,
            "WeatherId": spec["match_weather"],
            "LightingId": spec["match_lighting"],
        },
        "OverallTimeMs": spec["target"],
        "SplitTimesMs": spec["splits"],
    }
    event["notes"] = "2000s stage-transfer calibration; challenging model target."
    event["testPolicy"] = (
        "One documented run; no setup changes; report penalties and incidents separately."
    )
    return event


def weekly_event(template, event_id, specs):
    event = configure_event(copy.deepcopy(template), event_id, 1, "Delta Holdouts: Finland")
    stages = []
    for index, spec in enumerate(specs, 1):
        stage = configure_stage(
            copy.deepcopy(template["StageData"]["Stages"][0]), index, spec, service=True
        )
        stages.append(stage)
    event["StageData"].update(
        CountryDBID=9, TotalStages=len(stages), AvailableStages=len(stages), Stages=stages
    )
    event["notes"] = "Two held-out 2000s stage-transfer tests; do not fit before evaluation."
    event["testPolicy"] = (
        "Complete both stages in order; no setup changes; report each stage separately."
    )
    event.pop("Delta", None)
    return event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    support_source = SERVER / "runtime/generated/rotation-534"
    support_paths = {
        2: support_source / "event-532.json",
        3: support_source / "event-533.json",
        5: support_source / "event-531.json",
    }
    if any(not path.is_file() for path in support_paths.values()):
        raise RuntimeError("Missing validated support lineup rotation-534")

    daily_template = json.loads((SERVER / "data/dr1/test-event.json").read_text(encoding="utf-8"))
    weekly_template = json.loads(
        (SERVER / "data/dr1/service-test.json").read_text(encoding="utf-8")
    )
    with transaction(RUNTIME / "issued-events.json") as issued:
        first = max([99] + [int(key) for key in issued]) + 1
        folder = RUNTIME / "generated" / f"stage-transfer-{first}"
        folder.mkdir(parents=True, exist_ok=False)

        events = [
            daily_event(daily_template, first, 0, TESTS[0]),
            daily_event(daily_template, first + 1, 4, TESTS[1]),
            weekly_event(weekly_template, first + 2, TESTS[2:]),
        ]
        for offset, slot in enumerate((2, 3, 5), 3):
            support = json.loads(support_paths[slot].read_text(encoding="utf-8"))
            configure_event(
                support, first + offset, slot, f"Support Slot {slot} — not a calibration test"
            )
            support["notes"] = "Catalogue support only; not part of the delta calibration session."
            events.append(support)

        by_slot = {}
        for event in events:
            path = folder / f"event-{event['EventMeta']['EventId']}.json"
            path.write_text(
                json.dumps(event, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            raw, _ = load_event(path)
            issued[str(event["EventMeta"]["EventId"])] = raw
            by_slot[event["EventMeta"]["EventType"]] = path
        catalogue([load_event(by_slot[slot])[0] for slot in range(6)])

        store = folder / "results.json"
        manifest = folder / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "profile": "delta-stage-transfer",
                    "event_files": [str(by_slot[slot].resolve()) for slot in range(6)],
                    "leaderboard_store": str(store.resolve()),
                    "calibration": {
                        "vehicle_id": 490,
                        "vehicle_class_id": 77,
                        "tests": [
                            {
                                **spec,
                                "event_id": first + (0 if index == 0 else 1 if index == 1 else 2),
                                "stage_id": 1 if index < 3 else 2,
                            }
                            for index, spec in enumerate(TESTS)
                        ],
                    },
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        instructions = folder / "TESTS.md"
        instructions.write_text(
            f"""# Stage-transfer calibration tests

Run from any PowerShell folder:

```powershell
python \"{ROOT / 'Start-DR1.py'}\" --generated \"{manifest.resolve()}\"
```

Use the Subaru Impreza 2001 with no setup changes:

1. Daily: Koryfi Dafni — challenge 3:21.400.
2. Daily: Östra Hinnsjön — challenge 2:55.405.
3. Weekly stage 1: Iso Oksjärvi — holdout challenge 4:23.821.
4. Weekly stage 2: Kakaristo — holdout challenge 8:50.375.

Ignore the events named `Support Slot`; they only keep the six-slot catalogue
complete. For every calibration run report overall time, displayed penalty,
incidents/mistakes, and whether the pace felt representative. Complete the two
Weekly stages in order. Submitted results are also saved to `{store.resolve()}`.
""",
            encoding="utf-8",
        )

    print(f"Prepared calibration events {first}, {first + 1}, and {first + 2}")
    print(f"Instructions: {instructions}")
    command = [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)]
    print("Launch:", subprocess.list2cmdline(command))
    if args.launch:
        subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
