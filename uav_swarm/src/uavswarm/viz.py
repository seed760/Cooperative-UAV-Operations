# -*- coding: utf-8 -*-
"""出图（A2）：半透明烟雾、弯曲道路、不规则热力、快照、曲线、柱状、GIF。"""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import Polygon

_FONTS = {f.name for f in font_manager.fontManager.ttflist}
for _cand in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Source Han Sans SC"):
    if _cand in _FONTS:
        plt.rcParams["font.sans-serif"] = [_cand]
        break
plt.rcParams["axes.unicode_minus"] = False

_COLORS = plt.get_cmap("tab20")
POLICY_LABEL = {
    "region": "A2：区域认领",
    "nearest": "最近优先",
    "random": "随机认领",
    "raster": "条带扫掠",
    "scanonly": "只扫不核",
    "dynamic": "动态协同 V1",
    "dynamic_v2": "动态协同 V2",
    "dynamic_v3": "动态协同 v1.3.0",
    "dynamic_v4": "动态协同 v1.4.0",
    "dynamic_v5": "动态协同 v1.5.0",
    "dynamic_v6": "动态协同 v1.6.0",
    "dynamic_v8": "动态协同 v1.8.0",
    "dynamic_v9": "动态协同 v1.9.0",
    "dynamic_v20": "动态协同 v2.0.0",
    "dynamic_v25": "动态协同 v2.5.0",
    "dynamic_v24": "动态协同 v2.4.0",
    "dynamic_v23": "动态协同 v2.3.0",
    "dynamic_v22": "动态协同 v2.2.0",
    "dynamic_v21": "动态协同 v2.1.0",
}
SMOKE_LEVELS = [0.02, 0.05, 0.10, 0.16, 0.25]
SMOKE_COLORS = ["#cfcfcf", "#b0b0b0", "#8a8a8a", "#5f5f5f"]


def _color(i):
    return _COLORS(i % 20)


def m_real(sim):
    return sum(1 for c in sim.world.candidates if c.real)


def _scene(ax, sim, alpha_prior=0.75):
    w = sim.world
    prior = np.ma.masked_where(~w.mask, w.prior)
    ax.imshow(prior, origin="lower", extent=(0, w.size, 0, w.size),
              cmap="YlOrBr", alpha=alpha_prior, vmax=w.prior[w.mask].max())

    xx = (np.arange(w.n) + 0.5) * w.grid
    smoke = np.ma.masked_where((~w.mask) | (w.smoke < 0.02), w.smoke)
    ax.contourf(xx, xx, smoke, levels=SMOKE_LEVELS, colors=SMOKE_COLORS, alpha=0.32)
    ax.contour(xx, xx, smoke, levels=[0.02, 0.05, 0.13],
               colors=["#9e9e9e", "#616161", "#212121"], linewidths=0.6, alpha=0.7)

    for road in sim.terrain.roads:
        ax.plot(road[:, 0], road[:, 1], color="#8d6e63", lw=2.2, alpha=0.45, zorder=2)

    ax.add_patch(Polygon(sim.terrain.polygon, closed=True, fill=False,
                         edgecolor="#263238", lw=1.3, zorder=5))


def plot_map(sim, path, title=None):
    w = sim.world
    fig, ax = plt.subplots(figsize=(8.6, 7.6))
    _scene(ax, sim)

    for u in sim.uavs:
        ax.plot([p[0] for p in u.traj], [p[1] for p in u.traj],
                lw=0.7, color=_color(u.uid), alpha=0.75, zorder=3)

    for bx, by in sim.terrain.bases:
        ax.plot(bx, by, "^", ms=12, mfc="#1565c0", mec="white", mew=1.0, zorder=8)

    real = [c for c in w.candidates if c.real]
    fake = [c for c in w.candidates if not c.real]
    if real:
        ax.plot([c.x for c in real], [c.y for c in real], "o", ms=7, ls="none",
                mfc="#2e7d32", mec="white", mew=0.8, alpha=0.9, zorder=7)
    if fake:
        ax.plot([c.x for c in fake], [c.y for c in fake], "x", ms=7, ls="none",
                mec="#c62828", mew=1.2, zorder=7)

    ax.set_xlim(0, w.size)
    ax.set_ylim(0, w.size)
    ax.set_aspect("equal")
    ax.set_xlabel("x / m")
    ax.set_ylabel("y / m")
    ax.set_title(title or f"{sim.terrain.shape_name} · 面积 "
                            f"{w.mask.sum() * w.grid ** 2 / 1e6:.1f} km²"
                            "（绿=真人，红叉=假点，三角=基地）", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_snapshots(sim, path):
    hist = sim.history
    idxs = [0, len(hist) // 2, len(hist) - 1]
    w = sim.world
    fig, axes = plt.subplots(1, 3, figsize=(15.5, 5.4))
    for ax, idx in zip(axes, idxs):
        h = hist[idx]
        _scene(ax, sim, alpha_prior=0.55)
        cov = np.ma.masked_where(~h["covered"], h["covered"].astype(float))
        ax.imshow(cov, origin="lower", extent=(0, w.size, 0, w.size),
                  cmap="Greens", vmin=0, vmax=1, alpha=0.45)
        for u in sim.uavs:
            k = int(idx * len(u.traj) / len(hist))
            ax.plot([p[0] for p in u.traj[:k + 1]], [p[1] for p in u.traj[:k + 1]],
                    lw=0.7, color=_color(u.uid), alpha=0.8)
        ax.scatter([p[0] for p in h["uav_xy"]], [p[1] for p in h["uav_xy"]],
                   s=16, c=[_color(k) for k in range(len(sim.uavs))],
                   edgecolors="white", linewidths=0.5, zorder=8)
        ax.set_xlim(0, w.size)
        ax.set_ylim(0, w.size)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(f"t = {h['t']:.0f} s   C_w = {h['cw'] * 100:.0f}%   "
                     f"确认 {h['confirmed']}/{m_real(sim)}", fontsize=10.5)
    fig.suptitle("搜索过程快照：覆盖从高嫌疑区开始长出来", fontsize=13)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)


# ---------------------------------------------------------------------- 批量


def plot_batch_curves(series, path, max_t):
    fig, axes = plt.subplots(1, 2, figsize=(13.0, 4.8))
    grid = np.arange(0, max_t + 1, 5.0)
    for pol, runs in series.items():
        cw_list, cf_list = [], []
        for (t, cw, cf) in runs:
            cw_list.append(np.interp(grid, t, cw, left=cw[0], right=cw[-1]))
            cf_list.append(np.interp(grid, t, cf, left=cf[0], right=cf[-1]))
        cw_arr = np.array(cw_list)
        cf_arr = np.array(cf_list)
        c = _color(list(POLICY_LABEL).index(pol))
        axes[0].plot(grid, cw_arr.mean(axis=0) * 100, lw=2.0, color=c,
                     label=POLICY_LABEL[pol])
        axes[0].fill_between(grid, np.percentile(cw_arr, 25, axis=0) * 100,
                             np.percentile(cw_arr, 75, axis=0) * 100,
                             color=c, alpha=0.12)
        axes[1].plot(grid, cf_arr.mean(axis=0), lw=2.0, color=c,
                     label=POLICY_LABEL[pol])
        axes[1].fill_between(grid, np.percentile(cf_arr, 25, axis=0),
                             np.percentile(cf_arr, 75, axis=0),
                             color=c, alpha=0.12)

    axes[0].set_xlabel("时间 / s")
    axes[0].set_ylabel("加权覆盖率 C_w / %")
    axes[0].set_title("加权覆盖率（均值 + 四分位带）", fontsize=11.5)
    axes[0].set_ylim(0, 100)
    axes[1].set_xlabel("时间 / s")
    axes[1].set_ylabel("已确认人数")
    axes[1].set_title("救出人数随时间（AUC_c 就是这条曲线的面积）", fontsize=11.5)
    axes[1].set_ylim(0, 13)
    for ax in axes:
        ax.grid(alpha=0.25, ls="--")
    axes[1].legend(loc="lower right", fontsize=8.5, frameon=False, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_bars(rows, path):
    policies = list(dict.fromkeys([r["policy"] for r in rows]))
    fig, axes = plt.subplots(2, 2, figsize=(10.8, 7.2))
    specs = [
        ("auc_c", "AUC_c（平均已救人数）"),
        ("confirmed", "最终确认人数"),
        ("t_first", "首次确认时间 / s"),
        ("mission_time", "任务时长 / s"),
    ]
    for ax, (key, title) in zip(axes.ravel(), specs):
        vals, errs = [], []
        for pol in policies:
            v = np.array([r[key] for r in rows
                          if r["policy"] == pol and r[key] is not None], dtype=float)
            vals.append(v.mean() if len(v) else 0.0)
            errs.append(v.std() if len(v) else 0.0)
        x = np.arange(len(policies))
        ax.bar(x, vals, yerr=errs, capsize=3,
               color=[_color(i) for i in range(len(policies))])
        ax.set_xticks(x)
        ax.set_xticklabels([POLICY_LABEL.get(p, p) for p in policies],
                           rotation=15, fontsize=9)
        ax.set_title(title, fontsize=11)
        ax.grid(axis="y", alpha=0.25, ls="--")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_t90(rows, path):
    policies = list(dict.fromkeys([r["policy"] for r in rows]))
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    vals, errs, reached = [], [], []
    for pol in policies:
        v = np.array([r["t90_cw"] for r in rows
                      if r["policy"] == pol and r["t90_cw"] is not None], dtype=float)
        vals.append(v.mean() if len(v) else np.nan)
        errs.append(v.std() if len(v) else 0.0)
        reached.append(len(v))
    x = np.arange(len(policies))
    ax.bar(x, vals, yerr=errs, capsize=3,
           color=[_color(i) for i in range(len(policies))])
    n_per = len(rows) // max(1, len(policies))
    for i, n in enumerate(reached):
        ax.text(i, 20, f"{n}/{n_per}", ha="center", fontsize=8.5, color="white")
    ax.set_xticks(x)
    ax.set_xticklabels([POLICY_LABEL.get(p, p) for p in policies],
                       rotation=15, fontsize=9)
    ax.set_ylabel("T90（C_w 到 90%）/ s")
    ax.set_title("T90 只是里程碑，不是停止条件", fontsize=11.5)
    ax.grid(axis="y", alpha=0.25, ls="--")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# ---------------------------------------------------------------------- 动画


def make_gif(sim, path, max_frames=90):
    w = sim.world
    hist = sim.history
    stride = max(1, len(hist) // max_frames)
    frames = hist[::stride]
    nu = len(sim.uavs)

    fig, ax = plt.subplots(figsize=(6.2, 6.0))
    _scene(ax, sim, alpha_prior=0.45)
    cover = ax.imshow(np.full((w.n, w.n), np.nan), origin="lower",
                      extent=(0, w.size, 0, w.size), cmap="Greens",
                      vmin=0, vmax=1, alpha=0.45)
    lines = [ax.plot([], [], lw=0.8, color=_color(k))[0] for k in range(nu)]
    dots = ax.scatter([float("nan")] * nu, [float("nan")] * nu, s=26,
                      c=[_color(k) for k in range(nu)],
                      edgecolors="white", linewidths=0.6, zorder=8)
    title = ax.set_title("t = 0 s", fontsize=11)
    ax.set_xlim(0, w.size)
    ax.set_ylim(0, w.size)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])

    def update(i):
        h = frames[i]
        cover.set_data(np.where(h["covered"], 1.0, np.nan))
        for k in range(nu):
            xs = [f["uav_xy"][k][0] for f in frames[:i + 1]]
            ys = [f["uav_xy"][k][1] for f in frames[:i + 1]]
            lines[k].set_data(xs, ys)
        dots.set_offsets([frames[i]["uav_xy"][k] for k in range(nu)])
        title.set_text(f"t = {h['t']:.0f} s   C_w = {h['cw'] * 100:.0f}%   "
                       f"确认 {h['confirmed']}/{m_real(sim)}")
        return []

    anim = FuncAnimation(fig, update, frames=len(frames), interval=80, blit=False)
    anim.save(path, writer=PillowWriter(fps=12))
    plt.close(fig)


def make_grid_gif(sims, path, max_frames=48):
    """4×4 宫格：16 张地图同时跑。"""
    n = len(sims)
    cols = 4
    rows = (n + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(12.0, 3.0 * rows))
    axes = np.atleast_2d(axes)

    hist_list = [s.history for s in sims]
    m = min(len(h) for h in hist_list)
    idxs = np.linspace(0, m - 1, max_frames).astype(int)

    for sim, ax in zip(sims, axes.ravel()):
        w = sim.world
        _scene(ax, sim, alpha_prior=0.4)
        ax.set_xlim(0, w.size)
        ax.set_ylim(0, w.size)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(sim.terrain.shape_name, fontsize=9)

    covers, dots = [], []
    for sim, ax in zip(sims, axes.ravel()):
        w = sim.world
        cov = ax.imshow(np.full((w.n, w.n), np.nan), origin="lower",
                        extent=(0, w.size, 0, w.size), cmap="Greens",
                        vmin=0, vmax=1, alpha=0.45)
        covers.append(cov)
        d = ax.scatter([float("nan")] * len(sim.uavs),
                       [float("nan")] * len(sim.uavs), s=10,
                       c=[_color(k) for k in range(len(sim.uavs))],
                       edgecolors="white", linewidths=0.3, zorder=8)
        dots.append(d)

    title = fig.suptitle("16 张灾区同时搜索", fontsize=13)

    def update(i):
        t = idxs[i]
        for k, sim in enumerate(sims):
            h = hist_list[k][t]
            covers[k].set_data(np.where(h["covered"], 1.0, np.nan))
            dots[k].set_offsets(h["uav_xy"])
        title.set_text(f"16 张灾区同时搜索    t = {hist_list[0][t]['t']:.0f} s")
        return []

    anim = FuncAnimation(fig, update, frames=len(idxs), interval=120, blit=False)
    anim.save(path, writer=PillowWriter(fps=8))
    plt.close(fig)
