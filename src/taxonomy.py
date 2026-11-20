"""卡片受控词表：题型、模型族、交叉方法。

规则：
- category 是题型（互斥），families 是模型族（可多标签，但不得写父子重叠的泛称）；
- 求解算法只放在 algorithms，不放进 families；
- 灵敏度分析、指标体系这类跨题方法放进 techniques。
"""
CATEGORIES = [
    "优化调度",
    "评价与决策",
    "统计分析与数据挖掘",
    "预测分析",
    "几何与空间",
    "机理建模",
    "概率与仿真",
]

CATEGORY_KEYWORDS = {
    "优化调度": ["优化", "调度", "排程", "运输", "切割", "种植", "路径", "排产", "分配", "订购"],
    "评价与决策": ["评价", "决策", "信贷", "供应商", "检测", "赋权", "权重", "topsis", "熵权", "ahp"],
    "统计分析与数据挖掘": ["统计", "聚类", "判别", "成分", "相关性", "数据挖掘", "光谱", "玻璃", "画像"],
    "预测分析": ["预测", "时间序列", "arima", "指数平滑", "平滑", "灰色", "趋势", "需求预测"],
    "几何与空间": ["几何", "定位", "测线", "镜场", "队形", "空间", "遮挡", "坐标", "覆盖宽度"],
    "机理建模": ["机理", "物理", "传热", "光学", "力学", "控制方程", "守恒", "微分方程"],
    "概率与仿真": ["随机性", "不确定性", "概率", "蒙特卡洛", "鲁棒", "元胞自动机", "仿真"],
}

FAMILIES = [
    "单目标数学规划",
    "多目标规划",
    "随机规划",
    "动态规划/多阶段决策",
    "图论/网络优化",
    "决策分析",
    "博弈论/机制设计",
    "排队论",
    "蒙特卡洛/仿真",
    "综合评价/赋权",
    "统计回归",
    "时间序列预测",
    "机器学习/集成学习",
    "聚类分析",
    "因子分析/降维",
    "关联规则",
    "随机过程/马尔可夫",
    "几何建模",
    "机理模型/微分方程",
]

TECHNIQUES = [
    "启发式求解",
    "精确求解",
    "灵敏度分析",
    "误差分析",
    "仿真检验",
    "指标体系构建",
    "描述性统计",
    "数据预处理",
    "参数标定/反演",
]

# 旧词表中语义重叠或不属于模型族的词，迁移后不应再出现
RETIRED_FAMILIES = {
    "最优化模型",
    "数学规划",
    "启发式算法",
    "评价指标",
    "灵敏度分析",
    "指标打分/分级",
    "层次分析/评价体系",
}


def validate_cards(cards: list[dict]) -> list[str]:
    errors = []
    cats, fams, techs = set(CATEGORIES), set(FAMILIES), set(TECHNIQUES)
    for c in cards:
        cid = c.get("id", "?")
        if c.get("category") not in cats:
            errors.append(f"{cid}: category={c.get('category')!r}")
        bad_f = sorted(set(c.get("families", [])) - fams)
        if bad_f:
            errors.append(f"{cid}: families 不在词表 {bad_f}")
        bad_t = sorted(set(c.get("techniques", [])) - techs)
        if bad_t:
            errors.append(f"{cid}: techniques 不在词表 {bad_t}")
        retired = sorted(set(c.get("families", [])) & RETIRED_FAMILIES)
        if retired:
            errors.append(f"{cid}: families 含退役词 {retired}")
    return errors
