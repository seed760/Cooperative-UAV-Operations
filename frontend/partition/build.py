"""用同一套飞行、传感器和协作规则对照六种开局。仅用于 U 形 2003 的离线研究页。"""

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np

# 导入与历次实验相同的仿真环境，脚本可从仓库任意位置运行。
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "uav_swarm"))
from run_v19_comparison import Simulation, Recorder, config, OUT, result  # noqa: E402
from uavswarm.dynamic_v9 import DynamicV9Scheduler  # noqa: E402
from uavswarm.allocation import solve_min_cost_max_matching  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def connected(ids, n):
    left = set(map(int, ids))
    stack = [left.pop()]
    while stack:
        k = stack.pop()
        for v in (k - 1, k + 1, k - n, k + n):
            if v in left and (abs(v // n - k // n) + abs(v % n - k % n) == 1):
                left.remove(v)
                stack.append(v)
    return not left


def nine(mask):
    """针对这个 U 形轮廓，两臂各四份，连接段补齐为第九份。"""
    n = len(mask)
    valid = np.flatnonzero(mask)
    count = len(valid) // 9

    targets = [count + int(i < len(valid) % 9) for i in (0, 2, 4, 6, 1, 3, 5, 7, 8)]
    width = mask.sum(1)
    rows = np.where((width > 0) & (width < width.max()))[0]
    r = valid // n
    left, right = np.flatnonzero(mask[rows[0]])[[0, -1]]
    trunk = valid[(r >= min(rows)) & (r <= max(rows))]
    pieces = []
    for arm, edge, sign in [
        (valid[r < min(rows)], min(rows), -1),
        (valid[r > max(rows)], max(rows), 1),
    ]:
        j = arm % n
        sizes = targets[len(pieces) : len(pieces) + 4]
        extra = len(arm) - sum(sizes)
        extras = arm[(j >= left) & (j <= right)]
        ii, jj = np.divmod(extras, n)
        extras = extras[np.lexsort((jj, sign * (ii - edge)))][:extra]
        trunk = np.r_[trunk, extras]
        a = np.setdiff1d(arm, extras)
        a = a[np.lexsort((sign * (a // n), a % n))]
        pieces.extend(np.sort(b) for b in np.split(a, np.cumsum(sizes)[:-1]))
    pieces.append(np.sort(trunk))
    assert all(len(b) in (count, count + 1) and connected(b, n) for b in pieces)
    assert np.array_equal(np.sort(np.concatenate(pieces)), valid)
    return pieces


class Nine(DynamicV9Scheduler):
    """只替换初始区域及飞机到中心的最小总距离匹配，保留航线和电量检查。"""

    def setup(self, sim):
        self.initial = True
        super().setup(sim)
        self.initial = False
        first = {t.owner: t.cells for t in self.tasks.values()}
        assert (
            len(first) == 9
            and len(set().union(*first.values())) == sim.world.mask.sum()
        )

    def makeparts(self, sim):
        return nine(sim.world.mask)

    def _areas(self, sim, include_new):
        if not self.initial:
            return super()._areas(sim, include_new)
        pieces = self.makeparts(sim)
        assert len(pieces) == 9 and all(len(a) for a in pieces)
        assert np.array_equal(
            np.sort(np.concatenate(pieces)), np.flatnonzero(sim.world.mask)
        )
        self.centers = np.array([self.xy[a].mean(0) for a in pieces])
        return [(a, None) for a in pieces]

    def _match(self, costs, plans, final_batch):
        if not self.initial:
            return super()._match(costs, plans, final_batch)
        starts = np.array([(u.x, u.y) for u in self.sim.uavs])
        d = np.linalg.norm(starts[:, None, :] - self.centers[None, :, :], axis=2)
        assert costs.shape == d.shape
        pairs = solve_min_cost_max_matching(np.where(np.isfinite(costs), d, np.inf))[0]
        assert len(pairs) == 9

        return pairs


class Lloyd(Nine):
    def makeparts(self, sim):
        ids = np.flatnonzero(sim.world.mask)
        pts = self.xy[ids]
        z = np.array([(u.x, u.y) for u in sim.uavs])
        last = None
        for t in range(200):
            dist = (pts[:, 0, None] - z[:, 0]) ** 2 + (pts[:, 1, None] - z[:, 1]) ** 2
            which = np.argmin(dist, axis=1)
            if np.array_equal(which, last):
                break
            last = which
            parts = [ids[which == i] for i in range(len(z))]
            assert min(map(len, parts)) > 0
            z = np.array([self.xy[a].mean(0) for a in parts])
        assert t < 199 and np.array_equal(np.sort(np.concatenate(parts)), ids)
        return parts


class Balanced(Lloyd):
    """仅借鉴 DARP 的面积反馈，使用可移动的 Lloyd 质心，没有复现原始连通性校正。"""

    def makeparts(self, sim):
        areas = super().makeparts(sim)
        ids = np.flatnonzero(sim.world.mask)
        z = np.array([self.xy[a].mean(0) for a in areas])
        dist = np.linalg.norm(self.xy[ids, None, :] - z[None, :, :], axis=2)
        goal = len(ids) / len(z)
        m = np.ones(len(z))
        for t in range(640):
            idx = np.argmin(dist * m, axis=1)
            delta = np.bincount(idx, minlength=len(z)) - goal
            if max(abs(delta)) <= goal * 0.01:
                break
            m += 0.04 * delta / goal
            if t % 10 == 9:
                z = np.array([self.xy[ids[idx == i]].mean(0) for i in range(len(z))])
                dist = np.linalg.norm(self.xy[ids, None, :] - z[None, :, :], axis=2)
        if max(abs(delta)) > goal * 0.01:
            raise ValueError("未能在 1% 面积偏差内收敛")
        return [ids[idx == i] for i in range(len(z))]


class RCB(Nine):
    """沿较长轴按两侧飞机数量比例递归划分估计工作量。"""

    def makeparts(self, sim):
        def split(ids, k):
            if k == 1:
                return [np.sort(ids)]
            coord = self.xy[ids]
            axis = np.argmax(np.ptp(coord, axis=0))
            a = k // 2
            seq = ids[np.lexsort((coord[:, 1 - axis], coord[:, axis]))]
            w = np.cumsum(self.work[seq])
            cut = int(np.argmin(abs(w[:-1] - w[-1] * a / k))) + 1
            return split(seq[:cut], a) + split(seq[cut:], k - a)

        return split(np.flatnonzero(sim.world.mask), len(sim.uavs))


class Hilbert(Nine):
    """按包含地图的二次幂正方形上的 Hilbert 序排列有效格，再分九段。"""

    def makeparts(self, sim):
        ids = np.flatnonzero(sim.world.mask)
        y, x = np.divmod(ids, sim.world.n)
        d = np.zeros_like(x)
        s = 1 << ((int(sim.world.n) - 1).bit_length() - 1)
        while s:
            a, b = (x & s) > 0, (y & s) > 0
            d += s * s * ((3 * a) ^ b)
            x[a & ~b] = s - 1 - x[a & ~b]
            y[a & ~b] = s - 1 - y[a & ~b]
            x[~b], y[~b] = y[~b], x[~b]
            s //= 2
        assert len(np.unique(d)) == len(d)
        return [np.sort(a) for a in np.array_split(ids[np.argsort(d)], len(sim.uavs))]


METHODS = {
    "v19": DynamicV9Scheduler,
    "nine": Nine,
    "lloyd": Lloyd,
    "balanced": Balanced,
    "rcb": RCB,
    "hilbert": Hilbert,
}
STATES = ("SEARCH", "VERIFY", "BROADCAST", "RTL", "LANDED")


class Trace(Recorder):
    def start(self, sim):
        super().start(sim)
        self.ids = np.flatnonzero(sim.world.mask)
        self.first = np.full(self.valid, -1, dtype=int)
        self.shared = self.first.copy()
        self.owner = self.first.copy()
        self.events = []
        self.tracks = [[] for _ in sim.uavs]
        for task in sim.scheduler.tasks.values():
            self.owner[np.searchsorted(self.ids, list(task.cells))] = task.owner
        self.snapshot(sim)

    def snapshot(self, sim):
        for u, track in zip(sim.uavs, self.tracks):
            track.extend([round(u.x), round(u.y), STATES.index(u.state)])
        for a, layer in (
            (self.first, sim.world.covered),
            (self.shared, self.footprints.shared),
        ):
            a[(a < 0) & layer.ravel()[self.ids]] = int(sim.t)

    def maybe_snapshot(self, sim):
        super().maybe_snapshot(sim)
        self.snapshot(sim)

    def on_event(self, event):
        super().on_event(event)
        if event["type"] == "handoff":
            self.events.append(
                [int(event["t_s"]), event["from_uav_id"], event["to_uav_id"]]
            )


def run(name, smoke, pause, replay):
    r = Trace() if replay else Recorder()
    p = dict(fleet=9, seed=2003, shape=3, smoke=smoke, pause=pause)
    with patch("uavswarm.sim.make_policy", lambda policy, cfg: METHODS[name](cfg)):
        sim = Simulation(config(p), 2003, "dynamic_v9", shape_index=3, recorder=r)
    ids = np.flatnonzero(sim.world.mask)
    opening = list(sim.scheduler.tasks.values())
    assert len(opening) == 9 and len({a.owner for a in opening}) == 9
    links = sum(connected(a.cells, sim.world.n) for a in opening)
    assigned = sum(len(a.cells) for a in opening)
    if name != "v19":
        assert assigned == r.valid
    if name in ("nine", "balanced"):
        assert links == 9
    sim.run()
    score = result(sim, 0)
    assert r.t_home and r.t_full and score["covered"] == r.valid and score["sent"] == 9
    row = {
        k: score[k] for k in ("full", "home", "t95", "high600", "shared", "zero", "km")
    }
    row.update(links=links, assigned=assigned, pauses=sim.scheduler.stats["pauses"])
    if replay:
        assert r.first.min() >= 0 and r.first.max() == r.t_full
        assert np.isclose((r.shared >= 0).mean(), score["shared"])
        assert np.isclose((r.first[r.high[ids]] <= 600).mean(), score["high600"])
        assert all(len(t) == 3 * (1 + int(sim.t / sim.dt)) for t in r.tracks)
        row.update(
            tracks=r.tracks,
            first=r.first.tolist(),
            sharedAt=r.shared.tolist(),
            owner=r.owner.tolist(),
            events=r.events,
        )
    info = dict(
        n=sim.world.n,
        grid=sim.world.grid,
        dt=int(sim.dt),
        valid=ids.tolist(),
        high=np.flatnonzero(r.high[ids]).tolist(),
    )
    return row, info, r.digest, r.smoke_history


def collect():
    archive = json.loads((OUT / "runs.json").read_bytes())["pairs"]
    cases = []
    base = None
    for smoke, pause in ((False, False), (True, True), (False, True), (True, False)):
        (ref,) = (
            x
            for x in archive
            if x["seed"] == 2003
            and x["fleet"] == 9
            and x["smoke"] == smoke
            and x["pause"] == pause
        )
        rows = {}
        history = None
        for name in METHODS:
            row, info, digest, changes = run(name, smoke, pause, smoke == pause)
            if base is None:
                base = info
            if history is None:
                history = changes
            assert info == base and history == changes and ref["digest"] == digest
            if name == "v19":
                for key in ("full", "home", "t95", "km", "zero", "shared", "high600"):
                    assert row[key] == ref["runs"]["full"][key], key
            print(
                smoke,
                pause,
                name,
                row["full"],
                row["home"],
                round(row["high600"], 4),
                round(row["shared"], 4),
                row["links"],
                flush=True,
            )
            rows[name] = row
        cases.append(dict(smoke=smoke, pause=pause, runs=rows, digest=digest))
    return dict(**base, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reuse", action="store_true", help="只在修改页面时复用缓存的仿真结果"
    )
    parser.add_argument("--collect-only", action="store_true")
    args = parser.parse_args()
    cache = ROOT / "cache/tmp/partition_2003.json"
    if not args.reuse:
        data = json.dumps(collect(), separators=(",", ":"), allow_nan=False)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(data, encoding="utf-8")
    else:
        data = cache.read_text(encoding="utf-8")
    if not args.collect_only:
        html = (HERE / "template.html").read_text(encoding="utf-8")
        for file in ("style.css", "app.js"):
            html = html.replace(
                "{{" + file + "}}", (HERE / file).read_text(encoding="utf-8")
            )
        (HERE.parent / "partition.html").write_text(
            html.replace("{{data}}", data), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
