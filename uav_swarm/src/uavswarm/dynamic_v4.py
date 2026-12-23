"""v1.4.0 动态协同调度。

在 v1.3 的事件驱动匹配上加入三项可独立解释的改动：

* 区域内部允许把观测线放在相邻格之间，支持单双行混合扫掠；
* 为出口保留下一批候选区域的可行入口提示，而不是只看区域中心；
* 短核实停机保留原任务，较长停机才释放任务给队友。

这里只改变动态 v4 的策略名，v1.1--v1.3 的代码与配置保持可复现。
"""

import numpy as np

from .dynamic_v3 import DynamicV3Scheduler, Start, _Candidate
from .survey import adaptive_sweeps, disk_cover, length


class DynamicV4Scheduler(DynamicV3Scheduler):
    name = "dynamic_v4"

    def __init__(self, cfg):
        super().__init__(cfg)
        settings = cfg.get(self.name) or {}
        p = settings.get("survey", {}) or {}
        self.adaptive_sweep = bool(p.get("adaptive_sweep", True))
        # 入口前瞻与短停机保留先默认关闭。它们保留为可复现实验开关，
        # 避免未经验证的预测项改变 v1.3 已有的派工行为。
        self.lookahead_entries = bool(p.get("lookahead_entries", False))
        self.pause_retain_s = float(settings.get("pause_retain_s", 0.0))
        self.stats.update(adaptive_sweeps=0, pause_retained=0)

    def _paths(self, ids):
        w = self.world
        if len(ids) <= self.sparse:
            return disk_cover(ids, w.n, w.grid, self.radii), None
        if self.adaptive_sweep:
            options = adaptive_sweeps(
                ids, w.n, w.grid, self.radii[ids], self.sim.dt * self.cruise)
        else:
            # 允许做一个严格的消融，确认收益来自单双行混合而不是版本
            # 其他改动。
            from .survey import sweeps
            options = sweeps(
                ids, w.n, w.grid, self.radii[ids], self.sim.dt * self.cruise)
        if not self.choose_direction:
            options = [next(options)]
        else:
            options = list(options)
        self.stats["adaptive_sweeps"] += int(self.adaptive_sweep)
        return None, [(path, length(path)) for path in options]

    @staticmethod
    def _entry_hints(paths):
        """从下一块区域的候选扫法提取可用入口，避免把中心当成入口。"""
        points, options = paths
        if points:
            return [(float(p.x), float(p.y)) for p in points]
        hints = []
        for path, _ in options or ():
            if path:
                hints.extend((tuple(path[0][:2]), tuple(path[-1][:2])))
        return hints

    def _next_hints(self, area_index, centers, path_cache):
        if not self.lookahead_entries:
            # 入口前瞻关闭时，保持 v1.3 的出口代价口径，只参考最近
            # 的四个其他候选区。否则即使关闭前瞻，v4 也会因为把
            # 全部远区加入出口评分而改变派工行为，无法把收益归因于
            # 自适应扫掠本身。
            distances = np.hypot(*(centers - centers[area_index]).T)
            near = np.argsort(distances, kind="stable")
            hints = [tuple(centers[k]) for k in near[:5]
                     if int(k) != area_index]
            return hints or list(self.world.bases)
        distances = np.hypot(*(centers - centers[area_index]).T)
        near = np.argsort(distances, kind="stable")
        hints = []
        # 只看附近五个区域，避免给远方偶然的入口造成错误吸引。
        for k in near[:6]:
            if int(k) == area_index:
                continue
            hints.extend(self._entry_hints(path_cache[int(k)]))
        return hints or [tuple(centers[area_index])]

    def _edge_plan(self, start, ids, paths, hints, priority):
        return self._plan(start, paths, hints, priority)

    def _replan_idle(self, sim, trigger, exclude=(), uavs=None,
                     include_new=True):
        """v3 匹配流程，区别是把下一批路线入口纳入出口代价。"""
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
        path_cache = {i: self._paths(ids) for i, (ids, _) in enumerate(areas)}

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

        plans = {}
        costs = np.full((len(starts), len(indices)), np.inf)
        for j, area in enumerate(indices):
            ids, task = areas[area]
            hints = self._next_hints(area, centers, path_cache)
            for i, start in enumerate(starts):
                plan = self._edge_plan(start, ids, path_cache[area], hints, priority[area])
                if plan is not None:
                    plans[i, j] = plan
                    costs[i, j] = plan.cost

        final_batch = include_new and len(indices) == len(areas)
        pairs = self._match(costs, plans, final_batch)
        actual = [(i, j) for i, j, _ in pairs if i < len(idle)]
        if not actual and np.isfinite(costs[:len(idle)]).any():
            immediate = self._match(costs[:len(idle)], plans, final_batch)
            actual = [(i, j) for i, j, _ in immediate]
        self.stats["match_solves"] += 1
        self.stats["candidate_regions"] += len(indices)
        self.stats["forecast_matches"] += sum(i >= len(idle) for i, _, _ in pairs)
        observer = getattr(self, "_observe_match", None)
        if observer is not None:
            observer(sim, trigger, idle, indices, areas, plans, actual, final_batch)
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
                                 reason=f"{self.name.removeprefix('dynamic_')}:{trigger}",
                                 info=f"{plan.mode} eta={plan.seconds:.1f}s"):
                self._activate(u, task.seq, plan)
                matched.append((u.uid, task.seq))
                self.pool_handoff_from.pop(task.seq, None)
        self.stats["matched_edges"] += len(matched)
        if matched:
            self.match_batches.append((sim.t, len(idle), len(indices)))
        self.last_match = dict(trigger=trigger, matched=matched, ready=len(idle),
                               forecast=len(soon), candidates=len(indices))
        return matched

    def on_candidate_found(self, uav, cand, sim):
        if not self.verify_pause:
            return super().on_candidate_found(uav, cand, sim)
        beta = sim.world.beta_at(cand.x, cand.y)
        estimate = float(uav._verify_time(cand.s, beta))
        queue = self.tasks_by_uav.get(uav.uid, ())
        has_remaining = any(
            seq in self.tasks and self.tasks[seq].remaining for seq in queue)
        if has_remaining and estimate <= self.pause_retain_s:
            # 保留任务所有权。飞机处于 VERIFY/BROADCAST 时不会参与匹配，
            # 核实结束后沿原路线继续，避免短暂停机导致长距离交接。
            self.stats["pause_retained"] += 1
            sim.emit(
                "pause_retain", uav_id=uav.uid,
                message=f"retain_task verify_estimate={estimate:.1f}s")
            return True
        return super().on_candidate_found(uav, cand, sim)

    def scenario_conditions(self, sim):
        return dict(
            super().scenario_conditions(sim),
            assignment_rule="survey_routes_entry_lookahead_matching",
            adaptive_sweep=bool(self.adaptive_sweep),
            pause_retain_s=float(self.pause_retain_s),
        )

