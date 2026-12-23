"""v2.0 在 v1.9 的可行接力集合内，学习相对原决策的整局时间差。"""
from math import hypot
from time import perf_counter

import numpy as np

from .dynamic_v9 import DynamicV9Scheduler
from .finish import select_batch


def team_score(eta, group):
    updated = eta.copy()
    for offer in group:
        tx = offer.tx
        updated[offer.owner] = tx.keep_plan.seconds
        updated[tx.helper] = tx.help_plan.seconds
    return tuple(sorted(updated.values(), reverse=True))


def alternatives(eta, offers, base):
    """固定预算。基准、撤销本轮、最佳不同切法或单笔。"""
    def key(g):
        return team_score(eta, g), sum(len(o.tx.take) for o in g)

    if not base:
        return []
    result = [("hold", ())]
    singles = [(o,) for o in offers if len(base) > 1 or o is not base[0]]
    if singles:
        result.append(("single" if len(base) == 2 else "alternate", min(singles, key=key)))
    return result


def signature(group):
    return tuple((o.owner, o.tx.helper, o.tx.seq, tuple(sorted(o.tx.take))) for o in group)


def describe(s, sim, eta, group):
    times = team_score(eta, group)
    data = dict(count=len(group), slow=times[0], second=times[1], total=sum(times),
                gap=times[0]-times[1], moved=0, transit=0., split_gap=0.,
                paused=0, pause_cost=0., smoke=0., radius=0., helper_eta=0.,
                route_points=0, exit_gap=0., owner_gain=0., extra_work=0.)
    for o in group:
        tx = o.tx
        a, b = tx.keep_plan, tx.help_plan
        u = sim.uavs[tx.helper]
        ids = list(tx.take)
        xy = s.xy[ids]
        data["moved"] += len(ids)
        data["transit"] += hypot(b.path[0][0]-u.x, b.path[0][1]-u.y)/s.cruise
        data["split_gap"] += abs(a.seconds-b.seconds)
        data["paused"] += int(sim.uavs[o.owner].state != "SEARCH")
        data["pause_cost"] += float(s.pause_field[ids].sum())
        data["smoke"] += float(s.world.smoke.ravel()[ids].mean())
        data["radius"] += float(np.linalg.norm(xy-xy.mean(axis=0), axis=1).mean())
        data["helper_eta"] += b.seconds
        data["route_points"] += len(a.path)+len(b.path)
        data["exit_gap"] += hypot(a.path[-1][0]-b.path[-1][0], a.path[-1][1]-b.path[-1][1])
        data["owner_gain"] += eta[o.owner]-a.seconds
        data["extra_work"] += a.seconds+b.seconds-eta[o.owner]
    return data


def features(s, sim, eta, base, group):
    """只读决策时可见信息。无种子、地图编号、目标真值或未来观测。"""
    ref = describe(s, sim, eta, base)
    alt = describe(s, sim, eta, group)
    times = sorted(eta.values(), reverse=True)
    fields = dict(coverage=s.world.raw, fleet=len(sim.uavs), active=len(eta),
                  waiting=len(s.waiting), verify=float(s.verify_pause),
                  longest=times[0], lead=times[0]-times[1],
                  third=times[2] if len(times)>2 else 0.,
                  left=int((s.world.mask & ~s.world.covered).sum()))
    for k in ref:
        fields["base_"+k] = ref[k]
        fields["delta_"+k] = alt[k]-ref[k]
    return {k: float(v) for k,v in fields.items()}


class DynamicV20Scheduler(DynamicV9Scheduler):
    name = "dynamic_v20"

    def __init__(self, cfg):
        super().__init__(cfg)
        options = cfg.get(self.name, {}).get("learning", {})
        self.mode = options.get("mode", "learned")
        self.decisions = []
        self.force = None
        self.predict_seconds = 0.
        self.model = None
        if self.mode == "learned":
            self.model = self._load_model(options)
        elif self.mode not in ("collect", "baseline"):
            raise ValueError("未知学习模式")

    def _load_model(self, options):
        from .relay_model import load_model
        return load_model(options)

    def _features(self, sim, eta, base, group):
        return features(self, sim, eta, base, group)

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim), assignment_rule="learned_finish",
                    learning_mode=self.mode)

    def _dispatch_batch(self, sim, helpers, people):
        self._hold = False
        super()._dispatch_batch(sim, helpers, people)
        if self._hold:
            # 只有明确选择保留原分工时才跳过旧的二次补位逻辑。
            for u in helpers:
                self.waiting.pop(u.uid, None)
                u._switch_rtl(sim, reason="no_work")

    def _choose_batch(self, sim, eta, offers):
        base, single, team = select_batch(eta, offers)
        if not base or (self.mode == "baseline" and self.force is None):
            return base, single, team
        start = perf_counter()
        choices = {}
        for label, group in alternatives(eta, offers, base):
            try:
                self._validate_batch(sim, group)
            except ValueError:
                continue
            choices[label] = group
        rows = {k: self._features(sim, eta, base, g) for k,g in choices.items()}
        identity = {}
        if self.mode == "collect" or self.force is not None:
            identity = {k: (signature(base), signature(g)) for k,g in choices.items()}
        choice, scores = "base", {}
        if self.force is not None and self.force[0] == sim.t:
            choice = self.force[1]
            diff = {k: (v, self.force[2][k]) for k,v in rows[choice].items()
                    if v != self.force[2][k]}
            if (identity[choice] != self.force[3]
                    or any(abs(a-b) > 1.e-9 for a,b in diff.values())):
                raise ValueError("分支状态或候选与存档不同")
            self.force = None
        elif self.model is not None:
            choice, scores = self.model.choose(rows)
        record = dict(t=int(sim.t), choice=choice, scores=scores)
        if self.mode == "collect":
            record.update(rows=rows, identity=identity)
        self.decisions.append(record)
        self.predict_seconds += perf_counter()-start
        if choice == "base":
            return base, single, team
        self._hold = choice == "hold"
        group = choices[choice]
        return group, single, team_score(eta, group)
