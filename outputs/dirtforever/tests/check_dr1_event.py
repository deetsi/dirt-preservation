import http.client,threading,struct
from pathlib import Path
from dr1server.server import create_probe,DR1_PATH
from dr1server.events import load_event,typed,SCHEMA
from dr2server.egonet import encode_stream,decode_stream
from tests.test_dr1_version_probe import capture_directory
p=Path('data/dr1/test-event.json');raw,wire=load_event(p)
with capture_directory() as root:
 s=create_probe('127.0.0.1',0,root,event_file=p);t=threading.Thread(target=s.serve_forever);t.start()
 try:
  c=http.client.HTTPConnection(*s.server_address);c.request('POST',DR1_PATH,encode_stream({'GameId':10}),{'X-EgoNet-Function':'AsyncChallenge.GetEvents','Content-Type':'application/egonet-stream'});r=c.getresponse();b=r.read();assert r.status==200
  for k,tag,val,fmt in [('GameModeId',b'si32',27,'i'),('CountryDBID',b'si32',2,'i'),('TimeOfDayId',b'si32',3,'i'),('EventCompType',b'si16',0,'h'),('TotalStages',b'ui32',1,'I'),('StageBest',b'si64',raw['StageData']['Stages'][0]['StageBest'],'q')]:assert k.encode()+tag+struct.pack('<'+fmt,val) in b,k
  assert len(decode_stream(b)['EventDescs'])==1
  c.request('POST',DR1_PATH,encode_stream({'GameId':10,'EventIDs':[raw['EventMeta']['EventId']]}),{'X-EgoNet-Function':'AsyncChallenge.GetEventData','Content-Type':'application/egonet-stream'})
  r=c.getresponse();assert r.status==200;assert r.read()==b'vdic\x01\0\0\0\x07Resultsvvtr\0\0\0\0'
  c.request('POST',DR1_PATH,encode_stream({'GameId':10,'EventIDs':[99]}),{'X-EgoNet-Function':'AsyncChallenge.GetEventData','Content-Type':'application/egonet-stream'})
  r=c.getresponse();assert r.status==400;r.read()
  for payload,status in [({'GameId':10,'EventIds':[1]},200),({'GameId':10,'EventIds':[2]},200),({'GameId':10,'EventIds':[3]},200),({'GameId':10,'EventIds':[4]},200),({'GameId':10,'EventIds':[5]},200),({'GameId':10,'EventIds':[raw['EventMeta']['EventId']]},200),({'GameId':10,'EventIds':[99]},400),({'GameId':10,'EventIDs':[1]},400),({'GameId':10,'EventIds':[True]},400)]:
   c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':'AsyncChallenge.GetResults','Content-Type':'application/egonet-stream'})
   r=c.getresponse();body=r.read();assert r.status==status
   if status==200:assert decode_stream(body)=={'Results':{'Results':[]}}
  c.close()
 finally:s.shutdown();t.join();s.server_close()
raw['StageData']['Stages'][0]['WeatherId']=None
try:typed(raw,SCHEMA);raise AssertionError('null accepted')
except ValueError:pass
print('HTTP single-event response, exact scalar wire types, nested decoding and invalid null rejection passed.')

