"""v1.9 批量接力、能量守卫、残局路线与对照协议。"""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_v19_comparison import Simulation, Recorder, config
from uavswarm.finish import Offer, select_batch
from uavswarm.replay import export_replay


def make(key="full", small=True, policy="dynamic_v9"):
    cfg = config(dict(fleet=9, smoke=True, pause=False), key)
    if small:
        cfg["scenario"]["area_m2"] = 1200000
    return Simulation(cfg,2004,policy,shape_index=4,recorder=Recorder())


def offer(owner, helper, left, right):
    tx = SimpleNamespace(seq=owner, helper=helper, take=(17,),
                         keep_plan=SimpleNamespace(seconds=left),
                         help_plan=SimpleNamespace(seconds=right))
    return Offer(owner,tx)


class TestFinish(unittest.TestCase):
    def test_two_bottlenecks_and_no_duplicate_aircraft(self):
        eta = {0:280,1:275,2:0,3:0}
        a,b,c = offer(0,2,150,145),offer(1,3,150,150),offer(1,2,120,110)
        picked,single,team = select_batch(eta,[a,b,c])
        self.assertEqual(single[0],275)
        self.assertEqual(picked,(a,b))
        self.assertEqual(team,(150,150,150,145))
        self.assertEqual(select_batch(eta,[a,c])[0],(a,))
        self.assertEqual(select_batch(eta,[offer(0,3,300,120)])[0],())

    def test_tie_on_slowest_improves_second(self):
        picked,_,team = select_batch({0:240,1:240,2:0},[offer(1,2,140,150)])
        self.assertEqual(len(picked),1)
        self.assertEqual(team,(240,150,140))

    def test_disabled_matches_previous(self):
        a = make("base").run()
        b = make("base",policy="dynamic_v8").run()
        self.assertEqual(a.recorder.result,b.recorder.result)
        self.assertEqual([u.traj for u in a.uavs],[u.traj for u in b.uavs])
        self.assertFalse(a.scheduler.finish_log)

    def test_cross_assignment_and_rejection(self):
        sim = make(small=False)
        s = sim.scheduler
        validate = s._validate_batch
        checked = []
        def check(state,group):
            if group and not checked:
                cells = s.cell_task_arr.copy()
                with self.assertRaises(ValueError):
                    validate(state,(group[0],group[0]))
                with patch.object(s,"_safe",return_value=False):
                    with self.assertRaises(ValueError):
                        validate(state,group)
                np.testing.assert_array_equal(cells,s.cell_task_arr)
                checked.append(True)
            validate(state,group)
        s._validate_batch = check
        while sim.t < sim.max_t and any(u.alive for u in sim.uavs):
            sim.step()
            if sim.world.raw>=.85:
                ids = [i for t in s.tasks.values() for i in t.cells]
                self.assertEqual(len(ids),len(set(ids)))
                self.assertEqual(set(ids),set(np.flatnonzero(s.cell_claimed)))
                self.assertEqual(set(ids),set(np.flatnonzero(s.cell_task_arr>=0)))
                self.assertFalse(sim.world.covered.ravel()[ids].any())
                for t in s.tasks.values():
                    self.assertTrue(all(s.cell_task_arr[i]==t.seq for i in t.cells))
                    if t.owner is not None:
                        self.assertIn(t.seq,s.tasks_by_uav[t.owner])
                self.assertTrue(all(sim.t-t<=s.wait_s for t in s.waiting.values()))
        self.assertTrue(checked)
        self.assertGreater(s.stats["batch_moves"],0)
        self.assertGreater(s.stats["lab_changes"],0)
        self.assertEqual(s.finished_reviews,{.95,.98})
        self.assertFalse(s.waiting)
        self.assertLess(sim.recorder.t_full,1502)
        self.assertIsNotNone(sim.recorder.t_home)

    def test_failure_drops_waiter_and_short_run_is_incomplete(self):
        sim = make()
        s = sim.scheduler
        sim._maybe_crash()
        dead, = (u for u in sim.uavs if u.state=="CRASHED")
        s.waiting[dead.uid] = sim.t
        s._pool(sim)
        self.assertFalse(s.tasks_by_uav[dead.uid])
        self.assertNotIn(dead.uid,s.waiting)
        sim.cfg["sim"]["max_time_s"] = 30
        payload,_ = export_replay(sim.cfg,2004,"dynamic_v9",shape_index=4)
        self.assertEqual(payload["algorithm"],"dynamic_v9")
        self.assertIn("duplicate_visits",payload["metrics"])
        self.assertIsNone(payload["metrics"]["t_full"])

    def test_thresholds_validated(self):
        from uavswarm.dynamic_v9 import DynamicV9Scheduler
        cfg = config(dict(fleet=9,smoke=False,pause=True))
        cfg["dynamic_v9"]["finish"]["lab_at"] = .99
        with self.assertRaises(ValueError):
            DynamicV9Scheduler(cfg)
