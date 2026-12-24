"""起飞时可观察的全队候选特征。位置只用距离和几何量表示。"""

import math
import numpy as np


def features(s, starts, team, name, parts):
    w = s.world
    mask = w.mask
    r, c = np.where(mask)
    area = len(r)
    labels = np.full(mask.size, -1, dtype=int)
    metrics = []
    exits = []
    centers = []
    # 路段间隔不超过一格。用粗网格中心线重入估计冗余，真实重叠由裁判结算。
    visited = set()
    own_again = shared = sample_count = 0
    size = 2 * w.grid
    for i, j, choice in team.assignments:
        a = starts[i]
        ids = parts[j]
        labels[ids] = i
        path = choice.plan.path
        pts = np.array([a.xy] + [p[:2] for p in path])
        vectors = np.diff(pts, axis=0)
        legs = np.linalg.norm(vectors, axis=1)
        heading = np.arctan2(vectors[:, 1], vectors[:, 0])
        angles = np.abs((np.diff(heading) + np.pi) % (2 * np.pi) - np.pi)
        turns = float(angles.sum())
        end = pts[-1]
        exits.append(end)
        xy = s.xy[ids]
        centers.append(xy.mean(0))
        spread = np.ptp(xy, axis=0) + w.grid
        sec = choice.plan.seconds
        home = s.return_energy_wh(*end)
        reserve = (
            a.uav.battery
            - s._reserve_wh(a.uav)
            - home
            - sec * s.cruise_power_w * s.service_safety_factor / 3600
        )
        hot = int(s.high_flat[ids].sum())
        metrics.append(
            dict(
                area=len(ids),
                fill=len(ids) * w.grid**2 / np.prod(spread),
                work=s.work[ids].sum(),
                smoke=w.smoke.ravel()[ids].mean(),
                hot_fraction=hot / len(ids),
                hot_time=choice.wait / max(1, hot),
                verification=s.pause_field[ids].sum(),
                prefix=float(choice.plan.mode == "hot"),
                entry=legs[0],
                sweep=legs[1:].sum(),
                turns=turns,
                turn_count=(angles > 0.7).sum(),
                waypoints=len(path),
                eta=sec,
                reserve=reserve,
                home_wh=home,
                last_leg=legs[-1],
                center_to_exit=np.linalg.norm(end - centers[-1]),
            )
        )
        steps = np.maximum(1, np.ceil(legs / w.grid).astype(int))
        idx = np.repeat(np.arange(len(steps)), steps)
        t = (np.arange(len(idx)) - np.repeat(steps.cumsum() - steps, steps)) / steps[
            idx
        ]
        bins = np.floor((pts[idx] + t[:, None] * vectors[idx]) / size).astype(int)
        code = bins[:, 0] * (w.n + 1) + bins[:, 1]
        code = code[np.r_[True, np.diff(code) != 0]]
        marks = set(code.tolist())
        sample_count += len(code)
        own_again += len(code) - len(marks)
        shared += len(visited & marks)
        visited.update(marks)
    m = labels.reshape(mask.shape)
    borders = []
    perimeter = 0
    padded = np.pad(m, 1, constant_values=-1)
    for x, y in ((padded[1:], padded[:-1]), (padded[:, 1:], padded[:, :-1])):
        changes = x != y
        perimeter += np.count_nonzero(changes & ((x < 0) | (y < 0)))
        touch = changes & (x >= 0) & (y >= 0)
        borders.extend(zip(x[touch], y[touch]))
    adjacency = np.zeros((len(starts), len(starts)))
    for i, j in borders:
        adjacency[i, j] += 1
        adjacency[j, i] += 1
    centers = np.array(centers)
    exits = np.array(exits)
    distances = np.linalg.norm(exits[:, None] - centers[None, :], axis=-1) / s.cruise
    eta = np.array([x["eta"] for x in metrics])
    work = np.array([x["work"] for x in metrics])
    slow = int(eta.argmax())
    second = np.sort(eta)[-2] if len(eta) > 1 else eta[0]
    np.fill_diagonal(distances, np.inf)
    assist = (eta[:, None] + distances).min(0)
    row = dict(
        rcb=int(name == "rcb"),
        balanced=int(name == "balanced"),
        pause=int(s.verify_pause),
        valid=area,
        aspect=(np.ptp(c) + 1) / (np.ptp(r) + 1),
        compact=area / ((np.ptp(r) + 1) * (np.ptp(c) + 1)),
        boundary=perimeter / math.sqrt(area),
        shape_turns=np.count_nonzero(np.diff(mask.astype(int), axis=1)) / len(mask),
        area_high_smoke=np.mean(s.radii[w.mask.ravel()] < w.grid * 2),
        forecast=team.finish,
        wait=team.mean,
        excess=max(0.0, team.mean - 240.0),
        gap=team.finish - second,
        load_gap=team.finish - eta.mean(),
        load_cv=eta.std() / eta.mean(),
        border_share=len(borders) / area,
        slow_border=adjacency[slow].sum(),
        slow_neighbors=(adjacency[slow] > 0).sum(),
        slow_help=assist[slow] - eta[slow],
        nearest_support=distances.min(1).mean(),
        late_support=np.mean(assist > eta),
        work_cv=work.std() / work.mean(),
        tail_proxy=team.finish - np.quantile(eta, 0.8),
        cross_proxy=shared / max(1, sample_count),
        repeat_proxy=own_again / max(1, sample_count),
    )
    for key in metrics[0]:
        values = np.array([x[key] for x in metrics])
        row[key + "_avg"] = values.mean()
        row[key + "_sd"] = values.std()
        row[key + "_slow"] = values[slow]
    row["min_reserve"] = min(x["reserve"] for x in metrics)
    row["max_wait"] = max(x["hot_time"] for x in metrics)
    return {k: round(float(v), 6) for k, v in row.items()}
