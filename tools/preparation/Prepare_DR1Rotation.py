"""Prepare a new persistent per-slot schedule without rewriting the source manifest."""

import argparse, copy, importlib.util, json, time, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("generator", ROOT / "Generate-DR1Events.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
from dr1.event_timers import expiry_for_slot
from dr1server.rotation import Rotation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--launch", action="store_true", help="Start the game and helpers after preparation"
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument(
        "--batches", type=int, default=7, help="Successor batches; default seven per slot"
    )
    args = parser.parse_args()
    if not 1 <= args.batches <= 60:
        parser.error("batches must be1..60")
    source = json.loads(args.manifest.read_text(encoding="utf-8"))
    initial = [g.load_event(p)[0] for p in source["event_files"]]
    if {e["EventMeta"]["EventType"] for e in initial} != set(range(6)):
        raise ValueError("Six-slot source required")
    now = int(time.time())
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        folder = g.SERVER / "runtime/generated" / f"rotation-{first}"
        folder.mkdir(parents=True, exist_ok=False)
        windows = []
        ends = {}
        for event in initial:
            meta = event["EventMeta"]
            slot = meta["EventType"]
            eid = meta["EventId"]
            if str(eid) in issued and issued[str(eid)] != event:
                raise ValueError("Source event changed")
            issued[str(eid)] = event
            file = folder / f"event-{eid}.json"
            file.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
            windows.append({"start": 0, "event_file": str(file)})
            ends[slot] = max(now, meta["ExpiryTime"])
        for batch in range(args.batches):
            events, _ = g.build(
                first + batch, first + 6 * batch, ROOT / "outputs/catalog-discovery/runtime"
            )
            for event in events:
                meta = event["EventMeta"]
                slot = meta["EventType"]
                eid = meta["EventId"]
                start = ends[slot]
                meta["ExpiryTime"] = expiry_for_slot(
                    slot, datetime.fromtimestamp(start, timezone.utc)
                )
                ends[slot] = meta["ExpiryTime"]
                file = folder / f"event-{eid}.json"
                file.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
                issued[str(eid)] = g.load_event(file)[0]
                windows.append({"start": start, "event_file": str(file)})
        schedule = folder / "rotation.json"
        schedule.write_text(
            json.dumps(
                {
                    "version": 1,
                    "windows": windows,
                    "replenish": {
                        "reserve": 3,
                        "source": str(ROOT / "outputs/catalog-discovery/runtime"),
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        rotation = Rotation(schedule)
        active = rotation.active(now)
        assert len(active) == 6
        manifest = folder / "manifest.json"
        result = {
            "event_files": [
                str(folder / f"event-{e['EventMeta']['EventId']}.json") for e in active
            ],
            "rotation_file": str(schedule),
        }
        if source.get("reward_probe"):
            result["reward_probe"] = source["reward_probe"]
        if source.get("leaderboard_store"):
            result["leaderboard_store"] = source["leaderboard_store"]
        else:
            result["leaderboard_store"] = str(folder / "leaderboard.json")
        if not source.get("reward_probe"):
            probe = folder / "reward-probe.json"
            probe.write_text(json.dumps({"calculated_events": []}) + "\n", encoding="utf-8")
            result["reward_probe"] = str(probe)
        manifest.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(
        "Prepared",
        args.batches,
        "successors per slot. Earliest queue exhaustion:",
        datetime.fromtimestamp(min(ends.values()), timezone.utc).isoformat(),
    )
    print(
        "Active slot/ID:",
        sorted((e["EventMeta"]["EventType"], e["EventMeta"]["EventId"]) for e in active),
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)], check=True
        )


if __name__ == "__main__":
    main()
