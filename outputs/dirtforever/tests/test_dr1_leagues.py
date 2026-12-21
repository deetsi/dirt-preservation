import json,threading,http.client,unittest
from pathlib import Path
from dr1server.server import create_probe,DR1_PATH
from dr2server.egonet import encode_stream,decode_stream,Int64
from tests.test_dr1_version_probe import capture_directory
class Leagues(unittest.TestCase):
 def test_opt_in_fixture_and_expiry(self):
  from dr1server.leagues import LeagueFixture
  with capture_directory() as root:
   event=json.loads(Path('data/dr1/test-event.json').read_text());event['EventMeta']['ExpiryTime']=2000000000
   p=root/'event.json';p.write_text(json.dumps(event))
   config=root/'league.json';config.write_text(json.dumps({'version':1,'league_id':100,'name':'Test League','owner':1,'members':[1],'event_file':'event.json'}))
   fixture=LeagueFixture(config)
   expired=fixture.response(2000000000)['Fixtures']
   self.assertEqual(len(expired),1)
   self.assertFalse(expired[0]['HasEvent']);self.assertFalse(expired[0]['HasSeason'])
   self.assertEqual(expired[0]['League']['LeagueId'].value,100)
   self.assertTrue(fixture.response(1999999999)['Fixtures'][0]['HasEvent'])
   wire=encode_stream(fixture.response(1));self.assertIn(b'LeagueIdsi64',wire);self.assertIn(b'SteamIdui64',wire)
   server=create_probe('127.0.0.1',0,root,event_file=p,league_file=config)
   t=threading.Thread(target=server.serve_forever);t.start()
   try:
    c=http.client.HTTPConnection(*server.server_address)
    c.request('POST',DR1_PATH,encode_stream({'GameId':10}),{'Content-Type':'application/egonet-stream','X-EgoNet-Function':'Leagues.GetLeagueFixtures'})
    response=c.getresponse();body=response.read();self.assertEqual(response.status,200)
    fixture=decode_stream(body)['Fixtures'][0];self.assertEqual(fixture['League']['Name'],'Test League');self.assertTrue(fixture['HasSeason']);self.assertEqual(fixture['SeasonCreator']['EgonetId'].value,1);c.close()
   finally:server.shutdown();t.join();server.server_close()

class PortalTests(unittest.TestCase):
 def test_actions_persist_and_native_creator_fields(self):
  from dr1server.leagues import LeagueFixture
  from dr1server.league_portal import Portal
  from types import SimpleNamespace
  from urllib.parse import urlencode
  with capture_directory() as root:
   event=json.loads(Path('data/dr1/test-event.json').read_text());event['EventMeta']['ExpiryTime']=2000000000
   (root/'event.json').write_text(json.dumps(event))
   config=root/'league.json';config.write_text(json.dumps({'version':2,'steam_id':76561198000000001,'leagues':[
    {'league_id':101,'name':'Own','owner':1,'members':[],'created':False,'published':False,'creator_name':'','event_file':'event.json'},
    {'league_id':102,'name':'[SIM] League','owner':2,'members':[2],'created':True,'published':True,'creator_name':'[SIM] Organizer','event_file':'event.json'}]}))
   fixture=LeagueFixture(config);self.assertEqual(fixture.response(1),{'Fixtures':[]})
   portal=Portal(SimpleNamespace(league=fixture,player_name='Test Driver'));portal.start()
   def call(action,token=None,origin=None):
    c=http.client.HTTPConnection(*portal.server.server_address,timeout=5)
    headers={'Content-Type':'application/x-www-form-urlencoded'}
    if origin:headers['Origin']=origin
    c.request('POST','/action',urlencode({'action':action,'name':'Test League','token':portal.token if token is None else token}),headers)
    r=c.getresponse();status=r.status;r.read();c.close();return status
   try:
    self.assertEqual(call('create',token='wrong'),403)
    self.assertEqual(call('create',origin='https://example.com'),403)
    self.assertEqual(call('season'),400)
    self.assertEqual(call('create'),303)
    self.assertEqual(fixture.response(1),{'Fixtures':[]})
    self.assertEqual(call('season'),303)
    self.assertEqual(call('join'),303)
    self.assertEqual(call('join'),400)
    rows=LeagueFixture(config).response(1)['Fixtures'];self.assertEqual(len(rows),2)
    self.assertEqual(rows[0]['SeasonCreator']['Name'],'Test Driver')
    self.assertEqual(rows[0]['SeasonCreator']['SteamId'].value,76561198000000001)
    self.assertEqual(rows[1]['SeasonCreator']['EgonetId'].value,2)
    self.assertEqual(len(LeagueFixture(config).snapshot()['actions']),3)
    expired=LeagueFixture(config).response(2000000000)['Fixtures']
    self.assertEqual(len(expired),2)
    self.assertTrue(all(not row['HasEvent'] and not row['HasSeason'] for row in expired))
    self.assertEqual([row['League']['LeagueId'].value for row in expired],[101,102])
   finally:portal.close()

 def test_website_rpc(self):
  from types import SimpleNamespace
  with capture_directory() as root:
   server=create_probe('127.0.0.1',0,root);server.app.portal=SimpleNamespace(url='http://127.0.0.1:12345/')
   t=threading.Thread(target=server.serve_forever);t.start()
   try:
    c=http.client.HTTPConnection(*server.server_address)
    c.request('POST',DR1_PATH,encode_stream({'WebPath':'/leagues'}),{'Content-Type':'application/egonet-stream','X-EgoNet-Function':'WebIntegration.GetAuthenticatedUrl'})
    response=c.getresponse();self.assertEqual(response.status,200)
    self.assertEqual(decode_stream(response.read()),{'Url':'http://127.0.0.1:12345/'});c.close()
   finally:server.shutdown();t.join();server.server_close()

class SeasonTests(unittest.TestCase):
 def test_completed_season_rpc_and_mismatched_ids(self):
  with capture_directory() as root:
   event=json.loads(Path('data/dr1/test-event.json').read_text());event['EventMeta']['EventId']=901;event['EventMeta']['ExpiryTime']=1000
   p=root/'event.json';p.write_text(json.dumps(event))
   config=root/'league.json';config.write_text(json.dumps({'version':1,'league_id':900,'name':'Finished League','owner':1,'members':[1],'event_file':'event.json','season':{'starts_at':520,'ends_at':1000}}))
   server=create_probe('127.0.0.1',0,root,event_file=p,league_file=config)
   t=threading.Thread(target=server.serve_forever);t.start()
   try:
    def call(payload):
     c=http.client.HTTPConnection(*server.server_address)
     c.request('POST',DR1_PATH,encode_stream(payload),{'Content-Type':'application/egonet-stream','X-EgoNet-Function':'Leagues.GetSeasonByEventId'})
     r=c.getresponse();status=r.status;data=r.read();c.close();return status,data
    status,data=call({'GameId':10,'LeagueId':Int64(900),'EventId':Int64(901)});self.assertEqual(status,200)
    self.assertIn(b'StartDatetutc',data);self.assertIn(b'EndDatetutc',data);self.assertIn(b'SeasonTypesi32',data)
    season=decode_stream(data)['Season'];self.assertEqual(season['SeasonType'],0);self.assertEqual(season['Creator']['EgonetId'].value,1)
    self.assertEqual(call({'GameId':10,'LeagueId':900,'EventId':902})[0],404)
    self.assertEqual(call({'GameId':10,'LeagueId':899,'EventId':901})[0],404)
    self.assertEqual(call({'GameId':11,'LeagueId':900,'EventId':901})[0],400)
    self.assertEqual(call({'GameId':10,'LeagueId':Int64(-1),'EventId':Int64(901)})[0],400)
    self.assertEqual(call({'GameId':10,'LeagueId':True,'EventId':Int64(901)})[0],400)
    self.assertEqual(call({'GameId':10,'LeagueId':900,'EventId':901,'Extra':0})[0],400)
   finally:server.shutdown();t.join();server.server_close()
