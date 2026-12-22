# -*- coding: utf-8 -*-
"""动态协同调度 V1 回归测试（unittest）。

覆盖：同场景可复现、任务分配/释放一致性、核实暂停后重分配、
故障触发接力、少派机/STANDBY 备份、返航安全约束、防抖稳定机制，
以及旧基线策略仍可运行。所有临时目录指向仓库 cache/。
"""

import copy
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

UAV_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = UAV_ROOT.parent
CACHE_ROOT = PROJECT_ROOT / "cache"
for _sub in ("tmp", "matplotlib", "pycache"):
    (CACHE_ROOT / _sub).mkdir(parents=True, exist_ok=True)
os.environ["TEMP"] = str(CACHE_ROOT / "tmp")
os.environ["TMP"] = str(CACHE_ROOT / "tmp")
os.environ["MPLCONFIGDIR"] = str(CACHE_ROOT / "matplotlib")
os.environ["PYTHONPYCACHEPREFIX"] = str(CACHE_ROOT / "pycache")
tempfile.tempdir = None
sys.dont_write_bytecode = True

SRC_DIR = UAV_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from uavswarm.config import load_config  # noqa: E402
from uavswarm.metrics import summarize  # noqa: E402
from uavswarm.sim import Simulation  # noqa: E402

BASE_CFG = UAV_ROOT / "configs" / "platform.yaml"
OVERRIDE_CFG = UAV_ROOT / "configs" / "exp03_region.yaml"
_BASE = load_config(str(BASE_CFG), str(OVERRIDE_CFG))


def make_cfg(crash_time_s=99999.0, **dynamic):
    cfg = copy.deepcopy(_BASE)
    cfg["sim"]["crash_time_s"] = float(crash_time_s)
    cfg["dynamic"] = copy.deepcopy(dynamic)
    return cfg


class TestDynamicV1(unittest.TestCase):
    def test_dynamic_reproducible_same_scenario(self):
        cfg = make_cfg(crash_time_s=480.0, verify_pause=True)
        sim1 = Simulation(cfg, 1000, "dynamic").run()
        sim2 = Simulation(cfg, 1000, "dynamic").run()
        m1, m2 = summarize(sim1), summarize(sim2)
        for key in ("auc_c", "auc_cw", "cw_final", "raw_final", "confirmed",
                    "n_real", "t_first", "t_half", "t_all", "t90_cw",
                    "mission_time", "verify_time_total"):
            self.assertEqual(m1[key], m2[key], msg=f"{key} 不一致")
        self.assertEqual(sim1.events, sim2.events)
        self.assertEqual(sim1.scheduler.stats_dict(), sim2.scheduler.stats_dict())
        self.assertEqual(m1["raw_coverage_target"], 1.0)
        self.assertEqual(m1["raw_complete"], m2["raw_complete"])
        self.assertEqual(m1["t_full"], m2["t_full"])
        self.assertEqual(m1["completion_status"], m2["completion_status"])
        if not m1["raw_complete"]:
            self.assertIsNone(m1["t_full"])
            self.assertLess(m1["raw_final"], 1.0)
            self.assertFalse(any(e["type"] == "coverage_complete"
                                 for e in sim1.events))
        else:
            self.assertAlmostEqual(m1["raw_final"], 1.0)
            self.assertIsNotNone(m1["t_full"])
            self.assertTrue(any(e["type"] == "coverage_complete"
                                for e in sim1.events))

    def test_task_assignment_and_block_ownership_consistent(self):
        cfg = make_cfg(verify_pause=True)
        sim = Simulation(cfg, 1000, "dynamic")
        sched = sim.scheduler
        blocks = sim.blocks
        assigns0 = [e for e in sim.events
                    if e["type"] == "assignment" and e["t_s"] == 0.0]
        self.assertGreaterEqual(len(assigns0), 6)
        owned_unfinished = set(int(b) for b in np.flatnonzero(
            (blocks.owner >= 0) & (~blocks.done)))
        task_blocks = set()
        for task in sched.tasks.values():
            for b in task.blocks:
                b = int(b)
                self.assertFalse(blocks.done[b])
                self.assertIn(task.seq, sched.tasks_by_uav.get(task.owner, []))
                if task.owner is not None:
                    self.assertEqual(int(blocks.owner[b]), task.owner)
                    task_blocks.add(b)
        self.assertEqual(owned_unfinished, task_blocks)
        # 任务块不重叠，且每条 task 的 owner 归属一致
        seen_blocks = []
        for task in sched.tasks.values():
            seen_blocks.extend(int(b) for b in task.blocks)
        self.assertEqual(len(seen_blocks), len(set(seen_blocks)))

    def test_verify_pause_releases_and_reassigns_task(self):
        cfg = make_cfg(verify_pause=True)
        sim = Simulation(cfg, 1000, "dynamic").run()
        events = sim.events
        self.assertGreater(len([e for e in events if e["type"] == "pause"]), 0)
        reassigned = False
        for i, ev in enumerate(events):
            if ev["type"] != "pause":
                continue
            uid = ev["uav_id"]
            t = ev["t_s"]
            rels = [(j, e) for j, e in enumerate(events)
                    if e["type"] == "release" and e.get("uav_id") == uid
                    and abs(e["t_s"] - t) < 1e-6]
            self.assertTrue(rels, msg=f"pause 后缺少 release: {ev}")
            for j, rel in rels:
                tid = rel["task_id"]
                nxt = [e for e in events[j + 1:]
                       if e["t_s"] >= rel["t_s"]
                       and ((e["type"] == "assignment"
                             and e.get("task_id") == tid
                             and e.get("uav_id") != uid)
                            or (e["type"] == "handoff"
                                and e.get("task_id") == tid
                                and e.get("to_uav_id") != uid))]
                if nxt:
                    reassigned = True
        self.assertTrue(reassigned, "核实暂停释放的任务没有重分配给其他无人机")
        self.assertTrue(any(e["type"] == "resume" for e in events))
        self.assertTrue(any(e["type"] == "verification" for e in events))

    def test_failure_triggers_handoff_and_completion(self):
        cfg = make_cfg(crash_time_s=480.0, verify_pause=True)
        sim = Simulation(cfg, 1000, "dynamic").run()
        events = sim.events
        m = summarize(sim)
        fail_idx = [i for i, e in enumerate(events) if e["type"] == "failure"]
        self.assertEqual(len(fail_idx), 1)
        fi = fail_idx[0]
        failed = events[fi]["uav_id"]
        handoffs = [e for e in events[fi + 1:] if e["type"] == "handoff"
                    and e.get("from_uav_id") == failed]
        self.assertTrue(handoffs, "故障后没有 handoff 接力事件")
        for h in handoffs:
            self.assertNotEqual(h["to_uav_id"], failed)
            self.assertIn("task_id", h)
        if sim.mission_complete:
            self.assertTrue(m["raw_complete"])
            self.assertAlmostEqual(m["raw_final"], 1.0)
            self.assertIsNotNone(m["t_full"])
            self.assertTrue(any(e["type"] == "coverage_complete"
                                for e in events))
        else:
            self.assertFalse(m["raw_complete"])
            self.assertIsNone(m["t_full"])
            self.assertLess(m["raw_final"], 1.0)
            self.assertFalse(any(e["type"] == "coverage_complete"
                                 for e in events))
        self.assertEqual(sim.uavs[failed].state, "CRASHED")
        self.assertIsNone(sim.uavs[failed].land_time)
        for u in sim.uavs:
            if u.uid != failed:
                self.assertEqual(u.state, "LANDED")
                self.assertIsNotNone(u.land_time)

    def test_fewer_dispatched_uavs_with_standby_reserve(self):
        cfg = make_cfg(crash_time_s=480.0, verify_pause=True,
                       dispatch={"initial_active_uavs": 10})
        sim = Simulation(cfg, 1001, "dynamic")
        self.assertEqual(sum(1 for u in sim.uavs if u.state == "STANDBY"), 2)
        self.assertEqual(len([e for e in sim.events
                              if e["type"] == "assignment" and e["t_s"] == 0.0]), 10)
        sim.run()
        m = summarize(sim)
        stats = sim.scheduler.stats
        self.assertGreaterEqual(stats["dispatched"], 10)
        self.assertLessEqual(stats["dispatched"], 12)
        self.assertGreaterEqual(stats["handoffs"], 1)
        self.assertEqual(len([e for e in sim.events if e["type"] == "failure"]), 1)
        # 未派出的备份机不虚报搜索轨迹；全图完成时应在基地落地
        for u in sim.uavs:
            if u.uid not in sim.scheduler.dispatched_uids:
                if sim.mission_complete:
                    self.assertEqual(u.state, "LANDED")
                    self.assertIsNotNone(u.land_time)
                else:
                    self.assertIn(u.state, ("STANDBY", "LANDED"))
        if not m["raw_complete"]:
            self.assertIsNone(m["t_full"])
            self.assertLess(m["raw_final"], 1.0)
            self.assertFalse(any(e["type"] == "coverage_complete"
                                 for e in sim.events))

    def test_return_safety_constraint(self):
        # 1) 低余量时不派任务，并因安全余量提前 RTL，落地仍有电
        cfg = make_cfg(verify_pause=False,
                       **{"return": {"reserve_battery_frac": 0.25}})
        sim = Simulation(cfg, 1000, "dynamic")
        sched = sim.scheduler
        u = sim.uavs[0]
        need = sched.return_energy_wh(u.x, u.y)
        reserve = sched._reserve_wh(u)
        self.assertAlmostEqual(reserve, 0.25 * u.battery0)
        task = sched.tasks[sched.tasks_by_uav[0][0]]
        self.assertTrue(sched._safe_for_task(u, list(task.blocks), sim))
        u.battery = need + reserve - 0.05
        self.assertGreater(u.battery / u.battery0, 0.15)
        self.assertTrue(sched.needs_safety_return(u))
        self.assertFalse(sched._safe_for_task(u, list(task.blocks), sim))
        for _ in range(150):
            sim.step()
            if u.state == "LANDED":
                break
        self.assertEqual(u.state, "LANDED")
        self.assertIsNotNone(u.land_time)
        self.assertGreater(u.battery, 0.0)
        returns = [e for e in sim.events
                   if e["type"] == "return_start" and e.get("uav_id") == 0]
        self.assertTrue(returns)
        self.assertIn("reason=return_safety_margin", returns[0]["message"])
        releases = [e for e in sim.events
                    if e["type"] == "release" and e.get("uav_id") == 0]
        self.assertTrue(releases)

        # 2) 正常一局：全部安全落地，不出现耗尽电池坠地
        cfg2 = make_cfg(verify_pause=True)
        sim2 = Simulation(cfg2, 1000, "dynamic").run()
        m2 = summarize(sim2)
        for uav in sim2.uavs:
            self.assertEqual(uav.state, "LANDED")
            self.assertIsNotNone(uav.land_time)
            self.assertGreater(uav.battery, 0.0)
        self.assertFalse(any("battery_depleted" in e["message"]
                             for e in sim2.events if e["type"] == "landed"))
        if not m2["raw_complete"]:
            self.assertIsNone(m2["t_full"])
            self.assertLess(m2["raw_final"], 1.0)
            self.assertFalse(any(e["type"] == "coverage_complete"
                                 for e in sim2.events))

    def test_stability_anti_thrash(self):
        cfg = make_cfg(verify_pause=False)
        sim = Simulation(cfg, 1000, "dynamic")
        sched = sim.scheduler
        task = next(iter(sched.tasks.values()))
        task.switches = 0
        task.last_switch_t = sim.t - 100.0
        self.assertFalse(sched._should_switch(task, 10.0, 11.0, sim.t))
        self.assertTrue(sched._should_switch(task, 10.0, 12.0, sim.t))
        task.last_switch_t = sim.t - 10.0
        self.assertFalse(sched._should_switch(task, 10.0, 12.0, sim.t))
        task.last_switch_t = sim.t - 100.0
        task.switches = sched.max_task_switches
        self.assertFalse(sched._should_switch(task, 10.0, 12.0, sim.t))

        # 多次烟雾变化触发重规划，但每任务交接次数受上限约束
        cfg3 = make_cfg(
            verify_pause=False,
            smoke_changes=[
                {"t_s": 120, "fx": 0.4, "fy": 0.5, "radius_m": 600, "factor": 1.6},
                {"t_s": 240, "fx": 0.6, "fy": 0.45, "radius_m": 600, "factor": 1.4},
                {"t_s": 360, "fx": 0.5, "fy": 0.6, "radius_m": 500, "factor": 1.3},
            ])
        sim3 = Simulation(cfg3, 1000, "dynamic").run()
        smoke_events = [e for e in sim3.events if e["type"] == "smoke_change"]
        self.assertEqual(len(smoke_events), 3)
        self.assertEqual(sim3.scheduler.stats["smoke_changes"], 3)
        m3 = summarize(sim3)
        if not m3["raw_complete"]:
            self.assertIsNone(m3["t_full"])
            self.assertLess(m3["raw_final"], 1.0)
            self.assertFalse(any(e["type"] == "coverage_complete"
                                 for e in sim3.events))
        counts = Counter(e["task_id"] for e in sim3.events
                         if e["type"] == "handoff")
        for tid, count in counts.items():
            self.assertLessEqual(count, sim3.scheduler.max_task_switches,
                                 msg=f"任务 {tid} 切换过多")

    def test_raw_incomplete_never_emits_coverage_complete(self):
        # 1) 默认 5–8 km² 地图安全/资源受限未全图：即使旧 C_w 阈值已过也不得报完成
        cfg = make_cfg(verify_pause=False)
        sim = Simulation(cfg, 1000, "dynamic").run()
        m = summarize(sim)
        self.assertFalse(sim.mission_complete)
        self.assertEqual(m["raw_coverage_target"], 1.0)
        self.assertFalse(m["raw_complete"])
        self.assertIsNone(m["t_full"])
        self.assertLess(m["raw_final"], 1.0)
        self.assertGreaterEqual(m["cw_final"], 0.947)
        self.assertEqual(m["completion_status"],
                         "incomplete_safety_or_resource_limit")
        self.assertFalse(any(e["type"] == "coverage_complete"
                             for e in sim.events))
        for u in sim.uavs:
            self.assertEqual(u.state, "LANDED")
            self.assertIsNotNone(u.land_time)
            self.assertGreater(u.battery, 0.0)
        self.assertFalse(any(
            "battery_depleted" in e["message"]
            for e in sim.events if e["type"] == "landed"))

        # 2) 达到时间上限仍未全图：不得报完成，t_full 必须为空
        cfg2 = make_cfg(verify_pause=False)
        cfg2["sim"]["max_time_s"] = 120.0
        sim2 = Simulation(cfg2, 1000, "dynamic").run()
        m2 = summarize(sim2)
        self.assertFalse(sim2.mission_complete)
        self.assertFalse(m2["raw_complete"])
        self.assertIsNone(m2["t_full"])
        self.assertLess(m2["raw_final"], 1.0)
        self.assertEqual(m2["completion_status"], "incomplete_time_limit")
        self.assertFalse(any(e["type"] == "coverage_complete"
                             for e in sim2.events))

    def test_small_map_reaches_raw_100_percent_then_completes(self):
        cfg = make_cfg(verify_pause=True)
        cfg["scenario"]["area_m2"] = 1200000.0
        cfg["sim"]["max_time_s"] = 1500.0
        sim = Simulation(cfg, 1000, "dynamic").run()
        m = summarize(sim)
        self.assertTrue(sim.mission_complete)
        self.assertTrue(m["raw_complete"])
        self.assertEqual(m["raw_coverage_target"], 1.0)
        self.assertEqual(m["completion_status"], "complete")
        self.assertAlmostEqual(m["raw_final"], 1.0)
        self.assertEqual(
            int((sim.world.covered & sim.world.mask).sum()),
            int(sim.world.mask.sum()))
        self.assertIsNotNone(m["t_full"])
        self.assertGreater(sim.scheduler.stats["cleanup_tasks"], 0)
        evs = [e for e in sim.events if e["type"] == "coverage_complete"]
        self.assertEqual(len(evs), 1)
        self.assertAlmostEqual(evs[0]["t_s"], m["t_full"], delta=1e-6)
        self.assertIn("raw_coverage=100.00%", evs[0]["message"])
        self.assertIn("target=100.00%", evs[0]["message"])
        self.assertNotIn("stop_condition", evs[0]["message"])
        self.assertLessEqual(m["t_full"], m["mission_time"])
        for u in sim.uavs:
            self.assertEqual(u.state, "LANDED")
            self.assertIsNotNone(u.land_time)
            self.assertGreater(u.battery, 0.0)

    def test_legacy_baseline_policies_still_work(self):
        for policy in ("region", "nearest", "raster", "scanonly"):
            sim = Simulation(copy.deepcopy(_BASE), 1000, policy).run()
            m = summarize(sim)
            self.assertEqual(m["policy"], policy)
            self.assertIsNone(sim.scheduler)
            self.assertIsNone(sim.events)
            self.assertGreaterEqual(m["confirmed"], 0)


if __name__ == "__main__":
    unittest.main()
