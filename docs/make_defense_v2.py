# -*- coding: utf-8 -*-
"""答辩 PPT（V1/V2/V3 逻辑版）。沿用 make_defense 的模板与绘图函数。"""

from make_defense import (ASSETS, EXP, OUT, BLUE, LIGHT, PALE, BG, INK, MUTED,
                          RED, GREEN, TITLE_FONT, BODY_FONT, Presentation,
                          Inches, Pt, PP_ALIGN, MSO_ANCHOR, MSO_SHAPE,
                          PackURI, qn, rgb, textbox, bullets, rect, arrow, header,
                          divider, table, fit_pic, caption, card,
                          edit_cover, edit_end)

OUT2 = OUT.parent / "答辩_无人机集群协同搜索_V3_终版.pptx"


def main():
    from make_defense import TPL
    prs = Presentation(str(TPL))
    lst = prs.slides._sldIdLst
    ids = list(lst)
    for i, sld in enumerate(ids):
        if i not in (0, 23):
            prs.part.drop_rel(sld.get(qn("r:id")))
            lst.remove(sld)
    edit_cover(prs.slides[0])
    edit_end(prs.slides[1])
    for i, s in enumerate(prs.slides, 1):
        s.part.partname = PackURI(f"/ppt/slides/slide{i}.xml")

    blank = prs.slide_layouts[1]
    idx = [2]

    def new():
        return prs.slides.add_slide(blank)

    def page(zh, en):
        s = new()
        idx[0] += 1
        header(s, zh, en, idx[0])
        return s

    # ---------------------------------------------------------------- 封面后
    s = new(); idx[0] += 1
    textbox(s, 0.8, 0.5, 11.7, 0.55, "汇报路线", 28, BLUE, True, PP_ALIGN.CENTER, font=TITLE_FONT)
    textbox(s, 2.5, 1.05, 8.3, 0.3, "FROM PROBLEM TO EVIDENCE", 9.5, LIGHT, False,
            PP_ALIGN.CENTER, font="Arial")
    steps = [("01", "问题", "为什么必须协作"),
             ("02", "结果", "什么算成功"),
             ("03", "准备", "为了结果先建什么"),
             ("04", "方法", "任务怎么分、怎么扫、怎么补"),
             ("05", "验证", "结果是否达成")]
    for i, (n, h, q) in enumerate(steps):
        x = 0.55 + i * 2.52
        rect(s, x, 1.75, 2.3, 2.6, BG, None)
        textbox(s, x, 1.95, 2.3, 0.4, n, 20, PALE, True, PP_ALIGN.CENTER, font="Arial")
        textbox(s, x, 2.45, 2.3, 0.45, h, 17, BLUE, True, PP_ALIGN.CENTER)
        textbox(s, x + 0.18, 3.0, 1.95, 1.1, q, 10.5, INK, align=PP_ALIGN.CENTER, spacing=1.3)
    textbox(s, 0.8, 4.75, 11.7, 1.2,
            "我先说明问题从哪来，再定义要拿到的结果；然后说明为了这个结果需要准备什么，"
            "接着按四个决策讲方法，最后用 32 张未见地图验证。", 13, INK, spacing=1.45)
    textbox(s, 0.8, 6.1, 11.7, 0.5,
            "每一页只回答一个问题；不能回答“它服务于哪个结果”的页，我不放。", 11, MUTED)

    # ---------------------------------------------------------------- 01
    s = new(); idx[0] += 1; divider(s, "01", "问题", "WHY COOPERATION")

    s = page("灾害搜救要求救援队在 72 小时内覆盖数平方公里", "THE CONSTRAINT")
    cards = [("72 h", "黄金救援期", "前 6 h 的发现速度对生存率影响最大。"),
             ("5–8 km²", "典型搜索区域", "道路中断、地形破碎，地面队伍难以快速覆盖。"),
             ("12 架 / 33 min", "一次任务的规模", "单架续航有限，必须多机同时出动。")]
    for i, (num, head, body) in enumerate(cards):
        x = 0.8 + i * 4.0
        rect(s, x, 1.65, 3.75, 2.2, BG, None)
        textbox(s, x + 0.25, 1.85, 3.2, 0.55, num, 24, BLUE, True, font="Arial")
        textbox(s, x + 0.25, 2.45, 3.2, 0.35, head, 13, BLUE, True)
        textbox(s, x + 0.25, 2.85, 3.2, 0.8, body, 10.5, INK, spacing=1.3)
    textbox(s, 0.8, 4.35, 11.7, 1.6,
            "灾害向救援队提出三个硬约束：时间只有几十小时，面积有数平方公里，人员难以靠近。"
            "一架无人机一个架次只能覆盖约 1.2 km²，所以救援队必须同时出动多架。", 13.5, INK, spacing=1.5)
    rect(s, 0.8, 6.0, 11.7, 0.75, "FBF3F2", None)
    textbox(s, 1.05, 6.12, 11.2, 0.5,
            "但“多机”只是前提。本文要回答的是：同样 12 架，怎么让它们协作。", 12, RED, True)

    s = page("12 架无人机如果不协作，会重复覆盖同一片高嫌疑区，同时漏掉其他区域", "NO COOPERATION")
    pic, w, h = fit_pic(s, ASSETS / "no_coop_map.png", 0.6, 1.5, 6.3, 5.3)
    bullets(s, 7.2, 1.6, 5.2, 2.6, [
        ("分工方式：", "每架固定一条横向条带，从开局飞到结束。"),
        ("核实时：", "不释放区域，队友不知道它停了。"),
        ("坠机时：", "它那条带没人接，直接空着。"),
    ], 11, gap=8)
    rect(s, 7.2, 4.2, 5.2, 1.5, "FBF3F2", None)
    textbox(s, 7.42, 4.35, 4.8, 0.35, "32 局均值", 10, RED, True)
    textbox(s, 7.42, 4.7, 4.8, 0.9, "加权覆盖 40.9%\n确认 5.2 / 12 人", 17, RED, True, spacing=1.3)
    textbox(s, 0.6, 6.85, 12.2, 0.3,
            "图为种子 1000 的示例；标注为 32 局均值。单机 1.2 km²，所以必须多机；但多机只是前提，协作才是变量。",
            8.5, MUTED)

    s = page("协作让 12 架无人机分工并互相补位，加权覆盖从 41% 提到 94%", "COOPERATION")
    pic, w, h = fit_pic(s, ASSETS / "v3_map.png", 0.6, 1.5, 6.3, 5.3)
    bullets(s, 7.2, 1.6, 5.2, 2.6, [
        ("分工方式：", "调度器把地图切成 12 片连续区域，每架只扫自己那片。"),
        ("核实时：", "它的未完成区域回到池子，队友接手。"),
        ("坠机时：", "整片区域释放，其余飞机分摊。"),
    ], 11, gap=8)
    rect(s, 7.2, 4.2, 5.2, 1.5, "EAF2EC", None)
    textbox(s, 7.42, 4.35, 4.8, 0.35, "32 局均值", 10, GREEN, True)
    textbox(s, 7.42, 4.7, 4.8, 0.9, "加权覆盖 94.1%\n确认 11.28 / 12 人", 17, GREEN, True, spacing=1.3)
    textbox(s, 0.6, 6.85, 12.2, 0.3,
            "图为种子 1000 的示例；标注为 32 局均值。对照组与实验组使用同一张地图、同一批候选点。",
            8.5, MUTED)

    s = page("协作要解决三个冲突：谁去哪、发现后谁停、停了谁补", "THREE CONFLICTS")
    items = [("谁去哪", "12 架同时飞向同一片高嫌疑区，其他区域没人。"),
             ("发现后谁停", "发现者必须停下核实，它那片区域出现空档。"),
             ("停了谁补", "空档必须由最近的队友接手，否则漏搜。")]
    for i, (h, b) in enumerate(items):
        x = 0.8 + i * 4.0
        rect(s, x, 1.65, 3.75, 2.0, BG, None)
        textbox(s, x + 0.22, 1.82, 3.3, 0.4, f"0{i+1}", 12, LIGHT, True, font="Arial")
        textbox(s, x + 0.22, 2.15, 3.3, 0.4, h, 15, BLUE, True)
        textbox(s, x + 0.22, 2.6, 3.3, 0.9, b, 10.5, INK, spacing=1.3)
    # 小示意
    ax0, ay0 = 1.2, 4.35
    for k, (dx, label) in enumerate([(0, "A"), (1.6, "B"), (3.2, "C")]):
        rect(s, ax0 + dx, ay0, 0.9, 0.5, BLUE if label != "A" else RED, None, radius=0.5)
        textbox(s, ax0 + dx, ay0 + 0.12, 0.9, 0.3, label, 10, "FFFFFF", True, PP_ALIGN.CENTER)
    arrow(s, ax0 + 0.95, ay0 + 0.12, 0.55, 0.25, LIGHT)
    arrow(s, ax0 + 2.55, ay0 + 0.12, 0.55, 0.25, LIGHT)
    textbox(s, 5.6, 4.3, 7.0, 0.8,
            "A 停下核实，B、C 的下一站改向 A 留下的空档；这就是“补位”。", 11, MUTED)
    textbox(s, 0.8, 5.55, 11.7, 1.2,
            "三个冲突都发生在“发现疑似目标之后”，而不是“飞”本身。本文的方法全部围绕这三个冲突设计。",
            11.5, INK, spacing=1.4)

    s = page("真实流程中，只有“核实”会打断搜索", "REAL WORKFLOW")
    steps = [("发现", "检测器给候选\n飞手复核", "秒级", "检测器/飞手"),
             ("核实", "悬停变焦或下降\n确认是否为人", "8–60 s", "飞手/无人机"),
             ("确认", "记录坐标、拍照\n上报指挥", "秒级", "飞手"),
             ("引导", "喊话安抚\n给出方位", "10–20 s", "无人机"),
             ("移交", "地面队接手\n无人机可中继", "分钟级", "地面队")]
    for i, (h, b, t, who) in enumerate(steps):
        x = 0.55 + i * 2.5
        rect(s, x, 1.65, 2.15, 2.0, BG, None)
        textbox(s, x, 1.8, 2.15, 0.35, h, 15, BLUE, True, PP_ALIGN.CENTER)
        textbox(s, x + 0.12, 2.2, 1.9, 0.75, b, 10, INK, align=PP_ALIGN.CENTER, spacing=1.25)
        textbox(s, x, 3.1, 2.15, 0.25, who, 8.5, MUTED, align=PP_ALIGN.CENTER)
        textbox(s, x, 3.35, 2.15, 0.25, t, 8.5, MUTED, align=PP_ALIGN.CENTER)
        if i < 4:
            arrow(s, x + 2.18, 2.4, 0.26, 0.26)
    textbox(s, 0.8, 4.35, 11.7, 1.8,
            "发现、确认、引导、移交都很快；“核实”是唯一需要停下来、持续几十秒的环节。"
            "一架无人机停下，它负责的那片区域就出现空档——这就是本文要解决的协作问题。", 12.5, INK, spacing=1.45)

    s = page("本文把冲突写成“搜索—核实—引导”的调度问题", "PROBLEM FORMULATION")
    cols = [("约束", "33 min 续航、5–8 km²、烟雾、随机基地、可能坠机"),
            ("决策", "区域怎么分、航线怎么排、候选怎么核、中断怎么补"),
            ("目标", "AUC_c：任务期间平均已确认人数")]
    for i, (h, b) in enumerate(cols):
        x = 0.8 + i * 4.0
        rect(s, x, 1.7, 3.75, 2.4, BG, None)
        textbox(s, x + 0.25, 1.9, 3.2, 0.4, h, 15, BLUE, True)
        textbox(s, x + 0.25, 2.4, 3.2, 1.3, b, 11, INK, spacing=1.35)
    textbox(s, 0.8, 4.55, 11.7, 0.9,
            "AUC_c = (1/T) ∫ N(t) dt，N(t) 是 t 时刻累计确认人数；它同时惩罚“慢”和“漏”。",
            13, BLUE, True, font="Cambria")
    textbox(s, 0.8, 5.6, 11.7, 0.9,
            "本文不优化“覆盖率”本身：覆盖率可以被“飞得快、扫过就算”刷高，而 AUC_c 不会。",
            11, MUTED)

    s = page("本文用三个子问题对应三个结果", "THREE SUB-PROBLEMS")
    table(s, 0.8, 1.5, 11.7, [
        ["子问题", "本文的做法", "用来回答的结果"],
        ["12 架怎么分地盘", "先验种子 + 测地 BFS，分成连续区域", "加权覆盖率、AUC_c"],
        ["每架怎么扫自己那片", "100 m 条带，按航线先验排序", "全确认时间"],
        ["有人停下，其余怎么补", "释放区域、按距离与负载接手", "中断后的覆盖损失、确认人数"],
    ], [3.0, 5.2, 3.5], font=10.5, row_h=1.05, first_bold=True)
    textbox(s, 0.8, 5.6, 11.7, 0.9,
            "三个子问题分别对应第 04 章的三个决策；第 05 章用同一批地图检验它们合起来是否成立。",
            11, INK)

    s = page("已有工作覆盖了“怎么搜”，但很少处理“发现之后怎么办”", "RELATED WORK")
    bullets(s, 0.8, 1.55, 11.6, 3.6, [
        ("覆盖路径规划：", "之字形、螺旋、贝叶斯搜索；多数假设区域规则、目标静态。"),
        ("多机任务分配：", "Voronoi、拍卖、强化学习；多在理想通信下验证，少有“核实打断”。"),
        ("灾害感知：", "烟尘检测、红外融合；与上层搜索决策分开研究。"),
    ], 12, gap=10)
    rect(s, 0.8, 4.6, 11.7, 1.5, "FBF3F2", None)
    textbox(s, 1.05, 4.78, 11.2, 1.1,
            "缺口：把“发现—核实—引导”与“区域分配、动态补位”放进同一个可复现实验的工作很少；"
            "本文补的是这一段。", 12.5, INK, spacing=1.35)

    # ---------------------------------------------------------------- 02
    s = new(); idx[0] += 1; divider(s, "02", "结果", "WHAT WE WANT TO SHOW")

    s = page("本文要拿到三条可检验的结果", "THREE RESULTS")
    items = [("结果一", "同样 12 架、同样地图，V3 的 AUC_c 高于不协作基线。"),
             ("结果二", "V3 能在续航内救完 12 人，且比协作变体更早。"),
             ("结果三", "核实的代价可控：不超过任务时间的 5%。")]
    for i, (h, b) in enumerate(items):
        y = 1.6 + i * 1.5
        rect(s, 0.8, y, 11.7, 1.2, BG, None)
        textbox(s, 1.05, y + 0.15, 1.4, 0.35, h, 12, LIGHT, True)
        textbox(s, 2.4, y + 0.2, 9.8, 0.8, b, 13, INK, spacing=1.3)
    textbox(s, 0.8, 6.35, 11.7, 0.4,
            "三条结果分别对应第 05 章的三个小节；如果有一条不成立，本文的结论就要收窄。", 10.5, MUTED)

    s = page("实验用 32 张未见地图、5 个策略、固定种子判定结果", "EXPERIMENT MATRIX")
    table(s, 0.8, 1.5, 11.7, [
        ["维度", "设置", "作用"],
        ["地图", "32 张（种子 1000–1031），16 种形状", "避免只在一张图上成立"],
        ["策略", "不协作、最近、随机、V3、只扫不核", "分别检验协作、先验、效用、核实"],
        ["指标", "AUC_c、确认人数、首次、全确认、T90", "同时看“多”和“快”"],
        ["随机性", "固定种子，每局只跑一次", "结果可逐字复现"],
    ], [1.6, 5.8, 4.3], font=10, row_h=0.85, first_bold=True)
    textbox(s, 0.8, 5.7, 11.7, 0.7,
            "每张地图只跑一次，不做多次平均；策略之间的差异用 32 张地图的分布来判断。", 10.5, MUTED)

    s = page("AUC_c 是“救人曲线下的面积”，T90 只作为里程碑", "OBJECTIVE")
    pic, w, h = fit_pic(s, ASSETS / "auc_example.png", 0.8, 1.5, 6.6, 3.7)
    textbox(s, 0.8, 5.3, 6.6, 0.6, "AUC_c = (1/T) ∫ N(t) dt", 18, BLUE, True, font="Cambria")
    textbox(s, 0.8, 5.95, 6.6, 0.6,
            "实现：每 5 s 采样，梯形积分；等价于任务期间“平均已救人数”。", 10, MUTED)
    bullets(s, 7.7, 1.55, 4.75, 4.8, [
        ("N(t)：", "t 时刻累计确认人数。"),
        ("为什么不用覆盖率：", "飞得快、扫过就算，覆盖率会被刷高。"),
        ("T90：", "加权覆盖到 90% 的时刻，只报告，不触发停止。"),
        ("停止：", "预计剩余人数 N̂(1−C_w) < ε 时返航。"),
    ], 11, gap=9)

    s = page("四个基线分别代表四种“不会协作”的做法", "BASELINES")
    table(s, 0.8, 1.5, 11.7, [
        ["基线", "它怎么做", "用来检验什么"],
        ["不协作（固定条带）", "每架固定一条带，不重分配", "协作本身的价值"],
        ["最近优先", "有任务池，只按距离选", "先验的作用"],
        ["随机认领", "有任务池，随机选", "效用的作用"],
        ["只扫不核", "同 V3，但从不核实", "核实的必要性"],
    ], [3.2, 5.2, 3.3], font=10.5, row_h=0.95, first_bold=True)

    # ---------------------------------------------------------------- 03
    s = new(); idx[0] += 1; divider(s, "03", "准备", "WHAT WE BUILD FOR THE RESULTS")

    s = page("要检验方法，场景必须让六件事同时发生", "SCENARIO REQUIREMENTS")
    items = [("形状不固定", "检验分区是否依赖规则区域"),
             ("先验不均匀", "检验是否往高嫌疑区倾斜"),
             ("烟雾", "检验有效半径变化后是否仍能覆盖"),
             ("随机基地", "检验不同起飞位置下的稳定性"),
             ("真假候选", "检验核实与补位"),
             ("坠机", "检验失效后的重分配")]
    for i, (h, b) in enumerate(items):
        x = 0.8 + (i % 3) * 3.95
        y = 1.6 + (i // 3) * 2.35
        rect(s, x, y, 3.7, 2.0, BG, None)
        textbox(s, x + 0.22, y + 0.2, 3.2, 0.4, h, 14, BLUE, True)
        textbox(s, x + 0.22, y + 0.7, 3.2, 1.0, b, 10.5, INK, spacing=1.3)
    textbox(s, 0.8, 6.4, 11.7, 0.4,
            "每一条都对应第 05 章的一个对照；不服务于对照的设定，我不加。", 10.5, MUTED)

    s = page("本文用 16 张手工形状控制地图变量，留 4 张给测试", "MAP SHAPES")
    pic, w, h = fit_pic(s, ASSETS / "shape_gallery.png", 0.8, 1.5, 6.4, 5.3)
    bullets(s, 7.4, 1.6, 5.0, 4.9, [
        ("为什么手工：", "全随机形状无法控制变量，也无法复现。"),
        ("随机化：", "每局随机缩放、旋转、翻转，内部地形重新采样。"),
        ("训练/测试：", "0–11 训练，12–15 测试，V4 用未见形状评估泛化。"),
        ("面积：", "每张缩放到 5–8 km²，与 12 架、33 min 匹配。"),
    ], 11, gap=9)

    s = page("先验热力图只告诉无人机“先去哪”，它不是真值", "PRIOR")
    rect(s, 0.8, 1.55, 6.1, 2.1, BG, None)
    textbox(s, 1.05, 1.72, 5.6, 0.3, "先验分数（归一化后作为概率）", 10, MUTED)
    textbox(s, 1.05, 2.05, 5.6, 1.2,
            "居民区 0.85   ·   道路 0.40\n林地 0.06     ·   水体 0.02",
            15, BLUE, True, spacing=1.5)
    textbox(s, 0.8, 3.85, 6.1, 2.4,
            "居民区由 2–4 个中心、每个中心 2–4 个各向异性高斯子团叠加；道路用贝塞尔曲线连接。"
            "先验只进入调度器的打分，不进入真值判断；真值只用于实验结束后的评价。", 11, INK, spacing=1.4)
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "example_map.png",
                        7.1, 1.5, 5.4, 5.2)
    caption(s, 7.1, 6.78, 5.4, "深色团块=高先验；棕线=道路；灰=烟雾；三角=基地")

    s = page("烟雾只缩短无人机的有效识别半径，不制造漏检", "SMOKE")
    textbox(s, 0.8, 1.55, 6.2, 0.7, "R_eff = R0 · exp(−k·β)", 21, BLUE, True, font="Cambria")
    textbox(s, 0.8, 2.2, 6.2, 0.4, "R0 = 56 m，k = 7.7，β 为消光系数", 10.5, MUTED)
    table(s, 0.8, 2.75, 6.2, [
        ["等级", "β", "能见度", "R_eff"],
        ["无", "0", ">1000 m", "56 m"],
        ["轻", "0.008", "≈500 m", "53 m"],
        ["中", "0.02", "≈200 m", "48 m"],
        ["浓", "0.05", "≈80 m", "38 m"],
        ["大", "0.13", "≈30 m", "21 m"],
    ], [1.0, 1.5, 1.9, 1.8], font=10, row_h=0.4, first_bold=True)
    bullets(s, 7.3, 1.6, 5.1, 3.8, [
        ("生成：", "2–3 个火点，顺风各向异性高斯叠加，β 截断到 0.20。"),
        ("影响：", "同一航线在烟里扫掠宽度更窄，需要更密或更慢。"),
        ("不制造漏检：", "覆盖到即发现候选，烟雾只改变“覆盖到”的难度。"),
    ], 11, gap=8)
    textbox(s, 7.3, 5.6, 5.1, 1.0,
            "课设 2 的 P_d(β) 曲线可以换算成 R_eff(β) 与核实附加时间，两门课共用一条退化曲线。",
            10.5, MUTED, spacing=1.3)

    s = page("无人机只有六个状态，核实耗时呈 U 形", "UAV MODEL")
    states = [("SEARCH", "区域扫掠", 0.7, 1.65, BLUE),
              ("VERIFY", "原地核实", 3.6, 1.65, "4E6E8E"),
              ("BROADCAST", "喊话引导", 6.5, 1.65, "5B7F5B"),
              ("RTL", "返航", 3.6, 3.45, "8FA8C8"),
              ("LANDED", "降落", 6.5, 3.45, "A6A6A6"),
              ("CRASHED", "坠机", 0.7, 3.45, RED)]
    for name, desc, x, y, c in states:
        rect(s, x, y, 2.3, 0.85, c, None)
        textbox(s, x, y + 0.12, 2.3, 0.3, name, 10.5, "FFFFFF", True, PP_ALIGN.CENTER, font="Arial")
        textbox(s, x, y + 0.47, 2.3, 0.3, desc, 9.5, "FFFFFF", PP_ALIGN.CENTER)
    arrow(s, 3.02, 1.92, 0.55, 0.28)
    arrow(s, 5.92, 1.92, 0.55, 0.28)
    textbox(s, 0.7, 4.55, 5.5, 1.4,
            "核实为假点：回到 SEARCH；电量 <15% 或预计剩余不足：转 RTL；"
            "第 480 s 随机一架转 CRASHED，区域释放。", 10.5, INK, spacing=1.35)
    pic, w, h = fit_pic(s, ASSETS / "verify_curve.png", 7.0, 1.5, 5.5, 3.4)
    caption(s, 7.0, 5.0, 5.5, "核实时间：s≈0.5 最慢，两头快；烟雾再附加 300β 秒")

    s = page("仿真器把场景、决策、执行、评价串成一条数据流", "DATA FLOW")
    layers = [("场景", "16 形状 / 地形 / 烟雾 / 基地 / 候选"),
              ("状态", "覆盖、候选揭示、R_eff、C_w"),
              ("决策", "50 m 块 / 区域认领 / 条带"),
              ("执行", "状态机 / 核实 / 广播 / 补位"),
              ("评价", "AUC_c / T90 / 确认时间")]
    for i, (a, b) in enumerate(layers):
        y = 1.55 + i * 0.98
        rect(s, 0.7, y, 1.5, 0.8, BLUE if i % 2 == 0 else "4E6E8E", None)
        textbox(s, 0.7, y + 0.2, 1.5, 0.35, a, 12, "FFFFFF", True, PP_ALIGN.CENTER)
        textbox(s, 2.4, y + 0.22, 5.0, 0.4, b, 10, INK)
        if i < 4:
            arrow(s, 1.3, y + 0.82, 0.25, 0.13, PALE, "down")
    # 代码卡
    rect(s, 7.5, 1.55, 5.15, 3.4, "1E1E1E", None)
    code = ["def initial_partition(self, uavs):",
            "    owner = np.full(B, -1)",
            "    seeds = self._prior_seeds(K)",
            "    q = deque()",
            "    for k, b in enumerate(seeds):",
            "        owner[b] = k; q.append((b, k))",
            "    while q:",
            "        b, k = q.popleft()",
            "        for nb in self._neighbors(b):",
            "            if owner[nb] < 0:",
            "                owner[nb] = k; q.append((nb, k))"]
    for i, line in enumerate(code):
        textbox(s, 7.7, 1.7 + i * 0.27, 4.8, 0.26, line, 7.5, "D4D4D4", font="Consolas")
    textbox(s, 7.5, 5.05, 5.15, 0.3, "blocks.py · 区域划分（截取 11 行）", 8.5, MUTED)
    textbox(s, 7.5, 5.5, 5.15, 1.1,
            "关键参数只列 5 个：R0=56 m、k=7.7、t_v=8–52 s、N̂=15、航线间距=100 m；"
            "其余在 config/platform.yaml。", 9.5, INK, spacing=1.3)

    # ---------------------------------------------------------------- 04
    s = new(); idx[0] += 1; divider(s, "04", "方法", "HOW THE TASKS ARE SPLIT AND EXECUTED")

    s = page("第一个决策：调度器怎么把地图分给 12 架无人机", "DECISION 1")
    bullets(s, 0.8, 1.55, 11.6, 3.6, [
        ("不能扎堆：", "12 架同时飞向同一片高嫌疑区，其他区域没人。"),
        ("不能重叠：", "两架扫同一片，等于少了一架。"),
        ("区域要连续：", "飞行路径不能来回横穿地图。"),
    ], 13, gap=12)
    rect(s, 0.8, 4.5, 11.7, 1.4, BG, None)
    textbox(s, 1.05, 4.65, 11.2, 1.1,
            "这三个要求决定了“分地盘”不是简单的按距离均分，而是：先验高的地方要有人，"
            "区域要沿地图内部生长，不能跨空洞。", 12, INK, spacing=1.35)

    s = page("我先试了点贪心，结果 12 架无人机同时挤向同一片高嫌疑区", "FAILURE OF V2")
    pic, w, h = fit_pic(s, EXP / "exp02_random" / "results" / "example_map.png",
                        0.6, 1.5, 6.4, 5.3)
    bullets(s, 7.2, 1.6, 5.2, 3.6, [
        ("V2 的做法：", "每次从任务池里挑“先验/距离”最高的点。"),
        ("结果一：", "开局 12 架都朝同一片高嫌疑区飞。"),
        ("结果二：", "路径来回折返，重叠严重。"),
    ], 11, gap=9)
    rect(s, 7.2, 4.6, 5.2, 1.2, "FBF3F2", None)
    textbox(s, 7.42, 4.72, 4.8, 0.9,
            "点贪心没有“区域承诺”，每选一次都重新看全局，所以会反复横跳。", 10.5, RED, True, spacing=1.3)

    s = page("我改成“先验种子 + 测地 BFS”：种子分散、区域连续", "DECISION 1: REGION")
    pic, w, h = fit_pic(s, ASSETS / "ownership.png", 0.6, 1.5, 6.2, 5.3)
    bullets(s, 7.0, 1.6, 5.4, 4.6, [
        ("选种子：", "第 1 个选先验最高的块；之后按“先验 × 到已选种子的距离”选，保证高嫌疑且分散。"),
        ("长区域：", "12 个种子同时做块级 BFS，只经过地图内部，不跨空洞。"),
        ("结果：", "每个块归属最先到达的种子，区域连续、覆盖全图。"),
    ], 10.5, gap=8)

    s = page("每架无人机在自己区域里按 100 m 条带扫掠", "DECISION 2: SWEEP")
    # 条带示意
    for i in range(4):
        y = 1.8 + i * 1.0
        ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.2), Inches(y),
                                Inches(6.3), Inches(0.05))
        ln.fill.solid(); ln.fill.fore_color.rgb = rgb(PALE); ln.line.fill.background()
        ln.shadow.inherit = False
        if i % 2 == 0:
            arrow(s, 6.95, y - 0.14, 0.5, 0.3, LIGHT)
        else:
            arrow(s, 1.2, y - 0.14, 0.5, 0.3, LIGHT, "left")
        textbox(s, 0.85, y - 0.12, 0.3, 0.25, f"L{i+1}", 8.5, MUTED)
    textbox(s, 1.2, 1.4, 6.0, 0.3, "隔行飞：100 m 间距，相邻行方向相反", 10, MUTED)
    bullets(s, 7.9, 1.6, 4.5, 4.6, [
        ("为什么隔行：", "视场半径 56 m，100 m 间距仍能覆盖中间行。"),
        ("为什么之字：", "相邻行反向，减少回头路。"),
        ("为什么按先验排序：", "高嫌疑航线先飞，AUC_c 更高。"),
        ("代价：", "航线之间会有转场斜线。"),
    ], 10.5, gap=8)

    s = page("扫到候选，发现者停下核实；确认后广播 15 秒", "DECISION 3: VERIFY")
    steps = [("扫到候选", "该格被覆盖，候选揭示，带嫌疑分 s"),
             ("停下核实", "原地悬停 t_v(s)，8–52 s"),
             ("真 / 假", "真人→广播；假点→回到搜索"),
             ("广播", "悬停 15 s，标记“已引导”")]
    for i, (h, b) in enumerate(steps):
        x = 0.8 + i * 3.0
        rect(s, x, 1.7, 2.7, 1.6, BG, None)
        textbox(s, x + 0.15, 1.85, 2.4, 0.35, h, 13, BLUE, True)
        textbox(s, x + 0.15, 2.25, 2.4, 0.9, b, 10, INK, spacing=1.3)
        if i < 3:
            arrow(s, x + 2.73, 2.3, 0.24, 0.24)
    textbox(s, 0.8, 3.7, 11.7, 1.8,
            "核实时无人机会停止覆盖，所以它的区域必须在核实期间交给别人；"
            "广播结束后它再领新区域。这一步是“补位”的触发点。", 12, INK, spacing=1.45)
    textbox(s, 0.8, 5.6, 11.7, 0.6,
            "核实时间由嫌疑分 s 决定：s≈0.1 约 12 s 排除，s≈0.9 约 12 s 确认，s≈0.5 约 52 s。",
            10.5, MUTED)

    s = page("一架停下，其余无人机按距离与剩余负载接手", "DECISION 4: REASSIGN")
    cases = [("核实触发", "发现者释放未完成区域；其余飞机扫完手头后按“先验/距离”接手。"),
             ("区域完成", "该机重新认领：优先高先验、近距离的空闲块。"),
             ("无空闲块", "从剩余任务最多的队友处分一半，只找 1 km 内的，避免横穿全图。"),
             ("坠机", "整片区域释放，其余飞机按同一规则分摊。")]
    for i, (h, b) in enumerate(cases):
        card(s, 0.8 + (i % 2) * 5.95, 1.55 + (i // 2) * 2.3, 5.55, 1.95, h, b, BLUE, 13, 10.5)
    textbox(s, 0.8, 6.3, 11.7, 0.4,
            "机制来源：区域释放后，别人的效用评分自然会把它算进去，不需要写“队友走了我就补”。", 10.5, MUTED)

    s = page("一次任务的时间线：搜索、核实、广播、返航", "TIMELINE")
    pic, w, h = fit_pic(s, ASSETS / "gantt.png", 0.7, 1.5, 8.2, 4.3)
    bullets(s, 9.1, 1.6, 3.4, 4.6, [
        ("蓝：", "搜索，占绝大部分时间。"),
        ("红：", "核实，单次 8–52 s。"),
        ("绿：", "广播，15 s。"),
        ("灰：", "返航与降落。"),
        ("UAV2：", "第 480 s 坠机。"),
    ], 10, gap=7)

    s = page("四个决策对应四个需求，方法不是堆模块", "METHOD SUMMARY")
    table(s, 0.8, 1.5, 11.7, [
        ["需求", "不这样做会怎样", "本文的做法", "检验指标"],
        ["不扎堆、不重叠", "重复覆盖、漏掉区域", "先验种子 + 测地 BFS", "加权覆盖率、AUC_c"],
        ["少折返", "路径碎、覆盖慢", "100 m 条带、按先验排序", "全确认时间"],
        ["核实不中断全局", "空档没人补", "释放区域、按距离接手", "中断后覆盖损失"],
        ["抗单机失效", "整片区域丢失", "坠机释放、重新分摊", "确认人数"],
    ], [2.6, 3.2, 3.4, 2.5], font=9.5, row_h=0.95, first_bold=True)

    # ---------------------------------------------------------------- 05
    s = new(); idx[0] += 1; divider(s, "05", "验证", "DOES IT WORK")

    s = page("结果总表", "AGGREGATE RESULTS")
    table(s, 0.65, 1.45, 12.0, [
        ["策略", "AUC_c", "确认", "首次 / s", "全确认 / s", "T90 / s", "达标"],
        ["不协作（固定条带）", "4.41", "5.19", "94", "—", "—", "0/32"],
        ["最近优先", "8.94", "11.50", "79", "981", "1036", "31/32"],
        ["随机认领", "8.19", "11.03", "100", "1243", "1334", "31/32"],
        ["V3", "9.06", "11.28", "89", "909", "976", "30/32"],
        ["只扫不核", "0.00", "0.00", "—", "—", "1064", "20/32"],
    ], [2.55, 1.45, 1.35, 1.55, 1.8, 1.5, 1.1], font=10.5, row_h=0.58, first_bold=True)
    textbox(s, 0.8, 5.1, 11.7, 0.8,
            "V3 的 AUC_c 是不协作的 2.05 倍，确认人数是 2.17 倍；这是“协作”本身的价值。",
            13, BLUE, True)
    textbox(s, 0.8, 6.0, 11.7, 0.6,
            "“全确认”指第 12 个真人被确认的时刻；不协作从未救完 12 人，所以没有值。", 10, MUTED)

    s = page("V3 在 909 秒救完 12 人，不协作停在 5 人", "RESCUE CURVES")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "coverage_confirmed.png",
                        0.6, 1.45, 12.1, 4.9)
    caption(s, 0.6, 6.45, 12.1,
            "左：加权覆盖率 C_w；右：累计确认人数 N(t)。V3 在 909 s 救完 12 人，最近优先 981 s，不协作停在 5 人左右。")

    s = page("V3 的 AUC 最高，但最终确认人数不是最多", "METRIC COMPARISON")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "summary_bars.png",
                        1.0, 1.4, 7.4, 5.4)
    bullets(s, 8.6, 1.6, 3.9, 4.8, [
        ("V3：", "AUC 9.06，任务 1395 s。"),
        ("不协作：", "AUC 4.41，确认 5.19。"),
        ("最近：", "确认 11.50，但全确认晚 72 s。"),
        ("只扫不核：", "确认恒为 0。"),
    ], 10.5, gap=8)

    s = page("一张地图看懂 V3 在场景里怎么工作", "EXAMPLE MAP")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "example_map.png",
                        0.7, 1.45, 6.6, 5.4)
    bullets(s, 7.5, 1.6, 4.9, 4.9, [
        ("深色团块：", "居民区，先验 0.85。"),
        ("细棕线：", "弯曲道路，先验 0.40。"),
        ("灰色半透明：", "烟雾，越深 β 越大。"),
        ("蓝色三角：", "3 个外围基地。"),
        ("绿点 / 红叉：", "真人 / 假点（仅用于展示）。"),
        ("彩色细线：", "12 架航迹，长直线为条带，斜线为转场。"),
    ], 10.5, gap=7)

    s = page("覆盖从高嫌疑区向外长", "SNAPSHOTS")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "snapshots.png",
                        0.5, 1.5, 12.3, 4.9)
    caption(s, 0.5, 6.45, 12.3,
            "t=0 / 中段 / 结束：绿色为已覆盖格点；高嫌疑区先被覆盖，低嫌疑区后补。")

    s = page("一架无人机核实时，最近的队友在 1–2 分钟内偏转过去", "VERIFICATION EVENT")
    pic, w, h = fit_pic(s, ASSETS / "event_trails.png", 0.8, 1.5, 5.4, 5.2)
    bullets(s, 6.6, 1.6, 5.8, 4.9, [
        ("触发：", "某架扫到候选，进入 VERIFY，原地悬停 8–52 s。"),
        ("释放：", "它未完成的块回到池子。"),
        ("补位：", "最近的、刚完成手头区域的飞机接手。"),
        ("观测：", "红圈为核实点；周围航迹在随后 1–2 分钟内明显向该区域偏转。"),
    ], 11, gap=9)

    s = page("V3 花 3.6% 的时间核实，换回 11.28 个确认", "COST OF VERIFICATION")
    pic, w, h = fit_pic(s, ASSETS / "fake_share.png", 0.7, 1.5, 6.2, 2.4)
    table(s, 0.8, 4.2, 6.2, [
        ["项目", "数值"],
        ["平均核实次数", "18.7 次"],
        ["全队核实耗时", "606 s（每架 50 s）"],
        ["占任务时长", "3.6%"],
        ["换回确认", "11.28 人"],
    ], [2.2, 4.0], font=10.5, row_h=0.48, first_bold=True)
    bullets(s, 7.4, 1.6, 5.0, 4.8, [
        ("值得：", "3.6% 的时间换 11 个确认。"),
        ("浪费：", "40% 的核实花在假点上。"),
        ("改进：", "低嫌疑候选延后，或由更近的飞机代核。"),
    ], 11, gap=9)

    s = page("固定条带在非凸形状下崩溃；只扫不核确认 0", "FAILURE CASES")
    pic, w, h = fit_pic(s, ASSETS / "no_coop_map.png", 0.7, 1.5, 5.4, 4.6)
    card(s, 6.5, 1.55, 6.0, 2.0, "不协作：覆盖停在 41%",
         "条带落在空白区或跨分支，12 架各扫各的，核实时不释放，坠机不补。", RED, 13, 10.5)
    card(s, 6.5, 3.75, 6.0, 2.0, "只扫不核：确认恒为 0",
         "覆盖 89%、T90 1064 s，但从不核实；扫描只揭示候选，核实才是产出。", "4E6E8E", 13, 10.5)
    textbox(s, 0.7, 6.35, 12.0, 0.5,
            "两个对照说明：不协作会漏， 不核实等于没救。", 10.5, MUTED)

    s = page("V3 与最近优先只差 1.3%，因为 12 架对 5–8 km² 已经过供给", "DISCUSSION")
    bullets(s, 0.8, 1.55, 6.6, 4.6, [
        ("主对比：", "V3 vs 不协作，AUC 2.05 倍。"),
        ("次对比：", "V3 vs 最近，AUC 高 1.3%，全确认快 72 s。"),
        ("原因：", "12 架、33 min 对 5–8 km² 余量太大，策略差异被稀释。"),
    ], 11.5, gap=10)
    rect(s, 7.6, 1.6, 4.8, 2.2, BG, None)
    textbox(s, 7.85, 1.78, 4.3, 0.3, "关键对照", 10, BLUE, True)
    textbox(s, 7.85, 2.15, 4.3, 1.5,
            "两组都是 12 架、同一张图、同一批候选。\n\n"
            "唯一的差别是：一组各飞各的，一组由调度器分工并补位。", 11, INK, spacing=1.4)

    s = page("三条结果是否达成", "CONCLUSION")
    rows = [["结果", "是否达成", "证据"],
            ["AUC_c 高于不协作", "是", "9.06 vs 4.41（2.05 倍）"],
            ["续航内救完 12 人", "是", "909 s 全确认，30/32 局达标"],
            ["核实代价 <5%", "是", "3.6% 任务时间"]]
    table(s, 0.8, 1.6, 11.7, rows, [4.2, 2.2, 5.3], font=11, row_h=0.9, first_bold=True)
    textbox(s, 0.8, 5.5, 11.7, 1.0,
            "结论：在同样 12 架、同样地图的条件下，协作把 AUC_c 提高一倍，把全确认时间压到 909 s；"
            "代价是 3.6% 的核实时间。", 11.5, INK, spacing=1.4)

    # ---------------------------------------------------------------- 06
    s = new(); idx[0] += 1; divider(s, "06", "迭代与计划", "ITERATION AND NEXT STEPS")

    s = page("三个版本：从“能跑”到“能协作”", "THREE VERSIONS")
    pics = [(ASSETS / "v1_preview.gif", "V1", "1 km² 正方形\n之字形覆盖\n概率检测"),
            (ASSETS / "v2_preview.gif", "V2", "随机多边形\n点贪心\n先验任务池"),
            (ASSETS / "v3_preview.gif", "V3", "16 张形状\n区域认领\n条带扫掠")]
    for i, (path, tag, desc) in enumerate(pics):
        x = 0.55 + i * 4.15
        pic, w, h = fit_pic(s, path, x, 1.5, 3.9, 3.9)
        pic.left = Inches(x + (3.9 - w) / 2)
        textbox(s, x, 5.55, 3.9, 0.35, tag, 15, BLUE, True, PP_ALIGN.CENTER, font="Arial")
        textbox(s, x, 5.95, 3.9, 0.9, desc.split("\n"), 10, INK,
                align=PP_ALIGN.CENTER, spacing=1.25, space_after=1)
    textbox(s, 0.55, 6.85, 12.2, 0.25,
            "三张均为动画 GIF，放映时自动播放；源文件在 exp01 / exp02 / exp03 目录。", 8.5, MUTED)

    s = page("我修正了三次，每次先怀疑模型再调参数", "THREE CORRECTIONS")
    rows = [["阶段", "现象", "原因", "修正"],
            ["V1 检测", "10/10 全部找到", "多机互相重置，重复抽样", "每机每次飞越只判一次"],
            ["V1 覆盖", "99.9%，边角漏", "转弯切角", "航线端点外扩"],
            ["V2 策略", "路径碎、开局扎堆", "点贪心无区域承诺", "改成区域认领 + 条带"],
            ["V3 评分", "90% 死值", "覆盖率可被“飞得快”刷高", "改为 AUC_c，T90 只报告"]]
    table(s, 0.8, 1.5, 11.7, rows, [1.5, 3.0, 4.1, 3.1], font=9.5, row_h=0.78, first_bold=True)
    textbox(s, 0.8, 6.25, 11.7, 0.4,
            "原则：先检查模型是否在“帮忙作弊”，再调参数。", 10.5, MUTED)

    s = page("当前不足：路径、差距、假点、简化", "LIMITATIONS")
    bullets(s, 0.8, 1.55, 11.6, 4.8, [
        ("路径质量：", "区域与航线之间仍有转场斜线，覆盖效率约 50–60%。"),
        ("策略差距：", "V3 只比最近优先高 1.3%，过供给掩盖了差异。"),
        ("假点代价：", "40% 的核实花在假点上，尚未做“低嫌疑延后”。"),
        ("建模简化：", "检测理想、通信理想、单架次、候选静止、同构机队。"),
        ("统计量：", "32 张图，够看趋势，不够做显著性检验。"),
    ], 12.5, gap=11)

    s = page("下一步：V3 优化与 V4 计划", "NEXT STEPS")
    textbox(s, 0.8, 1.5, 11.7, 0.3, "V3 优化（先做）", 13, BLUE, True)
    bullets(s, 0.8, 1.9, 5.6, 3.6, [
        ("路径：", "带转场代价的航线排序，减少斜线。"),
        ("规模：", "缩短续航或扩大地图，让差异显现。"),
        ("假点：", "低嫌疑延后核实，或由更近的飞机代核。"),
    ], 10.5, gap=8)
    textbox(s, 6.8, 1.5, 5.7, 0.3, "V4 计划（开题后）", 13, BLUE, True)
    bullets(s, 6.8, 1.9, 5.7, 3.6, [
        ("V4-a 行为克隆：", "用 V3 在 1000 张图上录决策，训一个小网络。"),
        ("V4-b 特权教师：", "教师看真值，学生只看嫌疑分。"),
        ("评价：", "与 V3 的决策一致率、4 张未见形状上的 AUC_c。"),
    ], 10.5, gap=8)
    textbox(s, 0.8, 5.8, 11.7, 0.8,
            "V4 不改目标函数，只改“看态势→选区域”的策略；V3 仍是基线。", 10.5, MUTED)

    # 结束页移到最后
    lst = prs.slides._sldIdLst
    end_sld = list(lst)[1]
    lst.remove(end_sld)
    lst.append(end_sld)

    prs.save(str(OUT2))
    print("saved", OUT2, "slides", len(prs.slides))


if __name__ == "__main__":
    main()
