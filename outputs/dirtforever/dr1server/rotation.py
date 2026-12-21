"""Immutable UTC windows: pure per-slot selection, safe across concurrent reads/restarts."""

import json
from pathlib import Path
from .events import load_event, catalogue


class Rotation:
    """Validated non-overlapping UTC windows, with expiry excluded from a slot.

    Selection is derived from the current time, not a persisted cursor, so a
    restart or missed maintenance tick cannot replay an expired window.
    """

    def __init__(self, path):
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != 1:
            raise ValueError("Unsupported rotation version")
        self.windows = []
        seen = set()
        ends = {}
        for entry in sorted(data["windows"], key=lambda r: r["start"]):
            file = Path(entry["event_file"])
            if not file.is_absolute():
                file = path.parent / file
            event, _ = load_event(file)
            meta = event["EventMeta"]
            slot = meta["EventType"]
            eid = meta["EventId"]
            start = entry["start"]
            end = meta["ExpiryTime"]
            if type(start) is not int or start < 0 or start >= end:
                raise ValueError("Invalid event window")
            if eid in seen or start < ends.get(slot, 0):
                raise ValueError("Duplicate ID or overlapping slot windows")
            seen.add(eid)
            ends[slot] = end
            self.windows.append((start, end, event))
        self.events = [event for _, _, event in self.windows]

    def active(self, now):
        return [event for start, end, event in self.windows if start <= now < end]

    def snapshot(self, now):
        return catalogue(self.active(now))
