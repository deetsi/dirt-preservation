"""Replace only Special with a fresh wager setup test; no payout enabled."""

import argparse, copy, importlib.util, json, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("generator", ROOT / "Generate-DR1Events.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
from dr1server.rotation import Rotation
from dr1server.result_store import ResultStore


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--launch", action="store_true")
    p.add_argument(
        "--leaderboard",
        action="store_true",
        help="Seed simulated opponents for a stage upload test; no wager settlement",
    )
    args = p.parse_args()
    source = json.loads(args.manifest.read_text(encoding="utf-8"))
    now = int(time.time())
    active = (
        Rotation(source["rotation_file"]).active(now)
        if source.get("rotation_file")
        else [g.load_event(f)[0] for f in source["event_files"]]
    )
    if {e["EventMeta"]["EventType"] for e in active} != set(range(6)):
        raise ValueError("Six active slots required; refresh source queue first")
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        candidates, _ = g.build(
            first, first, ROOT / "outputs/catalog-discovery/runtime", special_type="wager"
        )
        wager = next(e for e in candidates if e["EventMeta"]["EventType"] == 3)
        wager["EventMeta"]["ExpiryTime"] = now + 86400
        wager["testPolicy"] = (
            "Inspect native wager setup and cancel; do not confirm stake or start stage. Debit and payout unverified."
        )
        folder = g.SERVER / "runtime/generated" / f"wager-entry-{wager['EventMeta']['EventId']}"
        folder.mkdir()
        paths = []
        for e in active:
            if e["EventMeta"]["EventType"] == 3:
                e = wager
            file = folder / f"event-{e['EventMeta']['EventId']}.json"
            file.write_text(json.dumps(e, indent=2) + "\n", encoding="utf-8")
            raw, _ = g.load_event(file)
            key = str(e["EventMeta"]["EventId"])
            if key in issued and issued[key] != raw:
                raise ValueError("Issued event changed")
            issued[key] = raw
            paths.append(str(file))
        manifest = folder / "manifest.json"
        # Deliberately no reward probe or rotation: this is a bounded entry-only fixture.
        config = {"event_files": paths}
        if args.leaderboard:
            store = folder / "leaderboard.json"
            ResultStore(store).seed_demo(wager["EventMeta"]["EventId"])
            config["leaderboard_store"] = str(store)
        manifest.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print("Special: Wager Entry Test. No wager payout implemented.")
    print(
        "Leaderboard enabled: record balance before/after stake confirmation, then finish and inspect standings."
        if args.leaderboard
        else "Inspect stake UI then CANCEL."
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)], check=True
        )


if __name__ == "__main__":
    main()
