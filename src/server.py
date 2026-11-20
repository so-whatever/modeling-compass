"""知识库 Web 界面：卡片浏览 + 题型聚合 + 跨论文检索 + 评测报告。

启动：
  .venv_m2/bin/python src/server.py --port 8765
  （或 .venv_m2/bin/uvicorn server:app --app-dir src --port 8765）
"""
import argparse
import json
import re
import threading
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import qa as qa_engine
import judge as judge_engine
import taxonomy
from ask import aggregate, clean, extract_sections, load_card, load_cards, page_map
from llm import LLMConfigError, LLMError
from search import (BM25, CHUNKS, Dense, EMB, MODELS, Reranker,
                    distinct_papers, rrf, top)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
ANSWERS = ROOT / "data" / "answers"

app = FastAPI(title="国赛论文知识库")

cache: dict[str, object] = {}
locks = defaultdict(threading.Lock)


def _get(key, build):
    if key not in cache:
        with locks[key]:
            if key not in cache:
                cache[key] = build()
    return cache[key]


def chunks() -> list[dict]:
    return _get("chunks", lambda: [json.loads(l) for l in
                                   CHUNKS.read_text(encoding="utf-8").splitlines()])


def bm25() -> BM25:
    return _get("bm25", lambda: BM25([c["text"] for c in chunks()]))


def dense() -> Dense:
    return _get("dense", lambda: Dense(MODELS / "BAAI--bge-m3" / "snapshots" / "master"))


def emb() -> np.ndarray:
    return _get("emb", lambda: np.load(EMB))


def reranker() -> Reranker:
    return _get("reranker", Reranker)


def search(q: str, mode: str, per_paper: bool, k: int) -> list[dict]:
    cs = chunks()
    pool = 200 if per_paper else 50
    bm_rank = top(bm25().scores(q), pool)
    if mode == "bm25":
        final = bm_rank[:k]
    else:
        qv = dense().encode([q])[0]
        d_rank = top((emb() @ qv).tolist(), pool)
        if mode == "dense":
            final = d_rank[:k]
        else:
            fused = rrf([bm_rank, d_rank])
            if mode == "rerank":
                final = reranker().order(q, fused[:20], cs, 20)
            else:
                final = fused[:k]
    final = distinct_papers(final, cs, k) if per_paper else final[:k]
    return [{"paper": cs[i]["paper"], "section": cs[i]["title"],
             "page": cs[i]["page"], "text": cs[i]["text"][:1200]} for i in final]


STATIC_NOCACHE = {"Cache-Control": "no-cache"}


@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers=STATIC_NOCACHE)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/overview")
def overview():
    cards = load_cards()
    cs = chunks()
    counts = Counter(c["category"] for c in cards)
    cat = {name: counts.get(name, 0) for name in taxonomy.CATEGORIES}
    fam = Counter(f for c in cards for f in set(c.get("families", [])))
    years = Counter(c["year"] for c in cards)
    with_page = sum(1 for c in cs if c["page"])

    # 评测数字只从报告解析；报告缺失就返回 null，不拿旧值兜底
    def ratio(pattern: str, text: str):
        m = re.search(pattern, text)
        return [int(m.group(1)), int(m.group(2))] if m else None

    eval_stats = {"a": None, "b": None, "cite": None, "fabricated": None}
    run02 = ANSWERS / "run-02.md"
    if run02.exists():
        text = run02.read_text(encoding="utf-8")
        eval_stats["a"] = ratio(r"A 类：(\d+)/(\d+)", text)
        eval_stats["b"] = ratio(r"B 类：[^|\n]*?(\d+)/(\d+)", text)
        eval_stats["cite"] = ratio(r"出处：(\d+)/(\d+) 题", text)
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
            retr[mode] = ratio(rf"{mode} (\d+)/(\d+)", rd)
        m = re.search(r"(\d+) 道跨论文细节题", rd)
        retr["queries"] = int(m.group(1)) if m else None

    hard = {"queries": None, "bm25": None, "dense": None, "fuse": None, "rerank": None}
    hd_path = ROOT / "eval" / "retrieval-hard.md"
    if hd_path.exists():
        hd = hd_path.read_text(encoding="utf-8")
        rows = {"bm25": "BM25", "dense": "bge-m3 dense", "fuse": "RRF 融合", "rerank": "融合 \+ 重排"}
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
        "chunks": len(cs),
        "categories": cat,
        "families": dict(fam.most_common()),
        "years": dict(sorted(years.items())),
        "page_coverage": round(with_page / max(len(cs), 1), 4),
        "avg_chunk_chars": round(sum(len(c["text"]) for c in cs) / max(len(cs), 1)),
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


@app.get("/api/papers")
def papers(category: str = "", year: str = "", q: str = ""):
    out = []
    for c in load_cards():
        if category and category != c["category"]:
            continue
        if year and str(c["year"]) != year:
            continue
        if q and not re.search(re.escape(q), c["id"] + c.get("paper_title", "") + c.get("problem_title", ""), re.I):
            continue
        out.append({k: c.get(k) for k in
                    ("id", "year", "category", "paper_title", "problem_title",
                     "award", "award_note", "families", "techniques")}
                   | {"n_sub": len(c.get("subproblems", [])), "data_type": c.get("data_type", "")})
    return out


@app.get("/api/paper/{card_id}")
def paper(card_id: str):
    card = load_card(card_id)
    if not card:
        return JSONResponse({"error": f"{card_id} 不存在"}, status_code=404)
    year = card_id.split("-")[0]
    base = ROOT / "data" / "parsed" / year / card_id
    md = next((base / d / f"{card_id}.md" for d in ("auto", "txt")
               if (base / d / f"{card_id}.md").exists()), None)
    sections = []
    if md:
        raw = clean(md.read_text(encoding="utf-8", errors="ignore"))
        pmap = page_map(card_id)
        for h, body in extract_sections(raw):
            sections.append({"heading": h, "page": pmap(h), "body": body[:9000]})
    return {"card": card, "sections": sections,
            "source": str(md.relative_to(ROOT)) if md else ""}


@app.get("/api/aggregate")
def agg(category: str = Query(...)):
    cards = [c for c in load_cards() if category in c.get("category", "")]
    fam = defaultdict(set)
    models = defaultdict(set)
    algs = defaultdict(set)
    tech = defaultdict(set)
    by_no = defaultdict(list)
    for c in cards:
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
        "papers": [{"id": c["id"], "title": c.get("paper_title", ""), "year": c["year"]} for c in cards],
        "families": pack(fam), "models": pack(models), "algorithms": pack(algs),
        "techniques": pack(tech),
        "by_problem": {str(n): by_no[n] for n in sorted(by_no)},
        "markdown": aggregate(category, load_cards()),
    }


@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1), mode: str = "fuse",
               per_paper: bool = True, k: int = 8):
    if mode not in ("bm25", "dense", "fuse", "rerank"):
        return JSONResponse({"error": "mode 必须是 bm25/dense/fuse/rerank"}, status_code=400)
    k = max(1, min(k, 20))
    return {"q": q, "mode": mode, "per_paper": per_paper, "results": search(q, mode, per_paper, k)}


@app.get("/api/answers")
def answers():
    path = next((ANSWERS / n for n in ("run-03-system.md", "run-03.md", "run-02.md")
                 if (ANSWERS / n).exists()), ANSWERS / "run-02.md")
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"^## ", text, flags=re.M)
    out = [{"title": path.stem, "body": parts[0].replace("# ", "### ", 1)}]
    for p in parts[1:]:
        title, _, body = p.partition("\n")
        out.append({"title": title.strip(), "body": body.strip()})
    return out


class AskIn(BaseModel):
    question: str
    route: str = "auto"


@app.post("/api/ask")
def ask(body: AskIn):
    q = body.question.strip()
    if not q:
        return JSONResponse({"error": "问题不能为空"}, status_code=400)
    if body.route not in ("auto", "locate", "aggregate", "compare", "detail"):
        return JSONResponse({"error": "route 必须是 auto/locate/aggregate/compare/detail"},
                            status_code=400)
    try:
        route = None if body.route == "auto" else qa_engine.forced_route(q, body.route)
        r = qa_engine.answer(q, route)
    except LLMConfigError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except LLMError as e:
        return JSONResponse({"error": f"模型调用失败：{e}"}, status_code=502)
    return {k: r[k] for k in ("question", "route", "answer", "citations", "unknown_papers",
                              "materials", "evidence", "note", "llm", "total_ms",
                              "corpus_missing", "prompt_sha")}


app.mount("/static", StaticFiles(directory=WEB), name="static")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    threading.Thread(target=bm25, daemon=True).start()
    import uvicorn
    print(f"http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
