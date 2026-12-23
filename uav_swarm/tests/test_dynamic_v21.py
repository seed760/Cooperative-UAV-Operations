"""验证返航特征、目标冲突处理、数据隔离与版本兼容性。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as Obj

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from run_v21_data import ROOT, create, read, scenarios
from run_v21_comparison import cases, compare, init
from uavswarm.dynamic_v21 import home_profile
from uavswarm.home_model import MODEL, pick, load_model
from uavswarm.config import load_config
from uavswarm.replay import export_replay


class TestReturnLearning(unittest.TestCase):
    def test_late_returner_is_not_last_searcher(self):
        # 0 号飞往近处的基地。1 号已返航，仍要 80 秒。落地的 2 号不参与。
        world = Obj(nearest_base=lambda x,y:(1000 if x>500 else 0,0))
        sim = Obj(world=world,uavs=[
            Obj(uid=0,state="SEARCH",cruise=10),
            Obj(uid=1,state="RTL",x=0,y=800,cruise=10),
            Obj(uid=2,state="LANDED",x=0,y=9000,cruise=10)])
        scheduler = Obj(_forecast=lambda u:Obj(xy=(950,0),delay=60))
        profile = home_profile(scheduler,sim,{0:60},())
        self.assertEqual(profile["search_leg"],5)
        self.assertEqual(profile["home"],80)
        self.assertEqual(profile["home_gap"],15)
        self.assertEqual(profile["home_tail"],20)

    def test_exits_are_action_specific(self):
        sim = Obj(world=Obj(nearest_base=lambda x,y:(0,0)),
                  uavs=[Obj(uid=i,state="SEARCH",cruise=10) for i in (0,1)])
        tx = Obj(helper=1,keep_plan=Obj(seconds=10,path=[(30,40)]),
                 help_plan=Obj(seconds=8,path=[(0,100)]))
        profile = home_profile(None,sim,{0:30,1:0},[Obj(owner=0,tx=tx)])
        self.assertEqual(profile["home"],18)
        self.assertEqual(profile["changed_leg"],15)
        self.assertEqual(profile["home_changed"],1)

    def test_guard_rejects_slow_return(self):
        rule = dict(guard=True,discount=0.,margin=0.,tolerance=2.)
        scores = dict(bad=dict(full=12,home=-1,full_sd=0,home_sd=0),
                      late=dict(full=-3,home=30,full_sd=0,home_sd=0),
                      good=dict(full=-2,home=9,full_sd=0,home_sd=0))
        self.assertEqual(pick(scores,rule),"good")
        self.assertEqual(pick(scores,dict(rule,guard=False)),"bad")
        scores.pop("good")
        self.assertEqual(pick(scores,rule),"base")
        self.assertEqual(pick({},rule),"base")

    def test_split_and_training_boundary(self):
        all_seeds = [{p["seed"] for p in scenarios(k)} for k in ("train","validation","test")]
        all_seeds.append({p["seed"] for p in cases()})
        self.assertEqual(len(set.union(*all_seeds)),sum(map(len,all_seeds)))
        with self.assertRaises(ValueError):
            read("test")
        model = load_model({})
        row = read("validation")[0]["rows"][0]["x"]
        self.assertEqual(len(row),63)
        self.assertEqual(set(row),set(model.home.model["columns"]))
        self.assertEqual(model.choose({"hold":dict(row,fleet=6)})[0],"base")
        self.assertEqual(model.choose({"hold":dict(row,delta_home=float("nan"))})[0],"base")

    def test_frozen_v20_and_unsupported_fleet(self):
        p = dict(seed=53000,shape=0,fleet=9,pause=True,smoke=False)
        previous = init(p,"v20",MODEL).run()
        self.assertEqual((previous.recorder.t_full,previous.recorder.t_home),(1526,1790))
        p["fleet"] = 6
        a = init(p,"v19",MODEL).run()
        b = create(p,"learned").run()
        self.assertEqual(a.recorder.result,b.recorder.result)
        self.assertEqual(a.scheduler.relay_log,b.scheduler.relay_log)

    def test_pair_missing_is_not_a_win(self):
        rows = [dict(seed=1,runs=dict(a=dict(full=None,home=90),b=dict(full=40,home=80))),
                dict(seed=2,runs=dict(a=dict(full=45,home=90),b=dict(full=40,home=None)))]
        self.assertEqual(compare(rows,"a","b","full")["n"],1)
        self.assertEqual(compare(rows,"a","b","home"),dict(n=0))

    def test_replay(self):
        cfg = load_config(ROOT/"configs/platform.yaml",ROOT/"configs/exp15_dynamic_v21.yaml")
        cfg["sim"]["max_time_s"] = 30
        payload,_ = export_replay(cfg,2004,"dynamic_v21",shape_index=4)
        self.assertEqual(payload["algorithm"],"dynamic_v21")
        self.assertIn("duplicate_visits",payload["metrics"])
        self.assertIsNone(payload["metrics"]["t_full"])
