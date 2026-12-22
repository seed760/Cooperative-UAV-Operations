# -*- coding: utf-8 -*-
"""任务块与区域划分。

- 地图切成 50 m 的块，块是"认领"和"扫掠"的单位；
- 初始分区用"均衡 + 紧凑"的贪心：靠近自己、负载轻、别离自己的质心太远；
- 每条区域内部按行做"之"字扫掠（boustrophedon）；
- 某架去核实/坠机时，它没扫完的块回到池子，别人可以整片接手。
"""

import math
from collections import deque

import numpy as np


class BlockGrid:
    def __init__(self, world, step=50.0, lane_step=2):
        self.world = world
        self.step = float(step)
        self.lane_step = max(1, int(lane_step))
        self.bw = int(math.ceil(world.size / self.step))

        xy, prior, cell, row, col = [], [], [], [], []
        self.id_grid = -np.ones((self.bw, self.bw), dtype=int)
        self.cell_to_block = -np.ones((world.n, world.n), dtype=int)

        for iy in range(self.bw):
            for ix in range(self.bw):
                x = (ix + 0.5) * self.step
                y = (iy + 0.5) * self.step
                if not world.mask[min(int(y // world.grid), world.n - 1),
                                   min(int(x // world.grid), world.n - 1)]:
                    continue
                ci = int(y // world.grid)
                cj = int(x // world.grid)
                bid = len(xy)
                xy.append((x, y))
                prior.append(world.prior[ci, cj])
                cell.append(ci * world.n + cj)
                row.append(iy)
                col.append(ix)
                self.id_grid[iy, ix] = bid
                self.cell_to_block[ci, cj] = bid

        self.xy = np.array(xy, dtype=float)
        self.prior = np.array(prior, dtype=float)
        self.cell = np.array(cell, dtype=int)
        self.row = np.array(row, dtype=int)
        self.col = np.array(col, dtype=int)
        self.done = np.zeros(len(xy), dtype=bool)
        self.owner = -np.ones(len(xy), dtype=int)

    def __len__(self):
        return len(self.xy)

    # ------------------------------------------------------------------ 路径

    def boustrophedon(self, ids):
        """把一组块排成"之"字：逐行、相邻行方向相反。

        lane_step=2 时每隔一行飞一条航线（100 m 间距），
        中间那行靠视场覆盖，不再单独飞，路径能短一半。
        """
        ids = [int(b) for b in ids if not self.done[b]]
        if not ids:
            return []
        rows = sorted({int(self.row[b]) for b in ids})
        rows = rows[::self.lane_step]

        # 按"这条航线的先验总量"排序：高嫌疑航线先飞
        lanes = []
        for iy in rows:
            row_ids = [b for b in ids if int(self.row[b]) == iy]
            lanes.append((float(self.prior[row_ids].sum()), iy, row_ids))
        lanes.sort(key=lambda x: -x[0])

        ordered = []
        for k, (_, iy, row_ids) in enumerate(lanes):
            row_ids.sort(key=lambda b: self.col[b], reverse=(k % 2 == 1))
            ordered.extend(row_ids)
        return ordered

    # ------------------------------------------------------------------ 分区

    def _prior_seeds(self, k):
        """k-means++ 式选种子：先验高、彼此分散。"""
        B = len(self.xy)
        first = int(np.argmax(self.prior))
        chosen = [first]
        dmin = np.hypot(self.xy[:, 0] - self.xy[first, 0],
                        self.xy[:, 1] - self.xy[first, 1])
        for _ in range(k - 1):
            score = self.prior * (dmin + 50.0)
            nxt = int(np.argmax(score))
            chosen.append(nxt)
            d = np.hypot(self.xy[:, 0] - self.xy[nxt, 0],
                         self.xy[:, 1] - self.xy[nxt, 1])
            dmin = np.minimum(dmin, d)
        return chosen

    def initial_partition(self, uavs, prior_aware=True):
        """测地 Voronoi：从种子同时 BFS，不跨越地图空洞。

        prior_aware=True 时种子按"先验高 + 彼此分散"选，
        区域的形状仍然连续，但会长在高嫌疑区。
        """
        K = len(uavs)
        B = len(self.xy)
        pos = np.array([[u.x, u.y] for u in uavs], dtype=float)
        d = np.hypot(pos[:, None, 0] - self.xy[None, :, 0],
                     pos[:, None, 1] - self.xy[None, :, 1])

        owner = np.full(B, -1, dtype=int)
        q = deque()

        if prior_aware:
            seeds = self._prior_seeds(K)
            for k, b in enumerate(seeds):
                owner[b] = k
                q.append((int(b), k))
        else:
            for k in range(K):
                for b in np.argsort(d[k]):
                    if owner[b] < 0:
                        owner[b] = k
                        q.append((int(b), k))
                        break

        while q:
            b, k = q.popleft()
            iy, ix = int(self.row[b]), int(self.col[b])
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jy, jx = iy + dy, ix + dx
                if not (0 <= jy < self.bw and 0 <= jx < self.bw):
                    continue
                nb = int(self.id_grid[jy, jx])
                if nb >= 0 and owner[nb] < 0:
                    owner[nb] = k
                    q.append((nb, k))

        self.owner[:] = owner
        return np.array([self.prior[owner == k].sum() for k in range(K)])

    def random_partition(self, uavs):
        B = len(self.xy)
        owner = np.repeat(np.arange(len(uavs)), int(np.ceil(B / len(uavs))))[:B]
        np.random.shuffle(owner)
        self.owner[:] = owner
        return np.array([self.prior[owner == k].sum() for k in range(len(uavs))])

    def region_of(self, uid):
        return np.flatnonzero((self.owner == uid) & (~self.done))

    # ------------------------------------------------------------------ 生长

    def grow_region(self, seed, max_prior, owner_uid, max_radius=700.0):
        """从 seed 出发，在无主/未完成的块里长出一片紧凑区域。"""
        free = (self.owner < 0) & (~self.done)
        if not free[seed]:
            return []
        chosen = [seed]
        free[seed] = False
        self.owner[seed] = owner_uid
        load = float(self.prior[seed])
        q = deque([seed])

        while q and load < max_prior:
            b = q.popleft()
            iy, ix = int(self.row[b]), int(self.col[b])
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jy, jx = iy + dy, ix + dx
                if not (0 <= jy < self.bw and 0 <= jx < self.bw):
                    continue
                nb = int(self.id_grid[jy, jx])
                if nb < 0 or not free[nb]:
                    continue
                if math.hypot(self.xy[nb, 0] - self.xy[seed, 0],
                              self.xy[nb, 1] - self.xy[seed, 1]) > max_radius:
                    continue
                free[nb] = False
                self.owner[nb] = owner_uid
                chosen.append(nb)
                load += float(self.prior[nb])
                q.append(nb)
                if load >= max_prior:
                    break
        return chosen

    def release(self, uid):
        """把某架没扫完的块放回池子。"""
        mine = (self.owner == uid) & (~self.done)
        n = int(mine.sum())
        self.owner[mine] = -1
        return n
