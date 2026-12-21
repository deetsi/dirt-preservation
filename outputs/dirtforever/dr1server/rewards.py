"""Opt-in bounded reward delivery probe; at-most-once offer, not acknowledged settlement."""

from .constants import COMPETITION_WAGER

import json
import math
import threading
import copy
from pathlib import Path
from .issued import transaction
from dr2server.egonet import Int64


def wire_result(row):
    integers = ("EventId", "OverallTime", "T1T2BarrierTime", "T2T3BarrierTime", "EventTargetTime")
    expected = set(integers) | {"Percent", "TargetPercent", "TierResult"}
    if set(row) != expected:
        raise ValueError("Invalid result fields")
    for key in integers:
        bound = 2**31 if key == "EventId" else 2**63
        if type(row[key]) is not int or not 0 <= row[key] < bound:
            raise ValueError("Invalid " + key)
    for key in ("Percent", "TargetPercent"):
        if (
            type(row[key]) not in (float, int)
            or not math.isfinite(row[key])
            or not 0 <= row[key] <= 100
        ):
            raise ValueError("Invalid percent")
    tier = row["TierResult"]
    if set(tier) != {"ActCredReward", "TierID"} or any(
        type(v) is not int or not 0 <= v < 2**31 for v in tier.values()
    ):
        raise ValueError("Invalid tier")
    return {
        **row,
        **{k: Int64(row[k]) for k in integers if k != "EventId"},
        "Percent": float(row["Percent"]),
        "TargetPercent": float(row["TargetPercent"]),
    }


def calculate_result(event, rows):
    """Version1 local policy: ranked thirds, linear credits within each tier.

    Equal totals use the first tied position; incomplete drivers are excluded.
    Single-finisher tier pays its maximum. This is not a historical formula.
    """
    eid = event["EventMeta"]["EventId"]
    count = event["StageData"]["TotalStages"]
    tiers = {t["TierID"]: t for t in event["Rewards"]["TierRewards"]}
    if set(tiers) != {0, 1, 2}:
        raise ValueError("Calculated rewards require three tiers")
    players = {r["player"] for r in rows.values() if r["event"] == eid}
    totals = []
    for player in players:
        parts = [rows.get(f"{eid}:{stage}:{player}") for stage in range(1, count + 1)]
        if all(parts):
            totals.append((sum(r["time_ms"] for r in parts), player))
    totals.sort()
    local = next((t for t, p in totals if p == "local"), None)
    if local is None:
        return None
    n = len(totals)
    index = next(i for i, (t, p) in enumerate(totals) if t == local)
    tier = min(2, index * 3 // n)
    positions = [i for i in range(n) if min(2, i * 3 // n) == tier]
    low, high = tiers[tier]["MinCredits"], tiers[tier]["MaxCredits"]
    fraction = (index - positions[0]) / (positions[-1] - positions[0]) if len(positions) > 1 else 0
    credits = int(high - (high - low) * fraction + 0.5)
    # Native wager settlement adds its own stake-based return (0x639004..0x639013).
    # ActCredReward is an additional award, not the wager return.
    if event["EventMeta"].get("EventCompType") == COMPETITION_WAGER:
        credits = 0

    def barrier(bucket):
        values = [t for i, (t, p) in enumerate(totals) if min(2, i * 3 // n) <= bucket]
        return max(values) if values else 0

    return dict(
        EventId=eid,
        OverallTime=local,
        Percent=100.0 * (index + 1) / n,
        TargetPercent=0.0,
        TierResult={"ActCredReward": credits, "TierID": tier},
        T1T2BarrierTime=barrier(0),
        T2T3BarrierTime=barrier(1),
        EventTargetTime=0,
    )


class RewardProbe:
    """Offer eligible expired-event rewards with a durable at-most-once ledger.

    The protocol has no verified client receipt acknowledgement. Persisting an
    offer avoids duplicate credits, but does not guarantee receipt after a crash.
    The historic class name is retained for existing preparation scripts.
    """

    def __init__(self, path, events, results):
        path = Path(path)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.rows = data.get("results", [])
        self.calculated = data.get("calculated_events", [])
        self.events = events
        self.results = results
        self.expiry_overrides = data.get("test_expiry_overrides", {})
        if not isinstance(self.expiry_overrides, dict):
            raise ValueError("Invalid test expiry overrides")
        self.events = copy.deepcopy(events) if self.expiry_overrides else events
        for key, deadline in self.expiry_overrides.items():
            eid = int(key)
            if (
                str(eid) != key
                or eid not in events
                or type(deadline) is not int
                or not 0 < deadline <= events[eid]["EventMeta"]["ExpiryTime"]
            ):
                raise ValueError("Invalid shortened test expiry")
            if eid not in {r["EventId"] for r in self.rows} | set(self.calculated):
                raise ValueError("Expiry override requires reward policy")
            self.events[eid]["EventMeta"]["ExpiryTime"] = deadline
        self.ledger = path.with_suffix(".offered.json")
        self.lock = threading.Lock()
        if not results:
            raise ValueError("Reward probe requires saved results")
        if len({r["EventId"] for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate reward")
        if len(set(self.calculated)) != len(self.calculated) or any(
            type(eid) is not int or eid not in events for eid in self.calculated
        ):
            raise ValueError("Invalid calculated event IDs")
        if set(self.calculated) & {r["EventId"] for r in self.rows}:
            raise ValueError("Duplicate reward policy")
        for eid in self.calculated:
            if len(events[eid]["Rewards"]["TierRewards"]) != 3:
                raise ValueError("Missing reward tiers")
        for row in self.rows:
            wire_result(row)
            if row["EventId"] not in events:
                raise ValueError("Unknown reward event")

    def offer(self, ids, now):
        output = []
        with self.lock, transaction(self.ledger) as offered:
            rows = list(self.rows)
            with self.results.lock:
                snapshot = {k: dict(v) for k, v in self.results.rows.items()}
            calculated_ids = set(self.calculated) | {
                eid
                for eid, event in self.events.items()
                if event.get("generation", {}).get("settlementPolicy") == "native-wager-v1"
                and event["EventMeta"].get("EventCompType") == COMPETITION_WAGER
                and eid not in {r["EventId"] for r in self.rows}
            }
            for eid in calculated_ids:
                if (
                    eid in ids
                    and str(eid) not in offered
                    and now >= self.events[eid]["EventMeta"]["ExpiryTime"]
                ):
                    calculated = calculate_result(self.events[eid], snapshot)
                    if calculated:
                        rows.append(calculated)
            for row in rows:
                eid = row["EventId"]
                event = self.events[eid]
                if eid not in ids or str(eid) in offered or now < event["EventMeta"]["ExpiryTime"]:
                    continue
                with self.results.lock:
                    parts = [
                        self.results.rows.get(f"{eid}:{stage}:local")
                        for stage in range(1, event["StageData"]["TotalStages"] + 1)
                    ]
                if not all(parts) or sum(p["time_ms"] for p in parts) != row["OverallTime"]:
                    continue
                output.append(wire_result(row))
                offered[str(eid)] = {
                    "offered_at": int(now),
                    "credits": row["TierResult"]["ActCredReward"],
                    "status": "offered-not-acknowledged",
                    "result": row,
                    "policy": "ranked-thirds-v1" if eid in calculated_ids else "fixed-probe",
                }
        return output
