"""v2.3 仅在起飞时排序安全候选。全程以相同的 240 秒目标执行和评估。"""

from dataclasses import dataclass
import math
import numpy as np

from .dynamic_v22 import DynamicV22Scheduler
from .global_plan import choose_team
from .opening_features import features


@dataclass
class Opening:
    team: object
    name: str
    parts: list
    proposal: int | None
    row: dict

    def plan(self):
        return self.team, self.name, self.parts

    def summary(self):
        return dict(
            name=self.name,
            proposal=self.proposal,
            mean=self.team.mean,
            finish=self.team.finish,
            excess=max(0.0, self.team.mean - 240),
            hot=sum(c.plan.mode == "hot" for _, _, c in self.team.assignments),
        )


def options(s, starts):
    """每种切法保留 240 秒解，另外尝试四档开局预算各自的全队最优解。"""
    ids = np.flatnonzero(s._cleanup_free_mask(s.sim))
    count = int(s.high_flat[ids].sum())
    by_budget = {b: [] for b in (240, 180, 120, 300, None)}
    for name, parts, edges in s._candidate_edges(starts, ids):
        s.stats["candidate_regions"] += len(parts)
        for b, items in by_budget.items():
            team = choose_team(len(starts), edges, count, b)
            s.stats["match_solves"] += 1
            if team:
                items.append(Opening(team, name, parts, b, {}))
    seen = set()
    menu = []
    for b, items in by_budget.items():
        ranked = sorted(items, key=lambda a: a.team.key)
        for a in ranked if b == 240 else ranked[:1]:
            key = (a.name, tuple((i, j, c.plan.path) for i, j, c in a.team.assignments))
            if key in seen:
                continue
            seen.add(key)
            a.row = features(s, starts, *a.plan())
            menu.append(a)
    return menu


def verify(s, starts, a):
    """模型不能改变负责格、派机匹配或电量约束。"""
    if len(starts) != len(a.parts) or len(a.team.assignments) != len(starts):
        raise ValueError("不完整的全队开局")
    if not np.array_equal(
        np.sort(np.concatenate(a.parts)), np.flatnonzero(s._cleanup_free_mask(s.sim))
    ):
        raise ValueError("责任区重复或缺失")
    aircraft = set()
    regions = set()
    for i, j, c in a.team.assignments:
        if (
            i in aircraft
            or j in regions
            or not (0 <= i < len(starts) and 0 <= j < len(a.parts))
        ):
            raise ValueError("非一对一分配")
        aircraft.add(i)
        regions.add(j)
        plan = c.plan
        if (
            not plan.path
            or not math.isfinite(plan.seconds)
            or set().union(*(p.targets for p in plan.path)) != set(a.parts[j].tolist())
            or not s._safe(starts[i], plan.seconds, plan.path[-1][:2])
        ):
            raise ValueError("候选路线覆盖或返航约束失效")


class DynamicV23Scheduler(DynamicV22Scheduler):
    name = "dynamic_v23"

    def __init__(self, cfg):
        super().__init__(cfg)
        self.learn = cfg.get(self.name, {}).get("learning", {})
        self.mode = self.learn.get("mode", "learned")
        if self.mode not in ("learned", "base", "collect"):
            raise ValueError("未知开局选择模式")
        self.index = 0
        self.scores = []
        self.reason = "base"
        self.menu = []

    def _menu(self, starts):
        return options(self, starts)

    def _model(self):
        from .opening_model import load_model

        return load_model(self.learn.get("model"))

    def _opening(self, starts):
        if (
            len(starts) != 9
            or self.budget != 240
            or self.opening != "auto"
            or self.plain_opening
            or not self.hot_routes
            or not self.boundaries
            or self.mode == "base"
        ):
            self.reason = "v22"
            return super()._opening(starts)
        self.menu = self._menu(starts)
        if not self.menu:
            self.reason = "no_global_plan"
            return None
        if self.mode == "learned":
            try:
                model = self._model()
                self.index, self.scores, self.reason = model.choose(
                    [a.row for a in self.menu]
                )
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
                RecursionError,
            ) as error:
                self.reason = "model_unavailable:" + type(error).__name__
        return self.accept(starts, self.menu[self.index])

    def accept(self, starts, a):
        verify(self, starts, a)
        self.opening_log.append(a.summary())
        return a.plan()

    def scenario_conditions(self, sim):
        return dict(
            super().scenario_conditions(sim),
            assignment_rule="learned_opening",
            decision=self.reason,
            option=self.index,
            choices=len(self.menu),
            proposal=self.menu[self.index].proposal if self.menu else None,
        )
