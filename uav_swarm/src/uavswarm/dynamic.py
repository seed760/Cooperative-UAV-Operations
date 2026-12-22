# -*- coding: utf-8 -*-
"""动态协同调度 V1（事件驱动滚动重规划启发式）。

定位：
- 保留现有 region / nearest / random / raster / scanonly 基线不动；
- 新增 dynamic 模式：把未覆盖任务块组织成 task，按可解释效用
  分配给无人机，并在核实暂停、恢复、坠机、烟雾变化、任务完成时重规划；
- 只使用仿真当前可观测状态（覆盖、先验、烟雾、机队状态），不读取
  未揭示候选点真值，不声称全局最优。

主要策略：
- 任务效用：高嫌疑价值 × 烟雾效率，折扣飞行/服务代价与无人机安全余量；
- 任务黏性：已开始执行的任务不中途抢占；释放任务优先给其他可用机，
  同一架机在冷却期内不立即收回刚释放的任务；
- 切换门槛：烟雾/周期重规划只有在效用提升超过 switch_margin、冷却已过
  且该任务切换次数未超上限时才交接（防抖）；
- 少派机：可通过 dispatch.initial_active_uavs 只派部分无人机，其余在
  基地 STANDBY；优先复用已在空机，只有没有可用在空机时才启用备份机；
- 返航安全：按当前位置到最近基地的估计返航能耗 + 电池储备做硬约束，
  不够安全余量不派新任务，并在飞行中提前触发 RTL。
"""

import heapq
import math

import numpy as np

from .spatial import high_suspicion_mask


def _deep_merge(base, over):
    out = dict(base)
    for key, value in (over or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


DEFAULT_DYNAMIC = {
    "weights": {
        "high_suspicion_bonus": 0.8,
        "smoke_weight": 1.0,
        "travel_weight": 0.5,
        "service_weight": 0.3,
        "battery_weight": 0.5,
        "dispatch_penalty": 0.15,
    },
    "time_scale_s": 600.0,
    "service_time_per_block_s": 6.0,
    "est_path_m_per_block": 30.0,
    "service_time_per_cell_s": 2.0,
    "est_path_m_per_cell": 30.0,
    "max_cleanup_cells": 60,
    "cleanup_task_size_factor": 1.2,
    "cleanup_travel_tau_s": 120.0,
    "min_eff": 0.15,
    "margin_ref_frac": 0.25,
    "task_size_factor": 1.4,
    "min_task_blocks": 12,
    "max_task_blocks": 120,
    "max_task_queue": 2,
    "replan_period_s": 60.0,
    "stability": {
        "min_reassign_interval_s": 60.0,
        "switch_margin": 0.15,
        "max_task_switches": 3,
        "queue_penalty": 0.25,
    },
    "return": {
        "reserve_battery_frac": 0.10,
        "return_safety_factor": 1.20,
        "service_safety_factor": 1.15,
    },
    "dispatch": {
        "initial_active_uavs": None,
    },
    "verify_pause": True,
    "smoke_changes": [],
    "completion": {
        "raw_coverage_target": 1.0,
    },
}


class Task:
    __slots__ = ("seq", "tid", "kind", "blocks", "cells", "owner", "created_t",
                 "last_owner_uid", "last_release_t", "last_switch_t",
                 "switches")

    def __init__(self, seq, blocks, created_t, cells=None):
        self.seq = int(seq)
        self.tid = f"T{self.seq:04d}"
        self.blocks = set(int(b) for b in blocks)
        self.cells = set(int(c) for c in (cells or ()))
        self.kind = "cells" if self.cells else "blocks"
        self.owner = None
        self.created_t = float(created_t)
        self.last_owner_uid = None
        self.last_release_t = -1.0e9
        self.last_switch_t = -1.0e9
        self.switches = 0

    @property
    def remaining(self):
        return len(self.blocks) + len(self.cells)


class DynamicScheduler:
    name = "dynamic"
    release_on_verify = True

    def __init__(self, cfg):
        self.cfg = cfg
        self.cfg_dyn = _deep_merge(DEFAULT_DYNAMIC, cfg.get("dynamic", {}) or {})
        w = self.cfg_dyn["weights"]
        self.high_bonus = float(w["high_suspicion_bonus"])
        self.smoke_weight = float(w["smoke_weight"])
        self.travel_weight = float(w["travel_weight"])
        self.service_weight = float(w["service_weight"])
        self.battery_weight = float(w["battery_weight"])
        self.dispatch_penalty = float(w["dispatch_penalty"])
        self.time_scale_s = float(self.cfg_dyn["time_scale_s"])
        self.service_time_per_block_s = float(self.cfg_dyn["service_time_per_block_s"])
        self.est_path_m_per_block = float(self.cfg_dyn["est_path_m_per_block"])
        self.service_time_per_cell_s = float(self.cfg_dyn["service_time_per_cell_s"])
        self.est_path_m_per_cell = float(self.cfg_dyn["est_path_m_per_cell"])
        self.max_cleanup_cells = int(self.cfg_dyn["max_cleanup_cells"])
        self.cleanup_task_size_factor = float(
            self.cfg_dyn["cleanup_task_size_factor"])
        self.cleanup_travel_tau_s = float(self.cfg_dyn["cleanup_travel_tau_s"])
        self.min_eff = float(self.cfg_dyn["min_eff"])
        self.margin_ref_frac = float(self.cfg_dyn["margin_ref_frac"])
        self.task_size_factor = float(self.cfg_dyn["task_size_factor"])
        self.min_task_blocks = int(self.cfg_dyn["min_task_blocks"])
        self.max_task_blocks = int(self.cfg_dyn["max_task_blocks"])
        self.max_task_queue = int(self.cfg_dyn["max_task_queue"])
        self.replan_period_s = float(self.cfg_dyn["replan_period_s"])
        st = self.cfg_dyn["stability"]
        self.min_reassign_interval_s = float(st["min_reassign_interval_s"])
        self.switch_margin = float(st["switch_margin"])
        self.max_task_switches = int(st["max_task_switches"])
        self.queue_penalty = float(st["queue_penalty"])
        ret = self.cfg_dyn["return"]
        self.reserve_battery_frac = float(ret["reserve_battery_frac"])
        self.return_safety_factor = float(ret["return_safety_factor"])
        self.service_safety_factor = float(ret["service_safety_factor"])
        self.initial_active = self.cfg_dyn["dispatch"].get("initial_active_uavs")
        self.verify_pause = bool(self.cfg_dyn["verify_pause"])
        comp = self.cfg_dyn.get("completion") or {}
        self.raw_coverage_target = float(comp.get("raw_coverage_target", 1.0))
        if not (0.0 < self.raw_coverage_target <= 1.0):
            raise ValueError(
                f"dynamic.completion.raw_coverage_target 应在 (0,1]，实际 "
                f"{self.raw_coverage_target}")
        self.completion_time = None
        self.smoke_schedule = sorted(
            [dict(s) for s in (self.cfg_dyn.get("smoke_changes") or [])],
            key=lambda s: float(s.get("t_s", 0.0)))
        self.smoke_idx = 0
        self.next_replan_t = 0.0

        self.sim = None
        self.world = None
        self.blocks = None
        self.tasks = {}
        self.tasks_by_uav = {}
        self.active_task = {}
        self.block_task_arr = None
        self.cell_task_arr = None
        self.cell_claimed = None
        self.next_task_seq = 1
        self.dispatched_uids = set()
        self.stats = {
            "tasks_created": 0, "assignments": 0, "releases": 0,
            "handoffs": 0, "pauses": 0, "resumes": 0, "verifications": 0,
            "failures": 0, "smoke_changes": 0, "replans": 0,
            "switches": 0, "dispatched": 0, "cleanup_tasks": 0,
        }

    # ------------------------------------------------------------------ 初始化

    def setup(self, sim):
        self.sim = sim
        self.world = sim.world
        self.blocks = sim.blocks
        p = sim.cfg["platform"]
        self.cruise = float(p["cruise_speed"])
        self.cruise_power_w = float(p["power_hover_w"]) + float(p["power_cruise_w"])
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
        self._build_block_metrics(sim)
        self.next_replan_t = (sim.t + self.replan_period_s
                              if self.replan_period_s > 0 else float("inf"))

        # 少派机：按初始种子潜力挑选前 K 架，其余在基地 STANDBY
        active = list(sim.uavs)
        k = self.initial_active
        if k is not None:
            k = int(k)
            if k < 1:
                k = 1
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
        for u in sorted(active, key=lambda x: x.uid):
            self._assign_new_task(u, sim, trigger="init")

    def _build_block_metrics(self, sim):
        world = sim.world
        blocks = sim.blocks
        self.mean_prior = (float(world.prior[world.mask].mean())
                           if world.mask.any() else 1.0)
        self.block_rel_prior = blocks.prior / max(self.mean_prior, 1e-12)
        self.high_mask = high_suspicion_mask(world, 0.95)
        self.valid_cells_flat = np.flatnonzero(world.mask.ravel())
        self.valid_cell_count = int(len(self.valid_cells_flat))
        self.rel_prior_flat = world.prior.ravel() / max(self.mean_prior, 1e-12)
        self.high_flat = self.high_mask.ravel().astype(float)
        ci = np.clip((blocks.xy[:, 1] // world.grid).astype(int), 0, world.n - 1)
        cj = np.clip((blocks.xy[:, 0] // world.grid).astype(int), 0, world.n - 1)
        self.block_high = self.high_mask[ci, cj]
        self._refresh_priority()

    def _refresh_priority(self):
        blocks = self.blocks
        world = self.world
        beta = np.array([world.beta_at(float(x), float(y))
                         for x, y in blocks.xy], dtype=float)
        self.block_beta = beta
        self.block_eff = np.exp(-float(world.k_smoke) * beta)
        value = self.block_rel_prior * (
            1.0 + self.high_bonus * self.block_high.astype(float))
        self.block_value = value
        self.block_priority = value * np.power(
            np.maximum(self.block_eff, self.min_eff), self.smoke_weight)
        self.cell_eff_flat = np.exp(
            -float(world.k_smoke) * world.smoke.ravel().astype(float))
        cell_value = self.rel_prior_flat * (1.0 + self.high_bonus * self.high_flat)
        self.cell_value_flat = cell_value
        self.cell_priority_flat = cell_value * np.power(
            np.maximum(self.cell_eff_flat, self.min_eff), self.smoke_weight)

    # ------------------------------------------------------------------ 能耗/安全

    def _reserve_wh(self, uav):
        return self.reserve_battery_frac * uav.battery0

    def return_energy_wh(self, x, y):
        """从 (x, y) 直飞最近基地的保守能耗估计（Wh）。"""
        d = float(np.min(np.hypot(self.bases[:, 0] - x, self.bases[:, 1] - y)))
        return (d / self.cruise) / 3600.0 * self.cruise_power_w * self.return_safety_factor

    def needs_safety_return(self, uav):
        if not uav.alive:
            return False
        need = self.return_energy_wh(uav.x, uav.y) + self._reserve_wh(uav)
        return uav.battery <= need

    def _headroom_wh(self, uav):
        return (uav.battery - self.return_energy_wh(uav.x, uav.y)
                - self._reserve_wh(uav))

    def _max_blocks_by_energy(self, uav):
        headroom = self._headroom_wh(uav)
        if headroom <= 0:
            return 0
        per_block = (self.est_path_m_per_block / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        if per_block <= 0:
            return self.B
        return max(1, int(headroom / per_block))

    def _safe_for_task(self, uav, block_ids, sim):
        ids = [int(b) for b in block_ids if not self.blocks.done[int(b)]]
        if not uav.alive or not ids:
            return False
        res = self._reserve_wh(uav)
        ret_here = self.return_energy_wh(uav.x, uav.y)
        if uav.battery <= ret_here + res:
            return False
        wp = self.blocks.boustrophedon(ids)
        if not wp:
            return False
        xy = self.blocks.xy
        path = math.hypot(xy[wp[0], 0] - uav.x, xy[wp[0], 1] - uav.y)
        for a, b in zip(wp[:-1], wp[1:]):
            path += math.hypot(xy[b, 0] - xy[a, 0], xy[b, 1] - xy[a, 1])
        need_service = (path / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        last = wp[-1]
        need_return = self.return_energy_wh(float(xy[last, 0]), float(xy[last, 1]))
        return uav.battery >= need_service + need_return + res

    def _max_cells_by_energy(self, uav):
        headroom = self._headroom_wh(uav)
        if headroom <= 0:
            return 0
        per_cell = (self.est_path_m_per_cell / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        if per_cell <= 0:
            return self.valid_cell_count
        return max(1, int(headroom / per_cell))

    def _feasible_cleanup_cells(self, uav, free_mask, sim):
        """按“单格往返 + 电池储备”筛出 uav 至少能安全飞到并返航的未覆盖格。"""
        world = self.world
        n = int(world.n)
        grid = float(world.grid)
        idx = np.flatnonzero(free_mask)
        if len(idx) == 0:
            return idx
        xs = (idx % n + 0.5) * grid
        ys = (idx // n + 0.5) * grid
        d = np.hypot(xs - uav.x, ys - uav.y)
        need_service = (d / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        db = np.sqrt((xs[None, :] - self.bases[:, 0][:, None]) ** 2
                     + (ys[None, :] - self.bases[:, 1][:, None]) ** 2).min(axis=0)
        need_return = (db / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.return_safety_factor
        ok = uav.battery >= need_service + need_return + self._reserve_wh(uav)
        return idx[ok]

    def _order_cells_for_uav(self, cells, uav, sim):
        """按最近邻顺序排列未覆盖格，确定性（平局按格索引）。"""
        world = sim.world
        n = int(world.n)
        grid = float(world.grid)
        cov = world.covered.ravel()
        rem = sorted(int(c) for c in cells if not cov[int(c)])
        out = []
        cx, cy = uav.x, uav.y
        while rem:
            arr = np.fromiter(rem, dtype=int)
            xs = (arr % n + 0.5) * grid
            ys = (arr // n + 0.5) * grid
            d2 = (xs - cx) ** 2 + (ys - cy) ** 2
            idx = int(np.argmin(d2))
            f = rem.pop(idx)
            out.append(f)
            cx, cy = float(xs[idx]), float(ys[idx])
        return out

    def _safe_for_cells(self, uav, cells, sim):
        world = sim.world
        cov = world.covered.ravel()
        ids = [int(c) for c in cells if not cov[int(c)]]
        if not uav.alive or not ids:
            return False
        res = self._reserve_wh(uav)
        if uav.battery <= self.return_energy_wh(uav.x, uav.y) + res:
            return False
        ordered = self._order_cells_for_uav(ids, uav, sim)
        n = int(world.n)
        grid = float(world.grid)
        xs = [(f % n + 0.5) * grid for f in ordered]
        ys = [(f // n + 0.5) * grid for f in ordered]
        path = math.hypot(xs[0] - uav.x, ys[0] - uav.y)
        for i in range(1, len(xs)):
            path += math.hypot(xs[i] - xs[i - 1], ys[i] - ys[i - 1])
        need_service = (path / self.cruise) / 3600.0 \
            * self.cruise_power_w * self.service_safety_factor
        need_return = self.return_energy_wh(xs[-1], ys[-1])
        return uav.battery >= need_service + need_return + res

    def _task_safe(self, uav, task, sim):
        if task.kind == "cells":
            return self._safe_for_cells(uav, list(task.cells), sim)
        return self._safe_for_task(uav, list(task.blocks), sim)

    # ------------------------------------------------------------------ 评分

    def _state_factor(self, uav):
        if not uav.alive:
            return 0.0
        margin = self._headroom_wh(uav) / max(uav.battery0, 1e-9)
        ratio = float(np.clip(margin / max(self.margin_ref_frac, 1e-9), 0.0, 1.0))
        base = 1.0 - self.battery_weight * (1.0 - ratio)
        if uav.state != "SEARCH":
            base *= 0.6
        return base

    def _seed_scores(self, uav, free, sim):
        if len(free) == 0:
            return np.empty(0, dtype=float)
        xy = self.blocks.xy[free]
        d = np.hypot(xy[:, 0] - uav.x, xy[:, 1] - uav.y)
        travel_s = d / max(self.cruise, 1e-9)
        eff = np.maximum(self.block_eff[free], self.min_eff)
        service_s = self.service_time_per_block_s / eff
        decay = np.exp(-(self.travel_weight * travel_s
                         + self.service_weight * service_s) / self.time_scale_s)
        return self.block_priority[free] * decay * self._state_factor(uav)

    def _task_score(self, task, uav, sim, queue_len):
        if task.kind == "cells":
            ids = np.fromiter((int(c) for c in task.cells), dtype=int)
            if len(ids) == 0:
                return 0.0, "empty"
            n = int(self.world.n)
            grid = float(self.world.grid)
            xs = (ids % n + 0.5) * grid
            ys = (ids // n + 0.5) * grid
            value = float(self.cell_priority_flat[ids].sum())
            eff = np.maximum(self.cell_eff_flat[ids], self.min_eff)
            travel_m = float(np.min(np.hypot(xs - uav.x, ys - uav.y)))
            travel_s = travel_m / max(self.cruise, 1e-9)
            service_s = float(np.sum(self.service_time_per_cell_s / eff))
            unit = "cells"
        else:
            ids = np.fromiter((int(b) for b in task.blocks), dtype=int)
            if len(ids) == 0:
                return 0.0, "empty"
            xy = self.blocks.xy
            value = float(self.block_priority[ids].sum())
            eff = np.maximum(self.block_eff[ids], self.min_eff)
            travel_m = float(np.min(np.hypot(xy[ids, 0] - uav.x,
                                             xy[ids, 1] - uav.y)))
            travel_s = travel_m / max(self.cruise, 1e-9)
            service_s = float(np.sum(self.service_time_per_block_s / eff))
            unit = "blocks"
        decay = math.exp(-(self.travel_weight * travel_s
                           + self.service_weight * service_s) / self.time_scale_s)
        state = self._state_factor(uav)
        queue_factor = 1.0 / (1.0 + self.queue_penalty * queue_len)
        score = value * decay * state * queue_factor
        margin = self._headroom_wh(uav) / max(uav.battery0, 1e-9)
        info = (f"{unit}={len(ids)} value={value:.2f} eff={float(eff.mean()):.3f} "
                f"travel={travel_s:.0f}s service={service_s:.0f}s "
                f"margin={margin:.2f} queue={queue_len} score={score:.3f}")
        return score, info

    # ------------------------------------------------------------------ 任务工具

    def _tid(self, seq):
        return f"T{int(seq):04d}"

    def _free_mask(self, sim):
        b = self.blocks
        return (b.owner < 0) & (~b.done) & (self.block_task_arr < 0)

    def _task_priority_sum(self, task):
        if task.kind == "cells":
            if not task.cells:
                return 0.0
            ids = np.fromiter((int(c) for c in task.cells), dtype=int)
            return float(self.cell_priority_flat[ids].sum())
        if not task.blocks:
            return 0.0
        ids = np.fromiter((int(b) for b in task.blocks), dtype=int)
        return float(self.block_priority[ids].sum())

    def _mark_dispatched(self, uav):
        if uav.uid not in self.dispatched_uids:
            self.dispatched_uids.add(uav.uid)
            self.stats["dispatched"] = len(self.dispatched_uids)
        if uav.state == "STANDBY":
            uav.state = "SEARCH"

    def _remove_task(self, seq):
        task = self.tasks.pop(int(seq), None)
        if task is None:
            return
        for b in task.blocks:
            b = int(b)
            if 0 <= b < self.B and self.block_task_arr[b] == task.seq:
                self.block_task_arr[b] = -1
        for c in task.cells:
            c = int(c)
            if 0 <= c < len(self.cell_claimed):
                self.cell_claimed[c] = False
                if self.cell_task_arr[c] == task.seq:
                    self.cell_task_arr[c] = -1
        if task.owner is not None:
            queue = self.tasks_by_uav.get(task.owner, [])
            if task.seq in queue:
                queue.remove(task.seq)
            if self.active_task.get(task.owner) == task.seq:
                self.active_task[task.owner] = None

    def sync_tasks(self, sim):
        blocks = self.blocks
        cov = self.world.covered.ravel()
        for seq in list(self.tasks):
            task = self.tasks[seq]
            if task.kind == "cells":
                covered_now = [c for c in task.cells if cov[c]]
                for c in covered_now:
                    task.cells.discard(c)
                    self.cell_claimed[c] = False
                    if self.cell_task_arr[c] == seq:
                        self.cell_task_arr[c] = -1
                if not task.cells:
                    self._remove_task(seq)
            else:
                done_now = [b for b in task.blocks if blocks.done[b]]
                for b in done_now:
                    task.blocks.discard(b)
                    if self.block_task_arr[b] == seq:
                        self.block_task_arr[b] = -1
                if not task.blocks:
                    self._remove_task(seq)

    def on_blocks_done(self, ids, sim):
        for b in ids:
            b = int(b)
            if b < 0 or b >= self.B:
                continue
            seq = int(self.block_task_arr[b])
            if seq < 0:
                continue
            self.block_task_arr[b] = -1
            task = self.tasks.get(seq)
            if task is not None:
                task.blocks.discard(b)
                if not task.blocks:
                    self._remove_task(seq)

    def on_cells_covered(self, flat, sim):
        """新增覆盖格：从对应的清理任务中移除已覆盖格。"""
        for c in flat:
            c = int(c)
            if c < 0 or c >= len(self.cell_task_arr):
                continue
            seq = int(self.cell_task_arr[c])
            if seq < 0:
                continue
            self.cell_task_arr[c] = -1
            self.cell_claimed[c] = False
            task = self.tasks.get(seq)
            if task is not None:
                task.cells.discard(c)
                if not task.blocks and not task.cells:
                    self._remove_task(seq)

    def _grow_task_blocks(self, seed, max_blocks, free_bool):
        blocks = self.blocks
        seed = int(seed)
        chosen = []
        seen = {seed}
        heap = [(-float(self.block_priority[seed]), seed)]
        while heap and len(chosen) < max_blocks:
            _, b = heapq.heappop(heap)
            chosen.append(b)
            iy, ix = int(blocks.row[b]), int(blocks.col[b])
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jy, jx = iy + dy, ix + dx
                if not (0 <= jy < blocks.bw and 0 <= jx < blocks.bw):
                    continue
                nb = int(blocks.id_grid[jy, jx])
                if nb < 0 or nb in seen or not free_bool[nb]:
                    continue
                seen.add(nb)
                heapq.heappush(heap, (-float(self.block_priority[nb]), nb))
        return chosen

    def _grow_subset(self, seed, max_blocks, allowed):
        """在 allowed（块集合）里从 seed 长一片连通子集。"""
        blocks = self.blocks
        seed = int(seed)
        chosen = []
        seen = {seed}
        heap = [(-float(self.block_priority[seed]), seed)]
        while heap and len(chosen) < max_blocks:
            _, b = heapq.heappop(heap)
            chosen.append(b)
            iy, ix = int(blocks.row[b]), int(blocks.col[b])
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                jy, jx = iy + dy, ix + dx
                if not (0 <= jy < blocks.bw and 0 <= jx < blocks.bw):
                    continue
                nb = int(blocks.id_grid[jy, jx])
                if nb < 0 or nb in seen or nb not in allowed:
                    continue
                seen.add(nb)
                heapq.heappush(heap, (-float(self.block_priority[nb]), nb))
        return chosen

    def _grow_cell_subset(self, seed, max_cells, allowed_mask):
        """在未覆盖格掩码里从 seed 长一片 4 邻域连通子集。"""
        n = int(self.world.n)
        seed = int(seed)
        chosen = []
        seen = {seed}
        heap = [(-float(self.cell_priority_flat[seed]), seed)]
        while heap and len(chosen) < max_cells:
            _, f = heapq.heappop(heap)
            chosen.append(f)
            row, col = divmod(f, n)
            for nr, nc in ((row - 1, col), (row + 1, col),
                           (row, col - 1), (row, col + 1)):
                if not (0 <= nr < n and 0 <= nc < n):
                    continue
                nb = nr * n + nc
                if nb in seen or not allowed_mask[nb]:
                    continue
                seen.add(nb)
                heapq.heappush(heap, (-float(self.cell_priority_flat[nb]), nb))
        return chosen

    def _cleanup_free_mask(self, sim):
        world = self.world
        return (world.mask.ravel() & (~world.covered.ravel())
                & (~self.cell_claimed))

    def _create_cleanup_task(self, uav, sim, trigger):
        """块任务全部结束但原始覆盖未满时，用未覆盖格建清理任务。"""
        free = self._cleanup_free_mask(sim)
        free_idx = self._feasible_cleanup_cells(uav, free, sim)
        if len(free_idx) == 0:
            return False
        allowed = np.zeros(len(self.cell_claimed), dtype=bool)
        allowed[free_idx] = True
        n = int(self.world.n)
        grid = float(self.world.grid)
        xs = (free_idx % n + 0.5) * grid
        ys = (free_idx // n + 0.5) * grid
        d = np.hypot(xs - uav.x, ys - uav.y)
        travel_s = d / max(self.cruise, 1e-9)
        eff = np.maximum(self.cell_eff_flat[free_idx], self.min_eff)
        service_s = self.service_time_per_cell_s / eff
        scores = self.cell_priority_flat[free_idx] * np.exp(
            -travel_s / max(self.cleanup_travel_tau_s, 1e-9)
        ) * self._state_factor(uav)
        seed = int(free_idx[int(np.argmax(scores))])
        active_count = max(1, len([u for u in sim.uavs
                                   if u.alive and u.state != "STANDBY"]))
        cap_share = int(math.ceil(
            len(free_idx) / active_count * self.cleanup_task_size_factor))
        cap_energy = self._max_cells_by_energy(uav)
        target = max(1, min(len(free_idx), cap_share))
        max_cells = max(1, min(target, cap_energy, self.max_cleanup_cells))
        cells = self._grow_cell_subset(seed, max_cells, allowed)
        if not cells:
            return False
        seq = self.next_task_seq
        self.next_task_seq += 1
        task = Task(seq, [], sim.t, cells=cells)
        self.tasks[seq] = task
        for c in task.cells:
            self.cell_claimed[c] = True
            self.cell_task_arr[c] = seq
        self.stats["tasks_created"] += 1
        self.stats["cleanup_tasks"] += 1
        self._shrink_task_to_safe(task, uav, sim)
        if not task.cells or not self._task_safe(uav, task, sim):
            self._remove_task(seq)
            return False
        score, info = self._task_score(task, uav, sim, 0)
        info = f"seed_cell={seed} {info}"
        return self._assign_task(task, uav, sim, from_uid=None,
                                 kind="assignment",
                                 reason=f"cleanup:{trigger}", info=info)

    def _create_task(self, seed, max_blocks, sim):
        free_bool = self._free_mask(sim)
        ids = self._grow_task_blocks(seed, max_blocks, free_bool)
        if not ids:
            return None
        seq = self.next_task_seq
        self.next_task_seq += 1
        task = Task(seq, ids, sim.t)
        self.tasks[seq] = task
        for b in task.blocks:
            self.block_task_arr[b] = seq
            self.blocks.owner[b] = -1
        self.stats["tasks_created"] += 1
        return task

    def _shrink_task_to_safe(self, task, uav, sim):
        if task.kind == "cells":
            if not task.cells:
                return
            order = sorted(task.cells, key=lambda c: (
                float(self.cell_priority_flat[c]), -int(c)))
            for c in order:
                if len(task.cells) <= 1:
                    break
                if self._safe_for_cells(uav, list(task.cells), sim):
                    break
                task.cells.discard(c)
                self.cell_claimed[c] = False
                if self.cell_task_arr[c] == task.seq:
                    self.cell_task_arr[c] = -1
            return
        if not task.blocks:
            return
        order = sorted(task.blocks,
                       key=lambda b: (float(self.block_priority[b]), -int(b)))
        for b in order:
            if len(task.blocks) <= 1:
                break
            if self._safe_for_task(uav, list(task.blocks), sim):
                break
            task.blocks.discard(b)
            if self.block_task_arr[b] == task.seq:
                self.block_task_arr[b] = -1
            self.blocks.owner[b] = -1

    def _assign_task(self, task, uav, sim, from_uid=None, kind="assignment",
                     reason="", info=""):
        if task.kind == "cells":
            cov = self.world.covered.ravel()
            remaining = [int(c) for c in task.cells if not cov[int(c)]]
            task.cells = set(remaining)
            if not remaining:
                self._remove_task(task.seq)
                return False
            count_msg = f"cells={len(remaining)}"
        else:
            remaining = [int(b) for b in task.blocks
                         if not self.blocks.done[int(b)]]
            task.blocks = set(remaining)
            if not remaining:
                self._remove_task(task.seq)
                return False
            self.blocks.owner[remaining] = uav.uid
            count_msg = f"blocks={len(remaining)}"
        prev_owner = task.owner if task.owner is not None else task.last_owner_uid
        task.owner = uav.uid
        task.last_owner_uid = uav.uid
        if from_uid is not None:
            task.switches += 1
            task.last_switch_t = sim.t
            self.stats["switches"] += 1
        elif prev_owner is not None:
            task.switches += 1
            task.last_switch_t = sim.t
            self.stats["switches"] += 1
        self.tasks_by_uav.setdefault(uav.uid, []).append(task.seq)
        self._mark_dispatched(uav)
        msg = f"{reason}; {count_msg}"
        if info:
            msg += f"; {info}"
        if kind == "handoff":
            self.stats["handoffs"] += 1
            sim.emit("handoff", task_id=task.tid, from_uav_id=from_uid,
                     to_uav_id=uav.uid, message=msg)
        else:
            self.stats["assignments"] += 1
            sim.emit("assignment", task_id=task.tid, uav_id=uav.uid, message=msg)
        return True

    def _release_task_to_pool(self, task, from_uid, sim, reason):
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
        task.owner = None
        task.last_owner_uid = from_uid
        task.last_release_t = sim.t
        self.stats["releases"] += 1
        sim.emit("release", uav_id=from_uid, task_id=task.tid,
                 message=f"{reason}; {count_msg}")

    def _release_uav_tasks(self, uav, sim, reason):
        seqs = list(self.tasks_by_uav.get(uav.uid, []))
        self.tasks_by_uav[uav.uid] = []
        self.active_task[uav.uid] = None
        released = []
        for seq in seqs:
            task = self.tasks.get(seq)
            if task is None:
                continue
            self._release_task_to_pool(task, uav.uid, sim, reason)
            released.append(seq)
        return released

    def _can_reclaim(self, task, uav, sim):
        if task.last_owner_uid != uav.uid:
            return True
        return (sim.t - task.last_release_t) >= self.min_reassign_interval_s

    def _rank_candidates(self, task, sim, exclude=None, allow_standby=True):
        exclude = set(exclude or ())
        active = []
        for u in sim.uavs:
            if u.uid in exclude or not u.alive or u.state == "STANDBY":
                continue
            if u.state not in ("SEARCH", "VERIFY", "BROADCAST"):
                continue
            qlen = len(self.tasks_by_uav.get(u.uid, []))
            if qlen >= self.max_task_queue:
                continue
            if self._headroom_wh(u) <= 0:
                continue
            score, info = self._task_score(task, u, sim, qlen)
            active.append((score, -u.uid, u, info))
        active.sort(key=lambda item: (item[0], item[1]), reverse=True)
        out = [(item[2], item[3]) for item in active]
        if allow_standby:
            standby = []
            for u in sim.uavs:
                if u.uid in exclude or not u.alive or u.state != "STANDBY":
                    continue
                if self._headroom_wh(u) <= 0:
                    continue
                score, info = self._task_score(task, u, sim, 0)
                score *= max(0.0, 1.0 - self.dispatch_penalty)
                standby.append((score, -u.uid, u, info + " standby_dispatch"))
            standby.sort(key=lambda item: (item[0], item[1]), reverse=True)
            out.extend((item[2], item[3]) for item in standby)
        return out

    def _chunk_for_blocks(self, uav, block_ids, sim):
        """从 block_ids 里为 uav 找一块安全余量足够执行的连通子集。"""
        ids = [int(b) for b in block_ids if not self.blocks.done[int(b)]]
        if not ids:
            return []
        if self._headroom_wh(uav) <= 0:
            return []
        if self._safe_for_task(uav, ids, sim):
            return ids
        allowed = set(ids)
        arr = np.fromiter(ids, dtype=int)
        cap = min(len(ids), max(1, self._max_blocks_by_energy(uav)))
        xy = self.blocks.xy[arr]
        d = np.hypot(xy[:, 0] - uav.x, xy[:, 1] - uav.y)
        travel_s = d / max(self.cruise, 1e-9)
        eff = np.maximum(self.block_eff[arr], self.min_eff)
        service_s = self.service_time_per_block_s / eff
        scores = self.block_priority[arr] * np.exp(
            -(self.travel_weight * travel_s
              + self.service_weight * service_s) / self.time_scale_s)
        seed = int(arr[int(np.argmax(scores))])
        chunk = self._grow_subset(seed, cap, allowed)
        while len(chunk) > 1 and not self._safe_for_task(uav, chunk, sim):
            worst = min(chunk,
                        key=lambda b: (float(self.block_priority[b]), -int(b)))
            chunk.remove(worst)
        if not chunk or not self._safe_for_task(uav, chunk, sim):
            return []
        return chunk

    def _chunk_for_cells(self, uav, cells, sim):
        """从 cells 里为 uav 找一块安全余量足够执行的连通子集。"""
        world = self.world
        cov = world.covered.ravel()
        ids = [int(c) for c in cells if not cov[int(c)]]
        if not ids or self._headroom_wh(uav) <= 0:
            return []
        if self._safe_for_cells(uav, ids, sim):
            return ids
        allowed = np.zeros(len(self.cell_claimed), dtype=bool)
        allowed[np.fromiter(ids, dtype=int)] = True
        arr = np.fromiter(ids, dtype=int)
        n = int(world.n)
        grid = float(world.grid)
        xs = (arr % n + 0.5) * grid
        ys = (arr // n + 0.5) * grid
        d = np.hypot(xs - uav.x, ys - uav.y)
        travel_s = d / max(self.cruise, 1e-9)
        eff = np.maximum(self.cell_eff_flat[arr], self.min_eff)
        service_s = self.service_time_per_cell_s / eff
        scores = self.cell_priority_flat[arr] * np.exp(
            -(self.travel_weight * travel_s
              + self.service_weight * service_s) / self.time_scale_s)
        seed = int(arr[int(np.argmax(scores))])
        cap = min(len(ids), max(1, self._max_cells_by_energy(uav)))
        chunk = self._grow_cell_subset(seed, cap, allowed)
        while len(chunk) > 1 and not self._safe_for_cells(uav, chunk, sim):
            worst = min(
                chunk, key=lambda c: (float(self.cell_priority_flat[c]), -int(c)))
            chunk.remove(worst)
        if not chunk or not self._safe_for_cells(uav, chunk, sim):
            return []
        return chunk

    def _chunk_for_task(self, task, uav, sim):
        if task.kind == "cells":
            return self._chunk_for_cells(uav, list(task.cells), sim)
        return self._chunk_for_blocks(uav, list(task.blocks), sim)

    def _assign_partial(self, task, uav, sim, from_uid=None,
                        kind="assignment", reason="split"):
        """按安全余量切出 task 的一部分交给 uav，剩余部分变为新池任务。"""
        chunk = self._chunk_for_task(task, uav, sim)
        if not chunk:
            return False, None
        keep = set(int(x) for x in chunk)
        rest_seq = None
        if task.kind == "cells":
            rest = task.cells - keep
            if rest:
                rest_seq = self.next_task_seq
                self.next_task_seq += 1
                nt = Task(rest_seq, [], sim.t, cells=rest)
                self.tasks[rest_seq] = nt
                for c in rest:
                    self.cell_task_arr[c] = rest_seq
                    self.cell_claimed[c] = True
                self.stats["tasks_created"] += 1
            task.cells = keep
        else:
            rest = task.blocks - keep
            if rest:
                rest_seq = self.next_task_seq
                self.next_task_seq += 1
                nt = Task(rest_seq, rest, sim.t)
                self.tasks[rest_seq] = nt
                for b in rest:
                    self.block_task_arr[b] = rest_seq
                    self.blocks.owner[b] = -1
                self.stats["tasks_created"] += 1
            task.blocks = keep
        score, info = self._task_score(task, uav, sim, 0)
        ok = self._assign_task(task, uav, sim, from_uid=from_uid, kind=kind,
                               reason=reason, info=info)
        return ok, rest_seq

    def _pick_successor(self, task, sim, exclude=None, allow_standby=True,
                        include_standby_score=False):
        exclude = set(exclude or ())
        best = None
        for u in sim.uavs:
            if u.uid in exclude or not u.alive or u.state == "STANDBY":
                continue
            if u.state not in ("SEARCH", "VERIFY", "BROADCAST"):
                continue
            qlen = len(self.tasks_by_uav.get(u.uid, []))
            if qlen >= self.max_task_queue:
                continue
            if not self._task_safe(u, task, sim):
                continue
            score, info = self._task_score(task, u, sim, qlen)
            cand = (score, -u.uid, u, info, False)
            if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                best = cand
        if best is None and allow_standby:
            for u in sim.uavs:
                if u.uid in exclude or not u.alive or u.state != "STANDBY":
                    continue
                if not self._task_safe(u, task, sim):
                    continue
                score, info = self._task_score(task, u, sim, 0)
                score *= max(0.0, 1.0 - self.dispatch_penalty)
                cand = (score, -u.uid, u, info + f" standby_dispatch", True)
                if best is None or (cand[0], cand[1]) > (best[0], best[1]):
                    best = cand
        if best is None:
            return None, 0.0, ""
        return best[2], best[0], best[3]

    def _assign_new_task(self, uav, sim, trigger):
        if not uav.alive:
            return False
        if self._headroom_wh(uav) <= 0:
            return False
        self.sync_tasks(sim)
        # 1) 先考虑池中已释放的 task（优先不属于刚释放它的同一架机）
        pool = [seq for seq, t in self.tasks.items()
                if t.owner is None and t.remaining]
        pool.sort(key=lambda seq: (
            -self._task_priority_sum(self.tasks[seq]), seq))
        fallback = []
        for seq in pool:
            task = self.tasks[seq]
            if self._can_reclaim(task, uav, sim):
                if self._task_safe(uav, task, sim):
                    score, info = self._task_score(task, uav, sim, 0)
                    if self._assign_task(task, uav, sim, from_uid=None,
                                         kind="assignment",
                                         reason=f"reuse_pool:{trigger}", info=info):
                        return True
                else:
                    ok, _ = self._assign_partial(
                        task, uav, sim, from_uid=None, kind="assignment",
                        reason=f"split_pool:{trigger}")
                    if ok:
                        return True
            else:
                fallback.append(seq)
        # 2) 新建 task
        free = np.flatnonzero(self._free_mask(sim))
        if len(free) == 0:
            for seq in fallback:
                task = self.tasks.get(seq)
                if task is None or task.owner is not None:
                    continue
                if self._task_safe(uav, task, sim):
                    score, info = self._task_score(task, uav, sim, 0)
                    if self._assign_task(task, uav, sim, from_uid=None,
                                         kind="assignment",
                                         reason=f"reuse_pool_nofallback:{trigger}",
                                         info=info):
                        return True
                else:
                    ok, _ = self._assign_partial(
                        task, uav, sim, from_uid=None, kind="assignment",
                        reason=f"split_pool_nofallback:{trigger}")
                    if ok:
                        return True
            if self._create_cleanup_task(uav, sim, trigger):
                return True
            return False
        scores = self._seed_scores(uav, free, sim)
        if len(scores) == 0:
            return self._create_cleanup_task(uav, sim, trigger)
        seed = int(free[int(np.argmax(scores))])
        active_count = max(1, len([u for u in sim.uavs
                                   if u.alive and u.state != "STANDBY"]))
        cap_share = int(math.ceil(len(free) / active_count * self.task_size_factor))
        cap_energy = self._max_blocks_by_energy(uav)
        target = max(1, min(len(free), cap_share))
        max_blocks = max(1, min(target, cap_energy, self.max_task_blocks))
        task = self._create_task(seed, max_blocks, sim)
        if task is None:
            return self._create_cleanup_task(uav, sim, trigger)
        self._shrink_task_to_safe(task, uav, sim)
        if not task.blocks or not self._task_safe(uav, task, sim):
            self._remove_task(task.seq)
            return self._create_cleanup_task(uav, sim, trigger)
        score, info = self._task_score(task, uav, sim, 0)
        info = f"seed={seed} {info}"
        return self._assign_task(task, uav, sim, from_uid=None,
                                 kind="assignment",
                                 reason=f"new_task:{trigger}", info=info)

    def _reassign_pool_tasks(self, sim, exclude=None):
        self.sync_tasks(sim)
        exclude = set(exclude or ())
        pool = [seq for seq, t in self.tasks.items()
                if t.owner is None and t.remaining]
        pool.sort(key=lambda seq: (
            -self._task_priority_sum(self.tasks[seq]), seq))
        work = list(pool)
        seen = set()
        while work:
            seq = work.pop(0)
            if seq in seen:
                continue
            seen.add(seq)
            task = self.tasks.get(seq)
            if task is None or task.owner is not None or not task.remaining:
                continue
            succ, score, info = self._pick_successor(task, sim, exclude=exclude)
            if succ is not None:
                self._assign_task(task, succ, sim, from_uid=None,
                                  kind="assignment", reason="reassign_pool",
                                  info=info)
                continue
            assigned = False
            for u, _info in self._rank_candidates(task, sim, exclude=exclude,
                                                  allow_standby=True):
                ok, rest_seq = self._assign_partial(
                    task, u, sim, from_uid=None, kind="assignment",
                    reason="split_reassign")
                if ok:
                    if rest_seq is not None:
                        work.append(rest_seq)
                    assigned = True
                    break
            if not assigned:
                continue

    # ------------------------------------------------------------------ 仿真回调

    def _set_task_waypoints(self, uav, task, sim):
        if task.kind == "cells":
            ordered = self._order_cells_for_uav(list(task.cells), uav, sim)
            if not ordered:
                return False
            uav.set_cell_waypoints(ordered, sim.world)
            return True
        if not task.blocks:
            return False
        uav.set_region(sorted(task.blocks), self.blocks)
        return True

    def assign_region(self, uav, sim):
        """UAV 没航点请求任务；返回是否成功（由 Simulation.assign_region 调用）。"""
        self.sync_tasks(sim)
        seq = self.active_task.get(uav.uid)
        if seq is not None:
            task = self.tasks.get(seq)
            if task is not None and task.owner == uav.uid and task.remaining:
                # 同一 task 还有没扫完的块（如隔行未覆盖）：重新排路径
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
        if not self._assign_new_task(uav, sim, trigger="request"):
            return False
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
            self._reassign_pool_tasks(sim, exclude={uav.uid})

    def on_candidate_found(self, uav, cand, sim):
        if not self.verify_pause:
            self._instant_verify(uav, cand, sim)
            return False
        self._release_uav_tasks(uav, sim, "verify_pause")
        uav.clear_region()
        if not sim.mission_complete:
            self._reassign_pool_tasks(sim, exclude={uav.uid})
        return True

    def on_verify_started(self, uav, cand, sim):
        self.stats["pauses"] += 1
        vt = getattr(uav, "verify_timer", None)
        tail = f" timer={vt:.1f}s" if vt is not None else ""
        sim.emit("pause", uav_id=uav.uid,
                 message=f"verify_pause cid={cand.cid} s={cand.s:.3f}{tail}")

    def _instant_verify(self, uav, cand, sim):
        """pause_condition=disabled：不停机、不悬停，直接记录核实结果。"""
        cand.verified = True
        cand.verify_time = 0.0
        uav.n_verified += 1
        if cand.real:
            cand.confirmed = True
            sim.world.confirmed.append(cand)
            sim.world.confirm_times.append(float(sim.t))
            uav.n_confirmed += 1
            verdict = "real"
        else:
            sim.world.fake_checks += 1
            uav.n_fake += 1
            verdict = "fake"
        self.stats["verifications"] += 1
        sim.emit("verification", uav_id=uav.uid,
                 message=f"cid={cand.cid} verdict={verdict}; instant (pause disabled)")

    def on_verify_resolved(self, uav, cand, real, sim):
        self.stats["verifications"] += 1
        sim.emit("verification", uav_id=uav.uid,
                 message=(f"cid={cand.cid} verdict={'real' if real else 'fake'} "
                          f"verify_time={cand.verify_time:.2f}s"))
        if uav.state == "SEARCH":
            self._emit_resume(uav, sim, "after_fake_verify")

    def on_broadcast_done(self, uav, sim):
        self._emit_resume(uav, sim, "after_broadcast")

    def _emit_resume(self, uav, sim, reason):
        self.stats["resumes"] += 1
        sim.emit("resume", uav_id=uav.uid, message=reason)

    def on_failure(self, uav, sim):
        self.stats["failures"] += 1
        seqs = list(self.tasks_by_uav.get(uav.uid, []))
        self.tasks_by_uav[uav.uid] = []
        self.active_task[uav.uid] = None
        sim.emit("failure", uav_id=uav.uid,
                 message=f"uav_failure at t={sim.t:.1f}s; owned_tasks={len(seqs)}")
        for seq in seqs:
            task = self.tasks.get(seq)
            if task is None:
                continue
            self.sync_tasks(sim)
            if task.seq not in self.tasks or not task.remaining:
                continue
            succ, score, info = self._pick_successor(task, sim,
                                                     exclude={uav.uid})
            if succ is not None:
                self._assign_task(task, succ, sim, from_uid=uav.uid,
                                  kind="handoff", reason="failure_relay",
                                  info=info)
            else:
                assigned = False
                for cand, _info in self._rank_candidates(
                        task, sim, exclude={uav.uid}, allow_standby=True):
                    ok, _rest = self._assign_partial(
                        task, cand, sim, from_uid=uav.uid, kind="handoff",
                        reason="failure_relay_part")
                    if ok:
                        assigned = True
                        break
                if not assigned:
                    self._release_task_to_pool(task, uav.uid, sim,
                                               "failure_no_successor")
        self._reassign_pool_tasks(sim, exclude={uav.uid})

    def on_return_start(self, uav, reason, sim):
        need = self.return_energy_wh(uav.x, uav.y)
        pct = uav.battery / max(uav.battery0, 1e-9) * 100.0
        sim.emit("return_start", uav_id=uav.uid,
                 message=(f"reason={reason}; battery={uav.battery:.2f}Wh "
                          f"({pct:.1f}%); return_need={need:.2f}Wh"))

    def on_landed(self, uav, reason, sim):
        pct = uav.battery / max(uav.battery0, 1e-9) * 100.0
        sim.emit("landed", uav_id=uav.uid,
                 message=(f"reason={reason}; battery={uav.battery:.2f}Wh "
                          f"({pct:.1f}%)"))

    def on_mission_complete(self, sim):
        cw = sim.world.cw
        raw = sim.world.raw
        valid = int(sim.world.mask.sum())
        covered = int((sim.world.covered & sim.world.mask).sum())
        sim.emit("coverage_complete",
                 message=(f"raw_coverage={raw * 100:.2f}% ({covered}/{valid}); "
                          f"target={self.raw_coverage_target * 100:.2f}%; "
                          f"C_w={cw * 100:.2f}%"))
        for u in sim.uavs:
            if u.state == "STANDBY":
                u.state = "LANDED"
                u.land_time = sim.t
                self.on_landed(u, "standby_mission_complete", sim)

    def on_step(self, sim):
        changed = False
        while (self.smoke_idx < len(self.smoke_schedule)
               and sim.t >= float(self.smoke_schedule[self.smoke_idx].get("t_s", 0.0))):
            self._apply_smoke_change(self.smoke_schedule[self.smoke_idx], sim)
            self.smoke_idx += 1
            changed = True
        if changed:
            self.stats["replans"] += 1
            self._rebalance(sim, trigger="smoke_change")
        if self.replan_period_s > 0 and sim.t >= self.next_replan_t:
            self.stats["replans"] += 1
            self._rebalance(sim, trigger="periodic")
            while self.next_replan_t <= sim.t:
                self.next_replan_t += self.replan_period_s
        self._ensure_capacity(sim)

    def _apply_smoke_change(self, spec, sim):
        world = sim.world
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
            (xs[None, :] - cx) ** 2 + (ys[:, None] - cy) ** 2 <= radius * radius)
        world.smoke[region] = np.clip(world.smoke[region] * factor, 0.0, 0.20)
        sim.smoke_revision = int(getattr(sim, "smoke_revision", 0)) + 1
        self._refresh_priority()
        self.stats["smoke_changes"] += 1
        sim.emit("smoke_change",
                 message=(f"t={float(spec.get('t_s', sim.t)):g}s "
                          f"center=({cx:.0f},{cy:.0f})m radius={radius:.0f}m "
                          f"factor={factor:.2f} cells={int(region.sum())}; replan"))

    def _should_switch(self, task, current_score, alt_score, t_s):
        """防抖判定：效用提升要超过切换门槛，且冷却/次数限制未触发。"""
        if task.switches >= self.max_task_switches:
            return False
        if (t_s - task.last_switch_t) < self.min_reassign_interval_s:
            return False
        return alt_score > current_score * (1.0 + self.switch_margin)

    def _rebalance(self, sim, trigger):
        self.sync_tasks(sim)
        self._reassign_pool_tasks(sim, exclude=set())
        for seq in list(self.tasks):
            task = self.tasks.get(seq)
            if task is None or task.owner is None or not task.remaining:
                continue
            owner = sim.uavs[task.owner]
            if not owner.alive:
                continue
            cur_score, cur_info = self._task_score(
                task, owner, sim,
                max(0, len(self.tasks_by_uav.get(owner.uid, [])) - 1))
            alt, alt_score, alt_info = self._pick_successor(
                task, sim, exclude={owner.uid}, allow_standby=False)
            if alt is None:
                continue
            if self._should_switch(task, cur_score, alt_score, sim.t):
                was_active = self.active_task.get(owner.uid) == seq
                queue = self.tasks_by_uav.get(owner.uid, [])
                if seq in queue:
                    queue.remove(seq)
                if was_active:
                    self.active_task[owner.uid] = None
                    owner.clear_region()
                self._assign_task(task, alt, sim, from_uid=owner.uid,
                                  kind="handoff",
                                  reason=f"replan_{trigger}",
                                  info=f"old_score={cur_score:.3f} {alt_info}")

    def _ensure_capacity(self, sim):
        if sim.mission_complete:
            return
        if self.is_completion_reached(sim):
            return
        active_capable = [u for u in sim.uavs
                          if u.alive and u.state in ("SEARCH", "VERIFY", "BROADCAST")]
        if active_capable:
            return
        if not np.any(self.world.mask & ~self.world.covered):
            return
        standby = sorted((u for u in sim.uavs if u.state == "STANDBY"),
                         key=lambda u: u.uid)
        for u in standby:
            u.state = "SEARCH"
            if self._assign_new_task(u, sim, trigger="capacity"):
                return
            u.state = "STANDBY"

    # ------------------------------------------------------------------ 诊断

    def coverage_ratio(self, sim):
        world = sim.world
        total = int(world.mask.sum())
        if total <= 0:
            return 1.0
        return float((world.covered & world.mask).sum()) / total

    def is_completion_reached(self, sim):
        """dynamic 默认完成目标：原始 world.covered / valid_cells 达标。"""
        world = sim.world
        total = int(world.mask.sum())
        if total <= 0:
            return True
        covered = int((world.covered & world.mask).sum())
        if self.raw_coverage_target >= 1.0 - 1e-12:
            return covered >= total
        return (covered / total) >= self.raw_coverage_target - 1e-12

    def completion_status(self, sim):
        if self.completion_time is not None:
            return "complete"
        if sim.t >= sim.max_t - 1e-9:
            return "incomplete_time_limit"
        return "incomplete_safety_or_resource_limit"

    def scenario_conditions(self, sim):
        smoke = ("static" if not self.smoke_schedule
                 else f"scheduled({len(self.smoke_schedule)})")
        pause = "verify_pause_enabled" if self.verify_pause else "verify_pause_disabled"
        if 0.0 <= sim.crash_time <= sim.max_t:
            failure = f"single_crash_at_{sim.crash_time:g}s"
        else:
            failure = "none"
        return {
            "smoke_condition": smoke,
            "pause_condition": pause,
            "failure_condition": failure,
            "completion_target": (
                f"raw_coverage>={self.raw_coverage_target:g}"),
        }

    def stats_dict(self):
        out = dict(self.stats)
        out["tasks_remaining"] = len([t for t in self.tasks.values()
                                      if t.remaining])
        out["standby_uavs"] = len([u for u in (self.sim.uavs if self.sim else [])
                                   if u.state == "STANDBY"])
        return out
