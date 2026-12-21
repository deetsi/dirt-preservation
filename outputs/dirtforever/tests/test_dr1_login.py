import http.client
import struct
import threading
import unittest
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import encode_stream, UInt64
from tests.test_dr1_version_probe import capture_directory


class LoginTests(unittest.TestCase):
    def test_local_login_wire_schema_and_unknown_followup(self):
        with capture_directory() as root:
            server=create_probe('127.0.0.1',0,root)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def call(method,payload):
                    conn=http.client.HTTPConnection(*server.server_address,timeout=5)
                    try:
                        conn.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':method,'Content-Type':'application/egonet-stream'})
                        r=conn.getresponse();return r.status,r.getheader('X-EgoNet-SessionID'),r.read()
                    finally:conn.close()
                status,session,body=call('LoginService.Login',{'Name':'Local test','SteamTicket':b'synthetic-test-ticket'})
                self.assertEqual(status,200)
                self.assertRegex(session,r'^[0-9a-f]{32}$')
                expected=b'vdic'+struct.pack('<I',5)
                for key,wire in [('Name',b'dstr'+struct.pack('<I',10)+b'Local test'),
                                 ('PrincipalId',b'si64'+struct.pack('<q',1)),
                                 ('XUID',b'ui64'+struct.pack('<Q',0)),
                                 ('SteamId',b'ui64'+struct.pack('<Q',0)),
                                 ('SubjectId',b'ui64'+struct.pack('<Q',1))]:
                    expected+=bytes([len(key)])+key.encode()+wire
                self.assertEqual(body,expected)
                self.assertNotEqual(session,call('LoginService.Login',{'Name':'Local test','SteamTicket':b'test'})[1])
                self.assertEqual(call('Unknown.Method',{})[0],501)
                self.assertEqual(call('LoginService.Login',{'Name':'Local test'})[0],400)
            finally:server.shutdown();thread.join();server.server_close()

    def test_ui64_boundaries(self):
        self.assertTrue(encode_stream({'v':UInt64(2**64-1)}).endswith(b'ui64'+b'\xff'*8))
        with self.assertRaises(struct.error):encode_stream({'v':UInt64(-1)})
