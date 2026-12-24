"""换案机理、隔离验证、无未来信息、真实派出与存档复核。"""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analyze_v24 import report, validate, ablation_indices
from run_v22_comparison import make as previous
from run_v23_comparison import snapshot
from run_v23_data import branch, case, scenarios, score
from run_v24_data import OUT, extra, holdout, make
from uavswarm.replay import export_replay, validate_replay
from uavswarm.switch_model import DEFAULT, Model, decide, gate, load_model, paired

RULE = dict(gain=5, margin=0, slack=15)


def prediction(**overrides):
    result = dict(
        gain=35, gain_sd=5, mean=230, mean_sd=10, wait_change=11, wait_change_sd=4
    )
    result.update(overrides)
    return result


class TestSwitch(unittest.TestCase):
    def test_thresholds_and_fallback(self):
        self.assertEqual(gate(prediction(), RULE), "pass")
        self.assertEqual(gate(prediction(mean_sd=10.01), RULE), "budget")
        self.assertEqual(gate(prediction(wait_change_sd=4.1), RULE), "wait")
        self.assertEqual(gate(prediction(gain=34), RULE), "small_gain")
        self.assertEqual(gate(prediction(wait_change=-10, gain=8), RULE), "small_gain")
        self.assertEqual(decide([{}, prediction(gain=34)], RULE), (0, "retain"))
        # 原案预测等待超标不能强迫换案。并列时按等待、原顺序打破平局。
        self.assertEqual(
            decide([prediction(mean=300), prediction(mean=300)], RULE), (0, "retain")
        )
        a = prediction(wait_change=-10)
        self.assertEqual(decide([{}, prediction(), a, a], RULE), (2, "switch"))

    def test_splits_and_frozen_grid(self):
        groups = [list(scenarios(s)) for s in ("train", "valid", "test")] + [
            extra(),
            holdout(),
        ]
        unique = [{p["seed"] for p in g} for g in groups]
        self.assertEqual([len(s) for s in unique], [64, 32, 16, 128, 16])
        self.assertEqual(sum(map(len, unique)), len(set.union(*unique)))
        self.assertNotIn(2003, set.union(*unique))
        self.assertEqual(len({tuple(p.values()) for p in holdout()}), 64)
        training = json.loads((OUT / "training.json").read_bytes())
        self.assertEqual(training["selection"]["rule"], RULE)
        self.assertEqual(training["train"]["contrasts"], 1020)
        self.assertEqual(len(training["grid"]), 40)

    def test_finite_inputs_and_tree_checks(self):
        model = load_model()
        self.assertEqual(len(model.columns), 172)
        with self.assertRaises(ValueError):
            paired({"a": 1}, {"b": 1})
        with self.assertRaises(ValueError):
            model.predict([])
        with self.assertRaises(ValueError):
            model.predict(
                [{c: float("inf") for c in model.columns if not c.startswith("diff_")}]
            )
        obj = json.loads(DEFAULT.read_bytes())
        obj["trees"]["gain"][0][0] = [len(model.columns), 1, 0, 0]
        with self.assertRaises(ValueError):
            Model(obj)

    def test_real_switch_and_future_smoke(self):
        p = case(63000, 0, 1)
        sim = make(p)
        s = sim.scheduler
        other = make(dict(p, smoke=True)).scheduler
        self.assertEqual(s.reason, "switch")
        self.assertEqual(s.index, 3)
        self.assertEqual((s.index, s.scores), (other.index, other.scores))
        self.assertEqual([a.row for a in s.menu], [a.row for a in other.menu])
        row = s.menu[0].row
        self.assertEqual(len(row), 93)
        self.assertTrue(
            set(row).isdisjoint(("seed", "targets", "smoke_changes", "full", "breach"))
        )
        self.assertLessEqual(row["hot_near"], row["hot_far"] + 1e-4)
        self.assertEqual(s.scores[0]["gain"], 0)
        self.assertEqual(s.scores[0]["wait_change_sd"], 0)
        self.assertEqual(score(sim), score(branch(p, s.menu[s.index])))

    def test_missing_model_and_unsupported(self):
        p = case(63000, 0, 1)
        sim = make(p, model=OUT / "missing.json")
        self.assertEqual(sim.scheduler.reason, "model_unavailable:FileNotFoundError")
        self.assertEqual(snapshot(sim), snapshot(previous(p, "b240")))
        self.assertEqual(make(dict(p, fleet=8)).scheduler.reason, "v22")
        self.assertEqual(make(case(61023, 7, 3)).scheduler.reason, "no_global_plan")

    def test_replay(self):
        cfg = make(case(2003, 3, 0)).cfg
        cfg["sim"]["max_time_s"] = 30
        replay, _ = export_replay(cfg, 2003, "dynamic_v24", shape_index=3)
        validate_replay(replay)
        self.assertEqual(replay["algorithm"], "dynamic_v24")
        self.assertIn("duplicate_visits", replay["metrics"])

    def test_archive_and_counterfactual(self):
        data = json.loads((OUT / "runs.json").read_bytes())
        validate(data)
        self.assertEqual(report(data), json.loads((OUT / "summary.json").read_bytes()))
        p = data["pairs"][36]
        self.assertEqual(p["seed"], 66009)
        self.assertEqual(ablation_indices(p), [5, 1, 1, 0])
        # 不读取候选实测或区块真值也能重选。
        self.assertEqual(ablation_indices({"switch": p["switch"]}), [5, 1, 1, 0])
        p["switch"]["chosen"] = 1
        with self.assertRaises(ValueError):
            validate(data)
