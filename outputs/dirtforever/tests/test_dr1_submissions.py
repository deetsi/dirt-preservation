import copy, http.client, threading, unittest
from pathlib import Path
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import Int64, encode_stream, decode_stream
from tests.test_dr1_version_probe import capture_directory

class SubmissionTests(unittest.TestCase):
 def test_uploads_and_retries(self):
  with capture_directory() as root:
   server=create_probe('127.0.0.1',0,root,event_file=Path('data/dr1/test-event.json'),enable_delta=True)
   worker=threading.Thread(target=server.serve_forever);worker.start()
   original=copy.deepcopy(server.app.event_raw)
   try:
    c=http.client.HTTPConnection(*server.server_address)
    def request(method,payload,status,expected=None):
     c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':method,'Content-Type':'application/egonet-stream'})
     r=c.getresponse();body=r.read();self.assertEqual(r.status,status)
     if status==200:
      self.assertEqual(r.getheader('X-EgoNet-Result'),'0')
      self.assertEqual(decode_stream(body),expected)
    result={'TimeMS':Int64(225174),'GameId':10,'StageId':1,'EventId':5,'VehicleId':490,'UsingWheel':False,'NationalityId':2,'UsingAssists':False}
    for _ in range(2):request('AsyncChallenge.SubmitResult',result,200,{'EventValid':True})
    request('AsyncChallenge.SubmitResult',{**result,'EventId':server.app.event_raw['EventMeta']['EventId']},200,{'EventValid':True})
    for field,value in [('EventId',99),('StageId',2),('GameId',True),('TimeMS',Int64(-1)),('UsingWheel',0)]:
     request('AsyncChallenge.SubmitResult',{**result,field:value},400)
    data={'OverallTime':Int64(225174),**{f'Split{i+1}':Int64(v) for i,v in enumerate([55041,64468,46029,59638]+[0]*6)}}
    delta={**{'TrackId':441,'VehicleClassId':77,'WeatherId':1,'LightingId':1},'Data':data}
    request('PrototypeDeltaTiming.SubmitTimingData',delta,200,{})
    request('PrototypeDeltaTiming.SubmitTimingData',{**delta,'TrackId':132},501)
    request('PrototypeDeltaTiming.SubmitTimingData',{**delta,'Data':{**data,'Split10':Int64(-1)}},400)
    request('Unknown.SubmitResult',result,501)
    request('AsyncChallenge.GetResults',{'GameId':10,'EventIds':[5]},200,{'Results':{'Results':[]}})
    for ids in [[10],[11],[10,11]]:
     request('AsyncChallenge.GetResults',{'GameId':10,'EventIds':ids},200,{'Results':{'Results':[]}})
    request('AsyncChallenge.GetResults',{'GameId':10,'EventIds':[999]},400)
    request('AsyncChallenge.SubmitResult',{**result,'EventId':10},200,{'EventValid':True})
    request('AsyncChallenge.SubmitResult',{**result,'EventId':10,'StageId':3},400)
    self.assertEqual(server.app.event_raw,original)
    c.close()
   finally:server.shutdown();worker.join();server.server_close()
