"""复跑 Exp07，按地图、机数、烟雾与核实条件严格配对。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.comparison import (
    BATTERY_WH, HORIZON_S, SAMPLE_S, SMOKE, VERSIONS, ComparisonRecorder,
)
from uavswarm.config import load_config
from uavswarm.sim import Simulation


# 只在新种子上逐项改动一个选路参数。保留所有其他代价和仿真条件。
ABLATIONS = {
    "without_exit": {"exit_weight": 0},
    "fixed_direction": {"choose_direction": False},
    "without_forecast": {"lookahead_s": 0},
    "without_repeat": {"repeat_weight": 0},
    "sweep_holes": {"sparse_cells": 1},
}


def comparison_config(version, fleet, smoke, pause):
    policy, filename = VERSIONS[version]
    cfg = load_config(ROOT / "configs/platform.yaml", ROOT / "configs" / filename)
    cfg["scenario"]["n_uav"] = fleet
    cfg["platform"]["battery_wh"] = BATTERY_WH
    cfg["sim"].update(max_time_s=HORIZON_S, crash_time_s=HORIZON_S + 1,
                      record_every_s=HORIZON_S + 1)
    cfg[policy].update(verify_pause=pause, smoke_changes=[SMOKE] if smoke else [])
    return cfg, policy


def run_pair(case, seed_start=2000, ablate=False):
    shape, fleet, smoke, pause = case
    seed = seed_start + shape
    runs = {}
    fingerprint = None
    versions = list(VERSIONS) + (list(ABLATIONS) if ablate else [])
    for version in versions:
        base = "v1.3.0" if version in ABLATIONS else version
        cfg, policy = comparison_config(base, fleet, smoke, pause)
        if version in ABLATIONS:
            cfg[policy]["survey"].update(ABLATIONS[version])
        recorder = ComparisonRecorder()
        sim = Simulation(cfg, seed, policy, shape_index=shape, recorder=recorder).run()
        key = (recorder.digest, recorder.smoke_history, sim.scheduler.verify_pause)
        if (fingerprint is not None and key != fingerprint) or key[2] != pause:
            raise ValueError(f"{case} 环境或核实规则不一致")
        if len(recorder.smoke_history) != int(smoke):
            raise ValueError(f"{case} 烟雾计划未执行")
        fingerprint = key
        runs[version] = recorder.result
    return {
        "seed": seed, "shape": shape, "map": sim.terrain.shape_name,
        "fleet": fleet, "smoke": smoke, "pause": pause,
        "valid": recorder.valid, "high": int(recorder.high.sum()),
        "digest": recorder.digest, "smokeHistory": recorder.smoke_history,
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--holdout", action="store_true",
                        help="种子 3000–3015，9 架、动态烟雾、两种核实规则，附五种单因素消融")
    args = parser.parse_args()
    if args.holdout:
        cases = list(product(range(16), [9], [True], [False, True]))
        filename = "holdout.json"
    else:
        cases = list(product(range(16), [6, 9, 12], [False, True], [False, True]))
        filename = "runs.json"
    out = args.out or ROOT / "experiments/exp07_paired" / filename
    pairs = []
    run = partial(run_pair, seed_start=3000 if args.holdout else 2000, ablate=args.holdout)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(run, cases), 1):
            pairs.append(row)
            if i % 12 == 0:
                print(f"{i}/{len(cases)} paired cases", flush=True)
    for off, on in zip(pairs[::2], pairs[1::2]):
        if off["digest"] != on["digest"] or off["smokeHistory"] != on["smokeHistory"]:
            raise ValueError("开关核实停机改变了外生场景")
    meta = {
        "versions": list(pairs[0]["runs"]), "sampleSeconds": SAMPLE_S, "horizon": HORIZON_S,
        "batteryWh": BATTERY_WH, "smokeChange": SMOKE,
        "columns": ["covered", "priority", "shared", "km", "pauses", "sent", "verified",
                    "searchKm", "zeroKm", "reentered"],
    }
    if args.holdout:
        meta["ablations"] = ABLATIONS
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "pairs": pairs}, ensure_ascii=False,
                              separators=(",", ":"), allow_nan=False) + "\n",
                   encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
