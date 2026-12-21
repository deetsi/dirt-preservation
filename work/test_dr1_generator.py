import importlib.util,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'outputs/dirtforever'))
spec=importlib.util.spec_from_file_location('generator',ROOT/'Generate-DR1Events.py');gen=importlib.util.module_from_spec(spec);spec.loader.exec_module(gen)
from dr1server.events import load_event,catalogue
from dr1server.issued import remember
from dr1server.server import create_probe
from tests.test_dr1_version_probe import capture_directory
SOURCE=ROOT/'outputs/catalog-discovery/runtime'

@unittest.skipUnless((SOURCE/'selected-tables.json').exists(),'Run catalogue extraction first')
class GeneratorTests(unittest.TestCase):
 def test_balance_across_seeds(self):
  cars=list(gen.csv.DictReader((SOURCE/'cars.csv').read_text(encoding='utf-8-sig').splitlines()))
  car_classes={int(c['vehicle_id']):int(c['class_id']) for c in cars}
  specials=set()
  for seed in range(100):
   events,_=gen.build(seed,100,SOURCE)
   self.assertEqual({e['EventMeta']['EventType'] for e in events},set(range(6)))
   specials.add(events[-1]['generation']['specialType'])
   rally=events[:5];ids=[s['TrackModelId'] for e in rally for s in e['StageData']['Stages']]
   self.assertEqual(len(ids),len(set(ids)));self.assertTrue(15 <= len(ids) <= 32)
   classes=[(e['Restrictions']['VehicleClassIDs'] or [car_classes[e['Restrictions']['VehicleIDs'][0]]])[0] for e in rally]
   self.assertEqual(len(set(classes)),5)
   self.assertTrue(any(e['Restrictions']['VehicleIDs'] for e in rally));self.assertTrue(any(e['Restrictions']['VehicleClassIDs'] for e in rally))
   self.assertIn(events[-1]['EventMeta']['GameModeId'],[27,28,31])
   self.assertEqual(events[-1]['EventMeta']['EventType'],3)
   for e in rally:
    for s in e['StageData']['Stages']:
     self.assertIn(s['WeatherId'],[1,2]);self.assertIn(s['TimeOfDayId'],[2,3,4,5]);self.assertIn(s['GameOptions'],[0,3])
     self.assertEqual(s['HasServiceArea'],s['GameOptions']==3)
  self.assertEqual(specials,{'rally','hillclimb','owners','rallycross','wager'})
  self.assertEqual(gen.build(42,100,SOURCE),gen.build(42,100,SOURCE))
 def test_hardcore_and_service_policy(self):
  for seed in range(50):
   events,_=gen.build(seed,100,SOURCE,hardcore=True,experimental_weather=True)
   hard=[e for e in events[:5] if e['generation']['hardcore']]
   self.assertEqual(len(hard),1)
   self.assertIn('Hardcore',hard[0]['EventMeta']['Name'])
   self.assertTrue(all(s['GameOptions']==0 and not s['HasServiceArea'] for s in hard[0]['StageData']['Stages']))
   for e in events[:5]:
    slot=e['EventMeta']['EventType'];stages=e['StageData']['Stages']
    if slot in (1,5): self.assertTrue(2<=len(stages)<=6)
    if slot==2:self.assertTrue(9<=len(stages)<=18)
    interval=e['generation']['serviceInterval']
    for i,s in enumerate(stages):self.assertEqual(s['HasServiceArea'],bool(interval and i%interval==0))
   with capture_directory() as root:
    for e in events:
     p=root/f"{e['EventMeta']['EventId']}.json";p.write_text(json.dumps(e));load_event(p)
 def test_special_types_and_owned_cars(self):
  with capture_directory() as root:
   for kind,mode in [('rally',27),('hillclimb',31),('owners',27),('rallycross',28),('wager',27)]:
    events,_=gen.build(42,100,SOURCE,special_type=kind)
    e=events[-1];self.assertEqual(e['EventMeta']['GameModeId'],mode)
    p=root/'event.json';p.write_text(json.dumps(e));load_event(p)
   hill,_=gen.build(42,100,SOURCE,special_type='hillclimb')
   for slot in (0,4):
    hill[-1]['EventMeta']['EventType']=slot
    p=root/'hill-daily.json';p.write_text(json.dumps(hill[-1]));load_event(p)
   hill[-1]['EventMeta']['EventType']=1;p.write_text(json.dumps(hill[-1]))
   with self.assertRaises(ValueError):load_event(p)
   owned,_=gen.build(42,100,SOURCE,special_type='owners',owners_car='impreza')
   unowned,_=gen.build(42,106,SOURCE,special_type='owners',owners_car='c4')
   self.assertEqual(owned[-1]['Restrictions']['VehicleIDs'],[490])
   self.assertEqual(unowned[-1]['Restrictions']['VehicleIDs'],[487])
   self.assertEqual(owned[-1]['EventMeta']['GameOptions'],4)  # Ownership, without restart bits.
   self.assertEqual(unowned[-1]['EventMeta']['GameOptions'],4)
   wager,_=gen.build(42,100,SOURCE,special_type='wager')
   self.assertEqual(wager[-1]['EventMeta']['EventCompType'],2)
   self.assertEqual(wager[-1]['Restrictions']['VehicleIDs'],[490])
   self.assertEqual(wager[-1]['Rewards']['TierRewards'][0]['MinCredits'],10000)
   self.assertEqual(wager[-1]['Rewards']['TierRewards'][0]['MaxCredits'],20000)
   for kind in ['delta']:
    with self.assertRaises(ValueError):gen.build(42,100,SOURCE,special_type=kind)
 def test_serialization_and_rotation(self):
  with capture_directory() as root:
   sets=[]
   for first in [100,106]:
    events,_=gen.build(42,first,SOURCE);paths=[]
    for e in events:
     p=root/f"event-{e['EventMeta']['EventId']}.json";p.write_text(json.dumps(e));load_event(p);paths.append(p)
    sets.append(paths)
   old=create_probe('127.0.0.1',0,root,event_file=sets[0][0],extra_event_files=sets[0][1:]);old.server_close()
   new=create_probe('127.0.0.1',0,root,event_file=sets[1][0],extra_event_files=sets[1][1:])
   try:
    self.assertTrue(set(range(100,112))<=set(new.app.issued_events))
    self.assertEqual(set(new.app.events_by_id),set(range(106,112)))
    self.assertEqual(len(new.app.catalogue_wire),6)
    changed=json.loads(json.dumps(new.app.issued_events[100]));changed['StageData']['Stages'][0]['TrackModelId']=999
    with self.assertRaises(ValueError):remember(root/'issued-events.json',[changed])
   finally:new.server_close()
