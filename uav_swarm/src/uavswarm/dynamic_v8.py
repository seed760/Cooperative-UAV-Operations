"""v1.8 联合改派。保留 v1.6 的匹配、故障释放与空闲接力。"""
import math
from time import perf_counter

import numpy as np

from .dynamic_v3 import Start
from .dynamic_v6 import DynamicV6Scheduler
from .fill import Region, insertion, decomposed, fly
from .joint import partitions, team_key
from .survey import length, Observation


class DynamicV8Scheduler(DynamicV6Scheduler):
    name = "dynamic_v8"

    def __init__(self,cfg):
        super().__init__(cfg)
        c = cfg.get(self.name,{}).get("joint",{})
        self.routes = bool(c.get("routes",True))
        self.joint = bool(c.get("repartition",True))
        self.period = float(c.get("period_s",90))
        self.lock = float(c.get("cooldown_s",100))
        self.margin = float(c.get("gain_s",16))
        self.gap = float(c.get("max_gap_m",160))
        self.pairs = int(c.get("max_pairs",2))
        self.cap = int(c.get("max_cells",180))
        self.route_gain = float(c.get("route_gain_s",4))
        self.confidence = float(c.get("confidence_s",15))
        if min(self.period,self.pairs,self.cap) <= 0 or min(
                self.lock,self.margin,self.gap,self.route_gain,self.confidence)<0:
            raise ValueError("联合规划参数无效")
        self.record_events = bool(c.get("record_events",False))
        self.joint_log = []
        self.last_joint = {}
        self.due = 0.
        self.trigger = None
        self.cpu_s = 0.
        self.stats.update(joint_checks=0, proposals=0, shifts=0, swaps=0, recuts=0,
                          moved=0, pause_moves=0, smoke_moves=0, route_checks=0,
                          route_changes=0, uncertain_exits=0, split_checks=0)

    def scenario_conditions(self,sim):
        return dict(super().scenario_conditions(sim),assignment_rule="joint_neighborhood",
                    routes=self.routes,repartition=self.joint,period_s=self.period,
                    gain_s=self.margin,cooldown_s=self.lock,max_gap_m=self.gap,
                    max_pairs=self.pairs,max_cells=self.cap,route_gain_s=self.route_gain,
                    confidence_s=self.confidence)

    def _activate(self,u,seq,plan):
        super()._activate(u,seq,plan)
        if self.routes and u.state == "SEARCH":
            t = perf_counter()
            self._refine(u,self.tasks[seq])
            self.cpu_s += perf_counter()-t

    def _refine(self,u,task):
        # 只试飞已匹配的路线。短程、大幅凹陷时才付出分解代价。
        if not 3 <= task.remaining <= self.cap:
            return
        ids = np.array(sorted(task.cells))
        pos = (u.x,u.y)
        z = Region(self.sim.cfg,ids,self.world.smoke,pos,u.heading,u.v,pos)
        candidates = [(tuple(u.waypoints),"keep")]
        candidates.extend((p,"insert") for p in insertion(z))
        if len(ids)>36 and np.prod(np.ptp(z.rc,axis=0)+1) >= 1.65*len(ids):
            self.stats["split_checks"] += 1
            candidates.extend((p,"split") for p in decomposed(z))
        self.stats["route_checks"] += 1
        start = Start(u,pos)
        pause = float(self.pause_field[ids].sum()) + self._delay(u)
        best = None
        seen = set()
        for path,kind in candidates:
            if path in seen:
                continue
            seen.add(path)
            # 将试飞补扫也编成独立格心航点。执行中由真实观测决定何时跳过。
            extra = []
            f = fly(z,path,kind,cleanup_points=extra)
            if kind == "keep":
                threshold = f.seconds - self.route_gain
                continue
            route = path+tuple(extra)
            seconds = max(f.seconds,length([pos,*route])/self.cruise)+pause
            if f.seconds >= threshold or not self._safe(start,seconds,route[-1][:2]):
                continue
            key = (f.seconds,f.turns,f.meters)
            if best is None or key < best[0]:
                best = key,route
        if best:
            u.waypoints = list(best[1])
            self.stats["route_changes"] += 1

    def _destination(self,sim,u,finish):
        future = super()._destination(sim,u,finish)
        if not self.routes or future is None:
            return future
        center = self.xy[future].mean(axis=0)
        mine = finish.delay+math.dist(finish.xy,center)/self.cruise
        for v in sim.uavs:
            if v is u or v.state not in ("SEARCH","VERIFY","BROADCAST"):
                continue
            peer = self._forecast(v)
            if peer.delay+math.dist(peer.xy,center)/self.cruise < mine+self.confidence:
                self.stats["uncertain_exits"] += 1
                return None
        return future

    def on_candidate_found(self,uav,cand,sim):
        paused = super().on_candidate_found(uav,cand,sim)
        if paused:
            self.trigger = "pause"
        return paused

    def on_failure(self,uav,sim):
        super().on_failure(uav,sim)
        self.trigger = "failure"

    def on_step(self,sim,smoke_changed=False):
        super().on_step(sim,smoke_changed)
        if not self.joint or sim.mission_complete:
            return
        reason = "smoke" if smoke_changed else self.trigger
        if not reason and sim.t < self.due:
            return
        self.trigger = None
        if sim.t >= self.due:
            self.due = sim.t+self.period
        t = perf_counter()
        self._rebalance(sim,reason or "period")
        self.cpu_s += perf_counter()-t

    def _fast_plan(self,u,ids,keep=False):
        start = Start(u,(u.x,u.y),self._delay(u))
        pause = float(self.pause_field[ids].sum())
        paths = list(self._routes(start,self._paths(ids)))
        if keep and u.waypoints:
            cells = set(ids.tolist())
            old = tuple(Observation(w.x,w.y,tuple(k for k in w.targets if k in cells))
                        for w in u.waypoints if not cells.isdisjoint(w.targets))
            if old and set().union(*(w.targets for w in old)) == cells:
                paths.append((old,length(old)))
        # 共同基准与每个新分区使用同一批候选规则。
        plans = [self._evaluate(start,p,d,[p[-1][:2]],0.,pause,"joint") for p,d in paths]
        return min((p for p in plans if p),key=lambda p:(p.seconds,p.cost),default=None)

    def _rebalance(self,sim,reason):
        actors = [u for u in sim.uavs if u.state in ("SEARCH","VERIFY","BROADCAST")]
        owners = [u for u in actors if self.active_task[u.uid] in self.tasks]
        eta = {u.uid:self._forecast(u).delay for u in owners}
        nearby = []
        for u in owners:
            task = self.tasks[self.active_task[u.uid]]
            if (task.owner!=u.uid or task.remaining<self.min_part or
                    sim.t-max(task.last_switch_t,self.last_joint.get(u.uid,-1e9))<self.lock):
                continue
            ids = np.array(sorted(task.cells))
            xy = self.xy[ids]
            nearby.append((u,task,ids,xy.min(axis=0),xy.max(axis=0)))
        options = []
        for i,a in enumerate(nearby):
            for b in nearby[i+1:]:
                u,v = a[0],b[0]
                if u.state != "SEARCH" and v.state != "SEARCH":
                    continue
                gap = np.linalg.norm(np.maximum(0.,np.maximum(a[3]-b[4],b[3]-a[4])))
                if gap > self.gap:
                    continue
                imbalance = abs(eta[u.uid]-eta[v.uid])
                score = imbalance-gap/self.cruise+max(eta[u.uid],eta[v.uid])*.3
                if u.state!="SEARCH" or v.state!="SEARCH":
                    score += 60
                options.append((-score,u.uid,v.uid,a,b))
        if not options:
            return
        pending = float(self.work[self._cleanup_free_mask(sim)].sum())
        pending += sum(float(self.work[list(t.cells)].sum()) for t in self.tasks.values()
                       if t.owner is None and t.cells)
        best = None
        for _,i,j,a,b in sorted(options)[:self.pairs]:
            self.stats["joint_checks"] += 1
            u,v = a[0],b[0]
            other = [e for uid,e in eta.items() if uid not in (i,j)]
            old = (self._fast_plan(u,a[2],True),self._fast_plan(v,b[2],True))
            if None in old:
                continue
            before = [p.seconds for p in old]
            current = [eta[i]+float(self.pause_field[a[2]].sum()),
                       eta[j]+float(self.pause_field[b[2]].sum())]
            base = [min(x,y) for x,y in zip(before,current)]
            original = team_key(other,base,pending,len(actors))
            for kind,x,y in partitions(a[2],b[2],self.xy,self.work,
                                      [(u.x,u.y),(v.x,v.y)],
                                      [self._delay(u),self._delay(v)],self.min_part):
                self.stats["proposals"] += 1
                p,q = self._fast_plan(u,x),self._fast_plan(v,y)
                if p is None or q is None:
                    continue
                after = [p.seconds,q.seconds]
                new = team_key(other,after,pending,len(actors))
                if max(after)+self.margin >= max(base) or new >= original:
                    continue
                if sum(after)>sum(base)+.25*(max(base)-max(after)):
                    continue
                # 重点格变更归属时，不能交给预计明显更晚结束的一方。
                give = a[1].cells-set(x.tolist())
                take = b[1].cells-set(y.tolist())
                if ((give and self.high_flat[list(give)].any() and after[1]>base[0]+self.gain)
                        or (take and self.high_flat[list(take)].any() and after[0]>base[1]+self.gain)):
                    continue
                # 不同机对的共同外部预测不随单个候选重算。
                key = new,p.cost+q.cost,len(give)+len(take),i,j
                if best is None or key<best[0]:
                    best = key,(a,b,kind,x,y,p,q,base,after,reason)
        if best:
            self._commit_pair(sim,*best[1])

    def _commit_pair(self,sim,a,b,kind,x,y,p,q,base,after,reason):
        changes = [(a,x,p),(b,y,q)]
        left,right = set(x.tolist()),set(y.tolist())
        if not left or not right or left & right or left|right != a[1].cells|b[1].cells:
            raise ValueError("联合改派前后格集不守恒")
        for (u,task,old,*_),ids,plan in changes:
            if (task.owner != u.uid or self.active_task[u.uid]!=task.seq
                    or self.tasks.get(task.seq) is not task or task.cells!=set(old.tolist())
                    or not np.all(self.cell_task_arr[old]==task.seq)
                    or not np.all(self.cell_claimed[old]) or self.world.covered.ravel()[old].any()
                    or set().union(*(wp.targets for wp in plan.path))!=set(ids.tolist())
                    or not self._safe(Start(u,(u.x,u.y)),plan.seconds,plan.path[-1][:2])):
                raise ValueError("改派提交前状态或安全条件变化")
        moved = len(a[1].cells-left)+len(b[1].cells-right)
        paused = any(c[0][0].state!="SEARCH" for c in changes)
        event = dict(t=sim.t,ids=[a[0].uid,b[0].uid],kind=kind,trigger=reason,
                     paused=paused,moved=moved,before=base,after=after)
        if self.record_events:
            event.update(old=[a[2].tolist(),b[2].tolist()],new=[x.tolist(),y.tolist()],
                         pos=[[s[0].x,s[0].y] for s,_,_ in changes],
                         states=[s[0].state for s,_,_ in changes],
                         paths=[[w[:2] for w in plan.path] for _,_,plan in changes])
        for (u,task,*_),ids,plan in changes:
            self._close(task,"joint")
            self.predictions.pop(u.uid,None)
            task.cells = set(ids.tolist())
            task.last_switch_t = self.last_joint[u.uid] = sim.t
            task.switches += 1
            self.cell_task_arr[ids] = task.seq
            u.waypoints = list(plan.path)
            if self.late and self.next_area and len(ids)>self.sparse:
                self.pending_reviews[u.uid] = task.seq,len(ids)
        self.intentions.clear()
        self.joint_log.append(event)
        self.stats[kind+"s"] += 1
        self.stats["moved"] += moved
        self.stats["pause_moves"] += int(paused)
        self.stats["smoke_moves"] += int(reason=="smoke")
        for (u,task,old,*_),_,_ in changes:
            n = len(task.cells-set(old.tolist()))
            if n:
                other = b[0] if u is a[0] else a[0]
                sim.emit("handoff",task_id=task.tid,from_uav_id=other.uid,
                         to_uav_id=u.uid,message=f"joint:{kind} cells={n}")
                self.stats["handoffs"] += 1
                self.stats["switches"] += 1
