"""Append-only schedule maintenance. Registry commits before schedule publication."""

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from .issued import transaction
from .rotation import Rotation
from .events import load_event

ROOT = (
    Path(sys._MEIPASS)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS")
    else Path(__file__).resolve().parents[3]
)


def dependencies():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from dr1.event_timers import expiry_for_slot

    spec = importlib.util.spec_from_file_location(
        "dr1_replenish_generator", ROOT / "Generate-DR1Events.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.build, expiry_for_slot


def ensure_horizon(path, now, registry, builder=None, expiry=None):
    """Append enough immutable events to restore each slot's future reserve.

    Registry commits precede schedule publication. A failure may leave orphan
    definitions, but must never advertise an event whose definition is missing.
    Injected builders let the persistent publisher apply its reward policy.
    """
    path = Path(path).resolve()
    now = int(now)
    if not json.loads(path.read_text(encoding="utf-8")).get("replenish"):
        return []
    # Separate process writers serialize using the same schedule lock. Busy fails
    # to the server fallback; no partial catalogue is ever published.
    with transaction(path) as data:
        config = data.get("replenish")
        if not config:
            return []
        reserve = config.get("reserve", 3)
        if type(reserve) is not int or not 1 <= reserve <= 12:
            raise ValueError("reserve must be1..12")
        rotation = Rotation(path)
        ends = {
            slot: max(
                [now]
                + [end for start, end, e in rotation.windows if e["EventMeta"]["EventType"] == slot]
            )
            for slot in range(6)
        }
        counts = {
            slot: sum(
                start > now
                for start, end, e in rotation.windows
                if e["EventMeta"]["EventType"] == slot
            )
            for slot in range(6)
        }
        active = {e["EventMeta"]["EventType"] for e in rotation.active(now)}
        needs = {slot: reserve - counts[slot] + (slot not in active) for slot in range(6)}
        if max(needs.values()) <= 0:
            return []
        if builder is None:
            builder, expiry = dependencies()
        added = []
        with transaction(registry) as issued:
            for event in rotation.events:
                key = str(event["EventMeta"]["EventId"])
                if key in issued and issued[key] != event:
                    raise ValueError("Issued event changed")
                issued[key] = event
            for _ in range(max(needs.values())):
                first = (
                    max(
                        [99]
                        + [int(k) for k in issued]
                        + [
                            int(p.stem[6:])
                            for p in path.parent.glob("event-*.json")
                            if p.stem[6:].isdigit()
                        ]
                    )
                    + 1
                )
                events, _ = builder(first, first, Path(config["source"]))
                for event in events:
                    meta = event["EventMeta"]
                    slot = meta["EventType"]
                    if needs[slot] <= 0:
                        continue
                    start = ends[slot]
                    meta["ExpiryTime"] = expiry(slot, datetime.fromtimestamp(start, timezone.utc))
                    target = path.parent / f"event-{meta['EventId']}.json"
                    # An orphan from an interrupted prior attempt may occupy an ID.
                    if target.exists():
                        raise ValueError(
                            "Unregistered event file collision; inspect " + str(target)
                        )
                    temp = target.with_suffix(".tmp")
                    temp.write_text(json.dumps(event, indent=2) + "\n", encoding="utf-8")
                    temp.replace(target)
                    raw, _ = load_event(target)
                    issued[str(meta["EventId"])] = raw
                    data["windows"].append({"start": start, "event_file": target.name})
                    ends[slot] = meta["ExpiryTime"]
                    needs[slot] -= 1
                    added.append(raw)
        # Registry is durable now. Outer transaction publishes the new windows.
        return added
