import json,unittest
from pathlib import Path
from dr1server.leagues import LeagueFixture
from dr1server.league_standings import seed_opponents,standings
from dr1server.result_store import ResultStore
from dr2server.egonet import Int64,encode_stream,decode_stream
from tests.test_dr1_version_probe import capture_directory

class LeagueStandingsTests(unittest.TestCase):
 def test_cumulative_results_pagination_and_persistent_seeding(self):
  with capture_directory() as root:
   event=json.loads(Path('data/dr1/test-event.json').read_text());event['EventMeta'].update(EventId=991,EventType=1,ExpiryTime=1)
   second=dict(event['StageData']['Stages'][0]);second['StageId']=2
   event['StageData']['Stages'].append(second);event['StageData'].update(TotalStages=2,AvailableStages=2)
   (root/'event.json').write_text(json.dumps(event))
   config=root/'league.json';config.write_text(json.dumps({'version':1,'league_id':990,'name':'Test','owner':1,'members':[1],'event_file':'event.json'}))
   league=LeagueFixture(config);store=ResultStore(root/'leaderboard.json');seed_opponents(league,store)
   payload={'GameId':10,'LeagueId':Int64(990),'TopRank':0,'NumResults':50,'PreviousSeason':False}
   def submit(stage):return store.submit({'EventId':991,'StageId':stage,'TimeMS':Int64(200000),'VehicleId':490,'NationalityId':2,'UsingWheel':False,'UsingAssists':False},'Local Racer')
   self.assertTrue(submit(1));self.assertEqual(standings(league,store,payload)[1]['TotalEntries'],5)
   self.assertTrue(submit(2));status,response=standings(league,store,payload);self.assertEqual(status,200)
   self.assertEqual(response['TotalEntries'],6)
   local=response['Entries'][2];self.assertEqual(local['Presence']['Name'],'Local Racer');self.assertEqual(local['Rank'],3);self.assertEqual(local['TotalPoints'],15)
   before=store.path.read_bytes();seed_opponents(league,store);self.assertEqual(store.path.read_bytes(),before)
   store=ResultStore(store.path);self.assertEqual(standings(league,store,payload)[1]['TotalEntries'],6)
   page=standings(league,store,{**payload,'TopRank':3,'NumResults':1})[1];self.assertEqual(len(page['Entries']),1);self.assertEqual(page['Entries'][0]['Rank'],3)
   self.assertEqual(standings(league,store,{**payload,'PreviousSeason':True})[1]['TotalEntries'],0)
   self.assertEqual(standings(league,store,{**payload,'LeagueId':Int64(999)})[0],404)
   self.assertEqual(standings(league,store,{**payload,'NumResults':1000})[0],400)
   wire=encode_stream(response)
   for field in (b'Ranksi32',b'BonusPointssi32',b'PenaltyPointssi32',b'TotalPointssi32',b'TotalEntriessi32'):self.assertIn(field,wire)
   self.assertEqual(len(decode_stream(wire)['Entries']),6)
 def test_two_event_schedule_and_points(self):
  from unittest.mock import patch
  with capture_directory() as root:
   template=json.loads(Path('data/dr1/test-event.json').read_text())
   for eid,end in ((992,100),(993,200)):
    event=json.loads(json.dumps(template));event['EventMeta'].update(EventId=eid,ExpiryTime=end)
    (root/f'event-{eid}.json').write_text(json.dumps(event))
   config=root/'league.json';config.write_text(json.dumps({'version':1,'league_id':992,'name':'Two events','owner':1,'members':[1],'created_at':0,'season':{'starts_at':0,'ends_at':200},'event_files':['event-992.json','event-993.json']}))
   league=LeagueFixture(config);store=ResultStore(root/'leaderboard.json');seed_opponents(league,store)
   self.assertEqual(league.response(99)['Fixtures'][0]['Event']['EventMeta']['EventId'],992)
   self.assertEqual(league.response(100)['Fixtures'][0]['Event']['EventMeta']['EventId'],993)
   self.assertTrue(league.response(100)['Fixtures'][0]['HasSeason'])
   self.assertFalse(league.response(200)['Fixtures'][0]['HasEvent'])
   status,season=league.season_response({'GameId':10,'LeagueId':Int64(992),'EventId':Int64(993)})
   self.assertEqual(status,200);self.assertEqual(season['Season']['EndDate'].value,200)
   payload={'GameId':10,'LeagueId':Int64(992),'TopRank':0,'NumResults':50,'PreviousSeason':False}
   def submit(eid,ms):store.submit({'EventId':eid,'StageId':1,'TimeMS':Int64(ms),'VehicleId':490,'NationalityId':2,'UsingWheel':False,'UsingAssists':False},'Local Racer')
   submit(992,200000)
   with patch('dr1server.league_standings.time.time',return_value=90):
    rows=standings(league,store,payload)[1]['Entries'];self.assertEqual(next(r['TotalPoints'] for r in rows if r['Presence']['Name']=='Local Racer'),15)
   with patch('dr1server.league_standings.time.time',return_value=150):
    rows=standings(league,store,payload)[1]['Entries'];self.assertEqual(max(r['TotalPoints'] for r in rows),25);self.assertEqual(next(r['Rank'] for r in rows if r['Presence']['Name']=='Local Racer'),3)
   with patch('dr1server.league_standings.time.time',return_value=201):
    rows=standings(league,store,payload)[1]['Entries'];self.assertEqual(max(r['TotalPoints'] for r in rows),50)
   submit(993,150000)
   with patch('dr1server.league_standings.time.time',return_value=201):
    rows=standings(league,store,payload)[1]['Entries'];local=next(r for r in rows if r['Presence']['Name']=='Local Racer');self.assertEqual(local['TotalPoints'],40);self.assertEqual(local['Rank'],2)
   self.assertEqual(len(league.events),2)
