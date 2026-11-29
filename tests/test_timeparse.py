import unittest
from datetime import datetime, time

from notifier.timeparse import (
    format_clock,
    format_duration,
    parse_days,
    parse_duration,
    parse_time_of_day,
    parse_when,
    parse_window,
)


class DurationTests(unittest.TestCase):
    def test_forms(self):
        cases = {
            "90s": 90, "25m": 1500, "1h30m": 5400, "1h 30m 15s": 5415, "2.5m": 150,
            "1 hour 5 minutes": 3900, "10": 600, "25:00": 1500, "1:00:30": 3630, "2d": 172800,
        }
        for text, seconds in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_duration(text), seconds)

    def test_rejects_garbage(self):
        for text in ("", "abc", "5x", "0", "1h 30", "-5m"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_duration(text)

    def test_formatting(self):
        self.assertEqual(format_duration(3725), "1h 2m 5s")
        self.assertEqual(format_duration(0), "0s")
        self.assertEqual(format_clock(299.2), "5:00")
        self.assertEqual(format_clock(3899), "1:04:59")


class ClockTests(unittest.TestCase):
    now = datetime(2026, 10, 26, 12, 0)

    def test_time_of_day(self):
        self.assertEqual(parse_time_of_day("14:30"), time(14, 30))
        self.assertEqual(parse_time_of_day("14h30"), time(14, 30))
        self.assertEqual(parse_time_of_day("2:30pm"), time(14, 30))
        self.assertEqual(parse_time_of_day("12am"), time(0, 0))
        self.assertEqual(parse_time_of_day("7 AM"), time(7, 0))
        for bad in ("14", "25:00", "13pm", "noon"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_time_of_day(bad)

    def test_when_rolls_over_to_tomorrow(self):
        self.assertEqual(parse_when("14:30", self.now), datetime(2026, 10, 26, 14, 30))
        self.assertEqual(parse_when("09:00", self.now), datetime(2026, 10, 27, 9, 0))
        self.assertEqual(parse_when("tomorrow 14:30", self.now), datetime(2026, 10, 27, 14, 30))
        self.assertEqual(parse_when("2026-11-03 15:00", self.now), datetime(2026, 11, 3, 15, 0))

    def test_days_and_windows(self):
        self.assertEqual(parse_days("weekdays"), frozenset(range(5)))
        self.assertEqual(parse_days("mon, Wednesday,fri"), frozenset({0, 2, 4}))
        self.assertEqual(parse_days(["sat", "sun"]), frozenset({5, 6}))
        with self.assertRaises(ValueError):
            parse_days("funday")

        day = parse_window("09:00-17:00")
        self.assertTrue(day.contains(time(9)))
        self.assertFalse(day.contains(time(17)))
        night = parse_window(["22:00", "06:00"])
        self.assertTrue(night.contains(time(23)))
        self.assertTrue(night.contains(time(5)))
        self.assertFalse(night.contains(time(12)))


if __name__ == "__main__":
    unittest.main()
