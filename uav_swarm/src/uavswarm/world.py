# -*- coding: utf-8 -*-
"""世界状态：覆盖、候选点揭示、有效识别半径、加权覆盖率。

和上一版的区别：
- 地图是随机多边形，不再是正方形；
- 有效半径随烟雾变化 R_eff = R0 * exp(-k*beta)；
- 候选点藏在地图里，扫到才揭示；
- 覆盖率按先验加权（C_w），不再是原始面积比。
"""

import math

import numpy as np


class World:
    def __init__(self, terrain, cfg):
        self.terrain = terrain
        self.cfg = cfg
        self.grid = terrain.grid
        self.n = terrain.n
        self.size = terrain.size
        self.mask = terrain.mask
        self.prior = terrain.prior
        self.smoke = terrain.smoke
        self.bases = terrain.bases
        self.candidates = terrain.candidates

        self.covered = np.zeros((self.n, self.n), dtype=bool)
        # V2/V3 显式开启，每个有效格在仿真采样步被有效视场命中的次数。
        # 旧五种策略和 dynamic V1 保持 None，输出与行为不变。
        self.visit_counts = None
        self.footprint_observer = None
        self.search_observer = None
        self.visit_step_samples = 0
        self.cand_by_cell = {c.cell: c for c in self.candidates}
        self.revealed = []
        self.confirmed = []
        self.confirm_times = []
        self.fake_checks = 0
        self.verify_time_total = 0.0

        fov = math.radians(float(cfg["sensor"]["fov_deg"]))
        self.r0 = float(cfg["platform"]["altitude_m"]) * math.tan(fov / 2.0)
        self.k_smoke = float(cfg["sensor"]["k_smoke_radius"])

        self.prior_mass_total = float(self.prior.sum())
        self.high_mask = self.mask & (self.prior >= np.percentile(
            self.prior[self.mask], 75))

    # ------------------------------------------------------------------ 半径

    def beta_at(self, x, y):
        i = int(np.clip(y // self.grid, 0, self.n - 1))
        j = int(np.clip(x // self.grid, 0, self.n - 1))
        return float(self.smoke[i, j])

    def r_eff(self, x, y):
        beta = self.beta_at(x, y)
        return self.r0 * math.exp(-self.k_smoke * beta)

    def apply_smoke_change(self, spec):
        """环境统一更新烟雾场，调度器只接收变化范围。"""
        if "x" in spec and "y" in spec:
            cx, cy = float(spec["x"]), float(spec["y"])
        else:
            fx = float(spec.get("fx", 0.5))
            fy = float(spec.get("fy", 0.5))
            cx, cy = fx * self.size, fy * self.size
        radius = float(spec.get("radius_m", 600.0))
        factor = float(spec.get("factor", 1.5))
        xs = (np.arange(self.n) + 0.5) * self.grid
        ys = (np.arange(self.n) + 0.5) * self.grid
        region = self.mask & (
            (xs[None, :] - cx) ** 2 + (ys[:, None] - cy) ** 2 <= radius * radius)
        self.smoke[region] = np.clip(self.smoke[region] * factor, 0.0, 0.20)
        return region, cx, cy, radius, factor

    def smoke_level(self, x, y):
        b = self.beta_at(x, y)
        if b < 0.008:
            return 0
        if b < 0.02:
            return 1
        if b < 0.05:
            return 2
        if b < 0.13:
            return 3
        return 4

    # ------------------------------------------------------------------ 覆盖

    def enable_visit_tracking(self):
        """开启逐有效格访问次数统计。"""
        if self.visit_counts is None:
            self.visit_counts = np.zeros((self.n, self.n), dtype=np.int64)
            self.visit_step_samples = 0

    def mark_covered(self, uav):
        """标记视场覆盖。返回 (新揭示候选点, 新覆盖格子扁平索引)。"""
        r = self.r_eff(uav.x, uav.y)
        res = self.grid
        half = int(math.ceil(r / res))
        ci = int(uav.y // res)
        cj = int(uav.x // res)
        i0, i1 = max(0, ci - half), min(self.n, ci + half + 1)
        j0, j1 = max(0, cj - half), min(self.n, cj + half + 1)
        if i0 >= i1 or j0 >= j1:
            return [], np.empty(0, dtype=int)

        xs = (np.arange(j0, j1) + 0.5) * res - uav.x
        ys = (np.arange(i0, i1) + 0.5) * res - uav.y
        d2 = ys[:, None] ** 2 + xs[None, :] ** 2
        hit = (d2 <= r * r) & self.mask[i0:i1, j0:j1]

        if self.footprint_observer is not None:
            self.footprint_observer(uav.uid, i0, j0, hit)
        new = hit & ~self.covered[i0:i1, j0:j1]
        self.covered[i0:i1, j0:j1] |= hit
        if self.visit_counts is not None:
            # hit 只包含有效掩码内、处于当前有效半径 r_eff 的格；
            # 每个仿真步记录一次视场命中，不依赖稀疏 replay 快照。
            self.visit_counts[i0:i1, j0:j1] += hit.astype(np.int64)
            self.visit_step_samples += 1
        if not new.any():
            return [], np.empty(0, dtype=int)

        rr, cc = np.nonzero(new)
        flat = (i0 + rr) * self.n + (j0 + cc)

        found = []
        for f in flat:
            cand = self.cand_by_cell.get(int(f))
            if cand is not None and not cand.revealed:
                cand.revealed = True
                cand.by = uav.uid
                self.revealed.append(cand)
                found.append(cand)
        return found, flat

    # ------------------------------------------------------------------ 指标

    @property
    def cw(self):
        return float(self.prior[self.covered & self.mask].sum() / self.prior_mass_total)

    @property
    def raw(self):
        return float((self.covered & self.mask).sum() / self.mask.sum())

    @property
    def cw_high(self):
        mass = self.prior[self.high_mask].sum()
        if mass <= 0:
            return 0.0
        return float(self.prior[self.covered & self.high_mask].sum() / mass)

    def nearest_base(self, x, y):
        return min(self.bases, key=lambda b: (b[0] - x) ** 2 + (b[1] - y) ** 2)
