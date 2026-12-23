"""v1.5.0 调度、真实接力、兼容性与失效路径。"""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_v15_comparison import config, SWITCHES, ComparisonRecorder, Simulation
from run_v14_comparison import build
from uavswarm.replay import export_replay
from uavswarm.metrics import summarize


def setup(fleet=3, pause=True, smoke=False, seed=2003, short=True):
    cfg = config(fleet, smoke, pause)
    if short:
        cfg["scenario"]["area_m2"] = 1200000
        cfg["sim"]["max_time_s"] = 900
    return Simulation(cfg, seed, "dynamic_v5", shape_index=3)


class V5Tests(unittest.TestCase):
    def check_owners(self, sim):
        s = sim.scheduler
        seen = set()
        for seq, task in s.tasks.items():
            self.assertTrue(task.cells)
            self.assertTrue(seen.isdisjoint(task.cells))
            seen.update(task.cells)
            if task.owner is not None:
                self.assertEqual(s.tasks_by_uav[task.owner], [seq])
                self.assertEqual(s.active_task[task.owner], seq)
            for cell in task.cells:
                self.assertEqual(s.cell_task_arr[cell], seq)
        self.assertEqual(set(np.flatnonzero(s.cell_claimed)), seen)
        self.assertEqual(set(np.flatnonzero(s.cell_task_arr >= 0)), seen)
        self.assertFalse(np.any(sim.world.covered.ravel() & s.cell_claimed))
        for uid, queue in s.tasks_by_uav.items():
            for seq in queue:
                self.assertEqual(s.tasks[seq].owner, uid)

    def test_rolling_relay_conserves_cells_and_reaches_home(self):
        sim = setup(9, smoke=True, short=False)
        s = sim.scheduler
        original = s._commit_transfer
        relays = []

        def check_transfer(simu, choice):
            prev = s.tasks[choice.seq]
            before = prev.cells.copy()
            self.assertLess(choice.after + s.min_gain, choice.before)
            original(simu, choice)
            assigned = s.tasks[s.active_task[choice.helper]]
            self.assertEqual(assigned.cells, set(choice.take))
            if choice.keep_plan is None:
                self.assertEqual(assigned.cells, before)
            else:
                self.assertTrue(assigned.cells.isdisjoint(prev.cells))
                self.assertEqual(assigned.cells | prev.cells, before)
                self.assertEqual(prev.last_switch_t, simu.t)
            self.assertEqual(assigned.last_switch_t, simu.t)
            relays.append(choice)
            self.check_owners(simu)

        s._commit_transfer = check_transfer
        sim.run()
        self.assertTrue(s.stats["pause_relays"] > 0)
        self.assertTrue(s.stats["partial_handoffs"] > 0)
        self.assertTrue(s.stats["full_handoffs"] > 0)
        self.assertEqual(len(relays), s.stats["partial_handoffs"] + s.stats["full_handoffs"])
        self.assertEqual(sum(r["paused"] for r in s.relay_log), s.stats["pause_relays"])
        self.assertEqual([tuple(r["cells"]) for r in s.relay_log], [c.take for c in relays])
        self.assertEqual(s.stats["verifications"], 20)
        self.assertTrue(sim.mission_complete)
        self.assertTrue(all(u.landing_reason == "rtl" for u in sim.uavs))
        self.check_owners(sim)

    def test_ablating_all_features_reproduces_v14(self):
        cfg, name = build("v1.4.0", 6, True, True)
        new = config(6, True, True)
        new["dynamic_v5"]["coordination"].update(dict.fromkeys(SWITCHES, False))
        results = []
        for c, policy in [(cfg, name), (new, "dynamic_v5")]:
            rec = ComparisonRecorder()
            c["sim"]["max_time_s"] = 720
            Simulation(c, 2003, policy, shape_index=3, recorder=rec).run()
            results.append((rec.digest, rec.result, rec.smoke_history))
        self.assertEqual(*results)

    def test_delay_uses_observations_and_queue_only(self):
        sim = setup()
        s, u = sim.scheduler, sim.uavs[0]
        c = SimpleNamespace(x=u.x, y=u.y, s=.4)  # 无真假字段
        first = s._delay(u, c)
        self.assertGreater(first, 0)
        u.pending_checks = [c]
        self.assertEqual(s._delay(u, c), 2 * first)
        u.state, u.broadcast_timer = "BROADCAST", 5
        self.assertEqual(s._delay(u), first + 6)
        u.state, u.verify_timer = "VERIFY", 3
        self.assertEqual(s._delay(u), first + 4 + 8)

    def test_low_battery_helper_cannot_take_task(self):
        sim = setup(2)
        s, helper = sim.scheduler, sim.uavs[1]
        s._release_uav_tasks(helper, sim, "test")
        helper.clear_region()
        helper.battery = 1.
        self.assertFalse(s._try_help(helper, sim))
        self.check_owners(sim)

    def test_intentions_do_not_lock_cells_and_failure_revokes(self):
        sim = setup()
        s = sim.scheduler
        self.assertTrue(s.intentions)
        cells = [c for ids in s.intentions.values() for c in ids]
        self.assertEqual(len(set(cells)), len(cells))
        self.assertFalse(s.cell_claimed[cells].any())
        sim._maybe_crash()
        self.assertFalse(s.intentions)
        self.assertEqual(s.stats["failures"], 1)
        self.check_owners(sim)

    def test_replay_contract_and_incomplete_run(self):
        cfg = config(3, False, True)
        cfg["sim"]["max_time_s"] = 120
        doc, sim = export_replay(cfg, 2003, "dynamic_v5", shape_index=3)
        self.assertEqual(doc["algorithm"], "dynamic_v5")
        self.assertEqual(doc["scenario"]["assignment_rule"], "rolling_makespan_sharing")
        assignments = [e["message"] for e in sim.events if e["type"] == "assignment"]
        self.assertTrue(assignments)
        self.assertTrue(all(msg.startswith("v5:") for msg in assignments))
        self.assertIn("duplicate_visits", doc["metrics"])
        metrics = summarize(sim)
        self.assertFalse(metrics["raw_complete"])
        self.assertIsNone(metrics["t_full"])

    def test_invalid_forecast_probability(self):
        cfg = config(3, False, True)
        cfg["dynamic_v5"]["coordination"]["broadcast_probability"] = 1.5
        with self.assertRaises(ValueError):
            Simulation(cfg, 2003, "dynamic_v5")
