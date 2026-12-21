"""Offline season standings from persisted stage results."""

import time
from dr2server.egonet import Int64, UInt64

DEFAULT_POINTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]
DEFAULT_TIMES = [175000, 195000, 215000, 240000, 280000]


def seed_opponents(league, store):
    """Seed once; never replace local finishes or already-published opponents."""
    if store is None:
        return
    settings = league.data.get("offline_standings", {})
    if not settings.get("enabled", True):
        return
    times = settings.get("seed_times_ms", DEFAULT_TIMES)
    if len(times) != 5 or any(type(t) is not int or not 0 < t < 2**63 for t in times):
        raise ValueError("Expected five positive simulated stage times")
    with store.lock:
        rows = dict(store.rows)
        for event in league.events:
            eid = event["EventMeta"]["EventId"]
            times = settings.get("event_times_ms", {}).get(
                str(eid), settings.get("seed_times_ms", DEFAULT_TIMES)
            )
            if len(times) != 5 or any(type(t) is not int or not 0 < t < 2**63 for t in times):
                raise ValueError("Invalid event opponent times")
            vehicles = event["Restrictions"]["VehicleIDs"]
            # Current league templates restrict the Subaru2001. Future templates should
            # provide a concrete permitted vehicle when only a class is configured.
            vehicle = vehicles[0] if vehicles else 490
            for stage in event["StageData"]["Stages"]:
                sid = stage["StageId"]
                for i, time_ms in enumerate(times, 1):
                    key = f"{eid}:{sid}:demo{i}"
                    rows.setdefault(
                        key,
                        dict(
                            event=eid,
                            stage=sid,
                            player=f"demo{i}",
                            name=f"[SIM] Driver {i}",
                            time_ms=time_ms,
                            vehicle=vehicle,
                            nationality=2,
                            simulated=True,
                        ),
                    )
        if rows != store.rows:
            store.save(rows)


def standings(league, store, payload):
    if (
        set(payload) != {"GameId", "LeagueId", "TopRank", "NumResults", "PreviousSeason"}
        or payload.get("GameId") != 10
    ):
        return 400, None
    lid = payload["LeagueId"]
    lid = lid.value if isinstance(lid, Int64) else lid
    if type(lid) is not int or not 0 < lid < 2**63:
        return 400, None
    for key in ("TopRank", "NumResults"):
        if type(payload[key]) is not int:
            return 400, None
    if (
        payload["TopRank"] < 0
        or not 1 <= payload["NumResults"] <= 100
        or type(payload["PreviousSeason"]) is not bool
    ):
        return 400, None
    d = league.snapshot()
    rows = d["leagues"] if "leagues" in d else [d]
    row = next((r for r in rows if r["league_id"] == lid), None)
    if row is None:
        return 404, None
    if league.portal_enabled and (not row["published"] or 1 not in row["members"]):
        return 404, None
    # No earlier season exists in the single-season pilot.
    if payload["PreviousSeason"] or store is None:
        return 200, {"Entries": [], "TotalEntries": 0}
    points = d.get("offline_standings", {}).get("points", DEFAULT_POINTS)
    if not isinstance(points, list) or any(
        type(p) is not int or not 0 <= p <= 2**31 - 1 for p in points
    ):
        raise ValueError("Invalid league points table")
    with store.lock:
        all_results = [dict(r) for r in store.rows.values()]
    scores = {}
    identities = {}
    now = time.time()
    sequence = league.sequences[lid]
    for index, (event, _) in enumerate(sequence):
        # Later events do not contribute opponents/points before their window opens.
        if index and now < sequence[index - 1][0]["EventMeta"]["ExpiryTime"]:
            continue
        eid = event["EventMeta"]["EventId"]
        stages = {s["StageId"] for s in event["StageData"]["Stages"]}
        players = {}
        for r in all_results:
            if r["event"] == eid and r["stage"] in stages:
                players.setdefault(r["player"], {})[r["stage"]] = r
        totals = []
        for player, parts in players.items():
            if set(parts) != stages:
                continue
            if any(type(r["time_ms"]) is not int or r["time_ms"] <= 0 for r in parts.values()):
                continue
            totals.append((sum(r["time_ms"] for r in parts.values()), player, parts[min(stages)]))
        # Preseeded offline opponents are not actual early finishers.
        if now < event["EventMeta"]["ExpiryTime"] and not any(
            player == "local" for _, player, _ in totals
        ):
            continue
        totals.sort(key=lambda item: (item[0], item[1]))
        rank = 0
        previous = None
        for position, (total, player, r) in enumerate(totals, 1):
            if total != previous:
                rank = position
            previous = total
            scores[player] = scores.get(player, 0) + (
                points[rank - 1] if rank <= len(points) else 0
            )
            identities[player] = r
    # The native league screen retries an empty current-season table indefinitely.
    # A registered member with no classified finish has zero points; this is a
    # standings-only row, not a fabricated stage result or a reward entitlement.
    if not scores and 1 in row.get("members", []):
        scores["local"] = 0
        local_result = next((r for r in all_results if r["player"] == "local"), None)
        identities["local"] = {"name": local_result["name"] if local_result else "Local Driver"}
    entries = []
    rank = 0
    previous = None
    for index, (player, score) in enumerate(
        sorted(scores.items(), key=lambda item: (-item[1], item[0])), 1
    ):
        if score != previous:
            rank = index
        previous = score
        identity = 1 if player == "local" else 10000 + int(player.removeprefix("demo"))
        entries.append(
            {
                "Rank": rank,
                "Presence": {
                    "EgonetId": Int64(identity),
                    "SteamId": UInt64(d.get("steam_id", 0) if player == "local" else 0),
                    "Name": identities[player]["name"],
                },
                "BonusPoints": 0,
                "PenaltyPoints": 0,
                "TotalPoints": score,
            }
        )
    start = max(0, payload["TopRank"] - 1)
    return 200, {
        "Entries": entries[start : start + payload["NumResults"]],
        "TotalEntries": len(entries),
    }
