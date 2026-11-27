"""纯 Python 视图层：概览 / 论文列表 / 论文详情 / 同题对比 / 题型聚合 / 评测报告。

只依赖标准库与本项目模块，FastAPI 服务（server.py）与静态站点导出（export_static.py）共用同一份逻辑，
保证本地完整版与 Qoder Sites 线上版看到的数据完全一致。
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

import judge as judge_engine
import qa as qa_engine
import taxonomy
from ask import aggregate, clean, extract_all_sections, extract_sections, load_card, page_map

ROOT = Path(__file__).resolve().parents[1]
ANSWERS = ROOT / "data" / "answers"
RAW_PDF = ROOT / "data" / "raw"
PARSED = ROOT / "data" / "parsed"


def _ratio(pattern: str, text: str):
    m = re.search(pattern, text)
    return [int(m.group(1)), int(m.group(2))] if m else None


def overview(cards: list[dict], chunks: list[dict]) -> dict:
    counts = Counter(c["category"] for c in cards)
    cat = {name: counts.get(name, 0) for name in taxonomy.CATEGORIES}
    fam = Counter(f for c in cards for f in set(c.get("families", [])))
    years = Counter(c["year"] for c in cards)
    groups = Counter(f"{c['year']}-{c['letter']}" for c in cards)
    with_page = sum(1 for c in chunks if c["page"])

    eval_stats = {"a": None, "b": None, "cite": None, "fabricated": None}
    run02 = ANSWERS / "run-02.md"
    if run02.exists():
        text = run02.read_text(encoding="utf-8")
        eval_stats["a"] = _ratio(r"A 类：(\d+)/(\d+)", text)
        eval_stats["b"] = _ratio(r"B 类：[^|\n]*?(\d+)/(\d+)", text)
        eval_stats["cite"] = _ratio(r"出处：(\d+)/(\d+) 题", text)
        m = re.search(r"编造：(\d+)", text)
        eval_stats["fabricated"] = int(m.group(1)) if m else None
    eval_missing = [k for k, v in eval_stats.items() if v is None]
    eval_source = ("run-02 · 人类基线（非系统生成，非独立判分）"
                   if not eval_missing else "未找到完整 run-02 评测报告")

    retr = {"queries": None, "bm25": None, "dense": None, "fuse": None, "rerank": None}
    rd_path = ROOT / "eval" / "retrieval-detail.md"
    if rd_path.exists():
        rd = rd_path.read_text(encoding="utf-8")
        for mode in ("bm25", "dense", "fuse", "rerank"):
            retr[mode] = _ratio(rf"{mode} (\d+)/(\d+)", rd)
        m = re.search(r"(\d+) 道跨论文细节题", rd)
        retr["queries"] = int(m.group(1)) if m else None

    hard = {"queries": None, "bm25": None, "dense": None, "fuse": None, "rerank": None}
    hd_path = ROOT / "eval" / "retrieval-hard.md"
    if hd_path.exists():
        hd = hd_path.read_text(encoding="utf-8")
        rows = {"bm25": "BM25", "dense": "bge-m3 dense", "fuse": "RRF 融合", "rerank": r"融合 \+ 重排"}
        for key, label in rows.items():
            m = re.search(rf"\|\s*{label}\s*\|\s*(\d+)/(\d+)\s*\|\s*(\d+)/(\d+)\s*\|", hd)
            if m:
                hard[key] = [int(m.group(3)), int(m.group(4))]
        m = re.search(r"新增 (\d+) 道难例", hd)
        hard["queries"] = int(m.group(1)) if m else None

    corpus = {(str(c["year"]), c.get("letter", "")) for c in cards}

    def judgeable(items):
        return sum(1 for it in items if judge_engine.anchors_of(it) & corpus)

    frozen = qa_engine.parse_eval()
    system = qa_engine.parse_eval(qa_engine.EVAL_SYSTEM)

    return {
        "papers": len(cards),
        "problem_groups": len(groups),
        "multi_groups": sum(1 for v in groups.values() if v >= 2),
        "chunks": len(chunks),
        "categories": cat,
        "families": dict(fam.most_common()),
        "years": dict(sorted(years.items())),
        "page_coverage": round(with_page / max(len(chunks), 1), 4),
        "avg_chunk_chars": round(sum(len(c["text"]) for c in chunks) / max(len(chunks), 1)),
        "eval": eval_stats,
        "eval_source": eval_source,
        "eval_missing": eval_missing,
        "eval_judgeable": {"frozen": [judgeable(frozen), len(frozen)],
                           "system": [judgeable(system), len(system)]},
        "retrieval": retr,
        "retrieval_missing": [k for k, v in retr.items() if v is None],
        "retrieval_hard": hard,
        "retrieval_hard_missing": [k for k, v in hard.items() if v is None],
    }


def papers_list(cards: list[dict], category: str = "", year: str = "",
                q: str = "", method: str = "") -> list[dict]:
    out = []
    for c in cards:
        if category and category != c["category"]:
            continue
        if year and str(c["year"]) != year:
            continue
        if method:
            pool = (c.get("families", []) + c.get("techniques", []) + c.get("algorithms", [])
                    + [m for sp in c.get("subproblems", []) for m in sp.get("models", []) + sp.get("algorithms", [])])
            if not any(method.lower() in x.lower() for x in pool):
                continue
        if q:
            hay = " ".join([
                c["id"], c.get("paper_title", ""), c.get("problem_title", ""),
                " ".join(c.get("families", [])), " ".join(c.get("algorithms", [])),
                (c.get("review") or {}).get("notes", ""),
            ])
            if not re.search(re.escape(q), hay, re.I):
                continue
        row = {k: c.get(k) for k in
               ("id", "year", "letter", "category", "paper_title", "problem_title",
                "award", "award_note", "families", "techniques", "algorithms")}
        row.update({"n_sub": len(c.get("subproblems", [])),
                    "data_type": c.get("data_type", ""),
                    "coach_note": (c.get("review") or {}).get("notes", "")})
        out.append(row)
    return out


def md_path(card_id: str) -> Path | None:
    year = card_id.split("-")[0]
    base = PARSED / year / card_id
    return next((base / d / f"{card_id}.md" for d in ("auto", "txt")
                 if (base / d / f"{card_id}.md").exists()), None)


def paper_detail(card_id: str, *, with_pdf: bool = True, with_qa_sections: bool = False) -> dict | None:
    card = load_card(card_id)
    if not card:
        return None
    year = card_id.split("-")[0]
    md = md_path(card_id)
    has_pdf = with_pdf and (RAW_PDF / year / f"{card_id}.pdf").exists()
    sections, all_sections, qa_sections = [], [], []
    if md:
        raw = clean(md.read_text(encoding="utf-8", errors="ignore"))
        pmap = page_map(card_id)
        for h, body in extract_sections(raw):
            sections.append({"heading": h, "page": pmap(h), "body": body[:9000]})
        for h, lvl, body in extract_all_sections(raw):
            all_sections.append({"heading": h, "level": lvl, "page": pmap(h), "body": body})
        if with_qa_sections:
            for sec in qa_engine._paper_sections(md, card_id, max_sections=3):
                qa_sections.append({"heading": sec["heading"], "page": sec["page"],
                                    "body": sec["body"][:qa_engine.SECTION_MAX_CHARS]})
    out = {
        "card": card,
        "sections": sections,
        "all_sections": all_sections,
        "has_pdf": has_pdf,
        "pdf_url": f"/api/pdf/{card_id}" if has_pdf else "",
        "source": str(md.relative_to(ROOT)) if md else "",
    }
    if with_qa_sections:
        out["qa_sections"] = qa_sections
    return out


def compare_groups(cards: list[dict], group: str = "") -> dict:
    by_grp: dict[str, list[dict]] = defaultdict(list)
    for c in cards:
        by_grp[f"{c['year']}-{c['letter']}"].append(c)

    groups_meta = []
    for gid in sorted(by_grp.keys(), reverse=True):
        cs = by_grp[gid]
        if len(cs) < 2:
            continue
        groups_meta.append({
            "group_id": gid,
            "year": cs[0]["year"],
            "letter": cs[0]["letter"],
            "problem_title": cs[0].get("problem_title", ""),
            "category": cs[0].get("category", ""),
            "count": len(cs),
            "max_sub": max((len(c.get("subproblems", [])) for c in cs), default=0),
        })

    target = group or (groups_meta[0]["group_id"] if groups_meta else "")
    detail = [{
        "id": c["id"],
        "paper_title": c.get("paper_title", ""),
        "problem_title": c.get("problem_title", ""),
        "category": c.get("category", ""),
        "families": c.get("families", []),
        "techniques": c.get("techniques", []),
        "algorithms": c.get("algorithms", []),
        "subproblems": c.get("subproblems", []),
        "coach_note": (c.get("review") or {}).get("notes", ""),
        "category_basis": (c.get("review") or {}).get("category_basis", ""),
    } for c in by_grp.get(target, [])]
    return {"groups": groups_meta, "selected": target, "papers": detail}


def aggregate_view(cards: list[dict], category: str) -> dict:
    sub = [c for c in cards if category in c.get("category", "")]
    fam, models, algs, tech = (defaultdict(set) for _ in range(4))
    by_no = defaultdict(list)
    for c in sub:
        for f in c.get("families", []):
            fam[f].add(c["id"])
        for t in c.get("techniques", []):
            tech[t].add(c["id"])
        for sp in c.get("subproblems", []):
            for m in sp.get("models", []):
                models[re.sub(r"\s+", "", m)].add(c["id"])
            for a in sp.get("algorithms", []):
                algs[re.sub(r"\s+", "", a)].add(c["id"])
            by_no[int(sp.get("no") or 0)].append(
                {"id": c["id"], "question": sp.get("question", ""),
                 "models": sp.get("models", []), "algorithms": sp.get("algorithms", [])})

    def pack(d):
        return [{"name": k, "papers": sorted(v)} for k, v in sorted(d.items(), key=lambda kv: -len(kv[1]))]

    return {
        "category": category,
        "papers": [{"id": c["id"], "title": c.get("paper_title", ""), "problem": c.get("problem_title", ""),
                    "year": c["year"], "note": (c.get("review") or {}).get("notes", "")} for c in sub],
        "families": pack(fam), "models": pack(models), "algorithms": pack(algs),
        "techniques": pack(tech),
        "by_problem": {str(n): by_no[n] for n in sorted(by_no)},
        "markdown": aggregate(category, cards),
    }


def answers_sections() -> list[dict]:
    path = next((ANSWERS / n for n in ("run-03-system.md", "run-03.md", "run-02.md")
                 if (ANSWERS / n).exists()), ANSWERS / "run-02.md")
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^## ", text, flags=re.M)
    out = [{"title": path.stem, "body": parts[0].replace("# ", "### ", 1)}]
    for p in parts[1:]:
        title, _, body = p.partition("\n")
        out.append({"title": title.strip(), "body": body.strip()})
    return out
