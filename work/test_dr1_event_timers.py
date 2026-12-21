import unittest
from datetime import datetime, timezone
from dr1.event_timers import expiry_for_slot, apply_timers

class Timers(unittest.TestCase):
    def test_fixed_durations(self):
        start=datetime(2026,9,17,20,30,tzinfo=timezone.utc)
        for slot in (0,3,4): self.assertEqual(expiry_for_slot(slot,start)-int(start.timestamp()),86400)
        for slot in (1,5): self.assertEqual(expiry_for_slot(slot,start)-int(start.timestamp()),604800)
    def test_calendar_month(self):
        for year,month,day,expected in [(2028,1,31,(2028,2,29)),(2026,1,31,(2026,2,28)),(2026,12,31,(2027,1,31))]:
            result=datetime.fromtimestamp(expiry_for_slot(2,datetime(year,month,day,tzinfo=timezone.utc)),timezone.utc)
            self.assertEqual((result.year,result.month,result.day),expected)
    def test_validation_and_application(self):
        with self.assertRaises(ValueError): expiry_for_slot(0,datetime(2026,1,1))
        with self.assertRaises(ValueError): expiry_for_slot(6,datetime.now(timezone.utc))
        e=[{'EventMeta':{'EventType':0,'EventId':42}}]
        start=datetime(2026,1,1,tzinfo=timezone.utc)
        apply_timers(e,start)
        self.assertEqual(e[0]['EventMeta']['EventId'],42)
        self.assertEqual(e[0]['EventMeta']['ExpiryTime'],int(start.timestamp())+86400)
