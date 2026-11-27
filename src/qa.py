"""系统问答：路由（定位/聚合/同题对比/细节检索）→ 证据 → LLM → 带出处的答案。

用法：
  python src/qa.py --q "2020 年 B 题获奖论文怎么建模"
  python src/qa.py --q "哪几篇用生灭过程算排队等待时间" --json
  python src/qa.py --batch                       # 跑 eval/eval-20.md 全部 20 题
  python src/qa.py --batch --grade               # 跑题 + LLM 裁判评分
  python src/qa.py --suite system --batch --grade  # 系统质量集（12 题，全部锚点在库）
  python src/qa.py --batch --only A04,B05 --limit 2

环境变量见 src/llm.py（KB_LLM_BASE_URL / KB_LLM_API_KEY / KB_LLM_MODEL）。
产物：data/answers/run-03.md（可读）、data/answers/run-03.jsonl（逐题全量记录）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from ask import clean, extract_sections, load_card, load_cards, page_map, PARSED
from llm import LLMConfigError, chat, config
from search import BM25, Dense, EMB, MODELS, distinct_papers, rrf, top

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "data" / "answers"
CHUNKS = ROOT / "data" / "meta" / "chunks.jsonl"
EVAL = ROOT / "eval" / "eval-20.md"
EVAL_SYSTEM = ROOT / "eval" / "eval-system.md"

PROMPT_VERSION = "qa-v1"
MAX_CONTEXT_CHARS = 14000
CARD_SHARE = 0.4            # 定位：卡片最多占上下文的比例
SECTION_MAX_CHARS = 4000    # 定位：单节正文上限
AGG_CHUNK_RESERVE = 4000    # 聚合：为检索原文块预留的字数

_cache: dict[str, object] = {}


def chunks() -> list[dict]:
    if "chunks" not in _cache:
        _cache["chunks"] = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines()]
    return _cache["chunks"]


def bm25() -> BM25:
    if "bm25" not in _cache:
        _cache["bm25"] = BM25([c["text"] for c in chunks()])
    return _cache["bm25"]


def dense() -> Dense:
    if "dense" not in _cache:
        _cache["dense"] = Dense(MODELS / "BAAI--bge-m3" / "snapshots" / "master")
    return _cache["dense"]


def emb():
    if "emb" not in _cache:
        import numpy as np
        _cache["emb"] = np.load(EMB)
    return _cache["emb"]


def retrieve(q: str, k: int = 6, per_paper: bool = False) -> list[dict]:
    cs = chunks()
    pool = 200 if per_paper else 50
    bm_rank = top(bm25().scores(q), pool)
    d_rank = top((emb() @ dense().encode([q])[0]).tolist(), pool)
    fused = rrf([bm_rank, d_rank])
    idxs = distinct_papers(fused, cs, k) if per_paper else fused[:k]
    return [cs[i] for i in idxs]


# ---------- routing ----------

from taxonomy import CATEGORY_KEYWORDS as CATEGORIES
BROAD = ["这类", "这种题", "这一类", "一般", "常用", "通常", "哪些模型", "什么模型", "什么方法",
         "方法组合", "怎么建", "如何建", "常用哪些", "都有哪些", "怎么处理", "如何处理"]
COMPARE = ["同一道题", "同题", "同一题", "不同获奖论文", "多篇", "对比", "差在哪", "多解"]


def detect_category(q: str) -> str | None:
    ql = q.lower()
    best, score = None, 0
    for cat, kws in CATEGORIES.items():
        s = sum(1 for k in kws if k in ql)
        if s > score:
            best, score = cat, s
    return best


def route_question(q: str) -> dict:
    m = re.search(r"(20\d{2})-([A-E])-(\d{3,4})", q)
    if m:
        year, letter, no = m.groups()
        return {"kind": "locate", "year": year, "letter": letter, "paper_no": no,
                "label": f"定位 {year}-{letter}-{no}", "why": "问题里给了论文编号"}
    m = re.search(r"(20\d{2})\s*年\s*([A-E])\s*题", q)
    if m:
        year, letter = m.group(1), m.group(2)
        # 「2020 年 B 题 5186 号论文」只定位那一篇，不展开整题
        no = re.search(r"([A-E])\s*题[^\d，。？?]{0,4}?(\d{1,4})\s*号", q[m.start():])
        if no:
            return {"kind": "locate", "year": year, "letter": letter, "paper_no": no.group(2),
                    "label": f"定位 {year}-{letter}-{no.group(2)}", "why": "问题指向某年某题的某篇论文"}
        return {"kind": "locate", "year": year, "letter": letter,
                "label": f"定位 {year}-{letter}", "why": "问题指向某年某题"}
    cat = detect_category(q)
    if cat and any(k in q for k in BROAD):
        return {"kind": "aggregate", "category": cat,
                "label": f"聚合 {cat}", "why": f"问了「这类题」的通用做法，命中题型关键词"}
    if any(k in q for k in COMPARE):
        return {"kind": "compare", "label": "同题对比", "why": "问的是同一题多篇论文的差异"}
    per_paper = any(k in q for k in ("哪几篇", "哪些论文", "哪篇", "几篇论文", "哪些文献", "哪些获奖", "哪些题"))
    return {"kind": "detail", "label": "细节检索", "per_paper": per_paper,
            "why": "问「哪几篇」→ 按论文去重" if per_paper else "默认走跨论文细节检索"}


def forced_route(q: str, kind: str) -> dict:
    r = route_question(q)
    if r["kind"] == kind:
        return r
    if kind == "detail":
        return {"kind": "detail", "label": "细节检索", "why": "命令行指定"}
    if kind == "compare":
        return {"kind": "compare", "label": "同题对比", "why": "命令行指定"}
    if kind == "aggregate":
        cat = r.get("category") or detect_category(q)
        if not cat:
            raise ValueError("--route aggregate 无法判断题型，请改用可识别题型的问题")
        return {"kind": "aggregate", "category": cat, "label": f"聚合 {cat}", "why": "命令行指定"}
    if kind == "locate":
        raise ValueError("--route locate 需要问题里带「某年某题」或论文编号")
    return r


# ---------- evidence ----------

def _cite(paper: str, section: str, page) -> str:
    sec = f" §{section}" if section else ""
    pg = f" p.{page}" if page else ""
    return f"[{paper}{sec}{pg}]"


def _used(mats: list[dict]) -> int:
    return sum(len(m["text"]) for m in mats)


def _add(mats: list[dict], text: str, paper: str, section: str, page, kind: str,
         limit: int | None = None) -> int:
    room = MAX_CONTEXT_CHARS - _used(mats)
    if limit is not None:
        room = min(room, limit)
    if room <= 200:
        return 0
    text = text.strip()[:room]
    if not text:
        return 0
    n = len(mats) + 1
    mats.append({"n": n, "paper": paper, "section": section, "page": page,
                 "kind": kind, "text": text})
    return n


def _card_brief(c: dict, abstract_chars: int = 500) -> str:
    lines = [f"题名：{c.get('paper_title') or c.get('problem_title', '')}",
             f"赛题：{c.get('problem_title', '')} ｜ 题型：{c.get('category', '')} ｜ 获奖等级：{c.get('award') or '未标注'}",
             f"模型族：{'、'.join(c.get('families', [])) or '无'}"]
    if c.get("techniques"):
        lines.append(f"交叉方法：{'、'.join(c['techniques'])}")
    for sp in c.get("subproblems", []):
        lines.append(f"问题 {sp.get('no')}：{sp.get('question', '')} ｜ 模型="
                     f"{'、'.join(sp.get('models', [])) or '无'} ｜ 算法="
                     f"{'、'.join(sp.get('algorithms', [])) or '无'}")
    if c.get("algorithms"):
        lines.append(f"全文算法：{'、'.join(c['algorithms'])}")
    ab = (c.get("abstract") or "").strip()
    if ab and abstract_chars > 0:
        lines.append("摘要：" + ab[:abstract_chars].replace("\n", " "))
    return "\n".join(lines)


def _paper_sections(md_path: Path, card_id: str, max_sections: int = 3) -> list[dict]:
    raw = clean(md_path.read_text(encoding="utf-8", errors="ignore"))
    pmap = page_map(card_id)
    out = []
    for h, body in extract_sections(raw, max_sections=max_sections):
        pg = pmap(h)
        out.append({"heading": h,
                    "page": int(pg[2:]) if pg.startswith("p.") else None,
                    "body": body})
    return out


def _md_path(card_id: str) -> Path | None:
    year = card_id.split("-")[0]
    base = PARSED / year / card_id
    for d in ("auto", "txt"):
        p = base / d / f"{card_id}.md"
        if p.exists():
            return p
    return None


def build_context(question: str, route: dict, cards: list[dict]) -> dict:
    mats: list[dict] = []
    k = route["kind"]

    if k == "locate":
        group = [c for c in cards if str(c["year"]) == route["year"] and c["letter"] == route["letter"]]
        if not group:
            return {"materials": [], "note": f"语料里没有 {route['year']}-{route['letter']} 的论文"}
        if route.get("paper_no"):
            # 编号按数值比较，兼容「44 号」与「044」
            one = [c for c in group if int(c["id"].rsplit("-", 1)[1]) == int(route["paper_no"])]
            if not one:
                return {"materials": [], "note":
                        f"语料里没有 {route['year']}-{route['letter']}-{route['paper_no']}；"
                        f"同题在库论文：" + "、".join(c["id"] for c in group)}
            group = one
        n = len(group)
        # 卡片最多占 40% 预算，其余按篇均分给正文，保证每篇都有原文可引
        card_cap = int(MAX_CONTEXT_CHARS * CARD_SHARE) // n
        abstract = 1600 if n == 1 else (500 if n <= 2 else 300)
        for c in group:
            _add(mats, _card_brief(c, abstract_chars=abstract), c["id"],
                 "卡片字段", None, "card", limit=card_cap)
        per = 3 if n <= 2 else 1
        papers = [(c, _md_path(c["id"])) for c in group]
        papers = [(c, md) for c, md in papers if md]
        share = (MAX_CONTEXT_CHARS - _used(mats)) // max(len(papers), 1)
        for c, md in papers:
            left = share
            for sec in _paper_sections(md, c["id"], max_sections=per):
                if left <= 200:
                    break
                body = sec["body"][:min(SECTION_MAX_CHARS, left)]
                if _add(mats, body, c["id"], sec["heading"], sec["page"], "section"):
                    left -= len(mats[-1]["text"])
        return {"materials": mats, "note": f"同一题共 {n} 篇：" + "、".join(c["id"] for c in group)}

    if k == "aggregate":
        sub = [c for c in cards if route["category"] in c.get("category", "")]
        if not sub:
            return {"materials": [], "note": f"语料里没有「{route['category']}」的卡片"}
        fam, mod, alg = Counter(), Counter(), Counter()
        for c in sub:
            fam.update(set(c.get("families", [])))
            for sp in c.get("subproblems", []):
                mod.update(set(sp.get("models", [])))
                alg.update(set(sp.get("algorithms", [])))
        lines = [f"题型「{route['category']}」共 {len(sub)} 篇：" +
                 "、".join(f"{c['id']}《{c.get('paper_title') or c.get('problem_title','')}》" for c in sub),
                 "模型族计数：" + "；".join(f"{k}×{v}" for k, v in fam.most_common()),
                 "模型名计数：" + "；".join(f"{k}×{v}" for k, v in mod.most_common(18)),
                 "算法计数：" + "；".join(f"{k}×{v}" for k, v in alg.most_common(18))]
        _add(mats, "\n".join(lines), "语料统计", "卡片聚合", None, "stats")
        # 逐篇给精简卡片（不带摘要），让模型能引用"某篇怎么做"；为检索原文块预留预算
        card_room = MAX_CONTEXT_CHARS - _used(mats) - AGG_CHUNK_RESERVE
        card_cap = max(card_room // len(sub), 300)
        for c in sub:
            _add(mats, _card_brief(c, abstract_chars=0), c["id"], "卡片字段", None, "card",
                 limit=card_cap)
        for ch in retrieve(question, k=4):
            _add(mats, ch["text"], ch["paper"], ch["title"], ch["page"] or None, "chunk")
        return {"materials": mats, "note": f"{route['category']} 共 {len(sub)} 篇卡片"}

    if k == "compare":
        # 用检索前 60 块投票选出与问题最相关的“同题多解”组
        cs = chunks()
        ranks = rrf([top(bm25().scores(question), 60),
                     top((emb() @ dense().encode([question])[0]).tolist(), 60)])
        # 论文编号形如 2020-B-1297：按 (年份, 题号字母) 投票
        vote = Counter(tuple(cs[i]["paper"].split("-")[:2]) for i in ranks[:60])
        groups = Counter((str(c["year"]), c["letter"]) for c in cards)
        cands = [(cnt, yl) for yl, cnt in vote.items()
                 if cnt >= 2 and groups.get(yl, 0) >= 2]
        if not cands:
            return build_context(question, {"kind": "detail", "label": "细节检索"}, cards)
        year, letter = max(cands)[1]
        return build_context(question, {"kind": "locate", "year": year, "letter": letter,
                                        "label": f"同题对比 {year}-{letter}"}, cards)

    for ch in retrieve(question, k=6, per_paper=route.get("per_paper", False)):
        _add(mats, ch["text"], ch["paper"], ch["title"], ch["page"] or None, "chunk")
    return {"materials": mats,
            "note": "跨论文细节检索 top-6" + ("（按论文去重）" if route.get("per_paper") else "")}


def render_materials(mats: list[dict]) -> str:
    parts = []
    for m in mats:
        label = _cite(m["paper"], m["section"], m["page"])
        parts.append(f"【材料 {m['n']}】{label}\n{m['text']}")
    return "\n\n".join(parts)


# ---------- generation ----------

SYSTEM = """你是国赛（CUMCM）获奖论文知识库的问答助手。你只能依据用户提供的【材料】回答，禁止使用材料之外的知识，禁止编造。

必须遵守：
1. 每个具体结论后紧跟出处标记，格式为 [论文编号 §章节 p.页码]，例如 [2020-B-1385 §5.2 p.9]；材料里没有页码时省略 p。
2. 明确区分「语料统计得到的通用做法」与「某一篇论文的具体做法」，后者要点名论文编号。
3. 材料不足时直接写“语料缺失”，并说明缺哪一年/哪一题；不要用常识补齐。
4. 具体数字必须原样引自材料，不得改写、换算或估算；材料没有数字就不要给数字。
5. 用中文回答。先给结论，再给证据。除非问题要求逐篇对比，否则控制在 600 字内。
6. 不要输出“根据材料”“作为 AI”这类套话。"""


def build_messages(question: str, route: dict, ctx: dict) -> list[dict]:
    note = f"\n语料备注：{ctx['note']}" if ctx.get("note") else ""
    user = (f"问题：{question}\n"
            f"路由：{route['label']}（{route['why']}）{note}\n\n"
            f"材料：\n{render_materials(ctx['materials']) or '（无可用材料）'}\n\n"
            "请按系统规则回答。")
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": user}]


CITE = re.compile(r"\[(\d{4})-([A-E])-(\d{3,4})([^\]]*)\]")


def parse_citations(answer: str, mats: list[dict]) -> dict:
    known = {(m["paper"], m["section"] or "", m["page"]) for m in mats}
    known_papers = {m["paper"] for m in mats}
    cites, bad = [], []
    for m in CITE.finditer(answer):
        pid = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        tail = m.group(4) or ""
        sec = re.search(r"§\s*([^｜|]+?)(?=\s*p\.|\s*$)", tail)
        pg = re.search(r"p\.\s*(\d+)", tail)
        item = {"paper": pid,
                "section": sec.group(1).strip() if sec else "",
                "page": int(pg.group(1)) if pg else None}
        (cites if pid in known_papers else bad).append(item)
    dedup, seen = [], set()
    for c in cites:
        key = (c["paper"], c["section"], c["page"])
        if key in seen:
            continue
        seen.add(key)
        exact = key in known or any(
            c["paper"] == p and (not c["section"] or c["section"] == s) and
            (c["page"] is None or c["page"] == pg) for p, s, pg in known)
        c["verified"] = exact
        dedup.append(c)
    return {"citations": dedup, "unknown_papers": sorted({b["paper"] for b in bad})}


def synthesize_offline_answer(question: str, route: dict, ctx: dict, cards: list[dict]) -> str:
    """未配置大模型 API Key 时的零幻觉结构化证据速答（100% 来自卡片与检索原文块）。"""
    mats = ctx.get("materials", [])
    if not mats:
        note = ctx.get("note") or "当前 30 篇语料未覆盖该年份或题号"
        return f"**语料缺失**：{note}。\n\n当前知识库严格基于已核验的 30 篇国赛获奖论文回答，不使用外部常识编造结论。"

    cards_by_id = {c["id"]: c for c in cards}
    kind = route.get("kind", "detail")
    lines: list[str] = []

    if kind in ("locate", "compare"):
        pids = []
        for m in mats:
            if m["paper"] in cards_by_id and m["paper"] not in pids:
                pids.append(m["paper"])
        sec_by_paper: dict[str, tuple[str, object]] = {}
        for m in mats:
            if m["kind"] == "section" and m["paper"] not in sec_by_paper:
                sec_by_paper[m["paper"]] = (m["section"], m["page"])

        head = f"库内共命中 **{len(pids)} 篇** 同题/目标获奖论文，核心建模路线对照如下："
        lines.append(head)
        lines.append("")
        for pid in pids:
            c = cards_by_id[pid]
            sec_info = sec_by_paper.get(pid)
            cite = _cite(pid, sec_info[0], sec_info[1]) if sec_info else _cite(pid, "卡片字段", None)
            fams = "、".join(c.get("families", [])) or "未标注"
            lines.append(f"### {pid}《{c.get('paper_title') or c.get('problem_title', '')}》 {cite}")
            lines.append(f"- **模型族**：{fams} ｜ **全文核心算法**：{'、'.join(c.get('algorithms', [])) or '—'}")
            for sp in c.get("subproblems", []):
                lines.append(
                    f"- **问题 {sp.get('no')}**（{sp.get('question', '')}）："
                    f"模型={'、'.join(sp.get('models', [])) or '—'}；"
                    f"算法={'、'.join(sp.get('algorithms', [])) or '—'} {_cite(pid, '卡片字段', None)}"
                )
            note = ((c.get("review") or {}).get("notes") or "").strip()
            if note:
                lines.append(f"- **路线差异与亮点**：{note}")
            lines.append("")
        return "\n".join(lines).strip()

    if kind == "aggregate":
        stats_mat = next((m for m in mats if m["kind"] == "stats"), None)
        chunk_mats = [m for m in mats if m["kind"] == "chunk"]
        card_mats = [m for m in mats if m["kind"] == "card"]
        cat = route.get("category", "")
        lines.append(f"**语料统计结论**：在已核验语料的「{cat}」题型（共 {len(card_mats)} 篇）中，主流方法组合如下：")
        if stats_mat:
            for ln in stats_mat["text"].splitlines()[1:4]:
                lines.append(f"- {ln}")
        lines.append("")
        lines.append("**代表性获奖论文具体做法**：")
        for cm in card_mats[:5]:
            c = cards_by_id.get(cm["paper"])
            if not c:
                continue
            sp_summary = "；".join(
                f"问题{sp.get('no')}用{'/'.join(sp.get('models', [])[:2]) or '模型'}+{'/'.join(sp.get('algorithms', [])[:2]) or '算法'}"
                for sp in c.get("subproblems", [])[:3]
            )
            lines.append(f"- **{c['id']}**（{c.get('problem_title', '')}）：{sp_summary} {_cite(c['id'], '卡片字段', None)}")
        if chunk_mats:
            lines.append("")
            lines.append("**原文细节摘录**：")
            for ch in chunk_mats[:3]:
                snippet = re.sub(r"\s+", " ", ch["text"])[:150]
                lines.append(f"- {snippet}… {_cite(ch['paper'], ch['section'], ch['page'])}")
        return "\n".join(lines).strip()

    # detail 路由
    lines.append(f"跨论文检索共定位到 **{len(mats)} 条** 最相关原文证据片段：")
    lines.append("")
    for m in mats:
        c = cards_by_id.get(m["paper"], {})
        ptitle = c.get("problem_title", "")
        snippet = re.sub(r"\s+", " ", m["text"])[:180]
        prefix = f"**{m['paper']}**（{ptitle}）" if ptitle else f"**{m['paper']}**"
        lines.append(f"- {prefix}：{snippet}… {_cite(m['paper'], m['section'], m['page'])}")
    return "\n".join(lines).strip()


def answer(question: str, route: dict | None = None, *,
           llm_override: dict | None = None,
           fallback_offline: bool = False) -> dict:
    t0 = time.time()
    cards = load_cards()
    r = route or route_question(question)
    ctx = build_context(question, r, cards)
    messages = build_messages(question, r, ctx)

    offline_mode = False
    try:
        cfg = config(override=llm_override)
        rep = chat(messages, override=llm_override)
        ans_text = rep.text.strip()
        llm_meta = {"model": rep.model, "ms": rep.ms, "usage": rep.usage,
                    "temperature": cfg["temperature"], "max_tokens": cfg["max_tokens"]}
    except LLMConfigError:
        if not fallback_offline:
            raise
        offline_mode = True
        ans_text = synthesize_offline_answer(question, r, ctx, cards)
        llm_meta = {"model": "离线结构化速答（未配置 API Key）", "ms": 0, "usage": {},
                    "temperature": 0, "max_tokens": 0}

    result = {
        "question": question,
        "route": r,
        "answer": ans_text,
        "offline_mode": offline_mode,
        "materials": [{"paper": m["paper"], "section": m["section"],
                       "page": m["page"], "kind": m["kind"]} for m in ctx["materials"]],
        # 证据存全文：裁判与数字回证必须看到生成模型看到的同一份材料
        "evidence": [{"ref": _cite(m["paper"], m["section"], m["page"]),
                      "text": m["text"]} for m in ctx["materials"]],
        "note": ctx.get("note", ""),
        "llm": llm_meta,
        "prompt_sha": hashlib.sha256(
            json.dumps(messages, ensure_ascii=False).encode("utf-8")).hexdigest()[:16],
        "total_ms": int((time.time() - t0) * 1000),
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
    result.update(parse_citations(ans_text, ctx["materials"]))
    result["corpus_missing"] = "语料缺失" in ans_text
    return result


# ---------- batch ----------

def parse_eval(path: Path = EVAL) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^###\s+([ABS]\d{2})\s+(.+)$", text, flags=re.M)
    out = []
    for i in range(1, len(parts), 3):
        qid, title, body = parts[i], parts[i + 1].strip(), parts[i + 2]
        checklist = [ln[6:].strip() for ln in body.splitlines() if ln.startswith("- [ ] ")]
        m = re.search(r"\*\*出处：\*\*(.+)", body)
        out.append({"qid": qid, "question": title, "checklist": checklist,
                    "anchors": m.group(1).strip() if m else "", "klass": qid[0]})
    return out


def write_batch(results: list[dict], path: Path, meta: dict) -> None:
    title = "系统质量集" if meta.get("suite") == "system" else "冻结对照集"
    lines = [f"# 系统问答 {title}", "",
             f"- 生成时间：{meta['time']}",
             f"- 模型：`{meta['model']}`（temperature={meta['temperature']}，max_tokens={meta['max_tokens']}）",
             f"- 语料：{meta['papers']} 篇 / {meta['chunks']} 块 ｜ prompt {PROMPT_VERSION} ({meta['prompt_sha']})",
             *([f"- 裁判模型：`{meta['judge_model']}`"] if meta.get("judge_model") else []),
             f"- 题目：`{meta.get('eval', 'eval/eval-20.md')}`"
             + ("（冻结，未改动）" if meta.get("suite") != "system" else "（全部锚点在库）"), "",
             "> 本文件由 `src/qa.py --batch` 生成；换模型或改参数请以本文件头部的模型信息为准。", ""]
    for r in results:
        lines.append(f"## {r['qid']} {r['question']}")
        lines.append(f"- 路由：{r['route']['label']}（{r['route']['why']}）")
        lines.append(f"- 证据：{len(r['materials'])} 条 ｜ 耗时 {r['llm']['ms']} ms ｜ "
                     f"tokens {r['llm']['usage'].get('total_tokens', '?')}")
        if r.get("grade"):
            g = r["grade"]
            lines.append(f"- 裁判：要点 {g['points_hit']}/{g['points_total']} ｜ "
                         f"出处 {'✓' if g.get('cite_hit') else '✗'} ｜ "
                         f"数字未回证 {len(g.get('numbers_missing') or [])} ｜ "
                         f"编造 {'有' if g.get('fabricated') else '无'} ｜ "
                         f"裁判独立 {'是' if g.get('judge_independent') else '否'}")
        lines += ["", r["answer"], ""]
        if r["citations"]:
            lines.append("**引用**：" + "、".join(
                _cite(c["paper"], c["section"], c["page"]) for c in r["citations"]))
        if r["unknown_papers"]:
            lines.append(f"**未在材料中的引用**：{'、'.join(r['unknown_papers'])}")
        if r["materials"]:
            lines.append("")
            lines.append("**证据清单**：" + "、".join(
                _cite(m["paper"], m["section"], m["page"]) for m in r["materials"][:8]))
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", help="单个问题")
    ap.add_argument("--route", choices=["auto", "locate", "aggregate", "compare", "detail"],
                    default="auto")
    ap.add_argument("--json", action="store_true", help="打印完整 JSON")
    ap.add_argument("--batch", action="store_true", help="批量跑题（默认 eval/eval-20.md）")
    ap.add_argument("--suite", choices=["eval-20", "system"], default="eval-20",
                    help="eval-20 = 冻结对照集；system = 全部锚点在库的系统质量集")
    ap.add_argument("--only", default="", help="只跑指定题号，如 A04,B05,S01")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--grade", action="store_true", help="跑完后用 LLM 按冻结要点判分")
    ap.add_argument("--out", default=None, help="Markdown 输出（默认按 suite 命名）")
    ap.add_argument("--jsonl", default=None, help="逐题 JSON 输出（默认按 suite 命名）")
    ap.add_argument("--dry-run", action="store_true", help="只打印提示词，不调用模型")
    args = ap.parse_args()

    eval_path = EVAL_SYSTEM if args.suite == "system" else EVAL
    stem = "run-03-system" if args.suite == "system" else "run-03"
    args.out = args.out or str(ANSWERS / f"{stem}.md")
    args.jsonl = args.jsonl or str(ANSWERS / f"{stem}.jsonl")

    if args.q:
        r = route_question(args.q) if args.route == "auto" else forced_route(args.q, args.route)
        res = answer(args.q, r)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(res["answer"])
            print()
            print(f"[路由] {res['route']['label']} ｜ {res['llm']['model']} ｜ {res['llm']['ms']} ms")
            for c in res["citations"]:
                print("  " + _cite(c["paper"], c["section"], c["page"]))
        return

    if args.dry_run:
        cards = load_cards()
        for item in parse_eval(eval_path)[:1]:
            r = route_question(item["question"])
            ctx = build_context(item["question"], r, cards)
            print(json.dumps(build_messages(item["question"], r, ctx), ensure_ascii=False, indent=2))
        return

    cfg = config()
    items = parse_eval(eval_path)
    only = {x.strip().upper() for x in args.only.split(",") if x.strip()}
    if only:
        items = [i for i in items if i["qid"] in only]
    if args.limit:
        items = items[: args.limit]

    results = []
    for item in items:
        print(f"[{item['qid']}] {item['question']}", flush=True)
        r = answer(item["question"])
        r["qid"] = item["qid"]
        results.append(r)
        print(f"  {r['route']['label']} ｜ {r['llm']['ms']} ms ｜ 引用 {len(r['citations'])} 条", flush=True)

    meta = {"time": datetime.now().isoformat(timespec="seconds"), "model": cfg["model"],
            "temperature": cfg["temperature"], "max_tokens": cfg["max_tokens"],
            "papers": len(load_cards()), "chunks": len(chunks()),
            "suite": args.suite, "eval": str(eval_path.relative_to(ROOT)),
            "prompt_sha": PROMPT_VERSION + "-" + hashlib.sha256(
                (SYSTEM + PROMPT_VERSION).encode("utf-8")).hexdigest()[:8]}

    if args.grade:
        from judge import grade_all, render_scores
        scored = grade_all(results, items)
        results = scored
        meta["judge_model"] = next((r["grade"].get("judge_model") for r in results
                                    if r.get("grade") and r["grade"].get("judge_model")), "")
        write_batch(results, Path(args.out), meta)
        with open(args.out, "a", encoding="utf-8") as f:
            f.write("\n" + render_scores(results) + "\n")
    else:
        write_batch(results, Path(args.out), meta)

    Path(args.jsonl).write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in results) + "\n", encoding="utf-8")
    print(f"\n-> {args.out}\n-> {args.jsonl}")


if __name__ == "__main__":
    try:
        main()
    except (LLMConfigError, ValueError) as e:
        raise SystemExit(str(e)) from None
