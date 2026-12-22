# -*- coding: utf-8 -*-
"""把一局仿真渲染成 MP4。

两种模式：
- overview：整场压缩到 60 秒，看整体推进；
- event   ：围绕"第一次确认真人"的 4 分钟，慢放，看队友怎么补位。
"""

import matplotlib

matplotlib.use("Agg")

import imageio
import matplotlib.pyplot as plt
import numpy as np

from . import viz

_FFMPEG = None


def _writer(path, fps):
    return imageio.get_writer(path, fps=fps, codec="libx264", quality=7,
                              macro_block_size=1, ffmpeg_log_level="error")


def make_video(sim, path, mode="overview", fps=20, duration_s=60, dpi=110):
    w = sim.world
    hist = sim.history
    hist_t = np.array([h["t"] for h in hist], dtype=float)
    total_t = float(hist_t[-1])

    event = None
    if mode == "event" and sim.world.confirm_times:
        t0 = float(sim.world.confirm_times[0])
        c0 = sim.world.confirmed[0]
        start = max(0.0, t0 - 100.0)
        end = min(total_t, t0 + 140.0)
        event = (c0.x, c0.y, c0.by, start, end, t0)
    else:
        start, end = 0.0, total_t

    frames = max(2, int(fps * duration_s))
    times = np.linspace(start, end, frames)

    fig, ax = plt.subplots(figsize=(8.2, 7.4), dpi=dpi)
    viz._scene(ax, sim, alpha_prior=0.5)
    cover = ax.imshow(np.full((w.n, w.n), np.nan), origin="lower",
                      extent=(0, w.size, 0, w.size), cmap="Greens",
                      vmin=0, vmax=1, alpha=0.4)
    nu = len(sim.uavs)
    lines = [ax.plot([], [], lw=0.8, color=viz._color(k), alpha=0.85)[0]
             for k in range(nu)]
    dots = ax.scatter([float("nan")] * nu, [float("nan")] * nu, s=30,
                      c=[viz._color(k) for k in range(nu)],
                      edgecolors="white", linewidths=0.6, zorder=9)
    title = ax.set_title("", fontsize=11)
    circle = None
    if event:
        circle = plt.Circle((event[0], event[1]), 140, fill=False,
                            color="#c62828", lw=2.0, alpha=0.0, zorder=10)
        ax.add_patch(circle)

    ax.set_xlim(0, w.size)
    ax.set_ylim(0, w.size)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    fig.tight_layout()

    writer = _writer(path, fps)
    try:
        for t in times:
            hi = min(int(np.searchsorted(hist_t, t)), len(hist) - 1)
            h = hist[hi]
            cover.set_data(np.where(h["covered"], 1.0, np.nan))

            step = max(0, min(int(t / sim.dt), len(sim.uavs[0].traj) - 1))
            for k, u in enumerate(sim.uavs):
                i2 = min(step, len(u.traj) - 1)
                xs = [p[0] for p in u.traj[:i2 + 1]]
                ys = [p[1] for p in u.traj[:i2 + 1]]
                lines[k].set_data(xs, ys)
            dots.set_offsets(h["uav_xy"])

            txt = f"t = {t:4.0f} s    C_w = {h['cw'] * 100:3.0f}%    确认 {h['confirmed']}/{viz.m_real(sim)}"
            if event:
                if event[3] <= t <= event[4]:
                    txt += f"    UAV{event[2]} 核实中"
                if circle is not None:
                    circle.set_alpha(0.85 if event[3] <= t <= event[4] + 30 else 0.0)
            title.set_text(txt)

            fig.canvas.draw()
            frame = np.asarray(fig.canvas.buffer_rgba())[:, :, :3]
            writer.append_data(frame)
    finally:
        writer.close()
        plt.close(fig)
