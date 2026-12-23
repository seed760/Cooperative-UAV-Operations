"""整局等价、分支干预、回退和模型验证。"""
import hashlib
import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_v20_data import OUT, collect, clone, create, scenarios, Simulation, config, Recorder
from run_v20_comparison import summarize
from uavswarm.config import load_config
from uavswarm.relay_model import Ensemble, MODEL, load_model
from uavswarm.replay import export_replay


class TestRelayLearning(unittest.TestCase):
    def test_v19_unchanged_and_no_intervention(self):
        p = dict(seed=2004,shape=4,fleet=9,pause=False,smoke=True)
        a = Simulation(config(p),2004,"dynamic_v9",shape_index=4,recorder=Recorder()).run()
        b = create(p).run()
        self.assertEqual((a.recorder.t_full,a.recorder.t_home),(1374,1482))
        self.assertEqual(a.recorder.result,b.recorder.result)
        self.assertEqual(a.scheduler.relay_log,b.scheduler.relay_log)
        self.assertEqual([u.traj for u in a.uavs],[u.traj for u in b.uavs])

    def test_dumbbell_single_decision(self):
        p = dict(seed=2005,shape=5,fleet=9,pause=True,smoke=True)
        z = collect(p)
        self.assertEqual((z["base"]["full"],z["base"]["home"]),(1614,1672))
        single, = [r for r in z["rows"] if r["action"]=="single" and r["t"]==1404]
        self.assertEqual((single["result"]["full"],single["result"]["home"]),(1612,1682))
        hold, = [r for r in z["rows"] if r["action"]=="hold" and r["t"]==1404]
        self.assertEqual(hold["result"]["full"],1642)

    def test_branch_isolation(self):
        s = create(scenarios("train")[0])
        b = clone(s)
        mask = s.world.covered.copy()
        b.world.covered[:] = True
        b.scheduler.waiting[1] = 10
        self.assertNotIn(1,s.scheduler.waiting)
        np.testing.assert_array_equal(s.world.covered, mask)
        self.assertIs(b.world.footprint_observer.__self__, b.recorder.footprints)
        self.assertIsNot(s.recorder.footprints,b.recorder.footprints)
        self.assertEqual(s.rng.random(),b.rng.random())

    def test_conservative_and_unknown(self):
        model = Ensemble(dict(schema="relay-1",columns=["fleet","time"],fleets=[9],rate=1,
                              members=[dict(bias=-1,trees=[]),dict(bias=4,trees=[])]))
        x = dict(fleet=9,time=3.)
        self.assertEqual(model.choose({"hold":x})[0],"base")
        model.model["members"][0]["bias"] = 3
        self.assertEqual(model.choose({"hold":x})[0],"hold")
        for bad in [dict(x,fleet=6),dict(x,time=np.nan),dict(x,hidden=3)]:
            self.assertEqual(model.choose({"hold":bad})[0],"base")

    def test_splits_and_model(self):
        sets = [{p["seed"] for p in scenarios(split)} for split in ("train","validation","test")]
        self.assertEqual(len(set.union(*sets)),sum(map(len,sets)))
        model = load_model({})
        self.assertFalse(set(model.model["columns"]) & {"seed","shape","full","home","real","digest"})
        self.assertEqual(model.model["fleets"],[9.])
        d = json.loads((OUT/"test.json").read_bytes())
        self.assertEqual(d["model_sha256"],hashlib.sha256(MODEL.read_bytes()).hexdigest())
        self.assertEqual(d["summary"],summarize(d["pairs"]))
        self.assertEqual([{k:r[k] for k in scenarios("test")[0]} for r in d["pairs"]],scenarios("test"))
        for p in d["pairs"]:
            if all(r["choice"]=="base" for r in p["decisions"]):
                for k in ("full","home","km","covered","shared","repeat"):
                    self.assertEqual(p["runs"]["v19"][k],p["runs"]["v20"][k])

    def test_replay_and_config(self):
        root = OUT.parents[1]
        cfg = load_config(root/"configs/platform.yaml",root/"configs/exp14_dynamic_v20.yaml")
        cfg["sim"]["max_time_s"] = 30
        replay,_ = export_replay(cfg,2004,"dynamic_v20",shape_index=4)
        self.assertIsNone(replay["metrics"]["t_full"])
        self.assertIn("duplicate_visits",replay["metrics"])
        self.assertEqual(replay["algorithm"],"dynamic_v20")
