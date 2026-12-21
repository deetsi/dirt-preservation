"""Validate and acknowledge local test uploads without storing result state."""

from dr2server.egonet import Int64
from .delta import MATCH_FIELDS, select_delta

RETIRED_EVENT_IDS = {1, 2, 3, 4, 5, 7, 8}


def valid_int(value, minimum=0, maximum=2**31 - 1):
    return type(value) is int and minimum <= value <= maximum


def valid_event_stage(event, event_id, stage_id):
    if event and event_id == event["EventMeta"]["EventId"]:
        return stage_id in {s["StageId"] for s in event["StageData"]["Stages"]}
    return event_id in RETIRED_EVENT_IDS and stage_id == 1


def submission_response(method, payload, event, delta):
    if not isinstance(payload, dict):
        return 400, None
    if method == "AsyncChallenge.SubmitResult":
        fields = {
            "TimeMS",
            "GameId",
            "StageId",
            "EventId",
            "VehicleId",
            "UsingWheel",
            "NationalityId",
            "UsingAssists",
        }
        if set(payload) != fields:
            return 400, None
        time = payload["TimeMS"]
        if isinstance(time, Int64):
            time = time.value
        if (
            not valid_int(time, 1, 2**63 - 1)
            or any(
                not valid_int(payload[k])
                for k in ("GameId", "StageId", "EventId", "VehicleId", "NationalityId")
            )
            or any(type(payload[k]) is not bool for k in ("UsingWheel", "UsingAssists"))
        ):
            return 400, None
        known = RETIRED_EVENT_IDS | {event["EventMeta"]["EventId"]} if event else set()
        if (
            payload["GameId"] != 10
            or payload["EventId"] not in known
            or not valid_event_stage(event, payload["EventId"], payload["StageId"])
        ):
            return 400, None
        return 200, {"EventValid": True}
    if method == "PrototypeDeltaTiming.SubmitTimingData":
        if set(payload) != set(MATCH_FIELDS) | {"Data"}:
            return 400, None
        if any(not valid_int(payload[k]) for k in MATCH_FIELDS):
            return 400, None
        data = payload["Data"]
        keys = {"OverallTime"} | {f"Split{i}" for i in range(1, 11)}
        if not isinstance(data, dict) or set(data) != keys:
            return 400, None
        for key, value in data.items():
            if isinstance(value, Int64):
                value = value.value
            if not valid_int(value, 1 if key == "OverallTime" else 0, 2**63 - 1):
                return 400, None
        if select_delta(delta, {k: payload[k] for k in MATCH_FIELDS}) is None:
            return 501, None
        # Independent section rounding can differ from the overall by milliseconds.
        return 200, {}
    return 501, None
