"""v1.3.0 以未覆盖格为任务，联合选择飞机、入口、搜索路线和出口。"""

from dataclasses import dataclass
import math

import numpy as np

from .allocation import Edge, RegionSpec, solve_allocation, solve_min_cost_max_matching
from .dynamic_v2 import DynamicV2Scheduler, _Candidate
from .survey import connect, disk_cover, length, sweeps


@dataclass(frozen=True)
class Start:
    uav: object
    xy: tuple
    delay: float = 0.0


@dataclass(frozen=True)
class Plan:
    path: tuple
    seconds: float
    cost: float
    mode: str


class DynamicV3Scheduler(DynamicV2Scheduler):
    name = "dynamic_v3"

    def __init__(self, cfg):
        settings = cfg.get(self.name) or {}
        super().__init__(dict(cfg, dynamic_v2=settings))
        p = settings.get("survey", {})
        self.tile = max(1, int(p.get("tile_cells", 16)))
        self.sparse = max(1, int(p.get("sparse_cells", 36)))
        self.choose_direction = bool(p.get("choose_direction", True))
        self.lookahead = float(p.get("lookahead_s", 45))
        self.exit_weight = float(p.get("exit_weight", .45))
        self.repeat_weight = float(p.get("repeat_weight", .35))
        self.bonus = float(p.get("priority_bonus_s", 180))
        self.stats.update(sweeps=0, disk_routes=0, forecast_matches=0)

    def setup(self, sim):
        w = sim.world
        r, c = np.indices(w.mask.shape)
        self.tiles = ((r // self.tile) * math.ceil(w.n / self.tile) + c // self.tile).ravel()
        self.xy = np.column_stack((c.ravel() + .5, r.ravel() + .5)) * w.grid
        super().setup(sim)

    def _refresh_priority(self):
        super()._refresh_priority()
        self.radii = self.world.r0 * self.cell_eff_flat

    def _starts(self, sim, exclude, uavs):
        idle, soon = [], []
        for u in sim.uavs if uavs is None else uavs:
            if u.uid in exclude or u.state != "SEARCH" or self._headroom_wh(u) <= 0:
                continue
            if not self.tasks_by_uav[u.uid]:
                idle.append(Start(u, (u.x, u.y)))
            elif u.waypoints and self.lookahead > 0:
                # 只预测现有航线的终点，不读取未来烟雾、停机或真值。
                eta = length([(u.x, u.y), *u.waypoints]) / self.cruise
                if eta <= self.lookahead:
                    soon.append(Start(u, u.waypoints[-1][:2], eta))
        return idle, soon

    def _areas(self, sim, include_new):
        """同一有效格至多属于一个候选区。已释放任务保留交接身份。"""
        areas = []
        for task in self.tasks.values():
            if task.owner is None and task.remaining:
                areas.append((np.array(sorted(task.cells)), task))
        if include_new:
            free = np.flatnonzero(self._cleanup_free_mask(sim))
            if len(free):
                keys = self.tiles[free]
                order = np.argsort(keys, kind="stable")
                cuts = np.flatnonzero(np.diff(keys[order])) + 1
                areas.extend((ids, None) for ids in np.split(free[order], cuts))
        return areas

    def _priority(self, ids):
        # 限制大片低优先区的面积优势。少数重点漏格也有独立价值。
        high = int(self.high_flat[ids].sum())
        return .3 * math.log1p(float(self.cell_priority_flat[ids].mean())) + (
            1 - math.exp(-high / 12))

    def _paths(self, ids):
        w = self.world
        if len(ids) <= self.sparse:
            return disk_cover(ids, w.n, w.grid, self.radii), None
        options = sweeps(ids, w.n, w.grid, self.radii[ids], self.sim.dt * self.cruise)
        if not self.choose_direction:
            options = [next(options)]
        return None, [(path, length(path)) for path in options]

    def _exit_hints(self, area, centers, paths_for):
        near = np.argsort(np.hypot(*(centers - centers[area]).T), kind="stable")
        return [tuple(centers[k]) for k in near[:5] if k != area] or list(self.world.bases)

    def _safe(self, start, seconds, end):
        u = start.uav
        used = seconds * self.cruise_power_w * self.service_safety_factor / 3600
        return (self._headroom_wh(u) > 0 and
                u.battery >= used + self.return_energy_wh(*end) + self._reserve_wh(u))

    def _approach_repeat(self, origin, end):
        """按约一个网格的间隔估计进场段穿过已搜区的距离，单位为米。"""
        x, y = origin
        dx, dy = end[0] - x, end[1] - y
        dist = math.hypot(dx, dy)
        w = self.world
        count = max(1, math.ceil(dist / w.grid))
        hits = 0
        for i in range(count):
            t = (i + .5) / count
            col, row = int((x + dx*t) // w.grid), int((y + dy*t) // w.grid)
            if 0 <= row < w.n and 0 <= col < w.n and w.covered[row, col]:
                hits += 1
        return dist * hits / count

    def _plan(self, start, paths, next_xy, priority):
        points, options = paths
        if points:
            route = connect(points, start.xy)
            options = [(route, length(route)), (route[::-1], length(route))]
        best = None
        for path, inside in options:
            entry, end = path[0][:2], path[-1][:2]
            approach = math.dist(start.xy, entry)
            seconds = start.delay + (approach + inside) / self.cruise
            if not self._safe(start, seconds, end):
                continue
            transfer = min(math.dist(end, other) for other in next_xy)
            repeat = self._approach_repeat(start.xy, entry)
            # 转场、区内扫线、下一站与重复路程都折成秒。
            cost = (seconds + (self.exit_weight * transfer + self.repeat_weight * repeat)
                    / self.cruise - self.bonus * priority)
            if best is None or cost < best.cost:
                best = Plan(path, seconds, cost, "disk" if points else "sweep")
        return best

    def _activate(self, u, seq, plan):
        self.active_task[u.uid] = seq
        u.region = []
        u.waypoints = list(plan.path)
        u.regions_claimed += 1
        self.stats["disk_routes" if plan.mode == "disk" else "sweeps"] += 1

    @staticmethod
    def _match(costs, plans, final_batch):
        # 尾批工作已全部在场时，同权先求最大匹配，再压最晚预计完成时间。
        if final_batch and costs.shape[1] <= costs.shape[0]:
            edges = {(i, j): Edge(True, p.seconds, p.cost)
                     for (i, j), p in plans.items() if i < len(costs)}
            regions = [RegionSpec(str(j), 1.) for j in range(costs.shape[1])]
            return solve_allocation(range(len(costs)), regions, edges).matched
        return solve_min_cost_max_matching(costs)[0]

    def _replan_idle(self, sim, trigger, exclude=(), uavs=None, include_new=True):
        self.sync_tasks(sim)
        idle, soon = self._starts(sim, exclude, uavs)
        if not idle:
            return []
        areas = self._areas(sim, include_new)
        if not areas:
            return []
        starts = idle + soon
        centers = np.array([self.xy[ids].mean(axis=0) for ids, _ in areas])
        priority = np.array([self._priority(ids) for ids, _ in areas])
        # 先保留每架机的近邻和兼顾距离、先验的候选，避免孤立的单一选项。
        shortlist = set()
        for start in starts:
            d = np.hypot(*(centers - start.xy).T) / self.cruise
            shortlist.update(np.argsort(d, kind="stable")[:3])
            shortlist.update(np.argsort(d - self.bonus * priority, kind="stable")[:4])
        if len(shortlist) < len(starts):
            shortlist.update(np.argsort(-priority, kind="stable")[:len(starts)])
        if len(areas) <= len(starts):
            shortlist.update(range(len(areas)))
        indices = sorted(shortlist)
        path_cache = {}

        def paths_for(area):
            if area not in path_cache:
                path_cache[area] = self._paths(areas[area][0])
            return path_cache[area]

        plans = {}
        costs = np.full((len(starts), len(indices)), np.inf)
        for j, area in enumerate(indices):
            paths = paths_for(area)
            targets = self._exit_hints(area, centers, paths_for)
            for i, start in enumerate(starts):
                plan = self._plan(start, paths, targets, priority[area])
                if plan is not None:
                    plans[i, j] = plan
                    costs[i, j] = plan.cost
        final_batch = include_new and len(indices) == len(areas)
        pairs = self._match(costs, plans, final_batch)
        # 预测行只参与机会成本估计，不能提前占地或阻塞最后一块任务。
        actual = [(i, j) for i, j, _ in pairs if i < len(idle)]
        if not actual and np.isfinite(costs[:len(idle)]).any():
            immediate = self._match(costs[:len(idle)], plans, final_batch)
            actual = [(i, j) for i, j, _ in immediate]
        self.stats["match_solves"] += 1
        self.stats["candidate_regions"] += len(indices)
        self.stats["forecast_matches"] += sum(i >= len(idle) for i, _, _ in pairs)
        matched = []
        for i, j in actual:
            u, plan = idle[i].uav, plans[i, j]
            ids, task = areas[indices[j]]
            if task is None:
                candidate = _Candidate(str(indices[j]), "new", "cells", (), ids, 1.)
                task = self._ensure_task_for_candidate(candidate, sim)
            prev = task.last_owner_uid
            source = prev if prev is not None and prev != u.uid else None
            if self._assign_task(task, u, sim, from_uid=source,
                                 kind="handoff" if source is not None else "assignment",
                                 reason=f"v3:{trigger}", info=f"{plan.mode} eta={plan.seconds:.1f}s"):
                self._activate(u, task.seq, plan)
                matched.append((u.uid, task.seq))
                self.pool_handoff_from.pop(task.seq, None)
        self.stats["matched_edges"] += len(matched)
        if matched:
            self.match_batches.append((sim.t, len(idle), len(indices)))
        self.last_match = dict(trigger=trigger, matched=matched, ready=len(idle),
                               forecast=len(soon), candidates=len(indices))
        return matched

    def assign_region(self, uav, sim):
        self.sync_tasks(sim)
        queue = self.tasks_by_uav[uav.uid]
        if queue:
            # 实际轨迹受转弯和离散采样影响，优先原地补齐本区漏格。
            task = self.tasks[queue[0]]
            ids = np.array(sorted(task.cells))
            plan = self._plan(Start(uav, (uav.x, uav.y)), self._paths(ids),
                              self.world.bases, 0)
            if plan is not None:
                self._activate(uav, task.seq, plan)
                return True
            self._release_owned_task(task, sim, "remaining_energy")
        self._replan_idle(sim, "request")
        return bool(uav.waypoints)

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim),
                    assignment_rule="survey_routes_forecast_matching")
