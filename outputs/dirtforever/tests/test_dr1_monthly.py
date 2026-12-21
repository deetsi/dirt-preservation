import json, http.client, threading, unittest
from pathlib import Path
from dr1server.server import create_probe, DR1_PATH
from dr1server.conditions import event_conditions
from dr2server.egonet import encode_stream, decode_stream, Int64
from tests.test_dr1_version_probe import capture_directory


class MonthlyTests(unittest.TestCase):
    def test_explicit_condition_conversions(self):
        self.assertEqual(event_conditions(4, 3), {"WeatherId": 6, "TimeOfDayId": 4})
        self.assertEqual(event_conditions(9, 5), {"WeatherId": 7, "TimeOfDayId": 7})
        for pair in [(3, 1), (1, 0), (True, 1)]:
            with self.assertRaises(ValueError):
                event_conditions(*pair)

    def test_monthly_catalogue_and_six_uploads(self):
        with capture_directory() as root:
            s = create_probe(
                "127.0.0.1",
                0,
                root,
                event_file=Path("data/dr1/test-event.json"),
                enable_delta=True,
                extra_event_files=[
                    Path("data/dr1/second-daily.json"),
                    Path("data/dr1/weekly-test.json"),
                    Path("data/dr1/monthly-test.json"),
                ],
            )
            t = threading.Thread(target=s.serve_forever)
            t.start()
            try:
                c = http.client.HTTPConnection(*s.server_address)

                def rpc(method, payload, status=200):
                    c.request(
                        "POST",
                        DR1_PATH,
                        encode_stream(payload),
                        {"X-EgoNet-Function": method, "Content-Type": "application/egonet-stream"},
                    )
                    r = c.getresponse()
                    b = r.read()
                    self.assertEqual(r.status, status)
                    return decode_stream(b) if b else None

                events = rpc("AsyncChallenge.GetEvents", {"GameId": 10})["EventDescs"]
                self.assertEqual([e["EventMeta"]["EventId"] for e in events], [6, 10, 11, 0, 9])
                m = events[2]
                self.assertEqual(m["Restrictions"]["VehicleClassIDs"], [{"ID": 76}])
                self.assertEqual(m["Restrictions"]["VehicleIDs"], [])
                self.assertEqual(
                    [x["WeatherId"] for x in m["StageData"]["Stages"]], [2, 6, 1, 1, 7, 8]
                )
                self.assertEqual(m["StageData"]["TotalStages"].value, 6)
                rpc("AsyncChallenge.GetEventData", {"GameId": 10, "EventIDs": [6, 10, 11, 0, 9]})
                for stage in range(1, 8):
                    status = 200 if stage <= 6 else 400
                    rpc(
                        "AsyncChallenge.SubmitResult",
                        {
                            "TimeMS": Int64(200000),
                            "GameId": 10,
                            "StageId": stage,
                            "EventId": 11,
                            "VehicleId": 384,
                            "UsingWheel": True,
                            "NationalityId": 2,
                            "UsingAssists": False,
                        },
                        status,
                    )
                    rpc(
                        "AsyncChallenge.GetLeaderboard",
                        {
                            "GameId": 10,
                            "StageId": stage,
                            "EventId": 11,
                            "TopRank": 0,
                            "Presence": [],
                            "NumResults": 10,
                        },
                        status,
                    )
                self.assertEqual(s.app.events_by_id[10]["StageData"]["TotalStages"], 2)
                self.assertEqual(
                    s.app.events_by_id[6]["StageData"]["Stages"][0]["StageBest"],
                    json.loads(Path("data/dr1/test-event.json").read_text(encoding="utf-8"))[
                        "Delta"
                    ]["OverallTimeMs"],
                )
                self.assertEqual(
                    s.app.events_by_id[9]["StageData"]["Stages"][0]["StageBest"], 176000
                )
                c.close()
            finally:
                s.shutdown()
                t.join()
                s.server_close()
