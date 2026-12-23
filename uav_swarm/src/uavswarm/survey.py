"""V3 的局部覆盖路径。预测只用于选路，实际观测仍由 World 逐步结算。"""

import math
from typing import NamedTuple

import numpy as np


class Observation(NamedTuple):
    x: float
    y: float
    targets: tuple  # 这一段负责的有效格，已被队友扫净时可以跳过


def length(points):
    return sum(math.hypot(a[0] - b[0], a[1] - b[1])
               for a, b in zip(points, points[1:]))


def sweeps(ids, n, grid, radius, sample_step):
    """沿两个轴分别分带，给出两种推进方向和两种首行方向。"""
    rows, cols = np.divmod(ids, n)
    for vertical in (False, True):
        across, along = (cols, rows) if vertical else (rows, cols)
        lanes = []
        start = int(across.min())
        end = int(across.max())
        while start <= end:
            # 保留半个仿真步的纵向采样误差。浓烟时逐行扫。
            nearby = (across >= start) & (across <= start + 4)
            if not nearby.any():
                start += 1
                continue
            r = float(radius[nearby].min())
            reach = math.sqrt(max(0.0, r*r - (sample_step/2)**2))
            width = min(end - start + 1, 1 + 2 * int(reach / grid))
            band = (across >= start) & (across < start + width)
            if band.any():
                center = (float(across[band].min() + across[band].max()) + 1) * grid / 2
                targets = tuple(ids[band].tolist())
                lo, hi = int(along[band].min()), int(along[band].max())
                ends = []
                for k in (lo, hi) if hi > lo else (lo,):
                    p = (k + 0.5) * grid
                    x, y = (center, p) if vertical else (p, center)
                    ends.append(Observation(x, y, targets))
                lanes.append(ends)
            start += width
        for order in (lanes, lanes[::-1]):
            for parity in (0, 1):
                path = []
                for i, line in enumerate(order):
                    path.extend(line[::-1] if (i + parity) % 2 else line)
                yield tuple(path)


def adaptive_sweeps(ids, n, grid, radius, sample_step):
    """生成允许单双行混合的条带路线。

    ``sweeps`` 保留 v1.3 的奇数行规则，便于复现实验。这个版本把
    观测线放在相邻格之间，因此在半径不足以安全扫三行、但足以扫两行
    时不会退化成逐行往返。每个方向只保留两种候选，分别偏好奇数宽度
    和当前局部能安全容纳的最大宽度。
    """
    ids = np.asarray(ids, dtype=int)
    if len(ids) == 0:
        return
    rows, cols = np.divmod(ids, n)
    radius = np.asarray(radius, dtype=float)

    def build(vertical, prefer_odd):
        across, along = (cols, rows) if vertical else (rows, cols)
        start = int(across.min())
        end = int(across.max())
        lanes = []
        while start <= end:
            nearby = (across >= start) & (across <= start + 4)
            if not nearby.any():
                start += 1
                continue
            r = float(radius[nearby].min())
            reach = math.sqrt(max(0.0, r * r - (sample_step / 2) ** 2))
            remaining = end - start + 1
            # 线位于首尾格心的中点时，宽度 w 的最外格心距线
            # 为 (w-1)/2 个网格。故半径只要覆盖离散采样后的
            # 侧向余量，就可以安全地容纳偶数宽度。
            max_width = 1 + int(math.floor(2 * reach / grid + 1e-9))
            max_odd = max_width if max_width % 2 else max_width - 1
            if prefer_odd:
                width = min(remaining, max(1, max_odd))
            else:
                width = min(remaining, max(1, max_width))
            band = (across >= start) & (across < start + width)
            if not band.any():
                start += 1
                continue
            lo, hi = int(along[band].min()), int(along[band].max())
            targets = tuple(ids[band].tolist())
            center = (float(across[band].min() + across[band].max()) + 1) * grid / 2
            ends = []
            for k in (lo, hi) if hi > lo else (lo,):
                p = (k + .5) * grid
                x, y = (center, p) if vertical else (p, center)
                ends.append(Observation(x, y, targets))
            lanes.append(ends)
            start += width
        return lanes

    seen = set()
    for vertical in (False, True):
        for prefer_odd in (True, False):
            lanes = build(vertical, prefer_odd)
            for order in (lanes, lanes[::-1]):
                for parity in (0, 1):
                    path = []
                    for i, line in enumerate(order):
                        path.extend(line[::-1] if (i + parity) % 2 else line)
                    route = tuple(path)
                    if route and route not in seen:
                        seen.add(route)
                        yield route


def disk_cover(ids, n, grid, radii):
    """贪心集合覆盖。允许在已搜格上观测，半径取观测位置的烟雾值。"""
    rows, cols = np.divmod(ids, n)
    # 漏格中心和任意两个漏格中点所在的近似格心均可作为观测位置。
    i, j = np.triu_indices(len(ids))
    mid = ((rows[i] + rows[j]) // 2) * n + (cols[i] + cols[j]) // 2
    centers = np.unique(mid)
    cy, cx = np.divmod(centers, n)
    dist2 = (cy[:, None] - rows)**2 + (cx[:, None] - cols)**2
    hits = dist2 * grid**2 <= (radii[centers, None] * 0.90)**2
    points = []
    while hits.any():
        best = int(hits.sum(axis=1).argmax())
        mask = hits[best].copy()
        points.append(Observation((float(cx[best]) + .5) * grid,
                                  (float(cy[best]) + .5) * grid,
                                  tuple(ids[mask].tolist())))
        hits[:, mask] = False
    return points


def connect(points, origin):
    """由入口串联观测点，尝试局部翻转以缩短中间的绕行。"""
    remaining = list(points)
    path = [origin]
    while remaining:
        x, y = path[-1][:2]
        k = min(range(len(remaining)), key=lambda i:
                (remaining[i].x - x)**2 + (remaining[i].y - y)**2)
        path.append(remaining.pop(k))
    for i in range(1, len(path) - 2):
        for j in range(i + 1, len(path) - 1):
            a, b, c, d = path[i-1], path[i], path[j], path[j+1]
            if length([a, c]) + length([b, d]) < length([a, b]) + length([c, d]):
                path[i:j+1] = reversed(path[i:j+1])
    return tuple(path[1:])
