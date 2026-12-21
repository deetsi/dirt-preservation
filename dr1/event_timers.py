"""Fixed UTC expiry times for newly generated lineups."""

import calendar
from datetime import datetime, timedelta, timezone


def expiry_for_slot(slot, starts_at):
    if starts_at.tzinfo is None:
        raise ValueError("Timezone-aware start required")
    start = starts_at.astimezone(timezone.utc)
    if slot in (0, 3, 4):
        end = start + timedelta(days=1)
    elif slot in (1, 5):
        end = start + timedelta(days=7)
    elif slot == 2:
        year = start.year + (start.month == 12)
        month = start.month % 12 + 1
        end = start.replace(
            year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1])
        )
    else:
        raise ValueError("Unknown event slot")
    return int(end.timestamp())


def apply_timers(events, starts_at=None):
    start = starts_at or datetime.now(timezone.utc)
    for event in events:
        meta = event["EventMeta"]
        meta["ExpiryTime"] = expiry_for_slot(meta["EventType"], start)
    return int(start.timestamp())
