# -*- coding: utf-8 -*-
"""16 张手工灾区形状。

训练用前 12 张，测试用后 4 张（C 环节用得上）。
每张形状都是归一化到 [0,1] 的简单多边形，使用时按目标面积缩放、随机旋转/翻转。
"""

import numpy as np


def _norm(pts):
    p = np.asarray(pts, dtype=float)
    lo = p.min(axis=0)
    hi = p.max(axis=0)
    p = (p - lo) / np.maximum(hi - lo, 1e-9)
    return p


def rect():
    return [(0, 0), (1, 0), (1, 1), (0, 1)]


def l_shape():
    return [(0, 0), (0.55, 0), (0.55, 0.45), (1, 0.45), (1, 1), (0, 1)]


def t_shape():
    return [(0.35, 0), (0.65, 0), (0.65, 0.55), (1, 0.55), (1, 1),
            (0, 1), (0, 0.55), (0.35, 0.55)]


def u_shape():
    return [(0, 0), (0.3, 0), (0.3, 0.7), (0.7, 0.7), (0.7, 0),
            (1, 0), (1, 1), (0.7, 1), (0.7, 0.85), (0.3, 0.85),
            (0.3, 1), (0, 1)]


def cross():
    return [(0.35, 0), (0.65, 0), (0.65, 0.35), (1, 0.35), (1, 0.65),
            (0.65, 0.65), (0.65, 1), (0.35, 1), (0.35, 0.65),
            (0, 0.65), (0, 0.35), (0.35, 0.35)]


def dumbbell():
    return [(0, 0), (0.3, 0), (0.3, 0.35), (0.7, 0.35), (0.7, 0),
            (1, 0), (1, 1), (0.7, 1), (0.7, 0.65), (0.3, 0.65),
            (0.3, 1), (0, 1)]


def wedge():
    return [(0, 0), (1, 0.12), (1, 0.88), (0, 0.62), (0.18, 0.3)]


def star():
    pts = []
    for i in range(10):
        ang = -np.pi / 2 + i * np.pi / 5
        r = 1.0 if i % 2 == 0 else 0.45
        pts.append((0.5 + 0.5 * r * np.cos(ang), 0.5 + 0.5 * r * np.sin(ang)))
    return pts


def boot():
    return [(0, 0), (0.5, 0), (0.5, 0.45), (0.78, 0.5), (1, 0.8),
            (1, 1), (0, 1)]


def coastal():
    return [(0, 0), (1, 0), (1, 0.42), (0.82, 0.55), (0.62, 0.48),
            (0.42, 0.6), (0.2, 0.52), (0, 0.64)]


def valley():
    return [(0, 0), (1, 0), (1, 0.35), (0.62, 0.42), (0.55, 0.95),
            (0.38, 0.95), (0.34, 0.42), (0, 0.35)]


def two_lobes():
    return [(0, 0.2), (0.15, 0), (0.35, 0.05), (0.45, 0.3), (0.55, 0.3),
            (0.65, 0.05), (0.85, 0), (1, 0.2), (1, 0.8), (0.85, 1),
            (0.65, 0.95), (0.55, 0.7), (0.45, 0.7), (0.35, 0.95),
            (0.15, 1), (0, 0.8)]


def c_shape():
    return [(0, 0), (0.72, 0), (0.72, 0.3), (0.32, 0.3), (0.32, 0.7),
            (0.72, 0.7), (0.72, 1), (0, 1)]


def arrow():
    return [(0, 0.32), (0.58, 0.32), (0.58, 0.08), (1, 0.5),
            (0.58, 0.92), (0.58, 0.68), (0, 0.68)]


def blob():
    ang = np.linspace(0, 2 * np.pi, 9, endpoint=False)
    r = np.array([1.0, 0.88, 1.06, 0.92, 1.08, 0.9, 1.02, 0.86, 0.98])
    return [(0.5 + 0.5 * r[i] * np.cos(ang[i]),
             0.5 + 0.5 * r[i] * np.sin(ang[i])) for i in range(len(ang))]


_SHAPES = [
    ("rect", rect), ("L", l_shape), ("T", t_shape), ("U", u_shape),
    ("cross", cross), ("dumbbell", dumbbell), ("wedge", wedge), ("star", star),
    ("boot", boot), ("coastal", coastal), ("valley", valley),
    ("two_lobes", two_lobes), ("C", c_shape), ("arrow", arrow),
    ("blob", blob), ("rect2", rect),
]


def shape_at(index, target_area, rng):
    """取第 index 张形状，缩放到 target_area，随机旋转/翻转，移到正坐标。"""
    name, fn = _SHAPES[index % len(_SHAPES)]
    pts = _norm(fn())

    # 随机旋转 0/90/180/270，随机翻转
    k = int(rng.integers(0, 4))
    for _ in range(k):
        pts = np.column_stack([-pts[:, 1], pts[:, 0]])
    if rng.random() < 0.5:
        pts = np.column_stack([-pts[:, 0], pts[:, 1]])
    pts = _norm(pts)

    # 面积缩放（鞋带公式）
    x, y = pts[:, 0], pts[:, 1]
    area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
    pts = pts * np.sqrt(target_area / max(area, 1e-9))
    pts = pts - pts.min(axis=0) + 50.0
    return name, pts
