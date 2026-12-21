import importlib.util
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "prepare_delta_calibration", ROOT / "tools/preparation/Prepare_DR1DeltaCalibration.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class DeltaCalibrationPreparationTests(unittest.TestCase):
    def test_two_identical_controlled_dailies(self):
        template = json.loads(
            (ROOT / "outputs/dirtforever/data/dr1/test-event.json").read_text(encoding="utf-8")
        )
        first = MODULE.calibration_event(template, 127, 0, MODULE.ANCHOR_REPEAT[0])
        second = MODULE.calibration_event(template, 128, 4, MODULE.ANCHOR_REPEAT[1])
        self.assertEqual((first["EventMeta"]["EventType"], second["EventMeta"]["EventType"]), (0, 4))
        self.assertEqual(first["StageData"], second["StageData"])
        self.assertEqual(first["Restrictions"]["VehicleIDs"], [490])
        self.assertEqual(first["Restrictions"]["VehicleClassIDs"], [])
        self.assertEqual(first["Delta"], second["Delta"])
        self.assertEqual(first["Delta"]["OverallTimeMs"], 193920)

    def test_class_pair_isolates_vehicle_class(self):
        template = json.loads(
            (ROOT / "outputs/dirtforever/data/dr1/test-event.json").read_text(encoding="utf-8")
        )
        mini = MODULE.calibration_event(template, 129, 0, MODULE.CLASS_PAIR[0])
        lancia = MODULE.calibration_event(template, 130, 4, MODULE.CLASS_PAIR[1])
        self.assertEqual(mini["Restrictions"]["VehicleIDs"], [385])
        self.assertEqual(lancia["Restrictions"]["VehicleIDs"], [478])
        self.assertEqual(mini["Delta"]["Match"]["VehicleClassId"], 69)
        self.assertEqual(lancia["Delta"]["Match"]["VehicleClassId"], 73)
        self.assertEqual(sum(mini["Delta"]["SplitTimesMs"]), 240000)
        self.assertEqual(sum(lancia["Delta"]["SplitTimesMs"]), 182724)


if __name__ == "__main__":
    unittest.main()
