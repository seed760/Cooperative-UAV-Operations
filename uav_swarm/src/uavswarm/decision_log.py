"""v1.6 决策观察器。只记录已执行选择的后果，不给未执行方案伪造标签。"""
from dataclasses import asdict


def plan_info(plan):
    data = dict(mode=plan.mode, cost=plan.cost, seconds=plan.seconds,
                entry=plan.path[0][:2], exit=plan.path[-1][:2])
    if hasattr(plan, "features"):
        data["features"] = asdict(plan.features)
    return data


class DecisionLog:
    def __init__(self, enabled):
        self.enabled = enabled
        self.records = []
        self.open = {}
        self.matches = {}
        self.transfers = []

    def event(self, sim, u, kind, reason, options, choice, **extra):
        if not self.enabled:
            return
        row = dict(t=sim.t, uav=u.uid, kind=kind, reason=reason, choice=choice,
                   position=(u.x, u.y), battery=u.battery, smoke=sim.smoke_revision,
                   local_beta=sim.world.beta_at(u.x, u.y), coverage=sim.world.raw,
                   idle=sum(v.state == "SEARCH" and not sim.scheduler.tasks_by_uav[v.uid]
                            for v in sim.uavs),
                   paused=sum(v.state in ("VERIFY", "BROADCAST") for v in sim.uavs),
                   options=options, **extra)
        self.records.append(row)
        return row

    def attach(self, uid, seq, row):
        if row is not None:
            row["task"] = seq
            self.open.setdefault((uid, seq), []).append(row)

    def close(self, sim, uid, seq, reason, remaining):
        for row in self.open.pop((uid, seq), []):
            row["outcome"] = dict(status=reason, t=sim.t, elapsed_s=sim.t - row["t"],
                                  remaining=int(remaining))

    def export(self, sim):
        # 仿真时限可能早于任务结束。只给导出副本补上截尾标记。
        rows = []
        for row in self.records:
            r = row.copy()
            if "task" in r and "outcome" not in r:
                task = sim.scheduler.tasks.get(r["task"])
                r["outcome"] = dict(status="censored", t=sim.t, elapsed_s=sim.t-r["t"],
                                    remaining=task.remaining if task else None)
            rows.append(r)
        return dict(schema="decisions/1", seed=sim.seed, policy=sim.policy_name,
                    scenario=sim.scheduler.scenario_conditions(sim),
                    t_full=sim.scheduler.completion_time, end=sim.t, decisions=rows)

    def match(self, sim, trigger, idle, indices, areas, plans, actual, final_batch):
        if not self.enabled:
            return
        selected = dict(actual)
        self.matches.clear()
        for i, start in enumerate(idle):
            options = []
            chosen = None
            for j, k in enumerate(indices):
                if (i, j) not in plans:
                    continue
                ids, _ = areas[k]
                if selected.get(i) == j:
                    chosen = len(options)
                s = sim.scheduler
                options.append(dict(area=int(k), first_cell=int(ids[0]), cells=len(ids),
                                    mean_radius_m=float(s.radii[ids].mean()),
                                    sweep_est_s=float(s.sweep_field[ids].sum()),
                                    pause_est_s=float(s.pause_field[ids].sum()),
                                    **plan_info(plans[i, j])))
            row = self.event(sim, start.uav, "match", trigger, options, chosen,
                             final_batch=final_batch, ready=len(idle))
            if chosen is not None:
                row["cells"] = areas[indices[selected[i]]][0].tolist()
                self.matches[start.uav.uid] = row

    def transfer(self, task, helper, take, keep, baseline, after, floor):
        if self.enabled:
            self.transfers.append(dict(task=task.seq, owner=task.owner, helper=helper.uid,
                                       cells=len(take), moved=take.tolist(), partial=keep is not None,
                                       solo_s=baseline, after_s=after, floor_s=floor))
