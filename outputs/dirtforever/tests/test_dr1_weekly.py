import copy, http.client, threading, unittest, json
from pathlib import Path
from dr1server.server import create_probe, DR1_PATH
from dr1server.events import load_event
from dr2server.egonet import encode_stream, decode_stream, Int64
from tests.test_dr1_version_probe import capture_directory


class WeeklyTests(unittest.TestCase):
    def test_weekly_http_and_daily_regression(self):
        # Fixture targets are fixed; the live calibration registry evolves independently.
        with capture_directory() as root:
            server = create_probe(
                "127.0.0.1",
                0,
                root,
                event_file=Path("data/dr1/test-event.json"),
                enable_delta=True,
                extra_event_files=[
                    Path("data/dr1/weekly-test.json"),
                    Path("data/dr1/second-daily.json"),
                ],
            )
            t = threading.Thread(target=server.serve_forever)
            t.start()
            try:
                c = http.client.HTTPConnection(*server.server_address)

                def rpc(method, payload, status=200):
                    c.request(
                        "POST",
                        DR1_PATH,
                        encode_stream(payload),
                        {"X-EgoNet-Function": method, "Content-Type": "application/egonet-stream"},
                    )
                    r = c.getresponse()
                    body = r.read()
                    self.assertEqual(r.status, status)
                    return decode_stream(body) if body else None

                events = rpc("AsyncChallenge.GetEvents", {"GameId": 10})["EventDescs"]
                self.assertEqual([e["EventMeta"]["EventId"] for e in events], [6, 10, 0, 0, 9])
                weekly = events[1]
                self.assertEqual(
                    [s["TrackModelId"] for s in weekly["StageData"]["Stages"]], [441, 439]
                )
                self.assertEqual([s["StageId"] for s in weekly["StageData"]["Stages"]], [1, 2])
                self.assertEqual(weekly["Restrictions"]["VehicleIDs"], [{"ID": 490}])
                self.assertEqual(weekly["StageData"]["TotalStages"].value, 2)
                for slot, file in [(0, "test-event.json"), (4, "second-daily.json")]:
                    expected = decode_stream(
                        encode_stream({"event": load_event(Path("data/dr1") / file)[1]})
                    )["event"]
                    # The advertised target follows the explicit Delta configuration,
                    # while the issued definition keeps its historical stage fields.
                    config = json.loads((Path("data/dr1") / file).read_text(encoding="utf-8"))[
                        "Delta"
                    ]
                    stage = expected["StageData"]["Stages"][0]
                    stage["StageBest"] = Int64(config["OverallTimeMs"])
                    stage["TargetTime"] = {
                        "OverallTime": Int64(config["OverallTimeMs"]),
                        **{f"Split{i+1}": Int64(v) for i, v in enumerate(config["SplitTimesMs"])},
                    }
                    self.assertEqual(encode_stream(events[slot]), encode_stream(expected))
                rpc("AsyncChallenge.GetEventData", {"GameId": 10, "EventIDs": [6, 10, 0, 0, 9]})
                for event, stage, status in [
                    (10, 1, 200),
                    (10, 2, 200),
                    (10, 3, 400),
                    (6, 2, 400),
                    (9, 2, 400),
                    (8, 2, 400),
                ]:
                    rpc(
                        "AsyncChallenge.SubmitResult",
                        {
                            "GameId": 10,
                            "EventId": event,
                            "StageId": stage,
                            "TimeMS": Int64(200000),
                            "VehicleId": 490,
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
                            "EventId": event,
                            "StageId": stage,
                            "TopRank": 0,
                            "Presence": [],
                            "NumResults": 10,
                        },
                        status,
                    )
                c.close()
            finally:
                server.shutdown()
                t.join()
                server.server_close()

    def test_invalid_stage_counts_and_ids(self):
        original = json.loads(Path("data/dr1/weekly-test.json").read_text())
        with capture_directory() as root:
            for change in ("count", "id", "slot"):
                d = copy.deepcopy(original)
                if change == "count":
                    d["StageData"]["AvailableStages"] = 1
                elif change == "id":
                    d["StageData"]["Stages"][1]["StageId"] = 1
                else:
                    d["EventMeta"]["EventType"] = 0
                p = root / "invalid.json"
                p.write_text(json.dumps(d))
                with self.assertRaises(ValueError):
                    load_event(p)
