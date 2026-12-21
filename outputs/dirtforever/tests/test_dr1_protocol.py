"""DR1 transport regression tests; run with python -m unittest tests.test_dr1_protocol."""
import io
from email.message import Message
from pathlib import Path
import unittest

from dr2server.egonet import Int16, Int64, decode_stream, encode_stream
from dr2server.http_body import read_request_body
from dr2server.httpd import RequestHandler

FIXTURE = Path(__file__).parent / 'fixtures' / 'dr1'


def headers(**values):
    result = Message()
    for key, value in values.items():
        result[key.replace('_', '-')] = str(value)
    return result


class DR1ProtocolTests(unittest.TestCase):
    def test_real_game_version_request(self):
        raw = (FIXTURE / 'get-current-version.chunked.bin').read_bytes()
        body = read_request_body(io.BytesIO(raw), headers(Transfer_Encoding='chunked'))
        self.assertEqual(body, (FIXTURE / 'get-current-version.bin').read_bytes())
        self.assertEqual(decode_stream(body), {'GameId': 10})
        self.assertEqual(encode_stream({'GameId': Int16(10)}), body)

    def test_existing_integer_encoding_and_delta_types(self):
        self.assertEqual(encode_stream({'GameId': 10})[15:19], b'si32')
        body = encode_stream({'OverallTime': Int64(300000)})
        self.assertIn(b'si64', body)
        self.assertEqual(decode_stream(body)['OverallTime'].value, 300000)

    def test_content_length_preserved(self):
        body = b'vdic\x00\x00\x00\x00'
        self.assertEqual(read_request_body(io.BytesIO(body), headers(Content_Length=len(body))), body)

    def test_working_dr2_version_capture(self):
        body=(FIXTURE/'dr2-version-reference.bin').read_bytes()
        self.assertEqual(read_request_body(io.BytesIO(body), headers(Content_Length=len(body))), body)
        self.assertEqual(decode_stream(body), {'GameId':13})
        self.assertEqual(encode_stream({'GameId':Int16(13)}), body)
        dr1=(FIXTURE/'get-current-version.bin').read_bytes()
        self.assertEqual(dr1[:-2],body[:-2])

    def test_chunk_extensions_and_trailers(self):
        raw=b'3;x=y\r\nabc\r\n0\r\nX-Test: value\r\n\r\n'
        self.assertEqual(read_request_body(io.BytesIO(raw), headers(Transfer_Encoding='chunked')), b'abc')

    def test_malformed_bodies_rejected(self):
        for raw in (b'Z\r\n',b'4\r\nabc',b'1\r\nxXX',b'0\r\n',b'-1\r\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_request_body(io.BytesIO(raw), headers(Transfer_Encoding='chunked'))
        with self.assertRaises(ValueError):
            read_request_body(io.BytesIO(b'x'), headers(Content_Length=2))
        with self.assertRaises(ValueError):
            read_request_body(io.BytesIO(b'3\r\nabc\r\n0\r\n\r\n'), headers(Transfer_Encoding='chunked'), max_bytes=2)
        with self.assertRaises(ValueError):
            read_request_body(io.BytesIO(), headers(Transfer_Encoding='chunked',Content_Length=0))

    def test_captured_request_through_real_http_handler(self):
        # Keep application dispatch inert: this verifies transport and decoding only.
        seen = {}
        class App:
            def capture(self, data):
                seen.update(data)
                return Path('unused')
        class Server:
            app=App()
        handler=RequestHandler.__new__(RequestHandler)
        handler.server=Server()
        handler.command='POST'
        handler.path='/RP11/STEAM/1.0/'
        handler.headers=headers(Transfer_Encoding='chunked',Content_Type='application/egonet-stream',X_EgoNet_Function='LoginService.GetCurrentVersion')
        handler.rfile=io.BytesIO((FIXTURE/'get-current-version.chunked.bin').read_bytes())
        handler._handle_egonet_rpc=lambda method, params, path: seen.update(rpc=method,params=params)
        handler.do_POST()
        self.assertEqual(seen['rpc'],'LoginService.GetCurrentVersion')
        self.assertEqual(seen['params'],{'GameId':10})
        self.assertEqual(seen['path'],'/RP11/STEAM/1.0/')


if __name__ == '__main__':
    unittest.main()
