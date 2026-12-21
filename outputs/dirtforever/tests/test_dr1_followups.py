import http.client
import threading
import unittest
from unittest.mock import patch
import struct
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import encode_stream
from tests.test_dr1_version_probe import capture_directory


class FollowupTests(unittest.TestCase):
    def test_followup_wire_responses(self):
        with capture_directory() as root:
            server=create_probe('127.0.0.1',0,root)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def call(method,payload):
                    c=http.client.HTTPConnection(*server.server_address,timeout=5)
                    try:
                        c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':method,'Content-Type':'application/egonet-stream'})
                        r=c.getresponse();return r.status,r.getheader('X-EgoNet-Result'),r.read()
                    finally:c.close()
                self.assertEqual(call('RaceNet.GetContentMask',{'GameId':10}),
                    (200,'0',b'vdic\x01\0\0\0\x0bContentMasksi32\0\0\0\0'))
                self.assertEqual(call('RaceNet.GetContentMask',{'GameId':13})[0],400)
                self.assertEqual(call('RaceNet.CheckAccountLinked',{}),
                    (200,'0',b'vdic\x01\0\0\0\x08IsLinkedbool\x01'))
                self.assertEqual(call('RaceNetGiftService.GetGifts',{'GameId':10}),
                    (200,'0',b'vdic\x03\0\0\0\x09GiftCountsi32\0\0\0\0\x07Creditssi32\0\0\0\0\x05Milessi32\0\0\0\0'))
                self.assertEqual(call('RaceNetGiftService.GetGifts',{'GameId':13})[0],400)
                self.assertEqual(call('Leagues.GetLeagueFixtures',{'GameId':10}),
                    (200,'0',b'vdic\x01\0\0\0\x08Fixturesvvtr\0\0\0\0'))
                self.assertEqual(call('Leagues.GetLeagueFixtures',{'GameId':13})[0],400)
                with patch('dr1server.server.time.time',return_value=1789582000):
                    self.assertEqual(call('AsyncChallenge.GetEvents',{'GameId':10}),
                        (200,'0',b'vdic\x02\0\0\0\x07CurTimetutc'+struct.pack('<I',1789582000)+b'\x0aEventDescsvvtr\0\0\0\0'))
                self.assertEqual(call('AsyncChallenge.GetEvents',{'GameId':13})[0],400)
                for method,payload in [('LoginService.Tick',{}),('DataMining.DataEvent',{'Statistics':[]})]:
                    self.assertEqual(call(method,payload),(200,'0',b'vdic\0\0\0\0'))
                self.assertEqual(call('Unimplemented.RPC',{})[0],501)
            finally:server.shutdown();thread.join();server.server_close()
