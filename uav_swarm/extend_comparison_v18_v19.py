"""补齐对比首页的分钟采样和逐步航迹，沿用实验 07 的 192 组条件。"""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor

from export_case_study import CaseRecorder
from run_v19_comparison import ROOT, Simulation, ComparisonRecorder, config

EXPERIMENTS = ROOT / "experiments"
FOLDERS = {8: "exp12_joint", 9: "exp13_finish"}


def key(p):
    return p["seed"], p["fleet"], p["smoke"], p["pause"]


def run_pair(p):
    cfg = config(p)
    study = p["fleet"] == 9 and (
        (p["seed"] == 2003 and p["smoke"] == p["pause"]) or
        (p["seed"] == 2004 and p["smoke"] and not p["pause"]))
    outputs = {}
    for number in FOLDERS:
        policy = f"dynamic_v{number}"
        rec = CaseRecorder() if study else ComparisonRecorder()
        sim = Simulation(cfg, p["seed"], policy, shape_index=p["shape"], recorder=rec)
        sim.run()
        if (rec.digest != p["digest"] or rec.valid != p["valid"]
                or sim.scheduler.verify_pause != p["pause"]
                or [list(e) for e in rec.smoke_history] != p["smokeHistory"]):
            raise ValueError(f"场景不一致 {key(p)} {policy}")
        case = None
        if study:
            run = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
            run.update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full,
                       relays=sim.scheduler.relay_log)
            case = dict(version=f"v1.{number}.0", n=sim.world.n, grid=sim.world.grid, dt=sim.dt,
                        valid=rec.valid_ids.tolist(), digest=rec.digest, run=run)
        outputs[number] = (rec.result, case)
    return outputs


def write(folder, name, data):
    path = EXPERIMENTS / folder / name
    path.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    pairs = json.loads((EXPERIMENTS / "exp07_paired/runs.json").read_bytes())["pairs"]
    rows = [{k: v for k, v in p.items() if k != "runs"} for p in pairs]
    if len(rows) != 192 or len({key(p) for p in rows}) != 192:
        raise ValueError("实验 07 缺少配对或有重复")
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = []
        for i, batch in enumerate(pool.map(run_pair, rows), 1):
            results.append(batch)
            if i % 8 == 0:
                print(f"{i}/{len(rows)}", flush=True)
    for number, folder in FOLDERS.items():
        archive = json.loads((EXPERIMENTS / folder / "runs.json").read_bytes())
        original = {key(p): p for p in archive["pairs"] if p.get("sample", "old") == "old"}
        if set(original) != {key(p) for p in rows}:
            raise ValueError(f"{folder} 主样本不一致")
        data = []
        cases = {}
        for p, batch in zip(rows, results):
            r, case = batch[number]
            old = original[key(p)]
            if old["digest"] != p["digest"] or old["smokeHistory"] != p["smokeHistory"]:
                raise ValueError(f"{folder} 场景不一致 {key(p)}")
            ref = old["runs"]["full"]
            if (r["tFull"], r["t95"], r["tHome"], r["samples"][-1][0]) != (
                    ref["full"], ref["t95"], ref["home"], ref["covered"]):
                raise ValueError(f"{folder} 与归档时间或覆盖格不一致 {key(p)}")
            data.append(dict(p, result=r))
            if case:
                prefix = "cross2004" if p["seed"] == 2004 else "u2003_pause" if p["pause"] else "u2003"
                cases[prefix] = case
        write(folder, f"runs_v1{number}.json", dict(version=f"v1.{number}.0", pairs=data))
        for prefix, case in cases.items():
            write(folder, f"{prefix}_v1{number}.json", case)


if __name__ == "__main__":
    main()
