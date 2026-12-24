"""实验 16。按地图、烟雾和核实条件配对，全局分区与优先预算消融。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import math
from pathlib import Path
from time import perf_counter

import numpy as np

from run_v19_comparison import config, Simulation, Recorder, result, ROOT, load_config

OUT = ROOT / "experiments/exp16_global"
BUDGETS = {"free": None, "b300": 300, "b240": 240, "b180": 180, "b120": 120}
VERSIONS = ("v19", *BUDGETS, "fixed", "plain", "same")


def make(p, key, recorder=None, **kwargs):
    cfg = config(p)
    policy = "dynamic_v9"
    if key != "v19":
        if key not in VERSIONS:
            raise ValueError(key)
        policy = "dynamic_v22"
        opt = load_config(ROOT / "configs/exp16_dynamic_v22.yaml")[policy]
        opt.update(
            verify_pause=p["pause"], smoke_changes=cfg["dynamic_v9"]["smoke_changes"]
        )
        if {k: v for k, v in opt.items() if k != "global_plan"} != cfg["dynamic_v9"]:
            raise ValueError("v1.9 公共条件改变")
        gl = opt["global_plan"]
        gl["budget_s"] = BUDGETS.get(key, 240)
        if key == "fixed":
            gl["boundaries"] = False
        if key == "same":
            gl["plain_opening"] = True
        if key == "plain":
            gl["hot_routes"] = False
        gl.update(kwargs)
        cfg[policy] = opt
    return Simulation(
        cfg, p["seed"], policy, shape_index=p["shape"], recorder=recorder or Timing()
    )


class Timing(Recorder):
    """独立记录真实首次观测。未扫完重点时不以幸存样本代替总体。"""

    def start(self, sim):
        super().start(sim)
        self.first = np.full(self.high.shape, -1.0, dtype=float)
        self.pending = []

    def on_covered(self, flat):
        super().on_covered(flat)
        self.pending.extend(flat[self.high[flat]].tolist())

    def maybe_snapshot(self, sim):
        super().maybe_snapshot(sim)
        if self.pending:
            self.first[self.pending] = sim.t
            self.pending.clear()


def timing(times):
    missing = int(np.sum(times < 0))
    if missing:
        return dict(missing=missing, mean=None, p90=None, last=None)
    return dict(
        missing=0,
        mean=float(times.mean()),
        p90=int(np.sort(times)[math.ceil(0.9 * len(times)) - 1]),
        last=int(times.max()),
    )


def trial(p, key):
    t = perf_counter()
    sim = make(p, key)
    r, s = sim.recorder, sim.scheduler
    opening = [
        (u.uid, sorted(s.tasks[s.active_task[u.uid]].cells))
        for u in sim.uavs
        if s.active_task[u.uid] in s.tasks
    ]
    sim.run()
    measurements = result(sim, perf_counter() - t)
    row = {
        k: measurements[k]
        for k in (
            "full",
            "home",
            "t95",
            "covered",
            "km",
            "zero",
            "shared",
            "repeat",
            "sent",
            "high600",
            "batch",
            "wall",
        )
    }
    times = r.first[r.high]
    row.update(timing(times))
    if (
        int((times >= 0).sum()) != r.priority
        or (np.sum((times >= 0) & (times <= 600)) / len(times)) != row["high600"]
    ):
        raise ValueError("重点格覆盖时间不符")
    row.update(
        pauses=s.stats["pauses"],
        handoffs=s.stats["handoffs"],
        end=int(sim.t),
        status=s.completion_status(sim),
        assigned=sum(len(c) for _, c in opening),
    )
    if key != "v19":
        if sum(times[times >= 0]) != s.seen_sum:
            raise ValueError("在线与裁判结算不一致")
        selected = next((o for o in s.opening_log if o["name"] == s.selected), None)
        row.update(
            opening=s.selected,
            forecast=selected,
            budget=s.budget,
            fallback=s.stats["global_fallback"],
            boundary=s.stats["boundary_moves"],
            veto=s.stats["priority_veto"],
            smokeKept=s.stats["smoke_kept"],
            breach=None
            if s.budget is None or row["mean"] is None
            else row["mean"] > s.budget,
        )
    common = dict(
        map=sim.terrain.shape_name,
        valid=r.valid,
        high=len(times),
        digest=r.digest,
        smokeHistory=r.smoke_history,
    )
    return row, common, opening


def pair(p):
    runs = {}
    ref = None
    for key in VERSIONS:
        row, meta, opening = trial(p, key)
        if ref is None:
            ref = meta
        if ref != meta:
            raise ValueError("场景或烟雾历史不匹配")
        if key == "b240":
            initial = opening
        if key in ("fixed", "same") and initial != opening:
            raise ValueError("消融的开局归属发生变化")
        runs[key] = row
    return dict(**p, **ref, runs=runs)


def scenarios():
    for seed, shape in [(2003, 3)] + [(55000 + i, i) for i in range(16)]:
        for smoke, pause in [
            (False, False),
            (True, True),
            (False, True),
            (True, False),
        ]:
            yield dict(
                fleet=9,
                shape=shape,
                seed=seed,
                smoke=smoke,
                pause=pause,
                sample="demo" if seed == 2003 else "new",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    dest = args.out / ("quick.json" if args.quick else "runs.json")
    jobs = list(scenarios())
    if args.quick:
        jobs = jobs[:2]
    rows = []
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i, row in enumerate(pool.map(pair, jobs), 1):
            rows.append(row)
            print(
                i,
                row["seed"],
                [v["full"] for v in row["runs"].values()],
                round(perf_counter() - start, 1),
                flush=True,
            )
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    dict(version="v2.2.0", pairs=rows),
                    allow_nan=False,
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )
            if i == len(jobs):
                tmp.replace(dest)


if __name__ == "__main__":
    main()
