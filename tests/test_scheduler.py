import tempfile
import unittest
from datetime import datetime, time
from pathlib import Path

from notifier.client import Notification
from notifier.scheduler import Job, ScheduleError, load_schedule
from notifier.timeparse import parse_days, parse_window

MONDAY_NOON = datetime(2026, 10, 26, 12, 0)


def job(**kwargs) -> Job:
    return Job(name="test", notification=Notification("hi"), **kwargs)


class JobTests(unittest.TestCase):
    def test_every(self):
        j = job(every=3600)
        self.assertEqual(j.next_after(MONDAY_NOON), datetime(2026, 10, 26, 13, 0))

    def test_every_respects_window(self):
        j = job(every=3600, window=parse_window("09:00-12:30"))
        self.assertEqual(j.next_after(MONDAY_NOON), datetime(2026, 10, 27, 9, 0))

    def test_every_respects_days(self):
        j = job(every=3600, days=parse_days("weekends"), window=parse_window("10:00-20:00"))
        self.assertEqual(j.next_after(MONDAY_NOON), datetime(2026, 10, 31, 10, 0))

    def test_start_immediately(self):
        j = job(every=3600)
        j.start(MONDAY_NOON, immediately=True)
        self.assertEqual(j.next_run, MONDAY_NOON)

    def test_daily(self):
        j = job(daily=time(9, 0), days=parse_days("fri"))
        self.assertEqual(j.next_after(MONDAY_NOON), datetime(2026, 10, 30, 9, 0))
        j = job(daily=time(18, 0))
        self.assertEqual(j.next_after(MONDAY_NOON), datetime(2026, 10, 26, 18, 0))

    def test_at_runs_once(self):
        moment = datetime(2026, 10, 26, 15, 0)
        j = job(at=moment)
        self.assertEqual(j.next_after(MONDAY_NOON), moment)
        self.assertIsNone(j.next_after(moment))

    def test_max_runs(self):
        j = job(every=60, max_runs=2, runs=2)
        self.assertIsNone(j.next_after(MONDAY_NOON))


class ScheduleFileTests(unittest.TestCase):
    def load(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "schedule.toml"
            path.write_text(text, encoding="utf-8")
            return load_schedule(path)

    def test_example_file_loads(self):
        jobs = load_schedule(Path(__file__).parent.parent / "schedule.example.toml")
        self.assertEqual([j.name for j in jobs], ["Drink water", "Stretch", "Weekly review"])
        self.assertEqual(jobs[2].daily, time(17, 30))
        self.assertEqual(jobs[2].notification.priority, 4)

    def test_defaults_apply(self):
        jobs = self.load('[defaults]\npriority = "high"\n[[job]]\nname = "x"\nevery = "5m"\ntags = "a,b"\n')
        self.assertEqual(jobs[0].notification.priority, 4)
        self.assertEqual(jobs[0].notification.tags, ["a", "b"])
        self.assertEqual(jobs[0].every, 300)

    def test_errors(self):
        bad = {
            "no trigger": '[[job]]\nname = "x"\n',
            "two triggers": '[[job]]\nevery = "5m"\ndaily = "9:00"\n',
            "typo": '[[job]]\nevery = "5m"\nmesage = "oops"\n',
            "bad duration": '[[job]]\nevery = "soon"\n',
            "empty": "",
        }
        for label, text in bad.items():
            with self.subTest(label), self.assertRaises(ScheduleError):
                self.load(text)


if __name__ == "__main__":
    unittest.main()
