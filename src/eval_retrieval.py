"""跨论文细节题的检索评测：两种套件，分别看论文覆盖与节级定位。

easy（22 题）：现有题面多含原文特征词，用于回归，不用于区分模式优劣。
hard（12 题）：口语化改写 + 具体事实/数字，指标为
  - 论文级召回@5：top-5 覆盖了多少篇应命中的论文；
  - 节级命中@5：top-5 中是否有“该论文且包含指定证据短语”的块。

用法：
  python src/eval_retrieval.py --suite easy
  python src/eval_retrieval.py --suite hard
  python src/eval_retrieval.py --suite all --out /tmp/retrieval.md
"""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from search import BM25, CHUNKS, Dense, EMB, MODELS, Reranker, distinct_papers, rrf, top

K = 5

QUERIES = [
    ("哪几篇论文用生灭过程计算排队等待时间？", {"2019-C-308"}),
    ("哪篇对故障修复时间做了 20 组随机试验并用方差衡量稳定性？", {"2018-B-9296"}),
    ("哪几篇用贪心法或回溯法求解穿越沙漠？", {"2020-B-1297"}),
    ("哪篇用马尔可夫链/马尔可夫预测处理天气？", {"2020-B-1385", "2020-B-4109"}),
    ("哪篇用层次分析法确定指标权重？", {"2018-C-1068"}),
    ("哪篇用元胞自动机模拟上车点？", {"2019-C-137"}),
    ("哪些论文讨论短途车优先排队或插队？", {"2019-C-044", "2019-C-137", "2019-C-308"}),
    ("哪几篇用 Floyd/弗洛伊德算法化简地图？", {"2020-B-1297", "2020-B-1385"}),
    ("司机送客到机场后，是留下排队还是空车回市区，哪几篇讨论了这个决策？", {"2019-C-044", "2019-C-137", "2019-C-308"}),
    ("有没有论文用随机抽样的办法检验自己算出来的方案靠不靠谱？", {"2018-B-4343", "2018-B-9296", "2020-B-5186"}),
    ("先统计一批最优解、再归纳成规则的建模路子，哪篇用了？", {"2020-B-5186"}),
    ("哪些论文给排队等候的出租车设计了插队或优先通道？", {"2019-C-044", "2019-C-137", "2019-C-308"}),
    ("哪几篇用主成分分析给企业风险做综合评价？", {"2020-C-7093", "2020-C-7108"}),
    ("哪几篇用集成学习或随机森林预测违约？", {"2020-C-2409", "2020-C-9714"}),
    ("哪篇用遗传算法替代大规模非线性规划求信贷策略？", {"2020-C-7093"}),
    ("哪篇用系统聚类把企业分成几档来度量疫情冲击？", {"2020-C-9714"}),
    ("哪篇证明了切割损失为 0 的充要条件？", {"2021-D-017"}),
    ("哪篇没有建优化模型，而是用阈值判断流程图加 C 程序给切割方案？", {"2021-D-034"}),
    ("哪篇用三次指数平滑按趋势调平滑系数来预测物料需求？", {"2022-E-014"}),
    ("哪篇把 ARIMA 和指数平滑放在一起比平均相对误差来选预测模型？", {"2022-E-029"}),
    ("哪篇先证明平行等深线走向最优再用贪心逐条定测线间距？", {"2023-B-226"}),
    ("哪篇把斜坡重叠率的两种定义都建成模型、再用 CAD 画图对比取舍？", {"2023-B-311"}),
]

# (问题, {(论文, 证据短语)})：短语用于节级命中，必须能在该论文的块里逐字找到。
HARD_QUERIES = [
    ("哪篇把一千多种天气情况逐个算了一遍，再从最优解里总结规律？", {("2020-B-5186", "1024")}),
    ("哪篇用多个基分类器投票、综合准确率接近九成八来判断企业违约？", {("2020-C-9714", "SoftVoting")}),
    ("哪个队反复折半试探，确定产能最多能提高多少？", {("2021-C-085", "二分答案")}),
    ("哪篇先用一个投影方向衡量供应商综合能力，再用加速版进化算法求方向？", {("2021-C-169", "投影寻踪")}),
    ("哪篇把切割的多个目标按优先级逐个转成单目标求解？", {("2021-D-026", "序贯解法")}),
    ("哪篇在经典 RFM 上加了一个单次最高消费指标，并用 AHP 给指标定权？", {("2018-C-1068", "RFMT")}),
    ("哪篇用 6 个半年为步长的窗口观察会员活跃度怎么变化？", {("2018-C-4948", "6个时间窗口")}),
    ("哪篇让机器每次先模拟未来八步，再决定当前这一步怎么走？", {("2018-B-9296", "八步一走")}),
    ("哪篇用三种预测方法算平均相对误差，最后选了 ARIMA？", {("2022-E-029", "平均相对误差")}),
    ("哪篇把覆盖面积当第一目标、把重叠率当约束来布设测线？", {("2023-B-311", "主要目标法")}),
    ("哪篇用欧氏距离把无记录企业映射到已有信誉等级？", {("2020-C-7108", "欧氏距离")}),
    ("哪篇用购物篮关联分析给商品搭配促销？", {("2018-C-0934", "FP-Growth")}),
]


def paper_hits(idxs: list[int], chunks: list[dict]) -> list[str]:
    return [chunks[i]["paper"] for i in idxs]


def grade(papers: list[str], expected: set[str]) -> tuple[int, int]:
    return len(set(papers) & expected), len(expected)


def grade_section(idxs: list[int], chunks: list[dict],
                  expected: set[tuple[str, str]]) -> tuple[int, int]:
    got = {(chunks[i]["paper"], expected_phrase)
           for i in idxs
           for p, expected_phrase in expected
           if chunks[i]["paper"] == p and expected_phrase in chunks[i]["text"]}
    return len({p for p, _ in got}), len(expected)


def run_suite(name: str, queries, chunks: list[dict], engines) -> str:
    bm, dense, mat, rr = engines
    rows, totals = [], Counter()
    for q, expected in queries:
        bm_rank = top(bm.scores(q), 200)
        d_rank = top((mat @ dense.encode([q])[0]).tolist(), 200)
        fused = rrf([bm_rank, d_rank])
        results = {
            "bm25": bm_rank,
            "dense": d_rank,
            "fuse": fused,
            "rerank": rr.order(q, fused[:20], chunks, 20),
        }
        row = {"q": q}
        for mode, idxs in results.items():
            dedup = distinct_papers(idxs, chunks, K)
            if name == "easy":
                hit, need = grade(paper_hits(dedup, chunks), expected)
                row[mode] = f"{hit}/{need}"
                totals[mode] += hit
                totals[mode + "_need"] += need
            else:
                papers = {p for p, _ in expected}
                ph, pn = grade(paper_hits(dedup, chunks), papers)
                sh, sn = grade_section(idxs[:K], chunks, expected)
                row[mode] = f"文{ph}/{pn}·节{sh}/{sn}"
                totals[mode + "_paper"] += ph
                totals[mode + "_paper_need"] += pn
                totals[mode + "_section"] += sh
                totals[mode + "_section_need"] += sn
        rows.append(row)

    hdr = ["题目", "bm25", "dense", "fuse", "rerank"]
    lines = [f"### {name} 套件（{len(queries)} 题）", "",
             "| " + " | ".join(hdr) + " |", "|" + "---|" * len(hdr)]
    for r in rows:
        lines.append("| " + " | ".join([r["q"]] + [r[m] for m in hdr[1:]]) + " |")
    lines.append("")
    for m in hdr[1:]:
        if name == "easy":
            lines.append(f"- {m}: 论文级召回 {totals[m]}/{totals[m + '_need']}")
        else:
            lines.append(f"- {m}: 论文级召回 {totals[m + '_paper']}/{totals[m + '_paper_need']}；"
                         f"节级命中 {totals[m + '_section']}/{totals[m + '_section_need']}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["easy", "hard", "all"], default="easy")
    ap.add_argument("--out", default=None, help="把 Markdown 结果写到文件")
    args = ap.parse_args()

    chunks = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines()]
    bm = BM25([c["text"] for c in chunks])
    dense = Dense(MODELS / "BAAI--bge-m3" / "snapshots" / "master")
    mat = np.load(EMB)
    rr = Reranker()
    engines = (bm, dense, mat, rr)

    parts = []
    if args.suite in ("easy", "all"):
        parts.append(run_suite("easy", QUERIES, chunks, engines))
    if args.suite in ("hard", "all"):
        parts.append(run_suite("hard", HARD_QUERIES, chunks, engines))
    text = "\n\n".join(parts)
    print(text)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
