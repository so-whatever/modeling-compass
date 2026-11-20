"""统计各篇 Markdown 的公式/表格可读性，输出 data/meta/quality_audit.csv。"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARSED = ROOT / "data" / "parsed"
OUT = ROOT / "data" / "meta" / "quality_audit.csv"

CJK = re.compile(r"[\u4e00-\u9fff]")


def audit(md: str) -> dict:
    blocks = re.findall(r"\$\$(.+?)\$\$", md, re.S) + re.findall(r"\$(.+?)\$", md, re.S)
    garbled = 0
    for b in blocks:
        cjk = len(CJK.findall(b))
        # 公式里混入中文、或大量无意义的长 array，基本可判为识别失败
        if cjk >= 2 or (len(b) > 800 and b.count("\\mathrm") > 20):
            garbled += 1
    tables = re.findall(r"<table>.*?</table>", md, re.S)
    bad_tables = sum(1 for t in tables if len(re.sub(r"<[^>]+>", "", t).strip()) < 20)
    return {
        "formulas": len(blocks),
        "garbled_formulas": garbled,
        "tables": len(tables),
        "empty_tables": bad_tables,
        "chars": len(md),
    }


def main() -> None:
    rows = []
    for md in sorted(PARSED.glob("*/*/*/*.md")):
        rows.append({"id": md.stem, **audit(md.read_text(encoding="utf-8", errors="ignore"))})
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "formulas", "garbled_formulas", "tables", "empty_tables", "chars"])
        w.writeheader()
        w.writerows(rows)
    tot_f = sum(r["formulas"] for r in rows)
    tot_g = sum(r["garbled_formulas"] for r in rows)
    print(f"papers={len(rows)} formulas={tot_f} garbled={tot_g} ({tot_g / max(tot_f, 1):.0%})")
    for r in rows:
        print(f"  {r['id']}: {r['formulas']} formulas, {r['garbled_formulas']} garbled, "
              f"{r['tables']} tables ({r['empty_tables']} empty)")


if __name__ == "__main__":
    main()
