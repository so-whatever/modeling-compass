"""跨论文细节检索：BM25 + bge-m3 向量 + RRF 融合 + bge-reranker 重排。

用法：
  python search.py --q "哪些论文用了灰色预测处理小样本" [--mode bm25|dense|fuse|rerank] [--k 8] [--save 文件名]
每次结果都带 paper/section/page，可直接作为回答出处。
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "meta" / "chunks.jsonl"
EMB = ROOT / "data" / "meta" / "emb.npy"
MODELS = Path.home() / ".cache" / "modelscope" / "hub" / "models"
CTX = ROOT / "data" / "answers" / "ctx"


def tokenize(text: str) -> list[str]:
    text = text.lower()
    toks = re.findall(r"[a-z0-9_.\-]+", text)
    cjk = re.findall(r"[\u4e00-\u9fff]+", text)
    for seg in cjk:
        toks.extend(seg[i:i + 2] for i in range(len(seg) - 1))
        toks.extend(seg)
    return toks


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tfs = [Counter(tokenize(d)) for d in docs]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg = sum(self.lens) / max(len(self.lens), 1)
        self.df = Counter()
        for tf in self.tfs:
            self.df.update(tf.keys())
        self.n = len(docs)

    def scores(self, query: str) -> list[float]:
        q = set(tokenize(query))
        out = []
        for tf, dl in zip(self.tfs, self.lens):
            s = 0.0
            for t in q:
                f = tf.get(t)
                if not f:
                    continue
                idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg))
            out.append(s)
        return out


class Dense:
    def __init__(self, path: Path):
        import numpy as np
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.np, self.torch = np, torch
        self.dev = "mps" if torch.backends.mps.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModel.from_pretrained(path).to(self.dev).eval()

    def encode(self, texts: list[str], batch: int = 8):
        import torch
        rows = []
        with torch.no_grad():
            for i in range(0, len(texts), batch):
                enc = self.tok(texts[i:i + batch], padding=True, truncation=True,
                               max_length=512, return_tensors="pt").to(self.dev)
                h = self.model(**enc).last_hidden_state[:, 0]
                rows.append(torch.nn.functional.normalize(h, dim=-1).cpu().numpy())
        return self.np.vstack(rows)


def rrf(rank_lists: list[list[int]], k: int = 60) -> list[int]:
    score = Counter()
    for ranks in rank_lists:
        for pos, idx in enumerate(ranks):
            score[idx] += 1 / (k + pos + 1)
    return [i for i, _ in score.most_common()]


def top(ranks: list[float], n: int) -> list[int]:
    return sorted(range(len(ranks)), key=lambda i: ranks[i], reverse=True)[:n]


def distinct_papers(idxs: list[int], chunks: list[dict], n: int) -> list[int]:
    """问“哪几篇”时按论文去重：每篇只留排名最高的块。"""
    out, seen = [], set()
    for i in idxs:
        p = chunks[i]["paper"]
        if p in seen:
            continue
        seen.add(p)
        out.append(i)
        if len(out) >= n:
            break
    return out


class Reranker:
    def __init__(self):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        path = MODELS / "BAAI--bge-reranker-v2-m3" / "snapshots" / "master"
        self.dev = "mps" if torch.backends.mps.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to(self.dev).eval()

    def order(self, query: str, cands: list[int], chunks: list[dict], n: int) -> list[int]:
        import torch

        scores = []
        with torch.no_grad():
            for i in range(0, len(cands), 8):
                batch = cands[i:i + 8]
                pairs = [[query, chunks[j]["text"][:1200]] for j in batch]
                enc = self.tok(pairs, padding=True, truncation=True, max_length=512,
                               return_tensors="pt").to(self.dev)
                scores.extend(self.model(**enc).logits.view(-1).float().cpu().tolist())
        order = sorted(range(len(cands)), key=lambda i: scores[i], reverse=True)
        return [cands[i] for i in order[:n]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--q", required=True)
    ap.add_argument("--mode", default="rerank", choices=["bm25", "dense", "fuse", "rerank"])
    ap.add_argument("--k", type=int, default=8)
    ap.add_argument("--per-paper", action="store_true", help="按论文去重，每篇只留最高分的块（问“哪几篇”时用）")
    ap.add_argument("--save", default=None)
    args = ap.parse_args()

    chunks = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines()]
    texts = [c["text"] for c in chunks]
    pool = 200 if args.per_paper else 50

    bm_rank = top(BM25(texts).scores(args.q), pool)
    if args.mode == "bm25":
        final = bm_rank[: args.k]
    else:
        import numpy as np
        dense = Dense(MODELS / "BAAI--bge-m3" / "snapshots" / "master")
        mat = np.load(EMB) if EMB.exists() else None
        if mat is None or mat.shape[0] != len(chunks):
            raise SystemExit("emb.npy 缺失或与 chunks 数不一致，先跑 embed_chunks.py")
        qv = dense.encode([args.q])[0]
        dense_rank = top((mat @ qv).tolist(), pool)
        if args.mode == "dense":
            final = dense_rank[: args.k]
        else:
            fused = rrf([bm_rank, dense_rank])
            cand = fused[:20] if args.mode == "rerank" else fused[: args.k]
            final = Reranker().order(args.q, cand, chunks, 20) if args.mode == "rerank" else cand
    if args.per_paper:
        final = distinct_papers(final, chunks, args.k)
    else:
        final = final[: args.k]

    lines = [f"# 检索：{args.q}", f"模式：{args.mode}", ""]
    for rank, idx in enumerate(final, 1):
        c = chunks[idx]
        cite = f"{c['paper']} ｜ {c['title']}" + (f"（p.{c['page']}）" if c["page"] else "")
        snippet = re.sub(r"\s+", " ", c["text"])[:220]
        lines.append(f"{rank}. {cite}\n   {snippet}")
    body = "\n".join(lines)
    print(body)
    if args.save:
        CTX.mkdir(parents=True, exist_ok=True)
        (CTX / f"search_{args.save}.md").write_text(body, encoding="utf-8")
        print(f"\n-> {CTX / f'search_{args.save}.md'}")


if __name__ == "__main__":
    main()
