"""v2.5 隔离采样、边界安全、消融和归档复核。"""

import json
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analyze_v25 import read, report
from run_v23_comparison import snapshot
from run_v23_data import case, score
from run_v25_comparison import OUT, make, holdout
from run_v25_data import Solo
from uavswarm.global_plan import components
from uavswarm.work_model import DEFAULT, WorkModel, features, load_model
from uavswarm.replay import export_replay, validate_replay


class WorkBoundary(unittest.TestCase):
    def test_isolated_flight_does_not_change_live_state(self):
        sim = make(case(2003, 3, 3), "v22")
        s, u = sim.scheduler, sim.uavs[0]
        task = s.tasks[s.active_task[u.uid]]
        ids = np.array(sorted(task.cells))
        c = s._current(u, task)
        original = snapshot(sim)
        path = list(u.waypoints)
        x = features(s, u, ids, c)
        solo = Solo(sim, u, ids, c)
        self.assertIsNot(solo.world.covered, sim.world.covered)
        self.assertTrue(
            all(a is not b for a, b in zip(solo.world.candidates, sim.world.candidates))
        )
        duration = solo.run(sim.dt, sim.max_t)
        self.assertGreater(duration, 0)
        self.assertTrue(solo.world.covered.flat[ids].all())
        self.assertFalse(sim.world.covered.any())
        self.assertFalse(any(c.revealed for c in sim.world.candidates))
        self.assertEqual(original, snapshot(sim))
        self.assertEqual(path, u.waypoints)
        self.assertEqual((u.distance, sim.t), (0, 0))
        for point in sim.world.candidates:
            point.real = not point.real
        self.assertEqual(x, features(s, u, ids, c))
        self.assertTrue(
            set(x).isdisjoint(
                ("seed", "smoke_changes", "targets", "full", "cleanup", "real")
            )
        )

    def test_model_and_splits(self):
        train, valid = [
            json.loads((OUT / (k + ".json")).read_bytes()) for k in ("train", "valid")
        ]
        seeds = [{p["seed"] for p in g} for g in (train, valid, holdout())]
        self.assertEqual(len(set.union(*seeds)), 64 + 32 + 16)
        rows = [r for p in valid for r in p["rows"]]
        m = load_model()
        err = [
            (abs(r["y"] - r["x"]["estimate"]), abs(r["y"] - m.predict(r["x"])))
            for r in rows
        ]
        stats = json.loads((OUT / "training.json").read_bytes())
        np.testing.assert_allclose(np.mean(err, axis=0), stats["valid"]["mae"])
        self.assertEqual(len(rows), stats["valid"]["n"])
        with self.assertRaises(ValueError):
            m.predict(dict(rows[0]["x"], estimate=float("nan")))
        obj = json.loads(DEFAULT.read_bytes())
        obj["trees"][0] = [len(m.columns), 1, 1, 1]
        with self.assertRaises(ValueError):
            WorkModel(obj)

    def test_opening_budget_connectivity_future_and_ablation(self):
        p = case(2003, 3, 3)
        sim = make(p)
        original = make(p, "v22")
        a = make(dict(p, smoke=False), "a")
        b = make(p, "b")
        self.assertEqual(snapshot(sim), snapshot(a))
        self.assertEqual(snapshot(original), snapshot(b))
        self.assertEqual(sim.scheduler.edits, a.scheduler.edits)
        self.assertTrue(sim.scheduler.edits)
        self.assertNotEqual(snapshot(original), snapshot(sim))
        cells = set()
        for u in sim.uavs:
            t = sim.scheduler.tasks[sim.scheduler.active_task[u.uid]]
            self.assertEqual(len(components(t.cells, sim.world.n)), 1)
            self.assertEqual(set().union(*(w.targets for w in u.waypoints)), t.cells)
            self.assertTrue(cells.isdisjoint(t.cells))
            cells.update(t.cells)
        self.assertEqual(cells, set(np.flatnonzero(sim.world.mask)))

        def wait(s):
            return next(r["mean"] for r in s.opening_log if r["name"] == s.selected)

        self.assertLessEqual(
            wait(sim.scheduler), max(240, wait(original.scheduler)) + 1e-7
        )
        self.assertEqual(b.scheduler.stats["initial_estimates"], 0)
        self.assertGreater(sim.scheduler.stats["initial_estimates"], 0)

    def test_fallback(self):
        p = case(2003, 3, 0)
        sim = make(p, model=OUT / "not-present.json")
        self.assertEqual(sim.scheduler.reason, "model_fallback")
        self.assertEqual(score(sim), score(make(p, "v22")))
        self.assertEqual(make(dict(p, fleet=8)).scheduler.reason, "unsupported")

    def test_replay(self):
        cfg = make(case(2003, 3, 0)).cfg
        cfg["sim"]["max_time_s"] = 30
        replay, _ = export_replay(cfg, 2003, "dynamic_v25", shape_index=3)
        validate_replay(replay)
        self.assertEqual(replay["algorithm"], "dynamic_v25")
        self.assertIn("duplicate_visits", replay["metrics"])

    def test_frozen_study(self):
        data = read()
        self.assertEqual(
            report(data["pairs"]), json.loads((OUT / "summary.json").read_bytes())
        )
        self.assertEqual(len(data["overlay"]), 130)
        row = data["pairs"][3]
        sim = make(row)
        y, meta = score(sim)
        self.assertTrue(all(row[k] == v for k, v in meta.items()))
        self.assertTrue(all(row["runs"]["v25"][k] == v for k, v in y.items()))
        self.assertGreater(sim.scheduler.stats["online_estimates"], 0)
        self.assertEqual(sim.scheduler.edits, row["runs"]["v25"]["edits"])
