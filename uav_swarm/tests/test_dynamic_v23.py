"""实验 17。分组、开局、风险门槛、回退与冻结模型回归。"""

from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_v23_data import OUT, branch, case, make, scenarios, score
from run_v22_comparison import make as previous
from run_v23_comparison import frozen, snapshot
from uavswarm.dynamic_v23 import verify
from uavswarm.opening_model import Model, decide, load_model, DEFAULT
from uavswarm.replay import export_replay, validate_replay

P = case(2003, 3, 0)


def prediction(t, r=0.1, mean=200, tail=120):
    return dict(full=t, breach=r, mean=mean, tail=tail, shared=0.1, repeat=0.2)


class TestOpening(unittest.TestCase):
    def test_split(self):
        seeds = []
        for split, count in zip(("train", "valid", "test"), (64, 32, 16)):
            rows = list(scenarios(split))
            ids = {p["seed"] for p in rows}
            self.assertEqual(len(ids), count)
            self.assertTrue(all(not (old & ids) for old in seeds))
            seeds.append(ids)
            self.assertNotIn(2003, ids)
        self.assertEqual(len(rows), 64)
        for seed in seeds[-1]:
            self.assertEqual(
                len({(p["pause"], p["smoke"]) for p in rows if p["seed"] == seed}), 4
            )

    def test_archive_and_smoke_pairs(self):
        from analyze_v23 import validate, diagnostic, summarize

        archive = json.loads((OUT / "runs.json").read_bytes())
        validate(archive)
        summary = json.loads((OUT / "summary.json").read_bytes())
        self.assertEqual(diagnostic(archive["pairs"]), summary["diagnostic"])
        self.assertEqual(summarize(archive["pairs"]), summary["all"])
        archive["pairs"][0]["runs"]["v23"]["home"] = None
        with self.assertRaises(ValueError):
            validate(archive)

    def test_risk_and_gain(self):
        rule = dict(risk=0.3, gain=15)
        a = prediction(1000)
        self.assertEqual(
            decide([a, prediction(800, 0.31), prediction(700, mean=241)], rule),
            (0, "retain"),
        )
        self.assertEqual(decide([a, prediction(990)], rule), (0, "small_gain"))
        self.assertEqual(
            decide([a, prediction(960), prediction(964, tail=100)], rule), (2, "faster")
        )
        self.assertEqual(decide([prediction(900, 0.4), a], rule), (1, "priority"))
        self.assertEqual(
            decide([prediction(800, 0.5), prediction(700, 0.4)], rule), (0, "no_pass")
        )
        self.assertEqual(decide([a, a], rule), (0, "retain"))

    def test_frozen_and_invalid(self):
        self.assertTrue(frozen())
        m = load_model()
        self.assertTrue(len(m.columns) == 81)
        with self.assertRaises(ValueError):
            m.predict([{"seed": 0}])
        with self.assertRaises(ValueError):
            m.predict([dict.fromkeys(m.columns, float("nan"))])
        obj = json.loads(DEFAULT.read_bytes())
        obj["trees"]["full"] = [[len(m.columns), 1, 2, 3]]
        with self.assertRaises(ValueError):
            Model(obj)

    def test_future_smoke_and_baseline(self):
        base = previous(P, "b240")
        sim = make(P, "collect")
        self.assertEqual(snapshot(base), snapshot(sim))
        self.assertEqual(
            [u.waypoints for u in base.uavs], [u.waypoints for u in sim.uavs]
        )
        future = make(dict(P, smoke=True), "collect")

        def rows(sim):
            return [a.row for a in sim.scheduler.menu]

        self.assertEqual(rows(sim), rows(future))
        self.assertTrue(
            set(rows(sim)[0]).isdisjoint(
                ("seed", "smoke_changes", "targets", "full", "breach")
            )
        )
        self.assertEqual(score(base), score(sim))

    def test_energy_and_coverage_veto(self):
        sim = make(P, "collect")
        s = sim.scheduler
        from uavswarm.dynamic_v3 import Start

        starts = [Start(u, (u.x, u.y)) for u in sim.uavs]
        a = s.menu[0]
        with self.assertRaises(ValueError):
            verify(s, starts, replace(a, parts=[a.parts[1]] + a.parts[1:]))
        with (
            patch.object(s, "_safe", return_value=False),
            self.assertRaises(ValueError),
        ):
            verify(s, starts, a)

    def test_branch_is_live_choice(self):
        p = case(2003, 3, 3)
        sim = make(p)
        s = sim.scheduler
        self.assertTrue(s.scores)
        self.assertEqual(s.budget, 240)
        self.assertEqual(s.index, load_model().choose([a.row for a in s.menu])[0])
        self.assertEqual(score(sim), score(branch(p, s.menu[s.index])))

    def test_missing_artifact_and_unsupported_fleet(self):
        sim = make(P, model=OUT / "absent.json")
        self.assertEqual(sim.scheduler.reason, "model_unavailable:FileNotFoundError")
        self.assertEqual(snapshot(previous(P, "b240")), snapshot(sim))
        smaller = make(dict(P, fleet=8))
        self.assertEqual(smaller.scheduler.reason, "v22")
        self.assertFalse(smaller.scheduler.scores)

    def test_no_opening(self):
        p = case(61023, 7, 3)
        sim = make(p)
        self.assertEqual(sim.scheduler.reason, "no_global_plan")
        self.assertEqual(sim.scheduler.stats["global_fallback"], 1)
        self.assertEqual(snapshot(previous(p, "b240")), snapshot(sim))

    def test_replay(self):
        cfg = make(P).cfg
        cfg["sim"]["max_time_s"] = 30
        doc, _ = export_replay(cfg, 2003, "dynamic_v23", shape_index=3)
        validate_replay(doc)
        self.assertEqual(doc["algorithm"], "dynamic_v23")
        self.assertIsNone(doc["metrics"]["t_full"])
        self.assertIn("duplicate_visits", doc["metrics"])
