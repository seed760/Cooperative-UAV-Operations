"""补跑实验 07 的 v1.4.0 及固定案例，不改写前三版的实验记录。"""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json

from export_case_study import CaseRecorder
from run_v14_comparison import ROOT, ComparisonRecorder, Simulation, build

FOLDER = ROOT / "experiments/exp07_paired"
VERSION = "v1.4.0"
FIELDS = ("seed", "shape", "map", "fleet", "smoke", "pause", "valid", "high",
          "digest", "smokeHistory")


def simulate(pair):
    fixed = (pair["seed"], pair["fleet"], pair["smoke"], pair["pause"]) == (2003, 9, False, False)
    cfg, policy = build(VERSION, pair["fleet"], pair["smoke"], pair["pause"])
    rec = CaseRecorder() if fixed else ComparisonRecorder()
    sim = Simulation(cfg, pair["seed"], policy, shape_index=pair["shape"], recorder=rec).run()
    observed = dict(digest=rec.digest, smokeHistory=[list(change) for change in rec.smoke_history],
                    pause=sim.scheduler.verify_pause, valid=rec.valid, high=int(rec.high.sum()),
                    map=sim.terrain.shape_name, fleet=len(sim.uavs))
    for key, value in observed.items():
        if value != pair[key]:
            raise ValueError(f"{pair['seed']} 配对不一致 {key}")
    replay = None
    if fixed:
        run = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
        run.update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full)
        replay = dict(version=VERSION, n=sim.world.n, grid=sim.world.grid, dt=sim.dt,
                      valid=rec.valid_ids.tolist(), digest=rec.digest, run=run)
    return dict(**pair, result=rec.result), replay


def write(filename, payload):
    (FOLDER / filename).write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False)
                                   + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    data = json.loads((FOLDER / "runs.json").read_bytes())
    cases = [{k: p[k] for k in FIELDS} for p in data["pairs"]]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = []
        replays = []
        for row, replay in pool.map(simulate, cases):
            rows.append(row)
            if replay:
                replays.append(replay)
            if len(rows) % 16 == 0:
                print(f"{len(rows)} / {len(cases)}", flush=True)
    fixed_case, = replays
    write("u2003_v14.json", fixed_case)
    write("runs_v14.json", dict(version=VERSION, pairs=rows))
