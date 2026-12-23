"""运行 v1.3.0 / v1.4.0 同图配对实验。

本脚本不改实验 07 的正式数据，输出独立的 experiments/exp08_paired/runs.json。
"""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from uavswarm.comparison import ComparisonRecorder, SMOKE, scenario_digest
from uavswarm.config import load_config
from uavswarm.sim import Simulation

CONFIGS = {
    "v1.3.0": ROOT / "configs/exp07_dynamic_v3.yaml",
    "v1.4.0": ROOT / "configs/exp08_dynamic_v4.yaml",
}


def build(version, fleet, smoke, pause):
    cfg = load_config(ROOT / "configs/platform.yaml", CONFIGS[version])
    policy = "dynamic_v3" if version == "v1.3.0" else "dynamic_v4"
    cfg["scenario"]["n_uav"] = fleet
    cfg["platform"]["battery_wh"] = 500
    cfg["sim"].update(max_time_s=4200, crash_time_s=4201,
                      record_every_s=4201)
    cfg[policy].update(verify_pause=pause,
                       smoke_changes=[SMOKE] if smoke else [])
    return cfg, policy


def run_case(case, seed_start=4000):
    shape, fleet, smoke, pause = case
    seed = seed_start + shape
    runs = {}
    fingerprint = None
    for version in CONFIGS:
        cfg, policy = build(version, fleet, smoke, pause)
        recorder = ComparisonRecorder()
        sim = Simulation(cfg, seed, policy, shape_index=shape,
                         recorder=recorder).run()
        key = (recorder.digest, recorder.smoke_history, sim.scheduler.verify_pause)
        if fingerprint is not None and key != fingerprint:
            raise ValueError(f"配对环境不一致: {case} {version}")
        fingerprint = key
        runs[version] = recorder.result
    return {
        "seed": seed, "shape": shape, "map": sim.terrain.shape_name,
        "fleet": fleet, "smoke": smoke, "pause": pause,
        "valid": recorder.valid, "digest": recorder.digest,
        "smokeHistory": recorder.smoke_history, "runs": runs,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path,
                        default=ROOT / "experiments/exp08_paired/runs.json")
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args(argv)
    start = 5000 if args.holdout else 4000
    cases = list(product(range(16), [9], [True], [False, True]))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        pairs = list(pool.map(partial(run_case, seed_start=start), cases))
    payload = {
        "meta": {
            "versions": list(CONFIGS), "sampleSeconds": 60,
            "horizon": 4200, "batteryWh": 500,
            "smokeChange": SMOKE, "holdout": bool(args.holdout),
            "description": "v1.3.0 与 v1.4.0 同图配对，v1.4 仅启用单双行自适应扫掠",
        },
        "pairs": pairs,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False,
                                   separators=(",", ":")) + "\n",
                        encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
