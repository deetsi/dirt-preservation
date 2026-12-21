import http.client
import json
import uuid
from contextlib import contextmanager
import threading
import unittest
from pathlib import Path
from dr1server.server import create_probe, DR1_PATH


@contextmanager
def capture_directory():
    # mkdir's inherited ACL works in restricted Windows environments where
    # TemporaryDirectory's private ACL can deny access to worker threads.
    path=Path('runtime') / ('test-version-'+uuid.uuid4().hex)
    path.mkdir(parents=True)
    try:yield path
    finally:
        for file in path.glob('*.json'):file.unlink()
        path.rmdir()


class VersionProbeTests(unittest.TestCase):
    def test_real_chunked_exchange_and_next_rpc_capture(self):
        with capture_directory() as temp:
            server=create_probe('127.0.0.1',0,temp)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def call(method,body,path=DR1_PATH):
                    conn=http.client.HTTPConnection(*server.server_address,timeout=5)
                    try:
                        conn.request('POST',path,body=body,headers={'Transfer-Encoding':'chunked','Content-Type':'application/egonet-stream','X-EgoNet-Function':method})
                        response=conn.getresponse();return response.status,response.getheader('X-EgoNet-Result'),response.read()
                    finally:conn.close()
                body=(Path('tests/fixtures/dr1/get-current-version.chunked.bin')).read_bytes()
                status,result,response=call('LoginService.GetCurrentVersion',body)
                self.assertEqual((status,result),(200,'0'))
                self.assertEqual(response,b'vdic\x01\x00\x00\x00\x07Versionui32\x0b\x00\x00\x00')
                self.assertEqual(call('LoginService.Login',b'8\r\nvdic\x00\x00\x00\x00\r\n0\r\n\r\n')[0],400)
                captures=[json.loads(p.read_text()) for p in Path(temp).glob('*.json')]
                self.assertTrue(any(c['headers']['X-EgoNet-Function']=='LoginService.Login' for c in captures))
                self.assertEqual(call('LoginService.GetCurrentVersion',body,'/RP17/1.18.0/STEAM/')[0],404)
            finally:
                server.shutdown();thread.join();server.server_close()


if __name__=='__main__':unittest.main()
