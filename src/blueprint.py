"""新题破题与建模方案向导（Blueprint Engine）。

输入一道新赛题描述（背景 + 各小问，或一段自由描述），在**严格保持 30 篇已核验语料不变**的前提下：
1. 自动拆解赛题结构（子问题序列、题型归属分布、数据与约束特征）；
2. 多路召回最相似的历年国赛真题组（同题多解对照）与单篇获奖范文（附专家拆解笔记）；
3. 逐问生成「稳健保底路线 + 冲奖进阶路线」模型/算法组合推荐，绑定原文子问题与章节页码证据；
4. 生成针对性的防失分预警、灵敏度检验套路、国赛摘要骨架与三人队 72 小时分工表；
5. 一键导出 Markdown 破题提纲；可选接入大模型生成深度定制分析（受同等引用校验约束）。

命令行用法：
  .venv_m2/bin/python src/blueprint.py --preset preset-1
  .venv_m2/bin/python src/blueprint.py --text "某生鲜电商需要对未来8周30种蔬菜品类预测周销量并制定补货与安全库存计划..." --out plan.md
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import taxonomy
from ask import load_cards
from search import BM25, distinct_papers, rrf, top

ROOT = Path(__file__).resolve().parents[1]
CHUNKS_PATH = ROOT / "data" / "meta" / "chunks.jsonl"


# ---------- 内置典型新题预设（覆盖不同题型，一键演示破题迁移能力） ----------

PRESETS = [
    {
        "id": "preset-opt",
        "label": "无人车多温区配送与充电调度",
        "badge": "优化调度 · 动态不确定",
        "title": "社区无人配送车的多温区路径规划与动态充电调度",
        "text": (
            "# 社区无人配送车的多温区路径规划与动态充电调度\n"
            "某城市生鲜平台使用具有冷藏/常温双温区的无人配送车从中心仓向 36 个社区站点送货，途中设有 5 座快充站。"
            "车辆电池容量与载重有限，不同时段路况与站点订单需求存在波动。\n"
            "问题一：在已知单日各站点固定订单需求与晴好路况下，以总配送完成时间最短与车辆出动数最少为目标，建立车辆路径与装车分配模型，给出最优调度表。\n"
            "问题二：考虑早晚高峰路况随机延误及部分时段暴雨导致耗电增加，仅能观测当前时段路况信息，设计动态重调度与途中补电决策策略，并评估准时送达率。\n"
            "问题三：若运行途中某辆无人车突发故障停机，需由邻近车辆接管剩余紧急冷链订单，建立应急接管调度模型，并对电池衰减与订单激增做灵敏度分析。"
        ),
        "traits": ["离散规划与排程", "多阶段动态决策", "随机不确定与鲁棒", "多目标权衡"],
    },
    {
        "id": "preset-eval",
        "label": "绿色供应商分级与动态授信",
        "badge": "评价与决策 · 规划分配",
        "title": "中小微制造企业绿色供应商综合评价、风险评级与采购授信配置",
        "text": (
            "# 中小微制造企业绿色供应商综合评价、风险评级与采购授信配置\n"
            "某装备制造集团拟从 320 家候选中小微供应商中遴选核心合作伙伴，并联合金融机构提供供应链订单授信。"
            "附件给出了 240 家有历史合作记录企业的供货稳定性、碳排放达标率、次品率、财务流水与违约记录，另有 80 家新申报企业仅有基础资质与环保测评数据。\n"
            "问题一：构建兼顾交付能力、成本与绿色低碳指标的综合评价体系，对候选供应商量化打分并筛选前 40 家核心供应商，需检验权重合理性与指标冗余。\n"
            "问题二：利用有历史记录企业的数据建立违约风险预测模型，并为 80 家无历史交易记录的新申报企业评定信用等级。\n"
            "问题三：在年度总预算与最低安全产能约束下，综合考虑原材料碳配额与突发断供冲击，制定未来 16 周的采购分配与差异化授信额度方案。"
        ),
        "traits": ["评价赋权与分级", "统计分群与挖掘", "离散规划与排程", "多目标权衡"],
    },
    {
        "id": "preset-forecast",
        "label": "生鲜冷链周销量预测与库存排产",
        "badge": "预测分析 · 库存优化",
        "title": "连锁前置仓多品类冷链商品需求预测与安全库存补货计划",
        "text": (
            "# 连锁前置仓多品类冷链商品需求预测与安全库存补货计划\n"
            "某生鲜连锁平台拥有 180 种冷链商品过去 104 周的周销量、损耗率与缺货记录。不同商品呈现平稳、季节性上升、促销脉冲等不同趋势。\n"
            "问题一：从 180 种商品中筛选出最具代表性与经营价值的 8 种重点冷链商品，说明筛选指标与分群依据。\n"
            "问题二：针对重点商品的周需求序列，对比多种时间序列预测模型的误差表现，预测未来 12 周各周需求量。\n"
            "问题三：在补货提前期为 1 周或 2 周、冷库容量受限且要求订单满足率不低于 90% 的条件下，建立周补货量与安全库存联合优化模型，平衡损耗成本与缺货风险。"
        ),
        "traits": ["时序预测与外推", "统计分群与挖掘", "离散规划与排程", "随机不确定与鲁棒"],
    },
    {
        "id": "preset-geo",
        "label": "山区应急无人机覆盖与航线布设",
        "badge": "几何与空间 · 启发式互证",
        "title": "复杂地形下应急通信无人机波束覆盖建模与巡检航线最优布设",
        "text": (
            "# 复杂地形下应急通信无人机波束覆盖建模与巡检航线最优布设\n"
            "震后山区亟需派出一批携带定向通信与遥感载荷的无人机对矩形受灾区域进行连续扫描覆盖。无人机固定高度飞行，波束张角固定，地面存在已知坡度与局部起伏地形。\n"
            "问题一：在单一倾斜坡面地形下，建立无人机扫描地面覆盖宽度及相邻航线覆盖重叠率随飞行高度、坡度与航向角变化的几何数学模型。\n"
            "问题二：针对给定的矩形受灾山谷，要求地面漏扫率为 0 且相邻航带重叠率控制在 10%~20% 之间，设计总飞行航程最短的平行或折线航线布设方案。\n"
            "问题三：利用实测高程网格数据对复杂起伏山地进行分区拟合，给出分区航线规划与无人机编队协同方案，并对波束张角与风偏误差做稳健性检验。"
        ),
        "traits": ["空间几何与覆盖", "离散规划与排程", "多目标权衡"],
    },
    {
        "id": "preset-stat",
        "label": "连锁商超会员分群与连带促销挖掘",
        "badge": "统计挖掘 · 商业决策",
        "title": "全渠道零售会员生命周期画像、流失预警与商品连带促销策略",
        "text": (
            "# 全渠道零售会员生命周期画像、流失预警与商品连带促销策略\n"
            "某大型连锁零售集团提供了近三年百万级订单流水、会员注册信息及节假日促销活动记录，存在部分缺失消费记录与异常大额团购单。\n"
            "问题一：清洗异常订单与缺失数据，构建能够刻画会员消费频次、近期活跃度、客单价与爆发消费能力的价值指标体系，对会员购买力进行科学分级与画像描绘。\n"
            "问题二：以半年为时间窗口追踪会员活跃状态的转移规律，分析不同促销活动对沉睡会员激活率的影响机制。\n"
            "问题三：挖掘跨品类商品的购物篮连带消费关联规则，结合会员分群结果制定差异化优惠券投放与捆绑促销方案。"
        ),
        "traits": ["统计分群与挖掘", "评价赋权与分级", "多阶段动态决策"],
    },
]


# ---------- 特征词典与题型失分预警库 ----------

TRAIT_KEYWORDS: dict[str, list[str]] = {
    "评价赋权与分级": ["评价", "评分", "打分", "权重", "赋权", "指标体系", "分级", "排序", "遴选", "筛选", "信誉", "信用", "topsis", "熵权", "ahp"],
    "离散规划与排程": ["调度", "排程", "排产", "路径", "分配", "订购", "转运", "切割", "选址", "装车", "最小", "最大", "最短", "最优方案", "预算", "产能"],
    "多阶段动态决策": ["动态", "多阶段", "分阶段", "逐日", "每周", "时间窗口", "状态转移", "滚动", "博弈", "重调度", "在线", "递推"],
    "随机不确定与鲁棒": ["随机", "不确定", "波动", "概率", "故障", "延误", "天气", "暴雨", "冲击", "突发", "风险", "鲁棒", "蒙特卡洛", "模拟"],
    "时序预测与外推": ["预测", "未来", "序列", "销量", "需求量", "趋势", "季节", "平滑", "arima", "提前期", "历史数据"],
    "空间几何与覆盖": ["几何", "坐标", "坡面", "坡度", "三维", "覆盖宽度", "重叠率", "张角", "角度", "航线", "测线", "遮挡", "距离", "地形"],
    "统计分群与挖掘": ["画像", "分群", "聚类", "分类", "违约", "流失", "激活", "相关性", "回归", "关联规则", "购物篮", "连带", "清洗", "异常"],
    "多目标权衡": ["多目标", "双目标", "兼顾", "同时满足", "平衡", "既要", "最少且", "最短与", "损耗与缺货"],
}

CATEGORY_EXTRA_KEYWORDS: dict[str, list[str]] = {
    "优化调度": ["调度", "路径", "排程", "排产", "分配", "订购", "转运", "切割", "车辆", "无人车", "装车", "容量", "约束", "规划"],
    "评价与决策": ["评价", "评级", "授信", "信贷", "供应商", "遴选", "权重", "指标", "风险评估", "决策", "排队", "收益比较"],
    "统计分析与数据挖掘": ["画像", "会员", "聚类", "分群", "购物篮", "关联规则", "连带", "促销", "异常值", "相关性", "激活率", "分类预测"],
    "预测分析": ["预测", "周销量", "周需求", "需求预测", "时间序列", "平滑", "季节", "提前期", "安全库存", "补货"],
    "几何与空间": ["几何", "坐标", "覆盖宽度", "重叠率", "坡度", "坡面", "测线", "航线", "三维", "张角", "向量", "地形"],
    "机理建模": ["热传导", "微分方程", "受力分析", "牛顿", "守恒律", "控制方程", "动力学", "光学效率", "流体", "传热"],
    "概率与仿真": ["命中概率", "深弹", "随机种子", "置信区间", "元胞自动机", "空间利用率", "正态分布假设"],
}

CATEGORY_PITFALLS: dict[str, list[str]] = {
    "优化调度": [
        "只给启发式算法跑出的单一数值，缺少精确规划小规模下界验证或第二种算法交叉互证（参考 2023-B-226 贪心+模拟退火互证）。",
        "决策变量、上下标集合与约束条件未写成标准数学规划三要素（目标函数 + s.t. 约束 + 变量域），写成纯代码流水账。",
        "先用数学性质证明压缩状态空间往往是冲国一关键（如 2020-B-1297 证明仅在矿山停留、2021-D-017 证明零损失充要条件）。",
    ],
    "评价与决策": [
        "指标直接罗列未做相关性/共线性筛查或量纲正向化说明，导致信息重复赋权。",
        "单一客观赋权（仅用熵权法）易受极端样本绑架；高分论文常采用主客观组合赋权并附一致性检验（参考 2021-C-283 熵权+AHP）。",
        "把“评价得分”直接等同于“最终决策”：评价后通常还要接一层分类阈值、期望收益比较或数学规划分配模型（参考 2020-C 系列）。",
    ],
    "统计分析与数据挖掘": [
        "跳过数据清洗细节（缺失值填补、异常大额单剔除、口径对齐），直接跑黑盒模型。",
        "聚类分群后只贴中心点数字，没有还原成业务可读的群体画像标签与差异化策略（参考 2018-C-1068 RFMT 分级）。",
        "多问之间脱节：前面分出的群体/特征必须作为后续回归、状态转移或关联促销的输入分层。",
    ],
    "预测分析": [
        "只用单一预测模型“一条道走到黑”，未在同一验证集上对比 2~3 类模型（如 ARIMA vs 指数平滑 vs 移动平均）的误差指标（参考 2022-E-029）。",
        "忽略序列趋势形态差异，所有品类共用同一组平滑参数（参考 2022-E-014 按水平/上升/下降趋势分类调参）。",
        "预测值直接当确定值喂给下游排产，未把预测误差转化为安全库存或服务水平概率约束。",
    ],
    "几何与空间": [
        "坐标系原点、轴向与正方向定义含糊，三维问题未说明截面投影关系就开始写三角公式。",
        "把只在平坦对称情形下成立的近似公式直接套用到任意航向角或三维斜坡（参考 2023-B-226 向量叉乘与线面角严格推导）。",
        "复杂起伏地形硬建全局解析式导致不可解；应先用等深线/网格分区 + 最小二乘平面拟合降维（参考 2023-B-226 问题四）。",
    ],
    "机理建模": [
        "当前 30 篇已核验语料暂未收录独立机理建模类（如热传导/波浪能）卡片，下方推荐来自库内含微分/几何/仿真交叉方法的近似范文。",
        "机理题切忌跳过物理守恒律直接上机器学习拟合；务必写清控制方程、初始条件与边界连续条件，并做步长收敛性检验。",
    ],
    "概率与仿真": [
        "当前 30 篇已核验语料中概率仿真多作为优化/决策题的子模块（如 2018-B 故障模拟、2019-C 生灭过程、2020-B 蒙特卡洛）出现。",
        "蒙特卡洛或随机模拟只报一次运行结果，未交代仿真次数、均值收敛曲线与方差稳定性（参考 2018-B-9296 20 组随机试验均值/方差检验）。",
    ],
}

DEFAULT_DECOMPOSITION: dict[str, list[str]] = {
    "优化调度": [
        "问题一：确定性基准场景下的核心数学规划建模与基准方案求解",
        "问题二：多约束扩展（多工序/多目标/容量耦合）下的模型升级与高效启发式求解",
        "问题三：动态不确定环境（随机波动/突发故障/多方博弈）下的鲁棒重调度与灵敏度检验",
    ],
    "评价与决策": [
        "问题一：多维指标清洗、主客观赋权与研究对象综合评价筛选",
        "问题二：未知样本分类预测/风险量化或排队收益均衡阈值推导",
        "问题三：基于评价/预测输出的资源分配规划模型与突发冲击情景分析",
    ],
    "统计分析与数据挖掘": [
        "问题一：多源流水数据清洗、特征工程构建与无监督分群画像",
        "问题二：时间窗口状态转移分析与关键影响因素统计检验/回归建模",
        "问题三：关联规则/分类预测挖掘与可落地的业务运营推荐方案",
    ],
    "预测分析": [
        "问题一：多维时序特征提取、代表性品类聚类筛选与平稳性检验",
        "问题二：多候选预测模型对比优选（误差指标评估）与未来多期需求外推",
        "问题三：耦合预测不确定性、提前期与服务水平约束的库存/排产优化模型",
    ],
    "几何与空间": [
        "问题一：空间坐标系建立与基准地形下关键几何量（距离/宽度/重叠率）解析推导",
        "问题二：一般姿态角/三维扩展下的向量空间关系建模与可行域刻画",
        "问题三：满足全覆盖与重叠约束的最优空间布局/测线规划及分区拟合拓展",
    ],
}


# ---------- 缓存与索引辅助 ----------

_MEM: dict[str, object] = {}


def _chunks() -> list[dict]:
    if "chunks" not in _MEM:
        _MEM["chunks"] = [json.loads(l) for l in CHUNKS_PATH.read_text(encoding="utf-8").splitlines()]
    return _MEM["chunks"]  # type: ignore[return-value]


def _chunk_bm25() -> BM25:
    if "chunk_bm25" not in _MEM:
        _MEM["chunk_bm25"] = BM25([c["text"] for c in _chunks()])
    return _MEM["chunk_bm25"]  # type: ignore[return-value]


def _card_doc(c: dict) -> str:
    sps = " ".join(
        f"{sp.get('question', '')} {' '.join(sp.get('models', []))} {' '.join(sp.get('algorithms', []))}"
        for sp in c.get("subproblems", [])
    )
    notes = (c.get("review") or {}).get("notes", "")
    basis = (c.get("review") or {}).get("category_basis", "")
    return " ".join([
        c.get("id", ""),
        c.get("problem_title", "") * 2,
        c.get("paper_title", "") * 2,
        c.get("category", "") * 2,
        " ".join(c.get("families", [])) * 2,
        " ".join(c.get("techniques", [])),
        " ".join(c.get("algorithms", [])) * 2,
        sps * 2,
        basis,
        notes,
        (c.get("abstract") or "")[:1200],
    ])


def _card_bm25(cards: list[dict]) -> BM25:
    key = f"card_bm25_{len(cards)}"
    if key not in _MEM:
        _MEM[key] = BM25([_card_doc(c) for c in cards])
    return _MEM[key]  # type: ignore[return-value]


# ---------- 第 1 步：赛题拆解与特征识别 ----------

SUBQ_PAT = re.compile(
    r"(?:^|\n)\s*(?:[-*•]\s*)?"
    r"(?:"
    r"(?:问题|任务|小问|阶段)\s*([一二三四五六1-6])\s*[：:、.．\s]"
    r"|第\s*([一二三四五六1-6])\s*问\s*[：:、.．\s]"
    r"|[（(]\s*([1-6一二三四五六])\s*[)）]\s*"
    r")"
    r"([^\n]+(?:\n(?!\s*(?:[-*•]\s*)?(?:(?:问题|任务|小问|阶段)\s*[一二三四五六1-6]|第\s*[一二三四五六1-6]\s*问|[（(]\s*[1-6一二三四五六]\s*[)）]))[^\n]+)*)",
)

CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}


def _to_no(tok: str, fallback: int) -> int:
    tok = tok.strip()
    if tok.isdigit():
        return int(tok)
    return CN_NUM.get(tok, fallback)


def parse_problem(text: str, category_hint: str = "", traits_hint: list[str] | None = None) -> dict:
    raw = text.strip()
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    first = re.sub(r"^#+\s*", "", lines[0]) if lines else "新赛题破题分析"
    if len(first) <= 36 and len(lines) > 1 and not re.match(r"^(问题|任务|第[一二三123]问)", first):
        title = first
    else:
        title = re.split(r"[。；！？\n]", first)[0][:34] + ("…" if len(first) > 34 else "")

    tl = raw.lower()

    # 题型打分
    cat_scores: dict[str, float] = {}
    for cat in taxonomy.CATEGORIES:
        kws = set(taxonomy.CATEGORY_KEYWORDS.get(cat, [])) | set(CATEGORY_EXTRA_KEYWORDS.get(cat, []))
        hits = [kw for kw in kws if kw.lower() in tl]
        cat_scores[cat] = round(sum(1.4 if len(kw) >= 3 else 1.0 for kw in hits), 2)

    if category_hint and category_hint in taxonomy.CATEGORIES:
        cat_scores[category_hint] = round(cat_scores.get(category_hint, 0.0) + 6.0, 2)

    ranked_cats = sorted(cat_scores.items(), key=lambda kv: -kv[1])
    primary_cat = ranked_cats[0][0] if ranked_cats and ranked_cats[0][1] > 0 else "优化调度"
    secondary_cat = (ranked_cats[1][0]
                     if len(ranked_cats) > 1 and ranked_cats[1][1] >= max(2.0, ranked_cats[0][1] * 0.45)
                     else None)

    # 特征识别
    trait_hits: list[str] = []
    for tname, kws in TRAIT_KEYWORDS.items():
        if any(k.lower() in tl for k in kws):
            trait_hits.append(tname)
    for th in (traits_hint or []):
        if th in TRAIT_KEYWORDS and th not in trait_hits:
            trait_hits.append(th)
    if not trait_hits:
        trait_hits = ["离散规划与排程"]

    # 子问题提取
    subquestions = []
    for idx, m in enumerate(SUBQ_PAT.finditer(raw), 1):
        tok = m.group(1) or m.group(2) or m.group(3) or str(idx)
        body = re.sub(r"\s+", " ", m.group(4)).strip()
        if len(body) >= 6:
            subquestions.append({"no": _to_no(tok, idx), "text": body[:320]})

    auto_decomposed = False
    if not subquestions:
        auto_decomposed = True
        templates = DEFAULT_DECOMPOSITION.get(primary_cat, DEFAULT_DECOMPOSITION["优化调度"])
        for idx, t in enumerate(templates, 1):
            subquestions.append({"no": idx, "text": re.sub(r"^问题[一二三四]：", "", t)})

    # 提取赛题核心词（用于解释匹配原因）
    all_domain_terms = sorted(
        {kw for kws in list(TRAIT_KEYWORDS.values()) + list(CATEGORY_EXTRA_KEYWORDS.values())
         for kw in kws if len(kw) >= 2 and kw.lower() in tl},
        key=lambda x: (-len(x), x),
    )[:12]

    return {
        "title": title,
        "raw_text": raw,
        "primary_category": primary_cat,
        "secondary_category": secondary_cat,
        "category_scores": [{"category": k, "score": v} for k, v in ranked_cats if v > 0][:4],
        "traits": trait_hits,
        "keywords": all_domain_terms,
        "subquestions": subquestions,
        "auto_decomposed": auto_decomposed,
    }


# ---------- 第 2 步：历年真题组与获奖范文多路匹配 ----------

def _explain_card_match(parsed: dict, card: dict) -> str:
    reasons = []
    if card.get("category") == parsed["primary_category"]:
        reasons.append(f"同属「{card['category']}」主力题型")
    elif parsed.get("secondary_category") and card.get("category") == parsed["secondary_category"]:
        reasons.append(f"覆盖交叉题型「{card['category']}」")

    card_blob = _card_doc(card).lower()
    shared_kw = [k for k in parsed["keywords"] if k.lower() in card_blob][:4]
    if shared_kw:
        reasons.append("共同特征词：" + "、".join(shared_kw))

    fams = card.get("families", [])[:2]
    if fams:
        reasons.append("可迁移模型族：" + " + ".join(fams))
    return "；".join(reasons) or "问题阶段结构与求解链路高度相似"


def match_precedents(parsed: dict, cards: list[dict], chunks: list[dict],
                     dense_rank_fn=None) -> dict:
    q = parsed["raw_text"]
    cbm = _card_bm25(cards)
    c_scores = cbm.scores(q)

    # 题型加权：主类 +35%，次类 +18%，特征模型族轻度加分
    trait_family_boost: set[str] = set()
    if "评价赋权与分级" in parsed["traits"]:
        trait_family_boost.add("综合评价/赋权")
    if "离散规划与排程" in parsed["traits"]:
        trait_family_boost |= {"单目标数学规划", "多目标规划", "图论/网络优化"}
    if "多阶段动态决策" in parsed["traits"]:
        trait_family_boost |= {"动态规划/多阶段决策", "博弈论/机制设计"}
    if "随机不确定与鲁棒" in parsed["traits"]:
        trait_family_boost |= {"随机规划", "蒙特卡洛/仿真", "随机过程/马尔可夫"}
    if "时序预测与外推" in parsed["traits"]:
        trait_family_boost.add("时间序列预测")
    if "空间几何与覆盖" in parsed["traits"]:
        trait_family_boost.add("几何建模")
    if "统计分群与挖掘" in parsed["traits"]:
        trait_family_boost |= {"聚类分析", "机器学习/集成学习", "统计回归", "关联规则"}
    if "多目标权衡" in parsed["traits"]:
        trait_family_boost.add("多目标规划")

    # 块级检索投票
    ch_bm_rank = top(_chunk_bm25().scores(q), 80)
    if dense_rank_fn is not None:
        try:
            ch_d_rank = dense_rank_fn(q, 80)
            ch_rank = rrf([ch_bm_rank, ch_d_rank])
        except Exception:
            ch_rank = ch_bm_rank
    else:
        ch_rank = ch_bm_rank

    paper_chunk_bonus: Counter[str] = Counter()
    paper_best_chunk: dict[str, dict] = {}
    for pos, idx in enumerate(ch_rank[:50]):
        ch = chunks[idx]
        pid = ch["paper"]
        paper_chunk_bonus[pid] += 1.0 / (15 + pos)
        if pid not in paper_best_chunk:
            paper_best_chunk[pid] = ch

    max_cs = max(c_scores) if c_scores and max(c_scores) > 0 else 1.0
    scored_cards = []
    for c, raw_s in zip(cards, c_scores):
        norm_s = raw_s / max_cs
        cat_b = (0.30 if c.get("category") == parsed["primary_category"]
                 else (0.16 if c.get("category") == parsed.get("secondary_category") else 0.0))
        fam_overlap = len(set(c.get("families", [])) & trait_family_boost)
        fam_b = min(0.24, 0.08 * fam_overlap)
        chk_b = min(0.30, paper_chunk_bonus.get(c["id"], 0.0) * 1.8)
        total = round(norm_s * 0.55 + cat_b + fam_b + chk_b, 4)
        best_ch = paper_best_chunk.get(c["id"])
        scored_cards.append({
            "card": c,
            "score": total,
            "why": _explain_card_match(parsed, c),
            "best_chunk": {
                "section": best_ch["title"],
                "page": best_ch["page"],
                "snippet": best_ch["text"][:180],
            } if best_ch else None,
        })

    scored_cards.sort(key=lambda x: -x["score"])

    # 按赛题组聚合（如 2020-B 穿越沙漠 ×4 篇）
    by_group: dict[str, list[dict]] = defaultdict(list)
    for item in scored_cards:
        c = item["card"]
        gid = f"{c['year']}-{c['letter']}"
        by_group[gid].append(item)

    group_list = []
    for gid, items in by_group.items():
        avg_top2 = sum(x["score"] for x in items[:2]) / min(len(items), 2)
        c0 = items[0]["card"]
        all_fams = Counter(f for x in items for f in x["card"].get("families", []))
        routes_preview = []
        for x in items[:4]:
            cx = x["card"]
            sp_m = [m for sp in cx.get("subproblems", [])[:2] for m in sp.get("models", [])[:1]]
            algs = cx.get("algorithms", [])[:3]
            dedup_core = list(dict.fromkeys(sp_m + algs))[:3]
            raw_note = ((cx.get("review") or {}).get("notes") or "").strip()
            short_note = raw_note if len(raw_note) <= 130 else (raw_note[:128].rstrip("，；、 ") + "…")
            routes_preview.append({
                "id": cx["id"],
                "paper_title": cx.get("paper_title", ""),
                "core": " + ".join(dedup_core) or "、".join(cx.get("families", [])[:2]),
                "note": short_note,
            })
        group_list.append({
            "group_id": gid,
            "problem_title": c0.get("problem_title", ""),
            "category": c0.get("category", ""),
            "paper_count": len(items),
            "score": round(avg_top2, 3),
            "top_families": [k for k, _ in all_fams.most_common(4)],
            "why": items[0]["why"],
            "papers": routes_preview,
        })
    group_list.sort(key=lambda g: -g["score"])

    top_papers = []
    for item in scored_cards[:6]:
        c = item["card"]
        top_papers.append({
            "id": c["id"],
            "year": c["year"],
            "problem_title": c.get("problem_title", ""),
            "paper_title": c.get("paper_title", ""),
            "category": c.get("category", ""),
            "families": c.get("families", []),
            "techniques": c.get("techniques", []),
            "algorithms": c.get("algorithms", []),
            "score": round(item["score"], 3),
            "why": item["why"],
            "coach_note": (c.get("review") or {}).get("notes", ""),
            "best_chunk": item["best_chunk"],
        })

    # 语料缺口诚实提示
    cat_counts = Counter(c.get("category") for c in cards)
    gap_warning = ""
    if cat_counts.get(parsed["primary_category"], 0) == 0:
        gap_warning = (
            f"语料覆盖提示：当前 30 篇已核验语料中「{parsed['primary_category']}」专类论文为 0 篇。"
            "系统已自动退化检索库内含相似交叉方法（随机模拟、几何推导、优化反演）的获奖论文供方法级参考，"
            "物理控制方程/专有分布推导请结合教材补充。"
        )

    return {
        "scored_cards": scored_cards,
        "problem_groups": group_list[:4],
        "top_papers": top_papers,
        "gap_warning": gap_warning,
    }


# ---------- 第 3 步：逐问建模路线推荐（保底路线 + 冲奖进阶路线） ----------

def build_subproblem_plan(parsed: dict, matched: dict, cards: list[dict],
                          chunks: list[dict]) -> list[dict]:
    # 建立全体历史子问题索引
    hist_sps = []
    hist_docs = []
    card_rank_map = {x["card"]["id"]: x["score"] for x in matched["scored_cards"]}
    for c in cards:
        for sp in c.get("subproblems", []):
            entry = {
                "paper": c["id"],
                "problem_title": c.get("problem_title", ""),
                "category": c.get("category", ""),
                "no": int(sp.get("no") or 1),
                "question": sp.get("question", ""),
                "models": sp.get("models", []),
                "algorithms": sp.get("algorithms", []),
                "families": c.get("families", []),
                "coach_note": (c.get("review") or {}).get("notes", ""),
                "card_score": card_rank_map.get(c["id"], 0.0),
            }
            hist_sps.append(entry)
            hist_docs.append(
                f"{sp.get('question', '')} {' '.join(sp.get('models', []))} "
                f"{' '.join(sp.get('algorithms', []))} {c.get('category', '')} "
                f"{' '.join(c.get('families', []))}"
            )
    sp_bm25 = BM25(hist_docs)
    cbm = _chunk_bm25()

    plans = []
    for u_sp in parsed["subquestions"]:
        u_no = u_sp["no"]
        u_q = u_sp["text"]
        # 结合单问描述 + 整体题型核心词做检索
        query = f"{u_q} {' '.join(parsed['keywords'][:5])}"
        bm_s = sp_bm25.scores(query)
        max_bm = max(bm_s) if bm_s and max(bm_s) > 0 else 1.0

        ranked = []
        for entry, s in zip(hist_sps, bm_s):
            # 同一题序（如第1问对第1问、末问对末问）给予适度结构对齐奖励
            stage_bonus = 0.14 if entry["no"] == u_no else (0.06 if abs(entry["no"] - u_no) == 1 else 0.0)
            comb = (s / max_bm) * 0.52 + entry["card_score"] * 0.34 + stage_bonus
            ranked.append((comb, entry))
        ranked.sort(key=lambda kv: -kv[0])

        # 去重：每篇论文最多入选 1 个最匹配子问题进入 Top 对标池
        top_sp = []
        seen_p = set()
        for sc, entry in ranked:
            if entry["paper"] in seen_p:
                continue
            seen_p.add(entry["paper"])
            top_sp.append(entry)
            if len(top_sp) >= 6:
                break

        fam_cnt: dict[str, list[str]] = defaultdict(list)
        mod_cnt: dict[str, list[str]] = defaultdict(list)
        alg_cnt: dict[str, list[str]] = defaultdict(list)
        for e in top_sp:
            for f in e["families"][:2]:
                if e["paper"] not in fam_cnt[f]:
                    fam_cnt[f].append(e["paper"])
            for m in e["models"]:
                mk = re.sub(r"\s+", "", m)
                if mk and e["paper"] not in mod_cnt[mk]:
                    mod_cnt[mk].append(e["paper"])
            for a in e["algorithms"]:
                ak = re.sub(r"\s+", "", a)
                if ak and e["paper"] not in alg_cnt[ak]:
                    alg_cnt[ak].append(e["paper"])

        sorted_fams = sorted(fam_cnt.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:3]
        sorted_mods = sorted(mod_cnt.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:4]
        sorted_algs = sorted(alg_cnt.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:4]

        # 组装「稳健保底路线」与「冲奖进阶路线」
        base_mods = [k for k, _ in sorted_mods[:2]] or [k for k, _ in sorted_fams[:1]]
        base_algs = [k for k, _ in sorted_algs[:2]]
        base_papers = sorted({p for _, ps in sorted_mods[:2] for p in ps[:2]} | {top_sp[0]["paper"]})[:3] if top_sp else []

        adv_mods = [k for k, _ in sorted_mods[2:4]] or [k for k, _ in sorted_fams[1:3]]
        adv_algs = [k for k, _ in sorted_algs[2:4]] or [k for k, _ in sorted_algs[:2]]
        # 提炼对标卡片中的高阶技巧点评
        adv_tip = next((e["coach_note"] for e in top_sp if len(e.get("coach_note", "")) >= 18), "")
        adv_papers = [e["paper"] for e in top_sp[1:4]]

        # 检索 2 条原文方法片段作为直接证据
        ch_idxs = distinct_papers(top(cbm.scores(query), 40), chunks, 2)
        ev_snippets = [
            {
                "paper": chunks[i]["paper"],
                "section": chunks[i]["title"],
                "page": chunks[i]["page"],
                "text": chunks[i]["text"][:220],
            }
            for i in ch_idxs
        ]

        plans.append({
            "no": u_no,
            "question": u_q,
            "recommended_families": [{"name": k, "papers": ps} for k, ps in sorted_fams],
            "baseline_route": {
                "models": base_mods,
                "algorithms": base_algs,
                "papers": base_papers,
                "summary": (
                    f"优先建立{' / '.join(base_mods) or '标准数学模型'}，"
                    f"配合{' + '.join(base_algs) or '精确/数值算法'}给出可复现基准解"
                ),
            },
            "advanced_route": {
                "models": adv_mods or base_mods,
                "algorithms": adv_algs,
                "papers": adv_papers or base_papers,
                "summary": (
                    f"可对比引入{' / '.join(adv_mods or base_mods)}与{' + '.join(adv_algs) or '启发式/仿真互证'}做双路线对照"
                ),
                "coach_insight": adv_tip[:160],
            },
            "precedents": [
                {
                    "paper": e["paper"],
                    "sub_no": e["no"],
                    "problem_title": e["problem_title"],
                    "question": e["question"],
                    "models": e["models"],
                    "algorithms": e["algorithms"],
                }
                for e in top_sp[:3]
            ],
            "evidence": ev_snippets,
        })
    return plans


# ---------- 第 4 步：检验套路、防失分清单与写作分工 ----------

def build_quality_guards(parsed: dict, matched: dict, sub_plans: list[dict],
                         chunks: list[dict]) -> dict:
    top_ids = {p["id"] for p in matched["top_papers"]}
    # 从匹配论文或全库中找灵敏度/稳健性检验真实片段
    sens_query = f"灵敏度分析 稳健性检验 误差分析 参数扰动 {parsed['primary_category']}"
    sens_ranks = top(_chunk_bm25().scores(sens_query), 60)
    preferred = [i for i in sens_ranks if chunks[i]["paper"] in top_ids
                 and re.search(r"灵敏度|稳健|误差|检验|扰动|仿真", chunks[i]["title"] + chunks[i]["text"])]
    fallback = [i for i in sens_ranks
                if re.search(r"灵敏度|稳健|误差|检验", chunks[i]["title"] + chunks[i]["text"])]
    picked = distinct_papers(preferred + fallback, chunks, 3)

    sensitivity_examples = [
        {
            "paper": chunks[i]["paper"],
            "section": chunks[i]["title"],
            "page": chunks[i]["page"],
            "snippet": chunks[i]["text"][:200],
        }
        for i in picked
    ]

    # 国赛获奖摘要骨架模板
    abs_lines = [
        f"【总括段】针对「{parsed['title']}」，本文围绕{'、'.join(parsed['traits'][:3])}等核心矛盾，"
        f"依次建立了" + "、".join(
            (sp["baseline_route"]["models"][0] if sp["baseline_route"]["models"] else f"问题{sp['no']}模型")
            for sp in sub_plans[:3]
        ) + "，完成了从基准求解到稳健性验证的闭环分析。"
    ]
    for sp in sub_plans:
        m_str = "与".join(sp["baseline_route"]["models"][:2]) or "核心数学模型"
        a_str = "、".join(sp["baseline_route"]["algorithms"][:2]) or "数值求解算法"
        abs_lines.append(
            f"【针对问题 {sp['no']}】首先（交代预处理/几何或机理简化假设），建立 {m_str}，"
            f"采用 {a_str} 编程求解，得到关键量化结果：【务必填入具体数值/最优指标/方案表编号】。"
        )
    abs_lines.append(
        "【检验与推广段】最后，对关键外生参数（如步长/权重/损耗率/需求波动 ±5%~10%）开展灵敏度分析与双方法交叉验证，"
        "给出结论保持稳定的参数区间，证明模型具有较强鲁棒性与工程实用价值。"
    )

    pitfalls = list(CATEGORY_PITFALLS.get(parsed["primary_category"], CATEGORY_PITFALLS["优化调度"]))
    if parsed.get("secondary_category") and parsed["secondary_category"] in CATEGORY_PITFALLS:
        pitfalls.append(CATEGORY_PITFALLS[parsed["secondary_category"]][0])

    return {
        "pitfalls": pitfalls,
        "sensitivity_examples": sensitivity_examples,
        "abstract_template": abs_lines,
        "team_schedule": TEAM_SCHEDULE,
    }


TEAM_SCHEDULE = [
        {"window": "第 1–6 小时（破题定纲）",
         "modeling": "精读下方 Top-3 对标真题卡片，敲定各问决策变量、符号表与假设边界",
         "coding": "完成附件探索性数据分析（缺失/异常/分布图），跑通问题 1 最小验证样例",
         "writing": "搭建正文 LaTeX/Word 框架，同步撰写问题重述、问题分析流程图与符号说明"},
        {"window": "第 7–30 小时（主模型攻坚）",
         "modeling": "推导问题 1–2 完整方程与约束，设计压缩搜索空间的数学性质/引理",
         "coding": "实现问题 1–2 保底求解器并导出结果大表，绘制核心可视化对比图",
         "writing": "边出结果边写问题 1–2 的“模型建立与求解”，杜绝最后一天集中堆砌"},
        {"window": "第 31–54 小时（进阶与不确定性）",
         "modeling": "完成问题 3 动态/随机/多目标扩展建模，设计双算法互证方案",
         "coding": "跑通问题 3 求解及关键参数 ±5%/±10% 灵敏度扫描实验、随机稳定性实验",
         "writing": "完成问题 3 正文、灵敏度分析专节与模型优缺点评价"},
        {"window": "第 55–72 小时（摘要打磨与核验）",
         "modeling": "逐项核查所有约束可行性、量纲一致性与极端边界退化情形",
         "coding": "整理支撑材料代码目录、复核正文中每个数字与图表完全一致",
         "writing": "精修 800–1000 字高分摘要（至少迭代 3 版），检查排版、公式编号与图表自明性"},
]


# ---------- 第 5 步：渲染可导出 Markdown 破题提纲 ----------

def _cite_tag(paper: str, section: str = "", page=None) -> str:
    sec = f" §{section}" if section else ""
    pg = f" p.{page}" if page else ""
    return f"[{paper}{sec}{pg}]"


def render_markdown(plan: dict) -> str:
    p = plan["parsed"]
    m = plan["matched"]
    g = plan["guards"]
    lines = [
        f"# 《{p['title']}》参赛破题与建模方案提纲",
        "",
        f"- 生成时间：{plan['generated_at']}",
        f"- 识别主类：**{p['primary_category']}**"
        + (f"（交叉题型：**{p['secondary_category']}**）" if p.get("secondary_category") else ""),
        f"- 问题特征：{' / '.join(p['traits'])}",
        "- 知识库依据：CUMCM 30 篇已核验获奖论文卡片 + 1,909 个页码级原文知识块",
        "",
    ]
    if m.get("gap_warning"):
        lines += [f"> ⚠️ {m['gap_warning']}", ""]

    lines += ["## 一、最相似历年国赛真题对标（同题多解视野）", ""]
    for grp in m["problem_groups"]:
        lines.append(f"### {grp['group_id']} 《{grp['problem_title']}》（库内 {grp['paper_count']} 篇获奖范文 · {grp['category']}）")
        lines.append(f"- **迁移理由**：{grp['why']}")
        for rp in grp["papers"]:
            note = f" —— *{rp['note']}*" if rp["note"] else ""
            lines.append(f"  - `{rp['id']}`：{rp['core']}{note}")
        lines.append("")

    lines += ["## 二、分问建模路线推荐（保底方案 vs 冲奖进阶）", ""]
    if p.get("auto_decomposed"):
        lines += ["> 注：输入文本未显式标出“问题一/二/三”，系统已按国赛标准递进结构自动拆解为三阶段。", ""]

    for sp in plan["subproblem_plans"]:
        lines.append(f"### 问题 {sp['no']}：{sp['question']}")
        fams = "、".join(f"{x['name']}（{', '.join(x['papers'][:2])}）" for x in sp["recommended_families"])
        if fams:
            lines.append(f"- **推荐模型族**：{fams}")
        br = sp["baseline_route"]
        ar = sp["advanced_route"]
        lines.append(f"- **稳健保底路线**：{br['summary']} "
                     + " ".join(f"`[{pid}]`" for pid in br["papers"]))
        lines.append(f"- **冲奖进阶路线**：{ar['summary']} "
                     + " ".join(f"`[{pid}]`" for pid in ar["papers"]))
        if ar.get("coach_insight"):
            lines.append(f"  - 💡 **获奖范文拆解提示**：{ar['coach_insight']}")
        if sp["precedents"]:
            lines.append("- **对标历史子问题**：")
            for pr in sp["precedents"]:
                lines.append(
                    f"  - `[{pr['paper']} 问题{pr['sub_no']}]` {pr['question']} → "
                    f"模型：{'、'.join(pr['models']) or '—'} ｜ 算法：{'、'.join(pr['algorithms']) or '—'}"
                )
        for ev in sp["evidence"]:
            lines.append(f"- **原文证据** {_cite_tag(ev['paper'], ev['section'], ev['page'])}：{ev['text'][:140]}…")
        lines.append("")

    if plan.get("llm_custom") and plan["llm_custom"].get("answer"):
        lines += [
            "## 三、AI 针对本题的深度定制建模方案",
            "",
            f"> 生成模型：`{plan['llm_custom'].get('model', '')}`（严格限定基于上述召回卡片与原文片段生成）",
            "",
            plan["llm_custom"]["answer"],
            "",
        ]

    sec_no = "四" if (plan.get("llm_custom") and plan["llm_custom"].get("answer")) else "三"
    sec_next = "五" if sec_no == "四" else "四"
    sec_last = "六" if sec_no == "四" else "五"

    lines += [f"## {sec_no}、灵敏度检验套路与防失分红线", "", "### 常见失分预警"]
    for pf in g["pitfalls"]:
        lines.append(f"- {pf}")
    lines += ["", "### 获奖论文检验写法参考"]
    for se in g["sensitivity_examples"]:
        lines.append(f"- {_cite_tag(se['paper'], se['section'], se['page'])}：{se['snippet']}…")

    lines += ["", f"## {sec_next}、国赛高分摘要写作骨架（直接填空打磨）", ""]
    for ln in g["abstract_template"]:
        lines.append(f"- {ln}")

    lines += ["", f"## {sec_last}、72 小时三人队协同时间表", "",
              "| 阶段 | 建模手 | 编程手 | 写作手 |", "|---|---|---|---|"]
    for row in g["team_schedule"]:
        lines.append(f"| {row['window']} | {row['modeling']} | {row['coding']} | {row['writing']} |")
    lines.append("")
    return "\n".join(lines)


# ---------- 可选第 6 步：LLM 深度定制分析（受引用校验约束） ----------

BLUEPRINT_SYSTEM = """你是全国大学生数学建模竞赛（CUMCM）资深指导教练。
用户会给你一道【新赛题描述】以及知识库自动召回的【对标获奖论文卡片与原文材料】。

请你结合对标材料，为这道新赛题撰写一份**具体、可落地、可直接指导建模与编程**的定制化破题建议：
1. 针对新赛题的每一问，给出推荐的决策变量/状态定义、目标函数方向、核心约束转化思路，并指明借鉴了哪篇获奖论文的做法，紧跟引用标记，格式严格为 [论文编号 §章节 p.页码]（若为卡片字段则写 [论文编号 §卡片字段]）。
2. 禁止编造材料之外不存在的国赛论文编号或虚假统计数字！
3. 点出 1~2 个能让评委眼前一亮的“冲国一加分设计”（如先证性质缩减搜索空间、主客观组合赋权、双算法互证、随机稳定性实验等，均需绑定材料中的真实范文出处）。
4. 用中文，结构清晰，控制在 750 字以内，不要任何套话。"""


def enhance_with_llm(plan: dict, llm_override: dict | None = None) -> dict:
    from llm import chat
    from qa import parse_citations

    mats: list[dict] = []
    cards_by_id = {c["id"]: c for c in load_cards()}
    for tp in plan["matched"]["top_papers"][:5]:
        c = cards_by_id.get(tp["id"])
        if not c:
            continue
        sps = "\n".join(
            f"  问题{sp.get('no')}：{sp.get('question','')}｜模型={'、'.join(sp.get('models',[]))}｜算法={'、'.join(sp.get('algorithms',[]))}"
            for sp in c.get("subproblems", [])
        )
        notes = (c.get("review") or {}).get("notes", "")
        txt = (f"赛题：{c.get('problem_title','')}｜题名：{c.get('paper_title','')}｜题型：{c.get('category','')}\n"
               f"模型族：{'、'.join(c.get('families',[]))}\n{sps}\n专家点评：{notes}")
        mats.append({"n": len(mats) + 1, "paper": c["id"], "section": "卡片字段", "page": None, "text": txt})

    seen_ev = set()
    for sp in plan["subproblem_plans"]:
        for ev in sp["evidence"]:
            key = (ev["paper"], ev["section"], ev["page"])
            if key in seen_ev:
                continue
            seen_ev.add(key)
            mats.append({"n": len(mats) + 1, "paper": ev["paper"],
                         "section": ev["section"], "page": ev["page"], "text": ev["text"]})
    for se in plan["guards"]["sensitivity_examples"][:2]:
        key = (se["paper"], se["section"], se["page"])
        if key not in seen_ev:
            seen_ev.add(key)
            mats.append({"n": len(mats) + 1, "paper": se["paper"],
                         "section": se["section"], "page": se["page"], "text": se["snippet"]})

    mat_str = "\n\n".join(
        f"【材料 {m['n']}】{_cite_tag(m['paper'], m['section'], m['page'])}\n{m['text']}"
        for m in mats
    )
    user_prompt = (
        f"【新赛题描述】\n{plan['parsed']['raw_text']}\n\n"
        f"【系统结构化识别】主类={plan['parsed']['primary_category']}，特征={'、'.join(plan['parsed']['traits'])}\n\n"
        f"【对标获奖论文卡片与原文材料】\n{mat_str}\n\n"
        "请按系统规则输出针对本题的深度定制建模方案。"
    )
    rep = chat([{"role": "system", "content": BLUEPRINT_SYSTEM},
                {"role": "user", "content": user_prompt}],
               override=llm_override, temperature=0, max_tokens=1500)
    cites = parse_citations(rep.text, mats)
    return {
        "answer": rep.text.strip(),
        "model": rep.model,
        "ms": rep.ms,
        "citations": cites["citations"],
        "unknown_papers": cites["unknown_papers"],
    }


# ---------- 主入口 ----------

def generate_blueprint(text: str, *, category_hint: str = "",
                       traits_hint: list[str] | None = None,
                       use_llm: bool = False,
                       llm_override: dict | None = None,
                       dense_rank_fn=None) -> dict:
    t0 = time.time()
    cards = load_cards()
    cs = _chunks()
    parsed = parse_problem(text, category_hint=category_hint, traits_hint=traits_hint)
    matched = match_precedents(parsed, cards, cs, dense_rank_fn=dense_rank_fn)
    sub_plans = build_subproblem_plan(parsed, matched, cards, cs)
    guards = build_quality_guards(parsed, matched, sub_plans, cs)

    plan = {
        "parsed": parsed,
        "matched": {
            "problem_groups": matched["problem_groups"],
            "top_papers": matched["top_papers"],
            "gap_warning": matched["gap_warning"],
        },
        "subproblem_plans": sub_plans,
        "guards": guards,
        "llm_custom": None,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    if use_llm:
        plan["llm_custom"] = enhance_with_llm(plan, llm_override=llm_override)

    plan["markdown"] = render_markdown(plan)
    plan["total_ms"] = int((time.time() - t0) * 1000)
    return plan


def main() -> None:
    ap = argparse.ArgumentParser(description="国赛新题破题与建模方案向导")
    ap.add_argument("--text", default="", help="新赛题描述文本")
    ap.add_argument("--preset", default="", help="内置示例 ID，如 preset-opt / preset-eval")
    ap.add_argument("--category", default="", help="可选：强制指定题型")
    ap.add_argument("--llm", action="store_true", help="启用大模型生成深度定制分析（需配置 KB_LLM_*）")
    ap.add_argument("--out", default="", help="导出 Markdown 路径")
    ap.add_argument("--json", action="store_true", help="输出完整 JSON")
    args = ap.parse_args()

    text = args.text.strip()
    traits = None
    if args.preset:
        p = next((x for x in PRESETS if x["id"] == args.preset), None)
        if not p:
            valid = ", ".join(x["id"] for x in PRESETS)
            raise SystemExit(f"未知 preset: {args.preset}（可选：{valid}）")
        text = p["text"]
        traits = p.get("traits")
    if not text:
        text = PRESETS[0]["text"]
        traits = PRESETS[0]["traits"]

    plan = generate_blueprint(text, category_hint=args.category, traits_hint=traits, use_llm=args.llm)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print(plan["markdown"])
    if args.out:
        Path(args.out).write_text(plan["markdown"], encoding="utf-8")
        print(f"\n-> 已导出破题提纲：{args.out}")


if __name__ == "__main__":
    main()
