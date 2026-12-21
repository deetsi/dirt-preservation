import unittest
from pathlib import Path
from dr1server.events import load_event,catalogue
from dr1server.submissions import valid_event_stage

class ServiceTests(unittest.TestCase):
 def test_service_fixture(self):
  service,wire=load_event(Path('data/dr1/service-test.json'))
  weekly,_=load_event(Path('data/dr1/weekly-test.json'))
  self.assertEqual(service['EventMeta']['EventId'],13)
  self.assertEqual(service['EventMeta']['EventType'],1)
  self.assertEqual(service['Restrictions'],weekly['Restrictions'])
  self.assertEqual([s['TrackModelId'] for s in service['StageData']['Stages']],[441,439])
  self.assertEqual([s['GameOptions'].value for s in wire['StageData']['Stages']],[3,3])
  self.assertTrue(all(s['HasServiceArea'] for s in service['StageData']['Stages']))
  self.assertEqual([s['GameOptions'] for s in weekly['StageData']['Stages']],[0,0])
  self.assertTrue(valid_event_stage(service,13,2));self.assertFalse(valid_event_stage(service,13,3))
  daily,_=load_event(Path('data/dr1/test-event.json'))
  special,_=load_event(Path('data/dr1/special-test.json'))
  raw,_=catalogue([daily,service,special])
  self.assertEqual([e['EventMeta']['EventId'] for e in raw],[6,13,0,12])
