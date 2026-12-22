# -*- coding: utf-8 -*-
"""随机灾区生成器（A2）。

- 形状来自 16 张手工模板（shapes.py），不再全随机；
- 居民区是"高斯混合"的不规则团块；
- 道路是贝塞尔曲线，不是直线；
- 烟雾是顺风拉长的高斯烟羽；
- 基地在边界上随机，候选点埋在高嫌疑区。
"""

import math

import numpy as np
from matplotlib.path import Path

from .shapes import shape_at


class Candidate:
    __slots__ = ("cid", "cell", "x", "y", "real", "s", "revealed",
                 "verified", "confirmed", "verify_time", "by")

    def __init__(self, cid, cell, x, y, real, s):
        self.cid = cid
        self.cell = cell
        self.x = x
        self.y = y
        self.real = real
        self.s = float(s)
        self.revealed = False
        self.verified = False
        self.confirmed = False
        self.verify_time = None
        self.by = None


class Terrain:
    def __init__(self, cfg, rng, shape_index=None):
        self.cfg = cfg
        self.rng = rng
        self.grid = float(cfg["scenario"]["grid_m"])
        self.shape_index = (int(shape_index) if shape_index is not None
                            else int(rng.integers(0, 16)))
        self.shape_name = ""
        self.size = 0.0
        self.n = 0
        self.polygon = None
        self.mask = None
        self.prior = None
        self.smoke = None
        self.roads = []
        self.bases = []
        self.candidates = []

    # ------------------------------------------------------------------ 入口

    def generate(self):
        area_override = self.cfg.get("scenario", {}).get("area_m2")
        if area_override is not None:
            target_area = float(area_override)
        else:
            target_area = float(self.rng.uniform(5.0e6, 8.0e6))
        self.shape_name, self.polygon = shape_at(self.shape_index, target_area, self.rng)
        self.size = float(self.polygon.max() + 60.0)
        self.n = int(math.ceil(self.size / self.grid))

        self.mask = self._rasterize(self.polygon)
        self.cell_x, self.cell_y = self._cell_centers()
        self.prior = self._make_prior()
        self.smoke = self._make_smoke()
        self.bases = self._make_bases()
        self.candidates = self._make_candidates()
        return self

    def _rasterize(self, polygon):
        xs = (np.arange(self.n) + 0.5) * self.grid
        ys = (np.arange(self.n) + 0.5) * self.grid
        gx, gy = np.meshgrid(xs, ys)
        pts = np.column_stack([gx.ravel(), gy.ravel()])
        return Path(polygon).contains_points(pts).reshape(self.n, self.n)

    def _cell_centers(self):
        xs = (np.arange(self.n) + 0.5) * self.grid
        ys = (np.arange(self.n) + 0.5) * self.grid
        return np.meshgrid(xs, ys)

    def _inside_points(self, k):
        idx = np.flatnonzero(self.mask.ravel())
        pick = self.rng.choice(idx, size=k, replace=False)
        rows, cols = np.divmod(pick, self.n)
        return np.column_stack([(cols + 0.5) * self.grid,
                                (rows + 0.5) * self.grid])

    def _in_mask(self, x, y):
        i = int(y // self.grid)
        j = int(x // self.grid)
        return 0 <= i < self.n and 0 <= j < self.n and bool(self.mask[i, j])

    # ------------------------------------------------------------------ 先验

    @staticmethod
    def _blob(cx, cy, sx, sy, theta, X, Y):
        dx = X - cx
        dy = Y - cy
        ct, st = math.cos(theta), math.sin(theta)
        u = dx * ct + dy * st
        v = -dx * st + dy * ct
        return np.exp(-0.5 * ((u / sx) ** 2 + (v / sy) ** 2))

    def _make_prior(self):
        cfg = self.cfg["terrain"]
        p = np.full((self.n, self.n), float(cfg["forest_prior"]))
        X, Y = self.cell_x, self.cell_y

        # 居民区：2~4 个中心，每个中心 2~4 个各向异性子团 -> 不规则团块
        n_set = int(self.rng.integers(2, 5))
        centers = self._inside_points(n_set)
        for (cx, cy) in centers:
            for _ in range(int(self.rng.integers(2, 5))):
                ox = cx + self.rng.normal(0, 90)
                oy = cy + self.rng.normal(0, 90)
                sx = self.rng.uniform(90, 190)
                sy = self.rng.uniform(60, 150)
                th = self.rng.uniform(0, np.pi)
                blob = self._blob(ox, oy, sx, sy, th, X, Y)
                p = np.maximum(p, float(cfg["settlement_prior"]) * blob)

        # 道路：居民区之间连一条弯曲的贝塞尔链
        width = float(cfg["road_width_m"])
        for i in range(len(centers) - 1):
            road = self._bezier_road(centers[i], centers[i + 1])
            self.roads.append(road)
            d = self._dist_to_polyline(road)
            p = np.maximum(p, float(cfg["road_prior"]) * np.exp(-(d / width) ** 2))

        # 水体：0~2 团，压低先验
        for _ in range(int(self.rng.integers(0, 3))):
            cx, cy = self._inside_points(1)[0]
            r = self.rng.uniform(120, 220)
            d2 = (X - cx) ** 2 + (Y - cy) ** 2
            p[d2 < r ** 2] = float(cfg["water_prior"])

        p[~self.mask] = 0.0
        p /= p.sum()
        return p

    def _bezier_road(self, a, b):
        ax, ay = a
        bx, by = b
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy) + 1e-9
        off = self.rng.normal(0, 0.18) * norm
        cx = mx - dy / norm * off
        cy = my + dx / norm * off
        t = np.linspace(0, 1, 24)
        x = (1 - t) ** 2 * ax + 2 * (1 - t) * t * cx + t ** 2 * bx
        y = (1 - t) ** 2 * ay + 2 * (1 - t) * t * cy + t ** 2 * by
        return np.column_stack([x, y])

    def _dist_to_polyline(self, pts):
        best = np.full((self.n, self.n), 1e9)
        for i in range(len(pts) - 1):
            ax, ay = pts[i]
            bx, by = pts[i + 1]
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy + 1e-9
            t = ((self.cell_x - ax) * vx + (self.cell_y - ay) * vy) / L2
            t = np.clip(t, 0.0, 1.0)
            px = ax + t * vx
            py = ay + t * vy
            d = np.hypot(self.cell_x - px, self.cell_y - py)
            best = np.minimum(best, d)
        return best

    # ------------------------------------------------------------------ 烟雾

    def _make_smoke(self):
        n_fire = int(self.rng.integers(2, 4))
        wind = self.rng.uniform(0, 2 * np.pi)
        sources = self._inside_points(n_fire)
        beta = np.zeros((self.n, self.n))
        for (sx, sy) in sources:
            amp = self.rng.uniform(0.09, 0.15)
            sig_long = self.rng.uniform(260, 460)
            sig_cross = self.rng.uniform(95, 160)
            dx = self.cell_x - sx
            dy = self.cell_y - sy
            along = dx * np.cos(wind) + dy * np.sin(wind)
            cross = -dx * np.sin(wind) + dy * np.cos(wind)
            along = np.maximum(along, 0.0)
            beta += amp * np.exp(-(along ** 2 / (2 * sig_long ** 2)
                                   + cross ** 2 / (2 * sig_cross ** 2)))
        beta = np.clip(beta, 0.0, 0.20)
        beta[~self.mask] = 0.0
        return beta

    # ------------------------------------------------------------------ 基地

    def _make_bases(self):
        poly = self.polygon
        seg = np.roll(poly, -1, axis=0) - poly
        seg_len = np.hypot(seg[:, 0], seg[:, 1])
        cum = np.concatenate([[0], np.cumsum(seg_len)])
        perim = cum[-1]
        want = int(self.cfg["scenario"]["n_bases"])

        bases = []
        for _ in range(800):
            t = self.rng.uniform(0, perim)
            k = int(np.searchsorted(cum, t, side="right") - 1)
            k = min(k, len(poly) - 1)
            frac = (t - cum[k]) / max(seg_len[k], 1e-6)
            px, py = poly[k] + frac * seg[k]
            cx = cy = 0.5 * self.size
            vx, vy = cx - px, cy - py
            norm = math.hypot(vx, vy) + 1e-9
            bx = px + 45.0 * vx / norm
            by = py + 45.0 * vy / norm
            if not self._in_mask(bx, by):
                continue
            if all(math.hypot(bx - x, by - y) > 600 for x, y in bases):
                bases.append((bx, by))
            if len(bases) == want:
                break
        while len(bases) < want:
            bases.append(tuple(self._inside_points(1)[0]))
        return bases

    # ------------------------------------------------------------------ 候选点

    def _make_candidates(self):
        cfg = self.cfg["scenario"]
        n_real = int(cfg["n_real"])
        n_fake = int(cfg["n_fake"])

        flat_prior = self.prior.ravel()
        thresh = np.percentile(flat_prior[self.mask.ravel()], 55)
        pool = np.flatnonzero(self.mask.ravel() & (flat_prior >= thresh))

        cands = []
        used = []
        flags = [True] * n_real + [False] * n_fake
        self.rng.shuffle(flags)

        for cid in range(n_real + n_fake):
            for _ in range(3000):
                cell = int(self.rng.choice(pool, p=flat_prior[pool] / flat_prior[pool].sum()))
                row, col = divmod(cell, self.n)
                x = (col + self.rng.random()) * self.grid
                y = (row + self.rng.random()) * self.grid
                if all(math.hypot(x - ux, y - uy) > 70 for ux, uy in used):
                    used.append((x, y))
                    break
            real = flags[cid]
            s = self.rng.beta(6, 2) if real else self.rng.beta(2, 6)
            cands.append(Candidate(cid, cell, x, y, real,
                                   float(np.clip(s, 0.02, 0.98))))
        return cands
