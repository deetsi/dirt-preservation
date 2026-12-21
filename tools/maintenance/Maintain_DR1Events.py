"""Enable and check automatic replenishment for an existing rotation manifest."""

import argparse, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "outputs/dirtforever"))
from dr1server.issued import transaction
from dr1server.replenish import ensure_horizon


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--reserve", type=int, default=3)
    args = p.parse_args()
    if not 1 <= args.reserve <= 12:
        p.error("reserve must be1..12")
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    schedule = Path(manifest["rotation_file"])
    with transaction(schedule) as data:
        data["replenish"] = {
            "reserve": args.reserve,
            "source": str(ROOT / "outputs/catalog-discovery/runtime"),
        }
    added = ensure_horizon(
        schedule, time.time(), ROOT / "outputs/dirtforever/runtime/issued-events.json"
    )
    print(
        "Automatic replenishment enabled. Future events per slot:",
        args.reserve,
        "New events:",
        len(added),
    )
    print(f'python "{ROOT / "Start-DR1.py"}" --generated "{args.manifest.resolve()}"')


if __name__ == "__main__":
    main()
