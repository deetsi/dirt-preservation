"""Create six fresh events with an eight-minute Daily expiry probe."""

import argparse, copy, importlib.util, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("generator", ROOT / "Generate-DR1Events.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
from dr1server.result_store import ResultStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--launch", action="store_true", help="Prepare then start the game and helpers"
    )
    parser.add_argument(
        "--reward-tiers",
        action="store_true",
        help="Calculated tier payout test with queued successors",
    )
    args = parser.parse_args()
    seed = 17092608
    with g.transaction(g.SERVER / "runtime/issued-events.json") as issued:
        first = max([99] + [int(k) for k in issued]) + 1
        events, summary = g.build(
            seed, first, ROOT / "outputs/catalog-discovery/runtime", special_type="hillclimb"
        )
        started = g.apply_timers(events)
        daily = next(e for e in events if e["EventMeta"]["EventType"] == 0)
        fixture = json.loads((g.SERVER / "data/dr1/service-test.json").read_text(encoding="utf-8"))
        stage = copy.deepcopy(fixture["StageData"]["Stages"][1])
        stage["StageId"] = 1
        daily["StageData"].update(Stages=[stage], TotalStages=1, AvailableStages=1, CountryDBID=2)
        daily["Restrictions"] = copy.deepcopy(fixture["Restrictions"])
        daily["EventMeta"].update(Name="Eight Minute Expiry Test", ExpiryTime=started + 480)
        daily["intendedStage"] = "Pant Mawr / Midday Cloudy / Subaru Impreza 2001"
        if args.reward_tiers:
            daily["EventMeta"]["Name"] = "Tier Reward Range Test"
            daily["Rewards"]["TierRewards"] = json.loads(
                (g.SERVER / "data/dr1/reward-policy.json").read_text()
            )["tiers"]
        daily["notes"] = "Observe reward requests after expiry; reward payment is not implemented."
        folder = g.SERVER / "runtime/generated" / f"expiry-test-{first}"
        folder.mkdir(parents=True, exist_ok=False)
        paths = []
        for event in events:
            path = folder / f"event-{event['EventMeta']['EventId']}.json"
            path.write_text(
                json.dumps(event, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            issued[str(event["EventMeta"]["EventId"])] = g.load_event(path)[0]
            paths.append(str(path))
        scores = folder / "leaderboard.json"
        ResultStore(scores).seed_demo(first)
        manifest = folder / "manifest.json"
        settings = {
            "created_at_utc": started,
            "event_files": paths,
            "leaderboard_store": str(scores),
        }
        if args.reward_tiers:
            probe = folder / "reward-probe.json"
            probe.write_text(json.dumps({"calculated_events": [first]}))
            settings["reward_probe"] = str(probe)
        manifest.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        lines = [
            "# Expiry test",
            "",
            daily["intendedStage"],
            "",
            (
                "Calculated credit rewards enabled; inspect tier ranges and payout."
                if args.reward_tiers
                else "No credit award enabled; capture the native reward check."
            ),
            "",
        ]
        for e in events:
            meta = e["EventMeta"]
            deadline = datetime.fromtimestamp(meta["ExpiryTime"], timezone.utc).isoformat()
            lines.append(
                f"Slot {meta['EventType']}: {meta['Name']} / ID {meta['EventId']} / expires {deadline}"
            )
        (folder / "LINEUP.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if args.reward_tiers:
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools/preparation/Prepare_DR1Rotation.py"),
                "--manifest",
                str(manifest),
            ]
            + (["--launch"] if args.launch else []),
            check=True,
        )
        return
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{manifest}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(manifest)], check=True
        )


if __name__ == "__main__":
    main()
