# -*- coding: utf-8 -*-
"""仿真主循环（A2）：区域划分、动态补位、核实、坠机、自主停止。"""

import numpy as np

from .blocks import BlockGrid
from .policy import make_policy
from .terrain import Terrain
from .uav import UAV
from .world import World


class Simulation:
    def __init__(self, cfg, seed, policy_name="region", shape_index=None,
                 recorder=None):
        self.cfg = cfg
        self.seed = int(seed)
        self.policy_name = policy_name
        self.rng = np.random.default_rng(seed)
        self.recorder = recorder
        self.smoke_revision = 0

        self.terrain = Terrain(cfg, self.rng, shape_index=shape_index).generate()
        self.world = World(self.terrain, cfg)
        self.blocks = BlockGrid(self.world,
                                step=float(cfg["policy"]["block_m"]),
                                lane_step=int(cfg["policy"]["lane_step"]))
        self.policy = make_policy(policy_name, cfg)
        self.scheduler = self.policy if getattr(self.policy, "is_scheduler", False) else None
        self.smoke_schedule = self.scheduler.smoke_schedule if self.scheduler else []
        self.smoke_idx = 0

        self.t = 0.0
        self.dt = float(cfg["sim"]["dt"])
        self.max_t = float(cfg["sim"]["max_time_s"])
        self.record_every = float(cfg["sim"]["record_every_s"])
        self.crash_time = float(cfg["sim"]["crash_time_s"])
        self.n_hat = float(cfg["policy"]["n_hat"])
        self.stop_eps = float(cfg["policy"]["stop_eps"])
        self.mission_complete = False
        self.crash_done = False
        self.events = ([] if (self.scheduler is not None
                              or recorder is not None) else None)

        n = int(cfg["scenario"]["n_uav"])
        self.uavs = []
        for i in range(n):
            bx, by = self.terrain.bases[i % len(self.terrain.bases)]
            ang = self.rng.uniform(0, 2 * np.pi)
            rad = self.rng.uniform(25, 70)
            x = bx + rad * np.cos(ang)
            y = by + rad * np.sin(ang)
            if not self.terrain._in_mask(x, y):
                x, y = bx, by
            uav = UAV(i, (x, y), cfg, self.policy, verify=(policy_name != "scanonly"))
            self.uavs.append(uav)

        # 初始分区
        if policy_name == "raster":
            for u in self.uavs:
                ids = self.policy.claim_band(u, self)
                u.set_region(ids, self.blocks)
        elif self.scheduler is not None:
            self.scheduler.setup(self)
        else:
            if policy_name == "region":
                self.blocks.initial_partition(self.uavs, prior_aware=True)
            elif policy_name == "random":
                self.blocks.random_partition(self.uavs)
            else:
                self.blocks.initial_partition(self.uavs, prior_aware=False)
            for u in self.uavs:
                u.set_region(self.blocks.region_of(u.uid), self.blocks)

        self.history = []
        self._record()
        if self.recorder is not None:
            self.recorder.start(self)

    # ------------------------------------------------------------------ 事件

    def emit(self, etype, **fields):
        ev = {"t_s": round(float(self.t), 3), "type": etype}
        for key in ("uav_id", "task_id", "from_uav_id", "to_uav_id"):
            if fields.get(key) is not None:
                ev[key] = fields[key]
        msg = fields.get("message", "")
        ev["message"] = "" if msg is None else str(msg)
        if self.events is not None:
            self.events.append(ev)
        if self.recorder is not None:
            self.recorder.on_event(ev)
        return ev

    # ------------------------------------------------------------------ 统计

    def remaining_prior(self):
        return float(self.blocks.prior[~self.blocks.done].sum())

    def n_alive(self):
        return sum(1 for u in self.uavs if u.alive)

    # ------------------------------------------------------------------ 区域

    def assign_region(self, uav):
        if self.scheduler is not None:
            return self.scheduler.assign_region(uav, self)
        if uav.waypoints:
            return True
        # 上一片区域如果还有没扫完的块（比如隔行没飞到），放回池子
        if uav.region:
            self.blocks.release(uav.uid)
            uav.clear_region()
        if self.policy_name == "raster":
            return False

        seed = self.policy.seed(uav, self)
        if seed is None:
            return self.steal(uav)

        max_load = self.remaining_prior() / max(1, self.n_alive()) * 1.8
        ids = self.blocks.grow_region(seed, max_load, uav.uid)
        if not ids:
            return self.steal(uav)
        uav.set_region(ids, self.blocks)
        return True

    def steal(self, uav):
        """没有空地了：从剩余任务最多的队友那里分一半过来。"""
        others = [u for u in self.uavs if u.alive and u.uid != uav.uid]
        if not others:
            return False
        loads = []
        for u in others:
            ids = self.blocks.region_of(u.uid)
            if len(ids) == 0:
                continue
            cx = float(self.blocks.xy[ids, 0].mean())
            cy = float(self.blocks.xy[ids, 1].mean())
            if np.hypot(cx - uav.x, cy - uav.y) > 1000.0:
                continue
            loads.append((float(self.blocks.prior[ids].sum()), u))
        if not loads:
            return False
        load, victim = max(loads, key=lambda x: x[0])
        if load < max(self.remaining_prior() * 0.02, 1e-5):
            return False

        ids = self.blocks.region_of(victim.uid)
        if len(ids) < 2:
            return False
        d = np.hypot(self.blocks.xy[ids, 0] - uav.x, self.blocks.xy[ids, 1] - uav.y)
        take = ids[np.argsort(d)[:max(1, len(ids) // 2)]]

        self.blocks.owner[take] = uav.uid
        victim.set_region(self.blocks.region_of(victim.uid), self.blocks)
        uav.set_region(take, self.blocks)
        return True

    def release_region(self, uav, force=False, reason=None):
        if self.scheduler is not None:
            self.scheduler.release_uav(
                uav, self, reason=reason or ("verify_pause" if not force else "release"))
            uav.clear_region()
            return
        if force or getattr(self.policy, "release_on_verify", True):
            self.blocks.release(uav.uid)
        uav.clear_region()

    # ------------------------------------------------------------------ 回调

    def on_covered(self, flat):
        if len(flat) == 0:
            return
        rows, cols = np.divmod(flat, self.world.n)
        ids = self.blocks.cell_to_block[rows, cols]
        ids = np.unique(ids[ids >= 0])
        if self.scheduler is not None:
            new_ids = ids[~self.blocks.done[ids]]
            self.blocks.done[ids] = True
            if len(new_ids):
                self.scheduler.on_blocks_done(new_ids, self)
            self.scheduler.on_cells_covered(flat, self)
        else:
            self.blocks.done[ids] = True
        if self.recorder is not None:
            self.recorder.on_covered(flat)

    # ------------------------------------------------------------------ 动态挂钩

    def on_block_done(self, b):
        if self.scheduler is not None:
            self.scheduler.on_blocks_done([int(b)], self)

    def on_candidate_found(self, uav, cand):
        if self.scheduler is not None:
            return self.scheduler.on_candidate_found(uav, cand, self)
        self.release_region(uav, force=False)
        return True

    def on_verify_started(self, uav, cand):
        if self.scheduler is not None:
            self.scheduler.on_verify_started(uav, cand, self)

    def on_verify_resolved(self, uav, cand, real):
        if self.scheduler is not None:
            self.scheduler.on_verify_resolved(uav, cand, real, self)

    def on_broadcast_done(self, uav):
        if self.scheduler is not None:
            self.scheduler.on_broadcast_done(uav, self)

    def on_return_start(self, uav, reason):
        if self.scheduler is not None:
            self.scheduler.on_return_start(uav, reason, self)

    def on_landed(self, uav, reason):
        if self.scheduler is not None:
            self.scheduler.on_landed(uav, reason, self)

    def on_mission_complete(self):
        if self.scheduler is not None:
            self.scheduler.on_mission_complete(self)

    def should_return_safety(self, uav):
        if self.scheduler is not None:
            return self.scheduler.needs_safety_return(uav)
        return False

    # ------------------------------------------------------------------ 事件

    def _maybe_crash(self):
        alive = [u for u in self.uavs if u.state not in ("LANDED", "CRASHED")]
        if not alive:
            return
        u = alive[int(self.rng.integers(0, len(alive)))]
        if self.scheduler is not None:
            u.clear_region()
            u.state = "CRASHED"
            u.crash_time = self.t
            self.scheduler.on_failure(u, self)
        else:
            self.blocks.release(u.uid)
            u.clear_region()
            u.state = "CRASHED"
            u.crash_time = self.t

    def _check_stop(self):
        """预计剩余人数 < 阈值就收工。N_hat 越大，越接近满覆盖。"""
        if self.mission_complete:
            return
        if self.scheduler is not None:
            if self.scheduler.is_completion_reached(self):
                self.scheduler.completion_time = float(self.t)
                self.mission_complete = True
                self.on_mission_complete()
            return
        e_rem = self.n_hat * (1.0 - self.world.cw)
        if e_rem < self.stop_eps:
            self.mission_complete = True
            self.on_mission_complete()

    # ------------------------------------------------------------------ 记录

    def _record(self):
        self.history.append({
            "t": self.t,
            "cw": self.world.cw,
            "raw": self.world.raw,
            "cw_high": self.world.cw_high,
            "confirmed": len(self.world.confirmed),
            "revealed": len(self.world.revealed),
            "verified": sum(u.n_verified for u in self.uavs),
            "fake_checks": self.world.fake_checks,
            "uav_xy": [(u.x, u.y) for u in self.uavs],
            "uav_state": [u.state for u in self.uavs],
            "battery": [u.battery for u in self.uavs],
            "covered": self.world.covered.copy(),
        })

    # ------------------------------------------------------------------ 主循环

    def step(self):
        for u in self.uavs:
            u.update(self.dt, self.world, self)
        self.t += self.dt

        if self.scheduler is not None:
            changed = False
            while self.smoke_idx < len(self.smoke_schedule):
                spec = self.smoke_schedule[self.smoke_idx]
                if self.t < float(spec.get("t_s", 0.0)):
                    break
                region, cx, cy, radius, factor = self.world.apply_smoke_change(spec)
                self.smoke_revision += 1
                self.smoke_idx += 1
                changed = True
                message = (f"t={float(spec.get('t_s', self.t)):g}s "
                           f"center=({cx:.0f},{cy:.0f})m radius={radius:.0f}m "
                           f"factor={factor:.2f} cells={int(region.sum())}; ")
                self.scheduler.on_smoke_change(self, region, message)
            self.scheduler.on_step(self, smoke_changed=changed)

        if not self.crash_done and self.t >= self.crash_time:
            self._maybe_crash()
            self.crash_done = True

        self._check_stop()
        if self.recorder is not None:
            self.recorder.maybe_snapshot(self)

    def run(self):
        nxt = self.record_every
        while self.t < self.max_t:
            self.step()
            if self.t >= nxt:
                self._record()
                nxt += self.record_every
            if all(not u.alive for u in self.uavs):
                break
        self._record()
        if self.recorder is not None:
            self.recorder.on_run_end(self)
        return self
