"""v1.8 归属守恒、双机决策和端到端对照。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from run_v18_comparison import Simulation, ComparisonRecorder, config
from uavswarm.joint import partitions, team_key
from uavswarm.replay import export_replay


def make(variant="full",compact=False):
    cfg,name = config(9,True,True,variant,True)
    if compact:
        cfg["scenario"]["area_m2"] = 1200000
    return Simulation(cfg,2003,name,shape_index=3,recorder=ComparisonRecorder())


class TestJoint(unittest.TestCase):
    def assert_owners(self,sim):
        s = sim.scheduler
        ids = [i for t in s.tasks.values() for i in t.cells]
        self.assertEqual(len(set(ids)),len(ids))
        self.assertEqual(set(ids),set(np.flatnonzero(s.cell_claimed)))
        self.assertEqual(set(ids),set(np.flatnonzero(s.cell_task_arr>=0)))
        for t in s.tasks.values():
            self.assertTrue(all(s.cell_task_arr[k]==t.seq for k in t.cells))
            self.assertFalse(sim.world.covered.ravel()[list(t.cells)].any())
            if t.owner is not None:
                self.assertIn(t.seq,s.tasks_by_uav[t.owner])

    def test_partitions_and_late_workers(self):
        xy = np.array([(x,y) for x in range(8) for y in range(8)])
        parts = list(partitions(np.arange(40),np.arange(40,64),xy,
                                np.ones(64),[(0,0),(7,7)],[15,0],4))
        self.assertEqual({p[0] for p in parts},{"shift","swap","recut"})
        for _,x,y in parts:
            np.testing.assert_array_equal(np.sort(np.r_[x,y]),np.arange(64))
            self.assertGreaterEqual(min(len(x),len(y)),4)
        self.assertLess(team_key([240],[150,140],0,3),team_key([240],[180,100],0,3))
        self.assertGreater(team_key([240],[150,140],1000,3),team_key([240],[180,100],1000,3))

    def test_disabled_reproduces_v16(self):
        old = make("base",True).run()
        cfg,name = config(9,True,True)
        cfg["scenario"]["area_m2"] = 1200000
        cfg[name]["joint"].update(routes=False,repartition=False)
        sim = Simulation(cfg,2003,name,shape_index=3,recorder=ComparisonRecorder()).run()
        self.assertEqual(sim.recorder.result,old.recorder.result)
        self.assertEqual([u.traj for u in sim.uavs],[u.traj for u in old.uavs])

    def test_rejection_is_atomic(self):
        sim = make()
        s = sim.scheduler
        commit = s._commit_pair
        checked = []
        def check(*args):
            _,a,b,kind,x,y,*rest = args
            before = s.cell_task_arr.copy()
            orig = [set(a[1].cells),set(b[1].cells)]
            with self.assertRaises(ValueError):
                commit(sim,a,b,kind,x,x,*rest)
            with patch.object(s,"_safe",side_effect=[True,False]):
                with self.assertRaises(ValueError):
                    commit(*args)
            np.testing.assert_array_equal(before,s.cell_task_arr)
            self.assertEqual(orig,[a[1].cells,b[1].cells])
            self.assertTrue(all(item[1].remaining for item in (a,b)))
            commit(*args)
            checked.append(True)
            self.assert_owners(sim)
        s._commit_pair = check
        while sim.t<120 and not checked:
            sim.step()
        self.assertTrue(checked)

    def test_relay_in_flight_and_completion(self):
        sim = make()
        s = sim.scheduler
        while sim.t < sim.max_t and any(u.alive for u in sim.uavs):
            sim.step()
            if sim.t%30==0:
                self.assert_owners(sim)
        self.assertTrue(sim.mission_complete)
        self.assertIsNotNone(sim.recorder.t_home)
        self.assertTrue(any(e["paused"] for e in s.joint_log))
        last = {}
        for e in s.joint_log:
            self.assertLess(max(e["after"])+s.margin,max(e["before"]))
            self.assertEqual(sorted(sum(e["old"],[])),sorted(sum(e["new"],[])))
            for uid in e["ids"]:
                self.assertGreaterEqual(e["t"]-last.get(uid,-1e9),s.lock)
                last[uid] = e["t"]
        self.assertFalse(s.cell_claimed.any())

    def test_failure_smoke_and_battery(self):
        sim = make()
        s = sim.scheduler
        sim._maybe_crash()
        dead, = (u for u in sim.uavs if u.state=="CRASHED")
        s.on_smoke_change(sim,sim.world.mask,"test")
        self.assert_owners(sim)
        self.assertFalse(s.tasks_by_uav[dead.uid])
        live = next(u for u in sim.uavs if s.active_task[u.uid] in s.tasks)
        live.battery = 0.01
        cells = np.array(sorted(s.tasks[s.active_task[live.uid]].cells))
        self.assertIsNone(s._fast_plan(live,cells,True))

    def test_short_run_has_no_false_completion(self):
        cfg,name = config(9,True,True)
        cfg["sim"]["max_time_s"] = 100
        doc,sim = export_replay(cfg,2003,name,shape_index=3)
        self.assertEqual(doc["algorithm"],name)
        self.assertIsNone(doc["metrics"]["t_full"])
        self.assertIn("duplicate_visits",doc["metrics"])
        self.assertTrue(sim.scheduler.joint_log)
