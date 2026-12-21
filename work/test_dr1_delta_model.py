import json
import unittest
from pathlib import Path

from dr1.delta_model import (
    DeltaModel,
    HILLCLIMB_CLASS_IDS,
    RALLY_CLASS_IDS,
    WRDeltaModel,
    class_profiles,
    load_wr_delta_model,
    parse_ego_binxml,
)


class DeltaModelTests(unittest.TestCase):
    def test_text_xml_fallback(self):
        path = Path('work/test-fixtures/plain.xml')
        self.assertEqual(parse_ego_binxml(path).find('item').get('value'), '7')

    def test_anchor_and_monotonic_controls(self):
        config = json.loads(Path('outputs/delta-model/model-config.json').read_text())
        stages = {
            441: {'asset_distance_m': 4900, 'turn_deg_per_km': 100,
                  'straight_fraction': .4, 'elevation_gain_m': 100,
                  'surface': 'gravel', 'checkpoint_fractions': [.25, .5, .75]},
            999: {'asset_distance_m': 9800, 'turn_deg_per_km': 100,
                  'straight_fraction': .4, 'elevation_gain_m': 200,
                  'surface': 'gravel', 'checkpoint_fractions': [.2, .6]},
        }
        classes = {
            77: {'median_bhp_per_kg': .244, 'drive_type_id': 3},
            69: {'median_bhp_per_kg': .165, 'drive_type_id': 2},
        }
        model = DeltaModel(config, stages, classes)
        self.assertEqual(model.estimate(441, 77).overall_ms, 202000)
        self.assertEqual(model.estimate(441, 77).section_times_ms,
                         (49376, 57833, 41291, 53500))
        self.assertEqual(model.estimate(441, 77).protocol_split_times()[4:], [0] * 6)
        self.assertEqual(model.estimate(999, 77).overall_ms, 404000)
        self.assertEqual(sum(model.estimate(999, 77).section_times_ms), 404000)
        self.assertGreater(model.estimate(441, 69).overall_ms, 202000)
        self.assertLess(model.estimate(441, 77, challenge='demanding').overall_ms, 202000)
        self.assertGreater(model.estimate(441, 77, condition='wet').overall_ms, 202000)

    def test_class_profiles_use_power_to_weight_and_drive(self):
        catalogue = {
            'vehicle_class': [{'id': i, 'type_string_id': str(i)} for i in range(69, 87)],
            'vehicle': [
                {'vehicle_class_id': 69, 'bhp': 100, 'weight_in_kg': 500,
                 'vehicle_drive_type_id': 2},
                {'vehicle_class_id': 69, 'bhp': 200, 'weight_in_kg': 1000,
                 'vehicle_drive_type_id': 2},
            ],
        }
        # Supply empty classes because the production catalogue has every rally class.
        for class_id in (70, 71, 72, 73, 74, 76, 77, 85, 86):
            catalogue['vehicle'].append({'vehicle_class_id': class_id, 'bhp': 100,
                                         'weight_in_kg': 1000, 'vehicle_drive_type_id': 3})
        profiles = class_profiles(catalogue)
        self.assertEqual(profiles[69]['median_bhp_per_kg'], .2)
        self.assertEqual(profiles[69]['drive_type_id'], 2)

    def test_regional_residual_exempts_anchor(self):
        config = json.loads(Path('outputs/delta-model/model-config.json').read_text())
        config['regional_residual_time_factor'] = {'3': .9}
        stages = {
            441: {'asset_distance_m': 4900, 'turn_deg_per_km': 100,
                  'straight_fraction': .4, 'elevation_gain_m': 100, 'region': 3,
                  'surface': 'gravel', 'checkpoint_fractions': [.25, .5, .75]},
            999: {'asset_distance_m': 9800, 'turn_deg_per_km': 100,
                  'straight_fraction': .4, 'elevation_gain_m': 200, 'region': 3,
                  'surface': 'gravel', 'checkpoint_fractions': [.2, .6]},
        }
        classes = {77: {'median_bhp_per_kg': .244, 'drive_type_id': 3}}
        model = DeltaModel(config, stages, classes)
        self.assertEqual(model.estimate(441, 77).overall_ms, 202000)
        self.assertEqual(model.estimate(999, 77).overall_ms, 363600)

    def test_wr_delta_model_covers_all_84_stages_and_conditions(self):
        model = load_wr_delta_model(
            Path('outputs/delta-model/model-input.json'),
            Path('outputs/delta-model/model-config.json'),
        )
        self.assertEqual(model.stage_count, 84)
        self.assertEqual(model.wr_offset_percent, 3.0)
        rally_stages = [
            sid for sid, st in model.stages.items() if st.get('discipline') == 'rally'
        ]
        hillclimb_stages = [
            sid for sid, st in model.stages.items() if st.get('discipline') == 'hillclimb'
        ]
        self.assertEqual(len(rally_stages), 72)
        self.assertEqual(len(hillclimb_stages), 12)
        # All 72 Rally stages x 10 Rally classes and 12 Pikes Peak stages x 2 Hillclimb classes
        for sid in rally_stages:
            for cid in RALLY_CLASS_IDS:
                self.assertTrue(model.supports(sid, cid))
                est = model.estimate(sid, cid, weather_id=0, lighting_id=0)
                splits = est.protocol_split_times()
                self.assertEqual(len(splits), 10)
                self.assertEqual(sum(splits), est.overall_ms)
                self.assertGreater(est.overall_ms, 60000)
        for sid in hillclimb_stages:
            for cid in HILLCLIMB_CLASS_IDS:
                self.assertTrue(model.supports(sid, cid))
                est = model.estimate(sid, cid, weather_id=0, lighting_id=0)
                splits = est.protocol_split_times()
                self.assertEqual(len(splits), 10)
                self.assertEqual(sum(splits), est.overall_ms)
                self.assertGreater(est.overall_ms, 60000)
        # Pikes Peak Modern (91) faster than Hillclimb (83) and matches +3% WR anchor
        pp_mod = model.estimate(474, 91, weather_id=0, lighting_id=0)
        pp_hc = model.estimate(474, 83, weather_id=0, lighting_id=0)
        self.assertEqual(pp_mod.overall_ms, round(441032 * 1.03))
        self.assertEqual(pp_hc.overall_ms, round(491213 * 1.03))
        self.assertLess(pp_mod.overall_ms, pp_hc.overall_ms)
        # Weather, night lighting, and WR offset scale monotonically
        dry_day = model.estimate(441, 77, weather_id=0, lighting_id=0)
        wet_day = model.estimate(441, 77, weather_id=5, lighting_id=0)
        dry_night = model.estimate(441, 77, weather_id=0, lighting_id=3)
        wr_zero = model.estimate(441, 77, weather_id=0, lighting_id=0, wr_offset_percent=0.0)
        wr_ten = model.estimate(441, 77, weather_id=0, lighting_id=0, wr_offset_percent=10.0)
        self.assertGreater(wet_day.overall_ms, dry_day.overall_ms)
        self.assertGreater(dry_night.overall_ms, dry_day.overall_ms)
        self.assertLess(wr_zero.overall_ms, dry_day.overall_ms)
        self.assertGreater(wr_ten.overall_ms, dry_day.overall_ms)
        # Unsupported cross-discipline / unknown tuples fail closed
        self.assertFalse(model.supports(441, 83))
        self.assertFalse(model.supports(474, 77))
        self.assertFalse(model.supports(502, 78))
        self.assertFalse(model.supports(99999, 77))


if __name__ == '__main__':
    unittest.main()
