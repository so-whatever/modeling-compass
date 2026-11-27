"""生成 Python 端的参考输出，供 tests/test_engine.js 校验浏览器端引擎与 Python 后端逐项一致。

用法：python3 tests/gen_parity.py   → tests/parity_expected.json
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import blueprint as bp  # noqa: E402
import qa  # noqa: E402
from search import distinct_papers, top  # noqa: E402

FREE_TEXTS = [
    "某新能源车企需要评估200家电池供应商风险并制定未来12周订购与转运分配方案",
    "建立多层高温防护服一维热传导偏微分方程并反演最优厚度",
    "城市共享单车调度：\n问题1：预测各站点早高峰借还需求\n问题2：设计调度车辆路径使缺车率最低\n问题3：考虑天气随机性给出鲁棒调度方案",
]

SEARCH_QUERIES = [
    "哪几篇论文用生灭过程计算排队等待时间？",
    "哪篇用马尔可夫链/马尔可夫预测处理天气？",
    "哪篇证明了切割损失为 0 的充要条件？",
    "哪几篇用集成学习或随机森林预测违约？",
    "灵敏度分析 稳健性检验",
]

LOCATE_QS = [
    "2020 年 B 题的获奖论文是怎么建模的？",
    "2021 年 D 题 026 号论文如何处理切割问题的多目标？",
    "2018-C-1068 怎么给会员分级？",
    "2024 年 B 题的获奖论文是怎么建模的？",
]


def strip_time(md: str) -> str:
    return re.sub(r"^- 生成时间：.*$", "- 生成时间：<t>", md, flags=re.M)


def plan_digest(plan: dict) -> dict:
    return {
        "parsed": {k: plan["parsed"][k] for k in
                   ("title", "primary_category", "secondary_category", "traits", "keywords",
                    "subquestions", "auto_decomposed", "category_scores")},
        "groups": [g["group_id"] for g in plan["matched"]["problem_groups"]],
        "top_papers": [p["id"] for p in plan["matched"]["top_papers"]],
        "gap": plan["matched"]["gap_warning"],
        "subplans": [{
            "base": sp["baseline_route"], "adv": sp["advanced_route"],
            "precedents": [p["paper"] for p in sp["precedents"]],
            "evidence": [e["paper"] for e in sp["evidence"]],
        } for sp in plan["subproblem_plans"]],
        "sens": [s["paper"] for s in plan["guards"]["sensitivity_examples"]],
        "markdown": strip_time(plan["markdown"]),
    }


def main() -> None:
    for k in ("KB_LLM_BASE_URL", "KB_LLM_API_KEY", "KB_LLM_MODEL"):
        os.environ.pop(k, None)

    questions = [i["question"] for i in qa.parse_eval()] + \
                [i["question"] for i in qa.parse_eval(qa.EVAL_SYSTEM)] + \
                ["评价与决策类题目一般用什么方法组合？", "哪几篇论文用马尔可夫链处理天气？",
                 "同一道题的不同获奖论文差在哪？"]
    routes = {q: qa.route_question(q) for q in questions}

    blueprints = {}
    for p in bp.PRESETS:
        blueprints[p["id"]] = {"text": p["text"], "traits": p["traits"], "category": "",
                               "digest": plan_digest(bp.generate_blueprint(p["text"], traits_hint=p["traits"]))}
    for i, t in enumerate(FREE_TEXTS):
        cat = "机理建模" if "热传导" in t else ""
        blueprints[f"free-{i}"] = {"text": t, "traits": None, "category": cat,
                                   "digest": plan_digest(bp.generate_blueprint(t, category_hint=cat))}

    cs = qa.chunks()
    searches = {q: [cs[i]["paper"] + "|" + cs[i]["title"] for i in
                    distinct_papers(top(qa.bm25().scores(q), 200), cs, 8)] for q in SEARCH_QUERIES}

    locates = {}
    for q in LOCATE_QS:
        r = qa.answer(q, fallback_offline=True)
        locates[q] = {"answer": r["answer"], "citations": r["citations"],
                      "materials": r["materials"], "note": r["note"]}

    out = {"routes": routes, "blueprints": blueprints, "searches": searches, "locates": locates}
    path = ROOT / "tests" / "parity_expected.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {path}  routes={len(routes)} blueprints={len(blueprints)} searches={len(searches)} locates={len(locates)}")


if __name__ == "__main__":
    main()
