"""Empty persistent seasons must remain readable without fabricating finishes."""

import json
import unittest
from pathlib import Path

from dr1server.leagues import LeagueFixture
from dr1server.league_standings import seed_opponents, standings
from dr1server.result_store import ResultStore
from dr2server.egonet import Int64, decode_stream, encode_stream
from tests.test_dr1_version_probe import capture_directory


class EmptyLeagueStandingsTests(unittest.TestCase):
    def test_expired_member_without_complete_result(self):
        with capture_directory() as root:
            event = json.loads(Path("data/dr1/test-event.json").read_text())
            event["EventMeta"].update(EventId=991, EventType=1, ExpiryTime=1)
            second = dict(event["StageData"]["Stages"][0], StageId=2)
            event["StageData"]["Stages"].append(second)
            event["StageData"].update(TotalStages=2, AvailableStages=2)
            (root / "event.json").write_text(json.dumps(event))
            config = root / "league.json"
            config.write_text(
                json.dumps(
                    {
                        "version": 3,
                        "leagues": [
                            {
                                "league_id": 990,
                                "name": "Expired season",
                                "owner": 1,
                                "members": [1],
                                "event_files": ["event.json"],
                            }
                        ],
                        "offline_standings": {"enabled": False},
                    }
                )
            )
            league = LeagueFixture(config)
            store = ResultStore(root / "leaderboard.json")
            seed_opponents(league, store)
            payload = {
                "GameId": 10,
                "LeagueId": Int64(990),
                "TopRank": 0,
                "NumResults": 50,
                "PreviousSeason": False,
            }

            def check_zero_points():
                before = dict(store.rows)
                status, response = standings(league, store, payload)
                self.assertEqual(status, 200)
                response = decode_stream(encode_stream(response))
                self.assertEqual(response["TotalEntries"], 1)
                self.assertEqual(response["Entries"][0]["TotalPoints"], 0)
                self.assertEqual(response["Entries"][0]["Rank"], 1)
                self.assertEqual(store.rows, before)

            check_zero_points()
            self.assertFalse(league.response(2)["Fixtures"][0]["HasEvent"])
            self.assertEqual(
                standings(league, store, {**payload, "PreviousSeason": True})[1],
                {"Entries": [], "TotalEntries": 0},
            )
            self.assertEqual(
                standings(league, store, {**payload, "TopRank": 2})[1],
                {"Entries": [], "TotalEntries": 1},
            )
            self.assertEqual(standings(league, store, {**payload, "LeagueId": Int64(999)})[0], 404)
            for stage in (1, 2):
                store.submit(
                    {
                        "EventId": 991,
                        "StageId": stage,
                        "TimeMS": Int64(200000),
                        "VehicleId": 490,
                        "NationalityId": 2,
                        "UsingWheel": False,
                        "UsingAssists": False,
                    },
                    "Local Racer",
                )
                if stage == 1:
                    check_zero_points()
            entry = standings(league, store, payload)[1]["Entries"][0]
            self.assertEqual(entry["TotalPoints"], 25)
            self.assertEqual(entry["Presence"]["Name"], "Local Racer")
