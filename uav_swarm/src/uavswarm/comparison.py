"""Exp06/07 公共裁判。只看仿真观测与执行结果，不参与派工。"""

import hashlib
import json

import numpy as np

from .spatial import high_suspicion_mask


VERSIONS = {
    "v1.1.0": ("dynamic", "exp04_dynamic.yaml"),
    "v1.2.0": ("dynamic_v2", "exp05_dynamic_v2.yaml"),
    "v1.3.0": ("dynamic_v3", "exp07_dynamic_v3.yaml"),
}
SAMPLE_S = 60
HORIZON_S = 4200
BATTERY_WH = 500
SMOKE = {"t_s": 600, "fx": 0.5, "fy": 0.5, "radius_m": 1000, "factor": 1.8}


def scenario_digest(sim):
    """配对前只在裁判侧核对真值与公共输入。"""
    world = sim.world
    digest = hashlib.sha256()
    for array in (world.mask, world.prior, world.smoke):
        digest.update(array.tobytes())
    inputs = {
        "common": {k: sim.cfg[k] for k in ("scenario", "platform", "terrain",
                                           "sim", "sensor", "policy")},
        "shape": sim.terrain.shape_index,
        "bases": world.bases,
        "start": [(u.uid, u.home, u.heading) for u in sim.uavs],
        "targets": [(c.cell, c.x, c.y, c.real, c.s) for c in world.candidates],
        "smoke": sim.smoke_schedule,
        "completion": sim.scheduler.raw_coverage_target,
        "safety": sim.scheduler.cfg_dyn["return"],
    }
    digest.update(json.dumps(inputs, sort_keys=True, default=float).encode())
    return digest.hexdigest()


class Footprints:
    """一个格子只会从未见变为单机观测，再变为跨机观测。"""

    def __init__(self, shape, fleet=0):
        self.first = np.full(shape, -1, dtype=np.int32)
        self.shared = np.zeros(shape, dtype=bool)
        self.reentered = np.zeros(shape, dtype=bool)
        self.last = np.zeros((fleet, *shape), dtype=np.int32)
        self.steps = [0] * fleet

    def observe(self, uid, row, col, hit):
        window = np.s_[row:row + hit.shape[0], col:col + hit.shape[1]]
        first = self.first[window]
        if self.steps:
            self.steps[uid] += 1
            last = self.last[uid][window]
            self.reentered[window] |= hit & (last > 0) & (last < self.steps[uid] - 1)
            last[hit] = self.steps[uid]
        first[hit & (first < 0)] = uid
        self.shared[window] |= hit & (first != uid)


def all_home(sim):
    sent = sim.scheduler.dispatched_uids
    return bool(sent) and all(
        sim.uavs[i].state == "LANDED" and sim.uavs[i].landing_reason == "rtl"
        for i in sent
    )


class ComparisonRecorder:
    """复用仿真的 recorder 接口，时间统一取整步结算后的 sim.t。"""

    def start(self, sim):
        world = sim.world
        self.digest = scenario_digest(sim)
        self.footprints = Footprints(world.mask.shape, len(sim.uavs))
        self.search_m = self.zero_m = 0.0
        world.search_observer = self.on_search
        world.footprint_observer = self.footprints.observe
        self.high = high_suspicion_mask(world).ravel()
        self.valid = int(world.mask.sum())
        self.covered = self.priority = 0
        self.t95 = self.t_full = self.t_home = None
        self.smoke_history = []
        self.samples = []
        self.sample(sim)

    def on_event(self, event):
        pass

    def on_search(self, meters, gained):
        self.search_m += meters
        if not gained:
            self.zero_m += meters

    def on_covered(self, flat):
        self.covered += len(flat)
        self.priority += int(self.high[flat].sum())

    def sample(self, sim):
        self.samples.append([
            self.covered, self.priority, int(self.footprints.shared.sum()),
            round(sum(u.distance for u in sim.uavs) / 1000, 3),
            sim.scheduler.stats["pauses"], len(sim.scheduler.dispatched_uids),
            sum(u.n_verified for u in sim.uavs),
            round(self.search_m / 1000, 4), round(self.zero_m / 1000, 4),
            int(self.footprints.reentered.sum()),
        ])

    def maybe_snapshot(self, sim):
        if self.t95 is None and self.covered * 100 >= 95 * self.valid:
            self.t95 = int(sim.t)
        if self.t_full is None and self.covered == self.valid:
            self.t_full = int(sim.t)
        if self.t_home is None and all_home(sim):
            self.t_home = int(sim.t)
        if sim.smoke_revision > len(self.smoke_history):
            self.smoke_history.append(
                (sim.t, hashlib.sha256(sim.world.smoke.tobytes()).hexdigest()))
        if sim.t % SAMPLE_S == 0:
            self.sample(sim)

    def on_run_end(self, sim):
        world = sim.world
        if (self.covered != int(world.covered.sum())
                or not np.array_equal(self.footprints.first >= 0, world.covered)
                or self.priority != int(world.covered.ravel()[self.high].sum())
                or self.t_full != sim.scheduler.completion_time):
            raise ValueError("逐步观测与最终地图或调度器完成时刻不符")
        # 只存到实际终止后的第一个分钟刻度。读图时将终值保持到预算上限。
        if sim.t % SAMPLE_S:
            self.sample(sim)
        self.result = {
            "t95": self.t95, "tFull": self.t_full, "tHome": self.t_home,
            "end": int(sim.t), "samples": self.samples,
        }
        if self.t_full is not None and hasattr(sim.scheduler, "match_batches"):
            batches = [(n, m) for t, n, m in sim.scheduler.match_batches
                       if self.t95 <= t < self.t_full]
            self.result["tailMatches"] = {
                "total": len(batches), "oneToOne": batches.count((1, 1)),
                "oneAircraft": sum(n == 1 for n, _ in batches),
            }
