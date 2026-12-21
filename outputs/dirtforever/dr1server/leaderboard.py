"""Empty local leaderboard until result storage is implemented."""

from dr2server.egonet import UInt64
from .submissions import RETIRED_EVENT_IDS, valid_int, valid_event_stage


def leaderboard_response(payload, event):
    fields = {"GameId", "StageId", "EventId", "TopRank", "Presence", "NumResults"}
    if not isinstance(payload, dict) or set(payload) != fields:
        return 400, None
    if any(not valid_int(payload[k]) for k in fields - {"Presence"}):
        return 400, None
    known = RETIRED_EVENT_IDS | {event["EventMeta"]["EventId"]} if event else set()
    if (
        payload["GameId"] != 10
        or not valid_event_stage(event, payload["EventId"], payload["StageId"])
        or payload["EventId"] not in known
        or not 1 <= payload["NumResults"] <= 100
    ):
        return 400, None
    presence = payload["Presence"]
    if not isinstance(presence, list) or len(presence) > 100:
        return 400, None
    for person in presence:
        if not isinstance(person, dict) or set(person) != {"SteamId", "Name"}:
            return 400, None
        steam_id = person["SteamId"]
        if isinstance(steam_id, UInt64):
            steam_id = steam_id.value
        if (
            not valid_int(steam_id, 0, 2**64 - 1)
            or not isinstance(person["Name"], str)
            or len(person["Name"]) > 256
        ):
            return 400, None
    # Operation5 builder429ed3: vectors and signed32 counts, no outer wrapper.
    return 200, {"FriendsLB": [], "GlobalLB": [], "FriendLBCount": 0, "GlobalLBCount": 0}
