# -*- coding: utf-8 -*-
"""dynamic_v2 调度器、滚动重规划、访问计数与 Replay 兼容测试（unittest）。

覆盖：工厂/配置入口与可复现、初始化全队批量匹配不重复分配、安全
不可行边与安全落地、核实暂停释放重配、故障后释放/再分配、周期重规划
不改派已有任务、烟雾变化只释放受影响任务、逐有效格访问重复计数精确性、
旧模式不产生访问字段，以及 Replay v2 可选增量字段与 v1 校验兼容。
"""

import copy
import json
import os
import sys
import tempfile
import unittest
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
from uavswarm.policy import make_policy  # noqa: E402
from uavswarm.replay import (  # noqa: E402
    ReplayValidationError, export_replay, validate_replay,
)
from uavswarm.sim import Simulation  # noqa: E402

BASE_CFG = UAV_ROOT / "configs" / "platform.yaml"
OVERRIDE_CFG = UAV_ROOT / "configs" / "exp05_dynamic_v2.yaml"
_BASE = load_config(str(BASE_CFG), str(OVERRIDE_CFG))


def _deep_merge(base, over):
    out = copy.deepcopy(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def make_cfg(max_time_s=None, crash_time_s=99999.0, area_m2=None, **v2):
    cfg = copy.deepcopy(_BASE)
    cfg["sim"]["crash_time_s"] = float(crash_time_s)
    if max_time_s is not None:
        cfg["sim"]["max_time_s"] = float(max_time_s)
    if area_m2 is not None:
        cfg["scenario"]["area_m2"] = float(area_m2)
    cfg["dynamic_v2"] = _deep_merge(cfg.get("dynamic_v2", {}), v2)
    return cfg


class TestDynamicV2Scheduler(unittest.TestCase):
    def test_factory_entry_and_reproducible(self):
        cfg = make_cfg(max_time_s=160.0, crash_time_s=99999.0,
                       verify_pause=True)
        sched = make_policy("dynamic_v2", cfg)
        self.assertEqual(sched.name, "dynamic_v2")
        sim1 = Simulation(copy.deepcopy(cfg), 1000, "dynamic_v2").run()
        sim2 = Simulation(copy.deepcopy(cfg), 1000, "dynamic_v2").run()
        self.assertEqual(sim1.policy_name, "dynamic_v2")
        self.assertIsNotNone(sim1.scheduler)
        self.assertIsInstance(sim1.events, list)
        self.assertGreater(len(sim1.events), 0)
        m1, m2 = summarize(sim1), summarize(sim2)
        for key in ("auc_c", "auc_cw", "cw_final", "raw_final",
                    "mission_time", "confirmed", "match_solves",
                    "matched_edges", "total_cell_visits",
                    "visited_cell_count", "repeated_cell_count",
                    "duplicate_visits", "duplicate_visit_ratio",
                    "completion_status", "t_full"):
            self.assertEqual(m1[key], m2[key], msg=f"{key} 不一致")
        self.assertEqual(sim1.events, sim2.events)
        self.assertEqual(sim1.scheduler.stats, sim2.scheduler.stats)
        # 旧策略仍可经工厂构造且不产生 dynamic 调度器
        legacy = make_policy("region", cfg)
        self.assertEqual(legacy.name, "region")

    def test_init_global_assignment_no_duplicate_and_safe(self):
        cfg = make_cfg(verify_pause=True)
        sim = Simulation(cfg, 1000, "dynamic_v2")
        sched = sim.scheduler
        blocks = sim.blocks
        self.assertEqual(sched.stats["match_solves"], 1)
        self.assertIsNotNone(sched.last_match)
        self.assertEqual(sched.last_match["trigger"], "init")
        matched = sched.last_match["matched"]
        self.assertGreaterEqual(len(matched), 6)
        uav_ids = [m["uav_id"] for m in matched]
        region_ids = [m["region_id"] for m in matched]
        self.assertEqual(len(uav_ids), len(set(uav_ids)),
                         "同一架 UAV 被匹配到多个新工作区")
        self.assertEqual(len(region_ids), len(set(region_ids)),
                         "同一候选工作区被分配给多架 UAV")
        # 每架 UAV 初始化最多一个任务
        for uid, seqs in sched.tasks_by_uav.items():
            self.assertLessEqual(len(seqs), 1,
                                 f"uav {uid} 初始拥有多个任务: {seqs}")
        owned_unfinished = set(int(b) for b in np.flatnonzero(
            (blocks.owner >= 0) & (~blocks.done)))
        task_blocks = set()
        seen_blocks = []
        for task in sched.tasks.values():
            for b in task.blocks:
                b = int(b)
                self.assertFalse(blocks.done[b])
                self.assertIn(task.seq, sched.tasks_by_uav.get(task.owner, []))
                self.assertEqual(int(blocks.owner[b]), task.owner)
                task_blocks.add(b)
                seen_blocks.append(b)
        self.assertEqual(owned_unfinished, task_blocks)
        self.assertEqual(len(seen_blocks), len(set(seen_blocks)),
                         "任务块集合出现重叠")
        # 初始 assignment 事件数等于匹配边数
        assigns0 = [e for e in sim.events
                    if e["type"] == "assignment" and e["t_s"] == 0.0]
        self.assertEqual(len(assigns0), len(matched))

    def test_safety_infeasible_edge_and_safe_landing(self):
        cfg = make_cfg(max_time_s=2100.0, crash_time_s=99999.0,
                       verify_pause=False,
                       **{"return": {"reserve_battery_frac": 0.25}})
        sim = Simulation(cfg, 1000, "dynamic_v2")
        sched = sim.scheduler
        u = sim.uavs[0]
        seq = sched.tasks_by_uav[0][0]
        task = sched.tasks[seq]
        meta = sched._block_meta(list(task.blocks))
        self.assertTrue(sched._block_meta_safe(u, meta))
        u.battery = (sched.return_energy_wh(u.x, u.y)
                     + sched._reserve_wh(u) - 0.05)
        self.assertFalse(sched._block_meta_safe(u, meta))
        # 与 V1 的安全函数判定一致（同一套返航+储备硬约束）
        self.assertFalse(sched._safe_for_task(u, list(task.blocks), sim))
        # 释放后重配：电池余量不足的 uav0 不应再被匹配到任务
        sched.release_uav(u, sim, "test_low_battery")
        self.assertNotIn(u.uid, [m["uav_id"]
                                 for m in (sched.last_match or {}).get(
                                     "matched", [])])
        sim.run()
        for uav in sim.uavs:
            self.assertIn(uav.state, ("LANDED", "CRASHED"))
            if uav.state == "LANDED":
                self.assertIsNotNone(uav.land_time)
                self.assertGreater(uav.battery, 0.0)
        self.assertFalse(any(
            "battery_depleted" in e["message"]
            for e in sim.events if e["type"] == "landed"))

    def test_verify_pause_releases_and_reassigns_v2(self):
        cfg = make_cfg(max_time_s=320.0, crash_time_s=99999.0,
                       verify_pause=True)
        sim = Simulation(cfg, 1000, "dynamic_v2").run()
        events = sim.events
        self.assertGreater(
            len([e for e in events if e["type"] == "pause"]), 0)
        reassigned = False
        for i, ev in enumerate(events):
            if ev["type"] != "pause":
                continue
            uid = ev["uav_id"]
            rels = [e for e in events[:i]
                    if e["type"] == "release"
                    and e.get("uav_id") == uid
                    and abs(e["t_s"] - ev["t_s"]) < 1e-6]
            self.assertTrue(rels, msg=f"pause 缺少同刻 release: {ev}")
            for rel in rels:
                tid = rel["task_id"]
                later = [e for e in events[i:]
                         if e["t_s"] >= rel["t_s"]
                         and e.get("task_id") == tid
                         and e["type"] in ("assignment", "handoff")
                         and (e.get("uav_id", e.get("to_uav_id")) != uid)]
                if later:
                    reassigned = True
        self.assertTrue(reassigned, "核实暂停释放的任务没有重分配给其他无人机")
        self.assertTrue(any(e["type"] == "resume" for e in events))
        self.assertTrue(any(e["type"] == "verification" for e in events))

    def test_failure_releases_and_reassigns_task_v2(self):
        cfg = make_cfg(max_time_s=2100.0, crash_time_s=100.0,
                       verify_pause=False)
        sim = Simulation(cfg, 1000, "dynamic_v2").run()
        events = sim.events
        fail_idx = [i for i, e in enumerate(events)
                    if e["type"] == "failure"]
        self.assertEqual(len(fail_idx), 1)
        fi = fail_idx[0]
        failed = events[fi]["uav_id"]
        self.assertEqual(sim.uavs[failed].state, "CRASHED")
        self.assertIsNone(sim.uavs[failed].land_time)
        releases = [e for e in events[fi + 1:]
                    if e["type"] == "release" and e.get("uav_id") == failed]
        handoffs = [e for e in events[fi + 1:]
                    if e["type"] == "handoff"
                    and e.get("from_uav_id") == failed]
        affected_tids = {e["task_id"] for e in releases + handoffs}
        self.assertTrue(affected_tids, "故障机没有释放/移交受影响任务")
        # 受影响任务随后被其他 UAV 接管（assignment 或 handoff 均可）
        later = [e for e in events[fi + 1:]
                 if e["type"] in ("assignment", "handoff")
                 and e.get("task_id") in affected_tids
                 and e.get("uav_id", e.get("to_uav_id")) != failed]
        self.assertTrue(later, "故障释放的受影响任务未被重配给其他无人机")
        after_failed = [e for e in events[fi + 1:]
                        if e["type"] in ("assignment", "handoff")
                        and (e.get("uav_id") == failed
                             or e.get("to_uav_id") == failed)]
        self.assertFalse(after_failed, "故障后不应再给失效 UAV 分配任务")
        for u in sim.uavs:
            if u.uid != failed:
                self.assertEqual(u.state, "LANDED")
                self.assertIsNotNone(u.land_time)
                self.assertGreater(u.battery, 0.0)

    def test_periodic_replan_does_not_churn_existing_tasks(self):
        cfg = make_cfg(max_time_s=140.0, crash_time_s=99999.0,
                       verify_pause=False, replan_period_s=20.0)
        sim = Simulation(cfg, 1000, "dynamic_v2")
        sched = sim.scheduler
        initial = {seq: task.owner for seq, task in sched.tasks.items()
                   if task.owner is not None}
        self.assertGreaterEqual(len(initial), 6)
        for _ in range(70):
            if sim.t >= 140.0:
                break
            sim.step()
            for seq, owner in initial.items():
                task = sched.tasks.get(seq)
                if task is not None and task.owner is not None:
                    self.assertEqual(
                        task.owner, owner,
                        msg=f"周期重规划改派了仍存在的任务 {task.tid}")
        self.assertGreaterEqual(sched.stats["replans"], 5)
        self.assertEqual(sched.stats["handoffs"], 0)
        self.assertEqual(sched.stats["switches"], 0)
        # 归属无重复：每个任务唯一 owner，每个 block 的 owner 与任务一致
        for task in sched.tasks.values():
            if task.owner is not None:
                self.assertIn(task.seq,
                              sched.tasks_by_uav.get(task.owner, []))
        self.assertFalse(any(e["type"] == "handoff" for e in sim.events))

    def test_smoke_change_releases_only_affected_tasks(self):
        cfg = make_cfg(max_time_s=120.0, crash_time_s=99999.0,
                       verify_pause=False)
        probe = Simulation(copy.deepcopy(cfg), 1000, "dynamic_v2")
        target = None
        for task in probe.scheduler.tasks.values():
            if task.owner is not None and task.kind == "blocks" \
                    and task.remaining:
                target = task
                break
        self.assertIsNotNone(target)
        b = sorted(target.blocks)[0]
        cx, cy = float(probe.blocks.xy[b, 0]), float(probe.blocks.xy[b, 1])
        radius = 120.0
        world = probe.world
        xs = (np.arange(world.n) + 0.5) * world.grid
        ys = (np.arange(world.n) + 0.5) * world.grid
        region = world.mask & (
            (xs[None, :] - cx) ** 2
            + (ys[:, None] - cy) ** 2 <= radius * radius)
        expected_affected = {
            t.tid for t in probe.scheduler.tasks.values()
            if t.owner is not None and t.remaining
            and probe.scheduler._task_overlaps_region(t, region)}
        initial = {t.tid: t.owner for t in probe.scheduler.tasks.values()
                   if t.owner is not None and t.remaining}
        unaffected = set(initial) - expected_affected
        self.assertIn(target.tid, expected_affected)
        self.assertTrue(unaffected, "测试场景应至少有一个不受烟雾影响的任务")
        cfg["dynamic_v2"]["smoke_changes"] = [{
            "t_s": 20.0, "x": cx, "y": cy,
            "radius_m": radius, "factor": 1.6,
        }]
        sim = Simulation(cfg, 1000, "dynamic_v2")
        sched = sim.scheduler
        for _ in range(15):  # 到 t=30
            sim.step()
        self.assertEqual(sched.stats["smoke_changes"], 1)
        smoke_ev = [e for e in sim.events if e["type"] == "smoke_change"]
        self.assertEqual(len(smoke_ev), 1)
        self.assertIn(
            f"affected_tasks={len(expected_affected)}",
            smoke_ev[0]["message"])
        smoke_releases = [
            e for e in sim.events
            if e["type"] == "release" and abs(e["t_s"] - 20.0) < 1e-6
            and "smoke_affected" in e["message"]]
        self.assertEqual({e["task_id"] for e in smoke_releases},
                         expected_affected)
        self.assertEqual(sched.stats["released_for_smoke"],
                         len(expected_affected))
        # 未受影响的已存在任务不应被烟雾事件释放或改派
        released_unaffected = [
            e for e in sim.events if e["type"] == "release"
            and e.get("task_id") in unaffected
            and abs(e["t_s"] - 20.0) < 1e-6]
        self.assertEqual(released_unaffected, [])
        for tid in unaffected:
            task = next((t for t in sched.tasks.values()
                         if t.tid == tid), None)
            if task is not None and task.owner is not None:
                self.assertEqual(task.owner, initial[tid])
        # 受影响任务被重新分配（assignment 或 handoff 均可）
        reassigned = [e for e in sim.events
                      if e["type"] in ("assignment", "handoff")
                      and e.get("task_id") in expected_affected
                      and e["t_s"] >= 20.0]
        self.assertTrue(reassigned)

    def test_visit_tracking_exact_and_old_modes_unchanged(self):
        cfg = make_cfg(max_time_s=120.0, crash_time_s=99999.0,
                       verify_pause=False)
        sim = Simulation(cfg, 1000, "dynamic_v2")
        world = sim.world
        self.assertIsNotNone(world.visit_counts)
        # 直接对同一位置调用两次 mark_covered：第二次全部是重复访问
        world.covered[:] = False
        world.visit_counts[:] = 0
        world.visit_step_samples = 0
        u = sim.uavs[0]
        valid_flat = np.flatnonzero(world.mask.ravel())
        f = int(valid_flat[len(valid_flat) // 2])
        row, col = divmod(f, world.n)
        u.x = (col + 0.5) * world.grid
        u.y = (row + 0.5) * world.grid
        world.covered[:] = False
        _, new1 = world.mark_covered(u)
        hit_n = int(len(new1))
        self.assertGreater(hit_n, 0)
        self.assertEqual(int(world.visit_counts.sum()), hit_n)
        self.assertEqual(int((world.visit_counts >= 2).sum()), 0)
        found2, new2 = world.mark_covered(u)
        self.assertEqual((found2, len(new2)), ([], 0))
        self.assertEqual(int(world.visit_counts.sum()), 2 * hit_n)
        self.assertEqual(int(world.visit_counts.sum()) - hit_n, hit_n)
        self.assertEqual(int((world.visit_counts >= 2).sum()), hit_n)
        self.assertEqual(world.visit_step_samples, 2)

        # 正常跑一段：scheduler 的冗余统计与 world.visit_counts 精确一致
        sim.run()
        vm = sim.scheduler.visit_metrics()
        counts = world.visit_counts.ravel()[world.mask.ravel()]
        total = int(counts.sum())
        visited = int((counts > 0).sum())
        repeated = int((counts >= 2).sum())
        self.assertEqual(vm["total_cell_visits"], total)
        self.assertEqual(vm["visited_cell_count"], visited)
        self.assertEqual(vm["first_coverage_cells"], visited)
        self.assertEqual(vm["repeated_cell_count"], repeated)
        self.assertEqual(vm["duplicate_visits"], total - visited)
        self.assertGreater(vm["duplicate_visits"], 0)
        self.assertGreater(vm["repeated_cell_count"], 0)
        m = summarize(sim)
        for key in ("total_cell_visits", "visited_cell_count",
                    "first_coverage_cells", "repeated_cell_count",
                    "duplicate_visits"):
            self.assertEqual(m[key], vm[key])

        # 旧模式（dynamic V1 / region）不开启访问计数，输出不出现新字段
        cfg_old = make_cfg(max_time_s=60.0, crash_time_s=99999.0)
        old_dyn = Simulation(copy.deepcopy(cfg_old), 1000, "dynamic")
        old_reg = Simulation(copy.deepcopy(cfg_old), 1000, "region")
        self.assertIsNone(old_dyn.world.visit_counts)
        self.assertIsNone(old_reg.world.visit_counts)
        self.assertNotIn("duplicate_visits", summarize(old_dyn))
        self.assertNotIn("duplicate_visits", summarize(old_reg))

    def test_replay_v2_visit_fields_and_v1_compatibility(self):
        cfg = make_cfg(max_time_s=240.0, crash_time_s=99999.0,
                       verify_pause=True)
        doc, sim = export_replay(
            cfg, 1000, "dynamic_v2", snapshot_every_s=60.0,
            label="v2_visit_replay")
        validate_replay(doc)
        self.assertEqual(doc["algorithm"], "dynamic_v2")
        self.assertEqual(doc["scenario"]["assignment_rule"],
                         "global_batch_matching_lexicographic")
        self.assertEqual(doc["scenario"]["visit_counting"],
                         "sim_step_effective_cells")
        self.assertGreater(len(doc["snapshots"]), 2)
        # 稀疏快照（60 s）与仿真步（2 s）不同；visit_added 是逐步累计后
        # 按快照区间增量导出，求和必须精确等于仿真逐格访问次数。
        self.assertTrue(all("visit_added" in s
                            for s in doc["snapshots"]))
        summed = {}
        for snap in doc["snapshots"]:
            for x, y, count in snap["visit_added"]:
                self.assertGreater(count, 0)
                summed[(x, y)] = summed.get((x, y), 0) + int(count)
        n = int(sim.world.n)
        actual = {}
        for flat in np.flatnonzero(sim.world.visit_counts.ravel() > 0):
            flat = int(flat)
            x, y = flat % n, flat // n
            if sim.world.mask[y, x]:
                actual[(x, y)] = int(sim.world.visit_counts.ravel()[flat])
        self.assertEqual(summed, actual)
        vm = sim.scheduler.visit_metrics()
        for key in ("total_cell_visits", "visited_cell_count",
                    "first_coverage_cells", "repeated_cell_count",
                    "duplicate_visits"):
            self.assertEqual(doc["metrics"][key], vm[key])
        self.assertAlmostEqual(
            doc["metrics"]["duplicate_visit_ratio"],
            vm["duplicate_visit_ratio"], delta=1e-6)
        # v1 回放中已有的覆盖增量/事件契约仍成立
        cov = set()
        for snap in doc["snapshots"]:
            for cell in snap["coverage_added_cells"]:
                cov.add(tuple(cell))
        actual_cov = {
            (int(f) % n, int(f) // n)
            for f in np.flatnonzero(sim.world.covered & sim.world.mask)}
        self.assertEqual(cov, actual_cov)
        self.assertIsNotNone(doc["metrics"]["match_solves"])
        # 旧 dynamic V1 导出保持不变：无 visit_added、无新冗余指标
        cfg_old = make_cfg(max_time_s=140.0, crash_time_s=99999.0,
                           verify_pause=True)
        cfg_old["dynamic"] = {"verify_pause": True}
        old_doc, _old_sim = export_replay(
            cfg_old, 1000, "dynamic", snapshot_every_s=40.0,
            label="v1_compat")
        validate_replay(old_doc)
        self.assertEqual(old_doc["algorithm"], "dynamic_v1")
        self.assertFalse(any("visit_added" in s
                             for s in old_doc["snapshots"]))
        self.assertNotIn("duplicate_visits", old_doc["metrics"])
        # 校验器拒绝畸形 visit_added
        bad = copy.deepcopy(doc)
        for snap in bad["snapshots"]:
            if snap["visit_added"]:
                snap["visit_added"][0][2] = 0
                break
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        bad2 = copy.deepcopy(doc)
        for snap in bad2["snapshots"]:
            if snap["visit_added"]:
                snap["visit_added"][0][0] = 999999
                break
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad2)

    def test_small_map_completes_with_safety_and_no_false_complete(self):
        cfg = make_cfg(max_time_s=1500.0, crash_time_s=99999.0,
                       area_m2=1200000.0, verify_pause=True)
        cfg["dynamic_v2"]["completion"] = {"raw_coverage_target": 1.0}
        sim = Simulation(cfg, 1000, "dynamic_v2").run()
        m = summarize(sim)
        self.assertTrue(sim.mission_complete)
        self.assertTrue(m["raw_complete"])
        self.assertEqual(m["completion_status"], "complete")
        self.assertAlmostEqual(m["raw_final"], 1.0)
        self.assertIsNotNone(m["t_full"])
        evs = [e for e in sim.events if e["type"] == "coverage_complete"]
        self.assertEqual(len(evs), 1)
        self.assertAlmostEqual(evs[0]["t_s"], m["t_full"], delta=1e-6)
        self.assertIn("raw_coverage=100.00%", evs[0]["message"])
        self.assertGreaterEqual(sim.scheduler.stats["match_solves"], 2)
        self.assertGreater(m["duplicate_visits"], 0)
        for u in sim.uavs:
            if u.state == "LANDED":
                self.assertIsNotNone(u.land_time)
                self.assertGreater(u.battery, 0.0)
        self.assertFalse(any(
            "battery_depleted" in e["message"]
            for e in sim.events if e["type"] == "landed"))


if __name__ == "__main__":
    unittest.main()
