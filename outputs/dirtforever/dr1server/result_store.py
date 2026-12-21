"""Single-player local stage results, atomic JSON snapshots and retry deduplication."""

import json
import threading
from pathlib import Path
from dr2server.egonet import Int64, UInt64, Int16


class ResultStore:
    """Store local stage finishes and derive native leaderboard responses.

    Keep storage rows separate from wire dictionaries: persisted JSON contains
    plain values, while EgoNet responses require explicit integer wrappers.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data.get("version") != 1 or not isinstance(data.get("rows"), dict):
                raise ValueError("Invalid leaderboard store")
            self.rows = data["rows"]
        else:
            self.rows = {}

    def save(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(
            json.dumps({"version": 1, "rows": rows}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temp.replace(self.path)
        self.rows = rows

    def submit(self, payload, name):
        value = payload["TimeMS"]
        value = value.value if isinstance(value, Int64) else value
        row = dict(
            event=payload["EventId"],
            stage=payload["StageId"],
            player="local",
            name=name,
            time_ms=value,
            vehicle=payload["VehicleId"],
            nationality=payload["NationalityId"],
            simulated=False,
            using_wheel=payload["UsingWheel"],
            using_assists=payload["UsingAssists"],
        )
        key = f"{row['event']}:{row['stage']}:local"
        with self.lock:
            old = self.rows.get(key)
            if old:
                # First recorded attempt stays authoritative. Exact retry is a success.
                return all(
                    old[k] == row[k]
                    for k in ("time_ms", "vehicle", "nationality", "using_wheel", "using_assists")
                )
            self.save({**self.rows, key: row})
            return True

    def seed_demo(self, event, stage=1):
        with self.lock:
            rows = dict(self.rows)
            for i, time in enumerate(
                (
                    [175000, 195000, 215000, 240000, 280000]
                    if stage == 1
                    else [230000, 180000, 200000, 220000, 260000]
                ),
                1,
            ):
                key = f"{event}:{stage}:demo{i}"
                rows.setdefault(
                    key,
                    dict(
                        event=event,
                        stage=stage,
                        player=f"demo{i}",
                        name=f"[SIM] Driver {i}",
                        time_ms=time,
                        vehicle=490,
                        nationality=2,
                        simulated=True,
                    ),
                )
            self.save(rows)

    def leaderboard(self, payload, cumulative=False):
        with self.lock:
            rows = [
                dict(r)
                for r in self.rows.values()
                if r["event"] == payload["EventId"] and r["stage"] == payload["StageId"]
            ]
        if cumulative:
            with self.lock:
                available = {
                    (r["player"], r["stage"]): dict(r)
                    for r in self.rows.values()
                    if r["event"] == payload["EventId"]
                }
            totals = []
            for row in rows:
                parts = [
                    available.get((row["player"], stage))
                    for stage in range(1, payload["StageId"] + 1)
                ]
                if all(part is not None for part in parts):
                    row["time_ms"] = sum(part["time_ms"] for part in parts)
                    totals.append(row)
            rows = totals
        rows.sort(key=lambda r: (r["time_ms"], r["player"]))
        best = rows[0]["time_ms"] if rows else 0

        def wire(r, rank):
            return {
                "Presence": {
                    "EgonetId": Int64(
                        1 if r["player"] == "local" else 10000 + int(r["player"][4:])
                    ),
                    "SteamId": UInt64(0),
                    "Name": r["name"],
                },
                "PersonalBest": Int64(r["time_ms"]),
                "TimeDiff": Int64(r["time_ms"] - best),
                "Rank": rank,
                "VehicleId": r["vehicle"],
                "IsFounder": False,
                "IsVIP": False,
                "Nationality": Int16(r["nationality"]),
            }

        ranked = [wire(r, i) for i, r in enumerate(rows, 1)]
        friends = [w for r, w in zip(rows, ranked) if r["player"] == "local"]
        # TopRank0 is observed. Treat positive TopRank as a one-based starting rank.
        start = max(0, payload["TopRank"] - 1)
        n = payload["NumResults"]
        return {
            "GlobalLB": ranked[start : start + n],
            "FriendsLB": friends[:n],
            "GlobalLBCount": len(ranked),
            "FriendLBCount": len(friends),
        }
