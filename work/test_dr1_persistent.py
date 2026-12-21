import re
import copy
import http.client
import json
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dr1.persistent import Publisher, admin_server, build_delta_resolver, write_json
from dr1server.leagues import LeagueFixture
from dr1server.rotation import Rotation
from dr1server.league_standings import standings
from dr2server.egonet import Int64
from tests.test_dr1_version_probe import capture_directory


class PersistentTests(unittest.TestCase):
    def publisher(self, root):
        p = Publisher(root, ROOT / "outputs/catalog-discovery/runtime")
        p.registry = Path(root).resolve() / "registry.json"
        p.initialize()
        return p

    def draft(self):
        return {
            "name": "Test League",
            "events": [
                {
                    "name": "Pant Mawr",
                    "minutes": 12,
                    "mode": 27,
                    "restriction_kind": "car",
                    "restriction_id": 490,
                    "allow_restarts": True,
                    "stages": [{"track": 439, "time": 3, "weather": 2, "service": True}],
                }
            ],
        }

    def test_persistence_queue_catchup_and_immutable_ids(self):
        with capture_directory() as root:
            p = self.publisher(root)
            initial = json.loads(p.registry.read_text())
            self.assertEqual(len(p.state()["active"]), 6)
            self.assertGreaterEqual(p.state()["queued"], 18)
            before = p.rotation.read_bytes()
            p.maintain()
            self.assertEqual(before, p.rotation.read_bytes())
            # Clock advances past every initially queued window, without changing published IDs.
            end = max(end for start, end, e in Rotation(p.rotation).windows) + 1
            with patch("dr1.persistent.time.time", return_value=end):
                p.maintain()
                self.assertEqual(len(p.state()["active"]), 6)
            after = json.loads(p.registry.read_text())
            self.assertTrue(all(after[k] == v for k, v in initial.items()))
            p2 = Publisher(root, p.source)
            p2.registry = p.registry
            p2.initialize()
            self.assertEqual(json.loads(p.registry.read_text()), after)

    def test_publish_multiple_leagues_and_validate_before_write(self):
        with capture_directory() as root:
            p = self.publisher(root)
            before = p.registry.read_bytes()
            draft = self.draft()
            draft["events"][0]["stages"][0]["weather"] = 999
            with self.assertRaises(ValueError):
                p.publish(draft)
            self.assertEqual(before, p.registry.read_bytes())
            draft = self.draft()
            draft["events"].append(copy.deepcopy(draft["events"][0]))
            row = p.publish(draft)
            p.publish(self.draft())
            league = LeagueFixture(p.leagues)
            self.assertEqual(len(league.response(row["season"]["starts_at"])["Fixtures"]), 2)
            self.assertEqual(len(league.sequences[row["league_id"]]), 2)
            self.assertEqual(
                league.response(row["season"]["ends_at"])["Fixtures"][0]["HasEvent"], False
            )
            self.assertEqual(len(LeagueFixture(p.leagues).events), 3)
            large = self.draft()
            large["events"][0]["stages"] *= 25
            with self.assertRaises(ValueError):
                p.publish(large)

    def test_empty_leagues_and_stage_options(self):
        with capture_directory() as root:
            p = self.publisher(root)
            self.assertEqual(LeagueFixture(p.leagues).response(0), {"Fixtures": []})
            spec = self.draft()["events"][0]
            spec.update(owned=True, allow_restarts=False)
            spec["stages"][0]["service"] = False
            e = p.compile_event(spec, 999, 2000000000)
            self.assertEqual(e["EventMeta"]["GameOptions"], 4)
            self.assertFalse(e["EventMeta"]["StageRestart"])
            self.assertEqual(e["StageData"]["Stages"][0]["GameOptions"], 0)
            spec["restriction_id"] = 999999
            with self.assertRaises(ValueError):
                p.compile_event(spec, 999, 2000000000)

    def test_experimental_conditions_preserve_wire_ids(self):
        with capture_directory() as root:
            p = self.publisher(root)
            spec = self.draft()["events"][0]
            spec["stages"][0].update(time=5, weather=6)
            with self.assertRaises(ValueError):
                p.compile_event(spec, 999, 2000000000)
            spec["experimental_conditions"] = True
            for light in p.catalog["times"]:
                for weather in p.catalog["weather"]:
                    spec["stages"][0].update(time=light["id"], weather=weather["id"])
                    e = p.compile_event(spec, 999, 2000000000)
                    stage = e["StageData"]["Stages"][0]
                    self.assertEqual(
                        (stage["TimeOfDayId"], stage["WeatherId"]), (light["id"], weather["id"])
                    )
            draft = self.draft()
            draft["events"] = [spec]
            row = p.publish(draft)
            self.assertEqual(
                LeagueFixture(p.leagues).events[0]["StageData"]["Stages"][0]["WeatherId"],
                weather["id"],
            )
            before = p.registry.read_bytes()
            spec["stages"][0]["weather"] = 999
            with self.assertRaises(ValueError):
                p.publish(draft)
            self.assertEqual(before, p.registry.read_bytes())
            spec["stages"][0]["weather"] = True
            with self.assertRaises(ValueError):
                p.compile_event(spec, 999, 2000000000)

    def test_generated_online_events_disable_restarts(self):
        with capture_directory() as root:
            p = self.publisher(root)
            for special in ("rally", "hillclimb", "owners", "rallycross", "wager"):
                events, _ = p.generator.build(42, 100, p.source, special_type=special)
                self.assertEqual({e["EventMeta"]["EventType"] for e in events}, {0, 1, 2, 3, 4, 5})
                for event in events:
                    meta = event["EventMeta"]
                    self.assertFalse(meta["EventRestart"])
                    self.assertFalse(meta["StageRestart"])
                    self.assertEqual(meta["GameOptions"] & 3, 0)
                self.assertEqual(
                    events[-1]["EventMeta"]["GameOptions"] & 4, 4 if special == "owners" else 0
                )
                self.assertTrue(
                    any(
                        stage["HasServiceArea"]
                        for event in events
                        for stage in event["StageData"]["Stages"]
                    )
                )

    def test_http_publication_and_csrf(self):
        with capture_directory() as root:
            p = self.publisher(root)
            server = admin_server(p, 0)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()

            def request(method, path, body=None, headers=None):
                conn = http.client.HTTPConnection(*server.server_address, timeout=10)
                try:
                    conn.request(method, path, body, headers or {})
                    r = conn.getresponse()
                    return r.status, r.read()
                finally:
                    conn.close()

            try:
                status, html = request("GET", "/")
                self.assertEqual(status, 200)
                token = re.search(r'name="dr1-token"\s+content="([^"]+)"', html.decode()).group(1)
                self.assertEqual(request("GET", "/static/dashboard.js")[0], 200)
                self.assertEqual(request("GET", "/static/dashboard.css")[0], 200)
                self.assertEqual(request("GET", "/static/../../dr1_persistent.py")[0], 404)
                body = json.dumps(self.draft())
                self.assertEqual(request("POST", "/api/leagues", body)[0], 403)
                self.assertEqual(
                    request(
                        "POST",
                        "/api/leagues",
                        body,
                        {"X-DR1-Token": token, "Origin": "https://example.com"},
                    )[0],
                    403,
                )
                self.assertEqual(
                    request("GET", "/api/state", headers={"Host": "evil.example"})[0], 403
                )
                self.assertEqual(
                    request("POST", "/api/leagues", body, {"X-DR1-Token": token})[0], 201
                )
                self.assertEqual(len(json.loads(request("GET", "/api/state")[1])["leagues"]), 1)
            finally:
                server.shutdown()
                t.join()
                server.server_close()

    def test_wr_delta_resolver_and_health_reporting(self):
        resolver, info = build_delta_resolver(
            ROOT / "outputs/delta-model/model-input.json",
            ROOT / "outputs/delta-model/model-config.json",
        )
        self.assertTrue(info["enabled"])
        self.assertEqual(info["stages"], 84)
        self.assertEqual(info["wr_offset_percent"], 3.0)
        entry = resolver({"TrackId": 474, "VehicleClassId": 91, "WeatherId": 0, "LightingId": 0})
        self.assertEqual(entry["data"]["OverallTime"].value, round(441032 * 1.03))
        self.assertIsNone(
            resolver({"TrackId": 502, "VehicleClassId": 78, "WeatherId": 0, "LightingId": 0})
        )
        _, info_override = build_delta_resolver(
            ROOT / "outputs/delta-model/model-input.json",
            ROOT / "outputs/delta-model/model-config.json",
            wr_offset_percent=5.0,
        )
        self.assertEqual(info_override["wr_offset_percent"], 5.0)
        with capture_directory() as root:
            p = self.publisher(root)
            p.delta_info = info
            server = admin_server(p, 0)
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                conn = http.client.HTTPConnection(*server.server_address, timeout=10)
                conn.request("GET", "/health")
                health = json.loads(conn.getresponse().read())
                conn.close()
                self.assertTrue(health["delta_enabled"])
                self.assertEqual(health["delta_wr_offset_percent"], 3.0)
            finally:
                server.shutdown()
                t.join()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
