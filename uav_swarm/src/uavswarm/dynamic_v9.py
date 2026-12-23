"""v1.9 在空闲机返航前联合求解两笔接力，按覆盖进度复核残区路线。"""
from time import perf_counter

import numpy as np

from .dynamic_v3 import Start
from .dynamic_v5 import Transfer
from .dynamic_v8 import DynamicV8Scheduler
from .fill import Region, METHODS, fly
from .finish import Offer, select_batch
from .survey import length


class DynamicV9Scheduler(DynamicV8Scheduler):
    name = "dynamic_v9"

    def __init__(self, cfg):
        super().__init__(cfg)
        c = cfg.get(self.name, {}).get("finish", {})
        self.batch = bool(c.get("batch", True))
        self.lab = bool(c.get("lab", True))
        self.batch_at = float(c.get("batch_at", .85))
        self.lab_at = float(c.get("lab_at", .95))
        self.final_at = float(c.get("final_at", .98))
        self.wait_s = float(c.get("wait_s", 20))
        self.owners = int(c.get("owners", 4))
        self.lab_cells = int(c.get("lab_cells", 180))
        self.reserve_gain = float(c.get("reserve_gain_s", 12))
        if not (0 < self.batch_at <= self.lab_at < self.final_at < 1
                and 0 <= self.wait_s <= 60 and self.owners >= 1
                and self.lab_cells >= 3 and self.reserve_gain >= 0):
            raise ValueError("收尾配置无效")
        self.waiting = {}
        self.finished_reviews = set()
        self.finish_log = []
        self.finish_seconds = 0.
        self.stats.update(batch_rounds=0, batch_moves=0, double_rounds=0,
                          extra_gain=0., waits=0, lab_trials=0, lab_changes=0)

    def scenario_conditions(self, sim):
        return dict(super().scenario_conditions(sim), assignment_rule="batch_finish",
                    batch=self.batch, lab=self.lab, batch_at=self.batch_at,
                    lab_at=self.lab_at, final_at=self.final_at, wait_s=self.wait_s,
                    owner_limit=self.owners, lab_cells=self.lab_cells,
                    reserve_gain_s=self.reserve_gain)

    def _try_help(self, helper, sim):
        if (not self.batch or not self.share_work or self.world.raw < self.batch_at
                or sim.mission_complete or self._headroom_wh(helper) <= 0):
            return super()._try_help(helper, sim)
        # 留到步末一起决策。等待的飞机仍逐步结算功耗和安全返航。
        self.waiting.setdefault(helper.uid, sim.t)
        return True

    def _people(self, sim):
        return {u.uid: u for u in sim.uavs
                if u.state in ("SEARCH", "VERIFY", "BROADCAST")
                and self.active_task[u.uid] in self.tasks}

    def _options(self, sim, eta, helpers):
        offers = []
        for uid in sorted(eta, key=lambda k: (-eta[k], k))[:self.owners]:
            u = sim.uavs[uid]
            task = self.tasks.get(self.active_task[uid])
            if (not task or task.remaining < 2*self.min_part
                    or sim.t-task.last_switch_t < self.cooldown):
                continue
            ids = np.array(sorted(task.cells))
            solo = self._fast_plan(u, ids, True)
            if solo is None:
                continue
            # 用原区域独立重排的估价作参照，避免给拆分虚记收益。
            baseline = min(eta[uid], solo.seconds)
            owner = Start(u, (u.x, u.y), self._delay(u))
            for h in helpers:
                helper = Start(h, (h.x, h.y))
                dist = np.linalg.norm(self.xy[ids]-helper.xy, axis=1)
                if dist.min()/self.cruise+self.reserve_gain >= baseline:
                    continue
                parts = list(self._pieces(ids, owner, helper))
                if self.world.raw >= self.lab_at:
                    # 收尾的碎片可能不再沿着原扫线分布。按两机相对距离重新聚合。
                    rel = dist-np.linalg.norm(self.xy[ids]-owner.xy, axis=1)
                    order = np.argsort(rel, kind="stable")
                    weights = self.work[ids[order]]
                    k = int(np.argmin(abs(weights.cumsum()-weights.sum()/2)))+1
                    k = min(len(ids)-self.min_part, max(k, self.min_part))
                    parts.append((np.sort(ids[order[k:]]), np.sort(ids[order[:k]])))
                seen = set()
                for keep, take in parts:
                    key = tuple(take.tolist())
                    if key in seen:
                        continue
                    seen.add(key)
                    a = self._fast_plan(u, keep)
                    b = self._fast_plan(h, take)
                    if a is None or b is None:
                        continue
                    after = max(a.seconds, b.seconds)
                    if after+self.reserve_gain >= baseline:
                        continue
                    if a.seconds+b.seconds > baseline+1.15*(baseline-after):
                        continue
                    tx = Transfer(task.seq, h.uid, key, a, b, baseline, after,
                                  u.state != "SEARCH")
                    offers.append(Offer(uid, tx))
        return offers

    def _validate_batch(self, sim, group):
        used = set()
        if len(group) > 2:
            raise ValueError("每轮至多两笔接力")
        for item in group:
            tx = item.tx
            owner, helper = sim.uavs[item.owner], sim.uavs[tx.helper]
            task = self.tasks.get(tx.seq)
            take = set(tx.take)
            if (used & item.participants or len(item.participants) != 2
                    or not task or task.owner != item.owner
                    or self.active_task[item.owner] != tx.seq
                    or owner.state not in ("SEARCH", "VERIFY", "BROADCAST")
                    or helper.state != "SEARCH" or self.tasks_by_uav[tx.helper]
                    or not take or not take < task.cells or len(take) != len(tx.take)):
                raise ValueError("候选接力发生冲突或已过期")
            used.update(item.participants)
            ids = list(task.cells)
            if (not np.all(self.cell_task_arr[ids] == tx.seq)
                    or not np.all(self.cell_claimed[ids])
                    or self.world.covered.ravel()[ids].any()):
                raise ValueError("接力格集失效")
            for u, plan, cells in ((owner, tx.keep_plan, task.cells-take),
                                   (helper, tx.help_plan, take)):
                if (not plan or not plan.path
                        or set().union(*(w.targets for w in plan.path)) != set(cells)
                        or not self._safe(Start(u, (u.x,u.y)), plan.seconds, plan.path[-1][:2])):
                    raise ValueError("接力路线或返航余量失效")

    def _choose_batch(self, sim, eta, offers):
        return select_batch(eta, offers)

    def _dispatch_batch(self, sim, helpers, people):
        eta = {uid: self._forecast(u).delay + float(self.pause_field[
            list(self.tasks[self.active_task[uid]].cells)].sum()) for uid,u in people.items()}
        offers = self._options(sim, eta, helpers)
        eta.update({u.uid: 0. for u in helpers})
        group, single, team = self._choose_batch(sim, eta, offers)
        self._validate_batch(sim, group)
        self.stats["batch_rounds"] += 1
        if group:
            self.stats["batch_moves"] += len(group)
            self.stats["double_rounds"] += int(len(group) == 2)
            self.stats["extra_gain"] += single[0]-team[0]
            self.finish_log.append(dict(t=sim.t, kind="batch", before=max(eta.values()),
                                        single=single[0], after=team[0],
                                        moves=[[o.owner, o.tx.helper, len(o.tx.take)] for o in group]))
        for item in group:
            self._last_transfer = None
            self.predictions.pop(item.owner, None)
            self._commit_transfer(sim, item.tx)
            self.waiting.pop(item.tx.helper, None)

    def _pool(self, sim):
        self.sync_tasks(sim)
        helpers = []
        for uid in list(self.waiting):
            u = sim.uavs[uid]
            if u.state != "SEARCH" or self.tasks_by_uav[uid]:
                self.waiting.pop(uid)
            elif self._headroom_wh(u) <= 0:
                self.waiting.pop(uid)
                u._switch_rtl(sim, reason="return_safety_margin")
            else:
                helpers.append(u)
        if not helpers:
            return
        people = self._people(sim)
        delays = sorted((self._forecast(u).delay for u in people.values()), reverse=True)
        # 两个瓶颈接近，且另一架机即将空闲时才短等。等待预算按最早到达者计算。
        left = self.wait_s-(sim.t-min(self.waiting.values()))
        if (len(helpers)==1 and len(delays)>=3 and left>0
                and delays[1] > 2*self.wait_s and delays[0]-delays[1] < 2*self.min_gain
                and delays[-1] <= left+sim.dt):
            self.stats["waits"] += 1
            return
        self._dispatch_batch(sim, helpers, people)
        for u in helpers:
            if self.waiting.pop(u.uid, None) is not None:
                if not super()._try_help(u, sim):
                    u._switch_rtl(sim, reason="no_work")

    def _lab_review(self, sim, stage):
        self.sync_tasks(sim)
        for uid, u in self._people(sim).items():
            task = self.tasks[self.active_task[uid]]
            if (u.state != "SEARCH" or not u.waypoints
                    or not 3 <= task.remaining <= self.lab_cells):
                continue
            self.stats["lab_trials"] += 1
            ids = np.array(sorted(task.cells))
            pos = (u.x,u.y)
            # v1.7 的基准生成器按 dynamic_v6 键读取稀疏阈值。
            lab_cfg = dict(sim.cfg, dynamic_v6=sim.cfg[self.name])
            z = Region(lab_cfg, ids, self.world.smoke, pos, u.heading, u.v, pos)
            old = fly(z, tuple(u.waypoints), "keep")
            best = None
            seen = set()
            # 在 95% 快速试插入，98% 全部五种填补方案参赛。
            methods = METHODS if stage == self.final_at else {"insert": METHODS["insert"]}
            for method, generate in methods.items():
                for path in generate(z):
                    if not path or path in seen:
                        continue
                    seen.add(path)
                    extra = []
                    f = fly(z, path, method, cleanup_points=extra)
                    if f.seconds+self.route_gain >= old.seconds:
                        continue
                    route = path+tuple(extra)
                    duty = max(f.seconds, length([pos,*route])/self.cruise)
                    duty += self._delay(u)+float(self.pause_field[ids].sum())
                    if not self._safe(Start(u,pos), duty, route[-1][:2]):
                        continue
                    key = f.seconds, f.turns, f.meters
                    if best is None or key < best[0]:
                        best = key, route, method
            if best:
                key, route, method = best
                u.waypoints = list(route)
                self.pending_reviews.pop(uid, None)
                self.predictions.pop(uid, None)
                self.stats["lab_changes"] += 1
                self.finish_log.append(dict(t=sim.t, kind="lab", stage=stage, uid=uid,
                                            method=method, cells=len(ids),
                                            before=old.seconds, after=key[0]))

    def on_step(self, sim, smoke_changed=False):
        super().on_step(sim, smoke_changed)
        if not self.waiting and (not self.lab or len(self.finished_reviews) == 2):
            return
        if sim.mission_complete or self.world.raw >= self.raw_coverage_target:
            self.waiting.clear()
            return
        now = perf_counter()
        if self.waiting:
            self._pool(sim)
        if self.lab:
            for stage in (self.lab_at, self.final_at):
                if stage not in self.finished_reviews and self.world.raw >= stage:
                    self.finished_reviews.add(stage)
                    # 合并邻近两块残区，再按相对位置、工作量重新切分。沿用冷却和收益约束。
                    if self.joint:
                        self.sync_tasks(sim)
                        self._rebalance(sim, "tail")
                    self._lab_review(sim, stage)
        self.finish_seconds += perf_counter()-now
