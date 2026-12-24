# -*- coding: utf-8 -*-
"""区域认领策略。

- region  ：A2，按"先验 / 距离"挑种子，再长成一片区域；
- nearest ：只挑最近的空地，不看先验；
- random  ：随机挑；
- raster  ：开局按横向条带分死，不动态调整（静态基线）；
- scanonly：同 region，但从不核实。

策略只负责"挑种子/挑条带"，真正长出区域、排"之"字路径由 blocks.py 做。
"""

import numpy as np


class RegionPrior:
    name = "region"
    release_on_verify = True

    def __init__(self, sample=160):
        self.sample = int(sample)

    def seed(self, uav, sim):
        blocks = sim.blocks
        free = np.flatnonzero((blocks.owner < 0) & (~blocks.done))
        if len(free) == 0:
            return None
        p = blocks.prior[free].astype(float)
        p = p / p.sum() if p.sum() > 0 else np.ones(len(free)) / len(free)
        k = min(self.sample, len(free))
        pick = sim.rng.choice(free, size=k, replace=False, p=p)
        d = np.hypot(blocks.xy[pick, 0] - uav.x, blocks.xy[pick, 1] - uav.y)
        score = blocks.prior[pick] / (d / uav.cruise + 1.0) * np.exp(-d / 1500.0)
        return int(pick[int(np.argmax(score))])


class RegionNearest:
    name = "nearest"
    release_on_verify = True

    def seed(self, uav, sim):
        blocks = sim.blocks
        free = np.flatnonzero((blocks.owner < 0) & (~blocks.done))
        if len(free) == 0:
            return None
        d = np.hypot(blocks.xy[free, 0] - uav.x, blocks.xy[free, 1] - uav.y)
        return int(free[int(np.argmin(d))])


class RegionRandom:
    name = "random"
    release_on_verify = True

    def seed(self, uav, sim):
        blocks = sim.blocks
        free = np.flatnonzero((blocks.owner < 0) & (~blocks.done))
        if len(free) == 0:
            return None
        return int(sim.rng.choice(free))


class BandSweep:
    name = "raster"
    release_on_verify = False

    def seed(self, uav, sim):
        return None

    def claim_band(self, uav, sim):
        blocks = sim.blocks
        K = len(sim.uavs)
        per = blocks.bw / K
        i0 = int(uav.uid * per)
        i1 = blocks.bw if uav.uid == K - 1 else int((uav.uid + 1) * per)
        ids = [b for b in range(len(blocks))
               if i0 <= blocks.row[b] < i1 and not blocks.done[b]]
        if not ids:
            return []
        blocks.owner[ids] = uav.uid
        return ids


def make_policy(name, cfg):
    if name in ("region", "scanonly"):
        return RegionPrior(sample=int(cfg["policy"].get("seed_sample", 160)))
    if name == "nearest":
        return RegionNearest()
    if name == "random":
        return RegionRandom()
    if name == "raster":
        return BandSweep()
    if name == "dynamic":
        from .dynamic import DynamicScheduler
        return DynamicScheduler(cfg)
    if name == "dynamic_v3":
        from .dynamic_v3 import DynamicV3Scheduler
        return DynamicV3Scheduler(cfg)
    if name == "dynamic_v25":
        from .dynamic_v25 import DynamicV25Scheduler
        return DynamicV25Scheduler(cfg)
    if name == "dynamic_v24":
        from .dynamic_v24 import DynamicV24Scheduler
        return DynamicV24Scheduler(cfg)
    if name == "dynamic_v23":
        from .dynamic_v23 import DynamicV23Scheduler
        return DynamicV23Scheduler(cfg)
    if name == "dynamic_v22":
        from .dynamic_v22 import DynamicV22Scheduler
        return DynamicV22Scheduler(cfg)
    if name == "dynamic_v21":
        from .dynamic_v21 import DynamicV21Scheduler
        return DynamicV21Scheduler(cfg)
    if name == "dynamic_v20":
        from .dynamic_v20 import DynamicV20Scheduler
        return DynamicV20Scheduler(cfg)
    if name == "dynamic_v9":
        from .dynamic_v9 import DynamicV9Scheduler
        return DynamicV9Scheduler(cfg)
    if name == "dynamic_v8":
        from .dynamic_v8 import DynamicV8Scheduler
        return DynamicV8Scheduler(cfg)
    if name == "dynamic_v6":
        from .dynamic_v6 import DynamicV6Scheduler
        return DynamicV6Scheduler(cfg)
    if name == "dynamic_v5":
        from .dynamic_v5 import DynamicV5Scheduler
        return DynamicV5Scheduler(cfg)
    if name == "dynamic_v4":
        from .dynamic_v4 import DynamicV4Scheduler
        return DynamicV4Scheduler(cfg)
    if name == "dynamic_v2":
        from .dynamic_v2 import DynamicV2Scheduler
        return DynamicV2Scheduler(cfg)
    raise ValueError("未知策略: " + name)
