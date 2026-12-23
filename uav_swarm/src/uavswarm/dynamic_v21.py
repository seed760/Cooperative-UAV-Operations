"""v2.1 把各机完成手头工作后飞回最近基地的时间纳入接力决策。"""
from math import hypot
from .dynamic_v20 import DynamicV20Scheduler, features


def home_profile(s, sim, eta, group):
    """从此刻起的预测秒数。已在返航的飞机也可能最后到家。"""
    plans = {}
    for offer in group:
        tx = offer.tx
        plans[offer.owner] = tx.keep_plan
        plans[tx.helper] = tx.help_plan
    arrivals = []
    for u in sim.uavs:
        if u.state not in ("SEARCH", "VERIFY", "BROADCAST", "RTL"):
            continue
        if u.uid in plans:
            plan = plans[u.uid]
            finish, pos = plan.seconds, plan.path[-1][:2]
        elif u.state == "RTL":
            finish, pos = 0., (u.x, u.y)
        else:
            forecast = s._forecast(u)
            finish, pos = eta.get(u.uid, forecast.delay), forecast.xy
        bx, by = sim.world.nearest_base(*pos)
        travel = hypot(pos[0]-bx, pos[1]-by)/u.cruise
        arrivals.append((finish+travel, finish, travel, u.uid))
    arrivals.sort(reverse=True)
    last, second = arrivals[:2]
    changed = [r for r in arrivals if r[3] in plans]
    latest_search = max(arrivals, key=lambda r:r[1])
    return dict(home=last[0], home_gap=last[0]-second[0], home_leg=last[2],
                home_total=sum(r[2] for r in arrivals), home_finish=last[1],
                home_tail=last[0]-latest_search[1], search_leg=latest_search[2],
                home_changed=float(last[3] in plans),
                changed_home=max((r[0] for r in changed),default=0.),
                changed_leg=sum(r[2] for r in changed))


class DynamicV21Scheduler(DynamicV20Scheduler):
    name = "dynamic_v21"

    def _load_model(self, options):
        from .home_model import load_model
        return load_model(options)

    def _features(self, sim, eta, base, group):
        row = features(self, sim, eta, base, group)
        original = home_profile(self, sim, eta, base)
        alternative = home_profile(self, sim, eta, group)
        for key, seconds in original.items():
            row["base_"+key] = seconds
            row["delta_"+key] = alternative[key]-seconds
        return row

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim), assignment_rule="return_aware_finish")
