"""在实验 07 的 192 组公共场景补跑 v1.5，或在实验 08 上逐项关闭机制。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from export_case_study import CaseRecorder
from run_comparison import (BATTERY_WH, HORIZON_S, ROOT, SMOKE, ComparisonRecorder,
                            Simulation, load_config)

VERSION = "v1.5.0"
OUT = ROOT / "experiments/exp09_paired"
COUNTERS = ("partial_handoffs", "full_handoffs", "pause_waits", "pause_relays",
            "projected_routes", "changed_exits", "share_checks")
SWITCHES = ("share_work", "pause_decision", "next_area")


def config(fleet, smoke, pause, disable=None):
    cfg = load_config(ROOT / "configs/platform.yaml", ROOT / "configs/exp09_dynamic_v5.yaml")
    cfg["scenario"]["n_uav"] = fleet
    cfg["platform"]["battery_wh"] = BATTERY_WH
    cfg["sim"].update(max_time_s=HORIZON_S, crash_time_s=HORIZON_S + 1,
                      record_every_s=HORIZON_S + 1)
    cfg["dynamic_v5"].update(verify_pause=pause, smoke_changes=[SMOKE] if smoke else [])
    if disable:
        cfg["dynamic_v5"]["coordination"][disable] = False
    return cfg


def simulate(job):
    p, disable = job
    cfg = config(p["fleet"], p["smoke"], p["pause"], disable)
    fixed = p["seed"] == 2003 and p["fleet"] == 9 and not p["pause"] and not p["smoke"]
    rec = CaseRecorder() if fixed else ComparisonRecorder()
    sim = Simulation(cfg, p["seed"], "dynamic_v5", shape_index=p["shape"], recorder=rec).run()
    observed = dict(digest=rec.digest, smokeHistory=[list(e) for e in rec.smoke_history],
                    pause=sim.scheduler.verify_pause, valid=rec.valid, high=int(rec.high.sum()),
                    map=sim.terrain.shape_name, fleet=len(sim.uavs))
    for k, v in observed.items():
        if k in p and p[k] != v:
            raise ValueError(f"配对不一致 {p['seed']} {k}")
    result = rec.result
    result["coordination"] = {k: sim.scheduler.stats[k] for k in COUNTERS}
    replay = None
    if fixed:
        run = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
        run.update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full)
        replay = dict(version=VERSION, n=sim.world.n, grid=sim.world.grid, dt=sim.dt,
                      valid=rec.valid_ids.tolist(), digest=rec.digest, run=run)
    return result, replay


def write(folder, name, data):
    (folder / name).write_text(json.dumps(data, allow_nan=False, separators=(",", ":"))
                               + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--ablate", action="store_true")
    args = parser.parse_args()
    dataset = "exp08_paired" if args.ablate else "exp07_paired"
    pairs = json.loads((ROOT / "experiments" / dataset / "runs.json").read_bytes())["pairs"]
    rows = [{k: v for k, v in pair.items() if k != "runs"} for pair in pairs]
    jobs = [(i, key) for i, p in enumerate(rows) for key in
            ([None, *SWITCHES] if args.ablate else [None])
            if key != "pause_decision" or p["pause"]]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = pool.map(simulate, [(rows[i].copy(), k) for i, k in jobs])
        cases = []
        for n, ((i, key), (result, replay)) in enumerate(zip(jobs, results), 1):
            if args.ablate:
                if "runs" not in rows[i]:
                    rows[i]["runs"] = {"v1.4.0": pairs[i]["runs"]["v1.4.0"]["tFull"]}
                rows[i]["runs"]["without_" + key if key else VERSION] = result["tFull"]
            else:
                rows[i]["result"] = result
                if replay:
                    cases.append(replay)
            if n % 16 == 0:
                print(f"{n}/{len(jobs)}", flush=True)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.ablate:
        write(args.out, "ablation.json", dict(version=VERSION, pairs=rows))
    else:
        case, = cases
        write(args.out, "u2003_v15.json", case)
        write(args.out, "runs_v15.json", dict(version=VERSION, pairs=rows))


if __name__ == "__main__":
    main()
