"""把同场景结果转换成前沿图的自包含数据，复用网页和聊天中的绘图代码。"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMES = {"balanced": "均衡 Lloyd", "lloyd": "Lloyd", "rcb": "递归二分"}


def point(y, name, tag="", ref=False):
    if (
        not y["home"]
        or not y["full"]
        or y["missing"]
        or not (0 <= y["mean"] <= y["last"] <= y["full"] and 0 <= y["p90"] <= y["last"])
    ):
        raise ValueError("无法比较未完成的场次")
    return dict(
        name=name,
        tag=tag,
        ref=ref,
        **{k: y[k] for k in ("mean", "p90", "last", "full")},
    )


def dataset(archive, loc, demos_only=False):
    from analyze_v24 import ablation_indices, ablation

    scenes = []
    maps = {}

    def add(p, title, map_key, nine=None, source=None, group="demo"):
        points = []
        if p["options"] and (
            p["options"][0]["actual"] != p["runs"]["v22"]
            or p["options"][p["chosen"]]["actual"] != p["runs"]["v23"]
            or p["options"][p["switch"]["chosen"]]["actual"] != p["runs"]["v24"]
        ):
            raise ValueError("原案或选择与实测不符")
        for j, o in enumerate(p["options"]):
            a = o["option"]
            name = NAMES[a["name"]] + " " + str(a["proposal"] or "不限")
            tag = " · ".join(
                k
                for k, index in [
                    ("v2.2", 0),
                    ("v2.3", p["chosen"]),
                    ("v2.4", p["switch"]["chosen"]),
                ]
                if index == j
            )
            points.append(point(o["actual"], name, tag))
        if not p["options"]:
            points.append(point(p["runs"]["v22"], "回退派工", "v2.2 · v2.3 · v2.4"))
        points.append(point(p["runs"]["v19"], "v1.9 滚动派工", ref=True))
        if nine:
            points.append(point(nine, "U 形九等分", ref=True))
        if "v25" in p["runs"]:
            points.append(point(p["runs"]["v25"], "工时调区", "v2.5"))
        if p["high"] != maps[map_key]["count"] or p["valid"] != sum(
            s[2] for s in maps[map_key]["mask"]
        ):
            raise ValueError("图层与场景不符")
        scenes.append(
            dict(
                title=title,
                map=map_key,
                points=points,
                source=source,
                group=group,
                picks=ablation_indices(p),
                seed=p["seed"],
                smoke=p["smoke"],
                pause=p["pause"],
            )
        )

    maps["2003"] = loc["maps"]["2003"]
    for j, (p, item) in enumerate(zip(archive["demo"], loc["demos"], strict=True)):
        if p["digest"] != item["digest"]:
            raise ValueError("九等分场景不匹配")
        add(
            p,
            ["U 形 2003 · 静态不停机", "U 形 2003 · 加烟停机"][j],
            "2003",
            item["nine"],
            j,
        )
    for item, key, label in zip(
        loc["extra"], ("near", "far"), ("热点移近", "热点移远"), strict=True
    ):
        p = item["case"]
        maps[key] = item["layer"]
        if any(maps[key][k] != maps["2003"][k] for k in ("mask", "starts", "count")):
            raise ValueError("热点试验条件不符")
        add(
            p,
            "U 形 2003 · " + label + " · 静态不停机",
            key,
            p["nine"],
            len(archive["pairs"]) + len(archive["history"]) + len(scenes),
        )
    if not demos_only:
        for j, p in enumerate(archive["pairs"] + archive["history"]):
            fresh = j < len(archive["pairs"])
            key = str(p["seed"])
            maps[key] = loc["maps"][key]
            title = (
                f"{key} {p['terrain']} · "
                + ("加烟" if p["smoke"] else "静态")
                + ("停机" if p["pause"] else "不停机")
            )
            add(
                p,
                ("新测试 · " if fresh else "历史 · ") + title,
                key,
                source=j + 2,
                group="test" if fresh else "history",
            )
        labels = {
            "v22": ("规则基线", "v2.2"),
            "v24": ("相对收益", "v2.4"),
            "geometry": ("沿用原估时", "规则调区"),
            "a": ("只学开局", "v2.5-A"),
            "b": ("只学途中", "v2.5-B"),
            "v25": ("开局与途中", "v2.5"),
        }
        for p in archive.get("boundary", []):
            key = str(p["seed"])
            maps[key] = loc["maps"][key]
            if p["high"] != maps[key]["count"] or p["valid"] != sum(
                t[2] for t in maps[key]["mask"]
            ):
                raise ValueError("调区地图不符")
            title = (
                f"调区测试 · {key} {p['terrain']} · "
                + ("加烟" if p["smoke"] else "静态")
                + ("停机" if p["pause"] else "不停机")
            )
            scenes.append(
                dict(
                    title=title,
                    map=key,
                    group="boundary",
                    source=len(scenes),
                    points=[point(p["runs"][k], *v) for k, v in labels.items()],
                    seed=p["seed"],
                    smoke=p["smoke"],
                    pause=p["pause"],
                )
            )
    return dict(scenes=scenes, maps=maps, experiments=ablation(archive["pairs"]))


def markup(archive, loc, demos_only=False):
    data = json.dumps(
        dataset(archive, loc, demos_only),
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).replace("<", r"\u003c")
    return (
        (HERE / "pareto.html").read_text(encoding="utf8")
        + '\n<script type="application/json" id="pfData">'
        + data
        + "</script>"
    )


if __name__ == "__main__":
    import argparse
    from pareto_data import locations24

    parser = argparse.ArgumentParser()
    parser.add_argument("--inline", type=Path, required=True)
    args = parser.parse_args()
    archive = json.loads(
        (HERE.parents[1] / "uav_swarm/experiments/exp18_switch/runs.json").read_bytes()
    )
    css = (HERE / "pareto.css").read_text(encoding="utf8")
    js = (HERE / "pareto.js").read_text(encoding="utf8")
    page = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>重点等待与全图用时</title>'
        "<style>body{margin:0;background:var(--background,#fff);color:var(--foreground,#171717)}"
        + css
        + "</style>"
        + markup(archive, locations24(archive), True)
        + "<script>"
        + js
        + "\nmountPareto();</script></html>"
    )
    with args.inline.open("x", encoding="utf8") as out:
        out.write(page)
