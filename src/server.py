"""知识库 Web 服务（本地完整版）：概览 + 破题向导 + 同题对比 + 问答 + 题型聚合 + 论文浏览 + 跨论文检索 + 评测报告。

本地完整版额外提供 bge-m3 语义检索、bge-reranker 重排与 PDF 原文直达；
线上 Qoder Sites 版由 src/export_static.py 导出为纯静态站点（浏览器端 BM25 + 同一套视图数据）。

启动：
  ./start.sh            （或 .venv_m2/bin/python src/server.py --port 8765）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import threading
from collections import defaultdict
from pathlib import Path

import numpy as np
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import blueprint as bp_engine
import kb_views
import qa as qa_engine
import taxonomy
from ask import load_cards
from llm import LLMConfigError, LLMError, has_env_config
from search import (BM25, CHUNKS, Dense, EMB, MODELS, Reranker,
                    distinct_papers, rrf, top)

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
RAW_PDF = ROOT / "data" / "raw"

app = FastAPI(title="建模罗盘 · CUMCM 破题与溯源工作台")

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


def dense_rank_if_ready(q: str, pool: int = 80) -> list[int] | None:
    if "dense" not in cache:
        return None
    qv = dense().encode([q])[0]
    return top((emb() @ qv).tolist(), pool)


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
            final = reranker().order(q, fused[:20], cs, 20) if mode == "rerank" else fused[:k]
    final = distinct_papers(final, cs, k) if per_paper else final[:k]
    return [{"paper": cs[i]["paper"], "section": cs[i]["title"],
             "page": cs[i]["page"], "text": cs[i]["text"][:1200]} for i in final]


STATIC_NOCACHE = {"Cache-Control": "no-cache"}
CARD_ID_PAT = re.compile(r"^(20\d{2})-([A-E])-(\d{3,4})$")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers=STATIC_NOCACHE)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/llm-status")
def llm_status():
    env_ok = has_env_config()
    return {
        "env_configured": env_ok,
        "env_model": os.environ.get("KB_LLM_MODEL", "").strip() if env_ok else "",
        "env_base_url": os.environ.get("KB_LLM_BASE_URL", "").strip() if env_ok else "",
    }


@app.get("/api/overview")
def overview():
    return kb_views.overview(load_cards(), chunks())


@app.get("/api/papers")
def papers(category: str = "", year: str = "", q: str = "", method: str = ""):
    return kb_views.papers_list(load_cards(), category, year, q, method)


@app.get("/api/paper/{card_id}")
def paper(card_id: str):
    d = kb_views.paper_detail(card_id)
    if d is None:
        return JSONResponse({"error": f"{card_id} 不存在"}, status_code=404)
    return d


@app.get("/api/pdf/{card_id}")
def paper_pdf(card_id: str):
    m = CARD_ID_PAT.match(card_id)
    if not m:
        return JSONResponse({"error": "非法论文编号"}, status_code=400)
    pdf_file = RAW_PDF / m.group(1) / f"{card_id}.pdf"
    if not pdf_file.exists():
        return JSONResponse({"error": f"{card_id}.pdf 未在本地 data/raw 目录找到"}, status_code=404)
    return FileResponse(pdf_file, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{card_id}.pdf"'})


@app.get("/api/compare")
def compare_groups(group: str = ""):
    return kb_views.compare_groups(load_cards(), group)


@app.get("/api/aggregate")
def agg(category: str = Query(...)):
    return kb_views.aggregate_view(load_cards(), category)


@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1), mode: str = "fuse",
               per_paper: bool = True, k: int = 8):
    if mode not in ("bm25", "dense", "fuse", "rerank"):
        return JSONResponse({"error": "mode 必须是 bm25/dense/fuse/rerank"}, status_code=400)
    k = max(1, min(k, 20))
    return {"q": q, "mode": mode, "per_paper": per_paper, "results": search(q, mode, per_paper, k)}


@app.get("/api/answers")
def answers():
    return kb_views.answers_sections()


class LLMOverrideIn(BaseModel):
    base_url: str = ""
    api_key: str = ""
    model: str = ""


class AskIn(BaseModel):
    question: str
    route: str = "auto"
    offline_fallback: bool = True
    llm_config: LLMOverrideIn | None = None


def _clean_override(cfg: LLMOverrideIn | None) -> dict | None:
    if not cfg:
        return None
    d = {k: v.strip() for k, v in cfg.model_dump().items() if isinstance(v, str) and v.strip()}
    return d or None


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
        r = qa_engine.answer(q, route, llm_override=_clean_override(body.llm_config),
                             fallback_offline=body.offline_fallback)
    except (LLMConfigError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except LLMError as e:
        return JSONResponse({"error": f"模型调用失败：{e}"}, status_code=502)
    return {k: r[k] for k in ("question", "route", "answer", "offline_mode", "citations",
                              "unknown_papers", "materials", "evidence", "note", "llm",
                              "total_ms", "corpus_missing", "prompt_sha")}


@app.get("/api/blueprint/presets")
def blueprint_presets():
    return {"presets": bp_engine.PRESETS, "categories": taxonomy.CATEGORIES,
            "traits": list(bp_engine.TRAIT_KEYWORDS.keys())}


class BlueprintIn(BaseModel):
    text: str
    category: str = ""
    traits: list[str] = []
    use_llm: bool = False
    llm_config: LLMOverrideIn | None = None


@app.post("/api/blueprint")
def create_blueprint(body: BlueprintIn):
    txt = body.text.strip()
    if len(txt) < 8:
        return JSONResponse({"error": "请输入至少一句话的新赛题描述或选择上方示例场景"}, status_code=400)
    if body.category and body.category not in taxonomy.CATEGORIES:
        return JSONResponse({"error": f"未知题型：{body.category}"}, status_code=400)
    try:
        return bp_engine.generate_blueprint(
            txt, category_hint=body.category, traits_hint=body.traits or None,
            use_llm=body.use_llm, llm_override=_clean_override(body.llm_config),
            dense_rank_fn=dense_rank_if_ready)
    except LLMConfigError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except LLMError as e:
        return JSONResponse({"error": f"模型调用失败：{e}"}, status_code=502)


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
