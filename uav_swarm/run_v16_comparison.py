"""实验 10。沿用实验 07 主样本、实验 08 独立样本，禁止错配场景。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from export_case_study import CaseRecorder
from run_v15_comparison import config as v15_config, write, ROOT, Simulation, ComparisonRecorder
from run_comparison import load_config

OUT = ROOT / "experiments/exp10_paired"
VERSION = "v1.6.0"
FIXED = "480m"
SWITCHES = ("adaptive", "late_exit", "estimate_pauses", "separate_priority")
COUNTERS = ("issued", "assigned_cells", "big_tasks", "reviews", "exit_changes",
            "next_observed", "next_hits", "partial_handoffs", "full_handoffs", "pause_relays")


def config(fleet, smoke, pause, variant=VERSION, record=False):
    cfg = v15_config(fleet, smoke, pause)
    if variant == FIXED:
        cfg["dynamic_v5"]["survey"]["tile_cells"] = 24
        return cfg, "dynamic_v5"
    if variant == "v1.5.0":
        return cfg, "dynamic_v5"
    cfg["dynamic_v6"] = opt = load_config(
        ROOT / "configs/platform.yaml", ROOT / "configs/exp10_dynamic_v6.yaml")["dynamic_v6"]
    opt.update(verify_pause=pause, smoke_changes=cfg["dynamic_v5"]["smoke_changes"])
    opt["planning"]["record"] = record
    if variant == "off":
        opt["planning"].update(dict.fromkeys(SWITCHES, False))
    elif variant.startswith("without_") and variant[8:] in SWITCHES:
        opt["planning"][variant[8:]] = False
    elif variant != VERSION:
        raise ValueError(variant)
    return cfg, "dynamic_v6"


def opening_jobs(sim, estimate):
    result = []
    for u in sim.uavs:
        seq = sim.scheduler.active_task[u.uid]
        if seq is None:
            continue
        cells = sorted(sim.scheduler.tasks[seq].cells)
        result.append(dict(uid=u.uid, cells=cells, sweep=float(estimate.sweep_field[cells].sum()),
                           pause=float(estimate.pause_field[cells].sum())))
    return result


def run_one(p, variant, study=False, record=False):
    record = record or study
    cfg, policy = config(p["fleet"], p["smoke"], p["pause"], variant, record)
    rec = CaseRecorder() if study else ComparisonRecorder()
    sim = Simulation(cfg, p["seed"], policy, shape_index=p["shape"], recorder=rec)
    if study and p["pause"]:
        previous, name = config(p["fleet"], p["smoke"], p["pause"], "v1.5.0")
        old_rec = ComparisonRecorder()
        old = Simulation(previous, p["seed"], name, shape_index=p["shape"], recorder=old_rec)
        if old_rec.digest != rec.digest:
            raise ValueError("开局分工的场景不同")
        opening = {"v1.5.0":opening_jobs(old, sim.scheduler), VERSION:opening_jobs(sim, sim.scheduler)}
    sim.run()
    if (rec.digest != p["digest"] or rec.valid != p["valid"]
            or bool(p["pause"]) != sim.scheduler.verify_pause
            or p["smokeHistory"] != [list(e) for e in rec.smoke_history]):
        raise ValueError(f"场景错配 {p['seed']} {variant}")
    result = rec.result
    if policy == "dynamic_v6":
        result["planning"] = {k: sim.scheduler.stats[k] for k in COUNTERS}
    case = log = None
    if record:
        log = sim.scheduler.journal.export(sim)
        log.update(digest=rec.digest, shape=p["shape"], fleet=p["fleet"])
    if study:
        run = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
        run.update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full,
                   relays=sim.scheduler.relay_log)
        if p["pause"]:
            run["opening"] = opening
        run["exits"] = [dict(t_s=r["t"], uid=r["uav"], cells=r["cells"],
                             old=r["options"][0]["exit"], new=r["options"][r["choice"]]["exit"],
                             gain=r["gain_s"], progress=r["progress"],
                             hit=r.get("next", {}).get("hit"))
                        for r in log["decisions"] if r["kind"] == "exit" and r["choice"]]
        assert len(run["exits"]) == result["planning"]["exit_changes"]
        case = dict(version=VERSION, n=sim.world.n, grid=sim.world.grid, dt=sim.dt,
                    valid=rec.valid_ids.tolist(), digest=rec.digest, run=run)
    return result, case, log


def simulate(job):
    p, ablate = job
    if ablate:
        variants = [VERSION, FIXED, "off"] + [
            "without_" + k for k in SWITCHES if k != "estimate_pauses" or p["pause"]]
        results = {v: run_one(p, v)[0] for v in variants}
        return dict(runs={k: v["tFull"] for k, v in results.items()},
                    home={k: v["tHome"] for k, v in results.items()}), None, None
    study = p["seed"] == 2003 and p["fleet"] == 9 and p["smoke"] == p["pause"]
    result, case, log = run_one(p, VERSION, study, study)
    fixed = run_one(p, FIXED)[0]
    return dict(result=result, fixed=fixed), case, log


def inputs(folder, filename="runs.json"):
    return json.loads((ROOT / "experiments" / folder / filename).read_bytes())["pairs"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--ablate", action="store_true")
    parser.add_argument("--trace", type=int, help="只导出实验 07 某一种子在 9 架、加烟、停机时的决策")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if args.trace is not None:
        p, = (p for p in inputs("exp07_paired") if p["seed"] == args.trace
              and p["fleet"] == 9 and p["pause"] and p["smoke"])
        write(args.out, f"decisions_{args.trace}.json", run_one(p, VERSION, record=True)[2])
        return
    pairs = inputs("exp08_paired" if args.ablate else "exp07_paired")
    rows = [{k:v for k,v in p.items() if k != "runs"} for p in pairs]
    cases, fixed = {}, []
    if args.ablate:
        previous = inputs("exp09_paired", "ablation.json")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        batches = pool.map(simulate, [(p, args.ablate) for p in rows])
        for i, (data, case, log) in enumerate(batches):
            p = rows[i]
            if args.ablate:
                old = previous[i]
                if (p != {k:v for k,v in old.items() if k != "runs"}
                        or data["runs"]["off"] != old["runs"]["v1.5.0"]):
                    raise ValueError(f"全关未复现 v1.5 {i}")
            else:
                fixed.append(dict(p, result=data.pop("fixed")))
                if case:
                    cases[p["pause"]] = (case, log)
            p.update(data)
            if (i+1) % 8 == 0:
                print(f"{i+1}/{len(rows)}", flush=True)
    if args.ablate:
        write(args.out, "ablation.json", dict(version=VERSION, pairs=rows))
    else:
        write(args.out, "runs_v16.json", dict(version=VERSION, pairs=rows))
        write(args.out, "runs_fixed.json", dict(version=FIXED, pairs=fixed))
        write(args.out, "u2003_v16.json", cases[False][0])
        write(args.out, "u2003_pause.json", cases[True][0])
        write(args.out, "decisions_2003.json", cases[True][1])


if __name__ == "__main__":
    main()
