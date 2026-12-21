import http.client, threading, unittest
from pathlib import Path
from dr1server.server import create_probe, DR1_PATH
from dr2server.egonet import UInt64, encode_stream, decode_stream
from tests.test_dr1_version_probe import capture_directory

class LeaderboardTests(unittest.TestCase):
 def test_empty_response_and_validation(self):
  with capture_directory() as root:
   s=create_probe('127.0.0.1',0,root,event_file=Path('data/dr1/test-event.json'))
   t=threading.Thread(target=s.serve_forever);t.start()
   try:
    c=http.client.HTTPConnection(*s.server_address)
    p={'GameId':10,'StageId':1,'EventId':s.app.event_raw['EventMeta']['EventId'],'TopRank':0,'Presence':[{'SteamId':UInt64(1),'Name':'Test'}],'NumResults':50}
    cases=[(p,200),({**p,'Presence':[]},200),({**p,'TopRank':50},200),({**p,'EventId':99},400),({**p,'GameId':True},400),({**p,'NumResults':0},400),({**p,'Presence':[{}]},400)]
    for payload,status in cases:
     c.request('POST',DR1_PATH,encode_stream(payload),{'X-EgoNet-Function':'AsyncChallenge.GetLeaderboard','Content-Type':'application/egonet-stream'})
     r=c.getresponse();body=r.read();self.assertEqual(r.status,status)
     if status==200:
      self.assertEqual(r.getheader('X-EgoNet-Result'),'0')
      self.assertEqual(decode_stream(body),{'FriendsLB':[],'GlobalLB':[],'FriendLBCount':0,'GlobalLBCount':0})
      self.assertIn(b'FriendLBCountsi32'+bytes(4),body)
      self.assertIn(b'GlobalLBCountsi32'+bytes(4),body)
      self.assertEqual(body.count(b'vvtr'),2)
    c.close()
   finally:s.shutdown();t.join();s.server_close()
