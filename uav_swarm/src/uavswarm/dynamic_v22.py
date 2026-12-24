"""v2.2 全图责任区 + 重点格平均首次观测预算 + 连通边界协作。"""

from dataclasses import dataclass
import math

import numpy as np

from .dynamic_v2 import _Candidate
from .dynamic_v3 import DynamicV3Scheduler, Plan, Start
from .dynamic_v9 import DynamicV9Scheduler
from .global_plan import Choice, boundary_options, choose_team, partitions


@dataclass(frozen=True)
class Profile:
    path: tuple
    mode: str
    duration: float
    wait: float
    count: int


class DynamicV22Scheduler(DynamicV9Scheduler):
    name = "dynamic_v22"

    def __init__(self, cfg):
        super().__init__(cfg)
        c = cfg.get(self.name, {}).get("global_plan", {})
        budget = c.get("budget_s", 240)
        self.budget = None if budget is None else float(budget)
        if self.budget is not None and (
            not math.isfinite(self.budget) or self.budget < 0
        ):
            raise ValueError("重点等待预算须非负或 null")
        self.hot_routes = bool(c.get("hot_routes", True))
        self.plain_opening = bool(c.get("plain_opening", False))
        self.boundaries = bool(c.get("boundaries", True))
        self.opening = c.get("opening", "auto")
        if self.opening not in ("auto", "lloyd", "balanced", "rcb"):
            raise ValueError("未知开局")
        self.due = self.period
        self.opening_log = []
        self.selected = None
        self.seen_sum = 0.0
        self.stats.update(
            boundary_reviews=0,
            boundary_moves=0,
            priority_veto=0,
            smoke_kept=0,
            global_fallback=0,
        )

    def scenario_conditions(self, sim):
        return dict(
            super().scenario_conditions(sim),
            assignment_rule="global_budget",
            budget_s=self.budget,
            hot_routes=self.hot_routes,
            boundaries=self.boundaries,
            plain_opening=self.plain_opening,
            opening=self.opening,
            selected=self.selected,
        )

    def on_cells_covered(self, flat, sim):
        self.seen_sum += (sim.t + sim.dt) * int(self.high_mask.ravel()[flat].sum())
        super().on_cells_covered(flat, sim)

    def _profile(self, path, mode, hot, pause, turn):
        """航段内按重点格中心投影估时。折角用转向时间估价，核实工时沿路线摊开。"""
        seconds = wait = 0.0
        heading = None
        count = 0
        for i, p in enumerate(path):
            if i:
                prev = path[i - 1]
                theta = math.atan2(p.y - prev.y, p.x - prev.x)
                if heading is not None:
                    seconds += abs(math.remainder(theta - heading, 2 * math.pi)) / turn
                seconds += math.dist(prev[:2], p[:2]) / self.cruise
                heading = theta
            if i and path[i - 1].targets == p.targets:
                continue
            pair = i + 1 < len(path) and path[i + 1].targets == p.targets
            if hot:
                points = hot.intersection(p.targets)
                if points:
                    count += len(points)
                    wait += len(points) * seconds
                    if pair:
                        end = path[i + 1]
                        theta = math.atan2(end.y - p.y, end.x - p.x)
                        if heading is not None:
                            wait += (
                                len(points)
                                * abs(math.remainder(theta - heading, 2 * math.pi))
                                / turn
                            )
                        wait += (
                            sum(
                                abs(p.x - self.xy[j, 0])
                                if p.y == end.y
                                else abs(p.y - self.xy[j, 1])
                                for j in points
                            )
                            / self.cruise
                        )
        # 当前扫线可能已经飞过部分漏格，暂按路线结束才补齐。
        wait += (len(hot) - count) * seconds
        wait *= 1 + pause / max(seconds, 1.0)
        return Profile(path, mode, seconds + pause, wait, len(hot))

    def _profiles(self, ids, start):
        hot = set(ids[self.high_flat[ids] > 0].tolist())
        pause = float(self.pause_field[ids].sum())
        turn = start.uav.turn
        for path, _ in self._routes(start, self._paths(ids)):
            yield self._profile(path, "sweep", hot, pause, turn)
        if not (self.hot_routes and 0 < len(hot) < len(ids)):
            return
        # 先单独服务重点格，再从最合适的入口接回未分配给前缀的剩余格。
        heads = self._routes(start, self._paths(np.array(sorted(hot))))
        rest = self._paths(ids[self.high_flat[ids] == 0])
        for path, _ in sorted(heads, key=lambda p: p[1])[:4]:
            end = Start(start.uav, path[-1][:2])
            tail, _ = min(
                self._routes(end, rest),
                key=lambda p: p[1] + math.dist(end.xy, p[0][0][:2]),
            )
            yield self._profile(path + tail, "hot", hot, pause, turn)

    def _option(self, start, profile):
        u = start.uav
        entry = profile.path[0]
        turn = math.atan2(entry.y - start.xy[1], entry.x - start.xy[0])
        approach = (
            start.delay
            + math.dist(start.xy, entry[:2]) / self.cruise
            + abs(math.remainder(turn - u.heading, 2 * math.pi)) / u.turn
        )
        if len(profile.path) > 1:
            nxt = profile.path[1]
            approach += (
                abs(
                    math.remainder(
                        math.atan2(nxt.y - entry.y, nxt.x - entry.x) - turn, 2 * math.pi
                    )
                )
                / u.turn
            )
        seconds = approach + profile.duration
        if not self._safe(start, seconds, profile.path[-1][:2]):
            return None
        return Choice(
            Plan(profile.path, seconds, seconds, profile.mode),
            profile.wait + profile.count * approach,
        )

    def _candidate_edges(self, starts, ids):
        """各分区的可行路线共用同一份安全与覆盖规则。"""
        for name, parts in partitions(
            ids, self.world.n, self.xy, self.work, [s.xy for s in starts]
        ):
            if self.opening not in ("auto", name):
                continue
            edges = {}
            for j, cells in enumerate(parts):
                # 条带与起点无关。小格集的串点次序由各自的入口决定。
                cached = (
                    list(self._profiles(cells, starts[0]))
                    if len(cells) > self.sparse
                    else None
                )
                for i, s in enumerate(starts):
                    choices = cached if cached is not None else self._profiles(cells, s)
                    edges[i, j] = [
                        c for p in choices if (c := self._option(s, p)) is not None
                    ]
            yield name, parts, edges

    def _opening(self, starts):
        ids = np.flatnonzero(self._cleanup_free_mask(self.sim))
        count = int(self.high_flat[ids].sum())
        best = None
        for name, parts, edges in self._candidate_edges(starts, ids):
            team = choose_team(len(starts), edges, count, self.budget)
            self.stats["match_solves"] += 1
            self.stats["candidate_regions"] += len(parts)
            if team is None:
                continue
            self.opening_log.append(
                dict(
                    name=name,
                    mean=team.mean,
                    finish=team.finish,
                    excess=team.excess,
                    hot=sum(c.plan.mode == "hot" for _, _, c in team.assignments),
                )
            )
            if best is None or team.key < best[0].key:
                best = team, name, parts
                winning_edges = edges
        if best and self.plain_opening:
            # 配对消融。锁定每架飞机的责任区，只拿掉起飞时的热点前缀。
            initial, name, parts = best
            restricted = {
                (i, j): [c for c in winning_edges[i, j] if c.plan.mode != "hot"]
                for i, j, _ in initial.assignments
            }
            team = choose_team(len(starts), restricted, count, self.budget)
            if team is None:
                return None
            log = next(o for o in self.opening_log if o["name"] == name)
            log.update(mean=team.mean, finish=team.finish, excess=team.excess, hot=0)
            return team, name, parts
        return best

    def _replan_idle(self, sim, trigger, exclude=(), uavs=None, include_new=True):
        if trigger == "init":
            starts, _ = self._starts(sim, exclude, uavs)
            chosen = self._opening(starts)
            if chosen:
                team, self.selected, parts = chosen
                matched = []
                for i, j, c in team.assignments:
                    u = starts[i].uav
                    candidate = _Candidate(str(j), "new", "cells", (), parts[j], 1.0)
                    task = self._ensure_task_for_candidate(candidate, sim)
                    if not self._assign_task(
                        task,
                        u,
                        sim,
                        reason="v22:" + self.selected,
                        info=f"{c.plan.mode} eta={c.plan.seconds:.1f}s",
                    ):
                        raise RuntimeError("全图开局出现空任务")
                    # 保留经团队预算审核的原始路线，小区也不在起飞前二次改写。
                    DynamicV3Scheduler._activate(self, u, task.seq, c.plan)
                    matched.append((u.uid, task.seq))
                self.stats["matched_edges"] += len(matched)
                self.match_batches.append((sim.t, len(starts), len(parts)))
                self.last_match = dict(
                    trigger=trigger,
                    matched=matched,
                    ready=len(starts),
                    forecast=0,
                    candidates=len(parts),
                )
                return matched
            self.stats["global_fallback"] += 1
        return super()._replan_idle(sim, trigger, exclude, uavs, include_new)

    def _alternatives(self, u, ids):
        start = Start(u, (u.x, u.y), self._delay(u))
        return [
            c
            for p in self._profiles(ids, start)
            if (c := self._option(start, p)) is not None
        ]

    def _current(self, u, task):
        start = Start(u, (u.x, u.y), self._delay(u))
        path = tuple(w for w in u.waypoints if not task.cells.isdisjoint(w.targets))
        if path:
            hot = task.cells & self.hot_ids
            p = self._profile(
                path,
                "current",
                hot,
                float(self.pause_field[list(task.cells)].sum()),
                u.turn,
            )
            return self._option(start, p)
        return None

    def setup(self, sim):
        # 单局入口允许只传平台配置。收尾实验室需要对应的策略键。
        local = sim.cfg.get(self.name, {})
        if "sparse_cells" not in local.get("survey", {}):
            survey = dict(local.get("survey", {}), sparse_cells=self.sparse)
            sim.cfg = dict(sim.cfg, dynamic_v22=dict(local, survey=survey))
        super().setup(sim)
        self.hot_ids = set(np.flatnonzero(self.high_flat).tolist())

    def on_smoke_change(self, sim, region, message):
        if not self.selected or self.world.raw >= self.batch_at:
            return super().on_smoke_change(sim, region, message)
        self.intentions.clear()
        self._refresh_priority()
        self.stats["smoke_changes"] += 1
        affected = [
            t
            for t in self.tasks.values()
            if t.owner is not None
            and t.remaining
            and self._task_overlaps_region(t, region)
        ]
        sim.emit(
            "smoke_change",
            message=message + f"affected_tasks={len(affected)}; local replan",
        )
        if not affected:
            return
        self.stats["replans"] += 1
        released = False
        for task in affected:
            u = sim.uavs[task.owner]
            ids = np.array(sorted(task.cells))
            options = self._alternatives(u, ids)
            if not options:
                self._release_owned_task(task, sim, "smoke_affected")
                self.stats["released_for_smoke"] += 1
                released = True
                continue
            remaining = 0 if self.budget is None else max(0.0, self.budget - sim.t)
            limit = remaining * int(self.high_flat[ids].sum())

            def rank(c):
                return (
                    0 if self.budget is None else max(0.0, c.wait - limit),
                    c.plan.seconds,
                )

            plan = min(options, key=rank).plan
            u.waypoints = list(plan.path)
            self.predictions.pop(u.uid, None)
            self.stats["smoke_kept"] += 1
        if released:
            self._capacity_next_t = 0.0
            self._replan_idle(sim, "smoke_change", include_new=False)

    def _region_seconds(self, u, ids, choice):
        return choice.plan.seconds

    def _rebalance(self, sim, reason):
        # 85% 后原任务常已破碎，恢复 v1.9 的跨区重切与批量接力。
        if not self.selected or self.world.raw >= self.batch_at:
            return super()._rebalance(sim, reason)
        if not self.boundaries:
            return
        self.sync_tasks(sim)
        people = self._people(sim)
        self.stats["boundary_reviews"] += 1
        current = {}
        tasks = {}
        for uid, u in people.items():
            t = self.tasks[self.active_task[uid]]
            c = self._current(u, t)
            if c is not None:
                tasks[uid] = t
                current[uid] = c
        # 格子总账含已发生的等待、剩余格的当前年龄和各机预测增量。
        remaining = int(np.count_nonzero(self.high_mask & ~self.world.covered))
        slack = (
            math.inf
            if self.budget is None
            else max(
                0.0,
                self.budget * len(self.hot_ids)
                - self.seen_sum
                - remaining * sim.t
                - sum(c.wait for c in current.values()),
            )
        )
        eligible = {
            uid
            for uid, t in tasks.items()
            if t.remaining >= self.min_part
            and sim.t - max(t.last_switch_t, self.last_joint.get(uid, -math.inf))
            >= self.lock
        }
        # 只在真实四邻接表上找邻居，包围盒接近不足以认定能接手。
        labels = self.cell_task_arr.reshape(self.world.mask.shape)
        lookup = {tasks[i].seq: i for i in eligible}
        pairs = set()
        for a, b in ((labels[1:], labels[:-1]), (labels[:, 1:], labels[:, :-1])):
            diff = (a != b) & (a >= 0) & (b >= 0)
            for x, y in zip(a[diff], b[diff]):
                if x in lookup and y in lookup:
                    pairs.add(tuple(sorted((lookup[x], lookup[y]))))
        eta = {
            i: self._region_seconds(people[i], tasks[i].cells, c)
            for i, c in current.items()
        }
        ranked = []
        for i, j in sorted(pairs):
            if eta[i] < eta[j]:
                i, j = j, i
            if (
                tasks[i].remaining < 2 * self.min_part
                or eta[i] - eta[j] <= self.margin
                or people[j].state != "SEARCH"
            ):
                continue
            ranked.append((-(eta[i] - eta[j] + 0.3 * eta[i]), i, j))
        best = None
        for _, i, j in sorted(ranked)[: self.pairs]:
            self.stats["joint_checks"] += 1
            a, b = [
                (people[h], tasks[h], np.array(sorted(tasks[h].cells))) for h in (i, j)
            ]
            base = [eta[i], eta[j]]
            bound = current[i].wait + current[j].wait + slack
            for x, y in boundary_options(
                a[1].cells,
                b[1].cells,
                self.world.n,
                self.work,
                0.5 * (eta[i] - eta[j]),
                self.min_part,
            ):
                self.stats["proposals"] += 1
                left = self._alternatives(a[0], x)
                right = self._alternatives(b[0], y)
                right_cost = [(q, self._region_seconds(b[0], y, q)) for q in right]
                for p in left:
                    left_cost = self._region_seconds(a[0], x, p)
                    for q, seconds in right_cost:
                        after = [left_cost, seconds]
                        gain = eta[i] - max(after)
                        if gain <= self.margin or sum(after) > sum(base) + 0.25 * gain:
                            continue
                        if p.wait + q.wait > bound + 1e-8:
                            self.stats["priority_veto"] += 1
                            continue
                        team = sorted(
                            [v for h, v in eta.items() if h not in (i, j)] + after,
                            reverse=True,
                        )
                        key = (team, sum(after), p.wait + q.wait)
                        if best is None or key < best[0]:
                            best = (
                                key,
                                (
                                    a,
                                    b,
                                    "shift",
                                    x,
                                    y,
                                    p.plan,
                                    q.plan,
                                    base,
                                    after,
                                    reason,
                                ),
                            )
        if best:
            self._commit_pair(sim, *best[1])
            self.stats["boundary_moves"] += 1
