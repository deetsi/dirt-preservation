import json,unittest
from dr1server.rewards import RewardProbe,wire_result
from dr1server.result_store import ResultStore
from dr2server.egonet import encode_stream,decode_stream
from tests.test_dr1_version_probe import capture_directory
class Rewards(unittest.TestCase):
 def test_expiry_completion_and_persistent_once_only(self):
  with capture_directory() as root:
   row=dict(EventId=131,OverallTime=198492,Percent=50.0,TargetPercent=0.0,TierResult={'ActCredReward':1000,'TierID':1},T1T2BarrierTime=195000,T2T3BarrierTime=240000,EventTargetTime=0)
   p=root/'probe.json';p.write_text(json.dumps({'results':[row]}))
   store=ResultStore(root/'scores.json');events={131:{'EventMeta':{'ExpiryTime':100},'StageData':{'TotalStages':1}}}
   probe=RewardProbe(p,events,store)
   self.assertEqual(probe.offer([131],101),[])
   store.submit(dict(EventId=131,StageId=1,TimeMS=198492,VehicleId=490,NationalityId=2,UsingWheel=True,UsingAssists=False),'Local')
   self.assertEqual(probe.offer([131],99),[])
   self.assertEqual(probe.offer([999],101),[])
   result=probe.offer([131],101);self.assertEqual(len(result),1)
   decoded=decode_stream(encode_stream({'Results':{'Results':result}}));self.assertEqual(decoded['Results']['Results'][0]['OverallTime'].value,198492)
   self.assertEqual(RewardProbe(p,events,store).offer([131],102),[])
   with self.assertRaises(ValueError):wire_result({**row,'Percent':float('nan')})

class CalculatedRewards(unittest.TestCase):
 def test_rank_ranges_ties_and_incomplete(self):
  from dr1server.rewards import calculate_result
  event={'EventMeta':{'EventId':7},'StageData':{'TotalStages':1},'Rewards':{'TierRewards':[{'TierID':0,'MinCredits':8000,'MaxCredits':12000},{'TierID':1,'MinCredits':4000,'MaxCredits':8000},{'TierID':2,'MinCredits':1000,'MaxCredits':4000}]}}
  rows={f'7:1:p{i}':dict(event=7,stage=1,player=f'p{i}',time_ms=t) for i,t in enumerate([175000,195000,215000,240000,280000])}
  for time,tier,pay in [(170000,0,12000),(190000,0,8000),(200000,1,8000),(230000,1,4000),(250000,2,4000),(300000,2,1000),(195000,0,8000)]:
   rows['7:1:local']=dict(event=7,stage=1,player='local',time_ms=time)
   result=calculate_result(event,rows)
   self.assertEqual(result['TierResult'],{'ActCredReward':pay,'TierID':tier})
  event['StageData']['TotalStages']=2
  self.assertIsNone(calculate_result(event,rows))
 def test_populated_wire_schema(self):
  from dr1server.events import load_event
  from pathlib import Path
  with capture_directory() as root:
   base=Path(__file__).resolve().parents[1]/'data/dr1'
   event=json.loads((base/'test-event.json').read_text())
   event['Rewards']['TierRewards']=json.loads((base/'reward-policy.json').read_text())['tiers']
   p=root/'event.json';p.write_text(json.dumps(event))
   raw,wire=load_event(p)
   self.assertEqual(decode_stream(encode_stream(wire))['Rewards']['TierRewards'][0]['MaxCredits'],12000)
   event['Rewards']['TierRewards'][0]['MinCredits']=1;p.write_text(json.dumps(event))
   with self.assertRaises(ValueError):load_event(p)

class TestExpiryOverride(unittest.TestCase):
 def test_shortened_expiry_preserves_definition_and_once_only(self):
  with capture_directory() as root:
   event={'EventMeta':{'ExpiryTime':1000},'StageData':{'TotalStages':1}}
   row=dict(EventId=383,OverallTime=205541,Percent=50.0,TargetPercent=0.0,TierResult={'ActCredReward':11000,'TierID':1},T1T2BarrierTime=195000,T2T3BarrierTime=215000,EventTargetTime=0)
   p=root/'probe.json';p.write_text(json.dumps({'results':[row],'test_expiry_overrides':{'383':100}}))
   store=ResultStore(root/'scores.json')
   store.submit(dict(EventId=383,StageId=1,TimeMS=205541,VehicleId=490,NationalityId=2,UsingWheel=False,UsingAssists=False),'Local')
   probe=RewardProbe(p,{383:event},store)
   self.assertEqual(event['EventMeta']['ExpiryTime'],1000)
   self.assertEqual(probe.offer([383],99),[])
   self.assertEqual(probe.offer([383],100)[0]['TierResult']['ActCredReward'],11000)
   self.assertEqual(RewardProbe(p,{383:event},store).offer([383],101),[])

class ExpiredCatalogueRegression(unittest.TestCase):
 def test_empty_slot_followup_and_original_reward_id(self):
  import http.client,threading
  from pathlib import Path
  from dr1server.server import create_probe,DR1_PATH
  with capture_directory() as root:
   event=json.loads(Path('data/dr1/test-event.json').read_text())
   eid=event['EventMeta']['EventId']
   row=dict(EventId=eid,OverallTime=205541,Percent=50.0,TargetPercent=0.0,TierResult={'ActCredReward':11000,'TierID':1},T1T2BarrierTime=195000,T2T3BarrierTime=215000,EventTargetTime=0)
   probe=root/'probe.json';probe.write_text(json.dumps({'results':[row],'test_expiry_overrides':{str(eid):1}}))
   scores=root/'scores.json';store=ResultStore(scores)
   store.submit(dict(EventId=eid,StageId=1,TimeMS=205541,VehicleId=490,NationalityId=2,UsingWheel=False,UsingAssists=False),'Local')
   server=create_probe('127.0.0.1',0,root,event_file=Path('data/dr1/test-event.json'),leaderboard_store=scores,reward_probe=probe)
   thread=threading.Thread(target=server.serve_forever);thread.start()
   try:
    def rpc(method,payload,status=200):
     c=http.client.HTTPConnection(*server.server_address)
     try:
      c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':method,'Content-Type':'application/egonet-stream'});r=c.getresponse();b=r.read();self.assertEqual(r.status,status)
      return decode_stream(b) if status==200 else None
     finally:c.close()
    catalogue=rpc('AsyncChallenge.GetEvents',{'GameId':10})
    ids=[e['EventMeta']['EventId'] for e in catalogue['EventDescs']]
    self.assertNotIn(eid,ids)
    self.assertEqual(rpc('AsyncChallenge.GetEventData',{'GameId':10,'EventIDs':ids or [0]}),{'Results':[]})
    rpc('AsyncChallenge.GetEventData',{'GameId':10,'EventIDs':[2147483000]},400)
    result=rpc('AsyncChallenge.GetResults',{'GameId':10,'EventIds':[eid]})
    self.assertEqual(result['Results']['Results'][0]['TierResult']['ActCredReward'],11000)
    self.assertEqual(rpc('AsyncChallenge.GetResults',{'GameId':10,'EventIds':[eid]})['Results']['Results'],[])
   finally:server.shutdown();thread.join();server.server_close()

class WagerNativeReturn(unittest.TestCase):
 def test_no_extra_server_credits_for_wager_tiers(self):
  from dr1server.rewards import calculate_result
  event={'EventMeta':{'EventId':7,'EventCompType':2},'StageData':{'TotalStages':1},'Rewards':{'TierRewards':[{'TierID':i,'MinCredits':0,'MaxCredits':20000} for i in range(3)]}}
  rows={f'7:1:p{i}':dict(event=7,stage=1,player=f'p{i}',time_ms=t) for i,t in enumerate([175000,195000,215000,240000,280000])}
  for time,tier in [(170000,0),(205541,1),(300000,2)]:
   rows['7:1:local']=dict(event=7,stage=1,player='local',time_ms=time)
   result=calculate_result(event,rows)
   self.assertEqual(result['TierResult'],{'ActCredReward':0,'TierID':tier})

class AutomaticWagerRewards(unittest.TestCase):
 def test_replenished_wager_is_discovered_without_rearming_old_rewards(self):
  with capture_directory() as root:
   config=root/'probe.json';config.write_text('{"calculated_events": []}')
   store=ResultStore(root/'scores.json');events={}
   probe=RewardProbe(config,events,store)
   event={'EventMeta':{'EventId':7,'EventCompType':2,'ExpiryTime':100},'StageData':{'TotalStages':1},'generation':{'settlementPolicy':'native-wager-v1'},'Rewards':{'TierRewards':[{'TierID':i,'MinCredits':0,'MaxCredits':20000} for i in range(3)]}}
   events[7]=event
   store.seed_demo(7)
   store.submit(dict(EventId=7,StageId=1,TimeMS=205541,VehicleId=490,NationalityId=2,UsingWheel=False,UsingAssists=False),'Local')
   self.assertEqual(probe.offer([7],99),[])
   self.assertEqual(probe.offer([7],100)[0]['TierResult'],{'ActCredReward':0,'TierID':1})
   self.assertEqual(RewardProbe(config,events,store).offer([7],101),[])
