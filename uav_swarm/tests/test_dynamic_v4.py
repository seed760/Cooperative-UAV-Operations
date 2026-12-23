"""v1.4 覆盖路径与停机策略的最小回归。"""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.config import load_config
from uavswarm.comparison import ComparisonRecorder
from uavswarm.sim import Simulation
from uavswarm.survey import adaptive_sweeps, sweeps


def config():
    cfg = load_config(ROOT / "configs/platform.yaml",
                      ROOT / "configs/exp08_dynamic_v4.yaml")
    cfg["scenario"]["n_uav"] = 9
    cfg["sim"].update(max_time_s=4200, crash_time_s=9999)
    cfg["platform"]["battery_wh"] = 500
    return cfg


class DynamicV4Test(unittest.TestCase):
    def test_adaptive_sweep_can_use_two_row_centerline(self):
        ids = np.arange(4 * 10)
        old = list(sweeps(ids, 10, 20., np.full(len(ids), 20.), 20.))
        new = list(adaptive_sweeps(ids, 10, 20., np.full(len(ids), 20.), 20.))
        self.assertTrue(new)
        self.assertTrue(any(
            any(len(wp.targets) == 20 and wp.y % 20 == 0 for wp in path)
            for path in new))
        self.assertLessEqual(min(sum(np.hypot(
            path[i].x - path[i - 1].x, path[i].y - path[i - 1].y)
            for i in range(1, len(path))) for path in new),
            min(sum(np.hypot(
                path[i].x - path[i - 1].x, path[i].y - path[i - 1].y)
                for i in range(1, len(path))) for path in old))

    def test_v4_is_reproducible_and_reaches_full_map(self):
        runs = []
        for _ in range(2):
            sim = Simulation(config(), 2003, "dynamic_v4", shape_index=3).run()
            runs.append((sim.t, sim.scheduler.completion_time,
                         sim.scheduler.stats["matched_edges"],
                         int(sim.world.covered.sum())))
        self.assertEqual(runs[0], runs[1])
        self.assertTrue(runs[0][1] is not None)
        self.assertEqual(runs[0][3], int(sim.world.mask.sum()))

    def test_pause_retain_is_explicit_opt_in(self):
        cfg = config()
        cfg["dynamic_v4"]["pause_retain_s"] = 120
        sim = Simulation(cfg, 2003, "dynamic_v4", shape_index=3).run()
        self.assertGreater(sim.scheduler.stats["pause_retained"], 0)

    def test_disabled_adaptive_sweep_matches_v3_dispatch_and_outcome(self):
        cfg3 = load_config(ROOT / "configs/platform.yaml",
                           ROOT / "configs/exp07_dynamic_v3.yaml")
        cfg4 = config()
        cfg3["scenario"]["n_uav"] = cfg4["scenario"]["n_uav"] = 9
        for cfg in (cfg3, cfg4):
            cfg["sim"].update(max_time_s=4200, crash_time_s=9999)
            cfg["platform"]["battery_wh"] = 500
        cfg4["dynamic_v4"]["survey"]["adaptive_sweep"] = False
        outcomes = []
        for cfg, policy in ((cfg3, "dynamic_v3"), (cfg4, "dynamic_v4")):
            recorder = ComparisonRecorder()
            sim = Simulation(cfg, 2003, policy, shape_index=3,
                             recorder=recorder).run()
            outcomes.append((recorder.result, sim.world.covered.copy(),
                             [(e["type"], e.get("uav_id"), e.get("task_id"))
                              for e in sim.events or []
                              if e["type"] in ("assignment", "handoff", "release")]))
        self.assertEqual(outcomes[0][0], outcomes[1][0])
        np.testing.assert_array_equal(outcomes[0][1], outcomes[1][1])
        self.assertEqual(outcomes[0][2], outcomes[1][2])


if __name__ == "__main__":
    unittest.main()
