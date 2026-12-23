"""复跑 Exp06，按地图、机数、烟雾与核实条件严格配对。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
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


def run_pair(case):
    shape, fleet, smoke, pause = case
    seed = 2000 + shape
    runs = {}
    fingerprint = None
    for version, (policy, filename) in VERSIONS.items():
        cfg = load_config(ROOT / "configs/platform.yaml", ROOT / "configs" / filename)
        cfg["scenario"]["n_uav"] = fleet
        cfg["platform"]["battery_wh"] = BATTERY_WH
        cfg["sim"].update(max_time_s=HORIZON_S, crash_time_s=HORIZON_S + 1,
                          record_every_s=HORIZON_S + 1)
        cfg[policy].update(verify_pause=pause, smoke_changes=[SMOKE] if smoke else [])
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
    parser.add_argument("--out", type=Path,
                        default=ROOT / "experiments/exp06_paired/runs.json")
    args = parser.parse_args()
    cases = list(product(range(16), [6, 9, 12], [False, True], [False, True]))
    pairs = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(run_pair, cases), 1):
            pairs.append(row)
            if i % 12 == 0:
                print(f"{i}/{len(cases)} paired cases", flush=True)
    for off, on in zip(pairs[::2], pairs[1::2]):
        if off["digest"] != on["digest"] or off["smokeHistory"] != on["smokeHistory"]:
            raise ValueError("开关核实停机改变了外生场景")
    meta = {
        "versions": list(VERSIONS), "sampleSeconds": SAMPLE_S, "horizon": HORIZON_S,
        "batteryWh": BATTERY_WH, "smokeChange": SMOKE,
        "columns": ["covered", "priority", "shared", "km", "pauses", "sent", "verified"],
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"meta": meta, "pairs": pairs}, ensure_ascii=False,
                                   separators=(",", ":"), allow_nan=False) + "\n",
                        encoding="utf-8")
    print(args.out)


if __name__ == "__main__":
    main()
