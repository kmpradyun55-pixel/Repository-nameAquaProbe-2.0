import unittest
from unittest.mock import patch

import numpy as np

from aquaprobe import Belief, Episode, Plant, response_bank, scenario


class AquaProbeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = response_bank()

    def run_episode(self, index, diameter=4.):
        ep = Episode(self.bank, scenario(index, np.random.default_rng(25), diameter=diameter), 413)
        while ep.state not in ep.TERMINAL:
            ep.tick(.1)
        return ep

    def test_posterior_and_mandatory_sensor_boundary(self):
        a, b = Belief(self.bank), Belief(self.bank)
        initial = a.hypotheses.copy()
        a.update(None, [25.6, 9.76, 9.75, np.nan, 1.])
        b.update(None, [25.6, 9.76, 9.75, np.nan, 200.])
        np.testing.assert_allclose(a.hypotheses, b.hypotheses)
        self.assertAlmostEqual(a.hypotheses.sum(), 1.)
        self.assertFalse(np.allclose(a.hypotheses, initial))
        self.assertFalse(a.available[-1])
        metered = Belief(self.bank, metered=True)
        metered.update(None, [25.6, 9.76, 9.75, np.nan, 18.])
        self.assertTrue(metered.available[-1])
        self.assertFalse(np.allclose(a.hypotheses, metered.hypotheses))

    def test_demo_scenarios(self):
        normal, demand, header = [self.run_episode(i) for i in (0, 6, 5)]
        leak = self.run_episode(2, diameter=5.)
        self.assertEqual(normal.state, "NORMAL")
        self.assertEqual((leak.state, leak.plant.closed), ("RESOLVED", "B"))
        self.assertGreater(leak.probes, 0)
        self.assertTrue(leak.verified)
        self.assertLess(leak.plant.result["evaluation"]["LEAK_LPM"], .02)
        self.assertIn(demand.state, ("NORMAL", "ABSTAINED"))
        self.assertEqual(header.state, "ABSTAINED")
        self.assertIsNone(header.plant.closed)

    def test_stop_and_failed_command(self):
        case = scenario(2, np.random.default_rng(0))
        ep = Episode(self.bank, case, 413)
        ep.plant.command("A")
        ep.stop()
        self.assertEqual(ep.state, "SAFE_STOP")
        self.assertIsNone(ep.plant.closed)
        self.assertAlmostEqual(ep.plant.result["evaluation"]["LEAK_LPM"], ep.initial_leak)
        ep = Episode(self.bank, case, 413)
        ep.move("B", "probe")
        with patch("aquaprobe.simulate", side_effect=RuntimeError("solver failure")):
            ep.tick(1.)
        self.assertEqual(ep.state, "SAFE_STOP")
        self.assertIsNone(ep.plant.closed)
        with self.assertRaises(ValueError):
            ep.plant.command(tuple("ABCD"))

    def test_missing_inlet_requires_abstention(self):
        case = scenario(2, np.random.default_rng(0))
        case.missing = 0
        ep = Episode(self.bank, case, 2)
        while ep.state not in ep.TERMINAL:
            ep.tick(.125)
        self.assertEqual(ep.state, "ABSTAINED")
        self.assertEqual(ep.probes, 0)

    def test_safety_rejects_unaffected_pressure_failure(self):
        case = scenario(0, np.random.default_rng(0))
        case.head = 4.
        plant = Plant(case, np.random.default_rng(0))
        with self.assertRaisesRegex(RuntimeError, "pressure"):
            plant.command("A")
        self.assertIsNone(plant.closed)

    def test_evidence_changes_selected_probe_and_limits_probes(self):
        episodes = [self.run_episode(i) for i in range(1, 9)]
        first = set()
        for ep in episodes:
            self.assertLessEqual(ep.probes, 3)
            self.assertLessEqual(ep.time, 45.2)
            selected = [detail.split()[1] for _, state, detail, _ in ep.history
                        if state == "PROBE_SELECTED" and "observe" not in detail]
            if selected:
                first.add(selected[0])
        self.assertGreater(len(first), 1)

    def test_verification_rolls_back_when_observation_conflicts(self):
        ep = self.run_episode(2, diameter=5.)
        self.assertTrue(ep.verified)
        ep.state = "VERIFYING"
        with patch.object(ep.plant, "read", return_value=np.array([48., 7., 5., 4., np.nan])):
            ep.verify()
        self.assertEqual(ep.purpose, "rollback")
        while ep.state not in ep.TERMINAL:
            ep.tick(.125)
        self.assertEqual(ep.state, "ABSTAINED")
        self.assertIsNone(ep.plant.closed)


if __name__ == "__main__":
    unittest.main()
