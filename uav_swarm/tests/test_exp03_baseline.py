# -*- coding: utf-8 -*-
"""实验三 seed 1000 基线回归测试（unittest）。

对照 uav_swarm/experiments/exp03_region/data/runs.csv 中 seed=1000 的
region 与 nearest 两行，核对 AUC_c、最终确认人数、首确认时间 t_first
以及 t_all 的缺失/数值语义。AUC_c 与时间容差 1e-6（确定性基线应几乎
完全一致，容差只吸收浮点舍入差异），确认人数精确相等。

Simulation.step 迁移到 Mesa 时必须保留的时序：
1. 每步按机号 0..n-1 顺序逐架调用 u.update(dt, world, sim)；后更新的
   无人机能看到同一步内前面无人机造成的覆盖、揭示、确认与区域变化，
   不能并行更新或打乱同一步内的执行顺序。
2. 所有无人机更新完才 self.t += dt；核实完成写入 confirm_times、返航
   落地写 land_time 用的是推进前的 sim.t；坠机检查在推进之后，条件为
   t >= crash_time_s 且本局尚未触发。
3. 坠机用 sim.rng 从存活机组中抽一架标记 CRASHED 并释放区域；随后
   _check_stop 更新 mission_complete，无人机下一步才响应。
4. run() 的快照不强对齐 5 s 网格：nxt 从 record_every_s=5 开始，每步后
   t >= nxt 才 _record() 并 nxt += 5；由于 dt=2 s，seed 1000 的快照时刻
   为 0, 6, 10, 16, 20, ...，循环结束再记录一次末帧（末帧 t 可能重复）。

主要风险：Mesa 的调度器与随机数流容易改变同一步内的更新顺序和 sim.rng
的消费次序（地形生成、无人机初始位置、策略抽样、480 s 坠机抽样共用同一
numpy Generator），导致 AUC_c、首确认时间、t_all 及其缺失状态相对
runs.csv 漂移；适配层需显式固定机号顺序与随机数消费顺序。
"""

import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path

UAV_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = UAV_ROOT.parent
CACHE_ROOT = PROJECT_ROOT / "cache"
TMP_DIR = CACHE_ROOT / "tmp"
MPL_DIR = CACHE_ROOT / "matplotlib"
TMP_DIR.mkdir(parents=True, exist_ok=True)
MPL_DIR.mkdir(parents=True, exist_ok=True)
os.environ["TEMP"] = str(TMP_DIR)
os.environ["TMP"] = str(TMP_DIR)
os.environ["MPLCONFIGDIR"] = str(MPL_DIR)
tempfile.tempdir = None
sys.dont_write_bytecode = True

SRC_DIR = UAV_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from uavswarm.config import load_config  # noqa: E402
from uavswarm.metrics import summarize  # noqa: E402
from uavswarm.sim import Simulation  # noqa: E402

RUNS_CSV = UAV_ROOT / "experiments" / "exp03_region" / "data" / "runs.csv"
BASE_CFG = UAV_ROOT / "configs" / "platform.yaml"
OVERRIDE_CFG = UAV_ROOT / "configs" / "exp03_region.yaml"
SEED = 1000
AUC_TOL = 1e-6
TIME_TOL = 1e-6


class TestExp03Seed1000Baseline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config(str(BASE_CFG), str(OVERRIDE_CFG))

    @staticmethod
    def _row_from_csv(policy):
        with RUNS_CSV.open("r", encoding="utf-8-sig", newline="") as f:
            rows = [r for r in csv.DictReader(f)
                    if int(r["seed"]) == SEED and r["policy"] == policy]
        if len(rows) != 1:
            raise AssertionError(
                f"runs.csv 中 seed={SEED} policy={policy} 应恰有 1 行，实际 {len(rows)} 行")
        return rows[0]

    def _assert_matches_baseline(self, policy):
        row = self._row_from_csv(policy)
        sim = Simulation(self.cfg, SEED, policy).run()
        m = summarize(sim)

        self.assertEqual((m["seed"], m["policy"]), (SEED, policy))
        self.assertAlmostEqual(
            m["auc_c"], float(row["auc_c"]), delta=AUC_TOL,
            msg=f"{policy} AUC_c={m['auc_c']!r} 与 runs.csv={row['auc_c']}")
        self.assertEqual(
            m["confirmed"], int(row["confirmed"]),
            msg=f"{policy} confirmed={m['confirmed']} 与 runs.csv={row['confirmed']}")
        self.assertIsNotNone(m["t_first"], msg=f"{policy} 应有首确认时间")
        self.assertAlmostEqual(
            m["t_first"], float(row["t_first"]), delta=TIME_TOL,
            msg=f"{policy} t_first={m['t_first']!r} 与 runs.csv={row['t_first']}")
        if not row["t_all"].strip():
            self.assertIsNone(
                m["t_all"], msg=f"{policy} runs.csv 的 t_all 缺失，实际为 {m['t_all']!r}")
        else:
            self.assertIsNotNone(
                m["t_all"], msg=f"{policy} runs.csv 的 t_all={row['t_all']}，实际缺失")
            self.assertAlmostEqual(
                m["t_all"], float(row["t_all"]), delta=TIME_TOL,
                msg=f"{policy} t_all={m['t_all']!r} 与 runs.csv={row['t_all']}")
        return m

    def test_region_seed_1000_matches_exp03(self):
        m = self._assert_matches_baseline("region")
        self.assertEqual(m["confirmed"], 11)
        self.assertEqual(m["n_real"], 12)
        self.assertIsNone(m["t_all"])  # 11/12，未找齐，t_all 必须缺失

    def test_nearest_seed_1000_matches_exp03(self):
        m = self._assert_matches_baseline("nearest")
        self.assertEqual(m["confirmed"], 12)
        self.assertEqual(m["n_real"], 12)
        self.assertIsNotNone(m["t_all"])  # 12/12，t_all 必须为数值


if __name__ == "__main__":
    unittest.main()
