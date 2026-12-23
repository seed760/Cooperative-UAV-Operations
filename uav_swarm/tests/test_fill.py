"""实验 11 与原仿真、精确参照和存档的一致性。"""
from itertools import permutations
from math import dist
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from run_v17_lab import artificial, config, Simulation, Region
from uavswarm.fill import (baseline, discrete_reference, evaluate, fly, rotated,
                           shortlist, split_regions)
from uavswarm.survey import length
from uavswarm.world import World


class TestFill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = [z for _, z in artificial()]

    def test_reference_agrees_with_exhaustive_search(self):
        z = self.cases[5]
        z = Region(z.cfg,z.cells[[0,1,2,4,5,6]],z.smoke,z.start,z.heading,z.speed,z.goal)
        # 不借用 DP 的位掩码或访问顺序，穷举所有不重复访问的路径。
        def paths():
            for k in range(1,len(z.cells)+1):
                for order in permutations(list(z.xy),k):
                    if all(any(dist(a,b)<=z.radius(*b) for b in order) for a in z.xy):
                        yield length([z.start,*order,z.goal])
        ref = discrete_reference(z)
        self.assertAlmostEqual(ref["exact"],min(paths()))
        self.assertLessEqual(ref["exact"],ref["greedy"])
        with self.assertRaises(ValueError):
            discrete_reference(self.cases[0])

    def test_diagonal_reaches_lower_bound(self):
        z = self.cases[0]
        best = min(fly(z,p).total for p in rotated(z))
        self.assertAlmostEqual(best,dist(z.start,z.goal))
        self.assertGreater(min(fly(z,p).total for p in baseline(z)),best+300)

    def test_concavity_and_partition_conservation(self):
        for i,z in enumerate(self.cases):
            parts = list(split_regions(z))
            np.testing.assert_array_equal(np.sort(np.concatenate(parts)),z.cells)
            if i in (2,3):
                self.assertGreater(len(parts),1)

    def test_all_candidates_against_world_in_smoke(self):
        z = self.cases[-1]
        mask = np.zeros_like(z.smoke,dtype=bool)
        mask.ravel()[z.cells] = True
        w = World(SimpleNamespace(grid=z.grid,n=z.n,size=z.grid*z.n,mask=mask,
                  prior=mask.astype(float),smoke=z.smoke,bases=[],candidates=[]),z.cfg)
        flights,_ = evaluate(z)
        self.assertTrue(any(f.cleanup>0 for f in flights))
        for f in flights:
            w.covered.fill(False)
            first = np.zeros(z.n*z.n,dtype=int)
            for i,(x,y,r) in enumerate(f.track[1:],1):
                self.assertAlmostEqual(w.r_eff(x,y),r)
                _,ids = w.mark_covered(SimpleNamespace(x=x,y=y))
                first[ids] = i
            np.testing.assert_array_equal(first[z.cells],f.first)
            self.assertTrue(np.all(f.first>0))
            self.assertAlmostEqual(length(f.track),f.meters)
            self.assertAlmostEqual(f.total,f.meters+dist(f.exit,z.goal))
        choices = shortlist(flights)
        self.assertEqual(choices[0].total,min(f.total for f in flights))
        self.assertTrue(all(dist(a.exit,b.exit)>=20 for a,b in permutations(choices,2)))

    def test_baseline_matches_scheduler_candidates(self):
        cfg,policy = config(9,True,True)
        sim = Simulation(cfg,2003,policy,shape_index=3)
        s,u = sim.scheduler,sim.uavs[0]
        cells = np.array(sorted(s.tasks[s.active_task[0]].cells))
        for ids in (cells,cells[:15]):
            z = Region(cfg,ids,sim.world.smoke,(u.x,u.y),u.heading,u.v,(0.,0.))
            opts = s._routes(SimpleNamespace(xy=z.start),s._paths(ids))
            self.assertEqual(set(baseline(z)),{p for p,_ in opts})

    def test_empty_and_duplicate_inputs(self):
        z = self.cases[0]
        for ids in ([],[1,1],[-1],[z.n*z.n]):
            with self.assertRaises(ValueError):
                Region(z.cfg,ids,z.smoke,z.start,z.heading,z.speed,z.goal)
