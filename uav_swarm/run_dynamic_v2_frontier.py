# -*- coding: utf-8 -*-
"""输出 dynamic_v2 不同派机数 K 的（预计/实际完工时间）前沿。

对每个 K 运行一局真实仿真（dispatch.initial_active_uavs=K，
max_dispatched_uavs=K，真正限制整局最多派 K 架），同时记录：
    - 初始全局匹配的预计值：工作价值总和、最大预计负载/完工时间；
    - 实际仿真值：raw 覆盖率、t_full（若达到目标）、mission_time、
      重复访问指标等。
不把 K 与完工时间合并成一个隐藏常数；结果写成 JSON 便于画前沿。
"""

import argparse
import copy
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent
CACHE = PROJECT_ROOT / "cache"
for _sub in ("tmp", "matplotlib", "pycache"):
    (CACHE / _sub).mkdir(parents=True, exist_ok=True)
os.environ.setdefault("TEMP", str(CACHE / "tmp"))
os.environ.setdefault("TMP", str(CACHE / "tmp"))
os.environ.setdefault("MPLCONFIGDIR", str(CACHE / "matplotlib"))
os.environ.setdefault("PYTHONPYCACHEPREFIX", str(CACHE / "pycache"))
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.config import load_config  # noqa: E402
from uavswarm.metrics import summarize  # noqa: E402
from uavswarm.sim import Simulation  # noqa: E402


def _parse_k(text):
    values = []
    for part in str(text).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            values.extend(range(int(a), int(b) + 1))
        else:
            values.append(int(part))
    return sorted(set(k for k in values if k >= 1))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="dynamic_v2 机队规模 K 的预计/实际完成时间前沿")
    parser.add_argument(
        "--config", default=str(ROOT / "configs" / "platform.yaml"))
    parser.add_argument(
        "--override", default=str(ROOT / "configs" / "exp05_dynamic_v2.yaml"))
    parser.add_argument("--seed", type=int, default=1000)
    parser.add_argument(
        "--k-values", default="1-12",
        help="逗号/连字符列表，如 1,2,4,8 或 1-12")
    parser.add_argument("--max-time", type=float, default=None)
    parser.add_argument("--area-m2", type=float, default=None)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    base_cfg = load_config(args.config, args.override)
    ks = _parse_k(args.k_values)
    rows = []
    for k in ks:
        cfg = copy.deepcopy(base_cfg)
        if args.max_time is not None:
            cfg["sim"]["max_time_s"] = float(args.max_time)
        if args.area_m2 is not None:
            cfg.setdefault("scenario", {})["area_m2"] = float(args.area_m2)
        d = cfg.setdefault("dynamic_v2", {})
        disp = d.setdefault("dispatch", {})
        disp["initial_active_uavs"] = int(k)
        disp["max_dispatched_uavs"] = int(k)
        sim = Simulation(cfg, int(args.seed), "dynamic_v2")
        first = sim.scheduler.last_match or {}
        predicted = {
            "predicted_total_work": round(float(first.get("total_weight", 0.0)), 6),
            "predicted_makespan_s": round(float(first.get("max_load_s", 0.0)), 3),
            "predicted_matched_regions": len(first.get("matched", [])),
        }
        sim.run()
        m = summarize(sim)
        rows.append({
            "k": int(k),
            **predicted,
            "actual_t_full": m.get("t_full"),
            "actual_mission_time_s": round(float(m["mission_time"]), 3),
            "raw_final": round(float(m["raw_final"]), 6),
            "completion_status": m.get("completion_status"),
            "uav_dispatched": int(
                sim.scheduler.stats.get("dispatched", 0)),
            "duplicate_visits": int(m.get("duplicate_visits", 0)),
            "repeated_cell_count": int(m.get("repeated_cell_count", 0)),
            "match_solves": int(m.get("match_solves", 0)),
        })
    payload = {
        "algorithm": "dynamic_v2",
        "seed": int(args.seed),
        "note": "K 为整局最多派出的 UAV 数；预计值为初始匹配模型的值，实际值为真实仿真值。",
        "frontier": rows,
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8")
    print("K  matched  pred_load_s  pred_work  t_full  mission_s  raw_final  dup")
    for row in rows:
        print(
            f"{row['k']:<2} {row['predicted_matched_regions']:>7} "
            f"{row['predicted_makespan_s']:>11.1f} "
            f"{row['predicted_total_work']:>9.2f} "
            f"{str(row['actual_t_full']):>7} "
            f"{row['actual_mission_time_s']:>10.1f} "
            f"{row['raw_final']:>9.4f} {row['duplicate_visits']:>5}")
    if args.out:
        print(f"out={Path(args.out).resolve()}")
    return payload


if __name__ == "__main__":
    main()
