"""Prepare simultaneous Daily discipline and ownership checks with full successor queues."""

import argparse, importlib.util, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("generator", ROOT / "Generate-DR1Events.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
from dr1.event_timers import apply_timers
from dr1server.result_store import ResultStore
from dr1server.rotation import Rotation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--launch", action="store_true")
    args = parser.parse_args()
    now = int(time.time())
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        source = ROOT / "outputs/catalog-discovery/runtime"
        events, _ = g.build(first, first, source, special_type="owners", owners_car="c4")
        owners, _ = g.build(first, first, source, special_type="owners", owners_car="impreza")
        hills, _ = g.build(first, first, source, special_type="hillclimb")
        import copy

        for slot, prototype, name in [
            (4, owners[-1], "Owners Daily - Owned Subaru"),
            (0, hills[-1], "Hillclimb Daily - Entry Test"),
        ]:
            index = next(i for i, e in enumerate(events) if e["EventMeta"]["EventType"] == slot)
            replacement = copy.deepcopy(prototype)
            replacement["EventMeta"].update(
                EventId=events[index]["EventMeta"]["EventId"], EventType=slot, Name=name
            )
            replacement["testPolicy"] = (
                "Entry and car selection test only; no top-tier reward policy."
            )
            events[index] = replacement
        events[-1]["EventMeta"]["Name"] = "Owners Special - Unowned C4"
        apply_timers(events)
        eid = first
        folder = g.SERVER / "runtime/generated" / f"daily-entry-{eid}-{now}"
        folder.mkdir(parents=True, exist_ok=False)
        paths = []
        for event in events:
            file = folder / f"event-{event['EventMeta']['EventId']}.json"
            file.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
            issued[str(event["EventMeta"]["EventId"])] = g.load_event(file)[0]
            paths.append(str(file))
    store = folder / "leaderboard.json"
    probe = folder / "reward-probe.json"
    probe.write_text(json.dumps({"calculated_events": []}, indent=2) + "\n", encoding="utf-8")
    manifest = folder / "manifest.json"
    manifest.write_text(
        json.dumps(
            {"event_files": paths, "leaderboard_store": str(store), "reward_probe": str(probe)},
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    # Reuse the normal queue builder, including replenishment and seven successors per slot.
    before = set((g.SERVER / "runtime/generated").glob("rotation-*/manifest.json"))
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/preparation/Prepare_DR1Rotation.py"),
            "--manifest",
            str(manifest),
        ],
        check=True,
    )
    matches = []
    for candidate in (
        set((g.SERVER / "runtime/generated").glob("rotation-*/manifest.json")) - before
    ):
        config = json.loads(candidate.read_text(encoding="utf-8"))
        if config.get("reward_probe") == str(probe):
            matches.append(candidate)
    if len(matches) != 1:
        raise RuntimeError("Cannot identify prepared queue manifest")
    target = matches[0]
    config = json.loads(target.read_text(encoding="utf-8"))
    rotation = Rotation(config["rotation_file"])
    for event in events:
        if event["EventMeta"]["EventType"] not in (0, 3, 4):
            continue
        expiry = event["EventMeta"]["ExpiryTime"]
        for timestamp in (expiry - 1, expiry, expiry + 1):
            active = rotation.active(timestamp)
            if len(active) != 6 or {e["EventMeta"]["EventType"] for e in active} != set(range(6)):
                raise RuntimeError("Incomplete queue at expiry")
        successor = next(
            e
            for e in rotation.active(expiry)
            if e["EventMeta"]["EventType"] == event["EventMeta"]["EventType"]
        )
        assert successor["EventMeta"]["EventId"] != event["EventMeta"]["EventId"]
    lines = [
        "# Daily entry test session",
        "",
        "No stage completion or reward wait required. Dailies and Special expire after24h; successors queued.",
        "",
    ]
    for event in sorted(events, key=lambda e: e["EventMeta"]["EventType"]):
        m = event["EventMeta"]
        line = f"Slot {m['EventType']}: {m['Name']} (ID {m['EventId']})"
        print(line)
        lines.extend([line, event.get("intendedStage", ""), str(event["Restrictions"]), ""])
    lines += [
        "Checklist:",
        "- [ ] Top-left Hillclimb Daily: select car, load route, report run format.",
        "- [ ] Bottom-left Owners Daily: Subaru shows owned and stage starts.",
        "- [ ] Special Owners: C4 remains unavailable unless owned; purchase option offered. Do not buy for this test.",
        "- [ ] Weekly/monthly tiles remain available.",
        "- [ ] Report any connection error with the action that triggered it.",
    ]
    (folder / "TESTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Checklist:", folder / "TESTS.md")
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{target}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(target)], check=True
        )


if __name__ == "__main__":
    main()
