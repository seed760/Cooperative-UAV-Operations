"""分区、延迟出口、决策日志与 v1.5 对照。"""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from run_v16_comparison import config, Simulation, ComparisonRecorder, inputs, run_one
from uavswarm.dynamic_v3 import Start
from uavswarm.workload import RouteScore, RouteFeatures, WorkAreas, effort_fields
from uavswarm.replay import export_replay


def simulation(variant="v1.6.0", pause=True, record=True):
    cfg, policy = config(4, True, pause, variant, record)
    cfg["scenario"]["area_m2"] = 1_200_000
    cfg["sim"]["max_time_s"] = 1800
    return Simulation(cfg, 2003, policy, shape_index=3, recorder=ComparisonRecorder())


class TestWorkload(unittest.TestCase):
    def test_smoke_controls_width_and_prior_only_changes_expected_wait(self):
        sweep, wait = effort_fields(np.array([56., 56., 14.]), 20, 20, 10,
                                    np.array([.1,.5,.1]), 20, 36)
        self.assertEqual(sweep[0], sweep[1])
        self.assertGreater(sweep[2], sweep[0])
        self.assertEqual(wait[2], wait[0])
        self.assertGreater(wait[1], wait[0])
        self.assertEqual(RouteScore(.5,.25,10)(RouteFeatures(1,2,3,4,2,8,.5)), 8)

    def test_free_mask_and_partition_conservation(self):
        planner = WorkAreas(24, 8, 3)
        cells = np.arange(576)
        work = np.full(576, .34)
        self.assertEqual(len(list(planner.regions(cells, work, 240))), 1)
        work[:192] = 1.9
        free = cells[cells % 7 != 0]
        partitions = list(planner.regions(free, work, 240))
        self.assertGreater(len(partitions), 1)
        np.testing.assert_array_equal(np.sort(np.concatenate(partitions)), free)
        self.assertTrue(all(len(p) and work[p].sum() <= 240 for p in partitions))
        self.assertEqual(list(planner.regions(cells[:0], work, 10)), [])
        with self.assertRaises(ValueError):
            WorkAreas(24, 0, 3)

    def test_no_pause_has_no_cost_and_same_priority(self):
        on, off = simulation(), simulation(pause=False)
        a, b = on.scheduler, off.scheduler
        np.testing.assert_array_equal(a.radii, b.radii)
        np.testing.assert_array_equal(a.sweep_field, b.sweep_field)
        np.testing.assert_array_equal(a.cell_priority_flat, b.cell_priority_flat)
        self.assertGreater(a.pause_field.sum(), 0)
        self.assertEqual(b.pause_field.sum(), 0)
        self.assertTrue(all(p["features"]["pause"] == 0
                            for r in b.journal.records for p in r["options"]))
        off.run()
        self.assertEqual(b.stats["pauses"], 0)
        self.assertTrue(off.mission_complete)

    def test_no_read_of_unrevealed_points_or_future_smoke(self):
        sim = simulation()
        s = sim.scheduler
        priorities = s.cell_priority_flat.copy()
        before = s.work.copy()
        sim.world.candidates = None
        sim.world.cand_by_cell = None
        s._refresh_priority()
        np.testing.assert_array_equal(before, s.work)
        sim.world.smoke[:] = .18
        s._refresh_priority()
        np.testing.assert_array_equal(priorities, s.cell_priority_flat)
        self.assertGreater(s.work.sum(), before.sum())

    def test_energy_is_a_hard_constraint_even_with_favorable_score(self):
        sim = simulation()
        s, u = sim.scheduler, sim.uavs[0]
        ids = np.array(sorted(s.tasks[s.active_task[0]].cells))
        u.battery = .1
        s.scorer = lambda f: -1e9
        self.assertIsNone(s._edge_plan(Start(u,(u.x,u.y)), ids, s._paths(ids),
                                       sim.world.bases, 99.))

    def test_all_off_reproduces_original_metrics_and_flights(self):
        a, b = simulation("v1.5.0").run(), simulation("off").run()
        self.assertEqual(a.recorder.digest, b.recorder.digest)
        self.assertEqual(a.recorder.result, b.recorder.result)
        self.assertEqual([u.traj for u in a.uavs], [u.traj for u in b.uavs])

    def test_trace_is_observational(self):
        on, off = simulation().run(), simulation(record=False).run()
        self.assertEqual(on.recorder.result, off.recorder.result)
        self.assertFalse(off.scheduler.journal.records)
        self.assertTrue(on.scheduler.journal.records)

    def test_review_happens_once_and_changes_only_remaining_work(self):
        sim = simulation()
        s = sim.scheduler
        original = s._review
        reviews = []
        def watch(sim, u, task, initial):
            seen = (u.uid,task.seq,initial)
            self.assertNotIn(seen,reviews)
            reviews.append(seen)
            self.assertGreaterEqual(1-task.remaining/initial,s.progress)
            self.assertEqual(u.state,"SEARCH")
            before = s.cell_task_arr.copy()
            original(sim,u,task,initial)
            np.testing.assert_array_equal(before,s.cell_task_arr)
            if s.journal.records[-1]["kind"] == "exit" and s.journal.records[-1]["choice"]:
                self.assertTrue(set().union(*(w.targets for w in u.waypoints)) <= task.cells)
        s._review = watch
        sim.run()
        self.assertTrue(reviews)
        self.assertTrue(sim.mission_complete)
        self.assertFalse(s.pending_reviews)
        self.assertFalse(s.cell_claimed.any())

    def test_smoke_and_failure_cancel_stale_ownership(self):
        sim = simulation()
        s = sim.scheduler
        sim._maybe_crash()
        failed, = (u for u in sim.uavs if u.state == "CRASHED")
        self.assertNotIn(failed.uid,s.pending_reviews)
        self.assertFalse(s.tasks_by_uav[failed.uid])
        self.assertTrue(any(r.get("outcome",{}).get("status") == "failure"
                            for r in s.journal.records))
        s.on_smoke_change(sim,sim.world.mask,"test")
        fresh = [cell for task in s.tasks.values() for cell in task.cells]
        self.assertEqual(len(fresh),len(set(fresh)))
        for uid,(seq,_) in s.pending_reviews.items():
            self.assertEqual(s.tasks[seq].owner,uid)
        self.assertTrue(any(r.get("outcome",{}).get("status") == "smoke_affected"
                            for r in s.journal.records))

    def test_incomplete_trace_and_replay(self):
        cfg, name = config(3,False,True,record=True)
        cfg["sim"]["max_time_s"] = 10
        doc, sim = export_replay(cfg,2003,name,shape_index=3)
        self.assertEqual(doc["algorithm"],"dynamic_v6")
        self.assertIn("duplicate_visits",doc["metrics"])
        log = sim.scheduler.journal.export(sim)
        self.assertIsNone(log["t_full"])
        self.assertTrue(any(r.get("outcome",{}).get("status")=="censored"
                            for r in log["decisions"]))

    def test_full_study_replay_and_journal(self):
        p, = (p for p in inputs("exp07_paired") if p["seed"] == 2003 and p["fleet"] == 9
              and p["pause"] and p["smoke"])
        result,case,log = run_one(p,"v1.6.0",True,True)
        self.assertIsNotNone(result["tHome"])
        self.assertEqual(log["t_full"],case["run"]["full"])
        self.assertEqual(json.loads(json.dumps(log,allow_nan=False))["seed"],2003)
        exits = case["run"]["exits"]
        self.assertTrue(exits)
        self.assertTrue(all(e["old"]!=e["new"] for e in exits))
        self.assertEqual(sum(e["hit"] is True for e in exits),result["planning"]["next_hits"])
        self.assertEqual(sum(e["hit"] is not None for e in exits),result["planning"]["next_observed"])
        for r in log["decisions"]:
            if r["choice"] is not None:
                self.assertIn(r["choice"],range(len(r["options"])))
                self.assertIn("outcome",r)
                self.assertGreaterEqual(r["outcome"]["elapsed_s"],0)
                self.assertNotEqual(r["outcome"]["status"],"censored")
