"""检查 data/parsed 下 MinerU 输出的质量，重点看公式和表格。

统计每篇：md 大小、公式块/行内公式数、HTML 表格、代码块（表格降级的信号）、
水印残留。结果写 data/parsed/quality.csv 并在终端打印汇总。
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PARSED = ROOT / "data" / "parsed"

WATERMARKS = ["国大学生在线", "xs.moe.gov.cn", "数学中国", "www.madio.net"]


def find_md(pdf: Path) -> Path | None:
    stem = pdf.stem
    cand = next((PARSED / pdf.parent.name / stem / d / f"{stem}.md" for d in ("auto", "txt") if (PARSED / pdf.parent.name / stem / d / f"{stem}.md").exists()), PARSED / pdf.parent.name / stem / "auto" / f"{stem}.md")
    return cand if cand.exists() else None


def main() -> None:
    audit = {}
    with open(RAW / "pdf_audit.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            audit[row["file"]] = row

    rows = []
    for pdf in sorted(RAW.glob("*/*.pdf")):
        md = find_md(pdf)
        a = audit.get(pdf.name, {})
        if not md:
            rows.append([pdf.parent.name, pdf.name, a.get("kind", ""), a.get("pages", ""),
                         0, 0, 0, 0, 0, 0, "MISSING"])
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        display = len(re.findall(r"\$\$.*?\$\$", text, re.S))
        inline = len(re.findall(r"(?<!\$)\$(?!\$)[^$\n]+\$(?!\$)", text))
        html_tbl = text.count("<table")
        fenced = text.count("```")
        wm = sum(text.count(w) for w in WATERMARKS)
        kind = a.get("kind", "")
        status = "ok" if len(text) > 3000 else "too_short"
        rows.append([pdf.parent.name, pdf.name, kind, a.get("pages", ""),
                     len(text), display, inline, html_tbl, fenced // 2, wm, status])

    out = PARSED / "quality.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "file", "kind", "pages", "md_chars", "display_formula",
                    "inline_formula", "html_table", "code_block", "watermark", "status"])
        w.writerows(rows)

    done = [r for r in rows if r[10] != "MISSING"]
    print(f"parsed {len(done)}/{len(rows)}")
    for kind in ("text", "scanned"):
        sub = [r for r in done if r[2] == kind]
        if not sub:
            continue
        print(f"[{kind}] n={len(sub)}  avg_chars={sum(r[4] for r in sub)//len(sub)}"
              f"  avg_formula={(sum(r[5]+r[6] for r in sub)/len(sub)):.1f}"
              f"  papers_with_html_table={sum(1 for r in sub if r[7])}"
              f"  papers_with_codeblock={sum(1 for r in sub if r[8])}"
              f"  watermark_papers={sum(1 for r in sub if r[9])}")
    missing = [r[1] for r in rows if r[10] == "MISSING"]
    if missing:
        print("missing:", len(missing))


if __name__ == "__main__":
    main()
