"""动态策略共用实验的判分、干扰与回归。"""

import json
from itertools import product
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from uavswarm.comparison import (
    ComparisonRecorder, Footprints, SMOKE, VERSIONS, all_home, scenario_digest,
)
from uavswarm.config import load_config
from uavswarm.sim import Simulation


def scenario(version, pause=True, recorder=None, horizon=180):
    policy, filename = VERSIONS[version]
    cfg = load_config(ROOT / "configs/platform.yaml", ROOT / "configs" / filename)
    cfg["platform"]["battery_wh"] = 500
    cfg["sim"].update(max_time_s=horizon, crash_time_s=9999)
    cfg["scenario"].update(n_uav=12, area_m2=2400000)
    cfg[policy].update(verify_pause=pause, smoke_changes=[dict(SMOKE, t_s=60)])
    return Simulation(cfg, 2000, policy, shape_index=0, recorder=recorder)


class ComparisonTest(unittest.TestCase):
    def test_overlap_counts_distinct_aircraft_once(self):
        footprints = Footprints((4, 4))
        hit = np.array([[True, True], [False, True]])
        for _ in range(10):
            footprints.observe(0, 1, 1, hit)
        self.assertFalse(footprints.shared.any())
        footprints.observe(2, 1, 2, hit)
        self.assertEqual(int(footprints.shared.sum()), 1)
        self.assertTrue(footprints.shared[1, 2])
        footprints.observe(3, 1, 2, hit)
        self.assertEqual(int(footprints.shared.sum()), 3)
        self.assertEqual(footprints.first[2, 1], -1)

    def test_home_requires_all_dispatched_to_return_normally(self):
        drone = lambda state, reason: SimpleNamespace(state=state, landing_reason=reason)
        sim = SimpleNamespace(scheduler=SimpleNamespace(dispatched_uids={0, 1}),
                              uavs=[drone("LANDED", "rtl"), None, drone("STANDBY", None)])
        for state, reason in [("RTL", None), ("CRASHED", None),
                              ("LANDED", "battery_depleted")]:
            sim.uavs[1] = drone(state, reason)
            self.assertFalse(all_home(sim))
        sim.uavs[1] = drone("LANDED", "rtl")
        self.assertTrue(all_home(sim))
        sim.scheduler.dispatched_uids.clear()
        self.assertFalse(all_home(sim))

    def test_12_aircraft_seed_2000_matching_and_shared_smoke(self):
        # 此场景之前在初始匹配的增广路径回溯中陷入死循环。
        a, b, c = [scenario(v, recorder=ComparisonRecorder()) for v in VERSIONS]
        self.assertEqual(a.recorder.digest, c.recorder.digest)
        c.run()
        self.assertEqual(a.recorder.digest, b.recorder.digest)
        self.assertEqual(len(b.scheduler.last_match["matched"]), 12)
        before = a.world.smoke.copy()
        a.run()
        b.run()
        self.assertFalse(np.array_equal(before, a.world.smoke))
        np.testing.assert_array_equal(a.world.smoke, b.world.smoke)
        self.assertEqual(a.recorder.smoke_history, b.recorder.smoke_history)
        self.assertEqual(a.recorder.smoke_history, c.recorder.smoke_history)
        self.assertEqual(a.recorder.smoke_history[0][0], 60)
        self.assertEqual(a.recorder.digest, scenario_digest(scenario("v1.1.0", False)))
        for sim in (a, b, c):
            result = sim.recorder.result
            self.assertIsNone(result["tFull"])
            self.assertIsNone(result["tHome"])
            self.assertEqual(len(result["samples"]), 4)
            self.assertEqual(result["samples"][-1][0], int(sim.world.covered.sum()))

    def test_observer_does_not_change_results_or_random_state(self):
        for version in VERSIONS:
            a = scenario(version, recorder=ComparisonRecorder()).run()
            b = scenario(version).run()
            np.testing.assert_array_equal(a.world.covered, b.world.covered)
            self.assertEqual(a.events, b.events)
            self.assertEqual(a.rng.bit_generator.state, b.rng.bit_generator.state)
            self.assertEqual([u.distance for u in a.uavs], [u.distance for u in b.uavs])

    def test_one_footprint_with_two_targets(self):
        for version, pause in product(VERSIONS, (False, True)):
            with self.subTest(version=version, pause=pause):
                sim = scenario(version, pause)
                u = sim.uavs[0]
                found = list(sim.world.candidates[:2])
                sim.world.mark_covered = lambda _: (found, np.empty(0, dtype=int))
                u.update(sim.dt, sim.world, sim)
                if pause:
                    self.assertEqual(u.pending_checks, found[1:])
                    for _ in range(150):
                        if all(c.verified for c in found):
                            break
                        sim.t += sim.dt
                        u.update(sim.dt, sim.world, sim)
                self.assertEqual(u.n_verified, 2)
                self.assertTrue(all(c.verified for c in found))
                self.assertEqual(sim.scheduler.stats["pauses"], 2 if pause else 0)

    def test_published_pairs(self):
        data = json.loads((ROOT / "experiments/exp07_paired/runs.json").read_text(
            encoding="utf-8"))
        rows = data["pairs"]
        keys = {(p["shape"], p["fleet"], p["smoke"], p["pause"]) for p in rows}
        self.assertEqual(len(rows), len(keys))
        self.assertEqual(keys, set(product(range(16), [6, 9, 12], [0, 1], [0, 1])))
        inputs, initial = {}, {}
        for p in rows:
            self.assertEqual(list(p["runs"]), list(VERSIONS))
            key = p["shape"], p["fleet"], p["smoke"]
            env = (p["digest"], p["smokeHistory"])
            self.assertEqual(inputs.setdefault(key, env), env)
            for name, run in p["runs"].items():
                samples = run["samples"]
                pre_smoke = (p["shape"], p["fleet"], p["pause"], name)
                # 烟雾在第 600 秒的观察结束后才变，不能提前泄露计划。
                self.assertEqual(initial.setdefault(pre_smoke, samples[:11]), samples[:11])
                self.assertEqual(samples[-1][5], p["fleet"])
                self.assertEqual(samples[-1][0] == p["valid"], run["tFull"] is not None)
                self.assertEqual(len(samples), (run["end"] + 59) // 60 + 1)
                if not p["pause"]:
                    self.assertEqual(samples[-1][4], 0)
                for covered, priority, shared, km, _, _, _, search, zero, revisit in samples:
                    self.assertLessEqual(priority, p["high"])
                    self.assertLessEqual(shared, covered)
                    self.assertLessEqual(covered, p["valid"])
                    self.assertLessEqual(revisit, covered)
                    self.assertLessEqual(zero, search)
                    self.assertLessEqual(search, km + .001)
                if run["tFull"] is not None:
                    self.assertLessEqual(run["t95"], run["tFull"])
                    if run["tHome"] is not None:
                        self.assertGreaterEqual(run["tHome"], run["tFull"])
                    if name in ("v1.2.0", "v1.3.0"):
                        counts = run["tailMatches"]
                        self.assertLessEqual(counts["oneToOne"], counts["oneAircraft"])
                        self.assertLessEqual(counts["oneAircraft"], counts["total"])

    def test_legacy_runs_reproduced(self):
        def read(n):
            file = ROOT / f"experiments/exp0{n}_paired/runs.json"
            return json.loads(file.read_bytes())["pairs"]

        for old, new in zip(read(6), read(7)):
            for run in old["runs"]:
                current = new["runs"][run]
                current["samples"] = [row[:7] for row in current["samples"]]
            new["runs"].pop("v1.3.0")
            self.assertEqual(new, old)

    def test_holdout_is_separate_and_paired(self):
        folder = ROOT / "experiments/exp07_paired"
        document = json.loads((folder / "holdout.json").read_bytes())
        meta, rows = document["meta"], document["pairs"]
        self.assertEqual(meta["versions"], list(VERSIONS) + list(meta["ablations"]))
        self.assertEqual(len(meta["ablations"]), 5)
        self.assertTrue(all(len(change) == 1 for change in meta["ablations"].values()))
        self.assertEqual(len(rows), 32)
        self.assertEqual({(p["seed"], p["pause"]) for p in rows},
                         set(product(range(3000, 3016), [False, True])))
        scenes = {}
        for pair in rows:
            seed = pair["seed"]
            self.assertEqual(pair["shape"], seed - 3000)
            self.assertEqual(pair["fleet"], 9)
            self.assertTrue(pair["smoke"])
            self.assertEqual(pair["smokeHistory"][0][0], 600)
            key = (pair["digest"], pair["smokeHistory"])
            self.assertEqual(scenes.setdefault(seed, key), key)
            self.assertEqual(list(pair["runs"]), meta["versions"])
            for run in pair["runs"].values():
                self.assertEqual(run["tFull"] is not None,
                                 run["samples"][-1][0] == pair["valid"])
                if not pair["pause"]:
                    self.assertEqual(run["samples"][-1][4], 0)

    def test_same_aircraft_reentry_excludes_continuous_contact(self):
        f = Footprints((1, 2), 2)
        hit = np.array([[True]])
        f.observe(0, 0, 0, hit)
        f.observe(1, 0, 0, hit)
        f.observe(0, 0, 0, hit)
        self.assertFalse(f.reentered.any())
        f.observe(0, 0, 1, hit)
        f.observe(0, 0, 0, hit)
        self.assertEqual(f.reentered.tolist(), [[True, False]])
        self.assertTrue(f.shared[0, 0])


if __name__ == "__main__":
    unittest.main()
