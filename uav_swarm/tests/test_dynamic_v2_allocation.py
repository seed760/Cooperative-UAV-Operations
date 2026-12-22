# -*- coding: utf-8 -*-
"""dynamic_v2 独立全局分配器的确定性微型单元测试。

不依赖随机仿真：直接构造 2–3 架 UAV / 2–3 个工作区的成本矩阵与
分层目标边，验证全队匹配优于逐架贪心、安全不可行边、不重复分配、
三层字典序目标、K 前沿和确定性。
"""

import unittest
from pathlib import Path
import sys

UAV_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = UAV_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from uavswarm.allocation import (  # noqa: E402
    Edge, RegionSpec, greedy_sequential_matching, pareto_frontier,
    solve_allocation, solve_min_cost_max_matching,
)


class TestDynamicV2Allocation(unittest.TestCase):
    def test_global_matching_beats_row_greedy_2x2(self):
        # 逐架贪心：u0 先拿 r0=1，u1 被迫拿 r1=100，总代价 101；
        # 全队联合最优：u0->r1=2、u1->r0=2，总代价 4。
        costs = [[1.0, 2.0], [2.0, 100.0]]
        g_matched, g_cost, g_n = greedy_sequential_matching(costs)
        o_matched, o_cost, o_n = solve_min_cost_max_matching(costs)
        self.assertEqual(g_n, 2)
        self.assertEqual(o_n, 2)
        self.assertEqual(g_matched, [(0, 0, 1.0), (1, 1, 100.0)])
        self.assertAlmostEqual(g_cost, 101.0)
        self.assertEqual(o_matched, [(0, 1, 2.0), (1, 0, 2.0)])
        self.assertAlmostEqual(o_cost, 4.0)
        self.assertLess(o_cost, g_cost)

    def test_global_matching_beats_row_greedy_3x3(self):
        # u0 贪心先拿 r0=1，导致 u1 只能拿 r1=100（r2 也 100），
        # u2 拿 r2=1，总代价 102；最优为 u0->r1=2、u1->r0=2、u2->r2=1。
        costs = [
            [1.0, 2.0, 100.0],
            [2.0, 100.0, 100.0],
            [100.0, 100.0, 1.0],
        ]
        _, g_cost, g_n = greedy_sequential_matching(costs)
        o_matched, o_cost, o_n = solve_min_cost_max_matching(costs)
        self.assertEqual((g_n, o_n), (3, 3))
        self.assertAlmostEqual(g_cost, 102.0)
        self.assertAlmostEqual(o_cost, 5.0)
        self.assertEqual(o_matched,
                         [(0, 1, 2.0), (1, 0, 2.0), (2, 2, 1.0)])
        self.assertLess(o_cost, g_cost)

    def test_lexicographic_first_maximizes_total_work(self):
        # A=10 只能被 u1 做且负载 100；B=6 只能 u0 负载 10；
        # C=6 只能 u1 负载 10（与 A 争同一架 u1）。
        # A+B 总工作 16 > B+C 总工作 12，所以第一层必须选 A+B，
        # 即使其最大预计负载 100 比 B+C 的 10 差。
        regions = [RegionSpec("A", 10.0), RegionSpec("B", 6.0),
                   RegionSpec("C", 6.0)]
        edges = {
            (1, 0): Edge(True, 100.0, 1.0),
            (0, 1): Edge(True, 10.0, 1.0),
            (1, 2): Edge(True, 10.0, 1.0),
        }
        res = solve_allocation(["u0", "u1"], regions, edges)
        self.assertEqual(len(res.matched), 2)
        chosen = {regions[j].rid for _, j, _ in res.matched}
        self.assertEqual(chosen, {"A", "B"})
        self.assertAlmostEqual(res.total_weight, 16.0)
        self.assertAlmostEqual(res.max_load_s, 100.0)

    def test_lexicographic_second_minimizes_bottleneck_before_secondary(self):
        # 两种匹配都覆盖 A+B（总工作 20），且总副代价低的是 diag=2，
        # 但其最大预计负载是 100；offdiag 副代价 4 但最大负载仅 10。
        # 第二层应先压低瓶颈，选 offdiag。
        regions = [RegionSpec("A", 10.0), RegionSpec("B", 10.0)]
        edges = {
            (0, 0): Edge(True, 100.0, 1.0),
            (0, 1): Edge(True, 10.0, 2.0),
            (1, 0): Edge(True, 10.0, 2.0),
            (1, 1): Edge(True, 100.0, 1.0),
        }
        res = solve_allocation(["u0", "u1"], regions, edges)
        self.assertAlmostEqual(res.total_weight, 20.0)
        self.assertAlmostEqual(res.max_load_s, 10.0)
        self.assertEqual([(i, j) for i, j, _ in res.matched],
                         [(0, 1), (1, 0)])
        self.assertAlmostEqual(res.total_secondary, 4.0)

    def test_lexicographic_third_minimizes_secondary_within_ties(self):
        regions = [RegionSpec("A", 10.0), RegionSpec("B", 10.0)]
        edges = {
            (0, 0): Edge(True, 10.0, 1.0),
            (0, 1): Edge(True, 10.0, 5.0),
            (1, 0): Edge(True, 10.0, 5.0),
            (1, 1): Edge(True, 10.0, 1.0),
        }
        res = solve_allocation(["u0", "u1"], regions, edges)
        self.assertAlmostEqual(res.total_weight, 20.0)
        self.assertAlmostEqual(res.max_load_s, 10.0)
        self.assertEqual([(i, j) for i, j, _ in res.matched],
                         [(0, 0), (1, 1)])
        self.assertAlmostEqual(res.total_secondary, 2.0)

    def test_safety_infeasible_edges_never_selected(self):
        regions = [RegionSpec("A", 100.0), RegionSpec("B", 1.0)]
        edges = {
            # u0->A 载荷/副代价都最好但安全不可行，绝不能选。
            (0, 0): Edge(False, 1.0, 0.0),
            (1, 0): Edge(True, 50.0, 1.0),
            (0, 1): Edge(True, 10.0, 1.0),
            (1, 1): Edge(True, 10.0, 1.0),
        }
        res = solve_allocation(["u0", "u1"], regions, edges)
        for i, j, edge in res.matched:
            self.assertTrue(edge.feasible)
            self.assertNotEqual((i, j), (0, 0))
        self.assertEqual([(i, j) for i, j, _ in res.matched],
                         [(0, 1), (1, 0)])
        # 全部边都不可行时返回空匹配，不强行分配
        bad = {(0, 0): Edge(False, 1.0, 0.0),
               (1, 0): Edge(False, 2.0, 0.0)}
        empty = solve_allocation(
            ["u0", "u1"], [RegionSpec("A", 100.0)], bad)
        self.assertEqual(empty.matched, [])
        self.assertEqual(empty.unmatched_uavs, [0, 1])
        self.assertEqual(empty.unmatched_regions, [0])

    def test_no_duplicate_uav_or_region_and_k_cap(self):
        regions = [RegionSpec("R0", 10.0), RegionSpec("R1", 9.0),
                   RegionSpec("R2", 8.0)]
        uavs = ["u0", "u1", "u2"]
        edges = {}
        for i in range(3):
            for j in range(3):
                edges[(i, j)] = Edge(True, 10.0 + 5.0 * i + j, 1.0)
        for cap in (1, 2, 3):
            res = solve_allocation(uavs, regions, edges, max_edges=cap)
            self.assertLessEqual(len(res.matched), cap)
            us = [i for i, _, _ in res.matched]
            rs = [j for _, j, _ in res.matched]
            self.assertEqual(len(us), len(set(us)))
            self.assertEqual(len(rs), len(set(rs)))
            all_u = sorted(us + res.unmatched_uavs)
            all_r = sorted(rs + res.unmatched_regions)
            self.assertEqual(all_u, [0, 1, 2])
            self.assertEqual(all_r, [0, 1, 2])
        full = solve_allocation(uavs, regions, edges)
        self.assertEqual(len(full.matched), 3)

    def test_pareto_frontier_explicit_k_tradeoff(self):
        regions = [RegionSpec("R0", 10.0), RegionSpec("R1", 6.0),
                   RegionSpec("R2", 6.0)]
        edges = {}
        for i in range(3):
            edges[(i, 0)] = Edge(True, 30.0 + i, 1.0)
            edges[(i, 1)] = Edge(True, 40.0 + i, 1.0)
            edges[(i, 2)] = Edge(True, 20.0 + i, 1.0)
        front = pareto_frontier(["u0", "u1", "u2"], regions, edges,
                                k_values=[1, 2, 3])
        self.assertEqual([row["k"] for row in front], [1, 2, 3])
        self.assertEqual([row["matched_count"] for row in front], [1, 2, 3])
        self.assertEqual([row["total_work"] for row in front],
                         [10.0, 16.0, 22.0])
        # 每个 K 的预计完工时间与工作价值都显式给出，不做隐藏加权合并
        for row in front:
            self.assertIn("predicted_makespan_s", row)
            self.assertIn("total_work", row)
            self.assertEqual(len(row["assignments"]), row["matched_count"])
            self.assertLessEqual(row["matched_count"], row["k"])

    def test_solver_deterministic_independent_of_edge_order(self):
        regions = [RegionSpec("A", 10.0), RegionSpec("B", 9.0),
                   RegionSpec("C", 8.0)]
        items = []
        for i in range(3):
            for j in range(3):
                items.append(
                    ((i, j), Edge(True, 10.0 + 3 * i + j,
                                  0.5 if i != j else 0.0)))
        edges1 = dict(items)
        edges2 = dict(reversed(items))
        r1 = solve_allocation(["u0", "u1", "u2"], regions, edges1)
        r2 = solve_allocation(["u0", "u1", "u2"], regions, edges2)
        self.assertEqual([(i, j) for i, j, _ in r1.matched],
                         [(i, j) for i, j, _ in r2.matched])
        self.assertAlmostEqual(r1.total_weight, r2.total_weight)
        self.assertAlmostEqual(r1.max_load_s, r2.max_load_s)
        self.assertAlmostEqual(r1.total_secondary, r2.total_secondary)


if __name__ == "__main__":
    unittest.main()
