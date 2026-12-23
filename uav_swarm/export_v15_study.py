"""复跑 U 形 2003 的加烟停机配对，核对完整指标后导出两条可回看的轨迹。"""
import json

from export_case_study import CaseRecorder
from run_v14_comparison import build
from run_v15_comparison import ROOT, OUT, Simulation, config


def main():
    runs = {}
    for version, file in [
        ("v1.4.0", ROOT / "experiments/exp07_paired/runs_v14.json"),
        ("v1.5.0", OUT / "runs_v15.json"),
    ]:
        dataset = json.loads(file.read_bytes())
        pair, = (p for p in dataset["pairs"] if p["seed"] == 2003 and p["fleet"] == 9
                 and p["smoke"] and p["pause"])
        cfg, policy = (build(version, 9, True, True) if version == "v1.4.0"
                       else (config(9, True, True), "dynamic_v5"))
        rec = CaseRecorder()
        sim = Simulation(cfg, 2003, policy, shape_index=3, recorder=rec).run()
        expected = {k: v for k, v in pair["result"].items() if k != "coordination"}
        if rec.result != expected or rec.digest != pair["digest"]:
            raise ValueError(f"{version} 与正式指标不一致")
        run = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
        run.update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full)
        run["relays"] = getattr(sim.scheduler, "relay_log", [])
        for event in run["relays"]:
            if not any(e["type"] == "handoff" and all(
                    e[k] == event[k] for k in ("task_id", "t_s", "from_uav_id", "to_uav_id"))
                    for e in sim.events):
                raise ValueError("接力轨迹与实际事件不符")
        runs[version] = run
        print(version, rec.t95, rec.t_full, rec.t_home, len(run["relays"]))
    study = dict(n=sim.world.n, grid=sim.world.grid, dt=sim.dt, valid=rec.valid_ids.tolist(),
                 digest=rec.digest, runs=runs)
    (OUT / "u2003_pause.json").write_text(json.dumps(study, separators=(",", ":")) + "\n",
                                         encoding="utf-8")


if __name__ == "__main__":
    main()
