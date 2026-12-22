# -*- coding: utf-8 -*-
"""动态协同调度 V2（全队联合匹配 + 访问冗余计数）。

与 dynamic V1 的关系：
    - V1、旧五种策略及正式实验记录保持不变；
    - V2 作为独立策略名 ``dynamic_v2`` 接入，复用 V1 中已经验证过的
      安全/能耗估计、块/格连通生长、之字/最近邻航点、事件与 replay
      任务字段接口（通过继承和组合复用，不修改 V1 文件）；
    - V2 的核心变化是：同一决策时点把所有当前可用 UAV 与所有候选
      工作区（释放到池中的任务 + 由未覆盖块/格连通生长出的新候选区）
      一起送入 ``allocation.solve_allocation``，按三层字典序目标做
      全局批量匹配，而不是按 UAV 顺序逐架挑最划算的任务。

本版真实范围（与 docs/08 一致）：
    - 已实现：可解释工作权重、连通候选工作区生成、显式安全硬约束边、
      三层字典序全局匹配、滚动事件重规划（暂停/故障/返航/烟雾/完成）、
      防抖（只给空闲机派新任务、原机冷却/改派惩罚、周期不抢占）、
      模型内 K 前沿接口、dynamic_v2 专属逐有效格访问计数。
    - 仍是启发式：候选工作区的切分与大小、边上的完工时间/重复风险
      估计、区内之字/最近邻路线本身；因此不是整个多步搜索问题的
      全局最优证明。路线扫掠的进一步优化见 docs/08 的下一阶段。
"""

import math

import numpy as np

from .allocation import Edge, RegionSpec, solve_allocation
from .dynamic import (
    DEFAULT_DYNAMIC, DynamicScheduler, Task, _deep_merge,
)


DEFAULT_DYNAMIC_V2 = _deep_merge(DEFAULT_DYNAMIC, {
    "max_task_queue": 1,
    "replan_period_s": 0.0,
    "matching": {
        "candidate_region_factor": 1.0,
        "transfer_weight": 0.1,
        "duplicate_weight": 0.2,
        "switch_penalty": 1.0,
        "reclaim_penalty": 100.0,
        "capacity_retry_s": 60.0,
    },
    "dispatch": {
        "initial_active_uavs": None,
        "max_dispatched_uavs": None,
    },
    "visits": {
        "enabled": True,
    },
})


class _Candidate:
    """候选工作区（尚未成为 Task 的连通块/格集合，或池中已有 Task）。"""

    __slots__ = ("rid", "source", "kind", "blocks", "cells", "weight",
                 "task", "from_uid", "meta")

    def __init__(self, rid, source, kind, blocks, cells, weight,
                 task=None, from_uid=None, meta=None):
        self.rid = str(rid)
        self.source = source
        self.kind = kind
        self.blocks = tuple(int(b) for b in blocks)
        self.cells = tuple(int(c) for c in cells)
        self.weight = float(weight)
        self.task = task
        self.from_uid = from_uid
        self.meta = meta


class DynamicV2Scheduler(DynamicScheduler):
    name = "dynamic_v2"
    release_on_verify = True

    def __init__(self, cfg):
        merged = _deep_merge(
            DEFAULT_DYNAMIC_V2, (cfg.get("dynamic_v2", {}) or {}))
        cfg_for_super = dict(cfg)
        cfg_for_super["dynamic"] = merged
        super().__init__(cfg_for_super)
        self.cfg_v2 = merged
        self.matching_cfg = _deep_merge(
            DEFAULT_DYNAMIC_V2["matching"],
            merged.get("matching", {}) or {})
        disp = merged.get("dispatch", {}) or {}
        self.max_dispatched = disp.get("max_dispatched_uavs")
        self.track_visits = bool(
            (merged.get("visits", {}) or {}).get("enabled", True))
        self.last_match = None
        self.pool_handoff_from = {}
        self._capacity_next_t = 0.0
        for key in ("match_solves", "matched_edges", "candidate_regions",
                    "released_for_smoke"):
            self.stats.setdefault(key, 0)

    # ------------------------------------------------------------------ 初始化

    def setup(self, sim):
        self.sim = sim
        self.world = sim.world
        self.blocks = sim.blocks
        p = sim.cfg["platform"]
        self.cruise = float(p["cruise_speed"])
        self.cruise_power_w = (
            float(p["power_hover_w"]) + float(p["power_cruise_w"]))
        self.bases = np.array(sim.world.bases, dtype=float)
        self.B = len(self.blocks)
        self.block_task_arr = np.full(self.B, -1, dtype=int)
        n_cells = int(sim.world.n) * int(sim.world.n)
        self.cell_task_arr = np.full(n_cells, -1, dtype=int)
        self.cell_claimed = np.zeros(n_cells, dtype=bool)
        self.tasks = {}
        self.tasks_by_uav = {u.uid: [] for u in sim.uavs}
        self.active_task = {u.uid: None for u in sim.uavs}
        self.next_task_seq = 1
        self.dispatched_uids = set()
        self.pool_handoff_from = {}
        self.last_match = None
        self._capacity_next_t = 0.0
        if self.track_visits:
            sim.world.enable_visit_tracking()
        self._build_block_metrics(sim)
        self.next_replan_t = (
            sim.t + self.replan_period_s
            if self.replan_period_s > 0 else float("inf"))

        active = list(sim.uavs)
        k = self.initial_active
        if self.max_dispatched is not None:
            cap = max(1, int(self.max_dispatched))
            if k is None or int(k) > cap:
                k = cap
        if k is not None:
            k = max(1, int(k))
            if k < len(sim.uavs):
                free = np.flatnonzero(self._free_mask(sim))
                ranked = []
                for u in sim.uavs:
                    scores = self._seed_scores(u, free, sim)
                    best = float(np.max(scores)) if len(scores) else -1.0e18
                    ranked.append((best, -u.uid, u))
                ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
                chosen = {item[2].uid for item in ranked[:k]}
                active = [u for u in sim.uavs if u.uid in chosen]
                for u in sim.uavs:
                    if u.uid not in chosen:
                        u.state = "STANDBY"
                        u.clear_region()
        self._replan_idle(sim, trigger="init", uavs=active, include_new=True)

    # ------------------------------------------------------------------ 访问统计

    def visit_metrics(self):
        """返回 dynamic_v2 逐有效格访问统计（精确到仿真采样步）。"""
        world = self.world
        counts = getattr(world, "visit_counts", None)
        if counts is None:
            return {
                "total_cell_visits": 0,
                "visited_cell_count": 0,
                "first_coverage_cells": 0,
                "repeated_cell_count": 0,
                "duplicate_visits": 0,
                "duplicate_visit_ratio": 0.0,
                "visit_step_samples": 0,
            }
        valid = world.mask.ravel()
        c = counts.ravel()[valid].astype(np.int64)
        total = int(c.sum())
        visited = int((c > 0).sum())
        repeated = int((c >= 2).sum())
        duplicate = int(total - visited)
        ratio = (float(duplicate) / float(total)) if total > 0 else 0.0
        first = int((world.covered & world.mask).sum())
        return {
            "total_cell_visits": total,
            "visited_cell_count": visited,
            "first_coverage_cells": first,
            "repeated_cell_count": repeated,
            "duplicate_visits": duplicate,
            "duplicate_visit_ratio": round(ratio, 6),
            "visit_step_samples": int(getattr(world, "visit_step_samples", 0)),
        }

    # ------------------------------------------------------------------ 几何/边估计

    @staticmethod
    def _sample_polyline(points, step):
        pts = np.asarray(points, dtype=float)
        if len(pts) == 0:
            return pts.reshape(0, 2)
        if len(pts) == 1:
            return pts.copy()
        chunks = [pts[:1]]
        step = max(float(step), 1.0)
        for a, b in zip(pts[:-1], pts[1:]):
            vec = b - a
            length = float(np.hypot(vec[0], vec[1]))
            if length <= 1e-9:
                continue
            n = max(1, int(math.ceil(length / step)))
            ts = (np.arange(1, n + 1, dtype=float) / n)[:, None]
            chunks.append(a[None, :] + ts * vec[None, :])
        return np.vstack(chunks)

    def _polyline_covered_fraction(self, points, world):
        """近似“路线经过已覆盖有效格”的比例（直/折线等距采样）。"""
        if points is None or len(points) == 0:
            return 0.0
        step = max(float(world.grid), 1.0)
        samples = self._sample_polyline(points, step)
        if len(samples) == 0:
            return 0.0
        grid = float(world.grid)
        cols = np.floor(samples[:, 0] / grid).astype(int)
        rows = np.floor(samples[:, 1] / grid).astype(int)
        inb = ((cols >= 0) & (cols < world.n)
               & (rows >= 0) & (rows < world.n))
        if not inb.any():
            return 0.0
        cols = cols[inb]
        rows = rows[inb]
        valid = world.mask[rows, cols]
        if not valid.any():
            return 0.0
        covered = world.covered[rows[valid], cols[valid]]
        return float(covered.mean())

    def _block_meta(self, block_ids):
        ids = [int(b) for b in block_ids if not self.blocks.done[int(b)]]
        if not ids:
            return None
        wp = self.blocks.boustrophedon(ids)
        if not wp:
            return None
        pts = self.blocks.xy[np.asarray(wp, dtype=int)]
        if len(pts) > 1:
            diff = pts[1:] - pts[:-1]
            leg_len = float(np.hypot(diff[:, 0], diff[:, 1]).sum())
        else:
            leg_len = 0.0
        arr = np.asarray(ids, dtype=int)
        eff = np.maximum(self.block_eff[arr], self.min_eff)
        service_s = float(np.sum(self.service_time_per_block_s / eff))
        inner_repeat = self._polyline_covered_fraction(pts, self.world)
        return {
            "kind": "blocks",
            "ids": tuple(ids),
            "wp": wp,
            "pts": pts,
            "leg_len": leg_len,
            "service_s": service_s,
            "inner_repeat": inner_repeat,
            "first_xy": (float(pts[0, 0]), float(pts[0, 1])),
            "last_xy": (float(pts[-1, 0]), float(pts[-1, 1])),
        }

    def _block_meta_safe(self, uav, meta):
        """与 V1 _safe_for_task 同一套保守能耗硬约束，但复用候选几何。"""
        if not uav.alive or meta is None:
            return False
        res = self._reserve_wh(uav)
        if uav.battery <= self.return_energy_wh(uav.x, uav.y) + res:
            return False
        first = meta["first_xy"]
        last = meta["last_xy"]
        dist_to_first = math.hypot(first[0] - uav.x, first[1] - uav.y)
        path = dist_to_first + meta["leg_len"]
        need_service = (path / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        need_return = self.return_energy_wh(last[0], last[1])
        return uav.battery >= need_service + need_return + res

    def _block_edge_data(self, uav, meta):
        if meta is None:
            return {"feasible": False, "travel_s": 0.0, "service_s": 0.0,
                    "load_s": 0.0, "repeat": 0.0}
        first = meta["first_xy"]
        approach_len = math.hypot(first[0] - uav.x, first[1] - uav.y)
        path = approach_len + meta["leg_len"]
        travel_s = (path / self.cruise) if self.cruise > 0 else 0.0
        feasible = self._block_meta_safe(uav, meta)
        approach_pts = ((uav.x, uav.y), first)
        approach_frac = self._polyline_covered_fraction(
            approach_pts, self.world)
        if path > 1e-9:
            repeat = (approach_len * approach_frac
                      + meta["leg_len"] * meta["inner_repeat"]) / path
        else:
            repeat = approach_frac
        return {
            "feasible": bool(feasible),
            "travel_s": float(travel_s),
            "service_s": float(meta["service_s"]),
            "load_s": float(travel_s + meta["service_s"]),
            "repeat": float(repeat),
        }

    def _cell_edge_data(self, uav, cells):
        cov = self.world.covered.ravel()
        ids = [int(c) for c in cells if not cov[int(c)]]
        if not ids or not uav.alive:
            return None
        ordered = self._order_cells_for_uav(ids, uav, self.sim)
        world = self.world
        n = int(world.n)
        grid = float(world.grid)
        xs = np.array([(f % n + 0.5) * grid for f in ordered], dtype=float)
        ys = np.array([(f // n + 0.5) * grid for f in ordered], dtype=float)
        pts = np.column_stack([xs, ys])
        path = math.hypot(xs[0] - uav.x, ys[0] - uav.y)
        if len(xs) > 1:
            path += float(np.hypot(np.diff(xs), np.diff(ys)).sum())
        res = self._reserve_wh(uav)
        feasible = uav.battery > self.return_energy_wh(uav.x, uav.y) + res
        if feasible:
            need_service = (path / self.cruise) / 3600.0 \
                * self.cruise_power_w * self.service_safety_factor
            need_return = self.return_energy_wh(float(xs[-1]), float(ys[-1]))
            feasible = uav.battery >= need_service + need_return + res
        arr = np.asarray(ids, dtype=int)
        eff = np.maximum(self.cell_eff_flat[arr], self.min_eff)
        service_s = float(np.sum(self.service_time_per_cell_s / eff))
        travel_s = (path / self.cruise) if self.cruise > 0 else 0.0
        repeat = self._polyline_covered_fraction(pts, world)
        return {
            "feasible": bool(feasible),
            "travel_s": float(travel_s),
            "service_s": service_s,
            "load_s": float(travel_s + service_s),
            "repeat": float(repeat),
        }

    def _headroom_best(self, eligible):
        return max(eligible, key=lambda u: (self._headroom_wh(u), -u.uid))

    # ------------------------------------------------------------------ 候选工作区

    def _candidate_from_pool(self, task):
        if task.kind == "cells":
            cov = self.world.covered.ravel()
            cells = tuple(sorted(int(c) for c in task.cells
                                 if not cov[int(c)]))
            if not cells:
                return None
            arr = np.asarray(cells, dtype=int)
            weight = float(self.cell_priority_flat[arr].sum())
            if weight <= 0.0:
                return None
            eff = np.maximum(self.cell_eff_flat[arr], self.min_eff)
            meta = {
                "kind": "cells",
                "ids": cells,
                "service_s": float(
                    np.sum(self.service_time_per_cell_s / eff)),
            }
            return _Candidate(
                task.tid, "pool", "cells", (), cells, weight,
                task=task, from_uid=self.pool_handoff_from.get(task.seq),
                meta=meta)
        blocks = tuple(sorted(int(b) for b in task.blocks
                              if not self.blocks.done[int(b)]))
        if not blocks:
            return None
        meta = self._block_meta(blocks)
        if meta is None:
            return None
        arr = np.asarray(meta["ids"], dtype=int)
        weight = float(self.block_priority[arr].sum())
        if weight <= 0.0:
            return None
        return _Candidate(
            task.tid, "pool", "blocks", blocks, (), weight,
            task=task, from_uid=self.pool_handoff_from.get(task.seq),
            meta=meta)

    def _generate_block_candidates(self, eligible, sim, limit):
        free = self._free_mask(sim)
        free_count = int(free.sum())
        if free_count == 0 or not eligible:
            return []
        active_count = max(1, len(eligible))
        cap_share = int(math.ceil(
            free_count / active_count * self.task_size_factor))
        max_blocks = max(1, min(free_count, cap_share, self.max_task_blocks))
        remaining = free.copy()
        out = []
        attempts = 0
        max_attempts = max(1, limit * 3)
        while len(out) < limit and remaining.any() and attempts < max_attempts:
            attempts += 1
            idx = np.flatnonzero(remaining)
            seed = int(idx[int(np.argmax(self.block_priority[idx]))])
            grown = self._grow_task_blocks(seed, max_blocks, remaining)
            if not grown:
                remaining[seed] = False
                continue
            # 本轮的候选彼此不重叠；未选中的块仍保持自由，下一轮可再生成。
            for b in grown:
                remaining[int(b)] = False
            meta = self._block_meta(grown)
            if meta is None:
                continue
            if not any(self._block_meta_safe(u, meta) for u in eligible):
                u = self._headroom_best(eligible)
                chunk = self._chunk_for_blocks(u, list(grown), sim)
                if not chunk:
                    continue
                meta = self._block_meta(chunk)
                if meta is None or not self._block_meta_safe(u, meta):
                    continue
            arr = np.asarray(meta["ids"], dtype=int)
            weight = float(self.block_priority[arr].sum())
            if weight <= 0.0:
                continue
            out.append(_Candidate(
                f"new-blocks-{len(out) + 1}", "new", "blocks",
                meta["ids"], (), weight, meta=meta))
        return out

    def _generate_cell_candidates(self, eligible, sim, limit):
        free = self._cleanup_free_mask(sim)
        free_count = int(free.sum())
        if free_count == 0 or not eligible:
            return []
        active_count = max(1, len(eligible))
        cap_share = int(math.ceil(
            free_count / active_count * self.cleanup_task_size_factor))
        max_cells = max(
            1, min(free_count, cap_share, self.max_cleanup_cells))
        remaining = free.copy()
        out = []
        attempts = 0
        max_attempts = max(1, limit * 3)
        while len(out) < limit and remaining.any() and attempts < max_attempts:
            attempts += 1
            idx = np.flatnonzero(remaining)
            seed = int(idx[int(np.argmax(self.cell_priority_flat[idx]))])
            grown = self._grow_cell_subset(seed, max_cells, remaining)
            if not grown:
                remaining[seed] = False
                continue
            for c in grown:
                remaining[int(c)] = False
            cells = [int(c) for c in grown]
            data_any = any(
                (self._cell_edge_data(u, cells) or {}).get("feasible", False)
                for u in eligible)
            if not data_any:
                u = self._headroom_best(eligible)
                chunk = self._chunk_for_cells(u, cells, sim)
                if not chunk:
                    continue
                cells = chunk
                data = self._cell_edge_data(u, cells)
                if data is None or not data["feasible"]:
                    continue
            arr = np.asarray(cells, dtype=int)
            weight = float(self.cell_priority_flat[arr].sum())
            if weight <= 0.0:
                continue
            eff = np.maximum(self.cell_eff_flat[arr], self.min_eff)
            meta = {
                "kind": "cells",
                "ids": tuple(sorted(cells)),
                "service_s": float(
                    np.sum(self.service_time_per_cell_s / eff)),
            }
            out.append(_Candidate(
                f"new-cells-{len(out) + 1}", "new", "cells", (),
                meta["ids"], weight, meta=meta))
        return out

    def _secondary_cost(self, uav, cand, edge_data, sim):
        m = self.matching_cfg
        transfer = float(m["transfer_weight"]) * (
            edge_data["travel_s"] / max(self.time_scale_s, 1e-9))
        duplicate = float(m["duplicate_weight"]) * edge_data["repeat"]
        switch = 0.0
        last = cand.from_uid
        last_t = -1.0e9
        if cand.task is not None:
            if last is None:
                last = cand.task.last_owner_uid
            last_t = float(cand.task.last_release_t)
        if last is not None:
            if int(last) == int(uav.uid):
                if (sim.t - last_t) < self.min_reassign_interval_s:
                    switch = float(m["reclaim_penalty"])
            else:
                switch = float(m["switch_penalty"])
        return float(transfer + duplicate + switch)

    def _build_edges(self, eligible, candidates, sim):
        edges = {}
        for j, cand in enumerate(candidates):
            meta = cand.meta
            if cand.kind == "blocks":
                for i, uav in enumerate(eligible):
                    data = self._block_edge_data(uav, meta)
                    sec = self._secondary_cost(uav, cand, data, sim)
                    edges[(i, j)] = Edge(
                        feasible=data["feasible"],
                        load_s=data["load_s"],
                        secondary=sec,
                        info={
                            "travel_s": data["travel_s"],
                            "service_s": data["service_s"],
                            "repeat": data["repeat"],
                        })
            else:
                cells = list(cand.cells)
                for i, uav in enumerate(eligible):
                    data = self._cell_edge_data(uav, cells)
                    if data is None:
                        data = {"feasible": False, "travel_s": 0.0,
                                "service_s": 0.0, "load_s": 0.0,
                                "repeat": 0.0}
                    sec = self._secondary_cost(uav, cand, data, sim)
                    edges[(i, j)] = Edge(
                        feasible=data["feasible"],
                        load_s=data["load_s"],
                        secondary=sec,
                        info={
                            "travel_s": data["travel_s"],
                            "service_s": data["service_s"],
                            "repeat": data["repeat"],
                        })
        return edges

    # ------------------------------------------------------------------ 任务落盘与匹配

    def _ensure_task_for_candidate(self, cand, sim):
        if cand.source == "pool":
            return cand.task
        seq = self.next_task_seq
        self.next_task_seq += 1
        if cand.kind == "blocks":
            task = Task(seq, cand.blocks, sim.t)
            self.tasks[seq] = task
            for b in task.blocks:
                b = int(b)
                self.block_task_arr[b] = seq
                self.blocks.owner[b] = -1
            self.stats["tasks_created"] += 1
            return task
        task = Task(seq, [], sim.t, cells=cand.cells)
        self.tasks[seq] = task
        for c in task.cells:
            c = int(c)
            self.cell_claimed[c] = True
            self.cell_task_arr[c] = seq
        self.stats["tasks_created"] += 1
        self.stats["cleanup_tasks"] += 1
        return task

    @staticmethod
    def _match_info(cand, edge, trigger):
        info = edge.info or {}
        return (
            f"trig={trigger} src={cand.source} "
            f"weight={cand.weight:.2f} load={edge.load_s:.1f}s "
            f"secondary={edge.secondary:.3f} "
            f"travel={float(info.get('travel_s', 0.0)):.1f}s "
            f"repeat={float(info.get('repeat', 0.0)):.2f}")

    def _record_last_match(self, trigger, eligible, candidates, result, edges):
        if result is None:
            self.last_match = {
                "trigger": trigger,
                "uav_ids": [int(u.uid) for u in eligible],
                "candidates": [c.rid for c in candidates],
                "matched": [],
                "total_weight": 0.0,
                "max_load_s": 0.0,
                "total_secondary": 0.0,
                "feasible_edges": sum(
                    1 for e in edges.values() if e.feasible),
            }
            return
        self.last_match = {
            "trigger": trigger,
            "uav_ids": [int(u.uid) for u in eligible],
            "candidates": [c.rid for c in candidates],
            "matched": [
                {
                    "uav_id": int(eligible[i].uid),
                    "region_id": candidates[j].rid,
                    "weight": float(candidates[j].weight),
                    "load_s": float(edge.load_s),
                    "secondary": float(edge.secondary),
                }
                for i, j, edge in result.matched
            ],
            "total_weight": float(result.total_weight),
            "max_load_s": float(result.max_load_s),
            "total_secondary": float(result.total_secondary),
            "feasible_edges": sum(
                1 for e in edges.values() if e.feasible),
        }

    def _replan_idle(self, sim, trigger, exclude=(), uavs=None,
                     include_new=True):
        """对当前空闲/受影响 UAV 与候选工作区做一次全局批量匹配。"""
        self.sync_tasks(sim)
        excluded = set(int(x) for x in exclude)
        if uavs is not None:
            pool_uavs = sorted(uavs, key=lambda u: u.uid)
        else:
            pool_uavs = sorted(sim.uavs, key=lambda u: u.uid)
        eligible = []
        for u in pool_uavs:
            if u.uid in excluded or not u.alive or u.state != "SEARCH":
                continue
            owned = [
                seq for seq in self.tasks_by_uav.get(u.uid, [])
                if seq in self.tasks
                and self.tasks[seq].owner == u.uid
                and self.tasks[seq].remaining
            ]
            if owned:
                continue
            if self._headroom_wh(u) <= 0:
                continue
            eligible.append(u)
        if not eligible:
            self._record_last_match(trigger, [], [], None, {})
            return []

        candidates = []
        pool_seqs = sorted(
            seq for seq, task in self.tasks.items()
            if task.owner is None and task.remaining)
        for seq in pool_seqs:
            cand = self._candidate_from_pool(self.tasks[seq])
            if cand is not None:
                candidates.append(cand)
        if include_new:
            factor = float(self.matching_cfg.get(
                "candidate_region_factor", 1.0))
            limit = max(1, int(math.ceil(len(eligible) * factor)))
            limit = min(limit, 32)
            if np.any(self._free_mask(sim)):
                new = self._generate_block_candidates(
                    eligible, sim, limit)
                if not new:
                    new = self._generate_cell_candidates(
                        eligible, sim, limit)
            else:
                new = self._generate_cell_candidates(
                    eligible, sim, limit)
            candidates.extend(new)
        self.stats["candidate_regions"] = (
            self.stats.get("candidate_regions", 0) + len(candidates))
        if not candidates:
            self._record_last_match(trigger, eligible, [], None, {})
            return []

        regions = [
            RegionSpec(rid=cand.rid, weight=cand.weight, payload=cand)
            for cand in candidates
        ]
        edges = self._build_edges(eligible, candidates, sim)
        uav_ids = [int(u.uid) for u in eligible]
        result = solve_allocation(uav_ids, regions, edges)
        self._record_last_match(
            trigger, eligible, candidates, result, edges)

        matched = []
        for i, j, edge in result.matched:
            uav = eligible[i]
            cand = candidates[j]
            task = self._ensure_task_for_candidate(cand, sim)
            if task is None:
                continue
            from_uid = cand.from_uid if cand.source == "pool" else None
            kind = "handoff" if from_uid is not None else "assignment"
            ok = self._assign_task(
                task, uav, sim, from_uid=from_uid, kind=kind,
                reason=f"match_v2:{trigger}",
                info=self._match_info(cand, edge, trigger))
            if ok:
                matched.append((int(uav.uid), int(task.seq)))
            if cand.source == "pool":
                self.pool_handoff_from.pop(task.seq, None)
        self.stats["match_solves"] = self.stats.get("match_solves", 0) + 1
        self.stats["matched_edges"] = (
            self.stats.get("matched_edges", 0) + len(matched))
        return matched

    # ------------------------------------------------------------------ 仿真回调

    def assign_region(self, uav, sim):
        self.sync_tasks(sim)
        seq = self.active_task.get(uav.uid)
        if seq is not None:
            task = self.tasks.get(seq)
            if task is not None and task.owner == uav.uid and task.remaining:
                if self._set_task_waypoints(uav, task, sim):
                    return True
            self.active_task[uav.uid] = None
        owned = self.tasks_by_uav.get(uav.uid, [])
        while owned:
            seq = owned[0]
            task = self.tasks.get(seq)
            if task is not None and task.owner == uav.uid and task.remaining:
                self.active_task[uav.uid] = seq
                if self._set_task_waypoints(uav, task, sim):
                    return True
                self.active_task[uav.uid] = None
            owned.pop(0)
        self._replan_idle(sim, trigger="request", include_new=True)
        owned = self.tasks_by_uav.get(uav.uid, [])
        if not owned:
            return False
        seq = owned[0]
        task = self.tasks.get(seq)
        if task is None or not task.remaining:
            return False
        self.active_task[uav.uid] = seq
        if not self._set_task_waypoints(uav, task, sim):
            self.active_task[uav.uid] = None
            return False
        return True

    def release_uav(self, uav, sim, reason="release"):
        self._release_uav_tasks(uav, sim, reason)
        if not sim.mission_complete:
            self._replan_idle(
                sim, trigger="release", exclude={uav.uid},
                include_new=False)

    def on_candidate_found(self, uav, cand, sim):
        if not self.verify_pause:
            self._instant_verify(uav, cand, sim)
            return False
        self._release_uav_tasks(uav, sim, "verify_pause")
        uav.clear_region()
        if not sim.mission_complete:
            self._replan_idle(
                sim, trigger="verify_pause", exclude={uav.uid},
                include_new=False)
        return True

    def on_failure(self, uav, sim):
        self.stats["failures"] += 1
        seqs = list(self.tasks_by_uav.get(uav.uid, []))
        self.tasks_by_uav[uav.uid] = []
        self.active_task[uav.uid] = None
        sim.emit(
            "failure", uav_id=uav.uid,
            message=(f"uav_failure at t={sim.t:.1f}s; "
                     f"owned_tasks={len(seqs)}"))
        self.sync_tasks(sim)
        detached = []
        for seq in seqs:
            task = self.tasks.get(seq)
            if task is None:
                continue
            if task.kind == "cells":
                cov = self.world.covered.ravel()
                remaining = [int(c) for c in task.cells if not cov[int(c)]]
                task.cells = set(remaining)
                if not remaining:
                    self._remove_task(seq)
                    continue
            else:
                remaining = [int(b) for b in task.blocks
                             if not self.blocks.done[int(b)]]
                task.blocks = set(remaining)
                if not remaining:
                    self._remove_task(seq)
                    continue
                self.blocks.owner[remaining] = -1
            task.owner = None
            task.last_owner_uid = uav.uid
            task.last_release_t = sim.t
            self.pool_handoff_from[seq] = uav.uid
            detached.append(seq)
        if not sim.mission_complete:
            result = self._replan_idle(
                sim, trigger="failure", exclude={uav.uid},
                include_new=False)
            matched_seq = {seq for _, seq in result}
            for seq in detached:
                if seq in matched_seq:
                    continue
                task = self.tasks.get(seq)
                if task is None:
                    self.pool_handoff_from.pop(seq, None)
                    continue
                self.pool_handoff_from.pop(seq, None)
                self.stats["releases"] += 1
                if task.kind == "cells":
                    count_msg = f"cells={len(task.cells)}"
                else:
                    count_msg = f"blocks={len(task.blocks)}"
                sim.emit(
                    "release", uav_id=uav.uid, task_id=task.tid,
                    message=f"failure_no_successor; {count_msg}")

    # ------------------------------------------------------------------ 烟雾/周期/容量

    def _task_overlaps_region(self, task, region):
        flat_region = region.ravel()
        if task.kind == "cells":
            return any(bool(flat_region[int(c)]) for c in task.cells)
        for b in task.blocks:
            b = int(b)
            flat = int(self.blocks.cell[b])
            if 0 <= flat < len(flat_region) and flat_region[flat]:
                return True
        return False

    def _release_owned_task(self, task, sim, reason):
        owner_uid = task.owner
        if owner_uid is None:
            return
        if task.kind == "cells":
            cov = self.world.covered.ravel()
            remaining = [int(c) for c in task.cells if not cov[int(c)]]
            task.cells = set(remaining)
            if not remaining:
                self._remove_task(task.seq)
                return
            count_msg = f"cells={len(remaining)}"
        else:
            remaining = [int(b) for b in task.blocks
                         if not self.blocks.done[int(b)]]
            task.blocks = set(remaining)
            if not remaining:
                self._remove_task(task.seq)
                return
            self.blocks.owner[remaining] = -1
            count_msg = f"blocks={len(remaining)}"
        queue = self.tasks_by_uav.get(owner_uid, [])
        if task.seq in queue:
            queue.remove(task.seq)
        if self.active_task.get(owner_uid) == task.seq:
            self.active_task[owner_uid] = None
        owner = sim.uavs[owner_uid]
        owner.clear_region()
        task.owner = None
        task.last_owner_uid = owner_uid
        task.last_release_t = sim.t
        self.stats["releases"] += 1
        sim.emit(
            "release", uav_id=owner_uid, task_id=task.tid,
            message=f"{reason}; {count_msg}")

    def _apply_smoke_change(self, spec, sim):
        world = self.world
        if "x" in spec and "y" in spec:
            cx, cy = float(spec["x"]), float(spec["y"])
        else:
            fx = float(spec.get("fx", 0.5))
            fy = float(spec.get("fy", 0.5))
            cx, cy = fx * world.size, fy * world.size
        radius = float(spec.get("radius_m", 600.0))
        factor = float(spec.get("factor", 1.5))
        xs = (np.arange(world.n) + 0.5) * world.grid
        ys = (np.arange(world.n) + 0.5) * world.grid
        region = world.mask & (
            (xs[None, :] - cx) ** 2
            + (ys[:, None] - cy) ** 2 <= radius * radius)
        world.smoke[region] = np.clip(
            world.smoke[region] * factor, 0.0, 0.20)
        sim.smoke_revision = int(getattr(sim, "smoke_revision", 0)) + 1
        self._refresh_priority()
        self.stats["smoke_changes"] += 1
        affected = []
        for seq, task in sorted(self.tasks.items()):
            if task.owner is None or not task.remaining:
                continue
            if self._task_overlaps_region(task, region):
                affected.append(seq)
        sim.emit(
            "smoke_change",
            message=(
                f"t={float(spec.get('t_s', sim.t)):g}s "
                f"center=({cx:.0f},{cy:.0f})m radius={radius:.0f}m "
                f"factor={factor:.2f} cells={int(region.sum())}; "
                f"affected_tasks={len(affected)}; replan"))
        for seq in affected:
            task = self.tasks.get(seq)
            if task is None or task.owner is None:
                continue
            self._release_owned_task(task, sim, "smoke_affected")
            self.stats["released_for_smoke"] = (
                self.stats.get("released_for_smoke", 0) + 1)
        if affected:
            self.stats["replans"] += 1
            self._capacity_next_t = 0.0
            self._replan_idle(
                sim, trigger="smoke_change", include_new=False)

    def on_step(self, sim):
        while (self.smoke_idx < len(self.smoke_schedule)
               and sim.t >= float(
                   self.smoke_schedule[self.smoke_idx].get("t_s", 0.0))):
            self._apply_smoke_change(
                self.smoke_schedule[self.smoke_idx], sim)
            self.smoke_idx += 1
        if self.replan_period_s > 0 and sim.t >= self.next_replan_t:
            self.stats["replans"] += 1
            # 周期重规划只补空闲机，不抢占/改派已有任务，避免无事件抖动。
            self._replan_idle(sim, trigger="periodic", include_new=True)
            while self.next_replan_t <= sim.t:
                self.next_replan_t += self.replan_period_s
        self._ensure_capacity(sim)

    def _ensure_capacity(self, sim):
        if sim.mission_complete or self.is_completion_reached(sim):
            return
        if not np.any(self.world.mask & ~self.world.covered):
            return
        active_capable = [
            u for u in sim.uavs
            if u.alive and u.state in ("SEARCH", "VERIFY", "BROADCAST")]
        if active_capable:
            return
        if sim.t + 1e-9 < self._capacity_next_t:
            return
        standby = sorted(
            (u for u in sim.uavs if u.alive and u.state == "STANDBY"),
            key=lambda u: u.uid)
        if not standby:
            return
        if self.max_dispatched is not None:
            remaining_cap = max(1, int(self.max_dispatched)) \
                - len(self.dispatched_uids)
            if remaining_cap <= 0:
                return
            standby = standby[:remaining_cap]
        self._capacity_next_t = sim.t + max(
            float(self.matching_cfg.get("capacity_retry_s", 60.0)), 1.0)
        for u in standby:
            u.state = "SEARCH"
        matched = self._replan_idle(
            sim, trigger="capacity", uavs=standby, include_new=True)
        assigned = {uid for uid, _ in matched}
        for u in standby:
            if u.uid not in assigned and u.state == "SEARCH":
                u.state = "STANDBY"
                u.clear_region()

    def scenario_conditions(self, sim):
        out = super().scenario_conditions(sim)
        out["assignment_rule"] = "global_batch_matching_lexicographic"
        out["visit_counting"] = "sim_step_effective_cells"
        return out
