"""把知识库导出为纯静态站点（site/），用于部署到 Qoder Sites 公网访问。

为什么要静态化：
- 本地完整版依赖 torch + bge-m3（约 2.2 GB 模型）与 456 MB PDF，不适合托管；
- 静态版把卡片、1,909 个知识块、论文章节、同题对比、题型聚合全部预计算为 JSON，
  浏览器端用同一套 BM25 / 路由 / 破题算法（web/engine.js）实时计算，评委打开即用、无需登录、不依赖任何后端。

用法：
  python3 src/export_static.py            # 输出到 site/
  python3 src/export_static.py --out dist
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

import blueprint as bp
import kb_views
import qa as qa_engine
import taxonomy
from ask import load_cards

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def build(out: Path) -> dict:
    if out.exists():
        shutil.rmtree(out)
    (out / "data" / "papers").mkdir(parents=True)

    cards = load_cards()
    chunks = qa_engine.chunks()
    sizes: dict[str, int] = {}

    compare_all = kb_views.compare_groups(cards)
    compare_by_group = {g["group_id"]: kb_views.compare_groups(cards, g["group_id"])["papers"]
                        for g in compare_all["groups"]}

    core = {
        "version": "static-1",
        "cards": cards,
        "overview": kb_views.overview(cards, chunks),
        "papers": kb_views.papers_list(cards),
        "compare": {"groups": compare_all["groups"], "by_group": compare_by_group},
        "aggregates": {cat: kb_views.aggregate_view(cards, cat) for cat in taxonomy.CATEGORIES},
        "answers": kb_views.answers_sections(),
        "taxonomy": {
            "categories": taxonomy.CATEGORIES,
            "category_keywords": taxonomy.CATEGORY_KEYWORDS,
        },
        "qa": {
            "system_prompt": qa_engine.SYSTEM,
            "broad": qa_engine.BROAD,
            "compare": qa_engine.COMPARE,
            "max_context_chars": qa_engine.MAX_CONTEXT_CHARS,
            "card_share": qa_engine.CARD_SHARE,
            "section_max_chars": qa_engine.SECTION_MAX_CHARS,
            "agg_chunk_reserve": qa_engine.AGG_CHUNK_RESERVE,
        },
        "blueprint": {
            "presets": bp.PRESETS,
            "trait_keywords": bp.TRAIT_KEYWORDS,
            "category_extra_keywords": bp.CATEGORY_EXTRA_KEYWORDS,
            "category_pitfalls": bp.CATEGORY_PITFALLS,
            "default_decomposition": bp.DEFAULT_DECOMPOSITION,
            "team_schedule": bp.TEAM_SCHEDULE,
            "system_prompt": bp.BLUEPRINT_SYSTEM,
        },
    }
    sizes["data/core.json"] = _dump(out / "data" / "core.json", core)
    sizes["data/chunks.json"] = _dump(out / "data" / "chunks.json",
                                      [[c["paper"], c["title"], c["page"], c["text"]] for c in chunks])

    total_papers = 0
    for c in cards:
        d = kb_views.paper_detail(c["id"], with_pdf=False, with_qa_sections=True)
        total_papers += _dump(out / "data" / "papers" / f"{c['id']}.json", d)
    sizes["data/papers/*.json"] = total_papers

    # 前端：同一份 web/ 源码，静态版只多注入 KB_STATIC 开关与浏览器端引擎
    html = (WEB / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'(href|src)="/static/', r'\1="', html)
    html = html.replace('<script src="app.js',
                        '<script>window.KB_STATIC = true;</script>\n'
                        '<script src="engine.js?v=' + core["version"] + '"></script>\n'
                        '<script src="app.js', 1)
    (out / "index.html").write_text(html, encoding="utf-8")
    for name in ("app.js", "style.css", "engine.js"):
        shutil.copy2(WEB / name, out / name)
    (out / "404.html").write_text(html, encoding="utf-8")

    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    return {"out": str(out), "files": sum(1 for p in out.rglob("*") if p.is_file()),
            "total_bytes": total, "sizes": sizes}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "site"))
    args = ap.parse_args()
    info = build(Path(args.out))
    print(f"静态站点 -> {info['out']}  文件 {info['files']} 个  合计 {info['total_bytes'] / 1024 / 1024:.1f} MB")
    for k, v in info["sizes"].items():
        print(f"  {k:22s} {v / 1024:8.0f} KB")


if __name__ == "__main__":
    main()
