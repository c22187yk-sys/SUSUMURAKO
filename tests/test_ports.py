import unittest

from watchrtm.ports import G, MotionJoiner, from_time, split, to_time
from watchrtm.rules import Analyzer
from watchrtm.settings import Rules


class TimeTest(unittest.TestCase):
    def test_round_trip_keeps_microseconds(self):
        for t in (0.0, 1_760_000_000.123456, 1_760_000_000.9999999999):
            sec, nsec = to_time(t)
            self.assertLess(nsec, 1_000_000_000)
            self.assertAlmostEqual(from_time(sec, nsec), t, places=6)


class SplitTest(unittest.TestCase):
    def test_motion_uses_si_units(self):
        sample = {"kind": "motion", "t": 5.0, "ax": 1, "ay": 0, "az": -.5,
                  "lateral": .9, "vertical": 0, "yaw": 90, "frame": "relative"}
        ports = dict(split(sample))
        self.assertEqual(ports["acceleration"], (G, 0, -.5 * G))
        self.assertAlmostEqual(ports["lateralAcceleration"], .9 * G)
        self.assertEqual(ports["heading"], 90)

    def test_heart_and_sleep(self):
        self.assertEqual(split({"kind": "heart", "t": 1.0, "bpm": 52}), [("heartRate", 52)])
        self.assertEqual(split({"kind": "sleep", "t": 9.0, "start": 3.0, "stage": 3}),
                         [("sleep", [3.0, 9.0, 3.0])])


class JoinerTest(unittest.TestCase):
    def send(self, joiner, sample, ports):
        stamp = to_time(sample["t"])
        values = dict(split(sample))
        return [joiner.add(port, stamp, values[port]) for port in ports]

    def test_rebuilds_sample_after_all_three_ports(self):
        joiner = MotionJoiner()
        sample = {"kind": "motion", "t": 10.25, "ax": 0, "ay": 0, "az": 0,
                  "lateral": .9, "vertical": -.3, "yaw": 45, "frame": "relative"}
        first, second, third = self.send(joiner, sample, ("heading", "lateralAcceleration", "verticalAcceleration"))
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(third["kind"], "motion")
        self.assertAlmostEqual(third["t"], 10.25)
        self.assertAlmostEqual(third["lateral"], .9)
        self.assertAlmostEqual(third["vertical"], -.3)
        self.assertEqual(third["yaw"], 45)

    def test_drops_older_partial_samples(self):
        joiner = MotionJoiner()
        old = {"kind": "motion", "t": 1.0, "ax": 0, "ay": 0, "az": 0, "lateral": 0, "vertical": 0, "yaw": 0}
        new = {**old, "t": 2.0}
        self.send(joiner, old, ("lateralAcceleration",))
        self.assertIsNotNone(self.send(joiner, new, ("lateralAcceleration", "verticalAcceleration", "heading"))[-1])
        self.assertEqual(joiner.parts, {})
        self.assertEqual(self.send(joiner, old, ("verticalAcceleration", "heading")), [None, None])

    def test_bounded_when_a_port_is_unconnected(self):
        joiner = MotionJoiner()
        for index in range(joiner.limit + 50):
            joiner.add("lateralAcceleration", to_time(float(index)), 0.0)
        self.assertLessEqual(len(joiner.parts), joiner.limit)


class AnalyzerThroughPortsTest(unittest.TestCase):
    def test_curtain_gesture_survives_the_port_round_trip(self):
        rules = Rules()
        analyzer, joiner = Analyzer(rules), MotionJoiner()
        commands = []
        for index, lateral in enumerate((0, .9)):
            t = 100 + index * .02
            sample = {"kind": "motion", "t": t, "ax": 0, "ay": 0, "az": 0, "lateral": lateral,
                      "vertical": 0, "yaw": rules.heading_deg, "frame": "relative"}
            values = dict(split(sample))
            for port in ("lateralAcceleration", "verticalAcceleration", "heading"):
                joined = joiner.add(port, to_time(t), values[port])
            commands += analyzer.process(joined, t)
        self.assertEqual([(c["target"], c["action"]) for c in commands], [("curtain", "open")])


if __name__ == "__main__":
    unittest.main()
