"""为 chunks.jsonl 计算 bge-m3 向量，存 data/meta/emb.npy（行序与 chunks 一致）。

加 --append 时只编码新增末尾块（前提：已有行的文本未变，新论文按路径排在后面）。
"""
import argparse
import json
from pathlib import Path

import numpy as np
from transformers import AutoModel, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "meta" / "chunks.jsonl"
EMB = ROOT / "data" / "meta" / "emb.npy"
MODEL = Path.home() / ".cache" / "modelscope" / "hub" / "models" / "BAAI--bge-m3" / "snapshots" / "master"


def main() -> None:
    import torch

    ap = argparse.ArgumentParser()
    ap.add_argument("--append", action="store_true")
    args = ap.parse_args()

    chunks = [json.loads(l) for l in CHUNKS.read_text(encoding="utf-8").splitlines()]
    old = None
    if args.append and EMB.exists():
        old = np.load(EMB)
        if old.shape[0] > len(chunks):
            raise SystemExit(f"emb 行数 {old.shape[0]} > chunks {len(chunks)}，不能 append，去掉 --append 全量重跑")
        if old.shape[0] == len(chunks):
            print("no new chunks"); return
    start = old.shape[0] if old is not None else 0
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL).to(dev).eval()
    rows = []
    with torch.no_grad():
        for i in range(start, len(chunks), 8):
            batch = [c["text"] for c in chunks[i:i + 8]]
            enc = tok(batch, padding=True, truncation=True, max_length=512, return_tensors="pt").to(dev)
            h = model(**enc).last_hidden_state[:, 0]
            rows.append(torch.nn.functional.normalize(h, dim=-1).float().cpu().numpy())
            if i % 320 == 0:
                print(f"{i}/{len(chunks)}", flush=True)
    mat = np.vstack(rows)
    if old is not None:
        mat = np.vstack([old, mat])
    np.save(EMB, mat)
    print(f"saved {EMB} shape={mat.shape}")


if __name__ == "__main__":
    main()
