"""体检 data/raw 下的 PDF：页数、文字层密度、是否扫描版。输出 data/raw/pdf_audit.csv。"""
import csv
from pathlib import Path

import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def main() -> None:
    rows = []
    for pdf in sorted(RAW.glob("*/*.pdf")):
        doc = pdfium.PdfDocument(str(pdf))
        pages = len(doc)
        chars = 0
        for page in doc:
            chars += len(page.get_textpage().get_text_range())
        imgs = 0
        for page in doc:
            imgs += len(list(page.get_objects(filter=(pdfium.raw.FPDF_PAGEOBJ_IMAGE,))))
        per_page = chars / max(pages, 1)
        kind = "scanned" if per_page < 50 else "text"
        rows.append([pdf.parent.name, pdf.name, pages, chars, round(per_page, 1), imgs, kind])
        doc.close()

    with open(RAW / "pdf_audit.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["year", "file", "pages", "chars", "chars_per_page", "images", "kind"])
        w.writerows(rows)

    scanned = [r for r in rows if r[6] == "scanned"]
    print(f"{len(rows)} pdfs, scanned={len(scanned)}, total_pages={sum(r[2] for r in rows)}")
    for r in scanned:
        print("  scanned:", r[1], f"{r[2]}p")
    for r in sorted(rows, key=lambda x: x[4])[:5]:
        print(f"  low text density: {r[1]} {r[4]} chars/page")


if __name__ == "__main__":
    main()
