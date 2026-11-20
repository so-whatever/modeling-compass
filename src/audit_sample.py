"""从 run jsonl 抽题，生成人工盲审表（不调用模型）。

用法：
  python src/audit_sample.py data/answers/run-03.jsonl --n 8 --out data/answers/audit-run-03.md

用途：LLM 裁判仍可能和生成模型同源或漂移；这张表用于人工独立复核，
把“要点是否真覆盖、数字是否原文可查、引用是否存在”逐题打勾。
"""
import argparse
import json
import random
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.jsonl).read_text(encoding="utf-8").splitlines() if l.strip()]
    random.seed(args.seed)
    sample = random.sample(rows, min(args.n, len(rows)))
    sample.sort(key=lambda r: r.get("qid", ""))

    lines = ["# 人工盲审表", "",
             f"- 来源：`{args.jsonl}`",
             f"- 抽样：{len(sample)}/{len(rows)}（seed={args.seed}）",
             "- 规则：先只看答案与证据，自己判断；再看裁判结论，不一致时在备注里写明。", ""]
    for r in sample:
        g = r.get("grade") or {}
        lines += [f"## {r.get('qid', '?')} {r.get('question', '')}", "",
                  f"- 生成模型：`{(r.get('llm') or {}).get('model', '?')}` ｜ 路由：{r.get('route', {}).get('label', '?')}",
                  "", "**答案**", "", r.get("answer", ""), ""]
        ev = r.get("evidence") or []
        lines += ["**证据（落盘片段）**", ""]
        for e in ev[:8]:
            lines.append(f"- {e.get('ref', '')}：{e.get('text', '')[:300]}")
        lines += ["", "**裁判结论（复核前可遮住）**", "",
                  f"- 要点 {g.get('points_hit', '?')}/{g.get('points_total', '?')}；"
                  f"数字未回证 {len(g.get('numbers_missing') or [])} 个；"
                  f"引用问题 {len((g.get('cite_code') or {}).get('unknown', [])) + len((g.get('cite_code') or {}).get('unverified', []))} 条；"
                  f"裁判独立：{'是' if g.get('judge_independent') else '否'}",
                  f"- 裁判：{g.get('verdict', '')}", ""]
        lines += ["**人工判定**", "",
                  "- [ ] 结论确实由左侧证据支持（不是模型常识）",
                  "- [ ] 数字/结论能在原文逐字找到",
                  "- [ ] 引用指向真实存在的论文/章节",
                  "- [ ] 无材料外断言",
                  "", "备注：", ""]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print(f"-> {args.out}")


if __name__ == "__main__":
    main()
