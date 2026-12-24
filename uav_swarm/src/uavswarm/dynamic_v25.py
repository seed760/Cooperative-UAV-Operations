"""v2.5 起飞前移动真实边界，飞行中用同一工时模型复核相邻区。"""

import math

import numpy as np

from .dynamic_v22 import DynamicV22Scheduler
from .dynamic_v23 import Opening, verify
from .global_plan import Team, boundary_options, neighbors
from .work_model import features, load_model

MODES = ("base", "geometry", "opening", "online", "both")


class DynamicV25Scheduler(DynamicV22Scheduler):
    name = "dynamic_v25"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.learn = cfg.get(self.name, {}).get("learning", {})
        self.mode = self.learn.get("mode", "both")
        if self.mode not in MODES:
            raise ValueError("未知边界实验模式")
        self.model = None
        self.reason = "base"
        self.edits = []
        self.stats.update(
            opening_tests=0, opening_moves=0, initial_estimates=0, online_estimates=0
        )

    def scenario_conditions(self, sim):
        return dict(
            super().scenario_conditions(sim),
            assignment_rule="work_boundary",
            mode=self.mode,
            work_status=self.reason,
            opening_moves=len(self.edits),
        )

    def _estimate(self, u, ids, c, phase):
        if self.model is None:
            return c.plan.seconds
        if isinstance(ids, set):
            ids = np.array(sorted(ids))
        x = features(self, u, ids, c)
        self.stats[phase + "_estimates"] += 1
        return self.model.predict(x)

    def _region_seconds(self, u, ids, choice):
        if self.mode in ("online", "both") and self.model is not None:
            return self._estimate(u, ids, choice, "online")
        return choice.plan.seconds

    def _opening(self, starts):
        original = super()._opening(starts)
        if not original or self.mode == "base":
            return original
        if (
            len(starts) != 9
            or self.budget != 240
            or self.opening != "auto"
            or self.plain_opening
            or not self.hot_routes
            or not self.boundaries
        ):
            self.reason = "unsupported"
            return original
        team, name, parts = original
        if self.mode != "geometry":
            try:
                self.model = load_model(self.learn.get("model"))
                i, j, c = team.assignments[0]
                self.model.predict(features(self, starts[i].uav, parts[j], c))
            except (
                OSError,
                KeyError,
                ValueError,
                TypeError,
                ArithmeticError,
                RecursionError,
            ):
                self.model = None
                self.reason = "model_fallback"
                return original
        self.reason = self.mode
        if self.mode == "online":
            return original
        changed, parts = self._refine_opening(starts, team, list(parts))
        if not self.edits:
            return original
        verify(self, starts, Opening(changed, name, parts, self.budget, {}))
        for entry in self.opening_log:
            if entry["name"] == name:
                entry.update(
                    mean=changed.mean,
                    finish=changed.finish,
                    excess=changed.excess,
                    hot=sum(c.plan.mode == "hot" for _, _, c in changed.assignments),
                )
        return changed, name, parts

    def _refine_opening(self, starts, team, parts):
        """沿用原匹配。每轮只提交一块连通的、能降低双机瓶颈的边界移交。"""
        region = {i: j for i, j, _ in team.assignments}
        assigned = {i: c for i, _, c in team.assignments}

        def cost(i, ids, c):
            return self._estimate(starts[i].uav, ids, c, "initial")

        eta = {i: cost(i, parts[j], assigned[i]) for i, j in region.items()}
        count = max(1, sum(int(self.high_flat[ids].sum()) for ids in parts))
        limit = max(self.budget, team.mean) * count
        for _ in range(2):
            areas = {i: set(parts[j].tolist()) for i, j in region.items()}
            owners = {k: i for i, area in areas.items() for k in area}
            pairs = {
                (i, owners[v])
                for k, i in owners.items()
                for v in neighbors(k, self.world.n)
                if v in owners and owners[v] != i
            }
            ranked = sorted(
                (-(eta[i] - eta[j] + 0.3 * eta[i]), i, j)
                for i, j in pairs
                if eta[i] - eta[j] > self.margin and len(areas[i]) >= 2 * self.min_part
            )
            best = None
            for _, i, j in ranked[:4]:
                bound = limit - math.fsum(
                    c.wait for h, c in assigned.items() if h not in (i, j)
                )
                others = [v for h, v in eta.items() if h not in (i, j)]
                for x, y in boundary_options(
                    areas[i],
                    areas[j],
                    self.world.n,
                    self.work,
                    (eta[i] - eta[j]) / 2,
                    self.min_part,
                ):
                    self.stats["opening_tests"] += 1
                    left, right = [
                        [
                            (cost(h, ids, c), c)
                            for c in self._alternatives(starts[h].uav, ids)
                        ]
                        for h, ids in ((i, x), (j, y))
                    ]
                    for a, p in left:
                        for b, q in right:
                            gain = eta[i] - max(a, b)
                            if (
                                gain <= self.margin
                                or a + b > eta[i] + eta[j] + 0.25 * gain
                            ):
                                continue
                            if p.wait + q.wait > bound + 1e-8:
                                self.stats["priority_veto"] += 1
                                continue
                            key = (
                                sorted([*others, a, b], reverse=True),
                                a + b,
                                p.wait + q.wait,
                            )
                            if best is None or key < best[0]:
                                best = key, i, j, x, y, a, b, p, q
            if best is None:
                break
            _, i, j, x, y, a, b, p, q = best
            self.edits.append(
                dict(
                    ids=[starts[i].uav.uid, starts[j].uav.uid],
                    moved=len(areas[i]) - len(x),
                    before=[eta[i], eta[j]],
                    after=[a, b],
                    team_before=max(eta.values()),
                    team_after=best[0][0][0],
                )
            )
            self.stats["opening_moves"] += 1
            parts[region[i]], parts[region[j]] = x, y
            assigned[i], assigned[j] = p, q
            eta[i], eta[j] = a, b

        mean = math.fsum(c.wait for c in assigned.values()) / count
        raw = [c.plan.seconds for c in assigned.values()]
        if mean > max(self.budget, team.mean) + 1e-8:
            raise ValueError("边界修改超过重点等待预算")
        return Team(
            tuple((i, j, assigned[i]) for i, j, _ in team.assignments),
            mean,
            max(raw),
            sum(raw),
            max(0.0, mean - self.budget),
        ), parts
