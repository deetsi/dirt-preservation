import copy,json,http.client,threading,unittest
from pathlib import Path
from dr1server.delta import load_delta,delta_response
from dr1server.server import create_probe,DR1_PATH
from dr2server.egonet import encode_stream,decode_stream
from tests.test_dr1_version_probe import capture_directory

class DeltaTests(unittest.TestCase):
 def test_http_and_validation(self):
  original=json.loads(Path('data/dr1/test-event.json').read_text())
  match={'TrackId':441,'VehicleClassId':77,'WeatherId':1,'LightingId':1}
  original['Delta']={'Match':match,'OverallTimeMs':300000,'SplitTimesMs':[30000]*10}
  with capture_directory() as root:
   p=Path(root)/'fixture.json';p.write_text(json.dumps(original))
   config=load_delta(p,True)
   self.assertIsNone(load_delta(p,False))
   self.assertEqual(delta_response(None,match)[0],501)
   self.assertEqual(delta_response(config,{**match,'TrackId':132})[0],501)
   self.assertEqual(delta_response(config,{**match,'WeatherId':True})[0],400)
   server=create_probe('127.0.0.1',0,root,event_file=p,enable_delta=True)
   self.assertEqual(server.app.event_raw['StageData']['Stages'][0]['TargetTime']['OverallTime'],300000)
   self.assertEqual(server.app.event_wire['StageData']['Stages'][0]['TargetTime']['OverallTime'].value,300000)
   worker=threading.Thread(target=server.serve_forever);worker.start()
   try:
    c=http.client.HTTPConnection(*server.server_address)
    for request,status in [(match,200),({**match,'VehicleClassId':69},501),({**match,'EventId':3},400)]:
     c.request('POST',DR1_PATH,encode_stream(request),{'X-EgoNet-Function':'PrototypeDeltaTiming.GetDeltaTime','Content-Type':'application/egonet-stream'})
     r=c.getresponse();body=r.read();self.assertEqual(r.status,status)
     if status==200:
      self.assertEqual({k:v.value for k,v in decode_stream(body)['Data'].items()},{'OverallTime':300000,**{f'Split{i}':30000 for i in range(1,11)}})
      self.assertEqual(body.count(b'si64'),11)
      self.assertIn(b'OverallTimesi64'+(300000).to_bytes(8,'little',signed=True),body)
    c.close()
   finally:server.shutdown();worker.join();server.server_close()
   for key,value in [('OverallTimeMs',True),('OverallTimeMs',-1),('OverallTimeMs',2**63),('SplitTimesMs',[0]*9),('SplitTimesMs',[None]*10)]:
    bad=copy.deepcopy(original);bad['Delta'][key]=value;p.write_text(json.dumps(bad))
    with self.assertRaises(ValueError):load_delta(p,True)
if __name__=='__main__':unittest.main()
