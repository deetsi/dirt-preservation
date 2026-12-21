import copy,json,unittest
from pathlib import Path
from dr1server.replenish import ensure_horizon
from dr1server.rotation import Rotation
from tests.test_dr1_version_probe import capture_directory

class ReplenishTests(unittest.TestCase):
 def test_extension_noop_restart_gap_and_failure(self):
  template=json.loads((Path(__file__).resolve().parents[1]/'data/dr1/service-test.json').read_text())
  calls=[]
  def build(seed,first,source):
   calls.append(first);events=[]
   for slot in range(6):
    e=copy.deepcopy(template);e['EventMeta'].update(EventId=first+slot,EventType=slot,ExpiryTime=200)
    if slot in (0,3,4):
     e['StageData'].update(Stages=e['StageData']['Stages'][:1],TotalStages=1,AvailableStages=1)
    events.append(e)
   return events,[]
  expiry=lambda slot,start:int(start.timestamp())+100
  with capture_directory() as directory:
   root=directory.resolve();path=root/'rotation.json';registry=root/'issued.json';windows=[]
   events,_=build(0,100,root)
   for e in events:
    target=root/f"event-{e['EventMeta']['EventId']}.json";target.write_text(json.dumps(e));windows.append({'start':100,'event_file':str(target)})
   path.write_text(json.dumps({'version':1,'windows':windows,'replenish':{'reserve':2,'source':str(root)}}))
   before=Rotation(path).active(150)
   self.assertEqual(len(ensure_horizon(path,150,registry,build,expiry)),12)
   self.assertEqual(Rotation(path).active(150),before)
   self.assertEqual(ensure_horizon(path,150,registry,build,expiry),[])
   self.assertEqual(ensure_horizon(path,150,registry,build,expiry),[])
   # One elapsed window creates exactly one successor per slot.
   self.assertEqual(len(ensure_horizon(path,250,registry,build,expiry)),6)
   old=path.read_bytes()
   def fail(*args):raise OSError('generator unavailable')
   with self.assertRaises(OSError):ensure_horizon(path,10000,registry,fail,expiry)
   self.assertEqual(path.read_bytes(),old)
   # Bounded catch-up: current plus two future windows, not thousands of missed events.
   self.assertEqual(len(ensure_horizon(path,10000,registry,build,expiry)),18)
   self.assertEqual(len(Rotation(path).active(10000)),6)
   self.assertTrue(set(str(e['EventMeta']['EventId']) for e in before)<=set(json.loads(registry.read_text())))
