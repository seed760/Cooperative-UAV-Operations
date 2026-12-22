# -*- coding: utf-8 -*-
"""生成答辩 PPT 需要的示意图。"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager

ROOT = Path(r"D:\xunihuanjing")
sys.path.insert(0, str(ROOT / "uav_swarm" / "src"))
from uavswarm import shapes  # noqa: E402

OUT = ROOT / "docs" / "ppt_assets"
OUT.mkdir(parents=True, exist_ok=True)

_FONTS = {f.name for f in font_manager.fontManager.ttflist}
for c in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC"):
    if c in _FONTS:
        plt.rcParams["font.sans-serif"] = [c]
        break
plt.rcParams["axes.unicode_minus"] = False

BLUE = "#3A5A7A"


def shape_gallery():
    names = [n for n, _ in shapes._SHAPES]
    fig, axes = plt.subplots(4, 4, figsize=(9.6, 8.2))
    for k, ax in enumerate(axes.ravel()):
        name, fn = shapes._SHAPES[k]
        p = shapes._norm(fn())
        ax.fill(p[:, 0], p[:, 1], color="#DCE4EE", ec=BLUE, lw=1.4)
        ax.set_xlim(-0.05, 1.05)
        ax.set_ylim(-0.05, 1.05)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_title(f"{k:02d}  {name}", fontsize=8.5, color="#333333")
    fig.tight_layout()
    fig.savefig(OUT / "shape_gallery.png", dpi=170)
    plt.close(fig)


def verify_curve():
    s = np.linspace(0, 1, 400)
    t = 8 + 44 * np.exp(-((s - 0.5) ** 2) / (2 * 0.18 ** 2))
    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    ax.plot(s, t, lw=2.4, color=BLUE)
    ax.fill_between(s, t, color=BLUE, alpha=0.10)
    for x in (0.1, 0.3, 0.5, 0.7, 0.9):
        y = 8 + 44 * np.exp(-((x - 0.5) ** 2) / (2 * 0.18 ** 2))
        ax.plot([x], [y], "o", color="#C0504D", ms=5)
        ax.annotate(f"{y:.0f} s", (x, y), textcoords="offset points",
                    xytext=(6, 8), fontsize=9, color="#555555")
    ax.set_xlabel("嫌疑分 s（检测器输出）")
    ax.set_ylabel("核实耗时 / s")
    ax.set_title("核实时间函数：两头快、中间慢", fontsize=12, color=BLUE)
    ax.grid(alpha=0.25, ls="--")
    fig.tight_layout()
    fig.savefig(OUT / "verify_curve.png", dpi=170)
    plt.close(fig)


def auc_example():
    t = np.arange(0, 2100, 5)
    a = np.where(t < 900, 12 * t / 900, 12.0)
    b = np.where(t < 1400, 12 * t / 1400, 12.0)
    c = np.where(t < 1500, 10 * t / 1500, 10.0)
    fig, ax = plt.subplots(figsize=(8.8, 4.2))
    ax.plot(t, a, lw=2.4, color=BLUE, label="A：900 s 救完 12 人（AUC≈9.9）")
    ax.fill_between(t, a, color=BLUE, alpha=0.12)
    ax.plot(t, b, lw=1.8, color="#C0504D", ls="--", label="B：1400 s 救完 12 人（AUC≈6.0）")
    ax.plot(t, c, lw=1.8, color="#7F9E7F", ls=":", label="C：1500 s 只救到 10 人（AUC≈5.0）")
    ax.set_xlabel("任务时间 / s")
    ax.set_ylabel("累计确认人数")
    ax.set_ylim(0, 13)
    ax.set_title("AUC_c：曲线下的面积，就是“平均已救人数”", fontsize=12, color=BLUE)
    ax.grid(alpha=0.25, ls="--")
    ax.legend(fontsize=8.5, frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(OUT / "auc_example.png", dpi=170)
    plt.close(fig)


def event_frame():
    import imageio.v3 as iio
    src = ROOT / "uav_swarm" / "experiments" / "exp03_region" / "videos" / "event_slow.mp4"
    if not src.exists():
        return
    frames = iio.imread(src, plugin="pyav")
    idx = int(len(frames) * 0.5)
    iio.imwrite(OUT / "event_frame.png", frames[idx])


if __name__ == "__main__":
    shape_gallery()
    verify_curve()
    auc_example()
    try:
        event_frame()
    except Exception as exc:
        print("event frame skipped:", exc)
    print("assets:", [p.name for p in OUT.glob("*.png")])
