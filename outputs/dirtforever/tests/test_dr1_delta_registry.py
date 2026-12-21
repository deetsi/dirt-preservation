import copy
import json
import http.client
import threading
import unittest
from pathlib import Path
from dr1server.delta import load_registry, load_delta
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import encode_stream, decode_stream, Int64
from tests.test_dr1_version_probe import capture_directory


class RegistryTests(unittest.TestCase):
    def test_multiple_tuples_and_daily_regression(self):
        fixture = Path('data/dr1/test-event.json')
        original = json.loads(fixture.read_text())['Delta']
        # Synthetic IDs only; not candidates for live game configuration.
        second = copy.deepcopy(original)
        second['Match']['VehicleClassId'] = 12345
        second['OverallTimeMs'] = 250000
        third = copy.deepcopy(original)
        third['Match']['TrackId'] = 12346
        third['OverallTimeMs'] = 280000
        entries = [original, second, third]
        with capture_directory() as root:
            registry = Path(root) / 'registry.json'
            registry.write_text(json.dumps({'schema_version': 1, 'deltas': entries}))
            server = create_probe('127.0.0.1', 0, root, event_file=fixture,
                                  enable_delta=True, delta_registry=registry)
            self.assertEqual(server.app.event_raw['StageData']['Stages'][0]['StageBest'], original['OverallTimeMs'])
            self.assertEqual(server.app.event_wire['StageData']['Stages'][0]['TargetTime']['OverallTime'].value, original['OverallTimeMs'])
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                c = http.client.HTTPConnection(*server.server_address)
                for entry in entries + [original]:
                    c.request('POST', DR1_PATH, encode_stream(entry['Match']),
                              {'Content-Type':'application/egonet-stream', 'X-EgoNet-Function': 'PrototypeDeltaTiming.GetDeltaTime'})
                    response = c.getresponse()
                    self.assertEqual(response.status, 200)
                    data = decode_stream(response.read())['Data']
                    self.assertEqual(data['OverallTime'].value, entry['OverallTimeMs'])
                    self.assertTrue(all(isinstance(v, Int64) for v in data.values()))
                    c.request('POST', DR1_PATH, encode_stream({**entry['Match'], 'Data':data}),
                              {'Content-Type':'application/egonet-stream', 'X-EgoNet-Function': 'PrototypeDeltaTiming.SubmitTimingData'})
                    response = c.getresponse()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(decode_stream(response.read()), {})
                c.request('POST', DR1_PATH, encode_stream({**original['Match'], 'TrackId':99999}),
                          {'Content-Type':'application/egonet-stream', 'X-EgoNet-Function': 'PrototypeDeltaTiming.GetDeltaTime'})
                response = c.getresponse()
                self.assertEqual(response.status, 501)
                response.read()
                c.close()
            finally:
                server.shutdown()
                worker.join()
                server.server_close()

    def test_reject_duplicates_conflicts_and_disabled(self):
        fixture = Path('data/dr1/test-event.json')
        entry = json.loads(fixture.read_text())['Delta']
        fallback = load_delta(fixture, True)
        with capture_directory() as root:
            p = Path(root) / 'registry.json'
            for entries in [[entry, entry], [{**entry, 'OverallTimeMs':1}]]:
                p.write_text(json.dumps({'schema_version':1,'deltas':entries}))
                with self.assertRaises(ValueError):
                    load_registry(p, fallback, True)
            self.assertIsNone(load_registry(p, fallback, False))
            p.write_text(json.dumps({'schema_version':1,'deltas':[entry]}))
            self.assertEqual(len(load_registry(p, None, True)['entries']), 1)
            self.assertEqual(len(load_registry(None, fallback, True)['entries']), 1)
            with self.assertRaises(ValueError):
                load_registry(None, None, True)

    def test_dynamic_resolver_works_with_rotation_and_fails_closed(self):
        from dr1server.delta import validate_delta

        fixture = json.loads(Path('data/dr1/test-event.json').read_text(encoding='utf-8'))

        def resolver(match):
            if match['TrackId'] == 474 and match['VehicleClassId'] == 91:
                return validate_delta(
                    {
                        'Match': dict(match),
                        'OverallTimeMs': 454263,
                        'SplitTimesMs': [45426] * 9 + [45429],
                    }
                )
            return None

        with capture_directory() as directory:
            root = directory.resolve()
            event_path = root / 'event-501.json'
            fixture['EventMeta'].update(EventId=501, ExpiryTime=2000000000)
            event_path.write_text(json.dumps(fixture), encoding='utf-8')
            rot_path = root / 'rotation.json'
            rot_path.write_text(
                json.dumps(
                    {'version': 1, 'windows': [{'start': 1, 'event_file': str(event_path)}]}
                ),
                encoding='utf-8',
            )
            server = create_probe(
                '127.0.0.1', 0, root, rotation_file=rot_path, delta_resolver=resolver
            )
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                c = http.client.HTTPConnection(*server.server_address)
                req = {'TrackId': 474, 'VehicleClassId': 91, 'WeatherId': 0, 'LightingId': 0}
                c.request(
                    'POST',
                    DR1_PATH,
                    encode_stream(req),
                    {
                        'Content-Type': 'application/egonet-stream',
                        'X-EgoNet-Function': 'PrototypeDeltaTiming.GetDeltaTime',
                    },
                )
                resp = c.getresponse()
                self.assertEqual(resp.status, 200)
                data = decode_stream(resp.read())['Data']
                self.assertEqual(data['OverallTime'].value, 454263)
                self.assertTrue(all(isinstance(v, Int64) for v in data.values()))

                c.request(
                    'POST',
                    DR1_PATH,
                    encode_stream({**req, 'Data': data}),
                    {
                        'Content-Type': 'application/egonet-stream',
                        'X-EgoNet-Function': 'PrototypeDeltaTiming.SubmitTimingData',
                    },
                )
                resp = c.getresponse()
                self.assertEqual(resp.status, 200)
                self.assertEqual(decode_stream(resp.read()), {})

                c.request(
                    'POST',
                    DR1_PATH,
                    encode_stream({**req, 'TrackId': 502, 'VehicleClassId': 78}),
                    {
                        'Content-Type': 'application/egonet-stream',
                        'X-EgoNet-Function': 'PrototypeDeltaTiming.GetDeltaTime',
                    },
                )
                resp = c.getresponse()
                self.assertEqual(resp.status, 501)
                resp.read()
                c.close()
            finally:
                server.shutdown()
                worker.join()
                server.server_close()
