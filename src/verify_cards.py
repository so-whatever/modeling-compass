"""核验 cards.json 与原文证据的一致性。

检查项：
1. year/letter 与文件名一致
2. 摘要原文能在 md 中近似逐字找到
3. 每个子问题模型、算法术语能在全文找到（支持别名）
4. 子问题数量与"问题一/二/三"出现情况一致
5. category/families/techniques 是否都在受控词表内
输出 data/meta/review_report.csv 与各字段通过率。
"""
from __future__ import annotations

import csv
import json
import re
from difflib import SequenceMatcher
from pathlib import Path

import taxonomy

ROOT = Path(__file__).resolve().parents[1]
PARSED = ROOT / "data" / "parsed"
CARDS_DIR = ROOT / "data" / "meta" / "cards"
CARDS = ROOT / "data" / "meta" / "cards.json"

ALIASES = {
    "k-means": ["k均值", "kmeans", "k-means"],
    "k均值": ["k均值", "k-means", "kmeans"],
    "topsis": ["topsis", "优劣解距离"],
    "熵权法": ["熵权", "熵值法"],
    "熵权": ["熵权", "熵值法"],
    "层次分析法": ["层次分析", "ahp"],
    "ahp": ["ahp", "层次分析"],
    "动态规划": ["动态规划", "dp"],
    "蒙特卡洛": ["蒙特卡洛", "蒙特卡罗"],
    "蒙特卡罗": ["蒙特卡洛", "蒙特卡罗"],
    "逻辑回归": ["逻辑回归", "logistic"],
    "支持向量机": ["支持向量机", "svm"],
    "指数平滑": ["指数平滑"],
    "三次指数平滑": ["三次指数平滑", "指数平滑"],
    "灰色预测": ["灰色预测", "gm(1,1)", "gm（1，1）"],
    "0-1规划": ["0-1规划", "01规划", "0—1", "0-1", "0/1"],
    "整数规划": ["整数规划"],
    "线性规划": ["线性规划"],
    "随机森林": ["随机森林"],
    "决策树": ["决策树"],
    "神经网络": ["神经网络"],
    "lstm": ["lstm", "长短期记忆"],
    "arima": ["arima"],
    "微分方程": ["微分方程"],
    "有限差分": ["有限差分", "差分"],
    "元胞自动机": ["元胞自动机"],
    "模拟退火": ["模拟退火"],
    "遗传算法": ["遗传算法", "ga"],
    "粒子群": ["粒子群", "pso"],
    "贪心": ["贪心"],
    "启发式": ["启发式"],
    "聚类": ["聚类"],
    "多元回归": ["回归"],
    "回归": ["回归"],
    "仿真": ["仿真"],
    "排队论": ["排队论"],
    "图论": ["图论", "最短路", "最短路径"],
    "光线追迹": ["光线追迹", "光线追踪"],
    "力学": ["力学", "受力"],
}


def norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s).lower()


def find_md(card_id: str) -> Path | None:
    year, letter, _ = card_id.split("-")
    base = PARSED / year / card_id
    return next((base / d / f"{card_id}.md" for d in ("auto", "txt")
                 if (base / d / f"{card_id}.md").exists()), None)


def ngrams(s: str, n: int = 3) -> set[str]:
    return {s[i:i + n] for i in range(len(s) - n + 1)}


def term_status(term: str, whole_n: str, whole_grams: set[str]) -> str:
    """ok=原文命中；weak=关键片段命中（规范化的转述）；missing=无证据。"""
    for cand in ALIASES.get(term.lower(), [term]):
        if norm(cand) in whole_n:
            return "ok"
    segs = [norm(s) for s in re.split(r"[/（）()、，,+\s\-]+", term)]
    segs = [s for s in segs if len(s) >= 2]
    if segs and all(s in whole_n for s in segs):
        return "weak"
    g = ngrams(norm(term))
    if g and len(g & whole_grams) / len(g) >= 0.6:
        return "weak"
    return "missing"


def abstract_found(abstract: str, whole: str) -> bool:
    a = norm(abstract)
    w = norm(whole)
    if not a:
        return False
    if a[:300] in w:
        return True
    # OCR 可能改字：取摘要前 200 字，滑动窗口比对
    probe = a[:200]
    best = 0.0
    step = 50
    for i in range(0, max(len(w) - len(probe), 1), step):
        seg = w[i:i + len(probe)]
        r = SequenceMatcher(None, probe, seg).ratio()
        best = max(best, r)
        if best >= 0.9:
            break
    if best < 0.9:
        r = SequenceMatcher(None, probe, w[:max(len(probe) * 4, 2000)]).ratio()
        best = max(best, r)
    return best >= 0.85


def load_cards() -> list[dict]:
    if CARDS_DIR.exists() and any(CARDS_DIR.glob("*.json")):
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CARDS_DIR.glob("*.json"))]
    return json.loads(CARDS.read_text(encoding="utf-8"))


def main() -> None:
    cards = load_cards()
    errors = taxonomy.validate_cards(cards)
    if errors:
        print("taxonomy FAIL:")
        for e in errors:
            print("  " + e)
        raise SystemExit(1)
    rows = []
    stats = {"abstract": 0, "models": 0, "algorithms": 0, "subq": 0, "total": 0}

    for c in cards:
        md = find_md(c["id"])
        if not md:
            rows.append([c["id"], "MISSING_MD", "", "", "", ""])
            continue
        whole = md.read_text(encoding="utf-8", errors="ignore")
        whole_n = norm(whole)
        whole_grams = ngrams(whole_n)
        stats["total"] += 1

        abs_ok = abstract_found(c.get("abstract", ""), whole)
        stats["abstract"] += abs_ok

        all_models = [m for sp in c.get("subproblems", []) for m in sp.get("models", [])]
        model_status = {m: term_status(m, whole_n, whole_grams) for m in all_models}
        missing_models = [m for m, s in model_status.items() if s == "missing"]
        weak_models = [m for m, s in model_status.items() if s == "weak"]
        stats["models"] += not missing_models

        alg_status = {a: term_status(a, whole_n, whole_grams) for a in c.get("algorithms", [])}
        missing_algs = [a for a, s in alg_status.items() if s == "missing"]
        weak_algs = [a for a, s in alg_status.items() if s == "weak"]
        stats["algorithms"] += not missing_algs

        n_marks = sum(len(re.findall(kw, whole)) for kw in [r"问题\s*[一二三四五12345]", r"任务\s*[一二三四五12345]", r"情景\s*[一二三四五12345]", r"情况\s*[（(]?[一二三四五12345]"])
        declared = len(c.get("subproblems", []))
        subq_ok = declared <= max(min(n_marks, 6), 1)
        stats["subq"] += subq_ok

        rows.append([
            c["id"],
            "abs:" + ("ok" if abs_ok else "FAIL"),
            "models:" + ("ok" if not missing_models else "MISSING " + ",".join(missing_models))
            + (f" | weak {','.join(weak_models)}" if weak_models else ""),
            "algs:" + ("ok" if not missing_algs else "MISSING " + ",".join(missing_algs))
            + (f" | weak {','.join(weak_algs)}" if weak_algs else ""),
            f"subq:{declared}/{n_marks}",
            c.get("award_note", ""),
        ])

    out = ROOT / "data" / "meta" / "review_report.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "abstract", "models", "algorithms", "subquestions", "award_note"])
        w.writerows(rows)

    t = stats["total"] or 1
    print(f"cards={stats['total']}")
    for k in ("abstract", "models", "algorithms", "subq"):
        print(f"  {k:12s} pass {stats[k]}/{t} = {stats[k]/t:.0%}")
    print(f"report -> {out}")


if __name__ == "__main__":
    main()
