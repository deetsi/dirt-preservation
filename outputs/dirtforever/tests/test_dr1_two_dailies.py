import json
import copy
import http.client
import threading
import unittest
from pathlib import Path
from dr1server.events import catalogue, load_event
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import encode_stream, decode_stream, Int64
from tests.test_dr1_version_probe import capture_directory


class TwoDailyTests(unittest.TestCase):
    def test_catalogue_and_per_event_routes(self):
        # Fixture targets are fixed; the live calibration registry evolves independently.
        with capture_directory() as root:
            server = create_probe(
                "127.0.0.1",
                0,
                root,
                event_file=Path("data/dr1/test-event.json"),
                enable_delta=True,
                extra_event_files=[Path("data/dr1/second-daily.json")],
            )
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                c = http.client.HTTPConnection(*server.server_address)

                def rpc(method, payload, status=200):
                    c.request(
                        "POST",
                        DR1_PATH,
                        encode_stream(payload),
                        {"Content-Type": "application/egonet-stream", "X-EgoNet-Function": method},
                    )
                    r = c.getresponse()
                    data = r.read()
                    self.assertEqual(r.status, status)
                    return decode_stream(data) if data else None

                events = rpc("AsyncChallenge.GetEvents", {"GameId": 10})["EventDescs"]
                self.assertEqual([e["EventMeta"]["EventType"] for e in events], list(range(5)))
                self.assertEqual([e["EventMeta"]["EventId"] for e in events], [6, 0, 0, 0, 9])
                self.assertEqual(events[4]["Restrictions"]["VehicleIDs"], [{"ID": 490}])
                self.assertEqual(events[0]["Restrictions"]["VehicleClassIDs"], [])
                self.assertEqual(events[4]["Restrictions"]["VehicleClassIDs"], [])
                rpc("AsyncChallenge.GetResults", {"GameId": 10, "EventIds": [8]})
                for slot in [1, 2, 3]:
                    self.assertEqual(events[slot]["EventMeta"]["GameModeId"], 27)
                    self.assertEqual(events[slot]["StageData"]["Stages"], [])
                for slot, fixture in [(0, "test-event.json"), (4, "second-daily.json")]:
                    target = json.loads((Path("data/dr1") / fixture).read_text(encoding="utf-8"))[
                        "Delta"
                    ]["OverallTimeMs"]
                    stage = events[slot]["StageData"]["Stages"][0]
                    self.assertEqual(stage["StageBest"].value, target)
                    self.assertEqual(stage["TargetTime"]["OverallTime"].value, target)
                for event_id in [6, 9]:
                    rpc("AsyncChallenge.GetEventData", {"GameId": 10, "EventIDs": [event_id]})
                    rpc(
                        "AsyncChallenge.SubmitResult",
                        {
                            "TimeMS": Int64(180000),
                            "GameId": 10,
                            "StageId": 1,
                            "EventId": event_id,
                            "VehicleId": 490,
                            "UsingWheel": True,
                            "UsingAssists": False,
                            "NationalityId": 2,
                        },
                    )
                    rpc(
                        "AsyncChallenge.GetLeaderboard",
                        {
                            "GameId": 10,
                            "StageId": 1,
                            "EventId": event_id,
                            "TopRank": 0,
                            "Presence": [],
                            "NumResults": 10,
                        },
                    )
                rpc("AsyncChallenge.GetResults", {"GameId": 10, "EventIds": [6, 9]})
                rpc("AsyncChallenge.GetEventData", {"GameId": 10, "EventIDs": [6, 0, 0, 0, 9]})
                rpc("AsyncChallenge.GetResults", {"GameId": 10, "EventIds": [6, 0, 0, 0, 9]})
                rpc(
                    "AsyncChallenge.GetLeaderboard",
                    {
                        "GameId": 10,
                        "StageId": 1,
                        "EventId": 0,
                        "TopRank": 0,
                        "Presence": [],
                        "NumResults": 10,
                    },
                    400,
                )
                rpc(
                    "AsyncChallenge.SubmitResult",
                    {
                        "TimeMS": Int64(180000),
                        "GameId": 10,
                        "StageId": 1,
                        "EventId": 0,
                        "VehicleId": 490,
                        "UsingWheel": True,
                        "UsingAssists": False,
                        "NationalityId": 2,
                    },
                    400,
                )
                rpc("AsyncChallenge.GetEventData", {"GameId": 10, "EventIDs": [999]}, 400)
                rpc("AsyncChallenge.GetResults", {"GameId": 10, "EventIds": [999]}, 400)
                c.close()
            finally:
                server.shutdown()
                worker.join()
                server.server_close()

    def test_duplicate_slot_and_id_rejected(self):
        first = load_event("data/dr1/test-event.json")[0]
        second = load_event("data/dr1/second-daily.json")[0]
        self.assertEqual(catalogue([first])[0], [first])
        duplicate = copy.deepcopy(second)
        duplicate["EventMeta"]["EventId"] = 6
        with self.assertRaises(ValueError):
            catalogue([first, duplicate])
        duplicate = copy.deepcopy(second)
        duplicate["EventMeta"]["EventType"] = 0
        with self.assertRaises(ValueError):
            catalogue([first, duplicate])
