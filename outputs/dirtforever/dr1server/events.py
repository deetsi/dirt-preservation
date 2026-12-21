"""Strict wire typing for bounded DR1 Daily, Weekly and Monthly pilots."""

import json
from pathlib import Path
from dr2server.egonet import Int16, Int64, UInt16, UInt32, Timestamp

META = dict.fromkeys("EventId GameModeId UnlockEventId EventType EventStatus".split(), "i32")
META.update(dict.fromkeys("Name PromoEventAd TextureString".split(), "str"))
META.update(
    ExpiryTime="time",
    SponsorIDs=["i32"],
    EventRestart="bool",
    StageRestart="bool",
    EventCompType="i16",
    GameOptions="u16",
)
STAGE = dict.fromkeys("StageId TrackModelId TimeOfDayId WeatherId".split(), "i32")
STAGE.update(dict.fromkeys("Difficulty HeatLaps SemiLaps FinalLaps".split(), "i16"))
STAGE.update(
    HasServiceArea="bool",
    StageBest="i64",
    GameOptions="u16",
    TargetTime=dict.fromkeys(["OverallTime"] + [f"Split{i}" for i in range(1, 11)], "i64"),
)
SCHEMA = dict(
    EventMeta=META,
    StageData=dict(CountryDBID="i32", TotalStages="u32", AvailableStages="u32", Stages=[STAGE]),
    Restrictions={
        **dict.fromkeys(
            "VehicleIDs VehicleClassIDs MftrCountryIDs DriveTrainIDs ManufacturerIDs".split(),
            ["restriction_id"],
        ),
        "MaxBHP": "i32",
    },
    Rewards={
        "TierRewards": [
            dict.fromkeys(("TierID", "MinCredits", "MaxCredits", "RewardVehicleID"), "i32")
        ]
    },
)


def typed(value, schema, path="event"):
    # 426ab0 -> 424aa0 -> element reader420a90 reads signed ID in a dictionary.
    # Keep configuration lists simple; bare wire integers silently become zero.
    if schema == "restriction_id":
        return {"ID": typed(value, "i32", path + ".ID")}
    if isinstance(schema, dict):
        if not isinstance(value, dict) or value.keys() != schema.keys():
            raise ValueError(f"{path}: fields do not match schema")
        return {k: typed(value[k], s, f"{path}.{k}") for k, s in schema.items()}
    if isinstance(schema, list):
        if (
            not isinstance(value, list)
            or len(value) > (24 if path == "event.StageData.Stages" else 10)
            or (not schema and value)
        ):
            raise ValueError(f"{path}: invalid list")
        return [typed(v, schema[0], path) for v in value]
    if schema == "str":
        if not isinstance(value, str) or "\0" in value or len(value.encode("utf-8")) > 63:
            raise ValueError(f"{path}: invalid string")
        return value
    if schema == "bool":
        if type(value) is not bool:
            raise ValueError(f"{path}: expected bool")
        return value
    bounds = {
        "i16": (-(2**15), 2**15 - 1),
        "i32": (-(2**31), 2**31 - 1),
        "i64": (-(2**63), 2**63 - 1),
        "u16": (0, 2**16 - 1),
        "u32": (0, 2**32 - 1),
        "time": (0, 2**32 - 1),
    }
    lo, hi = bounds[schema]
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"{path}: invalid {schema}")
    return {
        "i16": Int16,
        "i32": int,
        "i64": Int64,
        "u16": UInt16,
        "u32": UInt32,
        "time": Timestamp,
    }[schema](value)


def load_event(path):
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    raw = {k: document[k] for k in SCHEMA}
    wire = typed(raw, SCHEMA)
    tiers = raw["Rewards"]["TierRewards"]
    if tiers:
        if len(tiers) != 3 or {t["TierID"] for t in tiers} != {0, 1, 2}:
            raise ValueError("Expected three distinct reward tiers0..2")
        ordered = sorted(tiers, key=lambda t: t["TierID"])
        if any(
            not 0 <= t["MinCredits"] <= t["MaxCredits"] or t["RewardVehicleID"] != -1 for t in tiers
        ):
            raise ValueError("Invalid credit range or unsupported vehicle reward")
        if any(ordered[i]["MinCredits"] < ordered[i + 1]["MaxCredits"] for i in range(2)):
            raise ValueError("Reward tiers must not overlap in reverse order")
    data = raw["StageData"]
    count = len(data["Stages"])
    slot = raw["EventMeta"]["EventType"]
    mode = raw["EventMeta"]["GameModeId"]
    if (
        slot not in (0, 1, 2, 3, 4, 5)
        or mode not in (27, 28, 31)
        or (mode == 28 and slot != 3)
        or (mode == 31 and slot not in (0, 3, 4))
    ):
        raise ValueError("Expected rally slot0..5, hillclimb Daily/Special, or rallycross Special")
    valid_count = count == 1 if slot in (0, 3, 4) else 2 <= count <= (24 if slot == 2 else 12)
    if not valid_count or data["TotalStages"] != count or data["AvailableStages"] != count:
        raise ValueError("Invalid stage count for event slot")
    if [s["StageId"] for s in data["Stages"]] != list(range(1, count + 1)):
        raise ValueError("Stage IDs must be sequential starting at1")
    return raw, wire


def catalogue(events):
    """Keep descriptor indices aligned with native slot-indexed metadata reads."""
    import copy

    if not events:
        return [], []
    slots = {e["EventMeta"]["EventType"]: e for e in events}
    if len(slots) != len(events):
        raise ValueError("Duplicate event slot")
    ids = [e["EventMeta"]["EventId"] for e in events]
    if len(set(ids)) != len(ids) or any(i <= 0 for i in ids):
        raise ValueError("Event IDs must be unique and positive")
    result = []
    for slot in range(max(slots) + 1):
        if slot in slots:
            result.append(slots[slot])
            continue
        # Empty stage list leaves converted region=-1 (6da936/6dadca).
        # Keep a valid mode: invalid mode resets slot key to13 and breaks sorting.
        empty = copy.deepcopy(events[0])
        empty["EventMeta"].update(
            EventId=0, EventType=slot, GameModeId=27, Name="", ExpiryTime=0, UnlockEventId=-1
        )
        empty["StageData"].update(TotalStages=0, AvailableStages=0, Stages=[])
        for key in empty["Restrictions"]:
            empty["Restrictions"][key] = 0 if key == "MaxBHP" else []
        result.append(empty)
    return result, [typed(e, SCHEMA) for e in result]
