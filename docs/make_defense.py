# -*- coding: utf-8 -*-
"""生成课程设计答辩 PPT（基于深圳大学模板）。"""

import copy
import re
import sys
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.packuri import PackURI
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(r"D:\xunihuanjing")
TPL = Path(r"C:\Users\person\Desktop\ppt\论文答辩PPT模板\02_清新简约·浅色留白\02_简洁大方校徽版答辩_25页_深圳大学.pptx")
ASSETS = ROOT / "docs" / "ppt_assets"
EXP = ROOT / "uav_swarm" / "experiments"
OUT = ROOT / "docs" / "答辩_无人机集群协同搜索_A2.pptx"

BLUE = "3A5A7A"
LIGHT = "8FA8C8"
PALE = "DCE4EE"
BG = "F5F6F8"
INK = "333333"
MUTED = "6E7B8B"
RED = "B85450"
GREEN = "5B7F5B"

TITLE_FONT = "宋体"
BODY_FONT = "微软雅黑"


def rgb(h):
    return RGBColor.from_string(h)


def style(run, size=14, bold=False, color=INK, font=BODY_FONT):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = rgb(color)
    run.font.name = font
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = rpr.makeelement(qn("a:ea"), {})
        latin = rpr.find(qn("a:latin"))
        if latin is not None:
            latin.addnext(ea)
        else:
            rpr.append(ea)
    ea.set("typeface", font)


def textbox(slide, x, y, w, h, lines, size=14, color=INK, bold=False,
            align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.2,
            space_after=4, font=BODY_FONT, margins=(0, 0, 0, 0)):
    if not isinstance(bold, bool):       # 允许把 align 直接当第 8 个参数传
        align = bold
        bold = False
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left, tf.margin_right = Inches(margins[0]), Inches(margins[1])
    tf.margin_top, tf.margin_bottom = Inches(margins[2]), Inches(margins[3])
    for i, line in enumerate(lines if isinstance(lines, list) else [lines]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        p.space_after = Pt(space_after)
        r = p.add_run()
        r.text = line
        style(r, size, bold, color, font)
    return box


def bullet_para(p, char="•", color=LIGHT, indent=210000):
    ppr = p._p.get_or_add_pPr()
    ppr.set("marL", str(indent))
    ppr.set("indent", str(-indent))
    for tag in ("a:buClr", "a:buFont", "a:buChar", "a:buNone"):
        e = ppr.find(qn(tag))
        if e is not None:
            ppr.remove(e)
    bc = ppr.makeelement(qn("a:buClr"), {})
    c = bc.makeelement(qn("a:srgbClr"), {"val": color})
    bc.append(c)
    ppr.append(bc)
    ppr.append(ppr.makeelement(qn("a:buFont"), {"typeface": "Arial"}))
    ppr.append(ppr.makeelement(qn("a:buChar"), {"char": char}))


def bullets(slide, x, y, w, h, items, size=14, color=INK, gap=7, spacing=1.25):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, item in enumerate(items):
        lead, body = item if isinstance(item, tuple) else ("", item)
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.line_spacing = spacing
        p.space_after = Pt(gap)
        bullet_para(p)
        if lead:
            r = p.add_run()
            r.text = lead
            style(r, size, True, BLUE)
        r2 = p.add_run()
        r2.text = body
        style(r2, size, False, color)
    return box


def rect(slide, x, y, w, h, fill=None, line=None, radius=0.04, lw=1.0):
    shp = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,
                                 Inches(x), Inches(y), Inches(w), Inches(h))
    shp.adjustments[0] = radius
    if fill:
        shp.fill.solid()
        shp.fill.fore_color.rgb = rgb(fill)
    else:
        shp.fill.background()
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(lw)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    style_el = shp._element.find(qn("p:style"))
    if style_el is not None:
        shp._element.remove(style_el)
    return shp


def arrow(slide, x, y, w, h, color=LIGHT, direction="right"):
    m = {"right": MSO_SHAPE.RIGHT_ARROW, "down": MSO_SHAPE.DOWN_ARROW,
         "left": MSO_SHAPE.LEFT_ARROW}
    shp = slide.shapes.add_shape(m[direction], Inches(x), Inches(y), Inches(w), Inches(h))
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(color)
    shp.line.fill.background()
    shp.shadow.inherit = False
    st = shp._element.find(qn("p:style"))
    if st is not None:
        shp._element.remove(st)
    return shp


def header(slide, zh, en, idx):
    textbox(slide, 0.8, 0.38, 11.73, 0.6, zh, 25, BLUE, True,
            PP_ALIGN.CENTER, font=TITLE_FONT)
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1.05), Inches(1.06),
                                  Inches(11.23), Inches(0.012))
    line.fill.solid()
    line.fill.fore_color.rgb = rgb(PALE)
    line.line.fill.background()
    line.shadow.inherit = False
    for dx in (5.96, 7.30):
        d = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(dx), Inches(1.025),
                                   Inches(0.075), Inches(0.075))
        d.fill.solid()
        d.fill.fore_color.rgb = rgb(LIGHT)
        d.line.fill.background()
        d.shadow.inherit = False
    textbox(slide, 2.5, 1.10, 8.33, 0.25, en, 9.5, LIGHT, False,
            PP_ALIGN.CENTER, font="Arial")
    textbox(slide, 0.8, 7.12, 6.0, 0.22, "深圳大学 · 无人载具系统课程设计", 8.5, MUTED)
    textbox(slide, 11.6, 7.12, 1.0, 0.22, f"{idx:02d}", 9, MUTED, align=PP_ALIGN.RIGHT)


def divider(slide, num, zh, en):
    textbox(slide, 0.95, 2.25, 3.2, 1.7, num, 92, PALE, True, font=TITLE_FONT)
    textbox(slide, 4.45, 2.72, 8.2, 0.9, zh, 38, BLUE, True, font=TITLE_FONT)
    textbox(slide, 4.47, 3.62, 8.0, 0.35, en, 11, LIGHT, False, font="Arial")
    line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(4.18), Inches(2.55),
                                  Inches(0.05), Inches(1.55))
    line.fill.solid()
    line.fill.fore_color.rgb = rgb(LIGHT)
    line.line.fill.background()
    line.shadow.inherit = False
    badge = rect(slide, 11.45, 0.62, 1.15, 0.46, None, LIGHT, radius=0.2)
    textbox(slide, 11.45, 0.70, 1.15, 0.28, "PART", 10, BLUE, True, PP_ALIGN.CENTER)


def table(slide, x, y, w, rows, widths, font=10, header_fill=BLUE,
          row_h=0.34, first_bold=False):
    nr, nc = len(rows), len(rows[0])
    gf = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w),
                                Inches(row_h * nr))
    tbl = gf.table
    tbl.horz_banding = False
    tbl.first_row = True
    for i, cw in enumerate(widths):
        tbl.columns[i].width = Inches(cw)
    for ri, row in enumerate(rows):
        tbl.rows[ri].height = Inches(row_h)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            cell.margin_left = Inches(0.08)
            cell.margin_right = Inches(0.04)
            cell.margin_top = Inches(0.02)
            cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(header_fill if ri == 0 else
                                           ("FFFFFF" if ri % 2 else "F4F6F9"))
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if ci > 0 else PP_ALIGN.LEFT
            r = p.add_run()
            r.text = str(val)
            style(r, font, ri == 0 or (first_bold and ci == 0),
                  "FFFFFF" if ri == 0 else INK)
    return tbl


def fit_pic(slide, path, x, y, max_w, max_h):
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(max_w / iw, max_h / ih)
    w, h = iw * scale, ih * scale
    return slide.shapes.add_picture(str(path), Inches(x), Inches(y),
                                    Inches(w), Inches(h)), w, h


def caption(slide, x, y, w, text):
    textbox(slide, x, y, w, 0.3, text, 9, MUTED, align=PP_ALIGN.CENTER)


def card(slide, x, y, w, h, head, body, accent=BLUE, head_size=13, body_size=10.5):
    rect(slide, x, y, w, h, BG, None)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                                 Inches(0.06), Inches(h))
    bar.fill.solid()
    bar.fill.fore_color.rgb = rgb(accent)
    bar.line.fill.background()
    bar.shadow.inherit = False
    textbox(slide, x + 0.22, y + 0.16, w - 0.36, 0.32, head, head_size, BLUE, True)
    textbox(slide, x + 0.22, y + 0.52, w - 0.38, h - 0.6, body, body_size, INK,
            spacing=1.25)


# ------------------------------------------------------------------ 封面


def iter_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6:
            yield from iter_shapes(sh.shapes)
        else:
            yield sh


def replace_text(shape, mapping):
    if not shape.has_text_frame:
        return
    for p in shape.text_frame.paragraphs:
        full = "".join(r.text for r in p.runs)
        for key, (val, size, bold, color, font) in mapping.items():
            if key in full:
                for r in p.runs:
                    r.text = ""
                if not p.runs:
                    r = p.add_run()
                else:
                    r = p.runs[0]
                r.text = val
                style(r, size, bold, color, font)
                break


def edit_cover(slide):
    mapping = {
        "通用毕业答辩模板": ("灾害搜救场景下", 32, True, BLUE, TITLE_FONT),
        "xxx院系专业": ("无人载具系统 · 课程设计", 14, False, BLUE, BODY_FONT),
        "主讲：优品": ("汇报人：______", 11, False, BLUE, BODY_FONT),
        "时间：xxx": ("2026.11", 11, False, "FFFFFF", BODY_FONT),
        "06/10": ("2026", 12, False, BLUE, BODY_FONT),
        "202": ("2026", 34, True, BLUE, TITLE_FONT),
        "Click here to enter": ("SEARCH  ·  VERIFY  ·  GUIDE", 11, False, LIGHT, "Arial"),
    }
    for sh in iter_shapes(slide.shapes):
        replace_text(sh, mapping)

    # 封面文字重新排版：标题两行居中，副标题与信息条加宽
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        t = sh.text_frame.text.strip()
        if t.startswith("灾害搜救场景下"):
            sh.left, sh.top = Inches(1.0), Inches(2.55)
            sh.width, sh.height = Inches(11.3), Inches(1.65)
            tf = sh.text_frame
            tf.word_wrap = True
            tf.clear()
            for i, line in enumerate(["灾害搜救场景下", "无人机集群协同搜索仿真"]):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.alignment = PP_ALIGN.CENTER
                p.line_spacing = 1.15
                r = p.add_run()
                r.text = line
                style(r, 32, True, BLUE, TITLE_FONT)
        elif t.startswith("无人载具系统"):
            sh.left, sh.top = Inches(3.55), Inches(4.38)
            sh.width, sh.height = Inches(6.2), Inches(0.42)
            sh.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
            for r in sh.text_frame.paragraphs[0].runs:
                style(r, 15, False, BLUE, BODY_FONT)
        elif t.startswith("汇报人"):
            sh.left, sh.width = Inches(4.55), Inches(1.95)
        elif t.startswith("2026.11"):
            sh.left, sh.width = Inches(6.85), Inches(1.95)


def edit_end(slide):
    mapping = {
        "感谢您的欣赏": ("感谢各位老师", 40, True, BLUE, TITLE_FONT),
        "Click here to enter": ("请批评指正", 14, False, MUTED, BODY_FONT),
        "xxx院系专业": ("无人载具系统 · 课程设计", 13, False, BLUE, BODY_FONT),
        "THNAK YOU": ("THANK YOU", 12, False, "FFFFFF", "Arial"),
        "06/10": ("2026", 12, False, BLUE, BODY_FONT),
        "202": ("2026", 34, True, BLUE, TITLE_FONT),
    }
    for sh in iter_shapes(slide.shapes):
        replace_text(sh, mapping)
    for sh in slide.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip().startswith("无人载具系统"):
            sh.left, sh.width = Inches(3.55), Inches(6.2)
            sh.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER


def main():
    prs = Presentation(str(TPL))
    # 只保留封面（0）和结束页（23）
    lst = prs.slides._sldIdLst
    ids = list(lst)
    for i, sld in enumerate(ids):
        if i not in (0, 23):
            rId = sld.get(qn("r:id"))
            prs.part.drop_rel(rId)
            lst.remove(sld)

    cover = prs.slides[0]
    edit_cover(cover)
    end = prs.slides[1]
    edit_end(end)

    # 重新编号，避免新增幻灯片时 partname 冲突（原 slide24 会被重复使用）
    for i, sld in enumerate(prs.slides, 1):
        sld.part.partname = PackURI(f"/ppt/slides/slide{i}.xml")

    blank = prs.slide_layouts[1]

    def new():
        return prs.slides.add_slide(blank)

    # 把结束页挪到最后：先记下元素，删除后重建？简单做法：最后再调整顺序
    # python-pptx 不能直接移动，改为在最后把结束页的 XML 移到最后
    idx = [2]

    def page(zh, en):
        s = new()
        idx[0] += 1
        header(s, zh, en, idx[0])
        return s

    # ---------------- 目录
    s = new(); idx[0] += 1
    textbox(s, 0.8, 0.55, 11.7, 0.6, "目  录", 30, BLUE, True, PP_ALIGN.CENTER, font=TITLE_FONT)
    textbox(s, 2.5, 1.12, 8.3, 0.3, "CONTENTS", 10, LIGHT, False, PP_ALIGN.CENTER, font="Arial")
    items = [("01", "研究背景与问题", "场景、流程、研究缺口"),
             ("02", "系统总体设计", "分层、模块、参数、假设"),
             ("03", "A2 版本实现", "地图、区域、核实、目标函数"),
             ("04", "仿真实验与结果", "32 图 × 5 策略"),
             ("05", "版本迭代与计划", "三版对比、不足、C 版")]
    for i, (n, t, d) in enumerate(items):
        y = 1.95 + i * 0.98
        textbox(s, 1.1, y, 0.9, 0.55, n, 24, PALE, True, font="Arial")
        textbox(s, 2.05, y - 0.02, 4.4, 0.42, t, 18, BLUE, True)
        textbox(s, 2.07, y + 0.40, 6.4, 0.3, d, 10.5, MUTED)
        ln = slide_ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(2.05), Inches(y + 0.72),
                                           Inches(9.8), Inches(0.008))
        ln.fill.solid(); ln.fill.fore_color.rgb = rgb(PALE); ln.line.fill.background()
        ln.shadow.inherit = False

    # ---------------- 01
    s = new(); idx[0] += 1; divider(s, "01", "研究背景与问题", "BACKGROUND AND PROBLEM")

    s = page("灾害搜救的任务特征", "TASK CHARACTERISTICS OF DISASTER SEARCH AND RESCUE")
    cards = [
        ("时间窗紧", "地震、山火、坍塌的黄金救援期约 72 h，前 6 h 的发现速度对生存率影响最大。", RED),
        ("空间大且破碎", "典型搜索区域 5–8 km²，道路中断、地形起伏，地面队伍难以快速覆盖。", BLUE),
        ("信息不完备", "受灾者位置未知，只能依据居民区、道路、地形给出先验概率。", BLUE),
        ("作业风险高", "余震、烟尘、结构二次坍塌，人员近距离搜索风险大。", RED),
    ]
    for i, (h, b, c) in enumerate(cards):
        card(s, 0.8 + (i % 2) * 6.0, 1.65 + (i // 2) * 2.35, 5.6, 2.0, h, b, c, 15, 11.5)
    textbox(s, 0.8, 6.55, 11.7, 0.3,
            "结论：需要一种能够快速铺开、承受单机损失、并把“发现—核实—引导”串起来的搜索方式。",
            11.5, MUTED)

    s = page("无人机集群的适用性", "WHY A UAV SWARM")
    bullets(s, 0.8, 1.65, 6.6, 4.6, [
        ("单机覆盖有限：", "25 min、10 m/s 的航程约 15 km，按 100 m 扫掠宽只能覆盖 1–1.5 km²。"),
        ("集群并行：", "12 架可在一次起降内覆盖 5–8 km²，且能同时处理多个高嫌疑区。"),
        ("抗损：", "单机失效后，其余飞机可以接手其未完成区域，任务不中断。"),
        ("低成本、可重复：", "无人员风险；仿真可反复运行，便于比较不同策略。"),
    ], 13.5, gap=11)
    table(s, 7.55, 1.75, 4.95, [
        ["维度", "单机", "12 架集群"],
        ["单架次覆盖", "1–1.5 km²", "12–18 km²"],
        ["任务时间", "长", "短"],
        ["单点失效", "任务中断", "可补位"],
        ["通信需求", "低", "高（本文理想化）"],
    ], [1.35, 1.55, 2.05], font=10, row_h=0.52, first_bold=True)

    s = page("问题定义", "PROBLEM FORMULATION")
    textbox(s, 0.8, 1.6, 7.0, 1.0,
            "某山区发生 6.8 级地震，5–8 km² 区域内分布居民区、道路、林地与烟尘；"
            "通信基站受损，12 架无人机从外围 3 个临时基地起飞。", 14, INK, spacing=1.35)
    chips = [("区域", "5–8 km²"), ("机队", "12 架"), ("续航", "33 min"), ("基地", "3 个，随机")]
    for i, (k, v) in enumerate(chips):
        x = 0.8 + (i % 2) * 3.55
        y = 3.0 + (i // 2) * 1.0
        rect(s, x, y, 3.3, 0.82, BG, None)
        textbox(s, x + 0.18, y + 0.10, 1.0, 0.25, k, 9.5, MUTED)
        textbox(s, x + 0.18, y + 0.38, 2.9, 0.35, v, 15, BLUE, True)
    rect(s, 8.0, 1.6, 4.55, 3.6, BLUE, None)
    textbox(s, 8.28, 1.82, 4.0, 0.3, "核心问题", 10, PALE)
    textbox(s, 8.28, 2.2, 4.0, 2.7,
            "在有限续航与不确定先验下，如何划分搜索区域、何时停下核实、"
            "其余飞机如何补位，使“救人曲线下的面积”最大？", 15.5, "FFFFFF", True, spacing=1.35)
    textbox(s, 0.8, 5.55, 11.7, 0.9,
            "评价口径：AUC_c（平均已救人数）为主；T90 为里程碑；最终确认人数、首次确认时间、核实代价为辅。",
            11.5, MUTED)

    s = page("真实搜救流程", "SEARCH → VERIFY → CONFIRM → GUIDE")
    steps = [("发现", "检测器给出候选\n飞手复核", "秒级"),
             ("核实", "悬停变焦或下降\n确认是否为人", "8–60 s"),
             ("确认", "记录坐标、拍照\n上报指挥", "秒级"),
             ("引导", "喊话安抚\n给出方位", "10–20 s"),
             ("移交", "地面队接手\n无人机可中继", "分钟级")]
    for i, (h, b, t) in enumerate(steps):
        x = 0.8 + i * 2.45
        rect(s, x, 1.8, 2.1, 1.9, BG, None)
        textbox(s, x, 1.95, 2.1, 0.35, h, 16, BLUE, True, PP_ALIGN.CENTER)
        textbox(s, x + 0.15, 2.38, 1.8, 0.8, b, 10.5, INK, align=PP_ALIGN.CENTER, spacing=1.25)
        textbox(s, x, 3.35, 2.1, 0.25, t, 9.5, MUTED, align=PP_ALIGN.CENTER)
        if i < 4:
            arrow(s, x + 2.13, 2.55, 0.28, 0.28)
    textbox(s, 0.8, 4.15, 11.7, 1.6,
            "本文聚焦“发现—核实—引导”三段：扫到候选后由发现者原地核实；确认为真人后悬停广播；"
            "核实期间该机负责的区域释放，由其余飞机按距离与剩余负载接手。", 13, INK, spacing=1.4)
    textbox(s, 0.8, 5.55, 11.7, 0.9,
            "说明：真实作业中核实多由飞手变焦完成，本文以固定耗时抽象；检测与通信按理想化处理。",
            10.5, MUTED)

    s = page("研究现状与缺口", "RELATED WORK AND GAP")
    for i, (h, b) in enumerate([
        ("覆盖路径规划", "之字形、螺旋、基于先验的贝叶斯搜索；多假设静态区域。"),
        ("多机任务分配", "Voronoi 分区、CBBA 拍卖、强化学习；多在理想通信下验证。"),
        ("灾害感知", "烟尘下检测、红外融合；与上层搜索决策脱节。"),
    ]):
        card(s, 0.8 + i * 4.0, 1.65, 3.75, 2.5, h, b, BLUE, 14, 11)
    rect(s, 0.8, 4.5, 11.7, 1.5, "FBF3F2", None)
    textbox(s, 1.05, 4.68, 11.2, 1.15,
            "缺口：① 覆盖与“发现后怎么办”割裂；② 通信、失效、烟尘多被理想化；"
            "③ 指标不统一，缺少可复现的对比基线。", 13, INK, spacing=1.35)

    s = page("本文工作与技术路线", "CONTRIBUTIONS AND ROADMAP")
    steps = ["随机场景\n16 张形状", "区域划分\n先验种子 + BFS", "条带扫掠\n100 m 航线",
             "核实与补位\n释放 / 接手", "评价\nAUC_c"]
    for i, t in enumerate(steps):
        x = 0.8 + i * 2.42
        rect(s, x, 1.8, 2.1, 1.2, "FFFFFF", LIGHT)
        textbox(s, x + 0.1, 1.95, 1.9, 0.9, t, 11.5, BLUE, True, PP_ALIGN.CENTER, spacing=1.2)
        if i < 4:
            arrow(s, x + 2.13, 2.25, 0.26, 0.26)
    bullets(s, 0.8, 3.6, 11.6, 2.6, [
        ("系统：", "实现 12 架、5–8 km²、16 种形状、含烟雾与真假候选的轻量仿真平台。"),
        ("方法：", "先验种子 + 测地 BFS 划分区域，区域内部条带扫掠，核实时动态补位。"),
        ("评价：", "以 AUC_c 为主分，T90 为里程碑，给出 32 图 × 5 策略的可复现对比。"),
    ], 12.5, gap=9)

    # ---------------- 02
    s = new(); idx[0] += 1; divider(s, "02", "系统总体设计", "SYSTEM DESIGN")

    s = page("仿真环境与平台配置", "SIMULATION SETUP")
    table(s, 0.8, 1.55, 7.0, [
        ["项目", "取值"],
        ["语言 / 库", "Python 3.13，numpy 2.5，matplotlib 3.11"],
        ["地图", "16 张手工形状，5–8 km²"],
        ["栅格", "20 m × 20 m"],
        ["机队", "12 架，120 Wh ≈ 33 min"],
        ["基地", "边界随机 3 个，任意点可回收"],
        ["候选点", "12 真 + 8 假，扫到才揭示"],
        ["随机种子", "1000–1031（测试集）"],
    ], [1.35, 5.6], font=10, row_h=0.5, first_bold=True)
    textbox(s, 8.15, 1.6, 4.4, 0.3, "设计取舍", 12, BLUE, True)
    bullets(s, 8.15, 1.98, 4.35, 3.9, [
        ("轻量：", "一次仿真 0.3–0.7 s，可跑数十张图。"),
        ("可复现：", "固定随机种子，结果文件逐字一致。"),
        ("可对比：", "换策略只改 policy，其余模块不动。"),
        ("无硬件：", "全部在 CPU 上运行，不依赖显卡。"),
    ], 11, gap=8)

    s = page("分层架构", "LAYERED ARCHITECTURE")
    layers = [("场景层", "shapes.py / terrain.py", "16 张形状、居民区、道路、烟雾、基地、候选点"),
              ("状态层", "world.py", "覆盖判定、候选揭示、有效半径 R_eff、加权覆盖 C_w"),
              ("决策层", "blocks.py / policy.py", "50 m 块、先验种子分区、条带扫掠、区域认领"),
              ("执行层", "uav.py / sim.py", "状态机、能耗、核实、广播、补位、坠机"),
              ("评价层", "metrics.py / viz.py", "AUC_c、T90、确认时间、图表")]
    for i, (a, b, c) in enumerate(layers):
        y = 1.55 + i * 1.04
        rect(s, 0.8, y, 2.0, 0.85, BLUE if i % 2 == 0 else "4E6E8E", None)
        textbox(s, 0.8, y + 0.22, 2.0, 0.4, a, 13, "FFFFFF", True, PP_ALIGN.CENTER)
        textbox(s, 3.0, y + 0.06, 2.6, 0.3, b, 10.5, BLUE, True)
        textbox(s, 3.0, y + 0.38, 9.4, 0.4, c, 10, INK)
        if i < 4:
            arrow(s, 1.65, y + 0.87, 0.28, 0.15, PALE, "down")

    s = page("模块职责", "MODULE RESPONSIBILITIES")
    table(s, 0.8, 1.5, 11.7, [
        ["文件", "职责", "关键输出"],
        ["shapes.py", "16 张手工灾区形状，缩放/旋转", "多边形顶点"],
        ["terrain.py", "居民区、弯曲道路、水体、烟雾、基地、候选点", "先验图、β 场、候选列表"],
        ["blocks.py", "50 m 块、先验种子、测地 BFS、条带扫掠", "区域与航点序列"],
        ["world.py", "覆盖、候选揭示、R_eff、C_w", "覆盖掩码、权重"],
        ["uav.py", "搜索/核实/广播/返航/坠机状态机", "轨迹、能耗、确认"],
        ["policy.py", "5 种区域认领策略", "种子或条带"],
        ["sim.py", "主循环、区域分配、补位、停止", "历史序列"],
        ["metrics.py", "AUC_c、T90、确认时间", "指标字典"],
    ], [1.55, 6.2, 3.95], font=9.5, row_h=0.5, first_bold=True)

    s = page("关键参数", "KEY PARAMETERS")
    table(s, 0.8, 1.5, 11.7, [
        ["符号", "含义", "取值"],
        ["R0", "无烟时视场半径 = h·tan(FOV/2)", "56 m（h=80 m，FOV=70°）"],
        ["β", "烟雾消光系数", "0–0.20"],
        ["R_eff", "有效识别半径 = R0·exp(−7.7β)", "21–56 m"],
        ["t_v(s)", "核实耗时，U 形函数", "8–52 s（+300β）"],
        ["P_hover / P_cruise", "悬停 / 巡航功率", "110 W / 106 W（巡航合计 216 W）"],
        ["E", "电池容量", "120 Wh ≈ 33 min"],
        ["N̂", "情报估计人数（停止规则）", "默认 15，可调"],
        ["ε", "剩余人数阈值", "0.8 人"],
    ], [1.7, 5.4, 4.6], font=10, row_h=0.5, first_bold=True)

    s = page("一次仿真的执行流程", "SIMULATION LOOP")
    steps = [("读配置", "合并 platform.yaml 与实验覆盖"),
             ("建场景", "形状、地形、烟雾、基地、候选"),
             ("分区域", "先验种子 + 测地 BFS"),
             ("扫掠", "条带航点，逐块覆盖"),
             ("核实", "候选揭示，原地悬停"),
             ("补位", "释放区域，队友接手"),
             ("记录", "每 5 s 存覆盖率与确认数"),
             ("评价", "AUC_c、T90、确认时间")]
    for i, (h, b) in enumerate(steps):
        col, row = i % 2, i // 2
        x = 0.8 + col * 5.95
        y = 1.55 + row * 1.25
        rect(s, x, y, 0.55, 0.55, BLUE if i < 4 else "4E6E8E", None, radius=0.5)
        textbox(s, x, y + 0.11, 0.55, 0.3, str(i + 1), 12, "FFFFFF", True, PP_ALIGN.CENTER)
        textbox(s, x + 0.72, y + 0.03, 1.6, 0.3, h, 12.5, BLUE, True)
        textbox(s, x + 2.3, y + 0.05, 3.5, 0.45, b, 10, MUTED)

    s = page("建模假设", "ASSUMPTIONS")
    rows = [
        ["假设", "具体处理", "影响"],
        ["检测理想", "覆盖到即发现候选，不模拟漏检", "问题聚焦调度，不聚焦检测"],
        ["通信理想", "候选与区域认领全队实时共享", "偏集中式信息、分布式决策"],
        ["单架次", "不换电、不重复起降", "续航是硬约束"],
        ["核实必成", "花够时间即可判定真假", "不确定性只在“何时核”"],
        ["候选静止", "受灾者不移动", "搜索问题可静态化"],
        ["同构机队", "12 架参数相同", "暂不涉及异构调度"],
    ]
    table(s, 0.8, 1.55, 11.7, rows, [1.8, 6.0, 3.9], font=10, row_h=0.62, first_bold=True)

    # ---------------- 03
    s = new(); idx[0] += 1; divider(s, "03", "A2 版本实现", "IMPLEMENTATION OF A2")

    s = page("地图：16 张手工形状", "MAP SHAPES")
    pic, w, h = fit_pic(s, ASSETS / "shape_gallery.png", 0.8, 1.5, 6.3, 5.2)
    bullets(s, 7.35, 1.6, 5.1, 4.9, [
        ("为什么手工：", "全随机形状难以训练与复现；固定 16 张可控制变量。"),
        ("随机化：", "每局随机缩放、旋转、翻转，内部地形重新采样。"),
        ("训练/测试：", "0–11 训练，12–15 测试，C 版用未见形状评估泛化。"),
        ("面积：", "每张缩放到 5–8 km²，保证与 12 架、33 min 的能力匹配。"),
    ], 11.5, gap=9)

    s = page("地形与先验", "TERRAIN AND PRIOR")
    textbox(s, 0.8, 1.5, 6.3, 0.3, "先验不是真值，而是“哪里更可能有人”的主观判断", 11, MUTED)
    formula = rect(s, 0.8, 1.95, 6.2, 2.2, BG, None)
    textbox(s, 1.05, 2.1, 5.7, 0.3, "先验分数（归一化后作为概率）", 10, MUTED)
    textbox(s, 1.05, 2.45, 5.7, 1.4,
            "居民区 0.85  ·  道路 0.40\n林地 0.06  ·  水体 0.02",
            14, BLUE, True, spacing=1.5)
    textbox(s, 0.8, 4.35, 6.2, 2.2,
            "居民区由 2–4 个中心、每中心 2–4 个各向异性高斯子团叠加，边界不规则；"
            "道路用贝塞尔曲线连接居民区；先验最终裁剪在地图多边形内并归一化。",
            11.5, INK, spacing=1.4)
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "example_map.png",
                        7.15, 1.5, 5.35, 5.3)
    caption(s, 7.15, 6.82, 5.35, "深色团块=高先验；棕线=道路；灰=烟雾；三角=基地")

    s = page("烟雾模型", "SMOKE AND VISIBILITY")
    textbox(s, 0.8, 1.5, 6.4, 0.3, "烟雾不制造漏检，只缩短“看得见”的距离", 11, MUTED)
    textbox(s, 0.8, 1.9, 6.3, 0.7, "R_eff = R0 · exp(−k·β)", 22, BLUE, True, font="Cambria")
    textbox(s, 0.8, 2.55, 6.3, 0.4, "R0 = 56 m，k = 7.7，β 为消光系数", 10.5, MUTED)
    table(s, 0.8, 3.05, 6.2, [
        ["等级", "β", "能见度", "R_eff"],
        ["无", "0", ">1000 m", "56 m"],
        ["轻", "0.008", "≈500 m", "53 m"],
        ["中", "0.02", "≈200 m", "48 m"],
        ["浓", "0.05", "≈80 m", "38 m"],
        ["大", "0.13", "≈30 m", "21 m"],
    ], [1.0, 1.5, 1.9, 1.8], font=10, row_h=0.42, first_bold=True)
    textbox(s, 7.35, 1.55, 5.1, 0.3, "烟羽如何生成", 12, BLUE, True)
    bullets(s, 7.35, 1.95, 5.1, 3.4, [
        ("火点：", "2–3 个，随机落在地图内部。"),
        ("风向：", "随机；沿下风向拉长、侧风向较窄。"),
        ("叠加：", "多个各向异性高斯叠加，β 截断到 0.20。"),
        ("作用：", "同一航线在烟里扫掠宽度更窄，需要更密或更慢。"),
    ], 11, gap=8)
    textbox(s, 7.35, 5.6, 5.1, 0.9,
            "课设 2 的 P_d(β) 曲线可以换算成 R_eff(β) 与核实附加时间，两门课共用一条退化曲线。",
            10.5, MUTED, spacing=1.3)

    s = page("候选点与嫌疑分", "CANDIDATES AND SUSPICION")
    textbox(s, 0.8, 1.5, 11.7, 0.3, "候选点埋在地图里，扫到才揭示；真假由核实判定", 11, MUTED)
    table(s, 0.8, 1.95, 6.2, [
        ["类型", "数量", "嫌疑分 s", "说明"],
        ["真人", "12", "Beta(6,2)", "均值约 0.75，偏高"],
        ["假点", "8", "Beta(2,6)", "均值约 0.25，偏低"],
    ], [1.2, 1.0, 1.7, 2.3], font=10, row_h=0.52, first_bold=True)
    textbox(s, 0.8, 4.05, 6.2, 1.9,
            "真假分布有重叠：中间区间的候选既可能是人，也可能是石头、动物或杂物。"
            "核实耗时由 s 决定，因此“中间那批”最费时间。", 11.5, INK, spacing=1.4)
    rect(s, 7.35, 1.9, 5.1, 3.9, BG, None)
    textbox(s, 7.6, 2.05, 4.6, 0.3, "揭示与判定流程", 11, BLUE, True)
    flow = ["覆盖格子", "揭示候选（带 s）", "发现者悬停核实", "真人→广播 / 假点→排除"]
    for i, t in enumerate(flow):
        y = 2.45 + i * 0.8
        textbox(s, 7.6, y, 0.4, 0.3, f"{i+1}", 11, LIGHT, True)
        textbox(s, 8.05, y - 0.02, 4.1, 0.35, t, 11, INK)
        if i < 3:
            arrow(s, 7.72, y + 0.3, 0.18, 0.18, PALE, "down")

    s = page("无人机状态机", "UAV STATE MACHINE")
    states = [("SEARCH", "区域扫掠", 0.8, 2.0, BLUE),
              ("VERIFY", "原地核实", 4.3, 2.0, "4E6E8E"),
              ("BROADCAST", "喊话引导", 7.8, 2.0, "5B7F5B"),
              ("RTL", "返航", 4.3, 4.7, "8FA8C8"),
              ("LANDED", "降落", 7.8, 4.7, "A6A6A6"),
              ("CRASHED", "坠机", 0.8, 4.7, RED)]
    for name, desc, x, y, c in states:
        rect(s, x, y, 2.6, 0.95, c, None)
        textbox(s, x, y + 0.14, 2.6, 0.3, name, 12, "FFFFFF", True, PP_ALIGN.CENTER, font="Arial")
        textbox(s, x, y + 0.52, 2.6, 0.3, desc, 10, "FFFFFF", PP_ALIGN.CENTER)
    arrow(s, 3.45, 2.3, 0.8, 0.3)
    textbox(s, 3.3, 1.95, 1.1, 0.25, "扫到候选", 8.5, MUTED, align=PP_ALIGN.CENTER)
    arrow(s, 6.95, 2.3, 0.8, 0.3)
    textbox(s, 6.8, 1.95, 1.1, 0.25, "真人", 8.5, MUTED, align=PP_ALIGN.CENTER)
    arrow(s, 9.1, 3.0, 0.3, 0.8, PALE, "down")
    textbox(s, 9.5, 3.2, 1.2, 0.25, "广播完", 8.5, MUTED)
    textbox(s, 0.8, 5.95, 11.7, 0.8,
            "核实为假点：回到 SEARCH；电量低于 15% 或预计剩余人数不足：转 RTL；"
            "第 480 s 随机一架转 CRASHED，其区域释放。", 10.5, MUTED)

    s = page("核实时间与广播", "VERIFICATION TIME")
    pic, w, h = fit_pic(s, ASSETS / "verify_curve.png", 0.8, 1.5, 6.5, 4.2)
    textbox(s, 0.8, 5.85, 6.5, 0.9,
            "t_v(s) = 8 + 44·exp(−(s−0.5)²/(2·0.18²)) + 300β", 11, BLUE, True, font="Cambria")
    bullets(s, 7.65, 1.6, 4.8, 4.9, [
        ("两头快：", "s≈0.1 约 12 s 排除；s≈0.9 约 12 s 确认。"),
        ("中间慢：", "s≈0.5 需要约 52 s，来回看。"),
        ("烟雾加成：", "β 每增加 0.01，约多 3 s。"),
        ("广播：", "确认为真人后原地悬停 15 s，标记“已引导”。"),
        ("能耗：", "核实与广播按悬停 110 W 计，约 1.2 Wh/次。"),
    ], 11, gap=8)

    s = page("区域划分：先验种子 + 测地 BFS", "REGION PARTITION")
    steps = [("① 选种子", "k-means++ 式：先验最高者为第 1 个；后续按“先验 × 到已选种子的距离”选，保证高嫌疑且分散。"),
             ("② 同时生长", "12 个种子同时做块级 BFS，只经过地图内部，不跨越空洞。"),
             ("③ 得到区域", "每个块归属最先到达的种子；区域连续、覆盖全图。"),
             ("④ 条带排序", "区域内按航线先验总量排序，高嫌疑航线先飞。")]
    for i, (h, b) in enumerate(steps):
        y = 1.55 + i * 1.28
        textbox(s, 0.8, y, 1.9, 0.35, h, 13, BLUE, True)
        textbox(s, 2.75, y - 0.02, 9.7, 0.9, b, 11, INK, spacing=1.3)

    s = page("条带扫掠", "BOUSTROPHEDON SWEEP")
    # 画示意：三条航线，交替方向
    for i in range(3):
        y = 2.0 + i * 1.15
        rect(s, 1.2, y, 6.4, 0.05, PALE, None, radius=0)
        if i % 2 == 0:
            arrow(s, 7.1, y - 0.12, 0.5, 0.28, LIGHT)
        else:
            arrow(s, 1.2, y - 0.12, 0.5, 0.28, LIGHT, "left")
        textbox(s, 0.8, y - 0.1, 0.35, 0.25, f"L{i+1}", 9, MUTED)
    textbox(s, 1.2, 1.45, 6.4, 0.3, "每隔一行飞一条（100 m 间距），相邻行方向相反", 10.5, MUTED)
    bullets(s, 8.0, 1.6, 4.4, 4.6, [
        ("为什么隔行：", "视场半径 56 m，100 m 间距仍能覆盖中间行。"),
        ("为什么之字：", "相邻行反向，减少回头路。"),
        ("为什么按先验排序：", "高嫌疑航线先飞，AUC_c 更高。"),
        ("代价：", "航线之间会有转场斜线，这是当前路径不够好的原因之一。"),
    ], 11, gap=8)

    s = page("动态补位", "DYNAMIC REASSIGNMENT")
    cases = [("核实触发", "发现者释放未完成区域，原地悬停；其余飞机扫完手头后按“先验/距离”接手。"),
             ("区域完成", "该机重新认领：优先高先验、近距离的空闲块。"),
             ("无空闲块", "从剩余任务最多的队友处分一半，且只找 1 km 内的，避免横穿全图。"),
             ("坠机", "整片区域释放，其余飞机按同一规则分摊。")]
    for i, (h, b) in enumerate(cases):
        card(s, 0.8 + (i % 2) * 5.95, 1.55 + (i // 2) * 2.35, 5.55, 2.0, h, b, BLUE, 14, 11)
    textbox(s, 0.8, 6.35, 11.7, 0.4,
            "机制来源：不需要写“队友走了我就补”，区域释放后，别人的效用评分自然会把它算进去。", 10.5, MUTED)

    s = page("单机决策流程", "DECISION PIPELINE")
    stages = ["覆盖格点", "揭示候选", "更新区域任务", "效用评分", "认领/执行"]
    for i, t in enumerate(stages):
        x = 0.8 + i * 2.42
        rect(s, x, 2.2, 2.1, 0.9, "FFFFFF", LIGHT)
        textbox(s, x + 0.08, 2.42, 1.95, 0.4, t, 12, BLUE, True, PP_ALIGN.CENTER)
        if i < 4:
            arrow(s, x + 2.13, 2.5, 0.26, 0.26)
    textbox(s, 0.8, 3.55, 11.7, 2.3,
            "效用 = 先验 / (飞行时间 + 1) × 方向偏好 × 空间分工 × 认领惩罚。\n"
            "方向偏好：优先前方，减少掉头；空间分工：离我比离队友近才给满分；"
            "认领惩罚：别人已认领的块打 0.15 折。", 12, INK, spacing=1.5)
    textbox(s, 0.8, 5.9, 11.7, 0.6,
            "该式只用于“选下一个区域/航线”，不改变核实与广播的触发逻辑。", 10.5, MUTED)

    s = page("目标函数：AUC_c", "OBJECTIVE: AREA UNDER RESCUE CURVE")
    pic, w, h = fit_pic(s, ASSETS / "auc_example.png", 0.8, 1.5, 6.6, 3.7)
    textbox(s, 0.8, 4.95, 6.6, 0.7, "AUC_c = (1/T) ∫ N(t) dt", 18, BLUE, True, font="Cambria")
    textbox(s, 0.8, 5.62, 6.6, 0.6,
            "实现：按 5 s 采样、梯形积分；等价于任务期间“平均已救人数”。", 10, MUTED)
    bullets(s, 7.7, 1.55, 4.75, 4.8, [
        ("N(t)：", "t 时刻累计确认人数。"),
        ("含义：", "平均每一刻已救出几个人。"),
        ("为什么不用覆盖率：", "飞得快、扫过就算，覆盖率会被刷高；AUC_c 同时惩罚“慢”和“漏”。"),
        ("T90：", "只作为里程碑报告，不触发停止。"),
    ], 11, gap=9)

    s = page("停止规则", "STOPPING RULE")
    rect(s, 0.8, 1.7, 6.4, 2.1, BG, None)
    textbox(s, 1.05, 1.9, 5.9, 0.35, "预计剩余人数", 10.5, MUTED)
    textbox(s, 1.05, 2.25, 5.9, 0.6, "E_rem = N̂ × (1 − C_w)", 22, BLUE, True, font="Cambria")
    textbox(s, 1.05, 2.95, 5.9, 0.5, "E_rem < ε  →  收工返航", 14, INK)
    table(s, 0.8, 4.15, 6.4, [
        ["目标", "N̂", "近似停止覆盖"],
        ["简单巡检", "5", "84%"],
        ["常规", "8", "90%"],
        ["默认", "15", "95%"],
        ["接近满覆盖", "1000", "99.9%"],
    ], [2.0, 1.4, 2.9], font=10.5, row_h=0.45, first_bold=True)
    bullets(s, 7.65, 1.65, 4.8, 4.8, [
        ("N̂ 是情报估计：", "不是真值，默认 15。"),
        ("可调：", "调大逼近平覆盖，调小只做巡检。"),
        ("ε：", "默认 0.8 人，表示“预计不到一个人”就收工。"),
        ("与 T90 的关系：", "T90 只报告，不参与停止判断。"),
    ], 11, gap=9)

    # ---------------- 04
    s = new(); idx[0] += 1; divider(s, "04", "仿真实验与结果", "EXPERIMENTS AND RESULTS")

    s = page("实验设置", "EXPERIMENT SETUP")
    table(s, 0.8, 1.5, 6.3, [
        ["项目", "取值"],
        ["测试地图", "32 张（种子 1000–1031）"],
        ["策略", "5 种：A2 / 最近 / 随机 / 条带 / 只扫不核"],
        ["每局时长", "上限 35 min"],
        ["坠机", "第 480 s 随机一架"],
        ["停止", "N̂=15，ε=0.8"],
    ], [1.5, 4.6], font=10, row_h=0.52, first_bold=True)
    table(s, 7.25, 1.5, 5.25, [
        ["指标", "定义"],
        ["AUC_c", "确认人数曲线的面积"],
        ["确认人数", "结束时救出的真人数"],
        ["首次确认", "第 1 个真人确认的时刻"],
        ["T90", "C_w 首次达 90% 的时刻"],
        ["核实代价", "核实次数、假点率、耗时"],
    ], [1.45, 3.8], font=9.5, row_h=0.52, first_bold=True)

    s = page("结果总表", "AGGREGATE RESULTS")
    table(s, 0.7, 1.45, 11.95, [
        ["策略", "AUC_c", "最终确认", "首次 / s", "全确认 / s", "T90 / s", "达标"],
        ["A2：区域认领", "9.06", "11.28", "89", "909", "976", "30/32"],
        ["最近优先", "8.94", "11.50", "79", "981", "1036", "31/32"],
        ["随机认领", "8.19", "11.03", "100", "1243", "1334", "31/32"],
        ["条带扫掠", "4.41", "5.19", "94", "—", "—", "0/32"],
        ["只扫不核", "0.00", "0.00", "—", "—", "1064", "20/32"],
    ], [2.35, 1.5, 1.7, 1.6, 1.9, 1.6, 1.3], font=10.5, row_h=0.55, first_bold=True)
    textbox(s, 0.8, 5.15, 11.7, 0.9,
            "AUC_c 最高；全部 12 人确认平均 909 s，比最近优先快 72 s，比随机快 334 s。",
            12, BLUE, True)
    textbox(s, 0.8, 6.05, 11.7, 0.7,
            "说明：“全确认”指第 12 个真人被确认的时刻；只有全部救到才有值。", 10, MUTED)

    s = page("救人曲线与覆盖曲线", "RESCUE AND COVERAGE CURVES")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "coverage_confirmed.png",
                        0.6, 1.45, 12.1, 4.9)
    caption(s, 0.6, 6.45, 12.1,
            "左：加权覆盖率 C_w；右：累计确认人数 N(t)，其面积即 AUC_c。带子为四分位区间。")

    s = page("指标对比", "METRIC COMPARISON")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "summary_bars.png",
                        1.1, 1.4, 7.4, 5.4)
    bullets(s, 8.7, 1.6, 3.8, 4.8, [
        ("A2：", "AUC 9.06，任务 1395 s。"),
        ("最近：", "确认略多，但全确认更晚。"),
        ("随机：", "AUC 低 10%，任务长 27%。"),
        ("条带：", "非凸形状下覆盖仅 41%。"),
        ("只扫不核：", "确认恒为 0。"),
    ], 10.5, gap=8)

    s = page("示例地图", "EXAMPLE MAP")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "example_map.png",
                        0.8, 1.45, 6.5, 5.4)
    bullets(s, 7.55, 1.6, 4.9, 4.9, [
        ("深色团块：", "居民区，先验 0.85。"),
        ("细棕线：", "弯曲道路，先验 0.40。"),
        ("灰色半透明：", "烟雾，越深 β 越大。"),
        ("蓝色三角：", "3 个外围基地。"),
        ("绿点 / 红叉：", "真人 / 假点（仅用于展示）。"),
        ("彩色细线：", "12 架航迹，长直线为条带扫掠，斜线为转场。"),
    ], 10.5, gap=7)

    s = page("过程快照", "SNAPSHOTS")
    pic, w, h = fit_pic(s, EXP / "exp03_region" / "figures" / "snapshots.png",
                        0.5, 1.5, 12.3, 4.9)
    caption(s, 0.5, 6.45, 12.3,
            "t=0 / 中段 / 结束：覆盖从高嫌疑区开始，逐步铺满；绿色为已覆盖格点。")

    s = page("核实事件与补位", "VERIFICATION EVENT")
    pic, w, h = fit_pic(s, ASSETS / "event_frame.png", 0.8, 1.5, 5.2, 5.2)
    bullets(s, 6.45, 1.6, 6.0, 4.9, [
        ("触发：", "某架扫到候选，进入 VERIFY，原地悬停 8–52 s。"),
        ("释放：", "它未完成的块回到池子，队友的效用评分随之变化。"),
        ("补位：", "最近的、刚完成手头区域的飞机接手这些块。"),
        ("恢复：", "核实结束后该机重新认领，通常仍在附近。"),
        ("观测：", "图中红圈为核实点，周围航迹在随后 1–2 min 内明显向该区域偏转。"),
    ], 11, gap=8)

    s = page("核实的代价", "COST OF VERIFICATION")
    table(s, 0.8, 1.55, 6.4, [
        ["项目", "数值"],
        ["平均核实次数", "18.7 次"],
        ["其中假点", "7.4 次（40%）"],
        ["全队核实耗时", "606 s"],
        ["每架平均", "50 s"],
        ["占任务时长", "3.6%"],
        ["换回确认", "11.28 人"],
    ], [2.4, 3.6], font=11, row_h=0.52, first_bold=True)
    textbox(s, 7.55, 1.6, 4.9, 0.3, "解读", 12, BLUE, True)
    bullets(s, 7.55, 1.98, 4.9, 3.8, [
        ("值得：", "3.6% 的时间换 11 个确认。"),
        ("浪费：", "40% 的核实花在假点上。"),
        ("改进：", "低嫌疑候选可延后核实，或由更近的飞机代核。"),
    ], 11, gap=9)

    s = page("讨论：A2 与最近优先", "DISCUSSION")
    bullets(s, 0.8, 1.55, 6.7, 4.8, [
        ("AUC_c：", "9.06 vs 8.94，A2 高 1.3%。"),
        ("全确认：", "909 s vs 981 s，A2 快 7%。"),
        ("T90：", "976 s vs 1036 s，A2 快 6%。"),
        ("最终确认：", "11.28 vs 11.50，最近略高。"),
        ("原因：", "最近优先在低嫌疑区也扫，最后多救到零点几个人，但代价是更晚完成。"),
    ], 11.5, gap=9)
    rect(s, 7.75, 1.6, 4.7, 3.3, BG, None)
    textbox(s, 7.98, 1.78, 4.3, 0.3, "需要正视的问题", 10.5, RED, True)
    textbox(s, 7.98, 2.15, 4.3, 2.5,
            "12 架、33 min 对 5–8 km² 已属“过供给”，策略差异被稀释。"
            "要拉开差距，需要更紧的续航、更大的地图，或加入通信丢包。", 11, INK, spacing=1.4)

    s = page("两个失败对照", "FAILURE CASES")
    card(s, 0.8, 1.6, 5.7, 3.7, "条带扫掠：固定分区失效",
         "开局按横向条带分死，不做动态调整。遇到 U、L、环状时，条带落在空白区或跨分支，"
         "覆盖率仅 41%，只救到 5.2 人。", RED, 14, 11.5)
    card(s, 6.85, 1.6, 5.7, 3.7, "只扫不核：确认恒为 0",
         "覆盖率达 89%、T90 1064 s，但从不核实，确认人数为 0。"
         "扫描只揭示候选，核实才是产出。", "4E6E8E", 14, 11.5)
    textbox(s, 0.8, 5.55, 11.7, 0.9,
            "两个对照说明：分区必须随形状与事件动态调整；核实不是可选开销，而是任务的一部分。",
            11.5, MUTED)

    s = page("实验小结", "SUMMARY")
    bullets(s, 0.8, 1.55, 11.6, 4.8, [
        ("A2 有效：", "32 张未见地图上 AUC_c 最高，全确认平均 909 s。"),
        ("动态分区必要：", "固定条带在非凸形状下覆盖仅 41%。"),
        ("核实必要：", "3.6% 时间换 11.28 个确认；不核实则为 0。"),
        ("仍有空间：", "A2 与最近优先差距仅 1.3%，假点占核实 40%，路径仍有转场斜线。"),
    ], 13, gap=14)

    # ---------------- 05
    s = new(); idx[0] += 1; divider(s, "05", "版本迭代与后续计划", "ITERATION AND FUTURE WORK")

    s = page("三个版本", "THREE VERSIONS")
    pics = [
        (ASSETS / "v1_preview.gif", "V1", "1 km² 正方形\n之字形覆盖\n概率检测"),
        (ASSETS / "v2_preview.gif", "V2", "随机多边形\n点贪心\n先验任务池"),
        (ASSETS / "v3_preview.gif", "V3", "16 张形状\n区域认领\n条带扫掠"),
    ]
    for i, (path, tag, desc) in enumerate(pics):
        x = 0.55 + i * 4.15
        if path.exists():
            pic, w, h = fit_pic(s, path, x, 1.5, 3.9, 3.9)
            pic.left = Inches(x + (3.9 - w) / 2)
        textbox(s, x, 5.55, 3.9, 0.35, tag, 16, BLUE, True, PP_ALIGN.CENTER, font="Arial")
        textbox(s, x, 5.95, 3.9, 0.9, desc.split("\n"), 10.5, INK,
                align=PP_ALIGN.CENTER, spacing=1.25, space_after=1)
    textbox(s, 0.55, 6.85, 12.2, 0.25,
            "三张均为动画 GIF，放映时自动播放；源文件在 exp01 / exp02 / exp03 的 results 或 figures 目录。",
            8.5, MUTED)

    s = page("开发中的三次修正", "THREE CORRECTIONS")
    rows = [
        ["阶段", "现象", "原因", "修正"],
        ["V1 检测", "10/10 全部找到", "多机互相重置 in_view，每步重复抽样", "每目标记录 seen_by，每机每次飞越只判一次"],
        ["V1 覆盖", "99.9%，边角漏", "航点容差导致转弯切角", "航线端点外扩，容差收紧"],
        ["V2 策略", "路径碎、开局扎堆", "点贪心无区域承诺", "改为区域认领 + 条带扫掠"],
        ["V3 评分", "90% 死值", "覆盖率 AUC 可用“飞得快”刷高", "改为 AUC_c，T90 只报告"],
    ]
    table(s, 0.8, 1.55, 11.7, rows, [1.5, 3.0, 4.2, 3.0], font=9.5, row_h=0.9, first_bold=True)
    textbox(s, 0.8, 6.2, 11.7, 0.4,
            "原则：先检查模型是否在“帮忙作弊”，再调参数。", 11, MUTED)

    s = page("当前不足", "LIMITATIONS")
    bullets(s, 0.8, 1.55, 11.6, 4.9, [
        ("路径质量：", "区域之间与航线之间仍有转场斜线；覆盖率效率约 50–60%。"),
        ("策略差距小：", "A2 仅比最近优先高 1.3%，过供给掩盖了差异。"),
        ("假点代价：", "40% 的核实花在假点上，尚未做“低嫌疑延后”。"),
        ("建模简化：", "检测理想、通信理想、单架次、候选静止、同构机队。"),
        ("统计量：", "32 张图，够看趋势，不够做显著性检验。"),
    ], 12.5, gap=11)

    s = page("暂搁置的想法", "SHELVED IDEAS")
    items = [("异质机型", "侦察型宽视场 + 核实型高分辨率；实验矩阵会翻倍。"),
             ("多次起降", "换电与多架次调度；需要额外的基地与充电模型。"),
             ("通信丢包", "候选与认领的延迟/丢失；更接近真实集群。"),
             ("动态通报", "地面队通报高概率区，可能是假警报。"),
             ("移动受灾者", "人会走动，搜索问题变为动态目标。")]
    for i, (h, b) in enumerate(items):
        y = 1.55 + i * 0.98
        textbox(s, 0.8, y, 2.2, 0.35, h, 13, BLUE, True)
        textbox(s, 3.05, y, 9.4, 0.8, b, 11, INK)
        ln = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(y + 0.72),
                                Inches(11.7), Inches(0.008))
        ln.fill.solid(); ln.fill.fore_color.rgb = rgb(PALE); ln.line.fill.background()
        ln.shadow.inherit = False

    s = page("A 的后续优化", "NEXT STEPS FOR A")
    bullets(s, 0.8, 1.55, 11.6, 4.8, [
        ("路径：", "把“按航线先验排序”改为带转场代价的 TSP/动态规划，减少斜线。"),
        ("规模：", "缩短续航或扩大地图，让策略差异显现；再做 30 次重复与显著性检验。"),
        ("核实：", "低嫌疑候选延后，或由更近的飞机代核，目标是把假点耗时从 40% 降下来。"),
        ("对照：", "补上“中心式 Hungarian 分配”作为上界，量化分布式损失。"),
    ], 12.5, gap=12)

    s = page("C 版计划", "PLAN FOR VERSION C")
    textbox(s, 0.8, 1.5, 11.7, 0.35, "目标：用数据学习“看态势 → 选区域”的调度策略，不改变目标函数", 11, MUTED)
    table(s, 0.8, 2.0, 11.7, [
        ["路线", "做法", "风险", "周期"],
        ["C1 行为克隆", "用 A2 在 1000 张图上录决策，训一个小网络模仿", "不会超过老师", "1–2 周"],
        ["C2 特权教师", "教师看真值优先核真人，学生只看嫌疑分", "学生可能只学到“信高分”", "2–3 周"],
        ["C3 强化学习", "MAPPO 端到端", "奖励设计与非平稳性，风险最高", "不建议"],
    ], [2.1, 5.6, 2.8, 1.2], font=10, row_h=0.75, first_bold=True)
    textbox(s, 0.8, 5.3, 11.7, 1.2,
            "开题后先做 C1：数据量可控、评价明确（与 A2 的决策一致率、在 4 张未见形状上的 AUC_c）。"
            "若 C1 稳定，再评估 C2。", 11, INK, spacing=1.4)

    # 结束页移到最后
    lst = prs.slides._sldIdLst
    end_sld = list(lst)[1]
    lst.remove(end_sld)
    lst.append(end_sld)

    prs.save(str(OUT))
    print("saved", OUT, "slides", len(prs.slides))


if __name__ == "__main__":
    main()
