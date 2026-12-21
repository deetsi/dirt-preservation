import http.client,threading,unittest
from pathlib import Path
from unittest.mock import patch
from dr1server.server import create_probe,DR1_PATH
from dr1server.result_store import ResultStore
from dr2server.egonet import encode_stream,decode_stream,Int64,Int16,UInt64
from tests.test_dr1_version_probe import capture_directory

class StoredLeaderboardTests(unittest.TestCase):
 def test_upload_read_retry_restart_and_failed_write(self):
  with capture_directory() as root:
   store=root/'scores.json';ResultStore(store).seed_demo(6)
   server=create_probe('127.0.0.1',0,root,event_file=Path('data/dr1/test-event.json'),leaderboard_store=store)
   server.app.player_name='Local Test Driver';t=threading.Thread(target=server.serve_forever);t.start()
   try:
    c=http.client.HTTPConnection(*server.server_address)
    def rpc(method,payload,status=200):
     c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':method,'Content-Type':'application/egonet-stream'});r=c.getresponse();b=r.read();self.assertEqual(r.status,status);return decode_stream(b) if status==200 else None
    query=dict(GameId=10,EventId=6,StageId=1,TopRank=0,NumResults=50,Presence=[])
    before=rpc('AsyncChallenge.GetLeaderboard',query);self.assertEqual(before['GlobalLBCount'],5)
    row=before['GlobalLB'][0];self.assertIsInstance(row['PersonalBest'],Int64);self.assertEqual(row['Nationality'],2);self.assertEqual(row['Presence']['SteamId'],0)
    self.assertEqual(row['PersonalBest'].value,175000)
    result=dict(GameId=10,EventId=6,StageId=1,TimeMS=Int64(200000),VehicleId=490,NationalityId=2,UsingWheel=True,UsingAssists=False)
    with patch.object(server.app.results,'save',side_effect=OSError('disk failure')):
     rpc('AsyncChallenge.SubmitResult',result,500)
    self.assertEqual(len(server.app.results.rows),5)
    for _ in range(2):self.assertEqual(rpc('AsyncChallenge.SubmitResult',result),{'EventValid':True})
    rpc('AsyncChallenge.SubmitResult',{**result,'TimeMS':Int64(199000)},409)
    after=rpc('AsyncChallenge.GetLeaderboard',query);self.assertEqual(after['GlobalLBCount'],6)
    player=after['GlobalLB'][2];self.assertEqual(player['Presence']['Name'],'Local Test Driver');self.assertEqual(player['Rank'],3);self.assertEqual(player['TimeDiff'].value,25000)
    self.assertEqual(after['FriendLBCount'],1)
    self.assertEqual(rpc('AsyncChallenge.GetLeaderboard',{**query,'TopRank':3,'NumResults':1})['GlobalLB'][0]['Rank'],3)
    rpc('AsyncChallenge.GetLeaderboard',{**query,'StageId':2},400)
    restored=ResultStore(store);self.assertEqual(len(restored.rows),6);self.assertEqual(restored.leaderboard(query)['GlobalLBCount'],6)
    c.close()
   finally:server.shutdown();t.join();server.server_close()

class CumulativeTests(unittest.TestCase):
 def test_totals_require_all_stages_and_do_not_mutate_stored_times(self):
  with capture_directory() as root:
   store=ResultStore(root/'totals.json');store.seed_demo(125);store.seed_demo(125,2)
   query=dict(EventId=125,StageId=2,TopRank=0,NumResults=50)
   result=dict(EventId=125,StageId=2,TimeMS=Int64(190000),VehicleId=490,NationalityId=2,UsingWheel=True,UsingAssists=False)
   store.submit(result,'Local')
   self.assertEqual(store.leaderboard(query,True)['GlobalLBCount'],5)
   store.submit({**result,'StageId':1,'TimeMS':Int64(210000)},'Local')
   rows=store.leaderboard(query,True)['GlobalLB']
   self.assertEqual(rows[0]['PersonalBest'].value,375000)
   local=next(r for r in rows if r['Presence']['Name']=='Local')
   self.assertEqual(local['PersonalBest'].value,400000);self.assertEqual(local['Rank'],2)
   self.assertEqual(store.rows['125:2:local']['time_ms'],190000)
   self.assertTrue(store.submit(result,'Local'))
   self.assertEqual(ResultStore(root/'totals.json').leaderboard(query,True)['GlobalLBCount'],6)
