"""v1.6 按预计工作量分区，执行到指定进度后只重排未覆盖部分。"""
from dataclasses import dataclass
import math

import numpy as np

from .decision_log import DecisionLog, plan_info
from .dynamic_v3 import Plan, Start
from .dynamic_v5 import DynamicV5Scheduler
from .survey import connect, length
from .workload import RouteFeatures, RouteScore, WorkAreas, effort_fields


@dataclass(frozen=True)
class ScoredPlan(Plan):
    features: RouteFeatures


class DynamicV6Scheduler(DynamicV5Scheduler):
    name = "dynamic_v6"

    def __init__(self, cfg):
        super().__init__(cfg)
        c = cfg.get(self.name, {}).get("planning", {})
        self.adaptive = bool(c.get("adaptive", True))
        self.late = bool(c.get("late_exit", True))
        self.pause_estimate = bool(c.get("estimate_pauses", True))
        self.separate_priority = bool(c.get("separate_priority", True))
        self.unit = int(c.get("unit_cells", 8))
        self.span = int(c.get("window_units", 3))
        self.limit = float(c.get("target_s", 240))
        self.tail_limit = float(c.get("tail_target_s", 95))
        self.progress = float(c.get("review_at", .70))
        self.gain = float(c.get("exit_gain_s", 6))
        self.expected_points = float(c.get("expected_points", 20))
        self.pause_seconds = float(c.get("pause_cost_s", 36))
        if not (0 < self.progress < 1 and self.limit > 0 and self.tail_limit > 0 and
                self.gain >= 0 and self.expected_points >= 0 and self.pause_seconds >= 0):
            raise ValueError("无效的工作量或出口复议参数")
        self.scorer = RouteScore(self.repeat_weight, self.exit_weight, self.bonus)
        self.journal = DecisionLog(bool(c.get("record", False)))
        self._observe_match = self.journal.match
        self._observe_transfer = self.journal.transfer
        self.pending_reviews = {}
        self.predictions = {}
        self.stats.update(reviews=0, exit_changes=0, next_observed=0, next_hits=0,
                          assigned_cells=0, issued=0, big_tasks=0)
        self._last_transfer = None

    def setup(self, sim):
        self.partition = WorkAreas(sim.world.n, self.unit, self.span)
        super().setup(sim)

    def _refresh_priority(self):
        super()._refresh_priority()
        if self.separate_priority:
            self.cell_priority_flat = self.cell_value_flat
        self.sweep_field, self.pause_field = effort_fields(
            self.radii, self.world.grid, self.cruise*self.sim.dt, self.cruise,
            self.world.prior.ravel(), self.expected_points,
            self.pause_seconds if self.verify_pause and self.pause_estimate else 0.)
        self.work = self.sweep_field + self.pause_field

    def _areas(self, sim, include_new):
        if not self.adaptive or not include_new:
            return super()._areas(sim, include_new)
        areas = super()._areas(sim, False)
        free = np.flatnonzero(self._cleanup_free_mask(sim))
        limit = self.tail_limit if self.world.raw >= .95 else self.limit
        areas.extend((ids, None) for ids in self.partition.regions(free, self.work, limit))
        return areas

    def _routes(self, start, paths):
        points, options = paths
        if points:
            path = connect(points, start.xy)
            return [(path, length(path)), (path[::-1], length(path))]
        return options

    def _evaluate(self, start, path, inside, hints, priority, pause, mode):
        entry, end = path[0][:2], path[-1][:2]
        f = RouteFeatures(start.delay, math.dist(start.xy, entry)/self.cruise,
                          inside/self.cruise, pause,
                          self._approach_repeat(start.xy, entry)/self.cruise,
                          min(math.dist(end, p) for p in hints)/self.cruise, priority)
        if not self._safe(start, f.seconds, end):
            return None
        return ScoredPlan(path, f.seconds, self.scorer(f), mode, f)

    def _edge_plan(self, start, ids, paths, hints, priority):
        if not (self.adaptive or self.late or self.pause_estimate or self.separate_priority):
            return super()._edge_plan(start, ids, paths, hints, priority)
        pause = float(self.pause_field[ids].sum())
        mode = "disk" if paths[0] else "sweep"
        plans = (self._evaluate(start, path, inside, hints, priority, pause, mode)
                 for path, inside in self._routes(start, paths))
        return min((p for p in plans if p is not None), key=lambda p:p.cost, default=None)

    def _second_stage(self, sim, matched):
        if not self.late:
            super()._second_stage(sim, matched)

    def _assign_task(self, task, uav, sim, *args, **kwargs):
        ok = super()._assign_task(task, uav, sim, *args, **kwargs)
        if not ok:
            return False
        uid = uav.uid
        self.stats["issued"] += 1
        self.stats["assigned_cells"] += task.remaining
        self.stats["big_tasks"] += int(task.remaining > self.tile**2)
        if self.late and self.next_area and task.remaining > self.sparse:
            self.pending_reviews[uid] = (task.seq, task.remaining)
        previous = self.predictions.pop(uid, None)
        if previous is not None:
            ids, row = previous
            hit = bool(task.cells.intersection(ids))
            self.stats["next_observed"] += 1
            self.stats["next_hits"] += int(hit)
            if row is not None:
                row["next"] = dict(t=sim.t, task=task.seq, hit=hit)
        self.journal.attach(uid, task.seq, self.journal.matches.pop(uid, None))
        return True

    def _close(self, task, reason):
        uid = task.owner
        self.pending_reviews.pop(uid, None)
        self.journal.close(self.sim, uid, task.seq, reason, task.remaining)

    def _remove_task(self, seq):
        task = self.tasks.get(seq)
        if task is not None:
            self._close(task, "covered")
        super()._remove_task(seq)

    def _release_owned_task(self, task, sim, reason):
        self._close(task, reason)
        super()._release_owned_task(task, sim, reason)

    def _release_uav_tasks(self, uav, sim, reason):
        for seq in self.tasks_by_uav[uav.uid]:
            self._close(self.tasks[seq], reason)
        return super()._release_uav_tasks(uav, sim, reason)

    def on_failure(self, uav, sim):
        for seq in self.tasks_by_uav[uav.uid]:
            self._close(self.tasks[seq], "failure")
        self.predictions.pop(uav.uid, None)
        super().on_failure(uav, sim)

    def _best_transfer(self, sim, helpers, required=None, candidate=None, paused_only=False):
        self.journal.transfers = []
        choice = super()._best_transfer(sim, helpers, required, candidate, paused_only)
        if self.journal.enabled:
            self._last_transfer = None
            options = self.journal.transfers
            if choice is not None:
                chosen = next(i for i, item in enumerate(options)
                              if item["task"] == choice.seq and item["helper"] == choice.helper
                              and item["after_s"] == choice.after and tuple(item["moved"]) == choice.take)
                u = sim.uavs[self.tasks[choice.seq].owner]
                self._last_transfer = self.journal.event(
                    sim, u, "relay", "pause" if choice.paused else "share", options, chosen,
                    moved=list(choice.take), gain_threshold_s=self.min_gain)
            elif options:
                self.journal.event(sim, helpers[0], "relay", "insufficient_gain", options, None)
        return choice

    def _commit_transfer(self, sim, transfer):
        task = self.tasks[transfer.seq]
        if transfer.keep_plan is not None:
            # 分担导致原计划中断，不能把交出去的格算成原机的搜索进度。
            self._close(task, "split")
        super()._commit_transfer(sim, transfer)
        self.journal.attach(transfer.helper, self.active_task[transfer.helper], self._last_transfer)

    def on_candidate_found(self, uav, cand, sim):
        waits = self.stats["pause_waits"]
        original = self.active_task[uav.uid]
        delay = self._delay(uav, cand) if self.verify_pause else 0.
        pause = super().on_candidate_found(uav, cand, sim)
        if pause and original is not None:
            reason = ("wait" if self.stats["pause_waits"] > waits else
                      "share" if self.active_task[uav.uid] == original else "release")
            row = self.journal.event(sim, uav, "pause", reason, [], None, delay_s=delay)
            if reason != "release":
                self.journal.attach(uav.uid, original, row)
        return pause

    def _destination(self, sim, u, finish):
        """只给未被占用的候选区打分。若队友明显更早到达，降低其吸引力。"""
        areas = self._areas(sim, True)
        if not areas:
            return None
        peers = [self._forecast(v) for v in sim.uavs if v is not u and
                 v.state in ("SEARCH", "VERIFY", "BROADCAST")]
        centers = np.array([self.xy[ids].mean(axis=0) for ids, _ in areas])
        my_eta = finish.delay + np.linalg.norm(centers-finish.xy, axis=1)/self.cruise
        other = np.full(len(areas), np.inf)
        for peer in peers:
            other = np.minimum(other, peer.delay + np.linalg.norm(
                centers-peer.xy, axis=1)/self.cruise)
        priority = np.array([self._priority(ids) for ids, _ in areas])
        costs = my_eta + np.maximum(0., my_eta-other) - self.bonus*priority
        j = int(np.argmin(costs))
        return areas[j][0]

    def _review(self, sim, u, task, initial):
        ids = np.array(sorted(task.cells))
        remaining = tuple(w for w in u.waypoints if any(k in task.cells for k in w.targets))
        if not remaining:
            return
        finish = self._forecast(u)
        future = self._destination(sim, u, finish)
        if future is None:
            return
        self.stats["reviews"] += 1
        future_paths = self._paths(future)
        hints = self._entry_hints(future_paths)
        start = Start(u, (u.x, u.y))
        pause = float(self.pause_field[ids].sum())
        priority = self._priority(ids)
        paths = self._paths(ids)
        options = [(remaining, length(remaining)), *self._routes(start, paths)]
        plans = []
        seen = set()
        for i, (path, distance) in enumerate(options):
            if path in seen or (i and path[-1][:2] == remaining[-1][:2]):
                continue
            seen.add(path)
            p = self._evaluate(start, path, distance, hints, priority, pause,
                               "keep" if i == 0 else "revise")
            if p is None:
                if i == 0:
                    return
                continue
            plans.append(p)
        chosen = min(range(len(plans)), key=lambda i:plans[i].cost)
        if plans[chosen].cost + self.gain >= plans[0].cost:
            chosen = 0
        selected = plans[chosen]
        if chosen:
            # 意向不预占格，不修改已飞过的路线，实际覆盖仍由传感器结算。
            u.waypoints = list(selected.path)
            self.stats["exit_changes"] += 1
        row = None
        if self.journal.enabled:
            row = self.journal.event(
                sim, u, "exit", "gain" if chosen else "keep", [plan_info(p) for p in plans],
                chosen, initial=initial, cells=ids.tolist(), prediction=future.tolist(),
                progress=1-len(ids)/initial, gain_s=plans[0].cost-selected.cost)
            self.journal.attach(u.uid, task.seq, row)
        if chosen:
            self.predictions[u.uid] = (set(future.tolist()), row)

    def on_step(self, sim, smoke_changed=False):
        super().on_step(sim, smoke_changed)
        for uid, (seq, initial) in list(self.pending_reviews.items()):
            task, u = self.tasks.get(seq), sim.uavs[uid]
            if task is None or task.owner != uid:
                self.pending_reviews.pop(uid, None)
            elif u.state == "SEARCH" and 1-task.remaining/initial >= self.progress:
                self.pending_reviews.pop(uid)
                self._review(sim, u, task, initial)

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim), assignment_rule="workload_late_exit",
                    adaptive=self.adaptive, late_exit=self.late,
                    estimate_pauses=self.pause_estimate, separate_priority=self.separate_priority,
                    unit_cells=self.unit, window_units=self.span, target_s=self.limit,
                    tail_target_s=self.tail_limit, review_at=self.progress, exit_gain_s=self.gain,
                    expected_points=self.expected_points, pause_cost_s=self.pause_seconds)
