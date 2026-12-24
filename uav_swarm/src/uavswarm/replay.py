# -*- coding: utf-8 -*-
"""Replay JSON v1 导出器与契约校验。

每个文件是一局独立 JSON 对象。快照中的坐标全部为整数格坐标
(x=列, y=行)，与 world.width_cells / height_cells 对应。
覆盖用增量字段 coverage_added_cells 表示，浏览器可按帧累计重建。
导出内容全部来自真实仿真状态，不生成虚构轨迹或合成事件。
"""

import json
import hashlib
import math
from pathlib import Path

import numpy as np

from . import spatial
from .metrics import summarize


ALLOWED_EVENT_TYPES = {
    "assignment", "release", "handoff", "pause", "resume", "smoke_change",
    "verification", "failure", "return_start", "landed", "coverage_complete",
}

STATUS_MAP = {
    "SEARCH": "search",
    "VERIFY": "verify",
    "BROADCAST": "broadcast",
    "RTL": "return",
    "LANDED": "landed",
    "CRASHED": "crashed",
    "STANDBY": "standby",
}


class ReplayValidationError(ValueError):
    """Replay JSON 不满足共享契约 v1。"""


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_num(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


class ReplayRecorder:
    def __init__(self, snapshot_every_s=20.0, label=None, algorithm=None):
        self.snapshot_every_s = max(0.1, float(snapshot_every_s))
        self.label = label
        self.algorithm = algorithm
        self.events = []
        self.snapshots = []
        self.pending_coverage = []
        self.world_doc = None
        self.block_cells = {}
        self.next_snapshot_t = self.snapshot_every_s
        self._smoke_cache = (None, None)
        self._started = False
        self._track_visits = False
        self._visit_prev = None

    # ------------------------------------------------------------------ 回调

    def on_event(self, event):
        self.events.append(dict(event))

    def on_covered(self, flat):
        for f in np.asarray(flat).ravel():
            self.pending_coverage.append(int(f))

    def start(self, sim):
        self.sim = sim
        self.world = sim.world
        self.blocks = sim.blocks
        counts = getattr(sim.world, "visit_counts", None)
        self._track_visits = counts is not None
        self._visit_prev = (np.zeros_like(counts) if counts is not None
                            else None)
        self.world_doc = self._build_world(sim)
        self._build_block_cells(sim)
        self.next_snapshot_t = self.snapshot_every_s
        self._take_snapshot(sim)
        self._started = True

    def maybe_snapshot(self, sim):
        if sim.t + 1e-9 >= self.next_snapshot_t:
            self._take_snapshot(sim)
            while self.next_snapshot_t <= sim.t + 1e-9:
                self.next_snapshot_t += self.snapshot_every_s

    def on_run_end(self, sim):
        if not self._started:
            self.start(sim)
            return
        t_now = round(float(sim.t), 3)
        if not self.snapshots or self.snapshots[-1]["t_s"] < t_now:
            self._take_snapshot(sim)

    # ------------------------------------------------------------------ world

    def _build_world(self, sim):
        world = sim.world
        n = int(world.n)
        valid_flat = np.flatnonzero(world.mask.ravel())
        valid_cells = spatial.flat_to_xy(valid_flat, n)
        mean_prior = float(world.prior[world.mask].mean()) if world.mask.any() else 1.0
        high_mask = spatial.high_suspicion_mask(world, 0.95)
        comps = spatial.connected_components(high_mask)
        comps.sort(key=lambda cells: (-len(cells), cells[0]))
        high_prior = world.prior.ravel()
        high_suspicion = []
        for i, cells in enumerate(comps):
            score = float(high_prior[cells].mean()) / max(mean_prior, 1e-12)
            high_suspicion.append({
                "id": f"hs{i}",
                "cells": spatial.flat_to_xy(cells, n),
                "score": round(score, 4),
            })
        return {
            "width_cells": n,
            "height_cells": n,
            "cell_size_m": float(world.grid),
            "valid_cells": valid_cells,
            "high_suspicion": high_suspicion,
        }

    def _build_block_cells(self, sim):
        world = sim.world
        blocks = sim.blocks
        n = int(world.n)
        step = float(blocks.step)
        bw = int(blocks.bw)
        mapping = {}
        for flat in np.flatnonzero(world.mask.ravel()):
            flat = int(flat)
            row, col = divmod(flat, n)
            x_m = (col + 0.5) * world.grid
            y_m = (row + 0.5) * world.grid
            ix = int(x_m // step)
            iy = int(y_m // step)
            if 0 <= iy < bw and 0 <= ix < bw:
                bid = int(blocks.id_grid[iy, ix])
                if bid >= 0:
                    mapping.setdefault(bid, []).append(flat)
        self.block_cells = mapping

    def _smoke_regions(self, sim):
        world = sim.world
        rev = int(getattr(sim, "smoke_revision", 0))
        if self._smoke_cache[0] == rev and self._smoke_cache[1] is not None:
            return self._smoke_cache[1]
        n = int(world.n)
        mask = world.mask & (world.smoke >= spatial.SMOKE_BETA_MIN)
        comps = spatial.connected_components(mask)
        comps.sort(key=lambda cells: (-len(cells), cells[0]))
        smoke_flat = world.smoke.ravel()
        out = []
        for i, cells in enumerate(comps):
            out.append({
                "id": f"smoke{i}",
                "cells": spatial.flat_to_xy(cells, n),
                "intensity": round(float(smoke_flat[cells].mean()), 4),
            })
        self._smoke_cache = (rev, out)
        return out

    # ------------------------------------------------------------------ snapshot

    def _task_owners(self, sim):
        sched = getattr(sim, "scheduler", None)
        n = int(sim.world.n)
        entries = []
        if sched is not None:
            for seq, task in sorted(sched.tasks.items()):
                if task.owner is None or not task.remaining:
                    continue
                if task.kind == "cells":
                    cov = sim.world.covered.ravel()
                    remaining = [int(c) for c in task.cells if not cov[int(c)]]
                    if not remaining:
                        continue
                    target_cells = spatial.flat_to_xy(sorted(remaining), n)
                else:
                    remaining = [int(b) for b in task.blocks
                                 if not sim.blocks.done[int(b)]]
                    if not remaining:
                        continue
                    flats = set()
                    for b in remaining:
                        flats.update(self.block_cells.get(b, ()))
                    target_cells = spatial.flat_to_xy(sorted(flats), n)
                entries.append({
                    "task_id": task.tid,
                    "uav_id": int(task.owner),
                    "cells": target_cells,
                })
        else:
            owner = sim.blocks.owner
            done = sim.blocks.done
            by_uav = {}
            for b in range(len(sim.blocks)):
                if owner[b] >= 0 and not done[b]:
                    by_uav.setdefault(int(owner[b]), set()).update(
                        self.block_cells.get(b, ()))
            for uid in sorted(by_uav):
                entries.append({
                    "task_id": f"region-{uid}",
                    "uav_id": int(uid),
                    "cells": spatial.flat_to_xy(sorted(by_uav[uid]), n),
                })
        return entries

    def _uav_task_id(self, sim, uav):
        sched = getattr(sim, "scheduler", None)
        if sched is None:
            return f"region-{uav.uid}" if getattr(uav, "region", None) else None
        seq = sched.active_task.get(uav.uid)
        if seq is not None:
            task = sched.tasks.get(seq)
            if task is not None and task.owner == uav.uid and task.remaining:
                return task.tid
        for seq in sched.tasks_by_uav.get(uav.uid, []):
            task = sched.tasks.get(seq)
            if task is not None and task.owner == uav.uid and task.remaining:
                return task.tid
        return None

    def _take_snapshot(self, sim):
        world = sim.world
        n = int(world.n)
        grid = float(world.grid)

        def to_cell(x_m, y_m):
            x = int(math.floor(x_m / grid))
            y = int(math.floor(y_m / grid))
            return max(0, min(n - 1, x)), max(0, min(n - 1, y))

        uavs = []
        for u in sorted(sim.uavs, key=lambda item: item.uid):
            gx, gy = to_cell(u.x, u.y)
            pct = u.battery / max(u.battery0, 1e-9) * 100.0
            uavs.append({
                "id": int(u.uid),
                "x": int(gx),
                "y": int(gy),
                "status": STATUS_MAP.get(u.state, str(u.state).lower()),
                "battery_pct": round(float(pct), 2),
                "task_id": self._uav_task_id(sim, u),
            })

        cov = sorted(int(f) for f in self.pending_coverage)
        self.pending_coverage = []
        snap = {
            "t_s": round(float(sim.t), 3),
            "uavs": uavs,
            "task_owners": self._task_owners(sim),
            "coverage_added_cells": spatial.flat_to_xy(cov, n),
            "smoke_regions": self._smoke_regions(sim),
        }
        if self._track_visits and self._visit_prev is not None:
            counts = world.visit_counts
            delta = counts - self._visit_prev
            flat_delta = delta.ravel()
            added = []
            for f in np.flatnonzero(flat_delta > 0):
                f = int(f)
                added.append([f % n, f // n, int(flat_delta[f])])
            snap["visit_added"] = added
            self._visit_prev = counts.copy()
        self.snapshots.append(snap)
        return snap

    # ------------------------------------------------------------------ 汇总

    def default_metrics(self, sim):
        m = summarize(sim)
        sched = getattr(sim, "scheduler", None)
        stats = sched.stats_dict() if sched is not None else {}
        event_counts = {}
        for ev in self.events:
            event_counts[ev["type"]] = event_counts.get(ev["type"], 0) + 1
        world = sim.world
        valid_cells_total = int(world.mask.sum())
        raw_cells_covered = int((world.covered & world.mask).sum())
        if sched is not None:
            raw_target = float(sched.raw_coverage_target)
            raw_complete = bool(sched.completion_time is not None)
            t_full = (round(float(sched.completion_time), 3)
                      if sched.completion_time is not None else None)
            completion_status = sched.completion_status(sim)
        else:
            raw_target = None
            raw_complete = bool(valid_cells_total > 0
                                and raw_cells_covered >= valid_cells_total)
            t_full = None
            completion_status = "legacy_weighted_stop"
        metrics = {
            "auc_c": round(float(m["auc_c"]), 6),
            "auc_cw": round(float(m["auc_cw"]), 6),
            "cw_final": round(float(m["cw_final"]), 6),
            "raw_final": round(float(m["raw_final"]), 6),
            "confirmed": int(m["confirmed"]),
            "n_real": int(m["n_real"]),
            "t_first": m["t_first"],
            "t_half": m["t_half"],
            "t_all": m["t_all"],
            "t90_cw": m["t90_cw"],
            "mission_time": round(float(m["mission_time"]), 3),
            "verify_time_total": round(float(m["verify_time_total"]), 3),
            "raw_coverage_target": raw_target,
            "raw_complete": raw_complete,
            "t_full": t_full,
            "completion_status": completion_status,
            "run_end_t": round(float(sim.t), 3),
            "raw_cells_covered": raw_cells_covered,
            "valid_cells_total": valid_cells_total,
            "uav_total": len(sim.uavs),
            "uav_dispatched": int(stats.get("dispatched", len(sim.uavs))),
            "tasks_created": int(stats.get("tasks_created", 0)),
            "assignments": int(stats.get("assignments", 0)),
            "releases": int(stats.get("releases", 0)),
            "handoffs": int(stats.get("handoffs", 0)),
            "pauses": int(stats.get("pauses", 0)),
            "resumes": int(stats.get("resumes", 0)),
            "failures": int(stats.get("failures", 0)),
            "smoke_changes": int(stats.get("smoke_changes", 0)),
            "replans": int(stats.get("replans", 0)),
            "cleanup_tasks": int(stats.get("cleanup_tasks", 0)),
            "snapshots": len(self.snapshots),
            "events": len(self.events),
            "event_counts": event_counts,
        }
        if (getattr(sim, "policy_name", "") in ("dynamic_v2", "dynamic_v3", "dynamic_v4", "dynamic_v5", "dynamic_v6", "dynamic_v8", "dynamic_v9", "dynamic_v20", "dynamic_v21", "dynamic_v22", "dynamic_v23", "dynamic_v24", "dynamic_v25")
                and sched is not None):
            if hasattr(sched, "visit_metrics"):
                vm = sched.visit_metrics()
                metrics.update({
                    "total_cell_visits": int(vm["total_cell_visits"]),
                    "visited_cell_count": int(vm["visited_cell_count"]),
                    "first_coverage_cells": int(vm["first_coverage_cells"]),
                    "repeated_cell_count": int(vm["repeated_cell_count"]),
                    "duplicate_visits": int(vm["duplicate_visits"]),
                    "duplicate_visit_ratio": round(
                        float(vm["duplicate_visit_ratio"]), 6),
                    "visit_step_samples": int(vm["visit_step_samples"]),
                })
            metrics["match_solves"] = int(stats.get("match_solves", 0))
            metrics["matched_edges"] = int(stats.get("matched_edges", 0))
            metrics["candidate_regions"] = int(
                stats.get("candidate_regions", 0))
        return metrics

    def build_payload(self, sim, label=None, metrics=None, run_id=None):
        sched = getattr(sim, "scheduler", None)
        if self.algorithm:
            algorithm = self.algorithm
        elif sim.policy_name == "dynamic":
            algorithm = "dynamic_v1"
        elif sim.policy_name == "dynamic_v2":
            algorithm = "dynamic_v2"
        elif sim.policy_name == "dynamic_v4":
            algorithm = "dynamic_v4"
        else:
            algorithm = sim.policy_name
        shape_index = int(sim.terrain.shape_index)
        scenario = {
            "map_id": f"shape-{shape_index:02d}",
            "seed": int(sim.seed),
        }
        if sched is not None:
            scenario.update(sched.scenario_conditions(sim))
        else:
            scenario["smoke_condition"] = "static"
            scenario["pause_condition"] = (
                "verify_pause_enabled" if sim.policy_name != "scanonly"
                else "verify_pause_disabled")
            scenario["failure_condition"] = (
                f"single_crash_at_{sim.crash_time:g}s"
                if 0.0 <= sim.crash_time <= sim.max_t else "none")
        if run_id is None:
            key = json.dumps(
                {
                    "algorithm": algorithm,
                    "scenario": scenario,
                    "world_shape": [
                        self.world_doc["width_cells"],
                        self.world_doc["height_cells"],
                        len(self.world_doc["valid_cells"]),
                        self.world_doc["cell_size_m"],
                    ],
                },
                sort_keys=True, ensure_ascii=False)
            digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]
            run_id = f"{algorithm}-s{int(sim.seed)}-shape{shape_index:02d}-{digest}"
        if label is None:
            label = self.label or f"{algorithm} seed {sim.seed}"
        if metrics is None:
            metrics = self.default_metrics(sim)
        payload = {
            "schema_version": 1,
            "run_id": run_id,
            "label": label,
            "algorithm": algorithm,
            "scenario": scenario,
            "world": self.world_doc,
            "snapshots": self.snapshots,
            "events": self.events,
            "metrics": metrics,
        }
        return payload


# ---------------------------------------------------------------------- 导出

def export_replay(cfg, seed, policy="dynamic", shape_index=None, label=None,
                  snapshot_every_s=20.0, output_path=None, run_id=None):
    """运行一局真实仿真，导出并校验 Replay JSON v1。"""
    from .sim import Simulation

    rec = ReplayRecorder(snapshot_every_s=snapshot_every_s, label=label)
    sim = Simulation(cfg, int(seed), policy, shape_index=shape_index,
                     recorder=rec).run()
    doc = rec.build_payload(sim, label=label, run_id=run_id)
    validate_replay(doc)
    if output_path is not None:
        write_replay(doc, output_path)
    return doc, sim


def write_replay(doc, path):
    """紧凑可读格式：顶层键各占一行，snapshots/events 每条记录一行。"""
    order = ["schema_version", "run_id", "label", "algorithm", "scenario",
             "world", "snapshots", "events", "metrics"]
    parts = []
    for key in order:
        if key not in doc:
            continue
        if key in ("snapshots", "events"):
            arr = doc[key]
            if not arr:
                text = f'"{key}":[]'
            else:
                rows = [json.dumps(item, ensure_ascii=False, separators=(",", ":"))
                        for item in arr]
                text = f'"{key}":[\n' + ",\n".join(rows) + "\n]"
        else:
            text = f'"{key}":' + json.dumps(
                doc[key], ensure_ascii=False, separators=(",", ":"))
        parts.append(text)
    content = "{\n" + ",\n".join(parts) + "\n}\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


# ---------------------------------------------------------------------- 校验

def _check_cells(cells, width, height, valid_set, where, errors):
    if not isinstance(cells, list):
        errors.append(f"{where}: 应为数组")
        return
    for i, cell in enumerate(cells):
        if (not isinstance(cell, list) or len(cell) != 2
                or not _is_int(cell[0]) or not _is_int(cell[1])):
            errors.append(f"{where}[{i}]: 应为整数格坐标 [x,y]")
            return
        x, y = cell
        if not (0 <= x < width and 0 <= y < height):
            errors.append(f"{where}[{i}]: 坐标越界 ({x},{y})")
            return
        if valid_set is not None and (x, y) not in valid_set:
            errors.append(f"{where}[{i}]: 坐标不在 valid_cells 内 ({x},{y})")
            return


def validate_replay(doc):
    """校验 Replay JSON v1；失败抛 ReplayValidationError。"""
    errors = []
    if not isinstance(doc, dict):
        raise ReplayValidationError("顶层应为 JSON 对象")
    for key in ("schema_version", "run_id", "label", "algorithm",
                "scenario", "world", "snapshots", "events"):
        if key not in doc:
            errors.append(f"缺少顶层字段 {key}")
    if errors:
        raise ReplayValidationError("; ".join(errors))
    if doc["schema_version"] != 1 or isinstance(doc["schema_version"], bool):
        errors.append("schema_version 必须为 1")
    for key in ("run_id", "label", "algorithm"):
        if not isinstance(doc[key], str) or not doc[key].strip():
            errors.append(f"{key} 应为非空字符串")

    scenario = doc["scenario"]
    if not isinstance(scenario, dict):
        errors.append("scenario 应为对象")
    else:
        for key in ("map_id", "seed", "smoke_condition", "pause_condition"):
            if key not in scenario:
                errors.append(f"scenario 缺少 {key}")
        if "seed" in scenario and not _is_int(scenario["seed"]):
            errors.append("scenario.seed 应为整数")
        for key in ("smoke_condition", "pause_condition"):
            if key in scenario and not isinstance(scenario[key], str):
                errors.append(f"scenario.{key} 应为字符串")
        if "map_id" in scenario and not isinstance(scenario["map_id"], (str, int)):
            errors.append("scenario.map_id 应为字符串或整数")

    world = doc["world"]
    width = height = None
    valid_set = None
    if not isinstance(world, dict):
        errors.append("world 应为对象")
    else:
        for key in ("width_cells", "height_cells", "cell_size_m",
                    "valid_cells", "high_suspicion"):
            if key not in world:
                errors.append(f"world 缺少 {key}")
        if "width_cells" in world and (not _is_int(world["width_cells"])
                                       or world["width_cells"] <= 0):
            errors.append("world.width_cells 应为正整数")
        if "height_cells" in world and (not _is_int(world["height_cells"])
                                        or world["height_cells"] <= 0):
            errors.append("world.height_cells 应为正整数")
        if _is_int(world.get("width_cells")) and _is_int(world.get("height_cells")):
            width, height = world["width_cells"], world["height_cells"]
        if "cell_size_m" in world and (not _is_num(world["cell_size_m"])
                                       or world["cell_size_m"] <= 0):
            errors.append("world.cell_size_m 应为正数")
        if width and height and "valid_cells" in world:
            if not isinstance(world["valid_cells"], list) or not world["valid_cells"]:
                errors.append("world.valid_cells 应为非空数组")
            else:
                valid_set = set()
                for i, cell in enumerate(world["valid_cells"]):
                    if (not isinstance(cell, list) or len(cell) != 2
                            or not _is_int(cell[0]) or not _is_int(cell[1])):
                        errors.append(f"world.valid_cells[{i}] 应为整数格坐标")
                        continue
                    if not (0 <= cell[0] < width and 0 <= cell[1] < height):
                        errors.append(f"world.valid_cells[{i}] 越界")
                        continue
                    valid_set.add((cell[0], cell[1]))
        if "high_suspicion" in world:
            hs = world["high_suspicion"]
            if not isinstance(hs, list):
                errors.append("world.high_suspicion 应为数组")
            else:
                for i, region in enumerate(hs):
                    if not isinstance(region, dict):
                        errors.append(f"world.high_suspicion[{i}] 应为对象")
                        continue
                    if not isinstance(region.get("id"), str) or not region["id"]:
                        errors.append(f"world.high_suspicion[{i}].id 应为非空字符串")
                    if not _is_num(region.get("score")):
                        errors.append(f"world.high_suspicion[{i}].score 应为数字")
                    if width and height:
                        _check_cells(region.get("cells"), width, height, valid_set,
                                     f"world.high_suspicion[{i}].cells", errors)

    snapshots = doc["snapshots"]
    if not isinstance(snapshots, list) or not snapshots:
        errors.append("snapshots 应为非空数组")
    elif width and height:
        prev_t = None
        for si, snap in enumerate(snapshots):
            where = f"snapshots[{si}]"
            if not isinstance(snap, dict):
                errors.append(f"{where} 应为对象")
                continue
            for key in ("t_s", "uavs", "task_owners", "coverage_added_cells",
                        "smoke_regions"):
                if key not in snap:
                    errors.append(f"{where} 缺少 {key}")
            t_s = snap.get("t_s")
            if not _is_num(t_s):
                errors.append(f"{where}.t_s 应为数字")
            else:
                if prev_t is not None and float(t_s) <= prev_t:
                    errors.append(f"{where}.t_s 必须严格递增 ({prev_t} -> {t_s})")
                prev_t = float(t_s)
            uav_ids = set()
            if not isinstance(snap.get("uavs"), list):
                errors.append(f"{where}.uavs 应为数组")
            else:
                for ui, uav in enumerate(snap["uavs"]):
                    uw = f"{where}.uavs[{ui}]"
                    if not isinstance(uav, dict):
                        errors.append(f"{uw} 应为对象")
                        continue
                    for key in ("id", "x", "y", "status", "battery_pct", "task_id"):
                        if key not in uav:
                            errors.append(f"{uw} 缺少 {key}")
                    if not _is_int(uav.get("id")) or uav["id"] < 0:
                        errors.append(f"{uw}.id 应为非负整数")
                    else:
                        uav_ids.add(uav["id"])
                    if not (_is_int(uav.get("x")) and _is_int(uav.get("y"))
                            and 0 <= uav["x"] < width and 0 <= uav["y"] < height):
                        errors.append(f"{uw} 坐标应为界内整数格坐标")
                    if not isinstance(uav.get("status"), str) or not uav["status"]:
                        errors.append(f"{uw}.status 应为非空字符串")
                    if not _is_num(uav.get("battery_pct")) or not (
                            0.0 <= float(uav["battery_pct"]) <= 100.0):
                        errors.append(f"{uw}.battery_pct 应在 0..100")
                    if uav.get("task_id") is not None and not isinstance(
                            uav.get("task_id"), str):
                        errors.append(f"{uw}.task_id 应为字符串或 null")
            if not isinstance(snap.get("task_owners"), list):
                errors.append(f"{where}.task_owners 应为数组")
            else:
                for ti, owner in enumerate(snap["task_owners"]):
                    tw = f"{where}.task_owners[{ti}]"
                    if not isinstance(owner, dict):
                        errors.append(f"{tw} 应为对象")
                        continue
                    if not isinstance(owner.get("task_id"), str) or not owner["task_id"]:
                        errors.append(f"{tw}.task_id 应为非空字符串")
                    if not _is_int(owner.get("uav_id")) or owner["uav_id"] < 0:
                        errors.append(f"{tw}.uav_id 应为非负整数")
                    elif uav_ids and owner["uav_id"] not in uav_ids:
                        errors.append(f"{tw}.uav_id={owner['uav_id']} 不在该帧 uavs 中")
                    _check_cells(owner.get("cells"), width, height, valid_set,
                                 f"{tw}.cells", errors)
            _check_cells(snap.get("coverage_added_cells"), width, height,
                         valid_set, f"{where}.coverage_added_cells", errors)
            if "visit_added" in snap:
                va = snap["visit_added"]
                if not isinstance(va, list):
                    errors.append(f"{where}.visit_added 应为数组")
                else:
                    for vi, item in enumerate(va):
                        vw = f"{where}.visit_added[{vi}]"
                        if (not isinstance(item, list) or len(item) != 3
                                or not _is_int(item[0])
                                or not _is_int(item[1])
                                or not _is_int(item[2])):
                            errors.append(
                                f"{vw}: 应为 [x,y,正增量] 整数三元组")
                            continue
                        x, y, count = item
                        if not (0 <= x < width and 0 <= y < height):
                            errors.append(f"{vw}: 坐标越界 ({x},{y})")
                        elif valid_set is not None and (x, y) not in valid_set:
                            errors.append(
                                f"{vw}: 坐标不在 valid_cells 内 ({x},{y})")
                        if count <= 0:
                            errors.append(f"{vw}: 访问增量应为正整数")
            if not isinstance(snap.get("smoke_regions"), list):
                errors.append(f"{where}.smoke_regions 应为数组")
            else:
                for ri, region in enumerate(snap["smoke_regions"]):
                    rw = f"{where}.smoke_regions[{ri}]"
                    if not isinstance(region, dict):
                        errors.append(f"{rw} 应为对象")
                        continue
                    if not isinstance(region.get("id"), str) or not region["id"]:
                        errors.append(f"{rw}.id 应为非空字符串")
                    if not _is_num(region.get("intensity")) or float(
                            region["intensity"]) < 0:
                        errors.append(f"{rw}.intensity 应为非负数")
                    _check_cells(region.get("cells"), width, height, valid_set,
                                 f"{rw}.cells", errors)

    events = doc["events"]
    if not isinstance(events, list):
        errors.append("events 应为数组")
    else:
        prev_t = None
        for ei, ev in enumerate(events):
            where = f"events[{ei}]"
            if not isinstance(ev, dict):
                errors.append(f"{where} 应为对象")
                continue
            for key in ("t_s", "type", "message"):
                if key not in ev:
                    errors.append(f"{where} 缺少 {key}")
            t_s = ev.get("t_s")
            if not _is_num(t_s):
                errors.append(f"{where}.t_s 应为数字")
            else:
                if prev_t is not None and float(t_s) < prev_t - 1e-12:
                    errors.append(f"{where}.t_s 未按非递减排序 ({prev_t} -> {t_s})")
                prev_t = float(t_s)
            etype = ev.get("type")
            if etype not in ALLOWED_EVENT_TYPES:
                errors.append(f"{where}.type 未知: {etype!r}")
            if not isinstance(ev.get("message"), str):
                errors.append(f"{where}.message 应为字符串")
            for key in ("uav_id", "from_uav_id", "to_uav_id"):
                if key in ev and (not _is_int(ev[key]) or ev[key] < 0):
                    errors.append(f"{where}.{key} 应为非负整数")
            if "task_id" in ev and (not isinstance(ev["task_id"], str)
                                    or not ev["task_id"]):
                errors.append(f"{where}.task_id 应为非空字符串")
            if etype == "handoff":
                for key in ("from_uav_id", "to_uav_id", "task_id"):
                    if key not in ev:
                        errors.append(f"{where}: handoff 缺少 {key}")
            if etype == "assignment":
                for key in ("uav_id", "task_id"):
                    if key not in ev:
                        errors.append(f"{where}: assignment 缺少 {key}")
            if etype == "release":
                for key in ("uav_id", "task_id"):
                    if key not in ev:
                        errors.append(f"{where}: release 缺少 {key}")
            if etype in ("pause", "resume", "verification", "failure",
                         "return_start", "landed"):
                if "uav_id" not in ev:
                    errors.append(f"{where}: {etype} 缺少 uav_id")

    if "metrics" in doc and not isinstance(doc["metrics"], dict):
        errors.append("metrics 应为对象")

    if errors:
        raise ReplayValidationError("; ".join(errors))
    return doc
