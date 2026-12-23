"""v1.5.0 事件驱动协同。以当前任务的预计最晚完成时间为局部优化目标。"""

from dataclasses import dataclass
import math

import numpy as np

from .allocation import solve_min_cost_max_matching
from .dynamic_v2 import _Candidate
from .dynamic_v3 import Plan, Start
from .dynamic_v4 import DynamicV4Scheduler


@dataclass(frozen=True)
class Transfer:
    """未提交的交接方案。部分接力时原任务保留其编号。"""
    seq: int
    helper: int
    take: tuple
    keep_plan: Plan | None
    help_plan: Plan
    before: float
    after: float
    paused: bool

    @property
    def key(self):
        # 先看全队最晚完成，再看两条路线合计代价、调动格数，最后稳定破平。
        work = self.help_plan.cost + (self.keep_plan.cost if self.keep_plan else 0)
        return self.after, work, len(self.take), self.seq, self.helper


class DynamicV5Scheduler(DynamicV4Scheduler):
    name = "dynamic_v5"

    def __init__(self, cfg):
        super().__init__(cfg)
        c = cfg.get(self.name, {}).get("coordination", {})
        self.share_work = bool(c.get("share_work", True))
        self.pause_decision = bool(c.get("pause_decision", True))
        self.next_area = bool(c.get("next_area", True))
        self.min_gain = max(0., float(c.get("min_gain_s", 12)))
        self.cooldown = max(0., float(c.get("cooldown_s", 24)))
        self.min_part = max(1, int(c.get("min_part_cells", 6)))
        self.probability = float(c.get("broadcast_probability", .5))
        if not 0 <= self.probability <= 1:
            raise ValueError("broadcast_probability 必须在 [0,1] 内")
        self.stats.update(partial_handoffs=0, full_handoffs=0, pause_waits=0, pause_relays=0,
                          projected_routes=0, changed_exits=0, share_checks=0)
        self.intentions = {}
        self.relay_log = []

    def _delay(self, u, candidate=None):
        """只用已发现的候选。核实结束前不读取真假标签。"""
        dt = self.sim.dt
        def ticks(t):
            return math.ceil(max(0, t) / dt) * dt

        broadcast = ticks(self.sim.cfg["sensor"]["broadcast_s"])
        wait = 0.
        if u.state == "VERIFY":
            wait = ticks(u.verify_timer) + self.probability * broadcast
        elif u.state == "BROADCAST":
            wait = ticks(u.broadcast_timer)
        for c in ([candidate] if candidate is not None else []) + u.pending_checks:
            wait += ticks(u._verify_time(c.s, self.world.beta_at(c.x, c.y)))
            wait += self.probability * broadcast
        return wait

    def _forecast(self, u, candidate=None):
        """跳过已扫完的航段。按当前残余航迹估算可用时刻与位置。"""
        xy = u.x, u.y
        eta = self._delay(u, candidate)
        covered = self.world.covered.ravel()
        for wp in u.waypoints:
            if all(covered[c] for c in wp.targets):
                continue
            eta += math.dist(xy, wp[:2]) / self.cruise
            xy = wp[:2]
        return Start(u, xy, eta)

    def _replan_idle(self, sim, trigger, exclude=(), uavs=None, include_new=True):
        self.intentions.clear()
        matched = super()._replan_idle(sim, trigger, exclude, uavs, include_new)
        # 第二阶段只调整第一段的出口。下次遇到新决策时重新匹配，绝不占格。
        if matched and include_new and self.next_area:
            self._second_stage(sim, matched)
        return matched

    def _second_stage(self, sim, matched):
        areas = self._areas(sim, True)
        if not areas:
            return
        # 让已有工作的队友也参加意向竞争，避免多人被同一个近邻出口吸引。
        forecasts = [self._forecast(u) for u in sim.uavs
                     if u.state in ("SEARCH", "VERIFY", "BROADCAST")
                     and self.tasks_by_uav[u.uid]]
        centers = np.array([self.xy[ids].mean(axis=0) for ids, _ in areas])
        priorities = np.array([self._priority(ids) for ids, _ in areas])
        costs = np.full((len(forecasts), len(areas)), np.inf)
        for i, start in enumerate(forecasts):
            travel = np.linalg.norm(centers - start.xy, axis=1) / self.cruise
            costs[i] = start.delay + travel - self.bonus * priorities
        proposals = solve_min_cost_max_matching(costs)[0]
        current = dict(matched)
        for i, j, _ in proposals:
            finish = forecasts[i]
            u = finish.uav
            if u.uid not in current:
                continue
            ids, _ = areas[j]
            future = self._paths(ids)
            hints = self._entry_hints(future)
            current_ids = np.array(sorted(self.tasks[current[u.uid]].cells))
            start = Start(u, (u.x, u.y))
            alternative = self._plan(start, self._paths(current_ids),
                                     hints, self._priority(current_ids))
            # 第一段已做返航检查。再从每个出口校验完整两段能量，
            # 并比较真实候选路线长度，而非仅比较入口间距。
            initial = self._plan(finish, future, self.world.bases, 0.)
            if initial is None:
                continue
            self.intentions[u.uid] = tuple(int(x) for x in ids)
            self.stats["projected_routes"] += 1
            if alternative is None or alternative.path[-1][:2] == finish.xy:
                continue
            if alternative.seconds > finish.delay + self.min_gain:
                continue
            next_start = Start(u, alternative.path[-1][:2], alternative.seconds)
            revised = self._plan(next_start, future, self.world.bases, 0.)
            if revised is not None and revised.seconds + self.min_gain < initial.seconds:
                u.waypoints = list(alternative.path)
                self.stats["changed_exits"] += 1

    def _route(self, start, ids):
        return self._plan(start, self._paths(ids), self.world.bases, 0.)

    def _pieces(self, ids, owner, helper):
        """沿行或列切分，尝试对半分和按原机停机状态调整比例。"""
        if len(ids) < 2 * self.min_part:
            return
        xy = self.xy[ids]
        diff = (np.linalg.norm(xy - helper.xy, axis=1)
                - np.linalg.norm(xy - owner.xy, axis=1)) / self.cruise
        seen = set()
        for axis in (0, 1):
            order = np.argsort(xy[:, axis], kind="stable")
            reverse = diff[order[0]] > diff[order[-1]]
            if reverse:
                order = order[::-1]
            for fraction in (.5, .7 if owner.delay > 0 else .3):
                n = round(len(ids) * fraction)
                edge = xy[order[n-1], axis]
                mask = xy[:, axis] >= edge if reverse else xy[:, axis] <= edge
                if min(mask.sum(), (~mask).sum()) < self.min_part:
                    continue
                take = tuple(ids[mask].tolist())
                if take not in seen:
                    seen.add(take)
                    yield ids[~mask], ids[mask]

    def _best_transfer(self, sim, helpers, required=None, candidate=None, paused_only=False):
        """只在已派任务上作局部搜索，未派区域继续走原有全队匹配。"""
        owners = [u for u in sim.uavs if u.state in ("SEARCH", "VERIFY", "BROADCAST")
                  and self.tasks_by_uav[u.uid]]
        if not owners or not helpers:
            return None
        eta = {u.uid: self._forecast(u, candidate if u is required else None).delay
               for u in owners}
        before = max(eta.values())
        if before <= self.min_gain:
            return None
        best = None
        for u in owners:
            if required is not None and u is not required:
                continue
            if paused_only and u.state == "SEARCH":
                continue
            if u is not required and u.state == "SEARCH" and not self.share_work:
                continue
            floor = max((v for k, v in eta.items() if k != u.uid), default=0.)
            if floor + self.min_gain >= before:
                continue
            task = self.tasks[self.tasks_by_uav[u.uid][0]]
            if sim.t - task.last_switch_t < self.cooldown:
                continue
            ids = np.array(sorted(task.cells))
            delay = self._delay(u, candidate if u is required else None)
            owner = Start(u, (u.x, u.y), delay)
            self.stats["share_checks"] += 1
            # 对照组也可原地重排，防止把原机自己就能省下的时间归给帮手。
            solo = self._route(owner, ids)
            baseline = min(before, max(floor, solo.seconds)) if solo else before
            for h in helpers:
                if (h is u or h.state != "SEARCH" or self.tasks_by_uav[h.uid]
                        or self._headroom_wh(h) <= 0):
                    continue
                helper = Start(h, (h.x, h.y))
                approach = np.linalg.norm(self.xy[ids] - helper.xy, axis=1).min()
                if approach / self.cruise + self.min_gain >= baseline:
                    continue
                options = [(None, ids)]
                if self.share_work or u is required or u.state != "SEARCH":
                    options.extend(self._pieces(ids, owner, helper))
                for keep, take in options:
                    keep_plan = self._route(owner, keep) if keep is not None else None
                    if keep is not None and keep_plan is None:
                        continue
                    help_plan = self._route(helper, take)
                    if help_plan is None:
                        continue
                    after = max(floor, help_plan.seconds, keep_plan.seconds if keep_plan else 0.)
                    observer = getattr(self, "_observe_transfer", None)
                    if observer is not None:
                        observer(task, h, take, keep_plan, baseline, after, floor)
                    if after + self.min_gain >= baseline:
                        continue
                    choice = Transfer(task.seq, h.uid, tuple(take.tolist()),
                                      keep_plan, help_plan, before, after,
                                      u is required or u.state != "SEARCH")
                    if best is None or choice.key < best.key:
                        best = choice
        return best

    def _commit_transfer(self, sim, transfer):
        task = self.tasks[transfer.seq]
        original, helper = sim.uavs[task.owner], sim.uavs[transfer.helper]
        if (helper.state != "SEARCH" or self.tasks_by_uav[helper.uid]
                or not set(transfer.take).issubset(task.cells)):
            raise RuntimeError("接力提交前任务归属发生变化")
        if transfer.keep_plan is None:
            kind = "full"
            self._release_owned_task(task, sim, self.name.removeprefix("dynamic_") + ":full")
            new = task
        else:
            kind = "partial"
            task.cells.difference_update(transfer.take)
            task.last_switch_t = sim.t
            new = self._ensure_task_for_candidate(
                _Candidate("split", "new", "cells", (), transfer.take, 1.), sim)
            self._activate(original, task.seq, transfer.keep_plan)
        info = f"projected={transfer.before:.1f}s->{transfer.after:.1f}s"
        if not self._assign_task(new, helper, sim, from_uid=original.uid,
                                 kind="handoff", reason=self.name.removeprefix("dynamic_") + ":" + kind, info=info):
            raise RuntimeError("接力任务为空")
        self._activate(helper, new.seq, transfer.help_plan)
        self.stats[kind + "_handoffs"] += 1
        if transfer.paused:
            self.stats["pause_relays"] += 1
        self.relay_log.append(dict(t_s=sim.t, from_uav_id=original.uid,
                                   to_uav_id=helper.uid, task_id=new.tid,
                                   kind=kind, paused=transfer.paused,
                                   cells=list(transfer.take)))
        self.intentions.clear()

    def _try_help(self, helper, sim):
        if sim.mission_complete or not (self.share_work or self.pause_decision):
            return False
        choice = self._best_transfer(sim, [helper])
        if choice is None:
            return False
        self._commit_transfer(sim, choice)
        return True

    def assign_region(self, uav, sim):
        self.intentions.pop(uav.uid, None)
        # 停机发生时队友往往都在忙。在队友首次空闲时复议，避免一等到底。
        if (self.pause_decision and not self.tasks_by_uav[uav.uid]
                and any(v.state in ("VERIFY", "BROADCAST") and self.tasks_by_uav[v.uid]
                        for v in sim.uavs)):
            choice = self._best_transfer(sim, [uav], paused_only=True)
            if choice:
                self._commit_transfer(sim, choice)
                return True
        if super().assign_region(uav, sim):
            return True
        return self._try_help(uav, sim)

    def on_candidate_found(self, uav, cand, sim):
        if not self.verify_pause or not self.pause_decision:
            return super().on_candidate_found(uav, cand, sim)
        self.intentions.pop(uav.uid, None)
        self.sync_tasks(sim)
        queue = self.tasks_by_uav[uav.uid]
        if not queue:
            return True
        helpers = [v for v in sim.uavs if v is not uav and v.state == "SEARCH"
                   and not self.tasks_by_uav[v.uid]]
        choice = self._best_transfer(sim, helpers, uav, cand)
        if choice is not None:
            self._commit_transfer(sim, choice)
            return True
        projected = self._forecast(uav, cand)
        start = Start(uav, (uav.x, uav.y))
        if not self._safe(start, projected.delay, projected.xy):
            return super().on_candidate_found(uav, cand, sim)
        # 无空闲接手机时先保留，队友真正空闲后仍可再次比较。
        self.stats["pause_waits"] += 1
        return True

    def on_smoke_change(self, sim, region, message):
        self.intentions.clear()
        super().on_smoke_change(sim, region, message)

    def on_failure(self, uav, sim):
        self.intentions.clear()
        super().on_failure(uav, sim)

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim),
                    assignment_rule="rolling_makespan_sharing",
                    share_work=self.share_work, pause_decision=self.pause_decision,
                    next_area=self.next_area, min_gain_s=self.min_gain,
                    cooldown_s=self.cooldown, min_part_cells=self.min_part,
                    broadcast_probability=self.probability)
