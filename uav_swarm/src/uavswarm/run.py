# -*- coding: utf-8 -*-
"""实验入口（A2）：单局 / 批量 / 图 / 视频。"""

import argparse
import csv
import json
import logging
import shutil
import time
from pathlib import Path

import numpy as np

from . import video, viz
from .config import load_config
from .metrics import summarize
from .sim import Simulation

POLICIES = ["region", "nearest", "random", "raster", "scanonly"]
ALL_POLICIES = POLICIES + ["dynamic", "dynamic_v2", "dynamic_v3", "dynamic_v4", "dynamic_v5", "dynamic_v6", "dynamic_v8", "dynamic_v9", "dynamic_v20", "dynamic_v21", "dynamic_v22", "dynamic_v23", "dynamic_v24", "dynamic_v25"]


def _agg(rows, key):
    v = np.array([r[key] for r in rows if r[key] is not None], dtype=float)
    if len(v) == 0:
        return 0.0, 0.0
    return float(v.mean()), float(v.std())


def _prepare(out):
    for sub in ("config", "data", "figures", "videos"):
        (out / sub).mkdir(parents=True, exist_ok=True)


def _dump(rows, out, series=None):
    (out / "data" / "runs.json").write_text(
        json.dumps({"rows": rows, "series": series or {}}, ensure_ascii=False),
        encoding="utf-8")

    keys = ["seed", "policy", "shape", "area_km2", "auc_c", "auc_cw",
            "cw_final", "raw_final", "cw_high_final", "t90_cw",
            "t_first", "t_half", "t_all", "confirmed", "n_real",
            "revealed", "verified", "fake_checks", "mission_time",
            "verify_time_total"]
    with open(out / "data" / "runs.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(keys)
        for r in rows:
            w.writerow(["" if r[k] is None else r[k] for k in keys])


def _summary(rows, policies=None):
    out = {}
    for pol in (policies or POLICIES):
        sub = [r for r in rows if r["policy"] == pol]
        if not sub:
            continue
        out[pol] = {
            "auc_c": _agg(sub, "auc_c")[0], "auc_c_std": _agg(sub, "auc_c")[1],
            "auc_cw": _agg(sub, "auc_cw")[0],
            "confirmed": _agg(sub, "confirmed")[0],
            "cw_final": _agg(sub, "cw_final")[0],
            "t_first": _agg(sub, "t_first")[0],
            "t90": _agg(sub, "t90_cw")[0],
            "t90_reached": sum(1 for r in sub if r["t90_cw"] is not None),
            "mission": _agg(sub, "mission_time")[0],
            "n": len(sub),
        }
    return out


def run_single(cfg, out, seed, policy, shape=None, gif=False, video_mode=None):
    _prepare(out)
    sim = Simulation(cfg, seed, policy, shape_index=shape).run()
    m = summarize(sim)
    (out / "data" / "metrics.json").write_text(
        json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")

    viz.plot_map(sim, out / "figures" / "map.png")
    viz.plot_snapshots(sim, out / "figures" / "snapshots.png")
    viz.plot_batch_curves({policy: [(m["series_t"], m["series_cw"], m["series_conf"])]},
                          out / "figures" / "curves.png", cfg["sim"]["max_time_s"])
    if gif:
        viz.make_gif(sim, out / "figures" / "search.gif")
    if video_mode:
        video.make_video(sim, out / "videos" / f"{video_mode}.mp4", mode=video_mode)

    print("=" * 58)
    print(f"单局：{policy} / 种子 {seed} / 形状 {m['shape']} / {m['area_km2']:.1f} km²")
    print(f"AUC_c         : {m['auc_c']:.2f} / {m['n_real']}")
    print(f"最终确认      : {m['confirmed']} / {m['n_real']}")
    print(f"首次确认      : {m['t_first']} s")
    print(f"T90（C_w）    : {m['t90_cw']} s")
    print(f"最终 C_w      : {m['cw_final'] * 100:.1f}%")
    print(f"任务时长      : {m['mission_time']:.0f} s")
    print("=" * 58)
    return m


def run_batch(cfg, out, make_video=False, grid=True, policies=None):
    _prepare(out)
    policies = list(policies or POLICIES)
    n_maps = int(cfg["experiment"]["n_maps"])
    start = int(cfg["experiment"]["seed_start"])
    seeds = list(range(start, start + n_maps))

    rows, series = [], {p: [] for p in policies}
    t0 = time.time()
    for si, seed in enumerate(seeds, 1):
        for pol in policies:
            sim = Simulation(cfg, seed, pol).run()
            m = summarize(sim)
            rows.append(m)
            series[pol].append((m["series_t"], m["series_cw"], m["series_conf"]))
        logging.info("地图 %d/%d 完成，累计 %.1fs", si, n_maps, time.time() - t0)

    _dump(rows, out, {p: [(t, cw, cf) for (t, cw, cf) in series[p]] for p in series})
    summary = _summary(rows, policies)
    (out / "data" / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    viz.plot_batch_curves(series, out / "figures" / "coverage_confirmed.png",
                          cfg["sim"]["max_time_s"])
    viz.plot_bars(rows, out / "figures" / "summary_bars.png")
    viz.plot_t90(rows, out / "figures" / "t90_bars.png")

    # 示例地图 + 快照 + GIF
    ex = Simulation(cfg, seeds[0], "region").run()
    viz.plot_map(ex, out / "figures" / "example_map.png")
    viz.plot_snapshots(ex, out / "figures" / "snapshots.png")
    viz.make_gif(ex, out / "figures" / "example_search.gif")

    # 16 张形状同时跑
    if grid:
        logging.info("生成 16 宫格 GIF ...")
        sims = []
        for i in range(16):
            sims.append(Simulation(cfg, 3000 + i, "region", shape_index=i).run())
        viz.make_grid_gif(sims, out / "figures" / "grid16.gif")

    # 视频
    if make_video:
        logging.info("渲染 overview 视频 ...")
        video.make_video(ex, out / "videos" / "overview.mp4",
                         mode="overview", fps=20, duration_s=60)
        logging.info("渲染 event 视频 ...")
        video.make_video(ex, out / "videos" / "event_slow.mp4",
                         mode="event", fps=20, duration_s=60)

    header = (f"{'策略':<10}{'AUC_c':>8}{'确认':>6}{'首次':>8}"
              f"{'T90':>8}{'达标':>7}{'时长':>8}")
    print("=" * 64)
    print(header)
    print("-" * 64)
    for pol in policies:
        s = summary.get(pol)
        if not s:
            continue
        print(f"{pol:<10}{s['auc_c']:>8.2f}{s['confirmed']:>6.1f}"
              f"{s['t_first']:>8.0f}{s['t90']:>8.0f}"
              f"{s['t90_reached']:>4}/{s['n']:<2}{s['mission']:>8.0f}")
    print("=" * 64)
    logging.info("总耗时 %.1f s，结果目录 %s", time.time() - t0, out)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="随机灾区无人机集群协同搜索（A2）")
    parser.add_argument("--config", default="configs/platform.yaml")
    parser.add_argument("--override", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--mode", choices=["single", "batch"], default="batch")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--policy", default="region", choices=ALL_POLICIES)
    parser.add_argument("--policies", default=None,
                        help="批量模式策略列表，逗号分隔，默认沿用五种基线策略")
    parser.add_argument("--shape", type=int, default=None)
    parser.add_argument("--n-maps", type=int, default=None)
    parser.add_argument("--gif", action="store_true")
    parser.add_argument("--video", action="store_true")
    parser.add_argument("--video-mode", default="overview",
                        choices=["overview", "event"])
    parser.add_argument("--no-grid", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s",
                        datefmt="%H:%M:%S", force=True)

    cfg = load_config(args.config, args.override)
    if args.out:
        cfg["experiment"]["output_dir"] = args.out
    if args.n_maps:
        cfg["experiment"]["n_maps"] = args.n_maps
    out = Path(cfg["experiment"]["output_dir"]).resolve()
    _prepare(out)
    for src in (args.config, args.override):
        if src:
            shutil.copy(src, out / "config" / Path(src).name)

    if args.mode == "single":
        seed = args.seed if args.seed is not None else int(cfg["experiment"]["seed_start"])
        run_single(cfg, out, seed, args.policy, shape=args.shape,
                   gif=args.gif, video_mode=("overview" if args.video else None))
    else:
        policies = None
        if args.policies:
            policies = [p.strip() for p in args.policies.split(",") if p.strip()]
            unknown = [p for p in policies if p not in ALL_POLICIES]
            if unknown:
                parser.error(f"未知策略: {unknown}")
        run_batch(cfg, out, make_video=args.video, grid=not args.no_grid,
                  policies=policies)


if __name__ == "__main__":
    main()
