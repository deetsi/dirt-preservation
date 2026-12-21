"""Local league membership, immutable event sequences and native season responses."""

import copy
import json
import threading
import time
from pathlib import Path
from .events import load_event
from dr2server.egonet import Int64, UInt64, Timestamp


class LeagueFixture:
    """Load historical test fixtures and dashboard-published seasons.

    Version 1 is the original fixture; version 2 supports the achievement-test
    portal; version 3 supports multiple dashboard leagues, including none.
    Completed membership remains visible for native season-completion checks.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self.data = json.loads(self.path.read_text(encoding="utf-8"))
        d = self.data
        if d.get("version") not in (1, 2, 3):
            raise ValueError("Unsupported league version")
        self.portal_enabled = d["version"] == 2
        rows = d["leagues"] if "leagues" in d else [d]
        self.pairs = {}
        self.sequences = {}
        for row in rows:
            if type(row.get("league_id")) is not int or not 0 < row["league_id"] < 2**63:
                raise ValueError("Invalid league ID")
            if not isinstance(row.get("name"), str) or len(row["name"].encode("utf-8")) > 255:
                raise ValueError("Invalid league name")
            files = row.get("event_files", [row.get("event_file")])
            pairs = []
            for filename in files:
                event = Path(filename)
                event = event if event.is_absolute() else self.path.parent / event
                pairs.append(load_event(event))
            if not pairs:
                raise ValueError("League needs events")
            ends = [raw["EventMeta"]["ExpiryTime"] for raw, wire in pairs]
            if ends != sorted(set(ends)):
                raise ValueError("League events must have increasing deadlines")
            self.sequences[row["league_id"]] = pairs
            self.pairs[row["league_id"]] = pairs[0]
        if self.portal_enabled:
            if type(d.get("steam_id")) is not int or not 0 < d["steam_id"] < 2**64:
                raise ValueError("A local Steam ID is required")
        self.events = [raw for pairs in self.sequences.values() for raw, wire in pairs]
        self.event, self.wire = next(iter(self.pairs.values()), (None, None))

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.data)

    def action(self, action, name, player_name):
        if not self.portal_enabled:
            raise ValueError("Portal disabled")
        with self.lock:
            d = copy.deepcopy(self.data)
            own, guest = d["leagues"]
            if action == "create":
                if own["created"]:
                    raise ValueError("League already created")
                name = name.strip()
                if not name or len(name.encode("utf-8")) > 100:
                    raise ValueError("Choose a league name of 1–100 UTF-8 bytes")
                own.update(name=name, created=True, members=[1], creator_name=player_name)
            elif action == "season":
                if not own["created"]:
                    raise ValueError("Create your league first")
                if own["published"]:
                    raise ValueError("Season already published")
                if time.time() >= self.pairs[own["league_id"]][0]["EventMeta"]["ExpiryTime"]:
                    raise ValueError("Test event expired; prepare a new test")
                own["published"] = True
            elif action == "join":
                if 1 in guest["members"]:
                    raise ValueError("Already joined")
                guest["members"].append(1)
            else:
                raise ValueError("Unknown action")
            d.setdefault("actions", []).append(
                {"action": action, "actor": 1, "at": int(time.time())}
            )
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
            temp.replace(self.path)
            self.data = d

    def response(self, now):
        d = self.snapshot()
        rows = d["leagues"] if "leagues" in d else [d]
        fixtures = []
        for row in rows:
            sequence = self.sequences[row["league_id"]]
            raw, wire = next(
                ((r, w) for r, w in sequence if now < r["EventMeta"]["ExpiryTime"]), sequence[-1]
            )
            active = now < raw["EventMeta"]["ExpiryTime"]
            # Preserve membership after expiry: omission deletes native league state
            # before the completed-event transition can run (0x6257c0).
            if self.portal_enabled and (
                not row["created"] or not row["published"] or 1 not in row["members"]
            ):
                continue
            own = row.get("owner", 1) == 1
            creator = (
                {
                    "EgonetId": Int64(1 if own else 2),
                    "SteamId": UInt64(d["steam_id"] if own else 1),
                    "Name": row.get("creator_name", "Local Driver"),
                }
                if self.portal_enabled
                else {"EgonetId": Int64(1), "SteamId": UInt64(0), "Name": "Local Driver"}
            )
            fixtures.append(
                {
                    "League": {
                        "LeagueId": Int64(row["league_id"]),
                        "Name": row["name"],
                        "Tag": "DR1",
                        "MemberCount": len(row.get("members", [1])),
                    },
                    "HasEvent": active,
                    "HasSeason": active,
                    "SeasonCreator": creator,
                    "Event": wire,
                    "PlayerRank": 0,
                }
            )
        return {"Fixtures": fixtures}

    def season_response(self, payload):
        if set(payload) != {"GameId", "LeagueId", "EventId"} or payload.get("GameId") != 10:
            return 400, None
        payload = dict(payload)
        # Native request builder 0x429be3 sends both IDs as si64.
        for key in ("LeagueId", "EventId"):
            if isinstance(payload[key], Int64):
                payload[key] = payload[key].value
            if type(payload[key]) is not int or not 0 < payload[key] < 2**63:
                return 400, None
        d = self.snapshot()
        rows = d["leagues"] if "leagues" in d else [d]
        row = next((r for r in rows if r["league_id"] == payload["LeagueId"]), None)
        if row is None:
            return 404, None
        sequence = self.sequences[row["league_id"]]
        raw = next(
            (r for r, w in sequence if r["EventMeta"]["EventId"] == payload["EventId"]), None
        )
        if raw is None:
            return 404, None
        if self.portal_enabled and (not row["published"] or 1 not in row["members"]):
            return 404, None
        season = row.get("season", d.get("season", {}))
        start = season.get("starts_at", d.get("created_at"))
        if start is None:
            times = [a["at"] for a in d.get("actions", []) if "at" in a]
            start = min(times) if times else None
        end = sequence[-1][0]["EventMeta"]["ExpiryTime"]
        if type(start) is not int or start >= end:
            return 400, None
        own = row.get("owner", 1) == 1
        creator = {
            "EgonetId": Int64(1 if own else 2),
            "SteamId": UInt64(d.get("steam_id", 0) if own else 1),
            "Name": row.get("creator_name", "Local Driver"),
        }
        return 200, {
            "Season": {
                "SeasonType": 0,
                "StartDate": Timestamp(start),
                "EndDate": Timestamp(end),
                "Creator": creator,
            }
        }
