# -*- coding: utf-8 -*-
"""单架无人机：区域扫掠、核实、广播、返航。

状态机：
    SEARCH ──扫到候选──► VERIFY ──真人──► BROADCAST ──► SEARCH
       │                    └──假点──────────────► SEARCH
       ├──电量低/任务完成──► RTL ──► LANDED
       └──坠机────────────► CRASHED

SEARCH 阶段跟随"区域之字航点"；区域由 Simulation 分配。
"""

import math


class UAV:
    def __init__(self, uid, base, cfg, policy, verify=True):
        p = cfg["platform"]
        self._cfg = cfg
        self.uid = uid
        self.x, self.y = base
        self.home = base
        self.heading = math.pi / 2.0
        self.v = 0.0

        self.cruise = float(p["cruise_speed"])
        self.amax = float(p["max_accel"])
        self.turn = float(p["turn_rate"])
        self.battery = float(p["battery_wh"])
        self.battery0 = self.battery
        self.p_hover = float(p["power_hover_w"])
        self.p_cruise = float(p["power_cruise_w"])

        self.policy = policy
        self.verify_enabled = verify
        self.state = "SEARCH"
        self.waypoints = []       # 块编号、单格坐标或负责一组格子的 Observation
        self.region = []
        self.verify_cand = None
        self.pending_checks = []
        self.verify_timer = 0.0
        self.verify_start = 0.0
        self.broadcast_timer = 0.0

        self.distance = 0.0
        self.land_time = None
        self.landing_reason = None
        self.crash_time = None
        self.traj = [(self.x, self.y)]
        self.n_verified = 0
        self.n_confirmed = 0
        self.n_fake = 0
        self.regions_claimed = 0

    @property
    def alive(self):
        return self.state not in ("LANDED", "CRASHED")

    # ------------------------------------------------------------------ 区域

    def set_region(self, ids, blocks):
        self.region = list(ids)
        self.waypoints = blocks.boustrophedon(ids)
        self.regions_claimed += 1

    def set_cell_waypoints(self, cells, world):
        """动态清理任务：以未覆盖格中心作为航点（元组 (x,y,flat)）。"""
        n = int(world.n)
        res = float(world.grid)
        wps = []
        for flat in cells:
            f = int(flat)
            row, col = divmod(f, n)
            wps.append(((col + 0.5) * res, (row + 0.5) * res, f))
        self.region = []
        self.waypoints = wps
        self.regions_claimed += 1

    def clear_region(self):
        self.region = []
        self.waypoints = []

    # ------------------------------------------------------------------ 能耗

    def _power(self):
        if self.state in ("VERIFY", "BROADCAST"):
            return self.p_hover
        frac = self.v / self.cruise
        return self.p_hover + self.p_cruise * frac ** 3

    # ------------------------------------------------------------------ 运动

    def _fly(self, dt, tx, ty):
        dx, dy = tx - self.x, ty - self.y
        dist = math.hypot(dx, dy)
        if dist < 1e-6:
            return 0.0
        desired = math.atan2(dy, dx)
        delta = (desired - self.heading + math.pi) % (2 * math.pi) - math.pi
        self.heading += max(-self.turn * dt, min(self.turn * dt, delta))

        v_target = self.cruise if dist > 15 else max(5.0, self.cruise * dist / 15.0)
        dv = max(-self.amax * dt, min(self.amax * dt, v_target - self.v))
        self.v = max(0.0, self.v + dv)

        self.x += self.v * dt * math.cos(self.heading)
        self.y += self.v * dt * math.sin(self.heading)
        self.distance += self.v * dt
        return dist

    # ------------------------------------------------------------------ 主循环

    def update(self, dt, world, sim):
        if not self.alive:
            return
        if self.state == "STANDBY":
            self.v = 0.0
            return

        if self.state == "VERIFY":
            self.v = max(0.0, self.v - self.amax * dt)
            self.verify_timer -= dt
            if self.verify_timer <= 0:
                self._resolve_verify(world, sim)
        elif self.state == "BROADCAST":
            self.v = max(0.0, self.v - self.amax * dt)
            self.broadcast_timer -= dt
            if self.broadcast_timer <= 0:
                self.state = "SEARCH"
                sim.on_broadcast_done(self)
        elif self.state == "RTL":
            bx, by = world.nearest_base(self.x, self.y)
            self._fly(dt, bx, by)
            if math.hypot(bx - self.x, by - self.y) < 20:
                self.state = "LANDED"
                self.land_time = sim.t
                self.landing_reason = "rtl"
                sim.on_landed(self, "rtl")
        elif self.state == "SEARCH":
            self._step_search(dt, world, sim)

        self.battery -= self._power() * dt / 3600.0
        if self.battery <= 0:
            self.battery = 0.0
            self.state = "LANDED"
            self.land_time = sim.t
            self.landing_reason = "battery_depleted"
            sim.on_landed(self, "battery_depleted")
        elif self.battery / self.battery0 < 0.15 and self.state == "SEARCH":
            self._switch_rtl(sim, reason="battery_low")
        if self.state == "SEARCH" and sim.should_return_safety(self):
            self._switch_rtl(sim, reason="return_safety_margin")
        if self.state == "SEARCH" and self.pending_checks:
            self._check_candidates(world, sim)

        self.traj.append((self.x, self.y))

    # ------------------------------------------------------------------ 搜索

    def _step_search(self, dt, world, sim):
        if sim.mission_complete:
            self._switch_rtl(sim, reason="mission_complete")
            return

        if not self.waypoints:
            if not sim.assign_region(self):
                self._switch_rtl(sim, reason="no_work")
                return
            if not self.waypoints:
                return

        while self.waypoints:
            wp = self.waypoints[0]
            if hasattr(wp, "targets"):
                # 一段扫线或一个观测点可能服务多格，单个格心命中不能提前截断。
                if all(world.covered.flat[c] for c in wp.targets):
                    self.waypoints.pop(0)
                    continue
            elif isinstance(wp, int):
                if sim.blocks.done[wp]:
                    self.waypoints.pop(0)
                    continue
            else:
                if bool(world.covered.ravel()[int(wp[2])]):
                    self.waypoints.pop(0)
                    continue
            break
        if not self.waypoints:
            return

        wp = self.waypoints[0]
        if isinstance(wp, int):
            tx, ty = sim.blocks.xy[wp]
        else:
            tx, ty = wp[0], wp[1]
        before = self.distance
        dist = self._fly(dt, tx, ty)

        found, new_flat = world.mark_covered(self)
        if world.search_observer is not None:
            world.search_observer(self.distance - before, len(new_flat))
        sim.on_covered(new_flat)

        if found and self.verify_enabled:
            # 同一视场可能揭示多个点。动态策略全部处理，历史基线保留旧语义。
            self.pending_checks.extend(found if sim.scheduler is not None else found[:1])
            if self._check_candidates(world, sim):
                return

        if hasattr(wp, "targets"):
            # 航点只控制运动，真正的完成条件始终由 mark_covered 判定。
            if math.hypot(tx - self.x, ty - self.y) <= self.cruise * dt * 0.55:
                self.waypoints.pop(0)
        elif isinstance(wp, int):
            if dist < 25.0:
                sim.blocks.done[wp] = True
                sim.on_block_done(wp)
                self.waypoints.pop(0)
        else:
            f = int(wp[2])
            if bool(world.covered.ravel()[f]) or dist < 5.0:
                self.waypoints.pop(0)

    def _switch_rtl(self, sim, reason="battery_low"):
        if self.state in ("LANDED", "CRASHED", "STANDBY"):
            return
        self.state = "RTL"
        sim.release_region(self, force=True, reason=f"return:{reason}")
        sim.on_return_start(self, reason)

    # ------------------------------------------------------------------ 核实

    def _check_candidates(self, world, sim):
        while self.pending_checks:
            cand = self.pending_checks.pop(0)
            if sim.on_candidate_found(self, cand):
                self._start_verify(cand, world, sim)
                sim.on_verify_started(self, cand)
                return True
        return False

    def _verify_time(self, s, beta):
        cfg = self._cfg
        lo = float(cfg["sensor"]["verify_min_s"])
        hi = float(cfg["sensor"]["verify_max_s"])
        sig = float(cfg["sensor"]["verify_sigma"])
        base = lo + (hi - lo) * math.exp(-((s - 0.5) ** 2) / (2 * sig ** 2))
        return min(base + float(cfg["sensor"]["verify_smoke_factor"]) * beta, 120.0)

    def _start_verify(self, cand, world, sim):
        beta = world.beta_at(cand.x, cand.y)
        self.state = "VERIFY"
        self.verify_cand = cand
        self.verify_timer = self._verify_time(cand.s, beta)
        self.verify_start = sim.t
        self.v = 0.0

    def _resolve_verify(self, world, sim):
        cand = self.verify_cand
        cand.verified = True
        cand.verify_time = max(sim.t - self.verify_start, 0.0)
        world.verify_time_total += cand.verify_time
        self.n_verified += 1
        if cand.real:
            cand.confirmed = True
            world.confirmed.append(cand)
            world.confirm_times.append(float(sim.t))
            self.n_confirmed += 1
            self.state = "BROADCAST"
            self.broadcast_timer = float(sim.cfg["sensor"]["broadcast_s"])
        else:
            world.fake_checks += 1
            self.n_fake += 1
            self.state = "SEARCH"
        self.verify_cand = None
        sim.on_verify_resolved(self, cand, cand.real)
