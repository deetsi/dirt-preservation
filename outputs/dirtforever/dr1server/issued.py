"""Issued definitions survive catalogue rotation; no player times stored."""

import json
from pathlib import Path
from contextlib import contextmanager


@contextmanager
def transaction(path):
    """Serialize writers and atomically replace JSON only on successful exit.

    Exclusive creation coordinates independent preparation/server processes.
    A busy lock is an error rather than a reason to overwrite another writer.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_suffix(".lock")
    try:
        handle = lock.open("x")
    except FileExistsError:
        raise RuntimeError(f"Event registry busy; retry after other process finishes: {lock}")
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(data, dict):
            raise ValueError("Invalid event registry")
        yield data
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        handle.close()
        lock.unlink()


def remember(path, events):
    """Retain immutable definitions for late game requests after rotation."""
    with transaction(path) as data:
        for event in events:
            key = str(event["EventMeta"]["EventId"])
            if key in data and data[key] != event:
                raise ValueError(f"Event {key} changed; issue a new ID instead")
            data[key] = event
        return {int(k): v for k, v in data.items()}
