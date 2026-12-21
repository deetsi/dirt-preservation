import copy
import unittest
from pathlib import Path
from contextlib import contextmanager
from uuid import uuid4
from dr1server.catalog import load, validate, restriction, inventory, audit

@contextmanager
def test_tree():
    # Inherited ACLs: Windows sandbox can deny tempfile's private directory ACL.
    root = Path('runtime') / ('catalog-test-' + uuid4().hex)
    root.mkdir(parents=True)
    try:
        yield root
    finally:
        # Only empty fixture directories, never recursive deletion.
        for child in sorted(root.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            child.rmdir()
        root.rmdir()

class CatalogTests(unittest.TestCase):
    def test_observed_mapping_and_fail_closed_restrictions(self):
        catalog = load()
        self.assertEqual(catalog['stages'][0]['conditions'][0]['event_weather_id'], 2)
        self.assertEqual(catalog['stages'][0]['conditions'][0]['delta_weather_id'], 1)
        self.assertEqual(restriction(catalog,'vehicle_class','2000s'), {'VehicleIDs':[], 'VehicleClassIDs':[77]})
        self.assertEqual(restriction(catalog,'single_vehicle','subaru_impreza_2001'), {'VehicleIDs':[490], 'VehicleClassIDs':[]})
        catalog['vehicles'][0].update(restriction_status='unverified',restriction_id=None)
        catalog['classes'][0].update(restriction_status='unverified',restriction_id=None)
        for kind, key in [('single_vehicle','subaru_impreza_2001'), ('vehicle_class','2000s')]:
            with self.assertRaises(ValueError): restriction(catalog,kind,key)
        synthetic = copy.deepcopy(catalog)
        synthetic['classes'][0].update(restriction_id=123,restriction_status='verified')
        self.assertEqual(restriction(validate(synthetic),'vehicle_class','2000s'),
                         {'VehicleIDs':[], 'VehicleClassIDs':[123]})
        self.assertEqual(synthetic['classes'][0]['delta_class_id'],77)

    def test_invalid_and_duplicate_mappings(self):
        for mutate in [lambda c:c['stages'].append(copy.deepcopy(c['stages'][0])),
                       lambda c:c['stages'][0].update(track_model_id=True),
                       lambda c:c['stages'][0].update(asset_route='../outside'),
                       lambda c:c['vehicles'][0].update(class_key='missing'),
                       lambda c:c['classes'][0].update(restriction_status='verified',restriction_id=None)]:
            c=load();mutate(c)
            with self.assertRaises(ValueError): validate(c)

    def test_inventory_does_not_promote_unmapped_routes(self):
        with test_tree() as temp:
            root=Path(temp)
            for name in ['tracks/locations/uk/hafren_rally_01/route_4',
                         'tracks/locations/other/unknown/route_0','cars/models/example']:
                (root/name).mkdir(parents=True)
            report=audit(load(), inventory(root))
            self.assertEqual(report['installed_asset_route_count'],2)
            self.assertEqual(report['missing_verified_routes'],[])
            self.assertEqual(report['unmapped_asset_routes'],['other/unknown/route_0'])
            self.assertEqual(report['verified_stage_count'],1)
