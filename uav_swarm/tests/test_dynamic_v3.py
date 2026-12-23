"""独立检验几何、派单、回放与真实覆盖。"""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.comparison import ComparisonRecorder, SMOKE
from uavswarm.config import load_config
from uavswarm.dynamic_v3 import DynamicV3Scheduler, Plan, Start
from uavswarm.replay import export_replay
from uavswarm.sim import Simulation
from uavswarm.survey import Observation, disk_cover, sweeps


def config():
    cfg = load_config(ROOT / "configs/platform.yaml", ROOT / "configs/exp07_dynamic_v3.yaml")
    cfg["scenario"]["n_uav"] = 9
    cfg["sim"].update(max_time_s=4200, crash_time_s=9999)
    cfg["platform"]["battery_wh"] = 500
    return cfg


class SurveyTest(unittest.TestCase):
    def test_bands_are_monotone_and_smoke_narrows_them(self):
        ids = np.arange(100)
        clear, fog = [list(sweeps(ids, 10, 20., np.full(100, r), 20.))
                      for r in (55., 15.)]
        self.assertEqual(len(set(clear)), 8)
        for i, path in enumerate(clear):
            a = [wp.y if i < 4 else wp.x for wp in path]
            self.assertIn(a, [sorted(a), sorted(a, reverse=True)])
            self.assertEqual({f for wp in path for f in wp.targets}, set(ids))
            self.assertLess(len(path), len(fog[i]))

    def test_disk_center_can_be_between_two_holes(self):
        cells = np.array([20, 24])
        self.assertEqual(disk_cover(cells, 10, 20., np.full(100, 50.)),
                         [Observation(50., 50., (20, 24))])
        self.assertEqual(len(disk_cover(cells, 10, 20., np.full(100, 15.))), 2)

    def test_finish_bottleneck_overrides_lower_sum(self):
        cost = np.array([[1., 6.], [6., 9.]])
        plans = {(i, j): Plan((), c, c, "disk") for (i, j), c in np.ndenumerate(cost)}
        match = DynamicV3Scheduler._match
        self.assertEqual([(i, j) for i,j,_ in match(cost, plans, False)], [(0,0),(1,1)])
        self.assertEqual([(i, j) for i,j,_ in match(cost, plans, True)], [(0,1),(1,0)])

    def test_exit_cost_breaks_symmetric_route_tie(self):
        sim = Simulation(config(), 2003, "dynamic_v3", shape_index=3)
        sched = sim.scheduler
        origin = Start(sim.uavs[0], (50., 50.))
        a, b = Observation(10., 50., (1,)), Observation(90., 50., (5,))
        options = (None, [((a,b),80), ((b,a),80)])
        for target, expected in [((120.,50.), b), ((0.,50.), a)]:
            self.assertEqual(sched._plan(origin, options, [target], 0).path[-1], expected)
        origin.uav.battery = sched._reserve_wh(origin.uav)
        self.assertIsNone(sched._plan(origin, options, [(0.,0.)], 0))

    def test_interrupts_and_claims(self):
        cfg = config()
        cfg["sim"].update(max_time_s=1100, crash_time_s=180)
        cfg["dynamic_v3"].update(smoke_changes=[SMOKE],
                                 dispatch={"max_dispatched_uavs": 7})
        sim = Simulation(cfg, 2000, "dynamic_v3", shape_index=0)
        sched = sim.scheduler
        while sim.t < sim.max_t:
            sim.step()
            claims = [cell for task in sched.tasks.values() for cell in task.cells]
            self.assertEqual(len(claims), len(set(claims)))
            self.assertEqual(set(claims), set(np.flatnonzero(sched.cell_claimed)))
            self.assertFalse(np.any(sched.cell_claimed & sim.world.covered.ravel()))
            for u in sim.uavs:
                queue = sched.tasks_by_uav[u.uid]
                self.assertLessEqual(len(queue), 1)
                if queue:
                    self.assertEqual(u.state, "SEARCH")
                    self.assertEqual(sched.tasks[queue[0]].owner, u.uid)
        self.assertEqual(sched.stats["failures"], 1)
        self.assertEqual(sched.stats["smoke_changes"], 1)
        self.assertGreater(sched.stats["pauses"], 0)
        self.assertGreater(sched.stats["forecast_matches"], 0)
        self.assertLessEqual(len(sched.dispatched_uids), 7)

    def test_replay_counts_real_cells_and_returns(self):
        cfg = config()
        cfg["dynamic_v3"]["verify_pause"] = False
        doc, sim = export_replay(cfg, 2003, "dynamic_v3", shape_index=3, snapshot_every_s=60)
        self.assertEqual(doc["algorithm"], "dynamic_v3")
        seen = np.zeros_like(sim.world.mask)
        for frame in doc["snapshots"]:
            for x, y in frame["coverage_added_cells"]:
                self.assertFalse(seen[y,x])
                seen[y,x] = True
        np.testing.assert_array_equal(seen, sim.world.mask)
        self.assertTrue(all(u.landing_reason == "rtl" for u in sim.uavs))
        self.assertEqual(sum(ev["type"] == "coverage_complete" for ev in sim.events), 1)
        self.assertGreater(sim.scheduler.stats["disk_routes"], 0)
        self.assertGreater(sim.scheduler.stats["sweeps"], 0)

    def test_timeout_does_not_credit_plans(self):
        cfg = config()
        cfg["sim"]["max_time_s"] = 4
        rec = ComparisonRecorder()
        sim = Simulation(cfg, 2003, "dynamic_v3", shape_index=3, recorder=rec).run()
        self.assertFalse(sim.mission_complete)
        self.assertIsNone(rec.result["tFull"])
        self.assertEqual(rec.covered, int(sim.world.covered.sum()))
        self.assertAlmostEqual(rec.search_m, sum(u.distance for u in sim.uavs))


if __name__ == "__main__":
    unittest.main()
