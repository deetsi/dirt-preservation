import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("stage_transfer", ROOT / "tools/preparation/Prepare_DR1StageTransferTests.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class StageTransferPreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server = ROOT / "outputs/dirtforever"
        cls.daily = json.loads((server / "data/dr1/test-event.json").read_text(encoding="utf-8"))
        cls.weekly = json.loads((server / "data/dr1/service-test.json").read_text(encoding="utf-8"))

    def test_dailies_have_exact_targets_and_subaru(self):
        for event_id, slot, spec in ((586, 0, MODULE.TESTS[0]), (587, 4, MODULE.TESTS[1])):
            event = MODULE.daily_event(self.daily, event_id, slot, spec)
            self.assertEqual(event["Restrictions"]["VehicleIDs"], [490])
            self.assertEqual(event["Delta"]["OverallTimeMs"], spec["target"])
            self.assertEqual(sum(event["Delta"]["SplitTimesMs"]), spec["target"])

    def test_weekly_contains_two_holdouts_in_order(self):
        event = MODULE.weekly_event(self.weekly, 588, MODULE.TESTS[2:])
        self.assertEqual(event["EventMeta"]["EventType"], 1)
        self.assertEqual(event["StageData"]["TotalStages"], 2)
        self.assertEqual([s["TrackModelId"] for s in event["StageData"]["Stages"]], [513, 511])
        self.assertEqual([s["StageBest"] for s in event["StageData"]["Stages"]], [263821, 530375])


if __name__ == "__main__":
    unittest.main()
