"""离线工时标签。独立复制一架飞机及其可见状态，冻结烟雾，执行到最后一个责任格。"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import copy
from pathlib import Path

import numpy as np

from run_v22_comparison import ROOT, make
from run_v23_data import scenarios, write
from uavswarm.work_model import features

OUT = ROOT / "experiments/exp19_boundary"


class Solo:
    mission_complete = False

    def __init__(self, sim, u, ids, choice):
        self.t, self.cfg, self.scheduler = sim.t, sim.cfg, sim.scheduler
        self.left = set(ids.tolist())
        self.world = w = copy(sim.world)
        w.covered = w.covered.copy()
        w.visit_counts = w.footprint_observer = w.search_observer = None
        w.candidates = [copy(c) for c in w.candidates]
        w.cand_by_cell = {c.cell: c for c in w.candidates}
        w.revealed, w.confirmed, w.confirm_times = [], [], []
        self.u = v = copy(u)
        v.traj = []
        v.waypoints = list(choice.plan.path)
        v.pending_checks = [copy(c) for c in u.pending_checks]
        v.verify_cand = copy(u.verify_cand)
        self.cleanup = 0

    def on_covered(self, flat):
        self.left.difference_update(flat.tolist())

    def on_candidate_found(self, *_):
        return self.scheduler.verify_pause

    def ignored(self, *args, **kwargs):
        pass

    on_verify_started = on_verify_resolved = on_broadcast_done = ignored
    release_region = on_landed = on_return_start = ignored

    def should_return_safety(self, u):
        return self.scheduler.needs_safety_return(u)

    def assign_region(self, u):
        # 航点走完仍有漏格时只补自己的格，固定最近优先、格号破平局。
        ids = np.array(sorted(self.left))
        points = self.scheduler.xy[ids] - (u.x, u.y)
        target = ids[np.argmin((points * points).sum(axis=1))]
        u.set_cell_waypoints([target], self.world)
        self.cleanup += 1
        return True

    def run(self, dt, limit):
        start = self.t
        while (
            self.left
            and self.t < limit
            and self.u.state in ("SEARCH", "VERIFY", "BROADCAST")
        ):
            self.u.update(dt, self.world, self)
            self.t += dt
        return None if self.left else self.t - start


def collect(p):
    sim = make(p, "b240")
    s = sim.scheduler
    rows = []
    for instant in (0, 300, 600):
        while sim.t < instant and not sim.mission_complete:
            sim.step()
        if sim.mission_complete or sim.world.raw >= s.batch_at:
            break
        for i, u in s._people(sim).items():
            task = s.tasks[s.active_task[i]]
            if not task.remaining:
                continue
            ids = np.array(sorted(task.cells))
            c = s._current(u, task)
            choices = [] if c is None else [c]
            # 同时采一部分重排候选，让模型见到未执行过的航线。
            if i % 3 == instant // 300:
                options = s._alternatives(u, ids)
                if options:
                    alt = min(options, key=lambda a: a.plan.seconds)
                    if not c or alt.plan.path != c.plan.path:
                        choices.append(alt)
            for choice in choices:
                x = features(s, u, ids, choice)
                solo = Solo(sim, u, ids, choice)
                y = solo.run(sim.dt, sim.max_t)
                rows.append(dict(t=instant, uid=i, x=x, y=y, cleanup=solo.cleanup))
    return dict(**p, digest=sim.recorder.digest, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for split in ("train", "valid"):
            rows = []
            for i, p in enumerate(pool.map(collect, scenarios(split)), 1):
                rows.append(p)
                if i % 8 == 0:
                    print(split, i, sum(len(v["rows"]) for v in rows), flush=True)
            write(args.out / (split + ".json"), rows)


if __name__ == "__main__":
    main()
