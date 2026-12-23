"""可观测工作量、互斥分区与路线评价。时间单位为秒。"""
from dataclasses import dataclass
import math

import numpy as np


@dataclass(frozen=True)
class RouteFeatures:
    delay: float
    approach: float
    sweep: float
    pause: float
    repeat: float
    onward: float
    priority: float

    @property
    def seconds(self):
        return self.delay + self.approach + self.sweep + self.pause


@dataclass(frozen=True)
class RouteScore:
    repeat_weight: float
    exit_weight: float
    priority_bonus: float

    def __call__(self, f):
        return (f.seconds + self.repeat_weight * f.repeat
                + self.exit_weight * f.onward - self.priority_bonus * f.priority)


def effort_fields(radius, grid, step, speed, prior, expected_points, pause_seconds):
    """估计一格分摊的扫线时间和额外核实时间。先验不参与视场计算。"""
    reach = np.sqrt(np.maximum(0., radius ** 2 - (step * .5) ** 2))
    width = 1 + np.floor(2 * reach / grid + 1e-9)
    sweep = grid / (speed * width)
    # 使用公开的点密度估计，不查看目标数组、位置、真假或未来烟雾。
    pause = prior * expected_points * pause_seconds
    return sweep, pause


class WorkAreas:
    """在固定上限的窗口内合并基础单元。超出预算时沿单元边界递归二分。"""

    def __init__(self, n, unit, span):
        if unit < 1 or span < 1:
            raise ValueError("基础单元边长和窗口边长必须为正")
        r, c = np.divmod(np.arange(n*n), n)
        self.axes = r // unit, c // unit
        side = span * unit
        self.window = (r // side) * math.ceil(n / side) + c // side

    def regions(self, free, work, limit):
        if not len(free):
            return
        window = self.window[free]
        order = np.argsort(window, kind="stable")
        cuts = np.flatnonzero(np.diff(window[order])) + 1
        for ids in np.split(free[order], cuts):
            yield from self._divide(ids, work, limit)

    def _divide(self, ids, work, limit):
        load = work[ids]
        total = float(load.sum())
        best = None
        if total > limit:
            # 同等负荷优先切较长边，固定破平顺序，禁止切碎最小单元。
            for axis, coord in enumerate(self.axes):
                loc = coord[ids]
                low, high = int(loc.min()), int(loc.max())
                if low == high:
                    continue
                sums = np.bincount(loc - low, weights=load).cumsum()[:-1]
                j = int(np.argmin(np.abs(sums - total / 2)))
                key = (abs(sums[j] - total / 2), low - high, axis, low + j)
                if best is None or key < best:
                    best = key
        if best is None:
            yield ids
        else:
            mask = self.axes[best[2]][ids] <= best[3]
            yield from self._divide(ids[mask], work, limit)
            yield from self._divide(ids[~mask], work, limit)
