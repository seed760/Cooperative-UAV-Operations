# -*- coding: utf-8 -*-
"""答辩 PPT 新增图：不协作对照、块归属、甘特、事件轨迹、假点占比。"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

ROOT = Path(r"D:\xunihuanjing")
sys.path.insert(0, str(ROOT / "uav_swarm" / "src"))
from uavswarm.config import load_config  # noqa: E402
from uavswarm.sim import Simulation  # noqa: E402

OUT = ROOT / "docs" / "ppt_assets"
OUT.mkdir(parents=True, exist_ok=True)

_FONTS = {f.name for f in font_manager.fontManager.ttflist}
for c in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
    if c in _FONTS:
        plt.rcParams["font.sans-serif"] = [c]
        break
plt.rcParams["axes.unicode_minus"] = False

BLUE = "#3A5A7A"
GREEN = "#4E7A5E"
RED = "#B85450"
PALE = "#DCE4EE"


def plot_cover(sim, path, title):
    w = sim.world
    fig, ax = plt.subplots(figsize=(7.2, 6.4))
    prior = np.ma.masked_where(~w.mask, w.prior)
    ax.imshow(prior, origin="lower", extent=(0, w.size, 0, w.size),
              cmap="YlOrBr", alpha=0.65, vmax=w.prior[w.mask].max())
    cov = np.ma.masked_where(~w.covered, w.covered.astype(float))
    ax.imshow(cov, origin="lower", extent=(0, w.size, 0, w.size),
              cmap="Greens", vmin=0, vmax=1, alpha=0.55)
    from matplotlib.patches import Polygon
    ax.add_patch(Polygon(sim.terrain.polygon, closed=True, fill=False,
                         edgecolor="#263238", lw=1.2))
    for bx, by in sim.terrain.bases:
        ax.plot(bx, by, "^", ms=9, mfc="#1565c0", mec="white", mew=0.8)
    ax.set_xlim(0, w.size)
    ax.set_ylim(0, w.size)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title(title, fontsize=11, color=BLUE)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def ownership(sim, path):
    w = sim.world
    b = sim.blocks
    fig, ax = plt.subplots(figsize=(7.0, 6.2))
    prior = np.ma.masked_where(~w.mask, w.prior)
    ax.imshow(prior, origin="lower", extent=(0, w.size, 0, w.size),
              cmap="YlOrBr", alpha=0.40, vmax=w.prior[w.mask].max())
    cmap = plt.get_cmap("tab20")
    for k in range(len(sim.uavs)):
        ids = b.owner == k
        ax.scatter(b.xy[ids, 0], b.xy[ids, 1], s=6, color=cmap(k % 20),
                   alpha=0.9, linewidths=0)
    for u in sim.uavs:
        ax.plot(u.x, u.y, "o", ms=7, mfc="white", mec=cmap(u.uid % 20), mew=1.6)
    from matplotlib.patches import Polygon
    ax.add_patch(Polygon(sim.terrain.polygon, closed=True, fill=False,
                         edgecolor="#263238", lw=1.2))
    ax.set_xlim(0, w.size)
    ax.set_ylim(0, w.size)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("50 m 块按归属着色：同色为同一架无人机的区域", fontsize=10.5, color=BLUE)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def gantt(sim, path):
    hist = sim.history
    t = np.array([h["t"] for h in hist])
    states = [h["uav_state"] for h in hist]
    colors = {"SEARCH": "#8FA8C8", "VERIFY": "#C0504D", "BROADCAST": "#5B7F5B",
              "RTL": "#BDBDBD", "LANDED": "#7F7F7F", "CRASHED": "#333333"}
    fig, ax = plt.subplots(figsize=(9.6, 4.6))
    for k in range(len(sim.uavs)):
        seq = [s[k] for s in states]
        start = 0
        for i in range(1, len(t) + 1):
            if i == len(t) or seq[i] != seq[start]:
                ax.barh(k, t[i - 1] - t[start] if i < len(t) else t[-1] - t[start],
                        left=t[start], height=0.62,
                        color=colors.get(seq[start], "#AAAAAA"),
                        edgecolor="none")
                start = i
    ax.set_yticks(range(len(sim.uavs)))
    ax.set_yticklabels([f"UAV{k}" for k in range(len(sim.uavs))], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("时间 / s")
    ax.set_title("无人机状态时间线（蓝=搜索，红=核实，绿=广播，灰=返航）", fontsize=10.5)
    ax.set_xlim(0, t[-1])
    ax.grid(axis="x", alpha=0.2, ls="--")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def event_trails(sim, path):
    if not sim.world.confirm_times:
        return
    t0 = float(sim.world.confirm_times[0])
    cand = sim.world.confirmed[0]
    dt = sim.dt
    fig, ax = plt.subplots(figsize=(7.0, 6.2))
    w = sim.world
    prior = np.ma.masked_where(~w.mask, w.prior)
    ax.imshow(prior, origin="lower", extent=(0, w.size, 0, w.size),
              cmap="YlOrBr", alpha=0.35, vmax=w.prior[w.mask].max())
    lo, hi = max(0, t0 - 60), min(sim.t, t0 + 60)
    for u in sim.uavs:
        i0 = int(lo / dt)
        i1 = int(hi / dt)
        xs = [p[0] for p in u.traj[i0:i1]]
        ys = [p[1] for p in u.traj[i0:i1]]
        ax.plot(xs, ys, lw=1.0, color=plt.get_cmap("tab20")(u.uid % 20), alpha=0.85)
        if xs:
            ax.plot(xs[-1], ys[-1], "o", ms=4,
                    color=plt.get_cmap("tab20")(u.uid % 20))
    ax.plot(cand.x, cand.y, "*", ms=16, mfc=RED, mec="white", mew=0.8, zorder=9)
    ax.add_patch(plt.Circle((cand.x, cand.y), 180, fill=False, color=RED, lw=1.4, ls="--"))
    ax.set_xlim(cand.x - 900, cand.x + 900)
    ax.set_ylim(cand.y - 900, cand.y + 900)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("核实时（红圈）前后 60 s：各机轨迹与最后位置", fontsize=10.5, color=BLUE)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def fake_share(path, real_verified=11.3, fake=7.4):
    fig, ax = plt.subplots(figsize=(6.2, 2.4))
    ax.barh([0], [real_verified], color=GREEN, height=0.5, label="真人")
    ax.barh([0], [fake], left=[real_verified], color=RED, height=0.5, label="假点")
    ax.text(real_verified / 2, 0, f"{real_verified:.1f}", ha="center", va="center",
            color="white", fontsize=11)
    ax.text(real_verified + fake / 2, 0, f"{fake:.1f}", ha="center", va="center",
            color="white", fontsize=11)
    ax.set_yticks([])
    ax.set_xlabel("平均核实次数")
    ax.set_title("18.7 次核实中，7.4 次花在假点上（40%）", fontsize=10.5)
    ax.legend(loc="lower right", frameon=False, fontsize=8, ncol=2)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    cfg = load_config(str(ROOT / "uav_swarm" / "configs" / "platform.yaml"),
                      str(ROOT / "uav_swarm" / "configs" / "exp03_region.yaml"))
    v3 = Simulation(cfg, 1000, "region").run()
    no = Simulation(cfg, 1000, "raster").run()
    plot_cover(no, OUT / "no_coop_map.png", "不协作（固定条带）：种子 1000")
    plot_cover(v3, OUT / "v3_map.png", "V3（区域认领 + 补位）：种子 1000")
    ownership(v3, OUT / "ownership.png")
    gantt(v3, OUT / "gantt.png")
    event_trails(v3, OUT / "event_trails.png")
    fake_share(OUT / "fake_share.png")
    print("done")


if __name__ == "__main__":
    main()
