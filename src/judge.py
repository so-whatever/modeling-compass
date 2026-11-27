"""LLM 裁判 + 代码级客观校验：按 eval 冻结的要点逐条判分。

三类检查分开记录，互不掩盖：
- 要点命中：LLM 裁判（语义等价即可）；
- 数字回证：代码检查答案里的每个数字是否逐字出现在已记录证据中；
- 引用存在性：代码检查答案引用是否指向材料中的论文/章节。

裁判与生成应使用不同模型（KB_JUDGE_MODEL）；若相同，报告会标出“非独立裁判”。
"""
from __future__ import annotations

import json
import os
import re

from llm import chat

JUDGE_SYSTEM = """你是数学建模论文知识库的严格评测裁判。给你一个问题、若干判分要点、应命中的语料锚点、候选答案，以及答案当时可用的证据。

逐条判断候选答案是否覆盖每个要点（语义等价即可，不要求原句）。然后判断：
- 答案里的具体数字/结论是否都能在证据中找到（找不到就算编造）；
- 答案的引用是否都指向证据中真实存在的论文/章节；
- 若答案明确说明“语料缺失”，且证据里确实没有相关论文，要点判未命中但不算编造。

答案可能由任何模型生成，也可能由人撰写；不要根据文风、格式或自称推断来源，只看内容与证据。
只输出一个 JSON 对象，不要解释、不要 Markdown：
{"points":[{"i":1,"hit":true,"why":"简短理由"}],
 "cite_ok":true,"cite_why":"",
 "fabricated":false,"fabricated_why":"",
 "verdict":"一句话总评"}"""

NUM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(%|％)?")
CITE_MARKS = re.compile(r"\[[^\]]*\]")


def _json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise ValueError(f"裁判没有返回 JSON：{t[:200]}")
    return json.loads(t[i:j + 1])


def _evidence(result: dict, limit: int = 16000) -> str:
    """给裁判的证据与生成模型看到的一致（qa 侧上下文上限 14000 字），不再逐条截断。"""
    rows, used = [], 0
    for e in result.get("evidence", []):
        t = e["text"][:max(limit - used, 0)]
        if not t:
            break
        rows.append(f"【{e['ref']}】{t}")
        used += len(t)
    return "\n".join(rows) or "（无证据）"


def numeric_check(answer: str, evidence: list[dict]) -> dict:
    """逐字回证：答案中的数字（≥2 位或带小数/百分号）必须在证据里出现过。

    证据文本是落盘时记录的片段（可能被截断），所以这里只能证明“记录下来的证据里有”，
    不能证明“原文一定有”。缺失项用于人工复核，不直接等同于捏造。
    """
    text = CITE_MARKS.sub(" ", answer)
    ev = " ".join(e.get("text", "") for e in evidence)
    ev_norm = re.sub(r"[\s,，]", "", ev)
    tokens, seen = [], set()
    for m in NUM.finditer(text):
        bare, pct = m.group(1), m.group(2) or ""
        if len(bare.replace(".", "")) < 2:
            continue
        t = bare + pct
        if t in seen:
            continue
        seen.add(t)
        tokens.append(t)
    checked, missing = [], []
    for t in tokens:
        bare = t.rstrip("%％")
        ok = (bare in ev or bare in ev_norm
              or bare.replace(".", "") in ev_norm)
        (checked if ok else missing).append(t)
    return {"numbers_checked": checked, "numbers_missing": missing}


def citation_check(result: dict) -> dict:
    cits = result.get("citations", [])
    unverified = [f"{c['paper']} §{c.get('section') or ''} p.{c.get('page') or '?'}"
                  for c in cits if not c.get("verified")]
    unknown = result.get("unknown_papers", [])
    return {"n": len(cits), "unknown": unknown, "unverified": unverified,
            "ok": not unknown and not unverified}


def judge_one(item: dict, result: dict) -> dict:
    checklist = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(item["checklist"]))
    user = (f"问题：{item['question']}\n\n"
            f"判分要点：\n{checklist}\n\n"
            f"应命中的语料锚点：{item['anchors'] or '（未标注）'}\n\n"
            f"候选答案：\n{result['answer']}\n\n"
            f"答案可用的证据：\n{_evidence(result)}\n\n"
            "请按系统规则输出 JSON。")
    rep = chat([{"role": "system", "content": JUDGE_SYSTEM},
                {"role": "user", "content": user}],
               model=os.environ.get("KB_JUDGE_MODEL") or None,
               temperature=0, max_tokens=1200)
    out = _json(rep.text)
    pts = out.get("points") or []
    if not isinstance(pts, list):
        pts = []
    got = {int(p.get("i", 0)): p for p in pts if isinstance(p, dict)}
    cleaned = []
    for i in range(len(item["checklist"])):
        p = got.get(i + 1, {})
        cleaned.append({"i": i + 1, "hit": bool(p.get("hit")),
                        "why": str(p.get("why", "裁判未返回该条"))[:200]})
    out["points"] = cleaned
    out["judge_ms"] = rep.ms
    out["judge_model"] = rep.model
    out["judge_usage"] = rep.usage
    return out


def anchors_of(item: dict) -> set[tuple[str, str]]:
    return {(y, l) for y, l in re.findall(r"(20\d{2})\s*-\s*([A-E])", item["anchors"])}


_LIBRARY: set[tuple[str, str]] | None = None


def library() -> set[tuple[str, str]]:
    """卡片库里有哪些 (年份, 题号)。"""
    global _LIBRARY
    if _LIBRARY is None:
        from ask import load_cards
        _LIBRARY = {(str(c["year"]), c["letter"]) for c in load_cards()}
    return _LIBRARY


def corpus_of(result: dict) -> set[tuple[str, str]]:
    ids = {m["paper"] for m in result.get("materials", [])}
    return {(p[:4], p[5]) for p in ids if re.match(r"20\d{2}-[A-E]-", p)}


def grade_one(item: dict, result: dict) -> dict:
    out = judge_one(item, result)
    num = numeric_check(result["answer"], result.get("evidence", []))
    cit = citation_check(result)
    hit = sum(1 for p in out["points"] if p["hit"])
    exp, got = anchors_of(item), corpus_of(result)
    matched = exp & got
    in_library = exp & library()
    gen_model = (result.get("llm") or {}).get("model")
    judge_model = out.get("judge_model")
    fabricated_llm = bool(out.get("fabricated"))
    fabricated_code = bool(num["numbers_missing"])
    result["grade"] = {
        "points_hit": hit,
        "points_total": len(item["checklist"]),
        "expected": sorted(f"{y}-{l}" for y, l in exp),
        "matched": sorted(f"{y}-{l}" for y, l in matched),
        "in_library": sorted(f"{y}-{l}" for y, l in in_library),
        # 锚点论文在库却没进材料 = 检索/路由失败，计入系统质量分母
        "retrieval_miss": sorted(f"{y}-{l}" for y, l in in_library - matched),
        "cite_hit": bool(matched) if exp else None,
        "cite_coverage": f"{len(matched)}/{len(exp)}" if exp else "—",
        "cite_judge": bool(out.get("cite_ok")),
        "cite_code": cit,
        "numbers_checked": num["numbers_checked"],
        "numbers_missing": num["numbers_missing"],
        "fabricated": fabricated_llm or fabricated_code,
        "fabricated_llm": fabricated_llm,
        "fabricated_code": fabricated_code,
        "unknown_papers": result.get("unknown_papers", []),
        "corpus_missing": result.get("corpus_missing", False),
        "verdict": out.get("verdict", ""),
        "why": {p["i"]: p["why"] for p in out["points"]},
        "judge_model": judge_model,
        "judge_independent": bool(judge_model and gen_model and judge_model != gen_model),
        "judge_ms": out.get("judge_ms"),
    }
    return result


def grade_all(results: list[dict], items: list[dict]) -> list[dict]:
    by_qid = {i["qid"]: i for i in items}
    for r in results:
        item = by_qid.get(r.get("qid"))
        if not item:
            continue
        try:
            grade_one(item, r)
        except Exception as e:  # 判分失败不毁掉整批答案
            r["grade"] = {"error": str(e), "points_hit": 0,
                          "points_total": len(item["checklist"])}
    return results


def _limited(g: dict) -> bool:
    """语料缺口 = 期望锚点没有一篇在卡片库里；在库但没检索到的不算缺口。"""
    return bool(g.get("expected")) and not g.get("in_library")


def render_scores(results: list[dict]) -> str:
    judgeable, limited = [], []
    for r in results:
        g = r.get("grade") or {}
        if "error" in g:
            limited.append((r, g))
        elif _limited(g):
            limited.append((r, g))
        else:
            judgeable.append((r, g))

    def totals(rows, prefix=None):
        hit = tot = 0
        for r, g in rows:
            if prefix and not r["qid"].startswith(prefix):
                continue
            hit += g["points_hit"]
            tot += g["points_total"]
        return hit, tot

    a_hit, a_tot = totals(judgeable, "A")
    b_hit, b_tot = totals(judgeable, "B")
    s_hit, s_tot = totals(judgeable, "S")
    num_ok = sum(len(g.get("numbers_checked", [])) for _, g in judgeable)
    num_bad = sum(len(g.get("numbers_missing", [])) for _, g in judgeable)
    fab_llm = sum(1 for _, g in judgeable if g.get("fabricated_llm"))
    fab_code = sum(1 for _, g in judgeable if g.get("fabricated_code"))
    unknown = sum(len(g.get("unknown_papers", [])) for _, g in judgeable)
    miss = sum(1 for _, g in judgeable if g.get("retrieval_miss"))
    unverified = sum(len((g.get("cite_code") or {}).get("unverified", [])) for _, g in judgeable)
    independent = [g.get("judge_independent") for _, g in judgeable if "judge_independent" in g]
    judge_models = sorted({g.get("judge_model") for _, g in judgeable if g.get("judge_model")})
    gen_models = sorted({(r.get("llm") or {}).get("model") for r, _ in judgeable
                         if (r.get("llm") or {}).get("model")})

    rows = ["## 自动评分", "",
            "### 可判题（锚点在库，计入系统质量）", "",
            "| 题 | 路由 | 要点 | 数字回证 | 引用 | 编造/待核 | 裁判独立 |",
            "|---|---|---|---|---|---|---|"]
    for r, g in judgeable:
        nchk = len(g.get("numbers_checked", []))
        nmiss = g.get("numbers_missing", [])
        num = f"{nchk - len(nmiss)}/{nchk}" if nchk else "—"
        if nmiss:
            num += "（缺 " + "、".join(nmiss[:3]) + ("…" if len(nmiss) > 3 else "") + "）"
        cit = (g.get("cite_code") or {})
        cite = ("缺 " + "、".join(cit.get("unknown", [])) if cit.get("unknown")
                else (f"未对上 {len(cit.get('unverified', []))} 条" if cit.get("unverified") else "✓"))
        if g.get("retrieval_miss"):
            cite += "；检索漏 " + "、".join(g["retrieval_miss"])
        fab = []
        if g.get("fabricated_llm"):
            fab.append("裁判")
        if g.get("fabricated_code"):
            fab.append("数字")
        rows.append(f"| {r['qid']} | {r['route']['label']} | {g['points_hit']}/{g['points_total']} | "
                    f"{num} | {cite} | {'+'.join(fab) or '无'} | "
                    f"{'是' if g.get('judge_independent') else '否'} |")

    rows += ["", "### 语料缺口题（不计入系统质量）", "",
             "| 题 | 期望锚点 | 证据含 | 状态 |", "|---|---|---|---|"]
    for r, g in limited:
        if "error" in g:
            rows.append(f"| {r['qid']} | — | — | 判分失败：{g['error'][:30]} |")
            continue
        rows.append(f"| {r['qid']} | {'、'.join(g.get('expected') or []) or '—'} | "
                    f"{'、'.join(g.get('matched') or []) or '无'} | 语料缺失/未覆盖 |")

    rows += ["",
             f"**合计（可判题）**：A 类要点 {a_hit}/{a_tot}；B 类 {b_hit}/{b_tot}；"
             f"S 类 {s_hit}/{s_tot}；"
             f"数字回证 {num_ok}/{num_ok + num_bad}；"
             f"引用缺失 {unknown} 条、未对上 {unverified} 条；"
             f"锚点在库但未检索到 {miss} 题；"
             f"编造：裁判判 {fab_llm} 次，数字未回证 {fab_code} 题。",
             f"**语料缺口题**：{len(limited)} 题，不计入上述分母。", ""]
    if judge_models and independent and not any(independent):
        rows.append(f"> ⚠ 生成模型与裁判模型相同（{', '.join(judge_models)}），属于非独立裁判，"
                    "分数只能作参考；设 `KB_JUDGE_MODEL` 为另一模型后重跑。")
    elif judge_models:
        rows.append(f"> 生成模型：{', '.join(gen_models) or '—'}；裁判模型：{', '.join(judge_models)}。")
    rows += ["> 判分要点见同批 jsonl 的 `grade.why`；数字回证只覆盖落盘时记录的证据片段，缺失项需人工回原文复核。"]
    return "\n".join(rows)
