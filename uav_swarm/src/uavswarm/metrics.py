# -*- coding: utf-8 -*-
"""指标（A2）：AUC_c（平均已救人数）、AUC_Cw、T90 里程碑、确认时间。"""

import numpy as np


def _time_to_k(times, k):
    return float(times[k - 1]) if len(times) >= k else None


def summarize(sim):
    hist = sim.history
    t = np.array([h["t"] for h in hist], dtype=float)
    cw = np.array([h["cw"] for h in hist], dtype=float)
    conf = np.array([h["confirmed"] for h in hist], dtype=float)

    grid = np.arange(0.0, sim.max_t + 1e-6, 5.0)
    cw_full = np.interp(grid, t, cw, left=cw[0], right=cw[-1])
    conf_full = np.interp(grid, t, conf, left=conf[0], right=conf[-1])

    auc_cw = float(np.trapezoid(cw_full, grid) / sim.max_t)
    auc_c = float(np.trapezoid(conf_full, grid) / sim.max_t)

    hit = np.where(cw >= 0.90)[0]
    t90 = float(t[hit[0]]) if len(hit) else None

    n_real = sum(1 for c in sim.world.candidates if c.real)
    confirm_times = sorted(sim.world.confirm_times)
    land_times = [u.land_time for u in sim.uavs if u.land_time is not None]
    mission_time = float(max(land_times)) if land_times else float(sim.t)

    return {
        "seed": sim.seed,
        "policy": sim.policy_name,
        "shape": sim.terrain.shape_name,
        "area_km2": float(sim.world.mask.sum() * sim.world.grid ** 2 / 1e6),
        "auc_c": auc_c,
        "auc_cw": auc_cw,
        "cw_final": float(cw[-1]),
        "raw_final": float(hist[-1]["raw"]),
        "cw_high_final": float(hist[-1]["cw_high"]),
        "t90_cw": t90,
        "t_first": _time_to_k(confirm_times, 1),
        "t_half": _time_to_k(confirm_times, max(1, n_real // 2)),
        "t_all": _time_to_k(confirm_times, n_real),
        "confirmed": len(confirm_times),
        "n_real": n_real,
        "revealed": len(sim.world.revealed),
        "verified": int(sum(u.n_verified for u in sim.uavs)),
        "fake_checks": int(sim.world.fake_checks),
        "mission_time": mission_time,
        "verify_time_total": float(sim.world.verify_time_total),
        "uav_path_m": [round(u.distance, 1) for u in sim.uavs],
        "uav_energy_wh": [round(u.battery0 - u.battery, 2) for u in sim.uavs],
        "uav_confirmed": [int(u.n_confirmed) for u in sim.uavs],
        "uav_regions": [int(u.regions_claimed) for u in sim.uavs],
        "series_t": [float(x) for x in t],
        "series_cw": [float(x) for x in cw],
        "series_conf": [float(x) for x in conf],
    }
