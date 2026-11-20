"""把 parsed 下的 Markdown 切成可检索的小块，写出 data/meta/chunks.jsonl。

每块字段：paper, title, section, page, text。
切块按标题层级下钻，块长控制在 300–900 字，尽量不跨小节。
"""
import json
import re
from collections import defaultdict
from pathlib import Path

from ask import _heading_level, clean, PARSED

ROOT = PARSED.parents[1]
OUT = ROOT / "data" / "meta" / "chunks.jsonl"
MAX_CHARS = 900
MIN_CHARS = 80
SKIP_TITLE = re.compile(r"参考文献|致谢|附录|附件|程序|代码|竞赛零距离")
TABLE_TAG = re.compile(r"<t[dhr]\b", re.I)
CODE_HINT = re.compile(r"for\s*\(|#include|printf|cout|int\s+\w+|vector<|while\s*\(")


def is_junk_piece(text: str) -> bool:
    """结果大表/代码段对“方法检索”价值低，且易被切碎成重复块。"""
    return len(TABLE_TAG.findall(text)) >= 20 or len(CODE_HINT.findall(text)) >= 5


def page_lookup(card_id: str):
    year = card_id.split("-")[0]
    base = PARSED / year / card_id
    cl = next((base / d / f"{card_id}_content_list.json" for d in ("auto", "txt")
               if (base / d / f"{card_id}_content_list.json").exists()), None)
    if cl is None:
        return lambda s: 0
    data = json.loads(cl.read_text(encoding="utf-8"))
    items = [(re.sub(r"\s+", "", it.get("text", "")), it.get("page_idx", -1) + 1)
             for it in data if it.get("text")]

    def lookup(snippet: str) -> int:
        probe = re.sub(r"\s+", "", snippet)[:24]
        if len(probe) < 6:
            return 0
        for t_norm, pg in items:
            if t_norm.startswith(probe[:16]):
                return pg
        for t_norm, pg in items:
            if probe[:12] in t_norm:
                return pg
        return 0
    return lookup


def split_paragraphs(body: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n", body)]
    return [p for p in parts if p and not re.match(r"^!\[", p)]


def pack(paras: list[str]) -> list[str]:
    chunks, buf = [], []
    size = 0
    for p in paras:
        if size + len(p) > MAX_CHARS and buf:
            chunks.append("\n".join(buf))
            buf, size = [], 0
        if len(p) > MAX_CHARS:
            for i in range(0, len(p), MAX_CHARS):
                chunks.append(p[i:i + MAX_CHARS])
            continue
        buf.append(p)
        size += len(p)
    if buf:
        chunks.append("\n".join(buf))
    return chunks


def chunk_md(md_path: Path) -> list[dict]:
    card_id = md_path.stem
    raw = clean(md_path.read_text(encoding="utf-8", errors="ignore"))
    lines = raw.splitlines()
    lookup = page_lookup(card_id)

    heads = []
    for i, l in enumerate(lines):
        m = re.match(r"^(#{1,6}) ", l)
        if m:
            t = l[len(m.group(1)) + 1:].strip()
            heads.append((i, _heading_level(t, len(m.group(1))), t))

    out = []
    if not heads:
        heads = [(0, 1, "全文")]

    for k, (idx, _lvl, title) in enumerate(heads):
        # 只取到下一个任意级标题：父标题仅保留自己的导语，不吞子节
        end = heads[k + 1][0] if k + 1 < len(heads) else len(lines)
        body = "\n".join(lines[idx + 1:end]).strip()
        if SKIP_TITLE.search(title):
            continue
        body = re.split(r"\n#\s*(?:参考文献|致谢|附录|附件)", body)[0].strip()
        if len(body) < MIN_CHARS or re.search(r"(\.\s*){3,}|…{2,}", title):
            continue
        head_page = lookup(title)
        for piece in pack(split_paragraphs(body)):
            if len(piece) < MIN_CHARS or is_junk_piece(piece):
                continue
            out.append({
                "paper": card_id,
                "title": title[:80],
                "page": lookup(piece) or head_page,
                "text": piece,
            })
    return out


def duplicate_prefix(rows: list[dict], n: int = 60) -> int:
    """同一篇内，某块开头 n 字出现在另一块正文里的块数（结构重复指标）。"""
    groups = defaultdict(list)
    for r in rows:
        groups[r["paper"]].append(re.sub(r"\s+", "", r["text"]))
    dup = 0
    for texts in groups.values():
        for i, t in enumerate(texts):
            prefix = t[:n]
            if len(prefix) < n:
                continue
            if any(prefix in other for j, other in enumerate(texts) if j != i):
                dup += 1
    return dup


def main() -> None:
    rows, seen = [], set()
    for md in sorted(PARSED.glob("*/*/*/*.md")):
        for r in chunk_md(md):
            key = (r["paper"], re.sub(r"\W", "", r["text"])[:120])
            if key in seen:
                continue
            seen.add(key)
            rows.append(r)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    papers = {r["paper"] for r in rows}
    no_page = sum(1 for r in rows if not r["page"])
    dup = duplicate_prefix(rows)
    leaked = sum(1 for r in rows if re.search(r"\n#{1,6} ", r["text"]))
    print(f"chunks={len(rows)} papers={len(papers)} no_page={no_page} "
          f"dup60={dup} embedded_headings={leaked} -> {OUT}")


if __name__ == "__main__":
    main()
