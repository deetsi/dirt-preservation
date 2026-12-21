"""Bounded payout test for completed wager 383; retains its result and issued definition."""

import argparse, json, sys, time, subprocess, struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "outputs/dirtforever"))
from dr1server.rewards import calculate_result, RewardProbe
from dr1server.result_store import ResultStore


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--launch", action="store_true")
    args = p.parse_args()
    folder = ROOT / "outputs/dirtforever/runtime/generated/wager-entry-383"
    manifest = json.loads((folder / "manifest-leaderboard.json").read_text(encoding="utf-8"))
    event = json.loads((folder / "event-383.json").read_text(encoding="utf-8"))
    store = ResultStore(manifest["leaderboard_store"])
    result = calculate_result(event, store.rows)
    if result is None:
        raise ValueError("Completed local result required")
    # Stake reported by the user after confirming the native debit. Not inferred from upload.
    stake = 10000
    factor = [1.25, 1.100000023841858, 0.5][result["TierResult"]["TierID"]]
    native_return = int(struct.unpack("<f", struct.pack("<f", stake * factor))[0])
    result["TierResult"]["ActCredReward"] = 0  # Native client adds the wager return itself.
    probe = folder / "wager-payout-probe.json"
    if not probe.exists():
        deadline = min(int(time.time()) + 120, event["EventMeta"]["ExpiryTime"])
        probe.write_text(
            json.dumps(
                {
                    "results": [result],
                    "test_expiry_overrides": {"383": deadline},
                    "stake_evidence": {
                        "credits": stake,
                        "source": "User confirmed native debit of 10000 CR",
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    else:
        saved = json.loads(probe.read_text(encoding="utf-8"))
        if saved["results"] != [result]:
            raise ValueError("Existing payout probe differs; inspect before changing")
        deadline = saved["test_expiry_overrides"]["383"]
    # Validate only; never call offer here or consume the real payout ledger.
    RewardProbe(probe, {383: event}, store)
    manifest["reward_probe"] = str(probe)
    target = folder / "manifest-payout.json"
    target.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(
        "Wager 383: confirmed stake 10000 CR; expected native return",
        native_return,
        "CR; extra server credits 0",
    )
    print(
        "Expiry in",
        max(0, deadline - int(time.time())),
        "seconds. Existing deadline and offered ledger are preserved on rerun.",
    )
    print(
        "After expiry, enter Online Events and record the credit change. No repeat stage required."
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{target}"')
    if args.launch:
        subprocess.run(
            [sys.executable, str(ROOT / "Start-DR1.py"), "--generated", str(target)], check=True
        )


if __name__ == "__main__":
    main()
