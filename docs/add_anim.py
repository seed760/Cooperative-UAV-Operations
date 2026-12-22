# -*- coding: utf-8 -*-
"""复制 V3，删掉讲解提示，按阅读顺序给内容块加入场淡入（无音效）。"""

import copy
import shutil
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.oxml.ns import qn

DOCS = Path(r"D:\xunihuanjing\docs")
SRC = DOCS / "答辩_无人机集群协同搜索_V3_终版.pptx"
DST = DOCS / "答辩_无人机集群协同搜索_V3_终版_动画版.pptx"

HINTS = [
    "每一页只回答一个问题",
    "三张均为动画 GIF",
    "每一条都对应第 05 章的一个对照",
    "原则：先检查模型是否在帮忙作弊",
    "评委会问",
    "“你的提升是不是因为多了 11 架？”",
]

REPLACE = {
    "图为种子 1000 的示例；标注为 32 局均值。单机 1.2 km²，所以必须多机；但多机只是前提，协作才是变量。":
        "图为种子 1000 示例；数字为 32 局均值。",
    "图为种子 1000 的示例；标注为 32 局均值。对照组与实验组使用同一张地图、同一批候选点。":
        "图为种子 1000 示例；数字为 32 局均值。",
    "每一条都对应第 05 章的一个对照；不服务于对照的设定，我不加。":
        "六条设定分别对应第 05 章的一个对照。",
    "原则：先检查模型是否在“帮忙作弊”，再调参数。":
        "结论：先检查模型是否在“帮忙作弊”，再调参数。",
}


def iter_shapes(shapes):
    for sh in shapes:
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from iter_shapes(sh.shapes)
        else:
            yield sh


def delete_hints(prs):
    for slide in prs.slides:
        for sh in list(iter_shapes(slide.shapes)):
            if not sh.has_text_frame:
                continue
            t = sh.text_frame.text.strip()
            if any(h in t for h in HINTS):
                el = sh._element
                el.getparent().remove(el)
            elif t in REPLACE:
                for p in sh.text_frame.paragraphs:
                    if p.runs:
                        p.runs[0].text = REPLACE[t]
                        for r in p.runs[1:]:
                            r.text = ""


def _c(parent, tag, **attrs):
    el = etree.SubElement(parent, qn(tag))
    for k, v in attrs.items():
        el.set(k, str(v))
    return el


def build_timing(slide, shape_ids):
    # 删除已有 timing
    for old in slide.element.findall(qn("p:timing")):
        slide.element.remove(old)

    timing = _c(slide.element, "p:timing")
    tn = _c(timing, "p:tnLst")
    par = _c(tn, "p:par")
    root = _c(par, "p:cTn", id=1, dur="indefinite", restart="never", nodeType="tmRoot")
    child = _c(root, "p:childTnLst")
    seq = _c(child, "p:seq", concurrent=1, nextAc="seek")
    main = _c(seq, "p:cTn", id=2, dur="indefinite", nodeType="mainSeq")
    main_child = _c(main, "p:childTnLst")

    nid = 3
    for sid in shape_ids:
        gpar = _c(main_child, "p:par")
        g = _c(gpar, "p:cTn", id=nid, fill="hold")
        st = _c(g, "p:stCondLst")
        _c(st, "p:cond", delay="indefinite")
        gchild = _c(g, "p:childTnLst")

        p0 = _c(gchild, "p:par")
        c0 = _c(p0, "p:cTn", id=nid + 1, fill="hold")
        st0 = _c(c0, "p:stCondLst")
        _c(st0, "p:cond", delay="0")
        c0child = _c(c0, "p:childTnLst")

        pe = _c(c0child, "p:par")
        ce = _c(pe, "p:cTn", id=nid + 2, presetID=10, presetClass="entr",
                presetSubtype=0, fill="hold", grpId=0, nodeType="clickEffect")
        ste = _c(ce, "p:stCondLst")
        _c(ste, "p:cond", delay="0")
        cechild = _c(ce, "p:childTnLst")

        # set visibility
        setel = _c(cechild, "p:set")
        beh = _c(setel, "p:cBhvr")
        ct = _c(beh, "p:cTn", id=nid + 3, dur=1, fill="hold")
        s = _c(ct, "p:stCondLst")
        _c(s, "p:cond", delay="0")
        tgt = _c(beh, "p:tgtEl")
        _c(tgt, "p:spTgt", spid=sid)
        names = _c(beh, "p:attrNameLst")
        an = _c(names, "p:attrName")
        an.text = "style.visibility"
        to = _c(setel, "p:to")
        _c(to, "p:strVal", val="visible")

        # fade
        ae = _c(cechild, "p:animEffect", transition="in", filter="fade")
        beh2 = _c(ae, "p:cBhvr")
        _c(beh2, "p:cTn", id=nid + 4, dur=500)
        tgt2 = _c(beh2, "p:tgtEl")
        _c(tgt2, "p:spTgt", spid=sid)

        nid += 5

    prev = _c(seq, "p:prevCondLst")
    c1 = _c(prev, "p:cond", evt="onPrev", delay="0")
    t1 = _c(c1, "p:tgtEl")
    _c(t1, "p:sldTgt")
    nxt = _c(seq, "p:nextCondLst")
    c2 = _c(nxt, "p:cond", evt="onNext", delay="0")
    t2 = _c(c2, "p:tgtEl")
    _c(t2, "p:sldTgt")


def candidates(slide):
    out = []
    for sh in slide.shapes:
        if sh.top is None:
            continue
        top = sh.top / 914400
        left = sh.left / 914400
        if top < 1.42 or top > 6.85:
            continue
        if sh.has_text_frame:
            t = sh.text_frame.text.strip()
            if not t:
                continue
            if t in {"PART"} or t.isdigit():
                continue
            # 跳过超大的章节数字
            if sh.text_frame.paragraphs and sh.text_frame.paragraphs[0].runs:
                sz = sh.text_frame.paragraphs[0].runs[0].font.size
                if sz is not None and sz.pt >= 50:
                    continue
            out.append((top, left, sh))
        elif sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
            out.append((top, left, sh))
        elif getattr(sh, "has_table", False) and sh.has_table:
            out.append((top, left, sh))
    out.sort(key=lambda x: (round(x[0], 1), x[1]))
    return [x[2] for x in out[:6]]


def main():
    shutil.copyfile(SRC, DST)
    prs = Presentation(str(DST))
    delete_hints(prs)

    # 先清掉模板自带的旧动画，避免封面/章节页残留效果
    for slide in prs.slides:
        for old in slide.element.findall(qn("p:timing")):
            slide.element.remove(old)

    for i, slide in enumerate(prs.slides):
        if i == 0 or i == len(prs.slides) - 1:
            continue
        # 章节页：存在 50pt 以上的大数字
        big = False
        for sh in slide.shapes:
            if sh.has_text_frame and sh.text_frame.paragraphs:
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size is not None and r.font.size.pt >= 50:
                            big = True
        if big:
            continue
        ids = [sh.shape_id for sh in candidates(slide)]
        if len(ids) >= 2:
            build_timing(slide, ids)

    prs.save(str(DST))
    print("saved", DST, "slides", len(prs.slides))


if __name__ == "__main__":
    main()
