"""DR1 RPC dispatch independent of sockets and HTTP request objects.

The transport owns request decoding, sending and capture files. This dispatcher
uses the shared application state and returns an explicit response description.
Native field names and integer wrappers must not be translated into DR2 models.
"""

import copy
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from dr2server.egonet import UInt32, UInt64, Int64, Timestamp, encode_stream
from .constants import GAME_ID, PROTOCOL_VERSION
from .events import catalogue
from .delta import delta_response
from .submissions import submission_response, RETIRED_EVENT_IDS
from .leaderboard import leaderboard_response


@dataclass
class RpcResponse:
    """Wire bytes and metadata; no socket or filesystem operations."""

    body: bytes = b""
    status: int = 200
    content_type: str = "application/egonet-stream"
    headers: dict[str, str] = field(default_factory=dict)
    capture: dict[str, Any] | None = None
    error_reason: str | None = None


class RpcDispatcher:
    """One instance per request; persistent game state belongs to app."""

    def __init__(self, app):
        self.app = app
        self.response = RpcResponse()

    def dispatch(self, method: str, payload: dict) -> RpcResponse:
        self.response = RpcResponse()
        self._dispatch(method, payload)
        return self.response

    def _respond(
        self, body, *, status=200, content_type="application/egonet-stream", extra_headers=None
    ):
        self.response.body = body
        self.response.status = status
        self.response.content_type = content_type
        self.response.headers = extra_headers or {}

    def _capture(self, metadata):
        self.response.capture = metadata

    def _error(self, status, reason):
        # Retain the original HTTP error path for the version validation failure.
        self.response.status = status
        self.response.error_reason = reason

    def _dispatch(self, method, payload):
        if method == "AsyncChallenge.GetLeaderboard":
            status, response = leaderboard_response(
                payload, self.app.issued_events.get(payload.get("EventId"), self.app.event_raw)
            )
            if status == 200 and self.app.results:
                event = self.app.issued_events.get(payload["EventId"])
                response = self.app.results.leaderboard(
                    payload, cumulative=bool(event and event["StageData"]["TotalStages"] > 1)
                )
            self._respond(
                encode_stream(response) if response is not None else b"",
                status=status,
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"} if status == 200 else {},
            )
            self._capture(
                {
                    "status": status,
                    "body": response,
                    "note": "Local stage leaderboard when enabled; otherwise empty",
                },
            )
            return
        if method in ("AsyncChallenge.SubmitResult", "PrototypeDeltaTiming.SubmitTimingData"):
            status, response = submission_response(
                method,
                payload,
                self.app.issued_events.get(payload.get("EventId"), self.app.event_raw),
                self.app.delta,
            )
            if status == 200 and method == "AsyncChallenge.SubmitResult" and self.app.results:
                try:
                    if not 0 <= payload["NationalityId"] <= 32767:
                        raise ValueError("Nationality does not fit leaderboard field")
                    if not self.app.results.submit(payload, self.app.player_name):
                        status, response = 409, None
                except ValueError:
                    status, response = 400, None
                except OSError:
                    status, response = 500, None

            self._respond(
                encode_stream(response) if response is not None else b"",
                status=status,
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"} if status == 200 else {},
            )
            self._capture(
                {
                    "status": status,
                    "body": response,
                    "note": "Validated upload; opt-in result store saves before acknowledgement. Diagnostic capture retained.",
                },
            )
            return
        if method == "PrototypeDeltaTiming.GetDeltaTime":
            status, response = delta_response(self.app.delta, payload)
            self._respond(
                encode_stream(response) if response is not None else b"",
                status=status,
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"} if status == 200 else {},
            )
            self._capture(
                {
                    "status": status,
                    "body": response,
                    "note": "Opt-in exact-tuple delta; request contains no event ID or mode",
                },
            )
            return
        if method == "AsyncChallenge.GetResults":
            # Operation 3 (0x429631), builder 0x42a149: EventIds / Results.
            # Reward offers are derived from stored finishes when configured.
            ids = payload.get("EventIds")
            # Previous multi-stage pilots may remain in the game save after a profile switch.
            # Issued definitions also bound late uploads to their original stage IDs.
            known = (
                (RETIRED_EVENT_IDS | set(self.app.issued_events) | self.app.catalogue_ids)
                if (self.app.events or self.app.rotation or self.app.league)
                else set()
            )
            if (
                set(payload) != {"GameId", "EventIds"}
                or payload.get("GameId") != GAME_ID
                or not isinstance(ids, list)
                or not 1 <= len(ids) <= 6
                or any(type(i) is not int or i not in known for i in ids)
            ):
                self._respond(b"", status=400, content_type="application/egonet-stream")
                self._capture({"status": 400, "note": "Invalid local result-history request"})
                return
            # Outer Results is a registered custom object (0x41f990); its
            # reader 0x428b50 reads an inner Results vector (0x426310).
            rows = self.app.reward_probe.offer(ids, time.time()) if self.app.reward_probe else []
            response = {"Results": {"Results": rows}}
            self._respond(
                encode_stream(response),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {
                    "status": 200,
                    "body": response,
                    "note": "Local reward offers when configured; otherwise empty",
                },
            )
            return
        if method == "AsyncChallenge.GetEventData":
            ids = payload.get("EventIDs")
            known = (
                ({0} | set(self.app.issued_events))
                if (
                    self.app.rotation
                    or (self.app.reward_probe and self.app.reward_probe.expiry_overrides)
                )
                else self.app.catalogue_ids
            )
            if (
                payload.get("GameId") != GAME_ID
                or set(payload) != {"GameId", "EventIDs"}
                or not isinstance(ids, list)
                or not ids
                or len(ids) > 6
                or any(type(i) is not int or i not in known for i in ids)
            ):
                self._respond(b"", status=400, content_type="application/egonet-stream")
                return
            # Response parser 0x428b50 reads Results as a vector via 0x426310.
            # Native participation state is retained by the game; this adapter sends an empty vector.
            response = {"Results": []}
            self._respond(
                encode_stream(response),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {
                    "status": 200,
                    "body": response,
                    "note": "Empty local participation results; live acceptance pending",
                },
            )
            return
        if method == "AsyncChallenge.GetEvents":
            if payload != {"GameId": GAME_ID}:
                self._respond(b"", status=400, content_type="application/egonet-stream")
                return
            now = int(time.time())
            raw, events = (
                self.app.rotating_catalogue(now)
                if self.app.rotation
                else (self.app.catalogue_raw, self.app.catalogue_wire)
            )
            if self.app.reward_probe and self.app.reward_probe.expiry_overrides:
                effective = []
                for original in self.app.events:
                    event = copy.deepcopy(original)
                    deadline = self.app.reward_probe.expiry_overrides.get(
                        str(event["EventMeta"]["EventId"])
                    )
                    if deadline is not None:
                        if now >= deadline:
                            continue
                        event["EventMeta"]["ExpiryTime"] = deadline
                    effective.append(event)
                raw, events = catalogue(effective)
            self._respond(
                encode_stream({"CurTime": Timestamp(now), "EventDescs": events}),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {
                    "status": 200,
                    "body": {"CurTime": now, "EventDescs": raw},
                    "note": (
                        "Experimental catalogue; tile/entry acceptance pending"
                        if events
                        else "Empty catalogue"
                    ),
                },
            )
            return
        if method == "WebIntegration.GetAuthenticatedUrl" and getattr(self.app, "portal", None):
            if set(payload) != {"WebPath"} or not isinstance(payload["WebPath"], str):
                self._respond(b"", status=400, content_type="application/egonet-stream")
                return
            response = {"Url": self.app.portal.url}
            self._respond(
                encode_stream(response),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {"status": 200, "body": response, "note": "Local league portal; no external login"},
            )
            return
        if method == "Leagues.GetLeagueStandings" and self.app.league:
            from .league_standings import standings

            status, response = standings(self.app.league, self.app.results, payload)
            self._respond(
                encode_stream(response) if response is not None else b"",
                status=status,
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"} if status == 200 else {},
            )
            self._capture(
                {
                    "status": status,
                    "body": response,
                    "note": "Local season points; simulated opponents labelled [SIM]",
                },
            )
            return
        if method == "Leagues.GetSeasonByEventId" and self.app.league:
            status, response = self.app.league.season_response(payload)
            self._respond(
                encode_stream(response) if response is not None else b"",
                status=status,
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"} if status == 200 else {},
            )
            self._capture(
                {"status": status, "body": response, "note": "Stored league season; SeasonType0"},
            )
            return
        if method == "Leagues.GetLeagueFixtures":
            if payload != {"GameId": GAME_ID}:
                self._respond(b"", status=400, content_type="application/egonet-stream")
                return
            response = (
                self.app.league.response(time.time()) if self.app.league else {"Fixtures": []}
            )
            self._respond(
                encode_stream(response),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {
                    "status": 200,
                    "body": response,
                    "note": (
                        "Local league fixture pilot"
                        if self.app.league
                        else "No local league fixtures configured"
                    ),
                },
            )
            return
        if method in (
            "LoginService.Tick",
            "DataMining.DataEvent",
            "RaceNet.GetContentMask",
            "RaceNet.CheckAccountLinked",
            "RaceNetGiftService.GetGifts",
        ):
            if method == "RaceNet.CheckAccountLinked":
                # The single-player preservation account is registered locally.
                # This does not create or link an account on the RaceNet website.
                response = {"IsLinked": True}
            elif method == "RaceNetGiftService.GetGifts":
                if payload != {"GameId": GAME_ID}:
                    self._respond(b"", status=400, content_type="application/egonet-stream")
                    return
                # Verified si32 fields; this service has no gifts to award.
                response = {"GiftCount": 0, "Credits": 0, "Miles": 0}
            elif method == "RaceNet.GetContentMask":
                if payload != {"GameId": GAME_ID}:
                    self._respond(b"", status=400, content_type="application/egonet-stream")
                    self._capture({"status": 400, "note": "Expected DR1 GameId 10"})
                    return
                # Verified si32 type. Zero enables no unverified content bits.
                response = {"ContentMask": 0}
            else:
                # Minimal acknowledgement candidate; no telemetry forwarding.
                response = {}
            self._respond(
                encode_stream(response),
                content_type="application/egonet-stream",
                extra_headers={"X-EgoNet-Result": "0"},
            )
            self._capture(
                {
                    "status": 200,
                    "body": response,
                    "note": "Local baseline; live acceptance pending",
                },
            )
            return
        if method == "LoginService.Login":
            # Local single-player identity, not Steam-ticket authentication.
            if not isinstance(payload.get("Name"), str) or not payload.get("SteamTicket"):
                self._capture({"status": 400, "note": "Missing Name or SteamTicket"})
                self._respond(b"", status=400, content_type="application/egonet-stream")
                return
            self.app.player_name = (
                payload["Name"].encode("utf-8")[:127].decode("utf-8", errors="ignore")
            )
            values = {
                "Name": payload["Name"],
                "PrincipalId": Int64(1),
                "XUID": UInt64(0),
                "SteamId": UInt64(0),
                "SubjectId": UInt64(1),
            }
            headers = {"X-EgoNet-Result": "0", "X-EgoNet-SessionID": secrets.token_hex(16)}
            self._respond(
                encode_stream(values),
                content_type="application/egonet-stream",
                extra_headers=headers,
            )
            self._capture(
                {
                    "status": 200,
                    "mode": "local-only; Steam ticket not validated",
                    "fields": {
                        "Name": "dstr",
                        "PrincipalId": "si64",
                        "XUID": "ui64",
                        "SteamId": "ui64",
                        "SubjectId": "ui64",
                    },
                    "identity_policy": "PrincipalId=1, SubjectId=1, platform IDs=0; live acceptance pending",
                },
            )
            return
        if method != "LoginService.GetCurrentVersion":
            self._capture({"status": 501, "note": "Captured; DR1 handler not implemented"})
            self._respond(b"", status=501, content_type="application/egonet-stream")
            return
        if payload != {"GameId": GAME_ID}:
            self._error(400, "Expected DR1 GameId 10")
            return
        body = encode_stream({"Version": UInt32(PROTOCOL_VERSION)})
        headers = {"X-EgoNet-Result": "0"}
        self._respond(body, content_type="application/egonet-stream", extra_headers=headers)
        self._capture(
            {
                "status": 200,
                "headers": headers,
                "body": {"Version": PROTOCOL_VERSION},
                "wire_type": "ui32",
            },
        )
