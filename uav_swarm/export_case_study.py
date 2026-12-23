"""复跑 Exp07 的 U 形案例，导出各格首次命中和重叠时间、逐步搜索轨迹。"""
import json

import numpy as np

from run_comparison import ROOT, VERSIONS, comparison_config, ComparisonRecorder, Simulation


class CaseRecorder(ComparisonRecorder):
    def start(self, sim):
        super().start(sim)
        self.valid_ids = np.flatnonzero(sim.world.mask)
        self.times = {k: np.full(sim.world.mask.shape, -1, dtype=int)
                      for k in ("first", "shared", "reentered")}

    def maybe_snapshot(self, sim):
        super().maybe_snapshot(sim)
        fp = self.footprints
        for key, hits in [("first", sim.world.covered), ("shared", fp.shared),
                          ("reentered", fp.reentered)]:
            times = self.times[key]
            times[hits & (times < 0)] = int(sim.t)

    def tracks(self, sim):
        # 本例无待命与停机，每架机从 0 秒起每步记录位置，到进入返航为止。
        ends = {e["uav_id"]: e["t_s"] for e in sim.events if e["type"] == "return_start"}
        return [[[round(x), round(y)] for x, y in u.traj[:int(ends[u.uid]/sim.dt)+1]]
                for u in sim.uavs]


def main():
    folder = ROOT / "experiments/exp07_paired"
    data = json.loads((folder / "runs.json").read_bytes())
    pair = next(p for p in data["pairs"] if p["seed"] == 2003 and p["fleet"] == 9
                and not p["smoke"] and not p["pause"])
    runs = {}
    for version in VERSIONS:
        cfg, policy = comparison_config(version, pair["fleet"], pair["smoke"], pair["pause"])
        rec = CaseRecorder()
        sim = Simulation(cfg, pair["seed"], policy, shape_index=pair["shape"], recorder=rec).run()
        if rec.digest != pair["digest"] or rec.result != pair["runs"][version]:
            raise ValueError(f"{version} 轨迹与已发表实验不一致")
        runs[version] = {k: t.ravel()[rec.valid_ids].tolist() for k, t in rec.times.items()}
        runs[version].update(tracks=rec.tracks(sim), t95=rec.t95, full=rec.t_full)
    case = dict(n=sim.world.n, grid=sim.world.grid, dt=sim.dt, valid=rec.valid_ids.tolist(),
                digest=rec.digest, runs=runs)
    (folder / "u2003.json").write_text(json.dumps(case, separators=(",", ":")) + "\n",
                                       encoding="utf-8")


if __name__ == "__main__":
    main()
