"""Prepare fresh Dailies for controlled delta-model calibration."""

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
SERVER = ROOT / "outputs/dirtforever"
RUNTIME = SERVER / "runtime"
sys.path.insert(0, str(SERVER))

from dr1server.events import catalogue, load_event
from dr1server.issued import transaction

SUPPORT_EVENTS = (
    SERVER / "runtime/generated/lineup-118-seed-42/event-120.json",  # slot 1
    SERVER / "runtime/leaderboard-test-126/event.json",  # slot 2
    SERVER / "runtime/generated/lineup-118-seed-42/event-123.json",  # slot 3
    SERVER / "runtime/generated/lineup-118-seed-42/event-121.json",  # slot 5
)

ANCHOR_REPEAT = (
    dict(
        label="Subaru repeat 1",
        car="Subaru Impreza 2001",
        vehicle_id=490,
        class_id=77,
        target_ms=193920,
        splits=[47401, 55520, 39639, 51360, 0, 0, 0, 0, 0, 0],
    ),
    dict(
        label="Subaru repeat 2",
        car="Subaru Impreza 2001",
        vehicle_id=490,
        class_id=77,
        target_ms=193920,
        splits=[47401, 55520, 39639, 51360, 0, 0, 0, 0, 0, 0],
    ),
)

CLASS_PAIR = (
    dict(
        label="Mini class test",
        car="Mini Cooper S",
        vehicle_id=385,
        class_id=69,
        target_ms=240000,
        splits=[61914, 56500, 57680, 63906, 0, 0, 0, 0, 0, 0],
    ),
    dict(
        label="Lancia S4 class test",
        car="Lancia Delta S4",
        vehicle_id=478,
        class_id=73,
        target_ms=182724,
        splits=[47138, 43016, 43915, 48655, 0, 0, 0, 0, 0, 0],
    ),
)


def format_time(milliseconds):
    minutes, remainder = divmod(milliseconds, 60000)
    return f"{minutes}:{remainder / 1000:06.3f}"


def calibration_event(template, event_id, slot, spec):
    event = copy.deepcopy(template)
    event["EventMeta"].update(
        EventId=event_id,
        EventType=slot,
        Name=spec["label"],
        EventRestart=True,
        StageRestart=True,
        GameOptions=3,
    )
    event["Restrictions"].update(
        VehicleIDs=[spec["vehicle_id"]],
        VehicleClassIDs=[],
        MftrCountryIDs=[],
        DriveTrainIDs=[],
        ManufacturerIDs=[],
        MaxBHP=0,
    )
    event["status"] = "experimental-delta-calibration"
    event["notes"] = (
        "Controlled Bidno Moorland class-model test. "
        f"Use the {spec['car']} with default setup and unchanged assists."
    )
    event["testPolicy"] = (
        "One clean attempt in each Daily. Record overall time, displayed penalty, "
        "mistakes, setup/upgrades and assists separately."
    )
    target = event["StageData"]["Stages"][0]["TargetTime"]
    target.update(
        OverallTime=spec["target_ms"],
        **{f"Split{i + 1}": value for i, value in enumerate(spec["splits"])},
    )
    event["StageData"]["Stages"][0]["StageBest"] = spec["target_ms"]
    event["Delta"] = {
        "Match": {
            "TrackId": 441,
            "VehicleClassId": spec["class_id"],
            "WeatherId": 1,
            "LightingId": 1,
        },
        "OverallTimeMs": spec["target_ms"],
        "SplitTimesMs": spec["splits"],
    }
    return event


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--class-pair",
        action="store_true",
        help="Prepare Mini Cooper S and Lancia Delta S4 comparison Dailies",
    )
    args = parser.parse_args()
    specs = CLASS_PAIR if args.class_pair else ANCHOR_REPEAT

    missing = [str(path) for path in SUPPORT_EVENTS if not path.is_file()]
    if missing:
        raise RuntimeError("Missing previously issued support event(s): " + ", ".join(missing))

    registry = RUNTIME / "issued-events.json"
    with transaction(registry) as issued:
        first_id = max([99] + [int(key) for key in issued]) + 1
        folder = RUNTIME / f"delta-calibration-{first_id}"
        if folder.exists():
            expected_drafts = {f"event-{first_id}.json", f"event-{first_id + 1}.json"}
            present = {path.name for path in folder.iterdir()}
            if not present <= expected_drafts:
                raise RuntimeError(f"Refusing non-empty existing calibration folder: {folder}")
        else:
            folder.mkdir(parents=True)

        template = json.loads((SERVER / "data/dr1/test-event.json").read_text(encoding="utf-8"))
        first = calibration_event(template, first_id, 0, specs[0])
        second = calibration_event(template, first_id + 1, 4, specs[1])

        event_files = []
        calibration_raw = []
        for event in (first, second):
            path = folder / f"event-{event['EventMeta']['EventId']}.json"
            path.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
            raw, _ = load_event(path)
            issued[str(event["EventMeta"]["EventId"])] = raw
            event_files.append(path)
            calibration_raw.append(raw)

        support = [load_event(path)[0] for path in SUPPORT_EVENTS]
        active = [calibration_raw[0], *support, calibration_raw[1]]
        catalogue(active)

        # Start-DR1 accepts ordinary generated profiles with all six slots.
        by_slot = {load_event(path)[0]["EventMeta"]["EventType"]: path for path in SUPPORT_EVENTS}
        by_slot[0] = event_files[0]
        by_slot[4] = event_files[1]
        ordered = [str(by_slot[slot].resolve()) for slot in range(6)]
        manifest = folder / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "profile": "delta-calibration",
                    "event_files": ordered,
                    "calibration": {
                        "stage": "Bidno Moorland",
                        "track_model_id": 441,
                        "condition": "Midday / Cloudy",
                        "run_event_ids": [first_id, first_id + 1],
                        "tests": [
                            {**spec, "event_id": first_id + index}
                            for index, spec in enumerate(specs)
                        ],
                        "preserved_event_id": 126,
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        instructions = folder / "RUN-INSTRUCTIONS.md"
        instructions.write_text(
            f"""# Delta calibration runs {first_id} and {first_id + 1}

Run from any PowerShell folder:

```powershell
python \"{ROOT / 'Start-DR1.py'}\" --generated \"{manifest.resolve()}\"
```

In **Career > Online Events**, drive these Bidno Moorland, Midday/Cloudy tests:

- **{specs[0]['label']}** — {specs[0]['car']}, target {format_time(specs[0]['target_ms'])}.
- **{specs[1]['label']}** — {specs[1]['car']}, target {format_time(specs[1]['target_ms'])}.

For each run report: overall time, displayed penalty, whether it was clean,
any crash/spin/reset or obvious mistake, setup/upgrades, and assists. Do not
subtract a displayed penalty from the overall time; report both values as shown.

The other four slots reuse already-issued events. Cross Rally Leaderboard Test
126 remains present and unchanged. Close the game when finished; the launcher
then stops only the helpers it started.
""",
            encoding="utf-8",
        )

    print(f"Prepared Daily event IDs {first_id} and {first_id + 1}")
    print(f"Instructions: {instructions}")
    print(f'Launch: python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')


if __name__ == "__main__":
    main()
