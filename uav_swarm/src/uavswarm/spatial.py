# -*- coding: utf-8 -*-
"""共享空间辅助：高嫌疑格、烟雾格与 4 邻域连通分量。

只做确定性几何计算，不消耗随机数，不改动仿真状态。
高嫌疑定义按"先验排序取前 5% 有效格"而不是阈值比较，
避免大量并列森林先验把高分位阈值拉到森林值（现有世界 high_mask 的
历史行为保持不变，仅用于旧指标）。
"""

from collections import deque

import numpy as np

SMOKE_BETA_MIN = 0.008  # 与 World.smoke_level 的 0 级阈值一致


def high_suspicion_mask(world, quantile=0.95):
    """返回世界栅格上的高嫌疑布尔掩码（top (1-quantile) 有效格）。"""
    mask = np.zeros((world.n, world.n), dtype=bool)
    valid_flat = np.flatnonzero(world.mask.ravel())
    if len(valid_flat) == 0:
        return mask
    vals = world.prior.ravel()[valid_flat]
    k = max(1, int(round((1.0 - float(quantile)) * len(valid_flat))))
    k = min(k, len(valid_flat))
    order = np.lexsort((valid_flat, -vals))[:k]
    flat_mask = np.zeros(world.n * world.n, dtype=bool)
    flat_mask[valid_flat[order]] = True
    return flat_mask.reshape(world.n, world.n)


def connected_components(mask):
    """4 邻域连通分量；每个分量的扁平格索引按升序，分量按扫描顺序。"""
    rows, cols = mask.shape
    visited = np.zeros_like(mask, dtype=bool)
    comps = []
    for i in range(rows):
        for j in range(cols):
            if not mask[i, j] or visited[i, j]:
                continue
            q = deque([(i, j)])
            visited[i, j] = True
            cells = []
            while q:
                a, b = q.popleft()
                cells.append(a * cols + b)
                if a > 0 and mask[a - 1, b] and not visited[a - 1, b]:
                    visited[a - 1, b] = True
                    q.append((a - 1, b))
                if a + 1 < rows and mask[a + 1, b] and not visited[a + 1, b]:
                    visited[a + 1, b] = True
                    q.append((a + 1, b))
                if b > 0 and mask[a, b - 1] and not visited[a, b - 1]:
                    visited[a, b - 1] = True
                    q.append((a, b - 1))
                if b + 1 < cols and mask[a, b + 1] and not visited[a, b + 1]:
                    visited[a, b + 1] = True
                    q.append((a, b + 1))
            cells.sort()
            comps.append(cells)
    return comps


def flat_to_xy(flat, width):
    """扁平索引 (row*width+col) -> 整数格坐标 [col, row]。"""
    return [[int(f) % width, int(f) // width] for f in flat]
