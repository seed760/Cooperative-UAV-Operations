# -*- coding: utf-8 -*-
"""Replay JSON v1 契约与一致性测试（unittest）。

覆盖：导出器与真实仿真状态一致（覆盖增量、坐标、电量、事件）、
契约校验器正反例、可复现、导出器不影响旧基线指标、demo 回放合法。
"""

import copy
import json
import math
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
from uavswarm.replay import (  # noqa: E402
    ALLOWED_EVENT_TYPES, STATUS_MAP, ReplayValidationError,
    export_replay, validate_replay)
from uavswarm.sim import Simulation  # noqa: E402

BASE_CFG = UAV_ROOT / "configs" / "platform.yaml"
OVERRIDE_CFG = UAV_ROOT / "configs" / "exp03_region.yaml"
_BASE = load_config(str(BASE_CFG), str(OVERRIDE_CFG))
DOCS_DIR = PROJECT_ROOT / "docs"
DEMO_REPLAY_DIR = UAV_ROOT / "experiments" / "demo_dynamic_v1" / "replays"
EXAMPLE_PATH = DOCS_DIR / "replay_v1_example.json"


def make_cfg(crash_time_s=99999.0, **dynamic):
    cfg = copy.deepcopy(_BASE)
    cfg["sim"]["crash_time_s"] = float(crash_time_s)
    cfg["dynamic"] = copy.deepcopy(dynamic)
    return cfg


class TestReplayV1(unittest.TestCase):
    def test_replay_matches_real_sim_state(self):
        cfg = make_cfg(crash_time_s=480.0, verify_pause=True)
        doc, sim = export_replay(cfg, 1000, "dynamic",
                                 snapshot_every_s=80.0,
                                 label="consistency")
        validate_replay(doc)
        # 1) 增量覆盖累计等于仿真真实覆盖格集合
        cov = set()
        for snap in doc["snapshots"]:
            for cell in snap["coverage_added_cells"]:
                cov.add(tuple(cell))
        actual = set()
        for flat in np.flatnonzero(sim.world.covered & sim.world.mask):
            row, col = divmod(int(flat), sim.world.n)
            actual.add((col, row))
        self.assertEqual(cov, actual)
        # 2) 由回放覆盖重算 C_w 与 metrics 一致
        prior = sim.world.prior
        mass = sum(float(prior[y, x]) for x, y in cov)
        total = float(prior[sim.world.mask].sum())
        self.assertAlmostEqual(mass / total, doc["metrics"]["cw_final"],
                               delta=1e-6)
        self.assertEqual(len(cov), int(
            (sim.world.covered & sim.world.mask).sum()))
        metrics = doc["metrics"]
        self.assertEqual(metrics["raw_coverage_target"], 1.0)
        self.assertEqual(metrics["raw_cells_covered"], len(cov))
        self.assertEqual(metrics["valid_cells_total"],
                         int(sim.world.mask.sum()))
        self.assertAlmostEqual(metrics["raw_final"],
                               len(cov) / int(sim.world.mask.sum()), delta=1e-6)
        self.assertEqual(metrics["raw_complete"],
                         sim.scheduler.completion_time is not None)
        cov_events = [e for e in doc["events"]
                      if e["type"] == "coverage_complete"]
        if metrics["raw_complete"]:
            self.assertEqual(len(cov_events), 1)
            self.assertIsNotNone(metrics["t_full"])
            self.assertEqual(cov_events[0]["t_s"], metrics["t_full"])
            self.assertAlmostEqual(metrics["raw_final"], 1.0)
            self.assertEqual(metrics["completion_status"], "complete")
        else:
            self.assertEqual(len(cov_events), 0)
            self.assertIsNone(metrics["t_full"])
            self.assertLess(metrics["raw_final"], 1.0)
            self.assertTrue(metrics["completion_status"].startswith("incomplete_"))
        # 3) 末帧 UAV 位置/状态/电量来自真实仿真状态
        last = doc["snapshots"][-1]
        grid = sim.world.grid
        for uav in last["uavs"]:
            u = sim.uavs[uav["id"]]
            self.assertEqual(
                (uav["x"], uav["y"]),
                (int(math.floor(u.x / grid)), int(math.floor(u.y / grid))))
            self.assertEqual(uav["status"], STATUS_MAP[u.state])
            self.assertAlmostEqual(
                uav["battery_pct"],
                round(u.battery / u.battery0 * 100.0, 2), delta=0.02)
        # 4) 事件与仿真事件逐条一致（时间+类型+关键字段）
        self.assertEqual(len(doc["events"]), len(sim.events))
        for de, se in zip(doc["events"], sim.events):
            self.assertEqual(de["t_s"], se["t_s"])
            self.assertEqual(de["type"], se["type"])
            for key in ("uav_id", "task_id", "from_uav_id", "to_uav_id"):
                self.assertEqual(de.get(key), se.get(key))
        # 5) 世界几何与有效格
        self.assertEqual(doc["world"]["width_cells"], sim.world.n)
        self.assertEqual(doc["world"]["cell_size_m"], sim.world.grid)
        self.assertEqual(len(doc["world"]["valid_cells"]),
                         int(sim.world.mask.sum()))

    def test_replay_deterministic_same_scenario(self):
        cfg = make_cfg(verify_pause=True)
        doc1, _ = export_replay(cfg, 1000, "dynamic",
                                snapshot_every_s=120.0, label="repro")
        doc2, _ = export_replay(cfg, 1000, "dynamic",
                                snapshot_every_s=120.0, label="repro")
        self.assertEqual(json.dumps(doc1, ensure_ascii=False, sort_keys=True),
                         json.dumps(doc2, ensure_ascii=False, sort_keys=True))

    def test_recorder_does_not_change_baseline_metrics(self):
        cfg = copy.deepcopy(_BASE)
        plain = Simulation(cfg, 1000, "region").run()
        m_plain = summarize(plain)
        doc, recorded = export_replay(cfg, 1000, "region",
                                      snapshot_every_s=120.0, label="region")
        validate_replay(doc)
        m_rec = summarize(recorded)
        for key in ("auc_c", "auc_cw", "cw_final", "confirmed", "t_first",
                    "t_all", "t90_cw", "mission_time"):
            self.assertEqual(m_plain[key], m_rec[key],
                             msg=f"记录器改变了旧基线 {key}")
        self.assertNotIn("raw_complete", m_plain)
        self.assertNotIn("t_full", m_plain)
        self.assertEqual(doc["metrics"]["completion_status"],
                         "legacy_weighted_stop")

    def test_replay_small_map_full_completion_consistency(self):
        cfg = make_cfg(verify_pause=True)
        cfg["scenario"]["area_m2"] = 1200000.0
        cfg["sim"]["max_time_s"] = 1500.0
        doc, sim = export_replay(cfg, 1000, "dynamic",
                                 snapshot_every_s=80.0, label="small_full")
        validate_replay(doc)
        metrics = doc["metrics"]
        self.assertTrue(metrics["raw_complete"])
        self.assertEqual(metrics["completion_status"], "complete")
        self.assertEqual(metrics["raw_coverage_target"], 1.0)
        self.assertAlmostEqual(metrics["raw_final"], 1.0)
        self.assertIsNotNone(metrics["t_full"])
        self.assertEqual(metrics["raw_cells_covered"],
                         metrics["valid_cells_total"])
        cov_events = [e for e in doc["events"]
                      if e["type"] == "coverage_complete"]
        self.assertEqual(len(cov_events), 1)
        self.assertAlmostEqual(cov_events[0]["t_s"], metrics["t_full"],
                               delta=1e-6)
        self.assertIn("raw_coverage=100.00%", cov_events[0]["message"])
        valid = {tuple(c) for c in doc["world"]["valid_cells"]}
        covered = set()
        for snap in doc["snapshots"]:
            for cell in snap["coverage_added_cells"]:
                covered.add(tuple(cell))
        self.assertEqual(covered, valid)
        self.assertEqual(doc["snapshots"][-1]["task_owners"], [])

    def test_validator_accepts_docs_example_and_rejects_bad(self):
        self.assertTrue(EXAMPLE_PATH.exists(), f"缺少最小例子 {EXAMPLE_PATH}")
        doc = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        validate_replay(doc)
        # 缺失字段
        bad = copy.deepcopy(doc)
        del bad["scenario"]["seed"]
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        # 快照时间不严格递增
        bad = copy.deepcopy(doc)
        bad["snapshots"][1]["t_s"] = bad["snapshots"][0]["t_s"]
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        # 未知事件类型
        bad = copy.deepcopy(doc)
        bad["events"][0]["type"] = "teleport"
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        # 坐标越界
        bad = copy.deepcopy(doc)
        bad["snapshots"][0]["uavs"][0]["x"] = 999
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        # handoff 缺少字段
        bad = copy.deepcopy(doc)
        for ev in bad["events"]:
            if ev["type"] == "handoff":
                ev.pop("to_uav_id")
                break
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)
        # 事件时间乱序
        bad = copy.deepcopy(doc)
        bad["events"][0]["t_s"] = 999.0
        with self.assertRaises(ReplayValidationError):
            validate_replay(bad)

    def test_demo_replays_contract_and_event_coverage(self):
        files = sorted(DEMO_REPLAY_DIR.glob("*.json"))
        self.assertGreaterEqual(len(files), 3,
                                f"demo 回放不足 3 局: {DEMO_REPLAY_DIR}")
        manifest_path = DEMO_REPLAY_DIR.parent / "manifest.json"
        self.assertTrue(manifest_path.exists(), f"缺少 {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertTrue(manifest.get("demo_only"))
        self.assertEqual(len(manifest["demos"]), len(files))
        manifest_by_file = {
            Path(entry["file"]).name: entry for entry in manifest["demos"]}
        seen_types = set()
        complete_flags = []
        for path in files:
            doc = json.loads(path.read_text(encoding="utf-8"))
            validate_replay(doc)
            self.assertEqual(doc["schema_version"], 1)
            seen_types.update(e["type"] for e in doc["events"])
            self.assertGreater(len(doc["snapshots"]), 2)
            entry = manifest_by_file.get(path.name)
            self.assertIsNotNone(entry, f"manifest 缺少 {path.name}")
            m = doc["metrics"]
            cov_events = [e for e in doc["events"]
                          if e["type"] == "coverage_complete"]
            self.assertEqual(entry["full_map_completed"], m["raw_complete"])
            self.assertEqual(entry["completion_status"], m["completion_status"])
            self.assertEqual(entry["t_full"], m["t_full"])
            complete_flags.append(bool(m["raw_complete"]))
            if m["raw_complete"]:
                self.assertAlmostEqual(m["raw_final"], 1.0)
                self.assertIsNotNone(m["t_full"])
                self.assertEqual(len(cov_events), 1)
                self.assertEqual(cov_events[0]["t_s"], m["t_full"])
            else:
                self.assertLess(m["raw_final"], 1.0)
                self.assertIsNone(m["t_full"])
                self.assertEqual(len(cov_events), 0)
                self.assertTrue(m["completion_status"].startswith("incomplete_"))
        self.assertTrue(ALLOWED_EVENT_TYPES.issubset(seen_types),
                        f"demo 未覆盖事件类型: {ALLOWED_EVENT_TYPES - seen_types}")
        self.assertTrue(any(complete_flags), "demo 中应至少有一局全图完成")
        self.assertTrue(any(not flag for flag in complete_flags),
                        "demo 中应如实保留未完成局")


if __name__ == "__main__":
    unittest.main()
