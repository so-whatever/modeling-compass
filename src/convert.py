"""用 MinerU 批量把 data/raw 下的 PDF 转成 Markdown，输出到 data/parsed/<year>/。

可重复运行：已存在 .md 的跳过。日志写入 data/parsed/convert.log。
用法：.venv/bin/python src/convert.py [--limit N] [--only 2020C ...]
"""
import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PARSED = ROOT / "data" / "parsed"
MINERU = ROOT / ".venv_m2" / "bin" / "mineru"
AUDIT = RAW / "pdf_audit.csv"


def pdf_kinds() -> dict[str, str]:
    if not AUDIT.exists():
        return {}
    with AUDIT.open(encoding="utf-8") as f:
        return {r["file"]: r["kind"] for r in csv.DictReader(f)}


def find_pdfs(only: set[str] | None = None) -> list[Path]:
    pdfs = sorted(p for p in RAW.glob("*/*.pdf"))
    if only:
        pdfs = [p for p in pdfs if f"{p.parent.name}{p.stem.split('-')[1]}" in only]
    return pdfs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", nargs="*", default=None, help="如 2020C 2021D")
    args = ap.parse_args()

    only = set(args.only) if args.only else None
    pdfs = find_pdfs(only)
    if args.limit:
        pdfs = pdfs[: args.limit]

    PARSED.mkdir(parents=True, exist_ok=True)
    log_path = PARSED / "convert.log"
    kinds = pdf_kinds()
    ok = skipped = failed = 0

    for pdf in pdfs:
        year = pdf.parent.name
        out_dir = PARSED / year
        md_candidates = [out_dir / pdf.stem / d / f"{pdf.stem}.md" for d in ("auto", "txt")]
        md_out = next((p for p in md_candidates if p.exists()), md_candidates[0])
        if md_out.exists():
            skipped += 1
            print(f"skip {pdf.name}")
            continue

        # 上次中断留下的半成品目录（有目录无 md）会让 MinerU 报错或混入旧图，先清掉
        partial = out_dir / pdf.stem
        if partial.exists():
            print(f"clean partial {partial.relative_to(ROOT)}")
            shutil.rmtree(partial)

        out_dir.mkdir(parents=True, exist_ok=True)
        mode = "txt" if kinds.get(pdf.name) == "text" else "auto"
        cmd = [
            str(MINERU), "-p", str(pdf), "-o", str(out_dir),
            "-b", "pipeline", "-m", mode, "-l", "ch",
            "-f", "true", "-t", "true",
        ]
        t0 = time.time()
        print(f"start {pdf.name}", flush=True)
        env = os.environ.copy()
        env["MINERU_MODEL_SOURCE"] = "local"
        with open(log_path, "a", encoding="utf-8") as log:
            log.write(f"\n=== {pdf} @ {time.strftime('%F %T')}\n{' '.join(cmd)}\n")
            log.flush()
            r = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
        dt = time.time() - t0
        if r.returncode == 0 and md_out.exists():
            ok += 1
            print(f"ok    {pdf.name}  {dt:.0f}s  md={md_out.stat().st_size//1024}KB", flush=True)
        else:
            failed += 1
            print(f"FAIL  {pdf.name}  rc={r.returncode}  see {log_path}", flush=True)

    print(f"\ndone: ok={ok} skip={skipped} fail={failed}", flush=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
