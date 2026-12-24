"""实验 16。全图可行性、工作守恒、预算求解与执行时序。"""

from itertools import permutations, product
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from run_v22_comparison import make, timing, Simulation, Timing, config
from uavswarm.dynamic_v3 import Plan, Start
from uavswarm.dynamic_v22 import DynamicV22Scheduler
from uavswarm.global_plan import (
    components,
    repair,
    partitions,
    boundary_options,
    Choice,
    choose_team,
)
from uavswarm.replay import export_replay, validate_replay

P = dict(seed=2003, shape=3, fleet=9, pause=False, smoke=False)


def edge(duration, wait):
    return Choice(Plan((), duration, duration, "test"), wait)


class TestGlobal(unittest.TestCase):
    def test_budget_and_infeasible(self):
        options = {
            (0, 0): [edge(10, 9), edge(15, 3)],
            (0, 1): [edge(12, 4)],
            (1, 0): [edge(12, 4)],
            (1, 1): [edge(9, 1)],
        }
        self.assertEqual(choose_team(2, options, 2, None).finish, 10)
        team = choose_team(2, options, 2, 4)
        self.assertEqual((team.mean, team.finish), (4, 12))
        best = choose_team(2, options, 2, 1)
        self.assertEqual((best.mean, best.finish, best.excess), (2, 15, 1))
        self.assertIsNone(choose_team(2, {(0, 0): [edge(12, 0)]}, 2, 3))

    def test_matches_exhaustive_on_three_aircraft(self):
        rng = np.random.default_rng(37)
        for _ in range(12):
            choices = {
                (i, j): [edge(*map(int, rng.integers(1, 30, 2))) for _ in range(3)]
                for i in range(3)
                for j in range(3)
            }
            for limit in (None, 4, 9, 15):

                def pair(group):
                    excess = (
                        0
                        if limit is None
                        else max(0, sum(c.wait for c in group) / 3 - limit)
                    )
                    return excess, max(c.plan.seconds for c in group)

                brute = min(
                    pair(group)
                    for perm in permutations(range(3))
                    for group in product(*(choices[i, j] for i, j in enumerate(perm)))
                )
                self.assertEqual(choose_team(3, choices, 3, limit).key[:2], brute)

    def test_connectivity_and_degenerate_maps(self):
        self.assertEqual(len(components([3, 4], 4)), 2)
        self.assertIsNone(repair([[0, 8]], 3))
        r = repair([[0, 1, 5], [2, 3, 4]], 6)
        self.assertEqual([a.tolist() for a in r], [[0, 1], [2, 3, 4, 5]])
        ids = np.arange(64)
        xy = np.column_stack(np.divmod(ids, 8))
        work = np.linspace(1, 3, 64)
        self.assertEqual(list(partitions(ids[:2], 8, xy, work, [(0, 0)] * 3)), [])
        for k in [1, 3, 5, 10]:
            plans = list(partitions(ids, 8, xy, work, [(0, 0)] * k))
            self.assertTrue(plans)
            for _, parts in plans:
                self.assertEqual(len(parts), k)
                self.assertTrue(all(len(components(a, 8)) == 1 for a in parts))
                np.testing.assert_array_equal(np.sort(np.concatenate(parts)), ids)

    def test_connected_boundary_does_not_detach_or_teleport(self):
        w = np.ones(64)
        self.assertFalse(list(boundary_options(range(16), range(32, 64), 8, w, 4, 2)))
        changes = list(boundary_options(range(40), range(40, 64), 8, w, 5, 2))
        self.assertTrue(changes)
        for x, y in changes:
            self.assertEqual(set(x) | set(y), set(range(64)))
            self.assertFalse(set(x) & set(y))
            for z in (x, y, set(y) - set(range(40, 64))):
                self.assertEqual(len(components(z, 8)), 1)

    def test_incomplete_scores(self):
        self.assertIsNone(timing(np.array([2, 4, -1]))["mean"])
        self.assertEqual(
            timing(np.arange(1, 11)), dict(mean=5.5, p90=9, last=10, missing=0)
        )

    def test_bad_options(self):
        for key, value in [
            ("budget_s", -1),
            ("budget_s", float("nan")),
            ("opening", "foo"),
        ]:
            with self.assertRaises(ValueError):
                DynamicV22Scheduler({"dynamic_v22": {"global_plan": {key: value}}})


class TestExecution(unittest.TestCase):
    def test_opening_and_no_future_smoke(self):
        sim = make(P, "b240")
        future = make(dict(P, smoke=True), "b240")
        fixed = make(P, "fixed")
        s = sim.scheduler
        self.assertTrue(s.selected)
        self.assertEqual(s.opening_log, future.scheduler.opening_log)
        self.assertEqual(len(s.tasks), 9)
        np.testing.assert_array_equal(s.cell_claimed, sim.world.mask.ravel())
        self.assertEqual(sum(t.remaining for t in s.tasks.values()), sim.recorder.valid)
        for u in sim.uavs:
            ids = s.tasks[s.active_task[u.uid]].cells
            self.assertEqual(len(components(ids, sim.world.n)), 1)
            self.assertEqual(set().union(*(w.targets for w in u.waypoints)), ids)
            self.assertEqual(u.waypoints, future.uavs[u.uid].waypoints)
            self.assertEqual(u.waypoints, fixed.uavs[u.uid].waypoints)
            self.assertIsNotNone(s._current(u, s.tasks[s.active_task[u.uid]]))
        for _ in range(44):
            sim.step()
        self.assertEqual(s.stats["boundary_reviews"], 0)
        sim.step()
        self.assertEqual(s.stats["boundary_reviews"], 1)

    def test_active_cap_and_battery_fallback(self):
        cfg = config(P)
        cfg["dynamic_v22"] = dict(
            cfg["dynamic_v9"], dispatch={"max_dispatched_uavs": 4}
        )
        sim = Simulation(cfg, 2003, "dynamic_v22", shape_index=3, recorder=Timing())
        self.assertEqual(len(sim.scheduler.dispatched_uids), 4)
        self.assertEqual(sum(u.state == "STANDBY" for u in sim.uavs), 5)
        cfg["platform"]["battery_wh"] = 15
        limited = Simulation(cfg, 2003, "dynamic_v22", shape_index=3, recorder=Timing())
        self.assertTrue(limited.scheduler.stats["global_fallback"])
        self.assertIsNone(limited.scheduler.selected)
        self.assertLess(limited.scheduler.cell_claimed.sum(), limited.recorder.valid)
        for u in limited.uavs:
            if u.waypoints:
                s = limited.scheduler
                est = s._forecast(u)
                self.assertTrue(s._safe(Start(u, (u.x, u.y)), est.delay, est.xy))

    def test_smoke_pause_and_end_to_end(self):
        sim = make(dict(P, smoke=True, pause=True), "b240")
        s = sim.scheduler
        while sim.t < 602:
            sim.step()
            if sim.t % 30 == 0:
                claimed = np.flatnonzero(s.cell_claimed)
                np.testing.assert_array_equal(
                    claimed, np.flatnonzero(sim.world.mask & ~sim.world.covered)
                )
                self.assertEqual(
                    len(claimed), sum(t.remaining for t in s.tasks.values())
                )
                for t in s.tasks.values():
                    self.assertTrue(np.all(s.cell_task_arr[list(t.cells)] == t.seq))
        self.assertGreater(s.stats["smoke_kept"], 0)
        self.assertGreater(s.stats["pauses"], 0)
        sim.run()
        r = sim.recorder
        self.assertEqual(s.seen_sum, r.first[r.high].sum())
        self.assertEqual(s.completion_time, r.t_full)
        self.assertIsNotNone(r.t_home)
        self.assertGreater(s.stats["boundary_moves"], 0)
        self.assertGreater(s.stats["priority_veto"], 0)
        self.assertEqual(s.finished_reviews, {0.95, 0.98})
        self.assertTrue(
            all(
                e["before"][0] > max(e["after"]) + s.margin
                for e in s.joint_log[: s.stats["boundary_moves"]]
            )
        )

    def test_same_assignment_without_hot_prefix(self):
        a = make(P, "b240")
        b = make(P, "same")
        self.assertEqual(a.scheduler.selected, b.scheduler.selected)
        self.assertEqual(
            [t.cells for t in a.scheduler.tasks.values()],
            [t.cells for t in b.scheduler.tasks.values()],
        )
        self.assertNotEqual(
            [u.waypoints for u in a.uavs], [u.waypoints for u in b.uavs]
        )
        self.assertEqual(
            next(
                o for o in b.scheduler.opening_log if o["name"] == b.scheduler.selected
            )["hot"],
            0,
        )

    def test_failure_and_platform_only_config(self):
        cfg = config(P)
        cfg["scenario"]["area_m2"] = 1200000
        cfg["sim"]["crash_time_s"] = 100
        sim = Simulation(cfg, 2003, "dynamic_v22", shape_index=3)
        sim.run()
        self.assertNotIn("dynamic_v22", cfg)
        self.assertEqual(sim.scheduler.stats["failures"], 1)
        self.assertEqual(sim.world.raw, 1)
        self.assertTrue(all(u.state in ("CRASHED", "LANDED") for u in sim.uavs))
        self.assertFalse(sim.scheduler.cell_claimed.any())

    def test_unsafe_smoke_release(self):
        sim = make(P, "b240")
        s = sim.scheduler
        with patch.object(s, "_safe", return_value=False):
            s.on_smoke_change(sim, sim.world.mask, "test")
        self.assertEqual(s.stats["released_for_smoke"], 9)
        self.assertTrue(all(t.owner is None for t in s.tasks.values()))
        self.assertEqual(s.cell_claimed.sum(), sim.recorder.valid)

    def test_replay_and_unfinished(self):
        cfg = config(P)
        cfg["dynamic_v22"] = dict(cfg["dynamic_v9"], global_plan=dict(budget_s=None))
        cfg["sim"]["max_time_s"] = 30
        doc, _ = export_replay(cfg, 2003, "dynamic_v22", shape_index=3)
        validate_replay(doc)
        self.assertEqual(doc["algorithm"], "dynamic_v22")
        self.assertFalse(doc["metrics"]["raw_complete"])
        self.assertIsNone(doc["metrics"]["t_full"])
        self.assertIn("duplicate_visits", doc["metrics"])
