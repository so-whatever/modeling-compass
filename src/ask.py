"""不用向量库的两条问答路径：聚合（按题型）与定位（按年份+题号）。

用法：
  python src/ask.py aggregate --category 优化调度
  python src/ask.py locate --id 2018-B-2229
输出：data/answers/ctx/<slug>.md（可直接塞进 LLM 的上下文）
"""
from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS_DIR = ROOT / "data" / "meta" / "cards"
PARSED = ROOT / "data" / "parsed"
OUT = ROOT / "data" / "answers" / "ctx"


NOTE_REPLACEMENTS = [
    ("，可作为 A08 的样例", "，可作为灵敏度分析写法样例"),
    ("，可作为 A08 的稳定区间样例", "，可作为“给出结论稳定区间”的灵敏度写法样例"),
    ("，是 A10/B05 “同题多解”的现成对照", "，是“同题多解”的现成对照"),
    ("A03 锚点题（2020C 信贷策略）的首篇入库论文；", ""),
    ("2021 C 锚点：同时覆盖 A03（供应商评价）和 A04（订购+转运离散优化）", "同时覆盖供应商评价与订购+转运离散优化"),
    ("——可直接补 A03 的“组合赋权”缺口", ""),
    ("样本里唯一", "库内唯一"),
    ("A04 锚点 2021D：", ""),
    ("2022 E 唯一入库论文，补上预测-决策链条：", "完整的预测-决策链条："),
    ("A02 的关键补充：", ""),
    ("，可补充 A08", ""),
    ("A05 的核心锚点（2023B 多波束测线）。四问正好是 A05 的标准链：", "四问是几何类题的标准链："),
    ("是 A04/A05 里多目标转单目标的又一种手法", "是多目标转单目标的又一种手法"),
    ("点评：", ""),
]
NOTE_DROP = re.compile(r"模型名按原文|写在 algorithms|已按语义保留|按官方任务二|官方任务二在本文")


def public_note(note: str) -> str:
    """把卡片里的人工校对笔记整理成面向用户的“专家拆解”：去掉内部评测编号与编辑备注。"""
    text = note or ""
    for old, new in NOTE_REPLACEMENTS:
        text = text.replace(old, new)
    parts = re.split(r"(?<=[；。])", text)
    kept = [p for p in parts if p.strip() and not NOTE_DROP.search(p)]
    return "".join(kept).strip().rstrip("；")


def _publish(card: dict) -> dict:
    rv = card.get("review")
    if isinstance(rv, dict) and "notes" in rv:
        rv["notes"] = public_note(rv["notes"])
    return card


def load_cards() -> list[dict]:
    return [_publish(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(CARDS_DIR.glob("*.json"))]


def aggregate(category: str, cards: list[dict]) -> str:
    sub = [c for c in cards if category in c.get("category", "")]
    lines = [f"# 题型聚合：{category}", f"命中卡片 {len(sub)} 张"]
    lines.append("")
    lines.append("## 卡片清单")
    for c in sub:
        lines.append(f"- {c['id']} 《{c.get('paper_title') or c.get('problem_title','')}》 题型={c['category']}")

    model_papers: dict[str, set[str]] = defaultdict(set)
    alg_papers: dict[str, set[str]] = defaultdict(set)
    display: dict[str, str] = {}
    for c in sub:
        for sp in c.get("subproblems", []):
            for m in sp.get("models", []):
                key = re.sub(r"\s+", "", m)
                display.setdefault(key, m)
                model_papers[key].add(c["id"])
        for a in c.get("algorithms", []):
            key = re.sub(r"\s+", "", a)
            display.setdefault(key, a)
            alg_papers[key].add(c["id"])

    lines.append("")
    lines.append("## 模型族（受控词表，跨论文可比）")
    fam_papers: dict[str, set[str]] = defaultdict(set)
    for c in sub:
        for f in c.get("families", []):
            fam_papers[f].add(c["id"])
    for f, ids in sorted(fam_papers.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"- {f} ×{len(ids)}  ← {', '.join(sorted(ids))}")

    lines.append("")
    lines.append("## 交叉方法（不属于模型族）")
    tech_papers: dict[str, set[str]] = defaultdict(set)
    for c in sub:
        for t in c.get("techniques", []):
            tech_papers[t].add(c["id"])
    for t, ids in sorted(tech_papers.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"- {t} ×{len(ids)}  ← {', '.join(sorted(ids))}")

    lines.append("")
    lines.append("## 高频模型（原文名称，模型 -> 出现卡片数）")
    for k, ids in sorted(model_papers.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"- {display[k]} ×{len(ids)}  ← {', '.join(sorted(ids))}")
    lines.append("")
    lines.append("## 高频算法")
    for k, ids in sorted(alg_papers.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"- {display[k]} ×{len(ids)}  ← {', '.join(sorted(ids))}")

    lines.append("")
    lines.append("## 按问题拆分的明细")
    by_no = defaultdict(list)
    for c in sub:
        for sp in c.get("subproblems", []):
            by_no[str(sp.get("no"))].append((c["id"], sp))
    for no in sorted(by_no)[:6]:
        lines.append(f"### 问题 {no}")
        for cid, sp in by_no[no]:
            lines.append(f"- {cid}：{sp.get('question','')}")
            lines.append(f"  模型：{'、'.join(sp.get('models', [])) or '无'}")
            lines.append(f"  算法：{'、'.join(sp.get('algorithms', [])) or '无'}")
    return "\n".join(lines)


def clean(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    return re.sub(r"[ \t]+", " ", text)


def _heading_level(title: str, md_level: int) -> int:
    """MinerU 常把所有标题都打成 #，按编号推断真实层级。"""
    t = re.sub(r"(?<=\d)\s*[\.．]\s*(?=\d)", ".", title).strip()
    if re.match(r"^[一二三四五六七八九十]+[、\.]", t):
        return 1
    m = re.match(r"^(\d+(?:\.\d+)+)", t)
    if m:
        return 1 + m.group(1).count(".")
    if re.match(r"^\d+\s*[、\.]", t) or re.match(r"^[（(]\d+[）)]", t):
        return 6  # 正文里的编号列表，不是章节
    return 5


def extract_sections(md_text: str, max_sections: int = 4) -> list[tuple[str, str]]:
    lines = md_text.splitlines()
    heads: list[tuple[int, int, str]] = []
    for i, l in enumerate(lines):
        m = re.match(r"^(#{1,3}) ", l)
        if m:
            title = l[len(m.group(1)) + 1:].strip()
            heads.append((i, _heading_level(title, len(m.group(1))), title))
    if not heads:
        return []

    def is_toc(h: str) -> bool:
        return bool(re.search(r"(\.\s*){2,}|…{2,}", h))

    def section_end(pos: int) -> int:
        level = heads[pos][1]
        for j in range(pos + 1, len(heads)):
            if heads[j][1] <= level:
                return heads[j][0]
        return len(lines)

    def pick(pat: re.Pattern) -> list[int]:
        matched = [k for k, (_, _, h) in enumerate(heads) if not is_toc(h) and pat.search(h)]
        # 父章节若已有更细的子章节命中，只保留子章节
        keep = []
        for k in matched:
            end = section_end(k)
            if any(heads[k2][1] > heads[k][1] and heads[k2][0] < end
                   for k2 in matched if k2 > k):
                continue
            keep.append(k)
        return keep

    primary = re.compile(r"(模型(的)?建立|模型的构建|模型构建|建立模型|算法(的)?建立)")
    # 标题写法不统一时的兜底：调度/规划/状态转移类模型章节
    secondary = re.compile(r"^(?!.*(结果|评价)).*(调度模型|优化模型|规划模型|状态转移图?模型|状态转换图?模型)")
    found = pick(primary)
    if found:
        covered = [(heads[k][0], section_end(k)) for k in found]
        extra = [k for k in pick(secondary)
                 if not any(a <= heads[k][0] < b for a, b in covered)]
        found = sorted(found + extra)
    else:
        found = pick(secondary)

    sections: list[tuple[str, str]] = []
    for k in found:
        body = "\n".join(lines[heads[k][0]:section_end(k)]).strip()
        if len(body) < 200:
            continue
        sections.append((heads[k][2], body))
        if len(sections) >= max_sections:
            break
    return sections


def extract_all_sections(md_text: str, max_items: int = 28) -> list[tuple[str, int, str]]:
    """提取整篇论文的正文章节目录与内容（跳过目录/参考文献/附录），供抽屉全文阅读与引用锚点跳转。"""
    lines = md_text.splitlines()
    heads: list[tuple[int, int, str]] = []
    for i, l in enumerate(lines):
        m = re.match(r"^(#{1,3}) ", l)
        if m:
            title = l[len(m.group(1)) + 1:].strip()
            heads.append((i, _heading_level(title, len(m.group(1))), title))
    if not heads:
        return []

    skip = re.compile(r"(\.\s*){2,}|…{2,}|^(参考文献|附录|附件|致谢)")
    out: list[tuple[str, int, str]] = []
    for idx, (line_no, lvl, title) in enumerate(heads):
        if skip.search(title) or lvl >= 6:
            continue
        nxt = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        body = "\n".join(lines[line_no + 1:nxt]).strip()
        if len(body) < 40:
            continue
        out.append((title, lvl, body[:6000]))
        if len(out) >= max_items:
            break
    return out


def page_map(card_id: str) -> callable:
    """用 content_list.json 把章节标题映射到页码（1-based），找不到返回空。"""
    year = card_id.split("-")[0]
    base = PARSED / year / card_id
    cl = next((base / d / f"{card_id}_content_list.json" for d in ("auto", "txt")
               if (base / d / f"{card_id}_content_list.json").exists()), None)
    if cl is None:
        return lambda h: ""
    data = json.loads(cl.read_text(encoding="utf-8"))
    toc_like = re.compile(r"(\.\s*){3,}|…{2,}|\s\.\s")
    texts = [(re.sub(r"\s+", "", it.get("text", "")), it.get("text", ""), it.get("page_idx", -1) + 1)
             for it in data if it.get("text")]

    def lookup(heading: str) -> str:
        h = re.sub(r"\s+", "", heading)[:40]
        if not h:
            return ""
        for t_norm, _raw, pg in texts:
            if t_norm[:40] == h:
                return f"p.{pg}"
        for t_norm, raw_t, pg in texts:
            if toc_like.search(raw_t):
                continue
            if h in t_norm or (len(t_norm) >= 4 and t_norm in h):
                return f"p.{pg}"
        return ""
    return lookup


def load_card(card_id: str) -> dict | None:
    p = CARDS_DIR / f"{card_id}.json"
    return _publish(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else None


def locate(card_id: str) -> str:
    year = card_id.split("-")[0]
    base = PARSED / year / card_id
    md = next((base / d / f"{card_id}.md" for d in ("auto", "txt")
               if (base / d / f"{card_id}.md").exists()), base / "auto" / f"{card_id}.md")
    if not md.exists():
        return f"# 定位失败：{card_id} 未解析（{md} 不存在）"
    raw = clean(md.read_text(encoding="utf-8", errors="ignore"))
    sections = extract_sections(raw)
    m = re.search(r"摘\s*要\s*[:：]?\s*(.{100,4000}?)(?:关\s*键\s*[词字])", raw, re.S)
    if not m:
        m = re.search(r"#{1,3}\s*摘\s*要\s*\n(.{100,4000}?)\n#{1,3}\s", raw, re.S)
    abstract = m.group(1).strip() if m else "（未提取到摘要）"
    pmap = page_map(card_id)

    out = [f"# 论文定位：{card_id}", f"源文件：{md.relative_to(ROOT)}"]
    card = load_card(card_id)
    if card:
        out.append(f"题目：{card.get('problem_title','')}  ｜  题型：{card.get('category','')}  ｜  获奖等级：{card.get('award') or '未标注'}")
        if card.get("families"):
            out.append(f"模型族：{'、'.join(card['families'])}")
        if card.get("techniques"):
            out.append(f"交叉方法：{'、'.join(card['techniques'])}")
        for sp in card.get("subproblems", []):
            out.append(f"- 问题 {sp['no']}：{sp.get('question','')}；"
                       f"模型={'、'.join(sp.get('models', [])) or '无'}；"
                       f"算法={'、'.join(sp.get('algorithms', [])) or '无'}")
    out += ["", "## 摘要原文", abstract]
    if not sections:
        out.append("\n## 模型建立章节\n（未匹配到标题，请改用全文检索）")
    for h, body in sections:
        cite = f"（{pmap(h)}）" if pmap(h) else ""
        out.append(f"\n## 章节：{h}{cite}\n{body[:9000]}")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("aggregate")
    a.add_argument("--category", required=True)
    l = sub.add_parser("locate")
    l.add_argument("--id", required=True)
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    if args.mode == "aggregate":
        text = aggregate(args.category, load_cards())
        slug = f"agg_{args.category}"
    else:
        text = locate(args.id)
        slug = f"loc_{args.id}"

    path = OUT / f"{slug}.md"
    path.write_text(text, encoding="utf-8")
    print(f"{path}  {len(text)} chars")


if __name__ == "__main__":
    main()
