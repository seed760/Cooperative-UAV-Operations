# -*- coding: utf-8 -*-
"""路径规划：把区域切成竖条，每条生成"之"字形航线。"""

import math


def split_strips(n_uav, size):
    """把 [0, size] 均分成 n_uav 个竖条，返回 [(x0, x1), ...]。"""
    width = size / n_uav
    return [(i * width, (i + 1) * width) for i in range(n_uav)]


def lawnmower_strip(x0, x1, y0, y1, lane_spacing, margin):
    """在一条竖条内生成之字形航点。

    航线数 = ceil(条带宽度 / 航线间距)，再在条带内均匀铺开，
    保证最外侧航线离条带边界不超过 margin，且相邻航线方向相反。
    """
    width = (x1 - x0)
    n_lanes = max(1, int(math.ceil(width / lane_spacing)))
    lanes = [x0 + (i + 0.5) * width / n_lanes for i in range(n_lanes)]

    waypoints = []
    for i, lx in enumerate(lanes):
        if i % 2 == 0:
            waypoints.append((lx, y0 + margin))
            waypoints.append((lx, y1 - margin))
        else:
            waypoints.append((lx, y1 - margin))
            waypoints.append((lx, y0 + margin))
    return waypoints
