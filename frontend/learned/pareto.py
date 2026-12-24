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


def dataset(archive, demos_only=False):
    loc = json.loads((HERE / "locations.json").read_bytes())
    if loc["model"] != archive["model_sha256"]:
        raise ValueError("请重新生成位置实验")
    scenes = []
    maps = {}

    def add(p, title, map_key, nine=None, source=None):
        points = []
        if p["options"] and (
            p["options"][0]["actual"] != p["runs"]["v22"]
            or p["options"][p["chosen"]]["actual"] != p["runs"]["v23"]
        ):
            raise ValueError("原案或选择与实测不符")
        for j, o in enumerate(p["options"]):
            a = o["option"]
            name = NAMES[a["name"]] + " " + str(a["proposal"] or "不限")
            tag = " · ".join(
                k for k, index in [("v2.2", 0), ("v2.3", p["chosen"])] if index == j
            )
            points.append(point(o["actual"], name, tag))
        points.append(point(p["runs"]["v19"], "v1.9 滚动派工", ref=True))
        if nine:
            points.append(point(nine, "U 形九等分", ref=True))
        if p["high"] != maps[map_key]["count"] or p["valid"] != sum(
            s[2] for s in maps[map_key]["mask"]
        ):
            raise ValueError("图层与场景不符")
        scenes.append(dict(title=title, map=map_key, points=points, source=source))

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
            len(archive["pairs"]) + len(scenes),
        )
    if not demos_only:
        for j, p in enumerate(archive["pairs"]):
            key = str(p["seed"])
            maps[key] = loc["maps"][key]
            title = (
                f"{key} {p['terrain']} · "
                + ("加烟" if p["smoke"] else "静态")
                + ("停机" if p["pause"] else "不停机")
            )
            add(p, title, key, source=j + 2)
    return dict(scenes=scenes, maps=maps)


def markup(archive, demos_only=False):
    data = json.dumps(
        dataset(archive, demos_only),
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

    parser = argparse.ArgumentParser()
    parser.add_argument("--inline", type=Path, required=True)
    args = parser.parse_args()
    archive = json.loads(
        (HERE.parents[1] / "uav_swarm/experiments/exp17_opening/runs.json").read_bytes()
    )
    css = (HERE / "pareto.css").read_text(encoding="utf8")
    js = (HERE / "pareto.js").read_text(encoding="utf8")
    page = (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>重点等待与全图用时</title>'
        "<style>body{margin:0;background:var(--background,#fff);color:var(--foreground,#171717)}"
        + css
        + "</style>"
        + markup(archive, True)
        + "<script>"
        + js
        + "\nmountPareto();</script></html>"
    )
    with args.inline.open("x", encoding="utf8") as out:
        out.write(page)
