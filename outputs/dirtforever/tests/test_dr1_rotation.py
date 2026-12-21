import copy,json,tempfile,unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from dr1server.rotation import Rotation
from tests.test_dr1_version_probe import capture_directory

class RotationTests(unittest.TestCase):
    def test_boundaries_restart_gaps_and_history(self):
        fixture=json.loads((Path(__file__).resolve().parents[1]/'data/dr1/test-event.json').read_text(encoding='utf-8'))
        with capture_directory() as directory:
            root=Path(directory).resolve();windows=[]
            for eid,slot,start,end in [(501,0,10,20),(502,0,20,30),(503,4,10,40)]:
                event=copy.deepcopy(fixture);event['EventMeta'].update(EventId=eid,EventType=slot,ExpiryTime=end)
                p=root/f'{eid}.json';p.write_text(json.dumps(event),encoding='utf-8')
                windows.append({'start':start,'event_file':str(p)})
            p=root/'rotation.json';p.write_text(json.dumps({'version':1,'windows':windows}))
            r=Rotation(p)
            ids=lambda r,t:sorted(e['EventMeta']['EventId'] for e in r.active(t))
            self.assertEqual(ids(r,19),[501,503]);self.assertEqual(ids(r,20),[502,503])
            self.assertEqual(ids(Rotation(p),20),[502,503])
            self.assertEqual(ids(r,30),[503]);self.assertEqual(ids(r,50),[])
            self.assertEqual(len(r.events),3)
            with ThreadPoolExecutor(8) as pool: self.assertTrue(all(v==[502,503] for v in pool.map(lambda _:ids(r,20),range(100))))
            windows[1]['start']=19;p.write_text(json.dumps({'version':1,'windows':windows}))
            with self.assertRaises(ValueError):Rotation(p)


    def test_queue_only_result_history(self):
        import http.client,threading
        from dr1server.server import create_probe,DR1_PATH
        from dr2server.egonet import encode_stream,decode_stream
        with capture_directory() as directory:
            root=directory.resolve();fixture=json.loads(Path('data/dr1/test-event.json').read_text());windows=[]
            for eid,start,end in [(586,1,2),(592,2,2000000000)]:
                event=copy.deepcopy(fixture);event['EventMeta'].update(EventId=eid,ExpiryTime=end)
                file=root/f'{eid}.json';file.write_text(json.dumps(event));windows.append({'start':start,'event_file':str(file)})
            path=root/'rotation.json';path.write_text(json.dumps({'version':1,'windows':windows}))
            server=create_probe('127.0.0.1',0,root,rotation_file=path)
            self.assertEqual(server.app.events,[])
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                for ids,status in [([586],200),([586,592],200),([999999],400)]:
                    conn=http.client.HTTPConnection(*server.server_address,timeout=5)
                    conn.request('POST',DR1_PATH,encode_stream({'GameId':10,'EventIds':ids}),{'Content-Type':'application/egonet-stream','X-EgoNet-Function':'AsyncChallenge.GetResults'})
                    result=conn.getresponse();body=result.read();self.assertEqual(result.status,status)
                    if status==200:self.assertEqual(decode_stream(body),{'Results':{'Results':[]}})
                    conn.close()
            finally:server.shutdown();thread.join();server.server_close()
