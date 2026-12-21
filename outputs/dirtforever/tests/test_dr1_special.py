import unittest
from pathlib import Path
from dr1server.events import load_event,catalogue
from dr1server.submissions import valid_event_stage

class SpecialTests(unittest.TestCase):
 def test_special_catalogue(self):
  events=[load_event(Path('data/dr1')/(name+'.json'))[0] for name in ['test-event','second-daily','weekly-test','monthly-test','special-test']]
  raw,wire=catalogue(events)
  self.assertEqual([e['EventMeta']['EventId'] for e in raw],[6,10,11,12,9])
  self.assertEqual(wire[3]['Restrictions']['VehicleIDs'],[{'ID':490}])
  self.assertEqual(raw[3]['StageData']['Stages'][0]['TrackModelId'],439)
  self.assertEqual(raw[2]['StageData']['TotalStages'],6)
  self.assertEqual(raw[0]['StageData']['Stages'][0]['StageBest'],202000)

  self.assertTrue(valid_event_stage(raw[3],12,1))
  self.assertFalse(valid_event_stage(raw[3],12,2))

